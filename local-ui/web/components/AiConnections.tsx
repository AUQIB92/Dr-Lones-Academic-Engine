'use client';
import { useCallback, useEffect, useState } from 'react';
import {
  Bot, CircleAlert, CircleCheck, KeyRound, LoaderCircle, PlugZap, ShieldCheck, Trash2, WandSparkles,
} from 'lucide-react';
import { api } from '@/lib/api';
import type { RunnerInfo } from '@/lib/api';
import { Card, Field, SectionTitle, Tag, fieldCls, btnPrimary, btnGhost, btnSmall, Skeleton, cn } from '@/components/ui';

interface ProviderMeta { id: string; label: string; defaultModel: string; keyHint: string; docs: string; blurb: string }
interface Connection { id: string; provider: string; label: string; keyHint: string }

const FALLBACK_PROVIDERS: ProviderMeta[] = [
  { id: 'openai', label: 'OpenAI', defaultModel: 'gpt-4o-mini', keyHint: 'sk-…', docs: 'platform.openai.com/api-keys', blurb: 'GPT models via the OpenAI API.' },
  { id: 'anthropic', label: 'Anthropic (Claude)', defaultModel: 'claude-3-5-sonnet-latest', keyHint: 'sk-ant-…', docs: 'console.anthropic.com/settings/keys', blurb: 'Claude models via the Anthropic API.' },
  { id: 'google', label: 'Google Gemini', defaultModel: 'gemini-1.5-flash', keyHint: 'AIza…', docs: 'aistudio.google.com/apikey', blurb: 'Gemini models via the Google AI API.' },
  { id: 'groq', label: 'Groq', defaultModel: 'llama-3.3-70b-versatile', keyHint: 'gsk_…', docs: 'console.groq.com/keys', blurb: 'Fast open-weight inference, OpenAI-compatible.' },
  { id: 'openrouter', label: 'OpenRouter', defaultModel: 'openai/gpt-4o-mini', keyHint: 'sk-or-…', docs: 'openrouter.ai/keys', blurb: 'One key for 300+ models from every major lab.' },
];

const CLI_HINTS: Record<string, string> = {
  'claude-code': 'Install Claude Code and sign in with your subscription (`claude` on PATH). Generation then runs with no API key.',
  codex: 'Install the Codex CLI and sign in (`codex` on PATH). Generation uses your ChatGPT/Codex plan.',
  opencode: 'Install OpenCode and sign in (`opencode` on PATH). Generation uses your OpenCode providers.',
};

export default function AiConnections({ runners, runnerId, onRunner }: {
  runners: RunnerInfo[];
  runnerId: string;
  onRunner: (id: string) => void;
}) {
  const [me, setMe] = useState<any>(null);
  const [providers, setProviders] = useState<ProviderMeta[]>(FALLBACK_PROVIDERS);
  const [connections, setConnections] = useState<Connection[]>([]);
  const [keys, setKeys] = useState<Record<string, string>>({});
  const [prompts, setPrompts] = useState<Record<string, string>>({});
  const [outputs, setOutputs] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<Record<string, boolean>>({});
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');
  const [loading, setLoading] = useState(true);

  const flash = (m: string) => { setMsg(m); setErr(''); };
  const fail = (e: unknown) => { setErr(e instanceof Error ? e.message : 'Something went wrong'); setMsg(''); };
  const setBusyKey = (k: string, v: boolean) => setBusy((b) => ({ ...b, [k]: v }));

  const load = useCallback(async () => {
    try {
      const [meData, conns] = await Promise.all([
        api<any>('/api/v1/auth/me').catch(() => null),
        api<any>('/api/v1/ai-connections').catch(() => ({ connections: [], providers: FALLBACK_PROVIDERS })),
      ]);
      setMe(meData);
      setConnections(conns.connections || []);
      if (conns.providers?.length) setProviders(conns.providers);
    } catch (e) { fail(e); }
    finally { setLoading(false); }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const connFor = (providerId: string) => connections.find((c) => c.provider === providerId);

  const saveKey = async (p: ProviderMeta) => {
    const apiKey = (keys[p.id] || '').trim();
    if (!apiKey) { fail(new Error(`Paste your ${p.label} API key first.`)); return; }
    setBusyKey(`save:${p.id}`, true);
    try {
      const d = await api<any>('/api/v1/ai-connections', { method: 'PUT', body: JSON.stringify({ provider: p.id, apiKey }) });
      setKeys((k) => ({ ...k, [p.id]: '' }));
      flash(`${p.label} key saved to your instructor profile (stored encrypted, shown as ${d.connection.keyHint}).`);
      await load();
    } catch (e) { fail(e); }
    finally { setBusyKey(`save:${p.id}`, false); }
  };

  const testKey = async (p: ProviderMeta) => {
    setBusyKey(`test:${p.id}`, true);
    try {
      const d = await api<any>(`/api/v1/ai-connections/${p.id}/test`, { method: 'POST', body: '{}' });
      if (d.ok) flash(`${p.label}: key works — provider accepted it (HTTP ${d.status}).`);
      else flash(`${p.label}: provider responded HTTP ${d.status || 'network error'}${d.error ? ` — ${d.error}` : ''}. Check the key and try again.`);
    } catch (e) { fail(e); }
    finally { setBusyKey(`test:${p.id}`, false); }
  };

  const generate = async (p: ProviderMeta) => {
    const prompt = (prompts[p.id] || '').trim();
    if (!prompt) { fail(new Error('Type a prompt to try generation.')); return; }
    setBusyKey(`gen:${p.id}`, true);
    try {
      const d = await api<any>(`/api/v1/ai-connections/${p.id}/generate`, { method: 'POST', body: JSON.stringify({ prompt }) });
      setOutputs((o) => ({ ...o, [p.id]: d.text || '(empty response)' }));
      flash(`${p.label} (${d.model}) generated a reply.`);
    } catch (e) { fail(e); }
    finally { setBusyKey(`gen:${p.id}`, false); }
  };

  const removeKey = async (p: ProviderMeta) => {
    setBusyKey(`del:${p.id}`, true);
    try {
      await api(`/api/v1/ai-connections/${p.id}`, { method: 'DELETE' });
      flash(`${p.label} key removed from your profile.`);
      await load();
    } catch (e) { fail(e); }
    finally { setBusyKey(`del:${p.id}`, false); }
  };

  if (loading) return <div className="space-y-4"><Skeleton className="h-24" /><Skeleton className="h-72" /></div>;

  return (
    <div className="animate-fade-up space-y-4">
      {/* Instructor profile */}
      <Card>
        <SectionTitle sub="Connections belong to your instructor profile — they follow you across workspaces and are never shared with students.">Instructor profile</SectionTitle>
        {me ? (
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <span className="grid h-11 w-11 place-items-center rounded-full bg-slate-900 font-serif text-base font-bold text-white dark:bg-slate-100 dark:text-slate-900">
              {(me.user?.name || '?').trim().charAt(0).toUpperCase()}
            </span>
            <div className="leading-tight">
              <div className="font-semibold">{me.user?.name}</div>
              <div className="text-xs text-slate-500">{me.user?.email}</div>
            </div>
            <Tag tone="mut">{(me.workspaces || []).length} workspace(s)</Tag>
            <span className="ml-auto inline-flex items-center gap-1.5 text-xs text-slate-500"><ShieldCheck className="h-4 w-4 text-emerald-600" /> API keys are encrypted at rest and never shown again</span>
          </div>
        ) : <p className="text-sm text-slate-600 dark:text-slate-400">Local workspace could not be read. Restart the Studio and refresh.</p>}
      </Card>

      {msg && <p className="rounded-2xl bg-emerald-50 px-4 py-3 text-sm text-emerald-800 ring-1 ring-inset ring-emerald-600/20 dark:bg-emerald-950 dark:text-emerald-200">{msg}</p>}
      {err && <p className="rounded-2xl bg-red-50 px-4 py-3 text-sm text-red-700 ring-1 ring-inset ring-red-600/20 dark:bg-red-950 dark:text-red-200">{err}</p>}

      {/* Local CLIs */}
      <Card>
        <SectionTitle sub="Detected on this machine by the local daemon. Generation uses the CLI's own signed-in subscription — no API key needed.">Local CLIs on this machine</SectionTitle>
        <div className="grid gap-3 md:grid-cols-3">
          {['claude-code', 'codex', 'opencode'].map((id) => {
            const r = runners.find((x) => x.id === id);
            const active = runnerId === id;
            return (
              <div key={id} className={cn('rounded-2xl p-4 ring-1 ring-inset', active ? 'bg-slate-900 text-white ring-slate-900 dark:bg-slate-100 dark:text-slate-900' : 'bg-slate-50 ring-stone-900/10 dark:bg-slate-800 dark:ring-slate-700')}>
                <div className="flex items-center justify-between gap-2">
                  <span className="font-serif font-semibold">{r?.label || id}</span>
                  {r?.installed
                    ? <Tag tone={active ? 'ok' : 'mut'}>ready{r.version ? ` · ${r.version}` : ''}</Tag>
                    : <Tag tone="bad">not found</Tag>}
                </div>
                <p className={cn('mt-2 text-[13px] leading-relaxed', active ? 'opacity-80' : 'text-slate-500 dark:text-slate-400')}>
                  {r?.installed ? CLI_HINTS[id] : (r?.remediation || CLI_HINTS[id])}
                </p>
                <button type="button" disabled={!r?.installed || active} onClick={() => onRunner(id)} className={cn(btnSmall, 'mt-3', active && 'opacity-60')}>
                  {active ? 'Used for generation' : r?.installed ? 'Use for generation' : 'Install the CLI, then refresh'}
                </button>
              </div>
            );
          })}
        </div>
      </Card>

      {/* API-key providers */}
      <Card>
        <SectionTitle sub="Paste a key from any major provider. It is encrypted on this machine, tied to your profile above, and used server-side for Test/Generate. Get keys: provider docs linked on each card.">Connect LLM providers by API key</SectionTitle>
        <div className="grid gap-4 lg:grid-cols-2">
          {providers.map((p) => {
            const conn = connFor(p.id);
            return (
              <div key={p.id} className="rounded-2xl bg-slate-50 p-4 ring-1 ring-inset ring-stone-900/10 dark:bg-slate-800 dark:ring-slate-700">
                <div className="flex flex-wrap items-center gap-2">
                  <Bot className="h-5 w-5 text-amber-600" />
                  <span className="font-serif font-semibold">{p.label}</span>
                  {conn
                    ? <Tag tone="ok"><CircleCheck className="h-3 w-3" /> connected {conn.keyHint}</Tag>
                    : <Tag tone="mut">not connected</Tag>}
                  <span className="ml-auto font-mono text-[11px] text-slate-600 dark:text-slate-400">{p.docs}</span>
                </div>
                <p className="mt-1.5 text-[13px] text-slate-500 dark:text-slate-400">{p.blurb} Default model: <code className="font-mono text-xs">{p.defaultModel}</code></p>

                <div className="mt-3 flex gap-2">
                  <input
                    type="password" autoComplete="off" spellCheck={false}
                    value={keys[p.id] || ''} placeholder={conn ? `Saved (${conn.keyHint}) — paste to replace` : `Paste ${p.keyHint} key`}
                    onChange={(e) => setKeys((k) => ({ ...k, [p.id]: e.target.value }))}
                    className={cn(fieldCls, 'flex-1 font-mono text-xs')}
                  />
                  <button type="button" onClick={() => void saveKey(p)} disabled={busy[`save:${p.id}`]} className={btnPrimary}>
                    {busy[`save:${p.id}`] ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <KeyRound className="h-4 w-4" />} Save key
                  </button>
                </div>

                <div className="mt-3 flex flex-wrap gap-2">
                  <button type="button" onClick={() => void testKey(p)} disabled={!conn || busy[`test:${p.id}`]} className={btnGhost}>
                    {busy[`test:${p.id}`] ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <PlugZap className="h-4 w-4" />} Test connection
                  </button>
                  {conn && (
                    <button type="button" onClick={() => void removeKey(p)} disabled={busy[`del:${p.id}`]} className={btnGhost}>
                      <Trash2 className="h-4 w-4 text-red-500" /> Remove key
                    </button>
                  )}
                </div>

                <div className="mt-3 flex gap-2">
                  <input
                    value={prompts[p.id] || ''} placeholder={`Try generation — e.g. "Draft 3 outcomes for a lecture on CPU scheduling"`}
                    onChange={(e) => setPrompts((k) => ({ ...k, [p.id]: e.target.value }))}
                    className={cn(fieldCls, 'flex-1 text-sm')}
                  />
                  <button type="button" onClick={() => void generate(p)} disabled={!conn || busy[`gen:${p.id}`]} className={btnGhost}>
                    {busy[`gen:${p.id}`] ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <WandSparkles className="h-4 w-4 text-amber-600" />} Generate
                  </button>
                </div>
                {outputs[p.id] && (
                  <pre className="mt-3 max-h-56 overflow-auto whitespace-pre-wrap rounded-xl bg-white p-3 text-[13px] leading-relaxed ring-1 ring-stone-900/10 dark:bg-slate-900 dark:ring-slate-700">{outputs[p.id]}</pre>
                )}
                {!conn && <p className="mt-2 flex items-center gap-1.5 text-xs text-slate-600 dark:text-slate-400"><CircleAlert className="h-3.5 w-3.5" /> Save a key first — Test and Generate enable once connected.</p>}
              </div>
            );
          })}
        </div>
        <p className="mt-4 text-xs leading-relaxed text-slate-600 dark:text-slate-400">
          Full course generation (slides, notes, assignments) runs through the Lecture &amp; Video Studio tab with your connected local CLI.
          API-key providers above prove the connection and can draft/sample text right here; routing full jobs via API keys is the next step.
        </p>
      </Card>
    </div>
  );
}
