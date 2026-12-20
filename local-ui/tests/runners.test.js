import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ClaudeCodeAdapter } from '../server/runners/claude.js';
import { CodexCliAdapter } from '../server/runners/codex.js';
import { OpenCodeAdapter } from '../server/runners/opencode.js';
import { mapLineToStage, extractEventText, augmentedPath, managedToolBinDir, pythonCandidatesFor, findOnPath } from '../server/runners/base.js';
import { buildPrompt, listWorkflows } from '../server/runners/prompts.js';
import { JobLock } from '../server/jobs.js';

test('augmentedPath: managed bin first, then existing PATH and platform tool dirs, deduped', () => {
  const env = { PATH: '/usr/bin:/opt/homebrew/bin' };
  const parts = augmentedPath(env).split(':');
  assert.equal(parts[0], managedToolBinDir(env)); // AcadEng-managed binaries win (matches desktop/main.cjs)
  assert.ok(parts.includes('/usr/bin'));
  assert.ok(parts.includes('/opt/homebrew/bin'));
  assert.ok(parts.some((x) => x.endsWith('.local/bin')));
  assert.equal(new Set(parts).size, parts.length);
  assert.ok(augmentedPath({ PATH: '' }).includes('/opt/homebrew/bin'));
  if (process.platform === 'darwin') {
    // MacTeX/BasicTeX xelatex lives behind this symlink; GUI PATHs lack it.
    assert.ok(parts.includes('/Library/TeX/texbin'));
  }
});

test('python candidates are platform-correct (winget Python is python.exe/py.exe, not python3)', () => {
  // Newer interpreters first: Prompt2Render/numpy>=2 need Python >= 3.10, and
  // bare `python3` on many machines is still 3.9.
  const win = pythonCandidatesFor('win32');
  assert.deepEqual(win.map((c) => c.cmd), ['py', 'py', 'python3', 'python', 'py']);
  assert.deepEqual(win[0].args, ['-3.12']);
  assert.deepEqual(win[1].args, ['-3.11']);
  assert.deepEqual(pythonCandidatesFor('darwin').map((c) => c.cmd), ['python3.12', 'python3.11', 'python3', 'python']);
  assert.deepEqual(pythonCandidatesFor('linux').map((c) => c.cmd), ['python3.12', 'python3.11', 'python3', 'python']);
});

test('findOnPath resolves a known system binary without a shell', () => {
  const found = findOnPath(process.platform === 'win32' ? 'cmd' : 'env');
  assert.ok(found.length > 0, 'expected a resolved absolute path');
  assert.ok(found.includes('env') || found.includes('cmd'));
});

test('Claude Code command: non-interactive stream-json, NO --bare (subscription session preserved)', () => {
  const { cmd, args } = new ClaudeCodeAdapter('/repo').buildCommand('do the thing');
  assert.equal(cmd, 'claude');
  assert.deepEqual(args, ['-p', 'do the thing', '--output-format', 'stream-json', '--verbose', '--permission-mode', 'acceptEdits']);
  assert.ok(!args.includes('--bare'));
});

test('Codex command: exec --json --skip-git-repo-check --sandbox workspace-write', () => {
  const { cmd, args } = new CodexCliAdapter('/repo').buildCommand('do the thing');
  assert.equal(cmd, 'codex');
  assert.deepEqual(args, ['exec', 'do the thing', '--json', '--skip-git-repo-check', '--sandbox', 'workspace-write']);
});

test('OpenCode command: run --format json', () => {
  const { cmd, args } = new OpenCodeAdapter('/repo').buildCommand('do the thing');
  assert.equal(cmd, 'opencode');
  assert.deepEqual(args, ['run', 'do the thing', '--format', 'json']);
});

test('stage mapping turns runner chatter into faculty-readable stages', () => {
  assert.equal(mapLineToStage('Indexing Hamacher chapters'), 'Indexing Chapters');
  assert.equal(mapLineToStage('Running the 4-agent critique now'), 'Multi-Agent Review');
  assert.equal(mapLineToStage('Compiling with XeLaTeX'), 'Compiling XeLaTeX');
  assert.equal(mapLineToStage('something unrelated happens'), null);
});

test('extractEventText pulls human text out of JSON stream events', () => {
  const line = JSON.stringify({ type: 'assistant', message: { content: [{ type: 'text', text: 'Drafting Beamer Slides' }] } });
  assert.match(extractEventText(line), /Drafting Beamer Slides/);
  assert.match(extractEventText('plain log line'), /plain log line/);
  const oc = JSON.stringify({ type: 'text', part: { type: 'text', text: 'Compiling XeLaTeX now' } });
  assert.match(extractEventText(oc), /Compiling XeLaTeX now/);
});

test('model & variant flags map to each CLI correctly', () => {
  const claude = new ClaudeCodeAdapter('/repo').buildCommand('p', { model: 'opus', variant: 'high' });
  assert.deepEqual(claude.args.slice(-4), ['--model', 'opus', '--effort', 'high']);
  const oc = new OpenCodeAdapter('/repo').buildCommand('p', { model: 'anthropic/claude-sonnet-5', variant: 'max' });
  assert.deepEqual(oc.args.slice(-2), ['--model', 'anthropic/claude-sonnet-5#max']);
  const ocNoVariant = new OpenCodeAdapter('/repo').buildCommand('p', { model: 'anthropic/claude-sonnet-5', variant: '' });
  assert.deepEqual(ocNoVariant.args.slice(-2), ['--model', 'anthropic/claude-sonnet-5']);
  const codex = new CodexCliAdapter('/repo').buildCommand('p', { model: 'gpt-5-codex', variant: 'medium' });
  assert.deepEqual(codex.args.slice(-4), ['--model', 'gpt-5-codex', '-c', 'model_reasoning_effort=medium']);
});

test('prompts: every workflow names its skill and the repo conventions', () => {
  const ctx = { courseCode: 'CS502', lecture: '08-cpu-scheduling-basics' };
  for (const wf of listWorkflows()) {
    const p = buildPrompt(wf.id, ctx);
    assert.match(p, /NEVER copy solution keys/, wf.id);
    assert.match(p, /--no-shell-escape/, wf.id);
    assert.match(p, /NON-INTERACTIVE RUN/, wf.id);
  }
  assert.match(buildPrompt('build-week', ctx), /\/build-week CS502\/08-cpu-scheduling-basics/);
  assert.match(buildPrompt('create-lecture', ctx), /\/create-lecture CS502\/08-cpu-scheduling-basics/);
  const video = buildPrompt('explainer-video', { ...ctx, options: { videoTrack: 'Manim', duration: '60-90s micro-explainer' } });
  assert.match(video, /Manim/);
  assert.match(video, /60-90s micro-explainer/);
  assert.match(video, /<section-index>/);
  assert.match(video, /finish <slug> --no-burn/);
  assert.match(video, /SAME run/);
  assert.doesNotMatch(video, /STOP for my approval/);
  assert.match(video, /Videos\/CS502\//);
  assert.doesNotMatch(buildPrompt('create-lecture', ctx), /Pause after the outline/i);
  assert.throws(() => buildPrompt('nope', ctx), /Unknown workflow/);
});

test('JobLock: one writer per course, other courses unaffected', () => {
  const lock = new JobLock();
  assert.equal(lock.tryAcquire('CS502', 'job-1'), true);
  assert.equal(lock.tryAcquire('CS502', 'job-2'), false);
  assert.equal(lock.holder('CS502'), 'job-1');
  assert.equal(lock.tryAcquire('CS301', 'job-3'), true);
  lock.release('CS502', 'job-2'); // wrong owner: no-op
  assert.equal(lock.holder('CS502'), 'job-1');
  lock.release('CS502', 'job-1');
  assert.equal(lock.tryAcquire('CS502', 'job-4'), true);
});

test('course commands preserve term suffixes and the selected lecture', async () => {
  const { resolveCommand } = await import('../server/skills.js');
  for (const code of ['CS502-B', 'CS502_F']) {
    const spec = await resolveCommand('.', '/course-explainer-video ' + code + '/05-threads');
    assert.equal(spec.courseCode, code);
    assert.equal(spec.lecture, '05-threads');
  }
});
