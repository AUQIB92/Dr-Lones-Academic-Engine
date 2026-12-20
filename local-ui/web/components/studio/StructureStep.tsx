'use client';
import { useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowLeft, ArrowRight, BookOpen, Check, CircleCheck, Minus, NotebookPen, Plus, Sparkles, Trash2, WandSparkles,
} from 'lucide-react';
import type { CourseDetail, LectureSchedule as LectureScheduleData, ScheduledLecture } from '@/lib/api';
import { Card, Field, StepIntro, Tag, btnGhost, btnPrimary, cn, fieldCls } from '@/components/ui';
import { JobProgress, useJobRunner } from './JobProgress';

interface UnitDraft { unit: string; weeks: number; topics: number; lectures: number }
const UNIT_MARKER = /unit[\s-]*(iv|i{1,3}|[1-9])\b/i;

function clip(s: string, n = 44) {
  const t = s.replace(/\s+/g, ' ').trim();
  return t.length > n ? `${t.slice(0, n - 1)}…` : t;
}

/**
 * Candidate units from the syllabus:
 *  - original repo syllabi: one Weekly-schedule table with "Unit-I review" rows closing each unit
 *  - uploaded syllabi: one `## Unit` section per unit (buildRepoSyllabusMarkdown)
 */
export function deriveUnits(detail: CourseDetail, perWeek: number): UnitDraft[] {
  const sections = (detail.syllabus?.sections || []).filter((s) => s.rows?.length);
  const usable = sections.filter((s) => !/lab|rubric|assessment|polic|course description|prerequisit|objective|clo|outcome/i.test(s.heading));
  const weekly = usable.find((s) => /weekly schedule|week[- ]by[- ]week|schedule/i.test(s.heading));

  if (weekly) {
    const rows = weekly.rows;
    const segments: UnitDraft[] = [];
    // Bold lecture markers like **L01** in the schedule cells (refined syllabi).
    const markerCount = (seg: { topic: string }[]) => seg.reduce((n, r) => n + ((r.topic.match(/\*\*L\d{1,2}\*\*/g) || []).length), 0);
    const lecturesFor = (seg: { topic: string }[]) => {
      const marked = markerCount(seg);
      return Math.max(1, marked > 0 ? marked : seg.length * perWeek);
    };
    let segStart = 0;
    rows.forEach((r, i) => {
      const text = `${r.label} ${r.topic} ${r.rest.join(' ')}`;
      const m = text.match(UNIT_MARKER);
      const closesUnit = m && /(review|test|conclusion)/i.test(text);
      if (closesUnit && i + 1 > segStart) {
        const seg = rows.slice(segStart, i + 1);
        const roman = m[1].toUpperCase();
        segments.push({
          unit: `Unit ${roman} — ${clip(seg[0].topic)}`,
          weeks: seg.length, topics: seg.length, lectures: lecturesFor(seg),
        });
        segStart = i + 1;
      }
    });
    if (segStart < rows.length) {
      const seg = rows.slice(segStart);
      const label = segments.length === 0
        ? `Full course — weeks 1–${rows.length}`
        : `Unit ${['I', 'II', 'III', 'IV', 'V', 'VI'][segments.length] || segments.length + 1} — ${clip(seg[0].topic)}`;
      segments.push({ unit: label, weeks: seg.length, topics: seg.length, lectures: lecturesFor(seg) });
    }
    if (segments.length) return segments;
  }

  if (usable.length >= 1) {
    return usable.map((sec, i) => ({
      unit: sec.heading.replace(/^unit\s+[ivx\d]+\s*[:.-]?\s*/i, '').trim() || `Unit ${i + 1}`,
      weeks: Math.max(1, Math.ceil(sec.rows.length / Math.max(1, perWeek))),
      topics: sec.rows.length,
      lectures: Math.max(1, sec.rows.length),
    }));
  }

  if (detail.lectures.length) {
    return [{
      unit: 'Course', weeks: Math.max(1, Math.ceil(detail.lectures.length / Math.max(1, perWeek))),
      topics: detail.lectures.length, lectures: detail.lectures.length,
    }];
  }
  return [];
}


export function StructureStep({
  detail, schedule, scheduleReady, runnerId, model, variant, onToast, onRefresh, onReloadSchedule, onBuildLecture, onBack, onNext,
}: {
  detail: CourseDetail;
  schedule: LectureScheduleData | null;
  scheduleReady: boolean;
  runnerId: string;
  model?: string;
  variant?: string;
  onToast: (msg: string, err?: boolean) => void;
  onRefresh: () => void;
  onReloadSchedule: () => Promise<LectureScheduleData | null>;
  onBuildLecture: (lecture: ScheduledLecture & { unit: string }) => void;
  onBack: () => void;
  onNext: () => void;
}) {
  const job = useJobRunner({ runnerId, courseCode: detail.code, model, variant });
  const [editing, setEditing] = useState(!schedule?.exists);
  const [units, setUnits] = useState<UnitDraft[]>([]);
  const [perWeek, setPerWeek] = useState(3);
  const [textbook, setTextbook] = useState('');
  const [alignment, setAlignment] = useState('Institution syllabus');
  const initKey = useRef('');

  useEffect(() => { setTextbook(detail.sources?.supporting_books?.[0] || ''); }, [detail.code, detail.sources]);

  useEffect(() => {
    if (!scheduleReady) return;
    const key = `${detail.code}:${schedule?.exists ? 'exists' : 'none'}`;
    if (initKey.current === key) return;
    initKey.current = key;
    if (schedule?.exists && schedule.units.length) {
      setUnits(schedule.units.map((u) => ({
        unit: u.unit, weeks: Math.max(1, Math.ceil(u.lectures.length / Math.max(1, perWeek))),
        topics: u.lectures.length, lectures: u.lectures.length,
      })));
      setEditing(false);
    } else {
      setUnits(deriveUnits(detail, perWeek));
      setEditing(true);
    }
  }, [detail, schedule, scheduleReady, perWeek]);

  const total = units.reduce((s, u) => s + (Number(u.lectures) || 0), 0);
  const totalWeeks = perWeek > 0 ? Math.ceil(total / perWeek) : 0;
  const setLectureCount = (i: number, v: number) => setUnits((us) => us.map((u, j) => (j === i ? { ...u, lectures: Math.max(0, Math.min(60, Math.floor(v) || 0)) } : u)));
  const autofill = () => setUnits((us) => us.map((u) => ({ ...u, lectures: Math.max(1, u.weeks * perWeek) })));

  const redraft = () => {
    if (schedule?.exists && schedule.units.length) {
      setUnits(schedule.units.map((u) => ({
        unit: u.unit, weeks: Math.max(1, Math.ceil(u.lectures.length / Math.max(1, perWeek))),
        topics: u.lectures.length, lectures: u.lectures.length,
      })));
    } else if (!units.length) {
      setUnits(deriveUnits(detail, perWeek));
    }
    setEditing(true);
  };

  const draft = async () => {
    const allocation = units.filter((u) => u.unit.trim() && u.lectures > 0).map((u) => ({ unit: u.unit.trim(), lectures: u.lectures }));
    if (!allocation.length) { onToast('Add at least one unit with one or more lectures.', true); return; }
    const n = allocation.reduce((s, a) => s + a.lectures, 0);
    const weeks = perWeek > 0 ? String(Math.ceil(n / perWeek)) : '';
    const ok = await job.run({
      kind: 'workflow', workflow: 'lecture-schedule',
      options: {
        allocation: JSON.stringify(allocation), perWeek: String(perWeek), weeks,
        textbook: textbook.trim(), examAlignment: alignment,
      },
      label: 'Structuring the course with AI — drafting the lecture schedule',
    });
    if (ok) {
      onToast(`Lecture schedule drafted — ${n} lectures across ${allocation.length} units.`);
      await onReloadSchedule();
      onRefresh();
      setEditing(false);
    } else {
      onToast('Could not draft the schedule — check that an AI runner is available (Doctor).', true);
    }
  };

  const hasSchedule = Boolean(schedule?.exists && schedule.units.length);

  const downloadIcs = () => {
    const now = new Date();
    const nextMon = new Date(now);
    nextMon.setDate(now.getDate() + ((8 - now.getDay()) % 7 || 7));
    const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
    const start = window.prompt('First lecture date (YYYY-MM-DD):', iso(nextMon));
    if (!start) return;
    const days = window.prompt('Lecture weekdays — ISO numbers, Mon=1 … Sun=7 (e.g. 1,3,5 for Mon/Wed/Fri):', '1,3,5');
    if (!days) return;
    const time = window.prompt('Start time (HH:MM, 24-hour):', '09:00');
    if (!time) return;
    const mins = window.prompt('Duration in minutes:', '60');
    if (!mins) return;
    const url = `/api/courses/${encodeURIComponent(detail.code)}/schedule.ics?start=${encodeURIComponent(start.trim())}&days=${encodeURIComponent(days.trim())}&time=${encodeURIComponent(time.trim())}&mins=${encodeURIComponent(mins.trim())}`;
    window.location.href = url;
  };
  const totalBuilt = useMemo(() => (schedule?.units || []).reduce((s, u) => s + u.lectures.filter((l) => l.builtLectureId).length, 0), [schedule]);

  if (!detail.hasSyllabus) {
    return (
      <div className="animate-fade-up space-y-4">
        <StepIntro n={2} title="Structure the course" sub="Structure comes from your syllabus — upload one first and the units appear here." />
        <Card className="text-center">
          <p className="text-sm text-slate-500 dark:text-slate-400">No syllabus on file for {detail.code} yet.</p>
          <button type="button" onClick={onBack} className={cn(btnPrimary, 'mt-3')}><ArrowLeft className="h-4 w-4" /> Go to Step 1 — Syllabus</button>
        </Card>
      </div>
    );
  }

  return (
    <div className="animate-fade-up space-y-4">
      <StepIntro
        n={2}
        title="Structure the course"
        sub="Turn the syllabus into a teachable sequence: tell the AI how many lectures each unit gets. It drafts titles, subtopics, textbook readings and deliverables — preserving every official topic."
      />

      {!scheduleReady && <Card><p className="text-sm text-slate-600 dark:text-slate-400">Loading your structure…</p></Card>}

      {/* Redraft / builder */}
      {scheduleReady && (editing || !hasSchedule) && (
        <Card>
          <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
            <div>
              <p className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.12em] text-amber-700 dark:text-amber-400">
                <WandSparkles className="h-4 w-4" /> How many lectures per unit?
              </p>
              <p className="mt-1 text-[13px] text-slate-500 dark:text-slate-400">
                Units derived from your syllabus — rename them, set each count, and the AI stays inside exactly those numbers.
              </p>
            </div>
            {hasSchedule && (
              <>
                <button type="button" onClick={() => setEditing(false)} disabled={job.state.running} className={cn(btnGhost, 'text-xs')}>
                  Keep current schedule
                </button>
                <button type="button" onClick={downloadIcs} className={cn(btnGhost, 'text-xs')}
                  title="Download this schedule as a calendar (.ics) — pick your first date and lecture weekdays">
                  Calendar (.ics)
                </button>
              </>
            )}
          </div>

          {units.length === 0 ? (
            <p className="rounded-2xl border border-dashed border-stone-300 px-4 py-5 text-center text-sm text-slate-500 dark:border-slate-600 dark:text-slate-400">
              No schedule rows found in {detail.code}&apos;s syllabus yet. Go back to Step 1 and upload a syllabus that lists units and topics.
            </p>
          ) : (
            <>
              <div className="space-y-2">
                {units.map((u, i) => (
                  <div key={i} className="flex flex-wrap items-center gap-2 rounded-2xl bg-white/70 p-2.5 ring-1 ring-inset ring-stone-900/[0.075] transition-all duration-150 hover:bg-white hover:shadow-[0_12px_26px_-22px_rgba(15,23,42,0.3)] dark:bg-white/[0.03] dark:ring-white/10 dark:hover:bg-white/[0.05]">
                    <input
                      value={u.unit}
                      onChange={(e) => setUnits((us) => us.map((x, j) => (j === i ? { ...x, unit: e.target.value } : x)))}
                      aria-label={`Unit ${i + 1} name`}
                      className="min-w-44 flex-1 rounded-xl bg-white/80 px-3 py-1.5 text-sm font-semibold text-slate-900 ring-1 ring-inset ring-stone-900/[0.075] outline-none transition focus:ring-2 focus:ring-amber-500/70 dark:bg-white/[0.04] dark:text-white dark:ring-white/10"
                    />
                    <span className="text-xs text-slate-600 dark:text-slate-400">{u.topics} topic{u.topics === 1 ? '' : 's'} · ~{u.weeks} wk</span>
                    <span className="ml-auto inline-flex items-center gap-1">
                      <button type="button" aria-label={`Fewer lectures for ${u.unit}`} onClick={() => setLectureCount(i, u.lectures - 1)} disabled={u.lectures <= 1}
                        className="grid h-8 w-8 place-items-center rounded-lg text-slate-600 ring-1 ring-inset ring-stone-900/10 transition hover:bg-white disabled:opacity-40 dark:text-slate-300 dark:ring-slate-700 dark:hover:bg-slate-800">
                        <Minus className="h-4 w-4" />
                      </button>
                      <input type="number" min={1} max={60} value={u.lectures} onChange={(e) => setLectureCount(i, Number(e.target.value))}
                        aria-label={`Lectures in ${u.unit}`}
                        className="w-14 rounded-lg bg-white/80 px-2 py-1 text-center text-sm font-bold tabular-nums text-slate-900 ring-1 ring-inset ring-stone-900/[0.075] outline-none transition focus:ring-2 focus:ring-amber-500/70 dark:bg-white/[0.04] dark:text-white dark:ring-white/10" />
                      <span className="text-xs text-slate-600 dark:text-slate-400">lectures</span>
                      <button type="button" aria-label={`More lectures for ${u.unit}`} onClick={() => setLectureCount(i, u.lectures + 1)}
                        className="grid h-8 w-8 place-items-center rounded-lg text-slate-600 ring-1 ring-inset ring-stone-900/10 transition hover:bg-white dark:text-slate-300 dark:ring-slate-700 dark:hover:bg-slate-800">
                        <Plus className="h-4 w-4" />
                      </button>
                      <button type="button" aria-label={`Remove ${u.unit}`} onClick={() => setUnits((us) => us.filter((_, j) => j !== i))} disabled={units.length <= 1}
                        className="grid h-8 w-8 place-items-center rounded-lg text-red-500 transition hover:bg-red-50 disabled:opacity-30 dark:hover:bg-red-950/40">
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </span>
                  </div>
                ))}
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
                <button type="button" onClick={() => setUnits((us) => [...us, { unit: `Unit ${['I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII'][us.length] || us.length + 1}`, weeks: 2, topics: 0, lectures: Math.max(1, 2 * perWeek) }])} className={cn(btnGhost, 'px-3 py-1.5 text-xs')}>
                  <Plus className="h-3.5 w-3.5" /> Add unit
                </button>
                <button type="button" onClick={autofill} className={cn(btnGhost, 'px-3 py-1.5 text-xs')}>Auto-fill from weeks × per-week</button>
              </div>

              <div className="mt-4 grid gap-x-3 sm:grid-cols-3">
                <Field label="Lectures per week">
                  <select value={perWeek} onChange={(e) => setPerWeek(Number(e.target.value))} className={fieldCls}>
                    {[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n} / week</option>)}
                  </select>
                </Field>
                <Field label="Textbook(s)">
                  <input value={textbook} onChange={(e) => setTextbook(e.target.value)} placeholder="Indexed books in supporting_books/" className={fieldCls} list={`books-${detail.code}`} />
                  <datalist id={`books-${detail.code}`}>
                    {(detail.sources?.supporting_books || []).map((b) => <option key={b} value={b} />)}
                  </datalist>
                </Field>
                <Field label="Exam alignment">
                  <select value={alignment} onChange={(e) => setAlignment(e.target.value)} className={fieldCls}>
                    <option>Institution syllabus</option><option>Standardised exam</option><option>Professional certification</option><option>General / other</option>
                  </select>
                </Field>
              </div>

              <div className="mt-4 flex flex-wrap items-center gap-3">
                <button type="button" onClick={() => void draft()} disabled={job.state.running || total < 1} className={cn(btnPrimary, 'px-5 py-2.5')}>
                  <Sparkles className="h-4 w-4 text-amber-400" /> {hasSchedule ? 'Redraft structure with AI' : 'Structure my course with AI'}
                </button>
                <span className="text-sm text-slate-500 dark:text-slate-400">
                  <strong className="text-slate-900 dark:text-white">{total} lectures</strong> · ≈{totalWeeks} weeks at {perWeek}/week
                </span>
              </div>
              <p className="mt-2 text-[12px] text-slate-600 dark:text-slate-400">
                Runs the <code className="font-mono text-[11.5px]">/lecture-schedule</code> skill internally: reads <code className="font-mono text-[11.5px]">syllabi/{detail.code}.md</code>, keeps every official topic, sequences prerequisite-first and cites indexed textbook pages.
              </p>
            </>
          )}
          <JobProgress job={job} className="mt-4" />
        </Card>
      )}

      {/* Drafted schedule timeline */}
      {scheduleReady && hasSchedule && !editing && schedule && (
        <Card>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <p className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.12em] text-emerald-700 dark:text-emerald-400">
                <CircleCheck className="h-4 w-4" /> Structure ready
              </p>
              <h3 className="mt-1 font-serif text-lg font-semibold text-slate-900 dark:text-white">Lecture schedule</h3>
              <p className="mt-0.5 text-[13px] text-slate-500 dark:text-slate-400">
                {schedule.total} lectures · {schedule.units.length} units · <span className="font-mono text-[11.5px] text-slate-600 dark:text-slate-400">{schedule.path}</span>
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              <button type="button" onClick={redraft} className={btnGhost}><WandSparkles className="h-4 w-4 text-amber-600" /> Redraft structure</button>
              <button type="button" onClick={onNext} className={btnPrimary}>Next: build materials <ArrowRight className="h-4 w-4" /></button>
            </div>
          </div>

          <div className="mt-4 flex items-center gap-2 text-[12.5px] text-slate-500 dark:text-slate-400">
            <span className="h-1.5 w-36 overflow-hidden rounded-full bg-stone-200 dark:bg-slate-700">
              <span className="block h-full rounded-full bg-emerald-500 transition-all duration-500" style={{ width: `${schedule.total ? (totalBuilt / schedule.total) * 100 : 0}%` }} />
            </span>
            {totalBuilt}/{schedule.total} lectures already have materials
          </div>

          <div className="mt-5 space-y-6">
            {schedule.units.map((u, ui) => {
              const builtCount = u.lectures.filter((l) => l.builtLectureId).length;
              return (
                <section key={ui} aria-label={u.unit}>
                  <div className="mb-2 flex flex-wrap items-baseline gap-2">
                    <h3 className="font-serif text-[1.05rem] font-semibold text-slate-900 dark:text-white">{u.unit}</h3>
                    <Tag tone="accent">{u.lectures.length} lectures</Tag>
                    <span className="text-xs text-slate-600 dark:text-slate-400">{builtCount} built</span>
                  </div>
                  <ol className="relative ml-4 space-y-1.5 border-l-2 border-stone-900/10 pl-5 dark:border-slate-700">
                    {u.lectures.map((l) => (
                      <li key={l.number} className="group relative rounded-2xl px-3 py-2.5 ring-1 ring-transparent transition hover:bg-stone-50 hover:ring-stone-200 dark:hover:bg-slate-800/70 dark:hover:ring-slate-700">
                        <span className={cn(
                          'absolute -left-[29px] top-3 grid h-6 w-6 place-items-center rounded-full font-mono text-[11px] font-bold ring-2 ring-white dark:ring-slate-900',
                          l.builtLectureId ? 'bg-emerald-500 text-white' : 'bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900',
                        )}>{l.builtLectureId ? <Check className="h-3.5 w-3.5" strokeWidth={3} /> : String(l.number).padStart(2, '0')}</span>
                        <div className="flex flex-wrap items-start gap-2">
                          <div className="min-w-0 flex-1">
                            <p className="font-serif text-[0.98rem] font-semibold leading-snug text-slate-900 dark:text-white">{l.title}</p>
                            {l.subtopics && <p className="mt-0.5 text-[13px] leading-relaxed text-slate-500 dark:text-slate-400">{l.subtopics}</p>}
                            <p className="mt-1.5 flex flex-wrap gap-1.5">
                              {l.readings && l.readings !== '—' && <Tag tone="mut"><BookOpen className="h-3 w-3" /> {l.readings}</Tag>}
                              {l.deliverable && l.deliverable !== '—' && <Tag tone="accent"><NotebookPen className="h-3 w-3" /> {l.deliverable}</Tag>}
                            </p>
                          </div>
                          <button type="button" onClick={() => onBuildLecture({ ...l, unit: u.unit })}
                            className="inline-flex shrink-0 items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-semibold text-slate-700 ring-1 ring-inset ring-stone-900/10 transition hover:bg-slate-900 hover:text-white hover:ring-slate-900 dark:text-slate-200 dark:ring-slate-700 dark:hover:bg-slate-100 dark:hover:text-slate-900">
                            {l.builtLectureId ? 'Open materials' : 'Build materials'} <ArrowRight className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </li>
                    ))}
                  </ol>
                </section>
              );
            })}
          </div>

          {schedule.notes.length > 0 && (
            <details className="mt-5 rounded-2xl bg-amber-50/70 px-4 py-3 ring-1 ring-inset ring-amber-600/15 dark:bg-amber-950/20">
              <summary className="cursor-pointer text-sm font-semibold text-amber-900 dark:text-amber-200">Sequencing notes from the AI</summary>
              <ul className="mt-2 space-y-1">
                {schedule.notes.map((n, i) => (
                  <li key={i} className="flex gap-2 text-[13px] leading-relaxed text-amber-900/90 dark:text-amber-200/90">
                    <CircleCheck className="mt-0.5 h-3.5 w-3.5 shrink-0" /> {n}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </Card>
      )}

      <div className="flex flex-wrap justify-between gap-2">
        <button type="button" onClick={onBack} className={btnGhost}><ArrowLeft className="h-4 w-4" /> Syllabus</button>
        {hasSchedule && !editing && (
          <button type="button" onClick={onNext} className={btnPrimary}>Continue to materials <ArrowRight className="h-4 w-4" /></button>
        )}
      </div>
    </div>
  );
}
