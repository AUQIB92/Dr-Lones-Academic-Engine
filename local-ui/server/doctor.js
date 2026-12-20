import { execFile } from 'node:child_process';
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import path from 'node:path';
import { augmentedPath, findOnPath, pythonCandidatesFor } from './runners/base.js';
import { venvPythonPath } from './managed-tools.js';

const CLI_IDS = new Set(['claude', 'codex', 'opencode']);
const IN_CONTAINER = process.env.LOCAL_UI_IN_CONTAINER === '1';

export const BINARIES = [
  { id: 'claude', label: 'Claude Code', versionArgs: ['--version'], remediation: 'Install Claude Code and sign in locally: https://claude.ai/download' },
  { id: 'codex', label: 'OpenAI Codex CLI', versionArgs: ['--version'], remediation: 'Install Codex CLI: npm i -g @openai/codex (then run `codex login`)' },
  { id: 'opencode', label: 'OpenCode', versionArgs: ['--version'], remediation: 'Install OpenCode: https://opencode.ai/download' },
  { id: 'xelatex', label: 'XeLaTeX', versionArgs: ['--version'] },
  { id: 'latexmk', label: 'latexmk', versionArgs: ['--version'], remediation: 'Ships with TeX Live; reinstall TeX Live if missing.' },
  { id: 'python3', label: 'Python 3', versionArgs: ['--version'], remediation: 'Install Python 3.10+: https://www.python.org/downloads/' },
  { id: 'manim', label: 'Manim', versionArgs: ['--version'], remediation: 'Optional — only for Manim explainer videos. Use Doctor → Manim → Install (creates the app-managed .venv and installs Manim there), or manually: python3 -m pip install manim' },
  { id: 'blender', label: 'Blender', versionArgs: ['--version'], remediation: 'Optional — only for Blender explainer videos: https://www.blender.org/download/' },
  { id: 'ffmpeg', label: 'FFmpeg', versionArgs: ['--version'] },
  { id: 'git', label: 'Git', versionArgs: ['--version'], remediation: 'Install Git: https://git-scm.com/downloads' },
];

function remediationFor(spec) {
  if (spec.remediation) return spec.remediation;
  if (spec.id === 'xelatex') {
    if (process.platform === 'win32') return 'Install MiKTeX from miktex.org/download (or use Install in this window) — needed to compile PDFs.';
    if (process.platform === 'darwin') return 'Install MacTeX from tug.org/mactex or use Install in this window — needed to compile PDFs.';
    return 'Install TeX Live with your Linux package manager — needed to compile PDFs.';
  }
  if (spec.id === 'ffmpeg') {
    if (process.platform === 'win32') return 'Install FFmpeg from ffmpeg.org/download.html or use Install in this window.';
    if (process.platform === 'darwin') return 'Install FFmpeg with Homebrew (`brew install ffmpeg`) or use Install in this window.';
    return 'Install FFmpeg with your Linux package manager or use Install in this window.';
  }
  return 'Install this tool for your operating system, then re-check.';
}

/**
 * Probe one executable. Strict: installed only when the process exits 0
 * with non-empty --version output. A shim that exists but cannot run
 * (wrong arch, Gatekeeper kill, broken .cmd) reports as NOT installed —
 * never false-green.
 */
function probe(file, args, { viaCmd = false, viaPowerShell = false, timeoutMs = 8000 } = {}) {
  return new Promise((resolve) => {
    const [cmd, cmdArgs] = viaCmd
      ? [process.env.ComSpec || 'cmd.exe', ['/d', '/s', '/c', file, ...args]]
      : viaPowerShell
        ? ['powershell.exe', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', file, ...args]]
        : [file, args];
    try {
      execFile(cmd, cmdArgs, { timeout: timeoutMs, windowsHide: true, env: { ...process.env, PATH: augmentedPath() } }, (err, stdout, stderr) => {
        const out = `${stdout || ''}${stderr || ''}`.trim().split(/\r?\n/)[0]?.trim() || null;
        resolve({ ok: !err && Boolean(out), version: out });
      });
    } catch {
      // execFile throws synchronously for ENOEXEC (wrong-arch/corrupt binary).
      resolve({ ok: false, version: null });
    }
  });
}

/** Probe a resolved file honouring its shim type (.exe directly, .cmd/.bat/.ps1 via their shells with fixed safe args). */
function probeResolved(file, args) {
  const lower = String(file).toLowerCase();
  if (process.platform === 'win32' && /\.(cmd|bat)$/.test(lower)) return probe(file, args, { viaCmd: true });
  if (process.platform === 'win32' && /\.ps1$/.test(lower)) return probe(file, args, { viaPowerShell: true });
  return probe(file, args);
}

function existsFile(p) {
  try { return fs.statSync(p).isFile(); } catch { return false; }
}

/** Blender is usually installed from blender.org without touching PATH. */
function blenderKnownPaths() {
  const paths = [];
  if (process.platform === 'darwin') paths.push('/Applications/Blender.app/Contents/MacOS/Blender');
  if (process.platform === 'win32') {
    for (const root of ['C:\\Program Files\\Blender Foundation', 'C:\\Program Files (x86)\\Blender Foundation']) {
      try {
        for (const e of fs.readdirSync(root, { withFileTypes: true })) {
          if (e.isDirectory() && /^Blender/i.test(e.name)) paths.push(path.join(root, e.name, 'blender.exe'));
        }
      } catch { /* not installed there */ }
    }
  }
  return paths.filter(existsFile);
}

async function checkBinary(spec) {
  const missing = () => ({ id: spec.id, label: spec.label, installed: false, version: null, remediation: spec.remediation });
  const found = (version) => ({ id: spec.id, label: spec.label, installed: true, version, remediation: null });

  // XeLaTeX: real xelatex first, then the managed Tectonic fallback binary.
  if (spec.id === 'xelatex') {
    const xe = findOnPath('xelatex');
    // On Windows a xelatex.cmd shim cannot be exec'd reliably; prefer tectonic.exe.
    if (xe && !(process.platform === 'win32' && /\.cmd$/i.test(xe))) {
      const r = await probeResolved(xe, spec.versionArgs);
      if (r.ok) return found(r.version);
    }
    const tec = findOnPath('tectonic');
    if (tec) {
      const r = await probeResolved(tec, spec.versionArgs);
      if (r.ok) return found(`${r.version} (XeLaTeX-compatible)`);
    }
    return missing();
  }

  // Python 3: winget provides python.exe / py.exe, not python3.
  if (spec.id === 'python3') {
    for (const cand of pythonCandidatesFor()) {
      const file = findOnPath(cand.cmd);
      if (!file) continue;
      const r = await probeResolved(file, [...cand.args, '--version']);
      if (r.ok) return found(r.version);
    }
    return missing();
  }

  // Manim: app-managed .venv first (the supported install path), then the
  // `manim` script on PATH, then `python -m manim` on any system Python.
  if (spec.id === 'manim') {
    const venvPy = venvPythonPath();
    if (existsFile(venvPy)) {
      const r = await probe(venvPy, ['-m', 'manim', '--version'], { timeoutMs: 30000 });
      if (r.ok) return found(`${r.version} (app venv)`);
    }
    const file = findOnPath('manim');
    if (file) {
      const r = await probeResolved(file, spec.versionArgs);
      if (r.ok) return found(r.version);
    }
    for (const cand of pythonCandidatesFor()) {
      const py = findOnPath(cand.cmd);
      if (!py) continue;
      const r = await probeResolved(py, [...cand.args, '-m', 'manim', '--version']);
      if (r.ok) return found(r.version);
    }
    return missing();
  }

  // Blender: PATH first, then the standard install locations.
  if (spec.id === 'blender') {
    const file = findOnPath('blender');
    if (file) {
      const r = await probeResolved(file, spec.versionArgs);
      if (r.ok) return found(r.version);
    }
    for (const known of blenderKnownPaths()) {
      const r = await probe(known, spec.versionArgs);
      if (r.ok) return found(r.version);
    }
    return missing();
  }

  // Everything else: resolve PATHEXT-aware (npm .cmd/.ps1 shims included), probe strictly.
  const file = findOnPath(spec.id);
  if (!file) {
    const remediation = IN_CONTAINER && CLI_IDS.has(spec.id)
      ? `${spec.label} runs on your workstation, not inside this container. Stop the containers and run \`npm start\` in local-ui/ for local ${spec.label} generation — or connect provider API keys in AI Connections (those work here).`
      : remediationFor(spec);
    return { id: spec.id, label: spec.label, installed: false, version: null, remediation };
  }
  const r = await probeResolved(file, spec.versionArgs);
  return r.ok ? found(r.version) : missing();
}

async function exists(p) {
  try { await fsp.access(p); return true; } catch { return false; }
}

export async function getDoctor(repoRoot) {
  const binaries = await Promise.all(BINARIES.map(checkBinary));
  const expectedDirs = ['Slides', 'Notes', 'Assignments', 'Labs', 'CompetitiveExam', 'syllabi', 'quality_reports', 'docs', 'master_supporting_docs', 'Preambles', 'scripts'];
  const dirs = {};
  for (const d of expectedDirs) dirs[d] = await exists(path.join(repoRoot, d));

  const repo = {
    root: repoRoot,
    isGitRepo: await exists(path.join(repoRoot, '.git')),
    validateSetupScript: await exists(path.join(repoRoot, 'scripts', 'validate-setup.sh')),
    preCommitHook: await exists(path.join(repoRoot, '.githooks', 'pre-commit')),
    qualityScoreScript: await exists(path.join(repoRoot, 'scripts', 'quality_score.py')),
    directories: dirs,
  };
  repo.healthy = Object.values(dirs).every(Boolean) && repo.validateSetupScript;
  if (!repo.healthy) repo.remediation = 'Run ./scripts/validate-setup.sh from the repository root and follow its output.';

  return { platform: process.platform, binaries, repo, checkedAt: new Date().toISOString() };
}
