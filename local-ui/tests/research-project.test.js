import { test } from 'node:test';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import { listSkills, resolveCommand } from '../server/skills.js';
import { buildPrompt } from '../server/runners/prompts.js';

const root = fileURLToPath(new URL('../../', import.meta.url));
test('guided research is discoverable without an active course', async () => {
  const skills = await listSkills(root);
  assert.equal(skills.find(s => s.name === 'research-project')?.workflow, 'skill-command');
});
for (const stage of ['Survey', 'Gaps', 'Draft']) {
  test(stage + ' preserves structured inputs and keeps teaching instructions out', async () => {
    const request = { stage, topic: 'Feedback & learning', evidence: 'Research/a b.csv\n10.1234/example' };
    const command = '/research-project ' + JSON.stringify(request);
    const spec = await resolveCommand(root, command);
    assert.equal(spec.options.command, command);
    const prompt = buildPrompt(spec.workflow, spec);
    assert.ok(prompt.includes(command));
    assert.match(prompt, /research-project\/SKILL.md/);
    assert.match(prompt, /Never invent sources/);
    assert.doesNotMatch(prompt, /Beamer|NON-INTERACTIVE RUN/);
  });
}
