# Slide enhancement → permanent defaults

**Date:** 2026-12-07
**Scope:** promote the tested slide-enhancement improvements into `/create-lecture`,
templates, and reviewer criteria. No new slide system, no theme change, no quality
gate relaxed, no slide-count inflation.

---

## 1. Decision — what becomes a permanent default

| Improvement | Now lives in | Why it is reusable | Evidence from the test |
|---|---|---|---|
| **Slide-count preservation** (±5%, plan the budget before drafting) | `create-lecture` constraint 12, Phase 2/5, checklist; `redesign-lecture` hard constraint 1; `slide_metrics.py --check`; both reviewer agents | It is a property of every deck, new or redesigned, and stops "depth" being faked by adding frames | Pilot CS502/13: 37 → 36 frames (−2.7%), `--check` exits 0; CS401/05 and CS301/08 measured at 38 and 51 frames against 38 and 52 PDF pages |
| **Prose budget** (aim ≤60 words/frame; no >80 without a diagram/table/code) | `create-lecture` constraint 13 + checklist; pedagogy-reviewer prose-density check | Authoring target that generalises across topics; the reviewer is told not to invent a numeric gate | Pilot mean 84.8 → 76.3, heavy frames 25/33 → 15/32; older decks measure 91.8 and 116.0, so the target is meaningful and not already met |
| **Mechanism → figure** | `create-lecture` constraint 14; `knowledge-base-template.md` §12; CS401/CS301/CS502 KBs; pedagogy-reviewer; slide-auditor | Every technical course has concept classes that need a picture; the KB names the approved picture per class | CS301/08 has a figure per mechanism; CS401/05 has a real gap (single-bus timing is prose-only) — the check discriminates |
| **Claim titles** | `create-lecture` constraint 15; pedagogy-reviewer (with ownership rule) | Generalises to every deck; stops topic labels masquerading as claims | Pilot titles rewritten to claims; both test decks produced specific retitle candidates without duplicating other findings |
| **Legibility floor** (`\footnotesize`; `\tiny`/`\scriptsize` banned; `\dlabel{}`) | `create-lecture` constraint 16; `header.tex` `\dlabel`; slide-auditor (body vs figure distinction) | The projector does not care what the topic is | CS401/05: 15 sub-floor uses; CS301/08: 25 uses, 0 `\dlabel` — exactly the pre-existing debt the rule targets |
| **Code is a listing** (`lstlisting[style=cs]`, `[fragile]`) | `create-lecture` constraint 17; `header.tex` `listings` style; new frame-pattern template | Reusable for every code-bearing CS deck | Pilot has 10 listing frames; CS301/08 has 9 listings and 0 hand-spaced blocks, confirming the distinction |
| **Re-derive inherited numbers** | `create-lecture` constraint 18; domain-reviewer | Number errors survive across decks; re-derivation is topic-independent | Domain review re-derived 67 CS301 claims and 17 CS401 claims; it caught 9 inherited failures and confirmed 58 passes |
| **Measure the result** | `create-lecture` constraint 19; `scripts/slide_metrics.py`; `slide-excellence` pre-flight | A number is checkable; an impression is not | `--check` catches frame drift, prose growth and diagram loss; the test found and fixed a transition-frame counting bug |
| **Deck-level reviewer checks** | slide-auditor (deck-level section, verbatim, figure collisions); pedagogy-reviewer (5 checks + guardrail); domain-reviewer (code↔figure, lock order) | Findings that span frames were previously invisible to per-slide review | The two test topics surfaced real deck-level defects (stale citations, `\scriptsize` sweeps, bimodal fill, wrong swap marks) |
| **Rasterise and look** | slide-auditor, redesign-lecture Phase 4, visual-audit | Coordinates cannot reveal a label on a line or an arrowhead inside a node | Two arrowhead/swap defects were visible only in the PNG renders |
| **In-place redesign contract** | `/redesign-lecture` (new skill) | A rewrite must preserve provenance; it is the opposite contract to scaffolding a new deck | Pilot 13 rebuilt without losing a citation or number |
| **Canonical frame shapes** | `templates/beamer-frame-patterns.tex` (new) | Stops each author re-inventing the same four shapes | The template compiles (5 pages) and scores 100/100 |

### Explicitly **not** promoted

- CS502's concept→figure table, pilot targets (≤55 words) and pilot-specific
  numbers stay in `knowledge-base-CS502.md` / the plan. They are course evidence,
  not global rules.
- No new threshold in `quality_score.py`; no CI gate on design metrics (existing
  decks would fail on pre-existing debt, which would weaken trust in the gate).
- No `\pause`/overlays; INV-6 stands. No Quarto course mirrors.
- The `/redesign-lecture` skill stays a separate skill: merging it into
  `/create-lecture` would blur "scaffold from sources" vs "rewrite without
  inventing".

---

## 2. Files changed and why

### 2.1 Instructions (authoring)

| File | Change | Why |
|---|---|---|
| `.claude/skills/create-lecture/SKILL.md` | Added constraints 12–19 with an additive-floor note; Phase 0 reads Visual Grammar; Pre-Flight reports concept classes; Phase 2 writes the frame-budget arithmetic; Phase 3 points at the frame-pattern template; Phase 4 points at Visual Grammar and `lstlisting[style=cs]`; Phase 5 measures, runs the review fanout, updates the KB; checklist gained 7 measurable items; cross-reference to `/redesign-lecture` | This is the single source of the presentation floor. The old flow had no frame budget, no density measurement, and no review step for deck-level defects |
| `.claude/skills/redesign-lecture/SKILL.md` | Fixed description typo; removed duplicated ≤60-word restatement (now references constraint 13); points at the canonical frame shapes; clarified that constraints 12–19 are the single definition | Prevented the redesign skill from becoming a second, drifting rulebook |
| `.claude/skills/visual-audit/SKILL.md` | Added rasterise step; named verbatim, figure-collision and deck-level classes; defers detail to the slide-auditor agent | The wrapper was understating the reviewer it launches |
| `.claude/skills/pedagogy-review/SKILL.md` | 13 content patterns **+ 5 deck-level checks**; summary reports each | The old wrapper said "13 patterns" and hid the new deck-level work |
| `.claude/skills/slide-excellence/SKILL.md` | Runs `slide_metrics.py` in pre-flight; updated Agent B description; synthesis gains a Deck Metrics line and a Deck-Level Checks table | The combined review now reports the same numbers instead of asserting quality |

### 2.2 Reviewer criteria

| File | Change | Why |
|---|---|---|
| `.claude/agents/slide-auditor.md` | New VERBATIM/MONOSPACE section (incl. unresolved `[?]` citations); FIGURE COLLISIONS section with a measurement threshold (≥1 mm label clearance, ≥2 mm panel clearance); DECK-LEVEL section and report table; body-text vs figure `\footnotesize` distinction; mechanism-table carve-out in both directions; frame-budget guardrail on split recommendations | Every addition came from a real finding or a measured false positive in the two-topic test |
| `.claude/agents/pedagogy-reviewer.md` | 5 deck-level checks (mechanism→figure, claim titles, predict→reveal, one running instance, prose density); Visual Grammar awareness; Pattern 5 marked N/A for Beamer; frame-budget recommendation guardrail; table-as-mechanism in both directions | The test showed Pattern 5 produced a phantom violation on `.tex`, and the table carve-out only worked one way |
| `.claude/agents/domain-reviewer.md` | Re-derive inherited numbers; code↔figure index check; concurrency acquisition order; `if` vs `while` check | Generalised from the pilot's three gating defects; test confirmed the checks are applicable to hardware traces and correctly inapplicable to single-threaded algorithm decks |

### 2.3 Knowledge bases and templates

| File | Change | Why |
|---|---|---|
| `.claude/rules/knowledge-base-template.md` | New `§12 Visual Grammar` (concept-class table + figure-specific rules); change log renumbered to §13; operating contract reads §12; figure-specific rules point to `/create-lecture` constraints 12–19 instead of restating the floor | New courses inherit the grammar automatically. The rules dedupe pass keeps one definition of the floor |
| `.claude/rules/knowledge-base-CS502.md` | Trimmed the Visual Grammar rule list to course-specific figure semantics; points at constraints 12–19 | Removed duplication created when the floor became global |
| `.claude/rules/knowledge-base-CS401.md` | Added `Visual Grammar` section (6 concept classes); added `SELA/SELB/SELD` and `A` (address field) symbols; aligned `d` vs `disp` | The test reviewer flagged these as missing; the KB now matches the deck and the syntax `04` already taught |
| `.claude/rules/knowledge-base-CS301.md` | Added `Visual Grammar` section (7 concept classes) | Same reason, for the data-structures course |
| `templates/beamer-frame-patterns.tex` | **New** compilable template: claim-title + mechanism figure, `lstlisting[style=cs]`, predict→answer pair, legibility-floor figure | Reusable starting point for every new deck; also a preamble smoke test |
| `templates/tikz-snippets/README.md` | Added slide-level style table (`cs-node`, `cs-bar`, `cs-arrow`, `cs-flow`, `cs-callout`, `\dlabel`), listing style, pointer to the frame template; fixed the stale "once TX2 ships" sentence | Discoverability; the styles already exist in `header.tex` |
| `templates/quality-report.md` | Optional slide-design rubric (5 × 20) and deck-metrics block | Makes the design score a recorded number, not a claim |

### 2.4 Tooling and surface sync

| File | Change | Why |
|---|---|---|
| `scripts/slide_metrics.py` | **New** (from the tested batch) + fixed frame counting: title, `\transitionslide` and `\sectiondivider` slides now count as frames, and transitions no longer inflate "diagram frames"; docstring states the page-vs-frame caveat | Without this fix the ±5% slide-count gate undercounted frames and overcounted diagrams; the pilot's 37→36 now matches the PDF |
| `CLAUDE.md` | Added the `slide_metrics.py` command | Discoverability; no rule duplication |
| `README.md`, `guide/workflow-guide.qmd`, `docs/workflow-guide.html`, `templates/skill-template.md` | Skill count 78 and `build-talk-deck` row | `check-surface-sync.sh` was failing on the untracked skills |
| `Slides/CS502/13-classical-problems-monitors.tex` | Header comment corrected to 37 → 36 frames (counting title/transition slides) | The pilot annotation was ambiguous about frames vs pages |
| `quality_reports/plans/2026-12-07_slide-defaults-integration.md` | **New** plan | Records the decision and verification plan |
| `quality_reports/CS401_05-*`, `CS301_08-*` reports | **New** review artifacts | Evidence for the two-topic generalisation test |

### 2.5 Pre-existing tested-batch changes left intact (not authored here)

`Preambles/header.tex` (listings `cs`, `\dlabel`, `cs-*` styles), the untracked
`/redesign-lecture` and `/build-talk-deck` skills, `Bibliography_base.bib`
(edition fixes), `Slides/CS502/13` rebuild + PDFs (`13`, `14`, `CS401/03`),
`docs/courses/cs502/index.html`, `docs/assets/site.css`,
`syllabi/CS502.videos.yaml`, `.github/workflows/gates.yml`,
`docs/a11y-baseline.json`, `scripts/check-a11y.py`,
`scripts/render-course-videos.py`, `presentations/`,
`.claude/skills/publish-course-hub/SKILL.md`.

---

## 3. Verification

### Compilation

| Deck | Command | Result |
|---|---|---|
| CS401/05 | xelatex → bibtex → xelatex ×2 | exit 0, 38 pages, 0 undefined refs, 0 `[?]`, 0 overfull > 10 pt |
| CS301/08 | xelatex → bibtex → xelatex ×2 | exit 0, 52 pages, 0 undefined refs, 0 `[?]`, 0 overfull > 10 pt |
| `templates/beamer-frame-patterns.tex` | xelatex | exit 0, 5 pages, 0 overfull — exercises `\dlabel`, `cs-*`, `lstlisting[style=cs]` |

The committed PDFs for CS401/05 and CS301/08 were one pass stale and still print
`[?]`; a fresh 4-pass build resolves them (verified). I restored those PDFs after
testing to avoid unrelated date/footer binary churn; the source-level compile
passes. This stale-artifact finding is recorded, not silently fixed.

### Metrics and scores

| Check | Result |
|---|---|
| Pilot CS502/13 `--baseline --check` | exit 0; 37 → 36 frames, mean 84.8 → 76.3, heavy 25 → 15, diagram frames 3 → 16, code frames 0 → 10, tiny fonts 3 → 0 |
| CS401/05 | 38 frames, mean 91.8, 5 diagram frames, 15 sub-floor fonts, 0 frames >2 boxes |
| CS301/08 | 51 frames (52 PDF pages due to `allowframebreaks`), mean 116.0, 8 diagram frames, 25 sub-floor fonts, 0 frames >2 boxes |
| `quality_score.py` | CS401/05 80/100 PASS, CS301/08 100/100, CS502/13 100/100, frame-pattern template 100/100 |
| `check-surface-sync.sh` | exit 0 (24 count assertions + 2 table counts) |
| `check-palette-sync.sh` | exit 0 |
| `git diff --check` / `py_compile` | clean |

### Two-topic review test

| Deck | Reviewers | Outcome |
|---|---|---|
| CS401/05 (hardware) | slide-auditor, pedagogy-reviewer, proofreader, domain-reviewer | 13 visual + 12 pedagogy + 34 proofread + 17 domain claims; reviewers confirmed the new checks fired on real defects and identified false positives now fixed in the criteria |
| CS301/08 (algorithms) | same four | 12 visual + 3 pedagogy + 38 proofread + 67 domain claims; the deck-level checks caught stale citations, wrong swap marks, wrong slot mapping, and a violated predict→reveal set |

### What the test changed in the criteria (generalisation fixes)

1. `slide_metrics.py` frame counting corrected (transitions/title/divider).
2. Figure-collision decisions now need a measured gap; otherwise long justified
   lines generate false positives.
3. The "table that *is* the mechanism" carve-out now states both directions (a
   table *standing in for* a required figure is still a finding).
4. Pattern 5 is explicitly N/A for Beamer (overlays banned), routed to
   predict→reveal.
5. A missing Visual Grammar section is a KB gap, not a deck defect.
6. Unresolved `[?]` citations are owned by the verbatim/monospace section.
7. Both reviewers now respect the ±5% frame budget when recommending a split.

---

## 4. Pre-existing defects found but not fixed (outside this integration)

- **CS401/05**: Hamacher Ch. 7 mis-citation (addressing modes are Ch. 2; Ch. 7 in
  the 6th ed. is I/O); Week 4 `SELA`/`SELB` single-bus model conflicts with Week
  5's one-driver rule; the Hamacher bib `note` leaks internal edition housekeeping
  onto the References slide; shipped PDF is one pass stale.
- **CS301/08**: bubble-pass swap marks wrong (marks `{0,1,2,4}`, true set
  `{0,1,3,4}`); binary-search drawn trace has an unreachable `[0..7]→[0..3]`
  transition; counting-sort slot mapping; selection-sort swap count contradicts
  the code; "all three are Θ(n)" contradicts Week 2; "insertion is the only
  linear-best-case sort" contradicts the deck's own bubble bill; shipped PDF is
  one pass stale.
- **Both shipped PDFs**: one XeLaTeX pass short; fresh build verified clean.

These are content fixes for the owning lectures, not defaults, and were left
outside this change.
