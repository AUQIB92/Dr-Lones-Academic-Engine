import fs from 'node:fs';
import path from 'node:path';
import type { NextRequest } from 'next/server';

/**
 * Server-side proxy to the loopback daemon (local-ui/server, internal port).
 * The daemon's session token is read from the launcher-written file and
 * injected here — it never reaches the browser, so users simply open
 * http://127.0.0.1:4310/ with no token juggling.
 */
export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

type DaemonInfo = { port: number; token: string };

function daemonInfo(): DaemonInfo | null {
  const file = process.env.LOCAL_UI_TOKEN_FILE || path.join(process.cwd(), '.daemon.json');
  try {
    const parsed = JSON.parse(fs.readFileSync(/*turbopackIgnore: true*/ file, 'utf8')) as DaemonInfo;
    if (parsed.port && parsed.token) return parsed;
  } catch { /* daemon not started yet */ }
  return null;
}

async function proxy(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const { path: parts } = await ctx.params;
  const info = daemonInfo();
  if (!info) {
    return Response.json(
      { error: 'Local daemon is not running. Start the studio from the local-ui folder with: npm start' },
      { status: 502 },
    );
  }
  const url = new URL(req.url);
  const qs = new URLSearchParams(url.search);
  qs.delete('token'); // never forward a browser-supplied token; ours is authoritative
  const daemonHost = process.env.DAEMON_HOST || '127.0.0.1';
  const target = `http://${daemonHost}:${info.port}/api/${parts.map(encodeURIComponent).join('/')}${qs.size ? `?${qs}` : ''}`;

  const headers: Record<string, string> = { 'x-session-token': info.token };
  const ct = req.headers.get('content-type');
  if (ct) headers['content-type'] = ct;
  const range = req.headers.get('range');
  if (range) headers['range'] = range;

  const init: RequestInit = { method: req.method, headers, cache: 'no-store' };
  if (!['GET', 'HEAD'].includes(req.method)) {
    init.body = await req.text();
  }

  const upstream = await fetch(target, init);
  const outHeaders = new Headers();
  for (const h of ['content-type', 'content-length', 'content-range', 'accept-ranges', 'content-disposition', 'x-artifact-visibility']) {
    const v = upstream.headers.get(h);
    if (v) outHeaders.set(h, v);
  }
  const isStream = (upstream.headers.get('content-type') || '').includes('text/event-stream');
  if (isStream) outHeaders.set('cache-control', 'no-cache');
  return new Response(upstream.body, { status: upstream.status, headers: outHeaders });
}

export const GET = proxy;
export const POST = proxy;
export const PUT = proxy;
export const PATCH = proxy;
export const DELETE = proxy;
