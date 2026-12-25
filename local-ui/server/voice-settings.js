import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { spawn, spawnSync } from 'node:child_process';
import { HttpError } from './security.js';

/**
 * Voice & video settings for Prompt2Render explainer narration.
 * Stored per-workspace at <workspace>/.studio/voice-settings.json; the
 * Prompt2Render engine reads the matching P2R_* env vars (injected into
 * every runner job by runners/base.js), so the engine's own precedence
 * (CLI flag > script front matter > env) still applies per-video.
 *
 * Backends (engine voice.settings): kokoro (local, offline, recommended),
 * chatterbox (local expressive, heavy), edge (online neural, free),
 * voicestudio (local profile service), gemini (paid API), own (manual
 * recordings — no TTS provisioning needed).
 */

export const VOICE_BACKENDS = ['kokoro', 'chatterbox', 'edge', 'voicestudio', 'gemini', 'own'];
export const KOKORO_VOICES = [
  'af_alloy', 'af_aoede', 'af_bella', 'af_heart', 'af_jessica', 'af_kore', 'af_nicole', 'af_nova',
  'af_river', 'af_sarah', 'af_sky', 'am_adam', 'am_echo', 'am_eric', 'am_fenrir', 'am_liam',
  'am_michael', 'am_onyx', 'am_puck', 'am_santa', 'bf_alice', 'bf_emma', 'bf_isabella', 'bf_lily',
  'bm_daniel', 'bm_fable', 'bm_george', 'bm_lewis',
];
export const EDGE_VOICE_PRESETS = [
  'en-US-ChristopherNeural', 'en-US-GuyNeural', 'en-GB-RyanNeural', 'en-GB-SoniaNeural',
  'en-IN-NeerjaNeural', 'en-IN-PrabhatNeural', 'hi-IN-MadhurNeural', 'hi-IN-SwaraNeural',
];
export const VOICE_LANGS = ['en', 'hi-en', 'hi', 'ur', 'es', 'fr', 'de', 'it', 'pt', 'ja', 'ko', 'zh'];

export const DEFAULT_VOICE_SETTINGS = {
  backend: 'kokoro',
  voice: 'bm_george',
  speed: 1.0,
  lang: 'en',
  weights: 'int8', // kokoro weights: 'int8' (~92MB) | 'full' (~326MB)
  // Video-generation LLM (harness storyboard/critics). 'agent' = the user's
  // subscription runner (Claude Code/Codex/OpenCode) authors scenes itself;
  // no engine LLM key needed. Keys live only in the engine .env, never here.
  llmMode: 'agent', // agent | gemini | claude | deepseek | local
  llmModel: '', // blank = engine/provider default
  llmEndpoint: '', // local provider only (OpenAI-compatible base URL)
  videoSpeed: 'balanced', // fast (480p15, 1 attempt) | balanced (720p30, 2) | quality (1080p30, 3)
};

export const LLM_MODES = ['agent', 'gemini', 'claude', 'deepseek', 'local'];
export const LLM_MODELS_ENV = { gemini: 'P2R_GEMINI_MODELS', claude: 'P2R_CLAUDE_MODELS', deepseek: 'P2R_DEEPSEEK_MODELS' };
export const LLM_KEY_ENV = { gemini: 'GEMINI_API_KEY', claude: 'ANTHROPIC_API_KEY', deepseek: 'DEEPSEEK_API_KEY', local: 'P2R_LOCAL_LLM_KEY' };

const SETTINGS_REL = path.join('.studio', 'voice-settings.json');
const cleanId = (v, max = 80) => String(v ?? '').trim().replace(/[^A-Za-z0-9_.\-]/g, '').slice(0, max);

export function sanitizeVoiceSettings(input = {}, current = DEFAULT_VOICE_SETTINGS) {
  const out = { ...current };
  if (input.backend !== undefined) {
    const b = String(input.backend).trim().toLowerCase();
    if (!VOICE_BACKENDS.includes(b)) throw new HttpError(400, `Unknown voice backend "${input.backend}". Allowed: ${VOICE_BACKENDS.join(', ')}.`);
    out.backend = b;
  }
  if (input.voice !== undefined) out.voice = cleanId(input.voice) || current.voice;
  if (input.speed !== undefined) {
    const s = Number(input.speed);
    out.speed = Number.isFinite(s) ? Math.min(1.6, Math.max(0.7, Math.round(s * 100) / 100)) : current.speed;
  }
  if (input.lang !== undefined) {
    const l = String(input.lang).trim().toLowerCase();
    out.lang = VOICE_LANGS.includes(l) ? l : current.lang;
  }
  if (input.weights !== undefined) out.weights = input.weights === 'full' ? 'full' : 'int8';
  if (input.videoSpeed !== undefined) {
    const v = String(input.videoSpeed).trim().toLowerCase();
    out.videoSpeed = ['fast', 'balanced', 'quality'].includes(v) ? v : current.videoSpeed;
  }
  if (input.llmMode !== undefined) {
    const m = String(input.llmMode).trim().toLowerCase();
    out.llmMode = LLM_MODES.includes(m) ? m : current.llmMode;
  }
  if (input.llmModel !== undefined) out.llmModel = String(input.llmModel ?? '').trim().replace(/[^A-Za-z0-9_.:\-/]/g, '').slice(0, 80);
  if (input.llmEndpoint !== undefined) {
    const raw = String(input.llmEndpoint ?? '').trim();
    if (!raw) out.llmEndpoint = '';
    else {
      try {
        const u = new URL(raw);
        out.llmEndpoint = (u.protocol === 'http:' || u.protocol === 'https:') ? raw.replace(/\/+$/, '') : current.llmEndpoint;
      } catch { out.llmEndpoint = current.llmEndpoint; }
    }
  }
  return out;
}

export function voiceSettingsPath(repoRoot) {
  return path.join(repoRoot, SETTINGS_REL);
}

export function loadVoiceSettings(repoRoot) {
  try {
    const raw = JSON.parse(fs.readFileSync(voiceSettingsPath(repoRoot), 'utf8'));
    return sanitizeVoiceSettings(raw && typeof raw === 'object' ? raw : {}, DEFAULT_VOICE_SETTINGS);
  } catch {
    return { ...DEFAULT_VOICE_SETTINGS };
  }
}

export function saveVoiceSettings(repoRoot, patch = {}) {
  const current = loadVoiceSettings(repoRoot);
  const next = sanitizeVoiceSettings(patch, current);
  const file = voiceSettingsPath(repoRoot);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const tmp = `${file}.tmp`;
  fs.writeFileSync(tmp, `${JSON.stringify(next, null, 2)}\n`, 'utf8');
  fs.renameSync(tmp, file);
  return next;
}

/** Managed toolchain venv (parity with runners/base.js managedVenvDir). */
export function managedVenvDirFor(env = process.env) {
  const dataDir = env.STUDIO_DATA_DIR || env.LOCAL_UI_TOOLS_DIR || path.join(os.homedir(), '.academic-engine');
  return path.join(dataDir, 'toolchain', 'venv');
}

export function venvPythonFor(env = process.env) {
  const bin = process.platform === 'win32' ? path.join(managedVenvDirFor(env), 'Scripts') : path.join(managedVenvDirFor(env), 'bin');
  const exe = process.platform === 'win32' ? 'python.exe' : 'python';
  const file = path.join(bin, exe);
  return fs.existsSync(file) ? file : null;
}

/** Engine home resolution: env (Electron app-data copy) > in-repo copy > ~/Prompt2Render. */
export function resolveEngineHome(repoRoot, env = process.env) {
  const candidates = [
    env.PROMPT2RENDER_CODE_HOME,
    path.join(repoRoot, 'Prompt2Render-code'),
    path.join(os.homedir(), 'Prompt2Render'),
  ].filter(Boolean);
  for (const c of candidates) {
    if (fs.existsSync(path.join(c, 'prompt2render.py'))) return c;
  }
  return '';
}

/** Env injected into runner jobs so the Prompt2Render CLI picks this voice. */
export function voiceEnvFor(repoRoot, env = process.env) {
  const s = loadVoiceSettings(repoRoot);
  const out = {
    P2R_WRITE_CAPTIONS: '1',
    P2R_MUX_CAPTIONS: '1',
    P2R_TTS_BACKEND: s.backend,
    P2R_KOKORO_VOICE: s.voice,
    P2R_EDGE_VOICE: s.voice,
    P2R_KOKORO_SPEED: String(s.speed),
    P2R_TTS_LANG: s.lang,
  };
  if (s.backend === 'kokoro') out.P2R_KOKORO_MODEL = s.weights === 'full' ? 'kokoro-v1.0.onnx' : 'kokoro-v1.0.int8.onnx';
  // Video-generation LLM mode for the harness stages. 'agent' injects only
  // the sentinel: the subscription runner authors scenes (no engine LLM).
  if (s.llmMode === 'agent') {
    out.ACADENG_LLM_MODE = 'agent';
    // Automatic recipe selection calls the engine LLM even on a bare new project.
    out.P2R_RECIPE = 'off';
  } else {
    out.ACADENG_LLM_MODE = 'harness';
    out.P2R_LLM_PROVIDER = s.llmMode;
    if (s.llmModel && LLM_MODELS_ENV[s.llmMode]) out[LLM_MODELS_ENV[s.llmMode]] = s.llmModel;
    if (s.llmMode === 'local') {
      if (s.llmModel) out.P2R_LOCAL_LLM_MODEL = s.llmModel;
      if (s.llmEndpoint) out.P2R_LOCAL_LLM_ENDPOINT = s.llmEndpoint;
    }
  }
  // Render-speed profile: engine defaults to 1080p30 (h) + unlimited scene
  // attempts, which is minutes per section. Balanced 720p30 is the sane
  // default for text/diagram lectures; fast trades resolution + retries.
  out.ACADENG_STRICT_VIDEO = '1';
  out.ACADENG_VIDEO_SPEED = s.videoSpeed;
  if (s.videoSpeed === 'fast') { out.P2R_MANIM_QUALITY = 'l'; out.P2R_MAX_SCENE_ATTEMPTS = '1'; }
  else if (s.videoSpeed === 'quality') { out.P2R_MANIM_QUALITY = 'h'; out.P2R_MAX_SCENE_ATTEMPTS = '3'; }
  else { out.P2R_MANIM_QUALITY = 'm'; out.P2R_MAX_SCENE_ATTEMPTS = '2'; }
  const home = resolveEngineHome(repoRoot, env);
  if (home) out.PROMPT2RENDER_CODE_HOME = home;
  return out;
}

/** Write/replace keys in the engine's .env (e.g. GEMINI_API_KEY). Never returns secrets. */
export function writeEngineEnv(engineHome, entries = {}) {
  if (!engineHome) throw new HttpError(400, 'Prompt2Render engine not found — cannot store the API key.');
  const file = path.join(engineHome, '.env');
  let lines = [];
  try { lines = fs.readFileSync(file, 'utf8').split(/\r?\n/); } catch { lines = []; }
  for (const [k, v] of Object.entries(entries)) {
    const line = `${k}=${v}`;
    const idx = lines.findIndex((l) => l.startsWith(`${k}=`));
    if (idx >= 0) lines[idx] = line; else lines.push(line);
  }
  fs.writeFileSync(file, `${lines.filter((l) => l !== '').join('\n')}\n`, { encoding: 'utf8', mode: 0o600 });
  return true;
}

/** Internal: read one .env value (never exposed over the API). */
export function readEngineEnvValue(engineHome, key) {
  try {
    const line = fs.readFileSync(path.join(engineHome, '.env'), 'utf8').split(/\r?\n/).find((l) => l.startsWith(`${key}=`));
    return line ? line.slice(key.length + 1).trim() : '';
  } catch { return ''; }
}

const LLM_TEST_TARGETS = {
  gemini: { url: 'https://generativelanguage.googleapis.com/v1beta/openai/chat/completions', model: 'gemini-3.6-flash' },
  deepseek: { url: 'https://api.deepseek.com/chat/completions', model: 'deepseek-flash' },
  claude: { url: 'https://api.anthropic.com/v1/messages', model: 'claude-sonnet-5-5' },
};

/**
 * Minimal live check of the configured video-LLM provider (1-token ping).
 * `apiKey` (from the settings form, unsaved) takes precedence over the
 * saved engine .env value. Never returns or logs the key.
 */
export async function testLlmConnection(repoRoot, { apiKey = '' } = {}) {
  const settings = loadVoiceSettings(repoRoot);
  const mode = settings.llmMode;
  if (mode === 'agent') return { ok: true, skipped: 'agent mode — no engine LLM key needed; your subscription runner authors the scenes' };
  const engineHome = resolveEngineHome(repoRoot);
  const keyEnv = LLM_KEY_ENV[mode];
  const key = String(apiKey || '').trim() || (engineHome && keyEnv ? readEngineEnvValue(engineHome, keyEnv) : '');
  const started = Date.now();
  const ping = async (url, headers, body) => {
    const res = await fetch(url, { method: 'POST', headers, body: JSON.stringify(body), signal: AbortSignal.timeout(15000) });
    const text = await res.text().catch(() => '');
    return { status: res.status, ok: res.ok, snippet: text.slice(0, 200) };
  };
  try {
    if (mode === 'local') {
      const endpoint = (settings.llmEndpoint || 'http://127.0.0.1:11434/v1').replace(/\/+$/, '');
      const res = await fetch(`${endpoint}/models`, { headers: { Authorization: `Bearer ${key || 'ollama'}` }, signal: AbortSignal.timeout(8000) });
      return { ok: res.ok, status: res.status, latencyMs: Date.now() - started, error: res.ok ? undefined : `Local endpoint returned ${res.status}` };
    }
    if (!key) return { ok: false, error: `No ${mode} API key saved yet — paste one above and save, or test with the field filled.` };
    const t = LLM_TEST_TARGETS[mode];
    const model = settings.llmModel || t.model;
    if (mode === 'claude') {
      const r = await ping(t.url, { 'Content-Type': 'application/json', 'x-api-key': key, 'anthropic-version': '2023-06-01' },
        { model, max_tokens: 1, messages: [{ role: 'user', content: 'ping' }] });
      return { ok: r.ok, status: r.status, latencyMs: Date.now() - started, model, error: r.ok ? undefined : `Anthropic returned ${r.status}: ${r.snippet}` };
    }
    const r = await ping(t.url, { 'Content-Type': 'application/json', Authorization: `Bearer ${key}` },
      { model, max_tokens: 1, messages: [{ role: 'user', content: 'ping' }] });
    return { ok: r.ok, status: r.status, latencyMs: Date.now() - started, model, error: r.ok ? undefined : `${mode} returned ${r.status}: ${r.snippet}` };
  } catch (e) {
    return { ok: false, latencyMs: Date.now() - started, error: `${mode} unreachable: ${String(e?.message || e).slice(0, 160)}` };
  }
}

export function engineEnvHas(engineHome, key) {
  try {
    return fs.readFileSync(path.join(engineHome, '.env'), 'utf8').split(/\r?\n/).some((l) => l.startsWith(`${key}=`) && l.slice(key.length + 1).trim().length > 0);
  } catch { return false; }
}

function probePythonDeps(python) {
  if (!python) return null;
  try {
    const r = spawnSync(python, ['-c', 'import importlib.util,sys,json; print(json.dumps({"v":sys.version_info[:2],"kokoro_onnx":bool(importlib.util.find_spec("kokoro_onnx")),"manim":bool(importlib.util.find_spec("manim")),"edge_tts":bool(importlib.util.find_spec("edge_tts")),"chatterbox":bool(importlib.util.find_spec("chatterbox"))}))'], { encoding: 'utf8', timeout: 8000, windowsHide: true });
    if (r.status === 0) return JSON.parse(String(r.stdout).trim().split(/\r?\n/).pop());
  } catch { /* probe is best-effort */ }
  return null;
}

export function voiceStatus(repoRoot) {
  const settings = loadVoiceSettings(repoRoot);
  const engineHome = resolveEngineHome(repoRoot);
  const python = venvPythonFor();
  const probe = probePythonDeps(python);
  const kdir = engineHome ? path.join(engineHome, 'tools', 'kokoro') : '';
  const size = (p) => { try { return fs.statSync(p).size; } catch { return 0; } };
  const ffmpeg = (() => {
    const r = spawnSync(process.platform === 'win32' ? 'where' : 'which', ['ffmpeg'], { encoding: 'utf8', timeout: 4000, windowsHide: true });
    return r.status === 0 && String(r.stdout).trim().length > 0;
  })();
  return {
    settings,
    engineHome,
    llm: {
      mode: settings.llmMode,
      model: settings.llmModel,
      keys: engineHome ? {
        gemini: engineEnvHas(engineHome, 'GEMINI_API_KEY'),
        claude: engineEnvHas(engineHome, 'ANTHROPIC_API_KEY'),
        deepseek: engineEnvHas(engineHome, 'DEEPSEEK_API_KEY'),
      } : { gemini: false, claude: false, deepseek: false },
    },
    checks: {
      engine: Boolean(engineHome),
      python: Boolean(python),
      pythonVersion: probe ? probe.v.join('.') : null,
      deps: probe ? { kokoroOnnx: probe.kokoro_onnx, manim: probe.manim, edgeTts: probe.edge_tts, chatterbox: probe.chatterbox } : null,
      kokoroInt8: engineHome ? size(path.join(kdir, 'kokoro-v1.0.int8.onnx')) : 0,
      kokoroFull: engineHome ? size(path.join(kdir, 'kokoro-v1.0.onnx')) : 0,
      kokoroVoices: engineHome ? size(path.join(kdir, 'voices-v1.0.bin')) : 0,
      asrBase: engineHome ? size(path.join(engineHome, 'models', 'whisper', 'ggml-base.en.bin')) : 0,
      ffmpeg,
      geminiKeySet: engineHome ? engineEnvHas(engineHome, 'GEMINI_API_KEY') : false,
    },
  };
}

export function provisionLogPath(repoRoot) {
  return path.join(repoRoot, '.studio', 'voice-provision.log');
}

export function provisionPidPath(repoRoot) {
  return path.join(repoRoot, '.studio', 'voice-provision.pid');
}

export function provisionRunning(repoRoot) {
  try {
    const pid = Number(String(fs.readFileSync(provisionPidPath(repoRoot), 'utf8')).trim());
    if (!pid) return false;
    process.kill(pid, 0);
    return true;
  } catch { return false; }
}

/** Start the detached provisioning child (voice-provision.mjs). */
export function startProvision(repoRoot) {
  if (provisionRunning(repoRoot)) return false;
  const script = path.join(path.dirname(new URL(import.meta.url).pathname), 'voice-provision.mjs');
  const child = spawn(process.execPath, [script, repoRoot], { detached: true, stdio: 'ignore', windowsHide: true, cwd: repoRoot });
  child.unref();
  return true;
}

const PREVIEW_SCRIPT = `
import os, wave
import numpy as np
from kokoro_onnx import Kokoro
k = Kokoro(os.environ['KOKORO_MODEL_PATH'], os.environ['KOKORO_VOICES_PATH'])
samples, sr = k.create(os.environ.get('PREVIEW_TEXT', 'AcadEng voice preview.'), voice=os.environ['PREVIEW_VOICE'], speed=float(os.environ.get('PREVIEW_SPEED', '1')), lang=os.environ.get('PREVIEW_LANG', 'en-us'))
pcm = (np.clip(samples, -1, 1) * 32767).astype('<i2')
w = wave.open(os.environ['PREVIEW_OUT'], 'wb')
w.setnchannels(1); w.setsampwidth(2); w.setframerate(int(sr)); w.writeframes(pcm.tobytes()); w.close()
print('wav-ok')
`;

/** Synthesise a short Kokoro preview WAV (Buffer) or throw HttpError. */
export function synthPreview(repoRoot, text) {
  const settings = loadVoiceSettings(repoRoot);
  if (settings.backend !== 'kokoro') throw new HttpError(400, 'Voice preview currently works for the Kokoro backend — switch backend to Kokoro first.');
  const engineHome = resolveEngineHome(repoRoot);
  const python = venvPythonFor();
  if (!engineHome || !python) throw new HttpError(409, 'Voice engine not provisioned yet — run Provision first.');
  const kdir = path.join(engineHome, 'tools', 'kokoro');
  const modelName = settings.weights === 'full' ? 'kokoro-v1.0.onnx' : 'kokoro-v1.0.int8.onnx';
  const modelPath = path.join(kdir, modelName);
  const voicesPath = path.join(kdir, 'voices-v1.0.bin');
  if (!fs.existsSync(modelPath) || !fs.existsSync(voicesPath)) throw new HttpError(409, 'Kokoro weights not downloaded yet — run Provision first.');
  const out = path.join(os.tmpdir(), `acadeng-voice-preview-${process.pid}.wav`);
  const sentence = String(text || '').trim().slice(0, 180) || 'AcadEng turns your syllabus into a complete, quality-gated course.';
  const r = spawnSync(python, ['-c', PREVIEW_SCRIPT], {
    encoding: 'utf8', timeout: 120000, windowsHide: true,
    env: {
      ...process.env,
      KOKORO_MODEL_PATH: modelPath, KOKORO_VOICES_PATH: voicesPath,
      PREVIEW_VOICE: settings.voice, PREVIEW_SPEED: String(settings.speed),
      PREVIEW_LANG: settings.voice.startsWith('b') ? 'en-gb' : 'en-us',
      PREVIEW_TEXT: sentence, PREVIEW_OUT: out,
    },
  });
  if (r.error || r.status !== 0 || !fs.existsSync(out)) {
    throw new HttpError(500, `Preview synthesis failed: ${String(r.stderr || r.error?.message || 'unknown error').slice(0, 300)}`);
  }
  const buf = fs.readFileSync(out);
  try { fs.unlinkSync(out); } catch { /* ignore */ }
  return buf;
}

export function provisionLogTail(repoRoot, maxLines = 60) {
  try {
    const lines = fs.readFileSync(provisionLogPath(repoRoot), 'utf8').split(/\r?\n/);
    return lines.slice(-maxLines).join('\n');
  } catch { return ''; }
}
