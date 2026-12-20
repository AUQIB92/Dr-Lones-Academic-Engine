import fs from 'node:fs';
import path from 'node:path';
import { emptyCourseEntitlement, getCourseInstallationId, installCourseEntitlement, readInstalledCourseEntitlement } from '../../../shared/course-entitlement.mjs';
import { isRevokedDiscountCode } from './discount-codes.mjs';

/**
 * Next-side mirror of server/license.js for the local no-login workspace.
 * Verifies signed course entitlements in <workspace>/.studio/license.json.
 */
export const BASE_FREE_COURSES = 1;
const CODE_RE = /^[A-Za-z0-9][A-Za-z0-9_-]{1,11}$/;

/** Local license files are only an entitlement source for local/dev installs. */
export function isLocalLicenseMode() {
  return process.env.LOCAL_AUTH_FALLBACK === '1' || process.env.NODE_ENV !== 'production';
}

export function localWorkspaceRoot() {
  const candidates = [process.env.REPO_ROOT, path.resolve(process.cwd(), '..', '..'), path.resolve(process.cwd(), '..')].filter(Boolean);
  return candidates.find((c) => fs.existsSync(path.join(c, 'syllabi')) || fs.existsSync(path.join(c, 'Slides'))) || candidates[0] || process.cwd();
}

export function getLocalLicense(root = localWorkspaceRoot()) {
  const installationId = getCourseInstallationId(root);
  const lic = readInstalledCourseEntitlement(root) || emptyCourseEntitlement(installationId);
  // Owner-revoked codes (see discount-codes.mjs) no longer grant unlimited
  // courses, even if an older signed entitlement still carries them.
  if (lic.discountCode && isRevokedDiscountCode(lic.discountCode)) {
    return { ...lic, unlimitedCourses: false, discountCode: '' };
  }
  return lic;
}

export { getCourseInstallationId, installCourseEntitlement };

export function courseLimitFromLicense(license) {
  return license.unlimitedCourses ? Infinity : BASE_FREE_COURSES + license.extraCourses;
}

export function localCourseLimit(license = getLocalLicense()) {
  return courseLimitFromLicense(license);
}

/** Same course discovery rules as server/courses.js listCourses(). */
export function localCourseCodes(root = localWorkspaceRoot()) {
  const codes = new Set();
  try {
    for (const e of fs.readdirSync(path.join(root, 'syllabi'), { withFileTypes: true })) {
      if (!e.isFile() || !e.name.endsWith('.md')) continue;
      const code = e.name.replace(/\.md$/, '');
      if (/Lab_Syllabus/i.test(code) || code.includes('_v')) continue;
      if (/schedule$/i.test(code) || !CODE_RE.test(code)) continue;
      codes.add(code.toUpperCase());
    }
  } catch { /* no syllabi dir */ }
  try {
    for (const e of fs.readdirSync(path.join(root, 'master_supporting_docs'), { withFileTypes: true })) {
      if (e.isDirectory() && CODE_RE.test(e.name)) codes.add(e.name.toUpperCase());
    }
  } catch { /* optional */ }
  return codes;
}

export function localCourseCount(root = localWorkspaceRoot()) {
  return localCourseCodes(root).size;
}

export function licenseQuotaIssue(license, { count = 0, code = '', existingCodes = new Set() } = {}) {
  if (license.unlimitedCourses) return null;
  const wanted = String(code || '').toUpperCase();
  if (wanted && existingCodes.has(wanted)) return null;
  const limit = courseLimitFromLicense(license);
  if (count < limit) return null;
  return freeCourseLimitMessage({ count, limit });
}

export function localCourseQuotaIssue(root = localWorkspaceRoot(), code = '') {
  const lic = getLocalLicense(root);
  const codes = localCourseCodes(root);
  return licenseQuotaIssue(lic, { count: codes.size, code, existingCodes: codes });
}

export function freeCourseLimitMessage({ count, limit }) {
  const head = limit === 1
    ? `Free plan includes 1 course — you already have ${count} active course${count === 1 ? '' : 's'}.`
    : `Your plan allows ${limit} active courses — you already have ${count}.`;
  return `${head} Delete an active course to reuse the included slot, or add an extra course for $10 in Settings → Workspace & Billing.`;
}
