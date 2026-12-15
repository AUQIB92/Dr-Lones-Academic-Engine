import fs from 'node:fs/promises';
import path from 'node:path';
import {
  assertCourseCode, lectureArtifacts, classifyArtifact, getLectureSchedule, scheduleRelPath,
} from './courses.js';

/**
 * Materials Library: every generated file for a course with real on-disk
 * state (compiled PDF preferred over .tex source), lecture metadata, privacy
 * classification and absolute workspace path. Powers the Library view.
 */

async function statSafe(abs) {
  try {
    const st = await fs.stat(abs);
    return st.isFile() ? st : null;
  } catch { return null; }
}

const ORDER = { course: 0, slides: 10, notes: 20, assignment: 30, assignmentKey: 35, labs: 40, labRef: 45, exam: 50, examAnswers: 55, handouts: 60, videos: 70, plans: 80 };

function sourceKind(kind, rel) {
  if (kind === 'assignments') return /-solutions/i.test(rel) ? { flavor: 'assignmentKey', label: 'Answer Key', order: ORDER.assignmentKey } : { flavor: 'assignment', label: 'Assignment', order: ORDER.assignment };
  if (kind === 'labs') return /reference/i.test(rel) ? { flavor: 'labRef', label: 'Lab Reference', order: ORDER.labRef } : { flavor: 'labs', label: 'Lab Sheet', order: ORDER.labs };
  if (kind === 'exam') return /-answers/i.test(rel) ? { flavor: 'examAnswers', label: 'Exam Answers', order: ORDER.examAnswers } : { flavor: 'exam', label: 'Exam Practice', order: ORDER.exam };
  if (kind === 'videos') return /\.mp4$/i.test(rel) ? { flavor: 'videos', label: 'Explainer Video', order: ORDER.videos } : { flavor: 'videos', label: 'Video Storyboard', order: ORDER.videos + 1 };
  if (kind === 'slides') return { flavor: 'slides', label: 'Slides', order: ORDER.slides };
  if (kind === 'notes') return { flavor: 'notes', label: 'Lecture Notes', order: ORDER.notes };
  if (kind === 'handouts') return { flavor: 'handouts', label: 'Instructor Handout', order: ORDER.handouts };
  return { flavor: kind, label: kind, order: 90 };
}

function previewKindFor(rel, pdfExists) {
  const ext = path.extname(rel).toLowerCase();
  if (ext === '.tex') return pdfExists ? 'pdf' : 'text';
  if (ext === '.pdf') return 'pdf';
  if (ext === '.mp4') return 'video';
  if (['.png', '.jpg', '.jpeg', '.webp', '.gif'].includes(ext)) return 'image';
  return 'text';
}

export async function getCourseLibrary(repoRoot, codeRaw) {
  const code = assertCourseCode(codeRaw);
  const { lectures } = await lectureArtifacts(repoRoot, code);
  let schedule = null;
  try { schedule = await getLectureSchedule(repoRoot, code); } catch { /* optional */ }

  // Schedule titles give proper lecture names for library grouping.
  const byArtifactId = new Map();
  const byNumber = new Map();
  for (const u of schedule?.units || []) {
    for (const l of u.lectures) {
      const num = String(l.number).padStart(2, '0');
      const meta = { number: num, title: l.title, unit: u.unit };
      if (l.builtLectureId) byArtifactId.set(l.builtLectureId, meta);
      if (!byNumber.has(num)) byNumber.set(num, meta);
    }
  }

  const items = [];
  const lectureSet = new Map();

  const pushItem = async (base) => {
    const abs = path.join(repoRoot, base.rel);
    const st = await statSafe(abs);
    if (!st) return;
    const vis = (base.visibility && typeof base.visibility === 'object')
      ? base.visibility
      : classifyArtifact(base.sourceRel || base.rel);
    const item = {
      key: base.key || `${base.lectureId || 'course'}:${base.flavor}:${base.rel}`,
      kind: base.kind || base.flavor,
      flavor: base.flavor,
      label: base.label,
      lectureId: base.lectureId || null,
      lectureNumber: base.lectureNumber || null,
      lectureTitle: base.lectureTitle || null,
      rel: base.rel,
      sourceRel: base.sourceRel || null,
      preview: base.preview || previewKindFor(base.rel, false),
      size: st.size,
      mtime: st.mtime.toISOString(),
      visibility: vis.visibility,
      reason: vis.reason || '',
      _order: base.order ?? 90,
    };
    items.push(item);
  };

  // ---- lecture materials ----
  for (const l of lectures) {
    const meta = byArtifactId.get(l.id) || byNumber.get(l.number) || null;
    const lectureNumber = meta?.number || l.number;
    const lectureTitle = meta?.title || l.title;
    lectureSet.set(l.id, { id: l.id, number: lectureNumber, title: lectureTitle });

    for (const [kind, paths] of Object.entries(l.artifacts)) {
      for (const rel of paths) {
        const { flavor, label, order } = sourceKind(kind, rel);
        const isTex = /\.tex$/i.test(rel);
        if (isTex) {
          const pdfRel = rel.replace(/\.tex$/i, '.pdf');
          const pdfSt = await statSafe(path.join(repoRoot, pdfRel));
          if (pdfSt) {
            await pushItem({
              flavor, label, order, kind, lectureId: l.id, lectureNumber, lectureTitle,
              rel: pdfRel, sourceRel: rel, preview: 'pdf',
            });
          } else {
            await pushItem({
              flavor, label, order, kind, lectureId: l.id, lectureNumber, lectureTitle,
              rel, sourceRel: null, preview: 'text',
            });
          }
        } else {
          await pushItem({
            flavor, label, order, kind, lectureId: l.id, lectureNumber, lectureTitle,
            rel, sourceRel: null, preview: previewKindFor(rel, false),
          });
        }
      }
    }
  }

  // ---- lecture plans (syllabi/<CODE>-plans/*.md) ----
  const plansDir = path.join(repoRoot, 'syllabi', `${code}-plans`);
  try {
    const files = (await fs.readdir(plansDir)).filter((f) => f.endsWith('.md')).sort();
    for (const f of files) {
      const stem = f.replace(/\.md$/, '');
      const numMatch = stem.match(/^(\d+)/);
      const num = numMatch ? numMatch[1].padStart(2, '0') : '';
      const lecMatch = lectures.find((l) => l.id === stem) || (num ? lectures.find((l) => l.number === num) : null);
      const lectureId = lecMatch?.id || stem;
      const meta = byArtifactId.get(lectureId) || (num ? byNumber.get(num) : null) || null;
      const rel = `syllabi/${code}-plans/${f}`;
      await pushItem({
        flavor: 'plans', label: 'Lecture Plan', order: ORDER.plans, lectureId,
        lectureNumber: meta?.number || lecMatch?.number || num || null, lectureTitle: meta?.title || lecMatch?.title || null,
        rel, sourceRel: null, preview: 'text',
        visibility: { visibility: 'private', reason: 'Instructor-only research & planning notes' },
      });
      if (!lectureSet.has(lectureId)) lectureSet.set(lectureId, { id: lectureId, number: num || '00', title: meta?.title || lecMatch?.title || 'Lecture plan' });
    }
  } catch { /* no plans directory */ }

  // ---- course files: syllabus + lecture schedule ----
  const syllabusRel = `syllabi/${code}.md`;
  if (await statSafe(path.join(repoRoot, syllabusRel))) {
    await pushItem({
      flavor: 'course', label: 'Syllabus', order: ORDER.course, rel: syllabusRel, sourceRel: null, preview: 'text',
      visibility: { visibility: 'private', reason: 'Course outline (not a student handout)' },
    });
  }
  const schedRel = scheduleRelPath(code);
  if (await statSafe(path.join(repoRoot, schedRel))) {
    await pushItem({
      flavor: 'course', label: 'Lecture Schedule', order: ORDER.course + 1, rel: schedRel, sourceRel: null, preview: 'text',
      visibility: { visibility: 'private', reason: 'Instructor planning document' },
    });
  }

  const lectureRank = (it) => (it.lectureId ? 1 : 0);
  items.sort((a, b) => {
    const lr = lectureRank(a) - lectureRank(b);
    if (lr) return lr;
    if (a.lectureId && b.lectureId) {
      const n = String(a.lectureNumber || '').localeCompare(String(b.lectureNumber || ''), undefined, { numeric: true });
      if (n) return n;
    }
    return (a._order - b._order) || a.label.localeCompare(b.label) || a.rel.localeCompare(b.rel);
  });
  for (const it of items) delete it._order;

  const byKind = {};
  for (const it of items) byKind[it.flavor] = (byKind[it.flavor] || 0) + 1;
  const lectureList = [...lectureSet.values()].sort((a, b) => String(a.number).localeCompare(String(b.number), undefined, { numeric: true }) || a.id.localeCompare(b.id));

  return {
    code,
    workspace: repoRoot,
    items,
    counts: { total: items.length, byKind },
    lectures: lectureList,
  };
}
