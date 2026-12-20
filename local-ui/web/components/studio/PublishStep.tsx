'use client';
import { InstructorDialog } from '../InstructorDialog';
import { useCallback, useEffect, useRef, useState } from 'react';
import type { CourseDetail, PublishPlan, QualityData } from '@/lib/api';
import { api, postJson } from '@/lib/api';
import { QualityView } from '@/components/QualityView';
import { JobProgress, useJobRunner } from './JobProgress';
import { Archive, Award, ClipboardList, FileUp, ListChecks } from 'lucide-react';
import { btnGhost, btnPrimary, fieldCls } from '@/components/ui';

interface AccreditationStatus { code: string; hasMatrix: boolean; hasAttainmentData: boolean; programReports: string[] }
interface GradebookAssignment { lecture: string; students: number; classPercent: { n: number; mean: number | null; median: number | null } }
interface GradebookBook {
  code: string;
  assignments: GradebookAssignment[];
  questions: Array<{ question: string; n: number; mean: number | null; median: number | null; min: number | null; max: number | null }>;
  students: Array<{ student_id: string }>;
}

/** Step 4 — the existing quality gate, citation grounding and safe student publish. */
export function PublishStep({
  courseCode, detail, quality, publish, runnerId, model, variant, onRefresh, onPublish, onToast, onOpenInstructor,
}: {
  courseCode: string;
  detail: CourseDetail | null;
  quality: QualityData | null;
  publish: PublishPlan | null;
  runnerId: string;
  model?: string;
  variant?: string;
  onRefresh: () => void;
  onPublish: (lecture?: string) => void | Promise<void>;
  onToast: (msg: string, err?: boolean) => void;
  onOpenInstructor?: () => void;
}) {
  const [accr, setAccr] = useState<AccreditationStatus | null>(null);
  const [program, setProgram] = useState('');
  const loadAccr = useCallback(() => {
    if (!courseCode) return;
    api<AccreditationStatus>(`/api/courses/${encodeURIComponent(courseCode)}/accreditation`)
      .then(setAccr)
      .catch(() => setAccr(null));
  }, [courseCode]);
  useEffect(() => { loadAccr(); }, [loadAccr]);
  const [book, setBook] = useState<GradebookBook | null>(null);
  const loadBook = useCallback(() => {
    if (!courseCode) return;
    api<GradebookBook>(`/api/courses/${encodeURIComponent(courseCode)}/gradebook`)
      .then(setBook)
      .catch(() => setBook(null));
  }, [courseCode]);
  useEffect(() => { loadBook(); }, [loadBook]);
  const importRef = useRef<HTMLInputElement>(null);
  const [marks, setMarks] = useState<File | null>(null);
  const importMarks = useCallback(async (file: File, lecture: string) => {
    const csv = await file.text().catch(() => '');
    if (!csv.trim()) { onToast('Could not read that CSV file.', true); return; }
    const doImport = (overwrite: boolean) => postJson<{ lecture: string; students: number; overwritten?: boolean }>(
      `/api/courses/${encodeURIComponent(courseCode)}/gradebook/import`, { lecture: lecture.trim(), csv, overwrite });
    try {
      const out = await doImport(false);
      onToast(`Approved ledger written — ${courseCode}/${out.lecture} (${out.students} students).`);
      loadBook();
    } catch (e) {
      const msg = e instanceof Error ? e.message : 'Import failed';
      if (/already exists/i.test(msg) && window.confirm(`${msg}\n\nOverwrite the existing approved ledger for ${lecture}?`)) {
        try {
          const out = await doImport(true);
          onToast(`Approved ledger replaced — ${courseCode}/${out.lecture} (${out.students} students).`);
          loadBook();
        } catch (e2) { onToast(e2 instanceof Error ? e2.message : 'Import failed', true); }
      } else onToast(msg, true);
    }
  }, [courseCode, loadBook, onToast]);
  const job = useJobRunner({ runnerId, courseCode, model, variant, onFinished: () => { onRefresh(); loadAccr(); } });
  const [queue, setQueue] = useState<{ i: number; total: number; current: string } | null>(null);
  const [savedQueue, setSavedQueue] = useState<{ code: string; lectures: string[]; completed: string[]; current: string | null } | null>(null);
  const missing = (detail?.lectures || []).filter((l) => !(l.artifacts?.slides?.length));

  const loadSavedQueue = useCallback(() => {
    if (!courseCode) return;
    api<{ queue: { lectures: string[]; completed: string[]; current: string | null } | null }>(`/api/courses/${encodeURIComponent(courseCode)}/build-queue`)
      .then((d) => setSavedQueue(d.queue && d.queue.completed.length < d.queue.lectures.length ? { code: courseCode, ...d.queue } : null))
      .catch(() => setSavedQueue(null));
  }, [courseCode]);
  useEffect(() => { loadSavedQueue(); }, [loadSavedQueue]);

  const persistQueue = useCallback((lectures: string[], completed: string[], current: string | null) => {
    void postJson(`/api/courses/${encodeURIComponent(courseCode)}/build-queue`, { lectures, completed, current }).catch(() => { /* best effort */ });
  }, [courseCode]);

  const runBuilds = useCallback(async (
    list: Array<{ id: string; number: string; title: string }>,
    allIds: string[],
    doneIds: string[],
  ) => {
    if (!list.length || job.state.running || queue) return;
    const done = [...doneIds];
    persistQueue(allIds, done, list[0].id);
    setSavedQueue({ code: courseCode, lectures: allIds, completed: done, current: list[0].id });
    setQueue({ i: done.length, total: allIds.length, current: list[0].id });
    let failedAt: string | null = null;
    for (const l of list) {
      setQueue((q) => (q ? { ...q, i: q.i + 1, current: l.id } : q));
      const ok = await job.run({ kind: 'workflow', workflow: 'build-week', lecture: l.id, label: `Build queue — ${l.number} ${l.title}` });
      onRefresh();
      if (!ok) { failedAt = `${l.number} — ${l.title}`; persistQueue(allIds, done, l.id); break; }
      done.push(l.id);
      persistQueue(allIds, done, l.id);
      setSavedQueue({ code: courseCode, lectures: allIds, completed: [...done], current: l.id });
    }
    setQueue(null);
    if (!failedAt) {
      void api(`/api/courses/${encodeURIComponent(courseCode)}/build-queue`, { method: 'DELETE' }).catch(() => { /* best effort */ });
      setSavedQueue(null);
    }
    onToast(failedAt ? `Build queue stopped at ${failedAt} — progress saved; resume any time from this card.` : `Build queue finished — ${list.length} lecture pack(s) built.`, Boolean(failedAt));
  }, [courseCode, job, queue, onRefresh, onToast, persistQueue]);

  const buildQueue = useCallback(async () => {
    const todo = (detail?.lectures || []).filter((l) => !(l.artifacts?.slides?.length));
    if (!todo.length || job.state.running || queue) return;
    if (!window.confirm(`Build ${todo.length} lecture pack(s) without slides yet, one after another (full build-week pipeline each — AI usage applies)?\n\n${todo.map((l) => `${l.number} — ${l.title}`).join('\n')}\n\nProgress is saved — if you close AcadEng mid-queue you can resume here later.`)) return;
    await runBuilds(todo, todo.map((l) => l.id), []);
  }, [detail, job, queue, runBuilds]);

  const resumeQueue = useCallback(async () => {
    if (!savedQueue || job.state.running || queue) return;
    const remainingIds = savedQueue.lectures.filter((id) => !savedQueue.completed.includes(id));
    const byId = new Map((detail?.lectures || []).map((l) => [l.id, l]));
    const remaining = remainingIds.map((id) => byId.get(id)).filter(Boolean) as Array<{ id: string; number: string; title: string }>;
    if (!remaining.length) return;
    if (!window.confirm(`Resume build queue — ${remaining.length} lecture pack(s) remaining (AI usage applies)?\n\n${remaining.map((l) => `${l.number} — ${l.title}`).join('\n')}`)) return;
    await runBuilds(remaining, savedQueue.lectures, [...savedQueue.completed]);
  }, [savedQueue, detail, job, queue, runBuilds]);

  const discardQueue = useCallback(() => {
    void api(`/api/courses/${encodeURIComponent(courseCode)}/build-queue`, { method: 'DELETE' }).catch(() => { /* best effort */ });
    setSavedQueue(null);
    onToast('Saved build queue discarded.');
  }, [courseCode, onToast]);
  return (
    <div className="animate-fade-up space-y-4">
      <JobProgress job={job} />
      <QualityView
        courseCode={courseCode}
        detail={detail}
        quality={quality}
        publish={publish}
        onRescore={onRefresh}
        onAutofix={() => {
          const l = detail?.lectures.find((x) => x.qualityScore != null && x.qualityScore < 80) || detail?.lectures[0];
          if (!l) { onToast('No lectures to auto-fix yet — build materials in step 3 first.', true); return; }
          void job.run({ kind: 'command', command: `/slide-excellence ${courseCode}/${l.id}`, label: `Auto-fix below-80 — ${l.id}` });
        }}
        onPublish={onPublish}
        onToast={onToast}
      />
      {onOpenInstructor && (
        <div className="flex flex-wrap items-center gap-3 rounded-2xl bg-white/85 px-4 py-3.5 ring-1 ring-stone-900/[0.12] shadow-[0_1px_2px_rgba(15,23,42,0.035)] backdrop-blur dark:bg-white/[0.035] dark:ring-white/10">
          <span className="grid h-9 w-9 place-items-center rounded-[11px] bg-amber-50 text-amber-700 ring-1 ring-amber-600/15 dark:bg-amber-500/10 dark:text-amber-300 dark:ring-amber-400/20">
            <FileUp className="h-4 w-4" />
          </span>
          <div className="min-w-0 flex-[1_1_280px]">
            <p className="text-[13px] font-semibold text-slate-900 dark:text-white">Instructor homepage on GitHub Pages</p>
            <p className="text-[12px] leading-relaxed text-slate-600 dark:text-slate-400">Upload your CV and build the homepage from <strong>Settings → Instructor</strong>. Course materials publish from this step.</p>
          </div>
          <button type="button" onClick={onOpenInstructor} className={btnGhost}>Open Instructor settings</button>
        </div>
      )}
      <div className="flex flex-wrap items-center gap-3 rounded-2xl bg-white/85 px-4 py-3.5 ring-1 ring-stone-900/[0.12] shadow-[0_1px_2px_rgba(15,23,42,0.035)] backdrop-blur dark:bg-white/[0.035] dark:ring-white/10">
        <span className="grid h-9 w-9 place-items-center rounded-[11px] bg-teal-50 text-teal-700 ring-1 ring-teal-600/15 dark:bg-teal-500/10 dark:text-teal-300 dark:ring-teal-400/20">
          <Archive className="h-4 w-4" />
        </span>
        <div className="min-w-0 flex-[1_1_280px]">
          <p className="text-[13px] font-semibold text-slate-900 dark:text-white">Student pack (.zip) for your LMS</p>
          <p className="text-[12px] leading-relaxed text-slate-600 dark:text-slate-400">
            Every student-safe PDF in one file — upload it to Moodle, Classroom or Canvas in one go,
            or use Common Cartridge for a native LMS course import.
            Answer keys and handouts are never included
            {publish ? <> ({publish.planned.length} files ready)</> : null}.
          </p>
        </div>
        <a
          href={`/api/courses/${encodeURIComponent(courseCode)}/student-zip`}
          download={`${courseCode}-student-pack.zip`}
          className={btnPrimary}
          aria-disabled={!publish || publish.planned.length === 0}
          style={!publish || publish.planned.length === 0 ? { pointerEvents: 'none', opacity: 0.45 } : undefined}
          title={!publish || publish.planned.length === 0 ? 'Build materials in step 3 first — compiled PDFs are packed' : `Download ${courseCode} student pack (.zip)`}
        >
          <Archive className="h-4 w-4" /> Download student pack
        </a>
        <div className="flex basis-full flex-wrap items-center gap-2 border-t border-stone-900/[0.07] pt-3 dark:border-white/10 sm:pl-12">
          <span className="text-[12px] font-semibold text-slate-600 dark:text-slate-300">More formats:</span>
        <a
          href={`/api/courses/${encodeURIComponent(courseCode)}/common-cartridge`}
          download={`${courseCode}-common-cartridge.zip`}
          className={btnGhost}
          aria-disabled={!publish || publish.planned.length === 0}
          style={!publish || publish.planned.length === 0 ? { pointerEvents: 'none', opacity: 0.45 } : undefined}
          title="Common Cartridge (.zip) — import directly into Moodle/Canvas as course content"
        >
          Common Cartridge (.zip)
        </a>
        <a
          href={`/api/courses/${encodeURIComponent(courseCode)}/moodle-quiz`}
          download={`${courseCode}-moodle-quiz.xml`}
          className={btnGhost}
          aria-disabled={!publish || publish.planned.length === 0}
          style={!publish || publish.planned.length === 0 ? { pointerEvents: 'none', opacity: 0.45 } : undefined}
          title="Moodle quiz (.xml) — import exam-practice questions into the Moodle question bank (Site admin → Plugins → Question bank / Import). NAT become short-answer."
        >
          Moodle quiz (.xml)
        </a>
        <a
          href={`/api/courses/${encodeURIComponent(courseCode)}/qti-quiz`}
          download={`${courseCode}-qti-quiz.zip`}
          className={btnGhost}
          aria-disabled={!publish || publish.planned.length === 0}
          style={!publish || publish.planned.length === 0 ? { pointerEvents: 'none', opacity: 0.45 } : undefined}
          title="QTI quiz package (.zip) — import into Canvas (Import Course Content → QTI) or Moodle as a question bank"
        >
          QTI quiz (.zip)
        </a>
        <a
          href={`/api/courses/${encodeURIComponent(courseCode)}/epub`}
          download={`${courseCode}-course.epub`}
          className={btnGhost}
          aria-disabled={!publish || publish.planned.length === 0}
          style={!publish || publish.planned.length === 0 ? { pointerEvents: 'none', opacity: 0.45 } : undefined}
          title="EPUB ebook (.epub) — the whole course as one ebook for tablets/e-readers and offline reading"
        >
          EPUB ebook (.epub)
        </a>
        <a
          href={`/api/courses/${encodeURIComponent(courseCode)}/docx-all`}
          download={`${courseCode}-docx-all.zip`}
          className={btnGhost}
          aria-disabled={!publish || publish.planned.length === 0}
          style={!publish || publish.planned.length === 0 ? { pointerEvents: 'none', opacity: 0.45 } : undefined}
          title="Every lecture's notes as Word (.docx), zipped — bulk editable copy of the course"
        >
          Word all (.zip)
        </a>
        <a
          href={`/api/courses/${encodeURIComponent(courseCode)}/pptx-all`}
          download={`${courseCode}-pptx-all.zip`}
          className={btnGhost}
          aria-disabled={!publish || publish.planned.length === 0}
          style={!publish || publish.planned.length === 0 ? { pointerEvents: 'none', opacity: 0.45 } : undefined}
          title="Every lecture as PowerPoint (.pptx), zipped — bulk editable decks (diagrams are placeholders, see PDFs)"
        >
          PowerPoint all (.zip)
        </a>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-3 rounded-2xl bg-white/85 px-4 py-3.5 ring-1 ring-stone-900/[0.12] shadow-[0_1px_2px_rgba(15,23,42,0.035)] backdrop-blur dark:bg-white/[0.035] dark:ring-white/10">
        <span className="grid h-9 w-9 place-items-center rounded-[11px] bg-amber-50 text-amber-700 ring-1 ring-amber-600/15 dark:bg-amber-500/10 dark:text-amber-300 dark:ring-amber-400/20">
          <Award className="h-4 w-4" />
        </span>
        <div className="min-w-0 flex-[1_1_280px]">
          <p className="text-[13px] font-semibold text-slate-900 dark:text-white">NBA accreditation file (CO–PO mapping)</p>
          <p className="text-[12px] leading-relaxed text-slate-600 dark:text-slate-400">
            {accr?.hasMatrix ? (
              <>✓ Draft ready in <strong>Accreditation/{courseCode}/co-po-attainment.tex</strong>
                {accr.hasAttainmentData ? ' with real attainment data' : ' — attainment numbers stay [FILL] until you grade (Research → Grade & attainment tally)'}
                {accr.programReports.length > 0 ? <> · program report ready for {accr.programReports.join(', ')}</> : null}. Faculty-review draft — correlations need your sign-off.</>
            ) : (
              <>No draft yet. Build the CO–PO–PSO matrix (NBA GAPC v4.0) from your syllabus objectives — a faculty-review draft, numbers never fabricated.</>
            )}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" disabled={job.state.running || !courseCode}
            onClick={() => void job.run({ kind: 'command', command: `/accreditation ${courseCode}`, label: `Accreditation draft — ${courseCode}` })}
            className={btnPrimary} title={`Run /accreditation ${courseCode}`}>
            <Award className="h-4 w-4" /> Build CO–PO matrix
          </button>
          <span className="inline-flex shrink-0 items-center gap-1.5">
            <input value={program} onChange={(e) => setProgram(e.target.value)} placeholder="Program e.g. CSE"
              aria-label="Program name for SAR autopilot" className={`${fieldCls} h-[41px] w-[132px] px-2.5 py-0 text-[13px]`} />
            <button type="button" disabled={job.state.running || !program.trim()}
              onClick={() => void job.run({ kind: 'command', command: `/accreditation-autopilot ${program.trim()}`, label: `Program SAR autopilot — ${program.trim()}` })}
              className={`${btnGhost} shrink-0 whitespace-nowrap`} title="Roll up every course in the program into one Self-Assessment Report">
              Program SAR
            </button>
          </span>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-3 rounded-2xl bg-white/85 px-4 py-3.5 ring-1 ring-stone-900/[0.12] shadow-[0_1px_2px_rgba(15,23,42,0.035)] backdrop-blur dark:bg-white/[0.035] dark:ring-white/10">
        <span className="grid h-9 w-9 place-items-center rounded-[11px] bg-teal-50 text-teal-700 ring-1 ring-teal-600/15 dark:bg-teal-500/10 dark:text-teal-300 dark:ring-teal-400/20">
          <ListChecks className="h-4 w-4" />
        </span>
        <div className="min-w-0 flex-[1_1_280px]">
          <p className="text-[13px] font-semibold text-slate-900 dark:text-white">Build queue — finish the course while you work</p>
          <p className="text-[12px] leading-relaxed text-slate-600 dark:text-slate-400">
            {queue
              ? <>Building <strong>{queue.i} of {queue.total}</strong> — current lecture <strong>{queue.current}</strong>. Stop any time from the progress log; finished packs stay built.</>
              : missing.length > 0
                ? <><strong>{missing.length}</strong> lecture(s) still have no slides. Queue them for sequential build-week runs — no babysitting between lectures.</>
                : 'Every lecture has slides. New lectures from the schedule appear here automatically once they lack materials.'}
              {savedQueue && !queue && (
                <span className="mt-1.5 block rounded-[10px] bg-amber-50 px-2.5 py-1.5 text-amber-900 ring-1 ring-inset ring-amber-600/20 dark:bg-amber-500/10 dark:text-amber-200 dark:ring-amber-400/25">
                  Interrupted queue found: <strong>{savedQueue.completed.length} of {savedQueue.lectures.length} done</strong>
                  {savedQueue.current ? <> (stopped at {savedQueue.current})</> : null}. Nothing resumes automatically — your call:{' '}
                  <button type="button" onClick={() => void resumeQueue()} className="font-bold underline underline-offset-2">Resume queue</button>
                  {' · '}
                  <button type="button" onClick={discardQueue} className="font-bold underline underline-offset-2">Discard</button>
                </span>
              )}
          </p>
        </div>
        <button type="button" disabled={job.state.running || Boolean(queue) || missing.length === 0}
          onClick={() => void buildQueue()} className={btnPrimary}
          title={missing.length === 0 ? 'No lectures are missing slides' : `Build ${missing.length} lecture(s) sequentially`}>
          <ListChecks className="h-4 w-4" /> {queue ? `Building ${queue.i}/${queue.total}…` : `Build ${missing.length} missing pack${missing.length === 1 ? '' : 's'}`}
        </button>
      </div>
      <div className="flex flex-wrap items-center gap-3 rounded-2xl bg-white/85 px-4 py-3.5 ring-1 ring-stone-900/[0.12] shadow-[0_1px_2px_rgba(15,23,42,0.035)] backdrop-blur dark:bg-white/[0.035] dark:ring-white/10">
        <span className="grid h-9 w-9 place-items-center rounded-[11px] bg-amber-50 text-amber-700 ring-1 ring-amber-600/15 dark:bg-amber-500/10 dark:text-amber-300 dark:ring-amber-400/20">
          <ClipboardList className="h-4 w-4" />
        </span>
        <div className="min-w-0 flex-[1_1_280px]">
          <p className="text-[13px] font-semibold text-slate-900 dark:text-white">Gradebook — approved scores only</p>
          {book && book.assignments.length > 0 ? (
            <p className="text-[12px] leading-relaxed text-slate-600 dark:text-slate-400">
              {book.assignments.map((a) => (
                <span key={a.lecture} className="mr-3 inline-block">
                  <strong>{a.lecture}</strong>: {a.students} students, class avg {a.classPercent.mean ?? '—'}%
                </span>
              ))}
              {(() => {
                const qs = book.questions.filter((q) => q.mean !== null && q.max);
                if (!qs.length) return null;
                const hardest = qs.reduce((lo, q) => (Number(q.mean) / Number(q.max) < Number(lo.mean) / Number(lo.max) ? q : lo), qs[0]);
                return <span className="mt-0.5 block">Lowest-scoring question: <strong>{hardest.question}</strong> (mean {hardest.mean} of observed max {hardest.max}) — worth re-teaching before the next assessment.</span>;
              })()}
              <span className="mt-0.5 block text-slate-500 dark:text-slate-500">Computed locally from instructor-approved ledgers only — drafts never count. Student IDs stay on this machine.</span>
            </p>
          ) : (
            <p className="text-[12px] leading-relaxed text-slate-600 dark:text-slate-400">
              No approved grade ledgers yet. Grade submissions via <strong>Research → Grade &amp; attainment</strong>, approve scores explicitly, and class statistics + a CSV gradebook appear here.
            </p>
          )}
        </div>
        {book && book.assignments.length > 0 && (
          <a href={`/api/courses/${encodeURIComponent(courseCode)}/gradebook?format=csv`} download={`${courseCode}-gradebook.csv`} className={btnGhost}
            title="Download per-student gradebook CSV (totals, percent, per-question marks)">
            <ClipboardList className="h-4 w-4" /> Gradebook CSV
          </a>
        )}
        <button type="button" onClick={() => importRef.current?.click()} className={btnGhost}
          title="Import a marks CSV (student_id,total,total_possible + one column per question) as this lecture's APPROVED ledger — the explicit approval step">
          <ClipboardList className="h-4 w-4" /> Import marks CSV
        </button>
        {marks && <InstructorDialog title={`Approve marks for ${courseCode}`} action="Approve and import" onCancel={() => setMarks(null)}
          hint={`${marks.name} will become the official grade record for this lecture. Only approve scores you have reviewed.`}
          onSubmit={async data => {
            const id = String(data.get('lecture')).trim();
            if (!id) throw new Error('Enter a lecture ID.');
            await importMarks(marks, id);
          }}>
          <label className="block">Lecture ID<input className={fieldCls} name="lecture" list="marks-lectures" placeholder="01-intro" required /></label>
          <datalist id="marks-lectures">{detail?.lectures.map(l => <option key={l.id} value={l.id}>{l.title}</option>)}</datalist>
        </InstructorDialog>}
        <input ref={importRef} type="file" accept=".csv,text/csv" hidden
          onChange={(e) => { const f = e.target.files?.[0]; if (f) setMarks(f); e.target.value = ''; }} />
      </div>
    </div>
  );
}
