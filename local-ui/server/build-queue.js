import fs from 'node:fs/promises';
import path from 'node:path';
import { assertCourseCode } from './courses.js';
import { HttpError, resolveWithin } from './security.js';

/**
 * Persisted build-queue state (.studio/build-queue-<CODE>.json): which
 * lectures a multi-lecture build was working through and which finished.
 * The queue NEVER auto-resumes on daemon start (no surprise AI spend) —
 * PublishStep offers an explicit Resume/Discard when it finds an
 * incomplete queue. Writes are atomic (tmp + rename), best-effort shaped
 * like the usage ledger's persistence.
 */

function queuePath(repoRoot, code) {
  return resolveWithin(repoRoot, path.join('.studio', `build-queue-${code}.json`));
}

function sanitize(data, code) {
  if (!data || typeof data !== 'object') return null;
  const lectures = Array.isArray(data.lectures) ? data.lectures.filter((x) => typeof x === 'string').slice(0, 200) : [];
  const completed = Array.isArray(data.completed) ? data.completed.filter((x) => typeof x === 'string') : [];
  if (!lectures.length) return null;
  return {
    code,
    lectures,
    completed: completed.filter((id) => lectures.includes(id)),
    current: typeof data.current === 'string' ? data.current : null,
    startedAt: typeof data.startedAt === 'string' ? data.startedAt : null,
    updatedAt: typeof data.updatedAt === 'string' ? data.updatedAt : null,
  };
}

export async function readBuildQueue(repoRoot, codeRaw) {
  const code = assertCourseCode(codeRaw);
  try {
    const raw = await fs.readFile(queuePath(repoRoot, code), 'utf8');
    return sanitize(JSON.parse(raw), code);
  } catch {
    return null;
  }
}

export async function writeBuildQueue(repoRoot, codeRaw, { lectures, completed = [], current = null } = {}) {
  const code = assertCourseCode(codeRaw);
  if (!Array.isArray(lectures) || !lectures.length || lectures.some((x) => typeof x !== 'string')) {
    throw new HttpError(400, 'Build queue needs a non-empty lectures array of lecture ids.');
  }
  const existing = await readBuildQueue(repoRoot, code).catch(() => null);
  const data = sanitize({
    lectures: lectures.slice(0, 200),
    completed,
    current,
    startedAt: existing?.startedAt || new Date().toISOString(),
    updatedAt: new Date().toISOString(),
  }, code);
  const file = queuePath(repoRoot, code);
  await fs.mkdir(path.dirname(file), { recursive: true });
  const tmp = `${file}.tmp`;
  await fs.writeFile(tmp, JSON.stringify(data, null, 2), 'utf8');
  await fs.rename(tmp, file);
  return data;
}

export async function clearBuildQueue(repoRoot, codeRaw) {
  const code = assertCourseCode(codeRaw);
  await fs.rm(queuePath(repoRoot, code), { force: true });
  return { ok: true, code };
}
