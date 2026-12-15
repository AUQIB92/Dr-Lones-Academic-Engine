/**
 * Single-plan SaaS pricing (pure logic, unit-tested).
 *
 * There are no subscription tiers. Every workspace is on the one Free plan:
 *   - 1 course included free
 *   - every additional course costs COURSE_PRICE_USD ($10), one-time,
 *     purchased as a "paid course" credit on the subscription
 * Course limit = FREE_INCLUDED_COURSES + paidCourses.
 * Legacy plan ids ('pro' | 'team') collapse to 'free' via getPlan().
 * Other limits are generous local-first guardrails, not tier differentiators.
 */
export const FREE_INCLUDED_COURSES = 1;
export const COURSE_PRICE_USD = 10;

export const PLANS = {
  free: {
    id: 'free', name: 'Free', priceMonthlyUsd: 0,
    coursePriceUsd: COURSE_PRICE_USD, includedCourses: FREE_INCLUDED_COURSES,
    maxCourses: FREE_INCLUDED_COURSES, // included courses; +1 per paid course credit
    maxWorkspacesPerUser: 1, maxSeats: 25,
    jobsPerMonth: 5000, storageMb: 10000,
    blurb: '1 free course included. Every extra course is $10, one-time — or redeem a discount code for unlimited courses.',
  },
};

export function getPlan(planId) {
  void planId; // legacy 'pro'/'team' rows collapse to the single free plan
  return PLANS.free;
}

/** Total courses a workspace may create: 1 free + paid course credits, or unlimited with a redeemed discount code. */
export function courseLimitFor(paidCourses = 0, unlimitedCourses = false) {
  if (unlimitedCourses) return Infinity;
  return FREE_INCLUDED_COURSES + Math.max(0, Math.trunc(Number(paidCourses) || 0));
}

export function usageSummary(planId, usage) {
  void planId;
  const paidCourses = Math.max(0, Math.trunc(Number(usage.paidCourses) || 0));
  const unlimitedCourses = Boolean(usage.unlimitedCourses);
  const limit = courseLimitFor(paidCourses, unlimitedCourses);
  const pct = (used, max) => (!Number.isFinite(max) || !max ? 0 : Math.min(100, Math.round((used / max) * 100)));
  return {
    plan: 'free',
    paidCourses,
    unlimitedCourses,
    includedCourses: FREE_INCLUDED_COURSES,
    coursePriceUsd: COURSE_PRICE_USD,
    courseLimit: limit,
    courses: { used: usage.courses, max: limit, pct: pct(usage.courses, limit) },
    seats: { used: usage.seats, max: PLANS.free.maxSeats, pct: pct(usage.seats, PLANS.free.maxSeats) },
    jobsThisMonth: { used: usage.jobsThisMonth, max: PLANS.free.jobsPerMonth, pct: pct(usage.jobsThisMonth, PLANS.free.jobsPerMonth) },
    storageMb: { used: Math.round(((usage.storageBytes || 0) / (1024 * 1024)) * 10) / 10, max: PLANS.free.storageMb, pct: pct((usage.storageBytes || 0) / (1024 * 1024), PLANS.free.storageMb) },
  };
}

/** Returns null when allowed, or a human-readable quota error string. */
export function quotaError(planId, kind, usage) {
  void planId;
  const plan = PLANS.free;
  switch (kind) {
    case 'course': {
      if (usage.unlimitedCourses) return null;
      const paidCourses = Math.max(0, Math.trunc(Number(usage.paidCourses) || 0));
      const limit = courseLimitFor(paidCourses);
      return usage.courses < limit ? null
        : `Free plan includes 1 course (you have ${paidCourses} paid course(s), limit ${limit}). Buy the next course for $${COURSE_PRICE_USD} to create another, or redeem a discount code for unlimited courses.`;
    }
    case 'seat':
      return usage.seats < plan.maxSeats ? null
        : `Seat limit reached (${plan.maxSeats}). Remove a member to invite another.`;
    case 'job':
      return usage.jobsThisMonth < plan.jobsPerMonth ? null
        : `Monthly generation-job limit reached (${plan.jobsPerMonth}). Jobs reset next month.`;
    case 'storage': {
      const usedMb = (usage.storageBytes || 0) / (1024 * 1024);
      return usedMb + (usage.incomingBytes || 0) / (1024 * 1024) <= plan.storageMb ? null
        : `Storage limit is ${plan.storageMb} MB. Delete some sources to free space.`;
    }
    case 'workspace':
      return usage.workspaces < plan.maxWorkspacesPerUser ? null
        : `One workspace per account. Your AcadEng local workspace is already set up.`;
    default:
      return null;
  }
}
