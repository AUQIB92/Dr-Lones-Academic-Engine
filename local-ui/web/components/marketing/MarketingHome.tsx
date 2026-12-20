'use client';
import { useEffect, useState } from 'react';
import { ArrowUp, Check, Menu, X } from 'lucide-react';
import type { PlatformDownload } from '@/lib/marketing';
import { BETA_LABEL, BETA_VERSION, FEEDBACK_EMAIL } from '@/lib/marketing';
import FeedbackForm from './FeedbackForm';
import { AppleIcon, LinuxIcon, WindowsIcon } from './PlatformIcons';

const FLOW = [
  { n: '01', title: 'Syllabus in', body: 'Upload the syllabus you already teach (PDF or Word). AcadEng keeps every unit and topic intact and drafts a lecture schedule — five sessions per unit.' },
  { n: '02', title: 'Structure', body: 'Units become a teachable sequence with lecture titles, readings and deliverables. Edit anything before a single file is built.' },
  { n: '03', title: 'Materials', body: 'Each lecture is researched, planned, then built as a set: slides, notes, assignment with a private key, lab manual, exam practice and an explainer video — scored against a quality gate of 80.' },
  { n: '04', title: 'Publish', body: 'Student files sync to a course hub on your GitHub Pages. Private solution keys stay in your workspace and are never copied to docs/. From the same step: export a student ZIP, a Common Cartridge or Moodle/QTI quiz package for your LMS, an EPUB ebook, or per-lecture PowerPoint/Word files — and clone the course for next term in one click.' },
];

const FAQS = [
  { q: 'What does “Beta” mean for AcadEng?', a: 'Beta 1.0 is the first public release of the desktop apps. The full workflow — syllabus to published course — is in place; edge cases are being refined with real courses. Your workspace is plain folders you own, so nothing built in beta is locked in.' },
  { q: 'Do I need an account or an internet connection?', a: 'No account and no sign-up — the app opens straight into your local workspace. A connection is needed only for AI model calls through your own runner (Claude Code, OpenCode or Codex), the one-time toolchain setup, and publishing.' },
  { q: 'Which operating systems are supported?', a: 'macOS (Apple Silicon and Intel, macOS 12+), Windows 10/11 64-bit, and Linux 64-bit (portable AppImage or .deb for Debian/Ubuntu) — the same Studio on all three. Builds are not yet code-signed by a paid developer identity: on macOS right-click AcadEng → Open on first launch (from Beta 9 the app carries a valid ad-hoc signature, so macOS shows this standard prompt instead of a “damaged” warning); if you installed Beta 8 or earlier and macOS says the app is “damaged and can’t be opened”, run `xattr -cr /Applications/AcadEng.app` in Terminal once, then open normally. On Windows choose “More info → Run anyway” if SmartScreen appears.' },
  { q: 'Can I get materials into Moodle, Canvas or Blackboard?', a: 'Yes — from the Publish step: a student ZIP, a Common Cartridge package, Moodle XML or QTI quiz imports built from your exam-practice sets, plus EPUB and per-lecture PowerPoint/Word files. Answer keys and handouts are never included in any export.' },
  { q: 'What is free in the Beta?', a: 'One active course, with the complete workflow and all six material types. Extra credits or a faculty discount code (Settings → Workspace & Billing, inside the app) unlock more active courses. No credit card.' },
  { q: 'What should I include in feedback?', a: 'What you tried (steps), what happened, what you expected, your platform and AI runner, and your course level/subject. Use the form on this page, or email with screenshots attached.' },
  { q: 'Where do my files live?', a: 'In a workspace folder on your machine — by default ~/Documents/AcadEng. App settings live in ~/Library/Application Support/AcadEng (macOS) or %APPDATA%\\AcadEng (Windows). Textbooks, drafts and answer keys are never uploaded.' },
];

function DownloadCard({ item, current, alternatives = [] }: { item: PlatformDownload; current: boolean; alternatives?: PlatformDownload[] }) {
  const sameOrigin = item.url.startsWith('/');
  const Icon = item.os === 'mac' ? AppleIcon : item.os === 'linux' ? LinuxIcon : WindowsIcon;
  const title = item.os === 'mac' ? 'AcadEng for Mac' : item.os === 'linux' ? 'AcadEng for Linux' : 'AcadEng for Windows';
  return (
    <article className={`axm-dl-card${current ? ' is-current' : ''}`}>
      <div className="axm-dl-top">
        <div className="axm-dl-icon"><Icon size={19} /></div>
        <div>
          <h3 className="axm-dl-name">{title}</h3>
          <span className="axm-dl-match">For this computer</span>
        </div>
        <p className="axm-dl-meta">{item.file}<br />{item.size} · v{BETA_VERSION}</p>
      </div>
      <p className="axm-dl-req">{item.requirement}</p>
      <a className="axm-btn axm-btn-primary axm-btn-block" href={item.url} {...(sameOrigin ? { download: item.file } : {})}>
        <Icon />
        {item.cta}
      </a>
      {alternatives.map(alt => (
        <p key={alt.file} style={{ margin: '14px 0 0', fontSize: 13 }}>
          <a className="axm-textlink" href={alt.url} download={alt.file}>{alt.cta} · {alt.size}</a>
        </p>
      ))}
      <details className="axm-dl-hash">
        <summary>Verify SHA-256 checksums</summary>
        {[item, ...alternatives].map(asset => (
          <div key={asset.file}><strong>{asset.cta}</strong><code>{asset.sha256}</code></div>
        ))}
      </details>
    </article>
  );
}

export default function MarketingHome({ downloads }: { downloads: typeof import('@/lib/marketing').DOWNLOADS }) {
  const [menuOpen, setMenuOpen] = useState(false);
  const [os, setOs] = useState<'mac' | 'win' | 'linux' | null>(null);
  const [dlCount, setDlCount] = useState<number | null>(null);
  const [dlByCountry, setDlByCountry] = useState<Array<{ code: string; name: string; count: number }>>([]);
  const [dlByOs, setDlByOs] = useState<{ mac: number; win: number; linux: number } | null>(null);

  // Live download counter: tracked stats (with countries) first, GitHub totals as fallback.
  useEffect(() => {
    let cancelled = false;
    const countryName = (code: string) => {
      try {
        return new Intl.DisplayNames(['en'], { type: 'region' }).of(code) || code;
      } catch {
        return code;
      }
    };
    fetch('/api/download-stats')
      .then((r) => (r.ok ? r.json() : null))
      .catch(() => null)
      .then((stats) => {
        if (cancelled || !stats) return;
        const byCountry = (stats.byCountry || {}) as Record<string, number>;
        const total = Number(stats.total || 0);
        if (total > 0) {
          setDlCount(total);
          const byOs = (stats.byOs || {}) as Record<string, number>;
          const mac = Number(byOs.mac || 0) + Number(byOs.macX64 || 0);
          const win = Number(byOs.win || 0);
          const linux = Number(byOs.linux || 0);
          if (mac + win + linux > 0) setDlByOs({ mac, win, linux });
          const entries = Object.entries(byCountry)
            .filter(([code]) => code && code !== 'XX')
            .sort((a, b) => b[1] - a[1])
            .slice(0, 3)
            .map(([code, n]) => ({ code: code.toUpperCase(), name: countryName(code), count: Number(n) }));
          const unknown = Number(byCountry.XX || 0);
          if (unknown > 0 && entries.length === 0) entries.push({ code: 'XX', name: 'Unknown location', count: unknown });
          setDlByCountry(entries);
          return;
        }
        // No tracked downloads yet — fall back to GitHub Release totals.
        const tags = ['v1.0.0-beta.2', 'v1.0.0-beta.1'];
        Promise.all(
          tags.map((tag) =>
            fetch(`https://api.github.com/repos/AUQIB92/Dr-Lones-Academic-Engine/releases/tags/${tag}`, {
              headers: { Accept: 'application/vnd.github+json' },
            })
              .then((r) => (r.ok ? r.json() : null))
              .catch(() => null),
          ),
        ).then((results) => {
          if (cancelled) return;
          let ghTotal = 0;
          let any = false;
          for (const rel of results) {
            if (rel && Array.isArray(rel.assets)) {
              any = true;
              for (const a of rel.assets) ghTotal += Number(a.download_count || 0);
            }
          }
          if (any) setDlCount(ghTotal);
        });
      });
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    const uaData = (navigator as Navigator & { userAgentData?: { platform?: string } }).userAgentData;
    const plat = `${uaData?.platform || ''} ${navigator.platform || ''} ${navigator.userAgent || ''}`;
    if (/mac/i.test(plat)) setOs('mac');
    else if (/win/i.test(plat)) setOs('win');
    else if (/linux/i.test(plat)) setOs('linux');
  }, []);

  useEffect(() => { document.body.style.overflow = menuOpen ? 'hidden' : ''; }, [menuOpen]);

  const detectedOs = os ?? 'mac';
  const platformButtons = [downloads.mac, downloads.win, downloads.linux];
  const flagEmoji = (code: string) =>
    /^[A-Za-z]{2}$/.test(code)
      ? code.toUpperCase().replace(/./g, (c) => String.fromCodePoint(127397 + c.charCodeAt(0)))
      : '🌐';
  const maxCountry = Math.max(1, ...dlByCountry.map((c) => c.count));
  // Displayed total counts only downloads with a known country (the tracked
  // total also includes a few unknown-location hits).
  const displayTotal = dlByCountry.length > 0 ? dlByCountry.reduce((a, c) => a + c.count, 0) : dlCount;

  return (
    <div className="axm">
      <a className="axm-skip" href="#download">Skip to download</a>
      <header className="axm-header">
        <div className="axm-wrap axm-navshell">
          <a className="axm-brand" href="#top" aria-label="AcadEng — home">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img className="axm-brand-mark" src="/brand/logo-mark.png" alt="" aria-hidden="true" />
            <span className="axm-brand-text">AcadEng</span>
          </a>
          <nav className="axm-navlinks" aria-label="Primary">
            <a href="#getting-started">Getting Started</a>
            <a href="#download">Download</a>
            <a href="#workflow">How it works</a>
            <a href="#feedback">Feedback</a>
            <a href="#faq">FAQ</a>
          </nav>
          <div className="axm-navactions">
            <a className="axm-btn axm-btn-primary" href="#download" style={{ padding: '9px 16px', fontSize: 13 }}>Download Beta</a>
            <button className="axm-menu-btn" type="button" aria-label={menuOpen ? 'Close menu' : 'Open menu'} aria-expanded={menuOpen} onClick={() => setMenuOpen((v) => !v)}>
              {menuOpen ? <X /> : <Menu />}
            </button>
          </div>
        </div>
        <div className="axm-mobilemenu" hidden={!menuOpen}>
          <div className="axm-wrap">
            <nav aria-label="Mobile">
              <a href="#getting-started" onClick={() => setMenuOpen(false)}>Getting Started</a>
              <a href="#download" onClick={() => setMenuOpen(false)}>Download</a>
              <a href="#workflow" onClick={() => setMenuOpen(false)}>How it works</a>
              <a href="#feedback" onClick={() => setMenuOpen(false)}>Feedback</a>
              <a href="#faq" onClick={() => setMenuOpen(false)}>FAQ</a>
              <a className="axm-btn axm-btn-primary axm-btn-block" href="#download" onClick={() => setMenuOpen(false)}>Download Beta</a>
            </nav>
          </div>
        </div>
      </header>

      <main>
        <section className="axm-hero" id="top" aria-labelledby="axm-hero-title">
          <div className="axm-wrap">
            <div className="axm-hero-grid">
              <div className="axm-hero-text">
                <p className="axm-hero-meta axm-rise">AcadEng {BETA_LABEL} — macOS, Windows &amp; Linux</p>
                <h1 className="axm-h1 axm-rise" id="axm-hero-title" style={{ '--d': '70ms' } as React.CSSProperties}>
                  The Intelligence Behind <em>Great Teaching.</em>
                </h1>
                <p className="axm-lede axm-rise" style={{ '--d': '140ms' } as React.CSSProperties}>
                  AcadEng is a desktop studio for university instructors. It turns a syllabus into slides, notes,
                  assignments, labs, exam practice and a publishable course hub — on your own machine, under your own name.
                </p>
                <p className="axm-hero-facts axm-rise" style={{ '--d': '210ms' } as React.CSSProperties}>
                  <span><Check />Free plan: 1 active course</span>
                  <span><Check />No account</span>
                  <span><Check />Files stay on your machine</span>
                  <span>v{BETA_VERSION}</span>
                </p>
              </div>

              <aside className="axm-release axm-rise" style={{ '--d': '260ms' } as React.CSSProperties} aria-label="Download AcadEng Beta">
                <div className="axm-release-head">
                  <span>{BETA_LABEL} — Release</span>
                  <span>Free plan</span>
                </div>
                {platformButtons.map((item) => (
                  <a key={item.os} className={`axm-btn axm-btn-block ${item.os === detectedOs ? 'axm-btn-primary' : 'axm-btn-secondary'}`} href={item.url} {...(item.url.startsWith('/') ? { download: item.file } : {})}>
                    {item.os === 'mac' ? <AppleIcon /> : item.os === 'linux' ? <LinuxIcon /> : <WindowsIcon />}
                    {item.cta}
                  </a>
                ))}
                <a href="#download" className="axm-textlink">Intel Mac, ARM64 Linux and .deb packages</a>
                <dl className="axm-specs">
                  <div><dt>Version</dt><dd>{BETA_LABEL}</dd></div>
                  <div><dt>macOS</dt><dd>{downloads.mac.size} · Apple Silicon</dd></div>
                  <div><dt>Windows</dt><dd>{downloads.win.size} · Win 10/11 64-bit</dd></div>
                  <div><dt>Linux</dt><dd>{downloads.linux.size} · AppImage + .deb</dd></div>
                  <div><dt>Account</dt><dd>None · 1 course free</dd></div>
                </dl>
                <a className="axm-textlink" href="#feedback">Send beta feedback</a>
              </aside>
                {dlCount !== null ? (
                  <div className="axm-statcard" aria-live="polite">
                    <div className="axm-statcard-main">
                      <span className="axm-statcard-num">{(displayTotal ?? dlCount).toLocaleString()}</span>
                      <span className="axm-statcard-label">downloads so far</span>
                      {dlByOs && dlByOs.mac + dlByOs.win + dlByOs.linux > 0 && (
                        <span className="axm-statcard-os"><span className="axm-statcard-os-seg"><AppleIcon size={11} /> macOS ×{dlByOs.mac}</span> · <span className="axm-statcard-os-seg"><WindowsIcon size={11} /> Windows ×{dlByOs.win}</span>{dlByOs.linux > 0 && <span className="axm-statcard-os-seg"> · <LinuxIcon size={11} /> Linux ×{dlByOs.linux}</span>}</span>
                      )}
                    </div>
                    {dlByCountry.length > 0 && (
                      <div className="axm-statcard-countries">
                        <p className="axm-statcard-head">From campuses in</p>
                        <ul>
                          {dlByCountry.map((c) => (
                            <li key={c.code}>
                              <span className="axm-statcard-flag" aria-hidden="true">{flagEmoji(c.code)}</span>
                              <span className="axm-statcard-cname">{c.name}</span>
                              <span className="axm-statcard-bar" aria-hidden="true">
                                <span style={{ width: `${Math.max(4, Math.round((c.count / maxCountry) * 100))}%` }} />
                              </span>
                              <span className="axm-statcard-ccount">×{c.count}</span>
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                    <p className="axm-statcard-thanks">
                      Thank you for trying the Beta — every download shapes the next build.{' '}
                      <a href="https://github.com/AUQIB92/Dr-Lones-Academic-Engine" target="_blank" rel="noreferrer"><span className="axm-star-glyph" aria-hidden="true">★</span> Star the repo</a>{' '}
                      to help other teachers find AcadEng.
                    </p>
                  </div>
                ) : (
                  <p className="axm-dl-count">Downloads are counted on GitHub Releases.</p>
                )}
            </div>
            <div className="axm-stage axm-rise" style={{ '--d': '360ms' } as React.CSSProperties}>
              <figure className="axm-shotframe">
                {/* Real screenshot of the Studio app (captured from the running app, CS301 workspace). */}
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  className="axm-shot"
                  src="/marketing/studio.jpg"
                  alt="Screenshot of the AcadEng Studio app: CS301 Data Structures course on the Structure step, with the course sidebar and artifact preview panel"
                  width={1680}
                  height={1050}
                  fetchPriority="high"
                />
              </figure>
            </div>
          </div>
        </section>

        <section className="axm-section" id="getting-started" aria-labelledby="axm-gs-title">
          <div className="axm-wrap">
            <div className="axm-sec-head">
              <p className="axm-eyebrow">Faculty guide · 4 min</p>
              <h2 className="axm-sec-title" id="axm-gs-title">Getting Started with AcadEng</h2>
              <p className="axm-sec-sub">
                From download to your first published course website: install on Mac or Windows, connect your
                AI assistant, import your syllabus, build a lecture pack, and publish student files — with your
                own courseware site at the end. Captions included.
              </p>
            </div>
            <figure className="axm-shotframe">
              <video
                className="axm-shot"
                controls
                preload="none"
                poster="/marketing/getting-started-poster.jpg"
                src="/marketing/acadeng-getting-started.mp4"
                aria-label="Getting Started with AcadEng — faculty guide video (4 minutes 9 seconds), captioned"
              >
                <track kind="captions" src="/marketing/acadeng-getting-started.vtt" srcLang="en" label="English" default />
              </video>
            </figure>
            <ol style={{ marginTop: 18, columns: 2, columnGap: 40, fontSize: 14, lineHeight: 2 }} aria-label="Video chapters">
              <li>00:00 Your first course</li>
              <li>00:17 Download AcadEng</li>
              <li>00:26 Install on Mac</li>
              <li>00:41 Install on Windows</li>
              <li>00:50 Workspace and AI setup</li>
              <li>01:17 Import your syllabus</li>
              <li>01:37 Structure the course</li>
              <li>01:54 Build a lecture pack</li>
              <li>02:14 Preview slides and notes</li>
              <li>02:33 Publish student files</li>
              <li>02:54 Build your instructor website</li>
              <li>03:14 My courseware website</li>
              <li>03:29 CS502 student materials</li>
              <li>03:48 CS401 calendar and sharing</li>
            </ol>
          </div>
        </section>

        <section className="axm-section" id="download" aria-labelledby="axm-download-title">
          <div className="axm-wrap">
            <div className="axm-sec-head">
              <h2 className="axm-sec-title" id="axm-download-title">Download the Beta</h2>
              <p className="axm-sec-sub">
                Choose a workspace folder on first launch and build your first course. One active course is free;
                unlock more inside the app with credits or a discount code.
              </p>
            </div>
            <div className="axm-dl-grid2">
              <DownloadCard item={downloads.mac} current={os === 'mac'} alternatives={[downloads.macX64]} />
              <DownloadCard item={downloads.win} current={os === 'win'} />
              <DownloadCard item={downloads.linux} current={os === 'linux'} alternatives={[downloads.linuxDeb, downloads.linuxArm, downloads.linuxArmDeb]} />
            </div>
            <p className="axm-dl-note">
              Mac builds are ad hoc signed and unnotarized. Windows Setup is unsigned.
              Check the SHA-256 checksum before installing.
            </p>
          </div>
        </section>

        <section className="axm-section" id="workflow" aria-labelledby="axm-flow-title">
          <div className="axm-wrap">
            <div className="axm-sec-head">
              <h2 className="axm-sec-title" id="axm-flow-title">How it works</h2>
              <p className="axm-sec-sub">Four steps, guided inside the app. Everything is saved to your workspace as you go.</p>
            </div>
            <div>
              {FLOW.map((s) => (
                <div className="axm-flow-row" key={s.n}>
                  <span className="axm-flow-num">{s.n}</span>
                  <h3>{s.title}</h3>
                  <p>{s.body}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        <section className="axm-section axm-feedback-sec" id="feedback" aria-labelledby="axm-fb-title">
          <div className="axm-wrap axm-fb-grid">
            <div>
              <h2 className="axm-sec-title" id="axm-fb-title">Beta feedback</h2>
              <p className="axm-sec-sub" style={{ marginTop: 12 }}>
                Bugs, ideas, questions about your first course — all of it is read and triaged against {BETA_LABEL}.
              </p>
              <ul className="axm-fb-points">
                <li><Check /><span><strong>Steps to reproduce</strong> — what you clicked, in order.</span></li>
                <li><Check /><span><strong>Expected vs. actual</strong> — one sentence each is enough.</span></li>
                <li><Check /><span><strong>Setup</strong> — macOS, Windows or Linux, and your AI runner (Claude Code, OpenCode, Codex).</span></li>
                <li><Check /><span><strong>Course context</strong> — subject and level help prioritise fixes.</span></li>
              </ul>
              <p className="axm-fb-email">
                Prefer email? Write to <a href={`mailto:${FEEDBACK_EMAIL}?subject=${encodeURIComponent(`AcadEng Beta ${BETA_VERSION} feedback`)}`}>{FEEDBACK_EMAIL}</a> and
                attach screenshots there. Course files are never included in feedback.
              </p>
            </div>
            <FeedbackForm />
          </div>
        </section>

        <section className="axm-section" id="faq" aria-labelledby="axm-faq-title">
          <div className="axm-wrap">
            <div className="axm-sec-head">
              <h2 className="axm-sec-title" id="axm-faq-title">Beta FAQ</h2>
            </div>
            <div>
              {FAQS.map((f, i) => (
                <details className="axm-faq-item" key={f.q} open={i === 0}>
                  <summary>{f.q}<span className="axm-faq-icon" aria-hidden="true" /></summary>
                  <div className="axm-faq-answer">{f.a}</div>
                </details>
              ))}
            </div>
          </div>
        </section>
      </main>

      <footer className="axm-footer">
        <div className="axm-wrap axm-footer-top">
          <div className="axm-footer-brand">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img className="axm-foot-light" src="/brand/logo-horizontal-light.png" alt="AcadEng — The Intelligence Behind Great Teaching." />
            <img className="axm-foot-dark" src="/brand/logo-horizontal-dark.png" alt="" aria-hidden="true" />
            <p>Local-first academic studio for university instructors. Built by Dr. Lone.</p>
          </div>
          <div className="axm-footer-links">
            <div>
              <h4>Beta</h4>
              <a href="#download">Download for macOS</a>
              <a href="#download">Download for Windows</a>
              <a href="#feedback">Send feedback</a>
            </div>
            <div>
              <h4>Product</h4>
              <a href="#workflow">How it works</a>
              <a href="#faq">FAQ</a>
              <a href="/studio">Open the Studio</a>
            </div>
            <div>
              <h4>Notes</h4>
              <span>Beta {BETA_VERSION}</span>
              <span>Free: 1 active course</span>
              <span>No account required</span>
            </div>
          </div>
        </div>
        <div className="axm-wrap axm-footer-bottom">
          <span>© 2026 AcadEng — The Intelligence Behind Great Teaching.</span>
          <a href="#top">Back to top <ArrowUp /></a>
        </div>
      </footer>
    </div>
  );
}
