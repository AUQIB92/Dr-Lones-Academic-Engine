/**
 * Canonical download filenames for course materials.
 *
 *   <COURSE>_<LecNo>_<MaterialType>.<ext>
 *   e.g. DBMS_01_Slides.pdf, DBMS_01_Notes.pdf, DBMS_02_Assignment.pdf
 *
 * Course documents without a lecture number use <COURSE>_<Document>.<ext>,
 * e.g. DBMS_Syllabus.md, DBMS_Lecture_Schedule.md.
 */
import path from 'node:path';

export const MATERIAL_TYPE_BY_KIND = {
  slides: 'Slides',
  notes: 'Notes',
  assignments: 'Assignment',
  labs: 'Lab',
  exam: 'Practice',
  videos: 'Video',
  handouts: 'Handout',
  other: 'Material',
};

export function safeFileToken(value, fallback = 'Course') {
  const t = String(value ?? '').trim().replace(/[^\w.-]+/g, '_').replace(/^_+|_+$/g, '');
  return t || fallback;
}

/** "1" → "01", "01" → "01", "1a" → "01a", "10" → "10". */
export function padLectureNo(value) {
  if (value == null || String(value).trim() === '') return '';
  const s = String(value).trim();
  const m = s.match(/^(\d+)(.*)$/);
  return m ? `${m[1].padStart(2, '0')}${m[2]}` : s;
}

export function normalizeExt(ext = '') {
  if (!ext) return '';
  const e = String(ext).toLowerCase();
  return e.startsWith('.') ? e : `.${e}`;
}

/** Build `<COURSE>_<LecNo>_<MaterialType><ext>` (or `<COURSE>_<Document><ext>` without lecture). */
export function courseMaterialFilename({ courseCode, lectureNumber, materialType, ext = '' }) {
  const code = safeFileToken(String(courseCode || 'Course').toUpperCase(), 'Course');
  const lec = padLectureNo(lectureNumber);
  const type = safeFileToken(materialType || 'Material', 'Material');
  const extension = normalizeExt(ext);
  return lec ? `${code}_${lec}_${type}${extension}` : `${code}_${type}${extension}`;
}

export function syllabusFilename(courseCode, ext = '.md') {
  return courseMaterialFilename({ courseCode, materialType: 'Syllabus', ext });
}

/** Derive the convention filename from a workspace/docs relative path. */
export function downloadNameForPath(relPath) {
  const rel = String(relPath || '').replace(/\\/g, '/');
  const parts = rel.split('/').filter(Boolean);
  const base = parts[parts.length - 1] || 'file';
  if (!parts.length) return base;
  const ext = path.extname(base);
  const stem = base.slice(0, base.length - ext.length);
  const top = parts[0];

  // syllabi/DBMS.md, syllabi/DBMS-lecture-schedule.md, syllabi/DBMS-plans/01-*.md
  if (top === 'syllabi' && parts.length >= 2) {
    if (parts.length === 2) {
      const m = stem.match(/^(.+?)(?:\.progress)?(?:-lecture-schedule)?$/i);
      const code = (m?.[1] || stem).replace(/-lecture-schedule$/i, '');
      let doc = 'Document';
      if (/\.progress$/i.test(stem)) doc = 'Progress';
      else if (/-lecture-schedule$/i.test(stem)) doc = 'Lecture_Schedule';
      else doc = 'Syllabus';
      return courseMaterialFilename({ courseCode: code, materialType: doc, ext });
    }
    const folder = parts[1];
    const mPlans = folder.match(/^(.+)-plans$/i);
    const code = (mPlans?.[1] || folder).toUpperCase();
    const lec = stem.match(/^(\d{1,3}[a-zA-Z]?)/)?.[1] || '';
    return courseMaterialFilename({ courseCode: code, lectureNumber: lec, materialType: 'Lecture_Plan', ext });
  }

  const typeDirs = {
    Slides: 'Slides',
    Notes: 'Notes',
    Assignments: 'Assignment',
    Labs: 'Lab',
    CompetitiveExam: 'Practice',
    Videos: 'Video',
    InstructorHandouts: 'Handout',
  };
  const docTypeDirs = {
    slides: 'Slides',
    notes: 'Notes',
    assignments: 'Assignment',
    labs: 'Lab',
    'competitive-exam': 'Practice',
    videos: 'Video',
  };

  let dir = '';
  let code = '';
  let file = base;
  if (top === 'docs' && parts.length >= 4 && docTypeDirs[parts[1]]) {
    dir = parts[1]; code = parts[2].toUpperCase(); file = parts[3];
  } else if (typeDirs[top] && parts.length >= 3) {
    dir = top; code = parts[1].toUpperCase(); file = parts[2];
  } else {
    return base;
  }

  const fileExt = path.extname(file);
  const fileStem = file.slice(0, file.length - fileExt.length);
  const lower = fileStem.toLowerCase();
  const lec = fileStem.match(/^(\d{1,3}[a-zA-Z]?)/)?.[1] || '';

  let type = typeDirs[dir] || docTypeDirs[dir] || 'Material';
  if (dir === 'Assignments' || dir === 'assignments') {
    if (/-solutions?($|-)/i.test(lower) && !fileStem.toLowerCase().includes('solutions-')) type = 'Assignment_Key';
    else if (/-solutions?($|-)/i.test(lower)) type = 'Assignment_Key';
  } else if (dir === 'Labs' || dir === 'labs') {
    if (/reference|solution/i.test(lower)) type = 'Lab_Reference';
  } else if (dir === 'CompetitiveExam' || dir === 'competitive-exam') {
    if (/-answers?($|-)/i.test(lower)) type = 'Practice_Answers';
  } else if (dir === 'Videos' || dir === 'videos') {
    if (fileExt.toLowerCase() === '.md') type = 'Video_Storyboard';
  } else if (dir === 'InstructorHandouts') {
    type = 'Handout';
  }
  return courseMaterialFilename({ courseCode: code, lectureNumber: lec, materialType: type, ext: fileExt });
}
