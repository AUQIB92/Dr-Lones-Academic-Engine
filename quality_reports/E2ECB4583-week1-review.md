# E2ECB4583 Week 1 — Process lifecycle and states: review & compile record

Artefacts:
- Slides/E2ECB4583/01-process-lifecycle-and-states.tex (+ .pdf, 28 pages)
- Notes/E2ECB4583/01-process-lifecycle-and-states-notes.tex (+ .pdf, 5 pages)
- quality_reports/E2ECB4583-week1-process-lifecycle-outline.md (Stage 1)

## Stage 3 review (checks run on the compiled artefacts)

- Citation/pedagogy proofread: every textbook page traced to a CS502 index
  for the same edition (E2ECB4583 has no supporting_books index yet; this is
  stated in the deck header, Further Reading frame, and Notes header).
  Silberschatz 8e p.101/p.103/p.110, Stallings 6e p.108/p.111/p.126/p.135/
  p.147, Bovet & Cesati Ch.3 pp.79-130 (chapter level). ps//proc/pstree
  labelled lab practice, no page claimed. No invented pages.
- Arithmetic re-checked by execution: 64-8-19-5=32 waiting (deck snapshot);
  30-3-7-2=18 waiting (GATE frame); 150-10-31-4=105 waiting (Notes
  self-check); fork counting 1->2, conditional child-only second fork
  2->3 processes/lines (simulated by execution; no C compiler in container).
- Visual audit: pdftoppm renders inspected for state diagram, fork tree,
  fork/exec listing, zombie/orphan columns, transitions table, lab commands,
  GATE frame, references, Notes p.1, fork figure, self-check/bibliography.
  No overlap or overflow; logs have 0 Overfull boxes and no undefined
  references/citations in final passes. One defect found and fixed in
  review: Notes spilled a lone bibliography entry onto a 6th page; setting
  the bibliography in \small pulls it back to 5 pages.
- Density: slide_metrics 28 frames, mean 68.2 words/frame, max 123,
  0 frames over the 2-box limit, 0 tiny-font uses. Heavy frames (>80 words)
  are 9/24 prose frames — flagged as advisory only; no frame overflows
  and the static quality gate passes, so no content auto-fix was required.
- Quality gate: `python3 scripts/quality_score.py
  Slides/E2ECB4583/01-process-lifecycle-and-states.tex` = **100/100
  (EXCELLENCE)**, 0 critical issues. Gate is >=80: PASS.

## Stage 4 compile record

- Slides: XeLaTeX x3 + bibtex between passes 1-2, --no-shell-escape,
  TEXINPUTS=../../Preambles — 28 PDF pages (453.54 x 255.12 pts), exit 0.
- Notes: XeLaTeX x2 (final), --no-shell-escape — 5 PDF pages (letter),
  exit 0. (XeLaTeX toolchain installed in-container via apt texlive-xetex
  for this build.)

## Artefact classification (Stage 5)

Student-facing (not yet published to docs/, per instruction):
Slides PDF/source and Notes PDF/source.
Instructor-only / internal: this review, the outline, .aux/.log build files.
No solution keys, handouts, lab references, or minor papers were produced
for this lecture, and nothing was copied into docs/.
