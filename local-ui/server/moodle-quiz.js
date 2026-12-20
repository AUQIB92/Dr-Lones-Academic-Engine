import fs from 'node:fs/promises';
import path from 'node:path';
import { publishPlan } from './courses.js';
import { HttpError, resolveWithin } from './security.js';

/**
 * Moodle quiz XML export from CompetitiveExam practice sets.
 * Questions tex: `\item[\textbf{Qn}] ... \textbf{[MCQ|MSQ|NAT, .. marks]} stem`
 * with options `\item[(A)] …`; answers tex: `\item[\textbf{Qn}] \textbf{(B).} …`
 * (NAT: `\textbf{4098.}`). MCQ → multichoice (single), MSQ → multichoice
 * (multi), NAT → shortanswer. LaTeX formatting is flattened to HTML-safe
 * text (math kept as $…$ for the LMS MathJax). Answer explanations become
 * per-answer feedback. Unparseable questions are counted and skipped,
 * never guessed.
 */

export function texToText(s) {
  let t = String(s || '');
  t = t.replace(/\\rule\{[^{}]*\}\{[^{}]*\}/g, '_____');
  for (let i = 0; i < 4; i++) {
    const next = t
      .replace(/\\(?:textbf|textit|emph|texttt|text|mathrm|mathbf|boldsymbol)\{([^{}]*)\}/g, '$1')
      .replace(/\\textcolor\{[^{}]*\}\{([^{}]*)\}/g, '$1');
    if (next === t) break;
    t = next;
  }
  t = t
    .replace(/\\%/g, '%').replace(/\\&/g, '&amp;').replace(/\\#/g, '#').replace(/\\_/g, '_')
    .replace(/---/g, '—').replace(/--/g, '–').replace(/~/g, ' ')
    .replace(/\\par\b/g, ' ').replace(/\\\\/g, ' ')
    .replace(/\\[a-zA-Z]+\*?(\[[^\]]*\])?(\{[^{}]*\})?/g, (m, _b, inner) => (inner ? inner.replace(/[{}]/g, '') : ' '))
    .replace(/[{}]/g, '')
    .replace(/\s+/g, ' ')
    .trim();
  return t;
}

export function splitItems(tex) {
  const parts = [];
  const re = /\\item\[\s*\\textbf\{Q(\d+)\}\s*\]/g;
  let m;
  const marks = [];
  while ((m = re.exec(tex)) !== null) marks.push({ n: m[1], start: m.index, from: re.lastIndex });
  for (let i = 0; i < marks.length; i++) {
    const end = i + 1 < marks.length ? marks[i + 1].start : tex.length;
    parts.push({ n: marks[i].n, body: tex.slice(marks[i].from, end) });
  }
  return parts;
}

export function parseQuestion(body) {
  const typeM = body.match(/\\textbf\{\[(MCQ|MSQ|NAT)[^\]]*\]\}/i);
  const type = typeM ? typeM[1].toUpperCase() : null;
  let stem = body.split(/\\begin\{enumerate\}/)[0];
  stem = stem
    .replace(/\\textit\{[^{}]*\}/g, ' ')
    .replace(/\\textbf\{\[[^\]]*\]\}/g, ' ');
  const optMatches = [...body.matchAll(/\\item\[\(([A-D])\)\]/g)];
  const options = [];
  for (let i = 0; i < optMatches.length; i++) {
    const end = i + 1 < optMatches.length ? optMatches[i + 1].index : body.indexOf('\\end{enumerate}', optMatches[i].index);
    const raw = body.slice(optMatches[i].index + optMatches[i][0].length, end === -1 ? undefined : end);
    options.push({ letter: optMatches[i][1], text: texToText(raw) });
  }
  return { type: type || (options.length ? 'MCQ' : 'NAT'), stem: texToText(stem), options };
}

export function parseAnswers(tex) {
  const map = new Map();
  for (const item of splitItems(tex)) {
    const mcq = item.body.match(/\\textbf\{\(\s*([A-D](?:\s*,\s*[A-D])*)\s*\)\.\}/);
    if (mcq) {
      const after = item.body.slice(item.body.indexOf(mcq[0]) + mcq[0].length);
      map.set(item.n, { letters: mcq[1].split(',').map((s) => s.trim()), feedback: texToText(after) });
      continue;
    }
    const nat = item.body.match(/\\textbf\{([^{}]+)\.\}/);
    if (nat) {
      const after = item.body.slice(item.body.indexOf(nat[0]) + nat[0].length);
      map.set(item.n, { letters: [], value: texToText(nat[1]), feedback: texToText(after) });
    }
  }
  return map;
}

function cdata(s) {
  return `<![CDATA[${String(s).replaceAll(']]>', ']] >')}]]>`;
}

async function readIf(repoRoot, rel) {
  try {
    return await fs.readFile(resolveWithin(repoRoot, rel), 'utf8');
  } catch {
    return null;
  }
}

export async function collectMoodleQuiz(repoRoot, codeRaw, { lecture } = {}) {
  const plan = await publishPlan(repoRoot, codeRaw, { lecture });
  const examSrcs = [...new Set(plan.planned.filter((p) => /competitive-exam/.test(p.dest)).map((p) => p.src))];
  if (!examSrcs.length) {
    throw new HttpError(409, 'No exam-practice sets to export yet — build CompetitiveExam materials in step 3 first.');
  }
  const categories = [];
  let exported = 0;
  let skipped = 0;
  for (const qPdfRel of examSrcs) {
    // publishPlan reports the compiled PDF as src; sources live beside it as .tex
    const qSrcRel = qPdfRel.replace(/\.pdf$/i, '.tex');
    const aSrcRel = qSrcRel.replace(/-questions\.tex$/i, '-answers.tex');
    const [qTex, aTex] = await Promise.all([readIf(repoRoot, qSrcRel), readIf(repoRoot, aSrcRel)]);
    if (!qTex || !aTex) { skipped += 1; continue; }
    const answers = parseAnswers(aTex);
    const cat = path.basename(qSrcRel, '.tex').replace(/-questions$/, '');
    const questions = [];
    for (const item of splitItems(qTex)) {
      const q = parseQuestion(item.body);
      const ans = answers.get(item.n);
      if (!ans || !q.stem) { skipped += 1; continue; }
      if (q.type === 'NAT') {
        if (!ans.value) { skipped += 1; continue; }
        questions.push(`  <question type="shortanswer">
    <name><text>${cdata(`${cat} Q${item.n}`)}</text></name>
    <questiontext format="html"><text>${cdata(`<p>${q.stem}</p>`)}</text></questiontext>
    <generalfeedback format="html"><text>${cdata(ans.feedback ? `<p>${ans.feedback}</p>` : '')}</text></generalfeedback>
    <defaultgrade>1</defaultgrade>
    <penalty>0.3333333</penalty>
    <usecase>0</usecase>
    <answer fraction="100" format="html"><text>${cdata(ans.value)}</text></answer>
  </question>`);
        exported += 1;
      } else {
        if (!q.options.length || !ans.letters.length) { skipped += 1; continue; }
        const correct = new Set(ans.letters);
        const single = correct.size === 1 ? 'true' : 'false';
        const ansXml = q.options.map((o) => {
          const frac = correct.has(o.letter) ? '100' : '0';
          const fb = correct.has(o.letter) && ans.feedback ? `<feedback format="html"><text>${cdata(`<p>${ans.feedback}</p>`)}</text></feedback>` : '';
          return `    <answer fraction="${frac}" format="html"><text>${cdata(o.text)}</text>${fb}</answer>`;
        }).join('\n');
        questions.push(`  <question type="multichoice">
    <name><text>${cdata(`${cat} Q${item.n}`)}</text></name>
    <questiontext format="html"><text>${cdata(`<p>${q.stem}</p>`)}</text></questiontext>
    <generalfeedback format="html"><text>${cdata(ans.feedback ? `<p>${ans.feedback}</p>` : '')}</text></generalfeedback>
    <defaultgrade>1</defaultgrade>
    <penalty>0.3333333</penalty>
    <single>${single}</single>
    <shuffleanswers>true</shuffleanswers>
    <answernumbering>ABC</answernumbering>
${ansXml}
  </question>`);
        exported += 1;
      }
    }
    if (questions.length) categories.push({ cat, questions });
  }
  if (!exported) {
    throw new HttpError(409, `Found ${examSrcs.length} exam set(s) but no parseable questions with matching answer keys — nothing exported.`);
  }
  const body = categories.map((c) => `  <question type="category">
    <category><text>$course$/${cdata(c.cat)}</text></category>
  </question>
${c.questions.join('\n')}`).join('\n');
  const xml = `<?xml version="1.0" encoding="UTF-8"?>
<quiz>
${body}
</quiz>
`;
  return {
    buffer: Buffer.from(xml, 'utf8'),
    filename: `${plan.code}-moodle-quiz.xml`,
    questions: exported,
    skipped,
    sets: categories.length,
  };
}
