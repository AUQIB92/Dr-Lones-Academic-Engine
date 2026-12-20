'use client';
import { useCallback, useEffect, useState } from 'react';
import { Circle, CircleAlert, CircleCheck, Download, FileUp, LoaderCircle, RefreshCw, Trash2, Upload, WandSparkles, X } from 'lucide-react';
import { ToolInstallLog, useToolInstall } from './ToolInstaller';
import type { DoctorData } from '@/lib/api';
import { api, postJson } from '@/lib/api';
import { Field, Tag, fieldCls, btnPrimary, btnGhost, cn } from './ui';

function Shell({ open, onClose, title, children, wide = false }: { open: boolean; onClose: () => void; title: string; children: React.ReactNode; wide?: boolean }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    if (open) window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 grid place-items-center p-4" role="dialog" aria-modal="true" aria-label={title}>
      <button type="button" aria-label="Close dialog" onClick={onClose} className="absolute inset-0 bg-slate-950/42 backdrop-blur-[10px]" />
      <div className={cn('animate-scale-in relative max-h-[88vh] w-full overflow-auto rounded-[20px] bg-[#fffdf9]/96 p-6 shadow-[0_32px_80px_-24px_rgba(15,23,42,0.55),0_2px_6px_rgba(15,23,42,0.08)] ring-1 ring-white/70 backdrop-blur-2xl dark:bg-slate-900/95 dark:ring-white/10', wide ? 'max-w-3xl' : 'max-w-md')}>
        <div className="mb-4 flex items-start justify-between gap-3">
          <h2 className="font-serif text-[1.15rem] font-semibold tracking-[-0.015em] text-slate-900 dark:text-white">{title}</h2>
          <button type="button" onClick={onClose} aria-label="Close" className="grid h-8 w-8 place-items-center rounded-[10px] text-slate-400 transition hover:bg-slate-900/[0.055] hover:text-slate-700 dark:hover:bg-slate-800"><X className="h-4 w-4" /></button>
        </div>
        {children}
      </div>
    </div>
  );
}

export function DeleteCourseDialog({ open, code, title, onClose, onConfirm }: {
  open: boolean; code: string; title: string;
  onClose: () => void; onConfirm: () => Promise<void> | void;
}) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  useEffect(() => { if (open) { setErr(''); setBusy(false); } }, [open, code]);
  const confirm = async () => {
    setBusy(true); setErr('');
    try { await onConfirm(); onClose(); }
    catch (e) { setErr(e instanceof Error ? e.message : 'Could not delete this course'); setBusy(false); }
  };
  return (
    <Shell open={open} onClose={busy ? () => {} : onClose} title={`Delete course ${code}?`}>
      <div className="space-y-3 text-sm leading-relaxed text-slate-600 dark:text-slate-300">
        <p>You are about to delete the active course <strong className="text-slate-900 dark:text-white">{code}{title && title !== code ? ` — ${title}` : ''}</strong>.</p>
        <div className="rounded-2xl bg-amber-50 px-3.5 py-3 text-[12.5px] leading-relaxed text-amber-900 ring-1 ring-inset ring-amber-600/15 dark:bg-amber-500/[0.08] dark:text-amber-200 dark:ring-amber-400/20">
          Its syllabus, lecture schedule &amp; plans, slides, notes, assignments, labs, exam practice, videos, handouts, sources and published docs are moved to <code className="font-mono text-[11.5px]">.studio/trash/{code}-…/</code> inside your workspace. Other courses are untouched.
        </div>
        <p className="text-[12px] text-slate-400">The course disappears from Active courses and Studio. Files remain recoverable from the workspace <code className="font-mono text-[11.5px]">.studio/trash/</code> folder.</p>
        {err && <p className="rounded-xl bg-red-50 px-3 py-2 text-[12.5px] text-red-700 ring-1 ring-inset ring-red-600/15 dark:bg-red-950/50 dark:text-red-300">{err}</p>}
        <div className="flex flex-wrap justify-end gap-2 pt-1">
          <button type="button" onClick={onClose} disabled={busy} className={btnGhost}>Cancel</button>
          <button type="button" onClick={() => void confirm()} disabled={busy}
            className="inline-flex items-center gap-1.5 rounded-xl bg-red-600 px-4 py-2 text-sm font-semibold text-white shadow-sm transition hover:bg-red-700 disabled:opacity-60">
            {busy ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Trash2 className="h-4 w-4" />}
            {busy ? 'Deleting…' : `Delete ${code}`}
          </button>
        </div>
      </div>
    </Shell>
  );
}

export function DoctorDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [data, setData] = useState<DoctorData | null>(null);
  const [err, setErr] = useState('');
  const installer = useToolInstall();

  const load = useCallback(async () => {
    setErr('');
    try { setData(await api<DoctorData>('/api/doctor')); }
    catch (e) { setErr(e instanceof Error ? e.message : 'doctor failed'); }
  }, []);
  useEffect(() => { if (open) void load(); }, [open, load]);

  const missing = (data?.binaries || []).filter((b) => !b.installed);
  const installableMissing = missing.filter((b) => b.install?.installable);
  const busy = installer.state.status === 'running';

  const runInstall = async (id: string, label: string) => {
    const ok = await installer.install(id, label);
    if (ok) await load();
  };
  const [installSummary, setInstallSummary] = useState('');
  const installAll = async () => {
    // Continue past failures and summarise per tool at the end.
    const done: string[] = [];
    const failed: string[] = [];
    for (const b of installableMissing) {
      const ok = await installer.install(b.id, b.label);
      (ok ? done : failed).push(b.label);
    }
    setInstallSummary(
      failed.length
        ? `Installed: ${done.join(', ') || 'none'}. Failed: ${failed.join(', ')} — retry or install manually (see Fix column).`
        : `Installed everything missing${done.length ? `: ${done.join(', ')}` : ''}.`,
    );
    await load();
  };

  return (
    <Shell open={open} onClose={onClose} title="System & toolchain doctor" wide>
      <p className="mb-4 text-sm leading-relaxed text-slate-500 dark:text-slate-400">
        Checked on this machine only — no cloud account involved. Install what is missing here using
        {data?.platform === 'win32' ? ' Windows installers / winget' : data?.platform === 'darwin' ? ' macOS installers / Homebrew' : ' your Linux package manager'}; optional tools (Manim, Blender, FFmpeg) are only needed for video tracks.
      </p>
      {err && <p className="mb-3 rounded-xl bg-red-50 px-3 py-2 text-sm text-red-700 dark:bg-red-950 dark:text-red-300">{err}</p>}
      {data ? (
        <>
          <div className="overflow-hidden rounded-2xl ring-1 ring-stone-900/[0.075] dark:ring-white/10">
            <table className="w-full text-sm">
              <thead>
                <tr className="bg-white/70 text-left text-[10.5px] uppercase tracking-[0.12em] text-slate-400 dark:bg-white/[0.04]">
                  <th className="px-3.5 py-2.5 font-semibold">Tool</th>
                  <th className="px-3.5 py-2.5 font-semibold">Status</th>
                  <th className="px-3.5 py-2.5 font-semibold">Fix</th>
                  <th className="px-3.5 py-2.5 text-right font-semibold">Install</th>
                </tr>
              </thead>
              <tbody>
                {data.binaries.map((b) => {
                  const active = installer.state.tool === b.id && installer.state.status === 'running';
                  return (
                    <tr key={b.id} className="border-t border-stone-900/[0.07] dark:border-white/[0.06]">
                      <td className="px-3.5 py-2.5">
                        <strong className="text-slate-800 dark:text-slate-100">{b.label}</strong>
                        <code className="ml-1.5 rounded bg-stone-100/80 px-1.5 py-0.5 font-mono text-[10.5px] text-slate-500 dark:bg-white/[0.06] dark:text-slate-400">{b.id}</code>
                      </td>
                      <td className="px-3.5 py-2.5">
                        {b.installed
                          ? <span className="inline-flex items-center gap-1.5"><CircleCheck className="h-4 w-4 text-emerald-600" /><span className="max-w-36 truncate text-[12.5px] text-slate-500 dark:text-slate-400">{b.version || 'installed'}</span></span>
                          : <span className="inline-flex items-center gap-1.5 text-red-600 dark:text-red-400"><CircleAlert className="h-4 w-4" />missing</span>}
                      </td>
                      <td className="max-w-xs px-3.5 py-2.5 text-[12.5px] text-slate-500 dark:text-slate-400">
                        {b.installed ? <span className="text-slate-300 dark:text-slate-600">—</span> : (b.install?.preview || b.remediation || '')}
                      </td>
                      <td className="px-3.5 py-2.5 text-right">
                        {!b.installed && b.install?.installable ? (
                          <button type="button" disabled={busy} onClick={() => void runInstall(b.id, b.label)}
                            className="inline-flex items-center gap-1.5 rounded-full bg-gradient-to-b from-[#125362] to-[#0b3441] px-3 py-1.5 text-xs font-semibold text-white shadow-sm transition hover:-translate-y-px disabled:opacity-40 dark:bg-none dark:bg-white dark:text-slate-900"
                            title={b.install.preview || 'Install'}>
                            {active ? <LoaderCircle className="h-3.5 w-3.5 animate-spin" /> : <Download className="h-3.5 w-3.5" />}
                            {active ? 'Installing…' : 'Install'}
                          </button>
                        ) : !b.installed && b.install?.reason ? (
                          <span className="text-[11px] text-slate-400" title={b.install.reason}>manual</span>
                        ) : null}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <ToolInstallLog installer={installer} className="mt-3" />
          {installSummary && <p className="mt-2 rounded-xl bg-stone-100/80 px-3 py-2 text-[12.5px] text-slate-600 dark:bg-white/[0.05] dark:text-slate-300">{installSummary}</p>}

          <h3 className="mb-2 mt-5 font-serif text-base font-semibold">Repository health</h3>
          <div className="flex flex-wrap gap-1.5">
            <Tag tone={data.repo.isGitRepo ? 'ok' : 'bad'}>git repo {data.repo.isGitRepo ? '✓' : '✗'}</Tag>
            <Tag tone={data.repo.validateSetupScript ? 'ok' : 'bad'}>validate-setup.sh {data.repo.validateSetupScript ? '✓' : '✗'}</Tag>
            <Tag tone={data.repo.preCommitHook ? 'ok' : 'mut'}>pre-commit hook {data.repo.preCommitHook ? '✓' : '·'}</Tag>
            <Tag tone={data.repo.qualityScoreScript ? 'ok' : 'bad'}>quality_score.py {data.repo.qualityScoreScript ? '✓' : '✗'}</Tag>
            {Object.entries(data.repo.directories).map(([d, ok]) => <Tag key={d} tone={ok ? 'ok' : 'bad'}>{d} {ok ? '✓' : '✗'}</Tag>)}
          </div>
          {data.repo.healthy
            ? <p className="mt-3 flex items-center gap-2 text-sm font-medium text-emerald-700 dark:text-emerald-300"><CircleCheck className="h-4 w-4" /> Repository healthy — ready to teach.</p>
            : <p className="mt-3 text-sm text-amber-700 dark:text-amber-300">{data.repo.remediation || 'Some repository pieces are missing — see above.'}</p>}
        </>
      ) : !err && <p className="text-sm text-slate-400">Checking this machine…</p>}
      <div className="mt-5 flex flex-wrap gap-2">
        <button type="button" onClick={() => void load()} disabled={busy} className={btnPrimary}><RefreshCw className="h-4 w-4" /> Re-check</button>
        {installableMissing.length > 0 && (
          <button type="button" disabled={busy} onClick={() => void installAll()} className={btnGhost}>
            {busy ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Download className="h-4 w-4" />} Install all missing ({installableMissing.length})
          </button>
        )}
        <button type="button" onClick={onClose} className={btnGhost}>Close</button>
      </div>
    </Shell>
  );
}

async function fileToBase64(f: File): Promise<string> {
  const buf = new Uint8Array(await f.arrayBuffer());
  let binary = '';
  const chunk = 0x8000;
  for (let i = 0; i < buf.length; i += chunk) binary += String.fromCharCode(...buf.subarray(i, i + chunk));
  return btoa(binary);
}

const COURSE_CODE_RE = /^[A-Za-z0-9][A-Za-z0-9_-]{1,11}$/;
const UPLOAD_STEPS = ['Upload syllabus', 'Parse units & lectures', 'Import course', 'Scaffold workspace'];

export function NewCourseDialog({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: (code: string, fromSyllabus?: boolean) => void }) {
  const [mode, setMode] = useState<'upload' | 'blank'>('upload');
  const [code, setCode] = useState('');
  const [title, setTitle] = useState('');
  const [level, setLevel] = useState('Undergraduate');
  const [institution, setInstitution] = useState('');
  const [instructor, setInstructor] = useState('');
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [upload, setUpload] = useState<{ filename: string; mime: string; dataBase64: string } | null>(null);
  const [preview, setPreview] = useState<any>(null);
  const [useAi, setUseAi] = useState(false);
  const [totalWeeks, setTotalWeeks] = useState('');
  const [stage, setStage] = useState(0); // upload mode: 0 choose, 1 parsing, 2 preview, 3 importing, 4 scaffolding
  const [workspaceSlug, setWorkspaceSlug] = useState<string | null>(null);

  const progressPct = mode === 'blank' ? (busy ? 70 : 0) : [8, 32, 62, 82, 96][stage] ?? 0;
  const busyLabel = stage === 1 ? 'Parsing syllabus…' : stage === 3 ? 'Importing syllabus…' : stage === 4 ? 'Scaffolding workspace…' : 'Creating…';

  const close = () => {
    setUpload(null); setPreview(null); setStage(0); setDragging(false); setUseAi(false); setErr('');
    onClose();
  };

  const loadWorkspaceSlug = async () => {
    if (workspaceSlug) return workspaceSlug;
    const me = await api<any>('/api/v1/auth/me');
    const slug = me.activeWorkspace || me.workspaces?.[0]?.workspace?.slug || null;
    if (!slug) throw new Error('No local workspace found — open Settings → Workspace & Billing once, then try again.');
    setWorkspaceSlug(slug);
    return slug;
  };

  const chooseFile = async (f: File | null) => {
    if (!f) return;
    setErr(''); setUpload(null); setPreview(null); setStage(1);
    if (!/\.(pdf|md|markdown|txt|docx)$/i.test(f.name)) { setStage(0); setErr('Please choose a .pdf, .md, .markdown, .txt or .docx syllabus file.'); return; }
    if (f.size > 25 * 1024 * 1024) { setStage(0); setErr('Syllabus file is over the 25 MB limit.'); return; }
    try {
      const slug = await loadWorkspaceSlug();
      const payload = { filename: f.name, mime: f.type || 'application/octet-stream', dataBase64: await fileToBase64(f) };
      const d = await api<any>(`/api/v1/workspaces/${encodeURIComponent(slug)}/syllabus/preview`, { method: 'POST', body: JSON.stringify(payload) });
      setUpload(payload); setPreview(d);
      if (d.suggestedCode) setCode(d.suggestedCode);
      if (d.title) setTitle(d.title);
      setTotalWeeks(String(Math.max(1, d.unitsCount || 1)));
      setStage(2);
    } catch (ex) {
      setStage(0);
      setErr(ex instanceof Error ? ex.message : 'could not parse syllabus');
    }
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr('');
    const cleanCode = code.trim();
    if (!COURSE_CODE_RE.test(cleanCode)) {
      setBusy(false);
      setErr(`Invalid course code "${cleanCode}". Use 2–12 letters/digits (e.g. CS403).`);
      return;
    }
    let scaffoldStarted = false;
    try {
      if (mode === 'upload') {
        if (!upload || !preview) { setErr('Upload a syllabus file first — or switch to Blank course.'); setBusy(false); return; }
        setStage(3);
        const slug = await loadWorkspaceSlug();
        const imported = await api<any>(`/api/v1/workspaces/${encodeURIComponent(slug)}/syllabus/import`, {
          method: 'POST',
          body: JSON.stringify({ ...upload, code: cleanCode, title: title.trim(), level, useAi, totalWeeks: useAi ? Number(totalWeeks) || undefined : undefined }),
        });
        scaffoldStarted = true;
        setStage(4);
        const made = await postJson<{ code: string }>('/api/courses', { code: cleanCode, title: title.trim(), level, institution: institution.trim(), instructor: instructor.trim() });
        close(); onCreated(made.code || imported.course?.code || cleanCode, true);
        return;
      }
      setStage(4);
      const made = await postJson<{ code: string }>('/api/courses', { code: cleanCode, title: title.trim(), level, institution: institution.trim(), instructor: instructor.trim() });
      close(); onCreated(made.code, false);
    } catch (ex) {
      const msg = ex instanceof Error ? ex.message : 'creation failed';
      setErr(scaffoldStarted && mode === 'upload' ? `Syllabus imported, but workspace scaffolding failed: ${msg}. Reopen this course from the course list.` : msg);
      if (mode === 'upload' && !scaffoldStarted) setStage(preview ? 2 : 0);
    } finally { setBusy(false); }
  };

  return (
    <Shell open={open} onClose={close} title="New course" wide>
      <div className="mb-4 grid grid-cols-2 gap-1 rounded-2xl bg-slate-100 p-1 dark:bg-slate-800" role="tablist" aria-label="Course creation method">
        {([['upload', 'Upload syllabus'], ['blank', 'Blank course']] as const).map(([id, label]) => (
          <button key={id} type="button" role="tab" aria-selected={mode === id} disabled={busy} onClick={() => { setMode(id); setErr(''); if (id === 'blank') setStage(0); }}
            className={cn('rounded-xl px-3 py-2 text-sm font-semibold transition', mode === id ? 'bg-white text-slate-900 shadow-sm dark:bg-slate-900 dark:text-white' : 'text-slate-500 hover:text-slate-800 dark:hover:text-slate-200')}>
            {label}
          </button>
        ))}
      </div>

      {mode === 'upload' && (
        <>
          <div className="mb-4" aria-label="Syllabus import progress">
            <div className="mb-2 flex flex-wrap gap-1.5">
              {UPLOAD_STEPS.map((label, i) => {
                const step = i + 1;
                const done = stage > step;
                const active = stage === step && (step === 1 || busy);
                return (
                  <span key={label} className={cn('inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-semibold ring-1 ring-inset', done ? 'bg-emerald-50 text-emerald-700 ring-emerald-600/20 dark:bg-emerald-950 dark:text-emerald-300' : active ? 'bg-amber-50 text-amber-800 ring-amber-600/25 dark:bg-amber-950 dark:text-amber-200' : 'bg-slate-50 text-slate-400 ring-stone-900/10 dark:bg-slate-800 dark:ring-slate-700')}>
                    {done ? <CircleCheck className="h-3.5 w-3.5" /> : active ? <LoaderCircle className="h-3.5 w-3.5 animate-spin" /> : <Circle className="h-3.5 w-3.5" />}
                    {label}
                  </span>
                );
              })}
            </div>
            <div className="h-2 overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800" role="progressbar" aria-valuenow={progressPct} aria-valuemin={0} aria-valuemax={100} aria-label="Course creation progress">
              <div className="h-full rounded-full bg-amber-500 transition-all duration-500" style={{ width: `${progressPct}%` }} />
            </div>
            <p className="mt-1.5 text-xs text-slate-400">
              {stage === 0 && 'PDF, MD, DOCX or TXT — units and lectures are detected automatically.'}
              {stage === 1 && 'Reading and parsing your syllabus…'}
              {stage === 2 && `Parsed ${preview?.unitsCount ?? 0} unit(s) and ${preview?.lecturesCount ?? 0} lecture(s). Check the preview, then create.`}
              {stage === 3 && 'Creating the course and importing its units & lectures…'}
              {stage === 4 && 'Scaffolding Slides, Notes, Assignments and source folders…'}
            </p>
          </div>

          <label
            onDragOver={(e) => { e.preventDefault(); if (!busy) setDragging(true); }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => { e.preventDefault(); setDragging(false); if (!busy) void chooseFile(e.dataTransfer.files?.[0] || null); }}
            className={cn('mb-4 flex cursor-pointer flex-col items-center justify-center gap-2 rounded-2xl border-2 border-dashed px-4 py-7 text-center transition', dragging ? 'border-amber-500 bg-amber-50 dark:bg-amber-950/40' : 'border-stone-300 bg-slate-50 hover:border-slate-400 dark:border-slate-800 dark:bg-slate-800 dark:hover:border-slate-600', busy && 'pointer-events-none opacity-60')}
          >
            {stage === 1 ? <LoaderCircle className="h-7 w-7 animate-spin text-amber-600" /> : <FileUp className="h-7 w-7 text-amber-600" />}
            <span className="text-sm font-semibold">{upload ? upload.filename : 'Drop syllabus here — PDF, MD, DOCX or TXT'}</span>
            <span className="text-xs text-slate-400">or click to browse · max 25 MB · parsing is preview-only, nothing is created yet</span>
            <input type="file" hidden accept=".pdf,.md,.markdown,.txt,.docx" disabled={busy} onChange={(e) => { void chooseFile(e.target.files?.[0] || null); e.target.value = ''; }} />
          </label>

          {preview && (
            <div className="mb-4 rounded-2xl bg-slate-50 p-4 ring-1 ring-inset ring-stone-900/10 dark:bg-slate-800 dark:ring-slate-700">
              <div className="mb-2 flex flex-wrap items-center gap-2">
                <span className="font-serif text-sm font-semibold">Preview — {preview.unitsCount} unit(s) · {preview.lecturesCount} lecture(s)</span>
                <Tag tone="accent">from {upload?.filename}</Tag>
                <button type="button" disabled={busy} onClick={() => { setUpload(null); setPreview(null); setStage(0); }} className="ml-auto inline-flex items-center gap-1 text-xs font-semibold text-slate-400 hover:text-red-600"><Trash2 className="h-3.5 w-3.5" /> Discard</button>
              </div>
              <div className="grid max-h-56 gap-2 overflow-auto pr-1 md:grid-cols-2">
                {(preview.units || []).map((u: any, ui: number) => (
                  <div key={ui} className="rounded-xl bg-white p-3 ring-1 ring-inset ring-stone-900/10 dark:bg-slate-900 dark:ring-slate-700">
                    <div className="flex items-center gap-2"><Tag tone="accent">unit</Tag><span className="text-sm font-semibold">{u.title}</span><span className="ml-auto text-xs text-slate-400">{(u.topics || []).length} lecture(s)</span></div>
                    <ul className="mt-1.5 list-disc space-y-0.5 pl-5 text-[13px] text-slate-500 dark:text-slate-400">
                      {(u.topics || []).slice(0, 8).map((t: any, ti: number) => <li key={ti}>{typeof t === 'string' ? t : (t?.title ?? String(t))}</li>)}
                      {(u.topics || []).length > 8 && <li>…and {(u.topics || []).length - 8} more</li>}
                    </ul>
                  </div>
                ))}
              </div>
              <label className="mt-3 flex items-start gap-2 rounded-xl bg-white p-3 text-sm ring-1 ring-inset ring-stone-900/10 dark:bg-slate-900 dark:ring-slate-700">
                <input type="checkbox" checked={useAi} disabled={busy} onChange={(e) => setUseAi(e.target.checked)} className="mt-0.5 h-4 w-4" />
                <span>
                  <span className="inline-flex items-center gap-1.5 font-semibold"><WandSparkles className="h-4 w-4 text-amber-600" /> Let AI design the schedule</span>
                  <span className="block text-xs text-slate-400">Uses the first provider key saved in AI Connections. Falls back to week-per-unit if no key is connected.</span>
                </span>
              </label>
              {useAi && (
                <div className="mt-2 max-w-44"><Field label="Total weeks"><input type="number" min={1} max={52} value={totalWeeks} disabled={busy} onChange={(e) => setTotalWeeks(e.target.value)} className={fieldCls} /></Field></div>
              )}
            </div>
          )}
        </>
      )}

      <form onSubmit={submit}>
        <div className="grid gap-x-4 sm:grid-cols-2">
          <Field label="Course code"><input required value={code} disabled={busy} onChange={(e) => setCode(e.target.value)} placeholder="e.g. CS403" className={fieldCls} /></Field>
          <Field label="Target level">
            <select value={level} disabled={busy} onChange={(e) => setLevel(e.target.value)} className={fieldCls}>
              <option>Undergraduate</option><option>Postgraduate</option><option>Doctoral</option><option>Professional</option><option>Exam preparation</option><option>Other</option>
            </select>
          </Field>
        </div>
        <Field label="Title"><input required value={title} disabled={busy} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Database Systems" className={fieldCls} /></Field>
        <div className="grid gap-x-4 sm:grid-cols-2">
          <Field label="Institution"><input value={institution} disabled={busy} onChange={(e) => setInstitution(e.target.value)} className={fieldCls} /></Field>
          <Field label="Instructor"><input value={instructor} disabled={busy} onChange={(e) => setInstructor(e.target.value)} className={fieldCls} /></Field>
        </div>
        {mode === 'blank' && busy && (
          <div className="mb-3 h-2 overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800" role="progressbar" aria-valuenow={progressPct} aria-valuemin={0} aria-valuemax={100} aria-label="Course creation progress">
            <div className="h-full rounded-full bg-amber-500 transition-all duration-500" style={{ width: `${progressPct}%` }} />
          </div>
        )}
        <p className="mb-3 text-[13px] leading-relaxed text-slate-400">
          {mode === 'upload'
            ? <>Creates <code className="rounded bg-slate-100 px-1 dark:bg-slate-800">syllabi/&lt;CODE&gt;.md</code> from your file plus <code className="rounded bg-slate-100 px-1 dark:bg-slate-800">master_supporting_docs/&lt;CODE&gt;/…</code>, <code className="rounded bg-slate-100 px-1 dark:bg-slate-800">Slides/…</code> and <code className="rounded bg-slate-100 px-1 dark:bg-slate-800">Notes/…</code> folders.</>
            : <>Creates <code className="rounded bg-slate-100 px-1 dark:bg-slate-800">syllabi/&lt;CODE&gt;.md</code> and <code className="rounded bg-slate-100 px-1 dark:bg-slate-800">master_supporting_docs/&lt;CODE&gt;/…</code>, ready for textbook uploads.</>}
        </p>
        {err && <p className="mb-3 rounded-xl bg-red-50 px-3 py-2 text-sm text-red-700 dark:bg-red-950 dark:text-red-300">{err}</p>}
        <div className="flex flex-wrap gap-2">
          <button type="submit" disabled={busy || (mode === 'upload' && (!upload || !preview))} className={btnPrimary}>
            {busy ? <><LoaderCircle className="h-4 w-4 animate-spin" /> {busyLabel}</> : mode === 'upload' ? <><Upload className="h-4 w-4" /> Create course from syllabus</> : 'Create course'}
          </button>
          <button type="button" disabled={busy} onClick={close} className={btnGhost}>Cancel</button>
        </div>
      </form>
    </Shell>
  );
}
