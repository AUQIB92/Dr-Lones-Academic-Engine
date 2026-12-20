/**
 * Discount-code logic (pure, unit-tested).
 *
 * A redeemed code of kind `unlimited_courses` sets
 * Subscription.unlimitedCourses = true, which removes the per-workspace
 * course limit (instructors can create as many courses as they need).
 * Codes come from the DiscountCode table or UNLIMITED_COURSE_CODES env var.
 *
 * SINGLE-USE RULE (both desktop builds ship this same code): an env code is
 * NOT a shared master key. On first redemption the caller persists it as a
 * DiscountCode row capped at ONE redemption (see envCodeClaim), so the same
 * string cannot unlock a second workspace/user in the same database. Issue
 * a unique env code per recipient. (In a per-install local DB the claim is
 * per install; in a shared/SaaS DB it is global.)
 */
export const UNLIMITED_COURSES = 'unlimited_courses';
export const ENV_CODE_MAX_REDEMPTIONS = 1;

/**
 * Owner-revoked codes (2026-12-20): FACULTY-UNLIMITED was a shared master
 * code shipped in demos/docs; the owner revoked it in favor of the standard
 * pricing (1 course free, $10 per additional course). Revoked codes can
 * never redeem again, and already-redeemed local entitlements carrying them
 * are downgraded at read time (see local-license.mjs / server/license.js).
 */
export const REVOKED_DISCOUNT_CODES = new Set(['FACULTY-UNLIMITED']);

export function isRevokedDiscountCode(code) {
  return REVOKED_DISCOUNT_CODES.has(normalizeDiscountCode(code || ''));
}

/** DiscountCode row that atomically claims an env code's single redemption. */
export function envCodeClaim(code) {
  return {
    code: normalizeDiscountCode(code),
    label: 'Unlimited courses (env code)',
    kind: UNLIMITED_COURSES,
    active: true,
    maxRedemptions: ENV_CODE_MAX_REDEMPTIONS,
    redemptions: 1,
  };
}

export function normalizeDiscountCode(raw) {
  return String(raw ?? '').trim().toUpperCase().replace(/\s+/g, '-').replace(/-+/g, '-').slice(0, 64);
}

/** Parse UNLIMITED_COURSE_CODES ("CODE1,CODE2;code3") into normalized codes. */
export function parseEnvDiscountCodes(raw) {
  return [...new Set(String(raw ?? '').split(/[\s,;]+/).map(normalizeDiscountCode).filter(Boolean))].filter((c) => !REVOKED_DISCOUNT_CODES.has(c));
}

export function isEnvDiscountCode(code, envValue) {
  const norm = normalizeDiscountCode(code);
  if (!norm) return false;
  return parseEnvDiscountCodes(envValue).includes(norm);
}

/**
 * Validate redeeming `row` (a DiscountCode record) for a subscription.
 * Returns null when allowed, or { status, message } describing the problem.
 * Redeeming the same code twice is allowed (idempotent, handled by caller).
 */
export function discountRedemptionIssue(row, subscription, { now = new Date() } = {}) {
  if (row && isRevokedDiscountCode(row.code)) return { status: 400, message: 'That discount code has been revoked.' };
  if (!row || row.active === false) return { status: 400, message: 'That discount code is not valid or is no longer active.' };
  if (row.kind && row.kind !== UNLIMITED_COURSES) return { status: 400, message: 'That discount code cannot be applied to courses.' };
  if (row.expiresAt && new Date(row.expiresAt).getTime() < new Date(now).getTime()) {
    return { status: 400, message: 'This discount code has expired.' };
  }
  const activeCode = normalizeDiscountCode(subscription?.discountCode || '');
  if (subscription?.unlimitedCourses && activeCode && activeCode !== row.code) {
    return { status: 409, message: 'Unlimited course creation is already active with another discount code.' };
  }
  if (activeCode === row.code && subscription?.unlimitedCourses) return null;
  if (row.maxRedemptions != null && Number(row.redemptions || 0) >= Number(row.maxRedemptions)) {
    return { status: 409, message: 'This discount code has reached its redemption limit.' };
  }
  return null;
}
