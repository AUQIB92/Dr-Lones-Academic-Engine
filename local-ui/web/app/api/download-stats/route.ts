import { getDownloadStats } from '@/lib/server/download-stats';

export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

/** Public download counter for the homepage (totals + countries). */
export async function GET() {
  const stats = await getDownloadStats().catch(() => null);
  return Response.json(stats ?? { total: 0, byOs: { mac: 0, macX64: 0, win: 0 }, byCountry: {}, updatedAt: null }, {
    headers: { 'Cache-Control': 'no-store' },
  });
}
