import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { collectDocx, parseBlocks } from '../server/docx-export.js';

const NOTES = String.raw`
\documentclass{article}
\begin{document}
\section{What is a Process?}
A process is a program in execution.

\begin{itemize}
\item Text segment holds code
\item Data segment holds globals
\end{itemize}

\subsection{Scheduling}
The scheduler picks the next runnable process.
\end{document}
`;

test('parseBlocks preserves document order (heading, prose, bullets, subheading)', () => {
  const { blocks } = parseBlocks(NOTES);
  assert.equal(blocks[0].kind, 'h1');
  assert.match(blocks[0].text, /What is a Process/);
  assert.ok(blocks.some((b) => b.kind === 'bullet' && /Text segment/.test(b.text)));
  const h2Idx = blocks.findIndex((b) => b.kind === 'h2');
  assert.ok(h2Idx > 0);
  assert.ok(blocks.slice(h2Idx + 1).some((b) => /scheduler picks/.test(b.text)));
  assert.ok(!blocks.some((b) => /documentclass/.test(b.text)));
});

test('collectDocx builds a docx package (python-docx opens it when available)', async () => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'local-ui-docx-'));
  try {
    for (const d of ['syllabi', 'Notes/CSX', 'master_supporting_docs', 'docs', 'Courses/CSX']) {
      await fs.mkdir(path.join(root, d), { recursive: true });
    }
    await fs.writeFile(path.join(root, 'syllabi/CSX.md'), '# Course (CSX)');
    await fs.writeFile(path.join(root, 'Notes/CSX/01-intro-notes.tex'), NOTES);
    await fs.writeFile(path.join(root, 'Notes/CSX/01-intro-notes.pdf'), '%PDF-fake');

    const out = await collectDocx(root, 'CSX', '01');
    assert.match(out.filename, /^CSX-01-intro\.docx$/);
    assert.ok(out.paragraphs >= 4);
    const docxPath = path.join(root, 'notes.docx');
    await fs.writeFile(docxPath, out.buffer);

    let listing = '';
    try { listing = execFileSync('unzip', ['-l', docxPath], { encoding: 'utf8' }); } catch { /* unzip unavailable */ }
    if (listing) {
      assert.match(listing, /word\/document\.xml/);
      assert.match(listing, /word\/styles\.xml/);
      // OOXML schema: pgMar requires header/footer/gutter (caught by
      // Anthropic docx skill validator, Round 62).
      const docXml = execFileSync('unzip', ['-p', docxPath, 'word/document.xml'], { encoding: 'utf8' });
      assert.match(docXml, /<w:pgMar[^>]*w:header=/);
      assert.match(docXml, /<w:pgMar[^>]*w:footer=/);
      assert.match(docXml, /<w:pgMar[^>]*w:gutter=/);
    }
    try {
      const py = execFileSync('python3', ['-c', `
from docx import Document
d = Document(${JSON.stringify(docxPath)})
texts = [p.text for p in d.paragraphs if p.text.strip()]
styles = [p.style.name for p in d.paragraphs if p.text.strip()]
assert any('What is a Process' in t for t in texts), texts
assert any('Heading 1' in s for s in styles), styles
assert any('Text segment' in t for t in texts), texts
print('DOCX_OK')
`], { encoding: 'utf8' });
      assert.match(py, /DOCX_OK/);
    } catch (e) {
      const out2 = String(e.stdout || '') + String(e.stderr || '');
      assert.ok(/No module named/.test(out2), `python-docx validation failed: ${out2.slice(0, 400)}`);
    }
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('collectDocx 404s for unknown lecture', async () => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'local-ui-docx-'));
  try {
    await fs.mkdir(path.join(root, 'Notes/CSX'), { recursive: true });
    await assert.rejects(() => collectDocx(root, 'CSX', '99'), /not found/);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});
