'use client';
import { useEffect, useRef, useState } from 'react';
import {
  BookOpen, Check, ChevronRight, CircleAlert, CircleCheck, Clapperboard, FileText, FlaskConical,
  LoaderCircle, NotebookText, Presentation, Sparkles, Target, X,
} from 'lucide-react';
import type { CourseSummary, Lecture } from '@/lib/api';
import { api, postJson } from '@/lib/api';
import { Card, Field, PageHead, Tag, fieldCls, cn } from './ui';

interface Deliverable {
  id: string; workflow: string; label: string; hint: string; icon: React.ReactNode; mins: string;
}
const DELIVERABLES: Deliverable[] = [
  { id: 'slides', workflow: 'create-lecture', label: 'Slides', hint: 'Beamer deck, compiled PDF', icon: <Presentation className="h-5 w-5" />, mins: '~3 min' },
  { id: 'notes', workflow: 'lecture-notes', label: 'Lecture Notes', hint: 'Full prose notes from slides', icon: <NotebookText className="h-5 w-5" />, mins: '~2 min' },
  { id: 'assignment', workflow: 'create-assignment', label: 'Assignment + Key', hint: 'Questions + separate answer key 🔒', icon: <FileText className="h-5 w-5" />, mins: '~3 min' },
  { id: 'lab', workflow: 'lab-manual', label: 'Lab Sheet', hint: 'Procedure, observations, viva', icon: <FlaskConical className="h-5 w-5" />, mins: '~2 min' },
  { id: 'exam', workflow: 'competitive-exam-questions', label: 'GATE Practice', hint: 'Verified PYQs + exam-pattern Qs', icon: <Target className="h-5 w-5" />, mins: '~3 min' },
  { id: 'video', workflow: 'explainer-video', label: 'Explainer Video', hint: 'Script-first, then rendered MP4', icon: <Clapperboard className="h-5 w-5" />, mins: '~5 min' },
];

type JobStatus = 'queued' | 'running' | 'done' | 'failed';
const slugify = (s: string) => s.toLowerCase().trim().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 60);

function StepHead({ n, title, hint }: { n: number; title: string; hint?: string }) {
  return (
    <div className="mb-3 flex items-center gap-3">
      <span className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-slate-900 font-serif text-sm font-bold text-white dark:bg-slate-100 dark:text-slate-900">{n}</span>
      <div className="leading-tight">
        <h3 className="font-serif text-[1.05rem] font-semibold text-slate-900 dark:text-white">{title}</h3>
        {hint && <p className="text-[13px] text-slate-500 dark:text-slate-400">{hint}</p>}
      </div>
    </div>
  );
}

export function Generator({
  courses, courseCode, onCourse, lectures, runnerId, onToast, onOpenLatest, onOpenStudio, initialTopic,
}: {
  courses: CourseSummary[];
  courseCode: string;
  onCourse: (code: string) => void;
  lectures: Lecture[];
  runnerId: string;
  onToast: (msg: string, err?: boolean) => void;
  onOpenLatest: (slugHint: string) => void;
  onOpenStudio: () => void;
  /** Prefill from the Lecture Schedule ("Build lecture") — nonce re-triggers on repeat clicks. */
  initialTopic?: { topic: string; nonce: number } | null;
}) {
  const [topic, setTopic] = useState('');
  const [existingId, setExistingId] = useState('');
  const [selected, setSelected] = useState<string[]>(['slides', 'notes', 'assignment']);
  const [videoTrack, setVideoTrack] = useState('Hybrid');
  const [duration, setDuration] = useState('60-90s micro-explainer');
  const [statuses, setStatuses] = useState<Record<string, JobStatus>>({});
  const [stageText, setStageText] = useState('');
  const [running, setRunning] = useState(false);
  const esRef = useRef<EventSource | null>(null);
  const cancelledRef = useRef(false);

  useEffect(() => () => { esRef.current?.close(); cancelledRef.current = true; }, []);
  useEffect(() => { setExistingId(''); }, [courseCode]);
  useEffect(() => {
    if (initialTopic?.topic) { setExistingId(''); setTopic(initialTopic.topic); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialTopic?.nonce]);

  const lectureSlug = existingId || (topic.trim() ? `new-${slugify(topic)}` : '');
  const canGenerate = !!courseCode && !!lectureSlug && selected.length > 0 && !running;
  const doneCount = selected.filter((id) => statuses[id] === 'done').length;

  const toggle = (id: string) => setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));

  const runOne = (d: Deliverable): Promise<boolean> => new Promise(async (resolve) => {
    try {
      setStatuses((s) => ({ ...s, [d.id]: 'running' }));
      setStageText(`Starting ${d.label}…`);
      const { job } = await postJson<{ job: { id: string } }>('/api/jobs', {
        runner: runnerId, courseCode, workflow: d.workflow,
        lecture: lectureSlug || undefined, topic: topic.trim() || undefined,
        options: { videoTrack, duration }, checkpoints: false,
      });
      const es = new EventSource(`/api/jobs/${job.id}/events`);
      esRef.current = es;
      const finish = (ok: boolean) => {
        es.close();
        setStatuses((s) => ({ ...s, [d.id]: ok ? 'done' : 'failed' }));
        resolve(ok);
      };
      es.addEventListener('job', (m) => {
        if (cancelledRef.current) return;
        try {
          const ev = JSON.parse((m as MessageEvent).data);
          if (ev.type === 'stage' && ev.stage) setStageText(`${d.label}: ${ev.stage}`);
          else if (ev.type === 'error') setStageText(`${d.label}: ${ev.message || 'error'}`);
          else if (ev.type === 'done') finish(!ev.cancelled && ev.code === 0);
        } catch { /* keep-alive */ }
      });
      es.onerror = () => { /* browser retries; done event resolves */ };
    } catch (e) {
      setStageText(e instanceof Error ? e.message : 'failed to start');
      setStatuses((s) => ({ ...s, [d.id]: 'failed' }));
      resolve(false);
    }
  });

  const stop = () => { cancelledRef.current = true; esRef.current?.close(); setRunning(false); setStageText('Stopped.'); };

  const generate = async () => {
    if (!canGenerate) return;
    cancelledRef.current = false;
    setRunning(true);
    setStatuses(Object.fromEntries(selected.map((id) => [id, 'queued'])));
    const queue = DELIVERABLES.filter((d) => selected.includes(d.id));
    let failures = 0;
    for (const d of queue) {
      if (cancelledRef.current) break;
      const ok = await runOne(d);
      if (!ok) failures++;
    }
    setRunning(false);
    setStageText(failures ? `Finished with ${failures} failure(s) — retry the failed items.` : 'Lecture pack ready — preview it on the right →');
    onToast(failures ? 'Generation finished with some failures (see steps).' : 'Lecture pack generated — find it in Preview & Plan.', !!failures);
    onOpenLatest(lectureSlug);
  };

  return (
    <div className="space-y-4">
      <PageHead
        eyebrow="Build · Simple"
        title="Create a lecture pack"
        sub="Describe the lecture, tick what you need — everything is generated locally and checked against the ≥80/100 gate. Answer keys stay private."
      />

      <Card className="animate-fade-up">
        {/* Step 1: course */}
        <StepHead n={1} title="Choose your course" hint="Existing courses from your syllabi — or create a new one from the left panel." />
        <div className="mb-6 grid gap-2 sm:grid-cols-2">
          {courses.map((c) => (
            <button key={c.code} type="button" onClick={() => onCourse(c.code)} aria-pressed={c.code === courseCode}
              className={cn('flex items-center justify-between gap-3 rounded-2xl px-4 py-3 text-left ring-1 ring-inset transition',
                c.code === courseCode
                  ? 'bg-slate-900 text-white ring-slate-900 shadow-md dark:bg-slate-100 dark:text-slate-900 dark:ring-slate-100'
                  : 'bg-slate-50 text-slate-800 ring-slate-200 hover:bg-slate-100 hover:ring-slate-300 dark:bg-slate-800 dark:text-slate-100 dark:ring-slate-700 dark:hover:bg-slate-700/70')}>
              <span>
                <span className="block font-mono text-xs font-bold text-amber-600 dark:text-amber-400">{c.code}</span>
                <span className="block font-serif text-[1.02rem] font-semibold leading-snug">{c.title}</span>
              </span>
              {c.code === courseCode && <CircleCheck className="h-5 w-5 shrink-0 text-emerald-400" />}
            </button>
          ))}
          {courses.length === 0 && <p className="text-sm text-slate-400">No courses yet — click “+ New Course” in the left panel.</p>}
        </div>

        {/* Step 2: lecture */}
        <StepHead n={2} title="What’s the lecture?" hint="Type a topic for a brand-new lecture, or pick an existing one to regenerate / extend." />
        <div className="mb-6 grid gap-3 md:grid-cols-[1fr_280px]">
          <Field label="New lecture topic">
            <input value={topic} disabled={!!existingId} onChange={(e) => setTopic(e.target.value)} placeholder="e.g. CPU Scheduling — FCFS, SJF and SRTF with worked examples" className={fieldCls} />
          </Field>
          <Field label="…or an existing lecture">
            <select value={existingId} onChange={(e) => setExistingId(e.target.value)} className={fieldCls}>
              <option value="">New lecture (from topic above)</option>
              {lectures.map((l) => <option key={l.id} value={l.id}>{l.number} — {l.title}</option>)}
            </select>
          </Field>
        </div>
        {lectureSlug && <p className="-mt-3 mb-5 truncate text-[13px] text-slate-400">Will create / update: <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] dark:bg-slate-800">{courseCode}/{lectureSlug}</code></p>}

        {/* Step 3: materials */}
        <StepHead n={3} title="What do you need?" hint="Tick everything you want in this pack — they generate one after another." />
        <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
          {DELIVERABLES.map((d) => {
            const on = selected.includes(d.id);
            const st = statuses[d.id];
            return (
              <button key={d.id} type="button" onClick={() => !running && toggle(d.id)} aria-pressed={on}
                className={cn('relative rounded-2xl p-4 text-left ring-1 ring-inset transition duration-200',
                  on ? 'bg-blue-50 ring-blue-600/40 shadow-sm dark:bg-blue-950/40 dark:ring-blue-500/50'
                    : 'bg-white ring-slate-200 hover:-translate-y-0.5 hover:shadow-md dark:bg-slate-900 dark:ring-slate-700 dark:hover:bg-slate-800',
                  running && 'cursor-not-allowed opacity-80')}>
                <span className={cn('absolute right-3 top-3 grid h-5 w-5 place-items-center rounded-md ring-1 ring-inset transition',
                  on ? 'bg-blue-600 text-white ring-blue-600' : 'text-transparent ring-slate-300 dark:ring-slate-600')}><Check className="h-3.5 w-3.5" strokeWidth={3} /></span>
                <span className={cn(on ? 'text-blue-600 dark:text-blue-400' : 'text-slate-400')}>{d.icon}</span>
                <span className="mt-2 block font-serif text-[1.02rem] font-semibold text-slate-900 dark:text-white">{d.label}</span>
                <span className="mt-0.5 block text-[13px] leading-snug text-slate-500 dark:text-slate-400">{d.hint}</span>
                <span className="mt-2 flex items-center gap-2">
                  <Tag tone="mut">{d.mins}</Tag>
                  {st === 'running' && <span className="inline-flex items-center gap-1 text-xs font-semibold text-blue-600"><LoaderCircle className="h-3.5 w-3.5 animate-spin" /> generating…</span>}
                  {st === 'queued' && <span className="text-xs font-medium text-slate-400">queued</span>}
                  {st === 'done' && <span className="inline-flex items-center gap-1 text-xs font-semibold text-emerald-600"><CircleCheck className="h-3.5 w-3.5" /> ready</span>}
                  {st === 'failed' && <span className="inline-flex items-center gap-1 text-xs font-semibold text-red-600"><CircleAlert className="h-3.5 w-3.5" /> failed</span>}
                </span>
              </button>
            );
          })}
        </div>

        {selected.includes('video') && (
          <div className="mt-3 grid gap-3 rounded-2xl border border-dashed border-amber-300 bg-amber-50/70 p-4 dark:border-amber-800 dark:bg-amber-950/20 md:grid-cols-3">
            <Field label="Video visual track">
              <select value={videoTrack} onChange={(e) => setVideoTrack(e.target.value)} className={fieldCls}>
                <option>Manim</option><option>Blender</option><option>React/Motion</option><option>Hybrid</option>
              </select>
            </Field>
            <Field label="Video duration">
              <select value={duration} onChange={(e) => setDuration(e.target.value)} className={fieldCls}>
                <option>60-90s micro-explainer</option><option>2-3 min</option><option>5-min deep dive</option>
              </select>
            </Field>
            <p className="self-center text-[13px] leading-relaxed text-amber-900 dark:text-amber-200">
              The video job writes the narration script + storyboard first; render happens in the Advanced Studio step.
            </p>
          </div>
        )}

        {/* Step 4: generate */}
        <div className="mt-6">
          <div className="flex flex-wrap items-center gap-3">
            {running ? (
              <button type="button" onClick={stop} className="inline-flex items-center gap-2 rounded-2xl bg-red-600 px-6 py-3.5 text-base font-semibold text-white shadow-lg transition hover:bg-red-500">
                <X className="h-5 w-5" /> Stop generation
              </button>
            ) : (
              <button type="button" disabled={!canGenerate} onClick={() => void generate()} className="inline-flex items-center gap-2 rounded-2xl bg-slate-900 px-6 py-3.5 text-base font-semibold text-white shadow-lg transition hover:bg-slate-700 disabled:cursor-not-allowed disabled:opacity-40 dark:bg-slate-100 dark:text-slate-900 dark:hover:bg-white">
                <Sparkles className="h-5 w-5 text-amber-400" />
                Generate my lecture pack
                <ChevronRight className="h-5 w-5" />
              </button>
            )}
            <span className="text-sm text-slate-400">with <Tag tone="accent">{runnerId}</Tag> · runs locally on this machine</span>
            <button type="button" onClick={onOpenStudio} className="ml-auto text-sm font-medium text-slate-400 underline-offset-4 hover:text-slate-700 hover:underline dark:hover:text-slate-200">
              Need stage-by-stage approvals? Open Advanced Studio →
            </button>
          </div>
          {(running || stageText) && (
            <div className="mt-4">
              <div className="h-2 overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800">
                <div className="h-full rounded-full bg-gradient-to-r from-amber-500 to-blue-500 transition-all duration-500" style={{ width: `${selected.length ? Math.round((doneCount / selected.length) * 100) : 0}%` }} />
              </div>
              <p className="mt-2 flex items-center gap-2 text-sm text-slate-500 dark:text-slate-400" aria-live="polite">
                {running && <LoaderCircle className="h-4 w-4 animate-spin text-blue-500" />} {stageText || 'Preparing…'}
              </p>
              {!running && doneCount > 0 && <p className="mt-1 text-[13px] text-emerald-600 dark:text-emerald-400">✓ {doneCount}/{selected.length} materials ready — open them in Preview (right) or Plan.</p>}
            </div>
          )}
          {!running && !lectureSlug && <p className="mt-3 text-[13px] text-slate-400">Tip: type a topic (step 2) and tick at least one material (step 3) to enable generation.</p>}
        </div>
      </Card>

      <p className="flex items-start gap-2 px-1 text-[13px] leading-relaxed text-slate-400">
        <BookOpen className="mt-0.5 h-4 w-4 shrink-0" />
        Quality built in: every pack is checked against the ≥80/100 gate, citations are verified to exact textbook pages, and answer keys are marked private — they never publish to students.
      </p>
    </div>
  );
}
