'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import {
  ArrowRight, BookOpen, CircleCheck, FileText, FileUp, LoaderCircle, Sparkles, Trash2, Upload,
} from 'lucide-react';
import type { CourseDetail } from '@/lib/api';
import { postJson } from '@/lib/api';
import { Card, Field, StepIntro, Tag, btnGhost, btnPrimary, cn, fieldCls } from '@/components/ui';

const COURSE_CODE_RE = /^[A-Za-z0-9][A-Za-z0-9_-]{1,11}$/;

interface Preview {
  title: string; suggestedCode: string; unitsCount: number; lecturesCount: number;
  units: Array<{ title: string; weekHint: number | null; topics: string[] }>;
}
interface Payload { filename: string; mime: string; dataBase64?: string; text?: string }

async function fileToBase64(f: File): Promise<string> {
  const buf = new Uint8Array(await f.arrayBuffer());
  let binary = '';
  const chunk = 0x8000;
  for (let i = 0; i < buf.length; i += chunk) binary += String.fromCharCode(...buf.subarray(i, i + chunk));
  return btoa(binary);
}


export function SyllabusStep({
  detail, existingCodes, newCourseNonce, onToast, onRefresh, onCreatedCourse, onNext,
}: {
  detail: CourseDetail | null;
  existingCodes: string[];
  newCourseNonce: number;
  onToast: (msg: string, err?: boolean) => void;
  onRefresh: () => void;
  onCreatedCourse: (code: string) => Promise<void> | void;
  onNext: () => void;
}) {
  const hasSyllabus = Boolean(detail?.hasSyllabus);
  const [showUpload, setShowUpload] = useState(false);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [payload, setPayload] = useState<Payload | null>(null);
  const [sourceName, setSourceName] = useState('');
  const [code, setCode] = useState('');
  const [title, setTitle] = useState('');
  const [level, setLevel] = useState('Undergraduate');
  const [pasted, setPasted] = useState(false);
  const [pasteText, setPasteText] = useState('');
  const [busy, setBusy] = useState<'' | 'parse' | 'create'>('');
  const [sampleBusy, setSampleBusy] = useState(false);
  const [err, setErr] = useState('');
  const [drag, setDrag] = useState(false);
  const uploadRef = useRef<HTMLDivElement>(null);
  // Starts at 0 (not the current nonce) so "New course" works even when this
  // step mounts after the click (e.g. coming from step 3).
  const lastNewNonce = useRef(0);
  const existingUpper = new Set(existingCodes.map((c) => String(c).toUpperCase()));
  const cleanCodeLive = code.trim().toUpperCase();
  const replacingCurrent = Boolean(hasSyllabus && detail && cleanCodeLive === detail.code.toUpperCase());
  const codeConflict = Boolean(cleanCodeLive && existingUpper.has(cleanCodeLive) && !replacingCurrent);
  const isNewDraft = !detail;

  // Reset the uploader when switching courses.
  useEffect(() => {
    setPreview(null); setPayload(null); setSourceName(''); setPasted(false); setPasteText(''); setErr('');
    setShowUpload(false);
  }, [detail?.code]);

  useEffect(() => {
    if (!newCourseNonce || newCourseNonce === lastNewNonce.current) return;
    lastNewNonce.current = newCourseNonce;
    setShowUpload(true); setPreview(null); setPayload(null); setCode(''); setTitle(''); setErr(''); setPasted(false); setPasteText('');
    requestAnimationFrame(() => uploadRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' }));
  }, [newCourseNonce]);

  const parseFile = useCallback(async (f: File | null) => {
    if (!f) return;
    setErr(''); setPreview(null); setBusy('parse'); setPasted(false);
    if (!/\.(pdf|md|markdown|txt|docx)$/i.test(f.name)) { setBusy(''); setErr('Please choose a .pdf, .md, .markdown, .txt or .docx syllabus file.'); return; }
    if (f.size > 25 * 1024 * 1024) { setBusy(''); setErr('Syllabus file is over the 25 MB limit.'); return; }
    try {
      const p: Payload = { filename: f.name, mime: f.type || 'application/octet-stream', dataBase64: await fileToBase64(f) };
      const d = await postJson<Preview>('/api/syllabus/preview', p);
      setPayload(p); setSourceName(f.name); setPreview(d);
      setCode(detail?.code || d.suggestedCode || '');
      setTitle(d.title || detail?.title || '');
    } catch (e) { setErr(e instanceof Error ? e.message : 'Could not parse this syllabus'); }
    finally { setBusy(''); }
  }, [detail?.code, detail?.title]);

  const parsePasted = async () => {
    setErr('');
    if (pasteText.trim().length < 40) { setErr('Paste a bit more of the syllabus (at least a heading and a few topics).'); return; }
    setBusy('parse'); setPreview(null);
    try {
      const p: Payload = { filename: 'syllabus.md', mime: 'text/markdown', text: pasteText };
      const d = await postJson<Preview>('/api/syllabus/preview', p);
      setPayload(p); setSourceName('pasted syllabus'); setPreview(d);
      // Pasted text has no filename to suggest a code from — let the instructor type it.
      setCode(detail?.code || '');
      setTitle(d.title || detail?.title || '');
    } catch (e) { setErr(e instanceof Error ? e.message : 'Could not parse this syllabus'); }
    finally { setBusy(''); }
  };

  const submit = async () => {
    if (!preview || !payload) return;
    const cleanCode = code.trim().toUpperCase();
    if (!COURSE_CODE_RE.test(cleanCode)) { setErr(`Invalid course code "${cleanCode}". Use 2–12 letters/digits (e.g. CS403).`); return; }
    const replacing = Boolean(hasSyllabus && detail && cleanCode === detail.code.toUpperCase());
    if (codeConflict) {
      setErr(`Course code ${cleanCode} already exists — choose a different code so the new course gets its own fresh folder and pipeline.`);
      return;
    }
    setBusy('create'); setErr('');
    try {
      const out = await postJson<{ code: string; title: string }>('/api/syllabus/import', {
        ...payload, code: cleanCode, title: title.trim() || cleanCode, level, mode: replacing ? 'replace' : 'new',
      });
      const finalCode = out.code || cleanCode;
      if (replacing) {
        onToast(`Syllabus updated — ${preview.unitsCount} units, ${preview.lecturesCount} topics parsed locally.`);
        setPreview(null); setPayload(null); setShowUpload(false);
        onRefresh();
        onNext();
      } else {
        // Fresh course: import already wrote syllabi/<CODE>.md; create the new
        // canonical folders + Courses/<CODE>/ course-wise folder.
        const scaffold = await postJson<{ code: string; folder?: string }>('/api/courses', {
          code: finalCode, title: title.trim() || out.title || finalCode, level,
        });
        const folder = scaffold.folder || `Courses/${finalCode}/`;
        onToast(`Course ${finalCode} created — new folder ${folder} and a fresh pipeline ready.`);
        setPreview(null); setPayload(null); setShowUpload(false);
        await onCreatedCourse(finalCode);
      }
    } catch (e) { setErr(e instanceof Error ? e.message : 'Could not import the syllabus'); }
    finally { setBusy(''); }
  };

  const loadSampleCourse = async () => {
    setSampleBusy(true); setErr('');
    try {
      const out = await postJson<{ code: string; created: boolean }>('/api/sample-course', {});
      onToast(out.created
        ? 'Sample course CS502 loaded — browse the Library to see finished slides, notes and assignments. No setup needed.'
        : 'Sample course CS502 is already in your workspace.');
      await onCreatedCourse(out.code || 'CS502');
    } catch (e) { setErr(e instanceof Error ? e.message : 'Could not load the sample course'); }
    finally { setSampleBusy(false); }
  };

  const syllabusSections = (detail?.syllabus?.sections || []).filter((s) => s.rows?.length);

  return (
    <div className="animate-fade-up space-y-4">
      <StepIntro
        n={1}
        title={isNewDraft ? 'New course — syllabus' : 'Syllabus'}
        sub={isNewDraft
          ? 'Upload the syllabus for a new course. A new workspace folder Courses/<CODE>/ (slides, notes, assignments, labs, practice, sources, published) is created on submit — existing courses and their pipelines are never touched.'
          : 'Start from the syllabus you already teach. Drop a PDF, Word, Markdown or text file — the units and topics are parsed locally, and the course folders are scaffolded for you.'}
      />

      {isNewDraft && (
        <div className="flex items-start gap-2.5 rounded-2xl border border-amber-600/20 bg-gradient-to-r from-amber-50/80 to-white/60 px-4 py-3 text-[12.5px] leading-relaxed text-amber-900 ring-1 ring-inset ring-amber-600/10 dark:border-amber-400/20 dark:from-amber-500/[0.08] dark:to-transparent dark:text-amber-200">
          <FileUp className="mt-0.5 h-4 w-4 shrink-0" />
          <span><strong>New course draft.</strong> No existing course is active. Pick a fresh course code — if it already exists you&rsquo;ll be asked to choose another so the old folders and lecture pipeline stay untouched.</span>
        </div>
      )}

      {isNewDraft && !existingUpper.has('CS502') && (
        <Card>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="min-w-0">
              <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-emerald-700 dark:text-emerald-400">First time? Start here</p>
              <h3 className="mt-1 font-serif text-lg font-semibold text-slate-900 dark:text-white">Explore a finished sample course</h3>
              <p className="mt-1 max-w-xl text-[13px] leading-relaxed text-slate-600 dark:text-slate-300">
                CS502 Operating Systems — a real syllabus with three complete lectures (slides, notes,
                assignments and an answer key) already built. It loads instantly and works offline;
                nothing to install, no AI assistant needed yet. Delete it any time to free your course slot.
              </p>
            </div>
            <button type="button" onClick={() => void loadSampleCourse()} disabled={sampleBusy} className={btnPrimary}>
              {sampleBusy ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
              {sampleBusy ? 'Loading sample…' : 'Load sample course'}
            </button>
          </div>
        </Card>
      )}

      {/* Current syllabus on file */}
      {hasSyllabus && detail && (
        <Card>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <p className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.12em] text-emerald-700 dark:text-emerald-400">
                <CircleCheck className="h-4 w-4" /> Syllabus on file
              </p>
              <h3 className="mt-1 font-serif text-lg font-semibold text-slate-900 dark:text-white">{detail.syllabus?.title || detail.title}</h3>
              <p className="mt-0.5 font-mono text-[11.5px] text-slate-600 dark:text-slate-400">syllabi/{detail.code}.md</p>
            </div>
            <div className="flex flex-wrap gap-2">
              <button type="button" onClick={() => { setShowUpload((v) => !v); requestAnimationFrame(() => uploadRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' })); }} className={btnGhost}>
                <FileUp className="h-4 w-4" /> Upload a new syllabus
              </button>
              <button type="button" onClick={onNext} className={btnPrimary}>
                Next: structure lectures <ArrowRight className="h-4 w-4" />
              </button>
            </div>
          </div>
          {syllabusSections.length > 0 && (
            <div className="mt-4">
              <p className="mb-2 text-[11px] font-semibold uppercase tracking-[0.11em] text-slate-600 dark:text-slate-400">
                Parsed from your syllabus — {syllabusSections.length} sections · {detail.syllabus?.rows.length ?? 0} schedule rows
              </p>
              <div className="grid gap-2 sm:grid-cols-2">
                {syllabusSections.slice(0, 8).map((s, i) => (
                  <div key={i} className="rounded-2xl bg-white/70 px-3.5 py-2.5 ring-1 ring-inset ring-stone-900/[0.075] transition-all duration-150 hover:bg-white dark:bg-white/[0.03] dark:ring-white/10">
                    <p className="flex items-center gap-2 text-[13px] font-semibold text-slate-800 dark:text-slate-100">
                      <BookOpen className="h-3.5 w-3.5 text-slate-600 dark:text-slate-400" /> {s.heading}
                      <span className="ml-auto text-[11px] font-normal text-slate-600 dark:text-slate-400">{s.rows.length} row{s.rows.length === 1 ? '' : 's'}</span>
                    </p>
                    <ul className="mt-1.5 space-y-0.5">
                      {s.rows.slice(0, 2).map((r, j) => (
                        <li key={j} className="truncate text-[12px] text-slate-500 dark:text-slate-400">
                          <span className="mr-1.5 font-mono text-[11px] text-amber-700 dark:text-amber-400">{r.label}</span>{r.topic}
                        </li>
                      ))}
                      {s.rows.length > 2 && <li className="text-[11px] text-slate-600 dark:text-slate-400">…and {s.rows.length - 2} more</li>}
                    </ul>
                  </div>
                ))}
              </div>
            </div>
          )}
        </Card>
      )}

      {/* Uploader */}
      {(!hasSyllabus || showUpload) && (
        <Card className={cn(hasSyllabus && 'ring-amber-600/25')}>
          <div ref={uploadRef}>
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <p className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.12em] text-amber-700 dark:text-amber-400">
                <FileUp className="h-4 w-4" /> {hasSyllabus ? 'Replace syllabus' : detail ? `Upload syllabus for ${detail.code}` : 'New course — upload its syllabus'}
              </p>
              <div className="inline-flex rounded-full bg-stone-100 p-0.5 text-[12px] font-semibold dark:bg-slate-800" role="tablist">
                <button type="button" role="tab" aria-selected={!pasted} onClick={() => { setPasted(false); setErr(''); }}
                  className={cn('rounded-full px-3 py-1 transition', !pasted ? 'bg-white text-slate-900 shadow-sm dark:bg-slate-900 dark:text-white' : 'text-slate-500')}>
                  Upload file
                </button>
                <button type="button" role="tab" aria-selected={pasted} onClick={() => { setPasted(true); setErr(''); }}
                  className={cn('rounded-full px-3 py-1 transition', pasted ? 'bg-white text-slate-900 shadow-sm dark:bg-slate-900 dark:text-white' : 'text-slate-500')}>
                  Paste text
                </button>
              </div>
            </div>

            {!pasted ? (
              <label
                onDragOver={(e) => { e.preventDefault(); if (!busy) setDrag(true); }}
                onDragLeave={() => setDrag(false)}
                onDrop={(e) => { e.preventDefault(); setDrag(false); if (!busy) void parseFile(e.dataTransfer.files?.[0] || null); }}
                className={cn(
                  'flex cursor-pointer flex-col items-center justify-center gap-2 rounded-2xl border-2 border-dashed px-4 py-8 text-center transition',
                  drag ? 'border-amber-500 bg-amber-50 dark:bg-amber-950/30' : 'border-stone-300 bg-stone-50/60 hover:border-amber-500/60 dark:border-slate-700 dark:bg-slate-800/40',
                  busy === 'parse' && 'pointer-events-none opacity-70',
                )}>
                {busy === 'parse' ? <LoaderCircle className="h-7 w-7 animate-spin text-amber-600" /> : <FileUp className="h-7 w-7 text-amber-600" />}
                <span className="text-sm font-semibold text-slate-800 dark:text-slate-100">
                  {sourceName || 'Drop your syllabus here — PDF, DOCX, MD or TXT'}
                </span>
                <span className="text-xs text-slate-600 dark:text-slate-400">or click to browse · max 25 MB · parsed on this machine</span>
                <input type="file" hidden accept=".pdf,.md,.markdown,.txt,.docx" disabled={!!busy} onChange={(e) => { void parseFile(e.target.files?.[0] || null); e.target.value = ''; }} />
              </label>
            ) : (
              <div>
                <textarea
                  value={pasteText} onChange={(e) => setPasteText(e.target.value)} rows={6} disabled={!!busy}
                  placeholder={'Paste the syllabus here, e.g.\n\nUnit 1: Foundations\n- Topic A\n- Topic B\n\nUnit 2: ...'}
                  className="w-full rounded-2xl border-0 bg-stone-50 px-3.5 py-3 font-mono text-[12.5px] leading-relaxed text-slate-800 ring-1 ring-inset ring-stone-900/10 outline-none focus:ring-2 focus:ring-amber-500 dark:bg-slate-800 dark:text-slate-100 dark:ring-slate-700"
                />
                <button type="button" onClick={() => void parsePasted()} disabled={!!busy || pasteText.trim().length < 40} className={cn(btnPrimary, 'mt-2')}>
                  {busy === 'parse' ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />} Parse syllabus text
                </button>
              </div>
            )}
          </div>

          {err && <p className="mt-3 rounded-xl bg-red-50 px-3 py-2 text-sm text-red-700 dark:bg-red-950/60 dark:text-red-300">{err}</p>}

          {preview && (
            <div className="animate-fade-up mt-4 rounded-2xl bg-gradient-to-b from-white/85 to-stone-50/70 p-4 ring-1 ring-inset ring-stone-900/[0.075] dark:from-white/[0.05] dark:to-transparent dark:ring-white/10">
              <div className="mb-3 flex flex-wrap items-center gap-2">
                <CircleCheck className="h-4 w-4 text-emerald-600" />
                <span className="font-serif text-sm font-semibold text-slate-900 dark:text-white">
                  Parsed {preview.unitsCount} unit{preview.unitsCount === 1 ? '' : 's'} · {preview.lecturesCount} topic{preview.lecturesCount === 1 ? '' : 's'}
                </span>
                <Tag tone="accent">from {sourceName}</Tag>
                <button type="button" disabled={!!busy} onClick={() => { setPreview(null); setPayload(null); setSourceName(''); }} className="ml-auto inline-flex items-center gap-1 text-xs font-semibold text-slate-600 dark:text-slate-400 transition hover:text-red-600">
                  <Trash2 className="h-3.5 w-3.5" /> Discard
                </button>
              </div>
              <div className="mb-4 grid max-h-56 gap-2 overflow-auto pr-1 sm:grid-cols-2">
                {preview.units.map((u, ui) => (
                  <div key={ui} className="rounded-xl bg-white/85 p-3 ring-1 ring-inset ring-stone-900/[0.075] dark:bg-white/[0.04] dark:ring-white/10">
                    <p className="flex items-center gap-2 text-[13px] font-semibold text-slate-800 dark:text-slate-100">
                      <span className="truncate">{u.title}</span>
                      <span className="ml-auto shrink-0 text-[11px] font-normal text-slate-600 dark:text-slate-400">{u.topics.length} topics</span>
                    </p>
                    <ul className="mt-1 list-disc space-y-0.5 pl-5 text-[12px] text-slate-500 dark:text-slate-400">
                      {u.topics.slice(0, 5).map((t, ti) => <li key={ti}>{t}</li>)}
                      {u.topics.length > 5 && <li>…and {u.topics.length - 5} more</li>}
                    </ul>
                  </div>
                ))}
              </div>

              <div className="grid gap-x-3 sm:grid-cols-3">
                <Field label="Course code">
                  <input value={code} onChange={(e) => setCode(e.target.value)} placeholder="CS403" className={fieldCls} />
                </Field>
                <Field label="Course title">
                  <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Database Systems" className={fieldCls} />
                </Field>
                <Field label="Level">
                  <select value={level} onChange={(e) => setLevel(e.target.value)} className={fieldCls}>
                    <option>Undergraduate</option><option>Postgraduate</option><option>Doctoral</option><option>Professional</option><option>Exam preparation</option><option>Other</option>
                  </select>
                </Field>
              </div>

              {codeConflict && (
                <p className="mb-3 rounded-xl bg-amber-50 px-3 py-2.5 text-[12.5px] leading-relaxed text-amber-900 ring-1 ring-inset ring-amber-600/20 dark:bg-amber-500/[0.08] dark:text-amber-200 dark:ring-amber-400/20">
                  <strong>Course code {cleanCodeLive} already exists.</strong> Choose a different code — existing courses, folders and lecture pipelines are never reused from a new course.
                </p>
              )}
              {replacingCurrent && (
                <p className="mb-3 text-[12.5px] text-amber-800 dark:text-amber-300">
                  This replaces <code className="font-mono text-[11.5px]">syllabi/{detail?.code}.md</code> with the uploaded syllabus.
                </p>
              )}
              {!replacingCurrent && !codeConflict && code.trim() && (
                <p className="mb-3 text-[12.5px] leading-relaxed text-slate-500 dark:text-slate-400">
                  A new course folder <code className="font-mono text-[11.5px]">Courses/{cleanCodeLive}/</code> will be created with its own fresh lecture pipeline — nothing from existing courses is reused.
                </p>
              )}
              <button type="button" onClick={() => void submit()} disabled={!!busy || !code.trim() || codeConflict} className={btnPrimary}>
                {busy === 'create' ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Upload className="h-4 w-4" />}
                {busy === 'create' ? 'Creating folder & saving syllabus…'
                  : replacingCurrent ? `Replace syllabus for ${detail?.code}`
                    : code.trim() ? `Create new course ${cleanCodeLive} in its own folder` : 'Create course from syllabus'}
              </button>
            </div>
          )}
        </Card>
      )}

      {!hasSyllabus && !detail && (
        <p className="px-1 text-[12.5px] leading-relaxed text-slate-600 dark:text-slate-400">
          <FileText className="mr-1.5 inline h-3.5 w-3.5" />
          Your syllabus becomes <code className="font-mono text-[11.5px]">syllabi/&lt;CODE&gt;.md</code>; the studio creates a new <code className="font-mono text-[11.5px]">Courses/&lt;CODE&gt;/</code> folder and scaffolds <code className="font-mono text-[11.5px]">Slides/</code>, <code className="font-mono text-[11.5px]">Notes/</code>, <code className="font-mono text-[11.5px]">Assignments/</code> and the source folders automatically.
        </p>
      )}
    </div>
  );
}
