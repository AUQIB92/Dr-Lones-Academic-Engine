import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { collectPptx, parseFrames } from '../server/pptx-export.js';

const TEX = String.raw`
\documentclass{beamer}
\begin{document}
\begin{frame}{What is an Operating System?}
\begin{itemize}
\item A program that acts as an intermediary between user and hardware
\item Goals: convenience and efficient use of resources
\end{itemize}
\end{frame}
\begin{frame}[fragile]
\frametitle{A Tiny Diagram}
\begin{tikzpicture}
\draw (0,0) -- (1,1);
\end{tikzpicture}
Some prose after the picture.
\end{frame}
\end{document}
`;

test('parseFrames extracts titles, bullets and diagram placeholders', () => {
  const { frames, skippedBlocks } = parseFrames(TEX);
  assert.equal(frames.length, 2);
  assert.equal(frames[0].title, 'What is an Operating System?');
  assert.ok(frames[0].bullets.some((b) => /intermediary/.test(b)));
  assert.equal(frames[1].title, 'A Tiny Diagram');
  assert.ok(frames[1].bullets.some((b) => /\[TikZ diagram/.test(b)));
  assert.equal(skippedBlocks, 1);
});

test('collectPptx builds a valid pptx package (python-pptx opens it when available)', async () => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'local-ui-pptx-'));
  try {
    for (const d of ['syllabi', 'Slides/CSX', 'master_supporting_docs', 'docs', 'Courses/CSX']) {
      await fs.mkdir(path.join(root, d), { recursive: true });
    }
    await fs.writeFile(path.join(root, 'syllabi/CSX.md'), '# Course (CSX)');
    await fs.writeFile(path.join(root, 'Slides/CSX/01-intro.tex'), TEX);
    await fs.writeFile(path.join(root, 'Slides/CSX/01-intro.pdf'), '%PDF-fake');

    const out = await collectPptx(root, 'CSX', '01');
    assert.equal(out.slides, 2);
    assert.match(out.filename, /^CSX-01-intro\.pptx$/);
    const pptxPath = path.join(root, 'deck.pptx');
    await fs.writeFile(pptxPath, out.buffer);

    let listing = '';
    try { listing = execFileSync('unzip', ['-l', pptxPath], { encoding: 'utf8' }); } catch { /* unzip unavailable */ }
    if (listing) {
      assert.match(listing, /ppt\/slides\/slide1\.xml/);
      assert.match(listing, /ppt\/presentation\.xml/);
      assert.match(listing, /\[Content_Types\]\.xml/);
      // OOXML schema: majorFont/minorFont require an <a:ea> child
      // (caught by Anthropic docx skill validator, Round 62).
      const themeXml = execFileSync('unzip', ['-p', pptxPath, 'ppt/theme/theme1.xml'], { encoding: 'utf8' });
      assert.match(themeXml, /<a:majorFont><a:latin[^>]*/);
      assert.match(themeXml, /<a:ea\s/);
    }
    // Real-world validation: python-pptx must open it and read slide text.
    try {
      const py = execFileSync('python3', ['-c', `
from pptx import Presentation
p = Presentation(${JSON.stringify(pptxPath)})
texts = []
for s in p.slides:
    for sh in s.shapes:
        if sh.has_text_frame:
            texts.append(sh.text_frame.text)
joined = ' | '.join(texts)
assert len(p.slides) == 2, len(p.slides)
assert 'What is an Operating System?' in joined, joined
assert 'intermediary' in joined, joined
print('PPTX_OK')
`], { encoding: 'utf8' });
      assert.match(py, /PPTX_OK/);
    } catch (e) {
      // python-pptx unavailable in this environment — structural checks above still ran.
      if (!/PPTX_OK/.test(String(e.stdout || '')) && !String(e.message || '').includes('PPTX_OK')) {
        // Distinguish "module missing" from a real validation failure.
        const out2 = String(e.stdout || '') + String(e.stderr || '');
        assert.ok(/No module named/.test(out2), `python-pptx validation failed: ${out2.slice(0, 400)}`);
      }
    }
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('collectPptx 404s for unknown lecture', async () => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'local-ui-pptx-'));
  try {
    await fs.mkdir(path.join(root, 'Slides/CSX'), { recursive: true });
    await assert.rejects(() => collectPptx(root, 'CSX', '99'), /not found/);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});
