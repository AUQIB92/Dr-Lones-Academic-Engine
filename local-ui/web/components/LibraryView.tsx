'use client';
import { useEffect, useMemo, useState } from 'react';
import {
  BookOpen, CalendarRange, Clapperboard, FileText, FlaskConical, FolderOpen, Lock, NotebookText,
  Presentation, ScrollText, Search, Target,
} from 'lucide-react';
import type { CourseLibrary, LibraryItem } from '@/lib/api';
import { api, desktopBridge } from '@/lib/api';
import { Card, IconTile, PageHead, Tag, btnGhost, cn, fieldCls } from '@/components/ui';

const KIND_FILTERS: Array<{ id: string; label: string }> = [
  { id: 'all', label: 'All' },
  { id: 'slides', label: 'Slides' },
  { id: 'notes', label: 'Notes' },
  { id: 'assignment', label: 'Assignments' },
  { id: 'assignmentKey', label: 'Answer keys' },
  { id: 'labs', label: 'Labs' },
  { id: 'exam', label: 'Exam practice' },
  { id: 'handouts', label: 'Handouts' },
  { id: 'videos', label: 'Videos' },
  { id: 'plans', label: 'Plans' },
  { id: 'course', label: 'Course files' },
];
const FLAVOR_TO_FILTER: Record<string, string> = {
  slides: 'slides', notes: 'notes', assignment: 'assignment', assignmentKey: 'assignmentKey',
  labs: 'labs', labRef: 'labs', exam: 'exam', examAnswers: 'exam', handouts: 'handouts',
  videos: 'videos', plans: 'plans', course: 'course',
};
const KIND_RANK: Record<string, number> = {
  slides: 10, notes: 20, assignment: 30, assignmentKey: 35, labs: 40, labRef: 45, exam: 50,
  examAnswers: 55, handouts: 60, videos: 70, plans: 80, course: 0,
};

function IconFor({ flavor, className }: { flavor: string; className?: string }) {
  switch (flavor) {
    case 'slides': return <Presentation className={className} />;
    case 'notes': return <NotebookText className={className} />;
    case 'assignment': case 'assignmentKey': return <FileText className={className} />;
    case 'labs': case 'labRef': return <FlaskConical className={className} />;
    case 'exam': case 'examAnswers': return <Target className={className} />;
    case 'handouts': return <BookOpen className={className} />;
    case 'videos': return <Clapperboard className={className} />;
    case 'plans': return <ScrollText className={className} />;
    case 'course': return <CalendarRange className={className} />;
    default: return <FileText className={className} />;
  }
}

function sizeLabel(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}
function mtimeLabel(iso: string) {
  try { return new Date(iso).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }); } catch { return ''; }
}

/**
 * Materials Library — every generated lecture material for a course, with a
 * real preview (PDF / video / text) and the exact workspace path + Show in folder.
 */
export function LibraryView({
  courseCode, refreshNonce, onToast,
}: {
  courseCode: string;
  refreshNonce: number;
  onToast: (msg: string, err?: boolean) => void;
}) {
  const [library, setLibrary] = useState<CourseLibrary | null>(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState('');
  const [kindFilter, setKindFilter] = useState('all');
  const [lectureFilter, setLectureFilter] = useState('all');
  const [query, setQuery] = useState('');
  const [selectedKey, setSelectedKey] = useState('');
  const [sourceMode, setSourceMode] = useState(false);
  const [sourceText, setSourceText] = useState('');
  const [isDesktop, setIsDesktop] = useState(false);

  useEffect(() => { setIsDesktop(Boolean(desktopBridge())); }, []);
  useEffect(() => { setKindFilter('all'); setLectureFilter('all'); setQuery(''); setSelectedKey(''); }, [courseCode]);

  useEffect(() => {
    let live = true;
    setLoading(true); setErr('');
    api<CourseLibrary>(`/api/courses/${encodeURIComponent(courseCode)}/library`)
      .then((d) => { if (live) setLibrary(d); })
      .catch((e) => { if (live) { setLibrary(null); setErr(e instanceof Error ? e.message : 'could not load the library'); } })
      .finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
  }, [courseCode, refreshNonce]);

  const items = library?.items || [];

  const filterCounts = useMemo(() => {
    const c: Record<string, number> = { all: items.length };
    for (const it of items) { const f = FLAVOR_TO_FILTER[it.flavor] || it.flavor; c[f] = (c[f] || 0) + 1; }
    return c;
  }, [items]);

  const lectureOptions = useMemo(() => {
    const m = new Map<string, string>();
    for (const it of items) if (it.lectureNumber && !m.has(it.lectureNumber)) m.set(it.lectureNumber, it.lectureTitle || '');
    return [...m.entries()].sort((a, b) => a[0].localeCompare(b[0], undefined, { numeric: true }));
  }, [items]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return items.filter((it) => {
      if (kindFilter !== 'all' && FLAVOR_TO_FILTER[it.flavor] !== kindFilter) return false;
      if (lectureFilter === 'course') { if (it.lectureNumber) return false; }
      else if (lectureFilter !== 'all' && it.lectureNumber !== lectureFilter) return false;
      if (q && !`${it.label} ${it.lectureTitle || ''} ${it.lectureNumber || ''} ${it.rel}`.toLowerCase().includes(q)) return false;
      return true;
    }).sort((a, b) => {
      const la = a.lectureNumber ? 1 : 0; const lb = b.lectureNumber ? 1 : 0;
      if (la !== lb) return la - lb;
      const n = String(a.lectureNumber || '').localeCompare(String(b.lectureNumber || ''), undefined, { numeric: true });
      if (n) return n;
      return (KIND_RANK[a.flavor] ?? 99) - (KIND_RANK[b.flavor] ?? 99) || a.label.localeCompare(b.label);
    });
  }, [items, kindFilter, lectureFilter, query]);

  const selected = filtered.find((i) => i.key === selectedKey) || filtered[0] || null;
  useEffect(() => { setSourceMode(false); }, [selected?.key]);

  const showSource = Boolean(selected?.sourceRel && sourceMode);
  const textRel = selected ? (selected.preview === 'text' ? selected.rel : showSource ? selected.sourceRel : null) : null;
  useEffect(() => {
    if (!textRel) { setSourceText(''); return; }
    let live = true; setSourceText('');
    api<{ text: string }>(`/api/file?path=${encodeURIComponent(textRel)}`)
      .then((d) => { if (live) setSourceText(d.text); })
      .catch((e) => { if (live) setSourceText(e instanceof Error ? e.message : 'could not load this file'); });
    return () => { live = false; };
  }, [textRel]);

  const rawUrl = (rel: string) => `/api/file?type=raw&path=${encodeURIComponent(rel)}`;
  const reveal = (rel?: string) => {
    const bridge = desktopBridge();
    if (!bridge) return;
    const target = rel && library?.workspace ? `${library.workspace}/${rel}` : undefined;
    bridge.revealPath(target).catch(() => onToast('Could not show file in folder', true));
  };

  const groups = useMemo(() => {
    const out: Array<{ key: string; heading: string; sub: string; items: LibraryItem[] }> = [];
    const idx = new Map<string, number>();
    for (const it of filtered) {
      const gk = it.lectureNumber || '__course';
      if (!idx.has(gk)) {
        idx.set(gk, out.length);
        out.push({
          key: gk,
          heading: it.lectureNumber ? `Lecture ${it.lectureNumber}` : 'Course files',
          sub: it.lectureTitle || '',
          items: [],
        });
      }
      out[idx.get(gk)!].items.push(it);
    }
    return out;
  }, [filtered]);

  const currentRel = selected ? (showSource && selected.sourceRel ? selected.sourceRel : selected.rel) : '';

  return (
    <div className="animate-fade-up">
      <PageHead
        eyebrow={`${courseCode} · Library`}
        title="Materials library"
        sub="Everything you’ve built — slides, notes, assignments, keys, labs, videos, plans — saved in your workspace. Preview any material across all lectures."
      />

      {/* Where materials are saved */}
      <Card className="mb-4 flex flex-wrap items-center gap-3 !p-3.5">
        <IconTile tone="amber" className="h-9 w-9 rounded-[12px]">
          <FolderOpen className="h-4 w-4" />
        </IconTile>
        <div className="min-w-0 flex-1">
          <p className="text-[11px] font-semibold uppercase tracking-[0.11em] text-slate-600 dark:text-slate-400">Saved in your workspace</p>
          <code className="block truncate font-mono text-[12.5px] text-slate-700 dark:text-slate-200" title={library?.workspace}>{library?.workspace || '…'}</code>
        </div>
        <span className="text-[12.5px] text-slate-600 dark:text-slate-400">{items.length} file{items.length === 1 ? '' : 's'}</span>
        {isDesktop && (
          <button type="button" onClick={() => reveal()} className={cn(btnGhost, 'text-xs')}>
            <FolderOpen className="h-3.5 w-3.5" /> Reveal workspace
          </button>
        )}
      </Card>

      {loading ? (
        <Card><p className="text-sm text-slate-600 dark:text-slate-400">Loading the library…</p></Card>
      ) : err ? (
        <Card><p className="text-sm text-red-600 dark:text-red-300">{err}</p></Card>
      ) : items.length === 0 ? (
        <Card className="py-10 text-center">
          <EmptyLibrary />
        </Card>
      ) : (
        <>
          {/* Filters */}
          <div className="mb-3 flex flex-wrap gap-1.5" role="group" aria-label="Filter by kind">
            {KIND_FILTERS.filter((k) => k.id === 'all' || (filterCounts[k.id] || 0) > 0).map((k) => (
              <button key={k.id} type="button" onClick={() => setKindFilter(k.id)} aria-pressed={kindFilter === k.id}
                className={cn('rounded-full px-3 py-1.5 text-[12.5px] font-semibold ring-1 ring-inset transition-all duration-150',
                  kindFilter === k.id
                    ? 'bg-gradient-to-b from-[#125362] to-[#0b3441] text-white ring-slate-900 shadow-[0_8px_18px_-12px_rgba(15,23,42,0.8)] dark:bg-none dark:bg-white dark:text-slate-900 dark:ring-white/30'
                    : 'bg-white/70 text-slate-600 ring-stone-900/[0.075] backdrop-blur hover:bg-white hover:text-slate-900 dark:bg-white/[0.04] dark:text-slate-300 dark:ring-white/10 dark:hover:bg-white/[0.08]')}>
                {k.label} <span className={cn('ml-0.5 font-mono text-[11px]', kindFilter === k.id ? 'opacity-70' : 'text-slate-600 dark:text-slate-400')}>{filterCounts[k.id] || 0}</span>
              </button>
            ))}
          </div>
          <div className="mb-4 flex flex-wrap items-center gap-2">
            <select value={lectureFilter} onChange={(e) => setLectureFilter(e.target.value)} aria-label="Filter by lecture" className={cn(fieldCls, '!w-auto min-w-52')}>
              <option value="all">All lectures</option>
              {lectureOptions.map(([num, title]) => <option key={num} value={num}>Lecture {num}{title ? ` — ${title}` : ''}</option>)}
              {items.some((it) => !it.lectureNumber) && <option value="course">Course files</option>}
            </select>
            <div className="relative min-w-48 flex-1 sm:max-w-xs">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-600 dark:text-slate-400" />
              <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search materials…" aria-label="Search materials"
                className={cn(fieldCls, '!pl-9')} />
            </div>
            <span className="ml-auto text-[12px] text-slate-600 dark:text-slate-400">{filtered.length} of {items.length} shown</span>
          </div>

          {filtered.length === 0 ? (
            <Card><p className="py-6 text-center text-sm text-slate-600 dark:text-slate-400">No files match these filters.</p></Card>
          ) : (
            <div className="grid gap-4 lg:grid-cols-[300px_minmax(0,1fr)]">
              {/* File list */}
              <Card className="max-h-[780px] overflow-auto p-2.5 lg:sticky lg:top-[76px]">
                {groups.map((g) => (
                  <div key={g.key} className="mb-2.5">
                    <p className="px-2 pb-1 pt-1.5">
                      <span className="block text-[12.5px] font-semibold text-slate-700 dark:text-slate-200">{g.heading}</span>
                      {g.sub && <span className="block truncate text-[11px] text-slate-600 dark:text-slate-400">{g.sub}</span>}
                    </p>
                    <div className="space-y-0.5">
                      {g.items.map((it) => {
                        const active = selected?.key === it.key;
                        return (
                          <button key={it.key} type="button" onClick={() => setSelectedKey(it.key)} aria-current={active}
                            className={cn('flex w-full items-start gap-2 rounded-[13px] px-2.5 py-2 text-left transition-all duration-150',
                              active ? 'bg-gradient-to-b from-[#125362] to-[#0b3441] text-white shadow-[0_10px_22px_-14px_rgba(15,23,42,0.8)] dark:bg-none dark:bg-white dark:text-slate-900'
                                : 'text-slate-700 hover:bg-white/80 hover:shadow-sm dark:text-slate-200 dark:hover:bg-white/[0.06]')}>
                            <IconFor flavor={it.flavor} className={cn('mt-0.5 h-4 w-4 shrink-0', active ? 'text-amber-300 dark:text-amber-600' : 'text-slate-600 dark:text-slate-400')} />
                            <span className="min-w-0 flex-1">
                              <span className="flex items-center gap-1.5 text-[13px] font-medium">
                                <span className="truncate">{it.label}</span>
                                {it.visibility === 'private' && <Lock className={cn('h-3 w-3 shrink-0', active ? 'opacity-70' : 'text-amber-600')} aria-label="private" />}
                              </span>
                              <span className={cn('block truncate font-mono text-[10.5px]', active ? 'opacity-60' : 'text-slate-600 dark:text-slate-400')}>
                                {it.rel.split('/').slice(-1)[0]}
                              </span>
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                ))}
              </Card>

              {/* Preview */}
              {selected && (
                <Card className="min-w-0">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="flex min-w-0 items-start gap-3">
                      <IconTile tone="amber" className="h-10 w-10">
                        <IconFor flavor={selected.flavor} className="h-4.5 w-4.5" />
                      </IconTile>
                      <div className="min-w-0">
                      <p className="text-[10.5px] font-semibold uppercase tracking-[0.12em] text-amber-700 dark:text-amber-400">
                        {selected.lectureNumber ? `Lecture ${selected.lectureNumber}${selected.lectureTitle ? ` · ${selected.lectureTitle}` : ''}` : 'Course file'}
                      </p>
                      <h3 className="mt-0.5 font-serif text-[1.25rem] font-semibold leading-tight tracking-tight text-slate-900 dark:text-white">{selected.label}</h3>
                      <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                        {selected.visibility === 'private'
                          ? <Tag tone="warn"><Lock className="h-3 w-3" /> Private — never published</Tag>
                          : <Tag tone="ok">Student-safe material</Tag>}
                        <Tag tone="mut">{sizeLabel(selected.size)}</Tag>
                        <Tag tone="mut">{mtimeLabel(selected.mtime)}</Tag>
                      </div>
                      </div>
                    </div>
                    <div className="flex shrink-0 flex-wrap items-center gap-2">
                      {selected.sourceRel && (
                        <div className="inline-flex rounded-full bg-stone-100 p-0.5 text-[12px] font-semibold dark:bg-slate-800" role="group" aria-label="Preview mode">
                          <button type="button" onClick={() => setSourceMode(false)} aria-pressed={!sourceMode}
                            className={cn('rounded-full px-3 py-1 transition', !sourceMode ? 'bg-white text-slate-900 shadow-sm dark:bg-slate-900 dark:text-white' : 'text-slate-500')}>
                            {selected.preview === 'pdf' ? 'PDF' : 'Preview'}
                          </button>
                          <button type="button" onClick={() => setSourceMode(true)} aria-pressed={sourceMode}
                            className={cn('rounded-full px-3 py-1 transition', sourceMode ? 'bg-white text-slate-900 shadow-sm dark:bg-slate-900 dark:text-white' : 'text-slate-500')}>
                            Source
                          </button>
                        </div>
                      )}
                      {isDesktop && (
                        <button type="button" onClick={() => reveal(currentRel)} className={cn(btnGhost, 'text-xs')} title="Show this file in its folder">
                          <FolderOpen className="h-3.5 w-3.5" /> Show in folder
                        </button>
                      )}
                    </div>
                  </div>

                  <p className="mt-3 truncate rounded-xl bg-white/70 px-3 py-2 font-mono text-[11px] text-slate-500 ring-1 ring-inset ring-stone-900/[0.075] dark:bg-white/[0.04] dark:text-slate-400 dark:ring-white/10" title={`${library?.workspace}/${currentRel}`}>
                    {library?.workspace}/{currentRel}
                  </p>

                  <div className="mt-3 overflow-hidden rounded-2xl bg-white ring-1 ring-stone-900/[0.09] shadow-[inset_0_1px_3px_rgba(15,23,42,0.05)] dark:bg-slate-950 dark:ring-white/10">
                    {(showSource || selected.preview === 'text') && (
                      <pre className="max-h-[70vh] min-h-[260px] overflow-auto whitespace-pre-wrap break-words bg-slate-950 p-4 font-mono text-[12px] leading-relaxed text-slate-200">
                        {sourceText || 'Loading…'}
                      </pre>
                    )}
                    {!showSource && selected.preview === 'pdf' && (
                      <iframe key={selected.rel} title={selected.rel} src={rawUrl(selected.rel)} className="h-[70vh] min-h-[520px] w-full bg-white" />
                    )}
                    {!showSource && selected.preview === 'video' && (
                      <div className="bg-black">
                        <video key={selected.rel} controls className="max-h-[70vh] w-full" src={rawUrl(selected.rel)} />
                      </div>
                    )}
                    {!showSource && selected.preview === 'image' && (
                      <img key={selected.rel} src={rawUrl(selected.rel)} alt={selected.label} className="max-h-[70vh] w-full bg-white object-contain" />
                    )}
                  </div>
                  {selected.reason && <p className="mt-2 text-[12px] text-slate-600 dark:text-slate-400">{selected.reason}</p>}
                </Card>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}

function EmptyLibrary() {
  return (
    <div>
      <FolderOpen className="mx-auto h-8 w-8 text-slate-300 dark:text-slate-600" />
      <p className="mx-auto mt-2 max-w-md text-sm leading-relaxed text-slate-500 dark:text-slate-400">
        No materials yet. Build a lecture pack in <strong className="text-slate-700 dark:text-slate-200">Studio → Step 3 · Materials</strong> — every slide, note, assignment, key, lab, video and plan appears here with a preview, saved in your workspace.
      </p>
    </div>
  );
}
