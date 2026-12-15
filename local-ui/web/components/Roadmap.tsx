'use client';
import { useState } from 'react';
import { ChevronRight, Clapperboard, Eye, Lock, PenTool, WandSparkles } from 'lucide-react';
import type { CourseDetail, Lecture, SyllabusDraftOpts } from '@/lib/api';
import { Badge, Card, Empty, Field, SectionTitle, fieldCls, btnPrimary, btnGhost, cn } from './ui';
import { LectureSchedule } from './LectureSchedule';

export interface SyllabusOptions { weeks: string; textbook: string; examAlignment: string }

function LectureCard({ l, onPreview, onStudio }: { l: Lecture; onPreview: () => void; onStudio: () => void }) {
  const q = l.qualityScore;
  const qTone = q == null ? undefined : q >= 80 ? 'score' : 'low';
  return (
    <article className="group rounded-2xl bg-white p-4 shadow-sm ring-1 ring-stone-900/[0.09] transition duration-300 hover:-translate-y-0.5 hover:shadow-[0_12px_30px_-12px_rgba(30,41,59,0.25)] dark:bg-slate-900 dark:ring-slate-800">
      <div className="flex items-baseline gap-2">
        <span className="font-mono text-xs font-bold text-amber-700 dark:text-amber-400">{l.number}</span>
        <h3 className="font-serif text-[0.98rem] font-semibold leading-snug text-slate-900 dark:text-white">{l.title}</h3>
      </div>
      <div className="mt-3 flex flex-wrap gap-1.5">
        <Badge on={l.badges.slides}>Slides</Badge>
        <Badge on={l.badges.notes}>Notes</Badge>
        <Badge on={l.badges.assignment}>Assignment</Badge>
        <Badge on={l.badges.assignmentKey} warn>Key <Lock className="inline h-3 w-3" /></Badge>
        <Badge on={l.badges.lab}>Lab</Badge>
        <Badge on={l.badges.examPractice}>Exam Practice</Badge>
        <Badge on={l.badges.video}>Video</Badge>
        {l.badges.storyboard && <Badge on>Storyboard</Badge>}
        {q != null
          ? <span className={cn('rounded-full px-2 py-0.5 text-[11px] font-semibold ring-1 ring-inset',
              q >= 80 ? 'bg-emerald-50 text-emerald-700 ring-emerald-600/20 dark:bg-emerald-950/60 dark:text-emerald-300'
              : q >= 60 ? 'bg-amber-50 text-amber-700 ring-amber-600/25 dark:bg-amber-950/60 dark:text-amber-300'
              : 'bg-red-50 text-red-700 ring-red-600/25 dark:bg-red-950/60 dark:text-red-300')}>Quality {q}/100{q >= 80 ? ' ✓' : ' ⚠'}</span>
          : <Badge>Quality —</Badge>}
        {void qTone}
      </div>
      <div className="mt-4 flex gap-2 opacity-90 transition group-hover:opacity-100">
        <button type="button" onClick={onPreview} className={cn(btnGhost, 'px-3 py-1.5 text-xs')}><Eye className="h-3.5 w-3.5" /> Preview</button>
        <button type="button" onClick={onStudio} className={cn(btnGhost, 'px-3 py-1.5 text-xs')}><PenTool className="h-3.5 w-3.5" /> Open in Studio</button>
      </div>
    </article>
  );
}

export function Roadmap({
  detail, onPreview, onStudio, onSyllabus, onDraftSchedule, onBuildScheduled, scheduleNonce,
}: {
  detail: CourseDetail | null;
  onPreview: (lectureId: string) => void;
  onStudio: (lectureId: string) => void;
  onSyllabus: (opts: SyllabusOptions) => void;
  onDraftSchedule: (opts: SyllabusDraftOpts) => void;
  onBuildScheduled: (topic: string, unit: string) => void;
  scheduleNonce: number;
}) {
  const [showForm, setShowForm] = useState(false);
  const [weeks, setWeeks] = useState('');
  const [textbook, setTextbook] = useState('');
  const [alignment, setAlignment] = useState('University BoS');

  if (!detail) return <Card><Empty>Select a course to see its semester roadmap.</Empty></Card>;
  const sections = (detail.syllabus?.sections || []).filter((s) => s.rows?.length);

  return (
    <div className="animate-fade-up space-y-4">
      <Card>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <SectionTitle sub={detail.hasSyllabus ? `${detail.syllabus?.rows.length ?? 0} schedule rows parsed from syllabi/${detail.code}.md` : 'No syllabus file found — generate the first draft below.'}>
            {detail.code} — {detail.title}
          </SectionTitle>
          <button type="button" onClick={() => setShowForm((v) => !v)} className={cn(btnGhost, 'shrink-0')}>
            <WandSparkles className="h-4 w-4 text-amber-600" /> Generate / Refine Syllabus
          </button>
        </div>
        {showForm && (
          <form className="mt-2 grid gap-3 rounded-2xl bg-slate-50 p-4 dark:bg-slate-800/60 md:grid-cols-4" onSubmit={(e) => { e.preventDefault(); onSyllabus({ weeks: weeks.trim(), textbook: textbook.trim(), examAlignment: alignment }); }}>
            <Field label="Total weeks"><input value={weeks} onChange={(e) => setWeeks(e.target.value)} placeholder="e.g. 12 (or keep existing)" className={fieldCls} /></Field>
            <Field label="Textbook(s)"><input value={textbook} onChange={(e) => setTextbook(e.target.value)} placeholder="Indexed book in supporting_books/" className={fieldCls} /></Field>
            <Field label="Exam alignment">
              <select value={alignment} onChange={(e) => setAlignment(e.target.value)} className={fieldCls}>
                <option>University BoS</option><option>GATE</option><option>JKSSB</option><option>B.Tech + GATE</option>
              </select>
            </Field>
            <div className="flex items-end"><button type="submit" className={cn(btnPrimary, 'w-full')}>Run /syllabus workflow</button></div>
          </form>
        )}
        {sections.length > 0 && (
          <div className="mt-2 space-y-2">
            {sections.map((s, i) => (
              <details key={s.heading} open={i === 0} className="rounded-xl ring-1 ring-stone-900/10 dark:ring-slate-700">
                <summary className="flex cursor-pointer items-center gap-1 px-3.5 py-2.5 text-sm font-semibold text-slate-800 dark:text-slate-100">
                  <ChevronRight className="h-4 w-4 text-slate-400" /> {s.heading}
                </summary>
                <div className="overflow-x-auto px-3.5 pb-3">
                  <table className="w-full text-[13px]">
                    <tbody>
                      {s.rows.map((r, ri) => (
                        <tr key={ri} className="border-t border-stone-100 dark:border-slate-800">
                          <td className="whitespace-nowrap py-1.5 pr-3 font-mono font-bold text-amber-700 dark:text-amber-400">{r.label}</td>
                          <td className="py-1.5 pr-3 text-slate-700 dark:text-slate-200">{r.topic}</td>
                          <td className="py-1.5 text-slate-400">{r.rest.join(' · ')}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </details>
            ))}
          </div>
        )}
      </Card>

      <LectureSchedule
        detail={detail}
        refreshNonce={scheduleNonce}
        onDraft={onDraftSchedule}
        onBuild={onBuildScheduled}
        onPreview={onPreview}
      />

      {detail.lectures.length === 0 ? (
        <Card>
          <Empty>
            <Clapperboard className="mx-auto mb-2 h-6 w-6 text-slate-300" />
            No lecture artefacts yet for {detail.code}. Open the Studio and build Lecture 01 — slides, notes, assignments and keys appear here automatically.
          </Empty>
        </Card>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 2xl:grid-cols-3">
          {detail.lectures.map((l) => (
            <LectureCard key={l.id} l={l} onPreview={() => onPreview(l.id)} onStudio={() => onStudio(l.id)} />
          ))}
        </div>
      )}
    </div>
  );
}
