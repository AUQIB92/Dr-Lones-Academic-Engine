'use client';
import { useEffect } from 'react';
import { CircleDollarSign, Coins, X } from 'lucide-react';
import type { UsageReport } from '@/lib/api';
import { formatExact, formatTokens, formatUsd } from '@/lib/usage';
import { cn } from '@/components/ui';

function Stat({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="rounded-2xl bg-gradient-to-b from-white/80 to-stone-50/70 px-4 py-3 ring-1 ring-inset ring-stone-900/[0.075] shadow-[0_1px_2px_rgba(15,23,42,0.03)] dark:from-white/[0.05] dark:to-transparent dark:ring-white/10">
      <p className="text-[11px] font-semibold uppercase tracking-[0.11em] text-slate-600 dark:text-slate-400">{label}</p>
      <p className="mt-1 font-serif text-[1.75rem] font-semibold leading-none tracking-tight text-slate-900 dark:text-white">{value}</p>
      {sub && <p className="mt-0.5 truncate text-[12px] text-slate-600 dark:text-slate-400">{sub}</p>}
    </div>
  );
}

export function UsageDialog({ open, usage, onClose }: { open: boolean; usage: UsageReport | null; onClose: () => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    if (open) window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);
  if (!open) return null;

  const total = usage?.total;
  const courses = Object.entries(usage?.byCourse || {}).filter(([, v]) => v.jobs > 0).sort((a, b) => b[1].costUsd - a[1].costUsd || b[1].totalTokens - a[1].totalTokens);
  const entries = usage?.entries || [];

  return (
    <div className="fixed inset-0 z-[60] grid place-items-center p-4" role="dialog" aria-modal="true" aria-label="Token and cost usage">
      <button type="button" aria-label="Close usage dialog" onClick={onClose} className="absolute inset-0 bg-slate-950/50 backdrop-blur-md" />
      <div className="animate-scale-in relative flex max-h-[86vh] w-full max-w-2xl flex-col overflow-hidden rounded-[28px] bg-white/95 shadow-[0_40px_90px_-20px_rgba(15,23,42,0.55)] ring-1 ring-white/60 backdrop-blur-2xl dark:bg-slate-900/95 dark:ring-white/10">
        <div className="flex items-start justify-between gap-3 border-b border-stone-100 px-6 py-4 dark:border-slate-800">
          <div>
            <p className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.12em] text-amber-700 dark:text-amber-400">
              <Coins className="h-4 w-4" /> Usage
            </p>
            <h2 className="mt-0.5 font-serif text-lg font-semibold text-slate-900 dark:text-white">Token &amp; cost tracker</h2>
            <p className="mt-0.5 text-[12.5px] text-slate-500 dark:text-slate-400">Every AI run is recorded from the runner&rsquo;s own usage output — stored locally in <code className="font-mono text-[11.5px]">.studio/usage.json</code>.</p>
          </div>
          <button type="button" onClick={onClose} aria-label="Close" className="grid h-8 w-8 shrink-0 place-items-center rounded-lg text-slate-600 dark:text-slate-400 transition hover:bg-stone-100 dark:hover:bg-slate-800">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="overflow-y-auto px-6 py-5">
          {!total || total.jobs === 0 ? (
            <div className="rounded-2xl border border-dashed border-stone-300 px-5 py-8 text-center text-sm text-slate-500 dark:border-slate-600 dark:text-slate-400">
              No tracked runs yet. Token and cost usage is recorded automatically after each AI skill run (planning, structuring, slides, notes…).
            </div>
          ) : (
            <div className="space-y-5">
              <div className="grid gap-2.5 sm:grid-cols-3">
                <Stat label="Estimated cost" value={formatUsd(total.costUsd)} sub={`${total.jobs} tracked run${total.jobs === 1 ? '' : 's'}`} />
                <Stat label="Total tokens" value={formatTokens(total.totalTokens)} sub={`${formatExact(total.totalTokens)} tokens`} />
                <div className="rounded-2xl bg-gradient-to-b from-white/80 to-stone-50/70 px-4 py-3 ring-1 ring-inset ring-stone-900/[0.075] shadow-[0_1px_2px_rgba(15,23,42,0.03)] dark:from-white/[0.05] dark:to-transparent dark:ring-white/10">
                  <p className="text-[11px] font-semibold uppercase tracking-[0.11em] text-slate-600 dark:text-slate-400">Token breakdown</p>
                  <ul className="mt-1.5 space-y-0.5 text-[12.5px] text-slate-600 dark:text-slate-300">
                    <li className="flex justify-between gap-2"><span>Input</span><span className="font-mono">{formatTokens(total.inputTokens)}</span></li>
                    <li className="flex justify-between gap-2"><span>Output</span><span className="font-mono">{formatTokens(total.outputTokens)}</span></li>
                    {(total.reasoningTokens > 0) && <li className="flex justify-between gap-2"><span>Reasoning</span><span className="font-mono">{formatTokens(total.reasoningTokens)}</span></li>}
                    <li className="flex justify-between gap-2"><span>Cache read / write</span><span className="font-mono">{formatTokens(total.cacheReadTokens)} / {formatTokens(total.cacheWriteTokens)}</span></li>
                  </ul>
                </div>
              </div>

              {courses.length > 0 && (
                <div>
                  <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-[0.11em] text-slate-600 dark:text-slate-400">By course</h3>
                  <div className="overflow-hidden rounded-2xl ring-1 ring-stone-900/10 dark:ring-slate-700">
                    <ul className="divide-y divide-stone-100 dark:divide-slate-800">
                      {courses.map(([code, v]) => (
                        <li key={code} className="flex items-center gap-3 px-4 py-2.5 text-[13px]">
                          <span className="w-24 shrink-0 font-mono text-[12px] font-bold text-amber-700 dark:text-amber-400">{code}</span>
                          <span className="flex-1 text-slate-600 dark:text-slate-300">{v.jobs} run{v.jobs === 1 ? '' : 's'}</span>
                          <span className="font-mono text-[12px] text-slate-500 dark:text-slate-400">{formatTokens(v.totalTokens)} tok</span>
                          <span className="w-16 text-right font-mono text-[12px] font-semibold text-slate-800 dark:text-slate-100">{formatUsd(v.costUsd)}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                </div>
              )}

              <div>
                <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-[0.11em] text-slate-600 dark:text-slate-400">Recent runs</h3>
                <div className="max-h-64 overflow-y-auto rounded-2xl ring-1 ring-stone-900/10 dark:ring-slate-700">
                  <table className="w-full text-left text-[12.5px]">
                    <thead className="sticky top-0 bg-stone-50 text-[10.5px] uppercase tracking-wide text-slate-600 dark:text-slate-400 dark:bg-slate-800">
                      <tr><th className="px-3.5 py-2 font-semibold">When</th><th className="px-3.5 py-2 font-semibold">Course</th><th className="px-3.5 py-2 font-semibold">Run</th><th className="px-3.5 py-2 text-right font-semibold">Tokens</th><th className="px-3.5 py-2 text-right font-semibold">Cost</th></tr>
                    </thead>
                    <tbody>
                      {entries.slice(0, 40).map((e) => (
                        <tr key={`${e.id}-${e.at}`} className="border-t border-stone-100 dark:border-slate-800">
                          <td className="whitespace-nowrap px-3.5 py-2 text-slate-600 dark:text-slate-400">{new Date(e.at).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })}</td>
                          <td className="whitespace-nowrap px-3.5 py-2 font-mono text-[11.5px] font-bold text-amber-700 dark:text-amber-400">{e.courseCode}</td>
                          <td className="max-w-[190px] truncate px-3.5 py-2 text-slate-600 dark:text-slate-300" title={e.label || e.workflow}>
                            <span className={cn('mr-1.5 inline-block h-1.5 w-1.5 rounded-full align-middle', e.status === 'done' ? 'bg-emerald-500' : e.status === 'cancelled' ? 'bg-stone-400' : 'bg-red-500')} />
                            {e.label || e.workflow} <span className="text-[11px] text-slate-600 dark:text-slate-400">· {e.runner}{e.model ? ` · ${e.model}` : ''}{e.variant ? `#${e.variant}` : ''}</span>
                          </td>
                          <td className="whitespace-nowrap px-3.5 py-2 text-right font-mono text-[11.5px] text-slate-500 dark:text-slate-400">{formatTokens(e.tokens?.totalTokens)}</td>
                          <td className="whitespace-nowrap px-3.5 py-2 text-right font-mono text-[11.5px] font-semibold text-slate-800 dark:text-slate-100">{formatUsd(e.costUsd)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}
        </div>

        <div className="flex items-start gap-2 border-t border-stone-100 px-6 py-3 text-[11.5px] leading-relaxed text-slate-600 dark:text-slate-400 dark:border-slate-800">
          <CircleDollarSign className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <span>Costs are the runners&rsquo; own reported estimates (Claude Code <code className="font-mono">total_cost_usd</code>, OpenCode per-step cost). Subscription-based CLIs may report $0 marginal cost while tokens are still tracked.</span>
        </div>
      </div>
    </div>
  );
}
