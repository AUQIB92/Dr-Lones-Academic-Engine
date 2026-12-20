'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Award, Briefcase, CircleAlert, CircleCheck, FileText, FileUp, GraduationCap, LoaderCircle, RefreshCcw, Upload, UserRound,
} from 'lucide-react';
import { api, postJson } from '@/lib/api';
import { Card, IconTile, SectionTitle, Tag, btnGhost, btnPrimary, cn } from '@/components/ui';

export interface CvProfile {
  name: string; role: string; affiliation: string; location?: string;
  position?: string; department?: string; domain?: string; website?: string;
  headline?: string; tagline: string; about: string; quote?: string;
  email: string;
  links: Array<{ label: string; href: string }>;
  interests: string[];
  experience: Array<{ period: string; role: string; org: string; location?: string; text: string }>;
  education: Array<{ period: string; degree: string; institution: string; location?: string; text: string }>;
  publications: Array<{ year: string; title: string; venue: string }>;
  awards?: Array<{ year: string; title: string }>;
  cv: { filename: string; url: string; uploadedAt: string } | null;
}

interface HomepageResult {
  ok: boolean; homepageWritten?: boolean; preserved?: boolean; source?: string;
  generated?: string[]; error?: string;
}
interface SaveCvResult {
  ok: boolean; profile: CvProfile; cv: { filename: string; url: string; uploadedAt: string };
  homepage: HomepageResult;
}

const ACCEPT = '.pdf,.docx,.md,.markdown,.txt';
const ALLOWED_EXT = /\.(pdf|docx|md|markdown|txt)$/i;
const MAX_BYTES = 25 * 1024 * 1024;

function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error('Could not read the selected file.'));
    reader.onload = () => {
      const s = String(reader.result || '');
      resolve(s.includes(',') ? s.slice(s.indexOf(',') + 1) : s);
    };
    reader.readAsDataURL(file);
  });
}

/**
 * Publish → Instructor homepage from CV.
 * Upload a CV (PDF / DOCX / MD / TXT) → text is extracted → the daemon parses
 * the profile, copies the CV into docs/CV/ and regenerates docs/index.html
 * using the courseware template (same layout as the portfolio docs/, recoloured).
 */
export function CvPanel({ onToast, onUpdated }: {
  onToast: (msg: string, err?: boolean) => void;
  onUpdated?: () => void;
}) {
  const [profile, setProfile] = useState<CvProfile | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<'' | 'upload' | 'rebuild'>('');
  const [error, setError] = useState('');
  const [homepage, setHomepage] = useState<HomepageResult | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    try {
      const st = await api<{ hasProfile: boolean; profile: CvProfile | null }>('/api/profile');
      setProfile(st.hasProfile ? st.profile : null);
    } catch { setProfile(null); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const upload = useCallback(async (file: File) => {
    setError('');
    setHomepage(null);
    if (!ALLOWED_EXT.test(file.name)) { setError('Unsupported file type — upload a .pdf, .docx, .md or .txt CV.'); return; }
    if (file.size > MAX_BYTES) { setError('CV exceeds the 25 MB limit.'); return; }
    setBusy('upload');
    try {
      const dataBase64 = await fileToBase64(file);
      const parsed = await postJson<{ text: string; filename: string }>('/api/cv/parse', {
        filename: file.name, mime: file.type || '', dataBase64,
      });
      const saved = await postJson<SaveCvResult>('/api/cv', {
        filename: file.name, mime: file.type || '', dataBase64, text: parsed.text,
      });
      setProfile(saved.profile);
      setHomepage(saved.homepage);
      if (saved.homepage?.preserved) {
        onToast('CV parsed ✓ — your existing custom docs/index.html was preserved. Set it aside to use the generated homepage.', true);
      } else if (saved.homepage?.homepageWritten) {
        onToast('CV uploaded ✓ — instructor homepage generated from your CV.', false);
      } else {
        onToast('CV uploaded ✓ — profile saved.', false);
      }
      onUpdated?.();
    } catch (ex) {
      const m = ex instanceof Error ? ex.message : 'Could not upload the CV';
      setError(m);
      onToast(m, true);
    } finally { setBusy(''); }
  }, [onToast, onUpdated]);

  const rebuild = async () => {
    setError(''); setBusy('rebuild');
    try {
      const res = await postJson<HomepageResult>('/api/hub/homepage', {});
      setHomepage(res);
      if (res.preserved) onToast('Existing custom docs/index.html was preserved.', true);
      else onToast('Homepage rebuilt from your CV ✓');
      onUpdated?.();
    } catch (ex) {
      const m = ex instanceof Error ? ex.message : 'Could not rebuild the homepage';
      setError(m); onToast(m, true);
    } finally { setBusy(''); }
  };

  const pick = () => inputRef.current?.click();
  const onDrop = (e: React.DragEvent) => {
    e.preventDefault(); setDragOver(false);
    const f = e.dataTransfer.files?.[0];
    if (f) void upload(f);
  };

  const fileInput = (
    <input
      ref={inputRef} type="file" accept={ACCEPT} className="sr-only"
      onChange={(e) => { const f = e.target.files?.[0]; if (f) void upload(f); e.target.value = ''; }}
    />
  );

  if (loading) return <Card><p className="text-sm text-slate-600 dark:text-slate-400">Checking CV profile…</p></Card>;

  return (
    <Card>
      {fileInput}
      <div className="flex items-start gap-3">
        <IconTile tone="ink"><FileUp className="h-5 w-5" /></IconTile>
        <div className="min-w-0 flex-1">
          <SectionTitle sub="Upload your CV here — your GitHub Pages instructor homepage (hero, about, experience, education, research, awards, contact) is generated from it in the same template as your docs site. Course pages stay unit-wise with every lecture's materials.">
            Homepage on GitHub Pages · CV
          </SectionTitle>
        </div>
        {profile && (
          <Tag tone="ok"><CircleCheck className="mr-1 inline h-3 w-3" /> CV on file</Tag>
        )}
      </div>

      {!profile ? (
        <div className="mt-4">
          <button
            type="button" onClick={pick} disabled={busy === 'upload'}
            onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
            onDragLeave={() => setDragOver(false)}
            onDrop={onDrop}
            className={cn(
              'group flex w-full flex-col items-center justify-center gap-2 rounded-2xl border-2 border-dashed px-5 py-8 text-center transition',
              dragOver
                ? 'border-amber-500 bg-amber-50/70 dark:border-amber-400/70 dark:bg-amber-500/[0.08]'
                : 'border-stone-300/90 bg-white/60 hover:border-amber-500/70 hover:bg-amber-50/40 dark:border-white/15 dark:bg-white/[0.03] dark:hover:border-amber-400/50 dark:hover:bg-amber-500/[0.05]',
              busy === 'upload' && 'pointer-events-none opacity-70',
            )}
          >
            {busy === 'upload' ? <LoaderCircle className="h-6 w-6 animate-spin text-amber-600" /> : <Upload className="h-6 w-6 text-amber-600 transition group-hover:-translate-y-0.5 dark:text-amber-400" />}
            <span className="text-sm font-semibold text-slate-800 dark:text-slate-100">
              {busy === 'upload' ? 'Reading CV and generating your homepage…' : 'Upload your CV to build your GitHub Pages homepage'}
            </span>
            <span className="text-[12px] text-slate-500 dark:text-slate-400">
              Click to choose or drop a file — PDF, DOCX, MD or TXT · up to 25 MB
            </span>
            <span className="mt-1 inline-flex items-center gap-1 rounded-full bg-slate-900 px-3 py-1 text-[11.5px] font-semibold text-white dark:bg-white dark:text-slate-900">
              <FileText className="h-3.5 w-3.5" /> Choose CV file
            </span>
          </button>
          <p className="mt-3 text-[12px] leading-relaxed text-slate-600 dark:text-slate-400">
            The CV is parsed locally on this machine (no AI call) into <code className="font-mono text-[11px]">Courseware/profile.json</code>, a copy is saved under <code className="font-mono text-[11px]">docs/CV/</code> so your homepage links it, and <code className="font-mono text-[11px]">docs/index.html</code> is regenerated from it. A custom hand-written homepage is never overwritten; your existing portfolio repository is not touched.
          </p>
        </div>
      ) : (
        <div className="mt-4 space-y-3">
          <div className="rounded-2xl bg-white/70 p-4 ring-1 ring-inset ring-stone-900/[0.075] dark:bg-white/[0.03] dark:ring-white/10">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="flex items-center gap-2 font-serif text-[1.15rem] font-semibold tracking-tight text-slate-900 dark:text-white">
                  <UserRound className="h-4 w-4 text-amber-600 dark:text-amber-400" /> {profile.name}
                </p>
                <p className="mt-0.5 text-[13px] text-slate-600 dark:text-slate-300">
                  {profile.role}{profile.affiliation ? <> · <span className="font-medium">{profile.affiliation}</span></> : null}
                </p>
                {profile.email && <p className="mt-0.5 font-mono text-[11.5px] text-slate-600 dark:text-slate-400">{profile.email}</p>}
              </div>
              <div className="flex flex-wrap gap-1.5">
                <Tag tone="mut"><Briefcase className="mr-1 inline h-3 w-3" /> {profile.experience.length} roles</Tag>
                <Tag tone="mut"><GraduationCap className="mr-1 inline h-3 w-3" /> {profile.education.length} degrees</Tag>
                <Tag tone="mut"><FileText className="mr-1 inline h-3 w-3" /> {profile.publications.length} papers</Tag>
                {(profile.awards?.length || 0) > 0 && <Tag tone="mut"><Award className="mr-1 inline h-3 w-3" /> {profile.awards!.length} awards</Tag>}
              </div>
            </div>
            {profile.tagline && <p className="mt-2 text-[12.5px] italic text-slate-500 dark:text-slate-400">&ldquo;{profile.tagline}&rdquo;</p>}
            {profile.cv?.filename && (
              <p className="mt-2 text-[11.5px] text-slate-600 dark:text-slate-400">
                <FileText className="mr-1 inline h-3 w-3" /> <code className="font-mono">{profile.cv.filename}</code> → linked from your homepage as <code className="font-mono">{profile.cv.url}</code>
              </p>
            )}
          </div>

          {homepage?.preserved ? (
            <div className="flex items-start gap-2 rounded-xl bg-amber-50 px-3.5 py-2.5 text-[12.5px] leading-relaxed text-amber-900 ring-1 ring-inset ring-amber-600/15 dark:bg-amber-500/[0.08] dark:text-amber-200 dark:ring-amber-400/20">
              <CircleAlert className="mt-0.5 h-4 w-4 shrink-0" />
              <span>Your existing custom <code className="font-mono text-[11px]">docs/index.html</code> was preserved. Remove or rename it if you want the CV-generated homepage instead.</span>
            </div>
          ) : (
            <div className="flex items-start gap-2 rounded-xl bg-emerald-50/80 px-3.5 py-2.5 text-[12.5px] text-emerald-900 ring-1 ring-inset ring-emerald-600/15 dark:bg-emerald-500/[0.08] dark:text-emerald-200 dark:ring-emerald-400/20">
              <CircleCheck className="mt-0.5 h-4 w-4 shrink-0" />
              <span>Your instructor homepage is generated from this CV (<code className="font-mono text-[11px]">docs/index.html</code>). Course pages list the syllabus unit-wise and every lecture&rsquo;s materials.</span>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-2">
            <button type="button" onClick={pick} disabled={busy !== ''} className={btnGhost}>
              {busy === 'upload' ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Upload className="h-4 w-4" />}
              {busy === 'upload' ? 'Uploading CV…' : 'Replace CV'}
            </button>
            <button type="button" onClick={() => void rebuild()} disabled={busy !== ''} className={btnGhost}>
              {busy === 'rebuild' ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <RefreshCcw className="h-4 w-4" />}
              Rebuild homepage
            </button>
            <span className="text-[11.5px] text-slate-600 dark:text-slate-400">Edit name, position, domain &amp; email above · publish <code className="font-mono text-[11px]">docs/</code> in Settings → GitHub Pages.</span>
          </div>
        </div>
      )}

      {error && (
        <div className="mt-3 flex items-start gap-2 rounded-xl bg-red-50 px-3.5 py-2.5 text-[12.5px] text-red-700 ring-1 ring-inset ring-red-600/15 dark:bg-red-950/40 dark:text-red-300">
          <CircleAlert className="mt-0.5 h-4 w-4 shrink-0" /> <span>{error}</span>
        </div>
      )}
    </Card>
  );
}
