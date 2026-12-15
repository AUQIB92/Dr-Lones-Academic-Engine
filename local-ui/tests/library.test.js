import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { getCourseLibrary } from '../server/library.js';
import { startServer } from '../server/app.js';

async function fixture() {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'ae-library-'));
  const files = [
    'syllabi/CSX.md',
    'syllabi/CSX-lecture-schedule.md',
    'syllabi/CSX-plans/01-intro.md',
    'Slides/CSX/01-intro.tex', 'Slides/CSX/01-intro.pdf',
    'Notes/CSX/01-intro-notes.tex', 'Notes/CSX/01-intro-notes.pdf',
    'Assignments/CSX/01-intro-assignment.tex', 'Assignments/CSX/01-intro-assignment.pdf',
    'Assignments/CSX/01-intro-solutions.tex', 'Assignments/CSX/01-intro-solutions.pdf',
    'InstructorHandouts/CSX/01-intro-handout.tex',
    'Videos/CSX/01-intro-explainer-script.md',
  ];
  for (const rel of files) {
    const abs = path.join(root, rel);
    await fs.mkdir(path.dirname(abs), { recursive: true });
    await fs.writeFile(abs, rel.endsWith('.pdf') ? '%PDF-fake' : `# ${rel}\n`, 'utf8');
  }
  await fs.writeFile(path.join(root, 'syllabi/CSX.md'), '# Test Course (CSX)\n\n## Weekly schedule\n\n| Week | Topic |\n|---|---|\n| 1 | Intro |\n');
  await fs.writeFile(path.join(root, 'syllabi/CSX-lecture-schedule.md'), '# CSX — Lecture Schedule\n\n## Unit 1 (1 lecture)\n| # | Lecture title | Key subtopics | Readings | Deliverable |\n|---|---|---|---|---|\n| 1 | Welcome to the subject | Intro | — | — |\n');
  return root;
}

test('getCourseLibrary lists all materials with real files, previews and privacy', async () => {
  const root = await fixture();
  const lib = await getCourseLibrary(root, 'CSX');
  assert.equal(lib.workspace, root);
  const byFlavor = (f) => lib.items.filter((i) => i.flavor === f);

  // PDF preferred over .tex and source kept for the PDF/Source toggle
  const slides = byFlavor('slides')[0];
  assert.equal(slides.rel, 'Slides/CSX/01-intro.pdf');
  assert.equal(slides.sourceRel, 'Slides/CSX/01-intro.tex');
  assert.equal(slides.preview, 'pdf');
  assert.equal(slides.lectureTitle, 'Welcome to the subject');
  assert.equal(byFlavor('notes')[0].preview, 'pdf');

  // answer key is private; plan + course files private; storyboard text
  const key = byFlavor('assignmentKey')[0];
  assert.equal(key.visibility, 'private');
  assert.equal(byFlavor('assignment')[0].visibility, 'student');
  assert.equal(byFlavor('plans')[0].preview, 'text');
  assert.equal(byFlavor('plans')[0].visibility, 'private');
  assert.equal(byFlavor('videos')[0].label, 'Video Storyboard');
  const course = byFlavor('course').map((i) => i.label).sort();
  assert.deepEqual(course, ['Lecture Schedule', 'Syllabus']);
  assert.ok(byFlavor('handouts').length === 1);
  assert.equal(byFlavor('handouts')[0].visibility, 'private');

  // no compiled PDF -> falls back to .tex source preview
  await fs.rm(path.join(root, 'Notes/CSX/01-intro-notes.pdf'));
  const lib2 = await getCourseLibrary(root, 'CSX');
  const notes2 = lib2.items.find((i) => i.flavor === 'notes');
  assert.equal(notes2.rel, 'Notes/CSX/01-intro-notes.tex');
  assert.equal(notes2.preview, 'text');
  assert.equal(notes2.sourceRel, null);
  await fs.rm(root, { recursive: true, force: true });
});

test('API: /api/workspace and /api/courses/:code/library', async () => {
  const root = await fixture();
  const { server, token } = await startServer({ repoRoot: root, port: 0 });
  const base = `http://127.0.0.1:${server.address().port}`;
  const headers = { 'x-session-token': token };
  try {
    const ws = await (await fetch(`${base}/api/workspace`, { headers })).json();
    assert.equal(ws.root, root);
    const lib = await (await fetch(`${base}/api/courses/CSX/library`, { headers })).json();
    assert.ok(lib.items.length >= 9);
    assert.ok(lib.items.some((i) => i.label === 'Slides' && i.preview === 'pdf'));
    assert.ok(lib.items.some((i) => i.label === 'Lecture Plan'));
  } finally {
    await new Promise((r) => server.close(r));
    await fs.rm(root, { recursive: true, force: true });
  }
});
