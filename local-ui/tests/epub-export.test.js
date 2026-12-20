import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { collectEpub } from '../server/epub-export.js';

const NOTES = (title) => String.raw`
\documentclass{article}
\begin{document}
\section{${title}}
Intro prose for ${title}.

\begin{itemize}
\item First point
\end{itemize}
\end{document}
`;

async function tmpRepo() {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'local-ui-epub-'));
  for (const d of ['syllabi', 'Notes/CSX', 'master_supporting_docs', 'docs', 'Courses/CSX']) {
    await fs.mkdir(path.join(root, d), { recursive: true });
  }
  await fs.writeFile(path.join(root, 'syllabi/CSX.md'), '# Course (CSX)');
  await fs.writeFile(path.join(root, 'Notes/CSX/01-intro-notes.tex'), NOTES('Intro Topic'));
  await fs.writeFile(path.join(root, 'Notes/CSX/01-intro-notes.pdf'), '%PDF-1');
  await fs.writeFile(path.join(root, 'Notes/CSX/02-next-notes.tex'), NOTES('Next Topic'));
  await fs.writeFile(path.join(root, 'Notes/CSX/02-next-notes.pdf'), '%PDF-2');
  return root;
}

test('collectEpub whole-course: mimetype first, chapters for every lecture', async () => {
  const root = await tmpRepo();
  try {
    const out = await collectEpub(root, 'CSX', {});
    assert.equal(out.filename, 'CSX-course.epub');
    assert.equal(out.chapters, 2);
    const epubPath = path.join(root, 'book.epub');
    await fs.writeFile(epubPath, out.buffer);
    let listing = '';
    try { listing = execFileSync('unzip', ['-l', epubPath], { encoding: 'utf8' }); } catch { /* unavailable */ }
    if (listing) {
      const first = listing.split('\n').find((l) => /mimetype|container|content\.opf/.test(l));
      assert.match(first, /mimetype/);
      assert.match(listing, /OEBPS\/chapter-2\.xhtml/);
    }
    const mime = execFileSync('unzip', ['-p', epubPath, 'mimetype'], { encoding: 'utf8' });
    assert.equal(mime, 'application/epub+zip');
    const opf = execFileSync('unzip', ['-p', epubPath, 'OEBPS/content.opf'], { encoding: 'utf8' });
    assert.match(opf, /properties="nav"/);
    assert.match(opf, /chapter-1\.xhtml/);
    const ch1 = execFileSync('unzip', ['-p', epubPath, 'OEBPS/chapter-1.xhtml'], { encoding: 'utf8' });
    assert.match(ch1, /<h1>Intro Topic<\/h1>/);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('collectEpub single lecture filter', async () => {
  const root = await tmpRepo();
  try {
    const out = await collectEpub(root, 'CSX', { lecture: '02' });
    assert.equal(out.chapters, 1);
    assert.match(out.filename, /^CSX-02-next\.epub$/);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('collectEpub rejects unknown lecture', async () => {
  const root = await tmpRepo();
  try {
    await assert.rejects(() => collectEpub(root, 'CSX', { lecture: '99' }), /not found/);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});
