import fs from 'node:fs/promises';
import path from 'node:path';
import { HttpError } from './security.js';

/** Skill name -> studio workflow id (studio workflows wrap the skill prompt). */
const WORKFLOW_FOR_SKILL = {
  'build-week': 'build-week',
  'create-lecture': 'create-lecture',
  'lecture-notes': 'lecture-notes',
  'create-assignment': 'create-assignment',
  'coding-assignment': 'coding-assignment',
  'lab-manual': 'lab-manual',
  'competitive-exam-questions': 'competitive-exam-questions',
  'course-explainer-video': 'explainer-video',
  'render-lecture-video': 'diagram-animation',
  'syllabus': 'syllabus',
  'lecture-schedule': 'lecture-schedule',
  'index-textbook': 'index-textbook',
  'publish-course-hub': 'publish-course-hub',
  'slide-excellence': 'quality-autofix',
};

function parseFrontmatter(md) {
  const m = md.match(/^---\n([\s\S]*?)\n---/);
  const out = {};
  if (!m) return out;
  for (const line of m[1].split('\n')) {
    const kv = line.match(/^([A-Za-z0-9_-]+):\s*(.*)$/);
    if (!kv) continue;
    out[kv[1]] = kv[2].trim().replace(/^"(.*)"$/, '$1');
  }
  return out;
}

/** List repo skills (.claude/skills/<name>/SKILL.md) for the terminal autocomplete. */
export async function listSkills(repoRoot) {
  const dir = path.join(repoRoot, '.claude', 'skills');
  let entries = [];
  try { entries = await fs.readdir(dir, { withFileTypes: true }); } catch { return []; }
  const skills = [];
  for (const e of entries) {
    if (!e.isDirectory()) continue;
    try {
      const md = await fs.readFile(path.join(dir, e.name, 'SKILL.md'), 'utf8');
      const fm = parseFrontmatter(md);
      const desc = (fm.description || '').split(/(?<=\.)\s/)[0] || '';
      skills.push({
        name: fm.name || e.name,
        description: desc.length > 180 ? `${desc.slice(0, 177)}…` : desc,
        argumentHint: fm['argument-hint'] || '',
        workflow: WORKFLOW_FOR_SKILL[fm.name || e.name] || 'skill-command',
      });
    } catch { /* ignore malformed skill folders */ }
  }
  return skills.sort((a, b) => a.name.localeCompare(b.name));
}

function parseCommandLine(line) {
  const raw = String(line || '').trim().replace(/^\$\s*/, '');
  const m = raw.match(/^\/?([a-zA-Z0-9][a-zA-Z0-9_-]*)\s*(.*)$/);
  if (!m) throw new HttpError(400, 'Enter a skill command, e.g. /build-week COURSE101/03');
  return { skill: m[1], args: m[2].trim(), line: `/${m[1]}${m[2].trim() ? ` ${m[2].trim()}` : ''}` };
}

function parseFlags(args) {
  const flags = {};
  const rest = [];
  const tokens = args.match(/(?:[^\s"]+|"[^"]*")+/g) || [];
  for (let i = 0; i < tokens.length; i++) {
    const t = tokens[i];
    if (t.startsWith('--')) {
      const key = t.slice(2);
      const next = tokens[i + 1];
      if (next && !next.startsWith('--')) { flags[key] = next.replace(/^"|"$/g, ''); i++; }
      else flags[key] = 'true';
    } else rest.push(t);
  }
  return { flags, rest };
}

/**
 * Resolve a terminal-style skill command into a job spec.
 * Returns { workflow, courseCode, lecture, topic, options }.
 */
export async function resolveCommand(repoRoot, command, fallbackCourseCode = '') {
  const { skill, args, line } = parseCommandLine(command);
  const { flags, rest } = parseFlags(args);

  const first = rest[0] || '';
  let courseCode = fallbackCourseCode || '';
  let target = '';
  const codeMatch = first.match(/^([A-Za-z0-9]{2,12})\/(.+)$/);
  if (codeMatch) { courseCode = codeMatch[1].toUpperCase(); target = codeMatch[2]; }
  else if (first && /^[A-Za-z0-9]{2,12}$/.test(first) && /^[A-Za-z]+[0-9]+$/.test(first)) { courseCode = first.toUpperCase(); }

  const skillFile = path.join(repoRoot, '.claude', 'skills', skill, 'SKILL.md');
  const workflow = WORKFLOW_FOR_SKILL[skill];
  const hasSkillFile = await fs.access(skillFile).then(() => true).catch(() => false);
  if (!workflow && !hasSkillFile) {
    throw new HttpError(400, `Unknown skill "/${skill}". Type / to pick from the available skills.`);
  }
  // Teaching workflows operate on a course tree and require a course code.
  // Any other repo skill (the Research view: lit-review, review-paper,
  // grant-proposal, …) may run course-less in the general workspace.
  if (!courseCode && workflow) {
    throw new HttpError(400, 'Course code is required for teaching workflows — select a course or pass it like COURSE101/03.');
  }

  switch (workflow) {
    case 'build-week':
    case 'create-lecture':
    case 'lecture-notes':
    case 'create-assignment':
    case 'coding-assignment':
    case 'lab-manual':
    case 'competitive-exam-questions':
    case 'quality-autofix':
      return { workflow, courseCode, lecture: target || undefined, topic: undefined, options: {} };
    case 'explainer-video':
      return {
        workflow, courseCode, lecture: target || undefined, topic: undefined,
        options: { videoTrack: flags.track || 'Hybrid', duration: flags.duration || '60-90s micro-explainer' },
      };
    case 'syllabus':
      return {
        workflow, courseCode, options: {
          weeks: flags.weeks || '', textbook: flags.textbook || '', examAlignment: flags.alignment || flags.align || 'Institution syllabus',
        },
      };
    case 'lecture-schedule':
      return {
        workflow, courseCode,
        options: {
          allocation: flags.allocation || '[]', perWeek: flags['per-week'] || '3', weeks: flags.weeks || '',
          textbook: flags.textbook || '', examAlignment: flags.alignment || 'Institution syllabus',
        },
      };
    case 'index-textbook': {
      const book = target || first || flags.book || '';
      if (!book) throw new HttpError(400, 'Usage: /index-textbook COURSE101/<BookName>');
      return { workflow, courseCode, options: { book } };
    }
    case 'publish-course-hub':
      return { workflow, courseCode, options: {} };
    default:
      // Any other repo skill (qa-notes, compile-latex, deploy, grade, …) runs as typed.
      return {
        workflow: 'skill-command', courseCode, lecture: target || undefined, topic: undefined,
        options: { command: line, skill },
      };
  }
}
