import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import crypto from 'node:crypto';
import { buildZip } from '../server/student-zip.js';
import { importCourseBackup } from '../server/course-import.js';
import { getCourseInstallationId, installCourseEntitlement, signCourseEntitlement } from '../shared/course-entitlement.mjs';

const licenseKeys = crypto.generateKeyPairSync('ed25519');
process.env.COURSE_LICENSE_PUBLIC_KEY = licenseKeys.publicKey.export({ type: 'spki', format: 'pem' }).toString();

async function tmpRepo() {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'local-ui-import-'));
  const id = getCourseInstallationId(root);
  installCourseEntitlement(signCourseEntitlement({
    issuer: 'acadeng-course-entitlement', version: 1, licenseId: crypto.randomUUID(), installationId: id,
    issuedAt: new Date().toISOString(), expiresAt: null, source: 'paid', extraCourses: 0, unlimitedCourses: true,
  }, licenseKeys.privateKey), root);
  return root;
}

function backupZip(extra = []) {
  return buildZip([
    { name: 'BACKUP-README.txt', data: Buffer.from('restore me') },
    { name: 'syllabi/CSX.md', data: Buffer.from('# Networks (CSX)\nBody') },
    { name: 'Slides/CSX/01-intro.tex', data: Buffer.from('src') },
    { name: 'Slides/CSX/01-intro.pdf', data: Buffer.from('%PDF-fake') },
    { name: 'master_supporting_docs/CSX/supporting_books/SomeBook/book.pdf', data: Buffer.from('textbook') },
    ...extra,
  ]);
}

test('importCourseBackup extracts a backup, scaffolds via createCourse, counts books', async () => {
  const root = await tmpRepo();
  try {
    const out = await importCourseBackup(root, backupZip(), {});
    assert.equal(out.code, 'CSX');
    assert.equal(out.created, true);
    assert.equal(out.files, 4);
    assert.equal(out.booksIncluded, 1);
    assert.equal(await fs.readFile(path.join(root, 'Slides/CSX/01-intro.pdf'), 'utf8'), '%PDF-fake');
    assert.match(await fs.readFile(path.join(root, 'syllabi/CSX.md'), 'utf8'), /Networks/);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('importCourseBackup refuses conflicts without overwrite, allows with it', async () => {
  const root = await tmpRepo();
  try {
    await importCourseBackup(root, backupZip(), {});
    await assert.rejects(() => importCourseBackup(root, backupZip(), {}), /already has files/);
    const out = await importCourseBackup(root, backupZip(), { overwrite: true });
    assert.equal(out.overwritten, true);
    assert.equal(out.created, false);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('importCourseBackup aborts entirely on a traversal entry (zip-slip)', async () => {
  const root = await tmpRepo();
  try {
    const evil = buildZip([
      { name: 'syllabi/CSX.md', data: Buffer.from('# X (CSX)') },
      { name: '../evil.txt', data: Buffer.from('pwned') },
    ]);
    await assert.rejects(() => importCourseBackup(root, evil, {}), /Unsafe zip entry/);
    await assert.rejects(() => fs.stat(path.join(root, 'evil.txt')));
    await assert.rejects(() => fs.stat(path.join(path.dirname(root), 'evil.txt')));
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});
