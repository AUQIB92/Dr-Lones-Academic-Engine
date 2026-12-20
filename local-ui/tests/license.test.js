import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import crypto from 'node:crypto';
import { createCourse, deleteCourse } from '../server/courses.js';
import { createApp, startServer } from '../server/app.js';
import { getLocalLicense, getLocalLicenseInfo, localCourseQuotaIssue } from '../server/license.js';
import { localCourseQuotaIssue as webQuotaIssue, localCourseCodes, getLocalLicense as webGetLicense, installCourseEntitlement } from '../web/lib/server/local-license.mjs';
import { getCourseInstallationId, signCourseEntitlement } from '../shared/course-entitlement.mjs';

const licenseKeys = crypto.generateKeyPairSync('ed25519');
process.env.COURSE_LICENSE_PUBLIC_KEY = licenseKeys.publicKey.export({ type: 'spki', format: 'pem' }).toString();

function licenseToken(installationId, extraCourses = 0, unlimitedCourses = false) {
  return signCourseEntitlement({
    issuer: 'acadeng-course-entitlement', version: 1, licenseId: crypto.randomUUID(), installationId,
    issuedAt: new Date().toISOString(), expiresAt: null, source: 'paid', extraCourses, unlimitedCourses,
  }, licenseKeys.privateKey);
}

async function tmpRepo() {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'local-ui-license-'));
  for (const d of ['syllabi', 'Slides', 'Notes', 'Assignments', 'Labs', 'CompetitiveExam', 'Videos', 'InstructorHandouts', 'master_supporting_docs', 'docs', 'Courses', '.studio']) {
    await fs.mkdir(path.join(root, d), { recursive: true });
  }
  return root;
}

test('free plan hardening: one active course allowed; second new course is rejected', async () => {
  const root = await tmpRepo();
  try {
    assert.equal(await localCourseQuotaIssue(root, 'CS401'), null);
    const first = await createCourse(root, { code: 'CS401', title: 'First Course' });
    assert.equal(first.code, 'CS401');

    await assert.rejects(
      createCourse(root, { code: 'CS402', title: 'Second Course' }),
      (e) => e.status === 403 && /Free plan includes 1 course/.test(e.message) && /Delete an active course/.test(e.message),
    );

    // Re-scaffolding the same existing course never consumes a new slot.
    const again = await createCourse(root, { code: 'CS401', title: 'First Course' });
    assert.equal(again.code, 'CS401');

    // Deleting the active course frees the free slot.
    await deleteCourse(root, 'CS401');
    assert.equal(await localCourseQuotaIssue(root, 'CS402'), null);
    const second = await createCourse(root, { code: 'CS402', title: 'Second Course' });
    assert.equal(second.code, 'CS402');
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});

test('license upgrades: paid credit adds one course, discount code unlocks unlimited', async () => {
  const root = await tmpRepo();
  try {
    await createCourse(root, { code: 'CS401', title: 'First' });
    await assert.rejects(createCourse(root, { code: 'CS402', title: 'Blocked' }), /Free plan includes 1 course/);

    const id = getCourseInstallationId(root);
    installCourseEntitlement(licenseToken(id, 1), root);
    const info1 = await getLocalLicenseInfo(root);
    assert.equal(info1.count, 1);
    assert.equal(info1.limit, 2);
    assert.equal(info1.canCreateCourse, true);
    await createCourse(root, { code: 'CS402', title: 'Paid credit' });
    await assert.rejects(createCourse(root, { code: 'CS403', title: 'Blocked again' }), /Your plan allows 2 active courses/);

    installCourseEntitlement(licenseToken(id, 0, true), root);
    const info2 = await getLocalLicenseInfo(root);
    assert.equal(info2.unlimitedCourses, true);
    assert.equal(info2.limit, null);
    assert.equal(info2.canCreateCourse, true);
    await createCourse(root, { code: 'CS403', title: 'Unlimited' });
    assert.equal((await getLocalLicense(root)).verified, true);
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});

test('web local-license mirror matches daemon quota and reads the same file', async () => {
  const root = await tmpRepo();
  try {
    await fs.writeFile(path.join(root, 'syllabi/DBMS.md'), '# DBMS\n');
    assert.equal(localCourseCodes(root).size, 1);
    assert.match(webQuotaIssue(root, 'CS101'), /Free plan includes 1 course/);
    assert.equal(webQuotaIssue(root, 'DBMS'), null, 'existing code re-import is allowed');
    installCourseEntitlement(licenseToken(getCourseInstallationId(root), 1), root);
    assert.equal(webQuotaIssue(root, 'CS101'), null);
    assert.equal(webGetLicense(root).extraCourses, 1);
    installCourseEntitlement(licenseToken(getCourseInstallationId(root), 0, true), root);
    assert.equal(await localCourseQuotaIssue(root), null);
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});

test('legacy editable flags are ignored and signed licenses are installation-bound', async () => {
  const root = await tmpRepo();
  const otherRoot = await tmpRepo();
  try {
    await fs.writeFile(path.join(root, '.studio/license.json'), JSON.stringify({ unlimitedCourses: true, extraCourses: 999 }));
    assert.equal((await getLocalLicense(root)).unlimitedCourses, false);
    const token = licenseToken(getCourseInstallationId(otherRoot), 0, true);
    assert.throws(() => installCourseEntitlement(token, root), /invalid, expired, or issued for another installation/);
    assert.equal((await getLocalLicense(root)).extraCourses, 0);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
    await fs.rm(otherRoot, { recursive: true, force: true });
  }
});

test('daemon API surfaces license state and blocks a second course when free', async () => {
  const root = await tmpRepo();
  let server;
  try {
    const started = await startServer({ repoRoot: root, port: 0 });
    server = started.server;
    const base = `http://127.0.0.1:${server.address().port}`;
    const auth = { 'x-session-token': started.token, 'Content-Type': 'application/json' };

    const created = await fetch(`${base}/api/courses`, { method: 'POST', headers: auth, body: JSON.stringify({ code: 'CSX', title: 'First' }) });
    assert.equal(created.status, 201);
    const blocked = await fetch(`${base}/api/courses`, { method: 'POST', headers: auth, body: JSON.stringify({ code: 'CSY', title: 'Second' }) });
    assert.equal(blocked.status, 403);
    const errBody = await blocked.json();
    assert.match(errBody.error, /Free plan includes 1 course/);

    const list = await (await fetch(`${base}/api/courses`, { headers: auth })).json();
    assert.equal(list.license.count, 1);
    assert.equal(list.license.limit, 1);
    assert.equal(list.license.canCreateCourse, false);
    const lic = await (await fetch(`${base}/api/license`, { headers: auth })).json();
    assert.equal(lic.count, 1);
    assert.equal(lic.unlimitedCourses, false);
  } finally {
    if (server) await new Promise((r) => server.close(r));
    await fs.rm(root, { recursive: true, force: true });
  }
});
