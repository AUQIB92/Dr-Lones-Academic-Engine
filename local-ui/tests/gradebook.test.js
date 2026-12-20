import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { collectGradebook, gradebookCsv, parseLedger, importApprovedLedger } from '../server/gradebook.js';

test('parseLedger reads flow-style per_question', () => {
  const scores = parseLedger(`
assignment: "CSX/01-intro"
scores:
  - student_id: "S01"
    per_question: { "Conceptual 1": 5, "Numerical 2": 7 }
    total: 12
    total_possible: 20
`);
  assert.equal(scores.length, 1);
  assert.equal(scores[0].student_id, 'S01');
  assert.deepEqual(scores[0].per_question, { 'Conceptual 1': 5, 'Numerical 2': 7 });
  assert.equal(scores[0].total, 12);
  assert.equal(scores[0].total_possible, 20);
});

test('parseLedger reads block-style per_question', () => {
  const scores = parseLedger(`
scores:
  - student_id: S02
    per_question:
      "Conceptual 1": 3
      "Numerical 2": 10
    total: 13
    total_possible: 20
`);
  assert.deepEqual(scores[0].per_question, { 'Conceptual 1': 3, 'Numerical 2': 10 });
});

async function tmpRepo() {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'local-ui-gb-'));
  await fs.mkdir(path.join(root, 'Assignments/CSX'), { recursive: true });
  return root;
}

test('collectGradebook aggregates approved ledgers only (drafts ignored) + CSV', async () => {
  const root = await tmpRepo();
  try {
    await fs.writeFile(path.join(root, 'Assignments/CSX/01-intro-scores-approved.yaml'), `
assignment: "CSX/01-intro"
approved_date: "2026-12-01"
scores:
  - student_id: "S01"
    per_question: { "Conceptual 1": 5, "Numerical 2": 10 }
    total: 15
    total_possible: 20
  - student_id: "S02"
    per_question:
      "Conceptual 1": 2
      "Numerical 2": 4
    total: 6
    total_possible: 20
`);
    // DECOY: an unapproved draft must never contribute.
    await fs.writeFile(path.join(root, 'Assignments/CSX/01-intro-scores-draft.yaml'), `
scores:
  - student_id: "S99"
    per_question: { "Conceptual 1": 5 }
    total: 99
    total_possible: 20
`);

    const book = await collectGradebook(root, 'CSX');
    assert.equal(book.assignments.length, 1);
    assert.equal(book.assignments[0].students, 2);
    assert.equal(book.assignments[0].classPercent.mean, 52.5); // (75 + 30) / 2
    assert.equal(book.students.length, 2);
    assert.ok(!book.students.some((s) => s.student_id === 'S99'));
    const q1 = book.questions.find((q) => q.question === 'Conceptual 1');
    assert.equal(q1.mean, 3.5);
    assert.equal(q1.max, 5);

    const csv = gradebookCsv(book);
    assert.match(csv, /^student_id,assignment,total,total_possible,percent,Conceptual 1,Numerical 2/);
    assert.match(csv, /S01,01-intro,15,20,75,5,10/);
    assert.match(csv, /S02,01-intro,6,20,30,2,4/);
    assert.doesNotMatch(csv, /S99/);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('importApprovedLedger writes a ledger collectGradebook can read; overwrite gated', async () => {
  const root = await tmpRepo();
  try {
    const csv = 'student_id,total,total_possible,Conceptual 1,Numerical 2\nS01,15,20,5,10\nS02,6,20,2,4\n';
    const out = await importApprovedLedger(root, 'CSX', { lecture: '01-intro', csv, approvedBy: 'Prof. Test' });
    assert.equal(out.students, 2);
    assert.deepEqual(out.questions, ['Conceptual 1', 'Numerical 2']);
    const written = await fs.readFile(path.join(root, 'Assignments/CSX/01-intro-scores-approved.yaml'), 'utf8');
    assert.match(written, /approved_by: "Prof\. Test"/);
    const book = await collectGradebook(root, 'CSX');
    assert.equal(book.assignments[0].classPercent.mean, 52.5);

    await assert.rejects(() => importApprovedLedger(root, 'CSX', { lecture: '01-intro', csv, overwrite: false }), /already exists/);
    const again = await importApprovedLedger(root, 'CSX', { lecture: '01-intro', csv, overwrite: true });
    assert.equal(again.overwritten, true);

    await assert.rejects(
      () => importApprovedLedger(root, 'CSX', { lecture: '02-next', csv: 'student,marks\nS01,5\n' }),
      /student_id, total, total_possible/,
    );
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('collectGradebook returns empty book when no approved ledgers', async () => {
  const root = await tmpRepo();
  try {
    const book = await collectGradebook(root, 'CSX');
    assert.deepEqual(book.assignments, []);
    assert.deepEqual(book.students, []);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});
