'use client';
import { useEffect, useState } from 'react';
import { BookOpenCheck, Lock, RefreshCw, Rocket, ShieldAlert, Sparkles } from 'lucide-react';
import type { CourseDetail, PublishPlan, QualityData } from '@/lib/api';
import { api } from '@/lib/api';
import { Card, Empty, Field, IconTile, PageHead, ScoreBar, ScoreRing, SectionTitle, Tag, fieldCls, btnPrimary, btnGhost, cn } from './ui';

export function QualityView({
  courseCode, detail, quality, publish, onRescore, onAutofix, onPublish, onToast,
}: {
  courseCode: string;
  detail: CourseDetail | null;
  quality: QualityData | null;
  publish: PublishPlan | null;
  onRescore: () => void;
  onAutofix: () => void;
  onPublish: (lecture?: string) => void | Promise<void>;
  onToast: (msg: string, err?: boolean) => void;
}) {
  const [publishing, setPublishing] = useState(false);
  const [lectureId, setLectureId] = useState('');
  const [publishLecture, setPublishLecture] = useState('');
  const [scopePlan, setScopePlan] = useState<PublishPlan | null>(null);
  const [scopeLoading, setScopeLoading] = useState(false);
  const [citations, setCitations] = useState<Array<{ kind: string; citation: string; source: string; line: number }>>([]);
  const [indexed, setIndexed] = useState<Array<{ book: string; indexed: boolean }>>([]);
  const [citMsg, setCitMsg] = useState('');

  useEffect(() => { if (!lectureId && detail?.lectures[0]) setLectureId(detail.lectures[0].id); }, [detail, lectureId]);
  useEffect(() => { setPublishLecture(''); }, [courseCode]);

  // Live publish plan for the selected scope (whole course or one lecture).
  useEffect(() => {
    if (!courseCode) return;
    let live = true;
    setScopeLoading(true);
    const q = publishLecture ? `?lecture=${encodeURIComponent(publishLecture)}` : '';
    api<PublishPlan>(`/api/courses/${encodeURIComponent(courseCode)}/publish${q}`)
      .then((d) => { if (live) setScopePlan(d); })
      .catch(() => { if (live) setScopePlan(publishLecture ? null : publish); })
      .finally(() => { if (live) setScopeLoading(false); });
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [courseCode, publishLecture, publish]);

  useEffect(() => {
    if (!lectureId || !courseCode) return;
    let live = true;
    setCitMsg('Extracting citations…');
    api(`/api/courses/${encodeURIComponent(courseCode)}/lectures/${encodeURIComponent(lectureId)}/citations`)
      .then((d: any) => { if (!live) return; setCitations(d.citations || []); setIndexed(d.indexedBooks || []); setCitMsg(''); })
      .catch((e) => { if (live) setCitMsg(e instanceof Error ? e.message : 'failed'); });
    return () => { live = false; };
  }, [courseCode, lectureId]);

  const overall = quality?.overall ?? null;
  const dims = Object.entries(quality?.dimensions || {});
  const pass = quality?.pass === true;
  const activePlan = scopeLoading ? null : (scopePlan || (publishLecture ? null : publish));
  const selectedLecture = publishLecture ? (detail?.lectures || []).find((l) => l.id === publishLecture) : null;

  return (
    <div className="animate-fade-up space-y-4">
      <PageHead eyebrow="Step 4 of 4 · Publish" title="Quality gate & student files" sub="Any current review below 80 blocks its scope. Unscored lectures can still be published after manual review." />

      {/* Quality gate hero */}
      <Card className="overflow-hidden !p-0">
        <div className="relative border-b border-stone-900/[0.07] bg-gradient-to-br from-amber-50/70 via-white/40 to-emerald-50/50 px-5 py-5 dark:border-white/[0.06] dark:from-amber-500/[0.06] dark:via-transparent dark:to-emerald-500/[0.05]">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="flex items-start gap-3">
              <IconTile tone="amber"><Sparkles className="h-5 w-5" /></IconTile>
              <div>
                <h2 className="font-serif text-[1.15rem] font-semibold tracking-tight text-slate-900 dark:text-white">Quality gate · ≥80/100</h2>
                <p className="mt-0.5 max-w-md text-[12.5px] leading-relaxed text-slate-500 dark:text-slate-400">Parsed from <code className="font-mono text-[11.5px]">quality_reports/</code>. Fix below-gate work first, then publish.</p>
              </div>
            </div>
            <div className="flex gap-2">
              <button type="button" onClick={onRescore} className={btnGhost}><RefreshCw className="h-4 w-4" /> Re-scan</button>
              <button type="button" onClick={onAutofix} className={btnPrimary}><Sparkles className="h-4 w-4 text-amber-300 dark:text-amber-600" /> Auto-Fix Below-80</button>
            </div>
          </div>
        </div>

        <div className="px-5 py-5">
          {!quality ? <p className="text-sm text-slate-400">Loading quality reports…</p> : (
            <>
              <div className="flex flex-wrap items-center gap-6">
                <ScoreRing score={overall} />
                <div className="min-w-56 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <Tag tone={overall === null ? 'mut' : pass ? 'ok' : 'warn'}>
                      {overall === null ? 'unscored' : pass ? 'All scored reviews pass' : 'Review required'}
                    </Tag>
                    {overall !== null && <span className="text-[12.5px] text-slate-400">{overall >= 80 ? `Course average · ${overall}/100` : `${80 - overall} points to the gate`}</span>}
                  </div>
                  <div className="mt-3 flex items-center gap-3">
                    <ScoreBar score={overall} />
                    <span className="font-mono text-[12px] tabular-nums text-slate-500 dark:text-slate-400">{overall ?? '—'}/100</span>
                  </div>
                  {quality.belowGate.length > 0 ? (
                    <ul className="mt-3 space-y-1.5 text-[12.5px] text-amber-800 dark:text-amber-300">
                      {quality.belowGate.map((r) => (
                        <li key={r.file} className="flex items-start gap-2 rounded-xl bg-amber-50/80 px-3 py-1.5 ring-1 ring-inset ring-amber-600/15 dark:bg-amber-500/[0.07] dark:ring-amber-400/15">
                          <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                          <span className="min-w-0"><code className="font-mono text-[11.5px]">{r.file}</code> — {r.score}/100 ({r.dimension})</span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="mt-3 text-[12.5px] text-slate-400">{dims.length > 0 ? 'No reports below the gate.' : 'No scored dimension reports yet — run Auto-Fix to review and score this course.'}</p>
                  )}
                </div>
              </div>

              {dims.length > 0 && (
                <div className="mt-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
                  {dims.map(([d, v]) => (
                    <div key={d} className="rounded-2xl bg-white/70 p-3.5 ring-1 ring-inset ring-stone-900/[0.075] transition-all duration-200 hover:-translate-y-0.5 hover:shadow-[0_14px_30px_-20px_rgba(15,23,42,0.3)] dark:bg-white/[0.03] dark:ring-white/10">
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate text-[10.5px] font-semibold uppercase tracking-[0.11em] text-slate-400">{d}</span>
                        <Tag tone={v.pass ? 'ok' : 'warn'}>{v.pass ? 'pass' : 'below'}</Tag>
                      </div>
                      <div className="mt-1.5 flex items-baseline gap-1.5">
                        <span className="font-serif text-[1.7rem] font-semibold leading-none text-slate-900 dark:text-white">{v.score}</span>
                        <span className="text-[12px] font-medium text-slate-400">/100</span>
                      </div>
                      <div className="mt-2.5"><ScoreBar score={v.score} /></div>
                      <div className="mt-1.5 truncate font-mono text-[10.5px] text-slate-400" title={v.file}>{v.file}</div>
                    </div>
                  ))}
                </div>
              )}
            </>
          )}
        </div>
      </Card>

      {/* Citation grounding */}
      <Card>
        <div className="flex items-start gap-3">
          <IconTile tone="slate"><BookOpenCheck className="h-4.5 w-4.5" /></IconTile>
          <div className="min-w-0 flex-1">
            <SectionTitle sub="Every cited page extracted from the lecture's slides and notes. Check each claim against the indexed source before you publish.">Textbook citation grounding</SectionTitle>
            <div className="max-w-xs">
              <Field label="Lecture">
                <select value={lectureId} onChange={(e) => setLectureId(e.target.value)} className={fieldCls}>
                  {(detail?.lectures || []).map((l) => <option key={l.id} value={l.id}>{l.number} — {l.title}</option>)}
                </select>
              </Field>
            </div>
            {indexed.length > 0 && (
              <div className="mb-3 flex flex-wrap gap-1.5">
                {indexed.map((b) => <Tag key={b.book} tone={b.indexed ? 'ok' : 'warn'}>{b.book} {b.indexed ? 'indexed ✓' : 'not indexed'}</Tag>)}
              </div>
            )}
            {citMsg && <p className="text-sm text-slate-400">{citMsg}</p>}
            {!citMsg && citations.length === 0 && <Empty>No textbook page citations found in this lecture&rsquo;s slides/notes sources.</Empty>}
            <ul className="space-y-1.5">
              {citations.map((c, i) => (
                <li key={i} className="flex flex-wrap items-baseline gap-x-2 rounded-xl bg-white/70 px-3 py-2 text-sm ring-1 ring-inset ring-stone-900/[0.075] transition-colors hover:bg-white dark:bg-white/[0.03] dark:ring-white/10 dark:hover:bg-white/[0.05]">
                  <span className="rounded-full bg-indigo-50 px-2 py-0.5 text-[9.5px] font-bold uppercase tracking-wider text-indigo-700 ring-1 ring-inset ring-indigo-600/15 dark:bg-indigo-500/10 dark:text-indigo-300 dark:ring-indigo-400/20">{c.kind}</span>
                  <span className="font-medium text-slate-800 dark:text-slate-100">{c.citation}</span>
                  <span className="ml-auto font-mono text-[11px] text-slate-400">{c.source}:{c.line}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </Card>

      {/* Safe publish */}
      <Card>
        <div className="flex items-start gap-3">
          <IconTile tone="indigo"><Rocket className="h-4.5 w-4.5" /></IconTile>
          <div className="min-w-0 flex-1">
            <SectionTitle sub="Student files copy to docs/. Keys, solutions, lab references and handouts are locked out — always.">Safe student publish</SectionTitle>
            <div className="mb-4 flex flex-wrap items-end gap-3">
              <div className="min-w-[230px] flex-1 sm:max-w-xs">
                <Field label="Publish scope">
                  <select disabled={publishing} value={publishLecture} onChange={(e) => setPublishLecture(e.target.value)} className={fieldCls} aria-label="Publish scope">
                    <option value="">Whole course — all lectures</option>
                    {(detail?.lectures || []).map((l) => (
                      <option key={l.id} value={l.id}>
                        Lecture {l.number} — {l.title}{l.qualityScore != null ? ` (${l.qualityScore}/100)` : ''}
                      </option>
                    ))}
                  </select>
                </Field>
              </div>
              <p className="max-w-md pb-3 text-[12px] leading-relaxed text-slate-400">
                {publishLecture
                  ? `Publishes only Lecture ${selectedLecture?.number || ''}${selectedLecture?.title ? ` — ${selectedLecture.title}` : ''}'s student-safe files to docs/ and refreshes the course page. Other lectures stay untouched.`
                  : 'Publishes every lecture\'s student-safe files to docs/. Choose a single lecture above to publish lecture-wise instead.'}
              </p>
            </div>
            <div aria-live="polite" className="mb-3 space-y-2 text-[13px]">
              {activePlan && activePlan.review.blockers.length > 0 && (
                <div className="rounded-xl bg-red-50 p-3 text-red-900 dark:bg-red-950/40 dark:text-red-200">
                  <strong>Publishing blocked</strong> · Resolve these reviews and re-scan, or choose a passing lecture.
                  {activePlan.review.blockers.map(r => <p key={r.file} className="break-all">{r.score}/100 · {r.file}</p>)}
                </div>
              )}
              {activePlan && activePlan.review.unscored.length > 0 && (
                <details className="rounded-xl bg-amber-50 p-3 text-amber-900 dark:bg-amber-950/40 dark:text-amber-200">
                  <summary className="cursor-pointer font-medium">No matching score for {activePlan.review.unscored.length} lecture(s). Review manually before publishing.</summary>
                  <p className="mt-1 break-words">{activePlan.review.unscored.join(' · ')}</p>
                </details>
              )}
            </div>
            <div className="grid gap-3 md:grid-cols-2">
              <div className="rounded-2xl bg-gradient-to-b from-emerald-50/70 to-white/60 p-3.5 ring-1 ring-inset ring-emerald-600/15 dark:from-emerald-500/[0.06] dark:to-transparent dark:ring-emerald-400/15">
                <h3 className="mb-2 flex items-center gap-1.5 text-[12.5px] font-semibold text-emerald-800 dark:text-emerald-300"><Rocket className="h-3.5 w-3.5" /> Student-safe → docs/ {publishLecture && <Tag tone="ok">Lecture {selectedLecture?.number || ''}</Tag>}</h3>
                {scopeLoading ? <p className="text-[12.5px] text-slate-400">Building publish plan…</p>
                  : activePlan && activePlan.planned.length > 0 ? (
                    <ul className="max-h-56 space-y-1 overflow-auto pr-1 font-mono text-[11px] leading-relaxed text-slate-500 dark:text-slate-400">
                      {activePlan.planned.map((p) => <li key={p.src} className="truncate" title={`${p.src} → ${p.dest}`}>✓ {p.src} <span className="text-slate-300 dark:text-slate-600">→</span> {p.dest}</li>)}
                    </ul>
                  ) : <p className="text-[12.5px] text-slate-400">No student files ready{publishLecture ? ' for this lecture' : ''} yet.</p>}
              </div>
              <div className="rounded-2xl bg-gradient-to-b from-amber-50/70 to-white/60 p-3.5 ring-1 ring-inset ring-amber-600/15 dark:from-amber-500/[0.06] dark:to-transparent dark:ring-amber-400/15">
                <h3 className="mb-2 flex items-center gap-1.5 text-[12.5px] font-semibold text-amber-800 dark:text-amber-300"><Lock className="h-3.5 w-3.5" /> Private instructor files — never copied</h3>
                {scopeLoading ? <p className="text-[12.5px] text-slate-400">Checking private files…</p>
                  : activePlan && activePlan.privateFiles.length > 0 ? (
                    <ul className="max-h-56 space-y-1 overflow-auto pr-1 font-mono text-[11px] leading-relaxed text-slate-500 dark:text-slate-400">
                      {activePlan.privateFiles.map((p) => <li key={p.path} className="truncate" title={`${p.path} — ${p.reason}`}>🔒 {p.path} <span className="font-sans text-[11px]">· {p.reason}</span></li>)}
                    </ul>
                  ) : <p className="text-[12.5px] text-slate-400">No private files detected{publishLecture ? ' for this lecture' : ' for this course'}.</p>}
              </div>
            </div>
            <div className="mt-4 flex flex-wrap items-center gap-3">
              <button type="button" disabled={publishing || !activePlan?.planned.length || activePlan.review.blockers.length > 0} onClick={async () => { setPublishing(true); try { await onPublish(publishLecture || undefined); } finally { setPublishing(false); } }} className={cn(btnPrimary, "disabled:opacity-50 disabled:cursor-not-allowed")}>
                <Rocket className="h-4 w-4 text-amber-300 dark:text-amber-600" />
                {publishing ? 'Preparing files…' : publishLecture ? `Prepare lecture ${selectedLecture?.number || ''} locally` : 'Prepare course locally'}
              </button>
              <span className="max-w-md text-[12px] leading-relaxed text-slate-400">Copies the reviewed files to the local docs/ folder. To put them online, open Settings → GitHub Pages.</span>
            </div>
          </div>
        </div>
      </Card>
    </div>
  );
}
