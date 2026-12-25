'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Check, CircleAlert, CircleStop, LoaderCircle } from 'lucide-react';
import type { JobUsage } from '@/lib/api';
import { api, postJson } from '@/lib/api';
import { cn } from '@/components/ui';
import { formatTokens, formatUsd } from '@/lib/usage';

export type RunSpec =
  | { kind: 'command'; options?: Record<string,string>; command: string; label: string }
  | { kind: 'workflow'; workflow: string; options?: Record<string, string>; lecture?: string; topic?: string; label: string };

export interface JobState {
  running: boolean;
  awaiting: boolean;
  stage: string | null;
  label: string;
  logs: string[];
  jobId: string | null;
  error: string | null;
  ok: boolean | null;
  usage: JobUsage | null;
}

const IDLE: JobState = { running: false, awaiting: false, stage: null, label: '', logs: [], jobId: null, error: null, ok: null, usage: null };

/**
 * Runs repo skills / studio workflows through the local daemon and streams
 * their progress. One job at a time per course (the daemon enforces the lock).
 */
export function useJobRunner(opts: { runnerId: string; courseCode: string; onFinished?: () => void; model?: string; variant?: string }) {
  const { runnerId, courseCode, model = '', variant = '' } = opts;
  const finishedRef = useRef(opts.onFinished);
  finishedRef.current = opts.onFinished;
  const [state, setState] = useState<JobState>(IDLE);
  const esRef = useRef<EventSource | null>(null);
  const jobIdRef = useRef<string | null>(null);

  useEffect(() => () => { esRef.current?.close(); }, []);

  const run = useCallback((spec: RunSpec): Promise<boolean> => new Promise((resolve) => {
    void (async () => {
      esRef.current?.close();
      setState({ ...IDLE, running: true, label: spec.label });
      try {
        const modelFields = { ...(model ? { model } : {}), ...(variant ? { variant } : {}) };
        const body = spec.kind === 'command'
          ? { command: spec.command, options: spec.options, runner: runnerId, courseCode, checkpoints: false, ...modelFields }
          : {
              workflow: spec.workflow, options: spec.options, lecture: spec.lecture, topic: spec.topic,
              runner: runnerId, courseCode, checkpoints: false, ...modelFields,
            };
        const out = spec.kind === 'command'
          ? await postJson<{ job: { id: string } }>('/api/command', body)
          : await postJson<{ job: { id: string } }>('/api/jobs', body);
        const id = out.job.id;
        jobIdRef.current = id;
        setState((s) => ({ ...s, jobId: id }));
        const es = new EventSource(`/api/jobs/${encodeURIComponent(id)}/events`);
        esRef.current = es;
        es.addEventListener('job', (m) => {
          let ev: any;
          try { ev = JSON.parse((m as MessageEvent).data); } catch { return; }
          if (ev.type === 'stage' && ev.stage) setState((s) => ({ ...s, stage: ev.stage }));
          else if (ev.type === 'usage' && ev.usage) setState((s) => ({ ...s, usage: ev.usage }));
          else if (ev.type === 'checkpoint') setState((s) => ({ ...s, awaiting: true }));
          else if (ev.type === 'approval') setState((s) => ({ ...s, awaiting: false }));
          else if (ev.type === 'error') setState((s) => ({ ...s, error: ev.message || 'Runner error', logs: [...s.logs.slice(-40), `✗ ${ev.message || 'Runner error'}`] }));
          else if (ev.type === 'log' && ev.text) {
            const t = String(ev.text).replace(/\s+/g, ' ').trim();
            if (t && !/^(system|assistant|result|user)$/i.test(t)) {
              setState((s) => ({ ...s, logs: [...s.logs.slice(-40), t.slice(0, 300)] }));
            }
          } else if (ev.type === 'done') {
            es.close(); esRef.current = null; jobIdRef.current = null;
            const ok = !ev.cancelled && ev.code === 0;
            setState((s) => ({
              ...s, running: false, awaiting: false, ok, stage: null,
              error: ok ? null : (s.error || (ev.cancelled ? 'Stopped' : `exited with code ${ev.code}`)),
            }));
            resolve(ok);
            finishedRef.current?.();
          }
        });
        es.onerror = () => { /* browser retries while the job runs; done closes it */ };
      } catch (e) {
        const msg = e instanceof Error ? e.message : 'could not start';
        setState({ ...IDLE, label: spec.label, error: msg, ok: false });
        resolve(false);
      }
    })();
  }), [runnerId, courseCode, model, variant]);

  const stop = useCallback(async () => {
    const id = jobIdRef.current;
    if (!id) return;
    try { await api(`/api/jobs/${encodeURIComponent(id)}/cancel`, { method: 'POST', body: '{}' }); } catch { /* ignore */ }
  }, []);
  const approve = useCallback(async () => {
    const id = jobIdRef.current;
    if (!id) return;
    try { await api(`/api/jobs/${encodeURIComponent(id)}/approve`, { method: 'POST', body: '{}' }); } catch { /* ignore */ }
  }, []);
  const reset = useCallback(() => setState(IDLE), []);

  return { state, run, stop, approve, reset };
}

export type JobRunner = ReturnType<typeof useJobRunner>;

/** Clean, readable progress card for any running/finished skill job. */
function fmtElapsed(ms: number): string {
  const sec = Math.max(0, Math.floor(ms / 1000));
  const mm = Math.floor(sec / 60);
  const ss = String(sec % 60).padStart(2, '0');
  return mm >= 60 ? `${Math.floor(mm / 60)}:${String(mm % 60).padStart(2, '0')}:${ss}` : `${mm}:${ss}`;
}

export function JobProgress({ job, title, className }: { job: JobRunner; title?: string; className?: string }) {
  const s = job.state;
  const startedRef = useRef<number | null>(null);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (s.running && !startedRef.current) startedRef.current = Date.now();
    if (!s.running) startedRef.current = null;
  }, [s.running]);
  useEffect(() => {
    if (!s.running) return;
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [s.running]);
  if (!s.running && s.ok === null && !s.error) return null;
  const done = !s.running && s.ok === true;
  const failed = !s.running && s.ok === false;
  return (
    <div className={cn(
      'rounded-2xl bg-white p-4 ring-1 ring-stone-900/10 dark:bg-slate-900 dark:ring-slate-800',
      failed && 'ring-red-300 dark:ring-red-900',
      done && 'ring-emerald-300 dark:ring-emerald-900',
      className,
    )} aria-live="polite">
      <div className="flex items-center gap-3">
        <span className={cn(
          'grid h-9 w-9 shrink-0 place-items-center rounded-xl',
          s.running ? 'bg-amber-50 text-amber-700 dark:bg-amber-950/60 dark:text-amber-300'
            : done ? 'bg-emerald-50 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300'
              : 'bg-red-50 text-red-700 dark:bg-red-950/60 dark:text-red-300',
        )}>
          {s.running ? <LoaderCircle className="h-5 w-5 animate-spin" /> : done ? <Check className="h-5 w-5" /> : <CircleAlert className="h-5 w-5" />}
        </span>
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-semibold text-slate-900 dark:text-white">{title || s.label || 'Working…'}</p>
          <p className="mt-0.5 truncate text-[12.5px] text-slate-500 dark:text-slate-400">
            {s.running ? (s.stage ? `${s.stage}…` : 'Starting…') : done ? 'This task finished.' : (s.error || 'Something went wrong')}
            {s.running && startedRef.current && (
              <span className="ml-2 whitespace-nowrap font-mono text-slate-400 dark:text-slate-500" title="Elapsed time — video renders and builds are multi-stage; the log below shows live progress">
                · {fmtElapsed(now - startedRef.current)}
              </span>
            )}
            {s.usage && s.usage.totalTokens > 0 && (
              <span className="ml-2 whitespace-nowrap text-slate-600 dark:text-slate-400" title={`${formatTokens(s.usage.inputTokens)} in · ${formatTokens(s.usage.outputTokens)} out · ${formatTokens(s.usage.cacheReadTokens)} cache read`}>
                · {formatTokens(s.usage.totalTokens)} tokens · {formatUsd(s.usage.costUsd)}
              </span>
            )}
          </p>
        </div>
        {s.running && (
          <div className="flex shrink-0 items-center gap-1.5">
            {s.awaiting && (
              <button type="button" onClick={() => void job.approve()} className="rounded-lg bg-amber-500 px-2.5 py-1.5 text-xs font-semibold text-slate-950 transition hover:bg-amber-400">
                Approve &amp; continue
              </button>
            )}
            <button type="button" onClick={() => void job.stop()} className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-semibold text-red-700 ring-1 ring-inset ring-red-200 transition hover:bg-red-50 dark:text-red-300 dark:ring-red-900 dark:hover:bg-red-950/40">
              <CircleStop className="h-3.5 w-3.5" /> Stop
            </button>
          </div>
        )}
      </div>
      {s.running && (
        <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-stone-100 dark:bg-slate-800" aria-hidden>
          <div className="h-full w-1/2 animate-pulse rounded-full bg-gradient-to-r from-amber-500 to-amber-300" />
        </div>
      )}
      {s.logs.length > 0 && (
        <div className="mt-3 max-h-24 space-y-1 overflow-y-auto rounded-xl bg-stone-50 px-3 py-2 font-mono text-[11px] leading-relaxed text-slate-500 dark:bg-slate-800/60 dark:text-slate-400">
          {s.logs.slice(-5).map((l, i) => <p key={i} className="truncate">{l}</p>)}
        </div>
      )}
    </div>
  );
}
