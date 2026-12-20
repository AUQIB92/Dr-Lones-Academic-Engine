'use client';
import { useRef, useState, type DragEvent } from 'react';
import { Archive, BookOpenCheck, Copy, FileText, FolderUp, Gauge, Plus, Trash2, Upload } from 'lucide-react';
import type { CourseDetail, CourseSummary, LocalLicenseInfo } from '@/lib/api';
import { Tag, fieldCls, btnPrimary, btnGhost, cn } from './ui';

function RailSection({ title, sub, children }: { title: string; sub?: string; children: React.ReactNode }) {
  return (
    <section className="border-t border-stone-900/[0.07] pt-4 first:border-t-0 first:pt-0 dark:border-white/[0.06]">
      <h3 className="flex items-center gap-2 text-[10px] font-semibold uppercase tracking-[0.13em] text-slate-400/95">
        <span className="h-1 w-1 rounded-full bg-amber-600/75" aria-hidden /> {title}
      </h3>
      {sub && <p className="mt-1 text-[11.5px] leading-[1.55] text-slate-600 dark:text-slate-400">{sub}</p>}
      <div className="mt-2.5">{children}</div>
    </section>
  );
}

export function Rail({
  courses, courseCode, onCourse, onNewCourse, onDeleteCourse, onCloneCourse, onImportCourse, detail, qualityOverall,
  onUpload, onIndex, license,
}: {
  courses: CourseSummary[];
  courseCode: string;
  onCourse: (code: string) => void;
  onNewCourse: () => void;
  onDeleteCourse: (code: string) => void;
  onCloneCourse: () => void;
  onImportCourse: (file: File) => void;
  detail: CourseDetail | null;
  qualityOverall: number | null;
  onUpload: (files: File[], subdir: string) => Promise<void>;
  onIndex: (book: string) => void;
  license?: LocalLicenseInfo | null;
}) {
  const [subdir, setSubdir] = useState('books');
  const [drag, setDrag] = useState(false);
  const [book, setBook] = useState('');
  const inputRef = useRef<HTMLInputElement>(null);
  const importRef = useRef<HTMLInputElement>(null);

  const books = detail?.sources?.supporting_books || [];
  const allSources = detail ? Object.entries(detail.sources).flatMap(([g, names]) => names.map((n) => `${g}/${n}`)) : [];

  const onDrop = (e: DragEvent) => {
    e.preventDefault(); setDrag(false);
    const files = [...e.dataTransfer.files];
    if (files.length) void onUpload(files, subdir);
  };

  return (
    <div className="space-y-5">
      <RailSection title="Course">
        <div className="rounded-[15px] bg-white/72 p-3 ring-1 ring-stone-900/[0.075] shadow-[0_1px_2px_rgba(15,23,42,0.03),inset_0_1px_0_rgba(255,255,255,0.7)] backdrop-blur dark:bg-white/[0.035] dark:ring-white/[0.085] dark:shadow-none">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-600 dark:text-slate-400">Active course</span>
            {!courseCode
              ? <span className="inline-flex items-center gap-1 text-[10.5px] font-semibold text-amber-700 dark:text-amber-400"><span className="h-1.5 w-1.5 rounded-full bg-amber-500" />new draft</span>
              : detail?.hasSyllabus
                ? <span className="inline-flex items-center gap-1 text-[10.5px] font-semibold text-emerald-700 dark:text-emerald-400"><span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />syllabus loaded</span>
                : <span className="text-[10.5px] text-slate-600 dark:text-slate-400">no syllabus</span>}
          </div>
          <select value={courseCode} onChange={(e) => onCourse(e.target.value)} className={cn(fieldCls, 'mt-2 font-semibold')} aria-label="Active course">
            {courses.length === 0 && <option value="">No courses found</option>}
            {!courseCode && courses.length > 0 && <option value="">New course — fresh draft</option>}
            {courses.map((c) => <option key={c.code} value={c.code}>{c.code} — {c.title}</option>)}
          </select>
          <div className="mt-2 flex items-center justify-between gap-2">
            {!courseCode
              ? <span className="text-[11.5px] text-slate-600 dark:text-slate-400">Fresh folder &amp; pipeline</span>
              : qualityOverall === null
              ? <span className="text-[11.5px] text-slate-600 dark:text-slate-400">Quality not scored yet</span>
              : (
                <span className="inline-flex items-center gap-1.5 text-[12.5px]">
                  <Gauge className="h-3.5 w-3.5 text-slate-600 dark:text-slate-400" />
                  <strong className={qualityOverall >= 80 ? 'text-emerald-700 dark:text-emerald-300' : 'text-amber-700 dark:text-amber-300'}>{qualityOverall}/100</strong>
                  <Tag tone={qualityOverall >= 80 ? 'ok' : 'warn'}>{qualityOverall >= 80 ? '≥80 PASS' : 'below gate'}</Tag>
                </span>
              )}
            <div className="flex max-w-[172px] flex-wrap items-center justify-end gap-1">
              <button type="button" onClick={() => onDeleteCourse(courseCode)} disabled={!courseCode}
                aria-label="Delete active course" title={courseCode ? `Delete active course ${courseCode}` : 'No active course to delete'}
                className="grid h-8 w-8 place-items-center rounded-[10px] text-slate-600 dark:text-slate-400 ring-1 ring-inset ring-stone-900/10 transition hover:bg-red-50 hover:text-red-600 hover:ring-red-600/20 disabled:opacity-30 disabled:hover:bg-transparent disabled:hover:text-slate-400 disabled:hover:ring-stone-900/10 dark:ring-white/10 dark:hover:bg-red-950/40 dark:hover:text-red-300">
                <Trash2 className="h-3.5 w-3.5" />
              </button>
              {courseCode && (
                <a href={`/api/courses/${encodeURIComponent(courseCode)}/backup`} download={`${courseCode}-backup.zip`}
                  aria-label="Download course backup (.zip)" title={`Download ${courseCode} backup (.zip) — sources, PDFs & plans (textbook PDFs excluded)`}
                  className="grid h-8 w-8 place-items-center rounded-[10px] text-slate-400 ring-1 ring-inset ring-stone-900/10 transition hover:bg-emerald-50 hover:text-emerald-700 dark:text-slate-300 dark:ring-white/10 dark:hover:bg-emerald-950/40 dark:hover:text-emerald-300">
                  <Archive className="h-3.5 w-3.5" />
                </a>
              )}
              <button type="button" onClick={onCloneCourse} disabled={!courseCode}
                className={cn(btnGhost, 'shrink-0 px-2.5 py-1.5 text-xs disabled:opacity-30')} title={courseCode ? `Clone ${courseCode} for a new term — copies syllabus & built lectures` : 'No active course to clone'}>
                <Copy className="h-3.5 w-3.5" /> Clone
              </button>
              <button type="button" onClick={onNewCourse} className={cn(btnGhost, 'shrink-0 px-2.5 py-1.5 text-xs')} title="Start a new course in a fresh folder and clean pipeline">
                <Plus className="h-3.5 w-3.5" /> New
              </button>
              <button type="button" onClick={() => importRef.current?.click()}
                className={cn(btnGhost, 'shrink-0 px-2.5 py-1.5 text-xs')} title="Import a course backup/template (.zip) into this workspace">
                <Upload className="h-3.5 w-3.5" /> Import
              </button>
              <input ref={importRef} type="file" accept=".zip,application/zip" hidden
                onChange={(e) => { const f = e.target.files?.[0]; if (f) onImportCourse(f); e.target.value = ''; }} />
            </div>
          </div>
          {license && (
            <div className={cn(
              'mt-2 flex items-start gap-1.5 rounded-[10px] px-2.5 py-2 text-[11px] leading-[1.45] ring-1 ring-inset',
              license.unlimitedCourses
                ? 'bg-emerald-50/80 text-emerald-800 ring-emerald-600/15 dark:bg-emerald-500/[0.07] dark:text-emerald-200 dark:ring-emerald-400/15'
                : license.canCreateCourse
                  ? 'bg-amber-50/70 text-amber-900 ring-amber-600/15 dark:bg-amber-500/[0.06] dark:text-amber-200 dark:ring-amber-400/15'
                  : 'bg-rose-50/75 text-rose-800 ring-rose-600/15 dark:bg-rose-500/[0.07] dark:text-rose-200 dark:ring-rose-400/15',
            )}>
              <span className="mt-[3px] h-1.5 w-1.5 shrink-0 rounded-full bg-current opacity-70" aria-hidden />
              {license.unlimitedCourses ? (
                <span><strong>Unlimited courses unlocked</strong>{license.discountCode ? ` · ${license.discountCode}` : ''}</span>
              ) : (
                <span>
                  <strong>Free plan · {license.count}/{license.limit ?? license.freeCourses} course{license.limit === 1 ? '' : 's'}</strong>
                  {' · '}
                  {license.canCreateCourse
                    ? '1 active course included.'
                    : 'Delete the active course or unlock more in Settings → Workspace & Billing.'}
                </span>
              )}
            </div>
          )}
        </div>
      </RailSection>

      <RailSection title="Source material" sub="Textbooks stay on this machine — never uploaded.">
        <div
          onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
          onDragLeave={() => setDrag(false)}
          onDrop={onDrop}
          className={cn(
            'mb-2.5 rounded-[15px] border border-dashed px-3 py-4 text-center text-[12.5px] text-slate-500 transition-all duration-200 dark:text-slate-400',
            drag
              ? 'border-amber-600/60 bg-amber-50/90 shadow-inner dark:border-amber-400/40 dark:bg-amber-950/30'
              : 'border-stone-900/15 bg-white/45 hover:border-amber-700/35 hover:bg-white/70 dark:border-white/10 dark:bg-white/[0.025] dark:hover:border-amber-400/30',
          )}
        >
          <span className="mx-auto mb-1.5 grid h-9 w-9 place-items-center rounded-full bg-amber-50 text-amber-700 ring-1 ring-amber-600/15 dark:bg-amber-500/10 dark:text-amber-300 dark:ring-amber-400/20">
            <FolderUp className="h-4 w-4" />
          </span>
          <span className="block font-semibold text-slate-600 dark:text-slate-300">Drop textbook PDFs here</span>
          <span className="mt-0.5 block text-[11.5px] text-slate-600 dark:text-slate-400">
            or{' '}
            <button type="button" onClick={() => inputRef.current?.click()} className="font-semibold text-amber-700 underline-offset-2 hover:underline dark:text-amber-400">choose files</button>
          </span>
          <input ref={inputRef} type="file" multiple hidden onChange={(e) => { const f = [...(e.target.files || [])]; if (f.length) void onUpload(f, subdir); e.target.value = ''; }} />
        </div>
        <select value={subdir} onChange={(e) => setSubdir(e.target.value)} className={fieldCls} aria-label="Save uploads into">
          <option value="books">Textbooks</option>
          <option value="slides">Reference slides</option>
          <option value="papers">Papers</option>
        </select>
        {allSources.length > 0 ? (
          <ul className="mt-2 max-h-32 space-y-1 overflow-auto pr-0.5">
            {allSources.map((s) => (
              <li key={s} title={s} className="flex items-center gap-1.5 truncate rounded-lg bg-white/60 px-2 py-1 font-mono text-[10.5px] text-slate-500 ring-1 ring-stone-900/[0.07] dark:bg-white/[0.04] dark:text-slate-400 dark:ring-white/10">
                <FileText className="h-3 w-3 shrink-0 text-slate-600 dark:text-slate-400" /> <span className="truncate">{s}</span>
              </li>
            ))}
          </ul>
        ) : <p className="mt-2 text-[12px] text-slate-600 dark:text-slate-400">Nothing yet — drop a textbook above.</p>}

        {books.length > 0 && (
          <div className="mt-3 rounded-2xl bg-gradient-to-b from-amber-50/80 to-white/70 p-2.5 ring-1 ring-amber-600/15 dark:from-amber-500/[0.07] dark:to-transparent dark:ring-amber-400/15">
            <select value={book || books[0]} onChange={(e) => setBook(e.target.value)} className={fieldCls} aria-label="Textbook to index">
              {books.map((b) => <option key={b} value={b}>{b}</option>)}
            </select>
            <button type="button" onClick={() => onIndex(book || books[0])} className={cn(btnPrimary, 'mt-2 w-full')}>
              <BookOpenCheck className="h-4 w-4" /> Index textbook
            </button>
            <p className="mt-1.5 text-[11px] leading-relaxed text-slate-600 dark:text-slate-400">Builds a chapter → page map so lectures cite exact pages.</p>
          </div>
        )}
      </RailSection>
    </div>
  );
}
