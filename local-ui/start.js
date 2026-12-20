/**
 * One-command launcher:  npm start   (from local-ui/)
 *
 * 1. Installs web/ dependencies and builds the Next.js app on first run only.
 * 2. Starts the API daemon (server/) on 127.0.0.1:<PORT+1> (token-protected).
 * 3. Starts Next.js on 127.0.0.1:<PORT> (default 4310) — the page users open.
 *    The /api proxy injects the daemon token server-side, so the browser
 *    URL needs no token. Ctrl+C stops both.
 */
import { spawn, spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.dirname(fileURLToPath(import.meta.url));
const webDir = path.join(root, 'web');
const tokenFile = path.join(webDir, '.daemon.json');
const uiPort = Number.parseInt(process.env.PORT || '4310', 10);
const daemonPort = Number.parseInt(process.env.DAEMON_PORT || String(uiPort + 1), 10);

function ensureWebBuilt() {
  if (!fs.existsSync(path.join(webDir, 'node_modules', 'next'))) {
    console.log('[studio] First run: installing web dependencies (one time)…');
    const r = spawnSync('npm', ['install', '--no-audit', '--no-fund'], { cwd: webDir, stdio: 'inherit' });
    if (r.status !== 0) { console.error('[studio] npm install failed.'); process.exit(1); }
  }
  if (!fs.existsSync(path.join(webDir, '.next', 'BUILD_ID'))) {
    console.log('[studio] First run: building the Next.js app (one time)…');
    const r = spawnSync('npm', ['run', 'build'], { cwd: webDir, stdio: 'inherit' });
    if (r.status !== 0) { console.error('[studio] Next.js build failed.'); process.exit(1); }
  }
}

async function waitForDaemon(timeoutMs = 30000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const info = JSON.parse(fs.readFileSync(tokenFile, 'utf8'));
      const res = await fetch(`http://127.0.0.1:${info.port}/api/health`, { headers: { 'x-session-token': info.token } });
      if (res.ok) return info;
    } catch { /* not up yet */ }
    await new Promise((r) => setTimeout(r, 300));
  }
  throw new Error('local daemon did not become ready');
}

ensureWebBuilt();

// Local-first database: SQLite file by default (zero config, works offline).
// Push the Prisma schema if DATABASE_URL is unset or a local file. For a
// Postgres deployment, swap in prisma/schema.postgres.prisma, set
// DATABASE_URL, and run `npx prisma db push` yourself (Docker does this).
{
  const dbUrl = process.env.DATABASE_URL || 'file:./studio.db';
  if (dbUrl.startsWith('file:')) {
    const r = spawnSync(process.platform === 'win32' ? 'npx.cmd' : 'npx', ['prisma', 'db', 'push', '--skip-generate'], {
      cwd: webDir, stdio: 'inherit', env: { ...process.env, DATABASE_URL: dbUrl },
    });
    if (r.status !== 0) { console.error('[studio] Database setup (prisma db push) failed.'); process.exit(1); }
  } else {
    console.log('[studio] DATABASE_URL is external — skipping local db push (run migrations for your provider).');
  }
  process.env.DATABASE_URL = dbUrl;
}
fs.rmSync(tokenFile, { force: true });

const daemon = spawn(process.execPath, [path.join(root, 'server', 'index.js')], {
  cwd: root,
  env: { ...process.env, PORT: String(daemonPort), LOCAL_UI_QUIET: '1', LOCAL_UI_TOKEN_FILE: tokenFile, REPO_ROOT: process.env.REPO_ROOT || path.dirname(root) },
  stdio: 'inherit',
});

const next = spawn(process.execPath, [path.join(webDir, 'node_modules', 'next', 'dist', 'bin', 'next'), 'start', '-H', '127.0.0.1', '-p', String(uiPort)], {
  cwd: webDir,
  env: { ...process.env, LOCAL_UI_TOKEN_FILE: tokenFile, LOCAL_AUTH_FALLBACK: '1' },
  stdio: 'inherit',
});

let shuttingDown = false;
function shutdown(code = 0) {
  if (shuttingDown) return;
  shuttingDown = true;
  try { next.kill('SIGINT'); } catch { /* gone */ }
  try { daemon.kill('SIGINT'); } catch { /* gone */ }
  setTimeout(() => process.exit(code), 600).unref();
  process.exitCode = code;
}
process.on('SIGINT', () => shutdown(0));
process.on('SIGTERM', () => shutdown(0));
daemon.on('exit', (code) => { if (!shuttingDown) shutdown(code ?? 1); });
next.on('exit', (code) => { if (!shuttingDown) shutdown(code ?? 1); });

try {
  await waitForDaemon();
  console.log('\n  AcadEng — The Intelligence Behind Great Teaching.');
  console.log(`  Open in your browser:  http://127.0.0.1:${uiPort}/studio/  (opens straight into your Local Studio — no login; license/billing in Settings → Workspace & Billing. Beta homepage: http://127.0.0.1:${uiPort}/)`);
  console.log('  (100% local · loopback only · Ctrl+C to stop)\n');
} catch (err) {
  console.error(`[studio] ${err.message}`);
  shutdown(1);
}
