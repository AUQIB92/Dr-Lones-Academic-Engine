'use strict';
/**
 * AcadEng — The Intelligence Behind Great Teaching. Desktop shell (Electron).
 *
 * Double-click → splash → studio. No terminal, no Docker, no browser URL.
 * The shell runs the existing local stack as child processes with Electron's
 * embedded Node (ELECTRON_RUN_AS_NODE=1):
 *   - server/index.js        loopback daemon (repo execution, 127.0.0.1)
 *   - Next.js standalone     the studio UI (127.0.0.1)
 * All writable state (SQLite DB, uploads, secrets, logs) lives in the OS
 * app-data dir — the .app bundle itself is read-only. The *workspace*
 * (syllabi/, Slides/, textbooks…) is a user folder the instructor picks once;
 * it is persisted in settings and can be changed any time from the File menu
 * (servers restart against the new folder).
 */
const { app, BrowserWindow, Menu, dialog, ipcMain, nativeTheme, shell } = require('electron');
const { spawn, spawnSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');

const {
  PREFERRED_UI_PORT, PREFERRED_DAEMON_PORT, pickPort,
  looksLikeWorkspace, scaffoldWorkspace, readSettings, writeSettings, isScaffoldPreamble,
} = require('./lib/core.cjs');

// Friendly app-data folder: ~/Library/Application Support/AcadEng/ (legacy data migrated on first boot)
app.setName('AcadEng');

// Native macOS About panel (app menu → About AcadEng).
if (process.platform === 'darwin') {
  app.setAboutPanelOptions({
    applicationName: 'AcadEng',
    applicationVersion: app.getVersion(),
    version: app.getVersion(),
    copyright: '© Dr. Lone — AcadEng',
    credits: 'The Intelligence Behind Great Teaching.\nA local-first academic studio for courses, lectures, assignments and publishing.\nYour files are saved locally. Connected AI and voice services may process course content online.',
  });
}

const isPackaged = app.isPackaged;
const DESKTOP_DIR = __dirname;
const LOCAL_UI_DIR = path.resolve(DESKTOP_DIR, '..');
/** Bundled runtime: packaged → resources/; dev → desktop/resources (prepare-resources.mjs) or ../web. */
const RESOURCES_DIR = isPackaged ? process.resourcesPath : path.join(DESKTOP_DIR, 'resources');
const PRELOAD = path.join(DESKTOP_DIR, 'preload.cjs');
const SPLASH = path.join(DESKTOP_DIR, 'splash.html');

const userDataDir = () => app.getPath('userData');
const dataDir = () => path.join(userDataDir(), 'studio-data');
const prompt2renderDataDir = () => path.join(userDataDir(), 'Prompt2Render');
const settingsFile = () => path.join(userDataDir(), 'settings.json');
const tokenFile = () => path.join(dataDir(), '.daemon.json');
const logFile = () => path.join(dataDir(), 'logs', 'app.log');

let logStream = null;
function log(...args) {
  const line = `[${new Date().toISOString()}] ${args.join(' ')}`;
  // eslint-disable-next-line no-console
  console.log(line);
  try { logStream?.write(line + '\n'); } catch { /* logging is best-effort */ }
}

/** Provision bundled Prompt2Render source into writable app data. Keep its
 * virtualenv, project work, secrets and downloaded models across app upgrades. */
function ensurePrompt2Render() {
  const seed = path.join(RESOURCES_DIR, 'prompt2render-seed');
  const devRepo = path.resolve(LOCAL_UI_DIR, '..', 'Prompt2Render-code');
  const dest = prompt2renderDataDir();
  const configured = process.env.PROMPT2RENDER_CODE_HOME;
  if (configured && fs.existsSync(path.join(configured, 'prompt2render.py'))) return configured;
  const source = fs.existsSync(path.join(seed, 'prompt2render.py')) ? seed
    : fs.existsSync(path.join(devRepo, 'prompt2render.py')) ? devRepo : null;
  if (!source) return process.env.PROMPT2RENDER_CODE_HOME || '';
  fs.mkdirSync(dest, { recursive: true });
  fs.cpSync(source, dest, {
    recursive: true,
    force: true,
    filter: (src) => !src.includes(`${path.sep}__pycache__${path.sep}`)
      && !src.includes(`${path.sep}.venv${path.sep}`)
      && !src.includes(`${path.sep}projects${path.sep}`)
      && !src.includes(`${path.sep}models${path.sep}`)
      && !src.includes(`${path.sep}kokoro${path.sep}`)
      && !src.endsWith(`${path.sep}.env`),
  });
  log(`[Prompt2Render] engine source ready in app data (${dest})`);
  return dest;
}

function migrateLegacyUserData() {
  // One-time migration from the pre-rebrand "Acadexa" and "Academic Engine"
  // data folders so existing workspaces, databases and settings continue to
  // work under AcadEng.
  try {
    const appData = app.getPath('appData');
    const newDir = app.getPath('userData');
    const candidates = [
      path.join(appData, 'Acadexa'),
      path.join(appData, 'Academic Engine'),
      ...(process.platform === 'linux' ? [path.join(appData, 'academic-engine')] : []),
    ];
    const hasNewData = fs.existsSync(path.join(newDir, 'settings.json')) || fs.existsSync(path.join(newDir, 'studio-data'));
    if (hasNewData) return;
    const legacy = candidates.find((d) => d !== newDir && fs.existsSync(d));
    if (!legacy) return;
    fs.mkdirSync(newDir, { recursive: true });
    for (const name of ['settings.json', 'studio-data']) {
      const src = path.join(legacy, name);
      if (fs.existsSync(src)) fs.cpSync(src, path.join(newDir, name), { recursive: true, dereference: false, force: false });
    }
    // eslint-disable-next-line no-console
    console.log(`[${new Date().toISOString()}] [data] migrated legacy app data from ${legacy} → ${newDir}`);
  } catch (e) {
    // eslint-disable-next-line no-console
    console.log(`[${new Date().toISOString()}] [data] legacy migration skipped: ${e.message}`);
  }
}

function ensureDirs() {
  for (const d of [dataDir(), path.join(dataDir(), 'files'), path.join(dataDir(), 'logs')]) {
    fs.mkdirSync(d, { recursive: true });
  }
  logStream = fs.createWriteStream(logFile(), { flags: 'a' });
}

/* ------------------------------------------------------------------ */
/* Runtime resolution                                                  */
/* ------------------------------------------------------------------ */

function resolveRuntime() {
  const bundledWeb = path.join(RESOURCES_DIR, 'web');
  const bundledServer = path.join(RESOURCES_DIR, 'server');
  if (isPackaged || fs.existsSync(path.join(bundledWeb, 'server.js'))) {
    return {
      kind: 'standalone',
      webDir: bundledWeb,
      webEntry: path.join(bundledWeb, 'server.js'),
      daemonEntry: path.join(bundledServer, 'index.js'),
      prismaDir: path.join(RESOURCES_DIR, 'prisma'),
    };
  }
  // Dev fallback: repo checkout — `next start` from web/ (npm run desktop:prepare not yet run
  // or stale). prepare-resources.mjs produces the standalone layout for real builds.
  const webDir = path.join(LOCAL_UI_DIR, 'web');
  return {
    kind: 'next-start',
    webDir,
    webEntry: path.join(webDir, 'node_modules', 'next', 'dist', 'bin', 'next'),
    daemonEntry: path.join(LOCAL_UI_DIR, 'server', 'index.js'),
    prismaDir: path.join(webDir, 'prisma'),
  };
}

function resolvePrismaCli(runtime) {
  const candidates = [
    path.join(runtime.prismaDir, 'node_modules', 'prisma', 'build', 'index.js'),
    path.join(runtime.webDir, 'node_modules', 'prisma', 'build', 'index.js'),
    path.join(LOCAL_UI_DIR, 'web', 'node_modules', 'prisma', 'build', 'index.js'),
  ];
  return candidates.find((c) => fs.existsSync(c)) || null;
}

function resolveSchema(runtime) {
  const candidates = [
    path.join(runtime.prismaDir, 'schema.prisma'),
    path.join(runtime.webDir, 'prisma', 'schema.prisma'),
  ];
  return candidates.find((c) => fs.existsSync(c)) || null;
}

/** Create the SQLite DB on first run (prisma db push), else seed-copy fallback. */
function ensureDatabase(runtime, databaseUrl) {
  const dbPath = databaseUrl.replace(/^file:/, '');
  if (fs.existsSync(dbPath) && fs.statSync(dbPath).size > 0) return;
  const cli = resolvePrismaCli(runtime);
  const schema = resolveSchema(runtime);
  if (cli && schema) {
    log('[db] first run: creating local database via prisma db push…');
    const r = spawnSync(process.execPath, [cli, 'db', 'push', '--skip-generate', `--schema=${schema}`], {
      cwd: path.dirname(schema),
      env: { ...process.env, ELECTRON_RUN_AS_NODE: '1', DATABASE_URL: databaseUrl },
      encoding: 'utf8',
      timeout: 120_000,
    });
    if (r.status === 0 && fs.existsSync(dbPath)) { log('[db] database ready'); return; }
    log(`[db] prisma db push failed (status ${r.status}): ${String(r.stderr || r.stdout || '').slice(0, 600)}`);
  }
  const seed = path.join(runtime.prismaDir, 'studio-seed.db');
  if (fs.existsSync(seed)) {
    fs.copyFileSync(seed, dbPath);
    log('[db] database initialised from bundled seed');
    return;
  }
  throw new Error('Could not create the local database. See the app log in Settings → Data folder.');
}

/* ------------------------------------------------------------------ */
/* Workspace                                                           */
/* ------------------------------------------------------------------ */

/**
 * Seed the repo's .claude skill library into a workspace that doesn't have
 * one, so the terminal works out of the box for any instructor folder.
 * Never overwrites an existing .claude/skills.
 */
function ensureSkillsSeed(workspace) {
  if (!workspace) return;

  const candidates = [path.join(RESOURCES_DIR, 'skills-seed'), path.resolve(LOCAL_UI_DIR, '..')];
  const seed = candidates.find((c) => fs.existsSync(path.join(c, '.claude', 'skills')));
  if (!seed) { log('[skills] no skill seed available'); return; }
  const dest = path.join(workspace, '.claude');
  if (fs.existsSync(path.join(dest, 'skills'))) {
    const research = path.join('skills', 'research-project', 'SKILL.md');
    try {
      if (fs.existsSync(path.join(seed, '.claude', research)) && !fs.existsSync(path.join(dest, research))) {
        fs.mkdirSync(path.dirname(path.join(dest, research)), { recursive: true });
        fs.copyFileSync(path.join(seed, '.claude', research), path.join(dest, research), fs.constants.COPYFILE_EXCL);
      }
    } catch (err) { log('[skills] research skill installation skipped: ' + err.message); }
    const rel = path.join('skills', 'course-explainer-video', 'SKILL.md');
    const target = path.join(dest, rel);
    const source = path.join(seed, '.claude', rel);
    // Upgrade only the unmodified previous release. Preserve instructor edits.
    try {
      if (!fs.existsSync(source)) return;
      if (fs.existsSync(target)) {
        const digest = require('node:crypto').createHash('sha256').update(fs.readFileSync(target)).digest('hex');
        if (digest !== '80f8374987a0ae4c9e04f63a0a80e54de29ac6e682e53a85af4c3d65544b84cc' && digest !== '6a259369d08d9a8a713803f9366f457025e0d658a41544aba97ccb434793a3c9' && digest !== '1414a4189ddedc0be8240474f723a6e29176b8cd9ff3988eb64266d2eeb8a6f4' && digest !== '845e5cb685295573ddbc206438d3486560ecaeec0f8b2e109d62a43071ff514c') return;
      }
      fs.mkdirSync(path.dirname(target), { recursive: true });
      fs.copyFileSync(source, target);
    } catch (err) { log('[skills] video skill update skipped: ' + err.message); }
    return;
  }
  fs.mkdirSync(dest, { recursive: true });
  fs.cpSync(path.join(seed, '.claude', 'skills'), path.join(dest, 'skills'), { recursive: true });
  for (const sub of ['rules', 'agents', 'references', 'scripts', 'hooks', 'output-styles', 'settings.json']) {
    const from = path.join(seed, '.claude', sub);
    if (fs.existsSync(from)) fs.cpSync(from, path.join(dest, sub), { recursive: true });
  }
  const claudeMd = path.join(seed, 'CLAUDE.md');
  if (fs.existsSync(claudeMd) && !fs.existsSync(path.join(workspace, 'CLAUDE.md'))) fs.copyFileSync(claudeMd, path.join(workspace, 'CLAUDE.md'));
  log(`[skills] seeded .claude/skills into workspace from ${seed}`);
}

/**
 * Install the repo's real Preambles/header.tex (same one the terminal skills
 * compile with) over the generic scaffold placeholder. Never overwrites a
 * preamble the instructor has customised.
 */
function ensurePreambleSeed(workspace) {
  if (!workspace) return;
  const headerPath = path.join(workspace, 'Preambles', 'header.tex');
  let existing = '';
  try { existing = fs.readFileSync(headerPath, 'utf8'); } catch { /* missing */ }
  if (!isScaffoldPreamble(existing)) return;
  const candidates = [path.join(RESOURCES_DIR, 'preamble-seed'), path.resolve(LOCAL_UI_DIR, '..')];
  const seed = candidates.find((c) => fs.existsSync(path.join(c, 'Preambles', 'header.tex')));
  if (!seed) { log('[preamble] no preamble seed available'); return; }
  fs.mkdirSync(path.join(workspace, 'Preambles'), { recursive: true });
  fs.copyFileSync(path.join(seed, 'Preambles', 'header.tex'), headerPath);
  for (const extra of ['CUL.png', 'README.md']) {
    const from = path.join(seed, 'Preambles', extra);
    if (fs.existsSync(from) && !fs.existsSync(path.join(workspace, 'Preambles', extra))) fs.copyFileSync(from, path.join(workspace, 'Preambles', extra));
  }
  const seedBib = path.join(seed, 'Bibliography_base.bib');
  if (fs.existsSync(seedBib)) {
    const bibPath = path.join(workspace, 'Bibliography_base.bib');
    let bibText = '';
    try { bibText = fs.readFileSync(bibPath, 'utf8'); } catch { /* missing */ }
    if (!bibText.trim() || bibText.includes('Shared bibliography — add entries')) fs.copyFileSync(seedBib, bibPath);
  }
  log('[preamble] installed the repo Preambles/header.tex into workspace');
}

async function askUserForWorkspace() {
  const home = app.getPath('documents');
  const suggested = path.join(home, 'AcadEng');
  const { response } = await dialog.showMessageBox({
    type: 'question',
    buttons: ['Create new workspace', 'Choose an existing folder…', 'Quit'],
    defaultId: 0,
    cancelId: 2,
    title: 'AcadEng',
    message: 'Where should your courses live?',
    detail: `Your files are saved locally. Connected AI and voice services may process course content online.\n\n“Create new workspace” makes ${suggested} with a ready-to-use course structure. Or choose a folder you already use.`,
  });
  if (response === 2) return null;
  if (response === 0) {
    scaffoldWorkspace(suggested);
    return suggested;
  }
  const picked = await dialog.showOpenDialog({
    title: 'Choose your AcadEng workspace folder',
    properties: ['openDirectory', 'createDirectory'],
    defaultPath: home,
  });
  if (picked.canceled || !picked.filePaths[0]) return null;
  scaffoldWorkspace(picked.filePaths[0]);
  return picked.filePaths[0];
}

async function resolveWorkspace() {
  const fromEnv = process.env.AE_WORKSPACE || process.env.REPO_ROOT;
  if (fromEnv) { scaffoldWorkspace(fromEnv); return fromEnv; }
  const settings = readSettings(settingsFile());
  if (settings.workspace && fs.existsSync(settings.workspace)) return settings.workspace;
  if (!isPackaged) {
    const repoRoot = path.resolve(LOCAL_UI_DIR, '..');
    if (looksLikeWorkspace(repoRoot)) return repoRoot; // developer checkout: zero friction
  }
  const picked = await askUserForWorkspace();
  return picked;
}

async function changeWorkspace(win) {
  const picked = await dialog.showOpenDialog(win, {
    title: 'Choose workspace folder',
    properties: ['openDirectory', 'createDirectory'],
  });
  if (picked.canceled || !picked.filePaths[0]) return null;
  const dir = picked.filePaths[0];
  scaffoldWorkspace(dir);
  ensureSkillsSeed(dir);
  ensurePreambleSeed(dir);
  writeSettings(settingsFile(), { ...readSettings(settingsFile()), workspace: dir });
  log(`[workspace] switched to ${dir} — restarting local servers`);
  await restartServers();
  return dir;
}

async function createWorkspace(win) {
  const suggested = path.join(app.getPath('documents'), 'AcadEng');
  const picked = await dialog.showSaveDialog(win, {
    title: 'New workspace folder',
    defaultPath: suggested,
    buttonLabel: 'Create workspace',
  });
  if (picked.canceled || !picked.filePath) return null;
  const dir = picked.filePath;
  scaffoldWorkspace(dir);
  ensureSkillsSeed(dir);
  ensurePreambleSeed(dir);
  writeSettings(settingsFile(), { ...readSettings(settingsFile()), workspace: dir });
  log(`[workspace] created ${dir} — restarting local servers`);
  await restartServers();
  return dir;
}

/* ------------------------------------------------------------------ */
/* Servers                                                             */
/* ------------------------------------------------------------------ */

let children = [];
let current = { workspace: null, uiPort: null, daemonPort: null, runtime: null };

function spawnLogged(label, cmd, args, opts) {
  const child = spawn(cmd, args, { stdio: ['ignore', 'pipe', 'pipe'], ...opts });
  const prefix = (buf) => {
    for (const line of String(buf).split(/\r?\n/)) if (line.trim()) log(`[${label}] ${line}`);
  };
  child.stdout.on('data', prefix);
  child.stderr.on('data', prefix);
  child.on('error', (err) => log(`[${label}] failed to start: ${err.message}`));
  child.on('exit', (code, signal) => log(`[${label}] exited code=${code} signal=${signal || ''}`));
  children.push(child);
  return child;
}

function killChildren() {
  for (const c of children) { try { c.kill('SIGTERM'); } catch { /* gone */ } }
  const snapshot = children;
  children = [];
  setTimeout(() => { for (const c of snapshot) { try { c.kill('SIGKILL'); } catch { /* gone */ } } }, 2500).unref();
}

async function startServers(workspace) {
  const runtime = resolveRuntime();
  current.runtime = runtime;
  const uiPick = await pickPort(process.env.PORT ? Number(process.env.PORT) : PREFERRED_UI_PORT);
  let daemonPick = await pickPort(process.env.DAEMON_PORT ? Number(process.env.DAEMON_PORT) : PREFERRED_DAEMON_PORT);
  if (daemonPick.port === uiPick.port) daemonPick = await pickPort(0);
  current.workspace = workspace;
  current.uiPort = uiPick.port;
  current.daemonPort = daemonPick.port;
  if (!uiPick.preferred) log(`[ports] ${PREFERRED_UI_PORT} busy — studio on ${uiPick.port}`);

  const databaseUrl = `file:${path.join(dataDir(), 'studio.db')}`;
  ensureDatabase(runtime, databaseUrl);
  const prompt2renderHome = ensurePrompt2Render();

  const baseEnv = {
    ...process.env,
    ELECTRON_RUN_AS_NODE: '1',
    NODE_ENV: 'production',
    REPO_ROOT: workspace,
    STUDIO_DATA_DIR: dataDir(),
    DATABASE_URL: databaseUrl,
    LOCAL_UI_TOKEN_FILE: tokenFile(),
    LOCAL_AUTH_FALLBACK: '1',
    ...(prompt2renderHome ? { PROMPT2RENDER_CODE_HOME: prompt2renderHome } : {}),
  };
  try { fs.rmSync(tokenFile(), { force: true }); } catch { /* stale from last run */ }

  spawnLogged('daemon', process.execPath, [runtime.daemonEntry], {
    cwd: path.dirname(runtime.daemonEntry),
    env: { ...baseEnv, PORT: String(daemonPick.port), LOCAL_UI_QUIET: '1' },
  });

  if (runtime.kind === 'standalone') {
    // Bundled deps ship as web/nm (electron-builder strips node_modules from
    // extraResources); NODE_PATH makes require('next') & friends resolve.
    const nmPath = path.join(runtime.webDir, 'nm');
    const nodePath = fs.existsSync(nmPath) ? [nmPath, baseEnv.NODE_PATH].filter(Boolean).join(path.delimiter) : baseEnv.NODE_PATH;
    spawnLogged('studio', process.execPath, [runtime.webEntry], {
      cwd: runtime.webDir,
      env: { ...baseEnv, PORT: String(uiPick.port), HOSTNAME: '127.0.0.1', NODE_PATH: nodePath },
    });
  } else {
    spawnLogged('studio', process.execPath, [runtime.webEntry, 'start', '-H', '127.0.0.1', '-p', String(uiPick.port)], {
      cwd: runtime.webDir,
      env: baseEnv,
    });
  }
  return { uiPort: uiPick.port, daemonPort: daemonPick.port };
}

async function restartServers() {
  killChildren();
  await new Promise((r) => setTimeout(r, 900));
  const workspace = readSettings(settingsFile()).workspace || current.workspace;
  await startServers(workspace);
  await waitForReady(current.uiPort, current.daemonPort);
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.loadURL(`http://127.0.0.1:${current.uiPort}/studio/`);
  }
}

async function waitForReady(uiPort, daemonPort, timeoutMs = 60_000) {
  const deadline = Date.now() + timeoutMs;
  let daemonOk = false;
  while (Date.now() < deadline) {
    try {
      const info = JSON.parse(fs.readFileSync(tokenFile(), 'utf8'));
      const res = await fetch(`http://127.0.0.1:${info.port}/api/health`, {
        headers: { 'x-session-token': info.token },
      });
      if (res.ok) { daemonOk = true; break; }
    } catch { /* daemon not up yet */ }
    await new Promise((r) => setTimeout(r, 300));
  }
  if (!daemonOk) throw new Error('The local engine (daemon) did not start. Check Doctor in the app after opening, or the log file in the app data folder.');
  const webDeadline = Date.now() + timeoutMs;
  while (Date.now() < webDeadline) {
    try {
      const res = await fetch(`http://127.0.0.1:${uiPort}/studio/`, { redirect: 'manual' });
      if (res.status < 500) return;
    } catch { /* web not up yet */ }
    await new Promise((r) => setTimeout(r, 400));
  }
  throw new Error('The studio UI did not start. Check the app log (Settings → Data folder).');
}

/* ------------------------------------------------------------------ */
/* Windows                                                             */
/* ------------------------------------------------------------------ */

let mainWindow = null;
let splashWindow = null;

function stage(key) {
  if (splashWindow && !splashWindow.isDestroyed()) splashWindow.webContents.send('ae:stage', key);
}

function createSplash() {
  splashWindow = new BrowserWindow({
    width: 520, height: 380, resizable: false, movable: true,
    frame: false,
    show: false,
    backgroundColor: '#0b1220',
    webPreferences: { preload: PRELOAD, contextIsolation: true, sandbox: true, nodeIntegration: false },
  });
  splashWindow.loadFile(SPLASH);
  splashWindow.once('ready-to-show', () => splashWindow.show());
  splashWindow.on('closed', () => { splashWindow = null; });
}

function createMainWindow(saved) {
  const bounds = (saved && saved.width) ? saved : { width: 1440, height: 920 };
  const isMac = process.platform === 'darwin';
  mainWindow = new BrowserWindow({
    ...bounds,
    minWidth: 1040, minHeight: 660,
    show: false,
    // macOS: vibrant, translucent window behind the web UI (under-window material).
    backgroundColor: isMac ? '#00000000' : (nativeTheme.shouldUseDarkColors ? '#020617' : '#f7f5f0'),
    title: 'AcadEng — The Intelligence Behind Great Teaching.',
    icon: process.platform === 'darwin' ? undefined : path.join(DESKTOP_DIR, 'build', 'icon.png'),
    ...(isMac
      ? {
          titleBarStyle: 'hiddenInset',
          trafficLightPosition: { x: 18, y: 18 },
          vibrancy: 'under-window',
          visualEffectState: 'active',
        }
      : { autoHideMenuBar: false }),
    webPreferences: {
      preload: PRELOAD,
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      spellcheck: false,
      plugins: true, // Chromium PDF viewer — inline PDF previews (slides/notes/assignments)
    },
  });

  const saveBounds = () => {
    if (!mainWindow || mainWindow.isDestroyed()) return;
    const b = mainWindow.getBounds();
    writeSettings(settingsFile(), { ...readSettings(settingsFile()), window: b });
  };
  mainWindow.on('resize', saveBounds);
  mainWindow.on('move', saveBounds);
  mainWindow.once('ready-to-show', () => {
    mainWindow.show();
    if (splashWindow && !splashWindow.isDestroyed()) splashWindow.close();
  });
  mainWindow.on('closed', () => { mainWindow = null; });

  // Keep everything inside the local studio; send real web links to the browser.
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:\/\//i.test(url) && !url.startsWith(`http://127.0.0.1:${current.uiPort}`)) {
      shell.openExternal(url).catch(() => {});
    }
    return { action: 'deny' };
  });
  mainWindow.webContents.on('will-navigate', (event, url) => {
    if (!url.startsWith('http://127.0.0.1:')) {
      event.preventDefault();
      shell.openExternal(url).catch(() => {});
    }
  });

  mainWindow.loadURL(`http://127.0.0.1:${current.uiPort}/studio/`);
}

/* ------------------------------------------------------------------ */
/* Menu + IPC                                                          */
/* ------------------------------------------------------------------ */

function buildMenu() {
  const isMac = process.platform === 'darwin';
  const template = [
    ...(isMac ? [{
      label: app.name,
      submenu: [
        { role: 'about' },
        { type: 'separator' },
        { role: 'services' },
        { type: 'separator' },
        { role: 'hide' }, { role: 'hideOthers' }, { role: 'unhide' },
        { type: 'separator' }, { role: 'quit' },
      ],
    }] : []),
    {
      label: 'File',
      submenu: [
        { label: 'Open Workspace…', accelerator: 'CmdOrCtrl+O', click: () => { changeWorkspace(mainWindow).catch((e) => log(e.message)); } },
        { label: 'New Workspace…', click: () => { createWorkspace(mainWindow).catch((e) => log(e.message)); } },
        { label: isMac ? 'Reveal Workspace in Finder' : 'Show Workspace in Folder', click: () => { if (current.workspace) shell.showItemInFolder(current.workspace); } },
        { type: 'separator' },
        ...(isMac ? [{ role: 'close' }] : [{ role: 'quit' }]),
      ],
    },
    { label: 'Edit', submenu: [{ role: 'undo' }, { role: 'redo' }, { type: 'separator' }, { role: 'cut' }, { role: 'copy' }, { role: 'paste' }, { role: 'selectAll' }] },
    {
      label: 'View',
      submenu: [
        { label: 'Settings…', accelerator: 'CmdOrCtrl+,', click: () => mainWindow?.webContents.send('ae:menu-action', 'settings') },
        { label: 'Reload Studio', accelerator: 'CmdOrCtrl+R', click: () => mainWindow?.reload() },
        { label: 'Toggle Lecture Preview', accelerator: 'CmdOrCtrl+J', click: () => mainWindow?.webContents.send('ae:menu-action', 'toggle-preview') },
        { label: 'Command Palette', accelerator: 'CmdOrCtrl+K', click: () => mainWindow?.webContents.send('ae:menu-action', 'open-palette') },
        { type: 'separator' },
        { role: 'zoomIn' }, { role: 'zoomOut' }, { role: 'resetZoom' },
        { role: 'togglefullscreen' },
        ...(!isPackaged ? [{ role: 'toggleDevTools' }] : []),
      ],
    },
    // Standard macOS Window menu: Minimize, Zoom, Bring All to Front.
    ...(isMac ? [{ role: 'windowMenu' }] : []),
    {
      label: 'Help',
      submenu: [
        {
          label: 'Keyboard Shortcuts',
          click: () => dialog.showMessageBox(mainWindow, {
            type: 'info',
            title: 'Keyboard Shortcuts',
            message: [
              (isMac ? '⌘K' : 'Ctrl+K') + ' — Find actions and courses',
              (isMac ? '⌘,' : 'Ctrl+,') + ' — Settings',
              (isMac ? '⌘J' : 'Ctrl+J') + ' — Open or close lecture preview',
              (isMac ? '⌘O' : 'Ctrl+O') + ' — Open a workspace folder',
              (isMac ? '⌘R' : 'Ctrl+R') + ' — Reload Studio',
            ].join('\n'),
          }).catch(() => {}),
        },
        { label: 'Open App Log Folder', click: () => shell.openPath(path.join(dataDir(), 'logs')).catch(() => {}) },
        ...(!isMac ? [{
          label: 'About…',
          click: () => dialog.showMessageBox(mainWindow, {
            type: 'info',
            title: 'About AcadEng',
            message: `AcadEng ${app.getVersion()}\nThe Intelligence Behind Great Teaching.\n\nYour files are saved locally. Connected AI and voice services may process course content online.`,
          }).catch(() => {}),
        }] : []),
      ],
    },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

function registerIpc() {
  ipcMain.handle('ae:choose-workspace', async () => changeWorkspace(mainWindow));
  ipcMain.handle('ae:create-workspace', async () => createWorkspace(mainWindow));
  ipcMain.handle('ae:workspace', async () => current.workspace);
  ipcMain.handle('ae:reveal-path', async (_evt, p) => {
    const target = p && fs.existsSync(p) ? p : current.workspace;
    if (target) shell.showItemInFolder(target);
    return target;
  });
  ipcMain.handle('ae:open-external', async (_evt, url) => {
    if (/^https?:\/\//i.test(String(url || ''))) await shell.openExternal(url);
    return true;
  });
}

/* ------------------------------------------------------------------ */
/* Boot                                                                */
/* ------------------------------------------------------------------ */

async function boot() {
  if (!app.requestSingleInstanceLock()) {
    app.quit();
    return;
  }
  migrateLegacyUserData();
  ensureDirs();
  registerIpc();
  buildMenu();
  createSplash();
  app.on('second-instance', () => {
    if (mainWindow) { if (mainWindow.isMinimized()) mainWindow.restore(); mainWindow.focus(); }
  });

  stage('workspace');
  let workspace = await resolveWorkspace();
  if (!workspace) {
    log('[workspace] no workspace chosen — quitting');
    app.quit();
    return;
  }
  writeSettings(settingsFile(), { ...readSettings(settingsFile()), workspace });
  ensureSkillsSeed(workspace);
  ensurePreambleSeed(workspace);
  log(`[workspace] ${workspace}`);

  stage('tools');
  const toolPath = [
    path.join(dataDir(), 'toolchain', 'bin'),
    path.join(dataDir(), 'toolchain', 'venv', process.platform === 'win32' ? 'Scripts' : 'bin'),
    process.env.PATH,
  ].filter(Boolean).join(path.delimiter);
  const tools = ['xelatex', 'claude', 'codex', 'opencode']
    .map((t) => {
      const r = spawnSync(process.platform === 'win32' ? 'where' : 'which', [t], { encoding: 'utf8', env: { ...process.env, PATH: toolPath } });
      return `${t}:${r.status === 0 ? 'found' : 'missing'}`;
    })
    .join(' ');
  log(`[tools] ${tools} (Doctor in the studio explains any missing tool)`);

  stage('database');
  stage('daemon');
  const { uiPort } = await startServers(workspace);

  stage('studio');
  await waitForReady(uiPort, current.daemonPort);

  stage('ready');
  const settings = readSettings(settingsFile());
  createMainWindow(settings.window);
  log(`[studio] ready at http://127.0.0.1:${uiPort}/studio/`);
}

app.whenReady().then(() => {
  boot().catch((err) => {
    log(`[fatal] ${err.stack || err.message}`);
    splashWindow?.hide();
    dialog.showErrorBox(
      'AcadEng — startup problem',
      `${err.message}\n\nThe log is at:\n${logFile()}`,
    );
    app.quit();
  });
});

app.on('before-quit', () => killChildren());
for (const sig of ['SIGTERM', 'SIGINT']) {
  process.on(sig, () => { killChildren(); app.quit(); });
}
app.on('window-all-closed', () => {
  // macOS convention: closing the window keeps the app (and local servers) warm
  // in the Dock; ⌘Q is what actually quits and stops the servers.
  if (process.platform === 'darwin') return;
  killChildren();
  app.quit();
});
app.on('activate', () => {
  // Dock click re-opens the studio window.
  if (!mainWindow && current.uiPort) createMainWindow(readSettings(settingsFile()).window);
});
