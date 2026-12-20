import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { collectQtiPackage } from '../server/qti-export.js';

async function tmpRepo() {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'local-ui-qti-'));
  for (const d of ['syllabi', 'Slides/CSX', 'CompetitiveExam/CSX', 'master_supporting_docs', 'docs', 'Courses/CSX']) {
    await fs.mkdir(path.join(root, d), { recursive: true });
  }
  return root;
}

const QUESTIONS = String.raw`
\begin{document}
\begin{enumerate}
\item[\textbf{Q1}] \textit{[Original]} \textbf{[MCQ, 1 mark]} Which is \textbf{NOT} a kernel function?

\begin{enumerate}
  \item[(A)] Scheduling processes
  \item[(B)] Translating C to assembly
  \item[(C)] Allocating frames
  \item[(D)] Dispatching I/O
\end{enumerate}

\item[\textbf{Q2}] \textit{[Original]} \textbf{[NAT, 2 marks]} Total calls is \rule{1.5cm}{0.4pt}.
\end{enumerate}
\end{document}
`;

const ANSWERS = String.raw`
\begin{document}
\begin{enumerate}
\item[\textbf{Q1}] \textbf{(B).} Translating C is a compiler job, not the kernel.

\item[\textbf{Q2}] \textbf{4098.} One open + reads + one close.
\end{enumerate}
\end{document}
`;

test('collectQtiPackage builds manifest + MCQ/NAT assessment items', async () => {
  const root = await tmpRepo();
  try {
    await fs.writeFile(path.join(root, 'Slides/CSX/01-intro.tex'), '\\documentclass{beamer}');
    await fs.writeFile(path.join(root, 'CompetitiveExam/CSX/01-intro-questions.tex'), QUESTIONS);
    await fs.writeFile(path.join(root, 'CompetitiveExam/CSX/01-intro-questions.pdf'), '%PDF-fake');
    await fs.writeFile(path.join(root, 'CompetitiveExam/CSX/01-intro-answers.tex'), ANSWERS);
    await fs.writeFile(path.join(root, 'CompetitiveExam/CSX/01-intro-answers.pdf'), '%PDF-secret');

    const out = await collectQtiPackage(root, 'CSX');
    assert.equal(out.filename, 'CSX-qti-quiz.zip');
    assert.equal(out.questions, 2);
    const zipPath = path.join(root, 'qti.zip');
    await fs.writeFile(zipPath, out.buffer);

    let manifest = '';
    let item1 = '';
    let item2 = '';
    try {
      manifest = execFileSync('unzip', ['-p', zipPath, 'imsmanifest.xml'], { encoding: 'utf8' });
      item1 = execFileSync('unzip', ['-p', zipPath, 'items/q1.xml'], { encoding: 'utf8' });
      item2 = execFileSync('unzip', ['-p', zipPath, 'items/q2.xml'], { encoding: 'utf8' });
    } catch { /* unzip unavailable: structural assert below */ }
    assert.match(manifest, /imsqti_xmlv2p1/);
    assert.match(item1, /choiceInteraction/);
    assert.match(item1, /<qti:value>B<\/qti:value>/);
    assert.match(item1, /Translating C to assembly/);
    assert.match(item2, /textEntryInteraction/);
    assert.match(item2, /<qti:value>4098<\/qti:value>/);
    assert.doesNotMatch(manifest + item1 + item2, /%PDF|SECRET/);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('collectQtiPackage rejects a course with no exam sets', async () => {
  const root = await tmpRepo();
  try {
    await assert.rejects(() => collectQtiPackage(root, 'CSX'), /No exam-practice sets/);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});
