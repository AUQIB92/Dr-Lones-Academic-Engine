import { scanQuality, assertReleaseReady } from './quality.js';
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import path from 'node:path';
import { spawnSync, execFile } from 'node:child_process';
import { HttpError } from './security.js';
import { augmentedPath } from './runners/base.js';

/**
 * Real GitHub integration for the Course Hub.
 *
 *  - Auth: a personal access token OR the locally signed-in GitHub CLI
 *    (`gh auth token`) — no token ever leaves this machine except to api.github.com.
 *  - Pages layout matches the instructor's repo: the site is served by GitHub
 *    Pages from the repository's default branch (main) and the /docs folder
 *    (legacy build). Publishing overlays the local docs/ folder onto that
 *    branch via the Git Data REST API — other repo files are untouched, and a
 *    custom remote docs/index.html is never replaced by our generated landing.
 *  - Pages is enabled automatically (source: { branch, path: '/docs' }).
 */

const API = 'https://api.github.com';

function configFile(repoRoot) {
  const dir = process.env.STUDIO_DATA_DIR ? process.env.STUDIO_DATA_DIR : path.join(repoRoot, '.studio');
  return path.join(dir, 'github.json');
}
function loadConfig(repoRoot) {
  try { return JSON.parse(fs.readFileSync(configFile(repoRoot), 'utf8')); } catch { return null; }
}
function saveConfig(repoRoot, cfg) {
  const file = configFile(repoRoot);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, JSON.stringify(cfg, null, 2), { mode: 0o600 });
  try { fs.chmodSync(file, 0o600); } catch { /* best effort on non-posix */ }
}

/* ------------------------------------------------------------------ */
/* GitHub CLI (gh) auto-auth                                           */
/* ------------------------------------------------------------------ */

let cliCache = { at: 0, data: null };

/** Detect a locally signed-in GitHub CLI (read-only check, cached 30s). */
export function detectGhCli() {
  if (cliCache.data && Date.now() - cliCache.at < 30_000) return cliCache.data;
  let data = { available: false, login: null };
  try {
    const r = spawnSync('gh', ['auth', 'status'], {
      env: { ...process.env, PATH: augmentedPath() }, encoding: 'utf8', timeout: 5000,
    });
    const text = `${r.stdout || ''}\n${r.stderr || ''}`;
    if (/Logged in to/i.test(text)) {
      const m = text.match(/account\s+([A-Za-z0-9-]+)/i);
      data = { available: true, login: m ? m[1] : null };
    }
  } catch { /* gh not installed */ }
  cliCache = { at: Date.now(), data };
  return data;
}

/** Read the token from `gh auth token` (used only server-side when no PAT is pasted). */
export function ghCliToken() {
  return new Promise((resolve) => {
    execFile('gh', ['auth', 'token'], { env: { ...process.env, PATH: augmentedPath() }, timeout: 8000, windowsHide: true },
      (err, stdout) => resolve(err ? '' : String(stdout || '').trim()));
  });
}

/* ------------------------------------------------------------------ */
/* Helpers                                                             */
/* ------------------------------------------------------------------ */

/** Suggested Courseware repository name for a workspace folder (e.g. academicengine-courseware). */
export function defaultCoursewareRepoName(repoRoot) {
  let base = path.basename(path.resolve(String(repoRoot || 'courseware'))).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
  if (!base) base = 'courseware';
  if (base !== 'courseware' && !base.endsWith('-courseware')) base += '-courseware';
  return base.slice(0, 90);
}

/** Seed a freshly created Courseware repository with a README + .gitignore (best-effort). */
async function seedCoursewareRepo(token, owner, repo, repoRoot) {
  const pagesUrl = pagesUrlFor(owner, repo);
  const title = path.basename(path.resolve(String(repoRoot || 'Courseware')));
  const readme = `<!-- ae-courseware-readme -->
# ${title} — Courseware

Student-facing course hub published with **GitHub Pages** (source: \`main\` → \`/docs\`).

- **Live site:** ${pagesUrl}
- **Course hubs:** ${pagesUrl}courses/

Built with **AcadEng** — The Intelligence Behind Great Teaching — from the course data folder: syllabus,
lecture schedule, slides, notes, assignments, labs and practice sets. Answer keys
and private instructor files are never included.

## Publishing updates

In the app: **Settings → GitHub Pages → Build hub & publish to GitHub Pages**.
The studio rebuilds \`docs/\` from your courses, commits it to \`main\`, and GitHub
Pages serves the site from \`/docs\`.
`;
  const putFile = async (file, content, message) => {
    try {
      let sha;
      try {
        const cur = await gh(token, 'GET', `/repos/${owner}/${repo}/contents/${file}`);
        if (cur?.sha) sha = cur.sha;
        if (file === 'README.md' && cur?.content) {
          const text = Buffer.from(String(cur.content).replace(/\n/g, ''), 'base64').toString('utf8');
          const t = text.trim();
          const isDefault = text.includes('ae-courseware-readme') || (t.startsWith(`# ${repo}`) && t.length < 500);
          if (!isDefault) return; // keep a custom README
        }
      } catch { /* file missing */ }
      await gh(token, 'PUT', `/repos/${owner}/${repo}/contents/${encodeURIComponent(file)}`, {
        message, content: Buffer.from(content, 'utf8').toString('base64'), ...(sha ? { sha } : {}),
      });
    } catch { /* scaffold is best-effort — repo still created */ }
  };
  await putFile('README.md', readme, 'Initialise Courseware README');
  await putFile('.gitignore', '.DS_Store\nThumbs.db\n.studio/\nnode_modules/\n*.log\n', 'Add .gitignore');
}

export function parseRepo(input) {
  let s = String(input || '').trim();
  s = s.replace(/^https?:\/\/(www\.)?github\.com\//i, '').replace(/\.git$/i, '').replace(/\/+$/, '');
  const m = s.match(/^([A-Za-z0-9_.-]+)\/([A-Za-z0-9_.-]+)$/);
  if (!m) return null;
  return { owner: m[1], repo: m[2] };
}

export function pagesUrlFor(owner, repo) {
  const o = String(owner || ''); const r = String(repo || '');
  if (r.toLowerCase() === `${o.toLowerCase()}.github.io`) return `https://${o}.github.io/`;
  return `https://${o}.github.io/${r}/`;
}

/** Recursively list docs/ files as repo-relative posix paths (sorted, hidden files skipped). */
export function collectDocsFiles(docsRoot) {
  const out = [];
  const walk = (dir, rel) => {
    let entries = [];
    try { entries = fs.readdirSync(dir, { withFileTypes: true }); } catch { return; }
    for (const e of entries) {
      if (e.name === '.DS_Store' || e.name.startsWith('._')) continue;
      const abs = path.join(dir, e.name);
      const relPath = rel ? `${rel}/${e.name}` : e.name;
      if (e.isDirectory()) {
        if (e.name === '.git') continue;
        walk(abs, relPath);
      } else if (e.isFile()) {
        let st; try { st = fs.statSync(abs); } catch { continue; }
        out.push({ path: relPath, abs, size: st.size });
      }
    }
  };
  walk(docsRoot, '');
  return out.sort((a, b) => a.path.localeCompare(b.path));
}

async function gh(token, method, apiPath, body) {
  let res;
  try {
    res = await fetch(`${API}${apiPath}`, {
      method,
      headers: {
        Authorization: `Bearer ${token}`,
        Accept: 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28',
        'User-Agent': 'academic-engine-local',
        ...(body ? { 'Content-Type': 'application/json' } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch (e) {
    throw new HttpError(502, `Could not reach GitHub (${e?.message || 'network error'}). Check your internet connection and try again.`);
  }
  const text = await res.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch { /* non-json */ }
  if (!res.ok) {
    const status = res.status;
    const raw = data?.message || res.statusText || 'GitHub error';
    let friendly;
    if (status === 401) friendly = 'GitHub rejected the credentials (bad credentials). Sign in with `gh auth login` or paste a fresh token with repo access.';
    else if (status === 403) friendly = `GitHub refused the request: ${raw}. Check the token permissions (contents + pages write) and rate limits.`;
    else if (status === 404) friendly = 'GitHub returned 404 — the repository does not exist or the token cannot access it.';
    else if (status === 422) friendly = `GitHub rejected the request: ${raw}`;
    else friendly = `GitHub error ${status}: ${raw}`;
    const err = new HttpError(status === 401 || status === 422 ? 400 : status === 404 ? 404 : 502, friendly);
    err.githubStatus = status;
    err.githubMessage = raw;
    throw err;
  }
  return data;
}

/* ------------------------------------------------------------------ */
/* Status / connect / disconnect                                       */
/* ------------------------------------------------------------------ */

export function githubStatus(repoRoot) {
  const cfg = loadConfig(repoRoot);
  const cli = detectGhCli();
  const base = { cli, suggestedRepo: defaultCoursewareRepoName(repoRoot), workspaceName: path.basename(path.resolve(String(repoRoot || 'workspace'))) };
  if (!cfg?.token) return { connected: false, ...base };
  return {
    connected: true,
    owner: cfg.owner,
    repo: cfg.repo,
    branch: cfg.branch || cfg.defaultBranch || 'main',
    pagesPath: cfg.pagesPath || '/docs',
    hasToken: true,
    login: cfg.login || null,
    defaultBranch: cfg.defaultBranch || cfg.branch || 'main',
    repoUrl: cfg.repoUrl || `https://github.com/${cfg.owner}/${cfg.repo}`,
    pagesUrl: cfg.pagesUrl || pagesUrlFor(cfg.owner, cfg.repo),
    pagesConfigured: Boolean(cfg.pagesConfigured),
    connectedAt: cfg.connectedAt || null,
    lastPublishedAt: cfg.lastPublishedAt || null,
    lastCommit: cfg.lastCommit || null,
    lastFiles: cfg.lastFiles || null,
    ...base,
  };
}

export async function connectGitHub(repoRoot, { token, repo, createRepo = true } = {}) {
  const parsed = parseRepo(repo);
  if (!parsed) throw new HttpError(400, 'Repository must look like owner/repo (e.g. AUQIB92/Dr-Lones-Academic-Engine).');

  let cleanToken = String(token || '').trim();
  if (!cleanToken) cleanToken = await ghCliToken();
  if (!cleanToken) throw new HttpError(400, 'A GitHub token is required — paste a personal access token or sign in with `gh auth login`.');

  const user = await gh(cleanToken, 'GET', '/user');
  let info;
  try {
    info = await gh(cleanToken, 'GET', `/repos/${parsed.owner}/${parsed.repo}`);
  } catch (e) {
    if (e.githubStatus === 404 && createRepo) {
      if (String(user.login).toLowerCase() !== parsed.owner.toLowerCase()) {
        throw new HttpError(400, `Repository ${parsed.owner}/${parsed.repo} was not found. Auto-create works only under your own username (${user.login}) — create the repo on GitHub first, or change the owner.`);
      }
      await gh(cleanToken, 'POST', '/user/repos', { name: parsed.repo, private: false, auto_init: true, description: 'Courseware — course hub site built with AcadEng' });
      await seedCoursewareRepo(cleanToken, parsed.owner, parsed.repo, repoRoot);
      info = await gh(cleanToken, 'GET', `/repos/${parsed.owner}/${parsed.repo}`);
    } else throw e;
  }

  const branch = info.default_branch || 'main';
  let pagesConfigured = false;
  let pagesUrl = pagesUrlFor(parsed.owner, parsed.repo);
  let pagesPath = '/docs';
  try {
    const pg = await gh(cleanToken, 'GET', `/repos/${parsed.owner}/${parsed.repo}/pages`);
    pagesConfigured = true;
    if (pg?.html_url) pagesUrl = pg.html_url;
    if (pg?.source?.path) pagesPath = pg.source.path;
  } catch { /* Pages not enabled yet — publishing will enable main /docs */ }

  const cfg = {
    owner: parsed.owner, repo: parsed.repo, branch, pagesPath: '/docs',
    token: cleanToken, login: user.login,
    defaultBranch: branch,
    repoUrl: info.html_url || `https://github.com/${parsed.owner}/${parsed.repo}`,
    pagesUrl, pagesConfigured, connectedAt: new Date().toISOString(),
    lastPublishedAt: null, lastCommit: null, lastFiles: null,
  };
  saveConfig(repoRoot, cfg);
  return githubStatus(repoRoot);
}

export function disconnectGitHub(repoRoot) {
  try { fs.rmSync(configFile(repoRoot), { force: true }); } catch { /* ignore */ }
  return { connected: false, cli: detectGhCli() };
}

/* ------------------------------------------------------------------ */
/* Publish docs/ → <default branch> /docs + enable Pages               */
/* ------------------------------------------------------------------ */

async function remoteFileHasMarker(token, owner, repo, branch, relPath, marker) {
  try {
    const data = await gh(token, 'GET', `/repos/${owner}/${repo}/contents/${relPath.split('/').map(encodeURIComponent).join('/')}?ref=${encodeURIComponent(branch)}`);
    if (!data?.content) return false;
    const text = Buffer.from(String(data.content).replace(/\n/g, ''), 'base64').toString('utf8');
    const markers = Array.isArray(marker) ? marker : [marker];
    return markers.some((m) => text.includes(m));
  } catch { return false; }
}

// Direct uploads can bypass the hub builder and include previously copied files.
export async function checkDocsReviews(repoRoot, files) {
  const codes = new Set();
  for (const file of files) {
    const match = file.path.match(/^(?:slides|notes|assignments|competitive-exam|labs|videos)\/([a-z0-9][a-z0-9_-]{1,11})\//i);
    if (match) codes.add(match[1].toUpperCase());
  }
  for (const code of codes) {
    const quality = await scanQuality(repoRoot, code);
    assertReleaseReady(code, { blockers: quality.belowGate });
  }
}

export async function publishGitHubPages(repoRoot, opts = {}) {
  const cfg = loadConfig(repoRoot);
  if (!cfg?.token) throw new HttpError(400, 'GitHub is not connected yet — connect a repository in Settings → GitHub Pages.');
  const docsRoot = path.join(repoRoot, 'docs');
  const files = collectDocsFiles(docsRoot);
  await checkDocsReviews(repoRoot, files);
  if (!files.length) throw new HttpError(400, 'docs/ is empty — build the course hub first (“Build hub & publish”) or publish student files in Studio → Publish.');

  const { owner, repo, token } = cfg;
  const base = `/repos/${owner}/${repo}`;
  const info = await gh(token, 'GET', base);
  const branch = cfg.branch || info.default_branch || 'main';
  const pagesPath = '/docs';

  const ref = await gh(token, 'GET', `${base}/git/ref/heads/${encodeURIComponent(branch)}`);
  const baseCommitSha = ref?.object?.sha;
  if (!baseCommitSha) throw new HttpError(400, `Branch "${branch}" was not found in ${owner}/${repo}.`);
  const baseCommit = await gh(token, 'GET', `${base}/git/commits/${baseCommitSha}`);
  const baseTreeSha = baseCommit?.tree?.sha;
  if (!baseTreeSha) throw new HttpError(400, 'Could not read the repository tree.');

  // Remote docs/ snapshot (to protect a custom homepage and report overwrites)
  let remoteTree = [];
  try {
    const t = await gh(token, 'GET', `${base}/git/trees/${baseTreeSha}?recursive=1`);
    remoteTree = Array.isArray(t?.tree) ? t.tree : [];
  } catch { /* optional */ }
  const remoteFiles = new Set(remoteTree.filter((x) => x.type === 'blob' && String(x.path || '').startsWith('docs/')).map((x) => x.path));

  // Protect a custom remote docs/index.html: only overlay our generated
  // homepage (CV-driven instructor homepage or courseware landing — each
  // carries a marker) when the remote homepage is also ours (or missing).
  const GENERATED_INDEX_MARKERS = ['<!-- ae-hub-index -->', '<!-- ae-homepage -->'];
  const localIndex = files.find((f) => f.path === 'index.html');
  const localIndexText = localIndex ? await fsp.readFile(localIndex.abs, 'utf8').catch(() => '') : '';
  const localIsOurLanding = localIndex && GENERATED_INDEX_MARKERS.some((m) => localIndexText.includes(m));
  let skipLanding = false;
  if (localIsOurLanding && remoteFiles.has('docs/index.html')) {
    const remoteIsOurs = await remoteFileHasMarker(token, owner, repo, branch, 'docs/index.html', GENERATED_INDEX_MARKERS);
    if (!remoteIsOurs) skipLanding = true; // keep the repo's own portfolio homepage
  }

  // Upload blobs (bounded concurrency)
  const entries = [];
  let cursor = 0; let totalBytes = 0; const skipped = [];
  const uploadList = files.filter((f) => !(skipLanding && f.path === 'index.html'));
  if (skipLanding) skipped.push('index.html (existing repo homepage preserved)');
  const results = new Array(uploadList.length);
  const worker = async () => {
    while (cursor < uploadList.length) {
      const i = cursor++;
      const f = uploadList[i];
      const buf = await fsp.readFile(f.abs);
      if (buf.length > 50 * 1024 * 1024) throw new HttpError(400, `docs/${f.path} is larger than 50 MB — GitHub cannot accept it.`);
      totalBytes += buf.length;
      const blob = await gh(token, 'POST', `${base}/git/blobs`, { content: buf.toString('base64'), encoding: 'base64' });
      results[i] = { path: `docs/${f.path}`, mode: '100644', type: 'blob', sha: blob.sha };
    }
  };
  await Promise.all(Array.from({ length: Math.min(5, uploadList.length) }, worker));
  for (const r of results) entries.push(r);

  const tree = await gh(token, 'POST', `${base}/git/trees`, { base_tree: baseTreeSha, tree: entries });
  const message = String(opts.message || `Build course hub & publish docs/ — ${uploadList.length} files`).slice(0, 200);
  const commit = await gh(token, 'POST', `${base}/git/commits`, { message, tree: tree.sha, parents: [baseCommitSha] });
  await gh(token, 'PATCH', `${base}/git/refs/heads/${encodeURIComponent(branch)}`, { sha: commit.sha, force: false });

  // Enable / update GitHub Pages → branch + /docs (the repo's legacy main /docs setup)
  let pagesConfigured = false;
  let pagesWarning = null;
  let pagesUrl = cfg.pagesUrl || pagesUrlFor(owner, repo);
  try {
    let existing = null;
    try { existing = await gh(token, 'GET', `${base}/pages`); } catch (e) { if (e.githubStatus !== 404) throw e; }
    if (!existing) {
      const created = await gh(token, 'POST', `${base}/pages`, { build_type: 'legacy', source: { branch, path: pagesPath } });
      pagesConfigured = true;
      if (created?.html_url) pagesUrl = created.html_url;
    } else {
      if (existing?.source?.branch !== branch || existing?.source?.path !== pagesPath) {
        await gh(token, 'PUT', `${base}/pages`, { build_type: 'legacy', source: { branch, path: pagesPath } });
      }
      pagesConfigured = true;
      if (existing?.html_url) pagesUrl = existing.html_url;
    }
    try { const pg = await gh(token, 'GET', `${base}/pages`); if (pg?.html_url) pagesUrl = pg.html_url; } catch { /* fallback url */ }
  } catch (e) {
    pagesWarning = e instanceof HttpError
      ? `${e.message} The commit was pushed — in GitHub repo Settings → Pages choose “Deploy from a branch” → ${branch} → /docs.`
      : String(e?.message || e);
  }

  const publishedAt = new Date().toISOString();
  cfg.pagesConfigured = pagesConfigured; cfg.pagesUrl = pagesUrl; cfg.lastPublishedAt = publishedAt;
  cfg.lastCommit = commit.sha; cfg.lastFiles = uploadList.length; cfg.repoUrl = info.html_url || cfg.repoUrl;
  cfg.branch = branch; cfg.pagesPath = pagesPath;
  saveConfig(repoRoot, cfg);

  return {
    ok: true, owner, repo, branch, pagesPath, commit: commit.sha,
    files: uploadList.length, bytes: totalBytes, skipped,
    pagesUrl, pagesConfigured, pagesWarning, repoUrl: cfg.repoUrl, publishedAt,
  };
}
