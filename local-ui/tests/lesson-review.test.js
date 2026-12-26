import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { startServer } from '../server/app.js';
import { review, recordBuilt, clarity, local } from '../server/review.js';
import { captionRows } from '../server/scene-review.js';
import { parseFrames, buildPptx } from '../server/pptx-export.js';

const lesson = { code: 'CSX', lecture: '01-demo' };
const tex = String.raw`\begin{frame}{Demo}
CPU is defined as a processor. See p. 5.
Second statement p. 5.
\end{frame}`;
function fixture(t) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'ae-review-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  for (const sub of [
    'Slides/CSX',
    'Notes/CSX',
    'CompetitiveExam/CSX',
    'syllabi',
    'docs',
    'Courses/CSX',
    'master_supporting_docs',
  ])
    fs.mkdirSync(path.join(root, sub), { recursive: true });
  fs.writeFileSync(root + '/Slides/CSX/01-demo.tex', tex);
  fs.writeFileSync(root + '/Notes/CSX/01-demo.tex', 'old notes');
  return root;
}
test('deck review uses ordered frames, prerequisite terms and nearby examples', () => {
  assert.deepEqual(
    clarity(tex).issues.map((i) => i.problem),
    ['First use of CPU', 'Definition without a nearby example'],
  );
  assert.equal(clarity(tex + '\n\\begin{frame}{Example}\nCPU\n\\end{frame}', ['CPU']).issues.length, 0);
});
test('history distinguishes untracked, edited and affected artifacts and rejects stale confirmation', async (t) => {
  const root = fixture(t);
  const initial = await review(root, lesson);
  assert.ok(initial.outputs.every((x) => x.status === 'Unknown'));
  assert.equal(initial.claims.length, 2);
  assert.notEqual(initial.claims[0].id, initial.claims[1].id);
  await recordBuilt(root, lesson.code, lesson.lecture, {});
  fs.appendFileSync(root + '/Slides/CSX/01-demo.tex', '% revision');
  const after = await review(root, lesson);
  assert.equal(after.outputs.find((x) => x.kind === 'notes').status, 'Review needed');
  assert.equal(after.outputs.find((x) => x.kind === 'slides').status, 'Edited');
  await assert.rejects(
    review(root, { ...lesson, accept: initial.outputs[0].name, version: initial.version }),
    /changed/,
  );
  assert.throws(() => local(root, '../file'));
});
test('timed captions flag high reading load and multiline wrapping', () => {
  const rows = captionRows(
    '1\n00:00:00,500 --> 00:00:01,500\nThis takes time to read.\n\n2\n00:00:02,000 --> 00:00:15,000\nA\nB\nC',
  );
  assert.equal(rows[0].start, 0.5);
  assert.ok(rows.every((c) => c.risk));
});
test('PowerPoint review reports figure loss and includes image relationships in page mode', () => {
  const result = parseFrames(tex.replace('CPU', '\\includegraphics{x}'));
  assert.ok(result.frames[0].risks.includes('Figure replaced'));
  const archive = buildPptx([{ title: 'Page', image: Buffer.from('test'), w: 800, h: 600 }]);
  assert.ok(archive.includes('ppt/media/page0.png'));
});
test('API keeps quiz exclusions private and requires acknowledgement for both formats', async (t) => {
  const root = fixture(t);
  const prefix = root + '/CompetitiveExam/CSX/01-demo-';
  const q = Array.from(
    { length: 12 },
    (_, i) => '\\item[\\textbf{Q' + (i + 1) + '}] \\textbf{[NAT]} Compute the result.',
  ).join('\n');
  const a = Array.from(
    { length: 10 },
    (_, i) => '\\item[\\textbf{Q' + (i + 1) + '}] \\textbf{4098.} private feedback',
  ).join('\n');
  fs.writeFileSync(prefix + 'questions.tex', q);
  fs.writeFileSync(prefix + 'questions.pdf', '%PDF');
  fs.writeFileSync(prefix + 'answers.tex', a);
  const { server, token } = await startServer({ repoRoot: root, port: 0 });
  t.after(() => server.close());
  const url = 'http://127.0.0.1:' + server.address().port + '/api/';
  const get = (p) => fetch(url + p, { headers: { 'x-session-token': token } });
  for (const format of ['qti', 'moodle']) {
    const route = 'courses/CSX/' + format + '-quiz';
    const result = await (await get(route + '?review=1')).json();
    assert.equal(result.questions, 10);
    assert.equal(result.report.items.filter((i) => i.reason).length, 2);
    assert.doesNotMatch(JSON.stringify(result), /4098|private feedback/);
    assert.equal((await get(route)).status, 409);
    assert.equal((await get(route + '?accept=' + result.token)).status, 200);
  }
  fs.unlinkSync(prefix + 'answers.tex');
  const missing = await (await get('courses/CSX/qti-quiz?review=1')).json();
  assert.equal(missing.report.files.length, 1);
  assert.equal(missing.questions, 0);
});

test('schedule ignores Title headers and selects the exact deck before fuzzy matches', async () => {
  const { parseLectureSchedule } = await import('../server/courses.js');
  const data = parseLectureSchedule('## Unit 1\n| Lecture | Title |\n|:---|:---|\n| 02 | CPU scheduling |', [
    { number: '01', id: '01-cpu', slug: 'cpu' },
    { number: '02', id: '02-cpu-scheduling', slug: 'cpu-scheduling' },
  ]);
  assert.equal(data.total, 1);
  assert.equal(data.units[0].lectures[0].builtLectureId, '02-cpu-scheduling');
});
