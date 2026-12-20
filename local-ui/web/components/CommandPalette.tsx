'use client';
import { useEffect, useMemo, useRef, useState } from 'react';
import { CornerDownLeft, Search } from 'lucide-react';
import { cn } from './ui';

export interface PaletteCommand {
  id: string;
  label: string;
  hint?: string;
  icon?: React.ReactNode;
  run: () => void;
}

/** ⌘K / Ctrl+K command palette — jump anywhere, do anything, no mouse-hunting. */
export function CommandPalette({
  open, onClose, commands,
}: {
  open: boolean;
  onClose: () => void;
  commands: PaletteCommand[];
}) {
  const [query, setQuery] = useState('');
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return q ? commands.filter((c) => c.label.toLowerCase().includes(q)) : commands;
  }, [commands, query]);

  useEffect(() => {
    if (!open) return;
    setQuery('');
    setActive(0);
    const previous = document.activeElement as HTMLElement | null;
    const t = setTimeout(() => inputRef.current?.focus(), 30);
    return () => { clearTimeout(t); previous?.focus({preventScroll:true}); };
  }, [open]);

  useEffect(() => { setActive(0); }, [query]);

  useEffect(() => {
    if (open) document.getElementById('action-' + active)?.scrollIntoView({ block: 'nearest' });
  }, [active, open]);
  if (!open) return null;

  const choose = (c?: PaletteCommand) => {
    if (!c) return;
    onClose();
    c.run();
  };

  return (
    <div className="fixed inset-0 z-[60] flex items-start justify-center bg-slate-950/42 backdrop-blur-[10px]" onMouseDown={onClose} role="presentation">
      <div
        className="animate-scale-in mt-[14vh] w-[min(92vw,600px)] overflow-hidden rounded-[20px] bg-[#fffdf9]/96 shadow-[0_32px_80px_-24px_rgba(15,23,42,0.55),0_2px_6px_rgba(15,23,42,0.08)] ring-1 ring-white/70 backdrop-blur-2xl dark:bg-slate-900/95 dark:ring-white/10"
        role="dialog" aria-modal="true" aria-label="Command palette"
        onMouseDown={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-3 border-b border-stone-900/[0.07] px-4 py-3.5 dark:border-white/[0.07]">
          <span className="grid h-8 w-8 shrink-0 place-items-center rounded-[10px] bg-gradient-to-br from-[#e9bb72] to-[#c88c38] text-[#2b1b06] shadow-[inset_0_1px_0_rgba(255,255,255,0.4)]">
            <Search className="h-4 w-4" />
          </span>
          <input
            ref={inputRef} role="combobox" aria-expanded="true" aria-controls="actions"
            aria-activedescendant={filtered[active] ? 'action-' + active : undefined}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Tab') e.preventDefault();
              else if (e.key === 'Escape') onClose();
              else if (e.key === 'ArrowDown') { e.preventDefault(); setActive((a) => Math.max(0, Math.min(a + 1, filtered.length - 1))); }
              else if (e.key === 'ArrowUp') { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)); }
              else if (e.key === 'Enter') choose(filtered[active]);
            }}
            placeholder="Type a command — “library”, “usage”, “model”, “new course”…"
            className="w-full bg-transparent text-[15px] tracking-[-0.005em] text-slate-900 outline-none placeholder:text-slate-400 dark:text-white"
            aria-label="Search commands"
          />
          <kbd className="shrink-0 rounded-md bg-white/80 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-slate-500 ring-1 ring-stone-900/[0.09] dark:bg-white/10 dark:text-slate-400 dark:ring-white/10">ESC</kbd>
        </div>
        <ul className="max-h-[46vh] overflow-y-auto p-2" role="listbox" id="actions" aria-label="Actions">
          {filtered.length === 0 && (
            <li className="px-3 py-8 text-center text-sm text-slate-600 dark:text-slate-400">No command matches &ldquo;{query}&rdquo;.</li>
          )}
          {filtered.map((c, i) => (
            <li key={c.id}>
              <button
                type="button"
                role="option" tabIndex={-1} id={'action-' + i}
                aria-selected={i === active}
                onMouseEnter={() => setActive(i)}
                onClick={() => choose(c)}
                className={cn(
                  'flex w-full items-center gap-3 rounded-[12px] px-3 py-2.5 text-left text-sm transition-all duration-150',
                  i === active
                    ? 'bg-gradient-to-r from-[#125362] to-[#0b3441] text-[#fdfbf6] shadow-[0_10px_22px_-16px_rgba(15,23,42,0.7)] dark:bg-none dark:bg-slate-100 dark:text-slate-900'
                    : 'text-slate-700 hover:bg-stone-900/[0.035] dark:text-slate-200 dark:hover:bg-white/[0.04]',
                )}
              >
                <span className={cn('grid h-8 w-8 shrink-0 place-items-center rounded-[10px]', i === active ? 'bg-white/10 text-amber-200/90 dark:bg-slate-900/10 dark:text-amber-700' : 'bg-stone-100/80 text-slate-500 dark:bg-white/[0.05] dark:text-slate-400')}>
                  {c.icon}
                </span>
                <span className="min-w-0 flex-1 truncate font-medium">{c.label}</span>
                {c.hint && <span className={cn('shrink-0 text-[11px]', i === active ? 'opacity-70' : 'text-slate-600 dark:text-slate-400')}>{c.hint}</span>}
                {i === active && <CornerDownLeft className="h-3.5 w-3.5 shrink-0 opacity-60" />}
              </button>
            </li>
          ))}
        </ul>
        <div className="flex items-center gap-3 border-t border-stone-900/[0.07] px-4 py-2.5 text-[11px] text-slate-600 dark:text-slate-400 dark:border-white/[0.07]">
          <span>↑↓ navigate</span><span>↵ run</span><span>esc close</span>
          <span className="ml-auto font-mono">AcadEng</span>
        </div>
      </div>
    </div>
  );
}
