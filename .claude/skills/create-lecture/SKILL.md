---
name: create-lecture
description: Create a new Beamer lecture `.tex` from source papers and materials, with notation consistency checks and the project's preamble wired in. Use when user says "create a lecture on X", "new lecture from these papers", "start a deck on topic Y", "scaffold a new Beamer file", "build me a lecture from these PDFs". Scaffolds the full deck — NOT for compiling existing `.tex` (use `/compile-latex`).
argument-hint: "[CourseCode/Topic name], e.g. CS401/07-microprogrammed-control"
allowed-tools: ["Read", "Grep", "Glob", "Write", "Edit", "Bash", "Task"]
context: fork
disable-model-invocation: true
---

# Lecture Creation Workflow

Create a beautiful, pedagogically excellent Beamer lecture deck.

**This is a collaborative, iterative process. The instructor drives the vision; Claude is a thinking partner.**

---

## CONSTRAINTS (Non-Negotiable)

> Constraints 12–19 are the **presentation floor**. They are additive: they never
> replace, relax, or override an earlier constraint, a content invariant
> (`INV-6`/`INV-7` still stand), or a reviewer gate.

1. **Read the knowledge base FIRST** — notation registry, narrative arc, applications database
2. Every new symbol MUST be checked against the notation registry
3. Motivation before formalism — no exceptions
4. Worked example within 2 slides of every definition
5. Max 2 colored boxes per slide
6. No `\pause` or overlay commands (check project rules)
7. Transition slides at major conceptual pivots
8. Thread at least 1 running empirical application throughout
9. All citations verified against the bibliography
10. **Work in batches of 5-10 slides** — share for feedback, don't bulk-dump
11. **Quarto is outside course workflows.** Do not create, sync, or update a Quarto course mirror.
12. **Frame count is a budget, not an output — on every deck, new or redesigned.** The planned count comes from the syllabus split; ±5% is the ceiling. Write the arithmetic before drafting. A frame added for overflow is a bug — cut words, merge frames, or replace prose with a figure instead.
13. **Prose budget: aim ≤60 words of prose per frame** (diagrams, tables, code and displayed equations do not count) — an authoring target, not a gate. If an idea needs more, it is two frames; when the frame budget is fixed (a redesign), the second frame is paid for by a merge elsewhere so the count holds.
14. **A mechanism gets a figure.** State machines, protocols, schedules, traces, address translation and architectures are *shown*, not only described. Use the course KB's Visual Grammar section; on a technical deck, at least half of the technical frames should carry a diagram or a displayed derivation.
15. **Titles state the claim, not the topic** — after any genre prefix (`Worked Example:`, `Socratic Check:`), the title carries the argument: "The order of the waits decides whether it deadlocks", not "Semaphores".
16. **Legibility floor:** inside a figure or listing, `\footnotesize` is the floor — use `\dlabel{}` for diagram labels. `\tiny` and `\scriptsize` are banned anywhere in a frame.
17. **Code is a listing, not prose.** Every code block goes in `lstlisting` with `style=cs` inside a `[fragile]` frame — never a hand-built `\ttfamily` + `\hspace*` block. Code shown to students must be correct as written: no empty `catch` blocks, no `if` where `while` is required.
18. **Verify inherited numbers, never copy them.** A number carried from another deck, a previous version, or a paper is re-derived before it ships.
19. **Measure the result.** `python3 scripts/slide_metrics.py Slides/<CODE>/<lecture>.tex` reports frames, prose words per frame, diagram frames and font-floor violations. Quote those numbers rather than claiming an improvement.

---

## WORKFLOW

### Phase 0: Intake & Context (Pre-Flight Report required)

**Resolve the course code first.** `$ARGUMENTS` is `<CODE>/<Topic name>` (e.g. `CS401/07-microprogrammed-control`). If no `<CODE>/` prefix is given and it isn't obvious from context (only one course exists in `Slides/`), ask which course this lecture belongs to before proceeding — every lecture lives under `Slides/<CODE>/`, and guessing wrong means scaffolding in the wrong place.

Once `<CODE>` is known, locate `.claude/rules/knowledge-base-<CODE>.md`. If it doesn't exist, this is that course's first lecture: copy `.claude/rules/knowledge-base-template.md`, replace `[COURSE_CODE]`/`[COURSE NAME]`, and write it to `.claude/rules/knowledge-base-<CODE>.md` before continuing (see "First-lecture fallback" below).

Read the inputs, then produce a Pre-Flight Report in your response before Phase 1 starts.

Inputs to read:
- `.claude/rules/knowledge-base-<CODE>.md` — notation registry, narrative arc, applications for this course, including its Anchor Textbooks table and Visual Grammar (the approved figure for each concept class)
- `.claude/rules/content-invariants.md` — INV-1..INV-8 and INV-13 govern slide content
- `master_supporting_docs/<CODE>/supporting_books/*/index.md` (if any exist) — page-cited definitions/theorems/key-terms for this course's anchor textbooks. When a chapter is indexed, cite the specific page (per `.claude/rules/textbook-grounding.md`); when it isn't, phrase textbook-attributed claims as general/standard treatment — never invent a page number.
- Any source papers / existing slides the user provided
- The previous lecture's `.tex` in `Slides/<CODE>/` (last section + ending slide) if one exists

Required Pre-Flight Report block:

```markdown
## Pre-Flight Report

**Sources read:**
- [source 1]: [one-line takeaway — what notation, what result, what diagram]
- [source 2]: ...

**Notation registry check:**
- New symbols this lecture will introduce: [list]
- Symbols reused from prior lectures: [list, with the lecture each was introduced in]
- Conflicts detected: [none / specific clashes]

**Narrative position:** [Where does this lecture sit in the course arc? What did the previous lecture end on? What does the next lecture need you to set up?]

**Pedagogical goal:** [one sentence]

**Running application:** [which real-world example threads through this deck]

**Visual grammar:** [concept classes this lecture introduces → the approved figure for each from the KB's Visual Grammar; "new class, needs a row" where none exists yet]
```

State the pedagogical goal, get user confirmation, then proceed.

**First-lecture fallback (new course, no knowledge base yet).** If `.claude/rules/knowledge-base-<CODE>.md` was just bootstrapped from the template and still has unfilled placeholder tables (no notation registry entries, no applications, no prior lectures in `Slides/<CODE>/`), do NOT halt waiting for it. Instead:

1. Acknowledge this is the course's first lecture and the KB is empty.
2. Propose a **minimal starter knowledge base** from the user's topic: 5-8 key symbols with conventions, 1-2 running applications, a short narrative arc (intro → main idea → implications), and a starter Visual Grammar naming 3-5 concept classes this course will teach with their approved figure. Present for approval.
3. Write the approved stub into `.claude/rules/knowledge-base-<CODE>.md` so subsequent lectures in this course inherit it. Its `paths:` frontmatter should scope it to this course's Beamer slides and other active course materials — don't widen it to match other courses.
4. Continue to Phase 1.

This prevents `/create-lecture` from deadlocking for every new forker or new course.

### Phase 1: Paper Analysis (When Papers Provided)
- Split into chunks, extract key ideas
- Map paper notation → course notation
- Identify slide-worthy content
- Present summary for approval

### Phase 2: Structure Proposal
- Propose outline (5-Act or 3-Part template)
- **Compute the frame budget before drafting** (constraint 12): write the target
  frame count from the syllabus split and the arithmetic that reaches it
  (`N topics × frames/topic + openings + transitions + takeaways`). Every later
  split is paid for by a merge; the count is the number you will check at Phase 5.
- List TikZ diagrams and R figures needed — one per mechanism, using the concept
  classes named in the KB's Visual Grammar
- List new notation to introduce
- **GATE: User approves before Phase 3**

### Phase 3: Draft Slides (Iterative)
- Scaffold the file at `Slides/<CODE>/<Topic name>.tex`, with `\coursecode{<CODE>}` set right after `\input{header}` (see `Preambles/header.tex`) so the course code shows in the footer of every slide
- Work in batches of 5-10 slides
- Check notation, apply creation patterns
- Copy the canonical frame shapes from [`templates/beamer-frame-patterns.tex`](../../../templates/beamer-frame-patterns.tex) — mechanism figure, code listing, claim title, predict→answer pair — instead of re-inventing them
- Quality checks during drafting

### Phase 4: Figures & Code
- R scripts following conventions
- TikZ diagrams in Beamer source (single source of truth)
- Save RDS outputs only when needed by a requested analysis or figure workflow
- **A figure per mechanism** (constraint 14): the Visual Grammar section of `.claude/rules/knowledge-base-<CODE>.md` names the approved figure for each concept class; if a class has no approved figure yet, add one there rather than inventing an ad-hoc diagram. Reusable starting points live in [`templates/tikz-snippets/`](../../../templates/tikz-snippets/) and [`templates/beamer-frame-patterns.tex`](../../../templates/beamer-frame-patterns.tex).
- **Code blocks** (constraint 17): `\begin{frame}[fragile]` + `\begin{lstlisting}[style=cs]`. The `cs` style is defined in `Preambles/header.tex`; it sizes at `\footnotesize`, uses only palette colours, and defaults to C — add `language=Python` (or the relevant language) to the same option list for another language. Never hand-space code with `\hspace*` inside `\ttfamily`.
- **TikZ overlap audit (MANDATORY):** before compiling, run the P7 clearance audit (`.claude/rules/tikz-prevention.md`) on every diagram — each boxed node must declare explicit dimensions (P1), every diagram with ≥3 nodes must have a coordinate map (P2), and the map must be checked for: no path crossing a box except at a connection point (P7a), no label sitting on a line (P7b), labels ≥0.15 cm clear of box edges (P7c), and no curve visibly crossing its own dashed asymptote (P7d). Fix any finding before compiling. This audit is what prevents bus-through-box and label-on-arrow overlaps from shipping.
- **tikz-reviewer pass (MANDATORY, before Phase 5):** compile the deck (3-pass `xelatex`, same as Phase 5), then for each diagram added or modified this session spawn `tikz-reviewer` via `Task` (`subagent_type=tikz-reviewer`), passing the compiled `.pdf` path — the reviewer rasterizes and actually looks at the render (Pass 6) before reasoning from source, catching the class of overlap the static P7 audit above cannot (font-metric/anchor-specific collisions invisible from coordinates alone). Apply fixes and re-invoke, looping until **APPROVED**, max 5 rounds — same pattern `/new-diagram` Step 5-6 uses. If a diagram is a straight port with no changes this session, it can be skipped (it already passed this gate when first authored).

### Phase 5: Polish & Compile
- Full 3-pass compilation
- **Measure the deck:** `python3 scripts/slide_metrics.py Slides/<CODE>/<Topic name>.tex --json /tmp/<topic>.json`. Record frames, mean prose words, diagram frames, font-floor violations. Compare the frame count against the Phase 2 target: outside ±5% is a blocker, and a deck that grew in prose words is not finished.
- Run Devil's Advocate
- Run Substance Review (if domain reviewer configured)
- **Run the review fanout** — `/slide-excellence` (or at minimum `slide-auditor` + `pedagogy-reviewer`) on the compiled deck. The reviewers now carry deck-level checks (mechanism→figure, claim titles, predict→reveal, prose density), figure-collision inspection of the rasterised pages, and verbatim-block checks; do not skip them because the deck compiles.
- Update knowledge base with new notation (and any concept class whose figure was approved this lecture)
- Hand the finished, compiled deck to [`/lecture-notes`](../lecture-notes/SKILL.md) `<CODE>/<topic>` to generate the matching prose Notes, then [`/qa-notes`](../qa-notes/SKILL.md) to check Beamer↔Notes parity (loop until dry, same primitive as `/qa-quarto`)

---

## Post-Creation Checklist

```
[ ] Lecture compiles without errors
[ ] No overfull hbox > 10pt
[ ] All citations resolve
[ ] Frame count within ±5% of the planned split
[ ] Frame budget arithmetic recorded (target vs. final)
[ ] Mean prose words per frame ≤60; no frame over ~80 without a diagram, table or code
[ ] At least half the technical frames carry a diagram
[ ] No `\tiny`/`\scriptsize` anywhere in a frame
[ ] All code in `lstlisting[style=cs]` inside `[fragile]` frames
[ ] Every definition has motivation + worked example
[ ] Max 2 colored boxes per slide
[ ] 2-3 Socratic questions embedded
[ ] Transition slides between sections
[ ] At least 1 running application threaded throughout
[ ] New notation added to knowledge base
[ ] `slide_metrics.py` run and its numbers recorded
[ ] `slide-auditor` + `pedagogy-reviewer` run on the compiled deck; no unresolved deck-level finding
[ ] Session log updated
[ ] Devil's Advocate run
[ ] Lecture Notes generated (`/lecture-notes`) and `/qa-notes` parity check passed
[ ] Textbook-attributed claims traced to an indexed page, or explicitly marked general/standard treatment (not invented page numbers)
[ ] TikZ P7 audit passed: no box crossed by a path, no label on a line, labels clear of box edges, no curve crossing its dashed asymptote (see `.claude/rules/tikz-prevention.md`)
[ ] tikz-reviewer APPROVED for every diagram added or modified this session
```

## Cross-references

- [`redesign-lecture`](../redesign-lecture/SKILL.md) — improve an existing deck in place under the same presentation floor (constraints 12–19), preserving every citation and number.
- [`.claude/skills/lecture-notes/SKILL.md`](../lecture-notes/SKILL.md) — expand the finished deck into prose Lecture Notes.
- [`.claude/skills/qa-notes/SKILL.md`](../qa-notes/SKILL.md) — adversarial Beamer↔Notes parity (loop-until-dry).
- [`.claude/skills/index-textbook/SKILL.md`](../index-textbook/SKILL.md) — build the page-cited index this course's `supporting_books/*/index.md` inputs come from.
- [`.claude/skills/deploy/SKILL.md`](../deploy/SKILL.md) — optional render + publish the lecture to GitHub Pages.
- [`.claude/skills/scaffold-exercises/SKILL.md`](../scaffold-exercises/SKILL.md) — problem sets + solutions to accompany the lecture.
