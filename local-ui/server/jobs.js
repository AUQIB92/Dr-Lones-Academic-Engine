import { recordBuilt } from './review.js';
import { videoLanguage } from './teaching.js';
import { videoOutputCheck } from './video-output.js';
import crypto from 'node:crypto';
import { HttpError } from './security.js';
import { createRunner, RUNNER_IDS } from './runners/index.js';
import { buildPrompt, WORKFLOWS } from './runners/prompts.js';
import { recordUsage } from './usage.js';
import { getInstructorDetailsSync } from './profile.js';

/** One running job per course — prevents two writers colliding in the same course/week tree. */
export class JobLock {
  constructor() { this.active = new Map(); }
  tryAcquire(courseCode, jobId) {
    if (this.active.has(courseCode)) return false;
    this.active.set(courseCode, jobId);
    return true;
  }
  release(courseCode, jobId) {
    if (this.active.get(courseCode) === jobId) this.active.delete(courseCode);
  }
  holder(courseCode) { return this.active.get(courseCode) || null; }
}

export class JobManager {
  constructor(repoRoot) {
    this.repoRoot = repoRoot;
    this.lock = new JobLock();
    this.jobs = new Map(); // id -> job
    this.listeners = new Map(); // id -> Set<fn>
  }

  _emit(job, event) {
    const enriched = { jobId: job.id, at: new Date().toISOString(), ...event };
    job.events.push(enriched);
    if (job.events.length > 3000) job.events.splice(0, job.events.length - 3000);
    for (const fn of this.listeners.get(job.id) || []) { try { fn(enriched); } catch { /* dead listener */ } }
    return enriched;
  }

  subscribe(jobId, fn) {
    if (!this.listeners.has(jobId)) this.listeners.set(jobId, new Set());
    this.listeners.get(jobId).add(fn);
    return () => this.listeners.get(jobId)?.delete(fn);
  }

  get(jobId) { return this.jobs.get(jobId) || null; }

  /** spec: {runner, courseCode, workflow, lecture, topic, options, checkpoints, model, variant} */
  create(spec = {}, {before,scene}={}) {
    const { runner: runnerId, courseCode, workflow, lecture, topic, options = {}, checkpoints = false, model = '', variant = '' } = spec;
    if (!RUNNER_IDS.includes(runnerId)) throw new HttpError(400, `runner must be one of: ${RUNNER_IDS.join(', ')}`);
    if (!scene && !WORKFLOWS[workflow]) throw new HttpError(400, `unknown workflow "${workflow}"`);
    // Model / variant are passed as CLI args (no shell), but keep them tidy anyway.
    const cleanModel = String(model || '').trim().replace(/[^A-Za-z0-9_.\/:@+-]/g, '').slice(0, 80);
    const cleanVariant = String(variant || '').trim().replace(/[^A-Za-z0-9_.-]/g, '').slice(0, 32);
    const prompt = scene?.prompt || spec.prompt || buildPrompt(workflow, { courseCode, lecture, topic, options, instructor: getInstructorDetailsSync(this.repoRoot) });

    const id = crypto.randomUUID();
    if (!this.lock.tryAcquire(courseCode, id)) {
      throw new HttpError(409, `A job (${this.lock.holder(courseCode)}) is already running for ${courseCode || 'the general workspace (no course)'}. Wait for it to finish or cancel it — two writers must never touch the same course/week tree.`);
    }
    const adapter = createRunner(runnerId, this.repoRoot);
    const job = {
      id, runner: runnerId, courseCode, workflow, lecture: lecture || null, topic: topic || null,
      options, checkpoints: Boolean(checkpoints), status: 'running', stage: null,
      events: [], createdAt: new Date().toISOString(), finishedAt: null, exitCode: null,
      model: cleanModel || null, variant: cleanVariant || null,
      usage: null, adapter,
    };
    this.jobs.set(id, job);
    this._emit(job, { type: 'stage', stage: 'Outline & Citations' });
    this._emit(job, { type: 'log', text: `Starting ${workflow} with ${adapter.label} for ${courseCode}${lecture ? '/' + lecture : ''}…` });

    const verifyVideo = scene?.finish || (workflow === 'explainer-video' ? videoOutputCheck(this.repoRoot, courseCode, lecture) : null);
    adapter.runWorkflow({ prompt, narration: workflow === 'explainer-video' ? videoLanguage(options) : '', checkpoints: Boolean(checkpoints), model: cleanModel, variant: cleanVariant }, async (ev) => {
      if (ev.type === 'stage') job.stage = ev.stage;
      if (ev.type === 'checkpoint') job.status = 'awaiting-approval';
      if (ev.type === 'usage') job.usage = ev.usage;
      if (ev.type === 'done') {
        if (verifyVideo && !ev.cancelled && ev.code === 0) {
          this._emit(job, {type:'stage', stage:'Checking video, narration and caption timing'});
          const message = await verifyVideo();
          if (message) {
            this._emit(job, { type: 'error', message });
            ev = { ...ev, code: 1 };
          }
        }
        if(before && !ev.cancelled && ev.code===0){
          try { await recordBuilt(this.repoRoot,courseCode,lecture,before); }
          catch { this._emit(job,{type:'log',text:'Unable to save dependency history. Check the lecture review.'}); }
        }
        job.status = ev.cancelled ? 'cancelled' : (ev.code === 0 ? 'done' : 'failed');
        job.exitCode = ev.code; job.finishedAt = new Date().toISOString();
        this.lock.release(courseCode, id);
        // Track token & cost usage durably (best effort; never blocks the job).
        try {
          recordUsage(this.repoRoot, {
            id: job.id, at: job.finishedAt, courseCode: job.courseCode, workflow: job.workflow,
            runner: job.runner, model: cleanModel, variant: cleanVariant,
            label: options?.command || job.topic || workflow, status: job.status, usage: job.usage,
          });
        } catch { /* usage tracking never fails a job */ }
      }
      this._emit(job, ev);
      if (ev.type === 'stage') job.status = 'running';
    }).catch((err) => {
      job.status = 'failed'; job.finishedAt = new Date().toISOString();
      this.lock.release(courseCode, id);
      try {
        recordUsage(this.repoRoot, {
          id: job.id, at: job.finishedAt, courseCode: job.courseCode, workflow: job.workflow,
          runner: job.runner, model: cleanModel, variant: cleanVariant,
          label: options?.command || job.topic || workflow, status: job.status, usage: job.usage,
        });
      } catch { /* ignore */ }
      this._emit(job, { type: 'error', message: err.message });
      this._emit(job, { type: 'done', code: -1, cancelled: false });
    });

    return this.publicJob(job);
  }

  cancel(jobId) {
    const job = this.get(jobId);
    if (!job) throw new HttpError(404, 'job not found');
    if (['done', 'failed', 'cancelled'].includes(job.status)) return this.publicJob(job);
    job.adapter?.cancel();
    this._emit(job, { type: 'log', text: 'Cancellation requested (SIGINT)…' });
    return this.publicJob(job);
  }

  approve(jobId) {
    const job = this.get(jobId);
    if (!job) throw new HttpError(404, 'job not found');
    job.adapter?.approve();
    if (job.status === 'awaiting-approval') job.status = 'running';
    this._emit(job, { type: 'approval', text: 'Approved & continuing by faculty.' });
    return this.publicJob(job);
  }

  publicJob(job) {
    if (!job) return null;
    const { adapter, ...rest } = job;
    return { ...rest, events: undefined };
  }

  publicEvents(job) { return job ? job.events : []; }
}
