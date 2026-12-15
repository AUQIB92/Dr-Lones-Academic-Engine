import path from 'node:path';
import fs from 'node:fs';
import { fileURLToPath } from 'node:url';
import { startServer } from './app.js';
import { ensureAllCourseFolders } from './courses.js';

const here = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = process.env.REPO_ROOT ? path.resolve(process.env.REPO_ROOT) : path.resolve(here, '..', '..');
let port = Number.parseInt(process.env.PORT || '4310', 10);
if (!Number.isFinite(port) || port <= 0) port = 4310;

const bindHost = process.env.LOCAL_UI_BIND || '127.0.0.1';
try { await ensureAllCourseFolders(repoRoot); } catch { /* course-wise view is best-effort */ }
const { server, url, token } = await startServer({ repoRoot, port, host: bindHost });

// The Next.js launcher (local-ui/start.js) reads this so it can proxy API
// calls with the token injected server-side. Mode 0600, loopback-only daemon.
if (process.env.LOCAL_UI_TOKEN_FILE) {
  fs.writeFileSync(process.env.LOCAL_UI_TOKEN_FILE, JSON.stringify({ port: server.address().port, token }), { mode: 0o600 });
}

if (!process.env.LOCAL_UI_QUIET) {
  console.log('AcadEng — The Intelligence Behind Great Teaching. (Local API daemon)');
  console.log(`  Repository : ${repoRoot}`);
  console.log(`  Bound      : 127.0.0.1 only (never exposed to the network)`);
  console.log(`  Token URL  : ${url}`);
  console.log('  Keep this terminal running. Ctrl+C to stop.');
  console.log('  Note: users normally open the Next.js UI via `npm start` in local-ui/ (port 4310),');
  console.log('  which starts this daemon automatically and proxies with the token server-side.');
}

for (const sig of ['SIGINT', 'SIGTERM']) {
  process.on(sig, () => {
    console.log('\nShutting down AcadEng…');
    server.close(() => process.exit(0));
    setTimeout(() => process.exit(0), 3000).unref();
  });
}
