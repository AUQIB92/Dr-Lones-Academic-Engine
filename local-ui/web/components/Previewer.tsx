'use client';
import { useEffect, useState } from 'react';
import { Archive, FileCode2, FileText, Hammer, Lock, Gauge, PanelRight, Presentation } from 'lucide-react';
import type { Lecture } from '@/lib/api';
import { api, postJson } from '@/lib/api';
import { Card, Field, IconTile, Tag, fieldCls, btnGhost, cn } from './ui';

interface ArtifactBtn { label: string; rel: string; kind: 'pdf' | 'video' | 'source'; private?: boolean }

function artifactsFor(l: Lecture): ArtifactBtn[] {
  const out: ArtifactBtn[] = [];
  const pdf = (p: string) => p.replace(/\.tex$/i, '.pdf');
  (l.artifacts.slides || []).forEach((p) => out.push({ label: 'Slides', rel: pdf(p), kind: 'pdf' }));
  (l.artifacts.notes || []).forEach((p) => out.push({ label: 'Notes', rel: pdf(p), kind: 'pdf' }));
  (l.artifacts.assignments || []).forEach((p) => out.push(/-solutions/i.test(p) ? { label: 'Key', rel: pdf(p), kind: 'pdf', private: true } : { label: 'Assignment', rel: pdf(p), kind: 'pdf' }));
  (l.artifacts.labs || []).forEach((p) => out.push({ label: 'Lab', rel: pdf(p), kind: 'pdf', private: /reference/i.test(p) }));
  (l.artifacts.exam || []).forEach((p) => out.push(/-answers/i.test(p) ? { label: 'Answers', rel: pdf(p), kind: 'pdf', private: true } : { label: 'Exam practice', rel: pdf(p), kind: 'pdf' }));
  (l.artifacts.handouts || []).forEach((p) => out.push({ label: 'Handout', rel: pdf(p), kind: 'pdf', private: true }));
  (l.artifacts.videos || []).forEach((p) => out.push(/\.mp4$/i.test(p) ? { label: '▶ Video', rel: p, kind: 'video' } : { label: 'Storyboard', rel: p, kind: 'source' }));
  (l.artifacts.slides || []).forEach((p) => out.push({ label: 'Slides source', rel: p, kind: 'source' }));
  (l.artifacts.notes || []).forEach((p) => out.push({ label: 'Notes source', rel: p, kind: 'source' }));
  return out;
}

export function Previewer({
  lectures, selectedId, onSelect, onToast, onCompiled, courseCode,
}: {
  lectures: Lecture[];
  selectedId: string;
  onSelect: (id: string) => void;
  onToast: (msg: string, err?: boolean) => void;
  onCompiled: () => void;
  courseCode?: string;
}) {
  // Stay on the requested lecture even before it has artifacts ("Not built yet"),
  // so a lecture being built fills the preview as soon as its files appear.
  const lecture = lectures.find((l) => l.id === selectedId) || (selectedId ? undefined : lectures[0]);
  const buttons = lecture ? artifactsFor(lecture) : [];
  const btnKey = buttons.map((b) => `${b.label}:${b.rel}`).join('|');

  const [active, setActive] = useState<ArtifactBtn | null>(null);
  const [source, setSource] = useState('');
  const [busy, setBusy] = useState('');

  // Reset the selected artifact when the lecture changes OR when its artifact
  // set changes (e.g. a just-built slide deck appears for the same lecture).
  useEffect(() => {
    setActive(buttons[0] || null);
    setSource('');
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lecture?.id, btnKey]);

  // Guard against a stale active artifact that no longer exists.
  const current = active && buttons.some((b) => b.rel === active.rel && b.label === active.label)
    ? active
    : buttons[0] || null;

  const show = (b: ArtifactBtn) => setActive(b);
  const sourceRel = current?.kind === 'source' ? current.rel : '';
  useEffect(() => {
    if (!sourceRel) return;
    let live = true;
    setSource('Loading source…');
    api<{text:string}>(`/api/file?path=${encodeURIComponent(sourceRel)}`)
      .then(data => { if (live) setSource(data.text); })
      .catch(e => { if (live) setSource(e instanceof Error ? e.message : 'Could not load source'); });
    return () => { live = false; };
  }, [sourceRel]);
  const sourcePath = /\.tex$/i.test(sourceRel) ? sourceRel : '';

  const compile = async () => {
    if (!sourcePath) return;
    setBusy('Compiling with XeLaTeX (--no-shell-escape), 3 passes + bibtex — this can take a minute…');
    try {
      const out = await postJson<{ ok: boolean; logTail: string }>(`/api/compile`, { path: sourcePath });
      setSource(`${out.ok ? '✓ Compile OK' : '✗ Compile FAILED'}\n\n${out.logTail}`);
      onToast(out.ok ? `Compiled ${sourcePath}` : 'XeLaTeX failed — see log tail.', !out.ok);
      if (out.ok) onCompiled();
    } catch (e) { setSource(e instanceof Error ? e.message : 'compile failed'); }
    finally { setBusy(''); }
  };

  const rescore = async () => {
    if (!sourcePath) return;
    try {
      const out = await postJson<{ score: number | null; pass: boolean | null; output: string }>(`/api/quality/score`, { path: sourcePath });
      onToast(out.score === null ? 'quality_score.py: no score parsed' : `quality_score.py → ${out.score}/100 ${out.pass ? '✓ PASS' : '⚠ below 80'}`, out.pass === false);
      setSource((s) => `${s}\n\n--- quality_score.py ---\n${out.output}`);
    } catch (e) { onToast(e instanceof Error ? e.message : 'scoring failed', true); }
  };

  const rawUrl = (rel: string) => `/api/file?type=raw&path=${encodeURIComponent(rel)}`;

  return (
    <Card className="!p-4">
      <div className="mb-4 flex items-center gap-3">
        <IconTile tone="ink" className="h-9 w-9 rounded-[10px]"><PanelRight className="h-4 w-4" /></IconTile>
        <div className="min-w-0">
          <h2 className="font-serif text-[1.04rem] font-semibold leading-tight tracking-[-0.015em] text-slate-900 dark:text-white">Teaching materials</h2>
          <p className="truncate text-[11.5px] text-slate-600 dark:text-slate-400">PDFs, video &amp; source — keys badged private</p>
        </div>
      </div>

      <Field label="Lecture">
        <select value={lecture?.id || selectedId || ''} onChange={(e) => onSelect(e.target.value)} className={fieldCls}>
          {selectedId && !lecture && <option value={selectedId}>Not built yet</option>}
          {lectures.length === 0 && !selectedId && <option value="">(none yet)</option>}
          {lectures.map((l) => <option key={l.id} value={l.id}>{l.number} — {l.title}</option>)}
        </select>
      </Field>

      <div className="mb-3 flex flex-wrap gap-1.5">
        {buttons.map((b, i) => {
          const on = current?.rel === b.rel && current?.label === b.label;
          return (
            <button key={i} type="button" onClick={() => void show(b)}
              className={cn('inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11.5px] font-semibold ring-1 ring-inset transition-all duration-150',
                on
                  ? 'bg-gradient-to-b from-[#125362] to-[#0b3441] text-[#fdfbf6] ring-slate-950/70 shadow-[0_8px_16px_-12px_rgba(15,23,42,0.7)] dark:bg-none dark:bg-slate-100 dark:text-slate-900 dark:ring-white/25'
                  : 'bg-white/70 text-slate-600 ring-stone-900/10 hover:bg-white hover:text-slate-900 dark:bg-white/[0.04] dark:text-slate-300 dark:ring-white/10 dark:hover:bg-white/[0.08]')}>
              {b.private && <Lock className="h-3 w-3" />}{b.label}
            </button>
          );
        })}
        {courseCode && lecture && buttons.length > 0 && (
          <a href={`/api/courses/${encodeURIComponent(courseCode)}/student-zip?lecture=${encodeURIComponent(lecture.id)}`}
            download={`${courseCode}-${lecture.id}-pack.zip`}
            title={`Download this lecture's student PDFs (slides, notes, assignment, exam practice) as one .zip — keys never included`}
            className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-1 text-[11.5px] font-semibold text-emerald-700 ring-1 ring-inset ring-emerald-600/20 transition hover:bg-emerald-100 dark:bg-emerald-500/10 dark:text-emerald-300 dark:ring-emerald-400/25 dark:hover:bg-emerald-500/20">
            <Archive className="h-3 w-3" /> Lecture pack (.zip)
          </a>
        )}
        {courseCode && lecture && buttons.some((b) => b.label === 'Slides') && (
          <a href={`/api/courses/${encodeURIComponent(courseCode)}/pptx?lecture=${encodeURIComponent(lecture.id)}`}
            download={`${courseCode}-${lecture.id}.pptx`}
            title="Download this lecture as PowerPoint (.pptx) — text frames converted, diagrams become placeholders (see PDF)"
            className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2.5 py-1 text-[11.5px] font-semibold text-amber-700 ring-1 ring-inset ring-amber-600/20 transition hover:bg-amber-100 dark:bg-amber-500/10 dark:text-amber-300 dark:ring-amber-400/25 dark:hover:bg-amber-500/20">
            <Presentation className="h-3 w-3" /> PowerPoint (.pptx)
          </a>
        )}
        {courseCode && lecture && buttons.some((b) => b.label === 'Notes' || b.label === 'Slides') && (
          <a href={`/api/courses/${encodeURIComponent(courseCode)}/docx?lecture=${encodeURIComponent(lecture.id)}`}
            download={`${courseCode}-${lecture.id}.docx`}
            title="Download this lecture's notes as Word (.docx) — headings and lists preserved, diagrams become placeholders (see PDF)"
            className="inline-flex items-center gap-1 rounded-full bg-sky-50 px-2.5 py-1 text-[11.5px] font-semibold text-sky-700 ring-1 ring-inset ring-sky-600/20 transition hover:bg-sky-100 dark:bg-sky-500/10 dark:text-sky-300 dark:ring-sky-400/25 dark:hover:bg-sky-500/20">
            <FileText className="h-3 w-3" /> Word (.docx)
          </a>
        )}
      </div>
      {buttons.length === 0 && (
        <div className="mb-3 rounded-[14px] border border-dashed border-stone-900/15 bg-white/40 px-3 py-6 text-center text-[12.5px] leading-relaxed text-slate-600 dark:text-slate-400 dark:border-white/10 dark:bg-white/[0.02]">
          {selectedId && !lecture ? 'Not built yet — the preview appears here once the materials are generated.' : 'No artefacts for this lecture yet.'}
        </div>
      )}

      {current?.private && (
        <div className="mb-2">
          <Tag tone="warn"><Lock className="h-3 w-3" /> Private instructor file — never published to docs/</Tag>
        </div>
      )}

      <div className="overflow-hidden rounded-[14px] bg-white ring-1 ring-stone-900/[0.08] shadow-[inset_0_1px_3px_rgba(15,23,42,0.04)] dark:bg-slate-950 dark:ring-white/10">
        {current?.kind === 'pdf' && <iframe key={rawUrl(current.rel)} title={current.rel} src={rawUrl(current.rel)} className="h-[60vh] w-full bg-white" />}
        {current?.kind === 'video' && (
          <div className="bg-black">
            <video key={rawUrl(current.rel)} controls className="max-h-[460px] w-full" src={rawUrl(current.rel)} />
          </div>
        )}
        {current?.kind === 'source' && (
          <pre className="max-h-[460px] overflow-auto whitespace-pre-wrap break-words bg-slate-950 p-4 font-mono text-[11px] leading-relaxed text-slate-200">{busy || source || '—'}</pre>
        )}
        {!current && <p className="p-5 text-[13px] leading-relaxed text-slate-600 dark:text-slate-400">Pick a lecture artifact. Slides and notes open as PDF, explainer videos play inline, sources open right here.</p>}
      </div>
      {current && (
        <p className="mt-2 truncate rounded-[10px] bg-white/65 px-2.5 py-1.5 font-mono text-[10.5px] text-slate-600 dark:text-slate-400 ring-1 ring-stone-900/[0.07] dark:bg-white/[0.03] dark:ring-white/10" title={current.rel}>{current.rel}</p>
      )}

      {sourcePath && <details className="group mt-3 rounded-[14px] bg-white/60 ring-1 ring-inset ring-stone-900/[0.075] dark:bg-white/[0.03] dark:ring-white/10">
        <summary className="flex cursor-pointer items-center gap-2 px-3.5 py-2.5 text-[12.5px] font-semibold text-slate-600 dark:text-slate-300">
          <FileCode2 className="h-4 w-4 text-slate-600 dark:text-slate-400" /> Inspector — source tools
        </summary>
        <div className="flex flex-wrap gap-2 px-3.5 pb-3">
          <button type="button" disabled={!sourcePath || !!busy} onClick={compile} className={cn(btnGhost, 'px-3 py-1.5 text-xs')}>
            <Hammer className="h-3.5 w-3.5" /> Recompile XeLaTeX
          </button>
          <button type="button" disabled={!sourcePath} onClick={rescore} className={cn(btnGhost, 'px-3 py-1.5 text-xs')}>
            <Gauge className="h-3.5 w-3.5" /> Check quality
          </button>
          {busy && <span className="self-center text-xs text-slate-600 dark:text-slate-400">{busy}</span>}
        </div>
      </details>}
    </Card>
  );
}
