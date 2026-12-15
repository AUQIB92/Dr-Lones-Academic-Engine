/**
 * End-to-end SaaS verification against a running studio:
 *   1. start the app:  cd local-ui && npm start
 *   2. in another terminal:  npm --prefix web run verify:saas
 * Exercises signup → workspace → course → curriculum → source upload →
 * invite → API key → job quota → billing upgrade → webhook → audit.
 * Uses a unique throwaway account each run. Exit 1 on first failure.
 */
import crypto from 'node:crypto';

const BASE = process.env.SAAS_BASE_URL || 'http://127.0.0.1:4310';
let cookie = '';
let passed = 0;

function ok(label) { passed++; console.log(`  ✓ ${label}`); }
async function call(path, { method = 'GET', body, headers = {}, cookies = true } = {}) {
  const res = await fetch(`${BASE}${path}`, {
    method,
    headers: { 'content-type': 'application/json', ...(cookies && cookie ? { cookie } : {}), ...headers },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  const setCookie = res.headers.get('set-cookie');
  if (cookies && setCookie) cookie = setCookie.split(';')[0];
  const data = await res.json().catch(() => ({}));
  return { status: res.status, data, res };
}
function assert(cond, label, extra = '') {
  if (!cond) { console.error(`  ✗ ${label} ${extra}`); process.exit(1); }
  ok(label);
}

console.log(`Verifying SaaS at ${BASE}`);
const suffix = crypto.randomUUID().slice(0, 8);
const email = `verify-${suffix}@university.edu`;

// health + ready (public)
let r = await call('/api/v1/health', { cookies: false });
assert(r.status === 200 && r.data.ok, 'GET /api/v1/health');
r = await call('/api/v1/ready', { cookies: false });
assert(r.status === 200 && r.data.ok, 'GET /api/v1/ready (db up)');

// unauthenticated guard
r = await call('/api/v1/auth/me', { cookies: false });
assert(r.status === 401, 'unauthenticated /auth/me → 401');

// signup (creates owner workspace + free subscription + session cookie)
r = await call('/api/v1/auth/signup', { method: 'POST', body: { name: 'Verify Faculty', email, password: 'verify12345', workspaceName: 'Verify Dept' } });
assert(r.status === 201 && r.data.workspace?.slug, 'signup creates user + workspace + session', JSON.stringify(r.data).slice(0, 200));
const slug = r.data.workspace.slug;
assert(cookie.startsWith('as_session='), 'session cookie set (httpOnly, local)');

// workspace detail + usage
r = await call(`/api/v1/workspaces/${slug}`);
assert(r.status === 200 && r.data.workspace.subscription.plan === 'free', 'workspace detail shows free plan');
assert(r.data.workspace.usage?.courses?.max === 1, 'free plan includes 1 course (course limit = 1)');
r = await call('/api/v1/billing/plans', { cookies: false });
assert(r.status === 200 && r.data.coursePriceUsd === 10 && r.data.freeIncludedCourses === 1, 'pricing: 1 free course, $10 per extra course');

// create course + curriculum + publish
r = await call(`/api/v1/workspaces/${slug}/courses`, { method: 'POST', body: { code: 'CS999', title: 'Verification Course', level: 'B.Tech' } });
assert(r.status === 201, 'create course');
const courseId = r.data.course.id;
r = await call(`/api/v1/courses/${courseId}/items`, { method: 'POST', body: { title: 'Intro Lecture', kind: 'lecture', week: 1 } });
assert(r.status === 201, 'add curriculum item');
r = await call(`/api/v1/courses/${courseId}/publish`, { method: 'POST', body: {} });
assert(r.status === 200 && r.data.course.status === 'published', 'publish course');
r = await call(`/api/v1/courses/${courseId}/enroll`, { method: 'POST', body: {} });
assert(r.status === 201, 'enroll (student preview)');

// second course is blocked on the free plan until a $10 course credit is bought
r = await call(`/api/v1/workspaces/${slug}/courses`, { method: 'POST', body: { code: 'CS998', title: 'Second Course (paid)', level: 'B.Tech' } });
assert(r.status === 403 && /\$10/.test(JSON.stringify(r.data)), 'second course blocked on free plan (buy for $10)', JSON.stringify(r.data).slice(0, 160));

// source upload (local storage) + download round-trip
const payload = Buffer.from('verify-source-bytes', 'utf8').toString('base64');
r = await call(`/api/v1/courses/${courseId}/sources`, { method: 'POST', body: { filename: 'notes.txt', mime: 'text/plain', dataBase64: payload } });
assert(r.status === 201 && r.data.source.storageKind === 'local', 'source uploaded to LOCAL storage', JSON.stringify(r.data).slice(0, 160));
const dl = await fetch(`${BASE}/api/v1/courses/${courseId}/sources/${r.data.source.id}`, { headers: { cookie } });
assert(dl.ok && (await dl.text()) === 'verify-source-bytes', 'source download round-trip');

// invite + accept flow (second user)
const inviteEmail = `member-${suffix}@university.edu`;
r = await call(`/api/v1/workspaces/${slug}/members`, { method: 'POST', body: { email: inviteEmail, role: 'researcher' } });
assert(r.status === 201 && r.data.inviteToken, 'invite member (token returned, no email sent — local-first)');
const inviteToken = r.data.inviteToken;
const ownerCookie = cookie; cookie = '';
r = await call('/api/v1/auth/signup', { method: 'POST', body: { name: 'New Researcher', email: inviteEmail, password: 'member12345' } });
assert(r.status === 201, 'second user signs up');
r = await call('/api/v1/auth/accept-invite', { method: 'POST', body: { token: inviteToken } });
assert(r.status === 200, 'accept invite joins workspace as researcher');
cookie = ownerCookie;

// API key: create, use it (Bearer, no cookie), revoke
r = await call(`/api/v1/workspaces/${slug}/api-keys`, { method: 'POST', body: { name: 'verify-key' } });
assert(r.status === 201 && r.data.apiKey?.startsWith('sk_live_'), 'create API key (shown once)');
const apiKey = r.data.apiKey;
r = await call(`/api/v1/workspaces/${slug}`, { cookies: false, headers: { authorization: `Bearer ${apiKey}` } });
assert(r.status === 200, 'API key authenticates workspace-scoped request');
r = await call(`/api/v1/api-keys/${r.data.workspace?.apiKeys?.[0]?.id || ''}`, { method: 'DELETE', headers: { authorization: `Bearer ${apiKey}` } });
assert(r.status === 403, 'API key cannot revoke itself (admin session required)');

// job quota accounting + execution dispatch (dry-run: never spawns a real
// agent during verification; status is queued locally, dispatched/done
// when EXECUTION_DAEMON_URL is configured on the web tier)
r = await call('/api/v1/jobs', { method: 'POST', body: { courseId, workflow: 'build-week', dryRun: true } });
assert(r.status === 201 && ['queued', 'dispatched', 'done'].includes(r.data.job.status), `queue+dispatch generation job (status=${r.data.job?.status})`);
if (r.data.dispatch?.dispatched) ok('job dispatched to execution daemon (dry-run)');

// billing: buy one course credit for $10 (local demo mode without Stripe keys)
r = await call('/api/v1/billing/checkout', { method: 'POST', body: { workspaceSlug: slug } });
assert(r.status === 200 && (r.data.mode === 'local-demo' || r.data.mode === 'stripe'), 'billing checkout buys a course credit (local demo mode)', JSON.stringify(r.data).slice(0, 160));
if (r.data.mode === 'local-demo') assert(r.data.paidCourses >= 1 && r.data.courseLimit >= 2 && r.data.coursePriceUsd === 10, 'paidCourses=1 → course limit 2 at $10/course');
r = await call(`/api/v1/workspaces/${slug}`);
assert(r.data.workspace.subscription.plan === 'free' && (r.data.workspace.subscription.paidCourses ?? 0) >= 1, 'subscription shows paid course credit after checkout');
assert(r.data.workspace.usage?.courses?.max === 2, 'course limit raised to 2 after buying one course');
// ...and now the second course can be created
r = await call(`/api/v1/workspaces/${slug}/courses`, { method: 'POST', body: { code: 'CS998', title: 'Second Course (paid)', level: 'B.Tech' } });
assert(r.status === 201, 'second course created after $10 purchase');

// AI connections (per instructor profile): save encrypted, hint-only listing,
// live test with a fake key fails gracefully, generate errors scrubbed, delete
const FAKE_KEY = 'sk-test-fake-key-verify-4242';
r = await call('/api/v1/ai-connections', { method: 'PUT', body: { provider: 'openai', apiKey: FAKE_KEY } });
assert(r.status === 200 && r.data.connection?.provider === 'openai' && r.data.connection.keyHint === '…4242' && !JSON.stringify(r.data).includes(FAKE_KEY), 'save LLM API key (hint only, raw key never returned)');
r = await call('/api/v1/ai-connections');
assert(r.status === 200 && r.data.connections.some((c) => c.provider === 'openai') && r.data.providers.length >= 5 && !JSON.stringify(r.data).includes(FAKE_KEY), 'list AI connections + provider registry (no raw key)');
r = await call('/api/v1/ai-connections/openai/test', { method: 'POST', body: {} });
assert(r.status === 200 && typeof r.data.ok === 'boolean' && typeof r.data.status === 'number' && !JSON.stringify(r.data).includes(FAKE_KEY), `test provider key with fake key → graceful result (ok=${r.data.ok}, status=${r.data.status})`);
r = await call('/api/v1/ai-connections/openai/generate', { method: 'POST', body: { prompt: 'Say hello' } });
assert(r.status === 502 && !JSON.stringify(r.data).includes(FAKE_KEY), 'generate with fake key → 502 provider error (key scrubbed)');
r = await call('/api/v1/ai-connections/openai', { method: 'DELETE' });
r = await call('/api/v1/ai-connections');
assert(!r.data.connections.some((c) => c.provider === 'openai'), 'delete AI connection removes the saved key');

// syllabus import: preview parses units/lectures; import creates the course
// (needs a second $10 credit — course limit is 2 and both are used by now)
const sylMd = ['# Database Systems (CS777)', '', '## Unit 1: ER Modelling', '- Entities and attributes', '- Keys and relationships', '', '## Unit 2: Normalization', '- 1NF to 3NF', '- BCNF and dependencies'].join('\n');
const sylB64 = Buffer.from(sylMd, 'utf8').toString('base64');
r = await call(`/api/v1/workspaces/${slug}/syllabus/preview`, { method: 'POST', body: { filename: 'cs777-syllabus.md', mime: 'text/markdown', dataBase64: sylB64 } });
assert(r.status === 200 && r.data.unitsCount === 2 && r.data.lecturesCount === 4 && r.data.suggestedCode === 'CS777', 'syllabus preview parses units + lectures from .md', JSON.stringify(r.data).slice(0, 200));
r = await call('/api/v1/billing/checkout', { method: 'POST', body: { workspaceSlug: slug } });
assert(r.status === 200 && r.data.courseLimit >= 3, 'buy second course credit for syllabus import');
r = await call(`/api/v1/workspaces/${slug}/syllabus/import`, { method: 'POST', body: { filename: 'cs777-syllabus.md', mime: 'text/markdown', dataBase64: sylB64, code: 'CS777', useAi: true, totalWeeks: 4 } });
assert(r.status === 201 && r.data.unitsCount === 2 && r.data.lecturesCount === 4, 'syllabus import creates course with units/lectures', JSON.stringify(r.data).slice(0, 200));
assert(r.data.scheduleSource === 'sequential' && /AI provider/.test(r.data.scheduleError || ''), 'AI schedule without a connected key falls back to sequential');
r = await call(`/api/v1/courses/${r.data.course?.id || ''}`);
assert(r.status === 200 && (r.data.course.items || []).length === 6 && r.data.course.items.filter((i) => i.kind === 'unit').length === 2, 'imported course has 2 unit items + 4 lecture items');

// discount code → unlimited course creation (optional: set VERIFY_DISCOUNT_CODE
// to a code created via `npm --prefix web run discount:create -- CODE` or
// UNLIMITED_COURSE_CODES on the server)
const verifyDiscountCode = process.env.VERIFY_DISCOUNT_CODE || '';
if (verifyDiscountCode) {
  r = await call('/api/v1/billing/redeem', { method: 'POST', body: { workspaceSlug: slug, code: 'NOT-A-REAL-CODE' } });
  assert(r.status === 400, 'invalid discount code rejected', JSON.stringify(r.data).slice(0, 160));
  r = await call('/api/v1/billing/redeem', { method: 'POST', body: { workspaceSlug: slug, code: verifyDiscountCode } });
  assert(r.status === 200 && r.data.discount?.unlimitedCourses === true, `redeem discount code ${verifyDiscountCode} → unlimited courses`, JSON.stringify(r.data).slice(0, 200));
  assert(r.data.workspace?.usage?.unlimitedCourses === true && r.data.workspace?.subscription?.unlimitedCourses === true, 'workspace detail shows unlimitedCourses');
  assert(r.data.workspace?.usage?.courseLimit == null, 'unlimited course limit serialized as unlimited (null)');
  r = await call('/api/v1/billing/redeem', { method: 'POST', body: { workspaceSlug: slug, code: verifyDiscountCode } });
  assert(r.status === 200 && r.data.already === true, 'same discount code redemption is idempotent');
  for (const code of ['CSA1', 'CSB2', 'CSC3', 'CSD4']) {
    r = await call(`/api/v1/workspaces/${slug}/courses`, { method: 'POST', body: { code, title: `Unlimited ${code}`, level: 'B.Tech' } });
    assert(r.status === 201, `course ${code} created beyond paid limit (unlimited courses)`);
  }
  r = await call(`/api/v1/workspaces/${slug}`);
  assert(r.data.workspace.usage?.courses?.used >= 7 && r.data.workspace.usage?.unlimitedCourses === true, 'unlimited workspace holds 7+ courses');
  r = await call(`/api/v1/workspaces/${slug}/audit`);
  assert(r.data.events.some((e) => e.action === 'billing.discount_redeemed'), 'audit contains billing.discount_redeemed');
} else {
  console.log('  · skipped discount-code redemption checks (set VERIFY_DISCOUNT_CODE to enable)');
}

// free-plan quota enforcement on a fresh workspace account is covered by
// unit tests (quotaError); here assert audit trail exists
r = await call(`/api/v1/workspaces/${slug}/audit`);
assert(r.status === 200 && Array.isArray(r.data.events) && r.data.events.length >= 5, `audit log recorded ${r.data.events?.length} events`);
assert(r.data.events.some((e) => e.action === 'course.created'), 'audit contains course.created');

console.log(`\nPASS — ${passed} SaaS checks passed against ${BASE}`);
