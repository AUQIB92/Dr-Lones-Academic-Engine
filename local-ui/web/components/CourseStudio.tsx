'use client';
import { useEffect, useMemo, useRef, useState } from 'react';
import {
  BookOpenCheck, Check, ChevronLeft, ChevronRight, Clapperboard,
  Eye, FileText, FlaskConical, LoaderCircle, Lock, NotebookText, Presentation, Rocket, Sparkles, Target, WandSparkles, X,
} from 'lucide-react';
import type { CourseDetail, Lecture, QualityData } from '@/lib/api';
import { postJson } from '@/lib/api';
import { Badge, Card, Empty, PageHead, Tag, btnGhost, btnPrimary, cn } from './ui';

interface OutlineItem {
  key: string; number: string; title: string; topic: string;
  lecture: Lecture | null; genSlug: string;
}
interface Unit { heading: string; items: OutlineItem[] }

const MATERIALS: Array<{
  key: string; label: string; hint: string; icon: React.ComponentType<{ className?: string }>;
  workflow: string; ready: (l: Lecture) => boolean; privateNote?: boolean;
}> = [
  { key: 'slides', label: 'Slides', hint: 'Beamer deck + PDF', icon: Presentation, workflow: 'create-lecture', ready: (l: Lecture) => l.badges.slides },
  { key: 'notes', label: 'Lecture Notes', hint: 'Prose notes from slides', icon: NotebookText, workflow: 'lecture-notes', ready: (l: Lecture) => l.badges.notes },
  { key: 'assignment', label: 'Assignment', hint: 'Student sheet', icon: FileText, workflow: 'create-assignment', ready: (l: Lecture) => l.badges.assignment },
  { key: 'key', label: 'Answer Key', hint: 'Private — never published 🔒', icon: Lock, workflow: 'create-assignment', ready: (l: Lecture) => l.badges.assignmentKey, privateNote: true },
  { key: 'lab', label: 'Lab Sheet', hint: 'Procedure + viva', icon: FlaskConical, workflow: 'lab-manual', ready: (l: Lecture) => l.badges.lab },
  { key: 'exam', label: 'GATE Practice', hint: 'Questions set', icon: Target, workflow: 'competitive-exam-questions', ready: (l: Lecture) => l.badges.examPractice },
  { key: 'video', label: 'Explainer Video', hint: 'MP4 / storyboard', icon: Clapperboard, workflow: 'explainer-video', ready: (l: Lecture) => l.badges.video || l.badges.storyboard },
] as const;

const slugify = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 50);

function buildOutline(detail: CourseDetail): Unit[] {
  const byNumber = new Map(detail.lectures.map((l) => [l.number, l]));
  const used = new Set<string>();
  const units: Unit[] = [];
  const sections = (detail.syllabus?.sections || []).filter((s) => s.rows?.length);
  for (const sec of sections) {
    const items: OutlineItem[] = [];
    for (const row of sec.rows) {
      const lec = byNumber.get(row.label) || detail.lectures.find((l) => l.number === row.label.replace(/^0+/, '') || l.id.startsWith(row.label));
      if (lec) used.add(lec.id);
      items.push({
        key: lec?.id || `planned-${sec.heading}-${row.label}`,
        number: row.label, title: lec?.title || row.topic.slice(0, 46), topic: row.topic,
        lecture: lec || null, genSlug: lec?.id || `${row.label}-${slugify(row.topic)}`,
      });
    }
    if (items.length) units.push({ heading: sec.heading, items });
  }
  const extra = detail.lectures.filter((l) => !used.has(l.id));
  if (extra.length) {
    units.push({
      heading: units.length ? 'Additional lectures' : 'Lectures',
      items: extra.map((l) => ({ key: l.id, number: l.number, title: l.title, topic: l.title, lecture: l, genSlug: l.id })),
    });
  }
  if (!units.length && detail.lectures.length) {
    units.push({ heading: 'Lectures', items: detail.lectures.map((l) => ({ key: l.id, number: l.number, title: l.title, topic: l.title, lecture: l, genSlug: l.id })) });
  }
  return units;
}

function lecturePct(l: Lecture | null): number {
  if (!l) return 0;
  const checks = [l.badges.slides, l.badges.notes, l.badges.assignment, l.badges.assignmentKey, l.badges.lab, l.badges.examPractice, l.badges.video || l.badges.storyboard];
  return Math.round((checks.filter(Boolean).length / checks.length) * 100);
}

export function CourseStudio({
  detail, quality, courseCode, runnerId, onToast, onPreview, onRefresh, onOpenGenerator, onOpenQuality,
}: {
  detail: CourseDetail | null;
  quality: QualityData | null;
  courseCode: string;
  runnerId: string;
  onToast: (msg: string, err?: boolean) => void;
  onPreview: (lectureId: string) => void;
  onRefresh: () => void;
  onOpenGenerator: () => void;
  onOpenQuality: () => void;
}) {
  const units = useMemo(() => (detail ? buildOutline(detail) : []), [detail]);
  const flat = useMemo(() => units.flatMap((u) => u.items), [units]);
  const [selKey, setSelKey] = useState('');
  const [jobState, setJobState] = useState<Record<string, 'running' | 'done' | 'failed'>>({});
  const [stageText, setStageText] = useState('');
  const esRef = useRef<EventSource | null>(null);

  useEffect(() => {
    if (!selKey && flat[0]) setSelKey(flat[0].key);
    if (selKey && !flat.some((f) => f.key === selKey) && flat[0]) setSelKey(flat[0].key);
  }, [flat, selKey]);

  const sel = flat.find((f) => f.key === selKey) || flat[0];
  const idx = sel ? flat.indexOf(sel) : -1;

  useEffect(() => () => { esRef.current?.close(); }, []);

  const runJob = (workflow: string, genSlug: string, topic: string): Promise<boolean> => new Promise(async (resolve) => {
    const key = `${genSlug}:${workflow}`;
    setJobState((s) => ({ ...s, [key]: 'running' }));
    setStageText(`Generating…`);
    try {
      const { job } = await postJson<{ job: { id: string } }>('/api/jobs', {
        runner: runnerId, courseCode, workflow, lecture: genSlug, topic, checkpoints: false,
      });
      const es = new EventSource(`/api/jobs/${job.id}/events`);
      esRef.current = es;
      es.addEventListener('job', (m) => {
        try {
          const ev = JSON.parse((m as MessageEvent).data);
          if (ev.type === 'stage' && ev.stage) setStageText(ev.stage);
          else if (ev.type === 'error') setStageText(ev.message || 'error');
          else if (ev.type === 'done') {
            es.close();
            const ok = !ev.cancelled && ev.code === 0;
            setJobState((s) => ({ ...s, [key]: ok ? 'done' : 'failed' }));
            resolve(ok);
          }
        } catch { /* keep-alive */ }
      });
    } catch (e) {
      setJobState((s) => ({ ...s, [key]: 'failed' }));
      setStageText(e instanceof Error ? e.message : 'failed to start');
      resolve(false);
    }
  });

  const generate = async (workflow: string) => {
    if (!sel) return;
    const ok = await runJob(workflow, sel.genSlug, sel.topic);
    onToast(ok ? 'Material ready — preview it on the right.' : 'Generation failed — see Advanced Studio for the raw log.', !ok);
    onRefresh();
  };

  const generateMissing = async () => {
    if (!sel) return;
    for (const m of MATERIALS) {
      if (m.key === 'key') continue; // key comes with the assignment job
      const ready = sel.lecture ? m.ready(sel.lecture) : false;
      const alreadyRan = jobState[`${sel.genSlug}:${m.workflow}`] === 'done';
      if (!ready && !alreadyRan) await generate(m.workflow);
    }
  };

  const stop = () => { esRef.current?.close(); setStageText('Stopped.'); };

  if (!detail) return <Card><Empty>Select a course to open its studio.</Empty></Card>;

  const allLectures = detail.lectures;
  const coursePct = allLectures.length ? Math.round(allLectures.reduce((a, l) => a + lecturePct(l), 0) / allLectures.length) : 0;
  const outlineCount = units.reduce((a, u) => a + u.items.length, 0);
  const nextItem = flat.find((f) => lecturePct(f.lecture) < 100);

  return (
    <div className="animate-fade-up space-y-4">
      <PageHead
        eyebrow={detail.code}
        title={detail.title}
        sub={`${detail.lectures.length} of ${outlineCount} lectures built${quality?.overall != null ? ` · quality ${quality.overall}/100${quality.overall >= 80 ? ' ✓' : ''}` : ''}${!detail.hasSyllabus ? ' · no syllabus yet — add one in Plan' : ''}`}
        action={<>
          <button type="button" onClick={onOpenGenerator} className={btnPrimary}><Sparkles className="h-4 w-4 text-amber-400" /> Build</button>
          <button type="button" onClick={onOpenQuality} className={btnGhost}><Rocket className="h-4 w-4 text-amber-600" /> Publish check</button>
        </>}
      />

      {/* One progress line + the single next thing to do */}
      <div className="flex items-center gap-3" aria-label="Course progress">
        <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-stone-200 dark:bg-slate-800" role="progressbar" aria-valuenow={coursePct} aria-valuemin={0} aria-valuemax={100}>
          <div className="h-full rounded-full bg-amber-500 transition-all duration-700" style={{ width: `${coursePct}%` }} />
        </div>
        <span className="text-[13px] text-slate-500 dark:text-slate-400">{coursePct}% of materials ready</span>
      </div>

      {nextItem && (
        <Card className="flex flex-wrap items-center gap-3 !p-4 ring-amber-600/20">
          <div className="min-w-0 flex-1">
            <p className="text-[11px] font-semibold uppercase tracking-[0.11em] text-amber-700 dark:text-amber-400">Next up</p>
            <p className="mt-0.5 truncate font-serif text-[1.05rem] font-semibold text-slate-900 dark:text-white">
              <span className="mr-2 font-mono text-sm text-amber-700 dark:text-amber-400">{nextItem.number}</span>
              {nextItem.lecture?.title || nextItem.title}
              <span className="ml-2 text-[13px] font-normal text-slate-400">{lecturePct(nextItem.lecture)}% ready</span>
            </p>
          </div>
          <button type="button" onClick={() => setSelKey(nextItem.key)} className={btnPrimary}>Continue here</button>
        </Card>
      )}

      <div className="grid gap-4 lg:grid-cols-[280px_minmax(0,1fr)]">
        {/* Outline (Canvas Modules / Moodle course index pattern) */}
        <Card className="max-h-[720px] overflow-auto p-3">
          <p className="px-2 pb-2 text-[11px] font-semibold uppercase tracking-[0.11em] text-slate-400">Course outline</p>
          {units.map((u) => (
            <details key={u.heading} open className="mb-2">
              <summary className="cursor-pointer rounded-lg px-2 py-1.5 text-[13px] font-bold text-slate-700 dark:text-slate-200">
                {u.heading}
              </summary>
              <div className="space-y-0.5 pb-1 pl-2">
                {u.items.map((it) => {
                  const active = sel?.key === it.key;
                  const pct = lecturePct(it.lecture);
                  return (
                    <button key={it.key} type="button" onClick={() => setSelKey(it.key)} aria-current={active}
                      className={cn('flex w-full items-center gap-2 rounded-xl px-2.5 py-2 text-left text-[13px] ring-1 ring-inset transition',
                        active ? 'bg-slate-900 text-white ring-slate-900 dark:bg-slate-100 dark:text-slate-900' : 'text-slate-700 ring-transparent hover:bg-slate-50 dark:text-slate-200 dark:hover:bg-slate-800')}>
                      <span className={cn('font-mono text-[11px] font-bold', active ? 'text-amber-300 dark:text-amber-600' : 'text-amber-700 dark:text-amber-400')}>{it.number}</span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate font-medium leading-tight">{it.title}</span>
                        <span className={cn('block text-[11px]', active ? 'opacity-70' : 'text-slate-400')}>
                          {it.lecture ? `${pct}% ready` : 'planned — no materials yet'}
                        </span>
                      </span>
                      {it.lecture?.badges.slides && <Presentation className={cn('h-3.5 w-3.5 shrink-0', active ? 'text-emerald-300' : 'text-emerald-600')} />}
                      {it.lecture?.badges.notes && <NotebookText className={cn('h-3.5 w-3.5 shrink-0', active ? 'text-emerald-300' : 'text-emerald-600')} />}
                    </button>
                  );
                })}
              </div>
            </details>
          ))}
          {units.length === 0 && <p className="px-2 text-sm text-slate-400">No outline yet — use Build to create the first lecture.</p>}
        </Card>

        {/* Production panel (Teachable lesson-editor pattern) */}
        <Card>
          {sel ? (
            <>
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-xs font-bold text-amber-700 dark:text-amber-400">{sel.number}</span>
                    <h3 className="font-serif text-xl font-semibold leading-snug text-slate-900 dark:text-white">{sel.lecture?.title || sel.title}</h3>
                  </div>
                  <p className="mt-1 max-w-xl text-sm leading-relaxed text-slate-500 dark:text-slate-400">{sel.topic}</p>
                  <div className="mt-2 flex flex-wrap items-center gap-2">
                    <Tag tone={lecturePct(sel.lecture) === 100 ? 'ok' : lecturePct(sel.lecture) >= 40 ? 'accent' : 'warn'}>{lecturePct(sel.lecture)}% ready</Tag>
                    {sel.lecture?.qualityScore != null && <Tag tone={sel.lecture.qualityScore >= 80 ? 'ok' : 'warn'}>Quality {sel.lecture.qualityScore}/100</Tag>}
                    {!sel.lecture && <Tag tone="warn">planned lecture</Tag>}
                  </div>
                </div>
                <div className="flex items-center gap-1.5">
                  <button type="button" disabled={idx <= 0} onClick={() => setSelKey(flat[idx - 1].key)} aria-label="Previous lecture" className="grid h-8 w-8 place-items-center rounded-lg text-slate-500 ring-1 ring-inset ring-slate-200 transition hover:bg-slate-50 disabled:opacity-30 dark:ring-slate-700 dark:hover:bg-slate-800"><ChevronLeft className="h-4 w-4" /></button>
                  <button type="button" disabled={idx >= flat.length - 1} onClick={() => setSelKey(flat[idx + 1].key)} aria-label="Next lecture" className="grid h-8 w-8 place-items-center rounded-lg text-slate-500 ring-1 ring-inset ring-slate-200 transition hover:bg-slate-50 disabled:opacity-30 dark:ring-slate-700 dark:hover:bg-slate-800"><ChevronRight className="h-4 w-4" /></button>
                </div>
              </div>

              <div className="mt-4 space-y-2">
                {MATERIALS.map((m) => {
                  const ready = sel.lecture ? m.ready(sel.lecture) : false;
                  const key = `${sel.genSlug}:${m.workflow}`;
                  const st = jobState[key];
                  const Icon = m.icon;
                  return (
                    <div key={m.key} className="flex flex-wrap items-center gap-3 rounded-2xl bg-slate-50 px-4 py-3 ring-1 ring-inset ring-slate-100 dark:bg-slate-800/60 dark:ring-slate-700">
                      <span className={cn('grid h-9 w-9 shrink-0 place-items-center rounded-xl', ready ? 'bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300' : 'bg-white text-slate-400 dark:bg-slate-900')}>
                        <Icon className="h-4.5 w-4.5" />
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="flex items-center gap-2 font-medium text-slate-800 dark:text-slate-100">{m.label}{m.privateNote && <Lock className="h-3.5 w-3.5 text-amber-600" />}</span>
                        <span className="block text-[13px] text-slate-400">{m.hint}</span>
                      </span>
                      {st === 'running'
                        ? <span className="inline-flex items-center gap-1.5 text-[13px] font-medium text-blue-600"><LoaderCircle className="h-4 w-4 animate-spin" /> generating…</span>
                        : ready
                          ? <>
                              <Tag tone="ok"><Check className="h-3 w-3" /> Ready</Tag>
                              {!m.privateNote && <button type="button" onClick={() => sel.lecture && onPreview(sel.lecture.id)} className="inline-flex items-center gap-1 text-[13px] font-semibold text-blue-600 hover:underline dark:text-blue-400"><Eye className="h-3.5 w-3.5" /> Preview</button>}
                            </>
                          : <Tag tone="warn">Missing</Tag>}
                      <button type="button" disabled={st === 'running'} onClick={() => void generate(m.workflow)}
                        className={cn('inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-[13px] font-semibold transition disabled:opacity-40',
                          ready ? 'text-slate-500 ring-1 ring-inset ring-slate-200 hover:bg-white dark:text-slate-300 dark:ring-slate-600 dark:hover:bg-slate-800'
                            : 'bg-slate-900 text-white shadow-sm hover:bg-slate-700 dark:bg-slate-100 dark:text-slate-900')}>
                        <WandSparkles className="h-3.5 w-3.5" /> {ready ? 'Regenerate' : st === 'failed' ? 'Retry' : 'Generate'}
                      </button>
                    </div>
                  );
                })}
              </div>

              {stageText && (
                <p className="mt-3 flex items-center gap-2 text-sm text-slate-500 dark:text-slate-400" aria-live="polite">
                  {Object.values(jobState).includes('running') && <LoaderCircle className="h-4 w-4 animate-spin text-blue-500" />}
                  {stageText}
                  {Object.values(jobState).includes('running') && (
                    <button type="button" onClick={stop} className="ml-2 inline-flex items-center gap-1 font-semibold text-red-600 hover:underline"><X className="h-3.5 w-3.5" /> Stop</button>
                  )}
                </p>
              )}

              <div className="mt-4 flex flex-wrap gap-2 border-t border-slate-100 pt-4 dark:border-slate-800">
                <button type="button" onClick={() => void generateMissing()} className="inline-flex items-center gap-2 rounded-xl bg-slate-900 px-4 py-2 text-sm font-semibold text-white shadow-sm transition hover:bg-slate-700 dark:bg-slate-100 dark:text-slate-900">
                  <Sparkles className="h-4 w-4 text-amber-400" /> Generate missing materials
                </button>
                <button type="button" disabled={!sel.lecture} onClick={() => sel.lecture && onPreview(sel.lecture.id)} className="inline-flex items-center gap-2 rounded-xl px-3 py-2 text-sm font-medium text-slate-600 ring-1 ring-inset ring-slate-200 transition hover:bg-slate-50 disabled:opacity-40 dark:text-slate-300 dark:ring-slate-700 dark:hover:bg-slate-800">
                  <Eye className="h-4 w-4" /> Preview as student
                </button>
                <span className="self-center text-[13px] text-slate-400">with <Tag tone="accent">{runnerId}</Tag> · keys & handouts never publish</span>
              </div>
            </>
          ) : <Empty>No lectures to show yet — use Build to create your first lecture.</Empty>}
        </Card>
      </div>
    </div>
  );
}
