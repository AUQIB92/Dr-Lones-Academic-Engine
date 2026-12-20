/**
 * Concurrency / load smoke for the SaaS control plane.
 *
 *   BASE_URLS=http://127.0.0.1:4310,http://127.0.0.1:4312 \
 *   USERS=24 CONCURRENCY=8 node scripts/load-smoke.mjs
 *
 * Each work unit: signup (unique user + workspace) -> create course ->
 * add curriculum item, round-robin across BASE_URLS. With two instances
 * behind the same Postgres this evidences stateless horizontal scaling:
 * sessions are JWTs, all state lives in the shared DB.
 * Exits non-zero if any unit fails.
 */
import crypto from 'node:crypto';

const bases = (process.env.BASE_URLS || 'http://127.0.0.1:4310').split(',').map((s) => s.trim()).filter(Boolean);
const total = Number.parseInt(process.env.USERS || '24', 10);
const concurrency = Number.parseInt(process.env.CONCURRENCY || '8', 10);
const runId = crypto.randomUUID().slice(0, 6);

async function call(base, path, { method = 'GET', body, cookie = '' } = {}) {
  const res = await fetch(`${base}${path}`, {
    method,
    headers: { 'content-type': 'application/json', ...(cookie ? { cookie } : {}) },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  const setCookie = res.headers.get('set-cookie') || '';
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(`${method} ${path} -> ${res.status} ${JSON.stringify(data).slice(0, 160)}`);
  return { data, cookie: setCookie.split(';')[0] || cookie };
}

async function unit(i) {
  const base = bases[i % bases.length];
  const t0 = performance.now();
  const email = `load-${runId}-${i}@university.edu`;
  const testPassword = crypto.randomBytes(32).toString('base64url');
  const signed = await call(base, '/api/v1/auth/signup', {
    method: 'POST',
    body: { name: `Load User ${i}`, email, password: testPassword, workspaceName: `Load WS ${runId}-${i}` },
  });
  const slug = signed.data.workspace.slug;
  const created = await call(base, `/api/v1/workspaces/${slug}/courses`, {
    method: 'POST', cookie: signed.cookie,
    body: { code: `LD${i}`, title: `Load Course ${i}`, level: 'B.Tech' },
  });
  await call(base, `/api/v1/courses/${created.data.course.id}/items`, {
    method: 'POST', cookie: signed.cookie,
    body: { title: 'Load Lecture', kind: 'lecture', week: 1 },
  });
  return { i, ms: performance.now() - t0, base };
}

const results = [];
const failures = [];
let next = 0;
async function worker(id) {
  while (true) {
    const i = next++;
    if (i >= total) return;
    try { results.push(await unit(i)); }
    catch (e) { failures.push({ i, error: String(e.message || e) }); }
  }
}

console.log(`load-smoke: ${total} signups+course+item across [${bases.join(', ')}] concurrency=${concurrency}`);
const started = performance.now();
await Promise.all(Array.from({ length: Math.min(concurrency, total) }, (_, id) => worker(id)));
const elapsed = performance.now() - started;

const lat = results.map((r) => r.ms).sort((a, b) => a - b);
const pct = (p) => (lat.length ? Math.round(lat[Math.min(lat.length - 1, Math.floor((p / 100) * lat.length))]) : 0);
console.log(`  units ok:    ${results.length}/${total}`);
console.log(`  failures:    ${failures.length}${failures.length ? ` — ${JSON.stringify(failures.slice(0, 3))}` : ''}`);
console.log(`  elapsed:     ${(elapsed / 1000).toFixed(2)}s  (${(total / (elapsed / 1000)).toFixed(1)} units/s)`);
console.log(`  latency ms:  p50=${pct(50)} p95=${pct(95)} max=${pct(100)}`);
const perBase = {};
for (const r of results) perBase[r.base] = (perBase[r.base] || 0) + 1;
console.log(`  per instance: ${JSON.stringify(perBase)}`);

if (failures.length) { console.error('FAIL — load smoke had failures'); process.exit(1); }
console.log(`PASS — ${results.length} concurrent units succeeded (run ${runId})`);
