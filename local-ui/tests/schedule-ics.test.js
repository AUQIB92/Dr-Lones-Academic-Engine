import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { collectScheduleIcs } from '../server/schedule-ics.js';

const SCHEDULE = `# CSX — Lecture Schedule
> 4 lectures · 2 units · 2 weeks

## Unit I — Foundations (2 lectures)

| # | Lecture title | Key subtopics | Readings | Deliverable |
|---|---|---|---|---|
| 1 | Intro concepts | basics; terms | Stallings 1e | — |
| 2 | Core mechanisms | deep dive | Stallings 2e | **Assignment 1 issued** |

## Unit II — Advanced (2 lectures)

| # | Lecture title | Key subtopics | Readings | Deliverable |
|---|---|---|---|---|
| 3 | Hard topic I | widgets | Stallings 3e | — |
| 4 | Hard topic II | gadgets | Stallings 4e | **Class Test 1** |
`;

async function tmpRepo() {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'local-ui-ics-'));
  await fs.mkdir(path.join(root, 'syllabi'), { recursive: true });
  await fs.writeFile(path.join(root, 'syllabi/CSX-lecture-schedule.md'), SCHEDULE);
  return root;
}

test('collectScheduleIcs lays lectures onto Mon/Wed pattern from start date', async () => {
  assert.equal(new Date(Date.UTC(2026, 0, 5)).getUTCDay(), 1); // 2026-01-05 is a Monday
  const root = await tmpRepo();
  try {
    const out = await collectScheduleIcs(root, 'CSX', { start: '2026-01-05', days: '1,3', time: '09:30', mins: '90' });
    assert.equal(out.filename, 'CSX-schedule.ics');
    assert.equal(out.events, 4);
    const ics = out.buffer.toString('utf8');
    assert.match(ics, /BEGIN:VCALENDAR/);
    const starts = [...ics.matchAll(/DTSTART:(\d{8}T\d{6})/g)].map((m) => m[1]);
    assert.deepEqual(starts, ['20260105T093000', '20260107T093000', '20260112T093000', '20260114T093000']);
    assert.match(ics, /SUMMARY:CSX L1: Intro concepts/);
    assert.match(ics, /DURATION:PT90M/);
    assert.match(ics, /Deliverable: Assignment 1 issued/);
    assert.ok(ics.includes('\r\n'));
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('collectScheduleIcs validates params and missing schedule', async () => {
  const root = await tmpRepo();
  try {
    await assert.rejects(() => collectScheduleIcs(root, 'CSX', { days: '1,3' }), /start=YYYY-MM-DD/);
    await assert.rejects(() => collectScheduleIcs(root, 'CSX', { start: '2026-13-40', days: '1' }), /Invalid start date/);
    await assert.rejects(() => collectScheduleIcs(root, 'CSX', { start: '2026-01-05', days: '8,9' }), /days=/);
    await assert.rejects(() => collectScheduleIcs(root, 'CSX', { start: '2026-01-05', days: '1', time: '25:00' }), /time=HH:MM/);
    await assert.rejects(() => collectScheduleIcs(root, 'CSZZ', { start: '2026-01-05', days: '1' }), /No lecture schedule/);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});
