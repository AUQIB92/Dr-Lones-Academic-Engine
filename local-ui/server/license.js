import fs from 'node:fs/promises';
import path from 'node:path';

/**
 * Local workspace license (no login/account required).
 * Free plan: 1 active course. Extra course credits (`extraCourses`) or a
 * redeemed discount code (`unlimitedCourses`) raise the local limit.
 * Stored at <workspace>/.studio/license.json and synced by the Billing UI.
 */
const LICENSE_REL = path.join('.studio', 'license.json');
export const BASE_FREE_COURSES = 1;
const CODE_RE = /^[A-Za-z0-9][A-Za-z0-9_-]{1,11}$/;

// Owner-revoked codes (mirror of web discount-codes.mjs): entitlements
// carrying one no longer grant unlimited courses (1 free, then 10 USD each).
const REVOKED_DISCOUNT_CODES = new Set(['FACULTY-UNLIMITED']);
const normalizeDiscount = (raw) => String(raw ?? '').trim().toUpperCase().replace(/\s+/g, '-').replace(/-+/g, '-');

function normalize(v = {}) {
  const discountCode = String(v.discountCode || '');
  const revoked = REVOKED_DISCOUNT_CODES.has(normalizeDiscount(discountCode));
  return {
    unlimitedCourses: revoked ? false : Boolean(v.unlimitedCourses),
    extraCourses: Math.max(0, Math.trunc(Number(v.extraCourses) || 0)),
    discountCode: revoked ? '' : discountCode,
    redeemedAt: v.redeemedAt || null,
    updatedAt: v.updatedAt || null,
  };
}

export async function getLocalLicense(repoRoot) {
  try { return normalize(JSON.parse(await fs.readFile(path.join(repoRoot, LICENSE_REL), 'utf8'))); }
  catch { return normalize(); }
}

export async function writeLocalLicense(repoRoot, patch = {}) {
  const cur = await getLocalLicense(repoRoot);
  const next = normalize({ ...cur, ...patch, updatedAt: new Date().toISOString() });
  await fs.mkdir(path.join(repoRoot, '.studio'), { recursive: true });
  await fs.writeFile(path.join(repoRoot, LICENSE_REL), JSON.stringify(next, null, 2) + '\n', 'utf8');
  return next;
}

export function courseLimitFromLicense(lic) {
  return lic.unlimitedCourses ? Infinity : BASE_FREE_COURSES + lic.extraCourses;
}

export async function localCourseLimit(repoRoot) {
  return courseLimitFromLicense(await getLocalLicense(repoRoot));
}

async function readDirSafe(abs) {
  try { return await fs.readdir(abs, { withFileTypes: true }); } catch { return []; }
}

/** Same course discovery rules as listCourses() in server/courses.js. */
export async function localCourseCodes(repoRoot) {
  const codes = new Set();
  for (const e of await readDirSafe(path.join(repoRoot, 'syllabi'))) {
    if (!e.isFile() || !e.name.endsWith('.md')) continue;
    const code = e.name.replace(/\.md$/, '');
    if (/Lab_Syllabus/i.test(code) || code.includes('_v')) continue;
    if (/schedule$/i.test(code) || !CODE_RE.test(code)) continue;
    codes.add(code.toUpperCase());
  }
  for (const e of await readDirSafe(path.join(repoRoot, 'master_supporting_docs'))) {
    if (e.isDirectory() && CODE_RE.test(e.name)) codes.add(e.name.toUpperCase());
  }
  return codes;
}

export async function localCourseCount(repoRoot) {
  return (await localCourseCodes(repoRoot)).size;
}

export function licenseQuotaIssue(lic, { count = 0, code = '', existingCodes = new Set() } = {}) {
  if (lic.unlimitedCourses) return null;
  const wanted = String(code || '').toUpperCase();
  // Re-scaffolding / importing the same course code does not consume a new slot.
  if (wanted && existingCodes.has(wanted)) return null;
  const limit = courseLimitFromLicense(lic);
  if (count < limit) return null;
  return freeCourseLimitMessage({ count, limit });
}

export async function localCourseQuotaIssue(repoRoot, code = '') {
  const lic = await getLocalLicense(repoRoot);
  const codes = await localCourseCodes(repoRoot);
  return licenseQuotaIssue(lic, { count: codes.size, code, existingCodes: codes });
}

export function licenseInfo(lic, count = 0) {
  const limit = courseLimitFromLicense(lic);
  return {
    freeCourses: BASE_FREE_COURSES,
    extraCourses: lic.extraCourses,
    unlimitedCourses: lic.unlimitedCourses,
    discountCode: lic.discountCode,
    limit: Number.isFinite(limit) ? limit : null,
    count,
    remaining: lic.unlimitedCourses ? null : Math.max(0, limit - count),
    canCreateCourse: lic.unlimitedCourses || count < limit,
    updatedAt: lic.updatedAt,
  };
}

export async function getLocalLicenseInfo(repoRoot) {
  return licenseInfo(await getLocalLicense(repoRoot), await localCourseCount(repoRoot));
}

export function freeCourseLimitMessage({ count, limit }) {
  const head = limit === 1
    ? `Free plan includes 1 course — you already have ${count} active course${count === 1 ? '' : 's'}.`
    : `Your plan allows ${limit} active courses — you already have ${count}.`;
  return `${head} Delete an active course to free the slot, add an extra course for $10, or unlock unlimited courses with a discount code — Settings → Workspace & Billing.`;
}
