import { getDownloadStats } from '@/lib/server/download-stats';

export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

/** Public download counter for the homepage (totals + countries). */
export async function GET(req: Request) {
  const stats = await getDownloadStats().catch(() => null);
  const debugHeaders: Record<string, string> = {};
  req.headers.forEach((value, key) => {
    if (/country|geo|nf-|cf-|vercel/i.test(key)) debugHeaders[key] = value.slice(0, 300);
  });
  return Response.json(
    { ...(stats ?? { total: 0, byOs: { mac: 0, macX64: 0, win: 0 }, byCountry: {}, updatedAt: null }), _debugHeaders: debugHeaders },
    { headers: { 'Cache-Control': 'no-store' } },
  );
}
