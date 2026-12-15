import { PrismaClient } from '@prisma/client';

/** Local-first default: SQLite file via Prisma (DATABASE_URL=file:./studio.db).
 *  Self-hosted scale-out: swap in prisma/schema.postgres.prisma + a Postgres
 *  DATABASE_URL — same models, same code. */
const globalForPrisma = globalThis as unknown as { prisma?: PrismaClient };

export const db: PrismaClient =
  globalForPrisma.prisma ??
  new PrismaClient({
    log: process.env.NODE_ENV === 'development' ? ['warn', 'error'] : ['error'],
  });

if (process.env.NODE_ENV !== 'production') globalForPrisma.prisma = db;
