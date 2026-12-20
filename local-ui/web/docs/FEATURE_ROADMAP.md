# AcadEng desktop feature roadmap

Proposed priorities for macOS and Windows · Repository review at 3df69b7 · 17 December 2026

**Product goal** — An instructor can turn a syllabus and trusted sources into a coherent semester, inspect one representative lecture before committing time and money, and update a single topic later without losing edits or publishing unfinished work.

The first audience is an instructor preparing a multi-unit course with lectures, exercises and assessments. Start with a database course because it exercises theory, diagrams, SQL labs and private solutions. Validate the design with a reading-intensive course before making coding workflows the default.

## What to build on

| Existing capability | Evidence in the repository | Product decision |
| --- | --- | --- |
| Shared Electron shell, Next.js Studio and local Node service | [Desktop packaging](../../desktop/package.json), [Studio entry](../app/studio/page.tsx) | Keep one workflow on both platforms. Test packaged builds separately. |
| Syllabus import, unit allocation, schedule, source indexing, lecture plans and multiple deliverables | [Studio steps](../components/studio), [runner prompts](../../server/runners/prompts.js) | Extend Materials with lecture, unit and semester scope. Keep the four existing steps. |
| Guided Studio loops over a single lecture's selected outputs. Workspace Console also offers scoped generation. | [MaterialsStep](../components/studio/MaterialsStep.tsx), [WorkspaceConsole](../components/WorkspaceConsole.tsx), [workspace API](../app/api/v1/%5B...path%5D/route.ts) | Share a single build plan and status model. Local instructors should never need to configure a team workspace to run a semester. |
| Per-course writer lock, in-memory job events, disk progress and usage tracking | [Jobs](../../server/jobs.js), [progress](../../server/progress.js), [usage](../../server/usage.js) | Keep the lock. Persist planned work and validated results so a restart is recoverable. |
| Report scoring, private file filtering, local hub and GitHub Pages | [Quality](../../server/quality.js), [course publishing](../../server/courses.js), [hub](../../server/hub.js), [GitHub](../../server/github.js) | Give every release path the same eligibility check and preview. |

## First release decision

**Enforce the publishing promise before scaling generation.** [QualityView](../components/QualityView.tsx) promises that nothing ships below 80. In a temporary workspace with a slide source, a placeholder PDF and one 42/100 report, scanQuality returned 42 and publishCourse with dryRun false copied the PDF into docs/slides/CSX. A PDF alone did not reproduce the copy. This was a local function test. No remote deployment was attempted.

A course average can also conceal one weak lecture. Use the latest applicable review of each selected output, tied to its content version. Keep course averages for reporting. Preserve the existing exclusion of keys and instructor files as a separate rule.

## The flagship experience

1. **Approve the semester.** After import, show the detected units, contact hours, outcomes, assessment dates and missing readings. Let faculty correct the outline and pin required topics. Flag impossible allocations before generating.
2. **Teach one sample.** Offer a representative lecture with slides, notes, a worked example and an exit question. Show source pages beside the preview. Save the instructor's changes to depth, notation, pacing and examples as course preferences.
3. **Choose the remaining work.** In Materials, display lectures down the left and deliverables across the top. Apply presets to a unit, then edit exceptions. Show required tools, runner, what content will be sent to the provider, estimated duration and usage. Show unknown estimates explicitly. Require approval before starting a batch.
4. **Build and review.** Allow pause after the current item, stop, resume, retry failed items and continue independent lectures. Selecting a cell opens the output, source, issues and proposed changes. Preserve approved edits.
5. **Release a week or semester.** Preview the exact student files, changes since the previous release and excluded items. Publish only the approved scope. Keep instructor materials in a separate local view.
6. **Revise next term.** Clone the course, shift dates, change readings and review only affected outputs. Preserve the prior semester and its release history.

### Example of the Materials screen

Illustrative data for a DBMS course. Each status opens the relevant action.

| Lecture | Plan | Slides | Notes | Lab | Assessment | Next action |
| --- | --- | --- | --- | --- | --- | --- |
| 01 Relational model | Approved | Approved | Approved | Omitted | Approved | Preview student files |
| 02 Joins | Approved | Edited | Ready for review | Failed | Waiting | Retry SQL lab only |
| 03 Normalization | Reading changed | Needs review | Needs review | Omitted | Waiting | Compare revised source |

If the instructor moves joins after the SQL lab, flag that the lab now requires an untaught concept. Offer to move the lab or add a short prerequisite activity. Show affected files and ask before changing them. This is the central test of whether the app understands a course across lectures.

## Proposed first 90 days

These are sequencing targets for a pilot. Staffing, provider costs and installer credentials have not been verified. Advance by passing the checks below.

| Priority and timing | Deliverable | Acceptance test |
| --- | --- | --- |
| P0 · Days 1–14 | Consistent publish rules, student preview and release manifest | A 95 and a 65 cannot average into permission to publish both. A current 80 passes. Missing or stale reviews prompt review. A valid lecture can publish alone. Direct publish, hub rebuild and GitHub staging agree. |
| P0 · Days 1–14 | Desktop first-run check and sample project | On clean Mac and Windows profiles, open a bundled course without credentials. Identify missing tools for the selected outputs, explain local versus provider processing and offer a working repair path. |
| P1 · Days 15–30 | Editable semester plan, presets and sample approval | Import a 5-unit, 30-lecture fixture. Choose slides and notes for all, labs for six and exams for two. Preview 68 requested deliverables separately from plan steps. Approve one sample and exclude its completed files from the remaining work. |
| P1 · Days 31–50 | Durable semester queue and usage controls | Quit during lecture 12, reopen and reconcile files. Resume without redoing verified outputs. Simulate provider failure, a missing compiler and a budget limit. Each has a specific recovery action. |
| P1 · Days 51–65 | Review changes and protect faculty edits | Edit a slide outside AcadEng. Regeneration shows a comparison and preserves the edit until approval. Restore a prior version. A changed source flags dependent materials only. |
| P2 · Days 66–80 | Outcome coverage and course continuity | For every required outcome show where it is taught, practised and assessed. Catch an orphan outcome, inconsistent notation and a prerequisite taught too late in seeded examples. |
| P2 · Days 81–90 | Packaged pilot and course reuse | Run the same course on macOS Apple Silicon, macOS Intel and Windows x64. Clone for a new term and confirm the original stays unchanged. Test install, upgrade, interrupted build and restore. |

### Implementation order for the first sprint

1. Add failing regression cases to [course tests](../../tests/courses.test.js) and [hub tests](../../tests/hub.test.js). Cover low, missing, superseded and stale scores, mixed lectures, private keys and previously published files still present on disk.
2. Define a review record with course ID, stable lecture ID, artifact path, content hash, score, reviewer and time. Treat historical Markdown reports as evidence for manual reconciliation when the file version is ambiguous. Provide a review path for existing courses.
3. Return eligible, blocked and private lists with reasons from one server function. Dry runs remain available. Recheck at copy time and stage the approved manifest in isolation. Test that stale files cannot reappear in a release or erase unrelated courses.
4. In Publish, link each blocker to the affected file and its review action. Let faculty explicitly select the passing subset. Keep draft previews available throughout.
5. Add a small fixture with synthetic sources and a fake runner so desktop smoke tests need no paid model. Verify paths with spaces, Unicode, Windows without symlink privileges, unavailable network and a reopened workspace. Start signing and notarization work early, before public distribution.

### How the semester queue should work

- Store a versioned plan under the workspace's private .studio directory. Give each lecture a stable ID independent of title and order. Record dependencies, input versions, requested outputs, runner settings, attempt status and verified output hashes. Exclude credentials and raw prompts.
- Let the daemon own scheduling. Both Studio and Workspace Console read the same state. Import existing schedule and progress records conservatively. A zero exit code alone cannot mark a missing PDF complete.
- Generate into staging, validate expected files and compare against the last approved version. Require explicit review for conflicts. Keep one writer per course. After interruption, reconcile incomplete work before retrying any paid request.
- Estimate from comparable completed work. Enforce limits between jobs and explain when provider billing is unavailable or an in-flight job can exceed an estimate. Never publish automatically at the end of generation.

## What could set AcadEng apart

| Feature | First useful version | How to judge it |
| --- | --- | --- |
| Evidence beside each claim | Open the relevant textbook page from a slide or solution. Mark missing evidence and distinguish page references from verified claims. | Faculty audit a sample of 20 cited claims per pilot course. Track supported, incorrect and unverifiable separately. |
| Cross-lecture review | Surface [course arc audit](../../../.claude/skills/course-arc-audit/SKILL.md) findings with links to both lectures and proposed fixes. | Count teacher-confirmed issues and false alarms. |
| Assessment rehearsal | Use [student simulator](../../../.claude/skills/student-simulator/SKILL.md) to try exercises before seeing solutions. Label findings as simulated. For SQL, compare expected results against a disposable example database. | Detect seeded ambiguous questions and incorrect keys. Require faculty approval. |
| Accessible student edition | Offer structured HTML, keyboard navigation, image descriptions, legible equations and video transcripts alongside PDFs. | Complete a sample lesson using keyboard and screen reader. Flag missing descriptions and captions. |
| Portable course package | Export a student ZIP first, then pilot one LMS import format chosen by faculty. Keep source books and solutions out of student packages. | Import into a pilot course and compare ordering, links, questions and answer visibility. |
| Accreditation evidence | Map approved outcomes to specific teaching materials, assessment items and rubrics. Reuse the repository's accreditation workflows. | A reviewer can trace a selected outcome to evidence. Keep actual attainment separate from planned coverage. |

Defer a full gradebook, student accounts, a content marketplace and additional model integrations until instructors can complete and revise a semester reliably.

## Pilot scorecard

Recruit ten instructors split across Mac and Windows, including both technical and reading-intensive subjects. Observe their first run and a revision one week later. Use opt-in local diagnostics and interviews. Collect counts and timings without course content. These are proposed targets, not measured results.

- **Primary measure** — At least 8 of 10 instructors independently approve and export a complete first unit with all requested materials reviewed.
- **First use** — Median time from syllabus import to a reviewable sample under 15 minutes on a documented runner and machine. Record installation time separately.
- **Semester reliability** — All requested items accounted for after forced restart in the 30-lecture fixture, zero duplicate verified builds and zero lost edits.
- **Release integrity** — Zero private, stale or below-threshold items in the student release test matrix.
- **Faculty value** — Compare hands-on preparation and correction time with the instructor's previous comparable unit. Target a 50% reduction with equal or better instructor-rated quality.

If the sample requires extensive rewriting, prioritize source grounding and teaching preferences before expanding batch size. If the sample succeeds but instructors abandon the semester run, inspect recovery, cost clarity and the review workload first.
