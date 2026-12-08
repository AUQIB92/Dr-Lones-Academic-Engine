---
name: redesign-lecture
description: Improve an existing Beamer lecture in place — same topics, same citations, same slide count (±5%) — by cutting prose, replacing explanations with native TikZ diagrams, and deepening the technical content. Use when user says "improve these slides", "make lecture N more visual", "redesign CS502 week 13", "rebuild this deck", "the slides are walls of text", or invokes /redesign-lecture. NOT for creating a lecture from sources (use /create-lecture), NOT for compiling (use /compile-latex), and NOT for reviewing without editing (use /slide-excellence).
argument-hint: "<CODE>/<lecture> [--dry-run]"
allowed-tools: ["Read", "Write", "Edit", "Grep", "Glob", "Bash", "Task"]
context: fork
disable-model-invocation: true
effort: high
---

# Redesign Lecture

Rewrite an existing deck so the same intellectual content is delivered with less text, more visual explanation, and stronger technical depth.

**The contract is preservation, not invention.** This skill must never change what the lecture teaches, never retype a verified number, and never lose a page citation. It changes *how* the content is presented.

## Inputs

`$ARGUMENTS` = `<CODE>/<lecture>` (e.g. `CS502/13-classical-problems-monitors`).
Files: `Slides/<CODE>/<lecture>.tex`, `.claude/rules/knowledge-base-<CODE>.md`,
`master_supporting_docs/<CODE>/supporting_books/*/index.md`.

`--dry-run` stops after the audit and prints the per-frame plan without editing.

## Hard constraints

1. **Slide count within ±5%** of the original frame count. Never add a frame to hold overflow — cut words instead.
2. **Every citation survives verbatim**, including page numbers. Never invent or "round" a page reference.
3. **Every number is re-derived, never copied.** An inherited number is how a wrong one survives: in the pilot a GATE example claimed the run "never terminates" while 20 produced vs 15 consumed leaves five items and every consumer finishes. Recompute each number against its source (or the Notes), and correct the deck when the inherited value is wrong.
4. **The presentation floor in `/create-lecture` constraints 12–19 applies verbatim** — frame budget, prose budget, a figure per mechanism, claim titles, font floor, `lstlisting[style=cs]`, measurement. Those constraints are the single definition; the Phase 3 bullets below only say where to apply them during a rewrite.
5. **INV-6**: no `\pause`, `\only`, `\onslide`, `\uncover`. Progressive disclosure is done with two frames, not overlays.
6. **INV-7**: at most two coloured boxes per frame.
7. **TikZ rules P1–P7** apply (`tikz-prevention.md`): explicit node dimensions, coordinate-map comment, no bare `scale=`, directional edge labels, one picture per idea, geometric clearance.

## Procedure

### Phase 0 — Measure before
```bash
python3 scripts/slide_metrics.py Slides/<CODE>/<lecture>.tex --json /tmp/<lecture>_before.json
```
Record: frames, mean words, % frames >80 words, frames with TikZ, tiny-font uses. This is the only honest baseline.

### Phase 1 — Read, do not skim
Read the whole `.tex`, the course knowledge base (especially **Visual Grammar**), and the deck's own header comment (provenance + verified sources). Build a per-frame table:

| # | Frame title | Message it carries | Words | Verdict |
|---|---|---|---|---|
| 1 | … | … | … | keep / cut / split / diagram / merge |

Verdicts are only: **keep**, **tighten** (fewer words, same claim), **diagram** (replace prose with a figure), **merge** (two frames, one message), **split** (only when a predict→answer pair genuinely needs two frames, and a merge elsewhere pays for it).

### Phase 2 — Plan the frame budget
Produce the target frame list before writing LaTeX. Net change must land inside ±5%. Every split is paid for by a merge. Show the arithmetic.

### Phase 3 — Rewrite in batches of 5–8 frames
For each batch, in place:
- Title states the **claim**, not the topic.
- Hold the prose budget in constraint 13; if a frame still needs more, split it and pay for the split with a merge elsewhere (constraint 12).
- Mechanisms get a figure; definitions keep one crisp sentence.
- Reuse the canonical shapes in `templates/beamer-frame-patterns.tex` (mechanism figure, code listing, claim title, predict→answer pair).
- Code moves into `lstlisting` inside a `[fragile]` frame, with real indentation and a one-line comment per block.
- Keep the running example and the Socratic checks; do not soften technical edge cases.

### Phase 4 — Compile and look at every page
```bash
cd Slides/<CODE> && TEXINPUTS=../../Preambles:$TEXINPUTS xelatex -interaction=nonstopmode <lecture>.tex
BIBINPUTS=../..:$BIBINPUTS bibtex <lecture>
# repeat xelatex twice more
pdftoppm -png -r 80 <lecture>.pdf /tmp/pages/p
```
Then **read the rendered pages**. Look for: overflow past the frame, a label crossing a line, grey-on-grey, a figure that is smaller than the text it replaced, an orphan bullet. Fix, recompile, look again.

### Phase 5 — Review with the existing specialists
Dispatch the existing agents; do not re-implement them. **`slide-auditor` and `domain-reviewer` are mandatory on every redesign** — the pilot's three gating defects (a wrong GATE number, an ABBA deadlock in the second readers–writers code, and a fork index that contradicted its own figure) were all caught by these two, not by the compiler.
- `slide-auditor` — layout, overflow, listing panels that clip their code, figure labels colliding with nodes.
- `pedagogy-reviewer` — arc, worked examples, notation load, whether each mechanism actually got a figure.
- `domain-reviewer` — equations, traces, code, numbers; re-derivation of inherited values; lock-acquisition order.
- `tikz-reviewer` — mandatory whenever figures were added or moved; it looks at the render, not the source.

### Phase 6 — Measure after, and report
```bash
python3 scripts/slide_metrics.py Slides/<CODE>/<lecture>.tex \
  --baseline /tmp/<lecture>_before.json --check
python3 scripts/quality_score.py Slides/<CODE>/<lecture>.tex
```
Report before/after as a table, plus: technical corrections made, unresolved issues, and the design rubric score (legibility, diagram-over-text, one message per frame, correctness, cohort consistency — 20 points each).

**Never** report a design score you did not derive from an inspection of the rendered pages.

## Failure modes this skill exists to prevent

- A "redesign" that adds slides and calls it depth.
- Diagrams that decorate instead of explaining (an icon next to a bullet).
- Regenerated numbers that no longer match the verified trace.
- A deck that looks better in the editor and worse on a projector.
