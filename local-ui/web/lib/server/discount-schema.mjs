/**
 * Runtime-safe additive schema upgrade for the discount-code feature.
 * Fresh databases get the models from prisma db push / migrate; existing
 * SQLite databases (packaged desktop app updates, dev DBs) are upgraded in
 * place on the first /api/v1 request so user data is never wiped.
 */
export async function ensureDiscountSchema(db) {
  const pg = /^postgres/i.test(process.env.DATABASE_URL || '');
  const statements = pg
    ? [
      `ALTER TABLE "Subscription" ADD COLUMN IF NOT EXISTS "unlimitedCourses" BOOLEAN NOT NULL DEFAULT false`,
      `ALTER TABLE "Subscription" ADD COLUMN IF NOT EXISTS "discountCode" TEXT NOT NULL DEFAULT ''`,
      `ALTER TABLE "Subscription" ADD COLUMN IF NOT EXISTS "discountRedeemedAt" TIMESTAMP(3)`,
      `CREATE TABLE IF NOT EXISTS "DiscountCode" (
        "id" TEXT NOT NULL PRIMARY KEY,
        "code" TEXT NOT NULL,
        "label" TEXT NOT NULL DEFAULT '',
        "kind" TEXT NOT NULL DEFAULT 'unlimited_courses',
        "active" BOOLEAN NOT NULL DEFAULT true,
        "maxRedemptions" INTEGER,
        "redemptions" INTEGER NOT NULL DEFAULT 0,
        "expiresAt" TIMESTAMP(3),
        "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
        "updatedAt" TIMESTAMP(3) NOT NULL
      )`,
      `CREATE UNIQUE INDEX IF NOT EXISTS "DiscountCode_code_key" ON "DiscountCode"("code")`,
      `CREATE TABLE IF NOT EXISTS "BillingEvent" (
        "id" TEXT NOT NULL PRIMARY KEY,
        "workspaceId" TEXT NOT NULL,
        "receivedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP
      )`,
    ]
    : [
      `ALTER TABLE "Subscription" ADD COLUMN "unlimitedCourses" BOOLEAN NOT NULL DEFAULT 0`,
      `ALTER TABLE "Subscription" ADD COLUMN "discountCode" TEXT NOT NULL DEFAULT ''`,
      `ALTER TABLE "Subscription" ADD COLUMN "discountRedeemedAt" DATETIME`,
      `CREATE TABLE IF NOT EXISTS "DiscountCode" (
        "id" TEXT NOT NULL PRIMARY KEY,
        "code" TEXT NOT NULL,
        "label" TEXT NOT NULL DEFAULT '',
        "kind" TEXT NOT NULL DEFAULT 'unlimited_courses',
        "active" BOOLEAN NOT NULL DEFAULT 1,
        "maxRedemptions" INTEGER,
        "redemptions" INTEGER NOT NULL DEFAULT 0,
        "expiresAt" DATETIME,
        "createdAt" DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        "updatedAt" DATETIME NOT NULL
      )`,
      `CREATE UNIQUE INDEX IF NOT EXISTS "DiscountCode_code_key" ON "DiscountCode"("code")`,
      `CREATE TABLE IF NOT EXISTS "BillingEvent" (
        "id" TEXT NOT NULL PRIMARY KEY,
        "workspaceId" TEXT NOT NULL,
        "receivedAt" DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
      )`,
    ];
  for (const sql of statements) {
    try { await db.$executeRawUnsafe(sql); } catch { /* column/table already exists or unsupported */ }
  }
}
