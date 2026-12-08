---
name: visual-audit
description: Adversarial visual-layout audit of a Quarto `.qmd` or Beamer `.tex` deck. Flags overflow, font inconsistency, box fatigue, spacing, and alignment issues. Use when user says "visual audit", "check the layout", "does this overflow?", "look for visual issues", "audit the slides", or after reworking a deck's appearance. Does NOT check writing or pedagogy — pair with `/proofread` or `/pedagogy-review`.
argument-hint: "[QMD or TEX filename]"
allowed-tools: ["Read", "Grep", "Glob", "Write", "Task"]
---

# Visual Audit of Slide Deck

Perform a thorough visual layout audit of a slide deck.

## Steps

1. **Read the slide file** specified in `$ARGUMENTS`

2. **For Quarto (.qmd) files:**
   - Render with `quarto render Quarto/$ARGUMENTS`
   - Open in browser to inspect each slide

3. **For Beamer (.tex) files:**
   - Compile and check for overfull hbox warnings
   - Rasterise every page (`pdftoppm -png -r 80 <file>.pdf /tmp/pages/p`) and look at the renders — coordinates alone do not reveal a label on a line or an arrowhead inside a node

4. **Audit every slide for:**

   **OVERFLOW:** Content exceeding slide boundaries
   **FONT CONSISTENCY:** Inline font-size overrides, inconsistent sizes (inside figures, `\footnotesize` is the floor — `\tiny`/`\scriptsize` are banned)
   **BOX FATIGUE:** 2+ colored boxes on one slide, wrong box types
   **SPACING:** Missing negative margins, missing fig-align
   **LAYOUT:** Missing transitions, missing framing sentences, semantic colors
   **VERBATIM / MONOSPACE:** Code or bit patterns extending past their panel, a comment wrapped mid-phrase, hand-spaced `\hspace*` where a listing belongs
   **FIGURE COLLISIONS:** Labels overlapping, a label on the line it annotates, an arrowhead swallowed by its node, the same object drawn at a different geometry on consecutive frames

   The `slide-auditor` agent owns the detailed checklist — read its `VERBATIM / MONOSPACE` and `FIGURE COLLISIONS` sections rather than relying on this summary.

5. **Produce a report** organized by slide, plus a **DECK-LEVEL** section for findings that span frames (severity and recommendations). State explicitly when there are no deck-level findings.

6. **Follow the spacing-first principle:**
   1. Reduce vertical spacing with negative margins
   2. Consolidate lists
   3. Move displayed equations inline
   4. Reduce image/SVG size
   5. Last resort: font size reduction (never below 0.85em)
