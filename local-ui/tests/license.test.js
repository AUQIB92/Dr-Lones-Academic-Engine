import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { createCourse, deleteCourse } from '../server/courses.js';
import { createApp, startServer } from '../server/app.js';
import { getLocalLicense, writeLocalLicense, getLocalLicenseInfo, localCourseQuotaIssue } from '../server/license.js';
import { localCourseQuotaIssue as webQuotaIssue, localCourseCodes, getLocalLicense as webGetLicense, addLocalPaidCourse, writeLocalLicense as webWriteLicense } from '../web/lib/server/local-license.mjs';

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

    await writeLocalLicense(root, { extraCourses: 1 });
    const info1 = await getLocalLicenseInfo(root);
    assert.equal(info1.count, 1);
    assert.equal(info1.limit, 2);
    assert.equal(info1.canCreateCourse, true);
    await createCourse(root, { code: 'CS402', title: 'Paid credit' });
    await assert.rejects(createCourse(root, { code: 'CS403', title: 'Blocked again' }), /Your plan allows 2 active courses/);

    await writeLocalLicense(root, { unlimitedCourses: true, discountCode: 'FACULTY-UNLIMITED' });
    const info2 = await getLocalLicenseInfo(root);
    assert.equal(info2.unlimitedCourses, true);
    assert.equal(info2.limit, null);
    assert.equal(info2.canCreateCourse, true);
    await createCourse(root, { code: 'CS403', title: 'Unlimited' });
    assert.equal((await getLocalLicense(root)).discountCode, 'FACULTY-UNLIMITED');
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});

test('web local-license mirror matches daemon quota and reads the same file', async () => {
  const root = await tmpRepo();
  try {
    await fs.writeFile(path.join(root, 'syllabi/DBMS.md'), '# DBMS\n');
    assert.equal(localCourseCodes(root).size, 1);
    assert.match(webQuotaIssue(root, 'CS101'), /Free plan includes 1 course/);
    assert.equal(webQuotaIssue(root, 'DBMS'), null, 'existing code re-import is allowed');
    addLocalPaidCourse(root);
    assert.equal(webQuotaIssue(root, 'CS101'), null);
    assert.equal(webGetLicense(root).extraCourses, 1);
    webWriteLicense({ unlimitedCourses: true, discountCode: 'LOCAL' }, root);
    assert.equal(await localCourseQuotaIssue(root), null);
  } finally { await fs.rm(root, { recursive: true, force: true }); }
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
