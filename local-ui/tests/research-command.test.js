import { test } from 'node:test';
import assert from 'node:assert/strict';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { resolveCommand } from '../server/skills.js';
import { buildPrompt } from '../server/runners/prompts.js';

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');

test('research skills run course-less (general workspace)', async () => {
  const spec = await resolveCommand(repoRoot, '/lit-review attention mechanisms', '');
  assert.equal(spec.workflow, 'skill-command');
  assert.equal(spec.courseCode, '');
  assert.equal(spec.options.skill, 'lit-review');
});

test('teaching workflows still require a course code', async () => {
  await assert.rejects(() => resolveCommand(repoRoot, '/create-lecture', ''), /Course code is required/);
  const spec = await resolveCommand(repoRoot, '/create-lecture CS502/05', '');
  assert.equal(spec.workflow, 'create-lecture');
  assert.equal(spec.courseCode, 'CS502');
  assert.equal(spec.lecture, '05');
});

test('skill-command prompt omits the Course line when course-less', () => {
  const prompt = buildPrompt('skill-command', { courseCode: '', options: { command: '/lit-review attention' } });
  assert.match(prompt, /general workspace/);
  assert.doesNotMatch(prompt, /Course: \n/);
  assert.doesNotMatch(prompt, /undefined/);
});
