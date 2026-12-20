'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Building2, CircleAlert, CircleCheck, Coins, FlaskConical, Github, LayoutDashboard, LibraryBig, Mic, PanelRight, PlugZap, Plus, RefreshCw, Rocket,
  Settings2, SlidersHorizontal, Stethoscope, UserRound, Wrench,
} from 'lucide-react';
import type { CourseDetail, CourseSummary, DoctorData, LocalLicenseInfo, ModelChoice, PublishPlan, QualityData, RunnerInfo, RunnerOptionsResponse, UsageReport } from '@/lib/api';
import { api, desktopBridge, fmtBytes, postJson } from '@/lib/api';
import { UsageDialog } from '@/components/UsageDialog';
import { ModelDialog } from '@/components/ModelDialog';
import { LibraryView } from '@/components/LibraryView';
import { ResearchView } from '@/components/ResearchView';
import { GitHubPanel } from '@/components/GitHubPanel';
import { ToolchainSetup } from '@/components/ToolchainSetup';
import { CommandPalette } from '@/components/CommandPalette';
import { TopBar } from '@/components/TopBar';
import { Rail } from '@/components/Rail';
import { Previewer } from '@/components/Previewer';
import { StudioFlow, type ExternalJobRequest } from '@/components/StudioFlow';
import { DeleteCourseDialog, DoctorDialog } from '@/components/Dialogs';
import WorkspaceConsole from '@/components/WorkspaceConsole';
import AiConnections from '@/components/AiConnections';
import InstructorProfile from '@/components/InstructorProfile';
import VoiceSettings from '@/components/studio/VoiceSettings';
import { InstructorDialog } from '@/components/InstructorDialog';
import { Skeleton, fieldCls } from '@/components/ui';
import { cn } from '@/components/ui';

/** Guided Studio (syllabus → structure → materials → publish), Materials Library + settings. */
type View = 'studio' | 'library' | 'research' | 'settings';
type SettingsTab = 'instructor' | 'ai' | 'github' | 'workspace' | 'voice';
interface Toast { id: number; msg: string; err?: boolean }

export default function Home() {
  const [courses, setCourses] = useState<CourseSummary[]>([]);
  const [courseCode, setCourseCode] = useState('');
  const [detail, setDetail] = useState<CourseDetail | null>(null);
  const [quality, setQuality] = useState<QualityData | null>(null);
  const [publish, setPublish] = useState<PublishPlan | null>(null);
  const [runners, setRunners] = useState<RunnerInfo[]>([]);
  const [runnerId, setRunnerId] = useState('claude-code');
  const [view, setView] = useState<View>('studio');
  const [previewId, setPreviewId] = useState('');
  const [externalJob, setExternalJob] = useState<ExternalJobRequest | null>(null);
  const [doctorOpen, setDoctorOpen] = useState(false);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [courseError, setCourseError] = useState('');
  const [loading, setLoading] = useState(true);
  const [settingsTab, setSettingsTab] = useState<SettingsTab>('instructor');
  const [refreshTick, setRefreshTick] = useState(0);
  const [newCourseNonce, setNewCourseNonce] = useState(0);
  const [deleteTarget, setDeleteTarget] = useState<{ code: string; title: string } | null>(null);
  const [previewOpen, setPreviewOpen] = useState(false);
  const previewDialog = useRef<HTMLDialogElement>(null);
  const [jump, setJump] = useState<{step: number} | null>(null);
  const goToStep = (step: number) => { setView('studio'); setJump({step}); };
  useEffect(() => {
    if (previewOpen) previewDialog.current?.showModal();
    else previewDialog.current?.close();
  }, [previewOpen]);
  useEffect(() => { window.scrollTo({top:0, behavior:"instant"}); }, [view, courseCode, jump]);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [usage, setUsage] = useState<UsageReport | null>(null);
  const [usageOpen, setUsageOpen] = useState(false);
  const [modelOpen, setModelOpen] = useState(false);
  const [toolchainOpen, setToolchainOpen] = useState(false);
  const [runnerOptions, setRunnerOptions] = useState<RunnerOptionsResponse | null>(null);
  const [runnerConfigs, setRunnerConfigs] = useState<Record<string, ModelChoice>>({});
  const [prefsReady, setPrefsReady] = useState(false);
  const [license, setLicense] = useState<LocalLicenseInfo | null>(null);
  const toastSeq = useRef(0);

  const toast = useCallback((msg: string, err = false) => {
    const id = ++toastSeq.current;
    setToasts((t) => [...t.slice(-3), { id, msg, err }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 6000);
  }, []);

  // Load persisted agent/model BEFORE the dashboard mounts — prevents any
  // visible shifting of the runner or model pill on startup.
  useEffect(() => {
    try {
      const saved = localStorage.getItem('as-runner');
      if (saved) setRunnerId(saved);
      const savedCfg = JSON.parse(localStorage.getItem('ae-runner-config') || '{}');
      if (savedCfg && typeof savedCfg === 'object') setRunnerConfigs(savedCfg);
    } catch { /* ignore */ }
    setPrefsReady(true);
  }, []);

  // Model / variant catalogue per runner (Claude Code effort, OpenCode models, Codex).
  useEffect(() => {
    api<RunnerOptionsResponse>('/api/runner-options').then(setRunnerOptions).catch(() => { /* dialog shows presets when available */ });
  }, []);

  // First-run: if essential tools are missing (XeLaTeX or any AI runner), offer
  // one-click toolchain setup once (skippable; Doctor can install later too).
  useEffect(() => {
    if (!prefsReady || loading) return;
    try { if (localStorage.getItem('ae-toolset-onboarded') === '1') return; } catch { /* ignore */ }
    let live = true;
    api<DoctorData>('/api/doctor').then((d) => {
      if (!live) return;
      const missingXelatex = d.binaries.some((b) => b.id === 'xelatex' && !b.installed);
      const hasRunner = d.binaries.some((b) => b.install?.runner && b.installed);
      if (missingXelatex || !hasRunner) setToolchainOpen(true);
    }).catch(() => {});
    return () => { live = false; };
  }, [prefsReady, loading]);

  const closeToolchain = useCallback((reason?: string) => {
    setToolchainOpen(false);
    // Only mark onboarding done on success ("Done") or an explicit
    // "Skip for now" — a backdrop/X dismiss re-offers setup next visit.
    if (reason === 'done' || reason === 'skip') {
      try { localStorage.setItem('ae-toolset-onboarded', '1'); } catch { /* ignore */ }
    }
  }, []);

  const updateRunnerConfig = useCallback((runner: string, next: ModelChoice) => {
    setRunnerConfigs((prev) => {
      const all = { ...prev, [runner]: next };
      try { localStorage.setItem('ae-runner-config', JSON.stringify(all)); } catch { /* ignore */ }
      return all;
    });
  }, []);
  const activeModelConfig = runnerConfigs[runnerId] || { model: '', variant: '' };

  // Token & cost usage ledger — refresh whenever course data refreshes (after jobs).
  useEffect(() => {
    let live = true;
    api<UsageReport>('/api/usage')
      .then((d) => { if (live) setUsage(d); })
      .catch(() => { /* usage is best-effort */ });
    return () => { live = false; };
  }, [refreshTick, usageOpen]);

  // Local-first: no login wall. The Studio opens straight into the workspace;
  // the free single-course license comes from the local daemon.
  const loadLicense = useCallback(async () => {
    try { setLicense(await api<LocalLicenseInfo>('/api/license')); } catch { /* license chip is best-effort */ }
  }, []);
  useEffect(() => { void loadLicense(); }, [loadLicense]);
  const pickRunner = (id: string) => { setRunnerId(id); try { localStorage.setItem('as-runner', id); } catch { /* ignore */ } };

  const loadRunners = useCallback(async () => {
    try { const d = await api<{ runners: RunnerInfo[] }>('/api/runners'); setRunners(d.runners); } catch { /* pill shows checking */ }
  }, []);

  const requestId = useRef(0);
  const loadQualityPublish = useCallback(async (code: string, det: CourseDetail | null, id: number) => {
    const [q, p] = await Promise.allSettled([
      api<QualityData>(`/api/courses/${encodeURIComponent(code)}/quality`),
      api<PublishPlan>(`/api/courses/${encodeURIComponent(code)}/publish`),
    ]);
    if (id !== requestId.current) return;
    if (q.status === 'fulfilled') {
      setQuality(q.value);
      if (det) {
        for (const l of det.lectures) {
          const mine = q.value.reports.filter((r): r is typeof r & { score: number } => r.score !== null && ((!!l.slug && r.file.toLowerCase().includes(l.slug)) || r.file.toLowerCase().includes(l.id)));
          l.qualityScore = mine.length ? Math.min(...mine.map(r => r.score)) : null;
        }
        setDetail({ ...det });
      }
    }
    if (p.status === 'fulfilled') setPublish(p.value);
  }, []);

  const loadCourse = useCallback(async (code: string) => {
    const id = ++requestId.current;
    setCourseError('');
    const det = await api<CourseDetail>(`/api/courses/${encodeURIComponent(code)}`).catch(error => {
      if (id === requestId.current) setCourseError(error.message || 'Could not load this course.');
      return null;
    });
    if (!det) return;
    if (id !== requestId.current) return;
    setDetail(det);
    if (det.lectures[0] && !det.lectures.some((l) => l.id === previewId)) setPreviewId(det.lectures[0].id);
    await loadQualityPublish(code, det, id);
    setRefreshTick((t) => t + 1);
  }, [loadQualityPublish, previewId]);

  const loadCourses = useCallback(async (prefer?: string) => {
    const d = await api<{ courses: CourseSummary[] }>('/api/courses');
    setCourses(d.courses);
    const code = prefer && d.courses.some((c) => c.code === prefer) ? prefer : d.courses[0]?.code;
    const keep = !prefer && courseCode && d.courses.some((c) => c.code === courseCode) ? courseCode : code;
    if (keep) { setCourseCode(keep); await loadCourse(keep); }
  }, [courseCode, loadCourse]);

  useEffect(() => {
    let live = true;
    (async () => {
      try {
        await loadRunners();
        const d = await api<{ courses: CourseSummary[]; license?: LocalLicenseInfo }>('/api/courses');
        if (!live) return;
        setCourses(d.courses);
        if (d.license) setLicense(d.license);
        const first = d.courses[0]?.code;
        if (first) { setCourseCode(first); await loadCourse(first); }
      } catch (e) {
        toast(e instanceof Error ? e.message : 'Could not reach the local engine. Use “Check my setup” (top right), or restart AcadEng.', true);
      } finally { if (live) setLoading(false); }
    })();
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const refresh = useCallback(() => {
    if (courseCode) void loadCourse(courseCode);
    else setRefreshTick((t) => t + 1);
  }, [courseCode, loadCourse]);

  const upload = useCallback(async (files: File[], subdir: string) => {
    if (!courseCode) return;
    try {
      for (const f of files) {
        const dataBase64 = await new Promise<string>((resolve, reject) => {
          const r = new FileReader();
          r.onload = () => resolve(String(r.result).split(',')[1] || '');
          r.onerror = () => reject(new Error(`could not read ${f.name}`));
          r.readAsDataURL(f);
        });
        const out = await postJson<{ path: string; bytes: number }>(`/api/courses/${encodeURIComponent(courseCode)}/sources`, { subdir, filename: f.name, dataBase64 });
        toast(`Copied locally → ${out.path} (${fmtBytes(out.bytes)}). Nothing left this machine.`);
      }
      refresh();
    } catch (e) { toast(e instanceof Error ? e.message : 'upload failed', true); }
  }, [courseCode, refresh, toast]);

  const onPublish = useCallback(async (lecture?: string) => {
    try {
      const lectureMeta = lecture ? detail?.lectures.find((l) => l.id === lecture) : null;
      const out = await postJson<PublishPlan>(`/api/courses/${encodeURIComponent(courseCode)}/publish`, {
        dryRun: false, ...(lecture ? { lecture } : {}),
      });
      let hubNote = '';
      try {
        // Whole-course publish syncs every student file; lecture-wise publish only
        // rebuilds the hub from docs/ so other lectures stay untouched.
        const hub = await postJson<{ generated: string[] }>('/api/hub/build', { code: courseCode, syncFiles: !lecture });
        hubNote = ` Course hub built in docs/ (${hub.generated.length} files).`;
      } catch { hubNote = ' Files copied, but the course page could not be refreshed.'; }
      const scope = lectureMeta ? ` for Lecture ${lectureMeta.number}${lectureMeta.title ? ` — ${lectureMeta.title}` : ''}` : '';
      toast(`Copied ${out.copied?.length ?? 0} student file(s) to local docs/${scope}. ${out.privateFiles.length} private file(s) were locked out.${hubNote}`);
      setPublish(await api<PublishPlan>(`/api/courses/${encodeURIComponent(courseCode)}/publish`));
      setRefreshTick((t) => t + 1);
    } catch (e) { toast(e instanceof Error ? e.message : 'publish failed', true); }
  }, [courseCode, detail, toast]);

  const selectCourse = useCallback((c: string) => {
    if (c === courseCode && detail) return;
    setExternalJob(null); setJump(null); setDetail(null); setCourseCode(c); setQuality(null); setPublish(null);
    void loadCourse(c).catch((e) => toast(e.message, true));
  }, [loadCourse, toast, courseCode, detail]);

  const gotoPreview = (lectureId: string) => {
    if (!lectureId) return;
    setPreviewId(lectureId);
    setPreviewOpen(true);

  };

  /** Keep the right Previewer on the lecture currently selected/built (no scroll). */
  const focusPreviewLecture = useCallback((lectureId: string) => {
    if (!lectureId) return;
    setPreviewId(lectureId);
  }, []);

  const onIndexTextbook = useCallback((book: string) => {
    setView('studio');
    setExternalJob({
      workflow: 'index-textbook', options: { book }, label: `Indexing textbook — ${book}`, nonce: Date.now(),
    });
  }, []);

  const startNewCourse = useCallback(() => {
    // Start a genuinely fresh course draft: detach from the active course so
    // its syllabus/folders/pipeline can never be reused or overwritten.
    ++requestId.current;
    setView('studio'); setJump(null);
    setCourseCode('');
    setDetail(null);
    setQuality(null);
    setPublish(null);
    setPreviewId('');
    setExternalJob(null);
    setNewCourseNonce((n) => n + 1);
  }, []);

  const [cloning, setCloning] = useState(false);
  const cloneActiveCourse = async (data: FormData) => {
      const newCode = String(data.get('code')).trim().toUpperCase();
      if (!/^[A-Z0-9][A-Z0-9_-]{1,11}$/.test(newCode)) throw new Error('Use 2–12 characters. Start with a letter or digit.');
      if (courses.some(c => c.code === newCode)) throw new Error('That code is already in use. Choose a new course code.');
      const out = await postJson<{ code: string; files: number; lectures: number; skippedBooks?: boolean }>(`/api/courses/${encodeURIComponent(courseCode)}/clone`, { newCode });
      toast(`Cloned ${courseCode} → ${out.code} (${out.lectures} lectures, ${out.files} files copied${out.skippedBooks ? '; textbook PDFs not copied — re-drop them in Sources' : ''}).`);
      setView('studio');
      setJump(null); setExternalJob(null); setCourseCode(out.code);
      await loadCourses(out.code);
      void loadLicense();
  };

  const importCourseFile = useCallback(async (file: File) => {
    try {
      const dataBase64 = await new Promise<string>((resolve, reject) => {
        const r = new FileReader();
        r.onload = () => resolve(String(r.result || '').split(',')[1] || '');
        r.onerror = () => reject(new Error('Could not read the selected file'));
        r.readAsDataURL(file);
      });
      const doImport = (overwrite: boolean) => postJson<{ code: string; files: number; booksIncluded?: number; created?: boolean; overwritten?: boolean }>('/api/courses/import', { dataBase64, overwrite, filename: file.name });
      let out;
      try {
        out = await doImport(false);
      } catch (e) {
        const msg = e instanceof Error ? e.message : '';
        if (/already has files/i.test(msg) && window.confirm(`${msg}\n\nOverwrite the existing course files with this backup?`)) {
          out = await doImport(true);
        } else throw e;
      }
      toast(`Imported ${out.code} — ${out.files} files${out.booksIncluded ? `, incl. ${out.booksIncluded} textbook file(s)` : ''}${out.overwritten ? ' (overwrote existing)' : ''}.`);
      setView('studio');
      setJump(null); setExternalJob(null); setCourseCode(out.code);
      await loadCourses(out.code);
      void loadLicense();
    } catch (e) { toast(e instanceof Error ? e.message : 'Import failed', true); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const askDeleteCourse = useCallback((code: string) => {
    const c = courses.find((x) => x.code === code);
    if (c) setDeleteTarget({ code: c.code, title: c.title });
  }, [courses]);

  const removeCourse = useCallback(async (code: string) => {
    const out = await api<{ ok: boolean; code: string; moved: string[]; trashDir: string; remaining: Array<{ code: string; title: string }> }>(
      `/api/courses/${encodeURIComponent(code)}`, { method: 'DELETE' },
    );
    toast(`Course ${out.code} deleted — ${out.moved.length} item(s) moved to ${out.trashDir}.`);
    ++requestId.current; setJump(null);
    // Clear the deleted course from every panel before loading what remains.
    setCourseCode('');
    setDetail(null);
    setQuality(null);
    setPublish(null);
    setPreviewId('');
    setExternalJob(null);
    const d = await api<{ courses: CourseSummary[] }>('/api/courses');
    setCourses(d.courses);
    if (d.courses.length) {
      const next = d.courses[0].code;
      setCourseCode(next);
      await loadCourse(next);
    } else {
      setNewCourseNonce((n) => n + 1);
      setRefreshTick((t) => t + 1);
    }
  }, [loadCourse, toast]);

  // ⌘K palette / ⌘J preview — browser keys + native desktop menu both land here.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (document.querySelector('dialog[open]') && !previewDialog.current?.open) return;
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); setPreviewOpen(false); setPaletteOpen(true); }
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'j') { e.preventDefault(); setPreviewOpen((p) => !p); }
    };
    window.addEventListener('keydown', onKey);
    const off = desktopBridge()?.onMenuAction((action) => {
      if (document.querySelector('dialog[open]') && !previewDialog.current?.open) return;
      if (action === 'open-palette') { setPreviewOpen(false); setPaletteOpen(true); }
      if (action === 'settings') { setPreviewOpen(false); setPaletteOpen(false); setView('settings'); }
      if (action === 'toggle-preview') setPreviewOpen((p) => !p);
    });
    return () => { window.removeEventListener('keydown', onKey); off?.(); };
  }, []);

  if (!prefsReady) {
    return (
      <div className="mx-auto max-w-[1600px] space-y-4 px-4 py-6 sm:px-6" aria-label="Loading">
        <Skeleton className="h-40 w-full" /><Skeleton className="h-64 w-full" />
      </div>
    );
  }

  return (
    <div className="min-h-screen ae-studio">
      <TopBar runnerId={runnerId} runners={runners} onDoctor={() => setDoctorOpen(true)}
        onOpenPalette={() => setPaletteOpen(true)} onTogglePreview={detail?.lectures.length ? () => setPreviewOpen((p) => !p) : undefined} previewOpen={previewOpen}
        usage={usage} onOpenUsage={() => setUsageOpen(true)}
        modelConfig={activeModelConfig} onOpenModel={() => setModelOpen(true)} />

      <main className="mx-auto grid max-w-[1560px] gap-5 px-4 py-5 sm:px-6 lg:grid-cols-[260px_minmax(0,1fr)] xl:grid-cols-[288px_minmax(0,1fr)]">
        <div className="ae-sidebar min-w-0 self-start rounded-[20px] bg-white/68 p-3 ring-1 ring-stone-900/[0.07] shadow-[0_1px_2px_rgba(15,23,42,0.035),0_16px_36px_-28px_rgba(15,23,42,0.32),inset_0_1px_0_rgba(255,255,255,0.75)] backdrop-blur-2xl dark:bg-slate-900/70 dark:ring-white/[0.075] dark:shadow-[inset_0_1px_0_rgba(255,255,255,0.04),0_22px_44px_-28px_rgba(0,0,0,0.65)] lg:sticky lg:top-[76px] lg:max-h-[calc(100dvh-92px)] lg:overflow-y-auto">
          <nav aria-label="Studio views" className="space-y-1">
            {([
              { id: 'studio', label: 'Studio', icon: LayoutDashboard, title: 'Syllabus → structure → materials → publish' },
              { id: 'library', label: 'Library', icon: LibraryBig, title: 'All lecture materials — preview, paths & Show in folder' },
              { id: 'research', label: 'Research', icon: FlaskConical, title: 'Literature surveys, research gaps and paper drafts' },
            ] as const).map(({ id, label, icon: Icon, title }) => {
              const active = view === id;
              return (
                <button key={id} type="button" aria-current={active ? 'page' : undefined} title={title}
                  onClick={() => setView(id)}
                  className={cn(
                    'group flex w-full items-center gap-2.5 rounded-[12px] px-3 py-2.5 text-[13px] font-semibold tracking-[-0.003em] transition-all duration-200',
                    active
                      ? 'bg-gradient-to-b from-[#125362] to-[#0b3441] text-[#fdfbf6] ring-1 ring-slate-950/70 shadow-[0_12px_24px_-16px_rgba(15,23,42,0.75),inset_0_1px_0_rgba(255,255,255,0.13)] dark:bg-none dark:bg-slate-100 dark:text-slate-900 dark:ring-white/25'
                      : 'text-slate-600 hover:bg-white/75 hover:text-slate-900 dark:text-slate-300 dark:hover:bg-white/[0.055] dark:hover:text-white',
                  )}>
                  <Icon className={cn('h-[16px] w-[16px] transition-colors', active ? 'text-amber-200/90 dark:text-amber-700' : 'text-slate-400 group-hover:text-slate-600 dark:group-hover:text-slate-200')} />
                  <span className="flex-1 text-left">{label}</span>
                  {active && <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-amber-300/90 dark:bg-amber-600" aria-hidden />}
                </button>
              );
            })}
            <div className="border-t border-stone-900/[0.07] pt-2 dark:border-white/[0.07]">
              <button type="button" aria-current={view === 'settings' ? 'page' : undefined} title="AI connections, workspace & billing"
                onClick={() => setView('settings')}
                className={cn(
                  'group flex w-full items-center gap-2.5 rounded-[12px] px-3 py-2.5 text-[13px] font-semibold tracking-[-0.003em] transition-all duration-200',
                  view === 'settings'
                    ? 'bg-gradient-to-b from-[#125362] to-[#0b3441] text-[#fdfbf6] ring-1 ring-slate-950/70 shadow-[0_12px_24px_-16px_rgba(15,23,42,0.75),inset_0_1px_0_rgba(255,255,255,0.13)] dark:bg-none dark:bg-slate-100 dark:text-slate-900 dark:ring-white/25'
                    : 'text-slate-500 hover:bg-white/75 hover:text-slate-900 dark:text-slate-400 dark:hover:bg-white/[0.055] dark:hover:text-white',
                )}>
                <Settings2 className={cn('h-[16px] w-[16px]', view === 'settings' ? 'text-amber-200/90 dark:text-amber-700' : 'text-slate-400')} />
                <span className="flex-1 text-left">Settings</span>
              </button>
            </div>
          </nav>
          <div className="mt-4 border-t border-stone-900/[0.07] pt-4 dark:border-white/[0.07]">
            <Rail key={courseCode}
              courses={courses} courseCode={courseCode}
              onCourse={selectCourse}
              onNewCourse={startNewCourse}
              onDeleteCourse={askDeleteCourse}
              onCloneCourse={() => setCloning(true)}
              onImportCourse={(f) => void importCourseFile(f)}
              detail={detail} qualityOverall={quality?.overall ?? null}
              onUpload={upload}
              onIndex={onIndexTextbook}
              license={license}
            />
          </div>
        </div>

        <div className="min-w-0">
          {!loading && courseCode && !detail && view === 'studio' && <p role="status">{courseError ? <>{courseError} <button type="button" className="underline" onClick={refresh}>Try again</button></> : `Loading ${courseCode}…`}</p>}
          {!loading && (!courseCode || detail) && <div hidden={view !== 'studio'}>
            <StudioFlow
              key={`${detail?.code || 'new-draft'}-${newCourseNonce}`}
              detail={detail}
              quality={quality}
              publish={publish}
              runnerId={runnerId}
              model={activeModelConfig.model}
              variant={activeModelConfig.variant}
              refreshNonce={refreshTick}
              newCourseNonce={newCourseNonce}
              existingCodes={courses.map((c) => c.code)}
              jump={jump}
              onOpenVoice={() => { setSettingsTab('voice'); setView('settings'); }}
              externalJob={externalJob}
              onToast={toast}
              onPreview={gotoPreview}
              onRefresh={refresh}
              onCourseCreated={async (code: string) => { setCourseCode(code); await loadCourses(code); void loadLicense(); }}
              onPublish={onPublish}
              onOpenLibrary={() => setView('library')}
              onFocusLecture={focusPreviewLecture}
              onOpenInstructor={() => { setSettingsTab('instructor'); setView('settings'); }}
            />
          </div>}
          {!loading && <div hidden={view !== 'research'}>
            <ResearchView courseCode={courseCode} runnerId={runnerId} onToast={toast} />
          </div>}
          {loading ? (
            <div className="space-y-4" aria-label="Loading studio">
              <Skeleton className="h-40 w-full" /><Skeleton className="h-64 w-full" />
            </div>
          ) : view === 'library' && !courseCode ? (
            <div className="rounded-2xl bg-white p-6 dark:bg-slate-900">
              <h1 className="font-serif text-xl">Your teaching library</h1>
              <p className="my-3 text-sm">Choose a course in the sidebar or create one to see its slides, notes, assignments and videos.</p>
              <button type="button" className="rounded-xl bg-teal-800 px-4 py-2 text-white" onClick={() => setView('studio')}>Return to Studio</button>
            </div>
          ) : view === 'library' ? (
            <LibraryView courseCode={courseCode} refreshNonce={refreshTick} onToast={toast} />
          ) : view === 'research' || view === 'studio' ? null : (
            <div className="animate-fade-up space-y-4">
              <div className="inline-flex max-w-full flex-wrap rounded-[13px] bg-white/70 p-1 shadow-[0_1px_2px_rgba(15,23,42,0.04),0_10px_24px_-22px_rgba(15,23,42,0.35)] ring-1 ring-stone-900/[0.08] backdrop-blur-xl dark:bg-white/[0.045] dark:ring-white/10" role="group" aria-label="Settings section">
                {([['instructor', 'Instructor', UserRound], ['ai', 'AI Connections', PlugZap], ['github', 'GitHub Pages', Github], ['workspace', 'Workspace & Billing', Building2], ['voice', 'Voice & Video', Mic]] as const).map(([tab, label, Icon]) => (
                  <button key={tab} type="button" aria-pressed={settingsTab === tab} onClick={() => setSettingsTab(tab)}
                    className={cn('inline-flex items-center gap-1.5 rounded-[10px] px-3.5 py-2 text-[13px] font-semibold tracking-[-0.003em] transition-all duration-200',
                      settingsTab === tab ? 'bg-gradient-to-b from-[#125362] to-[#0b3441] text-[#fdfbf6] shadow-[inset_0_1px_0_rgba(255,255,255,0.13),0_8px_18px_-14px_rgba(15,23,42,0.65)] dark:bg-none dark:bg-slate-100 dark:text-slate-900' : 'text-slate-500 hover:bg-white/60 hover:text-slate-800 dark:text-slate-400 dark:hover:bg-white/[0.05] dark:hover:text-slate-100')}>
                    <Icon className="h-3.5 w-3.5" /> {label}
                  </button>
                ))}
              </div>
              {settingsTab === 'instructor' ? (
                <InstructorProfile onToast={toast} onChanged={refresh} />
              ) : settingsTab === 'ai' ? (
                <AiConnections runners={runners} runnerId={runnerId} onRunner={pickRunner} />
              ) : settingsTab === 'github' ? (
                <GitHubPanel courseCode={courseCode} runnerId={runnerId} model={activeModelConfig.model} variant={activeModelConfig.variant} onToast={toast} />
              ) : settingsTab === 'voice' ? (
                <VoiceSettings onToast={toast} />
              ) : (
                <WorkspaceConsole onGenerate={() => setView('studio')} onLicenseChanged={() => void loadLicense()} />
              )}
            </div>
          )}
        </div>

        <dialog ref={previewDialog} aria-label="Lecture preview" onCancel={() => setPreviewOpen(false)}
          className="m-auto max-h-[92vh] w-[min(94vw,1050px)] overflow-y-auto rounded-2xl bg-stone-50 p-3 shadow-xl backdrop:bg-slate-950/55 dark:bg-slate-950">
          <div className="sticky top-0 z-10 mb-2 flex items-center justify-between rounded-xl bg-white p-2 text-sm dark:bg-slate-900">
            <strong>{courseCode} · Lecture preview</strong>
            <button type="button" className="rounded-lg border px-3 py-2" onClick={() => setPreviewOpen(false)}>Close preview</button>
          </div>
          {previewOpen && <Previewer lectures={detail?.lectures || []} selectedId={previewId} onSelect={setPreviewId}
            onToast={toast} onCompiled={refresh} courseCode={detail?.code || courseCode} />}
        </dialog>
      </main>

      <footer className="mx-auto max-w-[1600px] px-6 pb-7 pt-1 text-[11px] tracking-[0.005em] text-slate-400/90">
        Files are saved in your workspace. Connected AI and voice providers may process content online.
      </footer>

      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        commands={[
          { id: 'go-studio', label: 'Go to Studio — syllabus → structure → materials → publish', hint: 'View', icon: <LayoutDashboard className="h-4 w-4" />, run: () => setView('studio') },
          { id: 'go-library', label: 'Go to Library — preview all lecture materials', hint: 'View', icon: <LibraryBig className="h-4 w-4" />, run: () => setView('library') },
          { id: 'go-research', label: 'Go to Research — survey literature, check gaps and draft papers', hint: 'View', icon: <FlaskConical className="h-4 w-4" />, run: () => setView('research') },
          { id: 'new-course', label: 'New course — upload a syllabus…', hint: 'Create', icon: <Plus className="h-4 w-4" />, run: startNewCourse },
          { id: 'doctor', label: 'Doctor — check XeLaTeX & AI tools', hint: 'Tools', icon: <Stethoscope className="h-4 w-4" />, run: () => setDoctorOpen(true) },
          { id: 'preview', label: previewOpen ? 'Hide preview panel' : 'Show preview panel', hint: 'Ctrl/⌘ J', icon: <PanelRight className="h-4 w-4" />, run: () => setPreviewOpen((p) => !p) },
          { id: 'model', label: 'Agent & model — choose runner, model & variant', hint: 'Runner', icon: <SlidersHorizontal className="h-4 w-4" />, run: () => setModelOpen(true) },
          { id: 'usage', label: 'Usage — tokens & cost tracker', hint: 'Usage', icon: <Coins className="h-4 w-4" />, run: () => setUsageOpen(true) },
          { id: 'refresh', label: 'Refresh course data', hint: 'Reload', icon: <RefreshCw className="h-4 w-4" />, run: refresh },
          { id: 'instructor-details', label: 'Instructor details — name, position, domain, email', hint: 'Settings', icon: <UserRound className="h-4 w-4" />, run: () => { setSettingsTab('instructor'); setView('settings'); } },
          { id: 'ai-connections', label: 'AI Connections — runners & API keys', hint: 'Settings', icon: <PlugZap className="h-4 w-4" />, run: () => { setSettingsTab('ai'); setView('settings'); } },
          { id: 'github-pages', label: 'GitHub Pages — connect repo & publish course hub', hint: 'Settings', icon: <Github className="h-4 w-4" />, run: () => { setSettingsTab('github'); setView('settings'); } },
          { id: 'toolchain', label: 'Set up toolchain — install missing tools', hint: 'Setup', icon: <Wrench className="h-4 w-4" />, run: () => setToolchainOpen(true) },
          { id: 'workspace-billing', label: 'Workspace & Billing', hint: 'Settings', icon: <Building2 className="h-4 w-4" />, run: () => { setSettingsTab('workspace'); setView('settings'); } },
          { id: 'voice', label: 'Voice & Video — narration, renderer and setup', hint: 'Settings', icon: <Mic className="h-4 w-4" />, run: () => { setSettingsTab('voice'); setView('settings'); } },
          ...['Syllabus', 'Structure and calendar', 'Materials and explainer videos', 'Publish and gradebook'].map((label, i) => ({
            id: 'step-' + i, label, hint: 'Studio', icon: <Rocket className="h-4 w-4" />, run: () => goToStep(i + 1),
          })),
          ...courses.map(c => ({id: 'course-' + c.code, label: c.code + ' · ' + c.title, hint: 'Course', run: () => {setView('studio'); selectCourse(c.code);}})),
        ]}
      />

      {cloning && <InstructorDialog title={`Clone ${courseCode} for another term`} action="Create copy" onCancel={() => setCloning(false)}
        hint="Copies your syllabus and lecture materials. Textbook PDFs stay with the original course."
        onSubmit={cloneActiveCourse}>
        <label className="block">New course code<input name="code" required maxLength={12} placeholder="CS502-B" className={fieldCls} /></label>
        <p className="text-xs">Use 2–12 letters, numbers, hyphens or underscores.</p>
      </InstructorDialog>}
      <DeleteCourseDialog
        open={Boolean(deleteTarget)}
        code={deleteTarget?.code || ''}
        title={deleteTarget?.title || ''}
        onClose={() => setDeleteTarget(null)}
        onConfirm={async () => { if (deleteTarget) await removeCourse(deleteTarget.code); }}
      />
      <DoctorDialog open={doctorOpen} onClose={() => { setDoctorOpen(false); void loadRunners(); }} />
      <ToolchainSetup open={toolchainOpen} onClose={closeToolchain} onChanged={() => void loadRunners()} />
      <UsageDialog open={usageOpen} usage={usage} onClose={() => setUsageOpen(false)} />
      <ModelDialog open={modelOpen} runners={runners} runnerId={runnerId} options={runnerOptions}
        configs={runnerConfigs} onChange={updateRunnerConfig} onRunner={pickRunner} onClose={() => setModelOpen(false)} />

      <div className="pointer-events-none fixed bottom-4 right-4 z-50 flex w-[min(92vw,380px)] flex-col gap-2" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className={cn('animate-fade-up flex items-start gap-2 rounded-2xl px-4 py-3 text-sm shadow-lg ring-1',
            t.err ? 'bg-red-600 text-white ring-red-500' : 'bg-[#151b28] text-[#fdfbf6] ring-white/10 dark:bg-slate-100 dark:text-slate-900')}>
            {t.err ? <CircleAlert className="mt-0.5 h-4 w-4 shrink-0" /> : <CircleCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />}
            <span>{t.msg}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
