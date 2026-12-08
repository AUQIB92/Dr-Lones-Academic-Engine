# Visual Layout Audit — `Slides/CS502/14-deadlock.tex`

**Deck:** Deadlock: Model, Prevention, Avoidance, Detection, Recovery (Lecture 14, CS502 Unit II, Lecture 5 of 5)
**Artifact audited:** `Slides/CS502/14-deadlock.pdf` — 33 pages, 160 × 90 mm (16:9), compiled 2026-12-07 23:43, md5 `da8c09d4bfe0ac2d385277da4a6f1f12`
**Mode:** read-only visual audit. No file was modified.
**Pass 2:** re-audit of the rebuilt PDF (2026-12-07 23:51) — see *Pass 2 verification* at the end. Verdict: **APPROVED**, no High/Medium open.

## Method

- Rasterised **all 33 pages** with `pdftoppm -png -r 100` (`630 × 355 px`) and inspected every page.
- Re-rasterised at `-r 200` (`1260 × 709 px`) to **measure** margins, radii and clearances. Scale: **7.874 px = 1 mm**.
- Every collision below is decided by measurement, not impression. Thresholds applied: **≥ 1 mm** label-to-border clearance, **≥ 2 mm** panel-to-panel clearance. Measured gap is quoted for each flagged item; items that clear the threshold are recorded as such and are **not** listed as collisions.
- Figure geometry was cross-checked against the per-frame coordinate maps in the `.tex` comments, so a reported gap is the gap the source actually produces.

---

## Findings

### Slide: "Two processes can freeze while every lock is correct" (slide 4)
- **Issue:** The muted citation now wraps so that it occupies the whole third line alone, centred, under a two-line body: *"Silberschatz et al., Ch. 7 §7.1, p. 283."* The paragraph reads as body text plus a detached grey line.
- **Severity:** Low
- **Recommendation:** Start the citation on a line of its own by design (`\par\smallskip\muted{…}`) so the break is intentional, or drop one clause ("the office") so the citation returns to the tail of line 2. No font change needed.

### Slide: "A resource is requested, used, then released" (slide 5)
- **Issue:** The citation splits mid-phrase across the last two lines: line 3 ends with *"Silberschatz et al.,"* and line 4 is only *"Ch. 7 §7.2, pp. 283–284."* A lone centred line carrying the citation remainder reads as an orphan.
- **Severity:** Low
- **Recommendation:** Shorten the body by ~8 words (e.g. drop "printers, tape drives, memory frames, CPU cores" to "printers, tape drives, memory frames") so the citation closes line 3, or move the citation to its own intentional line.

### Slide: "Free = total − held: zero free and every request positive is deadlock" (slide 10)
- **Issue:** **Instance dots collide with the resource box's top border.** All three dots sit **0.25 mm** above the top border (border row 155, dot ink rows 158–167 → 2 px of background between them). At 100 dpi the dots read as threading the border line rather than sitting inside the box.
- **Severity:** Medium
- **Recommendation:** Raise the box, not shrink the type: set the resource node to `minimum height=1.1cm` (top edge then 1 mm clear of a dot placed at y=1.95), or move the dots to y=1.86 and let the label sit lower. Give the dots **≥ 1 mm** clearance from the top border and **≥ 1 mm** from the label's cap height.

### Slide: "Ordering resources makes a backward request impossible" (slide 16)
- **Issue:** **The backward edge is drawn on top of the resource boxes' bottom borders.** The red dashed arrow runs from `r3.south` to `r1.south`, i.e. along `y = −0.4 cm` — which *is* the bottom border of R1, R2 and R3. Measured: the box bottom border is row 332 and the red dashes occupy rows 332–334, so the red stroke replaces the border across the full width of all three boxes. Each box's bottom edge is therefore rendered as a red dashed line and reads as part of the arrow, not as the box boundary.
- **Severity:** **High**
- **Recommendation:** Offset the arc clear of the boxes: draw it at `(r3.south) ++(0,-0.45)` → `(r1.south) ++(0,-0.45)` with the label `below` at a further −0.15 cm. That gives ≥ 1.5 mm from the nearest border and ≥ 1 mm to the box borders above it. Keep the same arrowhead and dash pattern — the geometry, not the styling, is wrong.
- **Also in this figure:** the label *"forbidden: lower after higher"* sits **0.5 mm** below the boxes' bottom border (label ink starts at 42.16 mm, border at 41.66 mm) — under the 1 mm label threshold. The same offset that fixes the arc fixes this.

### Slide: "Safety is a guarantee about the future, not the present" (slide 17)
- **Issue:** The gold arrow inside the *safe* ellipse (`(0.8,0) → (1.5,0)`) is **unlabelled** and terminates inside the *unsafe* ring with no target. Its meaning ("a request that crosses the boundary") exists only in the right-column prose, so the arrow cannot be decoded from the figure.
- **Severity:** Low
- **Recommendation:** Label it (`\dlabel{request}` above the shaft) or delete it and let the prose carry the idea. It is short enough (7 mm) that a label above it clears both ellipse strokes.

### Slide: "A greedy finish order proves the state safe" (slide 20)
- **Issue:** The five-badge strip under the table **duplicates the table**: the badges repeat *Process chosen* and the `\dlabel` under each badge repeats *Work after*. Both columns already appear in full in the table directly above.
- **Severity:** Low
- **Recommendation:** Keep the table (it is the mechanism) and delete the `\w` Work-after labels under the badges, leaving the prose to state the values. That removes the duplication and buys ~0.8 cm of vertical space without changing the frame count. Do **not** convert the table to bullets — the table is the lesson here.

### Slide: "P1's request passes all three checks" (slide 21)
- **Issue:** **The green "yes" labels are wedged between the boxes.** The inter-box gap is 5.4 mm, but "yes" is ~4 mm of ink and sits **0.8 mm** from the box border on each side (box border 58.9 mm / label 59.7–63.5 mm / next border 64.3 mm). At 100 dpi the flow reads *"Request ≤ Need? yes Request ≤ Available?"* with the word touching both borders. Occurs twice on this frame.
- **Severity:** Medium
- **Recommendation:** Move the label off the row: `node[midway, above=1mm]` so "yes" clears the boxes' top edge vertically instead of being squeezed between their sides. No width or font change, no split.
- **Issue (same slide):** The **GRANT** box at `(3.4,−1.4)` has **no connector** to the *Safety check* box 6 mm above it, so the outcome floats free of the decision that produces it.
- **Severity:** Low
- **Recommendation:** Add `\draw[cs-arrow] (c3.south) -- (grant.north);` (name the outcome node first).

### Slide: "P4's request is legal and still refused" (slide 22)
- **Issue:** Same **0.8 mm** "yes"-label clearance as slide 21, twice (identical geometry, borders at 58.9 / 64.3 and 95.5 / 101.0 mm).
- **Severity:** Medium
- **Recommendation:** Same fix as slide 21 — lift both labels above the arrow with `above=1mm`. Apply identically to both frames so the pair stays visually parallel.
- **Issue (same slide):** the **WAIT** box is likewise unconnected to *Safety check*.
- **Severity:** Low
- **Recommendation:** Same one-line connector as slide 21.

### Slide: "n(k−1)+1 instances guarantee progress" (slide 27)
- **Issue:** The three held-resource bars grew to **15.7 mm** wide (the `k−1=1` maths is wider than the declared `minimum width=1.4cm`), leaving **2.29 mm** between them instead of the 4 mm the frame's coordinate comment intends. 2.29 mm clears the 2 mm panel threshold, so this is **recorded, not a collision** — but the three bars now read as one segmented bar rather than three separate processes.
- **Severity:** Low
- **Recommendation:** Shorten the bar label to `$k-1$` and let the red header state `= 1`, restoring 1.4 cm bars and 4 mm gaps; alternatively push the bar centres to 2.0 cm pitch.

### Slide: "Answer: safe can become unsafe; unsafe is not yet deadlock" (slide 29)
- **Issue:** The whole key sentence is set in gold bold on the block body's `light-bg` fill: **#B9975B on #E8EDF5 ≈ 2.34 : 1** contrast — below WCAG AA for large text (3 : 1) and far below body text (4.5 : 1). It is the single sentence the frame exists to deliver.
- **Severity:** Low
- **Recommendation:** For sentence-length `\key`, set `text=primary-blue` bold (≈ 10 : 1 on this fill) or `jet` bold; reserve gold for short inline spans where the surrounding text carries the reading.

### Slide: "Deadlock in one page" (slide 30)
- **Issue:** Same contrast pattern, gold bold on white: **≈ 2.75 : 1** for *"Model the wait, then choose your restriction."*
- **Severity:** Low
- **Recommendation:** As slide 29.

### Slide: "If deadlock needs four conditions…" (transition, slide 11)
- **Issue:** The punchline wraps to three lines and the third line is the single word **"state."** — a one-word orphan on a full-bleed transition slide, where the eye lands on it.
- **Severity:** Low
- **Recommendation:** Cut ~6 words so it sets in two lines (e.g. *"…we can at least refuse an unsafe state."*). No font or spacing change.

---

## DECK-LEVEL

| Finding | Frames affected | Severity | Recommendation |
|---|---|---|---|
| **Processes are drawn as circles on the frame that states the convention, then as resource-coloured rectangles two frames later.** Slide 6 asserts "a process is a circle; a resource type is a rectangle with one dot per instance"; slide 10 then draws P1/P2/P3 as rounded rectangles in exactly the `cs-node` styling used for resource types, distinguishable only by the absent instance dots. A student applying the stated rule reads the three processes as resources. | 6, 10 | **Medium** | Give process nodes a distinct treatment in slide 10 — a circle per the convention (with the two-line label beneath, outside the node), or a `cs-node` with `draw=jet`/white fill so processes never share the resource colour. Keep one shape per object class for the whole deck. |
| **Instance-dot placement varies 0.25–0.9 mm from the resource box's top border** and is below the 1 mm label clearance in every frame: slide 10 **0.25 mm**, slide 8 **0.38 mm** (R1) and **0.51 mm** (R2), slide 6 **0.51 mm**, slide 4 **0.63 mm**, slide 5 **0.89 mm**. The same object (an instance marker) therefore has five different geometries. | 4, 5, 6, 8, 10 | **Medium** | Normalise in one place: define the resource box height once (1.1 cm) and place dots at top − 2.5 mm, so every frame clears the border by ≥ 1 mm. On slide 8 the hollow "free" dot is also only **0.7 mm** above the `R2` glyphs — lift it with the same offset. |
| **The same process glyph is drawn at two radii.** P1/P2/P3 are 7.2 mm circles on slide 13 (so the wide figure fits) versus 9.9 mm on slides 4, 6, 7, 8, 23. A named object (P1) changes size by 30 %. | 13 vs 4, 6, 7, 8, 23 | Low | Either accept 7 mm as the deck-wide process radius (change `minimum size` in the other frames) or keep 1 cm on slide 13 and shorten the spool figure's horizontal pitch. Cosmetic, but it is the object the deck labels by name. |
| **No `lstlisting` anywhere in the deck; algorithm content is set as inline `\texttt` inside prose/blocks.** Slide 18 leads with `Need[i][j] = Max[i][j] - Allocation[i][j]` at body size; slide 24's *Algorithm* block carries `Work = Available` inline in the running sentence. The assignments therefore have no aligned column, and the two frames do not look like the same kind of object. | 18, 24 | Low | This deck has no listings at all, so it is worth asking whether it should: a three-line `\begin{lstlisting}` at `\footnotesize` (the house floor) would hold `Work = Available;` / `for each process …` aligned on the left margin. If prose is preferred, at least keep `\texttt` spans to one run per line. |
| **Transition-slide text sits 4.3–4.5 mm above the frame's vertical centre.** Measured text-block centre 40.5 mm (slide 3) and 40.8 mm (slide 11) against a 45.0 mm frame centre. The `\vfill … \vfill` pair in `\transitionslide` does not account for the trailing strut. | 3, 11 | Low | In `Preambles/header.tex` (shared — this changes every course's transition slides), add a compensating `\vspace*{4.4mm}` before the closing `\vfill`, or wrap the quote in a `\parbox` so the strut is inside the centring group. Flagged for awareness, not urgent. |

---

## Checks that passed

- **Overflow:** none. Ink bounds on all 33 pages are within `x 2.4–157.5 mm`, `y 3.7–88.8 mm`; no element crosses the page or the footer rule.
- **Box fatigue:** no frame exceeds two coloured boxes (INV-7). Slides 9 and 30 use exactly two; slides 2, 24, 28, 29, 31 one.
- **Figure/panel clearance ≥ 2 mm** verified and passing on slides 7 (callout 2.5 mm from R1/R2), 8 (callout 3.8/3.9 mm from the P1/P2 circles), 9 (2×2 grid: 4.0 mm horizontal, 6.5 mm vertical, callout 3.7 mm below), 13 (3.5 mm), 21/22 (5.4 mm gaps), 23 (edge clears the callout corner by 2.3 mm), 25 (4.1 mm — the stub arrow was widened; the head 1.6 mm now has a 2.5 mm shaft), 27 (7.2 mm to the `+1` box).
- **Bibliography:** all citations resolve to numbers (`[1]`, `[2]`, `[3]`); no `[?]` or bare keys anywhere.
- **Block titles:** the white-on-blue title bars are 6.7–6.8 mm tall with 1.3–1.4 mm text clearance — tight-looking at 2× zoom, but above threshold and consistent.
- **Monospace blocks:** no code block overruns its shaded background (slides 18, 24 are the only mono content and both wrap inside the body/block).

---

## META — criteria that were inapplicable or would fire falsely

- **ENVIRONMENT PARITY (Beamer → Quarto):** inapplicable. There is no `.qmd` mirror for `CS502/14`; the deck is Beamer-only. Nothing checked.
- **PLOTLY CHART QUALITY:** inapplicable (Quarto-only criterion, and there are no charts).
- **IMAGE & FIGURE PATHS:** inapplicable. The deck contains **zero** `\includegraphics`; every figure is inline TikZ, so no SVG/PDF path can break after deployment.
- **The 1 mm label rule fires falsely on ordinary TikZ edge labels.** `node[midway, left/right/above]` places a label ~0.7 mm from its *own* edge shaft by default (`inner sep`), which is below 1 mm by design. I measured only labels that collide with a **node border** or with **another label**, never the intentional offset from their own arrow. A checker applying 1 mm uniformly to `left`/`right` labels would flag most of the deck's edge labels.
- **"One shared time axis under two independent alternative runs" (slides 14, 15):** I examined this and deliberately did **not** report it. The axis is drawn *between* the two lanes and both lanes start at the same origin, so the rows read as alternatives against one axis, not as a sequential run. Reporting it would have been a false positive.
- **The intentional `Concepts That Click` watermark** is visible on every frame; correctly not reported as overlap.
- **Four findings from earlier iterations of this deck are no longer present and are excluded:** slide 9's old centre callout overlapping the `Circular wait` / `Hold and wait` boxes (now a 2×2 grid with 4.0 mm and 6.5 mm clearances), slide 12's stacked axis labels (the `more restriction…` / `more runtime cost…` pair was removed), slide 18's `initialise` label printed across both node borders (label removed, arrow now clean), and slide 25's `choose victim → roll back` stub whose head was longer than its shaft (gap widened to 4.1 mm).
- **Frame count / pacing** is out of scope for this agent; no recommendation above requires a split, so the ±5 % frame budget is untouched.

---

## Pass 2 verification — rebuilt PDF (2026-12-07 23:51, 33 pages)

**Scope:** re-rasterised the current `Slides/CS502/14-deadlock.pdf` (all 33 pages at 80 dpi on three 4×3 contact sheets, then 100 dpi pairs and 300 dpi crops for measurement). Scale used for the numbers below: **11.811 px = 1 mm** at 300 dpi.

**Verdict: APPROVED.** No High or Medium finding from either pass survives. The fixes moved geometry only — no new collision was introduced on any of the 13 touched frames (4, 5, 6, 7, 8, 9, 10, 14, 15, 16, 20, 21, 22, 25), and `14-deadlock.log` still reports **0** overfull/underfull boxes.

### Findings recorded in this report

| Page | Finding (pass 1) | Severity | Status | Evidence in current PDF |
|---|---|---|---|---|
| 16 | Backward edge drawn along the boxes' bottom borders; label 0.5 mm under them | **High** | **Resolved** | Box bottom border row 472; horizontal dashed run rows 515–528 → **3.6 mm clear** below all four boxes. Red label ink rows 555–588 → **2.3 mm** below the dashed run. Arrowhead tip row 474, i.e. 0.2 mm from `R1`'s border — correct for an arrow pointing into the node. |
| 10 | Instance dots 0.25 mm above the resource box's top border | Medium | **Resolved** | Dots rows 267–282, box top border 222 → **3.6 mm inside** the border (was 0.25 mm). |
| 21, 22 | Green `yes` labels wedged in the 5.4 mm inter-box gaps, 0.8 mm from each border | Medium | **Resolved** | Labels lifted off the row: label ink bottom row 322, arrow shaft rows 340–342 → **1.4 mm** clearance to the shaft, and **1.1 mm** to the boxes' top border. Boxes moved to ±3.8, so the gap no longer has to hold the word. |
| DECK-LEVEL | Processes drawn as rounded rectangles on the frame that states "a process is a circle" | Medium | **Resolved** | Slide 10 now draws P1/P2/P3 as circles in the same `cs-node` styling as slides 4, 6, 7, 8, 13, 23; two-line `holds 1 / requests n more` labels sit outside the nodes. |
| DECK-LEVEL | Instance-dot clearance varied 0.25–0.9 mm, below the 1 mm threshold | Medium | **Resolved (threshold)** | Measured: p4 **1.2 mm**, p5 **3.6 mm**, p6 **1.7 mm**, p8 R1 **1.7 mm** / R2 **3.3 mm**, p10 **3.6 mm**. All clear ≥ 1 mm. Residual variance is logged as Low below, not as a collision. |

### Findings tracked from the first pass (artifact superseded by this report)

| Page | Finding | Severity | Status | Evidence in current PDF |
|---|---|---|---|---|
| 7 | `closed loop = deadlock` box sat on the crossing of `P1→R2` and `P2→R1`, truncating both arcs | **High** | **Resolved** | Callout moved above `R1`, **2.3 mm** clear of its top border; both diagonals now run unbroken through the crossing (verified on a 300 dpi crop). |
| 15 | Red dashed preemption marker drawn through the `refused` cell, striking its own label | Medium | **Resolved** | Dashed marker removed; no red rule touches the lower bar. Timeline is now carried by the bars themselves — `R1 held` ends at the refused boundary, `R2 held by another` ends where the second `runs` cell begins. No collision, and nothing left dangling: both bar ends still align with a cell edge. |
| DECK-LEVEL | Captions placed *inside* the node diamond (p4, p7, p8), reaching 0 mm clearance on p7 | Medium | **Resolved** | One convention now: the callout sits above the top node on all three frames — p4 `No one can release` **2.6 mm** above `Printer`, p7/p8 **2.3 mm** above `R1`. |

### Also checked on the touched frames (no finding)

- **p9** (columns ±2.35): 2×2 grid, 4.0 mm horizontal / 6.5 mm vertical, callout 3.7 mm below — unchanged, still above the 2 mm panel threshold.
- **p14** (label at −0.78): `deadlock risk here` now **3.3 mm** below the Incremental bar, clear of the red marker and of the prose below.
- **p20** (pitch 1.85): five badges clear of each other by ≈8 mm at 100 dpi; the `(5,3,2)`-style labels sit under their own badge, 4 mm above the prose.
- **p25** (gap 0.6): `include victimisation count…` clears the `one at a time` / `choose victim` row by ≈5.5 mm.
- **p4/p6/p8 dots**: all inside their boxes, 1.2–3.3 mm from the top border, 0.5–3 mm from the node label glyphs; the hollow "free" dot on p8 sits inside `R2`'s box, 3 mm right of the `R2` glyphs.

### Residual Low (does not block APPROVED, listed for the next cosmetic pass)

- Instance-dot clearance is now uniform only in the sense that it clears the threshold: **1.2 mm on p4, 1.7 mm on p6/p8, 3.3–3.6 mm on p5/p8/p10**. One `dots at top − 2.5 mm` rule in the preamble's node style would make the marker look like the same object on every frame.
- On p4 the dot sits **0.5 mm** left of the `Printer` cap and at cap height, so it reads as a bullet before the word rather than a marker inside the box. On p6/p7/p8 the same dot has 3 mm of air. Cosmetic only.

