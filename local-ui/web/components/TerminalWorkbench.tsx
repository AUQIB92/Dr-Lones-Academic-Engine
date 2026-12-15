'use client';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowRight, Check, CircleAlert, CircleCheck, CornerDownLeft, History, LoaderCircle,
  Play, Square, TerminalSquare, Trash2,
} from 'lucide-react';
import type { CourseDetail, CourseProgress, SkillInfo, TerminalJobRequest, TerminalPrefill } from '@/lib/api';
import { api, postJson } from '@/lib/api';
import { Card, PageHead, Tag, cn, btnGhost, btnPrimary } from './ui';

/* ------------------------------------------------------------------ */
/* Terminal lines                                                      */
/* ------------------------------------------------------------------ */

type LineKind = 'cmd' | 'stage' | 'log' | 'err' | 'ok' | 'info' | 'checkpoint';
interface TLine { id: number; kind: LineKind; text: string }

const QUICK_SKILLS = [
  { name: 'build-week', hint: 'slides → notes → assignment → lab → gate → hub' },
  { name: 'create-lecture', hint: 'Beamer deck + 3-pass XeLaTeX' },
  { name: 'lecture-notes', hint: 'prose Notes derived from the deck' },
  { name: 'create-assignment', hint: 'assignment + private key' },
  { name: 'compile-latex', hint: 'compile a .tex with XeLaTeX' },
  { name: 'qa-notes', hint: 'notes-vs-deck parity QA' },
  { name: 'publish-course-hub', hint: 'student-safe publish to docs/' },
  { name: 'index-textbook', hint: 'chapter → page map for citations' },
  { name: 'syllabus', hint: 'draft / refine the syllabus' },
];

/* ------------------------------------------------------------------ */
/* Pipeline helpers                                                    */
/* ------------------------------------------------------------------ */

const STAGE_ORDER = ['slides', 'notes', 'assignment', 'lab', 'gate', 'handout', 'hub'];
const HIDDEN_STAGES = new Set(['quarto']);
const DONE_STATUSES = new Set(['deployed', 'built', 'skipped']);

function stageLabel(k: string) {
  return { slides: 'Slides', notes: 'Notes', assignment: 'Assignment', lab: 'Lab', gate: 'Gate', handout: 'Handout', hub: 'Hub' }[k] || k;
}

function stageStyle(status: string) {
  switch (status) {
    case 'deployed': return 'border-emerald-600/30 bg-emerald-50 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300';
    case 'built': return 'border-sky-600/30 bg-sky-50 text-sky-700 dark:bg-sky-950/60 dark:text-sky-300';
    case 'compiled':
    case 'present': return 'border-amber-600/30 bg-amber-50 text-amber-800 dark:bg-amber-950/50 dark:text-amber-300';
    case 'skipped': return 'border-stone-900/10 bg-stone-50 text-stone-400 line-through decoration-stone-300 dark:border-slate-700 dark:bg-slate-800/60 dark:text-slate-500';
    default: return 'border-dashed border-stone-300 bg-white text-stone-400 dark:border-slate-600 dark:bg-slate-900 dark:text-slate-500';
  }
}

/** The terminal skill command that produces one stage of a week. */
function stageCommand(stage: string, code: string, deck: string, labMode: string) {
  const id = `${code}/${deck}`;
  switch (stage) {
    case 'slides': return `/create-lecture ${id}`;
    case 'notes': return `/lecture-notes ${id}`;
    case 'assignment': return `/create-assignment ${id}`;
    case 'lab': return labMode === 'coding-assignment' ? `/coding-assignment ${id}` : `/lab-manual ${id}`;
    case 'gate': return `/competitive-exam-questions ${id}`;
    case 'handout': return `/instructor-handout ${id}`;
    case 'hub': return `/publish-course-hub ${code}`;
    default: return `/build-week ${code}/${deck}`;
  }
}

/* ------------------------------------------------------------------ */
/* Component                                                           */
/* ------------------------------------------------------------------ */

export function TerminalWorkbench({
  courseCode, detail, runnerId, jobRequest, prefill, onToast, onPreview, onDone, onOpenPlan, onOpenPublish,
}: {
  courseCode: string;
  detail: CourseDetail | null;
  runnerId: string;
  jobRequest: TerminalJobRequest | null;
  prefill: TerminalPrefill | null;
  onToast: (msg: string, err?: boolean) => void;
  onPreview: (lectureId: string) => void;
  onDone: () => void;
  onOpenPlan: () => void;
  onOpenPublish: () => void;
}) {
  const [lines, setLines] = useState<TLine[]>([]);
  const [input, setInput] = useState('');
  const [skills, setSkills] = useState<SkillInfo[]>([]);
  const [history, setHistory] = useState<string[]>([]);
  const [sugOpen, setSugOpen] = useState(false);
  const [sugIdx, setSugIdx] = useState(0);
  const [progress, setProgress] = useState<CourseProgress | null>(null);
  const [running, setRunning] = useState(false);
  const [jobId, setJobId] = useState<string | null>(null);
  const [stage, setStage] = useState<string | null>(null);
  const [awaiting, setAwaiting] = useState(false);
  const [checkpoints, setCheckpoints] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [histIdx, setHistIdx] = useState(-1);

  const lineSeq = useRef(0);
  const esRef = useRef<EventSource | null>(null);
  const bodyRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const lastReqNonce = useRef(0);
  const lastPrefillNonce = useRef(0);
  const startedAt = useRef(0);
  const runningRef = useRef(false);

  const push = useCallback((kind: LineKind, text: string) => {
    setLines((ls) => [...ls.slice(-340), { id: ++lineSeq.current, kind, text: String(text).slice(0, 420) }]);
  }, []);

  /* ---- load skills / history / progress ---- */
  useEffect(() => {
    api<{ skills: SkillInfo[] }>('/api/skills').then((d) => setSkills(d.skills || [])).catch(() => {});
    try { setHistory(JSON.parse(localStorage.getItem('ae-terminal-history') || '[]')); } catch { /* ignore */ }
  }, []);

  const [progressTick, setProgressTick] = useState(0);
  useEffect(() => {
    if (!courseCode) return;
    let live = true;
    api<CourseProgress>(`/api/courses/${encodeURIComponent(courseCode)}/progress`)
      .then((d) => { if (live) setProgress(d); })
      .catch(() => { if (live) setProgress(null); });
    return () => { live = false; };
  }, [courseCode, progressTick]);

  useEffect(() => { setLines([]); setInput(''); setStage(null); setJobId(null); setRunning(false); runningRef.current = false; esRef.current?.close(); /* course switch */ // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [courseCode]);

  useEffect(() => { bodyRef.current?.scrollTo({ top: bodyRef.current.scrollHeight }); }, [lines]);

  useEffect(() => {
    if (!running) return;
    const t = setInterval(() => setElapsed(Math.floor((Date.now() - startedAt.current) / 1000)), 500);
    return () => clearInterval(t);
  }, [running]);

  const printHelp = useCallback(() => {
    push('info', 'Acadexa terminal — every skill in .claude/skills, run locally.');
    push('info', '');
    const quick = skills.filter((s) => s.workflow !== 'skill-command');
    for (const s of quick.slice(0, 10)) push('info', `  /${s.name.padEnd(26)} ${(s.argumentHint || s.description).slice(0, 70)}`);
    push('info', '');
    push('info', `  …and ${Math.max(0, skills.length - quick.length)} more — type / to search all ${skills.length} skills.`);
    push('info', '  /clear clears this terminal.  ↑/↓ browses command history.');
  }, [skills, push]);

  /* ---- run history ---- */
  const remember = useCallback((cmd: string) => {
    setHistory((h) => {
      const next = [cmd, ...h.filter((x) => x !== cmd)].slice(0, 60);
      try { localStorage.setItem('ae-terminal-history', JSON.stringify(next)); } catch { /* ignore */ }
      return next;
    });
    setHistIdx(-1);
  }, []);

  /* ---- stream a job into the terminal ---- */
  const attach = useCallback((id: string, label: string) => {
    esRef.current?.close();
    runningRef.current = true;
    setRunning(true);
    setAwaiting(false);
    setStage(null);
    setJobId(id);
    startedAt.current = Date.now();
    setElapsed(0);
    const es = new EventSource(`/api/jobs/${encodeURIComponent(id)}/events`);
    esRef.current = es;
    es.addEventListener('job', (m) => {
      let ev: any;
      try { ev = JSON.parse((m as MessageEvent).data); } catch { return; }
      if (ev.type === 'stage' && ev.stage) { setStage(ev.stage); push('stage', `▸ ${ev.stage}`); }
      else if (ev.type === 'checkpoint') { setAwaiting(true); push('checkpoint', `⏸ Checkpoint at “${ev.stage}” — Approve & continue, or Stop.`); }
      else if (ev.type === 'approval') { setAwaiting(false); push('ok', '✓ Approved — continuing.'); }
      else if (ev.type === 'error') { push('err', `✗ ${ev.message || 'Runner error'}`); }
      else if (ev.type === 'log' && ev.text) {
        const t = String(ev.text).replace(/\s+/g, ' ').trim();
        if (t && !/^\s*(system|assistant|result|user)\s*$/i.test(t)) push('log', t);
      } else if (ev.type === 'done') {
        es.close(); esRef.current = null;
        runningRef.current = false;
        setRunning(false); setAwaiting(false); setStage(null);
        const ok = !ev.cancelled && ev.code === 0;
        push(ok ? 'ok' : 'err', ok ? `✓ ${label} — done. Artefacts are ready to preview.` : ev.cancelled ? '■ Stopped.' : `✗ Finished with exit code ${ev.code}.`);
        setProgressTick((n) => n + 1);
        onDone();
      }
    });
    es.onerror = () => { /* browser retries; done closes it */ };
  }, [push, onDone]);

  const focusInput = () => requestAnimationFrame(() => inputRef.current?.focus());

  /* ---- run a /skill command ---- */
  const runCommand = useCallback(async (raw?: string) => {
    let text = (raw ?? input).trim();
    if (!text) return;
    if (text === '/clear' || text === 'clear') { setLines([]); setInput(''); return; }
    if (text === '/help' || text === 'help') { setInput(''); printHelp(); return; }
    if (!text.startsWith('/')) text = `/${text}`;
    if (runningRef.current) { push('err', '✗ A skill is already running — stop it or wait for it to finish.'); return; }
    push('cmd', `$ ${text}`);
    setInput(''); setSugOpen(false); setHistIdx(-1);
    remember(text);
    try {
      const { job } = await postJson<{ job: { id: string } }>('/api/command', {
        command: text, runner: runnerId, courseCode, checkpoints,
      });
      attach(job.id, text);
      focusInput();
    } catch (e) {
      push('err', `✗ ${e instanceof Error ? e.message : 'command failed'}`);
    }
  }, [input, runnerId, courseCode, checkpoints, push, remember, attach, printHelp]);

  /* ---- external workflow job (from Plan / sidebar buttons) ---- */
  useEffect(() => {
    const req = jobRequest;
    if (!req || req.nonce === lastReqNonce.current) return;
    lastReqNonce.current = req.nonce;
    void (async () => {
      if (runningRef.current) { push('err', '✗ A skill is already running — stop it or wait for it to finish.'); onToast('A skill is already running.', true); return; }
      push('cmd', `$ ${req.label}`);
      try {
        const { job } = await postJson<{ job: { id: string } }>('/api/jobs', {
          runner: runnerId, courseCode, workflow: req.workflow, lecture: req.lecture, options: req.options, checkpoints,
        });
        attach(job.id, req.label);
      } catch (e) { push('err', `✗ ${e instanceof Error ? e.message : 'failed to start'}`); }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobRequest?.nonce]);

  useEffect(() => {
    const p = prefill;
    if (!p || p.nonce === lastPrefillNonce.current) return;
    lastPrefillNonce.current = p.nonce;
    setInput(p.text); focusInput();
  }, [prefill?.nonce]);

  /* ---- suggestions ---- */
  const suggestions = useMemo(() => {
    const m = input.match(/^\/([A-Za-z0-9_-]*)$/);
    if (!m) return [];
    const q = m[1].toLowerCase();
    const list = skills
      .filter((s) => s.name.toLowerCase().includes(q))
      .sort((a, b) => {
        const aw = a.workflow !== 'skill-command' ? 0 : 1;
        const bw = b.workflow !== 'skill-command' ? 0 : 1;
        const ap = a.name.toLowerCase().startsWith(q) ? 0 : 1;
        const bp = b.name.toLowerCase().startsWith(q) ? 0 : 1;
        return aw - bw || ap - bp || a.name.localeCompare(b.name);
      });
    return list.slice(0, 8);
  }, [input, skills]);

  useEffect(() => { if (!suggestions.length) setSugOpen(false); else if (input.startsWith('/') && !input.includes(' ')) setSugOpen(true); }, [suggestions, input]);

  const complete = (s: SkillInfo) => {
    setInput(`/${s.name} `);
    setSugOpen(false);
    setSugIdx(0);
    focusInput();
  };

  const onKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (sugOpen && suggestions.length) {
      if (e.key === 'ArrowDown') { e.preventDefault(); setSugIdx((i) => (i + 1) % suggestions.length); return; }
      if (e.key === 'ArrowUp') { e.preventDefault(); setSugIdx((i) => (i - 1 + suggestions.length) % suggestions.length); return; }
      if (e.key === 'Tab') { e.preventDefault(); complete(suggestions[sugIdx] || suggestions[0]); return; }
      if (e.key === 'Escape') { setSugOpen(false); return; }
      if (e.key === 'Enter') {
        e.preventDefault();
        const active = suggestions[sugIdx] || suggestions[0];
        // Completing the skill name first; pressing Enter on a command with args runs it.
        if (!input.trim().includes(' ')) complete(active);
        else void runCommand();
        return;
      }
    }
    if (e.key === 'Enter') { e.preventDefault(); void runCommand(); return; }
    if (e.key === 'ArrowUp' && history.length) { e.preventDefault(); const ni = Math.min(histIdx + 1, history.length - 1); setHistIdx(ni); setInput(history[ni] || ''); }
    if (e.key === 'ArrowDown' && histIdx >= 0) {
      e.preventDefault();
      const ni = histIdx - 1;
      setHistIdx(ni);
      setInput(ni >= 0 ? history[ni] || '' : '');
    }
  };

  const stop = async () => { if (jobId) { try { await api(`/api/jobs/${encodeURIComponent(jobId)}/cancel`, { method: 'POST', body: '{}' }); push('info', 'Stop requested — SIGINT sent to the runner.'); } catch (e) { push('err', `✗ ${e instanceof Error ? e.message : 'stop failed'}`); } } };
  const approve = async () => { if (jobId) { try { await api(`/api/jobs/${encodeURIComponent(jobId)}/approve`, { method: 'POST', body: '{}' }); } catch (e) { push('err', `✗ ${e instanceof Error ? e.message : 'approve failed'}`); } } };

  /* ---- pipeline data ---- */
  const weeks = progress?.weeks || [];
  const stageKeys = useMemo(() => {
    const present = new Set<string>();
    for (const w of weeks) for (const k of Object.keys(w.stages)) if (!HIDDEN_STAGES.has(k)) present.add(k);
    const ordered = STAGE_ORDER.filter((k) => present.has(k));
    const extras = [...present].filter((k) => !STAGE_ORDER.includes(k)).sort();
    return [...ordered, ...extras];
  }, [weeks]);

  const totalStages = weeks.reduce((n, w) => n + stageKeys.filter((k) => (w.stages[k]?.status || 'absent') !== 'skipped').length, 0);
  const doneStages = weeks.reduce((n, w) => n + stageKeys.filter((k) => DONE_STATUSES.has(w.stages[k]?.status || 'absent')).length, 0);
  // A week is incomplete when at least one non-skipped core stage isn't deployed/built yet.
  const firstIncomplete = weeks.find((w) => stageKeys.some((k) => {
    const st = w.stages[k]?.status || 'absent';
    if (st === 'skipped' || st === 'quarto') return false;
    return !DONE_STATUSES.has(st);
  }));
  const nextCommand = weeks.length === 0
    ? `/syllabus ${courseCode}`
    : firstIncomplete
      ? `/build-week ${courseCode}/${firstIncomplete.week}`
      : `/publish-course-hub ${courseCode}`;
  const lectureTitleFor = (week: string, deck: string) =>
    detail?.lectures.find((l) => l.id === deck || l.number === week)?.title || '';

  const runNext = () => void runCommand(nextCommand);

  return (
    <div className="animate-fade-up space-y-4">
      <PageHead
        eyebrow={`${courseCode} · Terminal`}
        title="Skill terminal"
        sub="The same /skills you use in the terminal — typed here or picked from the end-to-end pipeline below. Runs locally with your own CLI; nothing uploads."
        action={<>
          <button type="button" onClick={onOpenPlan} className={btnGhost}>Plan</button>
          <button type="button" onClick={onOpenPublish} className={btnGhost}>Publish check</button>
        </>}
      />

      {/* ---------------- terminal ---------------- */}
      <section className="overflow-hidden rounded-2xl bg-slate-950 text-slate-200 ring-1 ring-slate-800 shadow-[0_24px_60px_-30px_rgba(15,23,42,0.6)]" aria-label="Skill terminal">
        <header className="flex flex-wrap items-center gap-2 border-b border-white/10 px-4 py-2.5">
          <span className="flex gap-1.5" aria-hidden>
            <span className="h-2.5 w-2.5 rounded-full bg-red-400/80" /><span className="h-2.5 w-2.5 rounded-full bg-amber-400/80" /><span className="h-2.5 w-2.5 rounded-full bg-emerald-400/80" />
          </span>
          <span className="font-mono text-[11.5px] text-slate-400">academic-engine — {courseCode || 'no course'}</span>
          {running && (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-500/15 px-2 py-0.5 font-mono text-[11px] text-emerald-300">
              <LoaderCircle className="h-3 w-3 animate-spin" /> {stage || 'running'} · {elapsed}s
            </span>
          )}
          <span className="ml-auto flex flex-wrap items-center gap-2">
            <label className="inline-flex cursor-pointer items-center gap-1.5 font-mono text-[11px] text-slate-400">
              <input type="checkbox" checked={checkpoints} onChange={(e) => setCheckpoints(e.target.checked)} className="h-3.5 w-3.5 rounded accent-amber-400" />
              pause at stages
            </label>
            {awaiting && (
              <button type="button" onClick={() => void approve()} className="inline-flex items-center gap-1 rounded-md bg-amber-400 px-2.5 py-1 font-mono text-[11px] font-semibold text-slate-950 transition hover:bg-amber-300">
                <Check className="h-3.5 w-3.5" /> Approve &amp; continue
              </button>
            )}
            {running && (
              <button type="button" onClick={() => void stop()} className="inline-flex items-center gap-1 rounded-md bg-red-500/15 px-2.5 py-1 font-mono text-[11px] font-semibold text-red-300 ring-1 ring-inset ring-red-500/30 transition hover:bg-red-500/25">
                <Square className="h-3 w-3" /> Stop
              </button>
            )}
            <button type="button" onClick={() => { setLines([]); focusInput(); }} title="Clear terminal" aria-label="Clear terminal" className="grid h-7 w-7 place-items-center rounded-md text-slate-500 transition hover:bg-white/10 hover:text-slate-200">
              <Trash2 className="h-3.5 w-3.5" />
            </button>
          </span>
        </header>

        <div ref={bodyRef} className="h-[320px] overflow-y-auto px-4 py-3 font-mono text-[12.5px] leading-relaxed" aria-live="polite">
          {lines.length === 0 && (
            <div className="text-slate-400">
              <p><span className="text-emerald-400">~/academic-engine/{courseCode || 'course'}</span> <span className="text-slate-500">$</span> <span className="text-slate-200">/help</span></p>
              <p className="mt-2 text-slate-500">Skills terminal — pick from the pipeline below, or type <span className="text-slate-300">/</span> to search {skills.length || 'all'} .claude/skills skills.</p>
              <div className="mt-3 grid gap-1 sm:grid-cols-2">
                {QUICK_SKILLS.map((q) => (
                  <button key={q.name} type="button" onClick={() => { setInput(`/${q.name} `); focusInput(); }}
                    className="group flex items-baseline gap-2 rounded-lg px-2 py-1 text-left transition hover:bg-white/5">
                    <span className="text-amber-300 group-hover:text-amber-200">/{q.name}</span>
                    <span className="truncate text-[11px] text-slate-500">{q.hint}</span>
                  </button>
                ))}
              </div>
            </div>
          )}
          {lines.map((l) => (
            <div key={l.id} className={cn(
              'whitespace-pre-wrap break-words',
              l.kind === 'cmd' && 'mt-2 font-semibold text-slate-100',
              l.kind === 'stage' && 'font-semibold text-amber-300',
              l.kind === 'log' && 'text-slate-400',
              l.kind === 'err' && 'text-red-400',
              l.kind === 'ok' && 'text-emerald-300',
              l.kind === 'checkpoint' && 'font-semibold text-amber-200',
              l.kind === 'info' && 'text-slate-400',
            )}>
              {l.kind === 'cmd' ? (
                <><span className="text-emerald-400">~/academic-engine/{courseCode || 'course'}</span> <span className="text-slate-500">$</span> {l.text.replace(/^\$ /, '')}</>
              ) : l.text}
            </div>
          ))}
          {running && <div className="mt-1 inline-block h-3.5 w-2 animate-pulse bg-amber-300/80" aria-hidden />}
        </div>

        {/* prompt + autocomplete */}
        <div className="relative border-t border-white/10 px-4 py-3">
          {sugOpen && suggestions.length > 0 && (
            <ul className="absolute bottom-full left-3 right-3 z-20 mb-2 max-h-72 overflow-y-auto rounded-xl bg-slate-900 p-1.5 font-mono text-[12px] shadow-2xl ring-1 ring-white/15" role="listbox" aria-label="Skills">
              {suggestions.map((s, i) => (
                <li key={s.name}>
                  <button type="button" role="option" aria-selected={i === sugIdx}
                    onMouseEnter={() => setSugIdx(i)}
                    onMouseDown={(e) => { e.preventDefault(); complete(s); }}
                    className={cn('flex w-full items-baseline gap-2 rounded-lg px-2.5 py-1.5 text-left transition',
                      i === sugIdx ? 'bg-amber-400/15 text-amber-200' : 'text-slate-300 hover:bg-white/5')}>
                    <span className="shrink-0 font-semibold">/{s.name}</span>
                    <span className="truncate text-[11px] text-slate-500">{s.argumentHint || s.description}</span>
                  </button>
                </li>
              ))}
              <li className="flex items-center justify-between px-2.5 pb-0.5 pt-1.5 text-[10.5px] text-slate-500">
                <span>↑↓ navigate · Tab/↵ complete</span><span>enter args, then ↵ to run</span>
              </li>
            </ul>
          )}
          <form onSubmit={(e) => { e.preventDefault(); void runCommand(); }} className="flex items-center gap-2 font-mono text-[13px]">
            <span className="shrink-0 text-emerald-400">~/academic-engine/{courseCode || 'course'}</span>
            <span className="shrink-0 text-slate-500">$</span>
            <input
              ref={inputRef}
              value={input}
              onChange={(e) => { setInput(e.target.value); setSugIdx(0); }}
              onKeyDown={onKeyDown}
              spellCheck={false} autoComplete="off" autoCapitalize="off"
              placeholder="type / for skills — e.g. /build-week CS401/09"
              aria-label="Skill command"
              className="min-w-0 flex-1 bg-transparent text-slate-100 caret-amber-300 outline-none placeholder:text-slate-600"
            />
            <button type="submit" disabled={running} title="Run (↵)"
              className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-white/10 px-2.5 py-1 font-sans text-[12px] font-semibold text-slate-200 transition hover:bg-white/20 disabled:opacity-40">
              <CornerDownLeft className="h-3.5 w-3.5" /> Run
            </button>
          </form>
        </div>
      </section>

      {/* ---------------- end-to-end pipeline ---------------- */}
      <Card className="overflow-hidden p-0">
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-stone-900/10 px-5 py-4 dark:border-slate-800">
          <div className="min-w-0">
            <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-amber-700 dark:text-amber-400">End-to-end pipeline</p>
            <h2 className="mt-0.5 font-serif text-lg font-semibold text-slate-900 dark:text-white">
              {courseCode} — {weeks.length} week{weeks.length === 1 ? '' : 's'} <span className="font-normal text-slate-400">· {doneStages}/{totalStages} stages done</span>
            </h2>
            <p className="mt-0.5 font-mono text-[11px] text-slate-400">{progress?.exists ? progress.path : 'no progress registry yet — stages derived from disk'}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" onClick={runNext} disabled={running}
              title="Run this command in the terminal"
              className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-3 py-2 font-mono text-[12px] font-semibold text-white transition hover:bg-slate-700 disabled:opacity-40 dark:bg-slate-100 dark:text-slate-900 dark:hover:bg-white">
              <Play className="h-3.5 w-3.5" /> next: {nextCommand}
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-stone-100 px-5 py-2 text-[11px] text-slate-400 dark:border-slate-800">
          <span className="font-semibold uppercase tracking-wide">Legend</span>
          {['deployed', 'built', 'present', 'absent', 'skipped'].map((s) => (
            <span key={s} className={cn('inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10.5px] font-semibold', stageStyle(s))}>{s}</span>
          ))}
          <span className="ml-auto">click a stage to load its /skill · click Run week to execute /build-week</span>
        </div>

        {weeks.length === 0 ? (
          <div className="px-5 py-8 text-center">
            <p className="mx-auto max-w-md text-sm leading-relaxed text-slate-500 dark:text-slate-400">
              No weeks yet for {courseCode}. Start with <code className="rounded bg-stone-100 px-1 py-0.5 font-mono text-[12px] dark:bg-slate-800">/syllabus {courseCode}</code>, then run the first week from here.
            </p>
            <button type="button" onClick={() => void runCommand(`/syllabus ${courseCode}`)} disabled={running} className={cn(btnPrimary, 'mt-3')}>
              <Play className="h-4 w-4" /> Run /syllabus {courseCode}
            </button>
          </div>
        ) : (
          <div className="max-h-[520px] divide-y divide-stone-100 overflow-y-auto dark:divide-slate-800">
            {weeks.map((w) => {
              const title = lectureTitleFor(w.week, w.deck);
              const weekDone = stageKeys.every((k) => {
                const st = w.stages[k]?.status || 'absent';
                return st === 'skipped' || DONE_STATUSES.has(st);
              });
              return (
                <div key={w.week} className="grid gap-2 px-5 py-3 sm:grid-cols-[3.2rem_minmax(0,1fr)_auto] sm:items-center">
                  <div className="flex items-center gap-2 sm:block">
                    <span className="font-mono text-[13px] font-bold text-amber-700 dark:text-amber-400">{w.week}</span>
                    {weekDone && <Check className="inline h-3.5 w-3.5 text-emerald-600 sm:ml-0.5 sm:mt-0.5" aria-label="week complete" />}
                  </div>
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-baseline gap-x-2">
                      <span className="truncate font-mono text-[12.5px] font-medium text-slate-800 dark:text-slate-100">{w.deck || `week ${w.week}`}</span>
                      {title && <span className="truncate text-[12px] text-slate-400">{title}</span>}
                    </div>
                    <div className="mt-1.5 flex flex-wrap gap-1">
                      {stageKeys.map((k) => {
                        const stObj = w.stages[k];
                        const status = stObj?.status || 'absent';
                        const cmd = stageCommand(k, courseCode, w.deck || w.week, progress?.labMode || '');
                        return (
                          <button
                            key={k}
                            type="button"
                            disabled={status === 'skipped' || running}
                            title={`${stageLabel(k)}: ${status}${stObj?.note ? ` — ${stObj.note}` : ''}\nclick to load: ${cmd}`}
                            onClick={() => { setInput(cmd); focusInput(); }}
                            className={cn('rounded-full border px-2 py-0.5 text-[10.5px] font-semibold transition hover:brightness-95 disabled:cursor-default', stageStyle(status))}
                          >
                            {stageLabel(k)}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button" disabled={running}
                      title={`Run /build-week ${courseCode}/${w.week}`}
                      onClick={() => void runCommand(`/build-week ${courseCode}/${w.week}`)}
                      className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 font-mono text-[11px] font-semibold text-slate-600 ring-1 ring-inset ring-stone-900/10 transition hover:bg-slate-900 hover:text-white hover:ring-slate-900 disabled:opacity-40 dark:text-slate-300 dark:ring-slate-700 dark:hover:bg-slate-100 dark:hover:text-slate-900">
                      <Play className="h-3 w-3" /> Run week
                    </button>
                    {title && w.stages.slides && (w.stages.slides.status === 'deployed' || w.stages.slides.status === 'built' || w.stages.slides.status === 'present') && (
                      <button type="button" onClick={() => onPreview(detail?.lectures.find((l) => l.id === w.deck)?.id || '')} title="Preview this lecture" className="grid h-7 w-7 place-items-center rounded-lg text-slate-400 ring-1 ring-inset ring-stone-900/10 transition hover:bg-slate-50 hover:text-slate-700 dark:ring-slate-700 dark:hover:bg-slate-800">
                        <ArrowRight className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </Card>

      <p className="flex flex-wrap items-center gap-x-4 gap-y-1 px-1 text-[12px] text-slate-400">
        <span className="inline-flex items-center gap-1.5"><TerminalSquare className="h-3.5 w-3.5" /> {skills.length || '…'} skills available · runner <Tag tone="accent">{runnerId}</Tag></span>
        <span className="inline-flex items-center gap-1.5"><History className="h-3.5 w-3.5" /> command history: ↑/↓ in the prompt</span>
        <span className="inline-flex items-center gap-1.5"><CircleCheck className="h-3.5 w-3.5 text-emerald-600" /> keys &amp; handouts never publish</span>
        <span className="inline-flex items-center gap-1.5"><CircleAlert className="h-3.5 w-3.5 text-amber-600" /> quality gate ≥80/100 before shipping</span>
      </p>
    </div>
  );
}
