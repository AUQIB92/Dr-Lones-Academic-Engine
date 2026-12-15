'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import { FileText, FileUp, Layers, Rocket, Sparkles } from 'lucide-react';
import type {
  CourseDetail, LectureSchedule as LectureScheduleData, PublishPlan, QualityData,
} from '@/lib/api';
import { api } from '@/lib/api';
import { Card, IconTile, PageHead, btnPrimary } from '@/components/ui';
import { StepRail, type StepDef } from '@/components/studio/StepRail';
import { SyllabusStep } from '@/components/studio/SyllabusStep';
import { StructureStep } from '@/components/studio/StructureStep';
import { MaterialsStep, type SelectedLecture } from '@/components/studio/MaterialsStep';
import { PublishStep } from '@/components/studio/PublishStep';
import { JobProgress, useJobRunner } from '@/components/studio/JobProgress';

export interface ExternalJobRequest {
  workflow: string; options?: Record<string, string>; lecture?: string; topic?: string; label: string; nonce: number;
}

/**
 * The guided Studio: ① Syllabus → ② Structure → ③ Materials (research & plan → generate) → ④ Publish.
 * Every AI action runs the repo's own skills internally via the local daemon.
 */
export function StudioFlow({
  detail, quality, publish, runnerId, model, variant, refreshNonce, newCourseNonce, existingCodes, externalJob,
  onToast, onPreview, onRefresh, onCourseCreated, onPublish, onOpenLibrary, onFocusLecture, onOpenInstructor,
}: {
  detail: CourseDetail | null;
  quality: QualityData | null;
  publish: PublishPlan | null;
  runnerId: string;
  model?: string;
  variant?: string;
  refreshNonce: number;
  newCourseNonce: number;
  existingCodes: string[];
  externalJob: ExternalJobRequest | null;
  onToast: (msg: string, err?: boolean) => void;
  onPreview: (lectureId: string) => void;
  onRefresh: () => void;
  onCourseCreated: (code: string) => Promise<void> | void;
  onPublish: (lecture?: string) => void | Promise<void>;
  onOpenLibrary: () => void;
  onFocusLecture: (lectureId: string) => void;
  onOpenInstructor?: () => void;
}) {
  const [step, setStep] = useState(1);
  const [schedule, setSchedule] = useState<LectureScheduleData | null>(null);
  const [scheduleReady, setScheduleReady] = useState(false);
  const [selected, setSelected] = useState<SelectedLecture | null>(null);
  const [hasCv, setHasCv] = useState<boolean | null>(null);
  const defaultPending = useRef(true);
  const lastCourse = useRef('');

  // Load the course's lecture schedule; pick the natural starting step on course change.
  useEffect(() => {
    if (!detail?.code) {
      setSchedule(null); setScheduleReady(false); setSelected(null);
      lastCourse.current = ''; defaultPending.current = true; setStep(1);
      return;
    }
    const code = detail.code;
    if (lastCourse.current !== code) {
      lastCourse.current = code;
      defaultPending.current = true;
      setSelected(null);
      setStep(1);
      setScheduleReady(false);
    }
    let live = true;
    api<LectureScheduleData>(`/api/courses/${encodeURIComponent(code)}/schedule`)
      .then((s) => {
        if (!live) return;
        setSchedule(s);
        setScheduleReady(true);
        if (defaultPending.current) {
          defaultPending.current = false;
          setStep(!detail.hasSyllabus ? 1 : !(s.exists && s.units.length) ? 2 : 3);
        }
      })
      .catch(() => { if (live) { setSchedule(null); setScheduleReady(true); } });
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [detail?.code, detail?.hasSyllabus, refreshNonce]);

  useEffect(() => {
    if (!newCourseNonce) return;
    // "New course" from the sidebar: jump to the syllabus uploader as a fresh draft.
    setStep(1);
    setSelected(null);
    setSchedule(null);
    setScheduleReady(false);
    defaultPending.current = true;
  }, [newCourseNonce]);

  // Ask the instructor for a CV when none is on file (homepage is CV-driven).
  useEffect(() => {
    let live = true;
    api<{ hasProfile: boolean }>('/api/profile')
      .then((p) => { if (live) setHasCv(Boolean(p.hasProfile)); })
      .catch(() => { if (live) setHasCv(null); });
    return () => { live = false; };
  }, [step, refreshNonce]);

  const reloadSchedule = useCallback(async (): Promise<LectureScheduleData | null> => {
    if (!detail?.code) return null;
    try {
      const s = await api<LectureScheduleData>(`/api/courses/${encodeURIComponent(detail.code)}/schedule`);
      setSchedule(s);
      setScheduleReady(true);
      return s;
    } catch { return null; }
  }, [detail?.code]);

  // Sidebar actions (index textbook) run as a workflow job with inline progress.
  const extJob = useJobRunner({
    runnerId, model, variant, courseCode: detail?.code || '',
    onFinished: () => { onRefresh(); void reloadSchedule(); },
  });
  const lastExt = useRef(0);
  useEffect(() => {
    if (!externalJob || externalJob.nonce === lastExt.current) return;
    lastExt.current = externalJob.nonce;
    void extJob.run({
      kind: 'workflow', workflow: externalJob.workflow, options: externalJob.options,
      lecture: externalJob.lecture, topic: externalJob.topic, label: externalJob.label,
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [externalJob?.nonce]);

  const steps: StepDef[] = [
    { id: 1, label: 'Syllabus', hint: 'Upload & parse', icon: <FileText className="h-3.5 w-3.5" />, done: Boolean(detail?.hasSyllabus) },
    { id: 2, label: 'Structure', hint: 'Units → lectures', icon: <Layers className="h-3.5 w-3.5" />, done: Boolean(schedule?.exists && schedule.units.length) },
    { id: 3, label: 'Materials', hint: 'Research, then generate', icon: <Sparkles className="h-3.5 w-3.5" />, done: (detail?.lectures?.length || 0) > 0 },
    { id: 4, label: 'Publish', hint: 'Quality gate & docs/', icon: <Rocket className="h-3.5 w-3.5" />, done: (quality?.overall ?? 0) >= 80 },
  ];

  return (
    <div className="animate-fade-up">
      <PageHead
        eyebrow={detail ? `${detail.code} · Studio` : 'New course · Studio'}
        title={detail ? detail.title : 'Start a fresh course'}
        sub={detail
          ? 'Syllabus → structure → research & plan → materials → publish. Your repo skills run inside the app; nothing leaves this machine.'
          : 'Upload a syllabus for a new course — we create its own workspace folder Courses/<CODE>/ and a clean pipeline. Existing courses are never reused or modified.'}
      />

      <StepRail steps={steps} current={step} onStep={setStep} />

      {hasCv === false && step !== 4 && (
        <div className="mb-4 flex flex-wrap items-center gap-3 rounded-2xl border border-amber-600/20 bg-gradient-to-r from-amber-50/80 to-white/60 px-4 py-3.5 shadow-sm dark:border-amber-400/20 dark:from-amber-500/[0.08] dark:to-transparent">
          <IconTile tone="amber"><FileUp className="h-4 w-4" /></IconTile>
          <div className="min-w-0 flex-1">
            <p className="text-sm font-semibold text-slate-900 dark:text-white">Upload your CV to generate your GitHub Pages homepage</p>
            <p className="text-[12.5px] leading-relaxed text-slate-500 dark:text-slate-400">CV upload now lives in <strong>Settings → Instructor</strong>. Your homepage is built from it — hero, about, experience, education, research and contact — in the same template as your docs site. Course pages list the syllabus unit-wise with every lecture&rsquo;s materials.</p>
          </div>
          <button type="button" onClick={() => (onOpenInstructor ? onOpenInstructor() : setStep(4))} className={btnPrimary}>
            <FileUp className="h-4 w-4 text-amber-300 dark:text-amber-600" /> Open Instructor settings
          </button>
        </div>
      )}

      {extJob.state.running || extJob.state.ok !== null || extJob.state.error ? (
        <JobProgress job={extJob} className="mb-4" />
      ) : null}

      {step === 1 && (
        <SyllabusStep
          detail={detail}
          existingCodes={existingCodes}
          newCourseNonce={newCourseNonce}
          onToast={onToast}
          onRefresh={onRefresh}
          onCreatedCourse={onCourseCreated}
          onNext={() => { setStep(2); onRefresh(); }}
        />
      )}

      {step === 2 && (detail ? (
        <StructureStep
          detail={detail}
          schedule={schedule}
          scheduleReady={scheduleReady}
          runnerId={runnerId}
          model={model}
          variant={variant}
          onToast={onToast}
          onRefresh={onRefresh}
          onReloadSchedule={reloadSchedule}
          onBuildLecture={(l) => { setSelected(l); setStep(3); }}
          onBack={() => setStep(1)}
          onNext={() => setStep(3)}
        />
      ) : (
        <Card className="text-center">
          <p className="text-sm text-slate-500 dark:text-slate-400">Upload a syllabus first — then the units appear here for structuring.</p>
          <button type="button" onClick={() => setStep(1)} className="mt-3 rounded-xl bg-slate-900 px-4 py-2 text-sm font-semibold text-white">Go to Step 1 — Syllabus</button>
        </Card>
      ))}

      {step === 3 && (detail ? (
        <MaterialsStep
          detail={detail}
          schedule={schedule}
          selected={selected}
          onSelect={setSelected}
          runnerId={runnerId}
          model={model}
          variant={variant}
          refreshNonce={refreshNonce}
          onToast={onToast}
          onRefresh={onRefresh}
          onReloadSchedule={reloadSchedule}
          onPreview={onPreview}
          onBack={() => setStep(2)}
          onOpenLibrary={onOpenLibrary}
          onFocusLecture={onFocusLecture}
        />
      ) : (
        <Card className="text-center">
          <p className="text-sm text-slate-500 dark:text-slate-400">Upload a syllabus first, then structure the course — lectures show up here for building.</p>
          <button type="button" onClick={() => setStep(1)} className="mt-3 rounded-xl bg-slate-900 px-4 py-2 text-sm font-semibold text-white">Go to Step 1 — Syllabus</button>
        </Card>
      ))}

      {step === 4 && (detail ? (
        <PublishStep
          courseCode={detail.code}
          detail={detail}
          quality={quality}
          publish={publish}
          runnerId={runnerId}
          model={model}
          variant={variant}
          onRefresh={onRefresh}
          onPublish={onPublish}
          onToast={onToast}
          onOpenInstructor={onOpenInstructor}
        />
      ) : (
        <Card className="text-center">
          <p className="text-sm text-slate-500 dark:text-slate-400">Publish becomes available once a course has materials.</p>
          <button type="button" onClick={() => setStep(1)} className="mt-3 rounded-xl bg-slate-900 px-4 py-2 text-sm font-semibold text-white">Go to Step 1 — Syllabus</button>
        </Card>
      ))}
    </div>
  );
}
