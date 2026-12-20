#!/usr/bin/env node
/**
 * Voice provisioning child process (spawned detached by /api/voice/provision).
 * Creates the managed venv, installs the Prompt2Render app requirements
 * (+ on-demand backend extras), and downloads Kokoro weights + the base.en
 * ASR model via the engine's own `models` CLI. All output appends to
 * <workspace>/.studio/voice-provision.log; progress is polled by the UI.
 * Usage: node voice-provision.mjs <repoRoot>
 */
import fs from 'node:fs';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { loadVoiceSettings, resolveEngineHome, managedVenvDirFor, provisionLogPath, provisionPidPath } from './voice-settings.js';

const repoRoot = process.argv[2] || process.cwd();
const logPath = provisionLogPath(repoRoot);
fs.mkdirSync(path.dirname(logPath), { recursive: true });
fs.writeFileSync(provisionPidPath(repoRoot), String(process.pid), 'utf8');
const fd = fs.openSync(logPath, 'a');
const log = (msg) => {
  const line = `[${new Date().toISOString()}] ${msg}\n`;
  fs.writeSync(fd, line);
  process.stdout.write(line);
};
const run = (label, file, args, opts = {}) => {
  log(`$ ${label}: ${file} ${args.join(' ')}`);
  const r = spawnSync(file, args, { stdio: ['ignore', fd, fd], windowsHide: true, timeout: 20 * 60 * 1000, ...opts });
  if (r.error) throw new Error(`${label} failed to start: ${r.error.message}`);
  if (r.status !== 0) throw new Error(`${label} exited with code ${r.status} (see log above)`);
  return r;
};
const pythonOk = (file, args) => {
  try {
    const r = spawnSync(file, [...args, '-c', 'import sys; print(".".join(map(str, sys.version_info[:2])))'], { encoding: 'utf8', timeout: 15000, windowsHide: true });
    if (r.status !== 0) return null;
    const [maj, min] = String(r.stdout).trim().split('.').map(Number);
    return maj > 3 || (maj === 3 && min >= 10) ? r.stdout.trim() : null;
  } catch { return null; }
};

try {
  const settings = loadVoiceSettings(repoRoot);
  const engineHome = resolveEngineHome(repoRoot);
  if (!engineHome) throw new Error('Prompt2Render engine not found (looked in PROMPT2RENDER_CODE_HOME, <workspace>/Prompt2Render-code, ~/Prompt2Render).');
  log(`Engine: ${engineHome} · backend=${settings.backend} voice=${settings.voice} weights=${settings.weights} lang=${settings.lang}`);

  const candidates = process.platform === 'win32'
    ? [['py', ['-3.12']], ['py', ['-3.11']], ['python3.12', []], ['python3.11', []], ['python', []], ['python3', []]]
    : [['python3.12', []], ['python3.11', []], ['python3.10', []], ['python3', []], ['python', []]];
  let python = null;
  for (const [cmd, args] of candidates) {
    const v = pythonOk(cmd, args);
    if (v) { python = { cmd, args, v }; break; }
  }
  if (!python) throw new Error('No Python >= 3.10 found on PATH (needed by Prompt2Render + numpy>=2). Install Python 3.11/3.12 and retry.');
  log(`Python ${python.v} via ${python.cmd} ${python.args.join(' ')}`);

  const venvDir = managedVenvDirFor();
  const venvPython = path.join(venvDir, process.platform === 'win32' ? path.join('Scripts', 'python.exe') : path.join('bin', 'python'));
  if (!fs.existsSync(venvPython)) {
    run('create venv', python.cmd, [...python.args, '-m', 'venv', venvDir]);
  } else {
    log(`venv exists: ${venvDir}`);
  }

  const pipEnv = { ...process.env, PIP_DISABLE_PIP_VERSION_CHECK: '1' };
  run('upgrade pip', venvPython, ['-m', 'pip', 'install', '--quiet', '--upgrade', 'pip'], { env: pipEnv });
  const reqFile = path.join(engineHome, 'requirements-app.txt');
  if (fs.existsSync(reqFile)) {
    run('install app requirements', venvPython, ['-m', 'pip', 'install', '--quiet', '-r', reqFile], { env: pipEnv });
  } else {
    // Live checkouts (~/Prompt2Render) carry requirements.txt, not the
    // compact app list — fall back to the curated desktop set (mirrors
    // Prompt2Render-code/requirements-app.txt; keep in sync).
    log(`No requirements-app.txt in engine (${engineHome}) — installing curated desktop set.`);
    run('install curated desktop requirements', venvPython, ['-m', 'pip', 'install', '--quiet',
      'numpy>=2.0', 'Pillow>=10.0,<13', 'python-dotenv>=1.1', 'kokoro-onnx>=0.5.0', 'onnxruntime>=1.20',
      'openai>=1.90', 'anthropic>=2.6', 'PyYAML>=6.0', 'edge-tts>=6.1.9', 'manim==0.22.0'], { env: pipEnv });
  }

  if (settings.backend === 'chatterbox') {
    log('Chatterbox is a heavy local backend (PyTorch, ~1-2 GB download on first provisioning). Installing chatterbox-tts…');
    run('install chatterbox-tts', venvPython, ['-m', 'pip', 'install', '--quiet', 'chatterbox-tts'], { env: pipEnv });
  }

  const modelEnv = { ...process.env, P2R_KOKORO_MODEL: settings.weights === 'full' ? 'kokoro-v1.0.onnx' : 'kokoro-v1.0.int8.onnx' };
  // NB: --kokoro-int8 alone is a no-op modifier in the engine CLI; both flags required.
  const kokoroArgs = settings.weights === 'full' ? ['--kokoro'] : ['--kokoro', '--kokoro-int8'];
  run('download Kokoro weights + ASR', venvPython,
    ['prompt2render.py', 'models', ...kokoroArgs, '--asr', 'base.en'],
    { cwd: engineHome, env: modelEnv });

  const probe = spawnSync(venvPython, ['-c', 'import kokoro_onnx, manim; print("imports OK")'], { encoding: 'utf8', timeout: 60000, windowsHide: true });
  if (probe.status !== 0) throw new Error(`Post-install import probe failed: ${String(probe.stderr || probe.stdout || '').slice(0, 400)}`);
  log('DONE — voice backend ready. Kokoro weights + base.en ASR are cached in the engine folder; everything works offline from here.');
} catch (err) {
  log(`FAILED: ${err.message}`);
  process.exitCode = 1;
} finally {
  try { fs.closeSync(fd); } catch { /* ignore */ }
  try { fs.unlinkSync(provisionPidPath(repoRoot)); } catch { /* ignore */ }
}
