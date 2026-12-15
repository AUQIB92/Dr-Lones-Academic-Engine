/**
 * Seed a demo local workspace (run after `npm run db:push`):
 *   npm run db:seed
 * Demo login: demo@university.edu / demo12345  (change/kill after trying)
 */
import { PrismaClient } from '@prisma/client';
import { hashPassword } from '../lib/server/auth-core.mjs';

const db = new PrismaClient();

const email = process.env.SEED_EMAIL || 'demo@university.edu';
const password = process.env.SEED_PASSWORD || 'demo12345';

let user = await db.user.findUnique({ where: { email } });
if (!user) {
  user = await db.user.create({ data: { name: 'Dr Demo Faculty', email, passwordHash: hashPassword(password) } });
  console.log(`created user ${email}`);
}
let ws = await db.workspace.findFirst({ where: { slug: 'cse-demo' } });
if (!ws) {
  ws = await db.workspace.create({ data: { slug: 'cse-demo', name: 'CSE Demo Department' } });
  await db.membership.create({ data: { userId: user.id, workspaceId: ws.id, role: 'owner' } });
  await db.subscription.create({ data: { workspaceId: ws.id, plan: 'free', status: 'active' } });
  const course = await db.course.create({
    data: {
      workspaceId: ws.id, code: 'CS502', title: 'Operating Systems', level: 'B.Tech',
      description: 'Demo course seeded by scripts/seed.mjs', status: 'published', createdById: user.id,
    },
  });
  await db.curriculumItem.createMany({
    data: [
      { courseId: course.id, title: 'CPU Scheduling — FCFS, SJF, SRTF', kind: 'lecture', week: 4, position: 1, status: 'ready' },
      { courseId: course.id, title: 'Deadlock — RAG and Banker\'s Algorithm', kind: 'lecture', week: 6, position: 2, status: 'ready' },
      { courseId: course.id, title: 'Scheduling Lab (simulation)', kind: 'lab', week: 4, position: 3, status: 'draft' },
    ],
  });
  console.log(`created workspace cse-demo with course CS502`);
} else {
  console.log('demo workspace already exists — skipping');
}
console.log(`\nDemo login: ${email} / ${password}`);
await db.$disconnect();
