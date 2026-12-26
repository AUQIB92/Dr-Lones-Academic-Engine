'use client';
import { useEffect, useMemo, useState } from 'react';
import {
  ArrowLeft, ArrowRight, BookOpen, Check, CircleAlert, CircleCheck, Clapperboard, Code2, Eye, FileText,
  FlaskConical, FolderOpen, LoaderCircle, NotebookText, Presentation, Sparkles, Target, WandSparkles,
} from 'lucide-react';
import type { CourseDetail, Lecture, LectureSchedule as LectureScheduleData } from '@/lib/api';
import { api, desktopBridge } from '@/lib/api';
import { Card, StepIntro, Tag, btnGhost, btnPrimary, cn } from '@/components/ui';
import { RevisionPanel } from './RevisionPanel';
import { SemesterOverview } from './SemesterOverview';
import { JobProgress, useJobRunner } from './JobProgress';

export interface SelectedLecture {
  number: number; slug: string; title: string; subtopics: string; readings: string;
  deliverable: string; builtLectureId: string | null; unit: string;
}

const defaults = {
  level:'Undergraduate', rigor:'Applied', language:'Plain English', minutes:'50', goal:'',
  context:'', support:'Worked example followed by practice', length:'Standard',
  duration:'2-3 min', narration:'', presentation:'Real-world walkthrough', pacing:'Natural',
};
const choices = {
  rigor:['Foundation','Applied','Advanced','Exam challenge'],
  length:['Concise','Standard','In-depth'],
  support:['Step-by-step guidance','Worked example followed by practice','Hints only','Independent practice'],
  presentation:['Real-world walkthrough','Mechanism and moving parts','Numerical worked example','Misconception and correction'],
  pacing:['Slow with prediction pauses','Natural','Brisk recap'],
};
function readPreferences(key:string) {
  const result = {...defaults};
  try {
    const saved = JSON.parse(localStorage.getItem(key) || '{}');
    for (const k of Object.keys(defaults) as (keyof typeof defaults)[]) {
      if (typeof saved?.[k] === 'string') result[k] = saved[k].slice(0,180);
    }
  } catch { /* Start with course defaults when browser storage is unavailable. */ }
  return result;
}

type DeliverableId = 'slides' | 'notes' | 'assignment' | 'lab' | 'coding' | 'gate' | 'video' | 'handout';

interface DeliverableDef {
  id: DeliverableId;
  label: string;
  hint: string;
  icon: React.ComponentType<{ className?: string }>;
  command: (target: string) => string;
}

const DELIVERABLES: DeliverableDef[] = [
  { id: 'slides', label: 'Slides', hint: 'Beamer deck + compiled PDF', icon: Presentation, command: (t) => `/create-lecture ${t}` },
  { id: 'notes', label: 'Lecture Notes', hint: 'Full prose notes from the deck', icon: NotebookText, command: (t) => `/lecture-notes ${t}` },
  { id: 'assignment', label: 'Assignment + Key', hint: 'Student sheet + private answer key 🔒', icon: FileText, command: (t) => `/create-assignment ${t}` },
  { id: 'lab', label: 'Lab Sheet', hint: 'Procedure, observations, viva', icon: FlaskConical, command: (t) => `/lab-manual ${t}` },
  { id: 'coding', label: 'Coding Assignment', hint: 'Autograded programming task', icon: Code2, command: (t) => `/coding-assignment ${t}` },
  { id: 'gate', label: 'Exam Practice', hint: 'Exam-style questions + answers, tailored to the subject', icon: Target, command: (t) => `/competitive-exam-questions ${t}` },
  { id: 'video', label: 'Explainer Video', hint: 'Narrated MP4 with selectable captions', icon: Clapperboard, command: (t) => `/course-explainer-video ${t}` },
  { id: 'handout', label: 'Instructor Handout', hint: 'Complete teaching guide (private)', icon: BookOpen, command: (t) => `/instructor-handout ${t}` },
];

/** Is this deliverable already built for a lecture (from its artifact badges)? */
function isBadgeReady(badges: Lecture['badges'] | undefined, id: DeliverableId): boolean {
  if (!badges) return false;
  switch (id) {
    case 'slides': return !!badges.slides;
    case 'notes': return !!badges.notes;
    case 'assignment': return !!badges.assignment;
    case 'handout': return !!badges.handout;
    case 'lab': return !!badges.lab;
    case 'gate': return !!badges.examPractice;
    case 'video': return !!badges.video;
    default: return false;
  }
}


export function MaterialsStep({
  onOpenVoice, detail, schedule, selected, onSelect, runnerId, model, variant, refreshNonce, onToast, onRefresh, onReloadSchedule, onPreview, onBack, onOpenLibrary, onFocusLecture,
}: {
  detail: CourseDetail;
  schedule: LectureScheduleData | null;
  onOpenVoice?: () => void;
  selected: SelectedLecture | null;
  onSelect: (lecture: SelectedLecture | null) => void;
  runnerId: string;
  model?: string;
  variant?: string;
  refreshNonce: number;
  onToast: (msg: string, err?: boolean) => void;
  onRefresh: () => void;
  onReloadSchedule: () => Promise<LectureScheduleData | null>;
  onPreview: (lectureId: string) => void;
  onBack: () => void;
  onOpenLibrary?: () => void;
  /** Keep the right-hand Previewer synced to the lecture currently being built. */
  onFocusLecture?: (lectureId: string) => void;
}) {
  const job = useJobRunner({ runnerId, courseCode: detail.code, model, variant });
  const [workspace, setWorkspace] = useState('');
  const [isDesktop, setIsDesktop] = useState(false);
  useEffect(() => {
    setIsDesktop(Boolean(desktopBridge()));
    api<{ root: string }>('/api/workspace').then((d) => setWorkspace(d.root || '')).catch(() => {});
  }, []);
  const allLectures: SelectedLecture[] = useMemo(
    () => (schedule?.units || []).flatMap((u) => u.lectures.map((l) => ({ ...l, unit: u.unit }))),
    [schedule],
  );
  const current = allLectures.find((l) => l.number === selected?.number) || allLectures[0] || null;

  useEffect(() => {
    if (current && (!selected || selected.number !== current.number)) onSelect(current);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [current?.number, selected?.number]);

  const pad = current ? String(current.number).padStart(2, '0') : '';
  const target = current ? (current.builtLectureId || `${pad}-${current.slug}`) : '';
  const built = current
    ? (detail.lectures.find((l) => l.id === current.builtLectureId) || detail.lectures.find((l) => l.id === target))
    : undefined;
  const planPath = current ? `syllabi/${detail.code}-plans/${target}.md` : '';

  const [plan, setPlan] = useState<{ loading: boolean; exists: boolean; text: string }>({ loading: false, exists: false, text: '' });
  const [planTick, setPlanTick] = useState(0);

  useEffect(() => {
    if (!current || !planPath) return;
    let live = true;
    setPlan({ loading: true, exists: false, text: '' });
    api<{ text: string }>(`/api/file?path=${encodeURIComponent(planPath)}`)
      .then((d) => { if (live) setPlan({ loading: false, exists: true, text: d.text }); })
      .catch(() => { if (live) setPlan({ loading: false, exists: false, text: '' }); });
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [detail.code, target, planTick, refreshNonce]);

  const [query, setQuery] = useState('');
  const prefKey = 'acadeng-brief-'+detail.code;
  const [prefs,setPrefs] = useState(defaults);
  useEffect(()=>setPrefs(readPreferences(prefKey)),[prefKey]);
  const {duration,narration,presentation,pacing,...written} = prefs;
  const teachingBrief = JSON.stringify(written);
  const control = 'mt-1 block w-full min-w-0 rounded-lg border bg-white p-2 dark:bg-slate-900';
  function selectPreference(key:keyof typeof choices, title:string) {
    return <label className="min-w-0">{title}
      <select className={control} disabled={busy} value={prefs[key]} onChange={e=>setPrefs({...prefs,[key]:e.target.value})}>
        {Array.from(new Set([...choices[key],prefs[key]])).map(v=><option key={v}>{v}</option>)}
      </select>
    </label>;
  }
  function savePreferences() {
    try {localStorage.setItem(prefKey,JSON.stringify(prefs));onToast('Course preferences saved.');}
    catch {onToast('Storage unavailable.',true);}
  }
  const matches = (l: {number: number; title: string; subtopics: string}, unit: string) =>
    [String(l.number).padStart(2, '0'), l.title, l.subtopics, unit].join(' ').toLowerCase().includes(query.trim().toLowerCase());
  const [picked, setPicked] = useState<DeliverableId[]>(['slides', 'notes', 'assignment']);
  const [planFirst, setPlanFirst] = useState(true);
  const [batch, setBatch] = useState<{ i: number; total: number } | null>(null);

  const busy = job.state.running || !!batch;
  const toggle = (id: DeliverableId) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));
  const readyFor = (id: DeliverableId): boolean => isBadgeReady(built?.badges, id);

  // When switching lectures, pre-tick only what is still missing (already
  // built materials stay unchecked so they are not rebuilt by accident), and
  // sync the right-hand preview pane to this lecture.
  useEffect(() => {
    if (!current) return;
    const b = detail.lectures.find((l) => l.id === current.builtLectureId) || detail.lectures.find((l) => l.id === target);
    setPicked((['slides', 'notes', 'assignment'] as DeliverableId[]).filter((id) => !isBadgeReady(b?.badges, id)));
    setBatch(null);
    const focusId = current.builtLectureId || target;
    if (focusId) onFocusLecture?.(focusId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [current?.number, detail.code]);

  const runPlan = async (): Promise<boolean> => {
    if (!current || busy) return false;
    const ok = await job.run({
      kind: 'workflow', workflow: 'lecture-plan', lecture: target, options:{teachingBrief},
      topic: `${current.title} — ${current.subtopics}`.slice(0, 500),
      label: `Research & plan — ${current.title}`,
    });
    if (ok) { setPlanTick((t) => t + 1); onToast('Lecture plan ready — outline, worked examples, misconceptions & citations.'); }
    else onToast('Research & plan did not finish — check the AI runner.', true);
    return ok;
  };

  const build = async () => {
    if (!current || busy) return;
    const chosen = DELIVERABLES.filter((d) => picked.includes(d.id));
    const needPlan = planFirst && !plan.exists;
    const total = chosen.length + (needPlan ? 1 : 0);
    if (total === 0) { onToast('Select at least one material above — click a card or Select all — then press Build lecture pack.', true); return; }
    let i = 0; let failed = false;
    if (needPlan) {
      setBatch({ i: ++i, total });
      const ok = await job.run({
        kind: 'workflow', workflow: 'lecture-plan', lecture: target, options:{teachingBrief},
        topic: `${current.title} — ${current.subtopics}`.slice(0, 500),
        label: `Research & plan (${i}/${total}) — ${current.title}`,
      });
      if (ok) setPlanTick((t) => t + 1); else failed = true;
    }
    for (const d of chosen) {
      if (failed) break;
      setBatch({ i: ++i, total });
      const ok = await job.run({
        ...(d.id === 'video'
          ? {kind: 'workflow' as const, workflow: 'explainer-video', lecture: target, topic: current.title, options: {duration, narration, presentation, pacing, teachingBrief}}
          : {kind: 'command' as const, options:{teachingBrief}, command: d.command(`${detail.code}/${target}`)}),
        label: `${d.label} (${i}/${total}) — ${current.title}`,
      });
      if (!ok) { failed = true; break; }
      // Built — uncheck it immediately so the next build only picks what is left.
      setPicked((p) => p.filter((x) => x !== d.id));
      onRefresh();
      await onReloadSchedule();
    }
    setBatch(null);
    onRefresh();
    await onReloadSchedule();
    if (!failed) onFocusLecture?.(current.builtLectureId || target);
    if (failed) onToast('Build stopped. Check the message below the build button.', true);
    else onToast(`Materials ready for lecture ${current.number} — saved to your workspace. Open Library to preview all materials.`);
  };

  const planSteps = (planFirst && !plan.exists ? 1 : 0) + picked.length;

  return (
    <div className="animate-fade-up space-y-4">
      <StepIntro
        n={3}
        title="Research, plan & build materials"
        sub="Choose a lecture, review its plan, then select the materials you need."
      />

      {schedule?.exists && allLectures.length > 0 && (
        <SemesterOverview key={detail.code} schedule={allLectures} lectures={detail.lectures}
          current={current?.number} disabled={job.state.running || !!batch} onSelect={onSelect} />
      )}

      {!schedule?.exists || allLectures.length === 0 ? (
        <Card className="px-5 py-10 text-center">
          <p className="text-sm text-slate-500 dark:text-slate-400">No lecture schedule yet for {detail.code}. Structure the course into lectures first — that becomes your building checklist here.</p>
          <p className="mx-auto mt-2 max-w-md text-[13px] leading-relaxed text-slate-600 dark:text-slate-400">Structure turns your syllabus into lectures with readings and deliverables — that checklist is what materials build from.</p>
          <button type="button" onClick={onBack} className={cn(btnPrimary, 'mt-4')}><ArrowLeft className="h-4 w-4" /> Go to Step 2 — Structure</button>
        </Card>
      ) : (
        <div className="grid gap-4 lg:grid-cols-[206px_minmax(0,1fr)] xl:grid-cols-[246px_minmax(0,1fr)]">
          {/* Lecture list */}
          <Card className="max-h-[min(68vh,780px)] overflow-auto p-2.5 lg:sticky lg:top-[76px]">
            <p className="px-2 pb-2 pt-1 text-[11px] font-semibold uppercase tracking-[0.11em] text-slate-400">Lectures</p>
            <input type="search" placeholder="Find a lecture…" aria-label="Find a lecture" value={query} onChange={e => setQuery(e.target.value)}
              className="mb-3 w-full rounded-xl border border-slate-400/40 bg-transparent px-3 py-2 text-sm" />
            {!allLectures.some(l => matches(l, l.unit)) && <p role="status" className="p-2 text-sm">No matching lectures.</p>}
            {schedule.units.map((u, ui) => u.lectures.some(l => matches(l,u.unit)) && (
              <div key={ui} className="mb-2">
                <p className="px-2 py-1 text-[12px] font-semibold text-slate-500 dark:text-slate-400">{u.unit}</p>
                <div className="space-y-0.5">
                  {u.lectures.filter(l => matches(l,u.unit)).map((l) => {
                    const active = current?.number === l.number;
                    return (
                      <button key={l.number} title={l.title} disabled={job.state.running || !!batch} type="button" onClick={() => onSelect({ ...l, unit: u.unit })} aria-current={active}
                        className={cn(
                          'flex w-full items-center gap-2 rounded-[13px] px-2.5 py-2 text-left text-[12.5px] transition-all duration-150',
                          active ? 'bg-gradient-to-b from-[#125362] to-[#0b3441] text-white shadow-[0_10px_22px_-14px_rgba(15,23,42,0.8)] dark:bg-none dark:bg-white dark:text-slate-900'
                            : 'text-slate-700 hover:bg-white/80 hover:shadow-sm dark:text-slate-200 dark:hover:bg-white/[0.06]',
                        )}>
                        <span className={cn('w-6 shrink-0 font-mono text-[11px] font-bold', active ? 'text-amber-300 dark:text-amber-600' : 'text-amber-700 dark:text-amber-400')}>
                          {String(l.number).padStart(2, '0')}
                        </span>
                        <span className="min-w-0 flex-1 line-clamp-2 font-medium">{l.title}</span>
                        {l.builtLectureId && <Check className={cn('h-3.5 w-3.5 shrink-0', active ? 'text-emerald-300' : 'text-emerald-600')} aria-label="has materials" />}
                      </button>
                    );
                  })}
                </div>
              </div>
            ))}
          </Card>

          {/* Selected lecture builder */}
          {current && (
            <div className="min-w-0 space-y-4">
              {/* Lecture header */}
              <Card>
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-amber-700 dark:text-amber-400">
                      Lecture {pad} · {current.unit}
                    </p>
                    <h3 className="mt-1 font-serif text-lg font-semibold leading-snug text-slate-900 dark:text-white">{current.title}</h3>
                    {current.subtopics && <p className="mt-1 max-w-2xl text-[13px] leading-relaxed text-slate-500 dark:text-slate-400">{current.subtopics}</p>}
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {current.readings && current.readings !== '—' && <Tag tone="mut"><BookOpen className="h-3 w-3" /> {current.readings}</Tag>}
                      {current.deliverable && current.deliverable !== '—' && <Tag tone="accent">{current.deliverable}</Tag>}
                    </div>
                  </div>
                  {built && (
                    <button type="button" onClick={() => onPreview(built.id)} className={cn(btnGhost, 'shrink-0 text-xs')}>
                      <Eye className="h-3.5 w-3.5" /> Preview materials
                    </button>
                  )}
                </div>
                <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1.5 border-t border-stone-900/[0.07] pt-3 text-[12px] text-slate-400 dark:border-white/[0.07]">
                  <span className="flex min-w-0 flex-1 basis-[240px] items-center gap-1.5">
                    <FolderOpen className="h-3.5 w-3.5 shrink-0" /> <span className="shrink-0 whitespace-nowrap">Saved in</span>
                    <code className="min-w-0 flex-1 truncate font-mono text-[11.5px] text-slate-600 dark:text-slate-300" title={workspace}>{workspace || 'your workspace'}</code>
                  </span>
                  {onOpenLibrary && (
                    <button type="button" onClick={onOpenLibrary} className="font-semibold text-amber-700 underline-offset-2 hover:underline dark:text-amber-400">
                      Open Library — preview all materials →
                    </button>
                  )}
                  {isDesktop && (
                    <button type="button" onClick={() => { desktopBridge()?.revealPath(workspace || undefined).catch(() => onToast('Could not show file in folder', true)); }}
                      className="font-semibold text-slate-500 underline-offset-2 hover:underline dark:text-slate-400">
                      Show in folder
                    </button>
                  )}
                </div>
              </Card>

              <Card>
                <details className="text-sm">
                  <summary className="cursor-pointer font-semibold">Teaching preferences · {prefs.rigor} · {prefs.language} · {prefs.length}</summary>
                  <div className="mt-3 grid gap-3 md:grid-cols-2">
                    {selectPreference('rigor','Problem difficulty')}
                    {selectPreference('support','Learner support')}
                    {selectPreference('length','Written material length')}
                    {([['language','Written language'],['level','Prior knowledge'],['minutes','Class minutes'],['context','Real-world example or setting'],['goal','Learning goal and preferred sources']] as const).map(([key,label])=>
                      <label key={key}>{label}<input className={control} disabled={busy} maxLength={180} placeholder={key==='context'?'e.g. scheduling patients at a clinic':undefined} value={prefs[key]} onChange={e=>setPrefs({...prefs,[key]:e.target.value})}/></label>)}
                  </div>
                  <p className="my-2 text-xs">Slides use simple language at every level. Difficulty changes the problems and reasoning. These settings apply to plans, builds and suggested revisions. Videos share difficulty, support and examples. Set narration and runtime below when you select video.</p>
                  <button type="button" className={btnGhost} onClick={savePreferences}>Save for this course</button>
                  <button type="button" className={btnGhost} disabled={busy} onClick={()=>setPrefs(defaults)}>Reset this session</button>
                </details>
                <RevisionPanel lecture={target} retry={options=>job.run({kind:'workflow',workflow:'retry-scene',lecture:target,options,label:'Rendering corrected Manim scene'})}
                  select={kinds=>{
                    const mapping:Record<string,DeliverableId>={slides:'slides',notes:'notes',assignments:'assignment',exam:'gate',labs:'lab',videos:'video',handouts:'handout'};
                    setPicked(Array.from(new Set(kinds.map(k=>mapping[k]).filter(Boolean))));
                    onToast('Review the selected materials below before rebuilding.');
                  }} teachingBrief={teachingBrief} key={detail.code+target} code={detail.code} runner={runnerId} busy={busy}
                  files={[...(plan.exists?[planPath]:[]),...Object.values(built?.artifacts||{}).flat().filter(f=>/\.(tex|md)$/i.test(f))]}
                  refresh={()=>{setPlanTick(t=>t+1);onRefresh();}}/>
              </Card>
              {/* Research & plan */}
              <Card className="bg-gradient-to-b from-white/95 to-amber-50/30 dark:from-slate-900/85 dark:to-amber-500/[0.04]">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0 flex-1">
                    <p className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.12em] text-amber-700 dark:text-amber-400">
                      <WandSparkles className="h-4 w-4" /> Research &amp; plan first
                    </p>
                    <p className="mt-1 text-[13px] leading-relaxed text-slate-500 dark:text-slate-400">
                      The AI reads your syllabus &amp; indexed textbooks, researches the topic and writes the lecture plan: measurable objectives, a 7–10 beat outline, the smallest worked example, an exam-level escalation, common misconceptions and page-accurate citations.
                    </p>
                  </div>
                  <div className="flex shrink-0 flex-wrap items-center gap-2">
                    {plan.exists
                      ? <Tag tone="ok"><CircleCheck className="h-3 w-3" /> Plan ready</Tag>
                      : <Tag tone="warn">No plan yet</Tag>}
                    {plan.exists && (
                      <button type="button" onClick={() => void runPlan()} disabled={busy} className={cn(btnGhost, 'text-xs')}>
                        <Sparkles className="h-3.5 w-3.5" /> Re-plan
                      </button>
                    )}
                  </div>
                </div>

                {plan.loading && (
                  <p className="mt-3 inline-flex items-center gap-2 text-[13px] text-slate-400"><LoaderCircle className="h-3.5 w-3.5 animate-spin" /> Checking for an existing plan…</p>
                )}

                {!plan.loading && plan.exists && (
                  <div className="mt-3">
                    <p className="font-mono text-[11.5px] text-slate-400">{planPath}</p>
                    <details className="mt-2 rounded-2xl bg-stone-50 ring-1 ring-inset ring-stone-900/10 dark:bg-slate-800/60 dark:ring-slate-700">
                      <summary className="cursor-pointer px-3.5 py-2 text-[13px] font-semibold text-slate-700 dark:text-slate-200">View research plan</summary>
                      <pre className="max-h-72 overflow-auto whitespace-pre-wrap px-3.5 pb-3 text-[12px] leading-relaxed text-slate-600 dark:text-slate-300">{plan.text}</pre>
                    </details>
                  </div>
                )}

                {!plan.loading && !plan.exists && (
                  <div className="mt-3 flex flex-wrap items-center gap-3">
                    <button type="button" onClick={() => void runPlan()} disabled={busy} className={btnPrimary}>
                      <Sparkles className="h-4 w-4 text-amber-400" /> Research &amp; plan this lecture
                    </button>
                    <span className="text-[12.5px] text-slate-600 dark:text-slate-400">Optional — &ldquo;Research &amp; plan first&rdquo; below runs it automatically before generating.</span>
                  </div>
                )}
              </Card>

              {/* Materials to build */}
              <Card>
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-amber-700 dark:text-amber-400">Build the lecture pack</p>
                  <div className="flex items-center gap-2 text-[12px]">
                    <button type="button" disabled={busy} onClick={() => setPicked(DELIVERABLES.map((d) => d.id))} className="font-semibold text-slate-500 underline-offset-2 hover:underline dark:text-slate-400">Select all</button>
                    <span className="text-slate-300">·</span>
                    <button type="button" disabled={busy} onClick={() => setPicked([])} className="font-semibold text-slate-500 underline-offset-2 hover:underline dark:text-slate-400">Clear</button>
                  </div>
                </div>

                <div className="grid gap-2.5 grid-cols-[repeat(auto-fit,minmax(min(100%,225px),1fr))]">
                  {DELIVERABLES.map((d) => {
                    const on = picked.includes(d.id);
                    const ready = readyFor(d.id);
                    const Icon = d.icon;
                    return (
                      <button key={d.id} type="button" disabled={busy} onClick={() => toggle(d.id)} aria-pressed={on}
                        title={ready ? 'Already built — click to select it and rebuild' : 'Click to include this material in the lecture pack'}
                        className={cn(
                          'relative rounded-2xl p-3.5 text-left ring-1 ring-inset transition-all duration-200',
                          on ? 'bg-gradient-to-b from-amber-50 to-white ring-amber-500/50 shadow-[0_12px_28px_-20px_rgba(217,119,6,0.55)] dark:from-amber-500/[0.1] dark:to-transparent dark:ring-amber-400/30'
                            : 'bg-white/70 ring-stone-900/[0.075] hover:-translate-y-0.5 hover:bg-white hover:shadow-[0_16px_34px_-22px_rgba(15,23,42,0.35)] dark:bg-white/[0.03] dark:ring-white/10 dark:hover:bg-white/[0.05]',
                          job.state.running && 'cursor-not-allowed opacity-80',
                        )}>
                        <span className={cn('absolute right-3 top-3 grid h-5 w-5 place-items-center rounded-md ring-1 ring-inset transition',
                          on ? 'bg-gradient-to-b from-[#125362] to-[#0b3441] text-white ring-slate-900 shadow-sm dark:bg-none dark:bg-amber-400 dark:text-slate-950 dark:ring-amber-400' : 'text-transparent ring-stone-300 dark:ring-white/15')}>
                          <Check className="h-3.5 w-3.5" strokeWidth={3} />
                        </span>
                        <span className={cn('inline-flex items-center gap-2 pr-6 font-semibold text-slate-900 dark:text-white', on && 'text-amber-900 dark:text-amber-100')}>
                          <Icon className={cn('h-4.5 w-4.5', on ? 'text-amber-700 dark:text-amber-400' : 'text-slate-400')} /> {d.label}
                        </span>
                        <span className="mt-1 block pr-6 text-[12.5px] leading-snug text-slate-600 dark:text-slate-300">{d.hint}</span>
                        {ready && (
                          <span className="mt-2 inline-flex items-center">
                            <Tag tone="ok"><CircleCheck className="h-3 w-3" /> Ready</Tag>
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>

                {picked.includes('video') && <div className="mt-4 flex flex-wrap items-end justify-between gap-3 rounded-xl bg-teal-50 p-4 dark:bg-teal-950">
                  <div className="w-full text-sm font-semibold">Manim explainer</div>
                  <div className="grid w-full gap-3 text-sm md:grid-cols-2">
                    {selectPreference('presentation','Explanation style')}
                    {selectPreference('pacing','Pacing')}
                    <label>Narration and captions
                      <select disabled={busy} className={control} value={narration} onChange={e=>setPrefs({...prefs,narration:e.target.value})}>
                        <option value="">Use voice settings</option><option value="en">English</option><option value="hi">Hindi</option><option value="hi-en">Hindi + English</option><option value="ur">Urdu</option>
                      </select>
                    </label>
                    <label>Target video length
                      <select disabled={busy} className={control} value={duration} onChange={e=>setPrefs({...prefs,duration:e.target.value})}>
                        <option value="60-90 seconds">60–90 seconds</option><option value="2-3 min">2–3 minutes</option><option value="5 min">5 minutes</option><option value="8-10 min">8–10 minutes</option>
                      </select>
                    </label>
                  </div>
                  <p className="w-full text-xs">Choose a voice that supports your language. Review the example and check captions before sharing.</p>
                  <button type="button" className={btnGhost} onClick={savePreferences}>Save for this course</button>
                  <button type="button" disabled={busy} className={btnGhost} onClick={onOpenVoice}>Voice &amp; video settings</button>
                </div>}
                {picked.some(readyFor) && <p role="status" className="mt-3 text-sm font-semibold text-amber-800 dark:text-amber-200">
                  Rebuilding may replace existing files for {DELIVERABLES.filter(d => picked.includes(d.id) && readyFor(d.id)).map(d => d.label).join(', ')}.
                </p>}
                <label className="mt-4 flex items-start gap-2 rounded-2xl bg-stone-50 px-3.5 py-2.5 text-[13px] ring-1 ring-inset ring-stone-900/10 dark:bg-slate-800/60 dark:ring-slate-700">
                  <input type="checkbox" checked={planFirst || plan.exists} onChange={(e) => setPlanFirst(e.target.checked)} disabled={busy || plan.exists} className="mt-0.5 h-4 w-4 accent-amber-600" />
                  <span>
                    <span className="font-semibold text-slate-800 dark:text-slate-100">{plan.exists ? 'Use saved lecture plan' : 'Research and plan before building'}</span>
                    <span className="block text-[12px] text-slate-600 dark:text-slate-300">
                      {plan.exists ? 'To replace it, regenerate the plan above.' : 'Runs the research & plan step before building — slides follow the plan.'}
                    </span>
                  </span>
                </label>

                {!picked.length && !busy && (
                  <div className="mt-4 flex items-start gap-2 rounded-2xl bg-amber-50/80 px-3.5 py-2.5 text-[12.5px] leading-relaxed text-amber-900 ring-1 ring-inset ring-amber-600/15 dark:bg-amber-500/[0.08] dark:text-amber-200 dark:ring-amber-400/20">
                    <CircleAlert className="mt-0.5 h-4 w-4 shrink-0" />
                    <span>
                      Select at least one material to build. Choose a ready item only if you want to rebuild it.
                    </span>
                  </div>
                )}
                <div className="mt-4 flex flex-wrap items-center gap-3">
                  <button type="button" onClick={() => void build()} disabled={busy || plan.loading || picked.length === 0} className={cn(btnPrimary, 'px-5 py-2.5')}>
                    {job.state.running ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4 text-amber-400" />}
                    {busy
                      ? `Building${batch ? ` — step ${batch.i} of ${batch.total}` : '…'}`
                      : `Build lecture pack${planSteps > 0 ? ` (${planSteps} step${planSteps === 1 ? '' : 's'})` : ''}`}
                  </button>
                  <span className="text-[12.5px] text-slate-600 dark:text-slate-300">
                    {picked.length ? DELIVERABLES.filter(d => picked.includes(d.id)).map(d => d.label).join(' · ') : 'No materials selected'}
                  </span>
                </div>
                <JobProgress job={job} className="mt-4" />
              </Card>
            </div>
          )}
        </div>
      )}

      {schedule?.exists && (
        <div className="flex flex-wrap justify-between gap-2">
          <button type="button" onClick={onBack} className={btnGhost}><ArrowLeft className="h-4 w-4" /> Structure</button>
        </div>
      )}
    </div>
  );
}
