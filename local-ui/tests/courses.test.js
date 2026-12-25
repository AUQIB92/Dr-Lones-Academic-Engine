import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {
  classifyArtifact, createCourse, deleteCourse, publishCourse, publishPlan, publishedCourseFiles,
  lectureKeyFromFilename, parseSyllabusMarkdown,
} from '../server/courses.js';
import { extractScore, QUALITY_GATE } from '../server/quality.js';

async function tmpRepo() {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'local-ui-test-'));
  for (const d of ['syllabi', 'Slides/CSX', 'Notes/CSX', 'Assignments/CSX', 'CompetitiveExam/CSX', 'master_supporting_docs', 'docs']) {
    await fs.mkdir(path.join(root, d), { recursive: true });
  }
  return root;
}

test('privacy classification: keys/solutions/references/handouts are Private; teaching files are Student', () => {
  const priv = [
    'Assignments/CS502/08-cpu-scheduling-basics-solutions.tex',
    'CompetitiveExam/CS502/08-cpu-scheduling-basics-answers.tex',
    'Labs/CS401/lab-1-reference/lab-1.tex',
    'InstructorHandouts/CS502/08-handout.tex',
    'Minors/CS502/minor-1.tex',
    'Assignments/CS502/08-answer-key.tex',
    'some/unclassified/file.tex',
  ];
  for (const p of priv) assert.equal(classifyArtifact(p).visibility, 'private', p);

  const pub = [
    'Slides/CS502/08-cpu-scheduling-basics.tex',
    'Notes/CS502/08-cpu-scheduling-basics-notes.tex',
    'Assignments/CS502/08-cpu-scheduling-basics-assignment.tex',
    'CompetitiveExam/CS502/08-cpu-scheduling-basics-questions.tex',
    'Videos/CS502/V08-explainer.mp4',
  ];
  for (const p of pub) assert.equal(classifyArtifact(p).visibility, 'student', p);
});

test('lecture key: slide/notes/assignment/solution files group to one lecture', () => {
  const slide = lectureKeyFromFilename('08-cpu-scheduling-basics.tex');
  const notes = lectureKeyFromFilename('08-cpu-scheduling-basics-notes.tex');
  const asg = lectureKeyFromFilename('08-cpu-scheduling-basics-assignment.tex');
  const sol = lectureKeyFromFilename('08-cpu-scheduling-basics-solutions.tex');
  assert.equal(slide.id, '08-cpu-scheduling-basics');
  assert.equal(notes.id, slide.id);
  assert.equal(asg.id, slide.id);
  assert.equal(sol.id, slide.id);
});

test('quality score extraction: /100 forms parsed, gate is 80', () => {
  assert.equal(QUALITY_GATE, 80);
  assert.equal(extractScore('Overall score: 87/100 — PASS'), 87);
  assert.equal(extractScore('Score: 72'), 72);
  assert.equal(extractScore('**Quality:** 95/100'), 95);
  assert.equal(extractScore('no numbers worth reporting'), null);
  assert.equal(extractScore('Nothing ships below 80/100 — the quality gate.'), null);
  assert.equal(extractScore('- **Overall assessment (pass 2):** SOUND'), null);
  assert.equal(extractScore('150/100 is impossible'), null);
});

test('syllabus parser extracts unit sections and schedule rows', () => {
  const md = `# X (CSX)

## Weekly schedule

| Week | Topic | Deliverable |
|---|---|---|
| 1 | Intro | Assignment 1 |
| 2 | Scheduling | — |

## Unit II things

| Lecture | Topic |
|---|---|
| 9 | Deadlock |
`;
  const parsed = parseSyllabusMarkdown(md);
  assert.equal(parsed.rows.length, 3);
  assert.equal(parsed.rows[0].label, '1');
  assert.equal(parsed.rows[2].topic, 'Deadlock');
});

test('createCourse: scaffolds dirs + syllabus skeleton; refuses invalid codes; idempotent syllabus', async () => {
  const root = await tmpRepo();
  try {
    const made = await createCourse(root, { code: 'cs403', title: 'Database Systems', level: 'B.Tech', institution: 'GCET', instructor: 'Dr Lone' });
    assert.equal(made.code, 'CS403');
    assert.equal(made.syllabusCreated, true);
    for (const sub of ['supporting_books', 'supporting_slides', 'supporting_papers']) {
      const st = await fs.stat(path.join(root, 'master_supporting_docs/CS403', sub));
      assert.equal(st.isDirectory(), true);
    }
    const syl = await fs.readFile(path.join(root, 'syllabi/CS403.md'), 'utf8');
    assert.match(syl, /# Database Systems \(CS403\)/);
    assert.match(syl, /B\.Tech/);

    const again = await createCourse(root, { code: 'CS403', title: 'Overwritten?' });
    assert.equal(again.syllabusCreated, false);
    const syl2 = await fs.readFile(path.join(root, 'syllabi/CS403.md'), 'utf8');
    assert.match(syl2, /Database Systems/);

    await assert.rejects(createCourse(root, { code: '../evil' }), /Invalid course code/);
    await assert.rejects(createCourse(root, { code: 'x' }), /Invalid course code/);
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});

test('publish: dry-run plans student PDFs only; real publish never copies a solution key', async () => {
  const root = await tmpRepo();
  try {
    await fs.writeFile(path.join(root, 'Slides/CSX/01-intro.tex'), '\\documentclass{beamer}');
    await fs.writeFile(path.join(root, 'Slides/CSX/01-intro.pdf'), '%PDF-fake');
    await fs.writeFile(path.join(root, 'Assignments/CSX/01-intro-assignment.tex'), 'student sheet');
    await fs.writeFile(path.join(root, 'Assignments/CSX/01-intro-assignment.pdf'), '%PDF-fake');
    await fs.writeFile(path.join(root, 'Assignments/CSX/01-intro-solutions.tex'), 'SECRET KEY');
    await fs.writeFile(path.join(root, 'Assignments/CSX/01-intro-solutions.pdf'), '%PDF-secret');

    const plan = await publishPlan(root, 'CSX');
    assert.ok(plan.planned.some((p) => p.dest === 'docs/slides/CSX/01-intro.pdf'));
    assert.ok(plan.planned.some((p) => p.dest === 'docs/assignments/CSX/01-intro-assignment.pdf'));
    assert.ok(plan.privateFiles.some((p) => /solutions/.test(p.path)));
    assert.ok(!plan.planned.some((p) => /solutions/.test(p.dest)));

    const dry = await publishCourse(root, 'CSX', { dryRun: true });
    assert.equal(dry.copied.length, 0);
    await assert.rejects(fs.access(path.join(root, 'docs/slides/CSX/01-intro.pdf')));

    const real = await publishCourse(root, 'CSX', { dryRun: false });
    assert.ok(real.copied.length >= 2);
    await fs.stat(path.join(root, 'docs/slides/CSX/01-intro.pdf'));
    await assert.rejects(fs.access(path.join(root, 'docs/assignments/CSX/01-intro-solutions.pdf')));
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});


test('deleteCourse moves course files/folders to .studio/trash and leaves other courses untouched', async () => {
  const root = await tmpRepo();
  try {
    await fs.mkdir(path.join(root, '.studio'), { recursive: true });
    await createCourse(root, { code: 'CS403', title: 'Delete Me' });
    // Seed existing neighbours directly so this test does not require a paid license.
    for (const code of ['CS403-01', 'CS404']) {
      await fs.mkdir(path.join(root, 'Courses', code), { recursive: true });
      await fs.writeFile(path.join(root, 'Courses', code, 'README.md'), code);
      await fs.writeFile(path.join(root, 'syllabi', code + '.md'), '# ' + code + ' — Keep Me');
    }
    const files = [
      'Slides/CS403/01-intro.tex', 'Notes/CS403/01-intro-notes.tex',
      'Assignments/CS403/01-intro-assignment.pdf', 'Labs/CS403/01-lab.pdf',
      'CompetitiveExam/CS403/01-questions.pdf', 'Videos/CS403/v.mp4',
      'InstructorHandouts/CS403/handout.pdf', 'master_supporting_docs/CS403/books/book.pdf',
      'syllabi/CS403-lecture-schedule.md', 'syllabi/CS403-plans/01.md', 'syllabi/CS403.progress.yaml',
      'docs/courses/cs403/index.html', 'docs/slides/CS403/01-intro.pdf',
      'Slides/CS404/01-keep.tex', 'Slides/CS403-01/01-keep.tex',
    ];
    for (const rel of files) {
      const abs = path.join(root, rel);
      await fs.mkdir(path.dirname(abs), { recursive: true });
      await fs.writeFile(abs, rel.endsWith('.pdf') ? '%PDF-fake' : 'content');
    }
    const out = await deleteCourse(root, 'cs403');
    assert.equal(out.ok, true);
    assert.equal(out.code, 'CS403');
    assert.ok(out.trashDir.startsWith('.studio/trash/CS403-'));
    assert.equal(out.hadPublishedDocs, true);
    assert.ok(out.moved.includes('Slides/CS403'));
    assert.ok(out.moved.includes('syllabi/CS403.md'));
    assert.ok(out.remaining.some((c) => c.code === 'CS404') && !out.remaining.some((c) => c.code === 'CS403'));
    assert.ok(out.remaining.some((c) => c.code === 'CS403-01'));

    const movedPaths = [
      'Slides/CS403', 'Notes/CS403', 'Assignments/CS403', 'Labs/CS403', 'CompetitiveExam/CS403',
      'Videos/CS403', 'InstructorHandouts/CS403', 'master_supporting_docs/CS403', 'Courses/CS403',
      'syllabi/CS403.md', 'syllabi/CS403-lecture-schedule.md', 'syllabi/CS403-plans', 'syllabi/CS403.progress.yaml',
      'docs/courses/cs403', 'docs/slides/CS403',
    ];
    for (const rel of movedPaths) {
      await assert.rejects(fs.access(path.join(root, rel)), undefined, `${rel} should be gone`);
      await fs.access(path.join(root, out.trashDir, rel));
    }
    const manifest = JSON.parse(await fs.readFile(path.join(root, out.trashDir, 'manifest.json'), 'utf8'));
    assert.equal(manifest.code, 'CS403');
    assert.ok(manifest.moved.includes('Slides/CS403'));

    await fs.access(path.join(root, 'Slides/CS404/01-keep.tex'));
    await fs.access(path.join(root, 'syllabi/CS404.md'));
    // prefix-sharing course code stays completely untouched
    await fs.access(path.join(root, 'Slides/CS403-01/01-keep.tex'));
    await fs.access(path.join(root, 'syllabi/CS403-01.md'));
    await fs.access(path.join(root, 'Courses/CS403-01/README.md'));
    const idx = await fs.readFile(path.join(root, 'Courses/README.md'), 'utf8');
    assert.match(idx, /CS404/);
    assert.match(idx, /CS403-01/);
    assert.doesNotMatch(idx, /\[CS403\]|Courses\/CS403\//);

    await assert.rejects(deleteCourse(root, 'CS403'), /not found/);
    await assert.rejects(deleteCourse(root, '../evil'), /Invalid course code/);
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});


test('publishPlan/publishCourse lecture scope copies only that lecture and never its answer key', async () => {
  const root = await tmpRepo();
  try {
    const files = [
      'Slides/CSX/01-intro.tex', 'Slides/CSX/01-intro.pdf',
      'Notes/CSX/01-intro-notes.tex', 'Notes/CSX/01-intro-notes.pdf',
      'Assignments/CSX/01-intro-assignment.tex', 'Assignments/CSX/01-intro-assignment.pdf',
      'Assignments/CSX/01-intro-solutions.tex', 'Assignments/CSX/01-intro-solutions.pdf',
      'Slides/CSX/02-next.tex', 'Slides/CSX/02-next.pdf',
      'Notes/CSX/02-next-notes.tex', 'Notes/CSX/02-next-notes.pdf',
    ];
    for (const rel of files) {
      const abs = path.join(root, rel);
      await fs.mkdir(path.dirname(abs), { recursive: true });
      await fs.writeFile(abs, rel.endsWith('.pdf') ? '%PDF-fake' : '% tex');
    }

    const plan = await publishPlan(root, 'csx', { lecture: '1' });
    assert.equal(plan.lecture.id, '01-intro');
    assert.deepEqual(plan.planned.map((p) => p.dest).sort(), [
      'docs/assignments/CSX/01-intro-assignment.pdf',
      'docs/notes/CSX/01-intro-notes.pdf',
      'docs/slides/CSX/01-intro.pdf',
    ]);
    assert.ok(plan.privateFiles.some((p) => /01-intro-solutions/.test(p.path)));
    assert.ok(!plan.planned.some((p) => p.dest.includes('02-next')));

    const plan2 = await publishPlan(root, 'CSX', { lecture: '02-next' });
    assert.equal(plan2.lecture.number, '02');
    assert.deepEqual(plan2.planned.map((p) => p.dest).sort(), [
      'docs/notes/CSX/02-next-notes.pdf',
      'docs/slides/CSX/02-next.pdf',
    ]);
    await assert.rejects(publishPlan(root, 'CSX', { lecture: '99-missing' }), (e) => e.status === 404);

    const res = await publishCourse(root, 'CSX', { dryRun: false, lecture: '01-intro' });
    assert.equal(res.copied.length, 3);
    await fs.access(path.join(root, 'docs/slides/CSX/01-intro.pdf'));
    await assert.rejects(fs.access(path.join(root, 'docs/slides/CSX/02-next.pdf')));
    await assert.rejects(fs.access(path.join(root, 'docs/assignments/CSX/01-intro-solutions.pdf')));
    const published = await publishedCourseFiles(root, 'CSX');
    assert.deepEqual(published.map((p) => p.dest).sort(), [
      'docs/assignments/CSX/01-intro-assignment.pdf',
      'docs/notes/CSX/01-intro-notes.pdf',
      'docs/slides/CSX/01-intro.pdf',
    ]);
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});

test('explainer script and rendered video belong to the source lecture', () => {
  for (const suffix of ['-explainer.mp4', '-explainer-script.md']) {
    assert.equal(lectureKeyFromFilename('08-cpu' + suffix).id, '08-cpu');
  }
});

test('video completion rejects stale MP4s, scripts alone and invalid media', async () => {
  const { videoOutputCheck } = await import('../server/video-output.js');
  const root = await tmpRepo();
  try {
    const dir = path.join(root, 'Videos', 'CS502');
    await fs.mkdir(dir, { recursive: true });
    const file = path.join(dir, '01-intro-explainer.mp4');
    await fs.writeFile(file, 'stale');
    const check = videoOutputCheck(root, 'CS502', '01-intro');
    await fs.writeFile(path.join(dir, '01-intro-explainer-script.md'), 'draft');
    assert.match(await check(), /No new/);
    await fs.writeFile(file, 'incomplete');
    assert.ok(await check());
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});
