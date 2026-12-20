'use client';
import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AtSign, Briefcase, Building2, CheckCircle2, Globe, GraduationCap, LoaderCircle, MapPin,
  Save, Sparkles, UserRound, BookOpenText,
} from 'lucide-react';
import { api } from '@/lib/api';
import { Card, Field, SectionTitle, Tag, btnGhost, btnPrimary, fieldCls, Skeleton, cn } from '@/components/ui';
import { CvPanel } from '@/components/studio/CvPanel';

interface Instructor {
  name: string; position: string; department: string; affiliation: string;
  domain: string; email: string; location: string; website: string;
}
const EMPTY: Instructor = {
  name: '', position: '', department: '', affiliation: '', domain: '', email: '', location: '', website: '',
};

const FIELD_META: Array<{ key: keyof Instructor; label: string; placeholder: string; hint?: string; type?: string; wide?: boolean }> = [
  { key: 'name', label: 'Full name', placeholder: 'Dr. Auqib Hamid Lone', hint: 'Appears as the author on every generated slide deck, note set, assignment and lab.', wide: true },
  { key: 'position', label: 'Position / designation', placeholder: 'Assistant Professor', hint: 'Shown on title pages and the courseware homepage.' },
  { key: 'department', label: 'Department', placeholder: 'Computer Science & Engineering' },
  { key: 'affiliation', label: 'Institution / university', placeholder: 'GCET Kashmir', wide: true },
  { key: 'domain', label: 'Domain / specialisation', placeholder: 'Blockchain, Applied Cryptography & Computer Science', hint: 'Guides terminology, examples and exam framing in generated materials.', wide: true },
  { key: 'email', label: 'Email', placeholder: 'you@university.edu', type: 'email' },
  { key: 'location', label: 'Location', placeholder: 'Ganderbal, Kashmir, India' },
  { key: 'website', label: 'Website (optional)', placeholder: 'https://your-site.edu', type: 'url', wide: true },
];

function initials(name: string) {
  const parts = String(name || '').trim().replace(/^(dr|prof|mr|mrs|ms)\.?\s+/i, '').split(/\s+/).filter(Boolean);
  return (parts[0]?.[0] || 'I').toUpperCase() + (parts[1]?.[0] || '').toUpperCase();
}

export default function InstructorProfile({ onToast, onChanged }: {
  onToast?: (msg: string, err?: boolean) => void;
  onChanged?: () => void;
}) {
  const [form, setForm] = useState<Instructor>(EMPTY);
  const [saved, setSaved] = useState<Instructor>(EMPTY);
  const [hasProfile, setHasProfile] = useState(false);
  const [hasCv, setHasCv] = useState(false);
  const [applyExisting, setApplyExisting] = useState(true);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');

  const load = useCallback(async () => {
    try {
      const d = await api<any>('/api/profile');
      const inst: Instructor = { ...EMPTY, ...(d.instructor || {}) };
      setForm(inst); setSaved(inst);
      setHasProfile(Boolean(d.hasProfile));
      setHasCv(Boolean(d.profile?.cv?.filename));
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Could not load instructor details');
    } finally { setLoading(false); }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const dirty = useMemo(() => JSON.stringify(form) !== JSON.stringify(saved), [form, saved]);
  const set = (key: keyof Instructor, value: string) => setForm((f) => ({ ...f, [key]: value }));

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(''); setMsg('');
    if (!form.name.trim()) { setErr('Add your full name — it appears as the author on generated materials.'); return; }
    setSaving(true);
    try {
      const d = await api<any>('/api/profile', {
        method: 'PUT',
        body: JSON.stringify({ ...form, applyExisting }),
      });
      const inst: Instructor = { ...EMPTY, ...(d.instructor || form) };
      setForm(inst); setSaved(inst);
      setHasProfile(true);
      const bits = ['Instructor details saved'];
      if (d.materials?.updated) bits.push(`updated author metadata in ${d.materials.updated} existing material source${d.materials.updated === 1 ? '' : 's'}`);
      if (d.homepage?.preserved) bits.push('custom homepage preserved');
      else if (d.homepage?.homepageWritten) bits.push('courseware homepage rebuilt');
      const summary = bits.join(' · ') + '. New slides and materials will use these details automatically.';
      setMsg(summary);
      onToast?.(summary, false);
      onChanged?.();
    } catch (ex) {
      const m = ex instanceof Error ? ex.message : 'Could not save instructor details';
      setErr(m); onToast?.(m, true);
    } finally { setSaving(false); }
  };

  if (loading) return <div className="space-y-4"><Skeleton className="h-24" /><Skeleton className="h-96" /></div>;

  const previewName = form.name.trim() || 'Your name';
  const subtitle = [form.position, form.department].filter((x) => x.trim()).join(' · ');
  const previewLines = [
    form.affiliation && { icon: Building2, text: form.affiliation },
    form.domain && { icon: BookOpenText, text: form.domain },
    form.email && { icon: AtSign, text: form.email },
    form.location && { icon: MapPin, text: form.location },
    form.website && { icon: Globe, text: form.website.replace(/^https?:\/\//, '') },
  ].filter(Boolean) as Array<{ icon: any; text: string }>;

  return (
    <div className="animate-fade-up space-y-4">
      <header className="flex flex-wrap items-center gap-3">
        <div className="grid h-10 w-10 place-items-center rounded-[12px] bg-gradient-to-br from-[#125362] via-[#0d3c4b] to-[#082a35] text-amber-200/90 shadow-[inset_0_1px_0_rgba(255,255,255,0.15)] ring-1 ring-white/10 dark:bg-slate-100 dark:text-slate-900">
          <UserRound className="h-5 w-5" />
        </div>
        <div className="leading-tight">
          <h1 className="font-serif text-xl font-semibold tracking-[-0.01em]">Instructor details</h1>
          <p className="text-[13px] text-slate-500 dark:text-slate-400">Your identity on every slide deck, note set, assignment, lab, exam practice set and courseware page.</p>
        </div>
        <div className="ml-auto flex flex-wrap items-center gap-1.5">
          {hasCv && <Tag tone="ok"><CheckCircle2 className="h-3 w-3" /> CV on file</Tag>}
          {!hasProfile && <Tag tone="warn">not set yet</Tag>}
          {dirty && <Tag tone="accent">unsaved changes</Tag>}
        </div>
      </header>

      {msg && <p className="rounded-2xl bg-emerald-50 px-4 py-3 text-sm text-emerald-800 ring-1 ring-inset ring-emerald-600/20 dark:bg-emerald-950/60 dark:text-emerald-200 dark:ring-emerald-400/20">{msg}</p>}
      {err && <p className="rounded-2xl bg-red-50 px-4 py-3 text-sm text-red-700 ring-1 ring-inset ring-red-600/20 dark:bg-red-950/60 dark:text-red-200 dark:ring-red-400/20">{err}</p>}

      <CvPanel
        onToast={(m, isErr) => {
          onToast?.(m, isErr);
          if (!isErr) { void load(); onChanged?.(); }
        }}
        onUpdated={() => { void load(); onChanged?.(); }}
      />

      <div className="grid gap-4 2xl:grid-cols-[minmax(0,1fr)_320px]">
        <Card>
          <SectionTitle sub="Saved locally to Courseware/profile.json in your workspace. Nothing leaves this machine.">Your details</SectionTitle>
          <form onSubmit={save} className="mt-4 space-y-4">
            <div className="grid gap-3.5 sm:grid-cols-2">
              {FIELD_META.map((f) => (
                <div key={f.key} className={cn(f.wide && 'sm:col-span-2')}>
                  <label className="block text-[11px] font-semibold uppercase tracking-[0.09em] text-slate-500 dark:text-slate-400">
                    {f.label}
                    <input
                      type={f.type || 'text'}
                      value={form[f.key]}
                      onChange={(e) => set(f.key, e.target.value)}
                      placeholder={f.placeholder}
                      autoComplete="off"
                      spellCheck={f.key !== 'email' && f.key !== 'website'}
                      className={cn(fieldCls, 'mt-1.5')}
                    />
                  </label>
                  {f.hint && <p className="mt-1.5 text-[11.5px] leading-relaxed text-slate-600 dark:text-slate-400">{f.hint}</p>}
                </div>
              ))}
            </div>

            <label className="flex cursor-pointer items-start gap-2.5 rounded-2xl bg-amber-50/60 p-3.5 text-[12.5px] leading-relaxed text-amber-950 ring-1 ring-inset ring-amber-600/15 transition hover:bg-amber-50 dark:bg-amber-500/[0.06] dark:text-amber-100 dark:ring-amber-400/15 dark:hover:bg-amber-500/[0.09]">
              <input type="checkbox" checked={applyExisting} onChange={(e) => setApplyExisting(e.target.checked)} className="mt-0.5 h-4 w-4 accent-amber-700" />
              <span>
                <strong className="font-semibold">Also refresh existing generated materials</strong>
                <span className="block text-[11.5px] text-amber-800/80 dark:text-amber-200/75">
                  Updates <code className="font-mono text-[11px]">\author</code> / <code className="font-mono text-[11px]">\institute</code> in existing <code className="font-mono text-[11px]">Slides/</code>, <code className="font-mono text-[11px]">Notes/</code>, <code className="font-mono text-[11px]">Assignments/</code>, <code className="font-mono text-[11px]">Labs/</code>, exam sets and handouts. Recompile a lecture to refresh its PDF.
                </span>
              </span>
            </label>

            <div className="flex flex-wrap items-center gap-2 pt-1">
              <button type="submit" disabled={saving} className={btnPrimary}>
                {saving ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
                {saving ? 'Saving…' : 'Save instructor details'}
              </button>
              <button type="button" disabled={saving || !dirty} onClick={() => { setForm(saved); setErr(''); setMsg(''); }} className={btnGhost}>
                Reset changes
              </button>
              <span className="ml-auto inline-flex items-center gap-1.5 text-[11.5px] text-slate-600 dark:text-slate-400">
                <Sparkles className="h-3.5 w-3.5 text-amber-600 dark:text-amber-400" />
                Applied automatically to every new generation job
              </span>
            </div>
          </form>
        </Card>

        <div className="space-y-4">
          <Card className="overflow-hidden">
            <div className="flex items-center gap-2 text-[10px] font-semibold uppercase tracking-[0.13em] text-slate-600 dark:text-slate-400">
              <GraduationCap className="h-3.5 w-3.5 text-amber-600 dark:text-amber-400" /> Title-page preview
            </div>
            <div className="mt-4 text-center">
              <span className="mx-auto grid h-16 w-16 place-items-center rounded-full bg-gradient-to-br from-[#125362] via-[#0d3c4b] to-[#082a35] font-serif text-lg font-bold text-amber-100 shadow-[inset_0_1px_0_rgba(255,255,255,0.16),0_10px_22px_-14px_rgba(15,23,42,0.7)] ring-1 ring-white/10">
                {initials(previewName)}
              </span>
              <div className="mt-3 font-serif text-[1.15rem] font-semibold leading-tight tracking-[-0.015em] text-slate-900 dark:text-white">{previewName}</div>
              {subtitle && <div className="mt-1 text-[12.5px] font-medium text-slate-600 dark:text-slate-300">{subtitle}</div>}
              {form.affiliation && <div className="mt-0.5 text-[12px] text-slate-500 dark:text-slate-400">{form.affiliation}</div>}
            </div>
            {previewLines.length > 0 && (
              <ul className="mt-4 space-y-1.5 border-t border-stone-900/[0.07] pt-3.5 text-[12px] text-slate-500 dark:border-white/10 dark:text-slate-400">
                {previewLines.map(({ icon: Icon, text }) => (
                  <li key={text} className="flex items-start gap-2">
                    <Icon className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600/90 dark:text-amber-400/90" />
                    <span className="break-words">{text}</span>
                  </li>
                ))}
              </ul>
            )}
            <p className="mt-4 rounded-xl bg-slate-50 px-3 py-2 text-[11.5px] leading-relaxed text-slate-500 ring-1 ring-inset ring-stone-900/[0.06] dark:bg-white/[0.03] dark:text-slate-400 dark:ring-white/10">
              Generated decks use <code className="font-mono text-[11px]">\author</code> with your name and <code className="font-mono text-[11px]">\institute</code> with position, department and institution. Notes, assignments and labs carry the same identity block.
            </p>
          </Card>
          <Card>
            <div className="flex items-start gap-2.5 text-[12.5px] leading-relaxed text-slate-500 dark:text-slate-400">
              <Briefcase className="mt-0.5 h-4 w-4 shrink-0 text-amber-600 dark:text-amber-400" />
              <p>
                Upload your CV above to populate your experience, education, publications and awards for the GitHub Pages homepage. The details on this form always take precedence for material author metadata; publishing <code className="font-mono text-[11px]">docs/</code> is in Settings → GitHub Pages.
              </p>
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}
