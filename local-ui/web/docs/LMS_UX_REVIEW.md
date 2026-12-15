# How the world's best LMSes structure instructor production — and our mapping

_Review of Canvas, Moodle, Google Classroom, Teachable and Udemy Instructor,
mapped onto Dr. Lone's Academic Engine (local-first course-material production)._

## 1. What each platform gets right

### Canvas (Instructure) — Modules Index Page
- The whole course is **one ordered outline**: Modules (units) containing typed
  items (Page, Assignment, Quiz, File, Discussion…), each with its own icon.
- **Publish state is visible at a glance** per item (green = published, grey =
  draft); a module can be published in bulk, and item state is overridden by
  module state.
- Global controls at the top: expand/collapse all, bulk publish/unpublish,
  student-progress view, **View as Student**.
- Prerequisites / sequential requirements between modules; drag-to-reorder
  modules and items; duplicate/copy module to another course.
- Instructor guidance: “leave it unpublished until all content is uploaded —
  don't let students see your instructional mess”; chunk content into modules.

### Moodle — Course index + sections
- **Left course index** lists sections and activities; your current position is
  highlighted as you scroll the centre column. Sections = weeks or topics.
- **Edit mode toggle** separates the student reading view from the instructor
  production view.
- Per-activity **completion tracking** (manual or automatic conditions) shown
  inline; **availability** per item (shown / hidden / stealth).
- Bulk edit mode for many items at once; course reuse (backup/restore/import).

### Google Classroom — Classwork + Create
- Two tabs only: **Stream** (announcements) and **Classwork** (organized by
  Topics). One big **Create** button → Assignment / Quiz / Question / Material.
- Every post supports **draft → schedule → post now**, attachments, rubrics.
- **Reuse post**: copy any assignment/material to another class with fresh
  attachment copies — the reuse economy is the killer feature.

### Teachable — Curriculum Builder + Lesson Editor
- Course = **Sections → Lessons**, managed in one Curriculum tab; inline
  creation (no page-per-section), drag-reorder, duplicate lesson/section.
- **Publish/unpublish per lesson** plus “Publish all in section” quick actions;
  unpublished = invisible to students.
- Lesson editor is block-based (text, file, video, quiz…); **in-line preview**
  of the student experience; sibling lesson navigation so creators never lose
  their place. Their redesign measured: CSAT 69→82%, time-to-publish −84%.

### Udemy Instructor — Dashboard + publish readiness
- **Backward design**: audience → learning objectives → outline → practice →
  production → publish. objectives first, always visible in the creator.
- Curriculum manager with per-lecture status; **preview lectures** before
  publishing; a publish **review checklist** (content complete, landing page,
  preview lectures chosen, quality bar) gates submission.
- Dashboard insights (enrollments, engagement, most-dropped lectures) close
  the loop: iterate where learners get stuck.

## 2. The eight convergent principles

1. **Outline-first.** The course is a navigable outline (sections → lectures),
   not a file list. Progress is read off the outline.
2. **Typed items with status at a glance.** Every item shows its type icon and
   a state (draft / ready / published / missing) without opening it.
3. **Draft → ready → published is explicit per item**, with bulk actions
   (“publish all”, “generate missing”) for the common repetitive paths.
4. **Inline, in-place production.** Create/finish content where you are;
   sibling navigation between lectures; never lose your place (Teachable's
   core lesson).
5. **Preview as student before you ship.** WYSIWYG confidence beats inspection
   of raw sources/settings (raw source stays one click away for power users).
6. **A publish-readiness checklist** computed from real state (Udemy review,
   Canvas publish states) — green checks, not opinions.
7. **Reuse and regenerate cheaply.** Duplicate/reuse across courses; in an
   AI engine the equivalent is one-click regenerate per material type.
8. **Completion visibility.** Moodle activity completion / Canvas progress =
   for a production engine, % of lectures with a complete material pack.

## 3. Mapping onto this Engine (implemented)

| LMS principle | Engine implementation |
|---|---|
| Outline-first (Canvas Modules, Moodle index) | **Course Studio**: syllabus units → lectures outline (left), always visible, current lecture highlighted |
| Typed items + status (Canvas item icons) | Each lecture shows Slides/Notes/Assignment/Lab/GATE/Video status chips everywhere (Roadmap cards, Studio outline) |
| Draft/ready/published + bulk (Canvas, Teachable) | Material states Missing → Generating → Ready (🔒 private for keys); “Generate missing materials” bulk action per lecture |
| Inline production, sibling nav (Teachable) | Production panel edits the selected lecture **in place**; Prev/Next lecture navigation; no page-per-lecture |
| View as student (Canvas, Teachable preview) | Previewer (right column) with “Preview as student” from any lecture; raw LaTeX in Inspector drawer |
| Publish-readiness checklist (Udemy review) | Checklist computed live: syllabus present, slides/notes coverage, private keys present, ≥80 quality gate, sources uploaded |
| Reuse/regenerate (Classroom reuse) | One-click regenerate per material; Quick-Generate wizard for whole new packs; Advanced Studio for stage approvals |
| Completion visibility (Moodle) | Course completion % (materials ready / possible) + per-lecture % in the outline header |

### Deliberately not copied
Grading/speed-grader, discussions, enrollments marketplace, drip scheduling —
this Engine's job is **producing** teaching material to a quality gate and
publishing student-safe files to `docs/`; delivery/grading stays with the
institution's LMS. Student-facing safety (keys never publish) replaces
Canvas's publish toggles as the one irreversible guardrail.

## 4. Resulting instructor flow

1. Open a course → outline (units/lectures) with completion %.
2. Click a lecture → production panel shows its six materials and gaps.
3. Generate what's missing (one click each, or bulk), watch stages live.
4. Preview as student in the right pane; fix via regenerate.
5. Publish-readiness checklist turns green → publish student files from the
   Quality tab. Advanced users drop into the stage-approval Studio anytime.
