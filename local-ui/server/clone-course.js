import fs from 'node:fs';
import path from 'node:path';
import { assertCourseCode, createCourse, lectureArtifacts, listCourses } from './courses.js';
import { HttpError } from './security.js';

/**
 * Clone a course for a new term: scaffold the destination course (normal
 * free-plan quota applies via createCourse), then copy the syllabus,
 * schedule/plans and every built lecture pack (.tex/.pdf/.md/.mp4) so the
 * new term starts from last term's materials instead of regenerating them
 * at full AI cost. Textbook PDFs under supporting_books/ are deliberately
 * NOT copied (large, and usually re-dropped per term); supporting slides
 * and papers are copied. Build artefacts (.aux/.log/…) are skipped.
 */
const COPY_DIRS = ['Slides', 'Notes', 'Assignments', 'Labs', 'CompetitiveExam', 'InstructorHandouts', 'Videos'];
const SKIP_SUFFIXES = ['.aux', '.log', '.out', '.nav', '.snm', '.toc', '.vrb', '.bbl', '.blg', '.synctex.gz'];

function copyTree(src, dest) {
  if (!fs.existsSync(src)) return 0;
  let files = 0;
  fs.cpSync(src, dest, {
    recursive: true,
    filter: (s) => {
      const lower = s.toLowerCase();
      if (SKIP_SUFFIXES.some((x) => lower.endsWith(x))) return false;
      if (fs.statSync(s).isFile()) files += 1;
      return true;
    },
  });
  return files;
}

function countFiles(dir) {
  if (!fs.existsSync(dir)) return 0;
  let n = 0;
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    if (e.isDirectory()) n += countFiles(path.join(dir, e.name));
    else if (e.isFile()) n += 1;
  }
  return n;
}

export async function cloneCourse(repoRoot, codeRaw, { newCode: rawNewCode = '', title = '' } = {}) {
  const source = assertCourseCode(codeRaw);
  const dest = assertCourseCode(String(rawNewCode || '').trim().toUpperCase());
  if (source === dest) throw new HttpError(400, 'New course code must differ from the source course.');
  const courses = await listCourses(repoRoot);
  const srcCourse = courses.find((c) => c.code === source);
  if (!srcCourse) throw new HttpError(404, `Course ${source} not found.`);
  if (courses.some((c) => c.code === dest)) {
    throw new HttpError(409, `Course code ${dest} already exists — choose a different code so its folders stay untouched.`);
  }

  // Scaffolds folders + stub syllabus; free-plan quota (403) propagates.
  await createCourse(repoRoot, {
    code: dest,
    title: (title || '').trim() || `${srcCourse.title || source} (copy)`,
    level: 'Undergraduate',
  });

  let files = 0;
  for (const base of COPY_DIRS) {
    files += copyTree(path.join(repoRoot, base, source), path.join(repoRoot, base, dest));
  }
  // Syllabus + schedule/plans metadata (overwrites the stub syllabus).
  for (const name of [`${source}.md`, `${source}-lecture-schedule.md`, `${source}.progress.yaml`]) {
    const src = path.join(repoRoot, 'syllabi', name);
    if (fs.existsSync(src)) {
      fs.copyFileSync(src, path.join(repoRoot, 'syllabi', name.replace(source, dest)));
      files += 1;
    }
  }
  files += copyTree(path.join(repoRoot, 'syllabi', `${source}-plans`), path.join(repoRoot, 'syllabi', `${dest}-plans`));
  // Supporting slides/papers copy; textbook books intentionally skipped.
  const docsSrc = path.join(repoRoot, 'master_supporting_docs', source);
  const docsDest = path.join(repoRoot, 'master_supporting_docs', dest);
  files += copyTree(path.join(docsSrc, 'supporting_slides'), path.join(docsDest, 'supporting_slides'));
  files += copyTree(path.join(docsSrc, 'supporting_papers'), path.join(docsDest, 'supporting_papers'));
  const skippedBooks = countFiles(path.join(docsSrc, 'supporting_books')) > 0;

  const { lectures } = await lectureArtifacts(repoRoot, dest);
  return { code: dest, source, created: true, files, lectures: lectures.length, skippedBooks };
}
