/**
 * Manage specific discount codes that unlock unlimited course creation.
 *
 *   npm --prefix web run discount:list
 *   npm --prefix web run discount:create -- FACULTY-UNLIMITED --label "Faculty — unlimited courses" --max 50 --days 365
 *   npm --prefix web run discount:deactivate -- FACULTY-UNLIMITED
 *
 * Uses DATABASE_URL when set; otherwise the local SQLite DB
 * (web/prisma/studio.db). For the packaged desktop app point DATABASE_URL at
 * the app database, e.g.:
 *   DATABASE_URL="file:$HOME/Library/Application Support/Acadexa/studio-data/studio.db" \
 *     npm --prefix web run discount:create -- CODE
 */
import fs from 'node:fs';
import path from 'node:path';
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
  discount-codes.mjs create <CODE> [--label "text"] [--max N] [--days N]
  discount-codes.mjs deactivate <CODE>
Database: ${process.env.DATABASE_URL}`);
}

const db = new PrismaClient();
try {
  await ensureDiscountSchema(db);
  if (cmd === 'list') {
    const rows = await db.discountCode.findMany({ orderBy: { createdAt: 'desc' } });
    if (!rows.length) {
      console.log('No discount codes yet. Create one with: npm --prefix web run discount:create -- CODE --label "Unlimited courses"');
    } else {
      for (const r of rows) {
        const max = r.maxRedemptions == null ? '∞' : r.maxRedemptions;
        const exp = r.expiresAt ? ` · expires ${new Date(r.expiresAt).toISOString().slice(0, 10)}` : '';
        console.log(`${r.active ? '✓' : '✗'} ${r.code}  [${r.kind}]  ${r.redemptions}/${max} redeemed${exp}${r.label ? `  — ${r.label}` : ''}`);
      }
    }
  } else if (cmd === 'create') {
    const code = normalizeDiscountCode(positional[0]);
    if (!code) { usage(); process.exitCode = 1; }
    else {
      const label = flags.label && flags.label !== true ? String(flags.label) : '';
      const maxRedemptions = flags.max !== undefined && flags.max !== true ? Number(flags.max) : undefined;
      const days = flags.days !== undefined && flags.days !== true ? Number(flags.days) : undefined;
      const expiresAt = days && Number.isFinite(days) && days > 0 ? new Date(Date.now() + days * 86400_000) : null;
      const existing = await db.discountCode.findUnique({ where: { code } });
      const data = {
        label,
        kind: 'unlimited_courses',
        active: true,
        maxRedemptions: Number.isFinite(maxRedemptions) ? Math.max(0, Math.trunc(maxRedemptions)) : null,
        expiresAt,
      };
      const row = existing
        ? await db.discountCode.update({ where: { code }, data })
        : await db.discountCode.create({ data: { code, ...data } });
      console.log(`${existing ? 'Updated' : 'Created'} discount code ${row.code} — unlock: unlimited courses${row.maxRedemptions != null ? ` · max ${row.maxRedemptions}` : ''}${row.expiresAt ? ` · expires ${row.expiresAt.toISOString().slice(0, 10)}` : ''}`);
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
