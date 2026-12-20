import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { getStore } from '@netlify/blobs';
import { BETA_VERSION, FEEDBACK_EMAIL } from '@/lib/marketing';

/**
 * Beta feedback intake for the marketing homepage (static route — wins over
 * the /api/[...path] daemon proxy).
 *
 * Storage (first success wins; all are attempted):
 *  - Netlify Blobs store `acadeng-feedback`, one item per submission
 *    (key = timestamp-uuid). Owner retrieval:
 *    `netlify blobs:list acadeng-feedback` then `netlify blobs:get
 *    acadeng-feedback <key>` per item. This is the production path —
 *    serverless filesystems are ephemeral/read-only.
 *  - Forwards to ACADENG_FEEDBACK_WEBHOOK_URL when configured (Formspree,
 *    a GitHub-issues bridge, your own collector, …).
 *  - Appends one JSON line to ACADENG_FEEDBACK_FILE (default
 *    <cwd>/.beta-feedback/feedback.jsonl) when the filesystem is writable
 *    (local/self-hosted runs).
 * If none works, returns 503 so the form can offer the direct
 * mailto: fallback instead of silently losing the message.
 */
export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

const CATEGORIES = ['Bug report', 'Idea', 'Question', 'Other'] as const;
const PLATFORMS = ['mac', 'win', 'linux', 'unknown'] as const;

type Feedback = {
  name: string;
  email: string;
  platform: string;
  category: string;
  rating: number | null;
  message: string;
};

function cleanString(v: unknown, max: number): string {
  return typeof v === 'string' ? v.trim().slice(0, max) : '';
}

function parseFeedback(body: unknown): Feedback | { error: string } {
  const b = (body && typeof body === 'object' ? body : {}) as Record<string, unknown>;
  const message = cleanString(b.message, 8000);
  if (!message) return { error: 'Please write a short message about your experience.' };
  const email = cleanString(b.email, 254);
  if (email && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) return { error: 'That email looks incomplete — or leave it blank.' };
  const platformRaw = cleanString(b.platform, 16).toLowerCase();
  const platform = (PLATFORMS as readonly string[]).includes(platformRaw) ? platformRaw : 'unknown';
  const categoryRaw = cleanString(b.category, 40);
  const category = (CATEGORIES as readonly string[]).includes(categoryRaw) ? categoryRaw : 'Other';
  const ratingRaw = Number(b.rating);
  const rating = Number.isFinite(ratingRaw) && ratingRaw >= 1 && ratingRaw <= 5 ? Math.round(ratingRaw) : null;
  return { name: cleanString(b.name, 120), email, platform, category, rating, message };
}

async function storeInBlobs(record: Record<string, unknown>): Promise<boolean> {
  try {
    const key = `${Date.now()}-${crypto.randomUUID()}`;
    await Promise.race([
      getStore('acadeng-feedback').setJSON(key, record),
      new Promise((_, reject) => setTimeout(() => reject(new Error('blobs timeout')), 2500)),
    ]);
    return true;
  } catch {
    return false;
  }
}

async function storeLocally(record: Record<string, unknown>): Promise<boolean> {
  try {
    const file = process.env.ACADENG_FEEDBACK_FILE || process.env.ACADEXA_FEEDBACK_FILE || path.join(process.cwd(), '.beta-feedback', 'feedback.jsonl');
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.appendFileSync(file, `${JSON.stringify(record)}\n`, 'utf8');
    return true;
  } catch {
    return false;
  }
}

async function forwardWebhook(record: Record<string, unknown>): Promise<boolean> {
  const url = process.env.ACADENG_FEEDBACK_WEBHOOK_URL || process.env.ACADEXA_FEEDBACK_WEBHOOK_URL;
  if (!url) return false;
  try {
    const res = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(record),
    });
    return res.ok;
  } catch {
    return false;
  }
}

export async function POST(req: Request) {
  let body: unknown;
  try {
    body = await req.json();
  } catch {
    return Response.json({ error: 'Invalid JSON body.' }, { status: 400 });
  }
  const parsed = parseFeedback(body);
  if ('error' in parsed) return Response.json({ error: parsed.error }, { status: 400 });

  const record = {
    receivedAt: new Date().toISOString(),
    version: BETA_VERSION,
    source: 'acadeng-beta-homepage',
    userAgent: req.headers.get('user-agent') || '',
    ...parsed,
  };

  const stored = (await storeInBlobs(record)) || (await storeLocally(record));
  const forwarded = await forwardWebhook(record);
  if (!stored && !forwarded) {
    return Response.json(
      { error: `Feedback storage is unavailable right now. Please email ${FEEDBACK_EMAIL} instead.` },
      { status: 503 },
    );
  }
  return Response.json({ ok: true });
}
