import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { seedSampleCourse } from '../server/sample-course.js';
import { classifyArtifact, lectureArtifacts } from '../server/courses.js';

async function tmpRepo() {
  return fs.mkdtemp(path.join(os.tmpdir(), 'local-ui-sample-'));
}

test('sample course: seeds CS502 syllabus + lectures, idempotent, key stays private', async () => {
  const root = await tmpRepo();
  const first = await seedSampleCourse(root);
  assert.equal(first.code, 'CS502');
  assert.equal(first.created, true);
  assert.ok(first.files >= 20, `seed files: ${first.files}`);
  assert.equal(first.lectures, 3);

  const syllabus = await fs.readFile(path.join(root, 'syllabi/CS502.md'), 'utf8');
  assert.match(syllabus, /Operating Systems/i);

  const { lectures } = await lectureArtifacts(root, 'CS502');
  const l5 = lectures.find((l) => l.number === '05');
  assert.ok(l5, 'lecture 05 present');
  assert.ok(l5.artifacts.slides?.length, 'slides seeded');
  assert.ok(l5.artifacts.notes?.length, 'notes seeded');
  assert.ok(l5.artifacts.assignments?.some((f) => f.includes('solutions')), 'answer key seeded');

  assert.equal(classifyArtifact('Assignments/CS502/05-process-concept-pcb-solutions.tex').visibility, 'private');
  assert.equal(classifyArtifact('Slides/CS502/05-process-concept-pcb.tex').visibility, 'student');

  const second = await seedSampleCourse(root);
  assert.equal(second.created, false);
  assert.equal(second.reason, 'exists');
});
