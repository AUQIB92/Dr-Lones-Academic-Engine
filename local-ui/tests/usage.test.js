import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createUsageAccumulator, recordUsage, loadUsage } from '../server/usage.js';
import { startServer } from '../server/app.js';

test('usage accumulator: OpenCode step_finish tokens + cost', () => {
  const acc = createUsageAccumulator();
  acc.consumeLine(JSON.stringify({ type: 'step_finish', part: { type: 'step-finish', cost: 0.001379256, tokens: { input: 9132, output: 2, reasoning: 8, cache: { read: 1152, write: 0 } } } }));
  acc.consumeLine('not json');
  const s = acc.summary();
  assert.equal(s.inputTokens, 9132);
  assert.equal(s.outputTokens, 2);
  assert.equal(s.reasoningTokens, 8);
  assert.equal(s.cacheReadTokens, 1152);
  assert.equal(s.totalTokens, 10294);
  assert.equal(s.costUsd, 0.001379);
  assert.equal(s.requests, 1);
});

test('usage accumulator: Claude result aggregate wins over assistant messages (deduped)', () => {
  const acc = createUsageAccumulator();
  acc.consumeLine(JSON.stringify({ type: 'assistant', message: { id: 'm1', usage: { input_tokens: 10, output_tokens: 5, cache_read_input_tokens: 100, cache_creation_input_tokens: 20 } } }));
  acc.consumeLine(JSON.stringify({ type: 'assistant', message: { id: 'm1', usage: { input_tokens: 10, output_tokens: 5 } } })); // duplicate event
  acc.consumeLine(JSON.stringify({ type: 'result', total_cost_usd: 0.0123, usage: { input_tokens: 10, output_tokens: 5, cache_read_input_tokens: 100, cache_creation_input_tokens: 20 } }));
  const s = acc.summary();
  assert.equal(s.inputTokens, 10);
  assert.equal(s.outputTokens, 5);
  assert.equal(s.cacheReadTokens, 100);
  assert.equal(s.cacheWriteTokens, 20);
  assert.equal(s.totalTokens, 135);
  assert.equal(s.costUsd, 0.0123);
});

test('ledger: recordUsage accumulates totals, byCourse and byRunner', () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'ae-usage-'));
  recordUsage(root, { id: 'a', at: '2026-01-01T00:00:00Z', courseCode: 'HIST101', workflow: 'skill:create-lecture', runner: 'opencode', label: '/create-lecture HIST101/01', status: 'done', usage: { inputTokens: 1000, outputTokens: 200, reasoningTokens: 0, cacheReadTokens: 300, cacheWriteTokens: 0, totalTokens: 1500, costUsd: 0.004 } });
  recordUsage(root, { id: 'b', at: '2026-01-01T01:00:00Z', courseCode: 'HIST101', workflow: 'skill:lecture-notes', runner: 'opencode', label: '/lecture-notes', status: 'done', usage: { inputTokens: 500, outputTokens: 100, reasoningTokens: 10, cacheReadTokens: 0, cacheWriteTokens: 20, totalTokens: 630, costUsd: 0.002 } });
  recordUsage(root, { id: 'c', at: '2026-01-01T02:00:00Z', courseCode: 'BIO201', workflow: 'syllabus', runner: 'claude-code', label: '/syllabus BIO201', status: 'failed', usage: { inputTokens: 40, outputTokens: 10, reasoningTokens: 0, cacheReadTokens: 0, cacheWriteTokens: 0, totalTokens: 50, costUsd: 0.001 } });
  const led = loadUsage(root);
  assert.equal(led.total.jobs, 3);
  assert.equal(led.total.totalTokens, 2180);
  assert.equal(led.total.costUsd, 0.007);
  assert.equal(led.byCourse.HIST101.jobs, 2);
  assert.equal(led.byCourse.HIST101.totalTokens, 2130);
  assert.equal(led.byCourse.BIO201.costUsd, 0.001);
  assert.equal(led.byRunner.opencode.jobs, 2);
  assert.equal(led.byRunner['claude-code'].jobs, 1);
  assert.equal(led.entries.length, 3);
  assert.equal(led.entries[0].id, 'c'); // newest first
  assert.ok(fs.existsSync(path.join(root, '.studio', 'usage.json')));
});

test('API: GET /api/usage returns zeroed ledger, then recorded runs', async () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'ae-usage-api-'));
  fs.mkdirSync(path.join(root, 'syllabi'), { recursive: true });
  const { server, token } = await startServer({ repoRoot: root, port: 0 });
  const base = `http://127.0.0.1:${server.address().port}`;
  const headers = { 'x-session-token': token };
  try {
    const empty = await (await fetch(`${base}/api/usage`, { headers })).json();
    assert.equal(empty.total.jobs, 0);
    recordUsage(root, { id: 'x', courseCode: 'MATH101', workflow: 'lecture-plan', runner: 'opencode', label: 'plan', status: 'done', usage: { inputTokens: 10, outputTokens: 5, cacheReadTokens: 0, cacheWriteTokens: 0, totalTokens: 15, costUsd: 0.002 } });
    const after = await (await fetch(`${base}/api/usage`, { headers })).json();
    assert.equal(after.total.jobs, 1);
    assert.equal(after.total.totalTokens, 15);
    assert.equal(after.entries[0].courseCode, 'MATH101');
  } finally {
    await new Promise((r) => server.close(r));
    fs.rmSync(root, { recursive: true, force: true });
  }
});
