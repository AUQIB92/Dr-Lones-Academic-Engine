'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Check, CircleCheck, Clapperboard, FileText, Hammer, ListChecks, MessagesSquare, OctagonPause, PenLine, Play, RotateCcw, Terminal,
} from 'lucide-react';
import type { JobEvent, Lecture, Workflow } from '@/lib/api';
import { api, postJson } from '@/lib/api';
import { Card, Field, SectionTitle, fieldCls, btnPrimary, btnGhost, cn } from './ui';

export interface JobRequest { workflow: string; options?: Record<string, string>; lecture?: string; nonce: number }

const STEPS = [
  { label: 'Outline & Citations', match: /outline/i, icon: FileText },
  { label: 'Draft Generation', match: /draft/i, icon: PenLine },
  { label: 'Multi-Agent Review · ≥80/100', match: /review/i, icon: MessagesSquare },
  { label: 'XeLaTeX Compile', match: /compil/i, icon: Hammer },
  { label: 'Video Render', match: /rendering/i, icon: Clapperboard },
  { label: 'Ready', match: /ready/i, icon: CircleCheck },
] as const;

interface UiEvent { kind: string; text: string }

export function Studio({
  courseCode, lectures, workflows, runnerId, jobRequest, onToast, onDone,
}: {
  courseCode: string;
  lectures: Lecture[];
  workflows: Workflow[];
  runnerId: string;
  jobRequest: JobRequest | null;
  onToast: (msg: string, err?: boolean) => void;
  onDone: () => void;
}) {
  const [mode, setMode] = useState<'build-week' | 'single'>('build-week');
  const [workflow, setWorkflow] = useState('create-lecture');
  const [lecture, setLecture] = useState('');
  const [topic, setTopic] = useState('');
  const [checkpoints, setCheckpoints] = useState(true);
  const [videoTrack, setVideoTrack] = useState('Hybrid');
  const [duration, setDuration] = useState('60-90s micro-explainer');
  const [events, setEvents] = useState<UiEvent[]>([]);
  const [raw, setRaw] = useState('');
  const [stage, setStage] = useState<string | null>(null);
  const [jobId, setJobId] = useState<string | null>(null);
  const [awaiting, setAwaiting] = useState(false);
  const [running, setRunning] = useState(false);
  const esRef = useRef<EventSource | null>(null);
  const listRef = useRef<HTMLDivElement>(null);

  useEffect(() => { if (!lecture && lectures[0]) setLecture(lectures[0].id); }, [lectures, lecture]);
  useEffect(() => () => { esRef.current?.close(); }, []);

  const pushEvent = useCallback((ev: JobEvent) => {
    setRaw((r) => (ev.raw ? `${r}${ev.raw}\n` : r));
    if (ev.type === 'stage' && ev.stage) setStage(ev.stage);
    if (ev.type === 'checkpoint') { setAwaiting(true); setEvents((e) => [...e.slice(-80), { kind: 'checkpoint', text: `Checkpoint reached at “${ev.stage}” — review the draft, then Approve & Continue or Stop.` }]); return; }
    if (ev.type === 'approval') { setAwaiting(false); setEvents((e) => [...e.slice(-80), { kind: 'ok', text: 'Approved — continuing.' }]); return; }
    if (ev.type === 'error') { setEvents((e) => [...e.slice(-80), { kind: 'error', text: ev.message || 'Runner error' }]); return; }
    if (ev.type === 'done') {
      setRunning(false); setAwaiting(false);
      setEvents((e) => [...e.slice(-80), { kind: ev.cancelled ? 'error' : ev.code === 0 ? 'ok' : 'error', text: ev.cancelled ? 'Job stopped.' : ev.code === 0 ? 'Job finished — artefacts are ready to preview.' : `Job finished with exit code ${ev.code}. See the raw log for details.` }]);
      if (ev.code === 0 && !ev.cancelled) setStage('Ready');
      onDone();
      return;
    }
    if (ev.text) setEvents((e) => [...e.slice(-80), { kind: ev.type === 'stage' ? 'stage' : 'log', text: ev.type === 'stage' ? `▸ ${ev.stage}` : ev.text! }]);
  }, [onDone]);

  useEffect(() => { listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: 'smooth' }); }, [events]);

  const start = useCallback(async (req: JobRequest) => {
    try {
      esRef.current?.close();
      setEvents([]); setRaw(''); setStage(null); setAwaiting(false);
      const { job } = await postJson<{ job: { id: string } }>('/api/jobs', {
        runner: runnerId, courseCode, workflow: req.workflow,
        lecture: req.lecture || lecture || undefined, topic: topic || undefined,
        options: req.options || { videoTrack, duration }, checkpoints,
      });
      setJobId(job.id); setRunning(true);
      const es = new EventSource(`/api/jobs/${job.id}/events`);
      esRef.current = es;
      es.addEventListener('job', (m) => { try { pushEvent(JSON.parse((m as MessageEvent).data)); } catch { /* keep-alive */ } });
      onToast(`Started ${req.workflow} for ${courseCode} with ${runnerId}.`);
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not start job', true);
    }
  }, [courseCode, lecture, topic, checkpoints, videoTrack, duration, runnerId, pushEvent, onToast]);

  useEffect(() => { if (jobRequest) void start(jobRequest); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [jobRequest?.nonce]);

  const approve = async () => { if (jobId) { try { await api(`/api/jobs/${jobId}/approve`, { method: 'POST', body: '{}' }); } catch (e) { onToast(e instanceof Error ? e.message : 'approve failed', true); } } };
  const stop = async () => { if (jobId) { try { await api(`/api/jobs/${jobId}/cancel`, { method: 'POST', body: '{}' }); onToast('Stop requested — SIGINT sent to the runner.'); } catch (e) { onToast(e instanceof Error ? e.message : 'stop failed', true); } } };
  const regenerate = () => jobId && void start({ workflow: mode === 'build-week' ? 'build-week' : workflow, nonce: Date.now() });

  const activeStep = STEPS.findIndex((s) => stage && s.match.test(stage));
  const isVideo = mode === 'single' && workflow === 'explainer-video';

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    void start({ workflow: mode === 'build-week' ? 'build-week' : workflow, nonce: Date.now() });
  };

  return (
    <Card className="animate-fade-up">
      <SectionTitle sub="One click runs the real repo workflow with your signed-in local CLI. You approve at every stage; nothing publishes itself.">
        Lecture &amp; Explainer Video Studio
      </SectionTitle>

      <div className="mb-4 flex flex-wrap gap-2" role="radiogroup" aria-label="Studio mode">
        {([['build-week', 'Full Lecture Week', '/build-week · stage approvals'], ['single', 'Single Deliverable', 'slides · notes · assignment · lab · GATE · video']] as const).map(([v, label, hint]) => (
          <button key={v} type="button" role="radio" aria-checked={mode === v} onClick={() => setMode(v)}
            className={cn('rounded-2xl px-4 py-2.5 text-left ring-1 ring-inset transition',
              mode === v ? 'bg-slate-900 text-white ring-slate-900 dark:bg-slate-100 dark:text-slate-900 dark:ring-slate-100'
                : 'bg-slate-50 text-slate-700 ring-slate-200 hover:bg-slate-100 dark:bg-slate-800 dark:text-slate-200 dark:ring-slate-700')}>
            <span className="block text-sm font-semibold">{label}</span>
            <span className={cn('block text-xs', mode === v ? 'opacity-70' : 'text-slate-400')}>{hint}</span>
          </button>
        ))}
      </div>

      <form onSubmit={submit} className="grid gap-3 md:grid-cols-3">
        {mode === 'single' && (
          <Field label="Deliverable">
            <select value={workflow} onChange={(e) => setWorkflow(e.target.value)} className={fieldCls}>
              {workflows.filter((w) => w.mode === 'single').map((w) => <option key={w.id} value={w.id}>{w.label} ({w.skill})</option>)}
            </select>
          </Field>
        )}
        <Field label="Lecture">
          <select value={lecture} onChange={(e) => setLecture(e.target.value)} className={fieldCls}>
            {lectures.length === 0 && <option value="">(no lectures yet — topic below becomes the brief)</option>}
            {lectures.map((l) => <option key={l.id} value={l.id}>{l.number} — {l.title}</option>)}
          </select>
        </Field>
        <Field label="Topic / concept (optional)">
          <input value={topic} onChange={(e) => setTopic(e.target.value)} placeholder="e.g. Belady's anomaly, SRTF starvation" className={fieldCls} />
        </Field>

        {isVideo && (
          <div className="grid gap-3 rounded-2xl border border-dashed border-amber-300 bg-amber-50/70 p-4 dark:border-amber-800 dark:bg-amber-950/20 md:col-span-3 md:grid-cols-3">
            <Field label="Visual track">
              <select value={videoTrack} onChange={(e) => setVideoTrack(e.target.value)} className={fieldCls}>
                <option>Manim</option><option>Blender</option><option>React/Motion</option><option>Hybrid</option>
              </select>
            </Field>
            <Field label="Target duration">
              <select value={duration} onChange={(e) => setDuration(e.target.value)} className={fieldCls}>
                <option>60-90s micro-explainer</option><option>2-3 min</option><option>5-min deep dive</option>
              </select>
            </Field>
            <p className="self-center text-[13px] leading-relaxed text-amber-900 dark:text-amber-200">
              Stage 1 writes the narration script + storyboard to <code className="rounded bg-amber-100 px-1 dark:bg-amber-900">Videos/{courseCode}/</code> and stops for your approval before any rendering.
            </p>
          </div>
        )}

        <label className="flex items-center gap-2 text-sm text-slate-600 dark:text-slate-300 md:col-span-2">
          <input type="checkbox" checked={checkpoints} onChange={(e) => setCheckpoints(e.target.checked)} className="h-4 w-4 rounded accent-slate-900" />
          Pause for my approval at each stage checkpoint
        </label>
        <button type="submit" disabled={running} className={cn(btnPrimary, 'w-full')}>
          <Play className="h-4 w-4" /> {mode === 'build-week' ? 'Build this lecture week' : 'Generate deliverable'}
        </button>
      </form>

      {/* Stepper */}
      <ol className="mt-6 flex flex-wrap gap-1.5" aria-label="Workflow stages">
        {STEPS.map((s, i) => {
          const Icon = s.icon;
          const done = activeStep > i || (stage === 'Ready' && i < STEPS.length - 1);
          const active = activeStep === i;
          return (
            <li key={s.label} className={cn(
              'flex flex-1 basis-36 items-center gap-2 rounded-xl px-3 py-2.5 text-[13px] font-semibold ring-1 ring-inset transition',
              done ? 'bg-emerald-50 text-emerald-800 ring-emerald-600/20 dark:bg-emerald-950/50 dark:text-emerald-300'
                : active ? 'bg-slate-900 text-white ring-slate-900 dark:bg-slate-100 dark:text-slate-900'
                : 'bg-slate-50 text-slate-400 ring-slate-200 dark:bg-slate-800/60 dark:text-slate-500 dark:ring-slate-700',
            )}>
              {done ? <Check className="h-4 w-4 shrink-0" /> : <Icon className="h-4 w-4 shrink-0" />}
              <span className="leading-tight">{s.label}</span>
            </li>
          );
        })}
      </ol>

      <div className="mt-4 flex flex-wrap items-center gap-2">
        <button type="button" onClick={approve} disabled={!awaiting} className={btnPrimary}><Check className="h-4 w-4" /> Approve &amp; Continue</button>
        <button type="button" onClick={regenerate} disabled={!jobId} className={btnGhost}><RotateCcw className="h-4 w-4" /> Regenerate stage</button>
        <button type="button" onClick={stop} disabled={!running && !awaiting} className="inline-flex items-center gap-2 rounded-xl px-3 py-2 text-sm font-semibold text-red-700 ring-1 ring-inset ring-red-200 transition hover:bg-red-50 disabled:cursor-not-allowed disabled:opacity-40 dark:text-red-300 dark:ring-red-900 dark:hover:bg-red-950">
          <OctagonPause className="h-4 w-4" /> Stop
        </button>
        <span className="text-[13px] text-slate-400">
          {running ? (awaiting ? 'Paused — waiting for your approval.' : <>Running with <strong>{runnerId}</strong>…</>) : jobId ? 'Job finished.' : 'No job running yet.'}
        </span>
      </div>

      <div ref={listRef} className="mt-3 max-h-56 space-y-1.5 overflow-auto pr-1" aria-live="polite">
        {events.length === 0 && <p className="text-sm text-slate-400">Stage updates will appear here in plain language — raw runner JSON stays hidden in the Inspector below.</p>}
        {events.map((e, i) => (
          <div key={i} className={cn(
            'rounded-lg px-3 py-2 text-sm',
            e.kind === 'checkpoint' && 'bg-amber-50 font-semibold text-amber-900 ring-1 ring-inset ring-amber-600/20 dark:bg-amber-950/50 dark:text-amber-200',
            e.kind === 'stage' && 'font-semibold text-slate-800 dark:text-slate-100',
            e.kind === 'error' && 'text-red-700 dark:text-red-300',
            e.kind === 'ok' && 'text-emerald-700 dark:text-emerald-300',
            e.kind === 'log' && 'text-slate-500 dark:text-slate-400',
          )}>{e.text}</div>
        ))}
      </div>

      <details className="mt-3 rounded-xl ring-1 ring-inset ring-slate-200 dark:ring-slate-700">
        <summary className="flex cursor-pointer items-center gap-2 px-3.5 py-2.5 text-sm font-semibold text-slate-600 dark:text-slate-300">
          <Terminal className="h-4 w-4" /> Inspector — raw runner log
        </summary>
        <pre className="max-h-72 overflow-auto whitespace-pre-wrap break-words px-3.5 pb-3 font-mono text-[11px] leading-relaxed text-slate-500 dark:text-slate-400">{raw || '—'}</pre>
      </details>

      <p className="mt-3 flex items-start gap-1.5 text-xs text-slate-400">
        <ListChecks className="mt-0.5 h-3.5 w-3.5 shrink-0" />
        Quality gate ≥80/100 applies before anything is marked Ready. Solution keys and handouts never reach <code className="rounded bg-slate-100 px-1 dark:bg-slate-800">docs/</code>.
      </p>
    </Card>
  );
}
