import { scanQuality, releaseReview, assertReleaseReady } from './quality.js';
import fs from 'node:fs/promises';
import path from 'node:path';
import { HttpError, resolveWithin, relDisplay } from './security.js';
import { getLocalLicense, licenseQuotaIssue } from './license.js';

export const COURSE_CODE_RE = /^[A-Za-z0-9][A-Za-z0-9_-]{1,11}$/;

export function assertCourseCode(code) {
  if (!code || !COURSE_CODE_RE.test(code)) throw new HttpError(400, `Invalid course code "${code}". Use 2-12 letters/digits (e.g. COURSE101).`);
  return code.toUpperCase();
}

async function readDirSafe(abs) {
  try { return await fs.readdir(abs, { withFileTypes: true }); } catch { return []; }
}

async function exists(p) { try { await fs.access(p); return true; } catch { return false; } }

function titleFromHeading(md, fallback) {
  const m = md.match(/^#\s+(.+)$/m);
  if (!m) return fallback;
  // "# Data Structures (PCC CS-301) — B.Tech CSE, Semester 3" -> "Data Structures"
  return m[1].split('(')[0].replace(/\s*—.*$/, '').trim() || fallback;
}

/** Courses = syllabi/<CODE>.md ∪ master_supporting_docs/<CODE>/. */
export async function listCourses(repoRoot) {
  const syllabusDir = path.join(repoRoot, 'syllabi');
  const docsDir = path.join(repoRoot, 'master_supporting_docs');
  const codes = new Map();

  for (const e of await readDirSafe(syllabusDir)) {
    if (!e.isFile() || !e.name.endsWith('.md')) continue;
    const code = e.name.replace(/\.md$/, '');
    if (/Lab_Syllabus/i.test(code) || code.includes('_v')) continue;
    // Ignore companion schedule files (e.g. CS401-lecture-schedule.md) and any
    // filename that is not a plain course code (hyphen/underscore codes allowed,
    // matching assertCourseCode so e.g. DBMS-01 is its own course).
    if (/schedule$/i.test(code) || !/^[A-Za-z0-9][A-Za-z0-9_-]{1,11}$/.test(code)) continue;
    codes.set(code.toUpperCase(), { code: code.toUpperCase(), hasSyllabus: true });
  }
  for (const e of await readDirSafe(docsDir)) {
    if (!e.isDirectory()) continue;
    const code = e.name.toUpperCase();
    const prev = codes.get(code) || { code, hasSyllabus: false };
    prev.hasSources = true;
    codes.set(code, prev);
  }

  const out = [];
  for (const c of codes.values()) {
    let title = c.code;
    const syl = path.join(syllabusDir, `${c.code}.md`);
    if (await exists(syl)) {
      try { title = titleFromHeading(await fs.readFile(syl, 'utf8'), c.code); } catch { /* keep code */ }
    }
    out.push({ code: c.code, title, hasSyllabus: Boolean(c.hasSyllabus), hasSources: Boolean(c.hasSources) });
  }
  return out.sort((a, b) => a.code.localeCompare(b.code));
}

/** Parse a syllabus markdown file into heading sections + schedule rows. */
export function parseSyllabusMarkdown(md) {
  const sections = [];
  const rows = [];
  let current = { heading: 'Overview', level: 1, rows: [] };
  sections.push(current);
  let inFence = false;
  for (const line of md.split('\n')) {
    // Ignore fenced code blocks — `# comment` lines inside ```sh blocks are
    // not markdown headings and must not steal the surrounding schedule rows.
    if (/^\s*```/.test(line)) { inFence = !inFence; continue; }
    if (inFence) continue;
    const h = line.match(/^(#{1,3})\s+(.+)$/);
    if (h) { current = { heading: h[2].trim(), level: h[1].length, rows: [] }; sections.push(current); continue; }
    const cells = line.trim().split('|').filter((_, i, a) => !(i === 0 && a.length && a[0].trim() === '') && !(i === a.length - 1 && a[a.length - 1].trim() === '')).map((c) => c.trim());
    const firstCell = (cells[0] || '').toLowerCase();
    const isHeaderRow = firstCell === 'week' || firstCell === 'lecture' || firstCell === 'weeks';
    if (!isHeaderRow && cells.length >= 2 && /week|lecture|^l?\d/i.test(cells[0]) && !/^[-:\s]+$/.test(cells.join(''))) {
      const row = { label: cells[0], topic: cells[1] || '', rest: cells.slice(2) };
      current.rows.push(row); rows.push(row);
    }
  }
  return { sections: sections.filter((s) => s.heading !== 'Overview' || s.rows.length), rows };
}

export async function getCourseDetail(repoRoot, codeRaw) {
  const code = assertCourseCode(codeRaw);
  const syllabusPath = path.join(repoRoot, 'syllabi', `${code}.md`);
  let syllabus = null;
  if (await exists(syllabusPath)) {
    const md = await fs.readFile(syllabusPath, 'utf8');
    syllabus = { title: titleFromHeading(md, code), ...parseSyllabusMarkdown(md) };
  }
  const { lectures } = await lectureArtifacts(repoRoot, code);
  const sourcesDir = path.join(repoRoot, 'master_supporting_docs', code);
  const sourceGroups = {};
  for (const g of ['supporting_books', 'supporting_slides', 'supporting_papers']) {
    sourceGroups[g] = (await readDirSafe(path.join(sourcesDir, g))).map((e) => e.name).sort();
  }
  return { code, title: syllabus?.title || code, hasSyllabus: Boolean(syllabus), syllabus, lectures, sources: sourceGroups };
}

/* ------------------------------------------------------------------ */
/* Lecture schedule (syllabi/<CODE>-lecture-schedule.md)               */
/* ------------------------------------------------------------------ */

export function scheduleRelPath(codeRaw) {
  return `syllabi/${assertCourseCode(codeRaw)}-lecture-schedule.md`;
}

export function slugifyTitle(title) {
  return String(title || '')
    .toLowerCase()
    .replace(/^lecture\s*\d+[\s:.-]*/i, '')
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 80);
}

function splitTableRow(line) {
  return line.trim().replace(/^\||\|$/g, '').split('|').map((c) => c.trim());
}

/**
 * Parse the LLM-drafted schedule markdown. Tolerant by design: the studio
 * renders whatever well-formed tables it finds, unit by unit.
 */
export function parseLectureSchedule(md, builtLectures = []) {
  const units = [];
  const notes = [];
  let current = null;
  let inNotes = false;
  for (const rawLine of String(md || '').split(/\r?\n/)) {
    const line = rawLine.trim();
    const h = line.match(/^##\s+(.+)$/);
    if (h) {
      const heading = h[1].trim();
      if (/sequencing/i.test(heading)) { inNotes = true; current = null; continue; }
      inNotes = false;
      const expected = heading.match(/^(.*?)\s*\((\d+)\s+lectures?\)\s*$/i);
      current = {
        unit: (expected ? expected[1] : heading).trim(),
        lecturesExpected: expected ? Number(expected[2]) : null,
        lectures: [],
      };
      units.push(current);
      continue;
    }
    if (inNotes) {
      const b = line.match(/^[-*]\s+(.+)$/);
      if (b) notes.push(b[1].trim());
      continue;
    }
    if (!current || !line.startsWith('|')) continue;
    const cells = splitTableRow(line);
    if (cells.length < 2) continue;
    if (/^:?-+:?$/.test(cells[0].replace(/\s/g, '')) || /^#/.test(cells[0])) continue; // separator / header
    if (/^lecture title$/i.test(cells[1]) ||
        (/^(lecture|session|week|no\.?)$/i.test(cells[0]) && /^(title|topic|lecture|subject)$/i.test(cells[1]))) continue;
    const num = Number.parseInt(cells[0], 10);
    const title = (cells[1] || '').replace(/\*\*/g, '').trim();
    if (!title) continue;
    const slug = slugifyTitle(title);
    const exact = builtLectures.filter((l) => l.slug === slug || l.id === slug);
    const candidates = exact.length ? exact : builtLectures.filter((l) =>
      slug && l.slug && (slug.includes(l.slug) || l.slug.includes(slug)));
    const built = candidates.find((l) => Number(l.number) === num)
      || (candidates.length === 1 ? candidates[0] : null);
    current.lectures.push({
      number: Number.isFinite(num) ? num : current.lectures.length + 1,
      title,
      subtopics: (cells[2] || '').replace(/\*\*/g, ''),
      readings: cells[3] || '',
      deliverable: cells[4] || '',
      slug,
      builtLectureId: built ? built.id : null,
    });
  }
  const total = units.reduce((s, u) => s + u.lectures.length, 0);
  const built = units.reduce((s, u) => s + u.lectures.filter((l) => l.builtLectureId).length, 0);
  return { units, notes, total, built };
}

export async function getLectureSchedule(repoRoot, codeRaw) {
  const code = assertCourseCode(codeRaw);
  const rel = scheduleRelPath(code);
  const abs = path.join(repoRoot, rel);
  let stat;
  try { stat = await fs.stat(abs); } catch { return { exists: false, code, path: rel, units: [], notes: [], total: 0, built: 0, generatedAt: null }; }
  const md = await fs.readFile(abs, 'utf8');
  const { lectures } = await lectureArtifacts(repoRoot, code);
  const parsed = parseLectureSchedule(md, lectures);
  return { exists: true, code, path: rel, generatedAt: stat.mtime.toISOString(), ...parsed };
}

/* ------------------------------------------------------------------ */
/* Artifact grouping by lecture                                        */
/* ------------------------------------------------------------------ */

const STRIP_SUFFIXES = ['-coding-assignment', '-assignment', '-solutions', '-answers', '-questions', '-notes', '-lab', '-reference'];

export function lectureKeyFromFilename(filename) {
  const stem = filename.replace(/-explainer(?:-script)?(?=\.(?:mp4|md)$)/i, '');
  const base = stem.replace(/\.(tex|pdf|md|mp4|aux|log|out|bbl|blg|nav|snm|toc|vrb|synctex\.gz)$/i, '');
  const m = base.match(/^(\d{1,3}[a-zA-Z]?)[-_]?(.*)$/);
  if (!m) return null;
  let slug = m[2].toLowerCase();
  for (const s of STRIP_SUFFIXES) if (slug.endsWith(s)) slug = slug.slice(0, -s.length);
  slug = slug.replace(/_+/g, '-').replace(/^-+|-+$/g, '');
  return { number: m[1], slug, id: slug ? `${m[1]}-${slug}` : m[1] };
}

const LECTURE_DIRS = [
  { kind: 'slides', dir: 'Slides', exts: ['.tex'] },
  { kind: 'notes', dir: 'Notes', exts: ['.tex'] },
  { kind: 'assignments', dir: 'Assignments', exts: ['.tex'] },
  { kind: 'labs', dir: 'Labs', exts: ['.tex'] },
  { kind: 'exam', dir: 'CompetitiveExam', exts: ['.tex'] },
  { kind: 'handouts', dir: 'InstructorHandouts', exts: ['.tex'] },
  { kind: 'videos', dir: 'Videos', exts: ['.md', '.mp4'] },
];

export async function lectureArtifacts(repoRoot, codeRaw) {
  const code = assertCourseCode(codeRaw);
  const byId = new Map();
  const ensure = (k) => {
    if (!byId.has(k.id)) byId.set(k.id, { id: k.id, number: k.number, slug: k.slug, title: prettify(k.slug), artifacts: {}, badges: {} });
    return byId.get(k.id);
  };
  for (const { kind, dir, exts } of LECTURE_DIRS) {
    const abs = path.join(repoRoot, dir, code);
    for (const e of await readDirSafe(abs)) {
      if (!e.isFile() || !exts.some((x) => e.name.toLowerCase().endsWith(x))) continue;
      const k = lectureKeyFromFilename(e.name);
      if (!k) continue;
      const lec = ensure(k);
      (lec.artifacts[kind] ||= []).push(`${dir}/${code}/${e.name}`);
    }
  }
  const lectures = [...byId.values()].sort((a, b) => a.number.localeCompare(b.number, undefined, { numeric: true }) || a.slug.localeCompare(b.slug));
  for (const l of lectures) l.badges = computeBadges(l);
  return { code, lectures };
}

function prettify(slug) {
  return slug.replace(/-/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase()).trim() || 'Lecture';
}

/** Privacy classification — fail-closed: anything unrecognised is Private. */
export function classifyArtifact(relPath) {
  const p = String(relPath).replace(/\\/g, '/');
  const base = path.basename(p).toLowerCase();
  const segs = p.split('/').map((s) => s.toLowerCase());

  if (segs.includes('instructorhandouts') || segs.includes('minors') || segs.includes('accreditation')) {
    return { visibility: 'private', reason: 'Instructor-only area — never published to docs/' };
  }
  if (segs.some((s) => s.includes('reference'))) return { visibility: 'private', reason: 'Lab reference/solution material' };
  if (/-solutions(\.|-|$)/.test(base) || /solutions\.tex$/.test(base)) return { visibility: 'private', reason: 'Answer key / solution key' };
  if (/-answers\.tex$/.test(base) || base.includes('answer-key') || base.includes('answer_key')) return { visibility: 'private', reason: 'Answer key' };
  if (base.includes('-handout')) return { visibility: 'private', reason: 'Instructor handout' };

  if (p.startsWith('Slides/') || p.startsWith('Notes/')) return { visibility: 'student', reason: 'Lecture material' };
  if (p.startsWith('Assignments/')) return { visibility: 'student', reason: 'Student assignment sheet (no key)' };
  if (p.startsWith('CompetitiveExam/') && !/-answers/.test(base)) return { visibility: 'student', reason: 'Exam practice questions' };
  if (p.startsWith('Labs/')) return { visibility: 'student', reason: 'Student lab sheet' };
  if (p.startsWith('Videos/')) return { visibility: 'student', reason: 'Explainer video / storyboard' };
  if (p.startsWith('docs/')) return { visibility: 'student', reason: 'Already published under docs/' };

  return { visibility: 'private', reason: 'Unclassified — treated as private (fail-closed)' };
}

export function computeBadges(lecture) {
  const a = lecture.artifacts;
  const has = (kind, pred = () => true) => (a[kind] || []).some(pred);
  return {
    slides: has('slides'),
    notes: has('notes'),
    assignment: has('assignments', (p) => !/-solutions/i.test(p)),
    assignmentKey: has('assignments', (p) => /-solutions/i.test(p)),
    lab: has('labs', (p) => !/-reference/i.test(p)),
    handout: has('handouts'),
    examPractice: has('exam', (p) => !/-answers/i.test(p)),
    video: has('videos', (p) => /\.mp4$/i.test(p)),
    storyboard: has('videos', (p) => /\.md$/i.test(p)),
  };
}

/* ------------------------------------------------------------------ */
/* Course creation & source import                                     */
/* ------------------------------------------------------------------ */

/* ------------------------------------------------------------------ */
/* Course-wise folder view: Courses/<CODE>/ → symlinks to the canonical */
/* skill folders, so instructors can browse one folder per course while */
/* the repo keeps a single source of truth (no duplicated files).      */
/* ------------------------------------------------------------------ */

const COURSE_FOLDER_LINKS = [
  { name: 'syllabus.md', target: (c) => `syllabi/${c}.md`, kind: 'file' },
  { name: 'slides', target: (c) => `Slides/${c}`, kind: 'dir' },
  { name: 'notes', target: (c) => `Notes/${c}`, kind: 'dir' },
  { name: 'assignments', target: (c) => `Assignments/${c}`, kind: 'dir' },
  { name: 'labs', target: (c) => `Labs/${c}`, kind: 'dir' },
  { name: 'exam-practice', target: (c) => `CompetitiveExam/${c}`, kind: 'dir' },
  { name: 'videos', target: (c) => `Videos/${c}`, kind: 'dir' },
  { name: 'instructor', target: (c) => `InstructorHandouts/${c}`, kind: 'dir' },
  { name: 'sources', target: (c) => `master_supporting_docs/${c}`, kind: 'dir' },
  { name: 'published', target: (c) => `docs/courses/${c.toLowerCase()}`, kind: 'dir' },
];

async function ensureSymlink(repoRoot, dirAbs, name, targetRel, kind) {
  const targetAbs = path.join(repoRoot, targetRel);
  if (!(await exists(targetAbs))) return false;
  const linkAbs = path.join(dirAbs, name);
  try { await fs.lstat(linkAbs); return false; } catch { /* create link */ }
  try {
    const targetForLink = process.platform === 'win32' ? targetAbs : path.relative(dirAbs, targetAbs);
    const type = kind === 'dir' ? (process.platform === 'win32' ? 'junction' : 'dir') : 'file';
    await fs.symlink(targetForLink, linkAbs, type);
    return true;
  } catch { return false; }
}

/**
 * Create/refresh Courses/<CODE>/ — a course-wise folder whose entries are
 * symlinks to the canonical folders (Slides/<CODE>, Notes/<CODE>, …). Idempotent
 * and non-destructive: existing real files/folders are never replaced.
 */
export async function ensureCourseFolder(repoRoot, codeRaw) {
  const code = assertCourseCode(codeRaw);
  const coursesDir = path.join(repoRoot, 'Courses');
  const dirAbs = path.join(coursesDir, code);
  await fs.mkdir(dirAbs, { recursive: true });

  for (const l of COURSE_FOLDER_LINKS) {
    await ensureSymlink(repoRoot, dirAbs, l.name, l.target(code), l.kind);
  }

  // Self-describing README inside the course folder
  const readmeRel = `Courses/${code}/README.md`;
  const readmeAbs = path.join(dirAbs, 'README.md');
  const titleLine = `# ${code} — course folder`;
  if (!(await exists(readmeAbs))) {
    const md = `${titleLine}

This folder gives you a **course-wise view** of everything for ${code}.
Every entry here is a link to the canonical folder used by the repo skills —
there is only one copy of each file.

| In this folder | Real location |
|---|---|
| \`syllabus.md\` | \`syllabi/${code}.md\` |
| \`slides/\` | \`Slides/${code}/\` |
| \`notes/\` | \`Notes/${code}/\` |
| \`assignments/\` | \`Assignments/${code}/\` |
| \`labs/\` | \`Labs/${code}/\` |
| \`exam-practice/\` | \`CompetitiveExam/${code}/\` |
| \`videos/\` | \`Videos/${code}/\` |
| \`instructor/\` | \`InstructorHandouts/${code}/\` (private) |
| \`sources/\` | \`master_supporting_docs/${code}/\` (never uploaded) |
| \`published/\` | \`docs/courses/${code.toLowerCase()}/\` (GitHub Pages hub) |

Build the course hub (Studio → Publish, or Settings → GitHub Pages) to fill
\`published/\`, then push \`docs/\` to GitHub Pages.
`;
    await fs.writeFile(readmeAbs, md, 'utf8');
  }

  await refreshCoursesIndex(repoRoot);
  return dirAbs;
}

async function refreshCoursesIndex(repoRoot) {
  const coursesDir = path.join(repoRoot, 'Courses');
  try {
    await fs.mkdir(coursesDir, { recursive: true });
    const names = (await fs.readdir(coursesDir, { withFileTypes: true }))
      .filter((e) => e.isDirectory() && COURSE_CODE_RE.test(e.name)).map((e) => e.name).sort();
    const idx = `# Courses

One folder per course — each is a course-wise view of the canonical folders.

${names.map((n) => `- [${n}](${n}/) — open \`Courses/${n}/\``).join('\n')}
`;
    await fs.writeFile(path.join(coursesDir, 'README.md'), idx, 'utf8');
  } catch { /* index is best-effort */ }
}

/** Ensure the course-wise folder exists for every course in the workspace. */
export async function ensureAllCourseFolders(repoRoot) {
  try {
    const list = await listCourses(repoRoot);
    for (const c of list) { try { await ensureCourseFolder(repoRoot, c.code); } catch { /* skip */ } }
  } catch { /* best effort */ }
}

export async function createCourse(repoRoot, { code: rawCode, title = '', level = 'Undergraduate', institution = '', instructor = '' } = {}) {
  const code = assertCourseCode(rawCode);
  // Free plan hardening: one active course per local workspace. Re-scaffolding
  // an existing course code (e.g. after syllabus import) does not take a new slot.
  const existingCodes = new Set((await listCourses(repoRoot)).map((c) => c.code));
  const issue = licenseQuotaIssue(await getLocalLicense(repoRoot), { count: existingCodes.size, code, existingCodes });
  if (issue) throw new HttpError(403, issue);
  const createdDirs = [];
  for (const sub of ['supporting_books', 'supporting_slides', 'supporting_papers']) {
    const rel = `master_supporting_docs/${code}/${sub}`;
    await fs.mkdir(path.join(repoRoot, rel), { recursive: true });
    createdDirs.push(rel);
  }
  for (const d of ['Slides', 'Notes', 'Assignments', 'Labs', 'CompetitiveExam', 'Videos', 'InstructorHandouts']) {
    const rel = `${d}/${code}`;
    await fs.mkdir(path.join(repoRoot, rel), { recursive: true });
  }
  const syllabusRel = `syllabi/${code}.md`;
  const syllabusAbs = path.join(repoRoot, syllabusRel);
  let syllabusCreated = false;
  if (!(await exists(syllabusAbs))) {
    await fs.mkdir(path.dirname(syllabusAbs), { recursive: true });
    const displayTitle = (title || code).trim();
    const md = `# ${displayTitle} (${code})

${level} · ${institution ? `Institution: ${institution} · ` : ''}${instructor ? `Instructor: ${instructor}` : ''}

## Course description

> TODO: generated by AcadEng — refine with the Syllabus workshop (Generate / Refine Syllabus).

## Learning objectives

- TODO

## Weekly schedule

| Week | Topic | Readings | Deliverable |
|---|---|---|---|
| 1 | TODO | TODO | Assignment 1 issued |
`;
    await fs.writeFile(syllabusAbs, md, 'utf8');
    syllabusCreated = true;
  }
  try { await ensureCourseFolder(repoRoot, code); } catch { /* course-wise view is best-effort */ }
  return { code, title: (title || code).trim(), level, createdDirs, folder: `Courses/${code}/`, syllabusPath: syllabusRel, syllabusCreated };
}

/**
 * Delete a course from the active workspace. Safely moves every course-owned
 * file/folder into `<repoRoot>/.studio/trash/<CODE>-<timestamp>/` (recoverable)
 * and removes the course-wise folder + published docs copies. Other courses
 * are never touched. Returns the moved paths and remaining active courses.
 */
export async function deleteCourse(repoRoot, codeRaw) {
  const code = assertCourseCode(codeRaw);
  const slug = code.toLowerCase();
  const rels = new Set([
    `Courses/${code}`,
    `Slides/${code}`, `Notes/${code}`, `Assignments/${code}`, `Labs/${code}`,
    `CompetitiveExam/${code}`, `Videos/${code}`, `InstructorHandouts/${code}`,
    `master_supporting_docs/${code}`,
    `docs/courses/${slug}`, `docs/slides/${code}`, `docs/notes/${code}`,
    `docs/assignments/${code}`, `docs/competitive-exam/${code}`, `docs/labs/${code}`, `docs/videos/${code}`,
  ]);
  // Exact course-owned companions only — never prefix-match other courses
  // (deleting DBMS must not touch DBMS-01, whose files also start with "DBMS-").
  rels.add(`syllabi/${code}.md`);
  rels.add(`syllabi/${code}-lecture-schedule.md`);
  rels.add(`syllabi/${code}-plans`);
  rels.add(`syllabi/${code}.progress.yaml`);
  const existing = [];
  for (const rel of rels) {
    try { await fs.lstat(path.join(repoRoot, rel)); existing.push(rel); } catch { /* not present */ }
  }
  if (!existing.length) throw new HttpError(404, `Course ${code} was not found in this workspace.`);

  const stamp = new Date().toISOString().replace(/[:.]/g, '-');
  let trashRel = path.join('.studio', 'trash', `${code}-${stamp}`);
  let n = 2;
  while (await exists(path.join(repoRoot, trashRel))) trashRel = path.join('.studio', 'trash', `${code}-${stamp}-${n++}`);
  const trashAbs = path.join(repoRoot, trashRel);
  await fs.mkdir(trashAbs, { recursive: true });

  const moved = [];
  for (const rel of existing.sort()) {
    const src = path.join(repoRoot, rel);
    const dest = path.join(trashAbs, rel);
    await fs.mkdir(path.dirname(dest), { recursive: true });
    await fs.rename(src, dest);
    moved.push(rel);
  }
  await fs.writeFile(path.join(trashAbs, 'manifest.json'), JSON.stringify({
    code,
    moved,
    deletedAt: new Date().toISOString(),
    note: 'Moved to trash by AcadEng. To restore, move these paths back into the workspace root.',
  }, null, 2) + '\n', 'utf8');

  await refreshCoursesIndex(repoRoot);
  const remaining = (await listCourses(repoRoot)).map((c) => ({ code: c.code, title: c.title }));
  const trashDir = trashRel.split(path.sep).join('/');
  return {
    ok: true, code, moved, trashDir, remaining,
    hadPublishedDocs: existing.some((rel) => rel.startsWith('docs/')),
  };
}

const SOURCE_SUBDIRS = { books: 'supporting_books', slides: 'supporting_slides', papers: 'supporting_papers' };
const SOURCE_EXTS = ['.pdf', '.md', '.txt', '.tex', '.docx', '.pptx', '.xlsx', '.epub', '.zip', '.png', '.jpg', '.jpeg'];

export async function importSource(repoRoot, codeRaw, { subdir = 'books', filename, dataBase64 } = {}) {
  const code = assertCourseCode(codeRaw);
  const target = SOURCE_SUBDIRS[subdir];
  if (!target) throw new HttpError(400, `subdir must be one of: ${Object.keys(SOURCE_SUBDIRS).join(', ')}`);
  const safeName = path.basename(String(filename || ''));
  if (!safeName || safeName === '.' || safeName === '..') throw new HttpError(400, 'filename is required');
  if (!SOURCE_EXTS.some((x) => safeName.toLowerCase().endsWith(x))) throw new HttpError(400, `Unsupported file type. Allowed: ${SOURCE_EXTS.join(' ')}`);
  if (!dataBase64 || typeof dataBase64 !== 'string') throw new HttpError(400, 'dataBase64 file content is required');
  const buf = Buffer.from(dataBase64, 'base64');
  if (buf.length === 0) throw new HttpError(400, 'empty file');
  if (buf.length > 100 * 1024 * 1024) throw new HttpError(413, 'file exceeds 100 MB local-import limit');

  const dirRel = `master_supporting_docs/${code}/${target}`;
  const dirAbs = resolveWithin(repoRoot, dirRel);
  await fs.mkdir(dirAbs, { recursive: true });
  const destAbs = path.join(dirAbs, safeName);
  await fs.writeFile(destAbs, buf);
  return { code, subdir, path: relDisplay(repoRoot, destAbs), bytes: buf.length };
}

/* ------------------------------------------------------------------ */
/* Safe publish: student PDFs -> docs/ (mirrors scripts/sync_to_docs.sh layout) */
/* ------------------------------------------------------------------ */

export async function publishPlan(repoRoot, codeRaw, { lecture } = {}) {
  const code = assertCourseCode(codeRaw);
  const { lectures: allLectures } = await lectureArtifacts(repoRoot, code);
  let lectures = allLectures;
  let selectedLecture = null;
  if (lecture) {
    const wanted = String(lecture).trim().toLowerCase();
    selectedLecture = allLectures.find((l) => {
      const num = String(l.number).toLowerCase();
      return l.id.toLowerCase() === wanted
        || (l.slug && l.slug.toLowerCase() === wanted)
        || num === wanted
        || String(Number(l.number)) === wanted
        || num.padStart(2, '0') === wanted;
    }) || null;
    if (!selectedLecture) {
      throw new HttpError(404, `Lecture "${lecture}" was not found in ${code}.`);
    }
    lectures = [selectedLecture];
  }
  const planned = [];
  const privateFiles = [];

  const consider = async (srcRel, destRel) => {
    const cls = classifyArtifact(srcRel);
    if (cls.visibility !== 'student') { privateFiles.push({ path: srcRel, reason: cls.reason }); return; }
    const srcAbs = path.join(repoRoot, srcRel);
    const pdfRel = srcRel.replace(/\.tex$/i, '.pdf');
    const pdfAbs = path.join(repoRoot, pdfRel);
    if (await exists(pdfAbs)) planned.push({ src: pdfRel, dest: destRel.replace(/\.tex$/i, '.pdf') });
  };

  const stem = (p) => path.basename(p).replace(/\.tex$/i, '');
  for (const l of lectures) {
    for (const p of l.artifacts.slides || []) await consider(p, `docs/slides/${code}/${stem(p)}.pdf`);
    for (const p of l.artifacts.notes || []) await consider(p, `docs/notes/${code}/${stem(p)}.pdf`);
    for (const p of l.artifacts.assignments || []) await consider(p, `docs/assignments/${code}/${stem(p)}.pdf`);
    for (const p of l.artifacts.exam || []) await consider(p, `docs/competitive-exam/${code}/${stem(p)}.pdf`);
    for (const p of l.artifacts.labs || []) await consider(p, `docs/labs/${code}/${stem(p)}.pdf`);
    for (const p of l.artifacts.videos || []) {
      if (!/\.mp4$/i.test(p)) continue;
      const cls = classifyArtifact(p);
      if (cls.visibility !== 'student') { privateFiles.push({ path: p, reason: cls.reason }); continue; }
      if (await exists(path.join(repoRoot, p))) planned.push({ src: p, dest: `docs/videos/${code}/${path.basename(p)}` });
    }
    for (const p of l.artifacts.assignments || []) {
      if (/-solutions/i.test(p)) privateFiles.push({ path: p.replace(/\.tex$/i, '.pdf'), reason: 'Answer key — locked out of docs/' });
    }
  }
  return {
    code,
    lecture: selectedLecture ? { id: selectedLecture.id, number: selectedLecture.number, title: selectedLecture.title } : null,
    planned,
    review: releaseReview(await scanQuality(repoRoot, code), allLectures, selectedLecture),
    privateFiles,
  };
}

/** List student files already published under docs/ for a course (for hub rebuilds without re-copying everything). */
export async function publishedCourseFiles(repoRoot, codeRaw) {
  const code = assertCourseCode(codeRaw);
  const dirs = ['slides', 'notes', 'assignments', 'competitive-exam', 'labs', 'videos'];
  const out = [];
  for (const d of dirs) {
    const absDir = path.join(repoRoot, 'docs', d, code);
    for (const e of await readDirSafe(absDir)) {
      if (!e.isFile()) continue;
      const rel = `docs/${d}/${code}/${e.name}`;
      out.push({ src: rel, dest: rel });
    }
  }
  return out;
}

export async function publishCourse(repoRoot, codeRaw, { dryRun = true, lecture } = {}) {
  const plan = await publishPlan(repoRoot, codeRaw, { lecture });
  if (dryRun) return { ...plan, dryRun: true, copied: [] };
  assertReleaseReady(plan.code, plan.review);
  const copied = [];
  for (const item of plan.planned) {
    const cls = classifyArtifact(item.src);
    if (cls.visibility !== 'student') continue; // defence in depth: never copy a private file
    const srcAbs = resolveWithin(repoRoot, item.src);
    const destAbs = resolveWithin(repoRoot, item.dest);
    await fs.mkdir(path.dirname(destAbs), { recursive: true });
    await fs.copyFile(srcAbs, destAbs);
    copied.push(item);
  }
  plan.copied = copied;
  plan.dryRun = false;
  return plan;
}
