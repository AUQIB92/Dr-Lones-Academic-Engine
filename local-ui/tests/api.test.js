import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { createApp, startServer } from '../server/app.js';

let root, server, token, base;

async function fixture() {
  root = await fs.mkdtemp(path.join(os.tmpdir(), 'local-ui-api-'));
  for (const d of ['syllabi', 'Slides/CSX', 'Notes/CSX', 'Assignments/CSX', 'quality_reports', 'docs', 'master_supporting_docs/CSX/supporting_books/HandBook', 'scripts', '.githooks', 'Preambles', 'Labs', 'CompetitiveExam', 'Videos']) {
    await fs.mkdir(path.join(root, d), { recursive: true });
  }
  await fs.writeFile(path.join(root, 'syllabi/CSX.md'), '# Test Course (CSX) — B.Tech\n\n## Weekly schedule\n\n| Week | Topic |\n|---|---|\n| 1 | Intro |\n');
  await fs.writeFile(path.join(root, 'Slides/CSX/01-intro.tex'), '% Hamacher Ch. 8, p. 214\n\\documentclass{beamer}\nSee Stallings pp. 183-192.\n');
  await fs.writeFile(path.join(root, 'Slides/CSX/01-intro.pdf'), '%PDF-fake');
  await fs.writeFile(path.join(root, 'scripts/validate-setup.sh'), '#!/bin/sh\nexit 0\n');
  await fs.writeFile(path.join(root, 'scripts/quality_score.py'), '# stub\n');
  await fs.writeFile(path.join(root, '.githooks/pre-commit'), '#!/bin/sh\nexit 0\n');
  await fs.writeFile(path.join(root, 'master_supporting_docs/CSX/supporting_books/HandBook/index.md'), '# index\n');
  await fs.writeFile(path.join(root, 'quality_reports/CSX_01-intro_pedagogy_report.md'), '# Review\nOverall: 87/100 — PASS\n');
  await fs.writeFile(path.join(root, 'secret-outside-note.txt'), 'inside root (control)');

}

before(async () => {
  await fixture();
  const started = await startServer({ repoRoot: root, port: 0 });
  server = started.server; token = started.token;
  base = `http://127.0.0.1:${server.address().port}`;
});

after(async () => {
  await new Promise((r) => server.close(r));
  await fs.rm(root, { recursive: true, force: true });
});

const auth = () => ({ 'x-session-token': token, 'Content-Type': 'application/json' });

test('unauthorized API requests are rejected (missing and wrong token)', async () => {
  assert.equal((await fetch(`${base}/api/courses`)).status, 401);
  assert.equal((await fetch(`${base}/api/courses`, { headers: { 'x-session-token': 'nope' } })).status, 401);
  assert.equal((await fetch(`${base}/api/doctor`)).status, 401);
});

test('daemon is API-only (Next.js web app is the user-facing server)', async () => {
  assert.equal((await fetch(`${base}/`)).status, 404);
  const ok = await fetch(`${base}/api/courses?token=${token}`);
  assert.equal(ok.status, 200); // query-token still accepted for API/SSE callers
});

test('authorized: health, courses list, course detail with lecture badges', async () => {
  const health = await (await fetch(`${base}/api/health`, { headers: auth() })).json();
  assert.equal(health.ok, true);
  const { courses } = await (await fetch(`${base}/api/courses`, { headers: auth() })).json();
  assert.ok(courses.some((c) => c.code === 'CSX'));

  const detail = await (await fetch(`${base}/api/courses/CSX`, { headers: auth() })).json();
  assert.equal(detail.title, 'Test Course');
  const lec = detail.lectures.find((l) => l.id === '01-intro');
  assert.ok(lec, 'lecture grouped');
  assert.equal(lec.badges.slides, true);
});

test('doctor reports binaries and repo health', async () => {
  const doc = await (await fetch(`${base}/api/doctor`, { headers: auth() })).json();
  assert.ok(doc.binaries.some((b) => b.id === 'xelatex'));
  assert.ok(doc.binaries.some((b) => b.id === 'claude'));
  assert.equal(doc.repo.validateSetupScript, true);
  assert.equal(doc.repo.directories.Slides, true);
});

test('path traversal via /api/file is rejected (403), legit read works', async () => {
  const trav = await fetch(`${base}/api/file?path=${encodeURIComponent('../outside-secret.txt')}`, { headers: auth() });
  assert.equal(trav.status, 403);
  const trav2 = await fetch(`${base}/api/file?path=${encodeURIComponent('../../etc/passwd')}`, { headers: auth() });
  assert.equal(trav2.status, 403);
  const ok = await fetch(`${base}/api/file?path=${encodeURIComponent('Slides/CSX/01-intro.tex')}`, { headers: auth() });
  assert.equal(ok.status, 200);
  const body = await ok.json();
  assert.match(body.text, /Hamacher Ch\. 8/);
  assert.equal(body.visibility.visibility, 'student');
});

test('lecture-wise publish: GET/POST scope + alias route copy only that lecture', async () => {
  const plan = await fetch(`${base}/api/courses/CSX/publish?lecture=01-intro`, { headers: auth() });
  assert.equal(plan.status, 200);
  const p = await plan.json();
  assert.equal(p.lecture.id, '01-intro');
  assert.ok(p.planned.some((x) => x.dest === 'docs/slides/CSX/01-intro.pdf'));
  assert.ok(p.planned.every((x) => x.dest.includes('01-intro')));

  const missing = await fetch(`${base}/api/courses/CSX/publish?lecture=99-nope`, { headers: auth() });
  assert.equal(missing.status, 404);

  const alias = await fetch(`${base}/api/courses/CSX/lectures/01-intro/publish`, { headers: auth() });
  assert.equal(alias.status, 200);
  assert.equal((await alias.json()).lecture.number, '01');

  const pub = await fetch(`${base}/api/courses/CSX/publish`, { method: 'POST', headers: auth(), body: JSON.stringify({ dryRun: false, lecture: '01-intro' }) });
  assert.equal(pub.status, 200);
  const out = await pub.json();
  assert.equal(out.copied.length, 1);
  assert.equal(out.copied[0].dest, 'docs/slides/CSX/01-intro.pdf');
  await fs.access(path.join(root, 'docs/slides/CSX/01-intro.pdf'));
});

test('raw file downloads send Content-Disposition with Course_LecNo_MaterialType filename', async () => {
  const res = await fetch(`${base}/api/file?type=raw&path=${encodeURIComponent('Slides/CSX/01-intro.pdf')}`, { headers: auth() });
  assert.equal(res.status, 200);
  assert.match(res.headers.get('content-disposition') || '', /inline; filename="CSX_01_Slides\.pdf"/);
  const ranged = await fetch(`${base}/api/file?type=raw&path=${encodeURIComponent('Slides/CSX/01-intro.pdf')}`, { headers: { ...auth(), range: 'bytes=0-4' } });
  assert.equal(ranged.status, 206);
  assert.match(ranged.headers.get('content-disposition') || '', /filename="CSX_01_Slides\.pdf"/);
});

test('quality endpoint: parses report score and gate verdict', async () => {
  const q = await (await fetch(`${base}/api/courses/CSX/quality`, { headers: auth() })).json();
  assert.equal(q.overall, 87);
  assert.equal(q.pass, true);
  assert.equal(q.gate, 80);
});

test('citations endpoint extracts textbook pages and index status', async () => {
  const data = await (await fetch(`${base}/api/courses/CSX/lectures/01-intro/citations`, { headers: auth() })).json();
  assert.ok(data.citations.some((c) => /Ch\. 8/.test(c.citation) || /p\. 214/.test(c.citation)), JSON.stringify(data.citations));
  assert.ok(data.indexedBooks.some((b) => b.book === 'HandBook' && b.indexed === true));
});

test('job creation validates runner and workflow (no real agent is spawned)', async () => {
  const badRunner = await fetch(`${base}/api/jobs`, { method: 'POST', headers: auth(), body: JSON.stringify({ runner: 'nope', courseCode: 'CSX', workflow: 'build-week' }) });
  assert.equal(badRunner.status, 400);
  const badWf = await fetch(`${base}/api/jobs`, { method: 'POST', headers: auth(), body: JSON.stringify({ runner: 'claude-code', courseCode: 'CSX', workflow: 'nope' }) });
  assert.equal(badWf.status, 400);
  const unknown = await fetch(`${base}/api/jobs/does-not-exist`, { headers: auth() });
  assert.equal(unknown.status, 404);
});

async function emptyCourseWorkspace(t) {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'acadeng-course-api-'));
  const { server, token } = await startServer({ repoRoot: root, port: 0 });
  t.after(async () => {
    await new Promise(resolve => server.close(resolve));
    await fs.rm(root, { recursive: true, force: true });
  });
  return { root, base: `http://127.0.0.1:${server.address().port}`,
    auth: () => ({ 'x-session-token': token, 'Content-Type': 'application/json' }) };
}

test('course creation via API scaffolds on disk', async (t) => {
  const { root, base, auth } = await emptyCourseWorkspace(t);
  const res = await fetch(`${base}/api/courses`, { method: 'POST', headers: auth(), body: JSON.stringify({ code: 'CS999', title: 'New Test Course', level: 'M.Tech' }) });
  assert.equal(res.status, 201);
  const made = await res.json();
  assert.equal(made.code, 'CS999');
  const st = await fs.stat(path.join(root, 'syllabi/CS999.md'));
  assert.equal(st.isFile(), true);
});

test('course deletion via API moves course to trash and removes it from active courses', async (t) => {
  const { root, base, auth } = await emptyCourseWorkspace(t);
  const res = await fetch(`${base}/api/courses`, { method: 'POST', headers: auth(), body: JSON.stringify({ code: 'DEL777', title: 'Delete Via API' }) });
  assert.equal(res.status, 201);
  await fs.writeFile(path.join(root, 'Slides/DEL777/01-intro.tex'), '\\documentclass{beamer}');
  const del = await fetch(`${base}/api/courses/DEL777`, { method: 'DELETE', headers: auth() });
  assert.equal(del.status, 200);
  const out = await del.json();
  assert.equal(out.ok, true);
  assert.equal(out.code, 'DEL777');
  assert.ok(out.trashDir.startsWith('.studio/trash/DEL777-'));
  await assert.rejects(fs.access(path.join(root, 'Slides/DEL777/01-intro.tex')));
  await fs.access(path.join(root, out.trashDir, 'Slides/DEL777/01-intro.tex'));
  const list = await (await fetch(`${base}/api/courses`, { headers: auth() })).json();
  assert.ok(!list.courses.some((c) => c.code === 'DEL777'));
  const detail = await (await fetch(`${base}/api/courses/DEL777`, { headers: auth() })).json();
  assert.equal(detail.hasSyllabus, false);
  assert.equal(detail.lectures.length, 0);
});

test('createApp binds token-protected server object (unit sanity)', () => {
  const app = createApp({ repoRoot: root, token: 'test-token-123' });
  assert.ok(app.server);
  assert.equal(app.token, 'test-token-123');
});
