import { extractDocumentText } from '@/lib/server/syllabus.mjs';

/**
 * Local CV intake for the instructor homepage: extracts text from an uploaded
 * CV (PDF / DOCX / MD / TXT). The daemon then saves the CV + parsed profile and
 * regenerates docs/index.html from it. Static route beats /api/[...path].
 */
export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

export async function POST(req: Request) {
  let body: any;
  try { body = await req.json(); } catch { return Response.json({ error: 'invalid JSON body' }, { status: 400 }); }
  const { filename = 'cv.pdf', mime = '', dataBase64 } = body || {};
  if (!dataBase64) return Response.json({ error: 'filename and dataBase64 are required' }, { status: 400 });
  const buffer = Buffer.from(String(dataBase64), 'base64');
  if (buffer.length > 25 * 1024 * 1024) return Response.json({ error: 'CV file exceeds the 25 MB limit' }, { status: 413 });
  try {
    const text = await extractDocumentText(buffer, String(filename), String(mime));
    return Response.json({ text, filename: String(filename) });
  } catch (e: any) {
    return Response.json({ error: e?.message || 'Could not read this CV' }, { status: 400 });
  }
}
