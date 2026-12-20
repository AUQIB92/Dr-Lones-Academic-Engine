'use client';
import { useEffect, useState } from 'react';
import { Check, SlidersHorizontal, X } from 'lucide-react';
import type { ModelChoice, RunnerInfo, RunnerOptionsResponse } from '@/lib/api';
import { btnGhost, cn, fieldCls } from '@/components/ui';

function Chip({ active, onClick, children, title }: { active: boolean; onClick: () => void; children: React.ReactNode; title?: string }) {
  return (
    <button type="button" onClick={onClick} title={title} aria-pressed={active}
      className={cn('rounded-full px-3 py-1 text-[12.5px] font-semibold transition ring-1 ring-inset',
        active ? 'bg-gradient-to-b from-[#125362] to-[#0b3441] text-white ring-slate-900 shadow-[0_8px_18px_-12px_rgba(15,23,42,0.8)] dark:bg-none dark:bg-white dark:text-slate-900 dark:ring-white/30'
          : 'bg-white text-slate-600 ring-stone-900/10 hover:bg-stone-50 dark:bg-slate-900 dark:text-slate-300 dark:ring-slate-700 dark:hover:bg-slate-800')}>
      {children}
    </button>
  );
}

/**
 * Model & variant picker for the agent CLIs (Claude Code, OpenCode, Codex).
 * Empty values mean "use the CLI's own default" (e.g. your Claude settings).
 */
export function ModelDialog({
  open, runners, runnerId, options, configs, onChange, onRunner, onClose,
}: {
  open: boolean;
  runners: RunnerInfo[];
  runnerId: string;
  options: RunnerOptionsResponse | null;
  configs: Record<string, ModelChoice>;
  onChange: (runner: string, next: ModelChoice) => void;
  onRunner: (runner: string) => void;
  onClose: () => void;
}) {
  const [tab, setTab] = useState(runnerId);

  useEffect(() => { if (open) setTab(runnerId); }, [open, runnerId]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    if (open) window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);
  if (!open) return null;

  const spec = options?.runners?.[tab];
  const cfg = configs[tab] || { model: '', variant: '' };
  const set = (patch: Partial<ModelChoice>) => onChange(tab, { ...cfg, ...patch });
  const runnerMeta = runners.find((r) => r.id === tab);
  const modelList = spec?.models || [];
  const variantList = spec?.variants || [];
  const tooManyModels = modelList.length > 8;
  const chooseVariant = (variant: string) => {
    // OpenCode encodes the variant in --model provider/model#variant. If the
    // user keeps the CLI default model, choosing a variant was silently lost.
    const defaultableModel = tab === 'opencode' && !cfg.model
      ? modelList.find((m) => m.value)?.value || ''
      : cfg.model;
    set({ model: defaultableModel, variant });
  };

  return (
    <div className="fixed inset-0 z-[60] grid place-items-center p-4" role="dialog" aria-modal="true" aria-label="Model and variant settings">
      <button type="button" aria-label="Close model dialog" onClick={onClose} className="absolute inset-0 bg-slate-950/50 backdrop-blur-md" />
      <div className="animate-scale-in relative flex max-h-[88vh] w-full max-w-lg flex-col overflow-hidden rounded-[28px] bg-white/95 shadow-[0_40px_90px_-20px_rgba(15,23,42,0.55)] ring-1 ring-white/60 backdrop-blur-2xl dark:bg-slate-900/95 dark:ring-white/10">
        <div className="flex items-start justify-between gap-3 border-b border-stone-100 px-6 py-4 dark:border-slate-800">
          <div>
            <p className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.12em] text-amber-700 dark:text-amber-400">
              <SlidersHorizontal className="h-4 w-4" /> Agent &amp; model
            </p>
            <h2 className="mt-0.5 font-serif text-[1.15rem] font-semibold tracking-tight text-slate-900 dark:text-white">Agent, model &amp; variant</h2>
            <p className="mt-0.5 text-[12.5px] leading-relaxed text-slate-500 dark:text-slate-400">Pick the agent that runs your skills and the model / variant it uses. Applies to the next AI run — empty fields use the CLI&rsquo;s own defaults.</p>
          </div>
          <button type="button" onClick={onClose} aria-label="Close" className="grid h-8 w-8 shrink-0 place-items-center rounded-lg text-slate-400 transition hover:bg-stone-100 dark:hover:bg-slate-800">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="overflow-y-auto px-6 py-5">
          {/* Runner tabs */}
          <div className="mb-2 text-[10.5px] font-semibold uppercase tracking-[0.11em] text-slate-400">Agent</div>
          <div className="mb-5 flex flex-wrap gap-1.5" role="tablist" aria-label="Agent">
            {runners.map((r) => (
              <button key={r.id} type="button" role="tab" aria-selected={tab === r.id} onClick={() => { setTab(r.id); onRunner(r.id); }}
                className={cn('inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-[12.5px] font-semibold transition ring-1 ring-inset',
                  tab === r.id ? 'bg-gradient-to-b from-[#125362] to-[#0b3441] text-white ring-slate-900 shadow-[0_8px_18px_-12px_rgba(15,23,42,0.8)] dark:bg-none dark:bg-white dark:text-slate-900 dark:ring-white/30'
                    : 'bg-white text-slate-600 ring-stone-900/10 hover:bg-stone-50 dark:bg-slate-900 dark:text-slate-300 dark:ring-slate-700 dark:hover:bg-slate-800')}>
                <span className={cn('h-1.5 w-1.5 rounded-full', r.installed ? 'bg-emerald-500' : 'bg-red-400')} aria-hidden />
                {r.label}
                
              </button>
            ))}
          </div>

          {!spec ? (
            <p className="text-sm text-slate-400">Loading available models…</p>
          ) : (
            <div className="space-y-4">
              {runnerMeta && !runnerMeta.installed && (
                <p className="rounded-xl bg-amber-50 px-3 py-2 text-[12.5px] text-amber-800 ring-1 ring-inset ring-amber-600/20 dark:bg-amber-950/40 dark:text-amber-200">
                  {runnerMeta.label} isn&rsquo;t installed on this machine yet — settings are saved and used once it is.
                </p>
              )}

              {/* Model */}
              <div>
                <label className="block text-[13px] font-semibold text-slate-700 dark:text-slate-200" htmlFor={`model-${tab}`}>{spec.modelLabel}</label>
                {!tooManyModels && (
                  <div className="mb-2 mt-1.5 flex flex-wrap gap-1.5">
                    {modelList.map((m) => (
                      <Chip key={m.value || 'default'} active={cfg.model === m.value} onClick={() => set({ model: m.value })}
                        title={m.label}>
                        {m.value ? m.value.split(' — ')[0] : 'Default'}
                      </Chip>
                    ))}
                  </div>
                )}
                <input
                  id={`model-${tab}`} value={cfg.model}
                  onChange={(e) => set({ model: e.target.value })}
                  list={`model-dl-${tab}`} spellCheck={false} autoComplete="off" autoCapitalize="off"
                  placeholder={spec.models[0]?.value || 'CLI default'}
                  className={cn(fieldCls, 'font-mono !text-[12.5px]')}
                />
                <datalist id={`model-dl-${tab}`}>
                  {modelList.filter((m) => m.value).map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
                </datalist>
                <p className="mt-1 text-[12px] text-slate-400">
                  {tab === 'claude-code' && 'Alias (fable · opus · sonnet) or a full model name — empty uses your ~/.claude settings.'}
                  {tab === 'opencode' && `${Math.max(0, modelList.length - 1)} models reported by OpenCode — type to search, format provider/model.`}
                  {tab === 'codex' && 'Model name for codex exec (or leave empty for its default).'}
                </p>
              </div>

              {/* Variant / effort */}
              <div>
                <label className="block text-[13px] font-semibold text-slate-700 dark:text-slate-200" htmlFor={`variant-${tab}`}>{spec.variantLabel}</label>
                <div className="mb-2 mt-1.5 flex flex-wrap gap-1.5">
                  {variantList.map((v) => (
                    <Chip key={v.value || 'default'} active={cfg.variant === v.value} onClick={() => chooseVariant(v.value)}>
                      {v.value || 'Default'}
                    </Chip>
                  ))}
                </div>
                <input
                  id={`variant-${tab}`} value={cfg.variant}
                  onChange={(e) => chooseVariant(e.target.value)}
                  list={`variant-dl-${tab}`} spellCheck={false} autoComplete="off" autoCapitalize="off"
                  placeholder={spec.variants[0]?.value || 'CLI default'}
                  className={cn(fieldCls, 'font-mono !text-[12.5px]')}
                />
                <datalist id={`variant-dl-${tab}`}>
                  {variantList.filter((v) => v.value).map((v) => <option key={v.value} value={v.value}>{v.label}</option>)}
                </datalist>
                <p className="mt-1 text-[12px] text-slate-400">
                  {tab === 'claude-code' && 'Passed as --effort (low · medium · high · xhigh · max).'}
                  {tab === 'opencode' && 'Passed as provider/model#variant (e.g. high, max — model-dependent).'}
                  {tab === 'codex' && 'Passed as model_reasoning_effort (minimal · low · medium · high).'}
                </p>
              </div>

              {(cfg.model || cfg.variant) && (
                <button type="button" onClick={() => set({ model: '', variant: '' })} className={cn(btnGhost, 'text-xs')}>
                  Reset {spec.label} to CLI defaults
                </button>
              )}
            </div>
          )}
        </div>

        <div className="flex items-center justify-between gap-3 border-t border-stone-100 px-6 py-3 dark:border-slate-800">
          <span className="text-[11.5px] text-slate-400">Saved for this app on this machine — never sent anywhere.</span>
          <button type="button" onClick={onClose} className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-4 py-2 text-sm font-semibold text-white transition hover:bg-slate-700 dark:bg-slate-100 dark:text-slate-900 dark:hover:bg-white">
            <Check className="h-4 w-4" /> Done
          </button>
        </div>
      </div>
    </div>
  );
}
