import fs from 'node:fs/promises';
import path from 'node:path';
import zlib from 'node:zlib';
import { assertCourseCode, createCourse } from './courses.js';
import { HttpError, resolveWithin } from './security.js';

/**
 * Import a course backup/template .zip (see course-backup.js) back into a
 * workspace — the machine-transfer and course-sharing counterpart of the
 * backup export. ZIP reader is hand-rolled (STORE + DEFLATE via zlib);
 * extraction is traversal-proof: any absolute/`..` entry aborts the whole
 * import, every destination passes resolveWithin, and only whitelisted
 * course folders are written. New courses go through createCourse so the
 * free-plan quota cannot be bypassed by importing; existing codes require
 * an explicit overwrite.
 */

const ALLOWED_TOP = new Set([
  'Slides', 'Notes', 'Assignments', 'Labs', 'CompetitiveExam',
  'InstructorHandouts', 'Videos', 'Accreditation', 'syllabi', 'master_supporting_docs',
]);

export function parseZip(buffer) {
  if (!Buffer.isBuffer(buffer) || buffer.length < 22) throw new HttpError(400, 'Not a zip file (too small).');
  // Locate End Of Central Directory by scanning the tail.
  let eocd = -1;
  const scanFrom = Math.max(0, buffer.length - 65557);
  for (let i = buffer.length - 22; i >= scanFrom; i--) {
    if (buffer.readUInt32LE(i) === 0x06054b50) { eocd = i; break; }
  }
  if (eocd === -1) throw new HttpError(400, 'Not a zip file (no end-of-central-directory record).');
  const count = buffer.readUInt16LE(eocd + 10);
  const centralSize = buffer.readUInt32LE(eocd + 12);
  const centralOffset = buffer.readUInt32LE(eocd + 16);
  if (count === 0xffff || centralSize === 0xffffffff || centralOffset === 0xffffffff) {
    throw new HttpError(400, 'ZIP64 archives are not supported yet — re-zip the course backup (AcadEng backups are never ZIP64).');
  }
  if (centralOffset + centralSize > buffer.length) throw new HttpError(400, 'Corrupt zip: central directory runs past end of file.');
  const entries = [];
  let p = centralOffset;
  for (let k = 0; k < count; k++) {
    if (p + 46 > buffer.length || buffer.readUInt32LE(p) !== 0x02014b50) throw new HttpError(400, 'Corrupt zip: bad central directory entry.');
    const method = buffer.readUInt16LE(p + 10);
    const compSize = buffer.readUInt32LE(p + 20);
    const nameLen = buffer.readUInt16LE(p + 28);
    const extraLen = buffer.readUInt16LE(p + 30);
    const commentLen = buffer.readUInt16LE(p + 32);
    const localOffset = buffer.readUInt32LE(p + 42);
    const name = buffer.subarray(p + 46, p + 46 + nameLen).toString('utf8');
    if (compSize === 0xffffffff || localOffset === 0xffffffff) {
      throw new HttpError(400, 'ZIP64 archives are not supported yet — re-zip the course backup (AcadEng backups are never ZIP64).');
    }
    if (localOffset + 30 > buffer.length || buffer.readUInt32LE(localOffset) !== 0x04034b50) {
      throw new HttpError(400, `Corrupt zip: bad local header for "${name}".`);
    }
    const lNameLen = buffer.readUInt16LE(localOffset + 26);
    const lExtraLen = buffer.readUInt16LE(localOffset + 28);
    const dataStart = localOffset + 30 + lNameLen + lExtraLen;
    const raw = buffer.subarray(dataStart, dataStart + compSize);
    let data;
    if (method === 0) data = Buffer.from(raw);
    else if (method === 8) {
      try { data = zlib.inflateRawSync(raw); }
      catch { throw new HttpError(400, `Corrupt zip: cannot inflate "${name}".`); }
    } else {
      throw new HttpError(415, `Unsupported zip compression (method ${method}) for "${name}" — re-zip with store/deflate.`);
    }
    entries.push({ name, data });
    p += 46 + nameLen + extraLen + commentLen;
  }
  return entries;
}

function unsafeName(name) {
  const n = name.replaceAll('\\', '/');
  if (/^[a-zA-Z]:/.test(n) || n.startsWith('/')) return 'absolute path';
  if (n.split('/').some((seg) => seg === '..')) return '".." traversal';
  return null;
}

function codeOfEntry(rel) {
  const segs = rel.split('/');
  if (segs[0] === 'syllabi') {
    const m = segs[1].match(/^([A-Za-z0-9][A-Za-z0-9_-]*?)(?:\.md$|\.progress\.yaml$|-lecture-schedule\.md$|-plans$)/);
    return m ? m[1].toUpperCase() : null;
  }
  if (segs.length > 1) return segs[1].toUpperCase();
  return null;
}

export async function importCourseBackup(repoRoot, buffer, { overwrite = false } = {}) {
  const rawEntries = parseZip(buffer);
  const entries = [];
  const skipped = [];
  for (const e of rawEntries) {
    const rel = e.name.replaceAll('\\', '/');
    const why = unsafeName(rel);
    if (why) throw new HttpError(400, `Unsafe zip entry "${e.name}" (${why}) — import aborted, nothing was written.`);
    if (rel.endsWith('/') || rel.startsWith('__MACOSX/') || rel.endsWith('.DS_Store') || rel === 'BACKUP-README.txt') continue;
    const top = rel.split('/')[0];
    if (!ALLOWED_TOP.has(top)) { skipped.push(rel); continue; }
    entries.push({ rel, data: e.data });
  }
  if (!entries.length) throw new HttpError(400, 'Zip contains no AcadEng course folders (Slides/, syllabi/, …) — is this a course backup?');

  const counts = new Map();
  for (const e of entries) {
    const c = codeOfEntry(e.rel);
    if (c) counts.set(c, (counts.get(c) || 0) + 1);
  }
  const [code] = [...counts.entries()].sort((a, b) => b[1] - a[1])[0] || [];
  if (!code) throw new HttpError(400, 'Could not determine the course code from the zip paths.');
  assertCourseCode(code);
  const mine = entries.filter((e) => codeOfEntry(e.rel) === code);
  const foreign = entries.length - mine.length;

  // Conflict check first — never write anything on conflict.
  const conflicts = [];
  for (const e of mine) {
    try {
      await fs.stat(resolveWithin(repoRoot, e.rel));
      conflicts.push(e.rel);
    } catch { /* new file */ }
  }
  const existed = conflicts.length > 0;
  if (existed && !overwrite) {
    throw new HttpError(409, `Course ${code} already has files in this workspace (${conflicts.length} conflict(s), e.g. ${conflicts[0]}). Import again with overwrite to replace them.`);
  }

  if (!existed) {
    const syl = mine.find((e) => e.rel === `syllabi/${code}.md`);
    let title = code;
    if (syl) {
      const h1 = syl.data.toString('utf8').match(/^#\s+(.+)$/m);
      if (h1) title = h1[1].replace(/\s*\([^)]*\)\s*$/, '').trim() || code;
    }
    // Scaffold via createCourse: enforces the plan quota (403 propagates).
    await createCourse(repoRoot, { code, title, level: 'Undergraduate' });
  }

  let books = 0;
  for (const e of mine) {
    const dest = resolveWithin(repoRoot, e.rel);
    await fs.mkdir(path.dirname(dest), { recursive: true });
    await fs.writeFile(dest, e.data);
    if (e.rel.includes('/supporting_books/')) books += 1;
  }
  return {
    code,
    created: !existed,
    overwritten: Boolean(existed && overwrite),
    files: mine.length,
    booksIncluded: books,
    skippedForeign: foreign,
    skippedPaths: skipped.length,
  };
}
