/**
 * Manage specific discount codes that unlock unlimited course creation.
 *
 *   npm --prefix web run discount:list
 *   npm --prefix web run discount:create -- --label "Faculty — unlimited courses" --days 365
 *   npm --prefix web run discount:deactivate -- FACULTY-UNLIMITED
 *
 * Uses DATABASE_URL when set; otherwise the local SQLite DB
 * (web/prisma/studio.db). For the packaged desktop app point DATABASE_URL at
 * the app database, e.g.:
 *   DATABASE_URL="file:$HOME/Library/Application Support/AcadEng/studio-data/studio.db" \
 *     npm --prefix web run discount:create -- --label "Unlimited courses"
 */
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';

const webDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
if (!process.env.DATABASE_URL) {
  const local = path.join(webDir, 'prisma', 'studio.db');
  const fallback = path.join(webDir, 'studio.db');
  const chosen = fs.existsSync(local) ? local : fallback;
  process.env.DATABASE_URL = `file:${chosen}`;
}

const { PrismaClient } = await import('@prisma/client');
const { ensureDiscountSchema } = await import('../lib/server/discount-schema.mjs');
const { normalizeDiscountCode } = await import('../lib/server/discount-codes.mjs');

const [cmd = 'list', ...rest] = process.argv.slice(2);
const flags = {};
const positional = [];
for (let i = 0; i < rest.length; i++) {
  const a = rest[i];
  if (a.startsWith('--')) {
    const key = a.slice(2);
    const next = rest[i + 1];
    if (next !== undefined && !next.startsWith('--')) { flags[key] = next; i++; }
    else flags[key] = true;
  } else positional.push(a);
}

function usage() {
  console.log(`Usage:
  discount-codes.mjs list
  discount-codes.mjs create [CODE] [--label "text"] [--max N] [--days N]
    Omitting CODE generates a random one-time code. New codes default to one redemption.
  discount-codes.mjs deactivate <CODE>
Database: ${process.env.DATABASE_URL}`);
}

const db = new PrismaClient();
try {
  await ensureDiscountSchema(db);
  if (cmd === 'list') {
    const rows = await db.discountCode.findMany({ orderBy: { createdAt: 'desc' } });
    if (!rows.length) {
      console.log('No discount codes yet. Generate one with: npm --prefix web run discount:create -- --label "Unlimited courses"');
    } else {
      for (const r of rows) {
        const max = r.maxRedemptions == null ? '∞' : r.maxRedemptions;
        const exp = r.expiresAt ? ` · expires ${new Date(r.expiresAt).toISOString().slice(0, 10)}` : '';
        console.log(`${r.active ? '✓' : '✗'} ${r.code}  [${r.kind}]  ${r.redemptions}/${max} redeemed${exp}${r.label ? `  — ${r.label}` : ''}`);
      }
    }
  } else if (cmd === 'create') {
    const code = normalizeDiscountCode(positional[0] || crypto.randomBytes(16).toString('hex'));
    if (!/^[A-Z0-9][A-Z0-9_-]{11,63}$/.test(code)) {
      console.error('Codes must be 12–64 letters, numbers, hyphens or underscores. Omit CODE to generate a secure random code.');
      process.exitCode = 1;
    } else {
      const existing = await db.discountCode.findUnique({ where: { code } });
      const hasMax = flags.max !== undefined;
      const parsedMax = hasMax ? Number(flags.max) : undefined;
      const hasDays = flags.days !== undefined;
      const parsedDays = hasDays ? Number(flags.days) : undefined;
      if (hasMax && (flags.max === true || !Number.isSafeInteger(parsedMax) || parsedMax < 1)) throw new Error('--max must be a positive whole number.');
      if (hasDays && (flags.days === true || !Number.isSafeInteger(parsedDays) || parsedDays < 1 || parsedDays > 3650)) throw new Error('--days must be a whole number from 1 to 3650.');
      const label = flags.label && flags.label !== true ? String(flags.label).slice(0, 120) : (existing?.label || '');
      const maxRedemptions = hasMax ? parsedMax : (existing ? existing.maxRedemptions : 1);
      const expiresAt = hasDays ? new Date(Date.now() + parsedDays * 86400_000) : (existing?.expiresAt || null);
      const data = {
        label,
        kind: 'unlimited_courses',
        active: true,
        maxRedemptions,
        expiresAt,
      };
      const row = existing
        ? await db.discountCode.update({ where: { code }, data })
        : await db.discountCode.create({ data: { code, ...data } });
      console.log(`${existing ? 'Updated' : 'Created'} discount code ${row.code} — unlock: unlimited courses${row.maxRedemptions != null ? ` · max ${row.maxRedemptions}` : ' · unlimited uses'}${row.expiresAt ? ` · expires ${row.expiresAt.toISOString().slice(0, 10)}` : ''}`);
    }
  } else if (cmd === 'deactivate' || cmd === 'revoke') {
    const code = normalizeDiscountCode(positional[0]);
    if (!code) { usage(); process.exitCode = 1; }
    else {
      await db.discountCode.update({ where: { code }, data: { active: false } });
      console.log(`Deactivated discount code ${code} — existing redemptions keep unlimited courses.`);
    }
  } else {
    usage();
    process.exitCode = 2;
  }
} catch (e) {
  console.error(String(e?.message || e));
  process.exitCode = 1;
} finally {
  await db.$disconnect();
}
