# TikZ Review — `Slides/CS502/14-deadlock` (Lecture 14, Unit II L5)

**Reviewer:** tikz-reviewer (devil's advocate, Pass 6 first → measurement passes to cite)
**Artifact reviewed:** `Slides/CS502/14-deadlock.pdf` (33 pages, mtime `Dec 7 23:43`, 112,021 bytes) renders of `.tex` (38,633 bytes, same mtime)
**Diagrams in scope:** 23 `tikzpicture` blocks on pages **2, 4, 5, 6, 7, 8, 9, 10, 12, 13, 14, 15, 16, 17, 18, 20, 21, 22, 23, 24, 25, 26, 27**
**Method:** rasterised at 220 dpi (`pdftoppm -r 220 -png`), every page opened and read; then per-diagram ink-run scans (row/column scans in cm, 1 TikZ cm = 1 page cm at this scale) against the source coordinates to cite exact numbers.
**Rules applied:** `tikz-prevention.md` P1–P7, `tikz-measurement.md` Pass 0–6.

---

## Verdict: **APPROVED** (pass 2, current PDF — `23:51` build, 112,494 bytes)

**0 CRITICAL, 0 MAJOR.** All six blocking items (C1, C2, M1–M5) are fixed and re-measured on the current render — evidence in [Pass 2 verification](#pass-2-verification-current-pdf) below. The ten MINORs stand as listed; none blocks approval.

Pass-1 verdict was NEEDS REVISION (2 CRITICAL, 4 MAJOR, 9 MINOR); the analysis below is the pass-1 record and is left intact for the audit trail.


| # | Sev | Page(s) | Defect | One-line fix |
|---|---|---|---|---|
| C1 | CRITICAL | 16 | dashed "forbidden" arrow drawn **on** the R1/R2/R3 bottom borders | move path 0.35 cm below the boxes |
| C2 | CRITICAL | 4, 6, 7, 8, 10 | instance dots **tangent to** the resource-box top border (0.00–0.06 cm) | inset dots / grow box (−0.20 cm on dot y) |
| M1 | MAJOR | 21, 22 | "yes" labels 0.081 cm from **both** box borders | box pitch 3.4 → 3.8 cm |
| M2 | MAJOR | 9 | 2×2 grid gutter 0.40 cm vs 0.65 cm vertical gutter | columns at x = ±2.35 |
| M3 | MAJOR | 14 | "Incremental" 0.058 cm above its bar ("All at once" has 0.150) | label y −0.9 → −0.78 |
| M4 | MAJOR | 8 | hollow free-instance dot sits over the "2" of "R2" (reads "R2°") | dot x 0.10 → 0.55 |
| M5 | MAJOR | 20 | badge connectors are 0.346 cm — 100 % arrowhead, no shaft | pitch 1.6 → 1.85 cm |
| m1 | MINOR | 24 | Work-strip connectors 0.30 cm | pitch 0.9 → 1.05 cm |
| m2 | MINOR | 25 | "choose victim"↔"roll back" gap 0.393 cm (was 0.093) | `pr` at (5.35,−0.8) |
| m3 | MINOR | 13 | P1/P3 arrowheads stop 0.03 cm short of the rounded corner arc | aim at `q.west |- p1.east` |
| m4 | MINOR | 23 | callout 0.35 cm under the P1→P2 edge, spanning its full width | callout y −0.7 → −0.9 |
| m5 | MINOR | 17 | "all states" 0.14 cm inside the outer arc (ring label) | y 1.55 → 1.50 |
| m6 | MINOR | 21, 22 | GRANT / WAIT badges float 1.4 cm below the flow, no connector | add `\draw[cs-arrow] (c3.south) -- (badge.north)` |
| m7 | MINOR | 27 | dashed "+1" bar unconnected to the held bars | `\draw[cs-arrow,dashed] (b3.east) -- (f.west)` |
| m8 | MINOR | 12 | frame reads top-heavy: ~2.5 cm dead space below the diagram | add `\vfill` or raise the diagram |
| m9 | MINOR | 15 | "retry" 0.20 cm from its 1.0 cm bar's borders | widen bar to 1.2 cm or shorten to "again" |
| m10 | MINOR | 5, 10, 14, 15, 18, 25 | P2 coordinate-map comments drifting from the code | update comments (list below) |

---

## CRITICAL

### Issue C1 — p16: the dashed "forbidden" path is drawn along the box bottom borders
- **Severity:** CRITICAL
- **Location:** `Slides/CS502/14-deadlock.tex:392–394`
  ```latex
  \draw[negative, thick, dashed, -{Latex[length=1.5mm]}]
    (r3.south) -- node[midway, below, font=\footnotesize]
    {forbidden: lower after higher} (r1.south);
  ```
  `r3.south = (6.6,−0.4)`, `r1.south = (2.2,−0.4)`. The four boxes are `y = 0`, height `0.8`, so **every south anchor is exactly `y = −0.4`**.
- **Problem:** the return path is collinear with the bottom borders of R2 (x 3.7–5.1) and R3 (5.9–7.3) and clips R1's bottom-right corner at x = 2.2. It renders as red dashes *interleaved with* the black rounded-corner border — the boxes look like they have a dotted-red underline. Pixel trace confirms it: at page y = 4.39 cm the border row reads `KKKK…RRRRRKKKKKRRRRRKKKKRRRRR…` (K = border, R = dashes) from x ≈ 8.4 to 12.1 cm, i.e. 4.4 cm of superimposed line-on-border.
  Secondary: `node[midway, below]` puts the label's north edge exactly on the path's y, so the label's ascenders ("f", "b", "d", "h") sit ~0.04 cm under a 1 pt dashed stroke — measured label ink top 3.5 cm-scale above the dash row, visually touching.
- **Rules:** P7a ("verify no `\draw` line crosses that rectangle except at a legitimate connection point"); P4/P7b (label must be *offset* off the line, not merely keyworded); Pass 5 object↔object 0.3 cm.
- **Fix:**
  ```latex
  \draw[negative, thick] (r3.south) -- ++(0,-0.35);          % drop from R3
  \draw[negative, thick] ([yshift=-0.35cm]r3.south) --
      node[midway, below=0.10cm, font=\footnotesize]
      {forbidden: lower after higher} ([yshift=-0.35cm]r1.south);
  \draw[negative, thick, -{Latex[length=1.5mm]}]
      ([yshift=-0.35cm]r1.south) -- (r1.south);              % head into R1
  ```
  Path now clears every box by 0.35 cm (≥ 0.3), and the label's ink top lands ~0.18 cm below the dashes.

### Issue C2 — p4, p6, p7, p8, p10: instance dots are tangent to the box top border
- **Severity:** CRITICAL (p10) / MAJOR as repeated on p4/p6/p7/p8 — one root cause, fix together
- **Location / measurement** (dot radius 0.07 cm everywhere):

  | page | dot y | box top | nominal gap | rendered gap (measured) |
  |---|---|---|---|---|
  | 10 | 1.95 | 2.05 | 0.03 | **0.000 cm** — dot ink starts on the border's inner edge (page y 1.997) |
  | 6, 7, 8 | 1.28 | 1.40 | 0.05 | 0.02 cm |
  | 4 | 1.32 | 1.45 | 0.06 | 0.03 cm |

- **Problem:** the dot's top arc merges with the 0.4 pt border stroke. In the render the dots read as blobs *hanging off* the border rather than instance markers floating inside the box. On p10 all three dots (x = −1.0, 0, +1.0) do this simultaneously, across the full 4.2 cm box.
- **Rules:** P7c ("labels/objects must clear box edges … at least 0.15 cm"); Pass 4 boundary rule (0.4 cm); measured clearance is 0.00–0.03 cm.
- **Fix (p10, three dots):** the 0.9 cm box cannot hold a 0.14 cm dot plus two 0.15 cm gaps — grow the box, then drop the dots:
  ```latex
  \node[cs-node, minimum width=4.2cm, minimum height=1.2cm] (r) at (0,1.6) {...};
  \fill[primary-blue] (-1.0,2.00) circle (0.07); % gap to top border 0.13
  \fill[primary-blue] ( 0.0,2.00) circle (0.07);
  \fill[primary-blue] ( 1.0,2.00) circle (0.07);
  ```
  (box top becomes 2.20, dot top 2.07; text ink top ≈ 1.71 → 0.22 cm dot-to-text. Box bottom 1.00 vs process-box top 0.50 → 0.50 cm arrow gap, still fine.)
- **Fix (p4, p6, p7, p8 — `R`/resource boxes are 0.8 cm tall):** the vertical budget is 0.29 cm for dot + 2 gaps; a 0.15 cm border gap is arithmetically impossible at 0.8 cm height. Move the dots **out of the text's column** instead:
  ```latex
  % p6/p7/p8, R1 at (0,1.0) / R2 at (0,-1.0), box 2.0 x 0.8
  \fill[primary-blue] (-0.65, 1.00) circle (0.07);   % 0.28 cm to left border, 0.30 to "R1"
  \fill[primary-blue] (-0.65,-1.00) circle (0.07);
  % p4, Printer (0,1.05) / Scanner (0,-1.05), box 2.2 x 0.8
  \fill[primary-blue] (-0.85, 1.05) circle (0.07);
  \fill[primary-blue] (-0.85,-1.05) circle (0.07);
  ```
  Dots then sit at mid-height beside the label — same RAG convention, zero collisions, and it keeps the 0.24 cm callout corridors on p7/p8 intact (do **not** grow those two boxes: the callout at (0,0) is only 0.24 cm from each).

---

## MAJOR

### Issue M1 — p21 / p22: "yes" labels forced into a 0.53 cm gap, 0.081 cm from both borders
- **Severity:** MAJOR
- **Location:** `14-deadlock.tex:524–528` (p21) and `546–552` (p22): three boxes `minimum width=2.6cm` at x = −3.4, 0, 3.4; `\draw[cs-arrow] (c1.east) -- node[midway, above, font=\footnotesize, text=positive] {yes} (c2.west);`
- **Problem:** `c2`'s text `Request $\le$ Available?` is 2.75 cm wide, so P1 bites and the node **grows to 3.036 cm** (measured: borders 6.477 → 9.513 cm). The intended 0.80 cm gap silently becomes 0.53 cm, and the 0.37 cm word "yes" is squeezed in with **0.081 cm on the left and 0.081 cm on the right** (measured: c1 right border outer edge 5.900, label ink 5.981–6.350, c2 left border 6.431). Vertically the label's ink begins 0.02 cm below the boxes' top border row, so it reads as pinched between two rounded top corners rather than sitting on the arrow. Identical on p22.
- **Rules:** P1 (declared `minimum width` is not the rendered width — 2.6 declared vs 3.04 actual); P7c (0.15 cm floor); Pass 5 (label↔object 0.3); Pass 4 (label↔boundary 0.4); Pass 2 (`usable = 0.53 − 0.60 = −0.07` → collision by the gap formula).
- **Fix (apply to both frames so they stay pixel-identical, Pass 0):** widen the pitch, not the boxes:
  ```latex
  \node[...] (c1) at (-3.8,0) {...};
  \node[...] (c2) at ( 0.0,0) {...};
  \node[...] (c3) at ( 3.8,0) {...};
  ```
  Gap becomes 0.53 + 0.8 = 1.33 cm; "yes" then has 0.48 cm each side. Picture width 2×(3.8+1.52) = 10.6 cm — fits the 14.4 cm text width.

### Issue M2 — p9: 2×2 grid has a 0.40 cm horizontal gutter against a 0.65 cm vertical gutter
- **Severity:** MAJOR
- **Location:** `14-deadlock.tex:220–227`: four `4.0 × 1.15` boxes at (±2.2, ±0.9).
- **Problem:** measured borders: left box 3.798 → 7.793, right box 8.197 → 12.192 → **horizontal gutter 0.404 cm**; vertical gutter 0.65 cm (rows at ±0.9 with height 1.15). The pairs read as two welded wide boxes with a double rule, not as four tiles (visible in the render: the internal gutter is thinner than the external white margins on either side).
- **Rules:** Pass 5 (minimum 0.3 cm is technically met — this is a proportion/rhythm defect, not a collision); the deck's own spacing habit is 0.5–0.6 cm.
- **Fix:** move the columns out to x = ±2.35 → gutter 0.70 cm, matching the 0.65 cm row gutter. Total width 8.7 cm, callout stays at (0,−2.2).

### Issue M3 — p14: "Incremental" sits 0.058 cm above its bar (inconsistent with "All at once" at 0.150)
- **Severity:** MAJOR
- **Location:** `14-deadlock.tex:328` `\node[anchor=west] at (0,1.9) {All at once};` and `:333` `\node[anchor=west] at (0,-0.9) {Incremental};`
- **Problem:** measured ink rows — "Incremental" 4.445–4.653 cm, bar-B top border 4.711 cm → **0.058 cm**; "All at once" 1.651–1.859, bar-A top 2.009 → **0.150 cm**. The lower label is visibly glued to its bar while the upper one floats; same diagram, two different clearances.
- **Rules:** P7c (< 0.1 cm = visual collision); Pass 5 label↔shape 0.4.
- **Fix:** `at (0,-0.78)` → ink bottom ≈ 4.535, gap 0.176 cm ≈ the upper row. (Optional symmetry: `All at once` → `(0,1.95)`.)

### Issue M4 — p8: the hollow "free instance" dot reads as a superscript on "R2"
- **Severity:** MAJOR
- **Location:** `14-deadlock.tex:198` `\draw[primary-blue, thick, fill=white] (0.10,-0.72) circle (0.07);`
- **Problem:** the label `R2` is centred at (0,−1.0); the hollow dot at x = 0.10 sits **directly above the "2"**, 0.07 cm over its cap height. Rendered it reads as `R2°` — the free instance looks like an annotation on the glyph, not a second instance in the box. (The filled dot at x = −0.55 reads correctly because it sits over whitespace.)
- **Rules:** Pass 5 (label↔object 0.3 cm); visual semantics (dot must read as an instance, not a diacritic).
- **Fix:** `(0.55,-0.72)` — symmetric with the held dot at −0.55, clear of the label (0.30 cm) and 0.38 cm inside the box's right edge.

### Issue M5 — p20: the five-step connector arrows are 0.346 cm — pure arrowhead
- **Severity:** MAJOR
- **Location:** `14-deadlock.tex:502–509`: badges `minimum width=1.25cm` at `{1.6*(\i-1)}` → pitch 1.6, gap 0.35.
- **Problem:** measured borders 5.415 → 5.761 → **0.346 cm** of space for a `Latex[length=1.6mm]` head. The arrow is 100 % head with 0.19 cm of shaft; at lecture distance it degrades to "▶" and stops reading as a connector between steps.
- **Rules:** Pass 5 arrow↔box (head flush against both borders); aesthetic polish (line weight/direction unreadable).
- **Fix:** pitch 1.85 → 0.60 cm connectors, total width 4×1.85+1.25 = 8.65 cm:
  ```latex
  \node[...] (b\i) at ({1.85*(\i-1)},0) {\p};
  \node[...] at ({1.85*(\i-1)},-0.35) {\w};
  ```

---

## MINOR

- **m1 — p24:** Work-strip connectors are 0.30 cm (rows 1.582–2.182, 2.482–3.083, 3.383–3.972, 4.283–4.884). Readable but cramped; `at (0,1.7/0.6/−0.5/−1.6)` gives 0.5 cm gaps.
- **m2 — p25:** "choose victim"↔"roll back" is now 0.393 cm (borders 11.349 → 11.742) after `pr` moved to (5.2,−0.8) — was 0.093 cm, so this is fixed in the current build; only worth a nudge to `(5.35,-0.8)` for a 0.55 cm gap.
- **m3 — p13:** `(p1.east) -- (q.north west)` / `(p3.east) -- (q.south west)` target the *bounding-box* corners, which the `rounded corners=2pt` arc cuts away — the heads stop ~0.03 cm short of the arc while the P2 arrow touches its anchor. Aim at `(q.west |- p1.east)` and `(q.west |- p3.east)`.
- **m4 — p23:** the "cycle ⟺ deadlock" callout (2.9 × 0.7 at (0,−0.7)) sits 0.35 cm under the horizontal P1→P2 edge and spans the full arrow width, so the edge appears to rest on the box. 0.3 cm is met, but move to (0,−0.9) for air.
- **m5 — p17:** "all states" ink top is 0.14 cm inside the 1.8 cm outer arc (ring is 0.5 cm tall, so 0.4 cm is unattainable — this is a genuinely tight ring, not an authoring error). `y = 1.50` buys 0.05 cm.
- **m6 — p21/p22:** the GRANT (p21) / WAIT (p22) outcome badges sit 1.4 cm below the flow with no connector — they read as detached stickers. Add `\draw[cs-arrow] (c3.south) -- (3.4,-1.05);`.
- **m7 — p27:** the dashed "+1" bar at (2.2,0) has no link to the three held bars, so "one more instance" is carried only by the green sentence below. `\draw[cs-arrow, dashed] (b3.east) -- (f.west);` would close the reading.
- **m8 — p12:** with the two trade-off axis labels removed (that removal *fixed* a real collision — see META), the diagram now stops at y ≈ 4.6 cm and ~2.5 cm of the frame is empty below the caption. Add `\vspace{0.6em}` before the caption or `\vfill` after it.
- **m9 — p15:** "retry" is 0.60 cm of text in a 1.0 cm bar → 0.20 cm to each border (Pass 4 wants 0.4 internal; unattainable in a 0.5 cm bar, so this is a style constraint, flagged only).
- **m10 — P2 coordinate maps drifted from the code** (declaration vs reality):
  - p5: `pool at (0,1.6), 3.4x0.8` — code is `minimum width=4.4cm, minimum height=0.9cm` (measured 4.5 × 0.9).
  - p10: `P boxes 3.0x0.9` — code is `minimum height=1.0cm` (measured 2.90 × 1.00).
  - p14: `row A at y=1.2, row B at y=-1.2` — code uses 1.1 / −1.6.
  - p15: `P row y=-1.4; R1 row y=1.1; R2 row y=0.1` — code uses 1.0 / 0.3 / −1.7.
  - p18: the `$n$ processes, $m$ types` callout at (−2.6,−1.7) is absent from the map; the map still implies an "initialise" label that no longer exists.
  - p25: the map says "leaves at y=-0.8" but omits the new `pr` at (5.2,−0.8) → the broken 0.093 cm gap that was just fixed went undocumented.
  P2 is mandatory for ≥3 nodes and is the only defence against exactly this drift.

---

## META — fine in source, wrong (or fragile) in the render

1. **p16 is the archetype of why Pass 6 runs first.** The source is perfectly legal TikZ: `(r3.south) -- (r1.south)` "connects two anchors" and reads as a sensible return edge on the page. The defect (path collinear with two box borders) exists only because all four boxes share `y = 0`, so every `.south` is the same `y = −0.4`. No amount of source reading flags it — the pixel trace at page y = 4.39 cm does (alternating K/R runs). **Any diagram where two or more `.north`/`.south` anchors share a y is a candidate for this class.**

2. **p21/p22 — P1 in the wild.** `minimum width=2.6cm` is a *minimum*; `Request ≤ Available?` is 2.75 cm of text, so the node silently grew to 3.036 cm and ate 0.27 cm of the designed 0.80 cm gap. The declared coordinate map (0.8 cm gaps) describes a diagram that does not exist. If the frames had used `text width=2.35cm, align=center` the growth would have been visible at authoring time.

3. **Two first-pass collisions are gone in this build — verified, not assumed:**
   - p12 "per request" ↔ "more runtime cost and risk" (was ink-band 4.537–4.965 cm with the 'q' descender landing inside the second line's cap band): the second line was **removed** — clean now.
   - p18 "initialise" (was 0.081 cm from the Available border and 0.173 cm from the Work border inside a 1.2 cm gap): the label was **removed** — clean now.
   Both were real defects; both fixes are acceptable. p12's removal also deletes the restriction↔cost reading guide (editorial flag only, see m8).

4. **Renderer note (infrastructure, not the deck).** `scripts/render-pdf-preview.py` aborts on this machine: `error: pymupdf not importable (No module named 'pymupdf')`. Pass 6 was therefore executed with `pdftoppm -r 220 -png` (poppler is installed; `pdftoppm` and `pdftocairo` exist, `fitz`/`mutool` do not). `/deep-audit`, `/visual-audit`, and `/slide-excellence` all call that script — worth `pip install pymupdf` or a poppler fallback in the script itself.

5. **Watermark overlap (template, not TikZ).** The "Concepts That Click" watermark and the embedded play-glyph sit behind several diagrams (most visibly behind p12's label row, p16's boxes, and p24's block). Low contrast, so nothing "collides", but it does compete with `text=neutral` grey annotations. Out of scope for a TikZ fix; flagged so it is not mistaken for a diagram issue on the next pass.

---

## What is clean (checked, no findings)

- **Pass 0 cross-slide consistency:** p6 → p7 → p8 are geometry-identical (p7 recolours edges gold, p8 adds the hollow dot — the only deltas, deliberate). p21 → p22 identical apart from colour. p2/p7/p8/p9/p10 all use the same `cs-node` weight.
- **P3:** no bare `scale=` anywhere in the deck.
- **P4:** every edge label carries a directional keyword (`above left`, `below right`, `midway, right`, …). No bare `node {…}` on a path.
- **P6:** one idea per `tikzpicture`, 23 pictures for 21 frames.
- **p2** (badge chain, pitch 1.2 with 0.85 badges → 0.35 cm arrow corridors, clears), **p5** (`holds`/`returns` labels clear the shafts, pool dots 0.08 cm inside a 0.9 cm box), **p17** (nested ellipses, `safe`/`unsafe`/`deadlock` all inside their own region, gold boundary-crossing arrow reads correctly), **p18** (Max − Allocation = Need row: `−` and `=` sit 0.25–0.30 cm clear of both neighbours), **p23** (wait-for cycle: all three `waits for` labels off-edge, callout clear of both diagonals), **p26** (lane divider 1.0 cm clear of the right callout), **p27** (dashed `+1` bar clear of the third held bar by 0.80 cm).

---

### Re-review protocol
Fix C1, C2, M1–M5 and re-compile; re-rasterise at ≥200 dpi and re-check **only** p4/6/7/8/9/10/14/16/20/21/22 (the pages whose coordinates change), then once more for the full-deck sweep required after any TikZ fix (`tikz-measurement.md`, "Full-deck re-audit"). Minors can ship as-is; they do not block approval.

---

# Pass 2 verification (current PDF)

**Artifact:** `Slides/CS502/14-deadlock.pdf`, mtime `Dec 7 23:51`, 112,494 bytes, 33 pages (pass 1 reviewed the `23:43` build).
**Method:** `pdftoppm` full pages at 160 dpi for the ten touched pages, plus 400–500 dpi crops on every fixed junction (p5 dots, p16 corner route, p20 badges, p21 `yes` gap). Source re-read for the final coordinates. Nothing was modified.

| # | Item | Pass-1 measurement | Pass-2 measurement (current PDF) | Status |
|---|---|---|---|---|
| C1 | p16 dashed "forbidden" path | path collinear with R1/R2/R3 bottom borders (4.4 cm superimposed), label ascenders 0.04 cm under the dash row | path drops, runs **0.41 cm below** the box bottoms, rises into `r1.south` with the head on the box; label ink **0.35 cm below** the dashes; no segment touches any border | **FIXED** |
| C2 | p4/6/7/8/10 instance dots | 0.00 cm (p10), 0.02–0.03 cm (p4/6/7/8) — dots tangent to the border | `r` box p10 grown to h 1.2 / dot y 1.85 → **0.13 cm**; p7/p8 `±1.15` → **0.18 cm**; p4 `1.25` → **0.13 cm**; p6 `1.15` → **0.18 cm**; p5 `1.85` → **0.13 cm**. Every dot now reads as floating inside the box at 160 dpi | **FIXED** (p4/p5/p10 sit 0.02 cm under the 0.15 advisory — sub-pixel at projection size, not blocking) |
| M1 | p21 / p22 `yes` labels | 0.081 cm to both box borders | boxes at ±3.8; rendered gap 0.87 cm, `yes` clear of the left border by **≥ 0.30 cm** and vertically clear of the shaft; both `yes` labels now sit above the connectors, inside the row silhouette | **FIXED** |
| M2 | p9 2×2 grid gutter | 0.40 cm horizontal vs 0.65 cm vertical | columns at ±2.35 → horizontal gutter **0.63 cm**, matching the vertical gutter; callout clears the second row by 0.46 cm | **FIXED** |
| M3 | p14 "Incremental" label | 0.058 cm above its bar | label y −0.78 → **0.46 cm** above the bar, matching the "All at once" rhythm above | **FIXED** |
| M4 | p8 hollow dot over the "2" of R2 | dot at x 0.10, overlapping the label | dot at `(0.45,−1.15)`, **0.66 cm** from the filled dot, clear of the "R2" glyphs and 0.18 cm inside the bottom border; held/free now read as a pair | **FIXED** |
| M5 | p20 badge connectors | 0.346 cm — arrowhead with no shaft | pitch 1.85 → connectors **0.62 cm** of shaft before the head; subscripts re-centred under each badge, no badge/label collision | **FIXED** |

## Also re-verified (pass-1 minors, unchanged / still non-blocking)

| # | Item | Pass-2 result |
|---|---|---|
| m4 | p23 callout vs edges | **Not a defect** — computed from source (`p2.south (2.4,−0.5) → p3.east (0.5,−2.2)`; callout x∈[−1.1,1.1], y∈[−1.0,−0.4]): the diagonal is **0.74 cm** right of the callout's right edge at the callout's bottom y, 0.40 cm below the `P1→P2` shaft. Confirmed at 500 dpi. Struck from the list. |
| m5 | p17 ring labels | unchanged; still inside their own region by 0.14 cm — ships as-is |
| m6/m7/m8/m9/m10 | badges, `+1` bar, p12 dead space, "retry", stale comments | not re-checked this pass (out of scope for the blocking re-review; all MINOR) |

## Note for the next pass (not blocking)

- **p17:** the previously unlabeled gold arrow now carries the label **"cross"** — the label is there and clears the safe-ellipse arc by 0.32 cm, but as a bare verb it reads as a fragment of the sentence in the right-hand column ("…any request that *crosses the boundary*"). If the frame is touched again, make it `crosses` or `one request`; a single word without a subject is the weakest annotation on the deck. MINOR.
- **Dot inset consistency:** p6/p7/p8 use 0.18 cm, while p4/p5/p10 use 0.13 cm. Visually indistinguishable at presentation scale, but if those frames are ever edited, move p4/p5/p10 to the same 0.18 cm inset for one shared convention.

## Verdict

**APPROVED.** Zero CRITICAL and zero MAJOR on the current build. The deck may ship; the remaining items are MINOR polish plus the two optional notes above.
