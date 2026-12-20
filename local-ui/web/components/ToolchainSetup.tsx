'use client';
import { useCallback, useEffect, useState } from 'react';
import { CircleCheck, Download, LoaderCircle, RefreshCw, Wrench, X } from 'lucide-react';
import type { DoctorData, ToolPlanResponse } from '@/lib/api';
import { api } from '@/lib/api';
import { IconTile, Tag, btnGhost, btnPrimary, cn } from './ui';
import { ToolInstallLog, useToolInstall } from './ToolInstaller';

/**
 * First-run (and on-demand) toolchain setup: shows what's missing, lets the
 * instructor install it with one click, and streams the installer output.
 */
export type ToolchainCloseReason = 'done' | 'skip' | 'dismiss';

export function ToolchainSetup({ open, onClose, onChanged }: { open: boolean; onClose: (reason?: ToolchainCloseReason) => void; onChanged?: () => void }) {
  const [doctor, setDoctor] = useState<DoctorData | null>(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState('');
  const [summary, setSummary] = useState('');
  const installer = useToolInstall();

  const load = useCallback(async () => {
    setLoading(true); setErr('');
    try { setDoctor(await api<DoctorData>('/api/doctor')); }
    catch (e) { setErr(e instanceof Error ? e.message : 'Could not check tools'); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { if (open) void load(); }, [open, load]);

  if (!open) return null;

  const binaries = doctor?.binaries || [];
  const missing = binaries.filter((b) => !b.installed);
  const installed = binaries.filter((b) => b.installed);
  const missingInstallable = missing.filter((b) => b.install?.installable);
  const busy = installer.state.status === 'running';
  const runnerInstalled = binaries.some((b) => b.install?.runner && b.installed);
  const xelatexOk = binaries.some((b) => b.id === 'xelatex' && b.installed);
  const readyToTeach = xelatexOk && runnerInstalled;

  const installOne = async (id: string, label: string) => {
    const ok = await installer.install(id, label);
    if (ok) { await load(); onChanged?.(); }
  };
  const installAll = async () => {
    // Continue past failures: one broken download must not strand the rest.
    const done: string[] = [];
    const failed: string[] = [];
    for (const b of missingInstallable) {
      const ok = await installer.install(b.id, b.label);
      (ok ? done : failed).push(b.label);
    }
    setSummary(
      failed.length
        ? `Installed: ${done.join(', ') || 'none'}. Failed: ${failed.join(', ')} — see the log above, then retry or install manually.`
        : `Installed everything missing${done.length ? `: ${done.join(', ')}` : ''}.`,
    );
    await load();
    onChanged?.();
  };

  return (
    <div className="fixed inset-0 z-[70] grid place-items-center p-4" role="dialog" aria-modal="true" aria-label="Toolchain setup">
      <button type="button" aria-label="Close setup" onClick={() => onClose('dismiss')} className="absolute inset-0 bg-slate-950/55 backdrop-blur-md" />
      <div className="animate-scale-in relative flex max-h-[88vh] w-full max-w-2xl flex-col overflow-hidden rounded-[28px] bg-white/95 shadow-[0_40px_90px_-20px_rgba(15,23,42,0.55)] ring-1 ring-white/60 backdrop-blur-2xl dark:bg-slate-900/95 dark:ring-white/10">
        <div className="flex items-start justify-between gap-3 border-b border-stone-900/[0.07] px-6 py-4 dark:border-white/[0.07]">
          <div className="flex items-start gap-3">
            <IconTile tone="amber"><Wrench className="h-5 w-5" /></IconTile>
            <div>
              <p className="text-[10.5px] font-semibold uppercase tracking-[0.12em] text-amber-700 dark:text-amber-400">First-run setup</p>
              <h2 className="mt-0.5 font-serif text-[1.3rem] font-semibold tracking-tight text-slate-900 dark:text-white">Install your toolchain</h2>
              <p className="mt-1 max-w-lg text-[12.5px] leading-relaxed text-slate-500 dark:text-slate-400">
                The studio runs real tools on this machine. Install what is missing here — or skip and do it later from <strong className="font-semibold text-slate-600 dark:text-slate-300">Doctor</strong>.
              </p>
            </div>
          </div>
          <button type="button" onClick={() => onClose('dismiss')} aria-label="Close" className="grid h-8 w-8 shrink-0 place-items-center rounded-full text-slate-600 dark:text-slate-400 transition hover:bg-stone-100 dark:hover:bg-white/10">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="overflow-y-auto px-6 py-5">
          {err && <p className="mb-3 rounded-xl bg-red-50 px-3 py-2 text-sm text-red-700 dark:bg-red-950/60 dark:text-red-300">{err}</p>}

          {loading && !doctor ? (
            <p className="inline-flex items-center gap-2 text-sm text-slate-600 dark:text-slate-400"><LoaderCircle className="h-4 w-4 animate-spin" /> Checking this machine…</p>
          ) : (
            <>
              {/* Readiness banner */}
              {readyToTeach ? (
                <div className="mb-4 flex items-start gap-2.5 rounded-2xl bg-emerald-50/80 px-4 py-3 text-[13px] text-emerald-800 ring-1 ring-inset ring-emerald-600/15 dark:bg-emerald-500/[0.08] dark:text-emerald-300 dark:ring-emerald-400/20">
                  <CircleCheck className="mt-0.5 h-4 w-4 shrink-0" />
                  <span><strong>Ready to teach.</strong> XeLaTeX and at least one AI runner are installed.</span>
                </div>
              ) : (
                <div className="mb-4 rounded-2xl bg-amber-50/80 px-4 py-3 text-[13px] text-amber-900 ring-1 ring-inset ring-amber-600/15 dark:bg-amber-500/[0.08] dark:text-amber-200 dark:ring-amber-400/20">
                  <strong>Still needed:</strong>{' '}
                  {[!xelatexOk && 'XeLaTeX (for compiling PDFs)', !runnerInstalled && 'one AI runner (Claude Code, Codex or OpenCode)'].filter(Boolean).join(' · ')}
                </div>
              )}

              {/* Missing tools */}
              {missing.length === 0 ? (
                <p className="mb-4 inline-flex items-center gap-2 text-sm font-medium text-emerald-700 dark:text-emerald-300"><CircleCheck className="h-4 w-4" /> Every tool is installed.</p>
              ) : (
                <div className="mb-4">
                  <p className="mb-2 text-[10.5px] font-semibold uppercase tracking-[0.12em] text-slate-600 dark:text-slate-400">Missing — install now</p>
                  <ul className="space-y-2">
                    {missing.map((b) => {
                      const plan = b.install;
                      const active = installer.state.tool === b.id && installer.state.status === 'running';
                      const needed = Boolean(plan?.required || plan?.runner);
                      return (
                        <li key={b.id} className="rounded-2xl bg-white/70 p-3.5 ring-1 ring-inset ring-stone-900/[0.075] dark:bg-white/[0.03] dark:ring-white/10">
                          <div className="flex flex-wrap items-start gap-3">
                            <div className="min-w-0 flex-1">
                              <p className="flex flex-wrap items-center gap-2 text-[13.5px] font-semibold text-slate-800 dark:text-slate-100">
                                {b.label}
                                {needed ? <Tag tone={plan?.required ? 'warn' : 'accent'}>{plan?.required ? 'required' : 'choose one'}</Tag> : <Tag tone="mut">optional</Tag>}
                              </p>
                              <p className="mt-0.5 text-[12px] leading-relaxed text-slate-500 dark:text-slate-400">{plan?.note || b.remediation}</p>
                              {plan?.preview && (
                                <code className="mt-1.5 block truncate rounded-lg bg-stone-100/70 px-2 py-1 font-mono text-[10.5px] text-slate-500 dark:bg-white/[0.05] dark:text-slate-400" title={plan.preview}>{plan.preview}</code>
                              )}
                              {!plan?.installable && plan?.reason && <p className="mt-1 text-[11.5px] text-amber-700 dark:text-amber-300">{plan.reason}</p>}
                            </div>
                            {plan?.installable ? (
                              <button type="button" disabled={busy} onClick={() => void installOne(b.id, b.label)}
                                className={cn(needed ? btnPrimary : btnGhost, 'shrink-0 px-3.5 py-2 text-[12.5px]')}>
                                {active ? <LoaderCircle className="h-3.5 w-3.5 animate-spin" /> : <Download className="h-3.5 w-3.5" />}
                                {active ? 'Installing…' : 'Install'}
                              </button>
                            ) : (
                              <span className="shrink-0 self-center text-[11.5px] text-slate-600 dark:text-slate-400">manual install</span>
                            )}
                          </div>
                        </li>
                      );
                    })}
                  </ul>
                </div>
              )}

              <ToolInstallLog installer={installer} className="mb-4" />
              {summary && <p className="mb-4 rounded-xl bg-stone-100/80 px-3 py-2 text-[12.5px] text-slate-600 dark:bg-white/[0.05] dark:text-slate-300">{summary}</p>}

              {installed.length > 0 && (
                <div>
                  <p className="mb-1.5 text-[10.5px] font-semibold uppercase tracking-[0.12em] text-slate-600 dark:text-slate-400">Installed on this machine</p>
                  <div className="flex flex-wrap gap-1.5">
                    {installed.map((b) => (
                      <Tag key={b.id} tone="ok"><CircleCheck className="h-3 w-3" /> {b.label}</Tag>
                    ))}
                  </div>
                </div>
              )}
            </>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2 border-t border-stone-900/[0.07] px-6 py-4 dark:border-white/[0.07]">
          {missingInstallable.length > 0 && (
            <button type="button" disabled={busy || loading} onClick={() => void installAll()} className={btnPrimary}>
              {busy ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Download className="h-4 w-4 text-amber-300 dark:text-amber-600" />}
              Install all missing ({missingInstallable.length})
            </button>
          )}
          <button type="button" disabled={busy} onClick={() => void load()} className={btnGhost}>
            <RefreshCw className="h-4 w-4" /> Re-check
          </button>
          <button type="button" onClick={() => onClose(readyToTeach ? 'done' : 'skip')} className="ml-auto rounded-xl px-3.5 py-2 text-[13px] font-semibold text-slate-500 transition hover:bg-stone-100 hover:text-slate-800 dark:text-slate-400 dark:hover:bg-white/10">
            {readyToTeach ? 'Done' : 'Skip for now'}
          </button>
        </div>
      </div>
    </div>
  );
}
