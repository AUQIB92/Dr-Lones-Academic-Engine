# E2E859FEA Week 1 — Process lifecycle and states: review & compile record

Artefacts:
- Slides/E2E859FEA/01-process-lifecycle-and-states.tex (+ .pdf, 28 pages)
- Notes/E2E859FEA/01-process-lifecycle-and-states-notes.tex (+ .pdf, 5 pages)
- quality_reports/E2E859FEA-week1-process-lifecycle-outline.md (Stage 1)

## Stage 3 review (checks run on the compiled artefacts)

- Citation/pedagogy proofread: every textbook page traced to a CS502 index
  for the same edition (E2E859FEA has no supporting_books index yet; this is
  stated in the deck header, Further Reading frame, and Notes header).
  Silberschatz 8e p.101/p.103/p.110, Stallings 6e p.108/p.111/p.126/p.135/
  p.147, Bovet & Cesati Ch.3 pp.79-130 (chapter level). ps//proc/pstree
  labelled lab practice, no page claimed. No invented pages.
- Arithmetic re-checked by execution: 52-6-13-3=30 waiting; fork doubling
  1->2->4 (8 for three forks in Notes self-check); 120-8-17-2=93 waiting.
- Visual audit: pdftoppm renders inspected for state diagram, fork tree,
  fork/exec listing, zombie/orphan columns, lab commands, takeaways,
  references, Notes p.1. No overlap or overflow; logs have 0 Overfull boxes
  and no undefined references/citations in final passes.
- Density: slide_metrics mean 68.2 words/frame, max 123, 0 frames over the
  2-box limit, 0 tiny-font uses — lighter than the CS502/06 baseline
  (mean 75.7, 63% heavy, 20 tiny-font uses). Heavy frames (>80 words) are
  9/24 prose frames (welcome, roadmap, PCB, keystroke trace, fork count,
  zombie, GATE, takeaways) — flagged as advisory only; no frame overflows
  and the static quality gate passes, so no auto-fix was required.
- Quality gate: `python3 scripts/quality_score.py
  Slides/E2E859FEA/01-process-lifecycle-and-states.tex` = **100/100
  (EXCELLENCE)**, 0 critical issues. Gate is >=80: PASS.

## Stage 4 compile record

- Slides: XeLaTeX x3 + bibtex between passes 1-2, --no-shell-escape,
  TEXINPUTS=../../Preambles — 28 PDF pages (453.54 x 255.12 pts), exit 0.
- Notes: XeLaTeX x2, --no-shell-escape — 5 PDF pages (letter), exit 0.

## Artefact classification (Stage 5)

Student-facing (not yet published to docs/, per instruction):
Slides PDF/source and Notes PDF/source.
Instructor-only / internal: this review, the outline, .aux/.log build files.
No solution keys, handouts, lab references, or minor papers were produced
for this lecture, and nothing was copied into docs/.
