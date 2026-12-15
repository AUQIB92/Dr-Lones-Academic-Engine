import { db } from './db';
import { ensureSchema } from './schema';
import { getLocalLicense, writeLocalLicense, localWorkspaceRoot } from './local-license.mjs';

/**
 * No-login local identity.
 *
 * The Studio runs entirely on this machine, so there is no sign-in wall:
 * every request resolves to the machine's existing local owner workspace
 * (keeping its courses, API keys and redeemed discount code), or a default
 * "Local Studio" workspace is created on first launch. No password is ever
 * required or checked here.
 */
export const LOCAL_USER_EMAIL = 'local@studio.local';
export const LOCAL_WORKSPACE_SLUG = 'local-studio';

export async function ensureLocalIdentity() {
  await ensureSchema();
  const existing = await db.membership.findFirst({
    orderBy: { createdAt: 'asc' },
    include: { user: true, workspace: true },
  });
  if (existing) return { user: existing.user, workspace: existing.workspace, membership: existing };

  const user = await db.user.upsert({
    where: { email: LOCAL_USER_EMAIL },
    update: {},
    create: { name: 'Local Instructor', email: LOCAL_USER_EMAIL, passwordHash: '!local-no-login' },
  });
  const workspace = await db.workspace.upsert({
    where: { slug: LOCAL_WORKSPACE_SLUG },
    update: {},
    create: { slug: LOCAL_WORKSPACE_SLUG, name: 'Local Studio' },
  });
  const membership = await db.membership.upsert({
    where: { userId_workspaceId: { userId: user.id, workspaceId: workspace.id } },
    update: {},
    create: { userId: user.id, workspaceId: workspace.id, role: 'owner' },
  });
  await db.subscription.upsert({
    where: { workspaceId: workspace.id },
    update: {},
    create: { workspaceId: workspace.id, plan: 'free', status: 'active' },
  });
  await auditWorkspace(workspace.id, user.id, 'workspace.created', workspace.slug);
  return { user, workspace, membership };
}

async function auditWorkspace(workspaceId: string, actorId: string | null, action: string, target = '') {
  try {
    await db.auditEvent.create({ data: { workspaceId, actorId, action, target, meta: '{}' } });
  } catch { /* best-effort */ }
}

/**
 * Mirror the workspace subscription into the workspace's local license file
 * so the daemon/Next course-creation guards see the same limit as the UI.
 */
export async function syncLicenseFromSubscription(workspaceId: string) {
  try {
    const sub = await db.subscription.findUnique({ where: { workspaceId } });
    if (!sub) return;
    const root = localWorkspaceRoot();
    const lic = getLocalLicense(root);
    const patch: Record<string, unknown> = {};
    if (sub.unlimitedCourses && !lic.unlimitedCourses) {
      patch.unlimitedCourses = true;
      patch.discountCode = sub.discountCode || lic.discountCode || '';
      patch.redeemedAt = (sub as any).discountRedeemedAt
        ? new Date((sub as any).discountRedeemedAt).toISOString()
        : (lic.redeemedAt || new Date().toISOString());
    }
    if ((sub.paidCourses || 0) > (lic.extraCourses || 0)) patch.extraCourses = sub.paidCourses;
    if (Object.keys(patch).length) writeLocalLicense(patch, root);
  } catch { /* license sync is best-effort */ }
}
