import { test } from 'node:test';
import assert from 'node:assert/strict';
import { buildPrompt } from '../server/runners/prompts.js';
import { parseSyllabus, sequentialWeeks, buildRepoSyllabusMarkdown } from '../web/lib/server/syllabus.mjs';
import { parseSyllabusMarkdown } from '../server/courses.js';

test('lecture-plan prompt researches and writes the per-lecture plan file', () => {
  const p = buildPrompt('lecture-plan', { courseCode: 'CS401', lecture: '09-cache-memory', topic: 'Cache memory' });
  assert.match(p, /syllabi\/CS401-plans\/09-cache-memory\.md/);
  assert.match(p, /Smallest example first/);
  assert.match(p, /Common misconceptions/);
  assert.match(p, /never invent pages/);
  assert.match(p, /Do NOT create slides/);
});

test('create-lecture tells the skill to follow the lecture plan when present', () => {
  const p = buildPrompt('create-lecture', { courseCode: 'CS401', lecture: '09-cache-memory' });
  assert.match(p, /If a lecture plan exists at syllabi\/CS401-plans\/09-cache-memory\.md/);
});

test('refined syllabus with fenced code blocks keeps schedule rows under the right heading', () => {
  const md = [
    '# DBMS — Detailed Syllabus', '',
    '## 4. Week-by-week schedule', '',
    '```sh', '# bibtex between passes — not a heading', 'cd Slides/DBMS', '```', '',
    '| Wk | Lectures | Deliverables |', '|---|---|---|',
    '| 1 | **L01** Keys · **L02** Architecture | S/N L01–L02 |',
    '| 2 | **L03** Normalisation · **L04** SQL | A1 issued |', '',
  ].join('\n');
  const sched = parseSyllabusMarkdown(md);
  const schedSec = sched.sections.find((s) => /week-by-week/i.test(s.heading));
  assert.ok(schedSec, 'schedule heading exists');
  assert.equal(schedSec.rows.length, 2);
  assert.ok(sched.sections.every((s) => !/bibtex/.test(s.heading)));
});

test('uploaded syllabus -> repo markdown -> lesson schedule parser round-trip', () => {
  const raw = `# Database Systems (DBMS)

Unit 1: Foundations
- Relational model and keys
- SQL joins and views

Unit 2: Storage
- B+ trees
- Query optimisation
`;
  const parsed = parseSyllabus(raw);
  assert.ok(parsed.units.length >= 2);
  const md = buildRepoSyllabusMarkdown({ code: 'DBMS', title: 'Database Systems', level: 'B.Tech', units: parsed.units, weeks: sequentialWeeks(parsed.units) });
  assert.match(md, /^# Database Systems \(DBMS\)/);
  const sched = parseSyllabusMarkdown(md);
  const rows = sched.sections.flatMap((s) => s.rows);
  const topics = parsed.units.flatMap((u) => u.topics);
  assert.equal(rows.length, topics.length);
  assert.ok(rows.some((r) => /relational model/i.test(r.topic)));
  assert.ok(rows.some((r) => /B\+ trees/i.test(r.topic)));
});
