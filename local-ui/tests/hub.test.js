import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { generateCourseHub } from '../server/hub.js';
import { publishCourse } from '../server/courses.js';

async function fixture() {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'ae-hub-'));
  const files = [
    'syllabi/CSX.md',
    'syllabi/CSX-lecture-schedule.md',
    'Slides/CSX/01-intro.tex', 'Slides/CSX/01-intro.pdf',
    'Notes/CSX/01-intro-notes.tex', 'Notes/CSX/01-intro-notes.pdf',
    'Assignments/CSX/01-intro-assignment.tex', 'Assignments/CSX/01-intro-assignment.pdf',
    'Assignments/CSX/01-intro-solutions.tex', 'Assignments/CSX/01-intro-solutions.pdf',
    'Labs/CSX/01-lab.tex', 'Labs/CSX/01-lab.pdf',
  ];
  for (const rel of files) {
    const abs = path.join(root, rel);
    await fs.mkdir(path.dirname(abs), { recursive: true });
    await fs.writeFile(abs, rel.endsWith('.pdf') ? '%PDF-fake' : `# ${rel}\n`, 'utf8');
  }
  await fs.writeFile(path.join(root, 'syllabi/CSX.md'), '# Test Course (CSX)\n\n## Weekly schedule\n\n| Week | Topic |\n|---|---|\n| 1 | Welcome to the subject |\n');
  await fs.writeFile(path.join(root, 'syllabi/CSX-lecture-schedule.md'), '# CSX — Lecture Schedule\n\n## Unit 1 (1 lecture)\n| # | Lecture title | Key subtopics | Readings | Deliverable |\n|---|---|---|---|---|\n| 1 | Welcome to the subject | Intro concepts | Book Ch. 1 | — |\n');
  return root;
}

test('generateCourseHub writes a real course hub site into docs/ from course data', async () => {
  const root = await fixture();
  try {
    const out = await generateCourseHub(root, { code: 'CSX' });
    assert.equal(out.ok, true);
    assert.equal(out.landingWritten, true);
    assert.ok(out.generated.includes('docs/courses/csx/index.html'));
    assert.ok(out.generated.includes('docs/index.html'));
    assert.ok(out.generated.includes('docs/assets/courseware.css'));
    assert.ok(out.generated.includes('docs/.nojekyll'));

    const page = await fs.readFile(path.join(root, 'docs/courses/csx/index.html'), 'utf8');
    assert.match(page, /Test Course \(CSX\) — Course Hub/);
    assert.match(page, /Welcome to the subject/);
    assert.match(page, /\.\.\/\.\.\/slides\/CSX\/01-intro\.pdf/);
    assert.match(page, /\.\.\/\.\.\/notes\/CSX\/01-intro-notes\.pdf/);
    assert.match(page, /\.\.\/\.\.\/assignments\/CSX\/01-intro-assignment\.pdf/);
    assert.match(page, /\.\.\/\.\.\/labs\/CSX\/01-lab\.pdf/);
    // same docs template classes (navbar, hero, ribbon, rail items, footer) + courseware stylesheet
    assert.match(page, /class="navbar"/);
    assert.match(page, /class="hero hero-compact"/);
    assert.match(page, /class="ribbon"/);
    assert.match(page, /class="rail-item"/);
    assert.match(page, /class="badge badge-accent"/);
    assert.match(page, /class="footer"/);
    assert.match(page, /assets\/courseware\.css/);
    // download attribute carries the canonical Course_LecNo_MaterialType filename
    assert.match(page, /href="\.\.\/\.\.\/slides\/CSX\/01-intro\.pdf" download="CSX_01_Slides\.pdf"/);
    assert.match(page, /href="\.\.\/\.\.\/notes\/CSX\/01-intro-notes\.pdf" download="CSX_01_Notes\.pdf"/);
    assert.match(page, /href="\.\.\/\.\.\/assignments\/CSX\/01-intro-assignment\.pdf" download="CSX_01_Assignment\.pdf"/);
    assert.match(page, /href="\.\.\/\.\.\/labs\/CSX\/01-lab\.pdf" download="CSX_01_Lab\.pdf"/);
    assert.match(page, /href="syllabus\.md"[^>]*download="CSX_Syllabus\.md"/);
    // answer key NEVER appears in docs or hub HTML
    assert.doesNotMatch(page, /solutions/);
    await assert.rejects(fs.access(path.join(root, 'docs/assignments/CSX/01-intro-solutions.pdf')));

    // syllabus copy + landing page with marker and course link
    assert.match(await fs.readFile(path.join(root, 'docs/courses/csx/syllabus.md'), 'utf8'), /Test Course/);
    const landing = await fs.readFile(path.join(root, 'docs/index.html'), 'utf8');
    assert.match(landing, /<!-- ae-hub-index -->/);
    assert.match(landing, /courses\/csx\//);
    assert.match(landing, /class="tile"/);
    assert.match(landing, /assets\/courseware\.css/);
    assert.ok((await fs.stat(path.join(root, 'docs/assets/courseware.css'))).size > 500);
    // course-wise view links the published hub folder
    const pubLink = await fs.readlink(path.join(root, 'Courses/CSX/published'));
    assert.match(pubLink, /docs[\/]courses[\/]csx/);
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});

test('generateCourseHub preserves a custom docs/index.html (portfolio) untouched', async () => {
  const root = await fixture();
  try {
    await fs.mkdir(path.join(root, 'docs'), { recursive: true });
    await fs.writeFile(path.join(root, 'docs/index.html'), '<!doctype html><h1>My portfolio</h1>');
    const out = await generateCourseHub(root, { code: 'CSX' });
    assert.equal(out.landingWritten, false);
    assert.equal(await fs.readFile(path.join(root, 'docs/index.html'), 'utf8'), '<!doctype html><h1>My portfolio</h1>');
    // course hub still generated
    await fs.stat(path.join(root, 'docs/courses/csx/index.html'));
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});


test('lecture-wise publish + hub syncFiles:false keeps other lectures planned', async () => {
  const root = await fixture();
  try {
    await fs.writeFile(path.join(root, 'syllabi/CSX-lecture-schedule.md'), '# CSX — Lecture Schedule\n\n## Unit 1 (2 lectures)\n| # | Lecture title | Key subtopics | Readings | Deliverable |\n|---|---|---|---|---|\n| 1 | Welcome to the subject | Intro concepts | Book Ch. 1 | — |\n| 2 | Second lecture | More concepts | Book Ch. 2 | — |\n');
    await fs.writeFile(path.join(root, 'Slides/CSX/02-second.tex'), '% tex\n');
    await fs.writeFile(path.join(root, 'Slides/CSX/02-second.pdf'), '%PDF-fake');

    const pub = await publishCourse(root, 'CSX', { dryRun: false, lecture: '01-intro' });
    assert.ok(pub.copied.length >= 1);
    assert.equal(pub.lecture.id, '01-intro');
    await assert.rejects(fs.access(path.join(root, 'docs/slides/CSX/02-second.pdf')));

    const out = await generateCourseHub(root, { code: 'CSX', syncFiles: false });
    assert.equal(out.ok, true);
    const page = await fs.readFile(path.join(root, 'docs/courses/csx/index.html'), 'utf8');
    assert.match(page, /href="\.\.\/\.\.\/slides\/CSX\/01-intro\.pdf" download="CSX_01_Slides\.pdf"/);
    assert.match(page, /Second lecture/);
    assert.doesNotMatch(page, /download="CSX_02_Slides\.pdf"/);
    // syncFiles:false must not copy the unpublished second lecture into docs/
    await assert.rejects(fs.access(path.join(root, 'docs/slides/CSX/02-second.pdf')));
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});

test('a failing lecture blocks bulk release even at an 80 average, while a passing lecture can ship', async t => {
  const root = await fixture();
  t.after(() => fs.rm(root, { recursive: true, force: true }));
  const { checkDocsReviews, collectDocsFiles } = await import('../server/github.js');
  const reviews = path.join(root, 'quality_reports');
  await fs.mkdir(reviews);
  await fs.writeFile(path.join(root, 'Slides/CSX/02-next.tex'), 'source');
  await fs.writeFile(path.join(root, 'Slides/CSX/02-next.pdf'), '%PDF');
  const initial = await publishCourse(root, 'CSX', { dryRun: false });
  assert.ok(initial.review.unscored.includes('02-next'));
  const score = (stem, n) => fs.writeFile(path.join(reviews, stem + '.md'), 'Overall score: ' + n + '/100');
  await score('CSX_01-intro_qa', 95);
  await score('CSX_02-next_critic_round1', 65);
  await score('CSX2_01-intro_qa', 5);
  const plan = await publishCourse(root, 'CSX');
  assert.deepEqual(plan.review.blockers.map(r => r.score), [65]);
  await assert.rejects(publishCourse(root, 'CSX', { dryRun: false }), /65\/100/);
  await assert.rejects(generateCourseHub(root, { code: 'CSX' }), /65\/100/);
  const docs = collectDocsFiles(path.join(root, 'docs'));
  await assert.rejects(checkDocsReviews(root, docs), /65\/100/);
  const one = await publishCourse(root, 'CSX', { dryRun: false, lecture: '01-intro' });
  assert.ok(one.copied.length);
  assert.deepEqual(one.review.unscored, []);
  const partial = await generateCourseHub(root, { code: 'CSX', syncFiles: false });
  assert.ok(partial.generated.includes('docs/slides/CSX/01-intro.pdf'));
  assert.ok(!partial.generated.includes('docs/slides/CSX/02-next.pdf'));
  await score('CSX_02-next_critic_round10', 80);
  await score('CSX_02-next_critic_round2', 70);
  await checkDocsReviews(root, docs);
  assert.equal((await publishCourse(root, 'CSX', { dryRun: false })).review.blockers.length, 0);
  await score('CSX_overall', 42);
  await assert.rejects(publishCourse(root, 'CSX', { dryRun: false, lecture: '01-intro' }), /42\/100/);
});
