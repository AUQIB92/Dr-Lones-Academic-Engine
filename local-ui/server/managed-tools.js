import fs from 'node:fs';
import fsp from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import zlib from 'node:zlib';
import https from 'node:https';
import http from 'node:http';
import crypto from 'node:crypto';
import { execFile, spawn } from 'node:child_process';
import { augmentedPath, findPython } from './runners/base.js';

/**
 * Self-contained runner installer for the desktop app.
 *
 * The packaged app does not rely on a system Node.js/npm install: OpenCode,
 * Claude Code and Codex are downloaded as their official platform binaries
 * (zip / tar.gz) into <STUDIO_DATA_DIR>/toolchain/bin which augmentedPath()
 * puts on PATH for Doctor, runners and the terminal. Tectonic (a single
 * XeLaTeX-compatible binary) is installed the same way as the no-Homebrew /
 * no-winget XeLaTeX fallback.
 *
 * Installs are atomic: download (size + integrity verified, retried) →
 * extract to a staging file → strip macOS quarantine / ad-hoc re-sign if
 * needed → prove the binary runs (--version) → rename over any old binary.
 * A failed install never clobbers a previously working binary and always
 * throws, so the UI can never show a false-green result.
 */

export function managedToolsRoot() {
  const base = process.env.STUDIO_DATA_DIR || process.env.LOCAL_UI_TOOLS_DIR || path.join(os.homedir(), '.academic-engine');
  return path.join(base, 'toolchain');
}
export function managedBinDir() {
  return path.join(managedToolsRoot(), 'bin');
}

const PLATFORM_LABEL = () => `${process.platform === 'win32' ? 'Windows' : process.platform === 'darwin' ? 'macOS' : process.platform} ${process.arch === 'x64' ? 'x64' : process.arch === 'arm64' ? 'ARM64' : process.arch}`;
const isWin = () => process.platform === 'win32';
const isMac = () => process.platform === 'darwin';

function specFor(id) {
  const plat = process.platform;
  const arch = process.arch;
  if (id === 'opencode') {
    const map = {
      'win32-x64': 'opencode-windows-x64.zip',
      'win32-arm64': 'opencode-windows-arm64.zip',
      'darwin-arm64': 'opencode-darwin-arm64.zip',
      'darwin-x64': 'opencode-darwin-x64.zip',
      'linux-x64': 'opencode-linux-x64.tar.gz',
      'linux-arm64': 'opencode-linux-arm64.tar.gz',
    };
    const file = map[`${plat}-${arch}`];
    if (!file) return null;
    return {
      id, label: 'OpenCode', binRe: /^opencode(\.exe)?$/i,
      url: `https://opencode.ai/update/api/latest/cli/opencode/${file}`,
      kind: file.endsWith('.zip') ? 'zip' : 'targz',
      source: 'opencode.ai',
    };
  }
  if (id === 'claude') {
    const map = {
      'win32-x64': 'claude-code-win32-x64',
      'win32-arm64': 'claude-code-win32-arm64',
      'darwin-arm64': 'claude-code-darwin-arm64',
      'darwin-x64': 'claude-code-darwin-x64',
      'linux-x64': 'claude-code-linux-x64',
      'linux-arm64': 'claude-code-linux-arm64',
    };
    const pkg = map[`${plat}-${arch}`];
    if (!pkg) return null;
    return {
      id, label: 'Claude Code', binRe: /^claude(\.exe)?$/i,
      metaUrl: `https://registry.npmjs.org/@anthropic-ai/${pkg}/latest`,
      kind: 'targz', source: 'registry.npmjs.org',
    };
  }
  if (id === 'codex') {
    const map = {
      'win32-x64': { triple: 'x86_64-pc-windows-msvc', suffix: '.exe.tar.gz' },
      'win32-arm64': { triple: 'aarch64-pc-windows-msvc', suffix: '.exe.tar.gz' },
      'darwin-arm64': { triple: 'aarch64-apple-darwin', suffix: '.tar.gz' },
      'darwin-x64': { triple: 'x86_64-apple-darwin', suffix: '.tar.gz' },
      'linux-x64': { triple: 'x86_64-unknown-linux-musl', suffix: '.tar.gz' },
      'linux-arm64': { triple: 'aarch64-unknown-linux-musl', suffix: '.tar.gz' },
    };
    const m = map[`${plat}-${arch}`];
    if (!m) return null;
    return {
      id, label: 'Codex CLI', binRe: /^codex(?:[-_][^.]*)?(?:\.exe)?$/i,
      url: `https://github.com/openai/codex/releases/latest/download/codex-${m.triple}${m.suffix}`,
      kind: 'targz', source: 'github.com/openai/codex',
    };
  }
  return null;
}

/** Tectonic release-asset suffix per platform (picked from the GitHub API at install time). */
function tectonicAssetSuffix() {
  const key = `${process.platform}-${process.arch}`;
  return {
    'darwin-arm64': 'aarch64-apple-darwin.tar.gz',
    'darwin-x64': 'x86_64-apple-darwin.tar.gz',
    'win32-x64': 'x86_64-pc-windows-msvc.zip',
    'linux-x64': 'x86_64-unknown-linux-musl.tar.gz',
    'linux-arm64': 'aarch64-unknown-linux-musl.tar.gz',
  }[key] || null;
}

export function runnerInstallPreview(id) {
  const spec = specFor(id);
  if (!spec) return { installable: false, reason: `No standalone ${id} build is available for ${PLATFORM_LABEL()}.` };
  return {
    installable: true,
    preview: `Download ${spec.label} (${PLATFORM_LABEL()}) from ${spec.source} → app tools folder`,
  };
}

export function runnerSupported(id) { return Boolean(specFor(id)); }

export function tectonicInstallPreview() {
  if (!tectonicAssetSuffix()) {
    return { installable: false, reason: `No standalone Tectonic build is available for ${PLATFORM_LABEL()}.` };
  }
  return {
    installable: true,
    preview: `Download Tectonic XeLaTeX (${PLATFORM_LABEL()}, ~20 MB) from github.com/tectonic-typesetting → app tools folder (TeX packages download on first compile)`,
  };
}

/* ----------------------------- HTTP helpers ----------------------------- */

function getBuffer(url, redirects = 0, signal = null) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(new Error('Download cancelled.'));
    if (redirects > 6) return reject(new Error('Too many redirects while downloading.'));
    let u;
    try { u = new URL(url); } catch { return reject(new Error(`Invalid download URL: ${url}`)); }
    const mod = u.protocol === 'http:' ? http : https;
    const req = mod.get(u, { headers: { 'user-agent': 'AcadEng/1.0', accept: '*/*' } }, (res) => {
      if ([301, 302, 303, 307, 308].includes(res.statusCode) && res.headers.location) {
        res.resume();
        return resolve(getBuffer(new URL(res.headers.location, u).href, redirects + 1, signal));
      }
      if (res.statusCode !== 200) { res.resume(); return reject(new Error(`Download failed (HTTP ${res.statusCode}) from ${u.host}${u.pathname}`)); }
      const chunks = [];
      let size = 0;
      res.on('data', (c) => { size += c.length; if (size > 5 * 1024 * 1024) { req.destroy(); reject(new Error('Unexpectedly large metadata response.')); } else chunks.push(c); });
      res.on('end', () => resolve(Buffer.concat(chunks)));
      res.on('error', reject);
    });
    req.setTimeout(30000, () => req.destroy(new Error('Timed out fetching metadata.')));
    req.on('error', reject);
    signal?.addEventListener?.('abort', () => req.destroy(new Error('Download cancelled.')), { once: true });
  });
}

async function getJson(url, signal = null) {
  return JSON.parse((await getBuffer(url, 0, signal)).toString('utf8'));
}

function fmtMb(bytes) { return `${(bytes / 1048576).toFixed(1)} MB`; }

export function downloadToFile(url, dest, onLog = () => {}, redirects = 0, signal = null) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(new Error('Download cancelled.'));
    if (redirects > 6) return reject(new Error('Too many redirects while downloading.'));
    let u;
    try { u = new URL(url); } catch { return reject(new Error(`Invalid download URL: ${url}`)); }
    const mod = u.protocol === 'http:' ? http : https;
    const req = mod.get(u, { headers: { 'user-agent': 'AcadEng/1.0', accept: '*/*' } }, (res) => {
      if ([301, 302, 303, 307, 308].includes(res.statusCode) && res.headers.location) {
        res.resume();
        return resolve(downloadToFile(new URL(res.headers.location, u).href, dest, onLog, redirects + 1, signal));
      }
      if (res.statusCode !== 200) {
        res.resume();
        return reject(new Error(`Download failed (HTTP ${res.statusCode}) from ${u.host}${u.pathname}`));
      }
      const total = Number(res.headers['content-length'] || 0);
      let done = 0; let lastPct = -10;
      const out = fs.createWriteStream(dest);
      let settled = false;
      const fail = (e) => { if (settled) return; settled = true; out.destroy(); reject(e); };
      res.on('data', (chunk) => {
        done += chunk.length;
        if (total > 0) {
          const pct = Math.floor((done / total) * 100);
          if (pct >= lastPct + 10 || pct === 100) {
            lastPct = pct;
            onLog(`  ${pct}% — ${fmtMb(done)} / ${fmtMb(total)}`);
          }
        }
      });
      res.pipe(out);
      out.on('finish', () => {
        if (settled) return;
        // A truncated transfer must never reach the extractor as a
        // "successful" download — verify against Content-Length.
        if (total > 0 && done !== total) return fail(new Error(`Download incomplete: received ${fmtMb(done)} of ${fmtMb(total)} bytes from ${u.host}.`));
        settled = true;
        out.close(() => resolve({ bytes: done, total }));
      });
      out.on('error', fail);
      res.on('error', fail);
      res.on('aborted', () => fail(new Error(`Download aborted early (${fmtMb(done)} received).`)));
    });
    req.setTimeout(120000, () => req.destroy(new Error('Download timed out — check your internet connection and try again.')));
    req.on('error', reject);
    signal?.addEventListener?.('abort', () => req.destroy(new Error('Download cancelled.')), { once: true });
  });
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/** Download with up to 3 attempts and backoff; cancellation wins immediately. */
async function downloadWithRetries(url, dest, onLog, signal = null) {
  let lastErr = null;
  for (let attempt = 1; attempt <= 3; attempt++) {
    if (signal?.aborted) throw new Error('Download cancelled.');
    try {
      const r = await downloadToFile(url, dest, onLog, 0, signal);
      if (attempt > 1) onLog(`  Download succeeded on attempt ${attempt}.`);
      return r;
    } catch (e) {
      lastErr = e;
      if (signal?.aborted || /cancelled/i.test(e?.message || '')) throw e;
      if (attempt < 3) {
        const wait = 1000 * 2 ** (attempt - 1);
        onLog(`  Download attempt ${attempt} failed (${e.message}). Retrying in ${wait / 1000}s…`);
        await sleep(wait);
      }
    }
  }
  throw lastErr;
}

/**
 * Verify a buffer against an integrity string: npm "sha512-<base64>" or
 * GitHub asset "sha256:<hex>". Throws on mismatch; no-op when absent.
 */
export function assertIntegrity(buf, integrity) {
  if (!integrity) return;
  const sha512 = /^sha512-([A-Za-z0-9+/=]+)$/.exec(String(integrity).trim());
  const sha256 = /^sha256:([0-9a-fA-F]+)$/.exec(String(integrity).trim());
  if (sha512) {
    const actual = crypto.createHash('sha512').update(buf).digest('base64');
    if (actual !== sha512[1]) throw new Error('Downloaded file failed its integrity check (sha512 mismatch) — refusing to install.');
    return;
  }
  if (sha256) {
    const actual = crypto.createHash('sha256').update(buf).digest('hex');
    if (actual.toLowerCase() !== sha256[1].toLowerCase()) throw new Error('Downloaded file failed its integrity check (sha256 mismatch) — refusing to install.');
    return;
  }
  // Unknown integrity format: verify what we can rather than silently pass.
  throw new Error('Downloaded file has an unrecognised integrity format — refusing to install.');
}

/* ------------------------------ Extractors ------------------------------ */

function makeExecutable(destAbs) {
  if (isWin()) return;
  try { fs.chmodSync(destAbs, 0o755); } catch { /* installRunner re-applies */ }
}

/** ZIP64 extra-field lookup: values in order [uncomp, comp, localOff, disk] for sentinel fields. */
function zip64Values(extra, { uncomp, comp, off }) {
  let p = 0;
  while (p + 4 <= extra.length) {
    const tag = extra.readUInt16LE(p);
    const len = extra.readUInt16LE(p + 2);
    const body = extra.subarray(p + 4, p + 4 + len);
    if (tag === 0x0001) {
      let q = 0;
      const take = () => { const v = body.readBigUInt64LE(q); q += 8; return Number(v); };
      if (uncomp === 0xffffffff && q + 8 <= body.length) uncomp = take();
      if (comp === 0xffffffff && q + 8 <= body.length) comp = take();
      if (off === 0xffffffff && q + 8 <= body.length) off = take();
      return { uncomp, comp, off };
    }
    p += 4 + len;
  }
  return { uncomp, comp, off };
}

/** Extract the first matching file from a .zip buffer (store/deflate entries, ZIP64-aware). */
export function extractZipToFile(zipBuf, matchRe, destAbs) {
  let eocd = -1;
  const min = Math.max(0, zipBuf.length - 22 - 65535);
  for (let i = zipBuf.length - 22; i >= min; i--) {
    if (zipBuf.readUInt32LE(i) === 0x06054b50) { eocd = i; break; }
  }
  if (eocd < 0) throw new Error('Downloaded archive is not a valid ZIP file.');
  const count = zipBuf.readUInt16LE(eocd + 10);
  let off = zipBuf.readUInt32LE(eocd + 16);
  for (let n = 0; n < count; n++) {
    if (off + 46 > zipBuf.length || zipBuf.readUInt32LE(off) !== 0x02014b50) throw new Error('Corrupt ZIP central directory.');
    const method = zipBuf.readUInt16LE(off + 10);
    const uncompSize = zipBuf.readUInt32LE(off + 24);
    let compSize = zipBuf.readUInt32LE(off + 20);
    const nameLen = zipBuf.readUInt16LE(off + 28);
    const extraLen = zipBuf.readUInt16LE(off + 30);
    const commentLen = zipBuf.readUInt16LE(off + 32);
    let localOff = zipBuf.readUInt32LE(off + 42);
    const name = zipBuf.subarray(off + 46, off + 46 + nameLen).toString('utf8');
    const extra = zipBuf.subarray(off + 46 + nameLen, off + 46 + nameLen + extraLen);
    off += 46 + nameLen + extraLen + commentLen;
    if (name.endsWith('/')) continue;
    const base = name.split('/').pop();
    if (!matchRe.test(base)) continue;
    ({ comp: compSize, off: localOff } = zip64Values(extra, { uncomp: uncompSize, comp: compSize, off: localOff }));
    if (localOff + 30 > zipBuf.length || zipBuf.readUInt32LE(localOff) !== 0x04034b50) throw new Error('Corrupt ZIP entry header.');
    const lNameLen = zipBuf.readUInt16LE(localOff + 26);
    const lExtraLen = zipBuf.readUInt16LE(localOff + 28);
    const dataStart = localOff + 30 + lNameLen + lExtraLen;
    const comp = zipBuf.subarray(dataStart, dataStart + compSize);
    let data;
    if (method === 0) data = Buffer.from(comp);
    else if (method === 8) data = zlib.inflateRawSync(comp);
    else throw new Error(`Unsupported ZIP compression method ${method}.`);
    fs.mkdirSync(path.dirname(destAbs), { recursive: true });
    fs.writeFileSync(destAbs, data);
    makeExecutable(destAbs);
    return { name, bytes: data.length };
  }
  throw new Error('Expected executable was not found inside the downloaded ZIP.');
}

/** Extract the first matching file from a .tar.gz buffer (ustar/GNU longname/PAX path, base-256 sizes). */
export function extractTarGzToFile(tgzBuf, matchRe, destAbs) {
  let tar;
  try { tar = zlib.gunzipSync(tgzBuf); } catch { throw new Error('Downloaded archive is not a valid .tar.gz file.'); }
  let off = 0; let pendingName = '';
  const field = (buf, start, len) => {
    const slice = buf.subarray(start, start + len);
    const z = slice.indexOf(0);
    return slice.subarray(0, z >= 0 ? z : len).toString('utf8').trim();
  };
  const parseSize = (header) => {
    if (header[124] & 0x80) { // GNU base-256 binary size
      let v = BigInt(header[124] & 0x7f);
      for (let i = 125; i < 136; i++) v = (v << 8n) | BigInt(header[i]);
      return Number(v);
    }
    return parseInt(field(header, 124, 12) || '0', 8) || 0;
  };
  while (off + 512 <= tar.length) {
    const header = tar.subarray(off, off + 512);
    if (header.every((b) => b === 0)) break;
    let name = field(header, 0, 100);
    const prefix = field(header, 345, 155);
    if (prefix) name = `${prefix}/${name}`;
    const size = parseSize(header);
    const type = String.fromCharCode(header[156] || 48);
    const dataStart = off + 512;
    const next = dataStart + Math.ceil(size / 512) * 512;
    if (type === 'L') {
      pendingName = tar.subarray(dataStart, dataStart + size).toString('utf8').replace(/\0+$/g, '');
      off = next; continue;
    }
    if (type === 'x') {
      // PAX extended header: "<len> path=<name>\n" records override the name.
      const body = tar.subarray(dataStart, dataStart + size).toString('utf8');
      const m = /(?:^|\n)\d+ path=([^\n]+)/.exec(body) || /^\d+ path=([^\n]+)/.exec(body);
      if (m) pendingName = m[1].trim();
      off = next; continue;
    }
    if (type === 'g' || type === 'K') { off = next; continue; }
    if (type === '0' || type === '\0' || type === '7') {
      const entryName = pendingName || name; pendingName = '';
      const base = entryName.split('/').pop();
      if (matchRe.test(base)) {
        const data = Buffer.from(tar.subarray(dataStart, dataStart + size));
        fs.mkdirSync(path.dirname(destAbs), { recursive: true });
        fs.writeFileSync(destAbs, data);
        makeExecutable(destAbs);
        return { name: entryName, bytes: data.length };
      }
    }
    off = next;
  }
  throw new Error('Expected executable was not found inside the downloaded archive.');
}

/* --------------------------- Binary verification --------------------------- */

/**
 * Strict probe: the binary counts as working only when `--version` exits 0
 * AND prints something. Wrong-arch (ENOEXEC), Gatekeeper kills, timeouts
 * and empty output are all failures — never false-green.
 */
export function probeBinaryVersion(file) {
  return new Promise((resolve) => {
    try {
      execFile(file, ['--version'], { timeout: 15000, windowsHide: true, env: { ...process.env, PATH: augmentedPath() } }, (err, stdout, stderr) => {
        const out = `${stdout || ''}${stderr || ''}`.trim().split(/\r?\n/)[0]?.trim() || null;
        if (err) {
          const why = err.killed ? 'timed out running --version' : (err.code ? `${err.code}: ${err.message}` : err.message);
          return resolve({ ok: false, error: why, version: out });
        }
        if (!out) return resolve({ ok: false, error: 'produced no --version output', version: null });
        resolve({ ok: true, version: out });
      });
    } catch (e) {
      // execFile throws synchronously for ENOEXEC (wrong-arch/corrupt binary).
      resolve({ ok: false, error: `${e.code || 'spawn'}: ${e.message}`, version: null });
    }
  });
}

function execFileAny(file, args, timeoutMs) {
  return new Promise((resolve) => {
    try {
      execFile(file, args, { timeout: timeoutMs, windowsHide: true }, (err) => resolve(!err));
    } catch { resolve(false); }
  });
}

/** Best-effort: downloaded binaries must not carry the quarantine flag (Gatekeeper). */
async function stripQuarantine(file) {
  if (!isMac()) return;
  await execFileAny('/usr/bin/xattr', ['-d', 'com.apple.quarantine', file], 15000);
}

/** Best-effort ad-hoc re-sign, for arm64 binaries whose vendor signature Gatekeeper rejects. */
async function adHocSign(file) {
  if (!isMac()) return;
  await execFileAny('/usr/bin/codesign', ['--force', '--sign', '-', file], 60000);
}

/**
 * Prove an installed binary actually runs. On macOS, one quarantine-strip +
 * ad-hoc-sign retry is attempted before declaring failure.
 */
async function verifyInstalled(file, label, onLog) {
  let ver = await probeBinaryVersion(file);
  if (ver.ok) return ver;
  if (isMac()) {
    onLog(`  ${label} did not run yet (${ver.error}) — trying quarantine strip + ad-hoc signature…`);
    await stripQuarantine(file);
    await adHocSign(file);
    ver = await probeBinaryVersion(file);
    if (ver.ok) return ver;
  }
  throw new Error(`${label} was downloaded but cannot be run (${ver.error}). It was not installed — please retry, or install ${label} manually and re-check in Doctor.`);
}

/** Atomically move the verified staging file over the destination (Windows-safe). */
async function replaceIntoPlace(stage, dest) {
  try {
    await fsp.rename(stage, dest);
    return;
  } catch { /* dest may exist on Windows — fall through to backup dance */ }
  const backup = `${dest}.old-${Date.now()}`;
  try {
    await fsp.rename(dest, backup);
  } catch { /* no existing dest */ }
  try {
    await fsp.rename(stage, dest);
  } catch (e) {
    try { await fsp.rename(backup, dest); } catch { /* original already gone */ }
    throw e;
  }
  await fsp.rm(backup, { force: true }).catch(() => {});
}

/* ------------------------------ Install core ------------------------------ */

/**
 * Download → verify → extract to staging → chmod/quarantine → --version
 * probe → atomic rename into place. Throws on any failure (old binary kept).
 */
async function installBinaryFromArchive({ id, label, url, kind, binRe, integrity = null, onLog = () => {}, signal = null }) {
  const binDir = managedBinDir();
  const tmpDir = path.join(managedToolsRoot(), '.tmp');
  await fsp.mkdir(binDir, { recursive: true });
  await fsp.mkdir(tmpDir, { recursive: true });

  const archiveName = `${id}-${Date.now()}.${kind === 'zip' ? 'zip' : 'tgz'}`;
  const tmpFile = path.join(tmpDir, archiveName);
  const ext = isWin() ? '.exe' : '';
  const dest = path.join(binDir, `${id}${ext}`);
  const stage = path.join(binDir, `.${id}.tmp-${process.pid}-${Date.now()}${ext}`);

  onLog(`Downloading ${label} for ${PLATFORM_LABEL()}…`);
  onLog(`  Source: ${url}`);
  try {
    await downloadWithRetries(url, tmpFile, onLog, signal);
    const buf = await fsp.readFile(tmpFile);
    assertIntegrity(buf, integrity);
    onLog(`Extracting ${label}…`);
    const out = kind === 'zip'
      ? extractZipToFile(buf, binRe, stage)
      : extractTarGzToFile(buf, binRe, stage);
    if (!isWin()) await fsp.chmod(stage, 0o755);
    await stripQuarantine(stage);
    const ver = await verifyInstalled(stage, label, onLog);
    await replaceIntoPlace(stage, dest);
    await stripQuarantine(dest);
    const stat = await fsp.stat(dest);
    onLog(`Installed ${path.basename(dest)} (${fmtMb(stat.size)}) → ${binDir}`);
    onLog(ver.version ? `✓ ${label} ${ver.version}` : `✓ ${label} ready`);
    return { ok: true, path: dest, version: ver.version || null, bytes: out.bytes };
  } finally {
    await fsp.rm(tmpFile, { force: true }).catch(() => {});
    await fsp.rm(stage, { force: true }).catch(() => {});
  }
}

/** Download, extract and verify one runner CLI into the managed tools folder. */
export async function installRunner(id, { onLog = () => {}, signal = null } = {}) {
  const spec = specFor(id);
  if (!spec) throw new Error(`No standalone ${id} build is available for ${PLATFORM_LABEL()}.`);

  let url = spec.url;
  let integrity = null;
  if (spec.metaUrl) {
    onLog(`Looking up the latest ${spec.label} build for ${PLATFORM_LABEL()}…`);
    const meta = await getJson(spec.metaUrl, signal);
    url = meta?.dist?.tarball;
    integrity = meta?.dist?.integrity || null;
    if (!url) throw new Error(`Could not find a ${spec.label} download for ${PLATFORM_LABEL()}.`);
  }

  return installBinaryFromArchive({
    id, label: spec.label, url, kind: spec.kind, binRe: spec.binRe,
    integrity, onLog, signal,
  });
}

/* ----------------------- Managed Python venv (.venv) ----------------------- */

/**
 * Python dependencies (Manim) install into ONE app-managed venv at
 * <toolchain>/venv — never `pip install --user` into the system Python
 * (which breaks on externally-managed Homebrew/python.org installs, lands
 * scripts off-PATH, and differs per machine). Same flow on macOS/Windows:
 * create venv with the first found Python 3 → pip install inside it →
 * strict --version proof before reporting success.
 */
export function managedVenvDir() {
  return path.join(managedToolsRoot(), 'venv');
}

export function venvBinDir(venvDir = managedVenvDir()) {
  return path.join(venvDir, isWin() ? 'Scripts' : 'bin');
}

export function venvPythonPath(venvDir = managedVenvDir()) {
  return path.join(venvBinDir(venvDir), isWin() ? 'python.exe' : 'python');
}

export function manimInstallPreview() {
  if (!findPython()) {
    return { installable: false, reason: 'Install Python 3 first (Doctor → Python 3 → Install), then install Manim.' };
  }
  return {
    installable: true,
    preview: `Create the app-managed Python venv (.venv) and install Manim into ${managedVenvDir()} — your system Python stays untouched`,
  };
}

/** Run a command streaming trimmed output lines to onLog; reject on non-zero exit. */
function runLogged(file, args, { onLog = () => {}, signal = null } = {}) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(new Error('Install cancelled.'));
    const child = spawn(file, args, { windowsHide: true, env: { ...process.env, PATH: augmentedPath() } });
    const tail = [];
    const onAbort = () => { try { child.kill('SIGTERM'); } catch { /* gone */ } };
    signal?.addEventListener?.('abort', onAbort, { once: true });
    const finish = (fn, v) => { signal?.removeEventListener?.('abort', onAbort); fn(v); };
    const seen = (chunk) => {
      for (const line of String(chunk).replace(/\r\n?/g, '\n').split('\n')) {
        const l = line.trim();
        if (!l) continue;
        tail.push(l.slice(0, 300));
        if (tail.length > 12) tail.shift();
        onLog(l.slice(0, 600));
      }
    };
    child.stdout?.on('data', seen);
    child.stderr?.on('data', seen);
    child.on('error', (e) => finish(reject, e));
    child.on('close', (code) => {
      if (signal?.aborted) return finish(reject, new Error('Install cancelled.'));
      if (code === 0) return finish(resolve);
      finish(reject, new Error(tail.slice(-3).join(' | ') || `exited with code ${code}`));
    });
  });
}

function probeManimBin(manimBin) {
  return new Promise((resolve) => {
    try {
      execFile(manimBin, ['--version'], { timeout: 60000, windowsHide: true, env: { ...process.env, PATH: augmentedPath() } }, (err, stdout, stderr) => {
        const out = `${stdout || ''}${stderr || ''}`.trim().split(/\r?\n/)[0]?.trim() || null;
        resolve({ ok: !err && Boolean(out), version: out, error: err ? (err.killed ? 'timed out running --version' : err.message) : 'produced no --version output' });
      });
    } catch (e) {
      resolve({ ok: false, version: null, error: `${e.code || 'spawn'}: ${e.message}` });
    }
  });
}

function probeVenvManim(venvPy) {
  return new Promise((resolve) => {
    try {
      execFile(venvPy, ['-m', 'manim', '--version'], { timeout: 30000, windowsHide: true, env: { ...process.env, PATH: augmentedPath() } }, (err, stdout, stderr) => {
        const out = `${stdout || ''}${stderr || ''}`.trim().split(/\r?\n/)[0]?.trim() || null;
        resolve({ ok: !err && Boolean(out), version: out, error: err ? err.message : 'produced no --version output' });
      });
    } catch (e) {
      resolve({ ok: false, version: null, error: `${e.code || 'spawn'}: ${e.message}` });
    }
  });
}

/**
 * Create/reuse the app venv and install Manim into it, then prove
 * `manim --version` runs before reporting success. Throws on any failure
 * so Doctor can never show a false-green Manim.
 */
export async function installManim({ onLog = () => {}, signal = null } = {}) {
  const py = findPython();
  if (!py) throw new Error('Python 3 was not found. Install it from Doctor → Python 3 → Install, then install Manim again.');
  const venvDir = managedVenvDir();
  const venvPy = venvPythonPath(venvDir);

  if (!fs.existsSync(venvPy)) {
    onLog(`No app venv yet — creating ${venvDir} with ${path.basename(py.file)}…`);
    await fsp.mkdir(managedToolsRoot(), { recursive: true });
    try {
      await runLogged(py.file, [...py.args, '-m', 'venv', venvDir], { onLog, signal });
    } catch (e) {
      throw new Error(`Could not create the app virtual environment (${e.message}). On Debian/Ubuntu install python3-venv first (sudo apt install python3-venv), or reinstall Python 3, then retry Doctor → Manim → Install.`);
    }
    if (!fs.existsSync(venvPy)) throw new Error(`Virtual environment creation finished but ${venvPy} is missing — please retry Doctor → Manim → Install.`);
  } else {
    onLog(`Using existing app venv at ${venvDir}…`);
  }

  try {
    onLog('Updating pip inside the venv…');
    await runLogged(venvPy, ['-m', 'pip', 'install', '--upgrade', 'pip', '--disable-pip-version-check'], { onLog, signal });
  } catch {
    onLog('  pip upgrade skipped (continuing with the bundled pip).');
  }

  onLog('Installing Manim into the app venv (first time can take a few minutes)…');
  // importlib-metadata is explicit: Manim imports it on Python < 3.10 but
  // does not always pull it in, which left a freshly installed manim that
  // crashed on --version (seen with CLT Python 3.9 on macOS).
  await runLogged(venvPy, ['-m', 'pip', 'install', '--disable-pip-version-check', 'manim', 'importlib-metadata'], { onLog, signal });

  const manimBin = path.join(venvBinDir(venvDir), isWin() ? 'manim.exe' : 'manim');
  // Manim's first import can take well over the generic 15s probe timeout on
  // a cold machine — verify with a generous, manim-specific probe.
  let ver = fs.existsSync(manimBin) ? await probeManimBin(manimBin) : await probeVenvManim(venvPy);
  if (!ver.ok) {
    const alt = await probeVenvManim(venvPy);
    if (alt.ok) ver = alt;
  }
  if (!ver.ok) {
    throw new Error(`Manim was installed into ${venvDir} but cannot be run (${ver.error}). Retry Doctor → Manim → Install, or run manually: "${venvPy}" -m pip install manim`);
  }
  onLog(`✓ Manim ${ver.version} ready in the app venv (${venvDir})`);
  return { ok: true, path: manimBin, version: ver.version, venv: venvDir };
}

/**
 * Install Tectonic (single-file XeTeX) as the managed XeLaTeX fallback —
 * no Homebrew, winget or admin rights needed. Latest release asset is
 * resolved from the GitHub API (asset digests verified when published).
 */
export async function installTectonic({ onLog = () => {}, signal = null } = {}) {
  const suffix = tectonicAssetSuffix();
  if (!suffix) throw new Error(`No standalone Tectonic build is available for ${PLATFORM_LABEL()}.`);
  onLog(`Looking up the latest Tectonic build for ${PLATFORM_LABEL()}…`);
  const release = await getJson('https://api.github.com/repos/tectonic-typesetting/tectonic/releases/latest', signal);
  const asset = (release?.assets || []).find((a) => String(a?.name || '').endsWith(suffix));
  if (!asset?.browser_download_url) throw new Error(`Could not find a Tectonic download for ${PLATFORM_LABEL()}.`);
  return installBinaryFromArchive({
    id: 'tectonic',
    label: 'Tectonic (XeLaTeX)',
    url: asset.browser_download_url,
    kind: suffix.endsWith('.zip') ? 'zip' : 'targz',
    binRe: /^tectonic(\.exe)?$/i,
    integrity: asset.digest || null,
    onLog, signal,
  });
}
