import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { parseLectureSchedule, getLectureSchedule, slugifyTitle } from '../server/courses.js';
import { buildPrompt } from '../server/runners/prompts.js';

const SAMPLE = `# CS401 — Lecture Schedule
> 5 lectures · 2 units · 2 weeks at 3/week · aligned to University BoS

## Unit I — Performance & arithmetic (3 lectures)
| # | Lecture title | Key subtopics | Readings | Deliverable |
|---|---|---|---|---|
| 1 | Measuring performance | Amdahl's Law; clock rate | Hamacher Ch. 1 | Slides |
| 2 | Number systems & ALU | Booth's algorithm | Mano Ch. 1 | Slides + Lab |
| 3 | IEEE 754 deep dive | Rounding; exceptions | Stallings Ch. 9 | **Class Test 1** |

## Unit II — Control & I/O (2 lectures)
| # | Lecture title | Key subtopics | Readings | Deliverable |
|---|---|---|---|---|
| 4 | Hardwired control | Control steps | Mano Ch. 5 | Slides |
| 5 | Interrupts & DMA | Polling vs interrupts | Hamacher Ch. 3 | Assignment 3 |

## Sequencing notes
- Unit I test lands in week 1 — keep lecture 3 light.
- Pair lecture 5 with the DMA lab.
`;

test('parseLectureSchedule: units, counts, cells, notes', () => {
  const built = [{ id: 'ieee-754-deep-dive', slug: 'ieee-754-deep-dive', number: '03' }];
  const s = parseLectureSchedule(SAMPLE, built);
  assert.equal(s.total, 5);
  assert.equal(s.units.length, 2);
  assert.equal(s.units[0].unit, 'Unit I — Performance & arithmetic');
  assert.equal(s.units[0].lecturesExpected, 3);
  assert.equal(s.units[0].lectures[1].title, 'Number systems & ALU');
  assert.equal(s.units[0].lectures[1].readings, 'Mano Ch. 1');
  assert.equal(s.units[1].lectures[0].number, 4);
  assert.equal(s.notes.length, 2);
  // built-artifact matching by slug
  assert.equal(s.built, 1);
  assert.equal(s.units[0].lectures[2].builtLectureId, 'ieee-754-deep-dive');
  assert.equal(s.units[0].lectures[0].builtLectureId, null);
});

test('parseLectureSchedule: empty/garbage markdown yields no units', () => {
  const s = parseLectureSchedule('no tables here\n');
  assert.equal(s.total, 0);
  assert.deepEqual(s.units, []);
});

test('slugifyTitle normalises lecture titles to slugs', () => {
  assert.equal(slugifyTitle('IEEE 754: Representation & Arithmetic'), 'ieee-754-representation-arithmetic');
  assert.equal(slugifyTitle('Lecture 07 — Cache Mapping'), 'cache-mapping');
});

test('getLectureSchedule: missing file -> exists:false; present -> parsed', async () => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'local-ui-schedule-'));
  await fs.mkdir(path.join(root, 'syllabi'), { recursive: true });
  const missing = await getLectureSchedule(root, 'CS401');
  assert.equal(missing.exists, false);
  assert.equal(missing.path, 'syllabi/CS401-lecture-schedule.md');

  await fs.writeFile(path.join(root, 'syllabi', 'CS401-lecture-schedule.md'), SAMPLE, 'utf8');
  const got = await getLectureSchedule(root, 'CS401');
  assert.equal(got.exists, true);
  assert.equal(got.total, 5);
  assert.ok(got.generatedAt);
});

test('lecture-schedule prompt carries the exact per-unit allocation', () => {
  const prompt = buildPrompt('lecture-schedule', {
    courseCode: 'CS401',
    options: {
      allocation: JSON.stringify([
        { unit: 'Unit I — Performance (weeks 1-3)', lectures: 9 },
        { unit: 'Unit II — Control (weeks 4-7)', lectures: 12 },
      ]),
      perWeek: '3', weeks: '12', examAlignment: 'University BoS',
    },
  });
  assert.match(prompt, /exactly 9 lecture\(s\)/);
  assert.match(prompt, /exactly 12 lecture\(s\)/);
  assert.match(prompt, /Total: exactly 21 lectures/);
  assert.match(prompt, /syllabi\/CS401-lecture-schedule\.md/);
  assert.match(prompt, /never invent a page/);
});
