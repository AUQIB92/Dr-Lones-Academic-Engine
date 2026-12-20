import fs from 'node:fs';
import path from 'node:path';

/**
 * Next-side mirror of server/license.js for the local no-login workspace.
 * Tracks the free single-course limit and discount/paid unlocks in
 * <workspace>/.studio/license.json.
 */
export const BASE_FREE_COURSES = 1;
const CODE_RE = /^[A-Za-z0-9][A-Za-z0-9_-]{1,11}$/;

// Owner-revoked codes (mirror of discount-codes.mjs): entitlements carrying
// one no longer grant unlimited courses (1 free, then 10 USD per course).
const REVOKED_DISCOUNT_CODES = new Set(['FACULTY-UNLIMITED']);
const normalizeDiscount = (raw) => String(raw ?? '').trim().toUpperCase().replace(/\s+/g, '-').replace(/-+/g, '-');

export function localWorkspaceRoot() {
  const candidates = [process.env.REPO_ROOT, path.resolve(process.cwd(), '..', '..'), path.resolve(process.cwd(), '..')].filter(Boolean);
  return candidates.find((c) => fs.existsSync(path.join(c, 'syllabi')) || fs.existsSync(path.join(c, 'Slides'))) || candidates[0] || process.cwd();
}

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

function licensePath(root) { return path.join(root, '.studio', 'license.json'); }

export function getLocalLicense(root = localWorkspaceRoot()) {
  try { return normalize(JSON.parse(fs.readFileSync(licensePath(root), 'utf8'))); }
  catch { return normalize(); }
}

export function writeLocalLicense(patch = {}, root = localWorkspaceRoot()) {
  const next = normalize({ ...getLocalLicense(root), ...patch, updatedAt: new Date().toISOString() });
  fs.mkdirSync(path.join(root, '.studio'), { recursive: true });
  fs.writeFileSync(licensePath(root), JSON.stringify(next, null, 2) + '\n', 'utf8');
  return next;
}

export function addLocalPaidCourse(root = localWorkspaceRoot()) {
  const cur = getLocalLicense(root);
  return writeLocalLicense({ extraCourses: cur.extraCourses + 1 }, root);
}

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
  return `${head} Delete an active course to free the slot, add an extra course for $10, or unlock unlimited courses with a discount code — Settings → Workspace & Billing.`;
}
