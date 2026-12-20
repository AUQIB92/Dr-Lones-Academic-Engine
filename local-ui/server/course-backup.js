import fs from 'node:fs/promises';
import path from 'node:path';
import { assertCourseCode } from './courses.js';
import { HttpError, resolveWithin } from './security.js';
import { buildZip } from './student-zip.js';

/**
 * Whole-course backup .zip for archiving / moving a course between
 * machines: syllabus + schedule/plans, all material sources and compiled
 * outputs, accreditation drafts. Deliberately EXCLUDES textbook PDFs under
 * supporting_books/ (copyright + gigabytes — re-drop them on the new
 * machine), build artefacts (.aux/.log/…), and individual files over
 * 250 MB (listed in the manifest README). Everything is read through
 * resolveWithin so a rogue symlink can never escape the workspace.
 */
const SKIP_SUFFIXES = ['.aux', '.log', '.out', '.nav', '.snm', '.toc', '.vrb', '.bbl', '.blg', '.synctex.gz'];
const MAX_FILE_BYTES = 250 * 1024 * 1024;
const COURSE_DIRS = ['Slides', 'Notes', 'Assignments', 'Labs', 'CompetitiveExam', 'InstructorHandouts', 'Videos', 'Accreditation'];

async function walk(absDir, relBase, out) {
  let entries;
  try {
    entries = await fs.readdir(absDir, { withFileTypes: true });
  } catch {
    return;
  }
  for (const e of entries) {
    const rel = `${relBase}/${e.name}`;
    if (e.isDirectory()) await walk(path.join(absDir, e.name), rel, out);
    else if (e.isFile()) out.push(rel);
  }
}

export async function collectCourseBackup(repoRoot, codeRaw) {
  const code = assertCourseCode(codeRaw);
  const rels = [];
  for (const base of COURSE_DIRS) {
    await walk(resolveWithin(repoRoot, path.join(base, code)), `${base}/${code}`, rels);
  }
  // Syllabus family (exact + schedule + plans dir + progress yaml)
  for (const name of [`${code}.md`, `${code}-lecture-schedule.md`, `${code}.progress.yaml`]) {
    try {
      await fs.stat(resolveWithin(repoRoot, path.join('syllabi', name)));
      rels.push(`syllabi/${name}`);
    } catch { /* optional */ }
  }
  await walk(resolveWithin(repoRoot, path.join('syllabi', `${code}-plans`)), `syllabi/${code}-plans`, rels);
  // Supporting slides/papers (NOT books)
  for (const sub of ['supporting_slides', 'supporting_papers']) {
    await walk(
      resolveWithin(repoRoot, path.join('master_supporting_docs', code, sub)),
      `master_supporting_docs/${code}/${sub}`,
      rels,
    );
  }
  if (!rels.length) {
    throw new HttpError(404, `Course ${code} has no files to back up yet — build materials first, or check the course code.`);
  }

  const entries = [];
  const skipped = [];
  let totalBytes = 0;
  for (const rel of [...new Set(rels)].sort()) {
    const lower = rel.toLowerCase();
    if (SKIP_SUFFIXES.some((x) => lower.endsWith(x))) continue;
    const abs = resolveWithin(repoRoot, rel);
    const st = await fs.stat(abs).catch(() => null);
    if (!st?.isFile()) continue;
    if (st.size > MAX_FILE_BYTES) { skipped.push(`${rel} (over 250 MB)`); continue; }
    entries.push({ name: rel, data: await fs.readFile(abs), mtime: st.mtime });
    totalBytes += st.size;
  }
  if (!entries.length) throw new HttpError(409, `Course ${code} files exist but all were excluded (artefacts/oversize) — nothing to back up.`);

  const readme = [
    `AcadEng course backup — ${code}`,
    `Exported ${new Date().toISOString().slice(0, 10)} · ${entries.length} file(s), ${(totalBytes / 1024 / 1024).toFixed(1)} MB`,
    '',
    'Restore: unzip at a workspace root so folders land as <Kind>/<CODE>/…, place syllabi/ files likewise, then open AcadEng and pick the course.',
    'Textbook PDFs under master_supporting_docs/<CODE>/supporting_books/ are NOT included (copyright/size) — re-drop them under Sources after restoring.',
    ...skipped.map((s) => `Skipped: ${s}`),
    '',
  ].join('\n');
  entries.unshift({ name: 'BACKUP-README.txt', data: Buffer.from(readme, 'utf8') });

  return {
    buffer: buildZip(entries),
    filename: `${code}-backup.zip`,
    files: entries.length - 1,
    totalBytes,
    skipped,
  };
}
