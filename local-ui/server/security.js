import crypto from 'node:crypto';
import path from 'node:path';

/** Generate a per-launch session token. */
export function generateToken() {
  return crypto.randomBytes(32).toString('hex');
}

/** Constant-time token comparison. Returns false for missing/wrong-length input. */
export function isValidToken(provided, expected) {
  if (!provided || !expected || typeof provided !== 'string') return false;
  const a = Buffer.from(provided);
  const b = Buffer.from(expected);
  if (a.length !== b.length) return false;
  return crypto.timingSafeEqual(a, b);
}

export class HttpError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

/**
 * Resolve `rel` inside `root` and throw if it escapes.
 * Rejects absolute paths outside the root, `..` traversal, and NUL bytes.
 * A leading `/` is treated as repo-relative (still guarded).
 */
export function resolveWithin(root, rel) {
  if (typeof rel !== 'string' || rel.length === 0) {
    throw new HttpError(400, 'path is required');
  }
  if (rel.includes('\0')) throw new HttpError(400, 'invalid path');
  let decoded = rel;
  try { decoded = decodeURIComponent(rel); } catch { /* keep raw */ }
  if (decoded.includes('\0')) throw new HttpError(400, 'invalid path');

  const rootAbs = path.resolve(root);
  if (path.isAbsolute(decoded)) {
    const absResolved = path.resolve(decoded);
    if (absResolved === rootAbs || absResolved.startsWith(rootAbs + path.sep)) return absResolved;
    throw new HttpError(403, 'absolute path outside repository root');
  }
  const resolved = path.resolve(rootAbs, decoded);
  if (resolved !== rootAbs && !resolved.startsWith(rootAbs + path.sep)) {
    throw new HttpError(403, 'path escapes repository root');
  }
  return resolved;
}

/** Repo-relative display path using forward slashes. */
export function relDisplay(root, abs) {
  return path.relative(path.resolve(root), abs).split(path.sep).join('/');
}

export function isLoopbackAddress(addr) {
  return addr === '127.0.0.1' || addr === '::1' || addr === '::ffff:127.0.0.1' || addr === 'localhost';
}
