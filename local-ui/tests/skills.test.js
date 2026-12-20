import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { parseProgressYaml, getCourseProgress } from '../server/progress.js';
import { listSkills, resolveCommand } from '../server/skills.js';
import { startServer } from '../server/app.js';

const YAML = `course: CS401
lab_mode: none            # separate Nand2Tetris track
last_updated: 2026-09-05
weeks:
  "01":
    deck: "01-intro-performance"
    stages:
      slides:     { status: deployed, score: null, note: "" }
      notes:      { status: deployed, score: null, note: "7 pp, clean compile" }
      assignment: { status: built,    score: 88,   note: "" }
      lab:        { status: skipped,  score: null, note: "Lab 1, separate track" }
      gate:       { status: absent,   score: null, note: "" }
      quarto:     { status: absent,   score: null, note: "No Quarto mirror" }
  "02":
    deck: "02-number-systems-arithmetic"
    stages:
      slides:     { status: present,  score: null, note: "" }
      lab:        { status: skipped,  score: null, note: "" }
`;

async function fixture() {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'local-ui-skills-'));
  for (const d of ['syllabi', 'Slides/CS401', 'Notes/CS401', 'Assignments/CS401', '.claude/skills/build-week', '.claude/skills/qa-notes', 'master_supporting_docs/CS401/supporting_books']) {
    await fs.mkdir(path.join(root, d), { recursive: true });
  }
  await fs.writeFile(path.join(root, 'syllabi/CS401.md'), '# Computer Organization (CS401) — B.Tech\n\n## Weekly schedule\n\n| Week | Topic |\n|---|---|\n| 1 | Performance |\n');
  await fs.writeFile(path.join(root, 'syllabi/CS401.progress.yaml'), YAML);
  await fs.writeFile(path.join(root, 'Slides/CS401/01-intro-performance.tex'), '% deck\n');
  await fs.writeFile(path.join(root, '.claude/skills/build-week/SKILL.md'), '---\nname: build-week\ndescription: Chain the per-lecture pipeline for one week. Use when user says build. More text here.\nargument-hint: "[CourseCode/week], e.g. CS401/09"\n---\n# build-week\n');
  await fs.writeFile(path.join(root, '.claude/skills/qa-notes/SKILL.md'), '---\nname: qa-notes\ndescription: Parity QA between notes and deck.\n---\n# qa-notes\n');
  return root;
}

test('parseProgressYaml: weeks, decks, stages, notes, comments', () => {
  const p = parseProgressYaml(YAML);
  assert.equal(p.course, 'CS401');
  assert.equal(p.labMode, 'none');
  assert.equal(p.weeks.length, 2);
  const w1 = p.weeks[0];
  assert.equal(w1.week, '01');
  assert.equal(w1.deck, '01-intro-performance');
  assert.equal(w1.stages.slides.status, 'deployed');
  assert.equal(w1.stages.notes.note, '7 pp, clean compile');
  assert.equal(w1.stages.assignment.score, 88);
  assert.equal(w1.stages.lab.status, 'skipped');
  assert.equal(w1.stages.quarto.note, 'No Quarto mirror');
  assert.equal(p.weeks[1].stages.slides.status, 'present');
});

test('getCourseProgress: reads registry, falls back to disk artefacts when absent', async () => {
  const root = await fixture();
  const reg = await getCourseProgress(root, 'CS401');
  assert.equal(reg.exists, true);
  assert.equal(reg.source, 'registry');
  assert.equal(reg.weeks.length, 2);

  await fs.rm(path.join(root, 'syllabi/CS401.progress.yaml'));
  const disk = await getCourseProgress(root, 'CS401');
  assert.equal(disk.exists, false);
  assert.equal(disk.source, 'disk');
  assert.equal(disk.weeks.length, 1);
  assert.equal(disk.weeks[0].deck, '01-intro-performance');
  assert.equal(disk.weeks[0].stages.slides.status, 'present');
});

test('listSkills reads frontmatter names, description and argument-hint', async () => {
  const root = await fixture();
  const skills = await listSkills(root);
  const bw = skills.find((s) => s.name === 'build-week');
  assert.ok(bw);
  assert.equal(bw.workflow, 'build-week');
  assert.match(bw.argumentHint, /CS401\/09/);
  assert.ok(bw.description.length <= 180);
  assert.equal(skills.find((s) => s.name === 'qa-notes').workflow, 'skill-command');
});

test('resolveCommand maps wrapped skills and passes other skills through as typed', async () => {
  const root = await fixture();
  const bw = await resolveCommand(root, '/build-week CS401/09', 'CS401');
  assert.deepEqual(bw, { workflow: 'build-week', courseCode: 'CS401', lecture: '09', topic: undefined, options: {} });

  const notes = await resolveCommand(root, '/qa-notes CS401/01-intro-performance', 'CS401');
  assert.equal(notes.workflow, 'skill-command');
  assert.equal(notes.courseCode, 'CS401');
  assert.equal(notes.options.command, '/qa-notes CS401/01-intro-performance');

  const syl = await resolveCommand(root, '/syllabus CS401 --weeks 12 --alignment GATE', '');
  assert.equal(syl.workflow, 'syllabus');
  assert.equal(syl.options.examAlignment, 'GATE');

  await assert.rejects(() => resolveCommand(root, '/nope CS401/01', 'CS401'), (e) => e.status === 400 && /Unknown skill/.test(e.message));
  // Non-teaching skills may run course-less (Research view, general workspace);
  // teaching workflows still require a course code (see research-command.test.js).
  const general = await resolveCommand(root, '/qa-notes 01-intro', '');
  assert.equal(general.workflow, 'skill-command');
  assert.equal(general.courseCode, '');
});

test('API: /api/skills and /api/courses/:code/progress', async () => {
  const root = await fixture();
  const { server, token } = await startServer({ repoRoot: root, port: 0 });
  const base = `http://127.0.0.1:${server.address().port}`;
  try {
    const headers = { 'x-session-token': token };
    const sk = await (await fetch(`${base}/api/skills`, { headers })).json();
    assert.ok(sk.skills.some((s) => s.name === 'build-week'));
    const pr = await (await fetch(`${base}/api/courses/CS401/progress`, { headers })).json();
    assert.equal(pr.exists, true);
    assert.equal(pr.weeks[0].deck, '01-intro-performance');
    assert.equal(pr.weeks[0].stages.assignment.score, 88);
    const ro = await (await fetch(`${base}/api/runner-options`, { headers })).json();
    assert.ok(ro.runners['claude-code'].models.some((m) => m.value === 'opus'));
    assert.ok(ro.runners['claude-code'].variants.some((v) => v.value === 'high'));
    assert.ok(ro.runners.opencode && ro.runners.codex);
  } finally {
    await new Promise((r) => server.close(r));
    await fs.rm(root, { recursive: true, force: true });
  }
});
