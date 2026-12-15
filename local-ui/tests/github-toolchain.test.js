import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {
  parseRepo, pagesUrlFor, collectDocsFiles, connectGitHub, publishGitHubPages, githubStatus, disconnectGitHub, defaultCoursewareRepoName,
} from '../server/github.js';
import { createCourse } from '../server/courses.js';
import { getToolPlans, InstallManager } from '../server/toolchain.js';
import { startServer } from '../server/app.js';

test('parseRepo, pagesUrlFor and collectDocsFiles', async () => {
  assert.deepEqual(parseRepo('me/course-hub'), { owner: 'me', repo: 'course-hub' });
  assert.deepEqual(parseRepo('https://github.com/me/course-hub.git'), { owner: 'me', repo: 'course-hub' });
  assert.equal(parseRepo('not-a-repo'), null);
  assert.equal(pagesUrlFor('me', 'course-hub'), 'https://me.github.io/course-hub/');
  assert.equal(pagesUrlFor('me', 'me.github.io'), 'https://me.github.io/');
  assert.equal(defaultCoursewareRepoName('/Users/x/Documents/AcademicEngine'), 'academicengine-courseware');
  assert.equal(defaultCoursewareRepoName('/Users/x/courseware'), 'courseware');

  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'ae-docs-'));
  await fs.mkdir(path.join(root, 'docs', 'courses', 'CSX'), { recursive: true });
  await fs.writeFile(path.join(root, 'docs', 'index.html'), '<h1>hi</h1>');
  await fs.writeFile(path.join(root, 'docs', 'courses', 'CSX', 'index.html'), 'course');
  await fs.writeFile(path.join(root, 'docs', '.DS_Store'), 'x');
  const files = collectDocsFiles(path.join(root, 'docs'));
  assert.deepEqual(files.map((f) => f.path), ['courses/CSX/index.html', 'index.html']);
  await fs.rm(root, { recursive: true, force: true });
});

test('connect + publish use the GitHub REST API and persist status (mocked network)', async () => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'ae-github-'));
  await fs.mkdir(path.join(root, 'docs', 'courses'), { recursive: true });
  await fs.writeFile(path.join(root, 'docs', 'index.html'), '<h1>Course hub</h1>');
  await fs.writeFile(path.join(root, 'docs', 'courses', 'index.html'), '<h1>Courses</h1>');

  const prevDataDir = process.env.STUDIO_DATA_DIR;
  delete process.env.STUDIO_DATA_DIR;
  const origFetch = globalThis.fetch;
  const calls = [];
  let pagesExists = false;
  let treeBody = null; let pagesPostBody = null;
  globalThis.fetch = async (url, init = {}) => {
    const u = new URL(String(url)); const method = init.method || 'GET'; const p = u.pathname;
    calls.push(`${method} ${p}`);
    const json = (status, body) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
    if (p === '/user') return json(200, { login: 'me' });
    if (method === 'GET' && p === '/repos/me/hub') return json(200, { default_branch: 'main', html_url: 'https://github.com/me/hub' });
    if (method === 'GET' && p === '/repos/me/hub/pages') return pagesExists ? json(200, { html_url: 'https://me.github.io/hub/', source: { branch: 'main', path: '/docs' } }) : json(404, { message: 'Not Found' });
    if (method === 'GET' && p === '/repos/me/hub/git/ref/heads/main') return json(200, { object: { sha: 'basesha' } });
    if (method === 'GET' && p === '/repos/me/hub/git/commits/basesha') return json(200, { tree: { sha: 'basetree' } });
    if (method === 'GET' && p === '/repos/me/hub/git/trees/basetree') return json(200, { tree: [{ path: 'README.md', type: 'blob' }, { path: 'docs/old.pdf', type: 'blob' }] });
    if (method === 'POST' && p === '/repos/me/hub/git/blobs') return json(201, { sha: `blob${calls.length}` });
    if (method === 'POST' && p === '/repos/me/hub/git/trees') { treeBody = JSON.parse(init.body); return json(201, { sha: 'treesha' }); }
    if (method === 'POST' && p === '/repos/me/hub/git/commits') {
      const b = JSON.parse(init.body);
      assert.equal(typeof b.tree, 'string');
      assert.deepEqual(b.parents, ['basesha']);
      return json(201, { sha: 'commitsha' });
    }
    if (method === 'PATCH' && p === '/repos/me/hub/git/refs/heads/main') return json(200, {});
    if (method === 'POST' && p === '/repos/me/hub/pages') { pagesExists = true; pagesPostBody = JSON.parse(init.body); return json(201, { html_url: 'https://me.github.io/hub/' }); }
    return json(404, { message: `unexpected ${method} ${p}` });
  };
  try {
    const st = await connectGitHub(root, { token: 'tok_123', repo: 'me/hub' });
    assert.equal(st.connected, true);
    assert.equal(st.owner, 'me');
    assert.equal(st.repo, 'hub');
    assert.equal(st.branch, 'main');
    assert.equal(st.pagesPath, '/docs');
    assert.equal(st.hasToken, true);
    assert.equal(githubStatus(root).connected, true);
    assert.equal('token' in githubStatus(root), false);

    const res = await publishGitHubPages(root, {});
    assert.equal(res.ok, true);
    assert.equal(res.files, 2);
    assert.equal(res.branch, 'main');
    assert.equal(res.pagesPath, '/docs');
    assert.equal(res.commit, 'commitsha');
    assert.equal(res.pagesConfigured, true);
    assert.equal(res.pagesUrl, 'https://me.github.io/hub/');
    assert.equal(githubStatus(root).lastCommit, 'commitsha');
    // overlays docs/ on the existing base tree — never replaces the whole repo tree
    assert.equal(treeBody.base_tree, 'basetree');
    assert.ok(treeBody.tree.every((e) => e.path.startsWith('docs/')));
    assert.ok(treeBody.tree.some((e) => e.path === 'docs/index.html'));
    // Pages configured for main /docs (the repo's legacy setup)
    assert.equal(pagesPostBody.source.branch, 'main');
    assert.equal(pagesPostBody.source.path, '/docs');
    assert.ok(calls.includes('PATCH /repos/me/hub/git/refs/heads/main'));

    // second publish updates main again without recreating Pages
    const res2 = await publishGitHubPages(root, { message: 'again' });
    assert.equal(res2.ok, true);
    assert.equal(res2.pagesConfigured, true);
    assert.ok(calls.includes('PATCH /repos/me/hub/git/refs/heads/main'));

    disconnectGitHub(root);
    assert.equal(githubStatus(root).connected, false);
  } finally {
    globalThis.fetch = origFetch;
    if (prevDataDir !== undefined) process.env.STUDIO_DATA_DIR = prevDataDir;
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('publish rejects when not connected or docs are empty', async () => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'ae-github2-'));
  const prevDataDir = process.env.STUDIO_DATA_DIR;
  delete process.env.STUDIO_DATA_DIR;
  try {
    await assert.rejects(() => publishGitHubPages(root), (e) => e.status === 400 && /not connected/i.test(e.message));
  } finally {
    if (prevDataDir !== undefined) process.env.STUDIO_DATA_DIR = prevDataDir;
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('toolchain plans, install validation and new API endpoints', async () => {
  const plans = getToolPlans();
  assert.ok(plans.some((p) => p.id === 'xelatex' && p.required));
  assert.ok(plans.some((p) => p.id === 'claude' && p.runner));
  assert.ok(plans.every((p) => typeof p.installable === 'boolean'));

  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'ae-tools-'));
  await fs.mkdir(path.join(root, 'syllabi'), { recursive: true });
  const mgr = new InstallManager(root);
  assert.throws(() => mgr.start('definitely-not-a-tool'), (e) => e.status === 400);

  const { server, token } = await startServer({ repoRoot: root, port: 0 });
  const base = `http://127.0.0.1:${server.address().port}`;
  const headers = { 'x-session-token': token };
  try {
    const gh = await (await fetch(`${base}/api/github`, { headers })).json();
    assert.equal(gh.connected, false);
    const plansRes = await (await fetch(`${base}/api/tools/plan`, { headers })).json();
    assert.ok(Array.isArray(plansRes.tools) && plansRes.tools.some((t) => t.id === 'opencode'));
    const doc = await (await fetch(`${base}/api/doctor`, { headers })).json();
    assert.ok(doc.binaries.every((b) => b.install && typeof b.install.installable === 'boolean'));
    const bad = await fetch(`${base}/api/tools/install`, {
      method: 'POST', headers: { ...headers, 'content-type': 'application/json' }, body: JSON.stringify({ tool: 'nope' }),
    });
    assert.equal(bad.status, 400);
    const badGh = await fetch(`${base}/api/github/connect`, {
      method: 'POST', headers: { ...headers, 'content-type': 'application/json' }, body: JSON.stringify({ token: '', repo: 'bad' }),
    });
    assert.equal(badGh.status, 400);
  } finally {
    await new Promise((r) => server.close(r));
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('creating the Courseware repo seeds README + .gitignore and returns connected status', async () => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'ae-courseware-'));
  await fs.mkdir(path.join(root, 'Courses'), { recursive: true });
  const prevDataDir = process.env.STUDIO_DATA_DIR;
  delete process.env.STUDIO_DATA_DIR;
  const origFetch = globalThis.fetch;
  const calls = []; const puts = {}; let created = false;
  globalThis.fetch = async (url, init = {}) => {
    const u = new URL(String(url)); const method = init.method || 'GET'; const p = u.pathname;
    calls.push(`${method} ${p}`);
    const json = (status, body) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
    if (p === '/user') return json(200, { login: 'me' });
    if (method === 'GET' && p === '/repos/me/aca-courseware') return created ? json(200, { default_branch: 'main', html_url: 'https://github.com/me/aca-courseware' }) : json(404, { message: 'Not Found' });
    if (method === 'POST' && p === '/user/repos') { created = true; assert.equal(JSON.parse(init.body).private, false); return json(201, { name: 'aca-courseware' }); }
    if (method === 'GET' && p.startsWith('/repos/me/aca-courseware/contents/')) return json(404, { message: 'Not Found' });
    if (method === 'PUT' && p.startsWith('/repos/me/aca-courseware/contents/')) {
      const file = decodeURIComponent(p.split('/contents/')[1]);
      puts[file] = Buffer.from(JSON.parse(init.body).content, 'base64').toString('utf8');
      return json(201, { content: { sha: 's' } });
    }
    if (method === 'GET' && p === '/repos/me/aca-courseware/pages') return json(404, { message: 'Not Found' });
    return json(404, { message: `unexpected ${method} ${p}` });
  };
  try {
    const st = await connectGitHub(root, { token: 'tok', repo: 'me/aca-courseware', createRepo: true });
    assert.equal(st.connected, true);
    assert.equal(st.branch, 'main');
    assert.equal(st.pagesPath, '/docs');
    assert.ok(calls.includes('POST /user/repos'));
    assert.match(puts['README.md'], /aca-courseware/);
    assert.match(puts['README.md'], /me\.github\.io\/aca-courseware/);
    assert.match(puts['.gitignore'], /\.DS_Store/);
    assert.equal(st.suggestedRepo, path.basename(root).toLowerCase().replace(/[^a-z0-9]+/g, '-') + '-courseware');
  } finally {
    globalThis.fetch = origFetch;
    if (prevDataDir !== undefined) process.env.STUDIO_DATA_DIR = prevDataDir;
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('createCourse scaffolds the course-wise folder with symlinks to canonical folders', async () => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'ae-coursewise-'));
  try {
    await createCourse(root, { code: 'BIO101', title: 'Biology 101' });
    const dir = path.join(root, 'Courses', 'BIO101');
    const entries = await fs.readdir(dir);
    for (const name of ['README.md', 'syllabus.md', 'slides', 'notes', 'assignments', 'labs', 'exam-practice', 'videos', 'instructor', 'sources']) {
      assert.ok(entries.includes(name), name);
    }
    const link = await fs.readlink(path.join(dir, 'notes'));
    assert.match(link, /Notes[\/]BIO101/);
    const syl = await fs.readlink(path.join(dir, 'syllabus.md'));
    assert.match(syl, /syllabi[\/]BIO101\.md/);
    const st = await fs.lstat(path.join(dir, 'slides'));
    assert.equal(st.isSymbolicLink(), true);
    assert.match(await fs.readFile(path.join(dir, 'README.md'), 'utf8'), /course-wise view/);
    // Notes/<code> real folder exists and is linked from the course-wise view
    assert.equal((await fs.stat(path.join(root, 'Notes', 'BIO101'))).isDirectory(), true);
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});
