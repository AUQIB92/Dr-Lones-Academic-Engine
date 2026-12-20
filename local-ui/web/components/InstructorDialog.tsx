'use client';
import { useEffect, useId, useRef, useState } from 'react';
import { btnGhost, btnPrimary, fieldCls } from './ui';

export function InstructorDialog({ title, hint, action, children, onCancel, onSubmit }: {
  title: string; hint: string; action: string; children: React.ReactNode;
  onCancel: () => void; onSubmit: (data: FormData) => Promise<void>;
}) {
  const id = useId();
  const ref = useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return <dialog ref={ref} aria-labelledby={id} onCancel={e => { e.preventDefault(); if (!busy) onCancel(); }}
    className="m-auto w-[min(92vw,470px)] rounded-2xl bg-white p-6 text-slate-900 shadow-2xl backdrop:bg-slate-950/50 dark:bg-slate-900 dark:text-white">
    <form onSubmit={async e => {
      e.preventDefault();
      if (busy) return;
      const data = new FormData(e.currentTarget);
      setBusy(true); setError('');
      try { await onSubmit(data); onCancel(); }
      catch (err) { setError(err instanceof Error ? err.message : 'Please try again.'); }
      finally { setBusy(false); }
    }}>
      <h2 id={id} className="font-serif text-xl font-semibold">{title}</h2>
      <p className="mt-2 break-words text-sm text-slate-600 dark:text-slate-300">{hint}</p>
      <fieldset disabled={busy} className="my-5 min-w-0 space-y-4 text-sm font-medium">{children}</fieldset>
      {error && <p role="alert" className="mb-4 text-sm text-red-700 dark:text-red-300">{error}</p>}
      <div className="flex justify-end gap-3">
        <button type="button" className={btnGhost} disabled={busy} onClick={onCancel}>Cancel</button>
        <button className={btnPrimary} disabled={busy}>{busy ? 'Working…' : action}</button>
      </div>
    </form>
  </dialog>;
}

export function CalendarDialog({ code, close }: { code: string; close: () => void }) {
  const start = new Date();
  start.setDate(start.getDate() + ((8 - start.getDay()) % 7 || 7));
  const date = new Date(start.getTime() - start.getTimezoneOffset()*60000).toISOString().slice(0,10);
  return <InstructorDialog title={`Export ${code} to calendar`} action="Download .ics" onCancel={close}
    hint="The first lecture falls on the first selected weekday on or after the start date. Times use your calendar’s local time."
    onSubmit={async data => {
      const days = data.getAll('days').join(',');
      if (!days) throw new Error('Choose at least one teaching day.');
      const params = new URLSearchParams({ days, start: String(data.get('start')), time: String(data.get('time')), mins: String(data.get('mins')) });
      const res = await fetch(`/api/courses/${encodeURIComponent(code)}/schedule.ics?${params}`);
      if (!res.ok) throw new Error('Could not export the schedule. Check the saved lectures and dates.');
      const a = document.createElement('a');
      a.href = URL.createObjectURL(await res.blob()); a.download = code + '.ics'; a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 30000);
    }}>
    <label className="block">Start date<input name="start" type="date" required defaultValue={date} className={fieldCls}/></label>
    <fieldset><legend>Teaching days</legend><div className="mt-2 flex flex-wrap gap-2">
      {['Mon','Tue','Wed','Thu','Fri','Sat','Sun'].map((day,i) => <label key={day} className="cursor-pointer">
        <input className="peer sr-only" type="checkbox" name="days" value={i+1} defaultChecked={[0,2,4].includes(i)}/>
        <span className="block rounded-lg border px-2 py-2 text-xs peer-checked:bg-teal-800 peer-checked:text-white peer-focus-visible:ring-2">{day}</span>
      </label>)}
    </div></fieldset>
    <div className="grid grid-cols-2 gap-3">
      <label>Start time<input name="time" type="time" required defaultValue="09:00" className={fieldCls}/></label>
      <label>Minutes<input name="mins" type="number" required min={15} max={480} defaultValue={60} className={fieldCls}/></label>
    </div>
  </InstructorDialog>;
}
