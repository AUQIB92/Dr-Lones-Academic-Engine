/* Typed client for the local daemon, reached through the Next.js /api proxy
   (the session token is injected server-side — see app/api/[...path]). */

/** Bridge injected by the desktop shell's preload (absent in a plain browser). */
export interface AcademicDesktop {
  isDesktop: true;
  platform: string;
  chooseWorkspace: () => Promise<string | null>;
  createWorkspace: () => Promise<string | null>;
  revealPath: (p?: string) => Promise<string>;
  workspace: () => Promise<string | null>;
  openExternal: (url: string) => Promise<boolean>;
  onMenuAction: (cb: (action: string) => void) => () => void;
}
declare global {
  interface Window { academicDesktop?: AcademicDesktop }
}
export const desktopBridge = (): AcademicDesktop | undefined =>
  typeof window !== 'undefined' ? window.academicDesktop : undefined;

export interface CourseSummary { code: string; title: string; hasSyllabus: boolean; hasSources: boolean }
export interface LocalLicenseInfo {
  freeCourses: number; extraCourses: number; unlimitedCourses: boolean; discountCode: string; discountCodeApplied: boolean;
  limit: number | null; count: number; remaining: number | null; canCreateCourse: boolean; updatedAt?: string | null;
}
export interface Lecture {
  id: string; number: string; slug: string; title: string;
  artifacts: Record<string, string[]>;
  badges: Record<string, boolean>;
  qualityScore?: number | null;
}
export interface SyllabusRow { label: string; topic: string; rest: string[] }
export interface SyllabusSection { heading: string; level: number; rows: SyllabusRow[] }
export interface CourseDetail {
  code: string; title: string; hasSyllabus: boolean;
  syllabus: { title: string; sections: SyllabusSection[]; rows: SyllabusRow[] } | null;
  lectures: Lecture[];
  sources: Record<string, string[]>;
}
export interface QualityReport { file: string; path: string; score: number | null; dimension: string; pass: boolean | null; mtime: string | null }
export interface QualityData {
  courseCode: string; lecture: string | null; overall: number | null; pass: boolean | null; gate: number;
  dimensions: Record<string, { score: number; file: string; pass: boolean }>;
  belowGate: QualityReport[]; currentReports: QualityReport[]; reports: QualityReport[];
}
export interface Workflow { id: string; label: string; skill: string; mode: string }
export interface RunnerInfo { id: string; label: string; binary: string; installed: boolean; version?: string | null; remediation?: string | null }
export interface PublishPlan { review: { blockers: QualityReport[]; unscored: string[] }; code: string; lecture?: { id: string; number: string; title: string } | null; planned: { src: string; dest: string }[]; privateFiles: { path: string; reason: string }[]; copied?: { src: string; dest: string }[] }
export interface Citation { kind: string; citation: string; source: string; line: number }
export interface SkillInfo { name: string; description: string; argumentHint: string; workflow: string }
export interface UsageTokens {
  inputTokens: number; outputTokens: number; reasoningTokens: number;
  cacheReadTokens: number; cacheWriteTokens: number; totalTokens: number;
}
export interface UsageTotals extends UsageTokens { jobs: number; costUsd: number }
export interface UsageEntry {
  id: string; at: string; courseCode: string; workflow: string; runner: string;
  model?: string; variant?: string;
  label: string; status: string; tokens: UsageTokens; costUsd: number;
}
export interface RunnerModelOption { value: string; label: string }
export interface RunnerOptionSpec {
  label: string; modelLabel: string; variantLabel: string;
  models: RunnerModelOption[]; variants: RunnerModelOption[];
}
export interface RunnerOptionsResponse { runners: Record<string, RunnerOptionSpec> }
/** Per-runner model + variant/effort choice (empty string = CLI default). */
export interface ModelChoice { model: string; variant: string }
export interface UsageReport {
  updatedAt: string | null; total: UsageTotals;
  byCourse: Record<string, UsageTotals>; byRunner: Record<string, UsageTotals>;
  entries: UsageEntry[];
}
/** Per-job usage summary emitted by the runner (tokens + cost). */
export interface JobUsage extends UsageTokens { costUsd: number; requests?: number }
export interface ProgressStage { status: string; score: number | null; note: string }
export interface ProgressWeek { week: string; deck: string; stages: Record<string, ProgressStage> }
export interface CourseProgress {
  exists: boolean; source: string; path: string; course: string; labMode: string; weeks: ProgressWeek[];
}
export interface LibraryItem {
  key: string; kind: string; flavor: string; label: string;
  lectureId: string | null; lectureNumber: string | null; lectureTitle: string | null;
  rel: string; sourceRel: string | null;
  preview: 'pdf' | 'video' | 'image' | 'text';
  size: number; mtime: string;
  visibility: 'student' | 'private';
  reason: string;
}
export interface CourseLibrary {
  code: string; workspace: string;
  items: LibraryItem[];
  counts: { total: number; byKind: Record<string, number> };
  lectures: Array<{ id: string; number: string; title: string }>;
}
/** A workflow job queued from another view (Plan/Publish/sidebar) to run in the terminal console. */
export interface TerminalJobRequest {
  workflow: string; options?: Record<string, string>; lecture?: string; label: string; nonce: number;
}
/** A skill command prefilled into the terminal input (not auto-run). */
export interface TerminalPrefill { text: string; nonce: number }
export interface ScheduledLecture {
  number: number; title: string; subtopics: string; readings: string; deliverable: string;
  slug: string; builtLectureId: string | null;
}
export interface ScheduleUnit { unit: string; lecturesExpected: number | null; lectures: ScheduledLecture[] }
export interface LectureSchedule {
  exists: boolean; code: string; path: string; generatedAt: string | null;
  units: ScheduleUnit[]; notes: string[]; total: number; built: number;
}
export interface SyllabusDraftOpts {
  allocation: Array<{ unit: string; lectures: number }>;
  perWeek: string; weeks: string; textbook: string; examAlignment: string;
}
export interface JobEvent { type: string; stage?: string; text?: string; message?: string; raw?: string; code?: number; cancelled?: boolean; jobId?: string }
export interface ToolInstallPlan {
  id: string; label: string; note: string;
  required: boolean; runner: boolean;
  installable: boolean; requiresAdmin: boolean;
  preview: string | null; reason: string | null;
}
export interface DoctorBinary {
  id: string; label: string; installed: boolean; version: string | null; remediation: string | null;
  install?: ToolInstallPlan | null;
}
export interface GithubStatus {
  connected: boolean;
  owner?: string; repo?: string; branch?: string; hasToken?: boolean;
  pagesPath?: string;
  suggestedRepo?: string; workspaceName?: string;
  login?: string | null; defaultBranch?: string | null;
  repoUrl?: string; pagesUrl?: string; pagesConfigured?: boolean;
  cli?: { available: boolean; login: string | null };
  connectedAt?: string | null; lastPublishedAt?: string | null; lastCommit?: string | null; lastFiles?: number | null;
}
export interface GithubPublishResult {
  ok: boolean; owner: string; repo: string; branch: string; pagesPath?: string; commit: string;
  files: number; bytes: number; skipped?: string[]; pagesUrl: string; pagesConfigured: boolean;
  pagesWarning: string | null; repoUrl: string; publishedAt: string;
}
export interface ToolPlanResponse { platform: string; tools: ToolInstallPlan[] }
export interface DoctorData {
  platform?: string;
  binaries: DoctorBinary[];
  repo: { root: string; isGitRepo: boolean; validateSetupScript: boolean; preCommitHook: boolean; qualityScoreScript: boolean; directories: Record<string, boolean>; healthy: boolean; remediation?: string };
}

export async function api<T = any>(path: string, opts: RequestInit = {}): Promise<T> {
  const res = await fetch(path, {
    ...opts,
    headers: { 'Content-Type': 'application/json', ...(opts.headers || {}) },
  });
  const data = (await res.json().catch(() => ({}))) as any;
  if (!res.ok) throw new Error(data.error || `${res.status} ${res.statusText}`);
  return data as T;
}

export const postJson = <T = any>(path: string, body: unknown) =>
  api<T>(path, { method: 'POST', body: JSON.stringify(body ?? {}) });

export function fmtBytes(n: number) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}
