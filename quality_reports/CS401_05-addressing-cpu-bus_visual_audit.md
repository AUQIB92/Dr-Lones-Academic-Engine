# Visual Audit — `Slides/CS401/05-addressing-cpu-bus.tex`

**Agent:** `slide-auditor` · **Mode:** read-only (no file modified)
**Deck:** Addressing Modes, CPU Organization, and Bus Structures (Week 5)
**PDF:** `Slides/CS401/05-addressing-cpu-bus.pdf`, 38 pages
**Method:** all 38 pages rasterised with `pdftoppm -png -r 80` and inspected visually;
pages 9, 11, 18, 19, 22, 29, 30, 33, 36 re-rasterised at 200 dpi and cropped for
measurement (mm-level gaps computed from pixel rows, not eyeballed).
`05-addressing-cpu-bus.log` read for overfull boxes and reference warnings.
Slide numbers below are PDF page numbers (title page = 1).

## Summary

| Severity | Count |
|---|---|
| High | 2 |
| Medium | 5 |
| Low | 6 |
| **Total** | **13** (plus 6 deck-level rows) |

Two structural problems dominate: a **severed table label on the deck's headline
comparison** (p33) and **unresolved citation markers printed as `[?]`** in three
frames. The five figures are, on the whole, cleanly laid out — the collisions that
do exist are 1–2 mm grazes, not broken diagrams.

---

## OVERFLOW

No frame overflows the page. The log carries **no overfull hbox and no overfull
vbox** for the whole deck (one underfull hbox only, at line 658). Every table fits
inside `\textwidth` (widest: p14 ≈ 13.0 cm, p33 ≈ 12.9 cm). What follows is
crowding within a frame that fits, not content off the page.

### Slide: "Worked Trace: R1 ← R2 + R3 on Three Buses" (slide 30)
- **Issue:** the payload column `p{4.6cm}` is too narrow for its sentence: "…all in
  one **cy-**" / "**cle**". The word `cycle` is hyphenated across lines in the
  column that spells out the frame's single most important claim.
- **Severity:** Medium
- **Recommendation:** widen column 4 to 4.9 cm (take 0.3 cm from the `p{3.4cm}` RTL
  column, which has slack). Do not shrink the font — it is already at
  `\footnotesize`.
- **Format-specific note:** Beamer; `@{}c p{3.1cm} p{2.6cm} p{4.9cm}@{}`. If the
  width cannot be found, cut words instead: "Both operands read; result written
  back — one cycle."

### Slide: "Single-Bus vs. Three-Bus: The Full Comparison" (slide 33)
- **Issue:** the row label `Cycles for $R1 \gets R2{+}R3$` in `p{3.2cm}` breaks
  **after the arrow**: line 1 reads "Cycles  for  R1  ←" (justified, so the
  interword gaps are visibly stretched) and line 2 is a bare "R2+R3" with nothing
  beside it in the other two columns. Row-wise, the reader sees
  `R2+R3 | (empty) | (empty)` — the operand is orphaned from the number it belongs
  to, on the deck's central 3-vs-1 quantitative comparison.
- **Severity:** **High**
- **Recommendation:** widen the label column to `p{4.0cm}` and take 0.4 cm from
  each of the two `p{4.4cm}` columns. Additionally wrap the expression so it can
  never break at the operator: `Cycles for \mbox{$R1\gets R2{+}R3$}` — if it must
  break, it should break *before* "R1", not mid-expression.
- **Format-specific note:** Beamer; also set that column `\raggedright` to kill the
  stretched interword gaps that come from justifying a 4-word cell.

### Slide: "Worked Trace: R1 ← R2 + R3 on a Single Bus" (slide 24)
- **No issue.** Table fits, columns balanced, no hyphenation, 3 rows on 3 lines.

---

## FONT CONSISTENCY

### Deck-wide: figure annotations are one step below the documented floor (slides 9, 11, 18, 22, 29)
- **Issue:** **14** `\scriptsize` labels inside the five TikZ figures —
  lines 168, 169, 170 (`address`, `pointer`, `EA = 500`), 229 (the displacement
  formula), 348 (`internal bus`), 424 (`common bus`), 439 (`bus operand`), 446
  (`Z → bus (write-back)`), 565 (`2 read ports` / `1 write port`), 576, 577, 578
  (`Bus A (SELA)`, `Bus B (SELB)`, `Bus C`), 580 (`write-back (data)…`), 583
  (`load enable`). Constraint 16 sets `\footnotesize` as the floor inside a figure
  and provides `\dlabel{}` (`Preambles/header.tex:181`) for exactly this; the deck
  uses it **nowhere**. The effect is visible without a ruler: on p29 the node text
  `R0..R3` and the label `2 read ports` sitting three lines apart are two clearly
  different sizes inside one box.
- **Severity:** Medium
- **Recommendation:** replace `font=\scriptsize` with `\dlabel{}` throughout (14
  one-line edits). Where a label then grows into its neighbour — `Bus C` (p29) and
  `EA = 500` (p9) are the two at risk — enlarge the geometry instead of shrinking
  the text (see FIGURE COLLISIONS below).
- **Format-specific note:** `\dlabel` is defined as `{\footnotesize #1}`, so it is
  a strict size bump, not a style change; the deck's visual language is unchanged.

### Slide: "Addressing Modes: Side by Side" (slide 14) and p33
- **Issue:** `\footnotesize` is applied as a blanket frame command (lines 269, 641)
  where the table only occupies the top half of the frame — there is ~30 % of the
  frame empty below the table on both. The size reduction is not buying anything
  here.
- **Severity:** Low
- **Recommendation:** `\small` on both; the tables still fit (p14 grows by ~0.3 cm,
  p33 by ~0.2 cm of row height). Keep `\footnotesize` on p24 and p30, where the
  tabular plus the alertblock genuinely fills the frame.
- **Format-specific note:** Beamer. This is *not* an argument for shrinking
  anything — it is an argument for not shrinking where there is room.

### No other font issues
Titles are one size on all 34 titled frames; no inline size override below 0.85 em
outside the figure-label case above; no `\tiny`.

---

## VERBATIM / MONOSPACE BLOCKS

**No monospace *block* exists in this deck** — there is no `lstlisting`, no
`verbatim`, no `alltt`. `\texttt` appears only as inline register/instruction
names (`ADD R1, \#5`, `R1`, `[R2]`, `PC`, `MAR`), one to six characters at a time,
which is the correct form for them. The checklist asks, when a deck has no
listings, whether it *should* have one. Checked, case by case, against the three
things here that look code-like:

- the RTL control-step traces (p24, p30) — already **aligned tables**, which hold
  the column structure a listing would lose (`Step | RTL | On the bus | What
  happens`);
- the instruction examples (`ADD R1, \#5`, `LOAD R1, 20(R2)`, `A[i] = A[i] + 1;`)
  — single lines inside `exampleblock`/`center`; a listing would add a scrollbar's
  worth of machinery to hold one line;
- the "Computing EA by Hand" steps (p15) — an `enumerate` of four arithmetic
  steps, not pseudocode.

So: **no listing is warranted, and none is missing.** One genuine finding in this
section, and it is the closest thing the deck has to mis-set code:

### Slide: "Worked Trace: R1 ← R2 + R3 on Three Buses" (slide 30)
- **Issue:** the three bus states are run together as inline prose, with
  hand-tightened equals signs: `A{=}[R2], B{=}[R3], C{=}result`, wrapping as
  "A=[R2], B=[R3]," / "C=result". The frame's whole point is that **three** buses
  carry **three** values simultaneously; set as comma-separated prose the eye
  cannot check all three at once, and `C=result` is visually demoted to a
  continuation line. The `{=}` braces are the hand-spacing signal that an aligned
  form was wanted.
- **Severity:** Low
- **Recommendation:** an aligned 3-line stack in the cell (an `aligned` environment
  or a nested `tabular`), one bus per line:
  `\begin{tabular}{@{}l@{}} $A \gets [R2]$\\ $B \gets [R3]$\\ $C \gets \text{result}$ \end{tabular}`
  — this also fixes the "cy-cle" wrap on the same row by shortening column 3's
  neighbour's competition for width.
- **Format-specific note:** Beamer; the row is already `p{}`-typed, so a nested
  `tabular` inherits the cell width cleanly.

---

## BOX FATIGUE

**No per-frame violation.** Counted coloured panels on all 24 content frames: the
maximum anywhere is **2** (p2 block+exampleblock, p10 two exampleblocks — one per
column, p15 block+exampleblock, p36 block+exampleblock), which is the INV-7 limit,
not a breach. No `.quotebox` analogue is misused (the deck has no quote boxes), and
`alertblock` is used for genuine takeaways ("Running total", "Answer: 3 cycles"),
not as decoration.

See DECK-LEVEL for the one observation that belongs to this section but is not a
per-frame rule breach: the block is the deck's *default* container rather than its
highlight.

---

## SPACING ISSUES

### Slide: "The Three-Bus Datapath" (slide 29)
- **Issue:** the five-line closing paragraph ends **1.5 mm** above the footer band
  (last body ink ends at pixel row 664; the footer text starts at row 676, at
  200 dpi). This is the tightest clearance anywhere in the deck and it reads as
  crowding, on a frame where the body text is doing double duty as figure caption
  and citation.
- **Severity:** Medium
- **Recommendation:** spacing-first, in this order: (1) drop the figure to
  `scale=0.78` (from 0.82), which frees ~0.5 cm; (2) if still tight, move the
  `cf. Mano, Fig. 8-2 … Hamacher Ch. 7` clause out of the frame body into the
  Instructor Handout / Notes, where it can be a full sentence. Do **not** go below
  `\footnotesize` here — and note that the `[?, ?]` in that last line is a separate
  High finding.

### Slide: "The Single-Bus Datapath" (slide 22)
- **Issue:** the two-line `\footnotesize` caption's last line ends **2.9 mm** above
  the footer band (row 653 vs 676). Better than p29 but still below the ~6 mm a
  text-only frame leaves.
- **Severity:** Low
- **Recommendation:** same treatment: figure `scale=0.68 → 0.64`, or trim "the
  Y/Z buffer registers shown here are this course's pedagogical simplification of
  the ALU operand path" to "Y/Z are this lecture's simplification of the ALU
  operand path" — one line saved, ~4 mm recovered.

### Presentation floor, not a defect
Both p22 and p29 are the deck's only frames where a figure and prose share the
frame, and both pay for it at the bottom margin. This is the correct trade (the
figure *is* the content); the fix is millimetres of geometry, not restructuring.

---

## LAYOUT & PEDAGOGY

Good news first, since this section is mostly clean:
- **Standout slides at every pivot:** four `\transitionslide` frames (p4, p16, p21,
  p28) land exactly on the deck's four act boundaries. Nothing missing.
- **Framing before formal definitions:** p5 poses the compiler question, p6 then
  defines addressing mode; p17 asks "how much wiring", p22/p29 build both answers.
  The order is right.
- **Semantic colour on binary contrasts:** p12 uses `\bad{Direct addressing fails}`
  / `\good{Indexed/based addressing wins}`; p26 and p32 use `\good{Pro}` /
  `\bad{Con}` on all four bullets each. Correct and consistent.

### Slides: "Socratic Check" frames (slides 12, 20, 27, 34)
- **Issue:** each of the four Socratic frames prints the question and the full
  answer on the same frame, so the "check" reveals itself before a student can
  answer — p12's second bullet begins `\good{Indexed/based addressing wins}`
  three lines under the question. Overlays are banned (`.claude/rules/no-pause-beamer.md`),
  and I am **not** recommending `\pause`; the rule's own prescribed technique is
  "use multiple slides for progressive builds".
- **Severity:** Low
- **Recommendation:** split each: question + the framing bullets on frame N, the
  answer bullets on frame N+1 (four extra frames, +2 min of deck). Where the deck
  cannot afford the frames, leave as-is — a revealed answer still works as a
  worked example, just not as a check.
- **Format-specific note:** Beamer; no overlays, per the rule file.

---

## ENVIRONMENT PARITY (Beamer → Quarto)

**Not applicable — and explicitly checked, not skipped.** There is no Quarto mirror
for this lecture (`Quarto/CS401/` contains only `08-io-techniques.qmd`; course
workflows are Beamer-only per `CLAUDE.md`). All five figures are inline TikZ in the
`.tex`; there are no `.svg` files under `Figures/CS401/05-*` to fall out of sync
(`Figures/CS401/` contains `08-io-techniques/` only). Nothing to compare.

---

## FIGURE COLLISIONS

All five figures were looked at, at 80 dpi and then at 200 dpi cropped. Every
collision class in the checklist was searched for; the ones that do **not** occur
here are listed after the findings, because "I looked and it was clean" is the
useful half of this section.

### Slide: "The Three-Bus Datapath" (slide 29) — `Bus C` label on the ALU border
- **Issue:** `\draw[->, thick, primary-blue] (ALU.east) -- node[midway, above,
  font=\scriptsize] {Bus C} (7.4,0) -- …`. That horizontal stub is **5.7 mm** long
  (ALU right border at x=804 px to the corner at x=849 px, at 200 dpi). The label
  `Bus C` occupies x=808–849 — **4 px (0.5 mm) from the ALU's border at one end,
  flush with the wire's corner at the other**. So the label reads as a caption on
  the ALU box, not as a name for the wire; and because the node inherits the
  `primary-blue` of the `\draw`, the label is the **same colour as the line it
  names**, which reinforces the misreading and drops its contrast.
- **Severity:** Medium
- **Recommendation:** the stub is shorter than the word. Route Bus C further right
  before turning down — take the corner from `(7.4,0)` to `(7.9,0)` and the return
  run from `x=7.4` to `x=7.9` (adds ~0.4 cm, still inside the frame) — then place
  the label with `node[pos=0.5, above, \dlabel{Bus C}]` and give it
  `text=black` (or `primary-blue` on white with `fill=white, inner sep=1pt`) so the
  label separates from both the border and the wire.
- **Format-specific note:** Beamer/TikZ; `\dlabel{}` also fixes the size (see FONT
  CONSISTENCY).

### Slide: "The Single-Bus Datapath" (slide 22) — arrowheads land in the ALU's rounded corners
- **Issue:** both ALU input arrows terminate on the **rounded corner arc** rather
  than on a straight side. `(Y.south) -- (4.6,-2.7)` ends 0.2 units from the ALU's
  left corner, inside the default 4 pt corner radius; `(6.5,0.08) |- (5.9,-2.85)`
  ends 0.1 units (≈0.7 mm) *inside* the box, so its arrowhead is bisected by the
  corner. At 4× zoom the ALU's top-left and top-right corners look chewed.
- **Severity:** Low
- **Recommendation:** aim at the sides, not the corners: `(Y.south) -- (4.6,-2.9)`
  (moves the entry 0.2 units right, clear of the radius) and terminate the bus
  operand on the border itself with `(ALU.east |- 0,-2.85)` instead of the literal
  `(5.9,-2.85)`. Anchoring to `.east`/`.west` means the arrowhead can never be
  swallowed again when the box size changes.
- **Format-specific note:** Beamer/TikZ; using `(<node>.<anchor> |- <coord>)` is
  the durable fix, not a nudged constant.

### Slide: "The Three-Bus Datapath" (slide 29) — `load enable` arrow is a two-dash stub
- **Issue:** the dashed control path drops from `(0,2.0)` to `RF.north` at
  `(0,1.3)` — 0.7 units ≈ 0.57 cm at `scale=0.82`, of which the arrowhead takes
  ~0.2 cm. What renders is two short dashes and a head sitting on the register
  file's top border; it reads as a tick mark rather than as a signal path.
- **Severity:** Low
- **Recommendation:** keep the dashed path's *horizontal* run at y=2.0 but move the
  Decoder box up to y=2.5 and turn the vertical drop into a proper shaft by
  lowering the entry to `RF.north` only after extending the run to x=−0.6 (a
  2-segment dog-leg), or simply raise `RF.north` reach by drawing to `(0,1.45)` and
  letting the arrowhead land inside the border. Either way, ≥3 dashes before the
  head.
- **Format-specific note:** Beamer/TikZ.

### Collision classes checked and **absent** (no finding)
- Two labels printed on the same anchor / same y — none; all seven figure labels on
  p9, p11, p18 sit on distinct anchors.
- A label printed on the node it annotates, other than `Bus C` — `address`,
  `pointer` (p9) clear their arrows by ~1.5 mm; `internal bus` (p18) sits below and
  left of the bus start, clear; `common bus` (p22) the same; `write-back (data)…`
  (p29) clears the y=−2.6 run by 5 mm.
- An arrow drawn shorter than its own arrowhead — none (the `load enable` stub is
  short, but still 2 dash-lengths of shaft).
- A node's border cutting the second line of text inside it — `R0..R3 / 2 read
  ports / 1 write port` (p29) has ~2 mm of interior padding top and bottom; tight
  but not cut.
- A label struck through by the arc it belongs to — none; `Z → bus (write-back)`
  and both p11 labels sit clear of their arcs.
- A brace wider than the text it spans — no `\underbrace`/`\overbrace` in the deck.
- One shared time axis under two independent alternative runs — no time axes in the
  deck; the single-bus and three-bus traces are on **separate frames** (p24, p30),
  which is the correct treatment.
- **The `Concepts That Click` watermark is not a collision.** It is visible across
  the middle of p9, p11, p18, p22, p29, p30 and p33, including over the ALU, the
  adder and both traces. It is the intentional 5.5 %-opacity diagonal mark from
  `Preambles/header.tex` and is deliberately **not** reported.

---

## IMAGE & FIGURE PATHS

**No findings.** The five figures are inline `tikzpicture`s — there is not a single
`\includegraphics` in the deck, so there is no path that can break after
deployment and no PDF-vs-SVG inline problem to fix. (`Figures/CS401/` holds only
`08-io-techniques/`, which is unrelated to this lecture.) All figures are inside
`\begin{center}`, so alignment is explicit.

---

## PLOTLY CHART QUALITY

**Not applicable.** No Plotly, no charts, no Quarto document (see ENVIRONMENT
PARITY). Checked rather than skipped.

---

## DECK-LEVEL

| Finding | Frames affected | Severity | Recommendation |
|---|---|---|---|
| Citations render as `[?]` and `[?, ?]` in reader-facing text — four instances, no numbers at all. The `.bbl` and the `\bibcite` lines in the `.aux` are both present and correct, so this is pass-ordering, not a missing entry: the shipped PDF was produced one pass short. | 6, 22, 29 (p38 renders its two entries correctly, which is what disguises the problem) | **High** | Re-run `bibtex` then **two** more XeLaTeX passes; re-rasterise page 6/22/29 and confirm no `[?]` remains before shipping. The log already warns: *"There were undefined references."* |
| Every figure annotation is `font=\scriptsize` instead of the house `\dlabel{}` — 14 labels across the five figures, zero uses of `\dlabel{}` | 9, 11, 18, 22, 29 | Medium | Mechanical swap to `\dlabel{}`; the two labels that then need geometry (not smaller text) are `Bus C` (p29) and `EA = 500` (p9) |
| Vertical fill is bimodal: the two figure frames are packed to the footer band (1.5 mm, 2.9 mm) while five text frames stop at ~55 % height with up to 40 % of the frame empty below | packed: 22, 29 · sparse: 7, 8, 13, 25, 31, 34 | Medium | Take ~0.5 cm out of the p22/p29 figures and move their inline citations to the handout; spend the recovered room on one more worked line in 25/31/34 (a "what this costs" bullet), so the deck's bottom margin stops oscillating between 1.5 mm and half a slide |
| The same two components change shape between the frames that ask students to compare them: the ALU is 1.6×1.0 cm on p22 and 1.4×1.4 cm on p29, and the register file is a wide 2.2×0.9 bar on p22 but a tall 2.0×2.6 column on p29 | 22, 29 | Low | Give both datapaths the same ALU size and the same register-file aspect (the tall form is the better one — it needs to show 2 read ports + 1 write port). Same labels survive, but the pupil comparing "same instruction, same ALU, different wiring" should see the same ALU twice |
| The tinted block is the deck's **default container**, not its highlight: 14 of 24 content frames wrap the entire frame body in one panel, including frames whose body is just 3–4 plain bullets | 2, 3, 5, 6, 15, 17, 20, 23, 26, 32, 35, 36 | Low | Not a rule breach (never exceeds 2 panels) and possibly house style — but if the block is meant to mark definitions/constraints/takeaways, the frames where it marks nothing in particular (26, 32's four-bullet pro/con lists; 23's three bullet consequences) can lose it, which also buys back vertical room for the sparse frames above |
| The table suite shares one size (`\footnotesize`) regardless of how much room each table actually has | 14, 24, 30, 33 | Low | `\small` on 14 and 33 (both have ≥30 % of the frame free below); keep `\footnotesize` on 24 and 30 |

---

## META — did any criterion fire falsely, or prove inapplicable? (generalisation test)

**Fired falsely — two, both caught by measuring instead of trusting the eye.**
Both were cases where a *rendered* near-touch looked like a *typeset* collision at
80 dpi:

1. **"A label sitting on the border it annotates" (p9, `EA = 500`).** At 80 dpi the
   label under the operand node looks glued to the green border, and I had it
   drafted as a Medium FIGURE COLLISION. Pixel measurement puts the node's bottom
   border at row 393 and the label's cap-top at row 402 — **1.1 mm**, which is
   exactly TikZ's standard `below` separation for a label of that size. Not a
   collision. Dropped after measurement; the label stays in the deck-wide
   `\scriptsize` finding only (a size problem, not a placement problem).
2. **"Text extending past its shaded background" (p19 bullet 4, p36 exampleblock).**
   On p19 the fourth bullet ("…one clock cycle's worth of RTL transfers.") appears
   to end flush against the pale panel's edge, and on p36 the closing quote of
   `That "something"` looks like it leaves the panel. Both were drafted as findings.
   Measured right-edge clearance: p19 **38 px ≈ 4.8 mm**, p36 **27 px ≈ 3.4 mm**
   against a panel edge at x=1190. Both are inside, with normal padding. Dropped.
   The lesson for the criteria: "flush to the panel edge" needs a measurement
   threshold (this audit used <2 mm), otherwise a long justified line reads as a
   near-miss and generates noise on every deck.

**Proved inapplicable — five sections/criteria, checked rather than skipped:**

3. **ENVIRONMENT PARITY** — no Quarto mirror for this lecture (`Quarto/CS401/` has
   only `08-io-techniques.qmd`) and no external SVGs (all figures are inline TikZ).
   The whole Beamer→Quarto parity section has nothing to stand on here. It is
   correctly inert rather than falsely silent, because it is explicit that it is
   checked.
4. **PLOTLY CHART QUALITY** — nothing to plot; no chart, no hover tooltip, no
   colour mapping. Inert by construction.
5. **VERBATIM/MONOSPACE, the "should this deck have a listing?" prompt.** The deck
   has no listings and — after going case by case — does not need one. The three
   things that *look* like code (the two RTL traces, the instruction one-liners,
   the four arithmetic steps) are respectively an **aligned table**, **inline
   `\texttt`**, and an **`enumerate`**, each of which is the better form for its
   content. The prompt is a real and useful question here; the answer is just "no".
   The section's one finding (p30's `A=[R2], B=[R3], C=result` run-together) is the
   genuine "hand-spaced where an aligned form would hold" case, and it is arguably
   the reason the section should exist.
6. **"A table that IS the mechanism" is not a defect.** The RTL control-step tables
   (p24, p30) and the mode-comparison table (p14) *are* the content — the trace is
   data, and the side-by-side table is the deck's synthesis artifact. No finding
   was recorded against them for being tables (no "table used where prose would
   do", no "box fatigue" against an `alertblock` that quotes a number the table
   just established). The only table findings are mechanical: a column too narrow
   (p33, p30) and one size applied to all four.
7. **`\footnotesize` used legitimately.** The floor rule fires on body prose, not
   on tables or a bibliography. p24, p30 and p38 use it correctly and are **not**
   reported. p14 and p33 are reported only because the *frame has room to spare* —
   i.e. the criterion was applied as "was the reduction necessary?", not as
   "was `\footnotesize` used?" Good discrimination; it would have been easy to fire
   on all five.
8. **"2+ boxes on a slide"** — the deck hits exactly 2 on four frames (p2, p10, p15,
   p36) and never exceeds it. The criterion fired zero times, correctly: the limit
   is 2, and no frame crossed it. Worth noting that p10's two panels are a
   two-column *comparison* (register vs register-indirect), which is the right use
   of a second panel — a stricter "max 1" reading would have been a false positive.
9. **The `Concepts That Click` watermark** — visible over the ALU and adder on p9,
   p11, p18, p22, p29 and across the middle of p30/p33. Not reported as overlap, as
   instructed. This one is a genuine trap in this deck: it lands *inside* the two
   densest figures (p18, p29) rather than in empty margin, so a diff-the-renders
   approach would flag it repeatedly.
10. **Overlay-based reveal for the four Socratic frames** — `.claude/rules/no-pause-beamer.md`
    bans `\pause`/`\onslide`/`\only`/`\uncover`, so the obvious layout-audit fix
    (reveal the answer on click) is unavailable. I recorded it as a Low with the
    rule's own substitute (a second slide) rather than proposing an overlay. The
    criterion is applicable but its standard remedy is not; the finding is kept
    because the *pedagogy* problem is real, and it is flagged as Low precisely
    because the house cost of fixing it (four extra frames) is high.

**Net verdict on the updated criteria:** the three new sections all earned their
place on this deck, but they need a measurement threshold to stay quiet —
FIGURE COLLISIONS produced the two best findings (p29 `Bus C`, p22 corner
arrowheads) *and* two false positives (p9 `EA = 500`, p19 panel edge), and every
one of those four was decided by pixel rows rather than by looking. DECK-LEVEL was
the highest-yield section overall: it is where the `[?]` citations, the
`\scriptsize`-vs-`\dlabel{}` sweep and the bimodal vertical fill surfaced, none of
which is legitimate to report frame-by-frame.
