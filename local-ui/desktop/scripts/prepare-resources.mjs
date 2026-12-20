/**
 * Build the bundled runtime that electron-builder ships as extraResources:
 *
 *   desktop/resources/
 *     web/       Next.js standalone output (server.js + traced node_modules)
 *     server/    the loopback execution daemon (../server)
 *     prisma/    schema + prisma CLI + engines + a pre-initialised seed DB
 *
 * Run on the target OS (CI matrix does macOS/Windows/Linux): Prisma engines
 * are platform-specific, so resources must be prepared natively per platform.
 *
 * Usage: node scripts/prepare-resources.mjs [--skip-build]
 */
import { createRequire } from 'node:module';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import https from 'node:https';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const desktopDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const localUiDir = path.resolve(desktopDir, '..');
const webDir = path.join(localUiDir, 'web');
const resourcesDir = path.join(desktopDir, 'resources');
const skipBuild = process.argv.includes('--skip-build');

function run(cmd, args, opts = {}) {
  console.log(`[prepare] ${cmd} ${args.join(' ')}`);
  // Windows: npm is npm.cmd — spawnSync without a shell fails with status
  // null (ENOENT) there, which broke the CI Windows leg.
  const r = spawnSync(cmd, args, { stdio: 'inherit', shell: process.platform === 'win32', ...opts });
  if (r.status !== 0) throw new Error(`${cmd} ${args.join(' ')} failed with ${r.status}${r.error ? `: ${r.error.message}` : ''}`);
}

function copy(src, dest) {
  if (!fs.existsSync(src)) { console.log(`[prepare] skip missing ${src}`); return; }
  // dereference: Next standalone output contains ABSOLUTE symlinks into the
  // build machine's sources (e.g. .next/node_modules/@prisma/client-<hash>).
  // Shipped as-is they dangle on the user's machine -> 500s. Always copy real files.
  fs.cpSync(src, dest, {
    recursive: true, dereference: true,
    // Next tracing can include local sessions, daemon tokens and uploaded files.
    filter: file => !['.data', '.daemon.json', '.env', '.env.local', '.env.production', '.env.production.local', 'auth-secret'].includes(path.basename(file)),
  });
  console.log(`[prepare] ${path.relative(localUiDir, src)} → ${path.relative(localUiDir, dest)}`);
}

function downloadFile(url, dest, redirects = 5) {
  return new Promise((resolve, reject) => {
    https.get(url, (res) => {
      if (res.statusCode >= 300 && res.statusCode < 400 && res.headers.location && redirects > 0) {
        res.resume();
        return resolve(downloadFile(res.headers.location, dest, redirects - 1));
      }
      if (res.statusCode !== 200) {
        res.resume();
        return reject(new Error(`Download failed (${res.statusCode}) ${url}`));
      }
      const f = fs.createWriteStream(dest);
      res.pipe(f);
      f.on('finish', () => f.close(resolve));
      f.on('error', reject);
    }).on('error', reject);
  });
}

// Cross-build support: when packaging for a platform/arch different from this
// host (e.g. Windows NSIS or Intel Mac DMG built on an ARM Mac), the traced
// node_modules only contains the host's Sharp binaries. Fetch the target's
// @img/sharp-* + @img/sharp-libvips-* packages so every build is correct on
// any host. No-op when the packages are already present (native CI builds).
async function ensureSharpForTarget(target) {
  if (!target) return;
  const plat = { 'darwin-arm64': 'darwin-arm64', 'darwin-x64': 'darwin-x64', 'win32-x64': 'win32-x64', 'linux-x64': 'linux-x64', 'linux-arm64': 'linux-arm64' }[target];
  if (!plat) throw new Error(`prepare-resources: unknown --target ${target}`);
  const imgDir = path.join(resourcesDir, 'web', 'nm', '@img');
  const readVer = (p, fallback) => {
    try { return JSON.parse(fs.readFileSync(p, 'utf8')).version || fallback; } catch { return fallback; }
  };
  const sharpVer = readVer(path.join(resourcesDir, 'web', 'nm', 'sharp', 'package.json'), '0.35.6');
  const libvipsVer = readVer(path.join(imgDir, 'sharp-libvips-darwin-arm64', 'package.json'), '1.3.5');
  for (const [pkg, ver] of [[`sharp-${plat}`, sharpVer], [`sharp-libvips-${plat}`, libvipsVer]]) {
    // Windows Sharp already ships libvips inside the native package.
    if (plat === 'win32-x64' && pkg.startsWith('sharp-libvips-')) continue;
    const dest = path.join(imgDir, pkg);
    if (fs.existsSync(path.join(dest, 'package.json'))) {
      console.log(`[prepare] @img/${pkg} already present`);
      continue;
    }
    const url = `https://registry.npmjs.org/@img/${pkg}/-/${pkg}-${ver}.tgz`;
    const tmp = path.join(resourcesDir, `.cross-${pkg}.tgz`);
    const out = path.join(resourcesDir, `.cross-${pkg}`);
    console.log(`[prepare] fetching @img/${pkg}@${ver} for target ${target}`);
    await downloadFile(url, tmp);
    fs.mkdirSync(out, { recursive: true });
    const r = spawnSync('tar', ['-xzf', tmp, '-C', out], { stdio: 'inherit' });
    if (r.status !== 0) throw new Error(`tar extract failed for ${pkg}`);
    fs.cpSync(path.join(out, 'package'), dest, { recursive: true });
    fs.rmSync(tmp, { force: true });
    fs.rmSync(out, { recursive: true, force: true });
    console.log(`[prepare] @img/${pkg} installed for target ${target}`);
  }
}

if (!skipBuild) {
  if (!fs.existsSync(path.join(webDir, 'node_modules', 'next'))) {
    run('npm', ['install', '--no-audit', '--no-fund'], { cwd: webDir });
  }
  // The local entitlement verifier is shared with ../shared; Webpack resolves
  // this workspace module correctly when building the standalone desktop app.
  run('npm', ['run', 'build', '--', '--webpack'], {
    cwd: webDir,
    // Never let a build machine's UNLIMITED_COURSE_CODES leak into a shipped
    // Mac/Windows build: discount codes are single-use and issued per
    // recipient at runtime, never baked into the installer.
    env: { ...process.env, NEXT_STANDALONE: '1', ACADENG_DESKTOP_BUILD: '1', UNLIMITED_COURSE_CODES: '' },
  });
}

const standalone = path.join(webDir, '.next', 'standalone');
if (!fs.existsSync(path.join(standalone, 'server.js'))) {
  throw new Error('Standalone output missing — build with NEXT_STANDALONE=1 first (drop --skip-build).');
}

fs.rmSync(resourcesDir, { recursive: true, force: true });
fs.mkdirSync(resourcesDir, { recursive: true });

// web (standalone) + static assets + public
copy(standalone, path.join(resourcesDir, 'web'));
// electron-builder strips `node_modules/` out of extraResources, so ship it
// under a different name and point NODE_PATH at it (main.cjs does this).
const nmDir = path.join(resourcesDir, 'web', 'node_modules');
if (fs.existsSync(nmDir)) {
  fs.renameSync(nmDir, path.join(resourcesDir, 'web', 'nm'));
  console.log('[prepare] web/node_modules → web/nm (electron-builder strips node_modules from extraResources)');
}
// Prisma runtime: @prisma/client (in nm/) loads the generated client from
// nm/.prisma/client — tracing sometimes drops it, so copy it explicitly.
const generatedDest = path.join(resourcesDir, 'web', 'nm', '.prisma', 'client');
if (!fs.existsSync(path.join(generatedDest, 'schema.prisma'))) {
  copy(path.join(webDir, 'node_modules', '.prisma', 'client'), generatedDest);
}
// Cross-target native deps (Sharp) when packaging for another platform/arch.
const target = process.argv.includes('--target') ? process.argv[process.argv.indexOf('--target') + 1] : null;
await ensureSharpForTarget(target);
if (target?.startsWith('linux-')) {
  const webRequire = createRequire(path.join(webDir, 'package.json'));
  const { download, BinaryType } = webRequire('@prisma/fetch-engine');
  const { enginesVersion } = webRequire('@prisma/engines');
  // Linux desktop builds use glibc. Include both common OpenSSL versions.
  const platform = target === 'linux-x64' ? 'debian' : 'linux-arm64';
  await download({
    binaries: { [BinaryType.QueryEngineLibrary]: generatedDest },
    binaryTargets: ['1.1.x', '3.0.x'].map(v => platform + '-openssl-' + v),
    version: enginesVersion,
  });
}

// Skills seed: the repo's .claude/skills (+ rules, agents, references) so the
// terminal works in ANY workspace — main.cjs copies it when missing.
const repoRoot = path.resolve(localUiDir, '..');
const seedSrc = path.join(repoRoot, '.claude');
const seedOut = path.join(resourcesDir, 'skills-seed');
if (fs.existsSync(path.join(seedSrc, 'skills'))) {
  fs.mkdirSync(seedOut, { recursive: true });
  fs.cpSync(seedSrc, path.join(seedOut, '.claude'), {
    recursive: true,
    dereference: true,
    filter: (s) => !s.includes(`${path.sep}.claude${path.sep}state`),
  });
  for (const f of ['CLAUDE.md']) {
    const src = path.join(repoRoot, f);
    if (fs.existsSync(src)) fs.copyFileSync(src, path.join(seedOut, f));
  }
  const count = fs.readdirSync(path.join(seedOut, '.claude', 'skills')).filter((n) => fs.existsSync(path.join(seedOut, '.claude', 'skills', n, 'SKILL.md'))).length;
  console.log(`[prepare] skills-seed → .claude/skills (${count} skills) + rules/agents bundled`);
}

// Ship the Prompt2Render engine source, not its demo renders, Git history,
// developer environment or multi-GB result archive. Python wheels and voice
// models are provisioned lazily in the user's app-data folder at first use.
const prompt2renderSrc = path.join(repoRoot, 'Prompt2Render-code');
const prompt2renderOut = path.join(resourcesDir, 'prompt2render-seed');
if (fs.existsSync(path.join(prompt2renderSrc, 'prompt2render.py'))) {
  fs.mkdirSync(prompt2renderOut, { recursive: true });
  for (const file of ['prompt2render.py', 'requirements-app.txt', 'LICENSE']) {
    const src = path.join(prompt2renderSrc, file);
    if (fs.existsSync(src)) fs.copyFileSync(src, path.join(prompt2renderOut, file));
  }
  fs.cpSync(path.join(prompt2renderSrc, 'prompt2render'), path.join(prompt2renderOut, 'prompt2render'), {
    recursive: true,
    filter: (src) => !src.includes(`${path.sep}__pycache__${path.sep}`)
      && !src.includes(`${path.sep}tests${path.sep}`)
      && !src.includes(`${path.sep}docs${path.sep}`),
  });
  // tools/ is optional local utility scripts (not committed vendored engine);
  // copy only when present so clean checkouts without it still build.
  const prompt2renderTools = path.join(prompt2renderSrc, 'tools');
  if (fs.existsSync(prompt2renderTools)) {
    fs.cpSync(prompt2renderTools, path.join(prompt2renderOut, 'tools'), {
      recursive: true,
      filter: (src) => !src.includes(`${path.sep}__pycache__${path.sep}`)
        && !src.includes(`${path.sep}kokoro${path.sep}`),
    });
  }
  console.log('[prepare] Prompt2Render core bundled; models and venv provision on demand');
}

// Preamble seed: the repo's real Preambles/header.tex (+ CUL.png, README) and
// Bibliography_base.bib, so slides built in any workspace use the exact same
// preamble as the terminal repo. main.cjs installs it over the generic scaffold.
const preambleOut = path.join(resourcesDir, 'preamble-seed');
if (fs.existsSync(path.join(repoRoot, 'Preambles', 'header.tex'))) {
  fs.mkdirSync(path.join(preambleOut, 'Preambles'), { recursive: true });
  fs.cpSync(path.join(repoRoot, 'Preambles'), path.join(preambleOut, 'Preambles'), {
    recursive: true, dereference: true, filter: (s) => !s.endsWith('.gitkeep'),
  });
  const bib = path.join(repoRoot, 'Bibliography_base.bib');
  if (fs.existsSync(bib)) fs.copyFileSync(bib, path.join(preambleOut, 'Bibliography_base.bib'));
  console.log('[prepare] preamble-seed → Preambles/header.tex + CUL.png + Bibliography_base.bib bundled');
}

// Materialize absolute symlinks before the guard: Next standalone tracing
// emits links such as .next/node_modules/@prisma/client-<hash> ->
// <build-machine>/.../standalone/node_modules/@prisma/client. Replace each
// with a real copy of its target so the guard validates shipped content,
// not build-machine paths (Turbopack builds tripped this in CI, beta.3).
(function materialize(dir) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (e.isSymbolicLink()) {
      const target = fs.readlinkSync(p);
      if (path.isAbsolute(target) && fs.existsSync(target)) {
        fs.rmSync(p, { recursive: true, force: true });
        fs.cpSync(target, p, { recursive: true, dereference: true });
        console.log(`[prepare] materialized symlink ${path.relative(resourcesDir, p)}`);
      }
    } else if (e.isDirectory()) {
      materialize(p);
    }
  }
})(resourcesDir);

// Final guard: no absolute symlinks into the build machine may ship.
const strays = [];
(function walk(dir) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (e.isSymbolicLink()) {
      const target = fs.readlinkSync(p);
      if (path.isAbsolute(target)) strays.push(`${p} -> ${target}`);
    } else if (e.isDirectory()) walk(p);
  }
})(resourcesDir);
if (strays.length) throw new Error(`Absolute symlinks would ship in the app bundle:\n${strays.slice(0, 5).join('\n')}`);
console.log('[prepare] no absolute symlinks in resources ✓');
copy(path.join(webDir, '.next', 'static'), path.join(resourcesDir, 'web', '.next', 'static'));
copy(path.join(webDir, 'public'), path.join(resourcesDir, 'web', 'public'));

// daemon (+ ESM marker: the copied server/*.js are ES modules, and the
// nearest package.json in the packaged layout must say so)
copy(path.join(localUiDir, 'server'), path.join(resourcesDir, 'server'));
copy(path.join(localUiDir, 'shared'), path.join(resourcesDir, 'shared'));
fs.writeFileSync(path.join(resourcesDir, 'server', 'package.json'),
  JSON.stringify({ name: 'acadeng-daemon', private: true, type: 'module' }, null, 2));

// prisma: schema, CLI, engines, seed DB
const prismaOut = path.join(resourcesDir, 'prisma');
fs.mkdirSync(prismaOut, { recursive: true });
copy(path.join(webDir, 'prisma', 'schema.prisma'), path.join(prismaOut, 'schema.prisma'));
// The seed DB intentionally contains NO DiscountCode rows: a code baked
// into the seed would ship in every Mac/Windows install. Codes are issued
// per recipient and claimed single-use at first redemption (see
// web/lib/server/discount-codes.mjs).
//
// NOTE: electron-builder strips node_modules from extraResources, so the
// Prisma CLI cannot ship inside the app. Instead we ship a pre-initialised
// seed DB (generated here from the exact schema being packaged) plus the
// schema itself; main.cjs copies the seed on first run (and still tries a
// real `prisma db push` when a CLI is available, i.e. dev mode).
const prismaCli = path.join(webDir, 'node_modules', 'prisma', 'build', 'index.js');
const seedDb = path.join(prismaOut, 'studio-seed.db');
fs.closeSync(fs.openSync(seedDb, 'wx'));
run(process.execPath, [prismaCli, 'db', 'push', '--skip-generate', `--schema=${path.join(prismaOut, 'schema.prisma')}`], {
  cwd: prismaOut,
  env: { ...process.env, DATABASE_URL: `file:${seedDb}` },
});

fs.writeFileSync(path.join(resourcesDir, 'MANIFEST.json'), JSON.stringify({
  builtAt: new Date().toISOString(), platform: process.platform, arch: process.arch,
}, null, 2));
console.log('[prepare] done → desktop/resources/');
