import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createUsageAccumulator } from '../usage.js';
import { voiceEnvFor } from '../voice-settings.js';

/**
 * PATH augmented with the usual CLI install locations, so a daemon launched
 * with a minimal PATH (GUI/service) still finds Homebrew / user-local CLIs
 * such as /opt/homebrew/bin/opencode. Existing PATH entries keep priority.
 */
export function managedToolBinDir(extraEnv = process.env) {
  const dataDir = extraEnv.STUDIO_DATA_DIR || process.env.STUDIO_DATA_DIR
    || process.env.LOCAL_UI_TOOLS_DIR || path.join(os.homedir(), '.academic-engine');
  return path.join(dataDir, 'toolchain', 'bin');
}

/** App-managed Python venv (Doctor installs pip dependencies here, never --user/system). */
export function managedVenvDir(extraEnv = process.env) {
  const dataDir = extraEnv.STUDIO_DATA_DIR || process.env.STUDIO_DATA_DIR
    || process.env.LOCAL_UI_TOOLS_DIR || path.join(os.homedir(), '.academic-engine');
  return path.join(dataDir, 'toolchain', 'venv');
}

export function managedVenvBinDir(extraEnv = process.env) {
  return path.join(managedVenvDir(extraEnv), process.platform === 'win32' ? 'Scripts' : 'bin');
}

export function augmentedPath(extraEnv = process.env) {
  // Managed bin FIRST: a binary AcadEng itself downloaded must win over a
  // stale system shim (same order desktop/main.cjs uses for its tool check).
  // Managed bin first, then the managed .venv bin: tools AcadEng installed
  // itself (runners, tectonic, venv manim/python) win over stale system shims.
  const dirs = [managedToolBinDir(extraEnv), managedVenvBinDir(extraEnv)];
  const existingPath = extraEnv.PATH !== undefined ? extraEnv.PATH : (process.env.PATH || '');
  dirs.push(...String(existingPath || '').split(path.delimiter).filter(Boolean));
  if (process.platform === 'win32') {
    const local = extraEnv.LOCALAPPDATA || process.env.LOCALAPPDATA;
    const appdata = extraEnv.APPDATA || process.env.APPDATA;
    // winget shims live in WindowsApps; npm global shims live in %APPDATA%\npm.
    if (local) dirs.push(path.join(local, 'Microsoft', 'WindowsApps'));
    if (appdata) dirs.push(path.join(appdata, 'npm'));
    dirs.push('C:\\Program Files\\nodejs', 'C:\\Program Files (x86)\\nodejs');
    // MiKTeX (winget per-user default + per-machine) and TeX Live / TinyTeX
    // installs are not added to the daemon's inherited PATH, so Doctor and
    // compile must look for them explicitly — xelatex.exe lives here.
    if (local) {
      dirs.push(path.join(local, 'Programs', 'MiKTeX', 'miktex', 'bin', 'x64'));
      dirs.push(path.join(local, 'Programs', 'MiKTeX', 'miktex', 'bin', 'x86'));
    }
    dirs.push('C:\\Program Files\\MiKTeX\\miktex\\bin\\x64', 'C:\\Program Files (x86)\\MiKTeX\\miktex\\bin\\x86');
    for (const y of ['2026', '2025', '2024', '2023']) dirs.push(`C:\\texlive\\${y}\\bin\\windows`);
    if (appdata) dirs.push(path.join(appdata, 'TinyTeX', 'bin', 'windows'));
  } else if (process.platform === 'darwin') {
    // MacTeX/BasicTeX put xelatex behind the /Library/TeX/texbin symlink;
    // GUI-launched daemons inherit a minimal PATH without it.
    dirs.push('/Library/TeX/texbin', path.join(os.homedir(), 'Library', 'TinyTeX', 'bin', 'universal-darwin'));
  }
  dirs.push(
    '/opt/homebrew/bin', '/usr/local/bin',
    path.join(os.homedir(), '.local', 'bin'),
    path.join(os.homedir(), '.opencode', 'bin'),
    '/usr/bin', '/bin',
  );
  const seen = new Set(); const out = [];
  for (const p of dirs) {
    const key = process.platform === 'win32' ? String(p).toLowerCase() : String(p);
    if (!seen.has(key)) { seen.add(key); out.push(p); }
  }
  return out.join(path.delimiter);
}

/**
 * Find an executable by name across augmentedPath() dirs (PATHEXT-aware on
 * Windows: name, name.exe, name.cmd, name.bat, name.ps1). Returns the
 * absolute path or '' — used instead of `which`/`where` shell-outs so the
 * packaged daemon (minimal inherited PATH) still resolves tools, and so
 * paths with spaces are handled by construction (no shell involved).
 */
export function findOnPath(name, extraEnv = process.env) {
  if (!name) return '';
  if (name.includes('/') || name.includes('\\')) return fs.existsSync(name) ? name : '';
  const candidates = process.platform === 'win32'
    ? [name, `${name}.exe`, `${name}.cmd`, `${name}.bat`, `${name}.ps1`]
    : [name];
  for (const dir of augmentedPath(extraEnv).split(path.delimiter)) {
    if (!dir) continue;
    for (const cand of candidates) {
      const full = path.join(dir, cand);
      try {
        const st = fs.statSync(full);
        if (st.isFile()) return full;
      } catch { /* keep searching */ }
    }
  }
  return '';
}

/** Resolve a bare runner command to an absolute file when one is on the augmented PATH. */
export function resolveCommandFile(cmd, extraEnv = process.env) {
  if (!cmd || cmd.includes('/') || cmd.includes('\\')) return cmd;
  return findOnPath(cmd, extraEnv) || cmd;
}

/** Python candidates per platform: winget/npm Python provides python.exe/py.exe, not python3. */
export function pythonCandidatesFor(platform = process.platform) {
  return platform === 'win32'
    ? [{ cmd: 'py', args: ['-3.12'] }, { cmd: 'py', args: ['-3.11'] }, { cmd: 'python3', args: [] }, { cmd: 'python', args: [] }, { cmd: 'py', args: ['-3'] }]
    : [{ cmd: 'python3.12', args: [] }, { cmd: 'python3.11', args: [] }, { cmd: 'python3', args: [] }, { cmd: 'python', args: [] }];
}

/** First resolvable Python on this machine: { file, args } or null. */
export function findPython(extraEnv = process.env) {
  for (const cand of pythonCandidatesFor()) {
    const file = findOnPath(cand.cmd, extraEnv);
    if (file) return { file, args: cand.args, name: cand.cmd };
  }
  return null;
}

export const STAGES = [
  'Outline & Citations',
  'Draft Generation',
  'Multi-Agent Review',
  'Compiling XeLaTeX',
  'Ready',
];

const STAGE_MAP = [
  { label: 'Indexing Chapters', test: /indexing|indexed|chapter.*page|page.*map/i },
  { label: 'Outline & Citations', test: /outline|citation|cite|textbook/i },
  { label: 'Draft Generation', test: /drafting|generating|creating.*(slides|deck|notes|assignment)|beamer|writing.*(notes|assignment)/i },
  { label: 'Multi-Agent Review', test: /critique|review|pedagogy|proofread|substance|visual audit|multi-agent/i },
  { label: 'Compiling XeLaTeX', test: /compil|xelatex|latexmk|bibtex/i },
  { label: 'Rendering Explainer Video', test: /manim|blender|rendering.*video|explainer.*video|ffmpeg/i },
  { label: 'Quality Gate Check', test: /quality|score|80\s*\/\s*100|gate/i },
  { label: 'Publishing Student Files', test: /publish|sync.*docs|docs\//i },
];

/** Map a raw runner line to a human-readable stage label (or null). */
export function mapLineToStage(line) {
  const s = String(line);
  for (const { label, test } of STAGE_MAP) if (test.test(s)) return label;
  return null;
}

/** Best-effort extraction of human text from a structured JSON event line. */
export function extractEventText(line) {
  try {
    const obj = JSON.parse(line);
    const parts = [];
    const walk = (v, depth = 0) => {
      if (depth > 5 || parts.length > 6) return;
      if (typeof v === 'string') { if (v.trim().length > 1) parts.push(v.trim()); return; }
      if (Array.isArray(v)) { v.forEach((x) => walk(x, depth + 1)); return; }
      if (v && typeof v === 'object') {
        for (const k of ['text', 'content', 'message', 'delta', 'command', 'item', 'part', 'type']) {
          if (k in v) walk(v[k], depth + 1);
        }
      }
    };
    walk(obj);
    return parts.join(' ').slice(0, 500) || String(line).slice(0, 500);
  } catch {
    return String(line).slice(0, 500);
  }
}

export class BaseRunner {
  constructor({ id, label, repoRoot }) {
    this.id = id; this.label = label; this.repoRoot = repoRoot;
    this.child = null; this.cancelled = false;
    this._resume = null; this._killTimer = null;
  }

  /** Subclasses implement: return { cmd, args }. */
  buildCommand(_prompt) { throw new Error('buildCommand not implemented'); }

  installHint() { return `Install the ${this.label} CLI locally and sign in, then refresh the Doctor panel.`; }

  approve() { if (this._resume) { const r = this._resume; this._resume = null; r(); } }

  cancel() {
    this.cancelled = true;
    if (this.child && !this.child.killed) {
      try { this.child.kill('SIGINT'); } catch { /* already gone */ }
      this._killTimer = setTimeout(() => { try { this.child?.kill('SIGKILL'); } catch { /* ignore */ } }, 5000);
      this._killTimer.unref?.();
    }
    this.approve(); // unblock a checkpoint pause so the process can observe the kill
  }

  /**
   * Run a workflow prompt. onEvent receives:
   *  {type:'stage'|'log'|'checkpoint'|'error'|'done', ...}
   * With spec.checkpoints, the first sight of each new stage pauses
   * (buffering further lines) until approve() is called.
   */
  async runWorkflow(spec, onEvent) {
    const prompt = spec.prompt;
    const { cmd, args } = this.buildCommand(prompt, { model: spec.model || '', variant: spec.variant || '' });
    const seenStages = new Set();
    const usageAcc = createUsageAccumulator();
    let chain = Promise.resolve();
    let buffer = '';

    const handleLine = async (line) => {
      if (!line.trim()) return;
      usageAcc.consumeLine(line);
      const text = extractEventText(line);
      const stage = mapLineToStage(text) || mapLineToStage(line);
      onEvent({ type: 'log', text, raw: line.slice(0, 4000) });
      if (stage && !seenStages.has(stage)) {
        seenStages.add(stage);
        onEvent({ type: 'stage', stage });
        if (spec.checkpoints) {
          onEvent({ type: 'checkpoint', stage, message: 'Checkpoint reached — review, then Approve & Continue or Stop.' });
          await new Promise((res) => { this._resume = res; });
          onEvent({ type: 'log', text: `Approved at checkpoint: ${stage}` });
        }
      }
    };

    return new Promise((resolve) => {
      let child;
      try {
        // Resolve to an absolute .exe where possible (managed installs):
        // bare names rely on CreateProcess PATH+PATPEXT quirks on Windows.
        const resolved = resolveCommandFile(cmd);
        child = spawn(resolved, args, { cwd: this.repoRoot, env: { ...process.env, ...voiceEnvFor(this.repoRoot), ...(spec.narration ? { P2R_TTS_LANG: spec.narration } : {}), PATH: augmentedPath() }, windowsHide: true });
      } catch (err) {
        onEvent({ type: 'error', message: `Could not start ${this.label}: ${err.message}. ${this.installHint()}` });
        return resolve({ code: -1, error: err.message });
      }
      this.child = child;

      let settled = false;
      child.on('error', (err) => {
        if (settled) return; settled = true;
        const missing = err.code === 'ENOENT';
        onEvent({ type: 'error', message: missing ? `${this.label} CLI not found on PATH. ${this.installHint()}` : `${this.label} failed to start: ${err.message}` });
        onEvent({ type: 'usage', usage: usageAcc.summary() });
        onEvent({ type: 'done', code: -1, cancelled: this.cancelled });
        resolve({ code: -1, error: err.message });
      });

      const onData = (chunk) => {
        buffer += chunk.toString('utf8');
        let idx;
        while ((idx = buffer.indexOf('\n')) >= 0) {
          const line = buffer.slice(0, idx); buffer = buffer.slice(idx + 1);
          chain = chain.then(() => handleLine(line)).catch(() => {});
        }
      };
      child.stdout?.on('data', onData);
      child.stderr?.on('data', (c) => { chain = chain.then(() => handleLine(c.toString('utf8'))).catch(() => {}); });

      child.on('close', async (code) => {
        if (buffer.trim()) chain = chain.then(() => handleLine(buffer)).catch(() => {});
        await chain;
        if (this._killTimer) clearTimeout(this._killTimer);
        // Emit the token/cost summary before done so the UI can show it.
        try { onEvent({ type: 'usage', usage: usageAcc.summary() }); } catch { /* best effort */ }
        onEvent({ type: 'done', code: code ?? -1, cancelled: this.cancelled });
        resolve({ code: code ?? -1, cancelled: this.cancelled });
      });
    });
  }
}
