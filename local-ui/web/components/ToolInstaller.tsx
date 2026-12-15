'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Check, CircleAlert, LoaderCircle, Terminal } from 'lucide-react';
import { api, postJson } from '@/lib/api';
import { cn } from '@/components/ui';

export interface InstallState {
  tool: string | null;
  label: string;
  status: 'idle' | 'running' | 'done' | 'failed';
  logs: string[];
  exitCode: number | null;
}

const OVERALL_TIMEOUT_MS = 2 * 60 * 60 * 1000;

/**
 * Starts a whitelisted toolchain install on the local daemon and streams its
 * output. Used by Doctor and the first-run toolchain setup modal.
 *
 * SSE is the primary channel, but a status poll runs alongside it: if the
 * EventSource drops (proxy hiccup, laptop sleep), polling the task endpoint
 * still resolves the install instead of spinning forever. The socket is
 * closed and polling stopped on unmount/dispose.
 */
export function useToolInstall() {
  const [state, setState] = useState<InstallState>({ tool: null, label: '', status: 'idle', logs: [], exitCode: null });
  const esRef = useRef<EventSource | null>(null);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const cleanup = useCallback(() => {
    esRef.current?.close();
    esRef.current = null;
    if (pollRef.current) { clearInterval(pollRef.current); pollRef.current = null; }
    if (timerRef.current) { clearTimeout(timerRef.current); timerRef.current = null; }
  }, []);

  useEffect(() => cleanup, [cleanup]);

  const install = useCallback((tool: string, label?: string): Promise<boolean> => new Promise((resolve) => {
    cleanup();
    setState({ tool, label: label || tool, status: 'running', logs: [], exitCode: null });
    let settled = false;
    const finish = (ok: boolean, code: number | null, extraLog?: string) => {
      if (settled) return;
      settled = true;
      cleanup();
      setState((s) => ({ ...s, status: ok ? 'done' : 'failed', exitCode: code, logs: extraLog ? [...s.logs.slice(-120), extraLog] : s.logs }));
      resolve(ok);
    };
    void (async () => {
      try {
        const out = await postJson<{ task: { id: string } }>('/api/tools/install', { tool });
        const taskId = out.task.id;
        timerRef.current = setTimeout(() => finish(false, null, '✗ Timed out waiting for the installer — check Doctor after a few minutes; the install may still finish in the background.'), OVERALL_TIMEOUT_MS);

        // Status polling fallback (also keeps logs fresh if SSE stalls).
        pollRef.current = setInterval(() => {
          void api<{ task: { status: string; exitCode: number | null }; logs: string[] }>(`/api/tools/install/${encodeURIComponent(taskId)}`)
            .then((r) => {
              if (settled) return;
              if (r.logs?.length) setState((s) => (s.status === 'running' ? { ...s, logs: r.logs.slice(-120) } : s));
              if (r.task.status !== 'running' && r.task.status !== 'queued') {
                finish(r.task.status === 'done', r.task.exitCode);
              }
            })
            .catch(() => { /* transient — keep polling/SSE alive */ });
        }, 3000);

        const es = new EventSource(`/api/tools/install/${encodeURIComponent(taskId)}/events`);
        esRef.current = es;
        es.addEventListener('install', (m) => {
          try {
            const ev = JSON.parse((m as MessageEvent).data);
            if (ev.type === 'log') {
              setState((s) => ({ ...s, logs: [...s.logs.slice(-120), String(ev.line)] }));
            } else if (ev.type === 'done') {
              finish(ev.code === 0, ev.code ?? null);
            }
          } catch { /* keep-alive */ }
        });
        es.onerror = () => { /* SSE will retry; the poll above is the safety net — don't swallow silently forever */ };
      } catch (e) {
        const msg = e instanceof Error ? e.message : 'install could not start';
        setState((s) => ({ ...s, status: 'failed', logs: [...s.logs, `✗ ${msg}`] }));
        finish(false, null);
      }
    })();
  }), [cleanup]);

  const dispose = useCallback(() => { cleanup(); }, [cleanup]);
  return { state, install, dispose };
}

export type ToolInstallerApi = ReturnType<typeof useToolInstall>;

export function ToolInstallLog({ installer, className }: { installer: ToolInstallerApi; className?: string }) {
  const s = installer.state;
  if (s.status === 'idle') return null;
  const running = s.status === 'running';
  const ok = s.status === 'done';
  return (
    <div className={cn(
      'overflow-hidden rounded-2xl ring-1 ring-inset',
      running ? 'bg-slate-950 ring-slate-800 text-slate-200'
        : ok ? 'bg-emerald-50/70 ring-emerald-600/15 dark:bg-emerald-500/[0.07] dark:ring-emerald-400/20'
          : 'bg-red-50/70 ring-red-600/15 dark:bg-red-500/[0.07] dark:ring-red-400/20',
      className,
    )} aria-live="polite">
      <div className={cn('flex items-center gap-2 border-b px-3.5 py-2 text-[12.5px] font-semibold',
        running ? 'border-white/10 text-amber-300' : ok ? 'border-emerald-600/15 text-emerald-800 dark:text-emerald-300' : 'border-red-600/15 text-red-700 dark:text-red-300')}>
        {running ? <LoaderCircle className="h-3.5 w-3.5 animate-spin" />
          : ok ? <Check className="h-3.5 w-3.5" /> : <CircleAlert className="h-3.5 w-3.5" />}
        <span className="truncate">{s.label} — {running ? 'installing…' : ok ? 'installed ✓' : `install failed${s.exitCode != null ? ` (exit ${s.exitCode})` : ''}`}</span>
        <Terminal className="ml-auto h-3.5 w-3.5 opacity-50" />
      </div>
      <pre className={cn('max-h-40 overflow-auto whitespace-pre-wrap break-words px-3.5 py-2.5 font-mono text-[11px] leading-relaxed',
        running ? 'text-slate-300' : 'text-slate-600 dark:text-slate-300')}>
        {s.logs.length ? s.logs.slice(-40).join('\n') : (running ? 'Starting installer…' : 'No output.')}
      </pre>
    </div>
  );
}
