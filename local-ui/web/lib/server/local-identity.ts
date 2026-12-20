import { db } from './db';
import { ensureSchema } from './schema';

/**
 * No-login local identity. The Studio resolves every local request to the
 * machine's owner workspace; no password is ever required or checked here.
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
