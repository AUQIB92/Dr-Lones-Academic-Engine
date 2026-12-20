import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { clearBuildQueue, readBuildQueue, writeBuildQueue } from '../server/build-queue.js';

test('build queue persists, updates progress, clears', async () => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'local-ui-bq-'));
  try {
    assert.equal(await readBuildQueue(root, 'CSX'), null);

    const q1 = await writeBuildQueue(root, 'CSX', { lectures: ['01-intro', '02-next', '03-third'], completed: [], current: '01-intro' });
    assert.equal(q1.code, 'CSX');
    assert.equal(q1.lectures.length, 3);
    assert.ok(q1.startedAt);

    const q2 = await writeBuildQueue(root, 'CSX', { lectures: ['01-intro', '02-next', '03-third'], completed: ['01-intro'], current: '02-next' });
    assert.deepEqual(q2.completed, ['01-intro']);
    assert.equal(q2.startedAt, q1.startedAt); // original start preserved across updates

    const read = await readBuildQueue(root, 'CSX');
    assert.deepEqual(read.completed, ['01-intro']);
    assert.equal(read.current, '02-next');
    // On disk under .studio, out of published trees.
    assert.ok(await fs.stat(path.join(root, '.studio/build-queue-CSX.json')));

    await clearBuildQueue(root, 'CSX');
    assert.equal(await readBuildQueue(root, 'CSX'), null);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('writeBuildQueue validates input and sanitizes junk', async () => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'local-ui-bq-'));
  try {
    await assert.rejects(() => writeBuildQueue(root, 'CSX', { lectures: [] }), /non-empty/);
    await assert.rejects(() => writeBuildQueue(root, '../evil', { lectures: ['01-x'] }), /Invalid course code/);
    // Completed ids not in lectures are dropped; non-string current nulled.
    const q = await writeBuildQueue(root, 'CSX', { lectures: ['01-x'], completed: ['99-nope'], current: 42 });
    assert.deepEqual(q.completed, []);
    assert.equal(q.current, null);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});
