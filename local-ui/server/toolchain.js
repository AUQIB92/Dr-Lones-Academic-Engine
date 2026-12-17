import { spawn } from 'node:child_process';
import crypto from 'node:crypto';
import { augmentedPath, findOnPath } from './runners/base.js';
import { installRunner, installTectonic, installManim, manimInstallPreview, runnerInstallPreview, tectonicInstallPreview } from './managed-tools.js';
import { HttpError } from './security.js';

/**
 * Toolchain installer: whitelisted, per-platform install commands for the
 * CLIs and TeX tools the studio needs. Used by first-run onboarding and by
 * Doctor ("install what is missing"). Installs stream their output to the UI.
 */

const TOOL_META = {
  xelatex: { label: 'XeLaTeX (TeX Live)', required: true, note: 'Compiles every slide deck, notes and assignment PDF.' },
  claude: { label: 'Claude Code', runner: true, note: 'Uses your Claude subscription via the local CLI.' },
  codex: { label: 'OpenAI Codex CLI', runner: true, note: 'Uses your ChatGPT / Codex plan via the local CLI.' },
  opencode: { label: 'OpenCode', runner: true, note: 'Open-source agent CLI — works with many providers.' },
  git: { label: 'Git', note: 'Version control in your workspace.' },
  python3: { label: 'Python 3', note: 'Needed for scripts and Manim explainer videos.' },
  latexmk: { label: 'latexmk', note: 'Ships with TeX Live — installing XeLaTeX covers it.' },
  ffmpeg: { label: 'FFmpeg', note: 'Optional — only needed for video rendering.' },
  manim: { label: 'Manim', note: 'Optional — only for Manim explainer videos. Installed into the app-managed .venv (system Python untouched).' },
  blender: { label: 'Blender', note: 'Optional — only for Blender explainer videos.' },
};

// PATH probes used to shell out to `which`/`where` on every resolveSpec
// call (Doctor resolves 10 tools per request). Cache briefly: installs
// change the answer, but only on minute timescales.
const findBinCache = new Map();
function findBin(name) {
  const hit = findBinCache.get(name);
  if (hit && Date.now() - hit.at < 30000) return hit.value;
  const value = findOnPath(name);
  findBinCache.set(name, { value, at: Date.now() });
  return value;
}
export function clearFindBinCache() { findBinCache.clear(); }

/** Resolve the install command for a tool on the current platform. */
function resolveSpec(id) {
  const meta = TOOL_META[id];
  if (!meta) return null;
  const plat = process.platform;
  const brew = plat === 'darwin' ? findBin('brew') : '';
  const isWin = plat === 'win32';
  const winget = isWin ? (findBin('winget') || findBin('winget.exe')) : '';
  const manual = (reason) => ({ installable: false, reason, preview: null });
  const managedRunner = (runnerId) => {
    const info = runnerInstallPreview(runnerId);
    if (!info.installable) return manual(info.reason);
    return { installable: true, cmd: null, args: [], preview: info.preview, run: (onLog, signal) => installRunner(runnerId, { onLog, signal }) };
  };
  const managedTectonic = () => {
    const info = tectonicInstallPreview();
    if (!info.installable) return null;
    return { installable: true, cmd: null, args: [], preview: info.preview, run: (onLog, signal) => installTectonic({ onLog, signal }) };
  };

  switch (id) {
    case 'claude':
    case 'codex':
    case 'opencode':
      // Self-contained: download the official platform binary into the app's
      // managed tools folder — no system Node.js/npm needed.
      return managedRunner(id);
    case 'xelatex': {
      // Managed Tectonic first where it exists: a ~20 MB single binary, no
      // Homebrew/winget/admin needed (the old brew-via-`osascript with
      // administrator privileges` path ran brew as root, which Homebrew
      // refuses outright). Windows keeps full MiKTeX via winget when
      // available; Tectonic is the fallback when winget is missing.
      const tectonic = managedTectonic();
      if (isWin && winget) {
        return { installable: true, cmd: winget, args: ['install', '-e', '--id', 'MiKTeX.MiKTeX', '--silent', '--accept-source-agreements', '--accept-package-agreements'], preview: 'winget install MiKTeX (includes XeLaTeX)' };
      }
      if (tectonic) return tectonic;
      if (isWin) return manual('Install MiKTeX (includes XeLaTeX) from https://miktex.org/download — winget was not found on this PC.');
      return manual('Install TeX Live with your package manager, e.g. sudo apt-get install texlive-full, then re-check.');
    }
    case 'latexmk':
      return { installable: false, reason: 'latexmk ships with TeX Live — install XeLaTeX instead.', preview: null };
    case 'git':
      if (plat === 'darwin' && brew) return { installable: true, cmd: brew, args: ['install', 'git'], preview: 'brew install git' };
      if (isWin) {
        if (!winget) return manual('Install Git from https://git-scm.com/downloads — winget was not found on this PC.');
        return { installable: true, cmd: winget, args: ['install', '-e', '--id', 'Git.Git', '--silent', '--accept-source-agreements', '--accept-package-agreements'], preview: 'winget install Git.Git' };
      }
      return manual('Install git with your package manager (e.g. sudo apt-get install git).');
    case 'python3':
      if (plat === 'darwin' && brew) return { installable: true, cmd: brew, args: ['install', 'python'], preview: 'brew install python' };
      if (isWin) {
        if (!winget) return manual('Install Python 3 from https://www.python.org/downloads/ — winget was not found on this PC.');
        return { installable: true, cmd: winget, args: ['install', '-e', '--id', 'Python.Python.3.12', '--silent', '--accept-source-agreements', '--accept-package-agreements'], preview: 'winget install Python 3.12' };
      }
      return manual('Install Python 3 with your package manager (e.g. sudo apt-get install python3 python3-pip).');
    case 'ffmpeg':
      if (plat === 'darwin' && brew) return { installable: true, cmd: brew, args: ['install', 'ffmpeg'], preview: 'brew install ffmpeg' };
      if (isWin) {
        if (!winget) return manual('Download FFmpeg from https://ffmpeg.org/download.html — winget was not found on this PC.');
        return { installable: true, cmd: winget, args: ['install', '-e', '--id', 'Gyan.FFmpeg', '--silent', '--accept-source-agreements', '--accept-package-agreements'], preview: 'winget install Gyan.FFmpeg' };
      }
      return manual('Install with your package manager (e.g. sudo apt-get install ffmpeg).');
    case 'blender':
      // Plain brew (NOT via admin osascript — Homebrew refuses to run as root).
      if (plat === 'darwin' && brew) return { installable: true, cmd: brew, args: ['install', '--cask', 'blender'], preview: 'brew install --cask blender' };
      if (isWin) return manual('Download Blender from blender.org/download.');
      return manual('Install Blender from blender.org/download or your package manager.');
    case 'manim': {
      // Managed .venv install (same smooth one-click flow as the runners):
      // create/reuse <toolchain>/venv, pip-install Manim inside it, verify.
      // Never `pip install --user` into the system Python.
      const info = manimInstallPreview();
      if (!info.installable) return manual(info.reason);
      return { installable: true, cmd: null, args: [], preview: info.preview, run: (onLog, signal) => installManim({ onLog, signal }) };
    }
    default:
      return manual('No automatic installer for this tool.');
  }
}

export function installPlanFor(id) {
  const meta = TOOL_META[id];
  if (!meta) return null;
  const spec = resolveSpec(id) || { installable: false, reason: 'No automatic installer.' };
  return {
    id,
    label: meta.label,
    note: meta.note || '',
    required: Boolean(meta.required),
    runner: Boolean(meta.runner),
    installable: Boolean(spec.installable),
    requiresAdmin: Boolean(spec.requiresAdmin),
    preview: spec.preview || null,
    reason: spec.reason || null,
    _command: spec.cmd || null,
    _args: spec.args || [],
    _run: spec.run || null,
  };
}

export function getToolPlans() {
  return Object.keys(TOOL_META).map((id) => {
    const p = installPlanFor(id);
    const { _command, _args, _run, ...pub } = p;
    return pub;
  });
}

/* ------------------------------------------------------------------ */
/* Background install tasks with streamed logs                         */
/* ------------------------------------------------------------------ */

const SPAWN_INSTALL_TIMEOUT_MS = 20 * 60 * 1000;

export class InstallManager {
  constructor(repoRoot) {
    this.repoRoot = repoRoot;
    this.tasks = new Map();
    this.listeners = new Map();
  }
  get(id) { return this.tasks.get(id) || null; }
  publicTask(task) {
    const { child, listeners, controller, timer, _pushLog, _finish, ...rest } = task;
    return rest;
  }
  /** Cancel a running install: abort managed downloads, kill spawned installers. */
  cancel(id) {
    const task = this.tasks.get(id);
    if (!task || task.status !== 'running') return task;
    task.cancelled = true;
    try { task.controller?.abort(); } catch { /* already aborted */ }
    try { task.child?.kill('SIGTERM'); } catch { /* already gone */ }
    task._pushLog?.('Cancelled by user.');
    task._finish?.(-1);
    return task;
  }
  subscribe(id, fn) {
    if (!this.listeners.has(id)) this.listeners.set(id, new Set());
    this.listeners.get(id).add(fn);
    return () => this.listeners.get(id)?.delete(fn);
  }
  _emit(task, ev) {
    for (const fn of this.listeners.get(task.id) || []) { try { fn(ev); } catch { /* dead listener */ } }
  }
  start(toolId) {
    const plan = installPlanFor(toolId);
    if (!plan) throw new HttpError(400, `Unknown tool "${toolId}".`);
    if (!plan.installable) throw new HttpError(400, plan.reason || `Automatic install is not available for ${plan.label} on this platform.`);
    for (const t of this.tasks.values()) {
      if (t.tool === toolId && t.status === 'running') throw new HttpError(409, `${plan.label} is already installing.`);
    }
    const task = {
      id: crypto.randomUUID(), tool: toolId, label: plan.label, status: 'running', cancelled: false,
      logs: [], createdAt: new Date().toISOString(), finishedAt: null, exitCode: null,
      command: plan.preview || '', listeners: new Set(), child: null,
      controller: new AbortController(), timer: null, _pushLog: null, _finish: null,
    };
    this.tasks.set(task.id, task);
    this._emit(task, { type: 'start', tool: toolId, label: plan.label });

    const pushLog = (line) => {
      const l = String(line).replace(/\r\n?/g, '\n').split('\n').map((s) => s.trim()).filter(Boolean).join(' ').slice(0, 600);
      if (!l) return;
      task.logs.push(l);
      if (task.logs.length > 600) task.logs.splice(0, task.logs.length - 600);
      this._emit(task, { type: 'log', line: l });
    };
    const finish = (code) => {
      if (task.status !== 'running') return;
      if (code === 0) clearFindBinCache();
      if (task.timer) { clearTimeout(task.timer); task.timer = null; }
      task.exitCode = code;
      task.status = code === 0 ? 'done' : 'failed';
      task.finishedAt = new Date().toISOString();
      this._emit(task, { type: 'done', code, status: task.status });
    };
    task._pushLog = pushLog;
    task._finish = finish;

    if (plan._run) {
      // Self-contained managed download/extract (runners + Tectonic).
      void Promise.resolve()
        .then(() => plan._run(pushLog, task.controller.signal))
        .then(() => { if (!task.cancelled) finish(0); })
        .catch((e) => {
          if (!task.cancelled) pushLog(`✗ ${e?.message || e}`);
          finish(-1);
        });
      return task;
    }

    let child;
    try {
      child = spawn(plan._command, plan._args, {
        cwd: this.repoRoot || process.cwd(),
        env: { ...process.env, PATH: augmentedPath() },
        stdio: ['ignore', 'pipe', 'pipe'],
        windowsHide: true,
      });
    } catch (e) {
      pushLog(`✗ ${e.message}`);
      finish(-1);
      return task;
    }
    task.child = child;
    // Brew/winget progress uses \r overwrites — treat \r as a line boundary
    // too, otherwise progress output accumulates into one giant silent line.
    task.timer = setTimeout(() => {
      pushLog(`✗ Installer timed out after ${Math.round(SPAWN_INSTALL_TIMEOUT_MS / 60000)} minutes — killing it. Re-run the install if your connection dropped.`);
      try { child.kill('SIGTERM'); } catch { /* gone */ }
      finish(-1);
    }, SPAWN_INSTALL_TIMEOUT_MS);
    task.timer.unref?.();
    for (const stream of [child.stdout, child.stderr]) {
      let buf = '';
      stream?.on('data', (chunk) => {
        buf += chunk.toString('utf8').replace(/\r\n?/g, '\n');
        let idx;
        while ((idx = buf.indexOf('\n')) >= 0) {
          pushLog(buf.slice(0, idx));
          buf = buf.slice(idx + 1);
        }
      });
      stream?.on('end', () => { if (buf.trim()) { pushLog(buf); buf = ''; } });
    }
    child.on('error', (err) => { pushLog(`✗ ${err.code === 'ENOENT' ? `Installer not found: ${plan._command}` : err.message}`); finish(-1); });
    child.on('close', (code) => { if (!task.cancelled) finish(code ?? -1); });
    return task;
  }
}
