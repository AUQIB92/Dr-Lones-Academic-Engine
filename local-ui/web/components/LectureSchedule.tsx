'use client';
import { useEffect, useMemo, useState } from 'react';
import {
  CalendarRange, BookOpen, Check, CircleCheck, Eye, Minus, NotebookPen, PenLine, Plus, Sparkles, Trash2, WandSparkles,
} from 'lucide-react';
import type { CourseDetail, LectureSchedule as LectureScheduleData, SyllabusDraftOpts } from '@/lib/api';
import { api } from '@/lib/api';
import { Card, Field, SectionTitle, Tag, fieldCls, btnPrimary, btnGhost, cn } from './ui';
// header band below is intentionally slim/flat to match the simple design system

/* ------------------------------------------------------------------ */
/* Derive candidate units from the syllabus the instructor already has */
/* ------------------------------------------------------------------ */

interface UnitDraft { unit: string; weeks: number; topics: number; lectures: number }

const UNIT_MARKER = /unit[\s-]*(iv|i{1,3}|[1-9])\b/i;

function clip(s: string, n = 42) {
  const t = s.replace(/\s+/g, ' ').trim();
  return t.length > n ? `${t.slice(0, n - 1)}…` : t;
}

/**
 * Units for the "how many lectures?" step. Real syllabi usually have ONE
 * Weekly-schedule table with unit-review rows closing each unit (Unit-I
 * review in week 3, Unit-II in week 7, …) — segment there. If the syllabus
 * instead has per-unit sections, use those. Labels stay editable in the UI.
 */
function deriveUnits(detail: CourseDetail, perWeek: number): UnitDraft[] {
  const sections = (detail.syllabus?.sections || []).filter((s) => s.rows?.length);
  const usable = sections.filter((s) => !/lab|rubric|assessment|polic/i.test(s.heading));
  const weekly = usable.find((s) => /weekly schedule/i.test(s.heading)) || usable[0];
  if (!weekly) return [];
  const rows = weekly.rows;

  const segments: UnitDraft[] = [];
  let segStart = 0;
  rows.forEach((r, i) => {
    const text = `${r.label} ${r.topic} ${r.rest.join(' ')}`;
    const m = text.match(UNIT_MARKER);
    const closesUnit = m && /(review|test|conclusion)/i.test(text);
    if (closesUnit && i + 1 > segStart) {
      const seg = rows.slice(segStart, i + 1);
      const roman = m[1].toUpperCase();
      segments.push({
        unit: `Unit ${roman} — ${clip(seg[0].topic, 44)}`,
        weeks: seg.length,
        topics: seg.length,
        lectures: Math.max(1, seg.length * perWeek),
      });
      segStart = i + 1;
    }
  });
  if (segStart < rows.length) {
    const seg = rows.slice(segStart);
    const label = segments.length === 0
      ? `${weekly.heading} — ${clip(seg[0].topic, 44)}`
      : `Unit ${['I', 'II', 'III', 'IV', 'V', 'VI'][segments.length] || segments.length + 1} — ${clip(seg[0].topic, 44)}`;
    segments.push({ unit: label, weeks: seg.length, topics: seg.length, lectures: Math.max(1, seg.length * perWeek) });
  }
  return segments;
}

/* ------------------------------------------------------------------ */
/* Component                                                           */
/* ------------------------------------------------------------------ */

export function LectureSchedule({
  detail, refreshNonce, onDraft, onBuild, onPreview,
}: {
  detail: CourseDetail;
  refreshNonce: number;
  onDraft: (opts: SyllabusDraftOpts) => void;
  onBuild: (topic: string, unit: string) => void;
  onPreview: (lectureId: string) => void;
}) {
  const [schedule, setSchedule] = useState<LectureScheduleData | null>(null);
  const [loading, setLoading] = useState(true);
  const [showBuilder, setShowBuilder] = useState(false);
  const [perWeek, setPerWeek] = useState(3);
  const [units, setUnits] = useState<UnitDraft[]>([]);
  const [textbook, setTextbook] = useState('');
  const [alignment, setAlignment] = useState('University BoS');

  // Load the drafted schedule (if any) whenever the course / refresh changes.
  useEffect(() => {
    let live = true;
    setLoading(true);
    api<LectureScheduleData>(`/api/courses/${encodeURIComponent(detail.code)}/schedule`)
      .then((d) => { if (live) setSchedule(d); })
      .catch(() => { if (live) setSchedule(null); })
      .finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
  }, [detail.code, refreshNonce]);

  const bookNames = detail.sources?.supporting_books || [];
  useEffect(() => { if (!textbook && bookNames[0]) setTextbook(bookNames[0]); /* seed once */ // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [detail.code]);

  // Seed the builder: from the existing schedule when there is one, else from syllabus segments.
  useEffect(() => {
    if (schedule?.exists && schedule.units.length) {
      setUnits(schedule.units.map((u) => ({
        unit: u.unit,
        weeks: Math.max(1, Math.ceil(u.lectures.length / perWeek)),
        topics: u.lectures.length,
        lectures: u.lectures.length,
      })));
    } else if (schedule && !schedule.exists) {
      setUnits(deriveUnits(detail, perWeek));
    }
    // perWeek intentionally excluded: changing it only affects auto-fill, done explicitly below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [detail.code, schedule?.exists]);

  const total = units.reduce((s, u) => s + (Number(u.lectures) || 0), 0);
  const totalWeeks = perWeek > 0 ? Math.ceil(total / perWeek) : 0;

  const setLectureCount = (i: number, v: number) =>
    setUnits((us) => us.map((u, j) => (j === i ? { ...u, lectures: Math.max(0, Math.min(30, Math.floor(v) || 0)) } : u)));

  const autofill = () =>
    setUnits((us) => us.map((u) => ({ ...u, lectures: Math.max(1, u.weeks * perWeek) })));

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const allocation = units
      .filter((u) => u.unit.trim() && u.lectures > 0)
      .map((u) => ({ unit: u.unit.trim(), lectures: u.lectures }));
    if (!allocation.length) return;
    setShowBuilder(false);
    onDraft({ allocation, perWeek: String(perWeek), weeks: String(totalWeeks), textbook: textbook.trim(), examAlignment: alignment });
  };

  const builder = useMemo(() => units.length > 0, [units.length]);

  return (
    <Card className="overflow-hidden p-0">
      <div className="border-b border-stone-900/10 px-5 py-4 dark:border-slate-800 sm:px-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.12em] text-amber-700 dark:text-amber-400">
              <CalendarRange className="h-4 w-4" /> Syllabus → Lecture Schedule
            </p>
            <h2 className="mt-1 font-serif text-xl font-semibold tracking-tight text-slate-900 dark:text-white">Your lectures, unit by unit</h2>
            <p className="mt-1 max-w-xl text-[13px] leading-relaxed text-slate-500 dark:text-slate-400">
              Set how many lectures each unit gets — the AI drafts titles, subtopics, readings and deliverables within exactly those limits.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {schedule?.exists
              ? <Tag tone="ok">Drafted · {schedule.total} lectures</Tag>
              : <Tag tone="warn">Not drafted yet</Tag>}
            <button type="button" onClick={() => setShowBuilder((v) => !v)} className={btnPrimary}>
              <WandSparkles className="h-4 w-4 text-amber-400" /> {schedule?.exists ? 'Redraft schedule' : 'Draft my schedule'}
            </button>
          </div>
        </div>
        {schedule?.exists && (
          <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-2 text-[13px] text-slate-500 dark:text-slate-400">
            <span><strong className="text-slate-900 dark:text-white">{schedule.total}</strong> lectures · <strong className="text-slate-900 dark:text-white">{schedule.units.length}</strong> units</span>
            <span className="inline-flex items-center gap-2">
              <span className="h-1.5 w-36 overflow-hidden rounded-full bg-stone-200 dark:bg-slate-700" role="progressbar" aria-valuenow={schedule.total ? Math.round((schedule.built / schedule.total) * 100) : 0} aria-valuemin={0} aria-valuemax={100}>
                <span className="block h-full rounded-full bg-emerald-500 transition-all duration-500" style={{ width: `${schedule.total ? (schedule.built / schedule.total) * 100 : 0}%` }} />
              </span>
              {schedule.built}/{schedule.total} built
            </span>
            {schedule.generatedAt && <span>drafted {new Date(schedule.generatedAt).toLocaleDateString()}</span>}
            <code className="font-mono text-[11px] text-slate-400">{schedule.path}</code>
          </div>
        )}
      </div>

      <div className="space-y-5 px-5 py-5 sm:px-6">
        {loading && <p className="text-sm text-slate-400">Loading your schedule…</p>}

        {/* ---- Ask: lectures per unit ---- */}
        {!loading && showBuilder && (
          <form onSubmit={submit} className="animate-fade-up rounded-3xl bg-slate-50 p-4 ring-1 ring-stone-900/10 dark:bg-slate-800/60 dark:ring-slate-700 sm:p-5">
            <SectionTitle sub="Derived from your syllabus — rename units, set the count for each, and the AI stays inside exactly those numbers.">
              How many lectures per unit?
            </SectionTitle>
            {!builder ? (
              <p className="rounded-2xl border border-dashed border-stone-300 px-4 py-5 text-center text-sm text-slate-500 dark:border-slate-600 dark:text-slate-400">
                No syllabus schedule rows found yet for {detail.code}. Generate/refine the syllabus above first — its units become the rows here.
              </p>
            ) : (
              <>
                <div className="space-y-2">
                  {units.map((u, i) => (
                    <div key={i} className="flex flex-wrap items-center gap-2 rounded-2xl bg-white p-2.5 ring-1 ring-stone-900/10 dark:bg-slate-900 dark:ring-slate-700">
                      <input
                        value={u.unit}
                        onChange={(e) => setUnits((us) => us.map((x, j) => (j === i ? { ...x, unit: e.target.value } : x)))}
                        aria-label={`Unit ${i + 1} name`}
                        className="min-w-44 flex-1 rounded-xl bg-transparent px-2 py-1 text-sm font-semibold text-slate-900 outline-none ring-1 ring-inset ring-transparent transition focus:bg-slate-50 focus:ring-blue-500 dark:text-white dark:focus:bg-slate-800"
                      />
                      <span className="text-xs text-slate-400">{u.topics} topic{u.topics === 1 ? '' : 's'} · ~{u.weeks} wk</span>
                      <span className="ml-auto inline-flex items-center gap-1">
                        <button type="button" aria-label={`Fewer lectures for ${u.unit}`} onClick={() => setLectureCount(i, u.lectures - 1)} className="grid h-8 w-8 place-items-center rounded-lg text-slate-600 ring-1 ring-inset ring-slate-200 transition hover:bg-slate-100 disabled:opacity-40 dark:text-slate-300 dark:ring-slate-700 dark:hover:bg-slate-800" disabled={u.lectures <= 1}><Minus className="h-4 w-4" /></button>
                        <input
                          type="number" min={1} max={30} value={u.lectures}
                          onChange={(e) => setLectureCount(i, Number(e.target.value))}
                          aria-label={`Lectures in ${u.unit}`}
                          className="w-14 rounded-lg bg-slate-50 px-2 py-1 text-center text-sm font-bold text-slate-900 ring-1 ring-inset ring-slate-200 outline-none focus:ring-2 focus:ring-blue-500 dark:bg-slate-800 dark:text-white dark:ring-slate-700"
                        />
                        <span className="text-xs text-slate-400">lectures</span>
                        <button type="button" aria-label={`More lectures for ${u.unit}`} onClick={() => setLectureCount(i, u.lectures + 1)} className="grid h-8 w-8 place-items-center rounded-lg text-slate-600 ring-1 ring-inset ring-slate-200 transition hover:bg-slate-100 dark:text-slate-300 dark:ring-slate-700 dark:hover:bg-slate-800"><Plus className="h-4 w-4" /></button>
                        <button type="button" aria-label={`Remove ${u.unit}`} onClick={() => setUnits((us) => us.filter((_, j) => j !== i))} disabled={units.length <= 1} className="grid h-8 w-8 place-items-center rounded-lg text-red-500 transition hover:bg-red-50 disabled:opacity-30 dark:hover:bg-red-950/40"><Trash2 className="h-4 w-4" /></button>
                      </span>
                    </div>
                  ))}
                </div>
                <div className="mt-3 flex flex-wrap gap-2">
                  <button type="button" onClick={() => setUnits((us) => [...us, { unit: `Unit ${['I', 'II', 'III', 'IV', 'V', 'VI'][us.length] || us.length + 1} — `, weeks: 2, topics: 0, lectures: Math.max(1, 2 * perWeek) }])} className={cn(btnGhost, 'px-3 py-1.5 text-xs')}><Plus className="h-3.5 w-3.5" /> Add unit</button>
                  <button type="button" onClick={autofill} className={cn(btnGhost, 'px-3 py-1.5 text-xs')}>Auto-fill from weeks × per-week</button>
                </div>

                <div className="mt-4 grid gap-3 sm:grid-cols-3">
                  <Field label="Lectures per week">
                    <select value={perWeek} onChange={(e) => setPerWeek(Number(e.target.value))} className={fieldCls}>
                      {[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n} / week</option>)}
                    </select>
                  </Field>
                  <Field label="Textbook">
                    <input value={textbook} onChange={(e) => setTextbook(e.target.value)} placeholder={bookNames[0] || 'Indexed book in supporting_books/'} className={fieldCls} />
                  </Field>
                  <Field label="Exam alignment">
                    <select value={alignment} onChange={(e) => setAlignment(e.target.value)} className={fieldCls}>
                      <option>University BoS</option><option>GATE</option><option>JKSSB</option><option>B.Tech + GATE</option>
                    </select>
                  </Field>
                </div>

                <div className="mt-4 flex flex-wrap items-center gap-3">
                  <button type="submit" disabled={total < 1} className={cn(btnPrimary, 'px-5 py-2.5 disabled:opacity-40')}>
                    <Sparkles className="h-4 w-4 text-amber-400" /> Draft {total} lectures with AI
                  </button>
                  <span className="text-sm text-slate-500 dark:text-slate-400">
                    <strong className="text-slate-900 dark:text-white">{total} lectures</strong> · ≈{totalWeeks} weeks at {perWeek}/week · runs in the Studio (you approve the draft)
                  </span>
                </div>
              </>
            )}
          </form>
        )}

        {/* ---- The drafted schedule ---- */}
        {!loading && schedule?.exists && schedule.units.length > 0 && (
          <div className="space-y-6">
            {schedule.units.map((u, ui) => {
              const builtCount = u.lectures.filter((l) => l.builtLectureId).length;
              return (
                <section key={ui} aria-label={u.unit}>
                  <div className="mb-2 flex flex-wrap items-baseline gap-2">
                    <h3 className="font-serif text-[1.05rem] font-semibold text-slate-900 dark:text-white">{u.unit}</h3>
                    <Tag tone="accent">{u.lectures.length} lectures</Tag>
                    <span className="text-xs text-slate-400">{builtCount} built{u.lecturesExpected && u.lecturesExpected !== u.lectures.length ? ` · planned ${u.lecturesExpected}` : ''}</span>
                  </div>
                  <ol className="relative ml-4 space-y-1.5 border-l-2 border-stone-900/10 pl-5 dark:border-slate-700">
                    {u.lectures.map((l) => (
                      <li key={l.number} className="group relative rounded-2xl px-3 py-2.5 ring-1 ring-transparent transition hover:bg-slate-50 hover:ring-stone-200 dark:hover:bg-slate-800/70 dark:hover:ring-slate-700">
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
                          {l.builtLectureId ? (
                            <button type="button" onClick={() => onPreview(l.builtLectureId as string)} className="inline-flex shrink-0 items-center gap-1.5 rounded-xl bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-800 ring-1 ring-inset ring-emerald-600/25 transition hover:bg-emerald-100 dark:bg-emerald-950/60 dark:text-emerald-300">
                              <Eye className="h-3.5 w-3.5" /> Preview
                            </button>
                          ) : (
                            <button type="button" onClick={() => onBuild(l.title, u.unit)} className="inline-flex shrink-0 items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-semibold text-slate-700 ring-1 ring-inset ring-slate-200 transition hover:bg-slate-900 hover:text-white hover:ring-slate-900 dark:text-slate-200 dark:ring-slate-700 dark:hover:bg-slate-100 dark:hover:text-slate-900">
                              <PenLine className="h-3.5 w-3.5" /> Build lecture
                            </button>
                          )}
                        </div>
                      </li>
                    ))}
                  </ol>
                </section>
              );
            })}

            {schedule.notes.length > 0 && (
              <details className="rounded-2xl bg-amber-50/70 px-4 py-3 ring-1 ring-inset ring-amber-600/15 dark:bg-amber-950/20">
                <summary className="cursor-pointer text-sm font-semibold text-amber-900 dark:text-amber-200">Sequencing notes from the draft</summary>
                <ul className="mt-2 space-y-1">
                  {schedule.notes.map((n, i) => (
                    <li key={i} className="flex gap-2 text-[13px] leading-relaxed text-amber-900/90 dark:text-amber-200/90">
                      <CircleCheck className="mt-0.5 h-3.5 w-3.5 shrink-0" /> {n}
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </div>
        )}

        {!loading && !schedule?.exists && !showBuilder && (
          <p className="rounded-2xl border border-dashed border-stone-300 px-4 py-6 text-center text-sm leading-relaxed text-slate-500 dark:border-slate-600 dark:text-slate-400">
            No lecture schedule drafted for {detail.code} yet. Click <strong className="text-slate-700 dark:text-slate-200">“Draft my schedule”</strong> —
            set how many lectures each unit gets, and the AI will draft the full lecture-by-lecture plan from your syllabus.
          </p>
        )}
      </div>
    </Card>
  );
}
