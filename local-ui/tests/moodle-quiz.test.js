import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { collectMoodleQuiz } from '../server/moodle-quiz.js';

async function tmpRepo() {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'local-ui-mq-'));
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

\item[\textbf{Q2}] \textit{[Original]} \textbf{[NAT, 2 marks]} A buffer is $8$ bytes, overhead $3\ \mu\text{s}$. Total calls is \rule{1.5cm}{0.4pt}.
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

test('collectMoodleQuiz exports MCQ + NAT as Moodle XML with correct fractions', async () => {
  const root = await tmpRepo();
  try {
    await fs.writeFile(path.join(root, 'Slides/CSX/01-intro.tex'), '\\documentclass{beamer}');
    await fs.writeFile(path.join(root, 'CompetitiveExam/CSX/01-intro-questions.tex'), QUESTIONS);
    await fs.writeFile(path.join(root, 'CompetitiveExam/CSX/01-intro-questions.pdf'), '%PDF-fake');
    await fs.writeFile(path.join(root, 'CompetitiveExam/CSX/01-intro-answers.tex'), ANSWERS);
    await fs.writeFile(path.join(root, 'CompetitiveExam/CSX/01-intro-answers.pdf'), '%PDF-secret');

    const out = await collectMoodleQuiz(root, 'CSX');
    assert.equal(out.filename, 'CSX-moodle-quiz.xml');
    assert.equal(out.questions, 2);
    assert.equal(out.sets, 1);
    const xml = out.buffer.toString('utf8');
    assert.match(xml, /<question type="multichoice">/);
    assert.match(xml, /<single>true<\/single>/);
    assert.match(xml, /fraction="100"[^>]*><text><!\[CDATA\[Translating C to assembly\]\]>/);
    assert.match(xml, /<question type="shortanswer">/);
    assert.match(xml, /<answer fraction="100" format="html"><text><!\[CDATA\[4098\]\]>/);
    assert.match(xml, /compiler job/); // explanation feedback present
    assert.doesNotMatch(xml, /SECRET|%PDF/);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('collectMoodleQuiz rejects a course with no exam sets', async () => {
  const root = await tmpRepo();
  try {
    await assert.rejects(() => collectMoodleQuiz(root, 'CSX'), /No exam-practice sets/);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});
