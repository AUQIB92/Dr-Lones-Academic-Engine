import { emptyCourseEntitlement, getCourseInstallationId, readInstalledCourseEntitlement } from '../shared/course-entitlement.mjs';
import fs from 'node:fs/promises';
import path from 'node:path';

/**
 * Local workspace license (no login/account required).
 * Free plan: 1 active course. Extra course credits (`extraCourses`) or a
 * signed course entitlement. The public key is embedded; the signing key is
 * kept by the issuer and never ships with the app.
 */
export const BASE_FREE_COURSES = 1;
const CODE_RE = /^[A-Za-z0-9][A-Za-z0-9_-]{1,11}$/;

// Owner-revoked discount codes (mirror of web discount-codes.mjs): an
// entitlement carrying one no longer grants unlimited courses.
const REVOKED_DISCOUNT_CODES = new Set(['FACULTY-UNLIMITED']);
const normalizeCode = (raw) => String(raw ?? '').trim().toUpperCase().replace(/\s+/g, '-').replace(/-+/g, '-');

export async function getLocalLicense(repoRoot) {
  const installationId = getCourseInstallationId(repoRoot);
  const lic = readInstalledCourseEntitlement(repoRoot) || emptyCourseEntitlement(installationId);
  if (lic.discountCode && REVOKED_DISCOUNT_CODES.has(normalizeCode(lic.discountCode))) {
    return { ...lic, unlimitedCourses: false, discountCode: '' };
  }
  return lic;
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
    discountCode: '',
    discountCodeApplied: Boolean(lic.discountCodeApplied),
    limit: Number.isFinite(limit) ? limit : null,
    count,
    remaining: lic.unlimitedCourses ? null : Math.max(0, limit - count),
    canCreateCourse: lic.unlimitedCourses || count < limit,
    updatedAt: lic.updatedAt,
    installationId: lic.installationId,
    entitlementVerified: lic.verified,
    expiresAt: lic.expiresAt,
  };
}

export async function getLocalLicenseInfo(repoRoot) {
  return licenseInfo(await getLocalLicense(repoRoot), await localCourseCount(repoRoot));
}

export function freeCourseLimitMessage({ count, limit }) {
  const head = limit === 1
    ? `Free plan includes 1 course — you already have ${count} active course${count === 1 ? '' : 's'}.`
    : `Your plan allows ${limit} active courses — you already have ${count}.`;
  return `${head} Delete an active course to reuse the included slot, or add an extra course for $10 in Settings → Workspace & Billing.`;
}
