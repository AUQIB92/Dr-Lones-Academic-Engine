import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import type { NextRequest } from 'next/server';
import { db } from '@/lib/server/db';
import { hashPassword, verifyPassword, generateApiKey, generateInviteToken, hashApiKey, constantTimeEqual } from '@/lib/server/auth-core.mjs';
import { createSessionToken, setSessionCookie, clearSessionCookie, setActiveWorkspaceSlug, activeWorkspaceSlug, authSecret } from '@/lib/server/session';
import { encryptSecret, decryptSecret, keyHint } from '@/lib/server/secret-box.mjs';
import { LLM_PROVIDERS, providerMetaList, getProvider, testProviderKey, generateWithProvider } from '@/lib/server/llm-providers.mjs';
import { extractSyllabusText, parseSyllabus, assignSchedule, suggestCourseCode, buildRepoSyllabusMarkdown, SYLLABUS_MAX_BYTES } from '@/lib/server/syllabus.mjs';
import { authenticate, requireWorkspace, requireCourseAccess, audit, usageFor, assertQuota, err, slugify } from '@/lib/server/tenancy';
import { getPlan, PLANS, usageSummary, quotaError, FREE_INCLUDED_COURSES } from '@/lib/server/plans.mjs';
import { ensureSchema } from '@/lib/server/schema';
import { normalizeDiscountCode, isEnvDiscountCode, discountRedemptionIssue, envCodeClaim, UNLIMITED_COURSES } from '@/lib/server/discount-codes.mjs';
import { putObject, getObject, deleteObject, makeStorageKey, storageKind } from '@/lib/server/storage';
import { sendInviteEmail } from '@/lib/server/mailer.mjs';
import {
  localCourseCodes, localWorkspaceRoot, getLocalLicense, isLocalLicenseMode, installCourseEntitlement,
} from '@/lib/server/local-license.mjs';

export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

const json = (body: unknown, status = 200) => Response.json(body, { status });
const bodyJson = async (req: Request) => { try { return await req.json(); } catch { return {}; } };

async function uniqueSlug(base: string) {
  let slug = slugify(base); let n = 2;
  while (await db.workspace.findUnique({ where: { slug } })) slug = `${slugify(base)}-${n++}`;
  return slug;
}

async function workspaceDetail(workspaceId: string) {
  const ws = await db.workspace.findUnique({ where: { id: workspaceId } });
  if (!ws) throw err(404, 'Workspace not found');
  const localMode = isLocalLicenseMode();
  const [members, courses, subscription, invites, apiKeys] = await Promise.all([
    db.membership.findMany({ where: { workspaceId }, include: { user: { select: { id: true, name: true, email: true } } }, orderBy: { createdAt: 'asc' } }),
    db.course.findMany({ where: { workspaceId }, include: { _count: { select: { items: true, sources: true, enrollments: true } } }, orderBy: { createdAt: 'desc' } }),
    db.subscription.findUnique({ where: { workspaceId } }),
    db.invite.findMany({ where: { workspaceId, acceptedAt: null }, orderBy: { createdAt: 'desc' } }),
    db.apiKey.findMany({ where: { workspaceId }, orderBy: { createdAt: 'desc' }, select: { id: true, name: true, prefix: true, lastUsedAt: true, revokedAt: true, createdAt: true } }),
  ]);
  const usage = await usageFor(workspaceId);
  const root = localMode ? localWorkspaceRoot() : '';
  const lic = localMode ? getLocalLicense(root) : null;
  const courseCount = localMode ? localCourseCodes(root).size : usage.courses;
  const paidCourses = localMode ? (lic?.extraCourses || 0) : (subscription?.paidCourses || 0);
  const unlimitedCourses = localMode ? Boolean(lic?.unlimitedCourses) : Boolean(subscription?.unlimitedCourses);
  const discountCodeApplied = localMode ? Boolean(lic?.discountCodeApplied) : Boolean(subscription?.discountCode);
  const localUsage = { ...usage, courses: courseCount, paidCourses, unlimitedCourses };
  const subOut = subscription
    ? { ...subscription, paidCourses, unlimitedCourses, discountCode: '', discountCodeApplied }
    : { plan: 'free', status: 'active', paidCourses, unlimitedCourses, discountCode: '', discountCodeApplied };
  return { ...ws, members, invites, courses, apiKeys, subscription: subOut, usage: usageSummary('free', localUsage), plan: getPlan('free') };
}

async function myMemberships(userId: string) {
  const ms = await db.membership.findMany({ where: { userId }, include: { workspace: true }, orderBy: { createdAt: 'asc' } });
  return ms.map((m) => ({ id: m.id, role: m.role, workspace: m.workspace }));
}

async function handle(req: NextRequest, segments: string[]) {
  const [a, b, c, d] = segments;
  const method = req.method;
  await ensureSchema();

  /* ---------- public ---------- */
  if (a === 'health' && method === 'GET') {
    return json({ ok: true, service: 'academic-engine-saas', storage: storageKind(), time: new Date().toISOString() });
  }
  if (a === 'ready' && method === 'GET') {
    try { await db.$queryRaw`SELECT 1`; return json({ ok: true, db: 'up' }); }
    catch { return json({ ok: false, db: 'down' }, 503); }
  }
  if (a === 'billing' && b === 'plans' && method === 'GET') return json({ plans: Object.values(PLANS), coursePriceUsd: null, coursePurchaseContact: 'auqib92@gmail.com', freeIncludedCourses: FREE_INCLUDED_COURSES });
  if (a === 'billing' && b === 'webhook' && method === 'POST') {
    const raw = await req.text();
    const secret = process.env.STRIPE_WEBHOOK_SECRET || '';
    if (!secret) return json({ error: 'STRIPE_WEBHOOK_SECRET not configured' }, 503);
    const signature = req.headers.get('stripe-signature') || '';
    const timestamp = signature.match(/(?:^|,)t=(\d+)/)?.[1] || '';
    const signatures = [...signature.matchAll(/(?:^|,)v1=([0-9a-f]+)/g)].map((m) => m[1]);
    const age = Math.abs(Date.now() / 1000 - Number(timestamp));
    const expected = timestamp ? crypto.createHmac('sha256', secret).update(`${timestamp}.${raw}`).digest('hex') : '';
    if (!timestamp || !Number.isFinite(age) || age > 300 || !signatures.some((v) => constantTimeEqual(v, expected))) {
      return json({ error: 'invalid or expired Stripe webhook signature' }, 401);
    }
    let evt: any;
    try { evt = JSON.parse(raw || '{}'); } catch { return json({ error: 'invalid webhook JSON' }, 400); }
    if (evt.type !== 'checkout.session.completed' || evt.data?.object?.payment_status !== 'paid') {
      return json({ received: true, ignored: 'payment not completed' });
    }
    const session = evt.data.object;
    const slug = session.metadata?.workspaceSlug;
    const isCoursePurchase = session.metadata?.coursePurchase === '1';
    if (!slug || !isCoursePurchase || typeof evt.id !== 'string' || evt.id.length > 255) return json({ received: true, ignored: 'not a course purchase' });
    const paidCents = Number(session.amount_total);
    if (session.mode !== 'payment' || !Number.isSafeInteger(paidCents) || paidCents <= 0 || String(session.currency || '').toLowerCase() !== 'usd') {
      return json({ received: true, ignored: 'payment amount or currency is invalid' });
    }
    const ws = await db.workspace.findUnique({ where: { slug } });
    if (!ws) return json({ received: true, ignored: 'unknown workspace' });
    try {
      await db.$transaction(async (tx: any) => {
        await tx.billingEvent.create({ data: { id: String(evt.id), workspaceId: ws.id } });
        const sub = await tx.subscription.upsert({
          where: { workspaceId: ws.id },
          create: { workspaceId: ws.id, plan: 'free', status: 'active', paidCourses: 1 },
          update: { plan: 'free', status: 'active', paidCourses: { increment: 1 } },
        });
        await audit(ws.id, null, 'billing.course_purchased', slug, { amountUsd: paidCents / 100, paidCourses: sub.paidCourses, via: 'stripe', eventId: String(evt.id) });
      });
    } catch (e: any) {
      if (e?.code === 'P2002') return json({ received: true, duplicate: true });
      throw e;
    }
    return json({ received: true });
  }

  /* ---------- auth ---------- */
  if (a === 'auth' && b === 'signup' && method === 'POST') {
    const { name, email, password, workspaceName } = await bodyJson(req);
    const normEmail = String(email || '').trim().toLowerCase();
    if (!normEmail.includes('@') || normEmail.length > 254 || !name || String(name).trim().length > 100 || !password || String(password).length < 8 || String(password).length > 128) {
      throw err(400, 'Enter a valid email, a name up to 100 characters, and a password between 8 and 128 characters.');
    }
    if (await db.user.findUnique({ where: { email: normEmail } })) throw err(409, 'An account with this email already exists — log in instead');
    const user = await db.user.create({ data: { name: String(name).trim(), email: normEmail, passwordHash: hashPassword(String(password)) } });
    const slug = await uniqueSlug(workspaceName || `${name} workspace`);
    const ws = await db.workspace.create({ data: { slug, name: String(workspaceName || `${name}'s Workspace`) } });
    await db.membership.create({ data: { userId: user.id, workspaceId: ws.id, role: 'owner' } });
    await db.subscription.create({ data: { workspaceId: ws.id, plan: 'free', status: 'trialing' } });
    await audit(ws.id, user.id, 'workspace.created', slug);
    await setSessionCookie(createSessionToken(user));
    await setActiveWorkspaceSlug(slug);
    return json({ user: { id: user.id, name: user.name, email: user.email }, workspace: { slug: ws.slug, name: ws.name }, workspaces: await myMemberships(user.id) }, 201);
  }
  if (a === 'auth' && b === 'login' && method === 'POST') {
    const { email, password } = await bodyJson(req);
    if (String(email || '').length > 254 || String(password || '').length > 128) throw err(401, 'Invalid email or password');
    const user = await db.user.findUnique({ where: { email: String(email || '').trim().toLowerCase() } });
    if (!user || !verifyPassword(String(password || ''), user.passwordHash)) throw err(401, 'Invalid email or password');
    await setSessionCookie(createSessionToken(user));
    const memberships = await myMemberships(user.id);
    const active = (await activeWorkspaceSlug()) || memberships[0]?.workspace.slug;
    if (active) await setActiveWorkspaceSlug(active);
    return json({ user: { id: user.id, name: user.name, email: user.email }, workspaces: memberships, activeWorkspace: active || null });
  }
  if (a === 'auth' && b === 'logout' && method === 'POST') { await clearSessionCookie(); return json({ ok: true }); }
  if (a === 'auth' && b === 'me' && method === 'GET') {
    const { user } = await authenticate(req);
    const memberships = await myMemberships(user.id);
    const cookieSlug = await activeWorkspaceSlug();
    const activeSlug = (cookieSlug && memberships.some((m: any) => m.workspace.slug === cookieSlug))
      ? cookieSlug
      : (memberships[0]?.workspace.slug || null);
    const activeMember = memberships.find((m: any) => m.workspace.slug === activeSlug);
    return json({ user: { id: user.id, name: user.name, email: user.email }, workspaces: memberships, activeWorkspace: activeSlug, local: isLocalLicenseMode() });
  }
  if (a === 'auth' && b === 'accept-invite' && method === 'POST') {
    const { user } = await authenticate(req);
    const { token } = await bodyJson(req);
    const invite = await db.invite.findFirst({ where: { tokenHash: hashApiKey(String(token || '')), acceptedAt: null } });
    if (!invite || invite.expiresAt < new Date()) throw err(400, 'Invite invalid or expired');
    if (invite.email.toLowerCase() !== user.email.toLowerCase()) throw err(403, 'This invite was issued to a different email');
    await db.membership.upsert({
      where: { userId_workspaceId: { userId: user.id, workspaceId: invite.workspaceId } },
      create: { userId: user.id, workspaceId: invite.workspaceId, role: invite.role },
      update: { role: invite.role },
    });
    await db.invite.update({ where: { id: invite.id }, data: { acceptedAt: new Date() } });
    const ws = await db.workspace.findUnique({ where: { id: invite.workspaceId } });
    await audit(invite.workspaceId, user.id, 'member.joined', invite.email);
    if (ws) await setActiveWorkspaceSlug(ws.slug);
    return json({ ok: true, workspace: ws });
  }

  /* ---------- AI connections (per instructor profile, session only) ---------- */
  if (a === 'ai-connections') {
    const { user, viaApiKey } = await authenticate(req);
    if (viaApiKey) throw err(403, 'Connect AI providers from a logged-in instructor session (API keys cannot manage provider keys)');
    const safe = (row: any) => ({ id: row.id, provider: row.provider, label: row.label, keyHint: row.keyHint, createdAt: row.createdAt, updatedAt: row.updatedAt });
    if (!b && method === 'GET') {
      const rows = await db.aiConnection.findMany({ where: { userId: user.id }, orderBy: { provider: 'asc' } });
      return json({ connections: rows.map(safe), providers: providerMetaList() });
    }
    if (!b && method === 'PUT') {
      const { provider, apiKey, label = '' } = await bodyJson(req);
      if (!getProvider(provider)) throw err(400, 'Unknown provider — choose openai, anthropic, google, groq or openrouter');
      const rawKey = String(apiKey || '').trim();
      if (!rawKey || rawKey.length > 500) throw err(400, 'A valid API key is required');
      const row = await db.aiConnection.upsert({
        where: { userId_provider: { userId: user.id, provider: String(provider) } },
        create: { userId: user.id, provider: String(provider), label: String(label).slice(0, 80), apiKeyCiphertext: encryptSecret(rawKey, authSecret()), keyHint: keyHint(rawKey) },
        update: { label: String(label).slice(0, 80), apiKeyCiphertext: encryptSecret(rawKey, authSecret()), keyHint: keyHint(rawKey) },
      });
      return json({ connection: safe(row) });
    }
    if (b && method === 'DELETE') {
      await db.aiConnection.deleteMany({ where: { userId: user.id, provider: String(b) } });
      return json({ ok: true });
    }
    if (b && c === 'test' && method === 'POST') {
      const row = await db.aiConnection.findUnique({ where: { userId_provider: { userId: user.id, provider: String(b) } } });
      if (!row) throw err(404, 'No API key saved for this provider yet');
      const rawKey = decryptSecret(row.apiKeyCiphertext, authSecret());
      if (!rawKey) throw err(500, 'Saved key could not be decrypted (server secret changed?) — save the key again');
      return json({ provider: String(b), ...(await testProviderKey(String(b), rawKey)) });
    }
    if (b && c === 'generate' && method === 'POST') {
      const row = await db.aiConnection.findUnique({ where: { userId_provider: { userId: user.id, provider: String(b) } } });
      if (!row) throw err(404, 'No API key saved for this provider yet');
      const { prompt, system = '', model } = await bodyJson(req);
      if (!String(prompt || '').trim()) throw err(400, 'A prompt is required');
      const rawKey = decryptSecret(row.apiKeyCiphertext, authSecret());
      if (!rawKey) throw err(500, 'Saved key could not be decrypted (server secret changed?) — save the key again');
      try {
        const out = await generateWithProvider(String(b), rawKey, { prompt: String(prompt), system: String(system || ''), model });
        return json({ provider: String(b), text: out.text, model: out.model });
      } catch (e: any) {
        throw err(502, e?.message || 'Provider generation failed');
      }
    }
    throw err(404, `No AI-connection route for ${method} /api/v1/ai-connections`);
  }

  /* ---------- workspaces ---------- */
  if (a === 'workspaces' && !b && method === 'GET') {
    const { user } = await authenticate(req);
    return json({ workspaces: await myMemberships(user.id) });
  }
  if (a === 'workspaces' && !b && method === 'POST') {
    const { user } = await authenticate(req);
    const { name } = await bodyJson(req);
    if (!name) throw err(400, 'Workspace name is required');
    const mine = await db.membership.findMany({ where: { userId: user.id } });
    const firstSub = mine[0] ? await db.subscription.findUnique({ where: { workspaceId: mine[0].workspaceId } }) : null;
    const qErr = quotaError(firstSub?.plan || 'free', 'workspace', { workspaces: mine.length });
    if (qErr) throw err(403, qErr);
    const slug = await uniqueSlug(String(name));
    const ws = await db.workspace.create({ data: { slug, name: String(name) } });
    await db.membership.create({ data: { userId: user.id, workspaceId: ws.id, role: 'owner' } });
    await db.subscription.create({ data: { workspaceId: ws.id, plan: 'free', status: 'trialing' } });
    await audit(ws.id, user.id, 'workspace.created', slug);
    await setActiveWorkspaceSlug(slug);
    return json({ workspace: await workspaceDetail(ws.id) }, 201);
  }
  if (a === 'workspaces' && b === 'switch' && method === 'POST') {
    const { user } = await authenticate(req);
    const { slug } = await bodyJson(req);
    const ws = await db.workspace.findUnique({ where: { slug: String(slug || '') } });
    if (!ws) throw err(404, 'Workspace not found');
    if (!(await db.membership.findUnique({ where: { userId_workspaceId: { userId: user.id, workspaceId: ws.id } } }))) throw err(403, 'Not a member');
    await setActiveWorkspaceSlug(ws.slug);
    return json({ activeWorkspace: ws.slug });
  }
  if (a === 'workspaces' && b && !c && method === 'GET') {
    const { workspace } = await requireWorkspace(req, b, 'viewer');
    return json({ workspace: await workspaceDetail(workspace.id) });
  }
  if (a === 'workspaces' && b && c === 'members' && method === 'GET') {
    const { workspace } = await requireWorkspace(req, b, 'viewer');
    return json({ workspace: await workspaceDetail(workspace.id) });
  }
  if (a === 'workspaces' && b && c === 'members' && method === 'POST') {
    const { user, workspace } = await requireWorkspace(req, b, 'admin');
    const { email, role = 'faculty' } = await bodyJson(req);
    const norm = String(email || '').trim().toLowerCase();
    if (!norm.includes('@')) throw err(400, 'A valid email is required');
    if (!['admin', 'faculty', 'researcher', 'viewer'].includes(role)) throw err(400, 'Invalid role');
    const existing = await db.user.findUnique({ where: { email: norm } });
    if (existing && await db.membership.findUnique({ where: { userId_workspaceId: { userId: existing.id, workspaceId: workspace.id } } })) throw err(409, 'User is already a member');
    await assertQuota(workspace.id, 'seat');
    const token = generateInviteToken();
    const invite = await db.invite.create({
      data: { workspaceId: workspace.id, email: norm, role, tokenHash: hashApiKey(token), createdById: user.id, expiresAt: new Date(Date.now() + 7 * 24 * 3600 * 1000) },
    });
    await audit(workspace.id, user.id, 'member.invited', norm, { role });
    // Local-first mail: real SMTP only when SMTP_URL is configured; otherwise
    // the message lands in the local outbox (<data>/outbox/*.eml). The raw
    // token is still returned to the inviter for manual sharing.
    const appUrl = process.env.NEXT_PUBLIC_APP_URL || new URL(req.url).origin;
    let mail: { mode: string; detail?: string } = { mode: 'skipped' };
    try {
      mail = await sendInviteEmail({ to: norm, token, workspaceName: workspace.name, inviterName: user.name, appUrl });
      await audit(workspace.id, user.id, 'member.invite_emailed', norm, { mode: mail.mode });
    } catch (e: any) {
      await audit(workspace.id, user.id, 'member.invite_email_failed', norm, { error: String(e?.message || e).slice(0, 200) });
    }
    return json({ invite: { id: invite.id, email: norm, role, expiresAt: invite.expiresAt }, inviteToken: token, mail }, 201);
  }
  if (a === 'workspaces' && b && c === 'members' && d && method === 'PATCH') {
    const { user, workspace, membership: actorMembership } = await requireWorkspace(req, b, 'admin');
    const { role } = await bodyJson(req);
    if (!['admin', 'faculty', 'researcher', 'viewer'].includes(role)) throw err(400, 'Invalid role');
    const target = await db.membership.findUnique({ where: { id: d } });
    if (!target || target.workspaceId !== workspace.id) throw err(404, 'Member not found');
    if (target.role === 'owner') throw err(400, 'Workspace ownership cannot be changed here');
    if (actorMembership.role !== 'owner' && role === 'admin') throw err(403, 'Only the owner can assign admin access');
    if (target.userId === user.id && target.role === 'owner') throw err(400, 'The owner role cannot be changed here');
    const updated = await db.membership.update({ where: { id: d }, data: { role } });
    return json({ member: updated });
  }
  if (a === 'workspaces' && b && c === 'members' && d && method === 'DELETE') {
    const { user, workspace } = await requireWorkspace(req, b, 'admin');
    const m = await db.membership.findUnique({ where: { id: d } });
    if (!m || m.workspaceId !== workspace.id) throw err(404, 'Member not found');
    if (m.userId === user.id) throw err(400, 'You cannot remove yourself');
    if (m.role === 'owner') throw err(400, 'Transfer ownership before removing the owner');
    await db.membership.delete({ where: { id: d } });
    await audit(workspace.id, user.id, 'member.removed', m.userId);
    return json({ ok: true });
  }
  if (a === 'workspaces' && b && c === 'courses' && method === 'GET') {
    const detail = await workspaceDetail((await requireWorkspace(req, b, 'viewer')).workspace.id);
    return json({ courses: detail.courses });
  }
  if (a === 'workspaces' && b && c === 'courses' && method === 'POST') {
    const { user, workspace } = await requireWorkspace(req, b, 'faculty');
    const { code, title, level = 'Undergraduate', description = '' } = await bodyJson(req);
    if (!code || !title) throw err(400, 'Course code and title are required');
    const courseCode = String(code).toUpperCase().trim().slice(0, 24);
    await assertQuota(workspace.id, 'course', { code: courseCode });
    const course = await db.course.create({
      data: { workspaceId: workspace.id, code: courseCode, title: String(title).trim(), level: String(level), description: String(description), createdById: user.id },
    }).catch(() => null);
    if (!course) throw err(409, `Course code ${code} already exists in this workspace`);
    // Mirror the course into the local workspace so the single-free-course
    // guard counts it everywhere.
    try {
      const root = localWorkspaceRoot();
      const target = path.join(root, 'syllabi', `${courseCode}.md`);
      if (!fs.existsSync(target)) {
        fs.mkdirSync(path.dirname(target), { recursive: true });
        fs.writeFileSync(target, `# ${String(title).trim()} (${courseCode})\n\n${String(level)}\n\n## Course description\n\n> Created in Workspace & Billing — refine in the Studio.\n`, 'utf8');
      }
    } catch { /* local bridge is best-effort */ }
    await audit(workspace.id, user.id, 'course.created', course.code);
    return json({ course }, 201);
  }
  /* ---------- syllabus import: upload → parse units/lectures → optional AI schedule ---------- */
  if (a === 'workspaces' && b && c === 'syllabus' && (d === 'preview' || d === 'import') && method === 'POST') {
    const { user, workspace } = await requireWorkspace(req, b, 'faculty');
    const { filename = 'syllabus', mime = '', dataBase64, code, title, level = 'Undergraduate', useAi = false, totalWeeks } = await bodyJson(req);
    if (!dataBase64) throw err(400, 'filename and dataBase64 are required');
    const buffer = Buffer.from(String(dataBase64), 'base64');
    if (buffer.length > SYLLABUS_MAX_BYTES) throw err(413, 'Syllabus file exceeds the 25 MB limit');
    let text;
    try { text = await extractSyllabusText(buffer, String(filename), String(mime)); }
    catch (e: any) { throw err(400, e?.message || 'Could not read this syllabus file'); }
    const parsed: any = parseSyllabus(text);
    const lectureCount = parsed.units.reduce((n: number, u: any) => n + u.topics.length, 0);
    if (!lectureCount) throw err(400, 'No units/topics found in this syllabus — add Unit headings with bullet topics, then re-upload.');
    const suggestedCode = suggestCourseCode(String(filename), parsed.title);
    if (d === 'preview') {
      return json({
        title: parsed.title, suggestedCode, unitsCount: parsed.units.length, lecturesCount: lectureCount,
        units: parsed.units.map((u: any) => ({ title: u.title, weekHint: u.weekHint, topics: u.topics.map((t: any) => t.title) })),
      });
    }
    // import: create the course + unit/lecture curriculum
    const courseCode = String(code || suggestedCode || 'COURSE').toUpperCase().trim().slice(0, 24) || 'COURSE';
    await assertQuota(workspace.id, 'course', { code: courseCode });
    const courseTitle = String(title || parsed.title || String(filename).replace(/\.[^.]+$/, '')).trim().slice(0, 160);
    let aiGenerate: ((prompt: string) => Promise<string>) | null = null;
    if (useAi) {
      const row = await db.aiConnection.findFirst({ where: { userId: user.id }, orderBy: { provider: 'asc' } });
      const rawKey = row ? decryptSecret(row.apiKeyCiphertext, authSecret()) : null;
      if (row && rawKey) {
        const providerId = row.provider;
        aiGenerate = async (prompt: string) => (await generateWithProvider(providerId, rawKey, { prompt, system: 'You design course schedules for instructors. Reply with JSON only.' })).text;
      }
    }
    const schedule = await assignSchedule(parsed.units, { useAi: !!useAi, totalWeeks, aiGenerate });
    const course = await db.course.create({
      data: { workspaceId: workspace.id, code: courseCode, title: courseTitle, level: String(level), description: `Imported from ${filename}`, createdById: user.id },
    }).catch(() => null);
    if (!course) throw err(409, `Course code ${courseCode} already exists in this workspace`);
    const items: any[] = [];
    let position = 0; let ti = 0;
    parsed.units.forEach((unit: any, ui: number) => {
      const firstWeek = schedule.weeks[ti] || unit.weekHint || ui + 1;
      items.push({ courseId: course.id, title: unit.title, kind: 'unit', week: firstWeek, position: position++ });
      for (const topic of unit.topics) {
        items.push({ courseId: course.id, title: topic.title, kind: 'lecture', week: schedule.weeks[ti] || firstWeek, position: position++ });
        ti++;
      }
    });
    await db.curriculumItem.createMany({ data: items });
    // keep the uploaded syllabus itself as a course source
    await assertQuota(workspace.id, 'storage', { incomingBytes: buffer.length }).catch(() => {});
    const key = makeStorageKey(workspace.slug, course.id, String(filename));
    const stored = await putObject(key, buffer).catch(() => null);
    if (stored) {
      await db.sourceFile.create({ data: { workspaceId: workspace.id, courseId: course.id, filename: String(filename), mime: String(mime || 'application/octet-stream'), sizeBytes: stored.sizeBytes, storageKey: key, storageKind: stored.kind, uploadedById: user.id } });
    }
    // Bridge to the execution daemon: write syllabi/<CODE>.md so the Studio
    // tabs (Generator/Roadmap) see this course. Best-effort, never overwrites.
    let repoSyllabusWritten = false;
    try {
      const candidates = [process.env.REPO_ROOT, path.resolve(process.cwd(), '..', '..')].filter(Boolean) as string[];
      const repoRoot = candidates.find((c) => fs.existsSync(path.join(c, 'syllabi')));
      if (repoRoot && /^[A-Z0-9][A-Z0-9-]{1,23}$/i.test(courseCode)) {
        const target = path.join(repoRoot, 'syllabi', `${courseCode}.md`);
        if (!fs.existsSync(target)) {
          fs.writeFileSync(target, buildRepoSyllabusMarkdown({ code: courseCode, title: courseTitle, level: String(level), units: parsed.units, weeks: schedule.weeks }), 'utf8');
          repoSyllabusWritten = true;
        }
      }
    } catch { /* repo bridge is best-effort; the SaaS course is already created */ }
    await audit(workspace.id, user.id, 'course.imported_syllabus', course.code, { units: parsed.units.length, lectures: lectureCount, scheduleSource: schedule.source, file: String(filename), repoSyllabusWritten });
    return json({ course, unitsCount: parsed.units.length, lecturesCount: lectureCount, scheduleSource: schedule.source, repoSyllabusWritten, ...(schedule.error ? { scheduleError: schedule.error } : {}) }, 201);
  }
  if (a === 'workspaces' && b && c === 'audit' && method === 'GET') {
    const { workspace } = await requireWorkspace(req, b, 'admin');
    const rows = await db.auditEvent.findMany({ where: { workspaceId: workspace.id }, include: { actor: { select: { name: true, email: true } } }, orderBy: { createdAt: 'desc' }, take: 100 });
    const events = rows.map((event: any) => event.action === 'billing.discount_redeemed' ? { ...event, target: 'discount-code' } : event);
    return json({ events });
  }
  if (a === 'workspaces' && b && c === 'api-keys' && method === 'GET') {
    const { workspace } = await requireWorkspace(req, b, 'admin');
    const keys = await db.apiKey.findMany({ where: { workspaceId: workspace.id }, orderBy: { createdAt: 'desc' }, select: { id: true, name: true, prefix: true, lastUsedAt: true, revokedAt: true, createdAt: true } });
    return json({ keys });
  }
  if (a === 'workspaces' && b && c === 'api-keys' && method === 'POST') {
    const { user, workspace } = await requireWorkspace(req, b, 'admin');
    const { name = 'API key' } = await bodyJson(req);
    const { raw, hash, prefix } = generateApiKey();
    const key = await db.apiKey.create({ data: { workspaceId: workspace.id, name: String(name), keyHash: hash, prefix, createdById: user.id } });
    await audit(workspace.id, user.id, 'apikey.created', key.id);
    return json({ key: { id: key.id, name: key.name, prefix }, apiKey: raw }, 201);
  }

  /* ---------- courses ---------- */
  if (a === 'courses' && b && !c && method === 'GET') {
    const { course } = await requireCourseAccess(req, b, 'viewer');
    const full = await db.course.findUnique({
      where: { id: course.id },
      include: { items: { orderBy: [{ position: 'asc' }, { createdAt: 'asc' }] }, sources: { orderBy: { createdAt: 'desc' } }, enrollments: { include: { user: { select: { name: true, email: true } } } }, workspace: true },
    });
    return json({ course: full });
  }
  if (a === 'courses' && b && !c && method === 'PATCH') {
    const { user, workspace, course } = await requireCourseAccess(req, b, 'faculty');
    const { title, level, description, status } = await bodyJson(req);
    if (status && !['draft', 'published', 'archived'].includes(status)) throw err(400, 'Invalid status');
    const updated = await db.course.update({ where: { id: course.id }, data: { ...(title ? { title: String(title) } : {}), ...(level ? { level: String(level) } : {}), ...(description !== undefined ? { description: String(description) } : {}), ...(status ? { status } : {}) } });
    await audit(workspace.id, user.id, 'course.updated', course.code, { status: status || '' });
    return json({ course: updated });
  }
  if (a === 'courses' && b && !c && method === 'DELETE') {
    const { user, workspace, course } = await requireCourseAccess(req, b, 'admin');
    await db.course.delete({ where: { id: course.id } });
    await audit(workspace.id, user.id, 'course.deleted', course.code);
    return json({ ok: true });
  }
  if (a === 'courses' && b && c === 'items' && method === 'POST') {
    const { user, workspace, course } = await requireCourseAccess(req, b, 'faculty');
    const { title, kind = 'lecture', week = 1, content = '', status = 'draft' } = await bodyJson(req);
    if (!title) throw err(400, 'Item title is required');
    const last = await db.curriculumItem.findFirst({ where: { courseId: course.id }, orderBy: { position: 'desc' } });
    const item = await db.curriculumItem.create({
      data: { courseId: course.id, title: String(title).trim(), kind: String(kind), week: Number(week) || 1, content: String(content), status: String(status), position: (last?.position ?? 0) + 1 },
    });
    await audit(workspace.id, user.id, 'course.item_added', item.title);
    return json({ item }, 201);
  }
  if (a === 'courses' && b && c === 'items' && d && method === 'PATCH') {
    const { course } = await requireCourseAccess(req, b, 'faculty');
    const { title, kind, week, content, status, position } = await bodyJson(req);
    const item = await db.curriculumItem.findFirst({ where: { id: d, courseId: course.id } });
    if (!item) throw err(404, 'Item not found');
    const updated = await db.curriculumItem.update({
      where: { id: d },
      data: { ...(title ? { title: String(title) } : {}), ...(kind ? { kind: String(kind) } : {}), ...(week !== undefined ? { week: Number(week) } : {}), ...(content !== undefined ? { content: String(content) } : {}), ...(status ? { status: String(status) } : {}), ...(position !== undefined ? { position: Number(position) } : {}) },
    });
    return json({ item: updated });
  }
  if (a === 'courses' && b && c === 'items' && d && method === 'DELETE') {
    const { course } = await requireCourseAccess(req, b, 'faculty');
    const item = await db.curriculumItem.findFirst({ where: { id: d, courseId: course.id } });
    if (!item) throw err(404, 'Item not found');
    await db.curriculumItem.delete({ where: { id: d } });
    return json({ ok: true });
  }
  if (a === 'courses' && b && c === 'publish' && method === 'POST') {
    const { user, workspace, course } = await requireCourseAccess(req, b, 'faculty');
    const count = await db.curriculumItem.count({ where: { courseId: course.id } });
    if (count === 0) throw err(400, 'Add at least one curriculum item before publishing');
    const updated = await db.course.update({ where: { id: course.id }, data: { status: 'published' } });
    await audit(workspace.id, user.id, 'course.published', course.code, { items: count });
    return json({ course: updated });
  }
  if (a === 'courses' && b && c === 'enroll' && method === 'POST') {
    const { user } = await authenticate(req);
    const course = await db.course.findUnique({ where: { id: b } });
    if (!course) throw err(404, 'Course not found');
    if (course.status !== 'published') throw err(403, 'Course is not published yet');
    const enrollment = await db.enrollment.upsert({
      where: { courseId_userId: { courseId: course.id, userId: user.id } },
      create: { courseId: course.id, userId: user.id, role: 'student' }, update: {},
    });
    await audit(course.workspaceId, user.id, 'course.enrolled', course.code);
    return json({ enrollment }, 201);
  }
  if (a === 'courses' && b && c === 'sources' && !d && method === 'GET') {
    const { course } = await requireCourseAccess(req, b, 'viewer');
    const sources = await db.sourceFile.findMany({ where: { courseId: course.id }, orderBy: { createdAt: 'desc' } });
    return json({ sources });
  }
  if (a === 'courses' && b && c === 'sources' && method === 'POST') {
    const { user, workspace, course } = await requireCourseAccess(req, b, 'faculty');
    const { filename, mime = 'application/octet-stream', dataBase64 } = await bodyJson(req);
    if (!filename || !dataBase64) throw err(400, 'filename and dataBase64 are required');
    const data = Buffer.from(String(dataBase64), 'base64');
    if (data.length > 25 * 1024 * 1024) throw err(413, 'Source exceeds the 25 MB per-file limit');
    await assertQuota(workspace.id, 'storage', { incomingBytes: data.length });
    const key = makeStorageKey(workspace.slug, course.id, String(filename));
    const stored = await putObject(key, data);
    const source = await db.sourceFile.create({
      data: { workspaceId: workspace.id, courseId: course.id, filename: String(filename), mime: String(mime), sizeBytes: stored.sizeBytes, storageKey: key, storageKind: stored.kind, uploadedById: user.id },
    });
    await audit(workspace.id, user.id, 'source.uploaded', source.filename, { bytes: data.length, kind: stored.kind });
    return json({ source }, 201);
  }
  if (a === 'courses' && b && c === 'sources' && d && method === 'DELETE') {
    const { user, workspace, course } = await requireCourseAccess(req, b, 'faculty');
    const source = await db.sourceFile.findFirst({ where: { id: d, courseId: course.id } });
    if (!source) throw err(404, 'Source not found');
    await deleteObject(source.storageKey, source.storageKind as any).catch(() => {});
    await db.sourceFile.delete({ where: { id: source.id } });
    await audit(workspace.id, user.id, 'source.deleted', source.filename);
    return json({ ok: true });
  }
  if (a === 'courses' && b && c === 'sources' && d && method === 'GET') {
    const { course } = await requireCourseAccess(req, b, 'viewer');
    const source = await db.sourceFile.findFirst({ where: { id: d, courseId: course.id } });
    if (!source) throw err(404, 'Source not found');
    const data = await getObject(source.storageKey, source.storageKind as any);
    return new Response(new Uint8Array(data), {
      headers: { 'content-type': source.mime, 'content-length': String(data.length), 'content-disposition': `attachment; filename="${source.filename.replace(/"/g, '')}"` },
    });
  }

  /* ---------- billing / jobs / keys ---------- */
  if (a === 'billing' && b === 'redeem' && method === 'POST') {
    // Redeem a specific discount code → unlimited course creation for this workspace.
    const { user, viaApiKey } = await authenticate(req);
    if (viaApiKey) throw err(403, 'Redeem discount codes from a signed-in owner session.');
    const { workspaceSlug, code: rawCode } = await bodyJson(req);
    const slug = workspaceSlug || (await activeWorkspaceSlug());
    if (!slug) throw err(400, 'workspaceSlug is required');
    const { workspace } = await requireWorkspace(req, slug, 'owner');
    if (isLocalLicenseMode()) {
      let entitlement;
      try { entitlement = installCourseEntitlement(rawCode, localWorkspaceRoot()); }
      catch (e: any) { throw err(400, e?.message || 'This signed license is invalid.'); }
      await audit(workspace.id, user.id, 'billing.license_installed', entitlement.licenseId || '', { source: 'signed-license' });
      return json({
        ok: true, already: false,
        discount: { label: 'Signed course license', kind: UNLIMITED_COURSES, unlimitedCourses: entitlement.unlimitedCourses },
        workspace: await workspaceDetail(workspace.id),
      });
    }
    const code = normalizeDiscountCode(rawCode);
    if (!/^[A-Z0-9][A-Z0-9_-]{11,63}$/.test(code)) throw err(400, 'Enter a valid discount code (12–64 letters, numbers, hyphens or underscores).');
    let sub = await db.subscription.findUnique({ where: { workspaceId: workspace.id } });
    if (!sub) sub = await db.subscription.create({ data: { workspaceId: workspace.id, plan: 'free', status: 'active' } });

    const row = await db.discountCode.findUnique({ where: { code } });
    if (row) {
      const issue = discountRedemptionIssue(row, sub, { now: new Date() });
      if (issue) throw err(issue.status, issue.message);
      let already = false;
      await db.$transaction(async (tx: any) => {
        const currentRow = await tx.discountCode.findUnique({ where: { id: row.id } });
        const currentSub = await tx.subscription.findUnique({ where: { workspaceId: workspace.id } });
        const currentIssue = discountRedemptionIssue(currentRow, currentSub, { now: new Date() });
        if (currentIssue) throw err(currentIssue.status, currentIssue.message);
        already = Boolean(currentSub?.unlimitedCourses) && normalizeDiscountCode(currentSub?.discountCode) === code;
        if (already) return;

        const claimWhere: any = { id: row.id, active: true };
        if (currentRow.maxRedemptions != null) claimWhere.redemptions = { lt: Number(currentRow.maxRedemptions) };
        if (currentRow.expiresAt) claimWhere.expiresAt = { gte: new Date() };
        const claim = await tx.discountCode.updateMany({ where: claimWhere, data: { redemptions: { increment: 1 } } });
        if (claim.count !== 1) throw err(409, 'This discount code has expired or reached its redemption limit.');

        const grant = await tx.subscription.updateMany({
          where: { workspaceId: workspace.id, OR: [{ unlimitedCourses: false }, { unlimitedCourses: true, discountCode: '' }] },
          data: { unlimitedCourses: true, discountCode: code, discountRedeemedAt: new Date() },
        });
        if (grant.count !== 1) {
          const latest = await tx.subscription.findUnique({ where: { workspaceId: workspace.id } });
          if (latest?.unlimitedCourses && normalizeDiscountCode(latest.discountCode) === code) {
            await tx.discountCode.update({ where: { id: row.id }, data: { redemptions: { decrement: 1 } } });
            already = true;
            return;
          }
          throw err(409, 'Unlimited course creation is already active with another discount code.');
        }
      });
      if (!already) {
        await audit(workspace.id, user.id, 'billing.discount_redeemed', row.id, { kind: row.kind, label: row.label, source: 'discount-code' });
      }
      return json({
        ok: true, already,
        discount: { label: row.label, kind: UNLIMITED_COURSES, unlimitedCourses: true },
        workspace: await workspaceDetail(workspace.id),
      });
    }

    if (isEnvDiscountCode(code, process.env.UNLIMITED_COURSE_CODES)) {
      // SINGLE-USE: an env code is claimed exactly once by persisting it as a
      // maxRedemptions=1 DiscountCode row. The UNIQUE(code) constraint makes
      // the claim atomic — a second user/workspace redeeming the same string
      // hits the redemption limit instead of unlocking too. (This same route
      // runs in the macOS and Windows desktop builds and the web Studio.)
      const currentCode = normalizeDiscountCode(sub.discountCode || '');
      if (sub.unlimitedCourses && currentCode && currentCode !== code) {
        throw err(409, 'Unlimited course creation is already active with another discount code.');
      }
      let already = Boolean(sub.unlimitedCourses) && currentCode === code;
      if (!already) {
        try {
          await db.$transaction([
            db.discountCode.create({ data: envCodeClaim(code) }),
            db.subscription.update({
              where: { workspaceId: workspace.id },
              data: { unlimitedCourses: true, discountCode: code, discountRedeemedAt: new Date() },
            }),
          ]);
        } catch (e: any) {
          if (e?.code === 'P2002') {
            const latest = await db.subscription.findUnique({ where: { workspaceId: workspace.id } });
            if (latest?.unlimitedCourses && normalizeDiscountCode(latest.discountCode) === code) {
              already = true;
            } else {
              // Code row already exists: claimed by another workspace (or a
              // pre-existing DB code) — enforce its redemption limit.
              const claimed = await db.discountCode.findUnique({ where: { code } });
              const issue = claimed ? discountRedemptionIssue(claimed, latest || sub, { now: new Date() }) : null;
              throw err(issue?.status ?? 409, issue?.message ?? 'This discount code has already been redeemed.');
            }
          }
          else throw e;
        }
        if (!already) await audit(workspace.id, user.id, 'billing.discount_redeemed', 'env-code', { kind: UNLIMITED_COURSES, source: 'env' });
      }
      return json({
        ok: true, already,
        discount: { label: 'Unlimited courses', kind: UNLIMITED_COURSES, unlimitedCourses: true },
        workspace: await workspaceDetail(workspace.id),
      });
    }

    throw err(400, 'That discount code is not valid.');
  }
  if (a === 'billing' && b === 'checkout' && method === 'POST') {
    throw err(410, 'Additional course access is arranged by contacting auqib92@gmail.com.');
  }
  if (a === 'api-keys' && b && method === 'DELETE') {
    const { user, viaApiKey } = await authenticate(req);
    if (viaApiKey) throw err(403, 'API keys cannot manage keys — use a logged-in session');
    const key = await db.apiKey.findUnique({ where: { id: b } });
    if (!key) throw err(404, 'API key not found');
    const m = await db.membership.findUnique({ where: { userId_workspaceId: { userId: user.id, workspaceId: key.workspaceId } } });
    if (!m || !['owner', 'admin'].includes(m.role)) throw err(403, 'Requires workspace admin');
    await db.apiKey.update({ where: { id: b }, data: { revokedAt: new Date() } });
    await audit(key.workspaceId, user.id, 'apikey.revoked', b);
    return json({ ok: true });
  }
  if (a === 'jobs' && !b && method === 'POST') {
    const { user } = await authenticate(req);
    const { courseId, workflow = 'build-week', runner = 'claude-code', workspaceSlug, dryRun = false, itemId, unitTitle, lectureTitle } = await bodyJson(req);
    let workspaceId = '';
    if (courseId) {
      const course = await db.course.findUnique({ where: { id: String(courseId) } });
      if (!course) throw err(404, 'Course not found');
      workspaceId = course.workspaceId;
      const { workspace } = await requireCourseAccess(req, course.id, 'faculty');
      workspaceId = workspace.id;
    } else if (workspaceSlug) {
      workspaceId = (await requireWorkspace(req, String(workspaceSlug), 'faculty')).workspace.id;
    } else throw err(400, 'courseId or workspaceSlug is required');
    await assertQuota(workspaceId, 'job');
    // Optional generation scope: one lecture item, or every lecture under a unit.
    const scope: Record<string, unknown> = {};
    let scopedLecture = lectureTitle ? String(lectureTitle) : '';
    let scopedUnitLectures: string[] = [];
    if (courseId && (itemId || unitTitle)) {
      const items = await db.curriculumItem.findMany({ where: { courseId: String(courseId) }, orderBy: { position: 'asc' } });
      if (itemId) {
        const item = items.find((i: any) => i.id === String(itemId));
        if (!item) throw err(404, 'Curriculum item not found in this course');
        scope.itemId = item.id;
        scopedLecture = item.title;
        const unitIdx = items.slice(0, items.indexOf(item)).reverse().findIndex((i: any) => i.kind === 'unit');
        if (unitIdx >= 0) scope.unitTitle = items[items.indexOf(item) - unitIdx - 1]?.title || '';
      }
      if (unitTitle) {
        const unit = items.find((i: any) => i.kind === 'unit' && i.title === String(unitTitle));
        if (!unit) throw err(404, 'Unit not found in this course');
        scope.unitTitle = unit.title;
        const start = items.indexOf(unit);
        scopedUnitLectures = [];
        for (const it of items.slice(start + 1)) {
          if (it.kind === 'unit') break;
          scopedUnitLectures.push(it.title);
        }
        if (!scopedLecture && scopedUnitLectures[0]) scopedLecture = scopedUnitLectures[0];
      }
    }
    const job = await db.jobRun.create({ data: { workspaceId, courseId: courseId || null, workflow: String(workflow), runner: String(runner), createdById: user.id, dispatchMeta: JSON.stringify({ scope }) } });
    await audit(workspaceId, user.id, 'job.queued', job.id, { workflow: String(workflow) });

    // Execution dispatch: hand the job to the local execution daemon
    // (server/ on the faculty workstation) when EXECUTION_DAEMON_URL is set.
    // The daemon calls back POST /jobs/:id/callback with the outcome.
    const daemonUrl = process.env.EXECUTION_DAEMON_URL;
    const secret = process.env.EXECUTION_SECRET || '';
    let dispatch: any = { plane: 'local-execution', workflow: String(workflow), note: 'Queued. Start the AcadEng daemon with EXECUTION_DAEMON_URL configured on this tier to auto-dispatch.' };
    if (daemonUrl && secret) {
      const courseRow = courseId ? await db.course.findUnique({ where: { id: String(courseId) } }) : null;
      // Callback must be reachable FROM the daemon: on the host both tiers
      // share loopback, but in compose the daemon container reaching
      // 127.0.0.1:4310 would hit itself. SAAS_CALLBACK_URL (e.g.
      // http://web:4310 in compose) overrides the browser-facing origin.
      const origin = process.env.SAAS_CALLBACK_URL || process.env.NEXT_PUBLIC_APP_URL || new URL(req.url).origin;
      try {
        const res = await fetch(`${daemonUrl.replace(/\/$/, '')}/api/dispatch`, {
          method: 'POST',
          headers: { 'content-type': 'application/json', 'x-execution-secret': secret },
          signal: AbortSignal.timeout(5000),
          body: JSON.stringify({
            courseCode: courseRow?.code || 'CS502', workflow: String(workflow), runner: String(runner),
            ...(scopedLecture ? { lecture: scopedLecture } : {}),
            options: { unitTitle: String(scope.unitTitle || ''), unitLectures: scopedUnitLectures },
            dryRun: Boolean(dryRun),
            callbackUrl: `${origin}/api/v1/jobs/${job.id}/callback`,
          }),
        });
        const ack = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(ack.error || `daemon ${res.status}`);
        const updated = await db.jobRun.update({
          where: { id: job.id },
          data: { status: ack.dryRun ? 'done' : 'dispatched', dispatchMeta: JSON.stringify({ scope, daemonJobId: ack.jobId, dryRun: Boolean(ack.dryRun) }).slice(0, 1000) },
        });
        dispatch = { plane: 'local-execution', dispatched: true, daemonJobId: ack.jobId, dryRun: Boolean(ack.dryRun), status: updated.status };
        await audit(workspaceId, user.id, 'job.dispatched', job.id, { daemonJobId: ack.jobId, dryRun: Boolean(ack.dryRun) });
        return json({ job: updated, dispatch }, 201);
      } catch (e: any) {
        dispatch = { plane: 'local-execution', dispatched: false, error: String(e?.message || e).slice(0, 300) };
        await db.jobRun.update({ where: { id: job.id }, data: { dispatchMeta: JSON.stringify(dispatch).slice(0, 1000) } }).catch(() => {});
        await audit(workspaceId, user.id, 'job.dispatch_failed', job.id, { error: dispatch.error });
      }
    }
    return json({ job, dispatch }, 201);
  }
  if (a === 'jobs' && !b && method === 'GET') {
    const { user } = await authenticate(req);
    const memberships = await db.membership.findMany({ where: { userId: user.id }, select: { workspaceId: true } });
    const jobs = await db.jobRun.findMany({ where: { workspaceId: { in: memberships.map((m) => m.workspaceId) } }, orderBy: { createdAt: 'desc' }, take: 50 });
    return json({ jobs });
  }

  /* ---------- execution callback + metrics ---------- */
  if (a === 'jobs' && b && c === 'callback' && method === 'POST') {
    const secret = process.env.EXECUTION_SECRET || '';
    if (!secret || !constantTimeEqual(req.headers.get('x-execution-secret') || '', secret)) throw err(401, 'Invalid execution secret');
    const job = await db.jobRun.findUnique({ where: { id: b } });
    if (!job) throw err(404, 'Job not found');
    const { status, exitCode } = await bodyJson(req);
    const nextStatus = status === 'done' || status === 'failed' ? status : 'running';
    let priorMeta: any = {};
    try { priorMeta = JSON.parse(job.dispatchMeta || '{}'); } catch { /* ignore */ }
    const updated = await db.jobRun.update({ where: { id: b }, data: { status: nextStatus, dispatchMeta: JSON.stringify({ ...priorMeta, daemonExitCode: exitCode ?? null, callbackAt: new Date().toISOString() }).slice(0, 1000) } });
    await audit(job.workspaceId, job.createdById, `job.${nextStatus}`, job.id, { exitCode: exitCode ?? null });
    // Mark scoped curriculum ready so the Dashboard progress reflects reality.
    if (nextStatus === 'done' && job.courseId) {
      const scope = priorMeta.scope || {};
      const readyIds: string[] = [];
      if (scope.itemId) readyIds.push(String(scope.itemId));
      if (scope.unitTitle) {
        const items = await db.curriculumItem.findMany({ where: { courseId: job.courseId }, orderBy: { position: 'asc' } });
        const unitIdx = items.findIndex((i: any) => i.kind === 'unit' && i.title === scope.unitTitle);
        if (unitIdx >= 0) {
          for (const it of items.slice(unitIdx + 1)) {
            if (it.kind === 'unit') break;
            readyIds.push(it.id);
          }
        }
      }
      if (readyIds.length) {
        await db.curriculumItem.updateMany({ where: { id: { in: readyIds } }, data: { status: 'ready' } });
        await audit(job.workspaceId, job.createdById, 'item.ready', readyIds.join(','), { jobId: job.id, count: readyIds.length });
      }
    }
    return json({ job: updated });
  }
  if (a === 'metrics' && method === 'GET') {
    const metricsToken = process.env.METRICS_TOKEN || '';
    const suppliedToken = (req.headers.get('authorization') || '').replace(/^Bearer\s+/i, '');
    if (!metricsToken || !constantTimeEqual(suppliedToken, metricsToken)) throw err(404, 'Not found');
    const [users, workspaces, courses, jobsTotal, sources, storageAgg] = await Promise.all([
      db.user.count(), db.workspace.count(), db.course.count(), db.jobRun.count(),
      db.sourceFile.count(), db.sourceFile.aggregate({ _sum: { sizeBytes: true } }),
    ]);
    const byStatus = await db.jobRun.groupBy({ by: ['status'], _count: true });
    const lines = [
      '# HELP academic_engine_users Total registered users',
      '# TYPE academic_engine_users gauge',
      `academic_engine_users ${users}`,
      '# HELP academic_engine_workspaces Total workspaces',
      '# TYPE academic_engine_workspaces gauge',
      `academic_engine_workspaces ${workspaces}`,
      '# HELP academic_engine_courses Total courses',
      '# TYPE academic_engine_courses gauge',
      `academic_engine_courses ${courses}`,
      '# HELP academic_engine_jobs_total Total generation jobs',
      '# TYPE academic_engine_jobs_total counter',
      `academic_engine_jobs_total ${jobsTotal}`,
      ...byStatus.map((s: any) => `academic_engine_jobs_by_status{status="${s.status}"} ${s._count}`),
      '# HELP academic_engine_sources_total Uploaded source files',
      '# TYPE academic_engine_sources_total gauge',
      `academic_engine_sources_total ${sources}`,
      '# HELP academic_engine_storage_bytes_total Stored source bytes',
      '# TYPE academic_engine_storage_bytes_total gauge',
      `academic_engine_storage_bytes_total ${storageAgg._sum.sizeBytes ?? 0}`,
      '# HELP academic_engine_up Always 1 when this scrape succeeds',
      '# TYPE academic_engine_up gauge',
      'academic_engine_up 1',
    ];
    return new Response(lines.join('\n') + '\n', { headers: { 'content-type': 'text/plain; version=0.0.4' } });
  }

  throw err(404, `No SaaS route for ${method} /api/v1/${segments.join('/')}`);
}

export async function GET(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) { return route(req, ctx); }
export async function POST(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) { return route(req, ctx); }
export async function PATCH(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) { return route(req, ctx); }
export async function PUT(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) { return route(req, ctx); }
export async function DELETE(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) { return route(req, ctx); }

async function route(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  try {
    const { path } = await ctx.params;
    return await handle(req, path);
  } catch (e: any) {
    const status = e?.status || 500;
    if (status >= 500) console.error('[saas]', e);
    return json({ error: status >= 500 ? 'Internal server error' : (e?.message || 'Request failed') }, status);
  }
}
