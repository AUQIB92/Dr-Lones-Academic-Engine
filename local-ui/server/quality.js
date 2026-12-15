import { execFile } from 'node:child_process';
import fs from 'node:fs/promises';
import path from 'node:path';
import { resolveWithin, HttpError } from './security.js';
import { findPython } from './runners/base.js';

export const QUALITY_GATE = 80;

const GATE_LINE = /gate|threshold|minimum|cutoff|nothing ships|below\s*80|≥\s*80/i;

/** Extract a /100 quality score from report text, or null.
 *  Prefers explicit "overall/quality/score: N(/100)" lines; definitional
 *  gate lines ("nothing ships below 80/100") are ignored so incidental
 *  mentions don't fabricate a score. */
export function extractScore(text) {
  if (!text) return null;
  const inRange = (n) => n >= 0 && n <= 100;
  const lines = String(text).split('\n');
  const strictRes = [
    /(?:overall\s+(?:quality\s+)?score|quality\s+score|final\s+score|composite(?:\s+score)?|weighted\s+score)\s*[:=\-]?\s*(\d{1,3})(?:\s*\/\s*100)?\b/i,
    /\bscore\s*[:=\-]\s*(\d{1,3})(?:\s*\/\s*100)?\b/i,
    /\b(?:overall|quality)\b[\s*:=\-]{0,6}(\d{1,3})\s*\/\s*100\b/i,
  ];
  for (const line of lines) {
    if (GATE_LINE.test(line) && !/overall/i.test(line)) continue;
    for (const re of strictRes) {
      const m = line.match(re);
      if (m) { const n = Number.parseInt(m[1], 10); if (inRange(n)) return n; }
    }
  }
  for (const line of lines) {
    if (GATE_LINE.test(line)) continue;
    const m = line.match(/(\d{1,3})\s*\/\s*100\b/);
    if (m) { const n = Number.parseInt(m[1], 10); if (inRange(n)) return n; }
  }
  return null;
}

export function dimensionFor(name, text = '') {
  const byFile = (s) => {
    if (/proofread|grammar|typo/.test(s)) return 'Proofreading';
    if (/pedagog/.test(s)) return 'Pedagogy';
    if (/visual|layout|tikz|overflow/.test(s)) return 'LaTeX Layout';
    if (/substance|domain|accuracy|correctness/.test(s)) return 'Domain Accuracy';
    if (/qa_|critic|final/.test(s)) return 'Overall QA';
    return null;
  };
  return byFile(name.toLowerCase())
    || byFile(String(text).split('\n').slice(0, 12).join('\n').toLowerCase())
    || 'Overall';
}

/**
 * Scan quality_reports/ for reports belonging to a course (and optionally one lecture).
 * A report belongs if its filename/content mentions the course code or a lecture stem.
 */
export async function scanQuality(repoRoot, courseCode, lectureSlug = null) {
  const dir = path.join(repoRoot, 'quality_reports');
  let files = [];
  try { files = await fs.readdir(dir); } catch { files = []; }

  const reports = [];
  for (const file of files.filter((f) => f.endsWith('.md')).sort()) {
    let text = '';
    try { text = await fs.readFile(path.join(dir, file), 'utf8'); } catch { continue; }
    const head = text.split('\n').slice(0, 10).join('\n');
    const mentionsCourse = file.includes(courseCode) || head.includes(courseCode);
    const mentionsLecture = lectureSlug ? (file.toLowerCase().includes(String(lectureSlug).toLowerCase()) || text.slice(0, 3000).toLowerCase().includes(String(lectureSlug).toLowerCase())) : true;
    if (!mentionsCourse || !mentionsLecture) continue;
    const score = extractScore(text);
    let mtime = null;
    try { mtime = (await fs.stat(path.join(dir, file))).mtime.toISOString(); } catch { /* ignore */ }
    reports.push({ file, path: `quality_reports/${file}`, score, dimension: dimensionFor(file, text), pass: score === null ? null : score >= QUALITY_GATE, mtime });
  }

  const scored = reports.filter((r) => r.score !== null);
  const overall = scored.length ? Math.round(scored.reduce((a, r) => a + r.score, 0) / scored.length) : null;

  const dimensions = {};
  for (const r of scored) {
    if (!dimensions[r.dimension] || r.score < dimensions[r.dimension].score) {
      dimensions[r.dimension] = { score: r.score, file: r.file, pass: r.score >= QUALITY_GATE };
    }
  }
  const belowGate = scored.filter((r) => r.score < QUALITY_GATE);

  return {
    courseCode, lecture: lectureSlug, overall,
    pass: overall === null ? null : overall >= QUALITY_GATE,
    gate: QUALITY_GATE, dimensions, belowGate,
    reports,
  };
}

/** Run scripts/quality_score.py --summary on one repo file (guarded, timed out). */
export function runQualityScore(repoRoot, relPath) {
  const abs = resolveWithin(repoRoot, relPath);
  if (!/\.(tex|qmd|md)$/i.test(abs)) throw new HttpError(400, 'quality scoring supports .tex, .qmd and .md files');
  const script = path.join(repoRoot, 'scripts', 'quality_score.py');
  // Windows Python is python.exe/py.exe, not python3 — resolve per platform.
  const py = findPython();
  if (!py) return Promise.reject(new HttpError(503, 'python3 not found — see Doctor remediation'));
  return new Promise((resolve, reject) => {
    execFile(py.file, [...py.args, script, abs, '--summary'], { cwd: repoRoot, timeout: 120000, maxBuffer: 4 * 1024 * 1024, windowsHide: true },
      (err, stdout, stderr) => {
        const output = `${stdout || ''}\n${stderr || ''}`;
        if (err && err.code === 'ENOENT') return reject(new HttpError(503, 'python3 not found — see Doctor remediation'));
        const score = extractScore(output);
        resolve({ path: relPath, score, pass: score === null ? null : score >= QUALITY_GATE, output: output.trim().slice(-6000), exitCode: err ? (err.code ?? 1) : 0 });
      });
  });
}
