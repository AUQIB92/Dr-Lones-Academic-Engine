import { db } from './db';
import { verifySessionToken, SESSION_COOKIE, WORKSPACE_COOKIE } from './session';
import { hashApiKey } from './auth-core.mjs';
import { getPlan, quotaError } from './plans.mjs';
import { ensureLocalIdentity } from './local-identity';
import {
  getLocalLicense, localWorkspaceRoot, localCourseCodes, licenseQuotaIssue, isLocalLicenseMode,
} from './local-license.mjs';

export type Role = 'owner' | 'admin' | 'faculty' | 'researcher' | 'viewer';
export const ROLE_RANK: Record<string, number> = { viewer: 0, researcher: 1, faculty: 2, admin: 3, owner: 4 };

export class HttpErr extends Error {
  constructor(public status: number, message: string) { super(message); }
}
export const err = (status: number, message: string) => new HttpErr(status, message);

/** Authenticate a request by session cookie OR workspace API key (Bearer sk_…). */
export async function authenticate(req: Request) {
  const authz = req.headers.get('authorization') || '';
  if (authz.startsWith('Bearer sk_')) {
    const key = await db.apiKey.findUnique({ where: { keyHash: hashApiKey(authz.slice(7)) } });
    if (!key || key.revokedAt) throw err(401, 'Invalid or revoked API key');
    void db.apiKey.update({ where: { id: key.id }, data: { lastUsedAt: new Date() } }).catch(() => {});
    const user = await db.user.findUnique({ where: { id: key.createdById } });
    if (!user) throw err(401, 'API key owner no longer exists');
    return { user, viaApiKey: true as const, apiKeyWorkspaceId: key.workspaceId };
  }
  const cookie = req.headers.get('cookie') || '';
  const match = cookie.match(new RegExp(`${SESSION_COOKIE}=([^;]+)`));
  const payload = verifySessionToken(match ? decodeURIComponent(match[1]) : null);
  if (payload) {
    const user = await db.user.findUnique({ where: { id: payload.sub } });
    if (user && (payload.tv ?? 0) === user.tokenVersion) {
      return { user, viaApiKey: false as const, apiKeyWorkspaceId: null as string | null };
    }
  }
  // Never let a public production deployment fall back to the shared local
  // instructor identity. Packaged/local Studio opts into this explicitly.
  if (process.env.NODE_ENV === 'production' && process.env.LOCAL_AUTH_FALLBACK !== '1') {
    throw err(401, 'Login required');
  }
  // No login wall: the local-first Studio always acts as the machine's local
  // owner workspace. Sessions/cookies from the old flow still work if present.
  const { user } = await ensureLocalIdentity();
  return { user, viaApiKey: false as const, apiKeyWorkspaceId: null as string | null };
}

export async function membershipFor(userId: string, workspaceId: string) {
  return db.membership.findUnique({ where: { userId_workspaceId: { userId, workspaceId } } });
}

export async function requireWorkspace(req: Request, slug: string, minRole: string = 'viewer') {
  const auth = await authenticate(req);
  const workspace = await db.workspace.findUnique({ where: { slug } });
  if (!workspace) throw err(404, 'Workspace not found');
  if (auth.viaApiKey && auth.apiKeyWorkspaceId !== workspace.id) throw err(403, 'API key is scoped to a different workspace');
  const membership = auth.user ? await membershipFor(auth.user.id, workspace.id) : null;
  if (!membership) throw err(403, 'You are not a member of this workspace');
  if ((ROLE_RANK[membership.role] ?? 0) < (ROLE_RANK[minRole] ?? 0)) throw err(403, `Requires ${minRole} role or above`);
  return { ...auth, workspace, membership };
}

export async function workspaceForCourse(courseId: string) {
  const course = await db.course.findUnique({ where: { id: courseId }, include: { workspace: true } });
  if (!course) throw err(404, 'Course not found');
  return course;
}

export async function requireCourseAccess(req: Request, courseId: string, minRole: string = 'viewer') {
  const course = await workspaceForCourse(courseId);
  const ws = await requireWorkspace(req, course.workspace.slug, minRole);
  return { course, ...ws };
}

export async function audit(workspaceId: string, actorId: string | null, action: string, target = '', meta: Record<string, unknown> = {}) {
  try {
    await db.auditEvent.create({ data: { workspaceId, actorId, action, target, meta: JSON.stringify(meta).slice(0, 2000) } });
  } catch { /* audit must never break the request path */ }
}

export async function usageFor(workspaceId: string) {
  const monthStart = new Date(); monthStart.setDate(1); monthStart.setHours(0, 0, 0, 0);
  const [courses, seats, pendingInvites, jobsThisMonth, storage] = await Promise.all([
    db.course.count({ where: { workspaceId } }),
    db.membership.count({ where: { workspaceId } }),
    db.invite.count({ where: { workspaceId, acceptedAt: null } }),
    db.jobRun.count({ where: { workspaceId, createdAt: { gte: monthStart } } }),
    db.sourceFile.aggregate({ where: { workspaceId }, _sum: { sizeBytes: true } }),
  ]);
  return { courses, seats: seats + pendingInvites, jobsThisMonth, storageBytes: storage._sum.sizeBytes ?? 0 };
}

export async function assertQuota(workspaceId: string, kind: string, extra: { incomingBytes?: number; code?: string } = {}) {
  const sub = await db.subscription.findUnique({ where: { workspaceId } });
  const paidCourses = sub?.paidCourses || 0;
  const unlimitedCourses = Boolean(sub?.unlimitedCourses);
  const usage = await usageFor(workspaceId);
  if (kind === 'course' && isLocalLicenseMode()) {
    // Local entitlements must come from a signed token. SQLite subscription
    // fields are user-editable on local installations and cannot grant access.
    const root = localWorkspaceRoot();
    const lic = getLocalLicense(root);
    const codes = localCourseCodes(root);
    const issue = licenseQuotaIssue(lic, { count: codes.size, code: extra.code || '', existingCodes: codes });
    if (issue) throw err(403, issue);
    return { planId: 'free' as const, usage: { ...usage, paidCourses: lic.extraCourses, unlimitedCourses: lic.unlimitedCourses } };
  }
  const message = quotaError('free', kind, { ...usage, paidCourses, unlimitedCourses, ...extra });
  if (message) throw err(403, message);
  return { planId: 'free' as const, usage: { ...usage, paidCourses, unlimitedCourses } };
}

export function planOf(subscriptionPlan?: string | null) {
  return getPlan(subscriptionPlan || 'free');
}

export async function cookieWorkspaceSlug(req: Request): Promise<string | null> {
  const m = (req.headers.get('cookie') || '').match(new RegExp(`${WORKSPACE_COOKIE}=([^;]+)`));
  return m ? decodeURIComponent(m[1]) : null;
}

export function slugify(input: string): string {
  return input.toLowerCase().trim().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 48) || 'workspace';
}
