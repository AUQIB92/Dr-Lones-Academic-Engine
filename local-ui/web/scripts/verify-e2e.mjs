/**
 * End-to-end instructor journey against a running studio:
 *   syllabus upload (.md) → preview → import course (units+lectures, repo
 *   syllabi/<CODE>.md bridge) → queue UNIT generation job → daemon dispatch
 *   (dry-run) → callback marks lectures ready → queue LECTURE job → publish
 *   → enroll.
 *
 * Prerequisites for dispatch legs: the web tier must be started with
 *   EXECUTION_DAEMON_URL set (local: http://127.0.0.1:<daemonPort>,
 *   container default http://daemon:4311) and EXECUTION_SECRET set on BOTH
 *   tiers, then run with the same EXECUTION_SECRET in this shell only if
 *   you need the callback leg — the daemon calls back by itself.
 *
 * Optional REAL generation (spawns your local CLI, costs tokens/time):
 *   E2E_REAL=1 E2E_RUNNER=claude-code npm --prefix web run verify:e2e
 *
 * Env: E2E_BASE_URL (default http://127.0.0.1:4310), E2E_EXPECT_REPO=1 to
 * require syllabi/<CODE>.md on disk (local stack), E2E_TIMEOUT_MS.
 */
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';

const BASE = (process.env.E2E_BASE_URL || 'http://127.0.0.1:4310').replace(/\/$/, '');
const REAL = process.env.E2E_REAL === '1';
const RUNNER = process.env.E2E_RUNNER || 'claude-code';
const TIMEOUT_MS = Number(process.env.E2E_TIMEOUT_MS || 10 * 60 * 1000);
const EXPECT_REPO = process.env.E2E_EXPECT_REPO === '1';
let cookie = '';
let passed = 0;

function ok(label) { passed++; console.log(`  ✓ ${label}`); }
async function call(pathname, { method = 'GET', body, headers = {} } = {}) {
  const res = await fetch(`${BASE}${pathname}`, {
    method,
    headers: { 'content-type': 'application/json', ...(cookie ? { cookie } : {}), ...headers },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  const setCookie = res.headers.get('set-cookie');
  if (setCookie) cookie = setCookie.split(';')[0];
  const data = await res.json().catch(() => ({}));
  return { status: res.status, data };
}
function assert(cond, label, extra = '') {
  if (!cond) { console.error(`  ✗ ${label} ${extra}`); process.exit(1); }
  ok(label);
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function pollReady(courseId, predicate, label) {
  // The dispatch ack can report "done" (dry-run) a beat before the daemon
  // callback marks items ready — poll the course until the callback lands.
  const deadline = Date.now() + Math.min(TIMEOUT_MS, 120000);
  while (Date.now() < deadline) {
    const r = await call(`/api/v1/courses/${courseId}`);
    const items = r.data.course?.items || [];
    if (predicate(items)) return items;
    await sleep(1500);
  }
  throw new Error(`timeout waiting for ${label}`);
}

async function pollJob(predicate, label) {
  const deadline = Date.now() + TIMEOUT_MS;
  while (Date.now() < deadline) {
    const r = await call('/api/v1/jobs');
    const job = (r.data.jobs || []).find(predicate);
    if (job && (job.status === 'done' || job.status === 'failed')) return job;
    await sleep(3000);
  }
  throw new Error(`timeout waiting for ${label}`);
}

const suffix = crypto.randomUUID().slice(0, 6).toUpperCase();
const CODE = `E2E${suffix}`; // e.g. E2EAB12CD — matches daemon course-code pattern
const email = `e2e-${suffix.toLowerCase()}@university.edu`;
const testPassword = crypto.randomBytes(32).toString('base64url');
const SYLLABUS = [
  `# Operating Systems Practice (${CODE})`, '',
  '## Unit 1: Processes and Threads',
  '- Process lifecycle and states', '- Threads and concurrency basics', '',
  '## Unit 2: CPU Scheduling',
  '- FCFS, SJF and round robin', '- SRTF and priority scheduling', '',
].join('\n');
const b64 = Buffer.from(SYLLABUS, 'utf8').toString('base64');

console.log(`E2E generation journey at ${BASE} (course ${CODE}${REAL ? `, REAL runner=${RUNNER}` : ', dry-run dispatch'})`);

let r = await call('/api/v1/auth/signup', { method: 'POST', body: { name: 'E2E Instructor', email, password: testPassword, workspaceName: 'E2E Dept' } });
assert(r.status === 201, 'signup (instructor profile + workspace)');
const slug = r.data.workspace.slug;

r = await call(`/api/v1/workspaces/${slug}/syllabus/preview`, { method: 'POST', body: { filename: `${CODE.toLowerCase()}-syllabus.md`, mime: 'text/markdown', dataBase64: b64 } });
assert(r.status === 200 && r.data.unitsCount === 2 && r.data.lecturesCount === 4, 'syllabus preview: 2 units / 4 lectures', JSON.stringify(r.data).slice(0, 180));

r = await call(`/api/v1/workspaces/${slug}/syllabus/import`, { method: 'POST', body: { filename: `${CODE.toLowerCase()}-syllabus.md`, mime: 'text/markdown', dataBase64: b64, code: CODE, title: `Operating Systems Practice (${CODE})` } });
assert(r.status === 201 && r.data.unitsCount === 2 && r.data.lecturesCount === 4, 'import creates course from syllabus (free course)');
if (EXPECT_REPO) {
  assert(r.data.repoSyllabusWritten === true, 'repo bridge wrote syllabi/<CODE>.md', JSON.stringify(r.data).slice(0, 200));
  const repoRoot = process.env.REPO_ROOT || path.resolve(process.cwd(), '..', '..');
  const p = path.join(repoRoot, 'syllabi', `${CODE}.md`);
  assert(fs.existsSync(p) && fs.readFileSync(p, 'utf8').includes('## Unit 1'), `syllabi/${CODE}.md exists on disk with units`);
} else {
  console.log(`  … repoSyllabusWritten=${r.data.repoSyllabusWritten} (set E2E_EXPECT_REPO=1 on the local stack to assert)`);
}
const courseId = r.data.course.id;

r = await call(`/api/v1/courses/${courseId}`);
const items0 = r.data.course.items || [];
assert(items0.length === 6 && items0.filter((i) => i.kind === 'unit').length === 2, 'course has 2 unit items + 4 lectures');
const unit1Lectures = items0.filter((i) => i.kind === 'lecture').slice(0, 2);

// --- generate Unit 1 (scoped job) ---
r = await call('/api/v1/jobs', { method: 'POST', body: { courseId, workflow: 'build-week', unitTitle: 'Unit 1: Processes and Threads', lectureTitle: unit1Lectures[0]?.title, dryRun: !REAL, runner: RUNNER } });
assert(r.status === 201, 'queue UNIT generation job', JSON.stringify(r.data).slice(0, 200));
const unitJobId = r.data.job.id;
if (r.data.dispatch?.dispatched) ok(`job dispatched to daemon (${r.data.dispatch.dryRun ? 'dry-run' : 'real runner ' + RUNNER})`);
else console.log('  … job queued only (web tier has no EXECUTION_DAEMON_URL — start it with EXECUTION_DAEMON_URL+SECRET for dispatch)');

if (r.data.dispatch?.dispatched) {
  const doneJob = await pollJob((j) => j.id === unitJobId, 'unit job');
  assert(doneJob.status === 'done', `unit job finished (status=${doneJob.status})`);
  const itemsAfterUnit = await pollReady(courseId, (items) => items.filter((i) => i.status === 'ready').length === 2, 'Unit 1 lectures ready');
  const ready1 = itemsAfterUnit.filter((i) => i.status === 'ready');
  assert(ready1.length === 2, 'callback marked Unit 1 lectures ready', JSON.stringify(ready1.map((i) => i.title)));
}

// --- generate every remaining lecture (both units must end complete) ---
// REAL mode regenerates all lectures (a unit-scoped callback marks the whole
// unit ready, but only some lectures may have artifacts yet); dry mode only
// fills lectures not already marked ready by the unit callback.
const allLectures = (await call(`/api/v1/courses/${courseId}`)).data.course.items.filter((i) => i.kind === 'lecture');
const pending = REAL ? allLectures : allLectures.filter((i) => i.status !== 'ready');
for (const lec of pending) {
  r = await call('/api/v1/jobs', { method: 'POST', body: { courseId, workflow: 'create-lecture', itemId: lec.id, dryRun: !REAL, runner: RUNNER } });
  assert(r.status === 201, `queue LECTURE generation job: ${lec.title}`);
  if (r.data.dispatch?.dispatched) {
    const started = Date.now();
    const doneJob = await pollJob((j) => j.id === r.data.job.id, `lecture job ${lec.title}`);
    assert(doneJob.status === 'done', `lecture job finished via ${REAL ? 'REAL ' + RUNNER : 'daemon dry-run'} in ${Math.round((Date.now() - started) / 1000)}s: ${lec.title}`);
    await pollReady(courseId, (items) => items.find((i) => i.id === lec.id)?.status === 'ready', `lecture ready: ${lec.title}`);
    ok(`lecture marked ready after generation callback: ${lec.title}`);
  }
}

// --- every lecture in both units must have a generated artifact on disk ---
if (EXPECT_REPO && REAL) {
  const repoRoot = process.env.REPO_ROOT || path.resolve(process.cwd(), '..', '..');
  const slidesDir = path.join(repoRoot, 'Slides', CODE);
  const files = fs.existsSync(slidesDir) ? fs.readdirSync(slidesDir) : [];
  const all = (await call(`/api/v1/courses/${courseId}`)).data.course.items.filter((i) => i.kind === 'lecture');
  assert(all.every((i) => i.status === 'ready'), `all ${all.length} lectures ready across both units`);
  for (const lec of all) {
    const slug = lec.title.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
    const hit = files.find((f) => f.toLowerCase().includes(slug.slice(0, 30)) && /\.tex$/i.test(f));
    assert(!!hit, `artifact exists for lecture "${lec.title}" (${hit || 'missing in ' + slidesDir})`);
  }
}

r = await call(`/api/v1/courses/${courseId}/publish`, { method: 'POST', body: {} });
assert(r.status === 200 && r.data.course.status === 'published', 'publish course');
r = await call(`/api/v1/courses/${courseId}/enroll`, { method: 'POST', body: {} });
assert(r.status === 201, 'enroll (student preview)');

console.log(`\nPASS — E2E syllabus→generation journey complete (${passed} checks, course ${CODE})`);
