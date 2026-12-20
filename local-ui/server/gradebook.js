import fs from 'node:fs/promises';
import path from 'node:path';
import { assertCourseCode } from './courses.js';
import { resolveWithin } from './security.js';

/**
 * Gradebook insights from APPROVED score ledgers only
 * (Assignments/<CODE>/*-scores-approved.yaml, per .claude/rules/
 * grading-protocol.md). Draft reports are never read — a draft that was
 * never approved must never contribute to any number shown here. This
 * module is strictly READ-ONLY: it parses the documented ledger schema
 * (student_id, per_question marks, total, total_possible), computes
 * class/question statistics, and can render a per-student CSV. Student
 * identifiers stay on the instructor's machine (same PII posture as the
 * ledgers themselves); nothing here publishes or writes.
 *
 * The YAML reader is a small tolerant subset parser for this one schema
 * (flow-style `{ "Q1": 5 }` and block-style per_question maps), not a
 * general YAML parser — ledgers are machine-written by /grade --approve.
 */

function num(v) {
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
}

function parseFlowMap(s) {
  const out = {};
  const inner = s.trim().replace(/^\{/, '').replace(/\}$/, '');
  if (!inner.trim()) return out;
  for (const pair of inner.split(',')) {
    const m = pair.match(/^\s*(?:"([^"]+)"|'([^']+)'|([^:]+?))\s*:\s*(-?[\d.]+)\s*$/);
    if (!m) continue;
    const key = (m[1] || m[2] || m[3]).trim();
    const val = num(m[4]);
    if (key && val !== null) out[key] = val;
  }
  return out;
}

export function parseLedger(text) {
  const scores = [];
  let current = null;
  let inPerQuestionBlock = false;
  let pqIndent = 0;
  const push = () => {
    if (current && current.student_id) scores.push(current);
    current = null;
    inPerQuestionBlock = false;
  };
  for (const rawLine of String(text).split(/\r?\n/)) {
    const line = rawLine.replace(/\\t/g, '  ');
    const itemStart = line.match(/^\s*-\s*student_id\s*:\s*(.+)$/);
    if (itemStart) {
      push();
      current = { student_id: itemStart[1].trim().replace(/^["']|["']$/g, ''), per_question: {}, total: null, total_possible: null };
      continue;
    }
    if (!current) continue;
    const pqFlow = line.match(/^\s*per_question\s*:\s*(\{.*\})\s*$/);
    if (pqFlow) {
      Object.assign(current.per_question, parseFlowMap(pqFlow[1]));
      inPerQuestionBlock = false;
      continue;
    }
    if (/^\s*per_question\s*:\s*$/.test(line)) {
      inPerQuestionBlock = true;
      pqIndent = line.match(/^\s*/)[0].length;
      continue;
    }
    if (inPerQuestionBlock) {
      const indent = line.match(/^\s*/)[0].length;
      // Block entries are indented deeper than `per_question:`; a key at the
      // same level (total/total_possible) ends the block and falls through.
      if (indent > pqIndent) {
        const kv = line.match(/^\s+(?:"([^"]+)"|'([^']+)'|([^:\s][^:]*?))\s*:\s*(-?[\d.]+)\s*$/);
        if (kv) {
          const key = (kv[1] || kv[2] || kv[3]).trim();
          const val = num(kv[4]);
          if (key && val !== null) current.per_question[key] = val;
          continue;
        }
      }
      inPerQuestionBlock = false;
    }
    const tot = line.match(/^\s*total\s*:\s*(-?[\d.]+)\s*$/);
    if (tot) { current.total = num(tot[1]); continue; }
    const totp = line.match(/^\s*total_possible\s*:\s*(-?[\d.]+)\s*$/);
    if (totp) { current.total_possible = num(totp[1]); continue; }
  }
  push();
  return scores;
}

function stats(values) {
  const vals = values.filter((v) => v !== null && Number.isFinite(v)).sort((a, b) => a - b);
  if (!vals.length) return { n: 0, mean: null, median: null, min: null, max: null };
  const mean = vals.reduce((a, b) => a + b, 0) / vals.length;
  const mid = Math.floor(vals.length / 2);
  const median = vals.length % 2 ? vals[mid] : (vals[mid - 1] + vals[mid]) / 2;
  return { n: vals.length, mean: Math.round(mean * 100) / 100, median, min: vals[0], max: vals[vals.length - 1] };
}

export async function collectGradebook(repoRoot, codeRaw) {
  const code = assertCourseCode(codeRaw);
  const dir = resolveWithin(repoRoot, path.join('Assignments', code));
  let files = [];
  try {
    files = (await fs.readdir(dir)).filter((f) => /-scores-approved\.yaml$/i.test(f)).sort();
  } catch {
    return { code, assignments: [], students: [], questions: [] };
  }
  const assignments = [];
  const studentMap = new Map();
  const questionMap = new Map();
  for (const file of files) {
    const text = await fs.readFile(path.join(dir, file), 'utf8').catch(() => '');
    const scores = parseLedger(text);
    if (!scores.length) continue;
    const lecture = file.replace(/-scores-approved\.yaml$/i, '');
    const percents = scores.map((s) => (s.total !== null && s.total_possible ? Math.round((s.total / s.total_possible) * 1000) / 10 : null));
    assignments.push({
      lecture,
      file: `Assignments/${code}/${file}`,
      students: scores.length,
      classPercent: stats(percents),
    });
    for (const s of scores) {
      const percent = s.total !== null && s.total_possible ? Math.round((s.total / s.total_possible) * 1000) / 10 : null;
      if (!studentMap.has(s.student_id)) studentMap.set(s.student_id, { student_id: s.student_id, rows: [] });
      studentMap.get(s.student_id).rows.push({
        assignment: lecture,
        total: s.total,
        total_possible: s.total_possible,
        percent,
        per_question: s.per_question,
      });
      for (const [q, v] of Object.entries(s.per_question)) {
        if (!questionMap.has(q)) questionMap.set(q, []);
        questionMap.get(q).push(v);
      }
    }
  }
  return {
    code,
    assignments,
    students: [...studentMap.values()].sort((a, b) => a.student_id.localeCompare(b.student_id)),
    questions: [...questionMap.entries()].map(([question, vals]) => ({ question, ...stats(vals) })).sort((a, b) => a.question.localeCompare(b.question)),
  };
}

function csvCell(v) {
  const s = v === null || v === undefined ? '' : String(v);
  return /[",\n]/.test(s) ? `"${s.replaceAll('"', '""')}"` : s;
}

/** Minimal CSV reader (quoted fields, CRLF) for marks imports. */
export function parseCsv(text) {
  const rows = [];
  let row = [];
  let field = '';
  let inQuotes = false;
  const s = String(text);
  for (let i = 0; i < s.length; i++) {
    const c = s[i];
    if (inQuotes) {
      if (c === '"') {
        if (s[i + 1] === '"') { field += '"'; i++; }
        else inQuotes = false;
      } else field += c;
    } else if (c === '"') inQuotes = true;
    else if (c === ',') { row.push(field); field = ''; }
    else if (c === '\n') { row.push(field); field = ''; rows.push(row); row = []; }
    else if (c !== '\r') field += c;
  }
  if (inQuotes) throw new Error('Malformed CSV: unterminated quoted field.');
  if (field.length || row.length) { row.push(field); rows.push(row); }
  return rows.filter((r) => r.some((c) => String(c).trim() !== ''));
}

const q = (v) => JSON.stringify(String(v));

/**
 * Write an instructor-confirmed marks CSV into the approved ledger.
 * This is the UI counterpart of `/grade --approve`: an explicit human
 * action (the caller confirms in the UI) copying already-held scores
 * into Assignments/<CODE>/<lecture>-scores-approved.yaml. It never
 * derives scores itself. Refuses to overwrite an existing ledger unless
 * overwrite is explicitly set (the UI re-confirms).
 */
export async function importApprovedLedger(repoRoot, codeRaw, { lecture, csv, approvedBy = '', overwrite = false } = {}) {
  const code = assertCourseCode(codeRaw);
  const lec = String(lecture || '').trim();
  if (!/^[A-Za-z0-9][A-Za-z0-9_-]*$/.test(lec)) {
    throw Object.assign(new Error('Lecture id is required (letters/digits/-/_ , e.g. 01-intro).'), { status: 400 });
  }
  let rows;
  try {
    rows = parseCsv(csv || '');
  } catch (e) {
    throw Object.assign(new Error(e.message), { status: 400 });
  }
  if (rows.length < 2) throw Object.assign(new Error('CSV needs a header row plus at least one student row.'), { status: 400 });
  const header = rows[0].map((h) => String(h).trim());
  const idx = (name) => header.findIndex((h) => h.toLowerCase() === name);
  const iId = idx('student_id');
  const iTot = idx('total');
  const iTotP = idx('total_possible');
  if (iId === -1 || iTot === -1 || iTotP === -1) {
    throw Object.assign(new Error('CSV header must include student_id, total, total_possible plus one column per question.'), { status: 400 });
  }
  const qCols = header.map((h, i) => ({ h, i })).filter(({ i }) => ![iId, iTot, iTotP].includes(i));
  if (!qCols.length) throw Object.assign(new Error('CSV needs at least one question column besides student_id/total/total_possible.'), { status: 400 });

  const scores = [];
  for (const r of rows.slice(1)) {
    const sid = String(r[iId] || '').trim();
    if (!sid) continue;
    const total = num(r[iTot]);
    const totalPossible = num(r[iTotP]);
    if (total === null || totalPossible === null) {
      throw Object.assign(new Error(`Non-numeric total/total_possible for student ${sid}.`), { status: 400 });
    }
    const perQuestion = {};
    for (const { h, i } of qCols) {
      const v = num(r[i]);
      if (v !== null) perQuestion[h] = v;
    }
    scores.push({ student_id: sid, per_question: perQuestion, total, total_possible: totalPossible });
  }
  if (!scores.length) throw Object.assign(new Error('No student rows with a student_id were found.'), { status: 400 });

  const rel = path.join('Assignments', code, `${lec}-scores-approved.yaml`);
  const dest = resolveWithin(repoRoot, rel);
  const exists = await fs.stat(dest).then(() => true).catch(() => false);
  if (exists && !overwrite) {
    throw Object.assign(new Error(`Approved ledger already exists for ${code}/${lec} — import again with overwrite to replace it.`), { status: 409 });
  }
  const yaml = [
    `assignment: ${q(`${code}/${lec}`)}`,
    `approved_date: ${q(new Date().toISOString().slice(0, 10))}`,
    `approved_by: ${q(approvedBy || 'instructor (AcadEng import)')}`,
    'scores:',
    ...scores.map((s) => [
      `  - student_id: ${q(s.student_id)}`,
      `    per_question: { ${Object.entries(s.per_question).map(([k, v]) => `${q(k)}: ${v}`).join(', ')} }`,
      `    total: ${s.total}`,
      `    total_possible: ${s.total_possible}`,
    ].join('\n')),
    '',
  ].join('\n');
  await fs.mkdir(path.dirname(dest), { recursive: true });
  await fs.writeFile(dest, yaml, 'utf8');
  return { code, lecture: lec, file: `Assignments/${code}/${lec}-scores-approved.yaml`, students: scores.length, questions: qCols.map((c) => c.h), overwritten: exists };
}

export function gradebookCsv(book) {
  const questions = book.questions.map((q) => q.question);
  const header = ['student_id', 'assignment', 'total', 'total_possible', 'percent', ...questions];
  const lines = [header.join(',')];
  for (const st of book.students) {
    for (const row of st.rows) {
      lines.push([
        st.student_id,
        row.assignment,
        row.total,
        row.total_possible,
        row.percent,
        ...questions.map((q) => (q in row.per_question ? row.per_question[q] : '')),
      ].map(csvCell).join(','));
    }
  }
  return `${lines.join('\n')}\n`;
}
