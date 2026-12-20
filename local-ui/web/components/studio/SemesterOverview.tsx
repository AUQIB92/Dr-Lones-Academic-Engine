'use client';

import { useState } from 'react';
import { ArrowRight, Check, Minus } from 'lucide-react';
import type { Lecture } from '@/lib/api';
import { Card, btnGhost, cn } from '../ui';
import type { SelectedLecture } from './MaterialsStep';

const columns = [
  ['slides', 'Slides'], ['notes', 'Notes'], ['assignment', 'Tasks'],
  ['lab', 'Labs'], ['examPractice', 'Exams'], ['video', 'Videos'], ['handout', 'Guides'],
] as const;

/** Presence in the workspace is separate from compilation and release approval. */
export function SemesterOverview({ schedule, lectures, current, disabled, onSelect }: {
  schedule: SelectedLecture[];
  lectures: Lecture[];
  current: number | undefined;
  disabled: boolean;
  onSelect: (lecture: SelectedLecture) => void;
}) {
  const [filter, setFilter] = useState('core');
  const [open, setOpen] = useState(false);
  const byId = new Map(lectures.map(l => [l.id, l]));
  const rows = schedule.map(lecture => {
    const id = lecture.builtLectureId || `${String(lecture.number).padStart(2, '0')}-${lecture.slug}`;
    const badges = byId.get(id)?.badges || {};
    return { lecture, badges, core: !!(badges.slides && badges.notes) };
  });
  const complete = rows.filter(r => r.core).length;
  const visible = rows.filter(r => filter === 'all' || (filter === 'core' ? !r.core : !r.badges[filter]));
  const next = visible.find(r => r.lecture.number > (current ?? 0)) || visible[0];
  return (
    <Card className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="font-serif text-lg font-semibold">Semester overview</h3>
          <p className="text-sm text-slate-500 dark:text-slate-400">{complete} of {rows.length} lectures have both slides and notes</p>
        </div>
        <div className="flex flex-wrap gap-2">
          {next && <button type="button" disabled={disabled} className={btnGhost} onClick={() => onSelect(next.lecture)}>
            {filter === 'all' ? 'Next lecture' : 'Next missing item'} · {next.lecture.number} <ArrowRight className="h-4 w-4" />
          </button>}
          <button type="button" aria-expanded={open} className={btnGhost} onClick={() => setOpen(!open)}>
            {open ? 'Hide overview' : 'Show checklist'}
          </button>
        </div>
      </div>
      <div role="progressbar" aria-label="Lectures with slides and notes" aria-valuenow={complete} aria-valuemin={0} aria-valuemax={rows.length}
        className="h-2 overflow-hidden rounded-full bg-stone-200 dark:bg-slate-700">
        <div className="h-full rounded-full bg-teal-700 transition-all dark:bg-teal-400" style={{ width: `${100 * complete / rows.length}%` }} />
      </div>
      {open && <>
        <div className="flex flex-wrap gap-1.5">
          {([['all', 'All lectures'], ['core', 'Missing slides or notes'], ...columns] as const).map(([id, label]) => (
            <button type="button" key={id} aria-pressed={filter === id} onClick={() => setFilter(id)}
              className={cn('rounded-lg px-2.5 py-1.5 text-xs font-medium', filter === id ? 'bg-teal-800 text-white' : 'bg-stone-100 dark:bg-slate-800')}>
              {id === 'all' || id === 'core' ? label : `Missing ${label.toLowerCase()}`}
            </button>
          ))}
        </div>
        <p className="text-xs text-slate-500 dark:text-slate-400">Select a lecture to edit its pack. Checks indicate files found, including source files. Publication reviews are separate.</p>
        {visible.length === 0 ? <p className="text-sm font-medium text-teal-700 dark:text-teal-300">No gaps for this selection.</p> :
          <div className="max-h-80 overflow-auto rounded-xl border border-stone-200 dark:border-slate-700">
            <table className="w-full text-center text-xs">
              <thead className="sticky top-0 bg-stone-100 dark:bg-slate-800">
                <tr><th className="p-3 text-left">Lecture ({visible.length})</th>{columns.map(([id, label]) => <th className="px-2" key={id}>{label}</th>)}</tr>
              </thead>
              <tbody>{visible.map(({ lecture, badges }) => (
                <tr key={lecture.number} className={cn('border-t border-stone-200 dark:border-slate-700', current === lecture.number && 'bg-teal-50 dark:bg-teal-900/30')}>
                  <th scope="row" className="min-w-44 text-left">
                    <button type="button" disabled={disabled} onClick={() => onSelect(lecture)} className="w-full p-2.5 text-left hover:underline">
                      <span className="block text-[11px] font-normal text-slate-500 dark:text-slate-400">{lecture.unit}</span>
                      {lecture.number} · {lecture.title}
                    </button>
                  </th>
                  {columns.map(([id]) => <td key={id}>{badges[id]
                    ? <Check aria-label="Found" role="img" className="mx-auto h-4 w-4 text-teal-700 dark:text-teal-300" />
                    : <Minus aria-label="Missing" role="img" className="mx-auto h-3 w-3 text-slate-400" />}</td>)}
                </tr>
              ))}</tbody>
            </table>
          </div>}
      </>}
    </Card>
  );
}
