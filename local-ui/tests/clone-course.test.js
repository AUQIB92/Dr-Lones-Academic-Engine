import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import crypto from 'node:crypto';
import { createCourse, lectureArtifacts } from '../server/courses.js';
import { cloneCourse } from '../server/clone-course.js';
import { getCourseInstallationId, installCourseEntitlement, signCourseEntitlement } from '../shared/course-entitlement.mjs';

const licenseKeys = crypto.generateKeyPairSync('ed25519');
process.env.COURSE_LICENSE_PUBLIC_KEY = licenseKeys.publicKey.export({ type: 'spki', format: 'pem' }).toString();

async function tmpRepo() {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'local-ui-clone-'));
  // Unlimited signed entitlement so createCourse's quota allows source+clone.
  const id = getCourseInstallationId(root);
  installCourseEntitlement(signCourseEntitlement({
    issuer: 'acadeng-course-entitlement', version: 1, licenseId: crypto.randomUUID(), installationId: id,
    issuedAt: new Date().toISOString(), expiresAt: null, source: 'paid', extraCourses: 0, unlimitedCourses: true,
  }, licenseKeys.privateKey), root);
  return root;
}

async function write(root, rel, text) {
  const abs = path.join(root, rel);
  await fs.mkdir(path.dirname(abs), { recursive: true });
  await fs.writeFile(abs, text);
}

test('cloneCourse copies syllabus + lectures, skips build artefacts and textbook books', async () => {
  const root = await tmpRepo();
  await createCourse(root, { code: 'CS502', title: 'Operating Systems' });
  await write(root, 'syllabi/CS502.md', '# Operating Systems (CS502)\nCustom syllabus body');
  await write(root, 'Slides/CS502/05-process-concept-pcb.tex', '\\documentclass{beamer}');
  await write(root, 'Slides/CS502/05-process-concept-pcb.pdf', '%PDF-fake');
  await write(root, 'Slides/CS502/05-process-concept-pcb.aux', 'aux-junk');
  await write(root, 'Notes/CS502/05-process-concept-pcb-notes.tex', 'notes');
  await write(root, 'master_supporting_docs/CS502/supporting_books/Silberschatz/book.pdf', 'big-textbook');
  await write(root, 'master_supporting_docs/CS502/supporting_slides/old-deck.pptx', 'slides');

  const out = await cloneCourse(root, 'CS502', { newCode: 'CS603' });
  assert.equal(out.code, 'CS603');
  assert.equal(out.created, true);
  assert.equal(out.lectures, 1);
  assert.equal(out.skippedBooks, true);

  const syllabus = await fs.readFile(path.join(root, 'syllabi/CS603.md'), 'utf8');
  assert.match(syllabus, /Custom syllabus body/);
  assert.ok(await fs.readFile(path.join(root, 'Slides/CS603/05-process-concept-pcb.tex'), 'utf8'));
  assert.ok(await fs.readFile(path.join(root, 'Slides/CS603/05-process-concept-pcb.pdf'), 'utf8'));
  await assert.rejects(() => fs.access(path.join(root, 'Slides/CS603/05-process-concept-pcb.aux')));
  await assert.rejects(() => fs.access(path.join(root, 'master_supporting_docs/CS603/supporting_books/Silberschatz/book.pdf')));
  assert.ok(await fs.readFile(path.join(root, 'master_supporting_docs/CS603/supporting_slides/old-deck.pptx'), 'utf8'));

  const { lectures } = await lectureArtifacts(root, 'CS603');
  assert.equal(lectures.length, 1);

  // Second clone to the same code conflicts; same-code clone is rejected.
  await assert.rejects(() => cloneCourse(root, 'CS502', { newCode: 'CS603' }), /already exists/);
  await assert.rejects(() => cloneCourse(root, 'CS502', { newCode: 'CS502' }), /must differ/);
});
