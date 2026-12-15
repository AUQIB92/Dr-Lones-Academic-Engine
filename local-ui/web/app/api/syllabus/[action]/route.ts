import fs from 'node:fs';
import path from 'node:path';
// NOTE: static paths under /api/syllabus/* take precedence over /api/[...path] (daemon proxy).
import {
  extractSyllabusText, parseSyllabus, sequentialWeeks, suggestCourseCode,
  buildRepoSyllabusMarkdown, SYLLABUS_MAX_BYTES,
} from '@/lib/server/syllabus.mjs';
import { localCourseQuotaIssue } from '@/lib/server/local-license.mjs';

/**
 * Local syllabus intake used by the Studio's Step 1 (no SaaS quota involved):
 *   POST /api/syllabus/preview  { filename, mime, dataBase64 } | { text }
 *        -> { title, suggestedCode, unitsCount, lecturesCount, units }
 *   POST /api/syllabus/import   { ...same, code, title, level }
 *        -> writes syllabi/<CODE>.md in the local workspace, returns { code, title, path, ... }
 * Static '/api/syllabus/...' wins over the catch-all '/api/[...path]' daemon proxy.
 */
export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

const COURSE_CODE_RE = /^[A-Za-z0-9][A-Za-z0-9_-]{1,11}$/;

function repoRoot(): string | null {
  const candidates = [process.env.REPO_ROOT, path.resolve(process.cwd(), '..', '..')].filter(Boolean) as string[];
  return candidates.find((c) => fs.existsSync(path.join(c, 'syllabi'))) || candidates[0] || null;
}

function bad(message: string, status = 400) {
  return Response.json({ error: message }, { status });
}

export async function POST(req: Request, ctx: { params: Promise<{ action: string }> }) {
  const { action } = await ctx.params;
  if (action !== 'preview' && action !== 'import') return bad('unknown syllabus action', 404);

  let body: any;
  try { body = await req.json(); } catch { return bad('invalid JSON body'); }
  const { filename = 'syllabus.md', mime = '', dataBase64, text: pastedText, code, title, level = 'Undergraduate', mode = '' } = body || {};

  let text = typeof pastedText === 'string' && pastedText.trim() ? pastedText : '';
  if (!text) {
    if (!dataBase64) return bad('filename and dataBase64 are required (or paste syllabus text)');
    const buffer = Buffer.from(String(dataBase64), 'base64');
    if (buffer.length > SYLLABUS_MAX_BYTES) return bad('Syllabus file exceeds the 25 MB limit', 413);
    try { text = await extractSyllabusText(buffer, String(filename), String(mime)); }
    catch (e: any) { return bad(e?.message || 'Could not read this syllabus file'); }
  }

  const parsed: any = parseSyllabus(text);
  const lectureCount = parsed.units.reduce((n: number, u: any) => n + u.topics.length, 0);
  if (!lectureCount) return bad('No units/topics found in this syllabus — add Unit headings with bullet topics, then upload again.');

  const unitsOut = parsed.units.map((u: any) => ({ title: u.title, weekHint: u.weekHint, topics: u.topics.map((t: any) => t.title) }));
  const suggestedCode = suggestCourseCode(String(filename), parsed.title);

  if (action === 'preview') {
    return Response.json({
      title: parsed.title, suggestedCode,
      unitsCount: parsed.units.length, lecturesCount: lectureCount, units: unitsOut,
    });
  }

  // import: write syllabi/<CODE>.md in the local workspace (creating or replacing)
  const courseCode = String(code || suggestedCode || 'COURSE').toUpperCase().trim();
  if (!COURSE_CODE_RE.test(courseCode)) return bad(`Invalid course code "${courseCode}". Use 2-12 letters/digits (e.g. CS403).`);
  const courseTitle = String(title || parsed.title || String(filename).replace(/\.[^.]+$/, '') || courseCode).trim().slice(0, 160);
  const root = repoRoot();
  if (!root) return bad('Could not locate the local workspace (syllabi/ folder).');
  const dir = path.join(root, 'syllabi');
  fs.mkdirSync(dir, { recursive: true });
  const rel = `syllabi/${courseCode}.md`;
  const target = path.join(root, rel);
  const existed = fs.existsSync(target);
  // Hardened free plan: one active course per local workspace.
  if (!existed) {
    const quotaIssue = localCourseQuotaIssue(root, courseCode);
    if (quotaIssue) return bad(quotaIssue, 403);
  }
  // "New course" must never reuse/replace an existing course's folder or pipeline.
  if (String(mode) === 'new') {
    const occupiedDirs = ['Courses', 'Slides', 'Notes', 'Assignments', 'Labs', 'CompetitiveExam', 'Videos', 'InstructorHandouts', 'master_supporting_docs'];
    const occupied = existed
      || fs.existsSync(path.join(root, 'syllabi', `${courseCode}-lecture-schedule.md`))
      || occupiedDirs.some((d) => fs.existsSync(path.join(root, d, courseCode)));
    if (occupied) return bad(`Course code ${courseCode} already exists in this workspace — choose a new code so the new course gets its own fresh folder and pipeline.`, 409);
  }
  const md = buildRepoSyllabusMarkdown({ code: courseCode, title: courseTitle, level: String(level), units: parsed.units, weeks: sequentialWeeks(parsed.units) });
  fs.writeFileSync(target, md, 'utf8');
  return Response.json({
    code: courseCode, title: courseTitle, path: rel, existed,
    unitsCount: parsed.units.length, lecturesCount: lectureCount,
  }, { status: 201 });
}
