import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { collectCommonCartridge } from '../server/common-cartridge.js';

async function tmpRepo() {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'local-ui-cc-'));
  for (const d of ['syllabi', 'Slides/CSX', 'Notes/CSX', 'Assignments/CSX', 'master_supporting_docs', 'docs', 'Courses/CSX']) {
    await fs.mkdir(path.join(root, d), { recursive: true });
  }
  return root;
}

test('collectCommonCartridge builds manifest + lecture page, keys excluded', async () => {
  const root = await tmpRepo();
  try {
    await fs.writeFile(path.join(root, 'Slides/CSX/01-intro.tex'), '\\documentclass{beamer}');
    await fs.writeFile(path.join(root, 'Slides/CSX/01-intro.pdf'), '%PDF-fake-slides');
    await fs.writeFile(path.join(root, 'Notes/CSX/01-intro-notes.tex'), 'notes');
    await fs.writeFile(path.join(root, 'Notes/CSX/01-intro-notes.pdf'), '%PDF-fake-notes');
    await fs.writeFile(path.join(root, 'Assignments/CSX/01-intro-assignment.tex'), 'student sheet');
    await fs.writeFile(path.join(root, 'Assignments/CSX/01-intro-assignment.pdf'), '%PDF-fake-asg');
    await fs.writeFile(path.join(root, 'Assignments/CSX/01-intro-solutions.tex'), 'SECRET KEY');
    await fs.writeFile(path.join(root, 'Assignments/CSX/01-intro-solutions.pdf'), '%PDF-secret');

    const out = await collectCommonCartridge(root, 'CSX');
    assert.equal(out.filename, 'CSX-common-cartridge.zip');
    assert.equal(out.files, 3);
    assert.equal(out.lectures, 1);
    assert.ok(out.privateExcluded >= 1);

    const zipPath = path.join(root, 'cc.zip');
    await fs.writeFile(zipPath, out.buffer);
    let listing = '';
    try { listing = execFileSync('unzip', ['-l', zipPath], { encoding: 'utf8' }); } catch { /* structural asserts below remain */ }
    if (listing) {
      assert.match(listing, /imsmanifest\.xml/);
      assert.match(listing, /files\/01-intro\.html/);
      assert.match(listing, /slides\/CSX\/01-intro\.pdf/);
      assert.doesNotMatch(listing, /solutions/);
    }
    const manifest = execFileSync('unzip', ['-p', zipPath, 'imsmanifest.xml'], { encoding: 'utf8' });
    assert.match(manifest, /IMS Common Cartridge/);
    assert.match(manifest, /<file href="files\/01-intro\.html"\/>/);
    assert.match(manifest, /identifierref="res-1"/);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('collectCommonCartridge rejects an empty course', async () => {
  const root = await tmpRepo();
  try {
    await assert.rejects(() => collectCommonCartridge(root, 'CSX'), /No student files to export/);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});
