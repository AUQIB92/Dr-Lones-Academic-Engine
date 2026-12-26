import { review, snapshot, hash } from './review.js';
import { inspectScene,prepareScene,acceptScene } from './scene-review.js';
import { revision } from './revisions.js';
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { execFile } from 'node:child_process';
import { generateToken, isValidToken, resolveWithin, relDisplay, HttpError, isLoopbackAddress } from './security.js';
import { downloadNameForPath } from './naming.js';
import { getDoctor } from './doctor.js';
import {
  listCourses, getCourseDetail, getLectureSchedule, lectureArtifacts, createCourse, importSource,
  publishPlan, publishCourse, classifyArtifact, ensureAllCourseFolders, deleteCourse,
} from './courses.js';
import { scanQuality, runQualityScore, QUALITY_GATE } from './quality.js';
import { citationsForLecture } from './citations.js';
import { JobManager } from './jobs.js';
import { listWorkflows, buildPrompt } from './runners/prompts.js';
import { listRunnerMeta, createRunner } from './runners/index.js';
import { listSkills, resolveCommand } from './skills.js';
import { getCourseProgress } from './progress.js';
import { loadUsage } from './usage.js';
import { getCourseLibrary } from './library.js';
import { getRunnerOptions } from './runner-options.js';
import { generateCourseHub, generateInstructorHomepage } from './hub.js';
import { getProfile, saveCv, saveInstructorDetails, getInstructorDetailsSync } from './profile.js';
import { githubStatus, connectGitHub, disconnectGitHub, publishGitHubPages } from './github.js';
import { getToolPlans, installPlanFor, InstallManager } from './toolchain.js';
import { augmentedPath, findOnPath } from './runners/base.js';
import { getLocalLicenseInfo } from './license.js';
import { seedSampleCourse } from './sample-course.js';
import { loadVoiceSettings, saveVoiceSettings, voiceStatus, resolveEngineHome, writeEngineEnv, startProvision, provisionRunning, provisionLogTail, synthPreview, testLlmConnection, LLM_KEY_ENV } from './voice-settings.js';
import { cloneCourse } from './clone-course.js';
import { collectStudentZip } from './student-zip.js';
import { collectCommonCartridge } from './common-cartridge.js';
import { collectMoodleQuiz } from './moodle-quiz.js';
import { collectCourseBackup } from './course-backup.js';
import { importCourseBackup } from './course-import.js';
import { collectQtiPackage } from './qti-export.js';
import { collectPptx } from './pptx-export.js';
import { collectDocx } from './docx-export.js';
import { collectEpub } from './epub-export.js';
import { collectDocxAll, collectPptxAll } from './multi-export.js';
import { clearBuildQueue, readBuildQueue, writeBuildQueue } from './build-queue.js';
import { collectScheduleIcs } from './schedule-ics.js';
import { collectGradebook, gradebookCsv, importApprovedLedger } from './gradebook.js';

// This daemon is API-only. The Next.js web app (local-ui/web) is the user-facing
// server on 127.0.0.1:4310 and proxies /api/* here with the session token
// injected server-side — the browser never sees the token.
const TEXT_EXTS = ['.tex', '.md', '.txt', '.yaml', '.yml', '.json', '.qmd', '.html', '.css', '.js'];
const RAW_TYPES = { '.pdf': 'application/pdf', '.mp4': 'video/mp4', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg' };

function sendJson(res, status, obj) {
  const body = JSON.stringify(obj);
  res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8', 'Content-Length': Buffer.byteLength(body), 'Cache-Control': 'no-store' });
  res.end(body);
}

function readBody(req, limitBytes = 2 * 1024 * 1024) {
  return new Promise((resolve, reject) => {
    let size = 0; const chunks = [];
    req.on('data', (c) => {
      size += c.length;
      if (size > limitBytes) { reject(new HttpError(413, 'request body too large')); req.destroy(); return; }
      chunks.push(c);
    });
    req.on('end', () => {
      const raw = Buffer.concat(chunks).toString('utf8');
      if (!raw.trim()) return resolve({});
      try { resolve(JSON.parse(raw)); } catch { reject(new HttpError(400, 'invalid JSON body')); }
    });
    req.on('error', reject);
  });
}

export function createApp({ repoRoot, token = generateToken() } = {}) {
  if (!repoRoot) throw new Error('createApp requires repoRoot');
  const jobs = new JobManager(repoRoot);
  async function startJob(spec){
    const scene=spec.workflow==='retry-scene'?await prepareScene(repoRoot,spec):null;
    const before=spec.courseCode&&spec.lecture&&!scene?await snapshot(repoRoot,spec.courseCode,spec.lecture).catch(()=>null):null;
    return jobs.create(spec,{before,scene});
  }
  const installs = new InstallManager(repoRoot);

  function authed(req, url) {
    const header = req.headers['x-session-token'];
    const query = url.searchParams.get('token');
    return isValidToken(header, token) || isValidToken(query, token);
  }

  async function handleFile(req, res, url) {
    const rel = url.searchParams.get('path') || '';
    const abs = resolveWithin(repoRoot, rel);
    let stat;
    try { stat = await fs.promises.stat(abs); } catch { throw new HttpError(404, 'file not found'); }
    if (!stat.isFile()) throw new HttpError(400, 'path is not a file');

    // Privacy: answer keys / instructor material are viewable by the instructor
    // locally, but always labelled; classification is surfaced to the UI.
    const ext = path.extname(abs).toLowerCase();
    const asRaw = url.searchParams.get('type') === 'raw';
    if (asRaw && RAW_TYPES[ext]) {
      const type = RAW_TYPES[ext];
      const range = req.headers.range;
      if (range && (ext === '.mp4' || ext === '.pdf')) {
        const m = range.match(/bytes=(\d*)-(\d*)/);
        if (m) {
          const start = m[1] ? Number(m[1]) : 0;
          const end = m[2] ? Number(m[2]) : stat.size - 1;
          if (start > end || start >= stat.size) throw new HttpError(416, 'invalid range');
          res.writeHead(206, {
            'Content-Type': type, 'Content-Range': `bytes ${start}-${end}/${stat.size}`,
            'Accept-Ranges': 'bytes', 'Content-Length': end - start + 1, 'Cache-Control': 'no-store',
            'Content-Disposition': `inline; filename="${downloadNameForPath(relDisplay(repoRoot, abs)).replace(/["\\\r\n]/g, '_')}"`,
            'X-Artifact-Visibility': classifyArtifact(relDisplay(repoRoot, abs)).visibility,
          });
          fs.createReadStream(abs, { start, end }).pipe(res);
          return;
        }
      }
      res.writeHead(200, {
        'Content-Type': type, 'Content-Length': stat.size, 'Accept-Ranges': 'bytes', 'Cache-Control': 'no-store',
        'Content-Disposition': `inline; filename="${downloadNameForPath(relDisplay(repoRoot, abs)).replace(/["\\\r\n]/g, '_')}"`,
        'X-Artifact-Visibility': classifyArtifact(relDisplay(repoRoot, abs)).visibility,
      });
      fs.createReadStream(abs).pipe(res);
      return;
    }
    if (!TEXT_EXTS.includes(ext)) throw new HttpError(400, `Cannot display .${ext} as text. Use type=raw for pdf/mp4/images.`);
    if (stat.size > 512 * 1024) throw new HttpError(413, 'file too large for the source viewer (512 KB cap)');
    const text = await fs.promises.readFile(abs, 'utf8');
    sendJson(res, 200, { path: relDisplay(repoRoot, abs), visibility: classifyArtifact(relDisplay(repoRoot, abs)), text });
  }

  async function compileTex(res, body) {
    const rel = body.path || '';
    const abs = resolveWithin(repoRoot, rel);
    if (!abs.toLowerCase().endsWith('.tex')) throw new HttpError(400, 'compile supports .tex files only');
    const dir = path.dirname(abs);
    const base = path.basename(abs);
    // CLAUDE.md convention: 3 XeLaTeX passes + bibtex, TEXINPUTS up to Preambles/.
    // Depth-aware: Slides/<CODE>/file.tex -> ../../Preambles ; Assignments/<CODE>/ similarly.
    // Separator is platform-correct (';' on Windows — ':' breaks Windows paths
    // and vice versa) and PATH is augmented so packaged GUI daemons find
    // MacTeX (/Library/TeX/texbin), MiKTeX and managed binaries.
    const preambles = path.join(repoRoot, 'Preambles');
    const sep = path.delimiter;
    // NOTE: keep the possibly-empty trailing entry — a trailing separator
    // tells kpathsea to append the default search path (and '.'), without
    // it XeTeX cannot even find the main .tex file.
    const env = {
      ...process.env,
      PATH: augmentedPath(),
      TEXINPUTS: [preambles, process.env.TEXINPUTS || ''].join(sep),
      BIBINPUTS: [repoRoot, process.env.BIBINPUTS || ''].join(sep),
    };
    const run = (cmd, args) => new Promise((resolve) => {
      execFile(cmd, args, { cwd: dir, env, timeout: 600000, maxBuffer: 8 * 1024 * 1024, windowsHide: true },
        (err, stdout, stderr) => resolve({ err, out: `${stdout || ''}${stderr || ''}` }));
    });

    // Engine: real XeLaTeX first; managed Tectonic (XeLaTeX-compatible,
    // single binary) is the fallback when no TeX distro is installed.
    const xelatexPath = findOnPath('xelatex');
    const tectonicPath = findOnPath('tectonic');
    const useTectonic = (!xelatexPath || (process.platform === 'win32' && !/\.exe$/i.test(xelatexPath))) && Boolean(tectonicPath);

    let log = '';
    let r;
    if (useTectonic) {
      // Tectonic ignores TEXINPUTS: decks \input{header} from Preambles/.
      // Temporarily link/copy the preamble files next to the .tex (never
      // overwriting existing files) and remove them afterwards.
      const staged = [];
      for (const name of ['header.tex', 'CUL.png']) {
        const src = path.join(preambles, name);
        const dest = path.join(dir, name);
        if (fs.existsSync(src) && !fs.existsSync(dest)) {
          try { fs.symlinkSync(src, dest); } catch { try { fs.copyFileSync(src, dest); } catch { /* compile will report missing header */ } }
          if (fs.existsSync(dest)) staged.push(dest);
        }
      }
      try {
        r = await run(tectonicPath, [base]);
        log += r.out;
      } finally {
        for (const p of staged) { try { fs.unlinkSync(p); } catch { /* already gone */ } }
      }
    } else {
      const engine = xelatexPath || 'xelatex';
      const xelatex = ['-interaction=nonstopmode', '--no-shell-escape', base];
      r = await run(engine, xelatex); log += r.out;
      if (!r.err) { const b = await run('bibtex', [base.replace(/\.tex$/i, '')]); log += b.out; }
      if (!r.err) { r = await run(engine, xelatex); log += r.out; }
      if (!r.err) { r = await run(engine, xelatex); log += r.out; }
      if (r.err && r.err.code === 'ENOENT') log += `\nNo TeX engine found (looked for xelatex, then tectonic). Install XeLaTeX from Doctor → Install.`;
    }
    const ok = !r.err && fs.existsSync(abs.replace(/\.tex$/i, '.pdf'));
    sendJson(res, ok ? 200 : 500, { ok, path: relDisplay(repoRoot, abs), logTail: log.slice(-8000) });
  }

  async function handleApi(req, res, url) {
    const seg = url.pathname.split('/').filter(Boolean); // ['api', ...]
    const method = req.method;

    if (method === 'GET' && url.pathname === '/api/health') return sendJson(res, 200, { ok: true, service: 'dr-lones-academic-engine-local-ui', time: new Date().toISOString() });
    if (method === 'GET' && url.pathname === '/api/doctor') {
      const doctor = await getDoctor(repoRoot);
      doctor.binaries = doctor.binaries.map((b) => ({ ...b, install: installPlanFor(b.id) }));
      return sendJson(res, 200, doctor);
    }
    if (method === 'GET' && url.pathname === '/api/workflows') return sendJson(res, 200, { workflows: listWorkflows() });
    if (method === 'GET' && url.pathname === '/api/skills') return sendJson(res, 200, { skills: await listSkills(repoRoot) });
    if (method === 'GET' && url.pathname === '/api/usage') return sendJson(res, 200, loadUsage(repoRoot));
    if (method === 'GET' && url.pathname === '/api/workspace') return sendJson(res, 200, { root: repoRoot });
    if (method === 'GET' && url.pathname === '/api/runner-options') return sendJson(res, 200, await getRunnerOptions());
    if (method === 'GET' && url.pathname === '/api/github') return sendJson(res, 200, githubStatus(repoRoot));
    if (method === 'POST' && url.pathname === '/api/hub/build') { const body = await readBody(req); return sendJson(res, 200, await generateCourseHub(repoRoot, { code: body.code || undefined, syncFiles: body.syncFiles !== false })); }
    if (method === 'POST' && url.pathname === '/api/hub/homepage') { const body = await readBody(req).catch(() => ({})); return sendJson(res, 200, await generateInstructorHomepage(repoRoot, { force: Boolean(body?.force) })); }
    if (method === 'GET' && url.pathname === '/api/profile') return sendJson(res, 200, await getProfile(repoRoot));
    if ((method === 'PUT' || method === 'POST') && url.pathname === '/api/profile') return sendJson(res, 200, await saveInstructorDetails(repoRoot, await readBody(req)));
    if (method === 'POST' && url.pathname === '/api/cv') return sendJson(res, 200, await saveCv(repoRoot, await readBody(req, 30 * 1024 * 1024)));
    if (method === 'POST' && url.pathname === '/api/github/connect') return sendJson(res, 200, await connectGitHub(repoRoot, await readBody(req)));
    if (method === 'POST' && url.pathname === '/api/github/disconnect') { await readBody(req).catch(() => {}); return sendJson(res, 200, disconnectGitHub(repoRoot)); }
    if (method === 'POST' && url.pathname === '/api/github/publish') return sendJson(res, 200, await publishGitHubPages(repoRoot, await readBody(req)));
    if (method === 'GET' && url.pathname === '/api/tools/plan') return sendJson(res, 200, { platform: process.platform, tools: getToolPlans() });
    if (method === 'POST' && url.pathname === '/api/tools/install') {
      const body = await readBody(req);
      const task = installs.start(body.tool);
      return sendJson(res, 202, { task: installs.publicTask(task) });
    }
    if (seg[1] === 'tools' && seg[2] === 'install' && seg[3]) {
      const id = decodeURIComponent(seg[3]);
      if (method === 'GET' && seg.length === 4) {
        const task = installs.get(id);
        if (!task) throw new HttpError(404, 'install task not found');
        return sendJson(res, 200, { task: installs.publicTask(task), logs: task.logs });
      }
      if (method === 'POST' && seg[4] === 'cancel') {
        await readBody(req).catch(() => {});
        const task = installs.cancel(id);
        if (!task) throw new HttpError(404, 'install task not found');
        return sendJson(res, 200, { task: installs.publicTask(task), logs: task.logs });
      }
      if (method === 'GET' && seg[4] === 'events') {
        const task = installs.get(id);
        if (!task) throw new HttpError(404, 'install task not found');
        res.writeHead(200, { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-cache', Connection: 'keep-alive' });
        const send = (ev) => res.write(`event: install\ndata: ${JSON.stringify(ev)}\n\n`);
        for (const l of task.logs) send({ type: 'log', line: l });
        if (!['running', 'queued'].includes(task.status)) send({ type: 'done', code: task.exitCode, status: task.status });
        if (['running', 'queued'].includes(task.status)) {
          const unsub = installs.subscribe(id, send);
          const hb = setInterval(() => res.write(': ping\n\n'), 15000);
          req.on('close', () => { clearInterval(hb); unsub(); });
        } else res.end();
        return;
      }
    }
    if (method === 'POST' && url.pathname === '/api/command') {
      const body = await readBody(req);
      const spec = await resolveCommand(repoRoot, body.command, String(body.courseCode || ''));
      if (body.options && typeof body.options === 'object') Object.assign(spec.options, body.options);
      const job = await startJob({ ...spec, runner: body.runner, checkpoints: Boolean(body.checkpoints), model: body.model, variant: body.variant });
      return sendJson(res, 202, { job });
    }
    if (method === 'GET' && url.pathname === '/api/runners') {
      const doctor = await getDoctor(repoRoot);
      const byId = Object.fromEntries(doctor.binaries.map((b) => [b.id, b]));
      return sendJson(res, 200, { runners: listRunnerMeta().map((r) => { const b = byId[r.binary]; return { ...r, installed: !!b?.installed, version: b?.version ?? null, remediation: b?.remediation ?? null }; }) });
    }

    if (method === 'GET' && url.pathname === '/api/license') return sendJson(res, 200, await getLocalLicenseInfo(repoRoot));
    if (url.pathname === '/api/courses' && method === 'GET') {
      await ensureAllCourseFolders(repoRoot);
      const courses = await listCourses(repoRoot);
      return sendJson(res, 200, { courses, license: await getLocalLicenseInfo(repoRoot) });
    }
    if (url.pathname === '/api/courses' && method === 'POST') {
      const body = await readBody(req);
      return sendJson(res, 201, await createCourse(repoRoot, body));
    }
    if (url.pathname === '/api/courses/import' && method === 'POST') {
      const body = await readBody(req, 220 * 1024 * 1024);
      const buffer = Buffer.from(String(body.dataBase64 || ''), 'base64');
      if (!buffer.length) throw new HttpError(400, 'No zip data received (expected { dataBase64, overwrite? }).');
      return sendJson(res, 201, await importCourseBackup(repoRoot, buffer, { overwrite: body.overwrite === true }));
    }
    if (url.pathname === '/api/sample-course' && method === 'POST') {
      return sendJson(res, 201, await seedSampleCourse(repoRoot));
    }

    // Voice & video (Prompt2Render narration) settings + provisioning.
    if (url.pathname === '/api/voice-settings' && method === 'GET') {
      const st = voiceStatus(repoRoot);
      return sendJson(res, 200, { settings: st.settings, checks: st.checks, engineHome: st.engineHome, provisioning: provisionRunning(repoRoot) });
    }
    if (url.pathname === '/api/voice-settings' && (method === 'PUT' || method === 'POST')) {
      const body = await readBody(req).catch(() => ({}));
      const saved = saveVoiceSettings(repoRoot, body || {});
      // Keys are written only to the engine .env (never persisted in settings JSON).
      const keyWrites = {};
      if (body?.geminiApiKey) keyWrites.GEMINI_API_KEY = String(body.geminiApiKey).trim();
      if (body?.llmApiKey && LLM_KEY_ENV[saved.llmMode]) keyWrites[LLM_KEY_ENV[saved.llmMode]] = String(body.llmApiKey).trim();
      if (Object.keys(keyWrites).length) writeEngineEnv(resolveEngineHome(repoRoot), keyWrites);
      return sendJson(res, 200, { settings: saved });
    }
    if (url.pathname === '/api/voice/llm-test' && method === 'POST') {
      const body = await readBody(req).catch(() => ({}));
      return sendJson(res, 200, await testLlmConnection(repoRoot, { apiKey: body?.apiKey || '' }));
    }
    if (url.pathname === '/api/voice/status' && method === 'GET') {
      const status = voiceStatus(repoRoot);
      const checks = { ...status.checks, ffmpeg: !!findOnPath('ffmpeg'), ffprobe: !!findOnPath('ffprobe') };
      return sendJson(res, 200, { ...status, checks, provisioning: provisionRunning(repoRoot), logTail: provisionLogTail(repoRoot) });
    }
    if (url.pathname === '/api/voice/provision' && method === 'POST') {
      if (provisionRunning(repoRoot)) throw new HttpError(409, 'Voice provisioning is already running — watch the log below.');
      if (!startProvision(repoRoot)) throw new HttpError(409, 'Voice provisioning is already running — watch the log below.');
      return sendJson(res, 202, { started: true });
    }
    if (url.pathname === '/api/voice/preview' && method === 'POST') {
      const body = await readBody(req).catch(() => ({}));
      const wav = synthPreview(repoRoot, body?.text);
      res.writeHead(200, { 'Content-Type': 'audio/wav', 'Content-Length': wav.length, 'Cache-Control': 'no-store' });
      return res.end(wav);
    }

    // /api/courses/:code[/...]
    if (seg[1] === 'courses' && seg[2]) {
      const code = decodeURIComponent(seg[2]);
      if (method === 'DELETE' && seg.length === 3) {
        const activeJob = jobs.lock.holder(code.toUpperCase());
        if (activeJob) throw new HttpError(409, `A generation job is still running for ${code.toUpperCase()} — stop it first, then delete the course.`);
        const out = await deleteCourse(repoRoot, code);
        if (out.hadPublishedDocs) {
          try {
            const hub = await generateCourseHub(repoRoot);
            out.hubUpdated = true;
            out.hubSource = hub.homepageSource;
          } catch { out.hubUpdated = false; }
        }
        return sendJson(res, 200, out);
      }
      if (method === 'POST' && seg[3] === 'clone') {
        const body = await readBody(req);
        return sendJson(res, 201, await cloneCourse(repoRoot, code, body));
      }
      if (method === 'GET' && seg[3] === 'schedule.ics') {
        const { buffer, filename } = await collectScheduleIcs(repoRoot, code, {
          start: url.searchParams.get('start') || undefined,
          days: url.searchParams.get('days') || undefined,
          time: url.searchParams.get('time') || undefined,
          mins: url.searchParams.get('mins') || undefined,
        });
        res.writeHead(200, {
          'Content-Type': 'text/calendar; charset=utf-8',
          'Content-Disposition': `attachment; filename="${filename}"`,
          'Content-Length': buffer.length,
        });
        res.end(buffer);
        return;
      }
      if (seg[3] === 'build-queue') {
        if (method === 'GET') return sendJson(res, 200, { queue: await readBuildQueue(repoRoot, code) });
        if (method === 'POST') {
          const body = await readBody(req);
          return sendJson(res, 200, { queue: await writeBuildQueue(repoRoot, code, body) });
        }
        if (method === 'DELETE') return sendJson(res, 200, await clearBuildQueue(repoRoot, code));
      }
      if (method === 'GET' && (seg[3] === 'docx-all' || seg[3] === 'pptx-all')) {
        const isDocx = seg[3] === 'docx-all';
        const { buffer, filename } = isDocx
          ? await collectDocxAll(repoRoot, code)
          : await collectPptxAll(repoRoot, code);
        res.writeHead(200, {
          'Content-Type': 'application/zip',
          'Content-Disposition': `attachment; filename="${filename}"`,
          'Content-Length': buffer.length,
        });
        res.end(buffer);
        return;
      }
      if (method === 'GET' && seg[3] === 'epub') {
        const { buffer, filename } = await collectEpub(repoRoot, code, { lecture: url.searchParams.get('lecture') || undefined });
        res.writeHead(200, {
          'Content-Type': 'application/epub+zip',
          'Content-Disposition': `attachment; filename="${filename}"`,
          'Content-Length': buffer.length,
        });
        res.end(buffer);
        return;
      }
      if (method === 'POST' && seg[3] === 'gradebook' && seg[4] === 'import') {
        const body = await readBody(req);
        return sendJson(res, 201, await importApprovedLedger(repoRoot, code, {
          lecture: body.lecture,
          csv: body.csv,
          approvedBy: body.approvedBy,
          overwrite: body.overwrite === true,
        }));
      }
      if (method === 'GET' && seg[3] === 'gradebook') {
        const book = await collectGradebook(repoRoot, code);
        if (url.searchParams.get('format') === 'csv') {
          const csv = Buffer.from(gradebookCsv(book), 'utf8');
          res.writeHead(200, {
            'Content-Type': 'text/csv; charset=utf-8',
            'Content-Disposition': `attachment; filename="${book.code}-gradebook.csv"`,
            'Content-Length': csv.length,
          });
          res.end(csv);
          return;
        }
        return sendJson(res, 200, book);
      }
      if (method === 'GET' && seg[3] === 'docx') {
        const lecture = url.searchParams.get('lecture') || '';
        if (!lecture) throw new HttpError(400, 'Word export needs ?lecture=<id>.');
        const { buffer, filename } = await collectDocx(repoRoot, code, lecture);
        res.writeHead(200, {
          'Content-Type': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
          'Content-Disposition': `attachment; filename="${filename}"`,
          'Content-Length': buffer.length,
        });
        res.end(buffer);
        return;
      }
      if (method === 'GET' && seg[3] === 'pptx') {
        const lecture = url.searchParams.get('lecture') || '';
        if (!lecture) throw new HttpError(400, 'PPTX export needs ?lecture=<id>.');
        const result=await collectPptx(repoRoot,code,lecture,url.searchParams.get('mode'));
        if(!result.buffer)return sendJson(res,200,result);
        const {buffer,filename}=result;
        res.writeHead(200, {
          'Content-Type': 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
          'Content-Disposition': `attachment; filename="${filename}"`,
          'Content-Length': buffer.length,
        });
        res.end(buffer);
        return;
      }
      if (method === 'GET' && seg[3] === 'qti-quiz') {
        const preview=url.searchParams.has('review');
        const result=await collectQtiPackage(repoRoot, code, { lecture: url.searchParams.get('lecture') || undefined,preview });
        const token=hash(JSON.stringify(result.report));
        if(preview)return sendJson(res,200,{...result,token});
        if(result.skipped&&url.searchParams.get('accept')!==token)throw new HttpError(409,'Review skipped questions in Publish before downloading.');
        const {buffer,filename}=result;
        res.writeHead(200, {
          'Content-Type': 'application/zip',
          'Content-Disposition': `attachment; filename="${filename}"`,
          'Content-Length': buffer.length,
        });
        res.end(buffer);
        return;
      }
      if (method === 'GET' && seg[3] === 'backup') {
        const { buffer, filename } = await collectCourseBackup(repoRoot, code);
        res.writeHead(200, {
          'Content-Type': 'application/zip',
          'Content-Disposition': `attachment; filename="${filename}"`,
          'Content-Length': buffer.length,
        });
        res.end(buffer);
        return;
      }
      if (method === 'GET' && seg[3] === 'moodle-quiz') {
        const preview=url.searchParams.has('review');
        const result=await collectMoodleQuiz(repoRoot, code, { lecture: url.searchParams.get('lecture') || undefined,preview });
        const token=hash(JSON.stringify(result.report));
        if(preview)return sendJson(res,200,{...result,token});
        if(result.skipped&&url.searchParams.get('accept')!==token)throw new HttpError(409,'Review skipped questions in Publish before downloading.');
        const {buffer,filename}=result;
        res.writeHead(200, {
          'Content-Type': 'application/xml; charset=utf-8',
          'Content-Disposition': `attachment; filename="${filename}"`,
          'Content-Length': buffer.length,
        });
        res.end(buffer);
        return;
      }
      if (method === 'GET' && seg[3] === 'common-cartridge') {
        const { buffer, filename } = await collectCommonCartridge(repoRoot, code);
        res.writeHead(200, {
          'Content-Type': 'application/zip',
          'Content-Disposition': `attachment; filename="${filename}"`,
          'Content-Length': buffer.length,
        });
        res.end(buffer);
        return;
      }
      if (method === 'GET' && seg[3] === 'student-zip') {
        const { buffer, filename } = await collectStudentZip(repoRoot, code, { lecture: url.searchParams.get('lecture') || undefined });
        res.writeHead(200, {
          'Content-Type': 'application/zip',
          'Content-Disposition': `attachment; filename="${filename}"`,
          'Content-Length': buffer.length,
        });
        res.end(buffer);
        return;
      }
      if (method === 'GET' && seg[3] === 'accreditation') {
        const up = code.toUpperCase();
        const accrDir = path.join(repoRoot, 'Accreditation', up);
        const programReports = [];
        try {
          for (const e of fs.readdirSync(path.join(repoRoot, 'Accreditation'), { withFileTypes: true })) {
            if (e.isDirectory() && fs.existsSync(path.join(repoRoot, 'Accreditation', e.name, 'self-assessment-report.tex'))) programReports.push(e.name);
          }
        } catch { /* no Accreditation folder yet */ }
        return sendJson(res, 200, {
          code: up,
          hasMatrix: fs.existsSync(path.join(accrDir, 'co-po-attainment.tex')),
          hasAttainmentData: fs.existsSync(path.join(accrDir, 'attainment-data.yaml')),
          programReports,
        });
      }
      if (method === 'GET' && seg.length === 3) return sendJson(res, 200, await getCourseDetail(repoRoot, code));
      if (method === 'GET' && seg[3] === 'quality') {
        const lecture = url.searchParams.get('lecture');
        return sendJson(res, 200, await scanQuality(repoRoot, code.toUpperCase(), lecture));
      }
      if (method === 'GET' && seg[3] === 'schedule') return sendJson(res, 200, await getLectureSchedule(repoRoot, code));
      if (method === 'GET' && seg[3] === 'progress') return sendJson(res, 200, await getCourseProgress(repoRoot, code));
      if (method === 'GET' && seg[3] === 'library') return sendJson(res, 200, await getCourseLibrary(repoRoot, code));
      if (method === 'GET' && seg[3] === 'publish') {
        const lecture = url.searchParams.get('lecture') || undefined;
        return sendJson(res, 200, await publishPlan(repoRoot, code, { lecture }));
      }
      if (method === 'POST' && seg[3] === 'publish') {
        const body = await readBody(req);
        return sendJson(res, 200, await publishCourse(repoRoot, code, { dryRun: body.dryRun !== false, lecture: body.lecture || undefined }));
      }
      // Lecture-wise publish aliases: /api/courses/:code/lectures/:lecture/publish
      if (seg[4] && seg[5] === 'publish' && (method === 'GET' || method === 'POST')) {
        const lecture = decodeURIComponent(seg[4]);
        if (method === 'GET') return sendJson(res, 200, await publishPlan(repoRoot, code, { lecture }));
        const body = await readBody(req);
        return sendJson(res, 200, await publishCourse(repoRoot, code, { dryRun: body.dryRun !== false, lecture }));
      }
      if (method === 'POST' && seg[3] === 'sources') {
        const body = await readBody(req, 140 * 1024 * 1024);
        return sendJson(res, 201, await importSource(repoRoot, code, body));
      }
      if (method === 'GET' && seg[3] === 'lectures' && seg[4] && seg[5] === 'citations') {
        return sendJson(res, 200, await citationsForLecture(repoRoot, code.toUpperCase(), decodeURIComponent(seg[4])));
      }
      if (method === 'GET' && seg[3] === 'lectures') {
        const { lectures } = await lectureArtifacts(repoRoot, code);
        return sendJson(res, 200, { lectures });
      }
    }

    if(url.pathname==='/api/lesson-review' && method==='POST'){
      const b=await readBody(req);
      if(b.action==='inspect')return sendJson(res,200,await inspectScene(repoRoot,b.code,b.lecture));
      if(jobs.lock.holder(b.code))throw new HttpError(409,'Wait for the build to finish.');
      return sendJson(res,200,b.action==='replace'?acceptScene(repoRoot,b):await review(repoRoot,b));
    }
    if (url.pathname === '/api/revision' && method === 'POST') {
      return sendJson(res, 200, await revision(repoRoot, await readBody(req), jobs.lock));
    }
    if (url.pathname === '/api/file' && method === 'GET') return handleFile(req, res, url);
    if (url.pathname === '/api/compile' && method === 'POST') { const body = await readBody(req); return compileTex(res, body); }
    if (url.pathname === '/api/quality/score' && method === 'POST') {
      const body = await readBody(req);
      return sendJson(res, 200, { ...(await runQualityScore(repoRoot, body.path || '')), gate: QUALITY_GATE });
    }

    // SaaS execution dispatch: called by the web tier with EXECUTION_SECRET.
    // Validates/builds the workflow prompt, then either returns a dry-run
    // acknowledgement (no agent spawned) or starts a real daemon job and
    // calls back to the SaaS tier when it finishes.
    if (url.pathname === '/api/dispatch' && method === 'POST') {
      const secret = process.env.EXECUTION_SECRET || '';
      if (!secret) throw new HttpError(503, 'execution dispatch disabled (EXECUTION_SECRET unset)');
      if (!isValidToken(req.headers['x-execution-secret'], secret)) throw new HttpError(401, 'invalid execution secret');
      const body = await readBody(req);
      const { courseCode, lecture, workflow = 'build-week', runner = 'claude-code', dryRun = false, callbackUrl = '' } = body;
      if (!courseCode) throw new HttpError(400, 'courseCode is required');
      const prompt = buildPrompt(workflow, { courseCode: String(courseCode), lecture, options: body.options || {}, instructor: getInstructorDetailsSync(repoRoot) });
      const callback = async (status, exitCode) => {
        if (!callbackUrl) return;
        try {
          await fetch(callbackUrl, {
            method: 'POST',
            headers: { 'content-type': 'application/json', 'x-execution-secret': secret },
            body: JSON.stringify({ status, exitCode }),
            signal: AbortSignal.timeout(8000),
          });
        } catch (e) { console.error(`[dispatch] completion callback to ${callbackUrl} failed (${e?.message || e}); SaaS job will stay dispatched — check SAAS_CALLBACK_URL reachability from this daemon.`); }
      };
      if (dryRun) {
        void callback('done', 0);
        return sendJson(res, 202, { dryRun: true, jobId: `dry-${Date.now()}`, promptPreview: prompt.slice(0, 400) });
      }
      // Non-interactive dispatch: workflow templates may say "pause for
      // approval" for the interactive Studio; a dispatched job must execute
      // fully (including compile) and report back via callback.
      const dispatchPrompt = `${prompt}\n\nNON-INTERACTIVE DISPATCH: do not pause for approval and do not stop after an outline. Execute the work fully to completion, including compiling any LaTeX you produce, then finish with a one-paragraph summary of files created.`;
      const job = await startJob({ runner, courseCode: String(courseCode), workflow, lecture, checkpoints: false, prompt: dispatchPrompt });
      jobs.subscribe(job.id, (ev) => { if (ev.type === 'done') void callback(ev.cancelled ? 'failed' : ev.code === 0 ? 'done' : 'failed', ev.code); });
      return sendJson(res, 202, { dryRun: false, jobId: job.id });
    }

    if (url.pathname === '/api/jobs' && method === 'POST') {
      const body = await readBody(req);
      const job = await startJob(body);
      return sendJson(res, 202, { job });
    }
    if (seg[1] === 'jobs' && seg[2]) {
      const jobId = decodeURIComponent(seg[2]);
      if (method === 'GET' && seg.length === 3) {
        const job = jobs.get(jobId);
        if (!job) throw new HttpError(404, 'job not found');
        return sendJson(res, 200, { job: jobs.publicJob(job), events: jobs.publicEvents(job) });
      }
      if (method === 'GET' && seg[3] === 'events') {
        const job = jobs.get(jobId);
        if (!job) throw new HttpError(404, 'job not found');
        res.writeHead(200, { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-cache', Connection: 'keep-alive' });
        const send = (ev) => res.write(`event: job\ndata: ${JSON.stringify(ev)}\n\n`);
        for (const ev of jobs.publicEvents(job)) send(ev);
        const unsub = jobs.subscribe(jobId, send);
        const heartbeat = setInterval(() => res.write(': heartbeat\n\n'), 15000);
        req.on('close', () => { clearInterval(heartbeat); unsub(); });
        return;
      }
      if (method === 'POST' && seg[3] === 'cancel') { await readBody(req).catch(() => {}); return sendJson(res, 200, { job: jobs.cancel(jobId) }); }
      if (method === 'POST' && seg[3] === 'approve') { await readBody(req).catch(() => {}); return sendJson(res, 200, { job: jobs.approve(jobId) }); }
    }

    throw new HttpError(404, 'unknown API route');
  }

  const server = http.createServer(async (req, res) => {
    const url = new URL(req.url, 'http://127.0.0.1');
    try {
      // Loopback-only by default. LOCAL_UI_ALLOW_NETWORK=1 (compose sidecar
      // on an isolated container network) relaxes this; token auth still applies.
      if (process.env.LOCAL_UI_ALLOW_NETWORK !== '1' && !isLoopbackAddress(req.socket.remoteAddress)) {
        return sendJson(res, 403, { error: 'AcadEng accepts loopback connections only (127.0.0.1).' });
      }
      if (url.pathname.startsWith('/api/')) {
        // EventSource cannot send headers — SSE may carry the token in the query.
        // /api/dispatch is exempt here: it authenticates with EXECUTION_SECRET inside.
        if (!authed(req, url) && url.pathname !== '/api/dispatch') return sendJson(res, 401, { error: 'Missing or invalid session token (x-session-token header or ?token=).' });
        return await handleApi(req, res, url);
      }
      return sendJson(res, 404, { error: 'not found' });
    } catch (err) {
      const status = err instanceof HttpError ? err.status : 500;
      if (status >= 500) console.error('[local-ui]', err);
      if (!res.headersSent) sendJson(res, status, { error: err.message || 'internal error' });
      else res.end();
    }
  });

  return { server, token, jobs };
}

export function startServer({ repoRoot, port = 4310, token = generateToken(), host = '127.0.0.1' } = {}) {
  const { server, jobs } = createApp({ repoRoot, token });
  return new Promise((resolve) => {
    server.listen(port, host, () => resolve({ server, jobs, token, port: server.address().port, url: `http://127.0.0.1:${server.address().port}/?token=${token}` }));
  });
}
