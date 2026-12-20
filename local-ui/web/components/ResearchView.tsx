'use client';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { CircleAlert, CircleCheck, History, LoaderCircle, Play, RotateCcw, Search, Square } from 'lucide-react';
import type { SkillInfo, UsageEntry, UsageReport } from '@/lib/api';
import { api, postJson } from '@/lib/api';
import { formatTokens } from '@/lib/usage';
import { Card, PageHead, Tag, btnPrimary, cn, fieldCls } from './ui';

/** Plain-English labels for the research skills researchers reach for first. */
const QUICK_LABELS: Record<string, string> = {
  'lit-review': 'Literature review',
  'review-paper': 'Review a paper',
  'seven-pass-review': 'Deep paper review (7 passes)',
  'respond-to-referees': 'Respond to referees',
  'grant-proposal': 'Grant proposal scaffold',
  'preregister': 'Preregistration plan',
  'research-ideation': 'Research ideas & hypotheses',
  'teach-from-paper': 'Paper → lecture pack',
  'build-talk-deck': 'Conference talk deck',
  'replication-package': 'Replication package',
  'data-analysis': 'Data analysis (R)',
  'accreditation': 'NBA accreditation file',
  'grade': 'Grade & attainment tally',
  'proofread': 'Proofread a draft',
  'verify-claims': 'Verify claims against sources',
  'submission-disclosures': 'Submission disclosures',
};

interface RLine { id: number; kind: 'cmd' | 'log' | 'ok' | 'err' | 'info'; text: string }

function projectCommandLabel(command: string) {
  try {
    const request = JSON.parse(command.slice('/research-project '.length));
    return request.stage + ' · ' + request.topic;
  } catch { return 'Research project'; }
}

export function ResearchView({ courseCode, runnerId, onToast }: {
  courseCode: string;
  runnerId: string;
  onToast: (msg: string, err?: boolean) => void;
}) {
  const [skills, setSkills] = useState<SkillInfo[]>([]);
  const [query, setQuery] = useState('');
  const [selected, setSelected] = useState<SkillInfo | null>(null);
  const [args, setArgs] = useState('');
  const [lines, setLines] = useState<RLine[]>([]);
  const [recent, setRecent] = useState<UsageEntry[]>([]);
  const [running, setRunning] = useState(false);
  const [jobId, setJobId] = useState('');
  const idRef = useRef(0);
  const esRef = useRef<EventSource | null>(null);
  const logRef = useRef<HTMLDivElement>(null);

  const push = useCallback((kind: RLine['kind'], text: string) => {
    idRef.current += 1;
    setLines((prev) => [...prev.slice(-299), { id: idRef.current, kind, text }]);
  }, []);

  const loadRecent = useCallback(() => {
    api<UsageReport>('/api/usage')
      .then((r) => setRecent((r.entries || []).filter(e => e.workflow === 'skill-command').slice(0, 4)))
      .catch(() => { /* history is best-effort */ });
  }, []);

  useEffect(() => {
    api<{ skills: SkillInfo[] }>('/api/skills')
      .then((d) => setSkills(d.skills || []))
      .catch(() => onToast('Could not load the skill library — is the local engine running?', true));
    loadRecent();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => () => { esRef.current?.close(); }, []);

  useEffect(() => {
    logRef.current?.scrollTo({ top: logRef.current.scrollHeight });
  }, [lines]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    const tools = skills.filter(s => s.name !== 'research-project');
    const pool = q
      ? tools.filter((s) => `${s.name} ${s.description} ${QUICK_LABELS[s.name] || ''}`.toLowerCase().includes(q))
      : tools;
    return pool;
  }, [skills, query]);

  const [stage, setStage] = useState<'Survey' | 'Gaps' | 'Draft'>('Survey');
  const [topic, setTopic] = useState('');
  const [method, setMethod] = useState('Scoping review');
  const [inputs, setInputs] = useState({ Survey: '', Gaps: '', Draft: '' });
  const evidence = inputs[stage];
  const [question, setQuestion] = useState('');
  const [empirical, setEmpirical] = useState(false);
  const [more, setMore] = useState(false);
  const ready = skills.some(s => s.name === 'research-project');
  const valid = ready && topic.trim() && (stage !== 'Draft' || (question.trim() && (!empirical || evidence.trim())));
  const projectCommand = '/research-project ' + JSON.stringify({
    stage, topic: topic.trim(), method, evidence: evidence.trim(),
    ...(stage === 'Draft' ? { question: question.trim(), paper: empirical ? 'Empirical' : 'Proposal' } : {}),
  });

  const attach = useCallback((id: string, label: string) => {
    esRef.current?.close();
    const es = new EventSource(`/api/jobs/${encodeURIComponent(id)}/events`);
    esRef.current = es;
    es.addEventListener('job', (m) => {
      let ev: { type?: string; text?: string; message?: string; code?: number; cancelled?: boolean };
      try { ev = JSON.parse((m as MessageEvent).data); } catch { return; }
      if (ev.type === 'log' && ev.text) {
        const t = String(ev.text).replace(/\s+/g, ' ').trim();
        if (t && !/^\s*(system|assistant|result|user)\s*$/i.test(t)) push('log', t);
      } else if (ev.type === 'error') {
        push('err', `✗ ${ev.message || 'Runner error'}`);
      } else if (ev.type === 'done') {
        es.close(); esRef.current = null;
        setRunning(false);
        const ok = !ev.cancelled && ev.code === 0;
        push(ok ? 'ok' : 'err', ok ? `✓ ${label} — done. Outputs are in your workspace (check Library / course folders).` : ev.cancelled ? '■ Stopped.' : `✗ Finished with exit code ${ev.code}.`);
        onToast(ok ? `${label} finished.` : `${label} stopped/finished with errors — see the log.`, !ok);
        loadRecent();
      }
    });
    es.onerror = () => { /* browser retries; done closes the stream */ };
  }, [push, onToast, loadRecent]);

  const run = useCallback(async (override?: string) => {
    if (running) return;
    if (!selected && !override) return;
    const command = override || `/${selected!.name}${args.trim() ? ` ${args.trim()}` : ''}`;
    push('cmd', `$ ${command.startsWith('/research-project ') ? projectCommandLabel(command) : command}${courseCode && !command.startsWith('/research-project ') ? `   (course ${courseCode})` : '   (general workspace)'}`);
    setJobId('');
    setRunning(true);
    try {
      const { job } = await postJson<{ job: { id: string } }>('/api/command', { command, runner: runnerId, courseCode: command.startsWith('/research-project ') ? '' : courseCode });
      setJobId(job.id);
      attach(job.id, command.split(/\s+/)[0]);
    } catch (e) {
      setRunning(false);
      push('err', `✗ ${e instanceof Error ? e.message : 'command failed to start'}`);
    }
  }, [selected, args, running, courseCode, runnerId, push, attach]);

  const stop = useCallback(async () => {
    if (!jobId) return;
    try { await api(`/api/jobs/${encodeURIComponent(jobId)}/cancel`, { method: 'POST', body: '{}' }); push('info', 'Stop requested.'); }
    catch (e) { push('err', `✗ ${e instanceof Error ? e.message : 'stop failed'}`); }
  }, [jobId, push]);

  const pick = (s: SkillInfo) => { setSelected(s); setArgs(''); };

  return (
    <div className="animate-fade-up space-y-4">
      <PageHead title="Research" sub="Survey the literature, check an open question and draft a paper grounded in sources." />
      <Card>
        <div className="grid gap-2 sm:grid-cols-3">
          {(['Survey', 'Gaps', 'Draft'] as const).map((step, i) => (
            <button key={step} type="button" aria-pressed={!more && stage === step}
              onClick={() => { setStage(step); setMore(false); }}
              className={cn('rounded-xl px-3 py-3 text-sm font-semibold ring-1 ring-slate-500/25',
                !more && stage === step && 'bg-[#125362] text-white')}>
              {i + 1} · {['Literature survey', 'Check gaps', 'Draft paper'][i]}
            </button>
          ))}
        </div>
        {!more && <div className="mt-4 space-y-3 text-sm">
          <label className="block">Research topic
            <input value={topic} onChange={e => setTopic(e.target.value)}
              className={fieldCls} placeholder="e.g. Feedback timing in introductory programming" />
          </label>
          {stage === 'Survey' && <label className="block">Review method
            <select value={method} onChange={e => setMethod(e.target.value)} className={fieldCls}>
              <option>Rapid scan</option><option>Scoping review</option><option>Systematic review with human screening</option>
            </select>
          </label>}
          {stage === 'Draft' && <>
            <label className="block">Question selected after reviewing the evidence
              <input className={fieldCls} value={question} onChange={e => setQuestion(e.target.value)} />
            </label>
            <label className="flex items-center gap-2"><input type="checkbox" checked={empirical} onChange={e => setEmpirical(e.target.checked)} />
              Include results from my completed study</label>
          </>}
          <label className="block">{stage === 'Survey' ? 'Scope, years and sources (optional)' : stage === 'Draft' && empirical ? 'Study results and evidence paths (required)' : 'Evidence paths (optional if a matching survey exists)'}
            <textarea className={fieldCls} rows={2} value={evidence} onChange={e => setInputs({ ...inputs, [stage]: e.target.value })}
              placeholder="Add constraints, DOIs or workspace file paths" />
          </label>
          <p className="text-slate-600 dark:text-slate-300">{stage === 'Survey'
            ? 'Get a search log, screening table, synthesis and BibTeX references. Review eligibility decisions yourself.'
            : stage === 'Gaps' ? 'Compare recent studies and counterevidence. Review ranked questions before choosing one. Novelty needs verification.'
            : 'Get a proposal or evidence-backed manuscript with references and a claim audit. Missing findings stay unresolved.'}</p>
          <p className="text-xs">Your connected assistant writes to Research/. Live search depends on its access. Use the same topic across steps.</p>
          {!ready && skills.length > 0 && <p role="alert">The research-project skill is missing. Update the workspace skills or use More tools.</p>}
          {!running && <button type="button" disabled={!valid} className={btnPrimary} onClick={() => void run(projectCommand)}>
            <Play className="h-4 w-4" />{stage === 'Survey' ? 'Start survey' : stage === 'Gaps' ? 'Check gaps' : empirical ? 'Draft manuscript' : 'Draft proposal'}
          </button>}
        </div>}
        <button className="mt-4 text-sm font-semibold underline" type="button" aria-expanded={more} onClick={() => setMore(!more)}>
          {more ? 'Back to project' : 'More tools · peer review, grants and replication'}
        </button>
        {running && <button type="button" disabled={!jobId} onClick={() => void stop()} className={cn(btnPrimary, 'ml-3 bg-red-700')}><Square className="h-4 w-4" /> Stop</button>}
      </Card>
      {(more || lines.length > 0) && <Card>
        {more && <>
        <div className="flex flex-wrap items-end gap-3">
          <div className="min-w-[220px] flex-1">
            <label htmlFor="research-search" className="mb-1 block text-[11px] font-semibold uppercase tracking-[0.12em] text-slate-500 dark:text-slate-400">Find a skill</label>
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-600 dark:text-slate-400" />
              <input id="research-search" value={query} onChange={(e) => setQuery(e.target.value)}
                placeholder="Search tools…"
                className={cn(fieldCls, 'pl-9')} />
            </div>
          </div>
          <div className="min-w-[260px] flex-[2]">
            <label htmlFor="research-args" className="mb-1 block text-[11px] font-semibold uppercase tracking-[0.12em] text-slate-500 dark:text-slate-400">
              {selected ? `Arguments for /${selected.name}` : 'Arguments'}
            </label>
            <input id="research-args" value={args} onChange={(e) => setArgs(e.target.value)}
              disabled={!selected}
              placeholder={selected?.argumentHint || 'What should it work on? e.g. a paper title, a file path, CS502/05…'}
              className={fieldCls}
              onKeyDown={(e) => { if (e.key === 'Enter') void run(); }} />
          </div>
          {!running && (
            <button type="button" onClick={() => void run()} disabled={!selected} className={btnPrimary}>
              <Play className="h-4 w-4" /> Run skill
            </button>
          )}
        </div>
        <p className="mt-3 text-[12px] leading-relaxed text-slate-500 dark:text-slate-400">
          {selected
            ? <>{QUICK_LABELS[selected.name] ? <strong className="text-slate-700 dark:text-slate-200">{QUICK_LABELS[selected.name]}</strong> : <strong className="text-slate-700 dark:text-slate-200">/{selected.name}</strong>}: {selected.description || 'Runs in your workspace with your connected AI assistant.'} </>
            : 'Pick a tool from the library below, then describe what it should work on.'}
          {' '}Runs {courseCode ? <>in the context of course <strong>{courseCode}</strong></> : <>in the <strong>general workspace</strong> (no course selected — name files or a paper in the arguments)</>}.
        </p>
        </>}
        {lines.length > 0 && (
          <div className="mt-4">
            <div className="mb-2 flex items-center gap-2">
              <span className="text-[11px] font-semibold uppercase tracking-[0.12em] text-slate-500 dark:text-slate-400">Output</span>
              {running && <LoaderCircle className="h-3.5 w-3.5 animate-spin text-slate-600 dark:text-slate-400" aria-label="Running" />}
              <button type="button" onClick={() => setLines([])} className="ml-auto text-[12px] font-semibold text-slate-500 underline-offset-2 hover:underline dark:text-slate-400">Clear</button>
            </div>
            <div ref={logRef} aria-live="polite" className="max-h-80 space-y-1 overflow-y-auto rounded-2xl bg-slate-950/[0.97] p-4 font-mono text-[12px] leading-relaxed text-slate-200">
              {lines.map((l) => (
                <p key={l.id} className={cn(
                  l.kind === 'cmd' && 'font-semibold text-amber-200',
                  l.kind === 'err' && 'text-red-300',
                  l.kind === 'ok' && 'font-semibold text-emerald-300',
                  l.kind === 'info' && 'text-slate-600 dark:text-slate-400',
                )}>{l.text}</p>
              ))}
            </div>
          </div>
        )}
      </Card>}

      {recent.length > 0 && (
        <Card>
          <div className="mb-2 flex items-baseline justify-between gap-2">
            <h3 className="flex items-center gap-2 font-serif text-base font-semibold text-slate-900 dark:text-white"><History className="h-4 w-4 text-slate-400" /> Recent runs</h3>
            <Tag tone="mut">kept on this machine</Tag>
          </div>
          <ul className="divide-y divide-stone-900/[0.06] dark:divide-white/[0.07]">
            {recent.map((e) => (
              <li key={e.id} className="flex items-center gap-3 py-2">
                {e.status === 'done'
                  ? <CircleCheck className="h-4 w-4 shrink-0 text-emerald-600 dark:text-emerald-400" aria-label="Finished" />
                  : e.status === 'cancelled'
                    ? <Square className="h-3.5 w-3.5 shrink-0 text-slate-400" aria-label="Stopped" />
                    : <CircleAlert className="h-4 w-4 shrink-0 text-red-600 dark:text-red-400" aria-label="Failed" />}
                <div className="min-w-0 flex-1">
                  <p className="truncate text-[13px] font-semibold text-slate-800 dark:text-slate-100">{e.label?.startsWith('/research-project ') ? projectCommandLabel(e.label) : e.label || e.workflow}</p>
                  <p className="text-[11.5px] text-slate-600 dark:text-slate-400">
                    {new Date(e.at).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })}
                    {' · '}{e.courseCode && e.courseCode !== 'GENERAL' ? e.courseCode : 'General workspace'}
                    {' · '}{e.workflow}
                    {e.tokens?.totalTokens ? ` · ${formatTokens(e.tokens.totalTokens)} tok` : ''}
                  </p>
                </div>
                {typeof e.label === 'string' && e.label.startsWith('/') && !e.label.startsWith('/research-project ') && !running && (
                  <button type="button" onClick={() => void run(e.label)} className={cn(btnPrimary, 'shrink-0 px-2.5 py-1 text-[11.5px]')} title={`Run again: ${e.label}`}>
                    <RotateCcw className="h-3.5 w-3.5" /> Run again
                  </button>
                )}
              </li>
            ))}
          </ul>
          <p className="mt-2 text-[11.5px] text-slate-500 dark:text-slate-400">History lives in your local usage ledger and survives restarts. Full list with costs: the usage button in the top bar.</p>
        </Card>
      )}

      {more && <Card>
        <div className="mb-3 flex items-baseline justify-between gap-2">
          <h3 className="font-serif text-base font-semibold text-slate-900 dark:text-white">Skill library</h3>
          <Tag tone="mut">{filtered.length} of {skills.length} skills</Tag>
        </div>
        {skills.length === 0 ? (
          <p className="text-[13px] text-slate-500 dark:text-slate-400">Loading skills…</p>
        ) : filtered.length === 0 ? (
          <p className="text-[13px] text-slate-500 dark:text-slate-400">No skill matches “{query}”. Try fewer words.</p>
        ) : (
          <ul className="divide-y divide-stone-900/[0.06] dark:divide-white/[0.07]">
            {filtered.map((s) => (
              <li key={s.name}>
                <button type="button" onClick={() => pick(s)} aria-pressed={selected?.name === s.name}
                  className={cn('flex w-full items-start gap-3 px-2 py-2.5 text-left transition-colors',
                    selected?.name === s.name ? 'rounded-lg bg-teal-900/[0.06] dark:bg-white/[0.06]' : 'hover:bg-stone-900/[0.03] dark:hover:bg-white/[0.04]')}>
                  <span className="min-w-0 flex-1">
                    <span className="block text-[13px] font-semibold text-slate-800 dark:text-slate-100">
                      /{s.name} <span className="ml-1 font-normal text-slate-500 dark:text-slate-400">{QUICK_LABELS[s.name] || ''}</span>
                    </span>
                    <span className="mt-0.5 block text-[12px] leading-snug text-slate-500 dark:text-slate-400">{s.description}</span>
                    {s.argumentHint && <span className="mt-0.5 block font-mono text-[11px] text-slate-600 dark:text-slate-400 dark:text-slate-500">{s.argumentHint}</span>}
                  </span>
                  {selected?.name === s.name && <CircleCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600 dark:text-emerald-400" aria-label="Selected" />}
                </button>
              </li>
            ))}
          </ul>
        )}
        <p className="mt-3 flex items-start gap-1.5 text-[12px] text-slate-500 dark:text-slate-400">
          <CircleAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <span>Skills run locally with your connected AI assistant and write into this workspace. Answer keys and instructor files stay private; nothing is published from here.</span>
        </p>
      </Card>}
    </div>
  );
}
