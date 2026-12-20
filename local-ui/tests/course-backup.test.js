import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { collectCourseBackup } from '../server/course-backup.js';

async function tmpRepo() {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'local-ui-backup-'));
  for (const d of ['syllabi/CSX-plans', 'Slides/CSX', 'Notes/CSX', 'master_supporting_docs/CSX/supporting_books/Silberschatz', 'master_supporting_docs/CSX/supporting_slides', 'Accreditation/CSX', 'Courses/CSX']) {
    await fs.mkdir(path.join(root, d), { recursive: true });
  }
  return root;
}

test('collectCourseBackup packs sources+pdfs+plans, excludes books and artefacts', async () => {
  const root = await tmpRepo();
  try {
    await fs.writeFile(path.join(root, 'syllabi/CSX.md'), '# CSX syllabus');
    await fs.writeFile(path.join(root, 'syllabi/CSX-plans/01.md'), 'plan');
    await fs.writeFile(path.join(root, 'Slides/CSX/01-intro.tex'), 'slides src');
    await fs.writeFile(path.join(root, 'Slides/CSX/01-intro.pdf'), '%PDF-fake');
    await fs.writeFile(path.join(root, 'Slides/CSX/01-intro.aux'), 'junk');
    await fs.writeFile(path.join(root, 'Slides/CSX/01-intro.log'), 'junk-log');
    await fs.writeFile(path.join(root, 'Notes/CSX/01-intro-notes.tex'), 'notes');
    await fs.writeFile(path.join(root, 'master_supporting_docs/CSX/supporting_books/Silberschatz/book.pdf'), 'BIG TEXTBOOK');
    await fs.writeFile(path.join(root, 'master_supporting_docs/CSX/supporting_slides/deck.pptx'), 'slides-deck');
    await fs.writeFile(path.join(root, 'Accreditation/CSX/co-po-attainment.tex'), 'matrix');

    const out = await collectCourseBackup(root, 'CSX');
    assert.equal(out.filename, 'CSX-backup.zip');
    assert.ok(out.files >= 7);
    const zipPath = path.join(root, 'backup.zip');
    await fs.writeFile(zipPath, out.buffer);
    let listing = '';
    try { listing = execFileSync('unzip', ['-l', zipPath], { encoding: 'utf8' }); } catch { /* unzip unavailable */ }
    if (listing) {
      assert.match(listing, /BACKUP-README\.txt/);
      assert.match(listing, /syllabi\/CSX\.md/);
      assert.match(listing, /Slides\/CSX\/01-intro\.tex/);
      assert.match(listing, /Slides\/CSX\/01-intro\.pdf/);
      assert.match(listing, /Accreditation\/CSX\/co-po-attainment\.tex/);
      assert.doesNotMatch(listing, /supporting_books/);
      assert.doesNotMatch(listing, /\.aux|\.log/);
    }
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('collectCourseBackup 404s for an empty course', async () => {
  const root = await tmpRepo();
  try {
    await assert.rejects(() => collectCourseBackup(root, 'CSX'), /no files to back up/);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});
