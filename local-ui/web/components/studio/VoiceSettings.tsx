'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { AudioLines, Check, CircleAlert, Download, KeyRound, LoaderCircle, Play, RefreshCw } from 'lucide-react';
import { api, fmtBytes } from '@/lib/api';
import { Card, btnGhost, btnPrimary, cn, fieldCls } from '../ui';

type VoiceSettingsData = { backend: string; voice: string; speed: number; lang: string; weights: string; llmMode?: string; llmModel?: string; llmEndpoint?: string; videoSpeed?: string };
type VoiceStatus = {
  settings: VoiceSettingsData;
  engineHome: string;
  checks: {
    engine: boolean; python: boolean; pythonVersion: string | null;
    deps: { kokoroOnnx: boolean; manim: boolean; edgeTts: boolean; chatterbox: boolean } | null;
    kokoroInt8: number; kokoroFull: number; kokoroVoices: number; asrBase: number;
    ffmpeg: boolean; ffprobe: boolean; geminiKeySet: boolean;
  };
  provisioning?: boolean;
  logTail?: string;
  llm?: { mode: string; model: string; keys: { gemini: boolean; claude: boolean; deepseek: boolean } };
};

const LLM_MODES: { id: string; label: string; badge: string; desc: string }[] = [
  { id: 'agent', label: 'Subscription agent', badge: 'No API key', desc: 'Your connected Claude Code / Codex / OpenCode runner authors the script and scenes itself (via its subscription). The engine only renders. Best if you already pay for a runner.' },
  { id: 'gemini', label: 'Gemini API', badge: 'Paid', desc: 'Google Gemini does storyboard + critics for unattended builds. Uses the same key as Gemini TTS above.' },
  { id: 'claude', label: 'Anthropic Claude API', badge: 'Paid', desc: 'Claude models for storyboard/critics via the official API.' },
  { id: 'deepseek', label: 'DeepSeek API', badge: 'Paid · cheap', desc: 'DeepSeek Flash — low cost per render, multimodal critics included.' },
  { id: 'local', label: 'Local LLM (Ollama etc.)', badge: 'Free · offline', desc: 'Any OpenAI-compatible local server. Quality depends on the model — a small model may fail scene critics; agent mode is usually better.' },
];

const BACKENDS: { id: string; label: string; badge: string; desc: string }[] = [
  { id: 'kokoro', label: 'Kokoro', badge: 'Recommended · local', desc: 'Offline, free, CPU-fast. Natural English voices (American + British), deterministic — the same narration every render.' },
  { id: 'chatterbox', label: 'Chatterbox', badge: 'Local · expressive', desc: 'Most expressive open voices with emotion control and voice cloning. Heavy first download (PyTorch, ~1–2 GB).' },
  { id: 'edge', label: 'Edge Neural', badge: 'Online · free', desc: 'Microsoft neural voices — best Hindi/Hinglish coverage. Free and keyless, but needs internet at render time.' },
  { id: 'voicestudio', label: 'VoiceStudio profile', badge: 'Local service', desc: 'Your cloned profile (e.g. ProfLone) from the local VoiceStudio service. Profile name is configured in that service.' },
  { id: 'gemini', label: 'Gemini TTS', badge: 'Paid API', desc: 'Google Gemini voices via API key, billed per character. Save a Gemini API key here — it is written only to the video engine’s .env, never synced anywhere else.' },
  { id: 'own', label: 'My recordings', badge: 'No synthesis', desc: 'Skip TTS entirely: record each section yourself into the project audio folder and the engine times the animation to your voice.' },
];

const KOKORO_VOICES = [
  'af_alloy', 'af_aoede', 'af_bella', 'af_heart', 'af_jessica', 'af_kore', 'af_nicole', 'af_nova',
  'af_river', 'af_sarah', 'af_sky', 'am_adam', 'am_echo', 'am_eric', 'am_fenrir', 'am_liam',
  'am_michael', 'am_onyx', 'am_puck', 'am_santa', 'bf_alice', 'bf_emma', 'bf_isabella', 'bf_lily',
  'bm_daniel', 'bm_fable', 'bm_george', 'bm_lewis',
];
const EDGE_VOICES = [
  'en-US-ChristopherNeural', 'en-US-GuyNeural', 'en-GB-RyanNeural', 'en-GB-SoniaNeural',
  'en-IN-NeerjaNeural', 'en-IN-PrabhatNeural', 'hi-IN-MadhurNeural', 'hi-IN-SwaraNeural',
];
const LANGS = ['en', 'hi-en', 'hi', 'ur'];
const PREVIEW_TEXT = 'AcadEng turns your syllabus into a complete, quality-gated course. Slides, notes, assignments, labs and exam practice — built locally, under your own name.';

function StatusRow({ ok, label, detail }: { ok: boolean; label: string; detail?: string }) {
  return (
    <div className="flex items-center gap-2 text-[12.5px]">
      {ok
        ? <Check className="h-3.5 w-3.5 shrink-0 text-emerald-600 dark:text-emerald-400" />
        : <CircleAlert className="h-3.5 w-3.5 shrink-0 text-amber-600 dark:text-amber-400" />}
      <span className="font-medium text-slate-700 dark:text-slate-200">{label}</span>
      {detail && <span title={detail} className="min-w-0 break-all text-slate-600 dark:text-slate-300">{detail}</span>}
    </div>
  );
}

export default function VoiceSettings({ onToast }: { onToast: (msg: string, err?: boolean) => void }) {
  const [settings, setSettings] = useState<VoiceSettingsData>({ backend: 'kokoro', voice: 'bm_george', speed: 1, lang: 'en', weights: 'int8' });
  const [status, setStatus] = useState<VoiceStatus | null>(null);
  const [logTail, setLogTail] = useState('');
  const [provisioning, setProvisioning] = useState(false);
  const [savedAt, setSavedAt] = useState('');
  const [geminiKey, setGeminiKey] = useState('');
  const [llmKey, setLlmKey] = useState('');
  const [llmTestBusy, setLlmTestBusy] = useState(false);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [previewBusy, setPreviewBusy] = useState(false);
  const pollRef = useRef<number | null>(null);

  const load = useCallback(async () => {
    try {
      const st = await api<VoiceStatus>('/api/voice/status');
      setSettings(st.settings);
      setStatus(st);
      setProvisioning(Boolean(st.provisioning));
      setLogTail(st.logTail || '');
    } catch (e) {
      onToast(`Could not load voice settings: ${e instanceof Error ? e.message : e}`, true);
    }
  }, [onToast]);

  useEffect(() => { void load(); }, [load]);

  useEffect(() => {
    if (!provisioning) return;
    pollRef.current = window.setInterval(async () => {
      try {
        const st = await api<VoiceStatus>('/api/voice/status');
        setStatus(st);
        setLogTail(st.logTail || '');
        if (!st.provisioning) {
          setProvisioning(false);
          if (pollRef.current) window.clearInterval(pollRef.current);
          onToast('Voice provisioning finished — check the status list below.');
        }
      } catch { /* keep polling quietly */ }
    }, 2500);
    return () => { if (pollRef.current) window.clearInterval(pollRef.current); };
  }, [provisioning, onToast]);

  async function save(patch: Partial<VoiceSettingsData>) {
    setSettings((prev) => ({ ...prev, ...patch }));
    try {
      const r = await api<{ settings: VoiceSettingsData }>('/api/voice-settings', { method: 'PUT', body: JSON.stringify(patch) });
      setSettings(r.settings);
      setSavedAt(new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }));
    } catch (e) {
      onToast(`Could not save voice settings: ${e instanceof Error ? e.message : e}`, true);
    }
  }

  async function provision() {
    try {
      await api('/api/voice/provision', { method: 'POST', body: '{}' });
      setProvisioning(true);
      setLogTail('');
      onToast('Provisioning started — Python environment, voice models and ASR download once (~5–10 min), online voices and connected AI services still need internet access.');
    } catch (e) {
      onToast(e instanceof Error ? e.message : 'Could not start provisioning', true);
    }
  }

  async function preview() {
    setPreviewBusy(true);
    try {
      const res = await fetch('/api/voice/preview', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text: PREVIEW_TEXT }) });
      if (!res.ok) {
        const data = (await res.json().catch(() => ({}))) as { error?: string };
        throw new Error(data.error || `Preview failed (${res.status})`);
      }
      const blob = await res.blob();
      if (previewUrl) URL.revokeObjectURL(previewUrl);
      setPreviewUrl(URL.createObjectURL(blob));
    } catch (e) {
      onToast(e instanceof Error ? e.message : 'Preview failed', true);
    } finally {
      setPreviewBusy(false);
    }
  }

  async function saveGeminiKey() {
    if (!geminiKey.trim()) return;
    try {
      await api('/api/voice-settings', { method: 'PUT', body: JSON.stringify({ geminiApiKey: geminiKey.trim() }) });
      setGeminiKey('');
      onToast('Gemini API key saved to the video engine (.env) for provider requests.');
      void load();
    } catch (e) {
      onToast(`Could not save the key: ${e instanceof Error ? e.message : e}`, true);
    }
  }

  async function saveLlmKey() {
    if (!llmKey.trim()) return;
    try {
      await api('/api/voice-settings', { method: 'PUT', body: JSON.stringify({ llmApiKey: llmKey.trim() }) });
      setLlmKey('');
      onToast('API key saved to the video engine (.env) for provider requests.');
      void load();
    } catch (e) {
      onToast(`Could not save the key: ${e instanceof Error ? e.message : e}`, true);
    }
  }

  async function testLlm() {
    setLlmTestBusy(true);
    try {
      const r = await api<{ ok: boolean; status?: number; latencyMs?: number; error?: string; skipped?: string }>('/api/voice/llm-test', { method: 'POST', body: JSON.stringify({ apiKey: llmKey.trim() }) });
      if (r.ok) onToast(`LLM connection OK${r.latencyMs ? ` (${r.latencyMs} ms)` : ''}${r.skipped ? ` — ${r.skipped}` : ''}`);
      else onToast(`LLM test failed: ${r.error || `HTTP ${r.status}`}`, true);
    } catch (e) {
      onToast(`LLM test failed: ${e instanceof Error ? e.message : e}`, true);
    } finally {
      setLlmTestBusy(false);
    }
  }

  const checks = status?.checks;
  const llmMode = settings.llmMode || 'agent';
  const llmKeySaved = llmMode === 'gemini' ? status?.llm?.keys?.gemini : llmMode === 'claude' ? status?.llm?.keys?.claude : llmMode === 'deepseek' ? status?.llm?.keys?.deepseek : false;
  const weights = settings.weights === 'full' ? checks?.kokoroFull : checks?.kokoroInt8;
  const kokoroReady = Boolean(checks?.deps?.kokoroOnnx && weights && checks.kokoroVoices);
  const missing = checks ? [
    !checks.engine && 'video engine', !checks.python && 'Python', !checks.deps?.manim && 'Manim',
    !checks.ffmpeg && 'FFmpeg', !checks.ffprobe && 'FFprobe',
    settings.backend === 'kokoro' && !kokoroReady && 'Kokoro voice files',
    settings.backend === 'edge' && !checks.deps?.edgeTts && 'Edge speech library',
    settings.backend === 'gemini' && !checks.geminiKeySet && 'Gemini voice key',
    ['claude','gemini','deepseek'].includes(llmMode) && !llmKeySaved && 'AI provider key',
  ].filter(Boolean) : [];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-teal-50 p-4 text-sm text-teal-950 dark:bg-teal-950 dark:text-teal-50">
        <div role="status" className="min-w-0 flex-1">
          <strong>{provisioning ? 'Setting up your renderer…' : !checks ? 'Checking video setup…' : missing.length ? 'Video setup needs attention' : 'Core rendering tools detected'}</strong>
          <p className="mt-1">{missing.length ? 'Missing ' + missing.join(', ') + '.' : 'Choose a voice and review the engine checks before building your first video.'}</p>
        </div>
        <button className={btnGhost} onClick={() => document.getElementById('engine-checks')?.scrollIntoView({block:'start'})}>Review setup</button>
      </div>
      <Card className="p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h3 className="flex items-center gap-2 text-[15px] font-bold text-slate-900 dark:text-white"><AudioLines className="h-4.5 w-4.5 text-teal-700 dark:text-teal-300" /> Explainer voice</h3>
            <p className="mt-1 max-w-2xl text-[12.5px] leading-relaxed text-slate-600 dark:text-slate-300">
              The voice that narrates lecture explainer videos (Materials → Video). Kokoro runs fully offline after a one-time download;
              switching backend applies on the next render. Per-video, the engine still honours script front matter over these defaults.
            </p>
          </div>
          {savedAt && <span className="text-[11px] text-slate-400">Saved {savedAt}</span>}
        </div>

        <div className="mt-4 grid gap-2 sm:grid-cols-2" role="radiogroup" aria-label="Voice backend">
          {BACKENDS.map((b) => (
            <button key={b.id} type="button" role="radio" aria-checked={settings.backend === b.id} onClick={() => void save({ backend: b.id })}
              className={cn('rounded-2xl p-3.5 text-left ring-1 ring-inset transition-all duration-200',
                settings.backend === b.id
                  ? 'bg-gradient-to-b from-amber-50 to-white ring-amber-500/50 shadow-[0_12px_28px_-20px_rgba(217,119,6,0.55)] dark:from-amber-500/[0.1] dark:to-transparent dark:ring-amber-400/30'
                  : 'bg-white/70 ring-stone-900/[0.075] hover:bg-white dark:bg-white/[0.03] dark:ring-white/10 dark:hover:bg-white/[0.05]')}>
              <span className="flex items-center justify-between gap-2">
                <span className={cn('text-[13px] font-bold', settings.backend === b.id ? 'text-amber-900 dark:text-amber-100' : 'text-slate-800 dark:text-slate-100')}>{b.label}</span>
                <span className="rounded-full bg-stone-900/[0.06] px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide text-slate-500 dark:bg-white/10 dark:text-slate-300">{b.badge}</span>
              </span>
              <span className="mt-1 block text-[12px] leading-relaxed text-slate-500 dark:text-slate-400">{b.desc}</span>
            </button>
          ))}
        </div>

        <div className="mt-4 grid gap-3 sm:grid-cols-3">
          <label className="block">
            <span className="mb-1 block text-[11px] font-bold uppercase tracking-wide text-slate-500 dark:text-slate-400">Voice</span>
            {settings.backend === 'kokoro' ? (
              <select aria-label="Kokoro voice" className={fieldCls} value={settings.voice} onChange={(e) => void save({ voice: e.target.value })}>
                <optgroup label="American English">
                  {KOKORO_VOICES.filter((v) => v.startsWith('a')).map((v) => <option key={v} value={v}>{v}</option>)}
                </optgroup>
                <optgroup label="British English">
                  {KOKORO_VOICES.filter((v) => v.startsWith('b')).map((v) => <option key={v} value={v}>{v}</option>)}
                </optgroup>
              </select>
            ) : settings.backend === 'edge' ? (
              <select aria-label="Edge voice" className={fieldCls} value={settings.voice} onChange={(e) => void save({ voice: e.target.value })}>
                {EDGE_VOICES.map((v) => <option key={v} value={v}>{v}</option>)}
                {!EDGE_VOICES.includes(settings.voice) && settings.voice && <option value={settings.voice}>{settings.voice}</option>}
              </select>
            ) : (
              <input aria-label="Voice name" className={fieldCls} value={settings.voice} onChange={(e) => setSettings((p) => ({ ...p, voice: e.target.value }))} onBlur={(e) => void save({ voice: e.target.value })}
                placeholder={settings.backend === 'voicestudio' ? 'Profile name (e.g. ProfLone)' : settings.backend === 'gemini' ? 'Gemini voice name' : 'Voice name'} />
            )}
          </label>
          <label className="block">
            <span className="mb-1 block text-[11px] font-bold uppercase tracking-wide text-slate-500 dark:text-slate-400">Narration language</span>
            <select aria-label="Narration language" className={fieldCls} value={settings.lang} onChange={(e) => void save({ lang: e.target.value })}>
              {!LANGS.includes(settings.lang) && <option disabled value={settings.lang}>Unsupported language · choose another</option>}
              {LANGS.map((l) => <option key={l} value={l}>{l === 'hi-en' ? 'Hindi + English' : new Intl.DisplayNames(['en'], {type:'language'}).of(l)}</option>)}
            </select>
          </label>
          <label className="block">
            <span className="mb-1 block text-[11px] font-bold uppercase tracking-wide text-slate-500 dark:text-slate-400">Speed · {settings.speed.toFixed(2)}×</span>
            <input aria-label="Narration speed" type="range" min={0.8} max={1.5} step={0.05} value={settings.speed}
              onChange={(e) => setSettings((p) => ({ ...p, speed: Number(e.target.value) }))}
              onPointerUp={(e) => void save({ speed: Number(e.currentTarget.value) })}
              onKeyUp={(e) => { if (/^(Arrow|Page|Home|End)/.test(e.key)) void save({ speed: Number(e.currentTarget.value) }); }}
              className="mt-2.5 w-full accent-teal-700 dark:accent-teal-400" />
          </label>
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-3">
          <span className="text-[11px] font-bold uppercase tracking-wide text-slate-500 dark:text-slate-400">Render speed</span>
          {([['fast', 'Fast draft · 480p'], ['balanced', 'Balanced · 720p'], ['quality', 'Full quality · 1080p']] as const).map(([id, label]) => (
            <button key={id} type="button" role="radio" aria-checked={(settings.videoSpeed || 'balanced') === id} onClick={() => void save({ videoSpeed: id })}
              className={cn('rounded-full px-3 py-1.5 text-[12px] font-semibold ring-1 ring-inset transition',
                (settings.videoSpeed || 'balanced') === id
                  ? 'bg-gradient-to-b from-[#125362] to-[#0b3441] text-[#fdfbf6] ring-transparent dark:bg-none dark:bg-slate-100 dark:text-slate-900'
                  : 'bg-white/70 text-slate-600 ring-stone-900/[0.08] hover:bg-white dark:bg-white/[0.04] dark:text-slate-300 dark:ring-white/10')}>
              {label}
            </button>
          ))}
          <span className="text-[12px] text-slate-400 dark:text-slate-500">
            {(settings.videoSpeed || 'balanced') === 'fast' ? 'Fastest renders; one scene attempt, no repair loops.' : (settings.videoSpeed || 'balanced') === 'quality' ? '1080p30 final renders; slowest (2–3× balanced).' : '720p30 — crisp for text/diagrams, ~3× faster than 1080p.'}
          </span>
        </div>

        {settings.backend === 'kokoro' && (
          <div className="mt-4 flex flex-wrap items-center gap-3">
            <span className="text-[11px] font-bold uppercase tracking-wide text-slate-500 dark:text-slate-400">Kokoro weights</span>
            <label className="flex items-center gap-1.5 text-[13px] text-slate-700 dark:text-slate-200">
              <input type="radio" name="kokoro-weights" checked={settings.weights === 'int8'} onChange={() => void save({ weights: 'int8' })} className="accent-teal-700 dark:accent-teal-400" />
              int8 · ~92 MB, slightly lower quality (recommended)
            </label>
            <label className="flex items-center gap-1.5 text-[13px] text-slate-700 dark:text-slate-200">
              <input type="radio" name="kokoro-weights" checked={settings.weights === 'full'} onChange={() => void save({ weights: 'full' })} className="accent-teal-700 dark:accent-teal-400" />
              full · ~326 MB, best quality
            </label>
            <button type="button" onClick={() => void preview()} disabled={previewBusy || !kokoroReady} className={cn(btnGhost, 'ml-auto')} title={kokoroReady ? 'Synthesise a short sample in the selected voice' : 'Provision Kokoro first (button below)'}>
              {previewBusy ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />} Preview voice
            </button>
          </div>
        )}
        {previewUrl && (
          <div className="mt-3">
            <audio controls autoPlay src={previewUrl} className="w-full max-w-md" aria-label="Voice preview audio" />
          </div>
        )}

        {settings.backend === 'gemini' && (
          <div className="mt-4 flex flex-wrap items-end gap-2">
            <label className="block min-w-[260px] flex-1">
              <span className="mb-1 block text-[11px] font-bold uppercase tracking-wide text-slate-500 dark:text-slate-400">Gemini API key {checks?.geminiKeySet ? '· saved ✓' : ''}</span>
              <input type="password" autoComplete="off" className={fieldCls} value={geminiKey} onChange={(e) => setGeminiKey(e.target.value)} placeholder="AIza…" />
            </label>
            <button type="button" onClick={() => void saveGeminiKey()} disabled={!geminiKey.trim()} className={btnGhost}><KeyRound className="h-4 w-4" /> Save key to engine</button>
          </div>
        )}
      </Card>

      <Card className="p-5">
        <div>
          <h3 className="flex items-center gap-2 text-[15px] font-bold text-slate-900 dark:text-white"><KeyRound className="h-4.5 w-4.5 text-teal-700 dark:text-teal-300" /> Video generation brain (LLM)</h3>
          <p className="mt-1 max-w-2xl text-[12.5px] leading-relaxed text-slate-600 dark:text-slate-300">
            Who writes the scenes and critiques them? With a subscription agent, your Claude Code / Codex / OpenCode runner authors everything —
            no separate API key. With an API provider, the Prompt2Render harness generates storyboard and scenes unattended (your key is stored
            only in the engine’s local <code className="font-mono text-[11px]">.env</code>, never synced or logged).
          </p>
        </div>
        <div className="mt-4 grid gap-2 sm:grid-cols-2" role="radiogroup" aria-label="Video LLM provider">
          {LLM_MODES.map((m) => (
            <button key={m.id} type="button" role="radio" aria-checked={llmMode === m.id} onClick={() => void save({ llmMode: m.id })}
              className={cn('rounded-2xl p-3.5 text-left ring-1 ring-inset transition-all duration-200',
                llmMode === m.id
                  ? 'bg-gradient-to-b from-amber-50 to-white ring-amber-500/50 shadow-[0_12px_28px_-20px_rgba(217,119,6,0.55)] dark:from-amber-500/[0.1] dark:to-transparent dark:ring-amber-400/30'
                  : 'bg-white/70 ring-stone-900/[0.075] hover:bg-white dark:bg-white/[0.03] dark:ring-white/10 dark:hover:bg-white/[0.05]')}>
              <span className="flex items-center justify-between gap-2">
                <span className={cn('text-[13px] font-bold', llmMode === m.id ? 'text-amber-900 dark:text-amber-100' : 'text-slate-800 dark:text-slate-100')}>{m.label}</span>
                <span className="rounded-full bg-stone-900/[0.06] px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide text-slate-500 dark:bg-white/10 dark:text-slate-300">{m.badge}</span>
              </span>
              <span className="mt-1 block text-[12px] leading-relaxed text-slate-500 dark:text-slate-400">{m.desc}</span>
            </button>
          ))}
        </div>
        {llmMode === 'agent' ? (
          <p className="mt-4 rounded-2xl bg-teal-50 px-3.5 py-2.5 text-[12.5px] leading-relaxed text-teal-900 ring-1 ring-inset ring-teal-600/15 dark:bg-teal-500/[0.08] dark:text-teal-100 dark:ring-teal-400/20">
            Agent mode is active: explainer jobs run through your connected runner, which writes the narration script and Manim scenes itself
            (engine renders + voices them). Nothing to configure — just build a Video pack in Materials.
          </p>
        ) : (
          <>
            <div className="mt-4 grid gap-3 sm:grid-cols-2">
              <label className="block">
                <span className="mb-1 block text-[11px] font-bold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                  {llmMode === 'local' ? 'Local server API key (optional)' : 'API key'} {llmKeySaved ? '· saved ✓' : ''}
                </span>
                <input type="password" autoComplete="off" className={fieldCls} value={llmKey} onChange={(e) => setLlmKey(e.target.value)} placeholder={llmKeySaved ? '•••••••• (saved — paste to replace)' : 'Paste key'} />
              </label>
              <label className="block">
                <span className="mb-1 block text-[11px] font-bold uppercase tracking-wide text-slate-500 dark:text-slate-400">Model {llmMode === 'local' ? '' : '(blank = provider default)'}</span>
                <input className={fieldCls} value={settings.llmModel || ''} onChange={(e) => setSettings((p) => ({ ...p, llmModel: e.target.value }))} onBlur={(e) => void save({ llmModel: e.target.value })}
                  placeholder={llmMode === 'gemini' ? 'gemini-3.6-flash' : llmMode === 'claude' ? 'claude-sonnet-5-5' : llmMode === 'deepseek' ? 'deepseek-flash' : 'qwen3:8b'} />
              </label>
            </div>
            {llmMode === 'local' && (
              <label className="mt-3 block max-w-md">
                <span className="mb-1 block text-[11px] font-bold uppercase tracking-wide text-slate-500 dark:text-slate-400">Local endpoint (OpenAI-compatible)</span>
                <input className={fieldCls} value={settings.llmEndpoint || ''} onChange={(e) => setSettings((p) => ({ ...p, llmEndpoint: e.target.value }))} onBlur={(e) => void save({ llmEndpoint: e.target.value })} placeholder="http://127.0.0.1:11434/v1" />
              </label>
            )}
            <div className="mt-3 flex flex-wrap gap-2">
              <button type="button" onClick={() => void saveLlmKey()} disabled={!llmKey.trim()} className={btnGhost}><KeyRound className="h-4 w-4" /> Save key to engine</button>
              <button type="button" onClick={() => void testLlm()} disabled={llmTestBusy} className={btnPrimary}>
                {llmTestBusy ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />} Test connection
              </button>
            </div>
          </>
        )}
      </Card>

      <Card className="p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h3 id="engine-checks" className="scroll-mt-24 text-[15px] font-bold text-slate-900 dark:text-white">Engine &amp; models</h3>
            <p className="mt-1 max-w-2xl text-[12.5px] leading-relaxed text-slate-600 dark:text-slate-300">
              One-time provisioning: Python environment with the Prompt2Render engine, Kokoro weights and the caption-alignment ASR model.
              Kokoro narration runs locally. Online voices and hosted AI services require internet access.
            </p>
          </div>
          <div className="flex gap-2">
            <button type="button" onClick={() => void load()} className={btnGhost}><RefreshCw className="h-4 w-4" /> Refresh</button>
            <button type="button" onClick={() => void provision()} disabled={provisioning} className={btnPrimary}>
              {provisioning ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Download className="h-4 w-4" />}
              {provisioning ? 'Provisioning…' : 'Provision voice engine'}
            </button>
          </div>
        </div>
        <div className="mt-4 grid gap-1.5 sm:grid-cols-2">
          <StatusRow ok={Boolean(checks?.engine)} label="Prompt2Render engine" detail={status?.engineHome || 'not found'} />
          <StatusRow ok={Boolean(checks?.python)} label="Python environment" detail={checks?.pythonVersion ? `Python ${checks.pythonVersion}` : 'run Provision'} />
          <StatusRow ok={Boolean(checks?.deps?.kokoroOnnx)} label="Kokoro voice library" detail={checks?.deps && !checks.deps.kokoroOnnx ? 'not installed' : undefined} />
          <StatusRow ok={Boolean(checks?.deps?.manim)} label="Manim renderer" detail={checks?.deps && !checks.deps.manim ? 'not installed' : undefined} />
          <StatusRow ok={kokoroReady} label="Kokoro weights" detail={checks ? `${fmtBytes(weights || 0)} model · ${fmtBytes(checks.kokoroVoices)} voices` : undefined} />
          <StatusRow ok={Boolean(checks && checks.asrBase > 0)} label="Caption ASR (base.en)" detail={checks ? fmtBytes(checks.asrBase) : undefined} />
          <StatusRow ok={Boolean(checks?.ffmpeg)} label="FFmpeg" detail={checks && !checks.ffmpeg ? 'install FFmpeg and restart AcadEng' : undefined} />
          <StatusRow ok={Boolean(checks?.ffprobe)} label="FFprobe" detail={checks && !checks.ffprobe ? 'required to verify the finished MP4' : undefined} />
          <StatusRow ok={settings.backend !== 'gemini' || Boolean(checks?.geminiKeySet)} label="Gemini API key" detail={settings.backend === 'gemini' ? (checks?.geminiKeySet ? 'saved in engine .env' : 'add above') : 'n/a'} />
        </div>
        {(provisioning || logTail) && (
          <pre aria-live="polite" className="mt-4 max-h-56 overflow-auto rounded-2xl bg-stone-950 p-3.5 font-mono text-[11px] leading-relaxed text-stone-200 dark:bg-black/60">
            {logTail || 'Starting provisioning…'}
          </pre>
        )}
      </Card>
    </div>
  );
}
