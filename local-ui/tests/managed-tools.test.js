import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import zlib from 'node:zlib';
import crypto from 'node:crypto';
import { extractZipToFile, extractTarGzToFile, runnerInstallPreview, managedBinDir, managedVenvDir, venvBinDir, venvPythonPath, manimInstallPreview, assertIntegrity, probeBinaryVersion, tectonicInstallPreview } from '../server/managed-tools.js';
import { getToolPlans, installPlanFor } from '../server/toolchain.js';
import { augmentedPath, managedToolBinDir, managedVenvBinDir } from '../server/runners/base.js';

function storedZip(name, data) {
  const nameBuf = Buffer.from(name);
  const local = Buffer.alloc(30 + nameBuf.length);
  local.writeUInt32LE(0x04034b50, 0);
  local.writeUInt16LE(20, 4);
  local.writeUInt16LE(0, 6);
  local.writeUInt16LE(0, 8);
  local.writeUInt32LE(0, 14);
  local.writeUInt32LE(data.length, 18);
  local.writeUInt32LE(data.length, 22);
  local.writeUInt16LE(nameBuf.length, 26);
  local.writeUInt16LE(0, 28);
  nameBuf.copy(local, 30);
  const central = Buffer.alloc(46 + nameBuf.length);
  central.writeUInt32LE(0x02014b50, 0);
  central.writeUInt16LE(20, 4);
  central.writeUInt16LE(20, 6);
  central.writeUInt16LE(0, 8);
  central.writeUInt16LE(0, 10);
  central.writeUInt32LE(0, 16);
  central.writeUInt32LE(data.length, 20);
  central.writeUInt32LE(data.length, 24);
  central.writeUInt16LE(nameBuf.length, 28);
  central.writeUInt16LE(0, 30);
  central.writeUInt16LE(0, 32);
  central.writeUInt16LE(0, 34);
  central.writeUInt32LE(0, 42);
  nameBuf.copy(central, 46);
  const eocd = Buffer.alloc(22);
  eocd.writeUInt32LE(0x06054b50, 0);
  eocd.writeUInt16LE(1, 8);
  eocd.writeUInt16LE(1, 10);
  eocd.writeUInt32LE(central.length, 12);
  eocd.writeUInt32LE(local.length + data.length, 16);
  return Buffer.concat([local, data, central, eocd]);
}

function tarFile(name, data) {
  const header = Buffer.alloc(512);
  header.write(name, 0, 100, 'utf8');
  header.write('0000755\0', 100, 8, 'utf8');
  header.write('0000000\0', 108, 8, 'utf8');
  header.write('0000000\0', 116, 8, 'utf8');
  header.write(data.length.toString(8).padStart(11, '0') + '\0', 124, 12, 'utf8');
  header.write('00000000000\0', 136, 12, 'utf8');
  header[156] = 48;
  header.write('ustar\0', 257, 6, 'utf8');
  const pad = Buffer.alloc((512 - (data.length % 512)) % 512);
  return Buffer.concat([header, data, pad]);
}

test('managed archives: zip and tar.gz extract the expected platform binary', async () => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'ae-managed-'));
  try {
    const z = storedZip('nested/opencode.exe', Buffer.from('fake-exe-bytes'));
    const zDest = path.join(root, 'opencode.exe');
    const zOut = extractZipToFile(z, /^opencode(\.exe)?$/i, zDest);
    assert.equal(zOut.bytes, 14);
    assert.equal(await fs.readFile(zDest, 'utf8'), 'fake-exe-bytes');

    const tgz = zlib.gzipSync(Buffer.concat([
      tarFile('package/claude.exe', Buffer.from('claude-bytes')),
      Buffer.alloc(1024),
    ]));
    const cDest = path.join(root, 'claude.exe');
    const cOut = extractTarGzToFile(tgz, /^claude(\.exe)?$/i, cDest);
    assert.equal(cOut.name, 'package/claude.exe');
    assert.equal(await fs.readFile(cDest, 'utf8'), 'claude-bytes');

    const codexTgz = zlib.gzipSync(Buffer.concat([tarFile('codex-x86_64-pc-windows-msvc.exe', Buffer.from('codex-bytes')), Buffer.alloc(1024)]));
    const xDest = path.join(root, 'codex.exe');
    extractTarGzToFile(codexTgz, /^codex(?:[-_][^.]*)?(?:\.exe)?$/i, xDest);
    assert.equal(await fs.readFile(xDest, 'utf8'), 'codex-bytes');

    await assert.rejects(async () => extractZipToFile(Buffer.from('not a zip'), /x/, path.join(root, 'x')), /valid ZIP/);
    await assert.rejects(async () => extractTarGzToFile(z, /x/, path.join(root, 'x')), /valid \.tar\.gz/);
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});

test('runner CLIs are installable as self-contained managed binaries (no npm needed)', () => {
  for (const id of ['claude', 'codex', 'opencode']) {
    const preview = runnerInstallPreview(id);
    assert.equal(preview.installable, true, id);
    assert.match(preview.preview, /app tools folder/);
    assert.match(preview.preview, /Download/);
    const plan = installPlanFor(id);
    assert.equal(plan.installable, true);
    assert.equal(typeof plan._run, 'function');
    assert.equal(plan._command, null);
  }
  const pub = getToolPlans();
  assert.ok(pub.every((p) => !('_run' in p) && !('_command' in p)));
});

function storedZip64(name, data) {
  // Central compSize = 0xFFFFFFFF sentinel; real sizes in ZIP64 extra (0x0001): [uncomp, comp].
  const nameBuf = Buffer.from(name);
  const local = Buffer.alloc(30 + nameBuf.length);
  local.writeUInt32LE(0x04034b50, 0);
  local.writeUInt16LE(20, 4);
  local.writeUInt16LE(0, 8);
  local.writeUInt32LE(data.length, 18);
  local.writeUInt32LE(data.length, 22);
  local.writeUInt16LE(nameBuf.length, 26);
  nameBuf.copy(local, 30);
  const extra = Buffer.alloc(4 + 16);
  extra.writeUInt16LE(0x0001, 0);
  extra.writeUInt16LE(16, 2);
  extra.writeBigUInt64LE(BigInt(data.length), 4);
  extra.writeBigUInt64LE(BigInt(data.length), 12);
  const central = Buffer.alloc(46 + nameBuf.length + extra.length);
  central.writeUInt32LE(0x02014b50, 0);
  central.writeUInt16LE(20, 4);
  central.writeUInt16LE(20, 6);
  central.writeUInt16LE(0, 10);
  central.writeUInt32LE(data.length, 16);
  central.writeUInt32LE(0xffffffff, 20);
  central.writeUInt16LE(nameBuf.length, 28);
  central.writeUInt16LE(extra.length, 30);
  nameBuf.copy(central, 46);
  extra.copy(central, 46 + nameBuf.length);
  const eocd = Buffer.alloc(22);
  eocd.writeUInt32LE(0x06054b50, 0);
  eocd.writeUInt16LE(1, 8);
  eocd.writeUInt16LE(1, 10);
  eocd.writeUInt32LE(central.length, 12);
  eocd.writeUInt32LE(local.length + data.length, 16);
  return Buffer.concat([local, data, central, eocd]);
}

function paxPathTar(pathValue, data) {
  // PAX record: "<len> path=<value>\n" — len includes the digits+space itself.
  let rec = ` path=${pathValue}\n`;
  let len = rec.length + 2;
  while (String(len).length + rec.length !== len) len = String(len).length + rec.length;
  const record = Buffer.from(`${len}${rec}`);
  const xHeader = Buffer.alloc(512);
  xHeader.write('pax_header', 0, 100, 'utf8');
  xHeader.write('0000644\0', 100, 8, 'utf8');
  xHeader.write(record.length.toString(8).padStart(11, '0') + '\0', 124, 12, 'utf8');
  xHeader[156] = 120; // 'x'
  const xPad = Buffer.alloc((512 - (record.length % 512)) % 512);
  const fileHeader = Buffer.alloc(512);
  fileHeader.write('short-name', 0, 100, 'utf8');
  fileHeader.write(data.length.toString(8).padStart(11, '0') + '\0', 124, 12, 'utf8');
  fileHeader[156] = 48;
  const fPad = Buffer.alloc((512 - (data.length % 512)) % 512);
  return Buffer.concat([xHeader, record, xPad, fileHeader, data, fPad, Buffer.alloc(1024)]);
}

test('managed archives: zip64 sizes, pax path override, POSIX exec bit', async () => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'ae-managed2-'));
  try {
    const zDest = path.join(root, 'opencode.exe');
    extractZipToFile(storedZip64('opencode.exe', Buffer.from('zip64-bytes')), /^opencode(\.exe)?$/i, zDest);
    assert.equal(await fs.readFile(zDest, 'utf8'), 'zip64-bytes');

    const tDest = path.join(root, 'claude.exe');
    const out = extractTarGzToFile(zlib.gzipSync(paxPathTar('package/claude.exe', Buffer.from('pax-bytes'))), /^claude(\.exe)?$/i, tDest);
    assert.equal(out.name, 'package/claude.exe');
    assert.equal(await fs.readFile(tDest, 'utf8'), 'pax-bytes');

    if (process.platform !== 'win32') {
      for (const f of [zDest, tDest]) {
        const st = await fs.stat(f);
        assert.notEqual(st.mode & 0o111, 0, `${f} must be executable after extraction`);
      }
    }
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});

test('integrity verification accepts matching sha512/sha256 and rejects mismatches', () => {
  const buf = Buffer.from('payload-bytes');
  const sha512 = `sha512-${crypto.createHash('sha512').update(buf).digest('base64')}`;
  const sha256 = `sha256:${crypto.createHash('sha256').update(buf).digest('hex')}`;
  assert.doesNotThrow(() => assertIntegrity(buf, sha512));
  assert.doesNotThrow(() => assertIntegrity(buf, sha256));
  assert.doesNotThrow(() => assertIntegrity(buf, null));
  assert.throws(() => assertIntegrity(buf, 'sha512-AAAA'), /integrity check/);
  assert.throws(() => assertIntegrity(buf, 'sha256:00'), /integrity check/);
  assert.throws(() => assertIntegrity(buf, 'md5-zzz'), /unrecognised integrity/);
});

test('binary probe is strict: runnable binary passes, text file fails', async () => {
  const ok = await probeBinaryVersion(process.execPath);
  assert.equal(ok.ok, true);
  assert.match(ok.version, /^v\d/);
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'ae-probe-'));
  try {
    const fake = path.join(root, 'fakebin');
    await fs.writeFile(fake, 'not a binary');
    if (process.platform !== 'win32') await fs.chmod(fake, 0o755);
    const bad = await probeBinaryVersion(fake);
    assert.equal(bad.ok, false);
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});

test('tectonic (managed XeLaTeX) is installable on supported platforms; xelatex plan uses it on macOS', () => {
  const supported = [
    ['darwin', 'arm64'], ['darwin', 'x64'], ['win32', 'x64'], ['linux', 'x64'], ['linux', 'arm64'],
  ].some(([p, a]) => p === process.platform && a === process.arch);
  const preview = tectonicInstallPreview();
  assert.equal(preview.installable, supported);
  if (supported) assert.match(preview.preview, /Tectonic/);
  if (process.platform === 'darwin') {
    const plan = installPlanFor('xelatex');
    assert.equal(plan.installable, true);
    assert.equal(typeof plan._run, 'function', 'macOS XeLaTeX must not depend on Homebrew');
  }
});

test('augmentedPath puts the managed tools bin first and respects STUDIO_DATA_DIR', () => {
  const prev = process.env.STUDIO_DATA_DIR;
  const tmp = path.join(os.tmpdir(), 'ae-managed-path-test');
  process.env.STUDIO_DATA_DIR = tmp;
  try {
    assert.equal(managedToolBinDir(), path.join(tmp, 'toolchain', 'bin'));
    assert.equal(managedBinDir(), path.join(tmp, 'toolchain', 'bin'));
    const entries = augmentedPath({ PATH: '', STUDIO_DATA_DIR: tmp }).split(path.delimiter);
    assert.equal(entries[0], path.join(tmp, 'toolchain', 'bin'));
    // App .venv bin rides on PATH right behind managed bin (manim/python resolve).
    assert.equal(entries[1], managedVenvBinDir({ STUDIO_DATA_DIR: tmp }));
  } finally {
    if (prev === undefined) delete process.env.STUDIO_DATA_DIR; else process.env.STUDIO_DATA_DIR = prev;
  }
});

test('managed .venv paths and manim install plan (no pip --user into system Python)', () => {
  const prev = process.env.STUDIO_DATA_DIR;
  const tmp = path.join(os.tmpdir(), 'ae-venv-test');
  process.env.STUDIO_DATA_DIR = tmp;
  try {
    const venv = path.join(tmp, 'toolchain', 'venv');
    assert.equal(managedVenvDir(), venv);
    const scripts = process.platform === 'win32' ? 'Scripts' : 'bin';
    assert.equal(venvBinDir(venv), path.join(venv, scripts));
    assert.equal(venvPythonPath(venv), path.join(venv, scripts, process.platform === 'win32' ? 'python.exe' : 'python'));

    // Doctor plan for manim is a managed venv install, never a spawned
    // system-pip command: _run present, no --user anywhere in the preview.
    const plan = installPlanFor('manim');
    assert.ok(plan, 'manim plan exists');
    assert.equal(typeof plan._run, 'function', 'manim must install via the managed venv runner');
    assert.equal(plan._command, null);
    assert.doesNotMatch(plan.preview || '', /--user/);
    assert.match(plan.preview || '', /venv|\.venv/);
    const preview = manimInstallPreview();
    if (preview.installable) assert.match(preview.preview, /venv/);
  } finally {
    if (prev === undefined) delete process.env.STUDIO_DATA_DIR; else process.env.STUDIO_DATA_DIR = prev;
  }
});
