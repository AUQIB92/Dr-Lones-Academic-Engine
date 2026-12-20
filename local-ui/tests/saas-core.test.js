import { test } from 'node:test';
import assert from 'node:assert/strict';
import { hashPassword, verifyPassword, signToken, verifyToken, generateApiKey, hashApiKey } from '../web/lib/server/auth-core.mjs';
import { getPlan, quotaError, usageSummary, COURSE_PRICE_USD, FREE_INCLUDED_COURSES, courseLimitFor } from '../web/lib/server/plans.mjs';
import { normalizeDiscountCode, parseEnvDiscountCodes, isEnvDiscountCode, discountRedemptionIssue, envCodeClaim, ENV_CODE_MAX_REDEMPTIONS, UNLIMITED_COURSES, isRevokedDiscountCode } from '../web/lib/server/discount-codes.mjs';
import { canonicalRequest, signS3Request } from '../web/lib/server/s3sign.mjs';
import { encryptSecret, decryptSecret, keyHint } from '../web/lib/server/secret-box.mjs';
import { LLM_PROVIDERS, providerMetaList, testProviderKey, generateWithProvider } from '../web/lib/server/llm-providers.mjs';
import { syllabusKind, parseSyllabus, sequentialWeeks, parseAiSchedule, assignSchedule, suggestCourseCode, buildRepoSyllabusMarkdown } from '../web/lib/server/syllabus.mjs';

test('passwords: scrypt hash verifies, wrong password rejected, short rejected', () => {
  const h = hashPassword('correct horse battery');
  assert.match(h, /^scrypt\$/);
  assert.equal(verifyPassword('correct horse battery', h), true);
  assert.equal(verifyPassword('wrong password', h), false);
  assert.equal(verifyPassword('correct horse battery', 'garbage'), false);
  assert.throws(() => hashPassword('short'), /at least 8/);
});

test('tokens: HS256 sign/verify round-trip, tamper + expiry rejected', () => {
  const secret = 'test-secret';
  const tok = signToken({ sub: 'u1', email: 'a@b.edu' }, secret, { expiresInSeconds: 600, now: 1000 });
  const p = verifyToken(tok, secret, 1200);
  assert.equal(p.sub, 'u1');
  assert.equal(p.exp, 1600);
  assert.equal(verifyToken(tok, secret, 9999), null); // expired
  assert.equal(verifyToken(tok, 'other-secret', 1200), null);
  const [h, b] = tok.split('.');
  assert.equal(verifyToken(`${h}.${b}.AAAA`, secret, 1200), null); // tampered signature
});

test('api keys: raw key hashes stably, prefix is short only', () => {
  const { raw, hash, prefix } = generateApiKey();
  assert.ok(raw.startsWith('sk_live_'));
  assert.equal(hash, hashApiKey(raw));
  assert.equal(prefix, raw.slice(0, 12));
  assert.ok(!hash.includes(raw.slice(8)));
});

test('plans: single free plan — 1 course included, $10 per extra course credit', () => {
  assert.equal(COURSE_PRICE_USD, 10);
  assert.equal(FREE_INCLUDED_COURSES, 1);
  assert.equal(getPlan('free').maxCourses, 1);
  assert.equal(getPlan('free').coursePriceUsd, 10);
  assert.equal(getPlan('pro').id, 'free'); // legacy tiers collapse to free
  assert.equal(getPlan('team').id, 'free');
  assert.equal(getPlan('nope').id, 'free');
  assert.equal(courseLimitFor(0), 1);
  assert.equal(courseLimitFor(2), 3);
  // course quota fires at the free limit, and a $10 credit raises it by one
  assert.equal(quotaError('free', 'course', { courses: 0 }), null);
  assert.match(quotaError('free', 'course', { courses: 1 }), /\$10/);
  assert.equal(quotaError('free', 'course', { courses: 1, paidCourses: 1 }), null);
  assert.match(quotaError('free', 'course', { courses: 2, paidCourses: 1 }), /\$10/);
  assert.match(quotaError('free', 'seat', { seats: 25 }), /Seat limit reached/);
  assert.match(quotaError('free', 'job', { jobsThisMonth: 5000 }), /Monthly generation-job limit/);
  assert.equal(quotaError('free', 'storage', { storageBytes: 1024, incomingBytes: 1024 }), null);
  assert.match(quotaError('free', 'storage', { storageBytes: 9999 * 1024 * 1024, incomingBytes: 2 * 1024 * 1024 }), /Storage limit/);
  assert.match(quotaError('free', 'workspace', { workspaces: 1 }), /One workspace/);
  const u = usageSummary('free', { courses: 2, paidCourses: 1, seats: 1, jobsThisMonth: 2500, storageBytes: 50 * 1024 * 1024 });
  assert.equal(u.courseLimit, 2);
  assert.equal(u.courses.max, 2);
  assert.equal(u.courses.pct, 100);
  assert.equal(u.jobsThisMonth.pct, 50);
  assert.equal(u.paidCourses, 1);
  assert.equal(u.coursePriceUsd, 10);
  assert.equal(u.unlimitedCourses, false);

  // discount-code redemption unlocks unlimited course creation
  assert.equal(courseLimitFor(0, true), Infinity);
  assert.equal(courseLimitFor(3, true), Infinity);
  assert.equal(quotaError('free', 'course', { courses: 500, paidCourses: 0, unlimitedCourses: true }), null);
  const unl = usageSummary('free', { courses: 12, paidCourses: 1, unlimitedCourses: true, seats: 1, jobsThisMonth: 10, storageBytes: 0 });
  assert.equal(unl.unlimitedCourses, true);
  assert.equal(unl.courseLimit, Infinity);
  assert.equal(unl.courses.max, Infinity);
  assert.equal(unl.courses.pct, 0);
});

test('discount codes: normalize, env codes, redemption validation', () => {
  assert.equal(normalizeDiscountCode('  faculty  unlimited '), 'FACULTY-UNLIMITED');
  assert.equal(normalizeDiscountCode('gect--2026'), 'GECT-2026');
  assert.equal(normalizeDiscountCode(''), '');
  assert.deepEqual(parseEnvDiscountCodes(' code-one, Code-Two;code-one '), ['CODE-ONE', 'CODE-TWO']);
  assert.equal(isEnvDiscountCode('code-one', 'CODE-ONE,CODE-TWO'), true);
  assert.equal(isEnvDiscountCode('nope', 'CODE-ONE'), false);
  assert.equal(isEnvDiscountCode('code-one', ''), false);

  const row = { code: 'FACULTY-2026-CODE', kind: UNLIMITED_COURSES, active: true, maxRedemptions: 2, redemptions: 0, expiresAt: null };
  assert.equal(discountRedemptionIssue(row, null), null);
  assert.match(discountRedemptionIssue({ ...row, active: false }, null)?.message || '', /not valid/);
  assert.match(discountRedemptionIssue({ ...row, kind: 'other' }, null)?.message || '', /cannot be applied/);
  assert.match(discountRedemptionIssue({ ...row, expiresAt: new Date(Date.now() - 86400_000) }, null)?.message || '', /expired/);
  assert.match(discountRedemptionIssue({ ...row, redemptions: 2 }, null)?.message || '', /redemption limit/);
  assert.equal(discountRedemptionIssue(row, { unlimitedCourses: true, discountCode: 'FACULTY-2026-CODE' }), null); // idempotent
  assert.equal(discountRedemptionIssue(row, { unlimitedCourses: true, discountCode: 'OTHER' })?.status, 409);

  // owner-revoked master code: never redeems, filtered from env parsing
  assert.equal(isRevokedDiscountCode('faculty unlimited'), true);
  assert.match(discountRedemptionIssue({ code: 'FACULTY-UNLIMITED', kind: UNLIMITED_COURSES, active: true }, null)?.message || '', /revoked/);
  assert.equal(isEnvDiscountCode('FACULTY-UNLIMITED', 'FACULTY-UNLIMITED,CODE-ONE'), false);
  assert.ok(!parseEnvDiscountCodes('FACULTY-UNLIMITED,CODE-ONE').includes('FACULTY-UNLIMITED'));

  // env codes are SINGLE-USE: first redemption claims the code as a
  // maxRedemptions=1 row, so every other user/workspace is rejected.
  assert.equal(ENV_CODE_MAX_REDEMPTIONS, 1);
  const claim = envCodeClaim('faculty-one-time');
  assert.equal(claim.code, 'FACULTY-ONE-TIME');
  assert.equal(claim.kind, UNLIMITED_COURSES);
  assert.equal(claim.maxRedemptions, 1);
  assert.equal(claim.redemptions, 1);
  assert.equal(discountRedemptionIssue(claim, { unlimitedCourses: true, discountCode: 'FACULTY-ONE-TIME' }), null); // redeemer: idempotent
  const secondUser = discountRedemptionIssue(claim, { unlimitedCourses: false, discountCode: '' });
  assert.equal(secondUser?.status, 409);
  assert.match(secondUser?.message || '', /redemption limit/);
});

test('secret-box: AES-GCM round-trip, tamper/wrong-secret rejected, hint is last-4 only', () => {
  const secret = 'test-auth-secret';
  const enc = encryptSecret('sk-openai-1234567890abcd', secret);
  assert.ok(!enc.includes('sk-openai'));
  assert.equal(decryptSecret(enc, secret), 'sk-openai-1234567890abcd');
  assert.equal(decryptSecret(enc, 'wrong-secret'), null);
  assert.equal(decryptSecret(enc.slice(0, -3) + 'AAA', secret), null);
  assert.equal(decryptSecret('garbage', secret), null);
  assert.equal(keyHint('sk-openai-1234567890abcd'), '…abcd');
  assert.equal(keyHint('ab'), '…');
  assert.notEqual(encryptSecret('same', secret), encryptSecret('same', secret)); // random IV
});

test('llm providers: registry covers major providers; test/generate shape requests and never leak keys', async () => {
  const ids = providerMetaList().map((p) => p.id).sort();
  assert.deepEqual(ids, ['anthropic', 'google', 'groq', 'openai', 'openrouter']);
  assert.ok(LLM_PROVIDERS.openai.defaultModel);

  // test: 401 passthrough, no key in result
  const fake401 = async () => ({ ok: false, status: 401, json: async () => ({}) });
  const t = await testProviderKey('openai', 'sk-secret-key-9999', fake401);
  assert.deepEqual(t, { ok: false, status: 401, error: 'Provider returned 401' });
  assert.ok(!JSON.stringify(t).includes('sk-secret-key-9999'));
  const tNet = await testProviderKey('groq', 'gsk_secret', async () => { throw new Error('ECONNREFUSED gsk_secret'); });
  assert.equal(tNet.status, 0);
  assert.ok(!tNet.error.includes('gsk_secret'));

  // generate (OpenAI-compatible): parses choices, sends Bearer + model
  let seen;
  const fakeChat = async (url, opts) => { seen = { url, opts }; return { ok: true, status: 200, json: async () => ({ model: 'gpt-4o-mini', choices: [{ message: { content: 'Hello instructor' } }] }) }; };
  const g = await generateWithProvider('openai', 'sk-secret-key-9999', { prompt: 'Say hello' }, fakeChat);
  assert.equal(g.text, 'Hello instructor');
  assert.match(seen.url, /api\.openai\.com\/v1\/chat\/completions$/);
  assert.equal(seen.opts.headers.authorization, 'Bearer sk-secret-key-9999');
  assert.equal(JSON.parse(seen.opts.body).model, 'gpt-4o-mini');

  // generate (Anthropic): messages shape, joins text blocks
  const fakeAnth = async (url, opts) => { seen = { url, opts }; return { ok: true, status: 200, json: async () => ({ model: 'claude-3-5-sonnet-latest', content: [{ type: 'text', text: 'Claude ' }, { type: 'text', text: 'says hi' }] }) }; };
  const ga = await generateWithProvider('anthropic', 'sk-ant-secret', { prompt: 'Hi', system: 'Be brief' }, fakeAnth);
  assert.equal(ga.text, 'Claude says hi');
  assert.equal(seen.opts.headers['x-api-key'], 'sk-ant-secret');
  assert.equal(JSON.parse(seen.opts.body).messages[0].role, 'user');

  // provider error: scrubbed message, no key
  const fakeErr = async () => ({ ok: false, status: 429, json: async () => ({ error: { message: 'rate limited for sk-secret-key-9999' } }) });
  await assert.rejects(() => generateWithProvider('openai', 'sk-secret-key-9999', { prompt: 'x' }, fakeErr), (e) => !e.message.includes('sk-secret-key-9999') && /429/.test(e.message));
});

test('syllabus: kind detection, markdown units/lectures parse, sequential + AI schedules', async () => {
  assert.equal(syllabusKind('os.pdf'), 'pdf');
  assert.equal(syllabusKind('os.markdown'), 'md');
  assert.equal(syllabusKind('os.docx'), 'docx');
  assert.equal(syllabusKind('os.exe'), null);

  const md = [
    '# Operating Systems (CS502)', '',
    '## Unit I: Introduction to OS',
    '- Role of an operating system', '- Types of operating systems', '- System calls (Week 1)', '',
    '## Unit 2: CPU Scheduling',
    '1. FCFS and SJF', '2. Round Robin', '3. SRTF and Priority', '',
    'Unit III: Deadlocks', '- RAG basics', '- Bankers algorithm',
  ].join('\n');
  const parsed = parseSyllabus(md);
  assert.equal(parsed.title, 'Operating Systems (CS502)');
  assert.equal(parsed.units.length, 3);
  assert.equal(parsed.units[0].title, 'Unit I: Introduction to OS');
  assert.equal(parsed.units[0].topics.length, 3);
  assert.equal(parsed.units[1].topics[0].title, 'FCFS and SJF');
  assert.equal(parsed.units[2].topics.length, 2);
  assert.deepEqual(sequentialWeeks(parsed.units), [1, 1, 1, 2, 2, 2, 3, 3]);

  const plain = parseSyllabus('Unit 1: Basics\n- Alpha topic here\n- Beta topic here\nUnit 2: Advanced\n- Gamma topic here');
  assert.equal(plain.units.length, 2);
  assert.equal(plain.units[1].topics[0].title, 'Gamma topic here');

  // AI schedule: parse + clamp, garbage falls back
  assert.deepEqual(parseAiSchedule('```json\n[{"topicIndex":0,"week":1},{"topicIndex":1,"week":99}]\n```', 2, 4), [1, 4]);
  assert.equal(parseAiSchedule('no json here', 2, 4), null);
  assert.equal(parseAiSchedule('[{"topicIndex":0,"week":1}]', 2, 4), null); // missing topic → reject
  const ai = await assignSchedule(parsed.units, { useAi: true, totalWeeks: 4, aiGenerate: async (prompt) => { assert.match(prompt, /topicIndex/); return JSON.stringify(Array.from({ length: 8 }, (_, i) => ({ topicIndex: i, week: Math.min(4, 1 + Math.floor(i / 2)) }))); } });
  assert.equal(ai.source, 'ai');
  assert.deepEqual(ai.weeks, [1, 1, 2, 2, 3, 3, 4, 4]);
  const fb = await assignSchedule(parsed.units, { useAi: true, aiGenerate: async () => { throw new Error('provider down'); } });
  assert.equal(fb.source, 'sequential');
  assert.match(fb.error, /provider down/);
  const noKey = await assignSchedule(parsed.units, { useAi: true, aiGenerate: null });
  assert.equal(noKey.source, 'sequential');
  assert.match(noKey.error, /No AI provider connected/);

  assert.equal(suggestCourseCode('cs502-syllabus.pdf', ''), 'CS502');
  assert.equal(suggestCourseCode('', 'Operating Systems (CS502)'), 'CS502');

  const repoMd = buildRepoSyllabusMarkdown({ code: 'CS502', title: 'Operating Systems', level: 'B.Tech', units: parsed.units, weeks: sequentialWeeks(parsed.units) });
  assert.match(repoMd, /^# Operating Systems \(CS502\)/m);
  assert.match(repoMd, /^## Unit I: Introduction to OS$/m);
  assert.match(repoMd, /^\| 1 \| Role of an operating system \| draft \|$/m);
  assert.match(repoMd, /^\| 3 \| Bankers algorithm \| draft \|$/m);
  const repoMd2 = buildRepoSyllabusMarkdown({ code: 'CS502', title: 'Operating Systems (CS502)', units: parsed.units, weeks: sequentialWeeks(parsed.units) });
  assert.match(repoMd2, /^# Operating Systems \(CS502\)$/m); // no duplicated code
});

test('s3 signing: deterministic for a fixed date, canonical form is well-formed', () => {
  const date = new Date('2026-01-15T10:30:00Z');
  const args = {
    method: 'PUT', path: '/bucket/ws/course/file.pdf', region: 'us-east-1',
    accessKeyId: 'AKIAEXAMPLE', secretAccessKey: 'secret-example',
    payload: Buffer.from('hello'), headers: { host: 's3.amazonaws.com' }, date,
  };
  const a = signS3Request(args);
  const b = signS3Request(args);
  assert.equal(a.signature, b.signature);
  assert.match(a.authorization, /^AWS4-HMAC-SHA256 Credential=AKIAEXAMPLE\/20260115\/us-east-1\/s3\/aws4_request, SignedHeaders=host;x-amz-content-sha256;x-amz-date, Signature=[0-9a-f]{64}$/);
  const canon = canonicalRequest({ method: 'get', path: '/b/k', query: '', headers: { host: 'h', 'x-amz-date': '20260115T000000Z' }, payloadHash: 'abc' });
  assert.match(canon, /^GET\n\/b\/k\n/);
  assert.throws(() => signS3Request({ ...args, accessKeyId: '' }), /credentials required/i);
});
