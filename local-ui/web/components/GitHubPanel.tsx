'use client';
import { useCallback, useEffect, useState } from 'react';
import {
  CircleAlert, CircleCheck, CloudUpload, ExternalLink, Github, LoaderCircle, RefreshCcw, Unplug,
} from 'lucide-react';
import type { GithubPublishResult, GithubStatus } from '@/lib/api';
import { api, desktopBridge, postJson } from '@/lib/api';
import { Card, Field, IconTile, SectionTitle, Tag, btnGhost, btnPrimary, cn, fieldCls } from '@/components/ui';

function openExternal(url: string) {
  const bridge = desktopBridge();
  if (bridge) void bridge.openExternal(url);
  else window.open(url, '_blank', 'noopener');
}

const TOKEN_URL = 'https://github.com/settings/tokens/new?scopes=repo&description=Academic%20Engine%20course%20hub';

/**
 * Settings → GitHub Pages: connect a GitHub repository (via gh CLI sign-in or a
 * PAT), build the course hub into docs/ from your course data, and publish it
 * to the repo's default branch under /docs — the same GitHub Pages setup as
 * the instructor's repo (legacy main /docs build).
 */
export function GitHubPanel({ courseCode, onToast }: {
  courseCode: string;
  runnerId?: string;
  model?: string;
  variant?: string;
  onToast: (msg: string, err?: boolean) => void;
}) {
  const [status, setStatus] = useState<GithubStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [repo, setRepo] = useState('');
  const [token, setToken] = useState('');
  const [createRepo, setCreateRepo] = useState(true);
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState<'' | 'connect' | 'publish' | 'disconnect'>('');
  const [phase, setPhase] = useState<'' | 'connect' | 'build' | 'publish'>('');
  const [result, setResult] = useState<GithubPublishResult | null>(null);
  const [built, setBuilt] = useState<{ generated: string[]; materials?: number } | null>(null);

  const load = useCallback(async () => {
    try {
      const st = await api<GithubStatus>('/api/github');
      setStatus(st);
      if (!st.connected && st.cli?.available && st.cli.login) {
        const suggested = st.suggestedRepo || 'courseware';
        setRepo((r) => r || `${st.cli!.login}/${suggested}`);
      }
    } catch { setStatus({ connected: false }); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { void load(); }, [load]);

  /** Create/verify the Courseware repo → build the hub from course data → commit & push → Pages live. */
  const goLive = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(''); setResult(null); setBuilt(null);
    setBusy('connect'); setPhase('connect');
    try {
      const st = await postJson<GithubStatus>('/api/github/connect', {
        token: token.trim() || undefined, repo: repo.trim(), createRepo,
      });
      setStatus(st); setToken('');
      if (courseCode) {
        setPhase('build');
        const b = await postJson<{ generated: string[]; courses: Array<{ materials: number }> }>('/api/hub/build', { code: courseCode });
        setBuilt({ generated: b.generated, materials: b.courses?.[0]?.materials ?? 0 });
      }
      setPhase('publish');
      const r = await postJson<GithubPublishResult>('/api/github/publish', {
        message: `Courseware go live${courseCode ? ` — ${courseCode}` : ''}`,
      });
      setResult(r);
      setStatus(await api<GithubStatus>('/api/github'));
      onToast(r.pagesWarning ? `Pushed ${r.files} files to ${r.branch} — GitHub Pages needs a manual step.` : `Courseware is live on GitHub Pages: ${r.pagesUrl}`, Boolean(r.pagesWarning));
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : 'Could not create the Courseware repo');
      try { setStatus(await api<GithubStatus>('/api/github')); } catch { /* keep */ }
    } finally { setBusy(''); setPhase(''); }
  };

  const disconnect = async () => {
    setBusy('disconnect'); setErr('');
    try {
      await postJson('/api/github/disconnect', {});
      setStatus(await api<GithubStatus>('/api/github')); setResult(null); setBuilt(null);
      onToast('GitHub disconnected — saved credentials removed from this machine.');
    } catch (ex) { setErr(ex instanceof Error ? ex.message : 'Could not disconnect'); }
    finally { setBusy(''); }
  };

  const publishNow = async (message: string): Promise<boolean> => {
    try {
      const r = await postJson<GithubPublishResult>('/api/github/publish', { message });
      setResult(r);
      setStatus(await api<GithubStatus>('/api/github'));
      onToast(r.pagesWarning ? `Pushed ${r.files} files to ${r.branch} — GitHub Pages needs a manual step.` : `Published ${r.files} files to GitHub Pages ✓`, Boolean(r.pagesWarning));
      return true;
    } catch (ex) {
      const m = ex instanceof Error ? ex.message : 'Publish failed';
      setErr(m); onToast(m, true); return false;
    }
  };

  /** 1) Build the hub site into docs/ from the course data. 2) Push docs/ → main /docs → Pages. */
  const buildAndPublish = async () => {
    if (!courseCode) { onToast('Select a course first.', true); return; }
    setErr(''); setResult(null); setBusy('publish');
    try {
      const b = await postJson<{ generated: string[]; courses: Array<{ materials: number }> }>('/api/hub/build', { code: courseCode });
      setBuilt({ generated: b.generated, materials: b.courses?.[0]?.materials ?? 0 });
      await publishNow(`Build ${courseCode} course hub & publish docs/`);
    } catch (ex) {
      const m = ex instanceof Error ? ex.message : 'Build hub failed';
      setErr(m); onToast(m, true);
    } finally { setBusy(''); }
  };

  const publishAsIs = async () => {
    setErr(''); setResult(null); setBusy('publish');
    try { await publishNow(`Publish docs/ — ${courseCode || 'workspace'}`); }
    finally { setBusy(''); }
  };

  const cli = status?.cli;

  return (
    <div className="space-y-4">
      <Card>
        <div className="flex items-start gap-3">
          <IconTile tone="ink"><Github className="h-5 w-5" /></IconTile>
          <div className="min-w-0">
            <SectionTitle sub="Create your Courseware repository, build your CV-driven instructor homepage + unit-wise course hubs from your course data into docs/, commit & push it to main, and enable GitHub Pages (main → /docs) so the courseware goes live — the same setup as your AcadEng repo.">
              GitHub Pages · Course hub
            </SectionTitle>
          </div>
        </div>
      </Card>

      {loading ? (
        <Card><p className="text-sm text-slate-600 dark:text-slate-400">Checking GitHub connection…</p></Card>
      ) : !status?.connected ? (
        <Card>
          {cli?.available && (
            <div className="mb-4 flex flex-wrap items-center gap-2 rounded-2xl bg-emerald-50/80 px-4 py-3 text-[13px] text-emerald-900 ring-1 ring-inset ring-emerald-600/15 dark:bg-emerald-500/[0.08] dark:text-emerald-200 dark:ring-emerald-400/20">
              <CircleCheck className="h-4 w-4 shrink-0" />
              <span><strong>GitHub CLI is signed in{cli.login ? ` as ${cli.login}` : ''}.</strong> No token needed — Connect uses your existing <code className="font-mono text-[11.5px]">gh</code> session.</span>
              {cli.login && (
                <span className="ml-auto flex flex-wrap gap-1.5">
                  <button type="button" onClick={() => setRepo(`${cli.login}/${status?.suggestedRepo || 'courseware'}`)}
                    className="rounded-full bg-white/70 px-2.5 py-1 text-[11.5px] font-semibold text-emerald-800 ring-1 ring-inset ring-emerald-600/20 hover:bg-white dark:bg-white/10 dark:text-emerald-200">
                    New Courseware repo · {status?.suggestedRepo || 'courseware'}
                  </button>
                  <button type="button" onClick={() => setRepo(`${cli.login}/Dr-Lones-Academic-Engine`)}
                    className="rounded-full bg-white/70 px-2.5 py-1 text-[11.5px] font-semibold text-emerald-800 ring-1 ring-inset ring-emerald-600/20 hover:bg-white dark:bg-white/10 dark:text-emerald-200">
                    Existing · Dr-Lones-Academic-Engine
                  </button>
                </span>
              )}
            </div>
          )}
          <form onSubmit={goLive}>
            <Field label="Repository (owner/repo)">
              <input value={repo} onChange={(e) => setRepo(e.target.value)} required placeholder={cli?.login ? `${cli.login}/${status?.suggestedRepo || 'courseware'}` : 'your-username/courseware'} className={cn(fieldCls, 'font-mono !text-[12.5px]')} spellCheck={false} autoComplete="off" />
            </Field>
            <Field label={cli?.available ? 'Personal access token (optional — leave empty to use GitHub CLI)' : 'Personal access token'}>
              <input type="password" value={token} onChange={(e) => setToken(e.target.value)} required={!cli?.available} placeholder={cli?.available ? 'Using gh CLI session' : 'ghp_… or github_pat_…'} className={cn(fieldCls, 'font-mono !text-[12.5px]')} spellCheck={false} autoComplete="off" />
            </Field>
            <div className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-2 text-[12.5px] text-slate-500 dark:text-slate-400">
              <label className="inline-flex items-center gap-2">
                <input type="checkbox" checked={createRepo} onChange={(e) => setCreateRepo(e.target.checked)} className="h-4 w-4 accent-amber-600" />
                Create the repository if it doesn&rsquo;t exist (public)
              </label>
              <button type="button" onClick={() => openExternal(TOKEN_URL)} className="inline-flex items-center gap-1 font-semibold text-amber-700 hover:underline dark:text-amber-400">
                Create a token on GitHub <ExternalLink className="h-3 w-3" />
              </button>
            </div>
            {err && <p className="mb-3 rounded-xl bg-red-50 px-3 py-2 text-sm text-red-700 ring-1 ring-inset ring-red-600/15 dark:bg-red-950/50 dark:text-red-300">{err}</p>}
            <button type="submit" disabled={busy === 'connect'} className={btnPrimary}>
              {busy === 'connect' ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Github className="h-4 w-4" />}
              {busy === 'connect' ? 'Taking courseware live…' : createRepo ? 'Create Courseware repo & go live' : 'Connect GitHub & verify'}
            </button>
            {busy === 'connect' && (
              <ol className="mt-4 grid gap-1.5 sm:grid-cols-4" aria-label="Go-live progress">
                {([
                  ['connect', '1. Create repo'],
                  ['build', '2. Build hub in docs/'],
                  ['publish', '3. Commit & push main'],
                  ['pages', '4. Pages live'],
                ] as const).map(([key, label], i) => {
                  const order = ['connect', 'build', 'publish'];
                  const activeIdx = order.indexOf(phase as 'connect' | 'build' | 'publish');
                  const done = i < activeIdx || (i === 3 && Boolean(result));
                  const active = i === activeIdx;
                  return (
                    <li key={key} className={cn('flex items-center gap-2 rounded-xl px-3 py-2 text-[12px] font-semibold ring-1 ring-inset',
                      done ? 'bg-emerald-50 text-emerald-800 ring-emerald-600/20 dark:bg-emerald-500/10 dark:text-emerald-300'
                        : active ? 'bg-slate-900 text-white ring-slate-900 dark:bg-white dark:text-slate-900'
                          : 'bg-white/60 text-slate-600 dark:text-slate-400 ring-stone-900/[0.075] dark:bg-white/[0.03] dark:ring-white/10')}>
                      {active ? <LoaderCircle className="h-3.5 w-3.5 animate-spin" /> : done ? <CircleCheck className="h-3.5 w-3.5" /> : <span className="h-3.5 w-3.5 rounded-full border border-current opacity-50" />}
                      {label}
                    </li>
                  );
                })}
              </ol>
            )}
            <div className="mt-3 max-w-2xl space-y-1.5 text-[12px] leading-relaxed text-slate-600 dark:text-slate-400">
              <p><strong className="font-semibold text-slate-500 dark:text-slate-300">Courseware go-live (best practice):</strong> <strong>1)</strong> the public Courseware repository is created first (main branch, README + .gitignore seeded), <strong>2)</strong> the instructor homepage (from your uploaded CV) and the unit-wise course hubs are generated into <code className="font-mono text-[11px]">docs/</code> from your course data (syllabus, schedule, slides, notes, assignments, labs, practice — never answer keys), <strong>3)</strong> <code className="font-mono text-[11px]">docs/</code> is committed &amp; pushed to <code className="font-mono text-[11px]">main</code>, and <strong>4)</strong> GitHub Pages is enabled with source <strong className="font-medium text-slate-500 dark:text-slate-300">main → /docs</strong> (with <code className="font-mono text-[11px]">.nojekyll</code>) so your courseware goes live.</p>
              <p>The repo is only overlaid under <code className="font-mono text-[11px]">docs/</code> — other repo files are untouched, and a custom <code className="font-mono text-[11px]">docs/index.html</code> already in an existing repo is preserved. A pasted PAT needs the <code className="font-mono text-[11px] text-slate-500 dark:text-slate-300">repo</code> scope; credentials stay on this machine (mode 0600) and are never shown in the UI.</p>
            </div>
          </form>
        </Card>
      ) : (
        <>
          <Card>
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="flex items-center gap-2 text-[10.5px] font-semibold uppercase tracking-[0.12em] text-emerald-700 dark:text-emerald-400">
                  <CircleCheck className="h-4 w-4" /> Connected
                </p>
                <button type="button" onClick={() => openExternal(status.repoUrl || `https://github.com/${status.owner}/${status.repo}`)}
                  className="mt-1 inline-flex items-center gap-1.5 font-mono text-[14px] font-semibold text-slate-900 hover:text-amber-700 dark:text-white dark:hover:text-amber-300">
                  github.com/{status.owner}/{status.repo} <ExternalLink className="h-3.5 w-3.5 opacity-60" />
                </button>
                <div className="mt-2 flex flex-wrap items-center gap-1.5">
                  <Tag tone="mut">source: {status.branch || 'main'} → {status.pagesPath || '/docs'}</Tag>
                  {status.pagesConfigured
                    ? <Tag tone="ok">GitHub Pages enabled</Tag>
                    : <Tag tone="warn">Pages will be enabled on first publish</Tag>}
                  {status.lastPublishedAt && <Tag tone="accent">last publish {new Date(status.lastPublishedAt).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })}</Tag>}
                  {status.login && <Tag tone="mut">signed in as {status.login}</Tag>}
                </div>
              </div>
              <div className="flex flex-wrap gap-2">
                {status.pagesUrl && (status.pagesConfigured || status.lastPublishedAt) && (
                  <button type="button" onClick={() => openExternal(status.pagesUrl as string)} className={btnGhost}>
                    <ExternalLink className="h-3.5 w-3.5" /> Open course hub site
                  </button>
                )}
                <button type="button" onClick={() => void disconnect()} disabled={busy !== ''} className={cn(btnGhost, 'text-xs')}>
                  {busy === 'disconnect' ? <LoaderCircle className="h-3.5 w-3.5 animate-spin" /> : <Unplug className="h-3.5 w-3.5" />} Disconnect
                </button>
              </div>
            </div>

            {status.pagesUrl && (
              <div className="mt-3 flex flex-wrap items-center gap-2 rounded-2xl bg-white/70 px-3.5 py-2.5 ring-1 ring-inset ring-stone-900/[0.075] dark:bg-white/[0.03] dark:ring-white/10">
                <span className="text-[10.5px] font-semibold uppercase tracking-[0.11em] text-slate-600 dark:text-slate-400">Site URL</span>
                <code className="min-w-0 flex-1 truncate font-mono text-[12px] text-slate-700 dark:text-slate-200">{status.pagesUrl}</code>
                <button type="button" onClick={() => openExternal(status.pagesUrl as string)} className="text-[12px] font-semibold text-amber-700 hover:underline dark:text-amber-400">Open ↗</button>
              </div>
            )}

            <div className="mt-4 flex flex-wrap items-center gap-2.5">
              <button type="button" onClick={() => void buildAndPublish()} disabled={busy !== '' || !courseCode} className={btnPrimary}
                title={`Build the ${courseCode || ''} course hub in docs/ from your course data, then push docs/ to the repo's main branch (/docs) and enable Pages`}>
                {busy === 'publish' ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <RefreshCcw className="h-4 w-4 text-amber-300 dark:text-amber-600" />}
                Build hub &amp; publish to GitHub Pages{courseCode ? ` · ${courseCode}` : ''}
              </button>
              <button type="button" onClick={() => void publishAsIs()} disabled={busy !== ''} className={btnGhost}
                title="Push the current docs/ folder as-is">
                <CloudUpload className="h-4 w-4" /> Publish docs/ as-is
              </button>
            </div>
            <p className="mt-2.5 max-w-2xl text-[12px] leading-relaxed text-slate-600 dark:text-slate-400">
              <strong className="font-semibold text-slate-500 dark:text-slate-300">Build hub</strong> copies student-safe PDFs into <code className="font-mono text-[11px]">docs/</code> and generates <code className="font-mono text-[11px]">docs/courses/{courseCode ? courseCode.toLowerCase() : '&lt;code&gt;'}/index.html</code> plus a landing page from your syllabus, lecture schedule and materials — then commits <code className="font-mono text-[11px]">docs/</code> to <code className="font-mono text-[11px]">{status.branch || 'main'}</code> and GitHub Pages serves it from <code className="font-mono text-[11px]">{status.pagesPath || '/docs'}</code>.
            </p>
          </Card>

          {built && !result && !err && (
            <div className="flex items-start gap-2 rounded-2xl bg-white/70 px-4 py-3 text-[13px] text-slate-600 ring-1 ring-inset ring-stone-900/[0.075] dark:bg-white/[0.03] dark:text-slate-300 dark:ring-white/10">
              <CircleCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
              <span>Hub built into <code className="font-mono text-[11.5px]">docs/</code> — {built.generated.length} files written ({built.materials} published materials).</span>
            </div>
          )}

          {err && (
            <div className="flex items-start gap-2 rounded-2xl bg-red-50 px-4 py-3 text-[13px] text-red-700 ring-1 ring-inset ring-red-600/15 dark:bg-red-950/40 dark:text-red-300">
              <CircleAlert className="mt-0.5 h-4 w-4 shrink-0" /> <span>{err}</span>
            </div>
          )}

          {result && (
            <Card className="bg-gradient-to-b from-emerald-50/70 to-white/80 !ring-emerald-600/20 dark:from-emerald-500/[0.06] dark:to-transparent">
              <p className="flex items-center gap-2 text-[10.5px] font-semibold uppercase tracking-[0.12em] text-emerald-700 dark:text-emerald-400">
                <CircleCheck className="h-4 w-4" /> Published to GitHub Pages
              </p>
              <div className="mt-2 flex flex-wrap items-center gap-x-5 gap-y-1.5 text-[13px] text-slate-600 dark:text-slate-300">
                <span><strong>{result.files}</strong> files · {(result.bytes / 1024 / 1024).toFixed(1)} MB</span>
                <span>branch <code className="font-mono text-[12px]">{result.branch}</code> · <code className="font-mono text-[12px]">{result.pagesPath || '/docs'}</code></span>
                <span>commit <code className="font-mono text-[12px]" title={result.commit}>{result.commit.slice(0, 7)}</code></span>
                {result.pagesConfigured ? <Tag tone="ok">Pages enabled</Tag> : <Tag tone="warn">Pages manual step</Tag>}
              </div>
              {result.skipped && result.skipped.length > 0 && (
                <p className="mt-2 text-[12px] text-slate-600 dark:text-slate-400">Preserved from remote: {result.skipped.join(', ')}</p>
              )}
              {result.pagesUrl && (
                <div className="mt-3">
                  <button type="button" onClick={() => openExternal(result.pagesUrl)} className={btnPrimary}>
                    <ExternalLink className="h-4 w-4" /> Open course hub on GitHub Pages
                  </button>
                  <code className="mt-2 block truncate font-mono text-[11.5px] text-slate-500 dark:text-slate-400">{result.pagesUrl}</code>
                </div>
              )}
              {result.pagesWarning && (
                <div className="mt-3 rounded-xl bg-amber-50 px-3.5 py-2.5 text-[12.5px] leading-relaxed text-amber-900 ring-1 ring-inset ring-amber-600/15 dark:bg-amber-500/[0.08] dark:text-amber-200 dark:ring-amber-400/20">
                  {result.pagesWarning}{' '}
                  <button type="button" onClick={() => openExternal(`${result.repoUrl}/settings/pages`)} className="font-semibold underline underline-offset-2">Open repo Pages settings ↗</button>
                </div>
              )}
            </Card>
          )}
        </>
      )}
    </div>
  );
}
