'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import { FileText, Layers, Rocket, Sparkles } from 'lucide-react';
import type {
  CourseDetail, LectureSchedule as LectureScheduleData, PublishPlan, QualityData,
} from '@/lib/api';
import { api } from '@/lib/api';
import { Card, PageHead } from '@/components/ui';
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
  jump, onOpenVoice, detail, quality, publish, runnerId, model, variant, refreshNonce, newCourseNonce, existingCodes, externalJob,
  onToast, onPreview, onRefresh, onCourseCreated, onPublish, onOpenLibrary, onFocusLecture, onOpenInstructor,
}: {
  jump?: { step: number } | null;
  onOpenVoice?: () => void;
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
  const [materialsVisited, setMaterialsVisited] = useState(false);
  useEffect(() => { if (step === 3) setMaterialsVisited(true); }, [step]);
  const [schedule, setSchedule] = useState<LectureScheduleData | null>(null);
  const [scheduleReady, setScheduleReady] = useState(false);
  const [selected, setSelected] = useState<SelectedLecture | null>(null);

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

  useEffect(() => {
    if (jump) { defaultPending.current = false; setStep(jump.step); }
  }, [jump]);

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
    { id: 3, label: 'Materials', hint: 'Plan & build', icon: <Sparkles className="h-3.5 w-3.5" />, done: Boolean(schedule?.units.length && schedule.units.every(u => u.lectures.every(l => detail?.lectures.some(x => x.id === l.builtLectureId && x.badges.slides && x.badges.notes)))) },
    { id: 4, label: 'Publish', hint: 'Review & export', icon: <Rocket className="h-3.5 w-3.5" />, done: false },
  ];

  return (
    <div className="animate-fade-up">
      <PageHead
        eyebrow={detail ? `${detail.code} · Studio` : 'New course · Studio'}
        title={detail ? detail.title : 'Start a fresh course'}
        sub={detail
          ? 'Choose a step to edit your course, prepare a lecture or review files for students.'
          : 'Upload a syllabus or paste its text. Review the course details before saving.'}
      />

      <StepRail steps={steps} current={step} onStep={id => { defaultPending.current = false; setStep(id); window.scrollTo(0, 0); }} />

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

      {(step === 3 || (materialsVisited && detail)) && <div hidden={step !== 3}>{detail ? (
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
          onOpenVoice={onOpenVoice}
          onFocusLecture={onFocusLecture}
        />
      ) : (
        <Card className="text-center">
          <p className="text-sm text-slate-500 dark:text-slate-400">Upload a syllabus first, then structure the course — lectures show up here for building.</p>
          <button type="button" onClick={() => setStep(1)} className="mt-3 rounded-xl bg-slate-900 px-4 py-2 text-sm font-semibold text-white">Go to Step 1 — Syllabus</button>
        </Card>
      )}</div>}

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
