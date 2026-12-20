import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { collectDocxAll, collectPptxAll } from '../server/multi-export.js';

async function tmpRepo() {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'local-ui-multi-'));
  for (const d of ['syllabi', 'Slides/CSX', 'Notes/CSX', 'master_supporting_docs', 'docs', 'Courses/CSX']) {
    await fs.mkdir(path.join(root, d), { recursive: true });
  }
  await fs.writeFile(path.join(root, 'syllabi/CSX.md'), '# Course (CSX)');
  for (const [n, slug] of [['01', 'intro'], ['02', 'next']]) {
    await fs.writeFile(path.join(root, `Slides/CSX/${n}-${slug}.tex`), `\\begin{frame}{T${n}}\n\\begin{itemize}\n\\item Point ${n}\n\\end{itemize}\n\\end{frame}\n`);
    await fs.writeFile(path.join(root, `Slides/CSX/${n}-${slug}.pdf`), '%PDF-fake');
    await fs.writeFile(path.join(root, `Notes/CSX/${n}-${slug}-notes.tex`), `\\section{Topic ${n}}\nProse ${n}.\n`);
    await fs.writeFile(path.join(root, `Notes/CSX/${n}-${slug}-notes.pdf`), '%PDF-fake');
  }
  return root;
}

test('collectDocxAll bundles one docx per lecture', async () => {
  const root = await tmpRepo();
  try {
    const out = await collectDocxAll(root, 'CSX');
    assert.equal(out.filename, 'CSX-docx-all.zip');
    assert.equal(out.files, 2);
    assert.deepEqual(out.failed, []);
    const zipPath = path.join(root, 'all.zip');
    await fs.writeFile(zipPath, out.buffer);
    let listing = '';
    try { listing = execFileSync('unzip', ['-l', zipPath], { encoding: 'utf8' }); } catch { /* unavailable */ }
    if (listing) {
      assert.match(listing, /CSX-01-intro\.docx/);
      assert.match(listing, /CSX-02-next\.docx/);
      assert.match(listing, /README\.txt/);
    }
    const inner = execFileSync('unzip', ['-p', zipPath, 'CSX-01-intro.docx'], { encoding: 'utf8' });
    assert.ok(inner.length > 100); // binary docx payload present
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('collectPptxAll bundles one pptx per lecture', async () => {
  const root = await tmpRepo();
  try {
    const out = await collectPptxAll(root, 'CSX');
    assert.equal(out.filename, 'CSX-pptx-all.zip');
    assert.equal(out.files, 2);
    const zipPath = path.join(root, 'all.pptx.zip');
    await fs.writeFile(zipPath, out.buffer);
    let listing = '';
    try { listing = execFileSync('unzip', ['-l', zipPath], { encoding: 'utf8' }); } catch { /* unavailable */ }
    if (listing) assert.match(listing, /CSX-02-next\.pptx/);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('bulk exports reject a course with nothing convertible', async () => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'local-ui-multi-'));
  try {
    await fs.mkdir(path.join(root, 'Slides/CSX'), { recursive: true });
    await assert.rejects(() => collectDocxAll(root, 'CSX'), /No lectures could be converted/);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});
