'use client';
import { Check } from 'lucide-react';
import { cn } from '@/components/ui';

export interface StepDef {
  id: number;
  label: string;
  hint: string;
  icon: React.ReactNode;
  done?: boolean;
}

export function StepRail({ steps, current, onStep }: { steps: StepDef[]; current: number; onStep: (id: number) => void }) {
  return (
    <ol className="mb-6 grid gap-1.5 rounded-[18px] bg-white/72 p-1.5 ring-1 ring-stone-900/[0.07] shadow-[0_1px_2px_rgba(15,23,42,0.035),0_14px_32px_-26px_rgba(15,23,42,0.3),inset_0_1px_0_rgba(255,255,255,0.75)] backdrop-blur-xl dark:bg-slate-900/70 dark:ring-white/[0.07] sm:grid-cols-4" aria-label="Studio steps">
      {steps.map((s) => {
        const active = s.id === current;
        return (
          <li key={s.id}>
            <button type="button" onClick={() => onStep(s.id)} aria-current={active ? 'step' : undefined}
              className={cn(
                'group flex w-full items-center gap-3 rounded-[13px] px-3 py-2.5 text-left transition-all duration-200',
                active
                  ? 'bg-gradient-to-b from-[#125362] to-[#0b3441] text-[#fdfbf6] ring-1 ring-slate-950/70 shadow-[0_12px_26px_-18px_rgba(15,23,42,0.75),inset_0_1px_0_rgba(255,255,255,0.13)] dark:bg-none dark:bg-slate-100 dark:text-slate-900 dark:ring-white/25'
                  : s.done
                    ? 'text-slate-700 hover:bg-white/75 hover:shadow-[0_6px_16px_-14px_rgba(15,23,42,0.3)] dark:text-slate-200 dark:hover:bg-white/[0.055]'
                    : 'text-slate-500 hover:bg-white/60 dark:text-slate-400 dark:hover:bg-white/[0.04]',
              )}>
              <span className={cn(
                'grid h-8 w-8 shrink-0 place-items-center rounded-[10px] font-mono text-[11px] font-bold transition-all duration-200',
                active
                  ? 'bg-gradient-to-br from-[#e9bb72] to-[#c88c38] text-[#2b1b06] shadow-[inset_0_1px_0_rgba(255,255,255,0.42),0_6px_12px_-7px_rgba(166,106,34,0.6)]'
                  : s.done
                    ? 'bg-emerald-500/12 text-emerald-700 ring-1 ring-emerald-600/20 dark:text-emerald-300'
                    : 'bg-stone-100/90 text-slate-500 ring-1 ring-stone-900/[0.08] dark:bg-white/[0.05] dark:text-slate-400 dark:ring-white/10',
              )}>
                {s.done && !active ? <Check className="h-3.5 w-3.5" strokeWidth={3} /> : s.icon}
              </span>
              <span className="min-w-0">
                <span className="block truncate text-[12.5px] font-semibold leading-tight tracking-[-0.003em]">{s.id}. {s.label}</span>
                <span className={cn('mt-0.5 block text-[11px] leading-snug', active ? 'text-slate-300/90 dark:text-slate-500' : 'text-slate-600 dark:text-slate-400')}>{s.hint}</span>
              </span>
            </button>
          </li>
        );
      })}
    </ol>
  );
}
