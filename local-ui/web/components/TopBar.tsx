'use client';
import { useEffect, useState } from 'react';
import {
  Moon, Sun, Stethoscope, Search, PanelRight, Coins, SlidersHorizontal,
  HardDrive,
} from 'lucide-react';
import { desktopBridge } from '@/lib/api';
import type { ModelChoice, RunnerInfo, UsageReport } from '@/lib/api';
import { formatTokens, formatUsd } from '@/lib/usage';
import { cn } from './ui';

export function TopBar({
  runnerId, runners, onDoctor,
  onOpenPalette, onTogglePreview, previewOpen, usage, onOpenUsage,
  modelConfig, onOpenModel,
}: {
  runnerId: string;
  runners: RunnerInfo[];
  onDoctor: () => void;
  onOpenPalette?: () => void;
  onTogglePreview?: () => void;
  previewOpen?: boolean;
  usage?: UsageReport | null;
  onOpenUsage?: () => void;
  modelConfig?: ModelChoice;
  onOpenModel?: () => void;
}) {
  const [shortcut, setShortcut] = useState('Ctrl+K');
  useEffect(() => { if (desktopBridge() ? desktopBridge()?.platform === 'darwin' : navigator.platform.startsWith('Mac')) setShortcut('⌘K'); }, []);
  const [dark, setDark] = useState(false);
  useEffect(() => { setDark(document.documentElement.classList.contains('dark')); }, []);
  const toggleTheme = () => {
    const next = !dark;
    setDark(next);
    document.documentElement.classList.toggle('dark', next);
    try { localStorage.setItem('as-theme', next ? 'dark' : 'light'); } catch { /* private mode */ }
  };
  const current = runners.find((r) => r.id === runnerId);
  const iconBtn = 'grid h-8 w-8 place-items-center rounded-full text-slate-500 transition-all duration-150 hover:bg-white hover:text-slate-900 hover:shadow-[0_4px_10px_-6px_rgba(15,23,42,0.3)] dark:text-slate-400 dark:hover:bg-white/10 dark:hover:text-white';

  return (
    <header className="sticky top-0 z-30 border-b border-stone-900/[0.07] bg-[#fbf8f1]/72 backdrop-blur-2xl dark:border-white/[0.065] dark:bg-slate-950/68">
      <div className="ae-titlebar-inner mx-auto flex max-w-[1600px] flex-wrap items-center gap-x-3 gap-y-2 px-4 py-2.5 sm:px-7">
        {/* Brand */}
        <div className="flex items-center gap-3">
          <img src="/brand/logo-mark.png" alt="AcadEng" className="h-9 w-9 shrink-0 object-contain drop-shadow-[0_5px_10px_rgba(8,42,53,0.18)]" />
          <div className="leading-tight">
            <div className="font-display text-[1.12rem] font-semibold tracking-[-0.02em] text-[#0D3C4B] dark:text-[#F6F5F1]">
              AcadEng
            </div>
            <div className="hidden text-[9.5px] font-semibold tracking-[0.02em] text-[#177686] dark:text-[#A6D8D4] xl:block">The Intelligence Behind Great Teaching.</div>
          </div>
          <span className="hidden items-center gap-1.5 rounded-full bg-[#D9ECE9]/80 px-2.5 py-1 text-[10.5px] font-semibold text-[#0D3C4B] ring-1 ring-inset ring-[#1E929A]/20 dark:bg-[#1E929A]/15 dark:text-[#A6D8D4] dark:ring-[#69C4BB]/20 xl:inline-flex" title="Files are stored locally. Connected AI services may process course content.">
            <HardDrive className="h-3 w-3" /> Local workspace
          </span>
        </div>

        {/* Controls */}
        <div className="ml-auto flex flex-wrap items-center gap-1.5">
          {/* Unified Agent & model control — one stable pill, no layout shift */}
          {onOpenModel && (
            <button type="button" onClick={onOpenModel}
              title={`AI assistant & model (${current?.installed === false ? `${current?.label || 'assistant'} not installed` : 'choose AI assistant, model & advanced options'})`}
              className="inline-flex h-8 w-[232px] max-w-[46vw] items-center gap-2 rounded-full bg-white/75 px-3 text-[12px] font-semibold text-slate-700 ring-1 ring-stone-900/[0.09] shadow-[0_1px_2px_rgba(15,23,42,0.035)] backdrop-blur transition-all duration-150 hover:-translate-y-px hover:bg-white hover:shadow-[0_8px_18px_-14px_rgba(15,23,42,0.3)] dark:bg-white/[0.05] dark:text-slate-200 dark:ring-white/10 dark:hover:bg-white/[0.09]">
              <span className={cn('h-2 w-2 shrink-0 rounded-full', current?.installed === false ? 'bg-red-500' : 'bg-emerald-500 shadow-[0_0_0_2.5px_rgba(16,185,129,0.16)]')} aria-hidden />
              <span className="shrink-0 whitespace-nowrap">{current?.label || runnerId}</span>
              <span className="shrink-0 text-slate-300 dark:text-slate-600">·</span>
              <span className="min-w-0 flex-1 truncate text-left font-mono text-[11px] font-medium text-slate-500 dark:text-slate-400">
                {modelConfig && (modelConfig.model || modelConfig.variant)
                  ? `${modelConfig.model || 'default'}${modelConfig.variant ? ` · ${modelConfig.variant}` : ''}`
                  : 'model: auto'}
              </span>
              <SlidersHorizontal className="h-3.5 w-3.5 shrink-0 text-slate-600 dark:text-slate-400" />
            </button>
          )}

          {onOpenUsage && (usage?.total.totalTokens ?? 0) > 0 && (
            <button type="button" onClick={onOpenUsage} title="AI usage this month — click for details"
              className="inline-flex items-center gap-1.5 rounded-full bg-gradient-to-b from-amber-50/90 to-amber-100/60 px-3 py-1.5 text-[12px] font-semibold text-amber-900 ring-1 ring-amber-700/15 shadow-[0_1px_2px_rgba(120,74,16,0.05)] transition-all duration-150 hover:-translate-y-px hover:from-amber-100 hover:to-amber-100/80 dark:from-amber-500/10 dark:to-amber-500/[0.06] dark:text-amber-200 dark:ring-amber-400/20">
              <Coins className="h-3.5 w-3.5" />
              <span className="hidden font-mono tabular-nums sm:inline">{formatTokens(usage?.total.totalTokens ?? 0)} tok</span>
              <span className="hidden text-amber-700/50 sm:inline dark:text-amber-300/50">·</span>
              <span className="font-mono tabular-nums">{formatUsd(usage?.total.costUsd ?? 0)}</span>
            </button>
          )}

          {onOpenPalette && (
            <button type="button" onClick={onOpenPalette} aria-label="Find actions" title="Command palette (Ctrl/⌘+K)"
              className="inline-flex items-center gap-2 rounded-full bg-white/62 px-3 py-1.5 text-[12.5px] text-slate-500 ring-1 ring-stone-900/[0.08] backdrop-blur transition-colors hover:bg-white hover:text-slate-700 dark:bg-white/[0.04] dark:text-slate-400 dark:ring-white/10 dark:hover:bg-white/[0.08]">
              <Search className="h-3.5 w-3.5" />
              <span className="hidden xl:inline">Find actions</span>
              <kbd className="hidden rounded-md bg-white/80 px-1.5 py-0.5 font-mono text-[9.5px] font-semibold text-slate-500 ring-1 ring-stone-900/[0.09] sm:inline dark:bg-white/10 dark:text-slate-300 dark:ring-white/10">{shortcut}</kbd>
            </button>
          )}

          {/* Grouped icon actions */}
          <div className="flex items-center gap-0.5 rounded-full bg-white/66 p-1 ring-1 ring-stone-900/[0.09] shadow-[0_1px_2px_rgba(15,23,42,0.035)] backdrop-blur dark:bg-white/[0.04] dark:ring-white/10">
            {onTogglePreview && (
              <button type="button" onClick={onTogglePreview} aria-pressed={previewOpen} aria-label="Toggle preview panel" title="Show/hide preview panel (Ctrl/⌘+J)"
                className={cn('grid h-8 w-8 place-items-center rounded-full transition-all duration-150',
                  previewOpen
                    ? 'bg-gradient-to-b from-[#125362] to-[#0b3441] text-white shadow-sm dark:bg-none dark:bg-white dark:text-slate-900'
                    : 'text-slate-500 hover:bg-white hover:text-slate-900 dark:text-slate-400 dark:hover:bg-white/10 dark:hover:text-white')}>
                <PanelRight className="h-4 w-4" />
              </button>
            )}
            <button type="button" onClick={onDoctor} title="Check my setup — PDF & AI tools" aria-label="Check my setup"
              className={iconBtn}>
              <Stethoscope className="h-4 w-4" />
            </button>
            <button type="button" onClick={toggleTheme} aria-label="Toggle dark mode" title={dark ? 'Switch to light mode' : 'Switch to dark mode'} className={iconBtn}>
              {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
          </div>
        </div>
      </div>
    </header>
  );
}
