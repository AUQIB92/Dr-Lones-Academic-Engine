/**
 * Syllabus import: extract text from .md/.txt/.docx/.pdf, parse it into
 * units + topics, and assign lecture weeks (sequential by default, or an
 * AI-designed schedule when the instructor asks for one).
 * Pure parsing/scheduling logic is unit-tested with injected fakes;
 * extraction uses pdf-parse (lib entry — the package index runs debug
 * file reads on import) and mammoth for docx.
 */
import mammoth from 'mammoth';
import pdfParse from 'pdf-parse/lib/pdf-parse.js';

export const SYLLABUS_MAX_BYTES = 25 * 1024 * 1024;
export const SYLLABUS_MAX_CHARS = 200_000;

const EXT_RE = /\.(pdf|md|markdown|txt|docx)$/i;

export function syllabusKind(filename = '', mime = '') {
  const name = String(filename || '').toLowerCase();
  if (EXT_RE.test(name)) return name.split('.').pop().replace('markdown', 'md');
  if (mime.includes('pdf')) return 'pdf';
  if (mime.includes('wordprocessingml') || mime.includes('msword')) return 'docx';
  if (mime.startsWith('text/')) return 'txt';
  return null;
}


/** Generic document text extraction (PDF/DOCX/MD/TXT) — used for CV uploads too. */
export async function extractDocumentText(buffer, filename = '', mime = '') {
  const kind = syllabusKind(filename, mime);
  if (!kind) throw new Error('Unsupported file — upload a .pdf, .md, .txt or .docx file.');
  let text = '';
  if (kind === 'pdf') {
    const parsed = await pdfParse(buffer);
    text = parsed?.text || '';
  } else if (kind === 'docx') {
    const result = await mammoth.extractRawText({ buffer });
    text = result?.value || '';
  } else {
    text = buffer.toString('utf8');
  }
  text = String(text || '').replace(/\r\n?/g, '\n').trim();
  if (text.length < 20) {
    throw new Error(kind === 'pdf'
      ? 'Could not read enough text from this PDF (it may be scanned images). Export it as .md/.docx, or use a text-based PDF.'
      : 'The file looks empty — add its text and try again.');
  }
  return text.slice(0, SYLLABUS_MAX_CHARS);
}

/** Extract plain text from an uploaded syllabus buffer. Throws Error(400-style message). */
export async function extractSyllabusText(buffer, filename = '', mime = '') {
  const kind = syllabusKind(filename, mime);
  if (!kind) throw new Error('Unsupported syllabus file — upload a .pdf, .md, .txt or .docx file.');
  let text = '';
  if (kind === 'pdf') {
    const parsed = await pdfParse(buffer);
    text = parsed?.text || '';
  } else if (kind === 'docx') {
    const result = await mammoth.extractRawText({ buffer });
    text = result?.value || '';
  } else {
    text = buffer.toString('utf8');
  }
  text = String(text || '').replace(/\r\n?/g, '\n').trim();
  if (text.length < 40) {
    throw new Error(kind === 'pdf'
      ? 'Could not read enough text from this PDF (it may be scanned images). Export it as .md/.docx, or use a text-based PDF.'
      : 'The syllabus file looks empty — add its units/topics as text and try again.');
  }
  return text.slice(0, SYLLABUS_MAX_CHARS);
}

const UNIT_RE = /^(?:#{1,4}\s*)?(unit|module|part|chapter|section)\s*[-–—:.#]?\s*(\d+|[ivx]{1,4})?[\].:)\-–—]*\s+(.+)$/i;
const WEEK_HEADING_RE = /^(?:#{1,4}\s*)?week\s*[-–—:.#]?\s*(\d+)[\].:)\-–—]*\s*(.*)$/i;
const BULLET_RE = /^\s*(?:[-*•·]\s+|\d+[.)]\s+|[a-zA-Z][.)]\s+)(.+)$/;
const WEEK_HINT_RE = /week\s*[-–—:.#]?\s*(\d+)/i;

function cleanTopic(s) {
  return String(s || '')
    .replace(/\*\*(.+?)\*\*/g, '$1')
    .replace(/__(.+?)__/g, '$1')
    .replace(/`([^`]+)`/g, '$1')
    .trim()
    .slice(0, 220);
}

function weekHintOf(line) {
  const m = String(line || '').match(WEEK_HINT_RE);
  return m ? Math.max(1, Number(m[1]) || 1) : null;
}

/**
 * Parse syllabus text into { title, units: [{ title, weekHint, topics: [{title, weekHint}] }] }.
 * Deterministic heuristics: Unit/Module headings open a unit; bullet or
 * numbered lines become topics; plain lines under a unit become topics too
 * (too-short lines dropped). Falls back to Week headings, then one unit.
 */
export function parseSyllabus(rawText) {
  const lines = String(rawText || '').split('\n').map((l) => l.replace(/\s+$/, ''));
  let title = '';
  const units = [];
  let current = null;

  const openUnit = (unitTitle, weekHint = null) => {
    current = { title: cleanTopic(unitTitle) || 'Introduction', weekHint, topics: [] };
    units.push(current);
  };
  const addTopic = (topicTitle, weekHint = null) => {
    const t = cleanTopic(topicTitle);
    if (!t || t.length < 3) return;
    if (!current) openUnit('Course Overview');
    if (current.topics.some((x) => x.title.toLowerCase() === t.toLowerCase())) return;
    current.topics.push({ title: t, weekHint });
  };

  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (!line) continue;
    if (!title && (/^#\s+/.test(line) || (line.length >= 8 && line.length <= 90 && !BULLET_RE.test(line) && !UNIT_RE.test(line)))) {
      title = cleanTopic(line.replace(/^#+\s*/, ''));
      continue;
    }
    const unitMatch = line.match(UNIT_RE);
    if (unitMatch) {
      const label = unitMatch[1][0].toUpperCase() + unitMatch[1].slice(1).toLowerCase();
      const num = unitMatch[2] ? ` ${unitMatch[2]}` : '';
      openUnit(`${label}${num}: ${unitMatch[3]}`, weekHintOf(line));
      continue;
    }
    const weekMatch = line.match(WEEK_HEADING_RE);
    if (weekMatch && (weekMatch[2] || !current)) {
      openUnit(weekMatch[2]?.trim() || `Week ${weekMatch[1]}`, Number(weekMatch[1]));
      continue;
    }
    const bullet = line.match(BULLET_RE);
    if (bullet) { addTopic(bullet[1], weekHintOf(line)); continue; }
    if (line.startsWith('#')) { addTopic(line.replace(/^#+\s*/, ''), weekHintOf(line)); continue; }
    if (/^[-=]{3,}$/.test(line)) continue;
    if (current && line.length >= 12) addTopic(line, weekHintOf(line));
  }

  const usable = units.filter((u) => u.topics.length > 0);
  if (usable.length === 0) {
    // Last resort: every substantial line is a topic in one unit.
    const topics = lines.map((l) => cleanTopic(l.replace(/^#+\s*/, '').replace(/^[-*•]\s*/, '')))
      .filter((t) => t.length >= 8 && t.length <= 160)
      .slice(0, 60)
      .map((t) => ({ title: t, weekHint: weekHintOf(t) }));
    return { title: title || '', units: [{ title: 'Course Overview', weekHint: null, topics }] };
  }
  return { title, units: usable };
}

/** Sequential schedule: parsed week hints win, else week = unit index + 1. */
export function sequentialWeeks(units) {
  const out = [];
  units.forEach((unit, ui) => {
    for (const topic of unit.topics) {
      out.push(topic.weekHint || unit.weekHint || ui + 1);
    }
  });
  return out;
}

export function buildSchedulePrompt(units, totalWeeks) {
  const topics = [];
  units.forEach((unit) => { for (const t of unit.topics) topics.push({ unit: unit.title, topic: t.title }); });
  const list = topics.map((t, i) => `${i}. [${t.unit}] ${t.topic}`).join('\n');
  return [
    `Design a week schedule for a course with ${topics.length} lectures to fit in ${totalWeeks} weeks.`,
    'Return ONLY a JSON array, one object per lecture, in order:',
    '[{"topicIndex": 0, "week": 1}, ...]',
    `Every topicIndex from 0 to ${topics.length - 1} must appear exactly once. Weeks must be integers between 1 and ${totalWeeks}. Spread units evenly and keep lectures in order.`,
    '',
    list,
  ].join('\n');
}

/** Parse/validate an AI schedule reply into a per-topic week array, or null. */
export function parseAiSchedule(replyText, topicCount, totalWeeks) {
  const text = String(replyText || '');
  const start = text.indexOf('[');
  const end = text.lastIndexOf(']');
  if (start < 0 || end <= start) return null;
  let arr;
  try { arr = JSON.parse(text.slice(start, end + 1)); } catch { return null; }
  if (!Array.isArray(arr)) return null;
  const weeks = new Array(topicCount).fill(null);
  for (const entry of arr) {
    const idx = Number(entry?.topicIndex ?? entry?.index ?? entry?.lecture);
    const week = Number(entry?.week);
    if (Number.isInteger(idx) && idx >= 0 && idx < topicCount && Number.isFinite(week)) {
      weeks[idx] = Math.min(Math.max(1, Math.round(week)), Math.max(1, totalWeeks));
    }
  }
  if (weeks.some((w) => w == null)) return null;
  return weeks;
}

/**
 * Try the AI schedule via an injected generator fn (prompt → text).
 * Falls back to sequentialWeeks on any failure. Returns {weeks, source, error?}.
 */
/**
 * @param {any[]} units
 * @param {{ useAi?: boolean, totalWeeks?: number, aiGenerate?: ((prompt: string) => Promise<string>) | null }} [opts]
 */
export async function assignSchedule(units, { useAi = false, totalWeeks, aiGenerate = null } = {}) {
  const sequential = sequentialWeeks(units);
  const topicCount = sequential.length;
  const weeksTotal = Math.max(1, Math.trunc(Number(totalWeeks) || 0) || units.length || 1);
  if (!useAi) return { weeks: sequential, source: 'sequential' };
  if (!aiGenerate) return { weeks: sequential, source: 'sequential', error: 'No AI provider connected — connect an API key in AI Connections to use AI scheduling.' };
  try {
    const reply = await aiGenerate(buildSchedulePrompt(units, weeksTotal));
    const weeks = parseAiSchedule(reply, topicCount, weeksTotal);
    if (!weeks) return { weeks: sequential, source: 'sequential', error: 'AI schedule could not be parsed — used the sequential schedule.' };
    return { weeks, source: 'ai' };
  } catch (e) {
    return { weeks: sequential, source: 'sequential', error: String(e?.message || 'AI scheduling failed').slice(0, 200) };
  }
}

/**
 * Repo syllabus scaffold (syllabi/<CODE>.md) in the execution daemon's
 * format: `# Title (CODE)`, one `## Unit` section per unit, and a
 * Week/Lecture table the daemon Roadmap parser turns into schedule rows.
 */
export function buildRepoSyllabusMarkdown({ code, title, level = '', units, weeks }) {
  const headingTitle = String(title || '').trim().endsWith(`(${code})`) ? String(title).trim() : `${title} (${code})`;
  const lines = [
    `# ${headingTitle}`,
    '',
    ...((level ? [`> Level: ${level}`, ''] : [])),
    '> Imported from a syllabus upload in Acadexa Studio. Edit freely — the Studio generator reads this file.',
    '',
  ];
  let ti = 0;
  for (const unit of units) {
    lines.push(`## ${unit.title}`, '', '| Week | Lecture | Status |', '|---|---|---|');
    for (const topic of unit.topics) {
      const week = weeks?.[ti] ?? topic.weekHint ?? unit.weekHint ?? 1;
      lines.push(`| ${week} | ${String(topic.title).replace(/\|/g, '/')} | draft |`);
      ti++;
    }
    lines.push('');
  }
  return lines.join('\n');
}

/** Suggest a course code from a filename/title: CS-style codes kept, else slug. */
export function suggestCourseCode(filename = '', title = '') {
  const fromTitle = String(`${filename} ${title}`).toUpperCase().match(/\b([A-Z]{2,4}\s?-?\s?\d{2,4})\b/);
  if (fromTitle) return fromTitle[1].replace(/\s+/g, '').toUpperCase().slice(0, 12);
  const base = String(filename || title || 'COURSE').replace(/\.[^.]+$/, '');
  const slug = base.toUpperCase().replace(/[^A-Z0-9]+/g, '').slice(0, 10);
  return slug || 'COURSE';
}
