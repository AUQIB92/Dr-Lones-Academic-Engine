# AcadEng — The Intelligence Behind Great Teaching.

*Local-first academic studio (formerly Dr. Lone's Academic Engine).*

A Next.js web app + loopback daemon that lets **faculty and researchers run
courses end-to-end** — syllabus → lectures → assignments/labs → quality gate
→ publishing — **entirely on their own machine by default**. No cloud
account, no uploads, works offline. Multi-user workspaces, plans and
billing exist for institutions that self-host it; every one of them also
works locally with zero configuration.

## Start — the desktop app (no Docker, no terminal)

**For instructors: double-click the app. That's it.**

| Platform | Installer |
|---|---|
| macOS | Choose the Apple Silicon or Intel DMG and drag AcadEng to Applications |
| Windows | Download Windows Setup for x64 |
| Linux | Choose the x64 or ARM64 AppImage or Debian package |

[Download AcadEng and verify SHA-256 checksums](https://acadeng.netlify.app/#download)

For releases, run `node web/scripts/sync-installers.mjs <release-directory> <version>` from local-ui using the final GitHub asset names. Publish the matching `acadeng-v<version>` release before deploying the updated manifest.

On first launch the app creates (or lets you pick) **where your courses live** —
a workspace folder (Documents/AcademicEngine by default, scaffolded for you:
`syllabi/`, `Slides/`, `Preambles/header.tex`, …; change it any time via
**File → Open Workspace…**). Each course also gets a **course-wise folder**
`Courses/<CODE>/` (syllabus.md, slides/, notes/, assignments/, labs/,
exam-practice/, videos/, instructor/, sources/, published/) whose entries are
symlinks to the canonical folders — one source of truth, browsable per course. It then opens the studio in a native window: no
browser, no `npm start`, no ports to remember. Everything runs 100% on your
machine (loopback only); your database, uploads and secrets live in the OS
app-data folder (macOS: `~/Library/Application Support/AcadEng/studio-data/`,
Windows: `%APPDATA%\AcadEng\studio-data`, Linux: `~/.config/AcadEng/studio-data`).
On first launch after the AcadEng rebrand, existing data from the old `Acadexa` /
`Academic Engine` folders is migrated automatically.

**Same preamble as the terminal repo.** On launch the app seeds the repo's real
`Preambles/header.tex` (+ `CUL.png`, `README.md`) and `Bibliography_base.bib` into
the workspace if it is missing or still the generic scaffold — instructor-customised
preambles are never overwritten. Slides built in the app therefore compile with the
exact palette, `\coursecode{}` footer and block styling of terminal work. The macOS
shell uses `hiddenInset` traffic lights, a translucent vibrant window with frosted
sidebar, draggable titlebar, native About panel, standard Edit/View/Window menus,
and keeps the app (and local servers) warm in the Dock when the window closes.

> **First open on macOS:** builds are not notarized yet, so Gatekeeper may warn.
> Right-click **AcadEng** → **Open** once (or run `xattr -dr com.apple.quarantine "/Applications/AcadEng.app"`).
> Windows SmartScreen: **More info → Run anyway**. Signing/notarization is a release step, not a runtime requirement.

Shortcuts instructors love: `Ctrl/⌘ K` command palette (jump anywhere, do
anything), `Ctrl/⌘ J` preview panel, `Ctrl/⌘ O` workspace.

Build the installers yourself (or via the **Desktop builds** GitHub Actions
workflow, which builds all three natively):

```bash
cd local-ui
npm run desktop:install   # one time: Electron + builder
npm run pack:mac          # → desktop/dist/*.dmg   (or pack:win / pack:linux)
```

During development, `npm run desktop` launches the same shell against the
repo checkout (ports 4310/4311, hot dev data in the repo's usual places).

## Start in a browser instead (developers)

```bash
cd local-ui
npm start
```

First run installs web dependencies, builds the Next.js app, and creates the
local SQLite database (`web/prisma/studio.db`). Later runs take seconds.
Then open:

```
AcadEng Studio:            http://127.0.0.1:4310/studio/   → opens straight into your Studio (no login)
AcadEng Beta homepage:     http://127.0.0.1:4310/          → marketing page: app downloads + beta feedback
```

There is no separate SaaS console and no login wall: `/studio` opens directly into
the **Local Studio dashboard** against this machine's local workspace (an
existing local workspace is reused, or a default **Local Studio** workspace is
created on first launch). The desktop app loads `/studio` directly. Billing/license, API keys and the audit log live in
the **Workspace & Billing** tab; **AI Connections** (local Claude Code/Codex/
OpenCode detection + OpenAI/Anthropic/Gemini/Groq/OpenRouter API keys saved
encrypted per instructor profile) is its own tab; course generation runs in
the other tabs on the same page.

`Ctrl+C` stops both servers.

## Two planes, one machine

| Plane | Where | What it does |
|-------|-------|--------------|
| **Control plane (SaaS)** | Next.js `web/` + `/api/v1` + SQLite/Postgres | Accounts, workspaces & roles, courses & curriculum, sources, members/invites, enrollments, plans & quotas, API keys, generation-job queue, audit log, billing — all in the Local Studio Engine's Workspace & Billing tab (no separate console page). |
| **Execution plane (local daemon)** | Node daemon `server/` on `127.0.0.1:4311` | Runs your signed-in `claude`/`codex`/`opencode` CLIs against the repo, XeLaTeX compiles, quality scoring, safe publish to `docs/`. Textbooks in `master_supporting_docs/` and answer keys never leave the machine. SaaS jobs dispatch to it via `POST /api/dispatch` (`EXECUTION_SECRET`) with completion callbacks; invites email via SMTP when `SMTP_URL` is set, else a local outbox (<data>/outbox/*.eml). |

The browser talks only to Next.js (4310). The `/api/*` proxy injects the
daemon token server-side; `/api/v1/*` is the SaaS API (session cookie or
workspace API key). Both bind loopback only.

## Run a course end-to-end (the happy path)

1. **Open the Studio** — no sign-up or login: the local workspace opens automatically on the Free plan (one active course included).
2. **Step 1 · Syllabus** — drop a syllabus (PDF, DOCX, MD or TXT) or paste the
   text. It is parsed locally into units and topics, `syllabi/<CODE>.md` is
   written and the course folders are scaffolded. **New** (Rail / ⌘K) detaches
   from the active course and starts a clean draft — the code must be unused, a
   fresh `Courses/<CODE>/` folder and pipeline are created, and existing courses
   are never reused or overwritten. Works for new and existing
   courses (no billing quota involved — `POST /api/syllabus/preview|import`).
   **Delete active course** (trash icon beside the Active course selector,
   with confirmation) removes the currently active course: its syllabus,
   schedule & plans, slides, notes, assignments, labs, exam practice, videos,
   handouts, sources, `Courses/<CODE>/` and published docs are safely moved to
   `<workspace>/.studio/trash/<CODE>-<timestamp>/` (recoverable, with a
   `manifest.json`); other courses are untouched and the hub/`docs/` is
   refreshed when the course had published docs.
3. **Step 2 · Structure** — set how many lectures each unit gets; the
   `/lecture-schedule` skill drafts the lecture-by-lecture schedule
   (`syllabi/<CODE>-lecture-schedule.md`) inside exactly those counts:
   titles, subtopics, textbook readings and deliverables.
4. **Step 3 · Materials** — pick a lecture. **Research & plan first** runs the
   `lecture-plan` workflow (reads the syllabus + indexed textbooks, writes
   `syllabi/<CODE>-plans/<lecture>.md`: objectives, outline, smallest worked
   example, exam escalation, misconceptions, page citations), then the repo
   skills build the pack internally: `/create-lecture`, `/lecture-notes`,
   `/create-assignment`, `/lab-manual`, `/coding-assignment`,
   `/competitive-exam-questions`, `/course-explainer-video` (Prompt2Render narrated MP4), `/render-lecture-video` (TikZ sequence GIF),
   `/instructor-handout`. Progress streams in a clean card — no terminal.
   Explainer videos use a compact Prompt2Render engine bundled with the desktop
   app. The Python environment and voice models install into app data on first
   use; they stay separate from the course workspace. Provide Python and FFmpeg
   on PATH, plus a Gemini API key for visual scene generation. Set
   `PROMPT2RENDER_CODE_HOME` to use another engine checkout. The existing
   `render-lecture-video` skill remains for short silent GIFs from authored
   TikZ figure sequences.
5. **Library** (sidebar) — every material across all lectures in one place with a
   real preview (PDF / video / text), student/private badge, exact workspace path,
   **Reveal in Finder** and a PDF↔Source toggle. Materials are saved in your
   workspace folder: `Slides/<CODE>/`, `Notes/<CODE>/`, `Assignments/<CODE>/`
   (keys stay private), `Labs/<CODE>/`, `CompetitiveExam/<CODE>/`,
   `InstructorHandouts/<CODE>/`, `Videos/<CODE>/`, plus plans in
   `syllabi/<CODE>-plans/` and the schedule in `syllabi/<CODE>-lecture-schedule.md`.
   `GET /api/courses/<CODE>/library` returns the same manifest; `GET /api/workspace`
   returns the workspace root path.
6. **Step 4 · Publish** — upload the instructor **CV** (PDF / DOCX / MD / TXT) at
   the top of the step; it is parsed locally (`POST /api/cv`, no AI call) into
   `Courseware/profile.json`, a copy is saved under `docs/CV/`, and
   `docs/index.html` is generated from it as the instructor homepage (hero,
   about, experience, education, courses, research, awards, contact — same
   template as the repo's `docs/`, courseware palette). Below that: quality gate
   ≥80/100, citation grounding, auto-fix below-80, and safe student publish to
   `docs/` (keys & handouts locked out). Textbooks (for citations) are uploaded
   in the left sidebar; **Index textbook** runs `/index-textbook` in-app.
7. **Agent & model** — one unified top-bar control (no shifting): pick the agent
   (Claude Code / Codex / OpenCode) and its model + effort/variant in one dialog,
   persisted per agent. Claude Code: `--model` + `--effort`; OpenCode:
   `--model provider/model#variant` (live list from `opencode models`); Codex:
   `--model` + `model_reasoning_effort`. Empty fields use the CLI default.
8. **GitHub Pages for the course hub (real integration)** — Settings → GitHub
   Pages: sign in with the GitHub CLI (`gh auth login`) and connect with no
   token, or paste a PAT; enter `owner/repo` (optionally auto-create a public
   repo). **Build hub & publish to GitHub Pages** runs the built-in hub
   generator (`POST /api/hub/build`) which copies student-safe PDFs into `docs/`
   and writes `docs/index.html` (CV-driven instructor homepage; courseware
   landing only when no CV is on file), `docs/courses/<code>/index.html`
   (syllabus overview → unit-wise lectures, each lecture listing every
   published material: Slides, Notes, Assignment, Lab, Practice, Video) + syllabus
   copy, and `docs/assets/courseware.css` using the same scholarly field-manual
   template as the repo's `docs/` (navbar, hero, ribbon, rail items, tiles,
   footer) recoloured with the courseware palette (Oxford indigo + copper, light
   & dark — `server/hub-template.css`), then overlays `docs/`
   onto the repo's default branch (`main`) via the Git Data REST API and enables
   GitHub Pages with source **main → /docs** — exactly the repo's legacy `/docs`
   setup. **Create Courseware repo & go live**: if the repo doesn't exist it is
   created first (public, `main`, README + `.gitignore` seeded), the hub is built
   into `docs/`, committed & pushed, and Pages is enabled — one guided flow.
   Other repo files are untouched; a custom remote `docs/index.html` is
   preserved. **Publish docs/ as-is** skips the generator. Credentials stay on
   this machine (mode 0600).
9. **Toolchain setup** — first run detects missing XeLaTeX / AI runners and offers
   one-click installs with streamed logs (Homebrew / npm / winget per OS, native
   macOS admin prompt for TeX Live); skippable and always available again from
   Doctor (per-tool **Install** + **Install all missing**). `GET /api/tools/plan`,
   `POST /api/tools/install` (+ SSE events), enriched `/api/doctor`.
10. **Token & cost usage** — the top bar shows the active model (`model: auto` by
   default); click it to choose the model and effort/variant for any runner, saved
   locally per runner. Claude Code: `--model` (fable/opus/sonnet or full name) +
   `--effort` (low/medium/high/xhigh/max); OpenCode: `--model provider/model#variant`
   (models discovered live from `opencode models`); Codex: `--model` +
   `-c model_reasoning_effort=…`. Empty = the CLI's own default. `GET /api/runner-options`
   serves the catalogue.
10. **Token & cost usage** — every AI run records the runner's own token/cost
   output (Claude Code `total_cost_usd` + usage; OpenCode per-step `tokens` & `cost`;
   Codex turn usage) into `<workspace>/.studio/usage.json`. The top-bar pill shows
   `tokens · $cost`; click it (or ⌘K → Usage) for totals, breakdown by course and
   recent runs. `GET /api/usage` exposes the same ledger.
11. **Domain-agnostic** — no assumed subject, university or exam board: levels are
   Undergraduate/Postgraduate/Doctoral/Professional/Exam prep, exam alignment is
   Institution syllabus/Standardised exam/Professional certification/General, and
   prompts explicitly instruct skills to adapt to any discipline.
12. **Settings** — **Instructor** (name, position, department/institution,
   domain, email, location, website — saved to `Courseware/profile.json`, used
   as \author / \institute metadata in every generated slide, note, assignment,
   lab, exam set, video and handout prompt, and optionally applied to existing
   `.tex` sources; **CV upload + GitHub Pages homepage builder live here only**),
   AI Connections (local CLI runners + API keys) and Workspace & Billing
   (license, API keys, audit log).

## Course access

There are no subscription tiers and no account. Every local workspace gets
**1 active course included** across every creation path (Studio syllabus
import, daemon course scaffolding, Workspace & Billing course creation).
Additional paid course access is arranged directly with the developer. The
Dashboard links to `auqib92@gmail.com`. Deleting the active course frees the
included slot.

| | Free (only plan) |
|---|---|
| Price | 1 active course included; contact the developer for more |
| Workspaces / user | 1 |
| Seats | 25 |
| Generation jobs/mo | 5,000 |
| Storage | 10 GB |

Self-serve checkout is disabled. If you arrange payment directly with the
developer, any operator-issued Stripe payment is fulfilled only after a signed
`checkout.session.completed` event confirms a positive payment. Stripe event
IDs are recorded to prevent webhook retries from granting duplicate credits.

### Signed licenses for local installs

Local course access is authorized by an Ed25519 signed token tied to the
installation ID shown in **Settings → Workspace & Billing**. Editing the
local SQLite database or `.studio/license.json` cannot grant extra courses.
After securely storing the issuer's private key outside this repository,
issue an entitlement with:

```sh
COURSE_LICENSE_PRIVATE_KEY_FILE=/secure/path/course-license-private.pem \
  npm --prefix web run license:issue -- --installation-id <UUID> --extra-courses 1
```

Use `--unlimited` for unlimited course creation, or `--days <n>` for an
expiration. Give the generated token to the recipient to paste into the
Course license field in Settings. Never commit, bundle, or email the private
key. The app contains only the public verification key. Each token is bound to
one installation ID; a reinstall that removes `.studio/installation-id`
requires a replacement license.

### Hosted workspace discount codes

Instructors on the hosted SaaS can redeem a **discount code** in
**Workspace & Billing → Billing → Discount code** to unlock unlimited course
creation for that hosted workspace. This database-backed flow is separate
from local signed licenses.

Issue codes in either of two ways. Database codes must be at least 12
characters. Omitting the code generates a random 128-bit code, and new codes
are single-use by default; specify `--max N` to grant more redemptions.

```bash
# Random database code (single-use by default; the printed code is shared with its recipient)
npm --prefix web run discount:create -- --label "Faculty — unlimited courses" --days 365
# Or choose a code (12–64 characters), with an explicit redemption cap
npm --prefix web run discount:create -- FACULTY-CODE-7K2Q --label "Faculty — unlimited courses" --max 1 --days 365
npm --prefix web run discount:list
npm --prefix web run discount:deactivate -- FACULTY-CODE-7K2Q

# Or env codes in .env — SINGLE-USE: the first redemption claims the code
# in the database (maxRedemptions=1), so the same string cannot unlock
# every user. Issue one unique code per recipient:
# UNLIMITED_COURSE_CODES=FACULTY-CODE-7K2Q,GCET-CODE-3M9X
```

Run the discount-code commands against the hosted service's configured
database. Do not use local SQLite subscription fields to grant desktop access.

## API for researchers

Session cookie **or** `Authorization: Bearer sk_live_…` (workspace-scoped,
hashed at rest, revocable) against `/api/v1/...` — workspaces, courses,
curriculum, sources, jobs, billing, audit. Create keys in Workspace & Billing → API keys.

## Self-hosting / scale-out (optional, never required)

- **Database:** SQLite locally → Postgres in production by swapping in
  `web/prisma/schema.postgres.prisma` (identical models) + `DATABASE_URL`.
- **Storage:** local disk → S3/MinIO/R2 via `S3_*` env (SigV4 signer included).
- **Docker (optional, not needed for the desktop app):** `docker compose up --build`
  runs Postgres + web (control plane) for server-style deployments. The desktop
  app and `npm start` need no Docker at all. See `docker-compose.yml` header.
- The web tier is stateless (JWT sessions, externalizable DB/storage), so
  it scales horizontally behind any reverse proxy once DB/storage are external.

## Security model

- Loopback-only binds; per-launch daemon token (never in the browser);
  path-traversal guard (403) scoped to the repo root; httpOnly session
  cookies with a locally-generated persisted secret (`web/.data/auth-secret`, 0600).
- Passwords: scrypt. API keys/invites: SHA-256 hashed at rest, shown once.
  API keys cannot manage keys or other admin actions.
- Privacy classification is fail-closed: solution keys, lab references,
  handouts and minor papers are **never** copied to `docs/`.
- Runner commands: `claude -p … --output-format stream-json
  --permission-mode acceptEdits` (no `--bare`, your subscription works),
  `codex exec … --json --skip-git-repo-check --sandbox workspace-write`,
  `opencode run … --format json`. One job per course at a time.

## Verify everything

```bash
npm test                    # 92 tests: daemon security, runners, courses, schedule, skills/progress, studio plan, usage tracker, library, model/variant, github pages, courseware repo, course-wise folders, hub generator, CV profile/homepage, toolchain, desktop shell,
                            #   publish safety, free single-course license hardening, instructor profile/prompt metadata, auth/plans/S3-signing units
npm run web:build           # Next.js production build + type-check
npm start                   # in another terminal:
npm --prefix web run verify:saas   # end-to-end SaaS checks (live; set VERIFY_DISCOUNT_CODE to include discount redemption)
npm --prefix web run load:smoke    # concurrency smoke (parallel signups/courses)
npm run desktop                    # launch the desktop shell (dev mode)
npm run pack:mac                   # build the macOS .dmg (or pack:win / pack:linux)
SAAS_BASE_URL=http://127.0.0.1:4310 npm --prefix web run verify:saas
BASE_URLS=http://127.0.0.1:4310,http://127.0.0.1:4312 USERS=100 CONCURRENCY=20 npm --prefix web run load:smoke
curl -s -H "Authorization: Bearer $METRICS_TOKEN" http://127.0.0.1:4310/api/v1/metrics   # Prometheus-style gauges/counters
./scripts/backup.sh && ./scripts/restore.sh backups/studio-<ts>.sql <db>  # pg_dump + files; tested restore
```

## Layout

```
local-ui/
├── desktop/                 # ★ Desktop app (Electron): main.cjs shell, splash, workspace picker
│   ├── lib/core.cjs         #   pure helpers (ports, workspace scaffold, settings) — unit-tested
│   ├── scripts/             #   prepare-resources.mjs (standalone build) · make-icons.sh
│   └── build/icon.*         #   app icons (svg source + png/icns)
├── start.js                 # one-command browser launcher (build-once, db push, daemon + Next)
├── docker-compose.yml       # self-hosted control plane (Postgres + web [+ MinIO])
├── .env.example             # every knob, local-first defaults
├── server/                  # execution-plane daemon (runners, jobs, publish, compile)
│   └── runners/             # claude.js · codex.js · opencode.js · prompts.js
├── brand/                   # AcadEng Brand Kit (guidelines, tokens, SVG/PNG assets, showcase)
├── web/                     # Next.js 16 AcadEng studio (control + execution UI, one page)
│   ├── app/
│   │   ├── page.tsx         # Local Studio Engine — opens directly (no login); Workspace & Billing tab is the only console
│   │   ├── login/ signup/   # legacy URLs — both redirect to /
│   │   ├── api/[...path]/   # daemon proxy (token server-side)
│   │   └── api/v1/[...path]/# SaaS API (auth, workspaces, courses, billing, jobs…)
│   ├── lib/server/          # db (Prisma) · local-identity/local-license · auth-core · plans · tenancy · storage · session
│   ├── prisma/              # schema.prisma (SQLite) + schema.postgres.prisma
│   ├── scripts/             # seed.mjs · verify-saas.mjs
│   ├── Dockerfile           # control-plane image (Postgres schema)
│   └── components/          # TopBar · Rail · Roadmap · Studio · QualityView · Previewer · Dialogs · WorkspaceConsole · InstructorProfile · AiConnections
└── tests/                   # backend + SaaS-core test suites
```
