import fs from 'node:fs';
import path from 'node:path';
import { cookies } from 'next/headers';
import { signToken, verifyToken } from './auth-core.mjs';

export const SESSION_COOKIE = 'as_session';
export const WORKSPACE_COOKIE = 'as_workspace';

/**
 * Local-first secret: AUTH_SECRET env when provided, otherwise a generated
 * secret persisted under .data/ (mode 0600) — so a self-hosted install just
 * works offline with zero configuration, and sessions survive restarts.
 */
export function authSecret(): string {
  if (process.env.AUTH_SECRET) return process.env.AUTH_SECRET;
  // STUDIO_DATA_DIR is the desktop app's writable data root (the packaged
  // .app bundle is read-only); same convention as storage.ts / mailer.mjs.
  const dir = process.env.STUDIO_DATA_DIR || path.join(process.cwd(), '.data');
  const file = path.join(dir, 'auth-secret');
  try {
    fs.mkdirSync(dir, { recursive: true });
    const existing = fs.readFileSync(file, 'utf8').trim();
    if (existing) return existing;
  } catch { /* create below */ }
  const secret = Array.from({ length: 32 }, () => Math.floor(Math.random() * 256).toString(16).padStart(2, '0')).join('')
    + Date.now().toString(36);
  // Proper randomness via crypto would need an import cycle-free call; use global crypto if present.
  const strong = (globalThis as any).crypto?.randomUUID?.().replace(/-/g, '') ?? secret;
  fs.writeFileSync(file, strong, { mode: 0o600 });
  return strong;
}

export interface SessionPayload { sub: string; email: string; name: string; tv?: number }

export function createSessionToken(user: { id: string; email: string; name: string; tokenVersion: number }) {
  return signToken({ sub: user.id, email: user.email, name: user.name, tv: user.tokenVersion }, authSecret());
}

export function verifySessionToken(token: string | undefined | null): SessionPayload | null {
  if (!token) return null;
  const p = verifyToken(token, authSecret());
  return p && p.sub ? (p as SessionPayload) : null;
}

export async function setSessionCookie(token: string) {
  (await cookies()).set(SESSION_COOKIE, token, {
    httpOnly: true, sameSite: 'lax', path: '/',
    maxAge: 7 * 24 * 3600,
    secure: process.env.NODE_ENV === 'production' && process.env.AUTH_COOKIE_SECURE === '1',
  });
}

export async function clearSessionCookie() {
  (await cookies()).delete(SESSION_COOKIE);
}

export async function sessionUserIdFromCookies(): Promise<string | null> {
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  return verifySessionToken(token)?.sub ?? null;
}

export async function activeWorkspaceSlug(): Promise<string | null> {
  return (await cookies()).get(WORKSPACE_COOKIE)?.value ?? null;
}

export async function setActiveWorkspaceSlug(slug: string) {
  (await cookies()).set(WORKSPACE_COOKIE, slug, { httpOnly: true, sameSite: 'lax', path: '/', maxAge: 365 * 24 * 3600 });
}
