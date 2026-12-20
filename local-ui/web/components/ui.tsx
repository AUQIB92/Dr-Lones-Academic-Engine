import type { ReactNode } from 'react';

export const cn = (...parts: Array<string | false | null | undefined>) => parts.filter(Boolean).join(' ');

/** Frosted, layered card used for every panel in the studio. */
export function Card({ children, className = '' }: { children: ReactNode; className?: string }) {
  return (
    <section className={cn(
      'relative rounded-[18px] bg-white/85 p-5 ring-1 ring-stone-900/[0.07] backdrop-blur-xl',
      'shadow-[0_1px_2px_rgba(15,23,42,0.035),0_14px_32px_-26px_rgba(15,23,42,0.32),inset_0_1px_0_rgba(255,255,255,0.82)]',
      'dark:bg-slate-900/75 dark:ring-white/[0.075] dark:shadow-[inset_0_1px_0_rgba(255,255,255,0.04),0_22px_46px_-26px_rgba(0,0,0,0.68)]',
      className,
    )}>{children}</section>
  );
}

/** Small gradient icon tile — the visual anchor of cards, dialogs and lists. */
const tileTones: Record<string, string> = {
  ink: 'from-[#125362] via-[#0d3c4b] to-[#082a35] text-amber-200/90 ring-white/10 shadow-[inset_0_1px_0_rgba(255,255,255,0.15),0_8px_18px_-12px_rgba(15,23,42,0.75)]',
  amber: 'from-[#e9bb72] via-[#d79e48] to-[#b6792c] text-[#2b1b06] ring-amber-900/10 shadow-[inset_0_1px_0_rgba(255,255,255,0.42),0_8px_18px_-12px_rgba(166,106,34,0.55)]',
  emerald: 'from-emerald-300 via-emerald-400 to-emerald-500/90 text-emerald-950 ring-emerald-900/10 shadow-[inset_0_1px_0_rgba(255,255,255,0.4),0_8px_18px_-12px_rgba(5,120,85,0.45)]',
  indigo: 'from-indigo-300 via-indigo-400 to-indigo-500/90 text-indigo-950 ring-indigo-900/10 shadow-[inset_0_1px_0_rgba(255,255,255,0.4),0_8px_18px_-12px_rgba(60,72,170,0.45)]',
  rose: 'from-rose-300 via-rose-400 to-rose-500/90 text-rose-950 ring-rose-900/10 shadow-[inset_0_1px_0_rgba(255,255,255,0.4),0_8px_18px_-12px_rgba(170,40,70,0.42)]',
  slate: 'from-white via-stone-50 to-stone-100 text-slate-600 ring-stone-900/10 shadow-[inset_0_1px_0_rgba(255,255,255,0.85),0_6px_14px_-12px_rgba(15,23,42,0.25)] dark:from-slate-800 dark:via-slate-800 dark:to-slate-900 dark:text-slate-300 dark:ring-white/10',
};

export function IconTile({
  children, tone = 'ink', className = '',
}: { children: ReactNode; tone?: 'ink' | 'amber' | 'emerald' | 'indigo' | 'rose' | 'slate'; className?: string }) {
  return (
    <span className={cn('grid h-10 w-10 shrink-0 place-items-center rounded-[11px] bg-gradient-to-br ring-1', tileTones[tone] || tileTones.ink, className)}>
      {children}
    </span>
  );
}

/** One consistent page header: eyebrow chip, serif display title, one-line sub, actions on the right. */
export function PageHead({
  eyebrow, title, sub, action,
}: { eyebrow?: string; title: ReactNode; sub?: string; action?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        {eyebrow && (
          <span className="inline-flex items-center gap-2 text-[10.5px] font-semibold uppercase tracking-[0.14em] text-[#125362] dark:text-[#69C4BB]">
            <span className="h-1 w-1 rounded-full bg-[#1E929A] shadow-[0_0_0_2.5px_rgba(30,146,154,0.16)] dark:bg-[#69C4BB]" aria-hidden />
            {eyebrow}
          </span>
        )}
        <h1 className="mt-2 text-balance font-serif text-[2.05rem] font-semibold leading-[1.08] tracking-[-0.025em] text-slate-900 dark:text-white">{title}</h1>
        {sub && <p className="mt-2 max-w-[660px] text-[13.5px] leading-[1.65] text-slate-500 dark:text-slate-400">{sub}</p>}
      </div>
      {action && <div className="flex shrink-0 flex-wrap gap-2">{action}</div>}
    </div>
  );
}

/** Step heading used inside the Studio steps. */
export function StepIntro({ n, title, sub }: { n: number; title: string; sub: string }) {
  return (
    <div className="mb-5 flex items-start gap-3.5">
      <span className="mt-0.5 grid h-9 w-9 shrink-0 place-items-center rounded-[11px] bg-gradient-to-br from-[#e9bb72] via-[#d79e48] to-[#b6792c] font-serif text-[15px] font-bold text-[#2b1b06] shadow-[inset_0_1px_0_rgba(255,255,255,0.42),0_8px_18px_-12px_rgba(166,106,34,0.55)] ring-1 ring-amber-900/10">
        {n}
      </span>
      <div className="min-w-0">
        <p className="text-[10.5px] font-semibold uppercase tracking-[0.14em] text-[#125362] dark:text-[#69C4BB]">Step {n} of 4</p>
        <h2 className="mt-1 text-balance font-serif text-[1.65rem] font-semibold leading-[1.14] tracking-[-0.02em] text-slate-900 dark:text-white">{title}</h2>
        <p className="mt-1.5 max-w-2xl text-[13.5px] leading-[1.65] text-slate-500 dark:text-slate-400">{sub}</p>
      </div>
    </div>
  );
}

export function SectionTitle({ children, sub }: { children: ReactNode; sub?: string }) {
  return (
    <div className="mb-3">
      <h2 className="font-serif text-[1.06rem] font-semibold tracking-[-0.015em] text-slate-900 dark:text-white">{children}</h2>
      {sub && <p className="mt-1 text-[13px] leading-[1.6] text-slate-500 dark:text-slate-400">{sub}</p>}
    </div>
  );
}

type Tone = 'ok' | 'warn' | 'bad' | 'mut' | 'accent';
const toneCls: Record<Tone, string> = {
  ok: 'bg-emerald-50/90 text-emerald-700 ring-emerald-700/15 dark:bg-emerald-500/10 dark:text-emerald-300 dark:ring-emerald-400/20',
  warn: 'bg-amber-50/90 text-amber-800 ring-amber-700/20 dark:bg-amber-500/10 dark:text-amber-300 dark:ring-amber-400/20',
  bad: 'bg-red-50/90 text-red-700 ring-red-700/15 dark:bg-red-500/10 dark:text-red-300 dark:ring-red-400/20',
  mut: 'bg-white/70 text-slate-500 ring-stone-900/10 dark:bg-white/[0.045] dark:text-slate-400 dark:ring-white/10',
  accent: 'bg-[#D9ECE9]/90 text-[#125362] ring-[#1E929A]/20 dark:bg-[#1E929A]/10 dark:text-[#A6D8D4] dark:ring-[#69C4BB]/20',
};
export function Tag({ tone = 'mut', children }: { tone?: Tone; children: ReactNode }) {
  return <span className={cn('inline-flex items-center gap-1 rounded-full px-2 py-[3px] text-[10.5px] font-semibold tracking-[0.005em] ring-1 ring-inset', toneCls[tone])}>{children}</span>;
}

export function Badge({ on, warn = false, children }: { on?: boolean; warn?: boolean; children: ReactNode }) {
  return (
    <span className={cn(
      'rounded-full px-2 py-[3px] text-[10.5px] font-semibold ring-1 ring-inset',
      on
        ? 'bg-emerald-50/90 text-emerald-700 ring-emerald-700/15 dark:bg-emerald-500/10 dark:text-emerald-300 dark:ring-emerald-400/20'
        : warn
          ? 'bg-amber-50/90 text-amber-700 ring-amber-700/20 dark:bg-amber-500/10 dark:text-amber-300 dark:ring-amber-400/20'
          : 'bg-white/60 text-slate-600 dark:text-slate-400 ring-stone-900/10 dark:bg-white/[0.04] dark:text-slate-500 dark:ring-white/10',
    )}>{children}</span>
  );
}

export const btnPrimary =
  'inline-flex items-center justify-center gap-2 rounded-[12px] bg-gradient-to-b from-[#125362] to-[#0b3441] px-4 py-2.5 text-[13px] font-semibold tracking-[-0.005em] text-[#fdfbf6] ring-1 ring-slate-950/70 shadow-[inset_0_1px_0_rgba(255,255,255,0.14),0_1px_2px_rgba(15,23,42,0.18),0_12px_24px_-16px_rgba(15,23,42,0.6)] transition-all duration-200 hover:-translate-y-px hover:from-[#177686] hover:to-[#0d3c4b] active:translate-y-0 active:scale-[0.99] disabled:pointer-events-none disabled:opacity-40 dark:bg-none dark:bg-slate-100 dark:text-slate-900 dark:ring-white/20 dark:hover:bg-white';

export const btnGhost =
  'inline-flex items-center justify-center gap-2 rounded-[12px] bg-white/75 px-3 py-2 text-[13px] font-medium tracking-[-0.003em] text-slate-600 ring-1 ring-inset ring-stone-900/10 shadow-[0_1px_2px_rgba(15,23,42,0.03)] backdrop-blur transition-all duration-200 hover:-translate-y-px hover:bg-white hover:text-slate-900 hover:shadow-[0_8px_18px_-14px_rgba(15,23,42,0.28)] disabled:pointer-events-none disabled:opacity-40 dark:bg-white/[0.045] dark:text-slate-300 dark:ring-white/10 dark:hover:bg-white/[0.085] dark:hover:text-white';

export const btnSmall =
  'inline-flex items-center gap-1.5 rounded-[10px] bg-white/75 px-2.5 py-1.5 text-xs font-semibold text-slate-600 ring-1 ring-inset ring-stone-900/10 transition-all duration-150 hover:bg-white hover:text-slate-900 disabled:opacity-40 dark:bg-white/[0.045] dark:text-slate-300 dark:ring-white/10 dark:hover:bg-white/[0.085] dark:hover:text-white';

export const fieldCls =
  'w-full rounded-[12px] border-0 bg-white/85 px-3.5 py-2.5 text-sm text-slate-900 ring-1 ring-inset ring-stone-900/10 shadow-[inset_0_1px_2px_rgba(15,23,42,0.035)] outline-none transition-all duration-150 placeholder:text-slate-400/90 hover:ring-stone-900/20 focus:bg-white focus:ring-2 focus:ring-[#1E929A]/60 dark:bg-white/[0.045] dark:text-slate-100 dark:ring-white/10 dark:placeholder:text-slate-500 dark:hover:ring-white/20 dark:focus:bg-white/[0.065]';

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="mb-3 block text-[12px] font-semibold text-slate-500 dark:text-slate-400">
      <span className="mb-1.5 block text-[10.5px] font-semibold uppercase tracking-[0.09em] text-slate-500 dark:text-slate-400">{label}</span>
      {children}
    </label>
  );
}

export function ScoreBar({ score }: { score: number | null }) {
  const pct = score ?? 0;
  const bar = score === null ? 'bg-slate-300' : score >= 80 ? 'bg-gradient-to-r from-emerald-600 to-emerald-400 shadow-[0_0_12px_rgba(16,185,129,0.35)]' : score >= 60 ? 'bg-gradient-to-r from-amber-600 to-amber-400' : 'bg-gradient-to-r from-red-600 to-red-400';
  return (
    <div className="h-1.5 min-w-32 flex-1 overflow-hidden rounded-full bg-stone-200/80 dark:bg-slate-800" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
      <div className={cn('h-full rounded-full transition-all duration-700', bar)} style={{ width: `${pct}%` }} />
    </div>
  );
}

/** Circular quality gauge (SVG ring) for the Publish step. */
export function ScoreRing({ score, size = 132, stroke = 10 }: { score: number | null; size?: number; stroke?: number }) {
  const pct = score == null ? 0 : Math.max(0, Math.min(100, score));
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const color = score == null ? '#a8a29e' : score >= 80 ? '#10b981' : score >= 60 ? '#d97706' : '#ef4444';
  return (
    <div className="relative grid shrink-0 place-items-center" style={{ width: size, height: size }}>
      <svg width={size} height={size} className="-rotate-90" aria-hidden>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" strokeWidth={stroke} className="stroke-stone-200/90 dark:stroke-slate-800" />
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" strokeWidth={stroke} strokeLinecap="round" stroke={color}
          strokeDasharray={c} strokeDashoffset={c - (pct / 100) * c}
          style={{ transition: 'stroke-dashoffset 900ms cubic-bezier(0.22,1,0.36,1)' }} />
      </svg>
      <div className="absolute inset-0 grid place-items-center text-center">
        <div>
          <div className="font-serif text-[2rem] font-semibold leading-none tracking-[-0.02em] text-slate-900 dark:text-white">{score ?? '—'}</div>
          <div className="mt-1 text-[9.5px] font-semibold uppercase tracking-[0.13em] text-slate-600 dark:text-slate-400">out of 100</div>
        </div>
      </div>
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="rounded-[14px] border border-dashed border-stone-900/15 bg-white/40 px-4 py-6 text-center text-sm text-slate-600 dark:text-slate-400 dark:border-white/10 dark:bg-white/[0.02] dark:text-slate-500">{children}</p>;
}

export function Skeleton({ className = '' }: { className?: string }) {
  return <div className={cn('skeleton rounded-[14px]', className)} aria-hidden="true" />;
}

export function Kbd({ children }: { children: ReactNode }) {
  return <kbd className="inline-flex items-center rounded-md bg-white/75 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-slate-500 ring-1 ring-stone-900/10 dark:bg-white/10 dark:text-slate-300 dark:ring-white/10">{children}</kbd>;
}
