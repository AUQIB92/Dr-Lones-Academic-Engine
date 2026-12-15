import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const require = createRequire(import.meta.url);
const core = require('../desktop/lib/core.cjs');

function tmpDir() {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'ae-desktop-'));
}

test('pickPort returns the preferred port when free', async () => {
  const { port, preferred } = await core.pickPort(0);
  assert.ok(port > 0);
  assert.equal(preferred, false);
});

test('scaffoldWorkspace creates the spine and never overwrites', () => {
  const dir = tmpDir();
  const created = core.scaffoldWorkspace(dir);
  assert.ok(created.includes('syllabi/'));
  assert.ok(fs.existsSync(path.join(dir, 'Slides')));
  assert.ok(fs.existsSync(path.join(dir, 'Preambles', 'header.tex')));
  assert.ok(core.looksLikeWorkspace(dir));

  const header = path.join(dir, 'Preambles', 'header.tex');
  fs.writeFileSync(header, '% customised by instructor\n');
  const again = core.scaffoldWorkspace(dir);
  assert.equal(again.length, 0);
  assert.match(fs.readFileSync(header, 'utf8'), /customised/);
});

test('looksLikeWorkspace is false for empty/unrelated folders', () => {
  const dir = tmpDir();
  assert.equal(core.looksLikeWorkspace(dir), false);
  assert.equal(core.looksLikeWorkspace(''), false);
  assert.equal(core.looksLikeWorkspace(null), false);
});

test('isScaffoldPreamble only replaces missing/placeholder preambles', () => {
  assert.equal(core.isScaffoldPreamble(''), true);
  assert.equal(core.isScaffoldPreamble('% Academic Engine — shared Beamer preamble (auto-created for new workspaces)\n...'), true);
  assert.equal(core.isScaffoldPreamble('% Preambles/header.tex — shared LaTeX/Beamer preamble for this project\n\\definecolor{primary-blue}{HTML}{012169}'), false);
});

test('settings round-trip survives a restart', () => {
  const file = path.join(tmpDir(), 'settings.json');
  core.writeSettings(file, { workspace: '/tmp/courses', theme: 'dark' });
  assert.deepEqual(core.readSettings(file), { workspace: '/tmp/courses', theme: 'dark' });
  assert.deepEqual(core.readSettings(file + '.missing'), {});
});
