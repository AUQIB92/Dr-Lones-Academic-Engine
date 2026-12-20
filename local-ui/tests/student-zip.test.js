import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { buildZip, collectStudentZip, crc32 } from '../server/student-zip.js';

async function tmpRepo() {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'local-ui-zip-'));
  for (const d of ['syllabi', 'Slides/CSX', 'Notes/CSX', 'Assignments/CSX', 'master_supporting_docs', 'docs', 'Courses/CSX']) {
    await fs.mkdir(path.join(root, d), { recursive: true });
  }
  return root;
}

test('crc32 matches known vector', () => {
  assert.equal(crc32(Buffer.from('123456789')), 0xcbf43926);
});

test('collectStudentZip packs student PDFs only (keys excluded), zip lists correctly', async () => {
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

    const out = await collectStudentZip(root, 'CSX');
    assert.equal(out.filename, 'CSX-student-pack.zip');
    assert.equal(out.files, 3);
    assert.ok(out.privateExcluded >= 1);
    assert.equal(out.buffer.subarray(0, 4).toString('latin1'), 'PK\x03\x04');

    const zipPath = path.join(root, 'pack.zip');
    await fs.writeFile(zipPath, out.buffer);
    let listing = '';
    try {
      listing = execFileSync('unzip', ['-l', zipPath], { encoding: 'utf8' });
    } catch { /* unzip unavailable: structural assert below still validates */ }
    if (listing) {
      assert.match(listing, /README\.txt/);
      assert.match(listing, /slides\/CSX\/01-intro\.pdf/);
      assert.match(listing, /notes\/CSX\/01-intro-notes\.pdf/);
      assert.match(listing, /assignments\/CSX\/01-intro-assignment\.pdf/);
      assert.doesNotMatch(listing, /solutions/);
    }
    // End-of-central-directory record present at the tail.
    assert.equal(out.buffer.subarray(-22, -18).toString('latin1'), 'PK\x05\x06');
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('collectStudentZip with lecture filter packs only that lecture', async () => {
  const root = await tmpRepo();
  try {
    for (const [n, slug] of [['01', 'intro'], ['02', 'scheduling']]) {
      await fs.mkdir(path.join(root, `Slides/CSX`), { recursive: true });
      await fs.writeFile(path.join(root, `Slides/CSX/${n}-${slug}.tex`), '\\documentclass{beamer}');
      await fs.writeFile(path.join(root, `Slides/CSX/${n}-${slug}.pdf`), `%PDF-${n}`);
    }
    const out = await collectStudentZip(root, 'CSX', { lecture: '02' });
    assert.equal(out.files, 1);
    assert.equal(out.filename, 'CSX-02-scheduling-pack.zip');
    const zipPath = path.join(root, 'lec.zip');
    await fs.writeFile(zipPath, out.buffer);
    let listing = '';
    try { listing = execFileSync('unzip', ['-l', zipPath], { encoding: 'utf8' }); } catch { /* unzip unavailable */ }
    if (listing) {
      assert.match(listing, /02-scheduling\.pdf/);
      assert.doesNotMatch(listing, /01-intro\.pdf/);
    }
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('collectStudentZip rejects a course with no built student files', async () => {
  const root = await tmpRepo();
  try {
    await assert.rejects(() => collectStudentZip(root, 'CSX'), /No student files to pack/);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});
