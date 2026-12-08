# Visual Layout Audit — CS301 Week 8

**File:** `Slides/CS301/08-searching-elementary-sorting.tex`
**Rendered:** `08-searching-elementary-sorting.pdf`, 52 pages, inspected as PNGs at 80 dpi (full pages) and 160–200 dpi (crops on every figure).
**Auditor:** slide-auditor. **No files were modified.** Compile state was taken as given; the shipped PDF is what was audited.
**Severity counts:** High **2** · Medium **5** · Low **5** (12 findings, 19 frame-instances).

---

### Slide: "Searching a Sequence: The Contract" (slide 7) — also slides 11, 13, 29, 30, 33, 36, 40
- **Issue:** Every `\cite` in the deck prints as a literal placeholder. Slide 7's block title ends `… Wirth Sec. 1.9.1, p. 34) [?, ?]`; slide 30's title ends `PDF) [?, ?]`; slide 13's muted line reads `([?], order-of-growth table, p. 187…)`; slide 29 reads `Knuth, TAOCP Vol. 3 [?]`. The compiled log confirms the cause: `Citation 'Karumanchi2017…' on page 7 undefined`, eleven times, closing with `There were undefined references` and `Label(s) may have changed. Rerun to get cross-references right`. The `.bbl` and `.aux` already carry all five `\bibitem`/`\bibcite` keys, so the PDF is exactly one `xelatex` pass short of resolving.
- **Severity:** High
- **Recommendation:** Run the final pass of the 3-pass sequence — `TEXINPUTS=../../Preambles:$TEXINPUTS xelatex -interaction=nonstopmode 08-searching-elementary-sorting.tex` — and re-rasterise. No source change needed. Until then, 8 frames carry a visible `[?, ?]` in the most prominent line of the most prominent box.
- **Format-specific note:** Beamer writes `\bibcite` only when the References frame's `\bibitem`s execute, which is frame 51 — so a run that ends before the third pass *always* leaves the earlier frames undefined. The References frame itself already renders correctly (slides 51–52), which is what makes the mismatch look like a content bug rather than a compile bug.

### Slide: "Bubble Sort, Drawn" (slide 37)
- **Issue:** Two FIGURE COLLISION defects in the same 0.1 cm of drawing.
  1. The swap marks are `\draw[<->, thick, color=negative] (\i*1.0+0.45, 1.62) -- (\i*1.0+0.55, 1.62)` — a 0.1 cm shaft carrying two `Latex` arrowheads of comparable length. The arrowheads collide and the four marks rasterise as red **×** glyphs, not as swap arrows. At 200 dpi they are unmistakably bow-ties/crosses; a student reads "wrong" or "crossed out", not "swap these".
  2. The marks stand on gaps `{0,1,2,4}` but one pass over `[5,2,4,6,1,3]` actually swaps at `j = 0,1,3,4`. Simulating it: `j=0` 5>2 ✓, `j=1` 5>4 ✓, `j=2` 5 vs 6 ✗, `j=3` 6>1 ✓, `j=4` 6>3 ✓. So the mark on gap 2 annotates a comparison that does not swap, and the real swap at gap 3 has no mark — while the "result" row `[2,4,5,1,3,6]`, which is correct, quietly disagrees with the marks above it.
- **Severity:** High
- **Recommendation:** Replace the stub with a short curved arrow in the gap (`\draw[->, negative] (\i+0.55, 1.75) to[out=60,in=120] (\i+0.95, 1.75)`), minimum 0.35 cm of shaft, and emit marks only where `swapped` is genuinely set. Spacing-first: the marks already sit in dead space above the row, so enlarging them costs no vertical room.
- **Format-specific note:** This is the one class of defect that coordinates cannot catch — the source reads as a legal 0.1 cm arrow; only the raster shows two arrowheads fighting for the same 2.8 pt.

### Slide: "Binary Search, Drawn: The Range Shrinks" (slide 12)
- **Issue:** The blue `mid` rule is drawn on the *right edge* of the cell it names, never through the cell. Row 1 is labelled `0..7: mid 3` but the rule is at `x=4` — the boundary between element 3 and element 4. Row 3's rule is likewise at the 2|3 boundary while labelled `mid 2`. The fourth row then draws `found at 3` as a **filled cell spanning 3..4**, in the same coordinate system where the rule for "3" was a line at 4. The same index is shown twice, once as a cell and once as a cut, so the picture does not teach the mapping index→cell it is meant to teach, and the caption "blue rule = mid" cannot repair it.
- **Severity:** Medium
- **Recommendation:** Draw the mid rule through the cell centre (`\draw[primary-blue, thick] (3.5, 2.15) -- (3.5, 2.65)`) so all four rows share the `found at 3` box's geometry, or shade the mid cell the way slide 41 shades its prefix row. One convention, applied to both the rule and the found-cell, in every row.
- **Format-specific note:** Cheapest version — give the mid cell a faint `primary-blue!15` fill and drop the rule entirely; the caption shortens to "shaded cell = mid".

### Slide: "The Square-Root Search Space, Drawn" (slide 21)
- **Issue:** The tick labels `25` and `27` are placed at `x=5.0` and `x=5.4` — 0.4 cm apart, against a `\tiny` label width of roughly 0.35 cm. They rasterise as a single crowded cluster `25 27`; at projection distance the last two ticks read as one token. Separately, the `$\lfloor\sqrt{27}\rfloor$` label is `primary-gold` (#B9975B) on white at `\tiny` — a contrast ratio of ≈2.8:1, below the 3:1 large-text floor, so the single most important annotation on the slide is its least legible element.
- **Severity:** Medium
- **Recommendation:** Drop the `27` tick and let the bar's right edge carry the range end (the comment already records 5.4 cm = 27), or move the final tick to its own row. Recolour the answer label to `primary-blue` so it reads at the same weight as the explanatory line above it.
- **Format-specific note:** If the tick set is generated from the `\foreach \x/\lab` list, deleting one pair is the whole fix — no geometry changes.

### Slide: "Counting Sort, Drawn: From Tallies to Positions" (slide 41)
- **Issue:** Two problems in a frame that is otherwise the best figure in the deck.
  1. The `value 0 … value 5` labels sit at `y=-0.65` against a prefix row whose bottom border is at `-0.1 - 0.35 = -0.45`, so their ascenders sit flush on the border they annotate — there is no clearance at all, and at 160 dpi the row's border and the labels visually merge into one element. They are also `\tiny` (6 pt).
  2. The blue caption "prefix sum = where the next occurrence of that value goes" contradicts the code on slide 40. After the prefix pass, `count[v]` is one **past** the last slot for `v`; the scatter writes with `out[--count[A[i]]]`, so it is the *last* occurrence that lands at `count[v]-1`. The bullet below the figure gets it right ("the slots 1–2 to value 2" for `count[2]=3`), so the caption and the bullet disagree with each other on the same slide.
  The tally row also has no value labels while the prefix row does, so the columns must be inferred from the row below.
- **Severity:** Medium
- **Recommendation:** Lower the label row to `y=-0.80` (the gold caption is at `-1.35`, so there is room) and use `\dlabel`. Reword to "prefix sum = one past the last slot for that value", or "…= where the *last* occurrence goes", so caption, bullet and code agree.
- **Format-specific note:** Put the value labels once, between the two rows, and let both rows share the column headers — one label band instead of two inferences.

### Slide: "The Calculator Looks Up an Identifier" (slide 4) — and "Before You Go: Predict" (slide 50)
- **Issue:** The closing `\muted` paragraph begins immediately under the last bullet with no separation, and its final line sits ≈0.35 cm above the footer line — tighter than any body frame in the deck (most end ≈0.7 cm clear). On slide 50 the `Answers:` block is four lines in the same position. Nothing overlaps and nothing clips, but the paragraph reads as appended to the bullet list rather than as a separate running-application note.
- **Severity:** Low
- **Recommendation:** Add `\vspace{-0.1cm}` above the `\muted` and trim one clause from each so the paragraph returns to three lines on 4 and slide 50 keeps its clearance. Do not shrink the font — it is already `\footnotesize` via `\muted`.
- **Format-specific note:** Both frames have slack at the top (the title-to-first-bullet gap is unmodified default); a `\vspace{-0.2cm}` after the title would buy the clearance without touching the closing paragraph.

### Slide: "Longest Common Prefix, Drawn" (slide 24)
- **Issue:** The three word labels are placed at hard-coded `x` values (3.9, 2.7, 3.9) while the rows end at different `x`. `flow`'s label hugs its four cells; `flight` and `flower` float a full cell further right. The result is a ragged label column that reads as three unrelated annotations rather than the sorted set the slide claims. The brace and its `"fl"` caption are correctly placed and well clear of the third row.
- **Severity:** Low
- **Recommendation:** Align all three at one `x` (e.g. `5.0`, `anchor=west`), which is also where the blue note stops competing with them.
- **Format-specific note:** The letters already spell the words, so the word labels can equally be dropped and the note re-anchored — one fewer label column to keep aligned.

### Slide: "Integer Square Root: Code and Predicate" (slide 20)
- **Issue:** Every comment in the block is hand-padded to one column except the first: `int isqrt(int n)` reaches its `// floor(sqrt(n)), n >= 0` one character left of the column used by `// P(mid) true`, `// mid is feasible; push right`, `// P(mid) false; push left` and `// largest feasible k`. Two millimetres of drift, invisible in the source, visible once projected next to slide 40's perfectly aligned block.
- **Severity:** Low
- **Recommendation:** Add one space to line 1 of the listing so the comment column matches its own block. Check the other seven listings the same way — slides 8, 11, 14, 23, 30, 33, 36 and 40 all align cleanly, so this is the single outlier.
- **Format-specific note:** If the deck later moves to `lstlisting`, `columns=fullflexible` plus `\tabsize` removes the manual padding class of defect entirely; inside `semiverbatim` this stays a counting exercise.

### Slide: "References I" / "References II" (slides 51–52)
- **Issue:** The bibliography is set at `\scriptsize` (6 pt at this base size) for the whole frame, including the two-line provenance note under Karumanchi and the Wirth edition note — the only prose in the deck below `\footnotesize`.
- **Severity:** Low
- **Recommendation:** Raise to `\footnotesize`; slide 51 holds four entries and slide 52 holds one, so both have room for the extra ~15% of height.
- **Format-specific note:** `[allowframebreaks]` is already set, so overflow simply continues to slide 52 — the font can be raised without a layout risk.

---

## DECK-LEVEL

| Finding | Frames affected | Severity | Recommendation |
|---|---|---|---|
| Every `\cite` prints as `[?, ?]` / `[?]`; the shipped PDF is one pass short (`Rerun to get cross-references right`) | 7, 11, 13, 29, 30, 33, 36, 40 | High | Run the third `xelatex` pass; `.bbl`/`.aux` are already correct |
| All six TikZ figures label with `\scriptsize` (via `every node/.style`) and 16 sub-labels with `\tiny`; `\dlabel` is never used (0 occurrences). The sanctioned floor inside a figure is `\footnotesize` | 9, 12, 21, 24, 31, 34, 37, 41 | Medium | Set `every node/.style={font=\footnotesize}` and replace each `\tiny` with `\dlabel{}`; the figures have horizontal slack, so no re-layout is needed |
| `primary-gold` (#B9975B) caption text on the white slide background measures ≈2.8:1 contrast — below the 3:1 large-text floor, at `\scriptsize`/`\tiny` | 21 (`⌊√27⌋`), 31 (gold = sorted prefix), 37 (6 bubbles…) | Medium | Recolour these three captions to `neutral` or `primary-blue`; keep gold for emphasis on navy, where it reads correctly (title page, section dividers) |
| Comment columns are hand-padded with spaces inside `semiverbatim`; the alignment holds on 8 of 9 listings and drifts by one character on the ninth | 8, 11, 14, 20, 23, 30, 33, 36, 40 | Low | Fix slide 20's first line; if listings grow, migrate to `lstlisting` with a fixed comment column |
| Closing `\muted` paragraphs sit 0.3–0.4 cm from the footer, tighter than any body frame, with no separation from the list above | 4, 50 (38 and 48 approach the same limit) | Low | `\vspace{-0.1cm}` before the paragraph plus a one-clause trim |
| Cell geometry in the drawn-sort family is *consistent* (0.9 × 0.7 cm cells on a 1.0 cm pitch, slides 31/34/37) and inconsistent only in the one figure that uses a different coordinate system (slide 41 uses 0.9 × 0.7 on 1.0 pitch too, but in a 6-column value axis) | — | — | No action; recorded because "same object at a different geometry" is the deck-level check most likely to fire on a sort-trace deck, and it does not |

**Checked and clean (no finding):**
- **Overflow:** zero `Overfull \hbox` in the log; every one of the 9 tables fits inside the ≈13.5 cm text width (the widest, slide 29's `p{2.6}+p{4.6}+p{4.6}` grid, measures 13.07 cm including column seps), and no code line crosses its shaded panel on any of the 8 listing frames.
- **Verbatim clearance:** no listing reaches the footer; the tightest (slide 11) leaves ≈1.5 cm.
- **Box fatigue:** 23 boxes over 47 content frames, never two on one frame (max one `block`/`alertblock`/`exampleblock` per frame).
- **Overlay policy:** zero `\pause`/`\onslide`/`\only`/`\uncover` — compliant with `no-pause-beamer.md`.
- **Transitions:** four `\transitionslide` beats at the four act pivots (5, 17, 26, 45) plus four `\sectiondivider`s — no missing pivot marker.
- **Semantic colour:** `\good`/`\bad` used consistently on the binary contrasts (best/worst, stable/not stable, adaptive/not adaptive) across slides 8, 32, 35, 38, 42, 47.
- **Watermark:** the `Concepts That Click` diagonal is present on the light frames at 5.5% opacity and was *not* reported as an overlap anywhere in this audit.

---

## META — how the criteria generalised to this deck

**Criteria that fired falsely, or needed guarding against:**

1. **The watermark.** `\SetWatermarkText{Concepts That Click}` prints diagonally across slides 4, 13, 21, 29, 31, 32, 37, 43, 47 — it crosses body text, table rules and figure cells on at least eight frames. The explicit exclusion held: it was filtered in every case, including slide 29 where it crosses the table's `idea` column and slide 13 where it crosses the `Sedgewick` line. Without that carve-out this audit would have produced 8–12 phantom "ghost glyph behind text" findings.
2. **`\footnotesize` used legitimately.** Nine tables are wrapped `{\footnotesize …}` and every listing frame opens with `\footnotesize` (the header's `basicstyle=\ttfamily\footnotesize` agrees). Read as an "inline font-size override", that is 17 false positives. Under the corrected wording — `\footnotesize` is the *floor* inside a figure or listing, only `\tiny`/`\scriptsize` are banned — all 17 clear and the only font finding is the genuinely sub-floor `\tiny`/`\scriptsize` label set in the figures. The criterion is now correctly scoped; the `\scriptsize` bibliography (slides 51–52) is the one case that survives, because it is prose, not a figure.
3. **Tables that *are* the mechanism.** Slides 21 (`k / k² / P(k)`), 29 (idea/signature), 38 (case/comparisons), 41 (tally/prefix), 43 (the four-sort matrix) are the argument, not decoration — the "read the table as a workload guide" bullet on 43 is literally the lesson. None of them overflowed, so nothing needed saying; but the checklist has no bullet for "a dense table is correct here, do not recommend converting it to bullets", and a stricter reading of BOX FATIGUE or LAYOUT could have pushed for exactly that. Worth an explicit "a table that carries the mechanism is not a layout problem" line next to the `Concepts That Click` carve-out.
4. **Negative `\vspace`.** Eight uses (`5 × -0.1cm`, `2 × -0.4cm`, `1 × -0.45cm`). The "`\vspace{-Xem}` overuse" bullet could fire on the count alone; each is a single gap-closer directly under a figure, never stacked, and the frames do not crowd. No finding — a counter-based rule would have been wrong here.
5. **`\texttt` pseudocode in a `block`.** The new bullet ("pseudocode set as inline `\texttt` where a listing would hold the shape") does not apply: this deck has nine real listings and uses inline `\texttt` only for single tokens (`A[i]`, `head`, `mid`). The distinction held cleanly.

**Criteria that fired truly — and only because the pages were rasterised:**

- **"An arrow drawn shorter than its own arrowhead"** (slide 37) is the generalisation win. In source it is an unremarkable 0.1 cm `<->`; only the PNG shows both arrowheads consumed by each other, and only the trace reveals that two of the four marks sit on the wrong gaps. No coordinate check would have surfaced either half.
- **"A label sitting on the border it annotates"** fired literally on slide 41, where the `value 0…5` labels are flush against the prefix row's bottom rule.
- **"A label centred on a boundary so half hangs outside the box"** nearly fired on slide 12, but needs one word of widening: the defect there is a *marker* (the blue `mid` rule) sitting on a boundary while naming the cell on the left, not a label overflowing a box. As written, a strict reader could pass slide 12 — I am reporting it as a Medium under the spirit of the bullet. Suggest extending the wording to "a marker or label placed on a boundary while naming one side of it".
- **"A trailing citation inside a coloured title, rendered in a colour that disappears against it"** — half fired. The colour half did *not*: `[?, ?]` is white on navy and reads perfectly well. What actually fired is the *content* — the citation is a broken placeholder. The bullet is colour-centric, so a literal application would have passed a High-severity defect on 8 frames. The section should also own "a reference fragment inside a coloured title that no longer says anything", which is what a one-pass-short compile produces.

**Inapplicable on this deck (Beamer, no Quarto mirror):** ENVIRONMENT PARITY, IMAGE & FIGURE PATHS, PLOTLY CHART QUALITY, and the Quarto-specific spacing bullets (`fig-align`, negative heading margins, `.smaller`). Every figure here is inline TikZ — no external SVG or PDF reference exists to break on deployment — so the path checks had nothing to inspect. Reporting "not applicable" rather than silence, per the report-format rule.
