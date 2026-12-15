'use client';
import type { CourseDetail, PublishPlan, QualityData } from '@/lib/api';
import { QualityView } from '@/components/QualityView';
import { JobProgress, useJobRunner } from './JobProgress';
import { FileUp } from 'lucide-react';
import { btnGhost } from '@/components/ui';

/** Step 4 — the existing quality gate, citation grounding and safe student publish. */
export function PublishStep({
  courseCode, detail, quality, publish, runnerId, model, variant, onRefresh, onPublish, onToast, onOpenInstructor,
}: {
  courseCode: string;
  detail: CourseDetail | null;
  quality: QualityData | null;
  publish: PublishPlan | null;
  runnerId: string;
  model?: string;
  variant?: string;
  onRefresh: () => void;
  onPublish: (lecture?: string) => void | Promise<void>;
  onToast: (msg: string, err?: boolean) => void;
  onOpenInstructor?: () => void;
}) {
  const job = useJobRunner({ runnerId, courseCode, model, variant, onFinished: () => onRefresh() });
  return (
    <div className="animate-fade-up space-y-4">
      {onOpenInstructor && (
        <div className="flex flex-wrap items-center gap-3 rounded-2xl bg-white/70 px-4 py-3.5 ring-1 ring-stone-900/[0.075] shadow-[0_1px_2px_rgba(15,23,42,0.035)] backdrop-blur dark:bg-white/[0.035] dark:ring-white/10">
          <span className="grid h-9 w-9 place-items-center rounded-[11px] bg-amber-50 text-amber-700 ring-1 ring-amber-600/15 dark:bg-amber-500/10 dark:text-amber-300 dark:ring-amber-400/20">
            <FileUp className="h-4 w-4" />
          </span>
          <div className="min-w-0 flex-1">
            <p className="text-[13px] font-semibold text-slate-900 dark:text-white">Instructor homepage on GitHub Pages</p>
            <p className="text-[12px] leading-relaxed text-slate-500 dark:text-slate-400">Upload your CV and build the homepage from <strong>Settings → Instructor</strong>. Course materials publish from this step.</p>
          </div>
          <button type="button" onClick={onOpenInstructor} className={btnGhost}>Open Instructor settings</button>
        </div>
      )}
      <JobProgress job={job} />
      <QualityView
        courseCode={courseCode}
        detail={detail}
        quality={quality}
        publish={publish}
        onRescore={onRefresh}
        onAutofix={() => {
          const l = detail?.lectures.find((x) => x.qualityScore != null && x.qualityScore < 80) || detail?.lectures[0];
          if (!l) { onToast('No lectures to auto-fix yet — build materials in step 3 first.', true); return; }
          void job.run({ kind: 'command', command: `/slide-excellence ${courseCode}/${l.id}`, label: `Auto-fix below-80 — ${l.id}` });
        }}
        onPublish={(lectureId) => void onPublish(lectureId)}
        onToast={onToast}
      />
    </div>
  );
}
