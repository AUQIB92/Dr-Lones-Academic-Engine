import fs from 'node:fs/promises';
import path from 'node:path';
import { assertCourseCode, lectureArtifacts } from './courses.js';

/** Strip a trailing `# comment` that is outside quotes. */
function stripComment(line) {
  let inSingle = false; let inDouble = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (ch === "'" && !inDouble) inSingle = !inSingle;
    else if (ch === '"' && !inSingle) inDouble = !inDouble;
    else if (ch === '#' && !inSingle && !inDouble && (i === 0 || /\s/.test(line[i - 1]))) return line.slice(0, i);
  }
  return line;
}

function unquote(v) {
  const s = String(v ?? '').trim();
  if (!s) return '';
  if ((s.startsWith('"') && s.endsWith('"')) || (s.startsWith("'") && s.endsWith("'"))) {
    return s.slice(1, -1).replace(/\\"/g, '"').replace(/\\\\/g, '\\');
  }
  return s;
}

function parseStageMap(s) {
  const body = s.trim().replace(/^\{/, '').replace(/\}$/, '');
  const out = { status: 'absent', score: null, note: '' };
  const statusM = body.match(/status\s*:\s*([a-zA-Z_-]+)/);
  if (statusM) out.status = statusM[1].toLowerCase();
  const scoreM = body.match(/score\s*:\s*([0-9]+(?:\.[0-9]+)?|null)/i);
  if (scoreM && scoreM[1].toLowerCase() !== 'null') out.score = Number(scoreM[1]);
  const noteM = body.match(/note\s*:\s*(?:"((?:[^"\\]|\\.)*)")?/);
  if (noteM && noteM[1] !== undefined) out.note = noteM[1].replace(/\\"/g, '"').replace(/\\\\/g, '\\');
  return out;
}

/**
 * Lightweight tolerant parser for syllabi/<CODE>.progress.yaml.
 * Handles the registry shape written by /build-week:
 *   course, lab_mode, weeks: { "01": { deck, stages: { slides: { status, score, note } } } }
 */
export function parseProgressYaml(text) {
  const result = { course: '', labMode: '', weeks: [] };
  let inWeeks = false;
  let week = null;
  let currentStage = null;

  for (const rawLine of String(text || '').split(/\r?\n/)) {
    const line = stripComment(rawLine).replace(/\s+$/, '');
    if (!line.trim()) continue;
    const indent = line.match(/^\s*/)[0].length;
    const trimmed = line.trim();

    if (indent === 0) {
      currentStage = null;
      const m = trimmed.match(/^([A-Za-z_][\w-]*)\s*:\s*(.*)$/);
      if (!m) continue;
      const key = m[1];
      const val = m[2].trim();
      if (key === 'weeks') { inWeeks = true; continue; }
      inWeeks = false;
      if (key === 'course') result.course = unquote(val);
      else if (key === 'lab_mode') result.labMode = unquote(val);
      continue;
    }

    if (!inWeeks) continue;

    // Week header: "01":  (indent 2, optionally followed by inline content)
    if (indent <= 2) {
      const m = trimmed.match(/^"?([A-Za-z0-9_-]+)"?\s*:\s*(.*)$/);
      if (!m) continue;
      week = { week: m[1], deck: '', stages: {} };
      result.weeks.push(week);
      currentStage = null;
      continue;
    }
    if (!week) continue;

    if (indent <= 4) {
      const m = trimmed.match(/^([A-Za-z_][\w-]*)\s*:\s*(.*)$/);
      if (!m) continue;
      if (m[1] === 'deck') { week.deck = unquote(m[2]); currentStage = null; continue; }
      if (m[1] === 'stages') { currentStage = null; continue; }
      // Unknown extra key at week level — ignore but clear inline stage state.
      currentStage = null;
      continue;
    }

    // Stage entry (indent >= 6)
    if (indent <= 6) {
      const m = trimmed.match(/^([A-Za-z_][\w-]*)\s*:\s*(\{.*)?$/);
      if (!m) continue;
      const name = m[1];
      const rest = (m[2] || '').trim();
      if (rest.startsWith('{')) {
        week.stages[name] = parseStageMap(rest);
        currentStage = null;
      } else {
        week.stages[name] = { status: 'absent', score: null, note: '' };
        currentStage = name;
      }
      continue;
    }

    // Nested stage properties (multi-line stage object)
    if (currentStage) {
      const m = trimmed.match(/^([A-Za-z_][\w-]*)\s*:\s*(.*)$/);
      if (!m) continue;
      const key = m[1];
      const val = m[2].trim();
      if (key === 'status') week.stages[currentStage].status = unquote(val).toLowerCase();
      else if (key === 'score' && val !== 'null') week.stages[currentStage].score = Number(unquote(val)) || null;
      else if (key === 'note') week.stages[currentStage].note = unquote(val);
    }
  }

  result.weeks.sort((a, b) => a.week.localeCompare(b.week, undefined, { numeric: true }));
  return result;
}

/**
 * Progress board data: the registry when present, otherwise derived from
 * on-disk lecture artefacts so a brand-new course still shows a pipeline.
 */
export async function getCourseProgress(repoRoot, codeRaw) {
  const code = assertCourseCode(codeRaw);
  const rel = `syllabi/${code}.progress.yaml`;
  const abs = path.join(repoRoot, rel);
  try {
    const md = await fs.readFile(abs, 'utf8');
    const parsed = parseProgressYaml(md);
    return { exists: true, source: 'registry', path: rel, course: parsed.course || code, labMode: parsed.labMode || '', weeks: parsed.weeks };
  } catch { /* fall back to disk-derived view */ }

  const { lectures } = await lectureArtifacts(repoRoot, code);
  const weeks = lectures.map((l) => ({
    week: l.number,
    deck: l.id,
    stages: {
      slides: { status: l.badges.slides ? 'present' : 'absent', score: null, note: '' },
      notes: { status: l.badges.notes ? 'present' : 'absent', score: null, note: '' },
      assignment: { status: l.badges.assignment ? 'present' : 'absent', score: null, note: '' },
      lab: { status: l.badges.lab ? 'present' : 'absent', score: null, note: '' },
      gate: { status: l.badges.examPractice ? 'present' : 'absent', score: null, note: '' },
      hub: { status: 'absent', score: null, note: '' },
    },
  }));
  return { exists: false, source: 'disk', path: rel, course: code, labMode: '', weeks };
}
