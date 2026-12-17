'use client';
import { useCallback, useEffect, useState } from 'react';
import {
  BookOpen, CreditCard, Gauge, KeyRound, LoaderCircle, Plus, Rocket, ScrollText,
  Trash2, Upload, Users, WandSparkles, GraduationCap, CircleCheck, Circle, HardDrive,
} from 'lucide-react';
import { api, fmtBytes } from '@/lib/api';
import { Card, Empty, Field, SectionTitle, Tag, fieldCls, btnPrimary, btnGhost, btnSmall, Skeleton, cn } from '@/components/ui';

type Tab = 'courses' | 'members' | 'billing' | 'keys' | 'audit';

async function fileToBase64(f: File): Promise<string> {
  const buf = new Uint8Array(await f.arrayBuffer());
  let binary = '';
  const chunk = 0x8000;
  for (let i = 0; i < buf.length; i += chunk) binary += String.fromCharCode(...buf.subarray(i, i + chunk));
  return btoa(binary);
}

export default function WorkspaceConsole({ onGenerate, onLicenseChanged }: { onGenerate?: () => void; onLicenseChanged?: () => void }) {
  const [me, setMe] = useState<any>(null);
  const [ws, setWs] = useState<any>(null);
  const [tab, setTab] = useState<Tab>('courses');
  const [loading, setLoading] = useState(true);
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');
  const [course, setCourse] = useState<any>(null);
  const [courseForm, setCourseForm] = useState({ code: '', title: '', level: 'Undergraduate' });
  const [itemForm, setItemForm] = useState({ title: '', kind: 'lecture', week: '1' });
  const [keyName, setKeyName] = useState('Research pipeline');
  const [newKey, setNewKey] = useState('');
  const [audit, setAudit] = useState<any[]>([]);
  const [uploading, setUploading] = useState(false);
  const [showManual, setShowManual] = useState(false);
  const [sylDragging, setSylDragging] = useState(false);
  const [sylBusy, setSylBusy] = useState(false);
  const [sylUpload, setSylUpload] = useState<{ filename: string; mime: string; dataBase64: string } | null>(null);
  const [sylPreview, setSylPreview] = useState<any>(null);
  const [sylForm, setSylForm] = useState({ code: '', title: '', level: 'Undergraduate', useAi: false, totalWeeks: '' });
  const [discountInput, setDiscountInput] = useState('');
  const [redeeming, setRedeeming] = useState(false);

  const flash = (m: string) => { setMsg(m); setErr(''); };
  const fail = (e: unknown) => { setErr(e instanceof Error ? e.message : 'Something went wrong'); setMsg(''); };

  const loadWs = useCallback(async (slug?: string) => {
    const meData = await api<any>('/api/v1/auth/me').catch(() => null);
    if (!meData) { setMe(null); return; }
    setMe(meData);
    const active = slug || meData.activeWorkspace;
    if (active) {
      const d = await api<any>(`/api/v1/workspaces/${encodeURIComponent(active)}`);
      setWs(d.workspace);
    } else setWs(null);
  }, []);

  useEffect(() => {
    (async () => {
      try {
        await loadWs();
      } catch (e) { fail(e); }
      finally { setLoading(false); }
    })();
  }, [loadWs]);

  useEffect(() => {
    if (tab !== 'audit' || !ws) return;
    api<any>(`/api/v1/workspaces/${encodeURIComponent(ws.slug)}/audit`).then((d) => setAudit(d.events || [])).catch(fail);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, ws?.slug]);

  const switchWs = async (slug: string) => {
    try { await api('/api/v1/workspaces/switch', { method: 'POST', body: JSON.stringify({ slug }) }); setCourse(null); await loadWs(slug); }
    catch (e) { fail(e); }
  };

  const openCourse = async (id: string) => {
    try { const d = await api<any>(`/api/v1/courses/${id}`); setCourse(d.course); }
    catch (e) { fail(e); }
  };

  const onSyllabusFile = async (f: File | null) => {
    if (!f) return;
    if (!/\.(pdf|md|markdown|txt|docx)$/i.test(f.name)) { fail(new Error('Please choose a .pdf, .md, .txt or .docx syllabus file.')); return; }
    if (f.size > 25 * 1024 * 1024) { fail(new Error('Syllabus file is over the 25 MB limit.')); return; }
    setSylBusy(true);
    try {
      const payload = { filename: f.name, mime: f.type || 'application/octet-stream', dataBase64: await fileToBase64(f) };
      const d = await api<any>(`/api/v1/workspaces/${encodeURIComponent(ws.slug)}/syllabus/preview`, { method: 'POST', body: JSON.stringify(payload) });
      setSylUpload(payload);
      setSylPreview(d);
      setSylForm({ code: d.suggestedCode || '', title: d.title || f.name.replace(/\.[^.]+$/, ''), level: 'Undergraduate', useAi: false, totalWeeks: String(Math.max(1, d.unitsCount || 1)) });
      flash(`Parsed ${d.unitsCount} unit(s) with ${d.lecturesCount} lecture(s) from ${f.name}. Check the preview, then create the course.`);
    } catch (ex) { fail(ex); }
    finally { setSylBusy(false); }
  };

  const importSyllabus = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!sylUpload) return;
    setSylBusy(true);
    try {
      const d = await api<any>(`/api/v1/workspaces/${encodeURIComponent(ws.slug)}/syllabus/import`, {
        method: 'POST',
        body: JSON.stringify({ ...sylUpload, code: sylForm.code, title: sylForm.title, level: sylForm.level, useAi: sylForm.useAi, totalWeeks: sylForm.useAi ? Number(sylForm.totalWeeks) || undefined : undefined }),
      });
      flash(`Course ${d.course.code} created from your syllabus: ${d.unitsCount} unit(s), ${d.lecturesCount} lecture(s). Schedule: ${d.scheduleSource === 'ai' ? 'designed by AI' : 'sequential (week per unit)'}${d.scheduleError ? ` — ${d.scheduleError}` : ''}. Now generate everything from the Studio tab.`);
      setSylUpload(null); setSylPreview(null);
      await loadWs(); await openCourse(d.course.id);
    } catch (ex) { fail(ex); }
    finally { setSylBusy(false); }
  };

  const createCourse = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const d = await api<any>(`/api/v1/workspaces/${encodeURIComponent(ws.slug)}/courses`, { method: 'POST', body: JSON.stringify(courseForm) });
      setCourseForm({ code: '', title: '', level: 'Undergraduate' });
      flash(`Course ${d.course.code} created (draft).`);
      await loadWs(); await openCourse(d.course.id);
    } catch (ex) { fail(ex); }
  };

  const addItem = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api(`/api/v1/courses/${course.id}/items`, { method: 'POST', body: JSON.stringify({ ...itemForm, week: Number(itemForm.week) || 1 }) });
      setItemForm({ title: '', kind: 'lecture', week: '1' });
      await openCourse(course.id);
    } catch (ex) { fail(ex); }
  };

  const uploadSource = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0]; e.target.value = '';
    if (!f || !course) return;
    setUploading(true);
    try {
      await api(`/api/v1/courses/${course.id}/sources`, { method: 'POST', body: JSON.stringify({ filename: f.name, mime: f.type || 'application/octet-stream', dataBase64: await fileToBase64(f) }) });
      flash(`Stored locally: ${f.name} (${fmtBytes(f.size)}).`);
      await openCourse(course.id); await loadWs();
    } catch (ex) { fail(ex); }
    finally { setUploading(false); }
  };

  const publish = async () => {
    try { await api(`/api/v1/courses/${course.id}/publish`, { method: 'POST', body: '{}' }); flash(`${course.code} is now published — students can enroll.`); await openCourse(course.id); await loadWs(); }
    catch (e) { fail(e); }
  };

  const [busyGen, setBusyGen] = useState<Record<string, boolean>>({});

  const queueGeneration = async (scope: { workflow?: string; itemId?: string; unitTitle?: string; lectureTitle?: string }, busyKey: string, label: string) => {
    setBusyGen((b) => ({ ...b, [busyKey]: true }));
    try {
      const d = await api<any>('/api/v1/jobs', { method: 'POST', body: JSON.stringify({ courseId: course.id, workflow: scope.workflow || 'build-week', itemId: scope.itemId, unitTitle: scope.unitTitle, lectureTitle: scope.lectureTitle }) });
      const disp = d.dispatch || {};
      flash(`${label} generation queued (${String(d.job.id).slice(0, 8)}…) — ${disp.dispatched ? (disp.dryRun ? 'daemon confirmed (dry-run).' : 'dispatched to your local runner; lectures turn Ready when it finishes.') : 'saved on the server; open Build (Advanced) to execute it with your local CLI.'}`);
      await loadWs();
    } catch (e) { fail(e); }
    finally { setBusyGen((b) => ({ ...b, [busyKey]: false })); }
  };

  const queueJob = async () => queueGeneration({}, 'course', 'Course');

  const buyCourse = async () => {
    try {
      const d = await api<any>('/api/v1/billing/checkout', { method: 'POST', body: JSON.stringify({ workspaceSlug: ws.slug }) });
      if (d.mode === 'stripe' && d.url) { window.location.href = d.url; return; }
      flash(`Course credit added — $${d.coursePriceUsd ?? 10} (local demo mode, set STRIPE_SECRET_KEY for live billing). You can now create course #${d.courseLimit} above.`);
      onLicenseChanged?.();
      await loadWs();
    } catch (e) { fail(e); }
  };

  const redeemDiscount = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!discountInput.trim()) { fail(new Error('Enter a discount code.')); return; }
    setRedeeming(true);
    try {
      const d = await api<any>('/api/v1/billing/redeem', { method: 'POST', body: JSON.stringify({ workspaceSlug: ws.slug, code: discountInput.trim() }) });
      setDiscountInput('');
      onLicenseChanged?.();
      if (d.workspace) setWs(d.workspace);
      else await loadWs();
      flash(d.already
        ? `Discount code ${d.discount?.code || ''} is already active — unlimited course creation is unlocked.`
        : `Discount code applied — unlimited course creation is now unlocked${d.discount?.code ? ` (${d.discount.code})` : ''}. Create as many courses as you need.`);
    } catch (ex) { fail(ex); }
    finally { setRedeeming(false); }
  };

  const createKey = async () => {
    try {
      const d = await api<any>(`/api/v1/workspaces/${encodeURIComponent(ws.slug)}/api-keys`, { method: 'POST', body: JSON.stringify({ name: keyName }) });
      setNewKey(d.apiKey); flash('API key created — copy it now, it is shown only once.');
      await loadWs();
    } catch (e) { fail(e); }
  };

  if (loading) return <div className="space-y-4"><Skeleton className="h-24" /><Skeleton className="h-72" /></div>;
  if (!me) return (
    <Card>
      <SectionTitle sub="The local workspace could not be read. Make sure the local Studio daemon is running (restart the app or run npm start).">Workspace &amp; Billing</SectionTitle>
    </Card>
  );

  const usage = ws?.usage;
  const unlimitedCourses = Boolean(usage?.unlimitedCourses);
  const discountCode = ws?.subscription?.discountCode || '';
  const curriculumGroups: Array<{ unit: any | null; items: any[] }> = [];
  for (const it of course?.items || []) {
    if (it.kind === 'unit' || curriculumGroups.length === 0) curriculumGroups.push({ unit: it.kind === 'unit' ? it : null, items: it.kind === 'unit' ? [] : [it] });
    else curriculumGroups[curriculumGroups.length - 1].items.push(it);
  }
  const allItems: any[] = course?.items || [];
  const courseStats = {
    units: allItems.filter((i: any) => i.kind === 'unit').length,
    lectures: allItems.filter((i: any) => i.kind !== 'unit').length,
    ready: allItems.filter((i: any) => i.kind !== 'unit' && i.status === 'ready').length,
    sources: (course?.sources || []).length,
    published: course?.status === 'published',
  };
  const progressPct = courseStats.lectures ? Math.round((courseStats.ready / courseStats.lectures) * 100) : 0;
  const tabs: Array<{ id: Tab; label: string; icon: React.ReactNode }> = [
    { id: 'courses', label: 'Courses', icon: <BookOpen className="h-4 w-4" /> },
    { id: 'members', label: 'Members', icon: <Users className="h-4 w-4" /> },
    { id: 'billing', label: 'Billing', icon: <CreditCard className="h-4 w-4" /> },
    { id: 'keys', label: 'API keys', icon: <KeyRound className="h-4 w-4" /> },
    { id: 'audit', label: 'Audit log', icon: <ScrollText className="h-4 w-4" /> },
  ];

  return (
    <section className="animate-fade-up">
      <header className="mb-5 flex flex-wrap items-center gap-3">
        <div className="grid h-10 w-10 place-items-center rounded-[12px] bg-[#F6F5F1] shadow-[inset_0_1px_0_rgba(255,255,255,0.8),0_8px_18px_-12px_rgba(8,42,53,0.55)] ring-1 ring-[#0D3C4B]/10"><img src="/brand/logo-mark.png" alt="AcadEng" className="h-8 w-8 object-contain" /></div>
        <div className="leading-tight">
          <h1 className="font-serif text-xl font-semibold">Workspace &amp; Billing</h1>
          <p className="text-[13px] text-slate-500">Local workspace · {me.user.name} · no account or login needed · data stays on this device</p>
        </div>
        <span className="ml-auto inline-flex items-center gap-1.5 rounded-full bg-emerald-50/80 px-3 py-1.5 text-[11.5px] font-semibold text-emerald-800 ring-1 ring-inset ring-emerald-600/15 dark:bg-emerald-500/10 dark:text-emerald-200 dark:ring-emerald-400/20">
          <HardDrive className="h-3.5 w-3.5" /> Local-first · this device only
        </span>
      </header>

      {msg && <p className="mb-3 rounded-2xl bg-emerald-50 px-4 py-3 text-sm text-emerald-800 ring-1 ring-inset ring-emerald-600/20 dark:bg-emerald-950 dark:text-emerald-200">{msg}</p>}
      {err && <p className="mb-3 rounded-2xl bg-red-50 px-4 py-3 text-sm text-red-700 ring-1 ring-inset ring-red-600/20 dark:bg-red-950 dark:text-red-200">{err}</p>}

      <Card className="mb-4">
        <div className="flex flex-wrap items-end gap-3">
          <div className="min-w-56 flex-1">
            <Field label="Active workspace">
              <select value={ws?.slug || ''} onChange={(e) => void switchWs(e.target.value)} className={fieldCls}>
                {(me.workspaces || []).map((m: any) => <option key={m.id} value={m.workspace.slug}>{m.workspace.name} ({m.workspace.slug}) — {m.role}</option>)}
              </select>
            </Field>
          </div>
          {ws && (unlimitedCourses
            ? <Tag tone="ok"><CircleCheck className="h-3 w-3" /> Unlimited courses unlocked{discountCode ? ` · ${discountCode}` : ''}</Tag>
            : <Tag tone={usage?.courses?.used >= (usage?.courseLimit ?? 1) ? 'warn' : 'mut'}>Free plan · 1 active course included{ws.usage?.paidCourses || ws.subscription?.paidCourses ? ` · ${ws.usage?.paidCourses ?? ws.subscription?.paidCourses} paid credit(s)` : ''}</Tag>)}
        </div>
        {usage && (
          <div className="mt-2 grid gap-3 sm:grid-cols-4">
            {([['Courses', usage.courses], ['Seats', usage.seats], ['Jobs / month', usage.jobsThisMonth], ['Storage (MB)', usage.storageMb]] as const).map(([label, u]: any) => {
              const isUnlimited = label === 'Courses' && unlimitedCourses;
              const maxLabel = isUnlimited || u.max == null ? '∞' : u.max;
              const pct = isUnlimited ? 100 : u.pct;
              return (
                <div key={label}>
                  <div className="flex justify-between text-xs text-slate-500"><span>{label}</span><span>{u.used} / {maxLabel}</span></div>
                  <div className="mt-1 h-2 overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800"><div className={cn('h-full rounded-full', isUnlimited ? 'bg-emerald-500' : u.pct >= 90 ? 'bg-red-500' : u.pct >= 70 ? 'bg-amber-500' : 'bg-emerald-500')} style={{ width: `${pct}%` }} /></div>
                </div>
              );
            })}
          </div>
        )}
      </Card>

      <div className="mb-4 inline-flex max-w-full flex-wrap gap-1 rounded-[13px] bg-white/70 p-1 ring-1 ring-stone-900/[0.08] shadow-[0_1px_2px_rgba(15,23,42,0.04),0_10px_24px_-22px_rgba(15,23,42,0.35)] backdrop-blur-xl dark:bg-white/[0.045] dark:ring-white/10" role="tablist">
        {tabs.map((t) => (
          <button key={t.id} type="button" role="tab" aria-selected={tab === t.id} onClick={() => setTab(t.id)}
            className={cn('inline-flex items-center gap-2 rounded-[10px] px-3.5 py-2 text-[13px] font-semibold tracking-[-0.003em] transition-all duration-200',
              tab === t.id ? 'bg-gradient-to-b from-[#125362] to-[#0b3441] text-[#fdfbf6] shadow-[inset_0_1px_0_rgba(255,255,255,0.13),0_8px_18px_-14px_rgba(15,23,42,0.65)] dark:bg-none dark:bg-slate-100 dark:text-slate-900' : 'text-slate-500 hover:bg-white/60 hover:text-slate-800 dark:text-slate-400 dark:hover:bg-white/[0.05] dark:hover:text-slate-100')}>
            {t.icon}{t.label}
          </button>
        ))}
      </div>

      {!ws ? <Empty>No workspace yet — create one above to start running courses.</Empty> : tab === 'courses' ? (
        <div className="space-y-4">
          <Card>
            <SectionTitle sub="Start from your syllabus document — it is parsed into units and lectures for you. No syllabus handy? Create manually below.">New course from syllabus</SectionTitle>
            <div className="mb-3 flex flex-wrap gap-1.5 text-[11px] font-semibold">
              {['1 · Upload syllabus', '2 · Preview units & lectures', '3 · Create + schedule'].map((s, i) => (
                <span key={s} className={cn('rounded-full px-2.5 py-1 ring-1 ring-inset transition-colors', (!sylPreview && i === 0) || (sylPreview && i > 0) ? 'bg-slate-900 text-white ring-slate-900 dark:bg-slate-100 dark:text-slate-900' : 'bg-white/60 text-slate-500 ring-stone-900/10 dark:bg-white/[0.04] dark:text-slate-400 dark:ring-white/10')}>{s}</span>
              ))}
            </div>
            <label
              onDragOver={(e) => { e.preventDefault(); setSylDragging(true); }}
              onDragLeave={() => setSylDragging(false)}
              onDrop={(e) => { e.preventDefault(); setSylDragging(false); void onSyllabusFile(e.dataTransfer.files?.[0] || null); }}
              className={cn('mb-3 flex cursor-pointer flex-col items-center justify-center gap-2 rounded-[16px] border border-dashed px-4 py-8 text-center transition', sylDragging ? 'border-amber-600/60 bg-amber-50/90 dark:border-amber-400/40 dark:bg-amber-950/40' : 'border-stone-900/15 bg-white/45 hover:border-amber-700/35 hover:bg-white/70 dark:border-white/10 dark:bg-white/[0.025] dark:hover:border-amber-400/30')}
            >
              {sylBusy ? <LoaderCircle className="h-7 w-7 animate-spin text-amber-600" /> : <Upload className="h-7 w-7 text-amber-600" />}
              <span className="text-sm font-semibold">{sylBusy ? 'Parsing your syllabus…' : 'Drop syllabus here — PDF, MD, DOCX or TXT'}</span>
              <span className="text-xs text-slate-400">or click to browse · units and lectures are detected automatically · max 25 MB</span>
              <input type="file" hidden accept=".pdf,.md,.markdown,.txt,.docx" disabled={sylBusy} onChange={(e) => { void onSyllabusFile(e.target.files?.[0] || null); e.target.value = ''; }} />
            </label>

            {sylPreview && (
              <div className="mb-3 rounded-2xl bg-slate-50 p-4 ring-1 ring-inset ring-stone-900/10 dark:bg-slate-800 dark:ring-slate-700">
                <div className="mb-2 flex flex-wrap items-center gap-2">
                  <span className="font-serif text-sm font-semibold">Preview — {sylPreview.unitsCount} unit(s) · {sylPreview.lecturesCount} lecture(s)</span>
                  <Tag tone="accent">from {sylUpload?.filename}</Tag>
                  <button type="button" className={btnSmall} onClick={() => { setSylPreview(null); setSylUpload(null); }}>Discard</button>
                </div>
                <div className="grid gap-2 md:grid-cols-2">
                  {(sylPreview.units || []).map((u: any, ui: number) => (
                    <div key={ui} className="rounded-xl bg-white p-3 ring-1 ring-inset ring-stone-900/10 dark:bg-slate-900 dark:ring-slate-700">
                      <div className="flex items-center gap-2"><Tag tone="accent">unit</Tag><span className="text-sm font-semibold">{u.title}</span><span className="ml-auto text-xs text-slate-400">{u.topics.length} lecture(s)</span></div>
                      <ul className="mt-1.5 list-disc space-y-0.5 pl-5 text-[13px] text-slate-500 dark:text-slate-400">
                        {(u.topics || []).slice(0, 8).map((t: string, ti: number) => <li key={ti}>{t}</li>)}
                        {(u.topics || []).length > 8 && <li>…and {(u.topics || []).length - 8} more</li>}
                      </ul>
                    </div>
                  ))}
                </div>
                <form onSubmit={importSyllabus} className="mt-3 grid gap-3 md:grid-cols-4">
                  <Field label="Course code"><input required value={sylForm.code} onChange={(e) => setSylForm({ ...sylForm, code: e.target.value })} placeholder="CS502" className={fieldCls} /></Field>
                  <Field label="Title"><input required value={sylForm.title} onChange={(e) => setSylForm({ ...sylForm, title: e.target.value })} placeholder="Operating Systems" className={fieldCls} /></Field>
                  <Field label="Level">
                    <select value={sylForm.level} onChange={(e) => setSylForm({ ...sylForm, level: e.target.value })} className={fieldCls}>
                      <option>Undergraduate</option><option>Postgraduate</option><option>Doctoral</option><option>Professional</option><option>Other</option>
                    </select>
                  </Field>
                  <button type="submit" disabled={sylBusy} className={cn(btnPrimary, 'self-end')}>{sylBusy ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Plus className="h-4 w-4" />} Create course</button>
                  <label className="flex items-start gap-2 rounded-xl bg-white p-3 text-sm ring-1 ring-inset ring-stone-900/10 md:col-span-2 dark:bg-slate-900 dark:ring-slate-700">
                    <input type="checkbox" checked={sylForm.useAi} onChange={(e) => setSylForm({ ...sylForm, useAi: e.target.checked })} className="mt-0.5 h-4 w-4" />
                    <span>
                      <span className="inline-flex items-center gap-1.5 font-semibold"><WandSparkles className="h-4 w-4 text-amber-600" /> Let AI design the schedule</span>
                      <span className="block text-xs text-slate-400">Uses the first provider key saved in AI Connections (any major LLM). Falls back to week-per-unit if no key is connected.</span>
                    </span>
                  </label>
                  {sylForm.useAi && (
                    <Field label="Total weeks"><input type="number" min={1} max={52} value={sylForm.totalWeeks} onChange={(e) => setSylForm({ ...sylForm, totalWeeks: e.target.value })} className={fieldCls} /></Field>
                  )}
                </form>
              </div>
            )}

            <button type="button" onClick={() => setShowManual((v) => !v)} className={btnGhost}>{showManual ? 'Hide manual form' : 'No syllabus? Create manually'}</button>
            {showManual && (
              <form onSubmit={createCourse} className="mt-3 grid gap-3 md:grid-cols-4">
                <Field label="Code"><input required value={courseForm.code} onChange={(e) => setCourseForm({ ...courseForm, code: e.target.value })} placeholder="CS403" className={fieldCls} /></Field>
                <Field label="Title"><input required value={courseForm.title} onChange={(e) => setCourseForm({ ...courseForm, title: e.target.value })} placeholder="Database Systems" className={fieldCls} /></Field>
                <Field label="Level">
                  <select value={courseForm.level} onChange={(e) => setCourseForm({ ...courseForm, level: e.target.value })} className={fieldCls}>
                    <option>Undergraduate</option><option>Postgraduate</option><option>Doctoral</option><option>Professional</option><option>Other</option>
                  </select>
                </Field>
                <button type="submit" className={cn(btnPrimary, 'self-end')}><Plus className="h-4 w-4" /> Create course</button>
              </form>
            )}
            <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {(ws.courses || []).map((c: any) => (
                <button key={c.id} type="button" onClick={() => void openCourse(c.id)} className={cn('rounded-[15px] p-4 text-left ring-1 ring-inset transition duration-200 hover:-translate-y-0.5', course?.id === c.id ? 'bg-gradient-to-b from-[#125362] to-[#0b3441] text-[#fdfbf6] ring-slate-950/70 shadow-[0_12px_24px_-18px_rgba(15,23,42,0.7)] dark:bg-none dark:bg-slate-100 dark:text-slate-900' : 'bg-white/55 text-slate-800 ring-stone-900/[0.075] hover:bg-white dark:bg-white/[0.035] dark:text-slate-100 dark:ring-white/10 dark:hover:bg-white/[0.06]')}>
                  <div className="flex items-center justify-between"><span className="font-mono text-xs font-bold text-amber-600">{c.code}</span><Tag tone={c.status === 'published' ? 'ok' : 'mut'}>{c.status}</Tag></div>
                  <div className="mt-1 font-serif font-semibold leading-snug">{c.title}</div>
                  <div className="mt-2 text-xs opacity-70">{c._count?.items ?? 0} items · {c._count?.sources ?? 0} sources · {c._count?.enrollments ?? 0} enrolled</div>
                </button>
              ))}
              {(ws.courses || []).length === 0 && <p className="text-sm text-slate-400">No courses yet — create your first above.</p>}
            </div>
          </Card>

          {course && (
            <Card>
              <div className="flex flex-wrap items-start justify-between gap-3">
                <SectionTitle sub={`${course.code} · ${course.level} · ${course.status}`}>{course.title}</SectionTitle>
                <div className="flex flex-wrap gap-2">
                  <button type="button" onClick={() => void queueJob()} className={btnGhost}><WandSparkles className="h-4 w-4 text-amber-600" /> Queue generation job</button>
                  {onGenerate && <button type="button" onClick={onGenerate} className={btnGhost}>Generate everything in Studio tab</button>}
                  <button type="button" onClick={() => void publish()} className={btnPrimary}><Rocket className="h-4 w-4" /> Publish course</button>
                </div>
              </div>

              <div className="mb-4 rounded-2xl bg-slate-50 p-4 ring-1 ring-inset ring-stone-900/10 dark:bg-slate-800 dark:ring-slate-700">
                <div className="flex flex-wrap items-center gap-3">
                  <span className="font-serif text-sm font-semibold">Course progress</span>
                  <span className="text-xs text-slate-500">{courseStats.units} unit(s) · {courseStats.lectures} lecture(s) · {courseStats.ready} ready · {courseStats.sources} source(s)</span>
                  <span className="ml-auto text-xs font-semibold text-slate-500">{progressPct}% generated</span>
                </div>
                <div className="mt-2 h-2.5 overflow-hidden rounded-full bg-white dark:bg-slate-900"><div className="h-full rounded-full bg-emerald-500 transition-all" style={{ width: `${progressPct}%` }} /></div>
                <div className="mt-3 grid gap-1.5 text-[13px] sm:grid-cols-2 lg:grid-cols-4">
                  {([
                    ['Curriculum imported/added', courseStats.lectures > 0],
                    ['Sources attached', courseStats.sources > 0],
                    [`Lectures generated (${courseStats.ready}/${courseStats.lectures})`, courseStats.lectures > 0 && courseStats.ready === courseStats.lectures],
                    ['Published for students', courseStats.published],
                  ] as const).map(([label, done]) => (
                    <span key={label} className={cn('inline-flex items-center gap-1.5', done ? 'font-medium text-emerald-700 dark:text-emerald-300' : 'text-slate-400')}>
                      {done ? <CircleCheck className="h-4 w-4 shrink-0" /> : <Circle className="h-4 w-4 shrink-0" />}{label}
                    </span>
                  ))}
                </div>
              </div>

              <h3 className="mb-2 font-serif text-base font-semibold">Curriculum</h3>
              <form onSubmit={addItem} className="mb-3 grid gap-3 md:grid-cols-4">
                <Field label="Title"><input required value={itemForm.title} onChange={(e) => setItemForm({ ...itemForm, title: e.target.value })} placeholder="CPU Scheduling — FCFS, SJF, SRTF" className={fieldCls} /></Field>
                <Field label="Kind">
                  <select value={itemForm.kind} onChange={(e) => setItemForm({ ...itemForm, kind: e.target.value })} className={fieldCls}>
                    <option>unit</option><option>lecture</option><option>lab</option><option>assignment</option><option>video</option><option>exam</option>
                  </select>
                </Field>
                <Field label="Week"><input type="number" min={1} value={itemForm.week} onChange={(e) => setItemForm({ ...itemForm, week: e.target.value })} className={fieldCls} /></Field>
                <button type="submit" className={cn(btnPrimary, 'self-end')}><Plus className="h-4 w-4" /> Add item</button>
              </form>
              {(course.items || []).length === 0 && <p className="text-sm text-slate-400">No curriculum yet — import a syllabus above or add units and lectures manually.</p>}
              <div className="space-y-3">
                {curriculumGroups.map((g, gi) => (
                  <div key={gi}>
                    {g.unit ? (
                      <div className="flex items-center gap-2 rounded-xl bg-slate-900 px-3 py-2 text-sm text-white ring-1 ring-slate-900 dark:bg-slate-100 dark:text-slate-900">
                        <Tag tone="accent">unit</Tag><span className="font-serif font-semibold">{g.unit.title}</span>
                        <span className="text-xs opacity-70">Week {g.unit.week} · {g.items.length} lecture(s) · {g.items.filter((i: any) => i.status === 'ready').length} ready</span>
                        <button type="button" disabled={busyGen[`unit:${g.unit.id}`]} onClick={() => void queueGeneration({ workflow: 'build-week', unitTitle: g.unit.title, lectureTitle: g.items[0]?.title }, `unit:${g.unit.id}`, `Unit “${g.unit.title}”`)} className="ml-auto inline-flex items-center gap-1.5 rounded-lg bg-white/15 px-2.5 py-1 text-xs font-semibold transition hover:bg-white/25 disabled:opacity-50 dark:bg-slate-900/10 dark:hover:bg-slate-900/20">
                          {busyGen[`unit:${g.unit.id}`] ? <LoaderCircle className="h-3.5 w-3.5 animate-spin" /> : <WandSparkles className="h-3.5 w-3.5" />} Generate unit
                        </button>
                        <button type="button" aria-label="Delete unit" onClick={async () => { await api(`/api/v1/courses/${course.id}/items/${g.unit.id}`, { method: 'DELETE' }).catch(fail); await openCourse(course.id); }} className="ml-auto opacity-60 hover:opacity-100"><Trash2 className="h-4 w-4" /></button>
                      </div>
                    ) : (
                      <p className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-slate-400">Before Unit 1</p>
                    )}
                    <ul className="mt-1.5 space-y-1.5">
                      {g.items.map((it: any) => (
                        <li key={it.id} className={cn('flex items-center gap-2 rounded-xl bg-slate-50 px-3 py-2 text-sm ring-1 ring-inset ring-slate-100 dark:bg-slate-800 dark:ring-slate-700', g.unit && 'ml-4')}>
                          <Tag tone={it.kind === 'lecture' ? 'accent' : 'mut'}>{it.kind}</Tag><span className="font-medium">{it.title}</span>
                          <span className="ml-auto shrink-0 rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-semibold text-amber-900 dark:bg-amber-950 dark:text-amber-200">Week {it.week}</span>
                          {it.status === 'ready' ? <Tag tone="ok">ready</Tag> : <span className="text-xs text-slate-400">{it.status}</span>}
                          <button type="button" aria-label={`Generate ${it.title}`} disabled={busyGen[`item:${it.id}`]} onClick={() => void queueGeneration({ workflow: 'create-lecture', itemId: it.id }, `item:${it.id}`, `Lecture “${it.title}”`)} className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs font-semibold text-amber-700 ring-1 ring-inset ring-amber-600/25 transition hover:bg-amber-100 disabled:opacity-50 dark:text-amber-200 dark:hover:bg-amber-950">
                            {busyGen[`item:${it.id}`] ? <LoaderCircle className="h-3.5 w-3.5 animate-spin" /> : <WandSparkles className="h-3.5 w-3.5" />} Generate
                          </button>
                          <button type="button" aria-label="Delete item" onClick={async () => { await api(`/api/v1/courses/${course.id}/items/${it.id}`, { method: 'DELETE' }).catch(fail); await openCourse(course.id); }} className="text-slate-400 hover:text-red-600"><Trash2 className="h-4 w-4" /></button>
                        </li>
                      ))}
                      {g.unit && g.items.length === 0 && <li className="ml-4 text-xs text-slate-400">No lectures in this unit yet — add one above (kind: lecture).</li>}
                    </ul>
                  </div>
                ))}
              </div>

              <h3 className="mb-2 mt-5 font-serif text-base font-semibold">Sources <span className="text-sm font-normal text-slate-400">(stored {ws.storageKind || 'locally'} on this machine)</span></h3>
              <label className={cn(btnGhost, 'mb-3 cursor-pointer')}>
                {uploading ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Upload className="h-4 w-4" />} Upload source file
                <input type="file" hidden disabled={uploading} onChange={(e) => void uploadSource(e)} />
              </label>
              <ul className="space-y-1.5">
                {(course.sources || []).map((s: any) => (
                  <li key={s.id} className="flex items-center gap-2 rounded-xl bg-slate-50 px-3 py-2 text-sm ring-1 ring-inset ring-slate-100 dark:bg-slate-800 dark:ring-slate-700">
                    <a href={`/api/v1/courses/${course.id}/sources/${s.id}`} className="font-medium text-blue-600 hover:underline dark:text-blue-400">{s.filename}</a>
                    <span className="text-xs text-slate-400">{fmtBytes(s.sizeBytes)} · {s.storageKind}</span>
                    <button type="button" aria-label="Delete source" onClick={async () => { await api(`/api/v1/courses/${course.id}/sources/${s.id}`, { method: 'DELETE' }).catch(fail); await openCourse(course.id); await loadWs(); }} className="ml-auto text-slate-400 hover:text-red-600"><Trash2 className="h-4 w-4" /></button>
                  </li>
                ))}
                {(course.sources || []).length === 0 && <li className="text-sm text-slate-400">No sources uploaded. Textbooks stay local — they are never uploaded to a cloud in local-first mode.</li>}
              </ul>

              <div className="mt-4 flex items-center gap-3 text-sm text-slate-500">
                <span>{course.enrollments?.length || 0} enrolled</span>
                <button type="button" className={btnSmall} onClick={async () => { try { await api(`/api/v1/courses/${course.id}/enroll`, { method: 'POST', body: '{}' }); flash('You are enrolled as a student (preview mode).'); await openCourse(course.id); } catch (e) { fail(e); } }}>Enroll me (student preview)</button>
              </div>
            </Card>
          )}
        </div>
      ) : tab === 'members' ? (
        <Card>
          <SectionTitle sub="This Studio is local-first and single-instructor — no accounts, passwords or invites are needed. Everything on this device belongs to your local workspace.">Workspace &amp; local identity</SectionTitle>
          <div className="rounded-2xl bg-slate-50 p-4 ring-1 ring-inset ring-slate-100 dark:bg-slate-800 dark:ring-slate-700">
            <ul className="space-y-1.5">
              {(ws.members || []).map((m: any) => (
                <li key={m.id} className="flex flex-wrap items-center gap-2 text-sm">
                  <span className="grid h-8 w-8 place-items-center rounded-full bg-gradient-to-br from-[#125362] to-[#082a35] font-serif text-xs font-bold text-amber-200">{String(m.user.name || 'L').slice(0, 1).toUpperCase()}</span>
                  <span className="font-medium">{m.user.name}</span>
                  <span className="text-slate-400">{m.user.email}</span>
                  <Tag tone="ok" >{m.role}</Tag>
                  <span className="ml-auto inline-flex items-center gap-1.5 text-xs text-slate-400"><HardDrive className="h-3.5 w-3.5" /> local owner</span>
                </li>
              ))}
            </ul>
            <p className="mt-3 text-[12.5px] leading-relaxed text-slate-500">
              Courses, sources, quality reports and your license flag live in the workspace folder on this machine. There is no cloud account to forget or password to reset.
            </p>
          </div>
        </Card>
      ) : tab === 'billing' ? (
        <div className="grid gap-4 md:grid-cols-2">
          <Card className="ring-2 ring-emerald-500">
            <div className="flex items-baseline justify-between"><h3 className="font-serif text-lg font-semibold">Free</h3><Tag tone="ok">current</Tag></div>
            <div className="mt-1 text-3xl font-bold">$0<span className="text-sm font-medium text-slate-400"> — {unlimitedCourses ? 'unlimited courses' : '1 active course included'}</span></div>
            <p className="mt-2 text-sm leading-relaxed text-slate-500">One active course is included free — hardened to a single course so each workspace stays focused. Generate everything from the Studio tabs: syllabus, lectures, assignments, labs, quality gate and publishing.</p>
            <ul className="mt-3 space-y-1 text-[13px] text-slate-500">
              <li>• {unlimitedCourses ? 'Unlimited courses — discount code unlocked' : '1 active course included (free)'}</li>
              <li>• {ws.usage?.seats?.max ?? 25} seats</li>
              <li>• {(ws.usage?.jobsThisMonth?.max ?? 5000).toLocaleString()} generation jobs/mo</li>
              <li>• {(ws.usage?.storageMb?.max ?? 10000).toLocaleString()} MB storage</li>
            </ul>
            <p className="mt-4 text-center text-sm font-medium text-emerald-600">Active · {unlimitedCourses ? `${ws.usage?.courses?.used ?? 0} course(s) created · Unlimited` : `${ws.usage?.courses?.used ?? 0} of ${ws.usage?.courseLimit ?? ws.usage?.courses?.max ?? 1} free course slot(s) used`}</p>
          </Card>
          {unlimitedCourses ? (
            <Card className="bg-gradient-to-b from-emerald-50/70 to-white/80 !ring-emerald-600/20 dark:from-emerald-500/[0.06] dark:to-transparent">
              <div className="flex items-baseline justify-between"><h3 className="font-serif text-lg font-semibold">Unlimited courses</h3><Tag tone="ok">unlocked</Tag></div>
              <p className="mt-2 text-sm leading-relaxed text-slate-500">Create as many courses as you need — no per-course purchase, no subscription. Your workspace has unlimited course creation enabled.</p>
              {discountCode && <p className="mt-3 text-[12.5px] text-slate-500">Discount code: <code className="rounded-md bg-white/80 px-1.5 py-0.5 font-mono text-[11.5px] text-emerald-700 ring-1 ring-inset ring-emerald-600/20 dark:bg-white/10 dark:text-emerald-300 dark:ring-emerald-400/20">{discountCode}</code></p>}
            </Card>
          ) : (
            <Card>
              <div className="flex items-baseline justify-between"><h3 className="font-serif text-lg font-semibold">Next course</h3><Tag tone="accent">one-time</Tag></div>
              <div className="mt-1 text-3xl font-bold">$10<span className="text-sm font-medium text-slate-400"> per new course</span></div>
              <p className="mt-2 text-sm leading-relaxed text-slate-500">No subscription. Delete your active course to reuse the free slot, or buy one course credit to create another. You currently have {ws.usage?.paidCourses ?? ws.subscription?.paidCourses ?? 0} paid course(s).</p>
              <button type="button" onClick={() => void buyCourse()} className={cn(btnPrimary, 'mt-4 w-full')}>Buy next course — $10</button>
            </Card>
          )}
          <Card className="md:col-span-2">
            <SectionTitle sub="Redeem a specific discount code from your administrator to unlock unlimited course creation for this workspace. Codes are case-insensitive.">Discount code</SectionTitle>
            {unlimitedCourses ? (
              <div className="flex flex-wrap items-center gap-2 rounded-2xl bg-emerald-50/80 px-3.5 py-3 text-[13px] text-emerald-900 ring-1 ring-inset ring-emerald-600/15 dark:bg-emerald-500/[0.08] dark:text-emerald-200 dark:ring-emerald-400/20">
                <CircleCheck className="h-4 w-4 shrink-0" />
                <span><strong>Unlimited course creation is active.</strong>{discountCode ? <> Discount code <code className="font-mono text-[12px]">{discountCode}</code> is applied to this workspace.</> : null} Create as many courses as you need in the Courses tab.</span>
              </div>
            ) : (
              <form onSubmit={redeemDiscount} className="flex flex-wrap items-end gap-2">
                <div className="min-w-56 flex-1">
                  <Field label="Discount code">
                    <input value={discountInput} onChange={(e) => setDiscountInput(e.target.value.toUpperCase())} placeholder="e.g. FACULTY-CODE-7K2Q" className={cn(fieldCls, 'font-mono uppercase !text-[13px]')} spellCheck={false} autoComplete="off" />
                  </Field>
                </div>
                <button type="submit" disabled={redeeming || !discountInput.trim()} className={btnPrimary}>
                  {redeeming ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <GraduationCap className="h-4 w-4" />}
                  {redeeming ? 'Redeeming…' : 'Redeem code'}
                </button>
              </form>
            )}
          </Card>
          <p className="text-xs text-slate-400 md:col-span-2">Local-first billing: without Stripe keys, the $10 course credit applies instantly in local demo mode. Set <code>STRIPE_SECRET_KEY</code> + <code>STRIPE_PRICE_COURSE</code> + <code>BILLING_WEBHOOK_SECRET</code> for live checkout (see <code>.env.example</code>). Specific unlimited-course codes are created with <code>npm --prefix web run discount:create -- CODE</code> or via <code>UNLIMITED_COURSE_CODES</code>.</p>
        </div>
      ) : tab === 'keys' ? (
        <Card>
          <SectionTitle sub="Workspace-scoped keys for scripts, CI and research pipelines. Keys are hashed at rest; the raw key is shown once.">API keys</SectionTitle>
          <div className="mb-4 flex gap-2">
            <input value={keyName} onChange={(e) => setKeyName(e.target.value)} className={cn(fieldCls, 'max-w-xs')} placeholder="Key name" />
            <button type="button" onClick={() => void createKey()} className={btnPrimary}><KeyRound className="h-4 w-4" /> Create key</button>
          </div>
          {newKey && <div className="mb-4 rounded-2xl bg-slate-900 p-3 text-sm text-white dark:bg-slate-100 dark:text-slate-900"><div className="font-semibold">Copy your key now:</div><code className="mt-1 block break-all font-mono text-xs">{newKey}</code></div>}
          <ul className="space-y-1.5">
            {(ws.apiKeys || []).length === 0 && <li className="text-sm text-slate-400">No keys yet. (Create one, then refresh Members/Billing view via Re-scan in Quality… keys list reloads with the workspace.)</li>}
            {(ws.apiKeys || []).map((k: any) => (
              <li key={k.id} className="flex items-center gap-2 rounded-xl bg-slate-50 px-3 py-2 text-sm ring-1 ring-inset ring-slate-100 dark:bg-slate-800 dark:ring-slate-700">
                <KeyRound className="h-4 w-4 text-slate-400" /><span className="font-medium">{k.name}</span><code className="font-mono text-xs text-slate-400">{k.prefix}…</code>
                <span className="text-xs text-slate-400">{k.revokedAt ? 'revoked' : k.lastUsedAt ? `used ${new Date(k.lastUsedAt).toLocaleString()}` : 'never used'}</span>
                {!k.revokedAt && <button type="button" className={cn(btnSmall, 'ml-auto')} onClick={async () => { try { await api(`/api/v1/api-keys/${k.id}`, { method: 'DELETE' }); flash('Key revoked.'); await loadWs(); } catch (e) { fail(e); } }}>Revoke</button>}
              </li>
            ))}
          </ul>
          <p className="mt-3 text-xs leading-relaxed text-slate-400">Use as <code>Authorization: Bearer sk_live_…</code> against <code>/api/v1/…</code> — scoped to this workspace only.</p>
        </Card>
      ) : (
        <Card>
          <SectionTitle sub="Every workspace action, newest first (owner/admin only).">Audit log</SectionTitle>
          <ul className="space-y-1.5">
            {audit.map((e: any) => (
              <li key={e.id} className="flex flex-wrap items-baseline gap-x-3 rounded-xl bg-slate-50 px-3 py-2 text-sm ring-1 ring-inset ring-slate-100 dark:bg-slate-800 dark:ring-slate-700">
                <span className="font-mono text-xs font-bold text-blue-600 dark:text-blue-400">{e.action}</span>
                <span>{e.target}</span>
                <span className="ml-auto text-xs text-slate-400">{e.actor?.email || 'system'} · {new Date(e.createdAt).toLocaleString()}</span>
              </li>
            ))}
            {audit.length === 0 && <li className="text-sm text-slate-400">No audit events yet.</li>}
          </ul>
        </Card>
      )}

      <p className="mt-4 flex items-center gap-2 text-xs text-slate-400"><Gauge className="h-3.5 w-3.5" /> Local workspace — no login or cloud account. Courses, sources and license live on this device; generation runs through the local runner daemon with your own CLI subscriptions.</p>
    </section>
  );
}
