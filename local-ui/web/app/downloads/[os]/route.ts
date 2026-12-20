import fs from 'node:fs';
import path from 'node:path';
import { DOWNLOADS } from '@/lib/marketing';
import { recordDownload, countryFromHeaders } from '@/lib/server/download-stats';

/**
 * Beta installer delivery for the marketing homepage.
 *
 * - If DOWNLOAD_MAC_URL / DOWNLOAD_WIN_URL is set (server env), redirects there
 *   (use this for a public deploy pointing at GitHub Releases / a CDN).
 * - Otherwise streams the built installer from desktop/dist/ — this works when
 *   the page is served from this repo (`npm start` in local-ui/).
 */
export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

const MIME: Record<string, string> = {
  dmg: 'application/x-apple-diskimage',
  exe: 'application/vnd.microsoft.portable-executable',
};

function installerPath(file: string): string | null {
  const candidates = [
    process.env.ACADENG_DOWNLOADS_DIR || process.env.ACADEXA_DOWNLOADS_DIR,
    path.join(process.cwd(), '..', 'desktop', 'dist'),
    path.resolve(process.cwd(), '..', '..', 'desktop', 'dist'),
    path.join(process.cwd(), 'desktop', 'dist'),
  ].filter(Boolean) as string[];
  for (const dir of candidates) {
    const full = path.join(dir, file);
    try {
      if (fs.statSync(/*turbopackIgnore: true*/ full).isFile()) return full;
    } catch { /* keep looking */ }
  }
  return null;
}

export async function GET(req: Request, ctx: { params: Promise<{ os: string }> }) {
  const { os } = await ctx.params;
  if (os !== 'mac' && os !== 'win' && os !== 'mac-x64' && os !== 'linux') {
    return Response.json({ error: 'Unknown platform. Use /downloads/mac, /downloads/mac-x64, /downloads/win or /downloads/linux.' }, { status: 404 });
  }
  const item = os === 'mac-x64' ? DOWNLOADS.macX64 : DOWNLOADS[os];

  // Count this download (best-effort — never block delivery on tracking).
  try {
    const statOs = os === 'mac-x64' ? 'macX64' : os;
    await recordDownload(statOs, countryFromHeaders(req.headers));
  } catch { /* tracking is best-effort */ }

  const external = os === 'mac-x64' ? process.env.DOWNLOAD_MAC_X64_URL : os === 'mac' ? process.env.DOWNLOAD_MAC_URL : os === 'linux' ? process.env.DOWNLOAD_LINUX_URL : process.env.DOWNLOAD_WIN_URL;
  if (external) return Response.redirect(external, 302);

  const filePath = installerPath(item.file);
  if (!filePath) {
    return Response.json(
      {
        error: `Installer not found (${item.file}). Build it with npm run pack:${os === 'mac-x64' ? 'mac:x64' : os === 'mac' ? 'mac' : os === 'linux' ? 'linux' : 'win'}, or set ${os === 'mac-x64' ? 'DOWNLOAD_MAC_X64_URL' : os === 'mac' ? 'DOWNLOAD_MAC_URL' : os === 'linux' ? 'DOWNLOAD_LINUX_URL' : 'DOWNLOAD_WIN_URL'} to a hosted release URL.`,
      },
      { status: 404 },
    );
  }

  const stat = fs.statSync(/*turbopackIgnore: true*/ filePath);
  const ext = path.extname(filePath).slice(1).toLowerCase();
  const headers: Record<string, string> = {
    'Content-Type': MIME[ext] || 'application/octet-stream',
    'Content-Disposition': `attachment; filename="${item.file.replace(/"/g, '')}"`,
    'Accept-Ranges': 'bytes',
    'Cache-Control': 'public, max-age=300',
  };

  const range = req.headers.get('range');
  const match = range ? /^bytes=(\d*)-(\d*)$/.exec(range.trim()) : null;
  if (match) {
    let start = match[1] ? Number(match[1]) : 0;
    let end = match[2] ? Number(match[2]) : stat.size - 1;
    if (Number.isNaN(start) || Number.isNaN(end) || start > end || end >= stat.size) {
      return new Response(null, { status: 416, headers: { ...headers, 'Content-Range': `bytes */${stat.size}` } });
    }
    end = Math.min(end, stat.size - 1);
    const stream = fs.createReadStream(/*turbopackIgnore: true*/ filePath, { start, end });
    return new Response(stream as unknown as BodyInit, {
      status: 206,
      headers: {
        ...headers,
        'Content-Length': String(end - start + 1),
        'Content-Range': `bytes ${start}-${end}/${stat.size}`,
      },
    });
  }

  const stream = fs.createReadStream(/*turbopackIgnore: true*/ filePath);
  return new Response(stream as unknown as BodyInit, {
    status: 200,
    headers: { ...headers, 'Content-Length': String(stat.size) },
  });
}
