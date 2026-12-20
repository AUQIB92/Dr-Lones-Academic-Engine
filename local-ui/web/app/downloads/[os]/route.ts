import fs from 'node:fs';
import path from 'node:path';
import { DOWNLOADS } from '@/lib/marketing';
import { recordDownload, countryFromHeaders } from '@/lib/server/download-stats';

// Use the same release manifest for the link, size and checksum.
// Local builds can serve an installer from disk without a network connection.
export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

const MIME: Record<string, string> = {
  dmg: 'application/x-apple-diskimage',
  exe: 'application/vnd.microsoft.portable-executable',
};

function installerPath(file: string): string | null {
  const dir = process.env.ACADENG_DOWNLOADS_DIR || process.env.ACADEXA_DOWNLOADS_DIR;
  if (!dir) return null;
  const full = path.join(dir, file);
  try {
    if (fs.statSync(/*turbopackIgnore: true*/ full).isFile()) return full;
  } catch { /* use the release asset */ }
  return null;
}

export async function GET(req: Request, ctx: { params: Promise<{ os: string }> }) {
  const { os } = await ctx.params;
  const item = Object.values(DOWNLOADS).find(asset => asset.url === '/downloads/' + os);
  if (!item) return Response.json({ error: 'Unknown platform.' }, { status: 404 });
  try {
    await recordDownload(os === 'mac-x64' ? 'macX64' : item.os, countryFromHeaders(req.headers));
  } catch { /* tracking is best-effort */ }

  const filePath = installerPath(item.file) ||
    (item.os === 'win' ? installerPath(item.file.replace('AcadEng.Setup.', 'AcadEng Setup ')) : null);
  if (!filePath || fs.statSync(filePath).size !== item.sizeBytes) {
    return Response.redirect(item.releaseUrl, 302);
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
