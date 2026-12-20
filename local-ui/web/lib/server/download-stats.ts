import { getStore } from '@netlify/blobs';

/**
 * Download counters for the Beta homepage (per-OS totals + visitor country).
 *
 * Persisted in Netlify Blobs when deployed on Netlify; falls back to a
 * process-local in-memory counter during local `next start` (best-effort).
 * Recording must NEVER block or fail a download — callers wrap in try/catch,
 * and every Blobs call is raced against a deadline.
 */
export interface DownloadStats {
  total: number;
  byOs: { mac: number; macX64: number; win: number; linux: number };
  byCountry: Record<string, number>;
  updatedAt: string | null;
}

const STORE_NAME = 'acadeng-download-stats';
const KEY = 'stats-v1';

const emptyStats = (): DownloadStats => ({
  total: 0,
  byOs: { mac: 0, macX64: 0, win: 0, linux: 0 },
  byCountry: {},
  updatedAt: null,
});

let memoryStats: DownloadStats = emptyStats();

/** Race a promise against a deadline so a stalled Blobs call can never hang a download. */
async function withTimeout<T>(p: Promise<T>, ms: number): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const timeout = new Promise<never>((_, reject) => {
    timer = setTimeout(() => reject(new Error('blobs timeout')), ms);
  });
  try {
    return await Promise.race([p, timeout]);
  } finally {
    if (timer) clearTimeout(timer);
  }
}

async function readStored(): Promise<DownloadStats | null> {
  try {
    const store = getStore(STORE_NAME);
    const raw = await withTimeout(store.get(KEY, { type: 'json' }), 2500);
    if (raw && typeof raw === 'object') return { ...emptyStats(), ...(raw as DownloadStats) };
    return emptyStats();
  } catch {
    return null;
  }
}

export async function getDownloadStats(): Promise<DownloadStats> {
  const stored = await readStored();
  if (stored) {
    memoryStats = stored;
    return stored;
  }
  return memoryStats;
}

export async function recordDownload(os: 'mac' | 'macX64' | 'win' | 'linux', country: string): Promise<void> {
  const cc = (country || 'XX').toUpperCase().slice(0, 2) || 'XX';
  const stored = await readStored();
  if (stored) {
    const next: DownloadStats = {
      total: stored.total + 1,
      byOs: { ...stored.byOs, [os]: (stored.byOs[os] || 0) + 1 },
      byCountry: { ...stored.byCountry, [cc]: (stored.byCountry[cc] || 0) + 1 },
      updatedAt: new Date().toISOString(),
    };
    try {
      await withTimeout(getStore(STORE_NAME).setJSON(KEY, next), 2500);
      memoryStats = next;
      return;
    } catch {
      memoryStats = next; // persisted write timed out; keep counting in memory
      return;
    }
  }
  memoryStats = {
    total: memoryStats.total + 1,
    byOs: { ...memoryStats.byOs, [os]: (memoryStats.byOs[os] || 0) + 1 },
    byCountry: { ...memoryStats.byCountry, [cc]: (memoryStats.byCountry[cc] || 0) + 1 },
    updatedAt: new Date().toISOString(),
  };
}

/** Extract ISO country code from Netlify/edge geo headers, if present. */
export function countryFromHeaders(headers: Headers): string {
  const candidates = [
    headers.get('x-country'), // Netlify serverless functions: 2-letter code
    headers.get('x-nf-geo-country'),
    headers.get('cf-ipcountry'),
    headers.get('x-vercel-ip-country'),
  ];
  for (const c of candidates) {
    if (c && /^[A-Za-z]{2}$/.test(c.trim())) return c.trim().toUpperCase();
  }
  // x-nf-geo is base64-encoded JSON: { country: { code: 'IN', name: 'India' }, ... }
  const geo = headers.get('x-nf-geo');
  if (geo) {
    const attempts = [geo];
    try {
      attempts.push(Buffer.from(geo, 'base64').toString('utf8'));
    } catch { /* ignore */ }
    for (const raw of attempts) {
      try {
        const parsed = JSON.parse(raw) as { country?: { code?: string } | string; country_code?: string };
        const code = typeof parsed.country === 'string' ? parsed.country : parsed.country?.code || parsed.country_code;
        if (code && /^[A-Za-z]{2}$/.test(code)) return code.toUpperCase();
      } catch { /* try next */ }
    }
  }
  return 'XX';
}
