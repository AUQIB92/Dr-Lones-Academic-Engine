import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createCourse, lectureArtifacts, listCourses } from './courses.js';

/**
 * Bundled sample course (CS502 — Operating Systems) for the first-run
 * "Explore a finished course" moment: seeds a real syllabus plus three
 * complete lectures (slides, notes, assignments) into the workspace so a
 * new instructor can browse Library/Previewer instantly — no toolchain,
 * no AI runner, no generation needed. Idempotent: if CS502 already exists
 * it is returned untouched. The normal free-plan quota still applies
 * (createCourse enforces it), so the sample occupies the one free course
 * slot until archived/deleted like any other course.
 */
const SAMPLE_CODE = 'CS502';
const seedDir = path.join(path.dirname(fileURLToPath(import.meta.url)), 'sample-seed');

function countFiles(dir) {
  let n = 0;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    if (entry.isDirectory()) n += countFiles(path.join(dir, entry.name));
    else if (entry.isFile()) n += 1;
  }
  return n;
}

export async function seedSampleCourse(repoRoot) {
  const existing = await listCourses(repoRoot);
  if (existing.some((c) => c.code === SAMPLE_CODE)) {
    return { code: SAMPLE_CODE, created: false, reason: 'exists' };
  }
  if (!fs.existsSync(path.join(seedDir, 'syllabi', `${SAMPLE_CODE}.md`))) {
    throw new Error('Sample course seed is not bundled with this build.');
  }
  // Scaffolds folders + a stub syllabus; quota (403) propagates to the caller.
  await createCourse(repoRoot, {
    code: SAMPLE_CODE,
    title: 'Operating Systems',
    level: 'Undergraduate',
  });
  // Overwrite the stub syllabus and drop in the prebuilt lectures. The seed
  // mirrors workspace-relative paths (syllabi/, Slides/, Notes/, Assignments/).
  fs.cpSync(seedDir, repoRoot, { recursive: true, force: true });
  const { lectures } = await lectureArtifacts(repoRoot, SAMPLE_CODE);
  return {
    code: SAMPLE_CODE,
    created: true,
    files: countFiles(seedDir),
    lectures: lectures.length,
  };
}
