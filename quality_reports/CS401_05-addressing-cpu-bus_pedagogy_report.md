# Pedagogical Review: 05-addressing-cpu-bus.tex
**Date:** 2026-12-07
**Reviewer:** pedagogy-reviewer agent
**Deck:** `Slides/CS401/05-addressing-cpu-bus.tex` — 38 rendered pages (title + 33 frames + 4 `\transitionslide` dividers)
**Cross-referenced:** `Slides/CS401/04-registers-instructions.tex`, `Slides/CS401/06-hardwired-control.tex`, `.claude/rules/knowledge-base-CS401.md`, `.claude/rules/no-pause-beamer.md`, `Preambles/header.tex`

## Summary
- **Content patterns followed:** 6/13
- **Patterns violated:** 0/13
- **Patterns partially applied:** 6/13
- **Patterns inapplicable:** 1/13 (Pattern 5 — see note; overlays are banned repo-wide, so the Quarto fragment mechanism has no Beamer equivalent)
- **Deck-level checks:** mechanism→figure **partial**, claim titles **partial**, predict→reveal **fails structurally** (but legitimately, as comprehension checks), one running instance **partial (low)**, prose density **pass**
- **Deck-level assessment:** The narrative architecture is the deck's strongest asset and survives scrutiny: a declared one-instruction thread (`R1 ← R2+R3`) is traced through two competing datapaths to produce a hard 3-vs-1 cycle number, and the opening compiler question is paid off in the synthesis frame. The failures are structural-and-labeling rather than explanatory: the deck asks five questions and answers every one on the same frame, so it *looks* Socratic without ever making a student predict; the two comparison pairs have identical skeletons with opposite verdicts and topic-only titles, so the titles do not carry the argument; and the single-bus *timing* mechanism — the one thing in the deck that genuinely needs a picture — is taught in prose while every visible mechanism is already drawn. All figures in the deck are the author's, so no figure looks thrown together. Fixes are retitles, two frame splits, and one step-figure.
- **Knowledge-base gap (not a deck defect):** `.claude/rules/knowledge-base-CS401.md` has **no `§12 Visual Grammar` section**, so the approved-figure half of MECHANISM → FIGURE is uncheckable for this course. See "Knowledge-Base Gaps" below.

## Pattern-by-Pattern Assessment

### Pattern 1: Motivation Before Formalism
- **Status:** Followed
- **Evidence:** Page 2 names "the gap we left open" from Week 4 (an address field that was never explained); p.3 fixes three questions and declares the running thread; p.5 poses the concrete compiler problem (`A[i] = A[i] + 1`) *before* p.6 defines addressing mode. Every one of the seven modes opens with an `exampleblock` idiom (p.7-13) before or alongside its EA rule. Act 2 is motivated at p.17 before RTL notation arrives at p.19.
- **Recommendation:** None.
- **Severity:** N/A

### Pattern 2: Incremental Notation
- **Status:** Followed
- **Evidence:** `EA` is introduced alone on p.6 and reused for every mode before any other symbol is added. The RTL frame (p.19) introduces four elements at once (`←`, `[X]`, `M[EA]`, `T_1,T_2,…`) — at, but not over, the five-symbol red flag, and `[X]` was already live from Week 4 (KB Symbol Reference confirms `PC`/`IR`/`MAR`/`MDR` in Week 4). `SELA`/`SELB`/`SELD` on p.29 are **not** new notation: they are defined and worked on `04-registers-instructions.tex` p.~10 ("Register-Selection Signals: SELA / SELB / SELD"), with the same semantics (A/B to ALU inputs, D to the destination load-enable).
- **Recommendation:** None for the deck. The registry, not the deck, is where these names are missing (see KB Gaps).
- **Severity:** N/A

### Pattern 3: Worked Example After Every Definition
- **Status:** Partially Applied
- **Evidence:** Every addressing-mode rule gets its idiom on the same frame (p.7-13), and the addressing-mode definition (p.6) is instantiated by p.7 — well inside two slides. The exception is **p.19 (RTL notation) → p.24 (first RTL instantiation)**: five frames apart (p.20-23), and none of the intervening frames uses `←`, `[X]`, or `T_i` in anger. The `T_1,T_2,T_3` idea therefore sits unexercised through the entire single-bus build-up.
- **Recommendation:** Add a one-line micro-example to the RTL frame itself — e.g. `T_1: Y ← [R2]` with "one clock cycle: the bus carries `[R2]` and `Y` latches it" — which is exactly the shape of p.24's first row, so nothing downstream changes.
- **Severity:** Medium

### Pattern 4: Progressive Complexity
- **Status:** Followed
- **Evidence:** Modes run immediate (no reference) → direct (one fixed reference) → indirect (a reference to a reference) → register / register-indirect (the same ladder, in the register file, side-by-side at p.10) → displacement (computed EA, p.11) → autoincrement (computed EA plus a write-back side effect, p.13). The addressing-mode act's hardest idea (indirect, two memory hops) is admittedly third, but it is the purest illustration of "EA is a computation" and the deck immediately demotes it at p.10 by showing its cheaper register cousin. Then single-bus (p.22-27) before three-bus (p.29-34): constraint first, escape from the constraint second.
- **Recommendation:** None. Re-sequencing indirect later would weaken p.9's chain diagram, which is the act's best visual.
- **Severity:** N/A

### Pattern 5: Fragment Reveals for Problem → Solution
- **Status:** **Inapplicable** (not a violation)
- **Evidence:** The pattern prescribes `. . .` Quarto fragments. `.claude/rules/no-pause-beamer.md` bans `\pause`, `\onslide`, `\only`, `\uncover` and every other overlay command for all of `Slides/**/*.tex`, and says explicitly that if a review agent suggests adding `\pause`, ignore it. The only legal Beamer implementation is a second frame, which the new PREDICT → REVEAL check already handles (and owns). Applying Pattern 5 as written to a Beamer deck would either be void or would ask for a banned command.
- **Recommendation:** Score this pattern N/A on Beamer decks and let PREDICT → REVEAL carry problem→solution sequencing. The deck does have one true multi-frame problem→solution run — p.20 ("can two operands reach the ALU in one cycle?") → p.21 divider → p.22 datapath — so the *spirit* is met once, incidentally.
- **Severity:** N/A

### Pattern 6: Standout Slides at Conceptual Pivots
- **Status:** Partially Applied
- **Evidence:** Four `\transitionslide` dividers at p.4, p.16, p.21, p.28 cover the Act 1 / Act 2 / Act 3 / Act 4 pivots cleanly, and each carries a claim, not a label ("Design 1: everything shares ONE bus."). The gap is **Act 5**: `\section{Synthesis}` opens at p.35 with no divider, after seven consecutive frames since p.28 (p.29-34 are datapath, trace, "why faster", trade-offs, comparison table, Socratic check). That is the longest unbroken stretch in the deck, and it is exactly where the two threads converge and deserve a beat.
- **Recommendation:** `\transitionslide{Two designs, one lesson: what did we actually pay for?}` before `\section{Synthesis}`.
- **Severity:** Low

### Pattern 7: Two-Slide Strategy for Dense Theorems
- **Status:** Followed
- **Evidence:** No dense theorem exists, but the pattern is applied by analogy to both dense figures: p.22 (single-bus datapath, statement) → p.23 ("How the Single Bus Works", unpacking); p.29 (three-bus datapath) → p.31 ("Why Three Buses Are Faster", unpacking). No frame carries a mechanism figure plus all of its own definitions.
- **Recommendation:** Low-value polish: p.22 and p.29 would benefit from an explicit forward pointer ("`Y`/`Z` explained on the next slide") rather than relying on the reader noticing that p.23 and p.31 are unpackings. This is the pattern's own prescribed mechanism and it is currently implicit.
- **Severity:** Low

### Pattern 8: Semantic Color Usage
- **Status:** Partially Applied
- **Evidence:** `\good{}`/`\bad{}` are used correctly and consistently for pro/con and for "direct fails / indexed wins" (p.12, p.26, p.32). Diagram colors are *mostly* role-bearing: `primary-blue` = register/data-path, `primary-gold` = ALU/MUX/control, `positive` = the operand or answer node. The slips are inside figures: on p.22, `Y` is gold-bordered and `Z` is green-bordered although both are the same concept class (hidden buffer registers) — the difference implies a distinction the prose does not make; and green means "the answer" on p.9/p.11 but "the result register" on p.22, so the same hue carries two different semantics two frames apart.
- **Recommendation:** Make `Z` gold, matching `Y`. Keep green for "the value the frame is asking about" and never for hardware.
- **Severity:** Low

### Pattern 9: Box Hierarchy
- **Status:** Partially Applied
- **Evidence:** The three box types are mostly mapped cleanly — `block` = definition/constraint, `exampleblock` = idiom/example, `alertblock` = the thing to keep. Two collisions: (a) **question frames use two different box types for the same content class** — p.5's "Socratic question" is a `block`, while p.12, p.20, p.27, p.34 all use `alertblock`; (b) **`alertblock` carries two unrelated content classes** — questions (p.12, 20, 27, 34) and "Running total" results (p.24, p.30). A student who learns "gold box = answer to keep" meets it first as "gold box = question".
- **Recommendation:** Standardise every question to `alertblock` (fix p.5) and demote "Running total" to a plain `\key{}` sentence or a `\muted{}` line — the running total is a caption for the table above it, not an independent callout.
- **Severity:** Low

### Pattern 10: Box Fatigue (Per-Slide)
- **Status:** Followed
- **Evidence:** Maximum two colored boxes on any frame (p.2, p.10, p.15, p.32 hit two; every other boxed frame has one). No frame has three. The comparison tables (p.14, p.33) and the datapath figures (p.22, p.29) carry no box at all, which is right — those frames are already dense.
- **Recommendation:** None at the per-slide level. The deck-level count is a separate problem: **24 of 33 frames (73%) carry a colored box**, against the deck-level guideline of ~50%. That is reported once, under Deck-Level Analysis → Box Fatigue, not double-counted here.
- **Severity:** N/A (per-slide)

### Pattern 11: Socratic Embedding
- **Status:** Partially Applied
- **Evidence:** Five questioning moments against a target of 2-3 (p.5, p.12, p.20, p.27, p.34) — quantity is not the problem. The problem is that **all five print their answer on the same frame**: p.5 poses "where does X actually live?" and answers in the next line ("that something else is the addressing mode"); p.12 asks "which mode — and why not direct?" then answers in two `\good`/`\bad` bullets; p.27 asks how many cycles and prints "**Answer: 3 cycles**". p.20 is the closest to open (it offers two conditional consequences rather than a verdict) but still resolves the choice before "Let's build both and count." Net effect: a dialogue-shaped monologue — the questions provoke recognition, not thought.
- **Recommendation:** The full recommendation is in PREDICT → REVEAL below, which owns this fix. If it is declined, the honest label is "Check", not "Socratic Check".
- **Severity:** Medium

### Pattern 12: Visual-First for Complex Concepts
- **Status:** Partially Applied
- **Evidence:** Strong overall: the generic block diagram (p.18) arrives before RTL notation (p.19); the datapath (p.22) before the trace (p.24); the three-bus datapath (p.29) before its trace (p.30); indirect addressing's three-node chain (p.9) sits beside its idiom. The one inversion is **p.11 (Displacement)**: the family formula `EA = [register] + displacement` is the first thing on the frame and the adder diagram comes beneath it. It is a same-frame inversion, not a cross-slide one, and the diagram's own labels restate the formula — so the cost is small.
- **Recommendation:** Swap order on p.11: diagram first, formula block below as the summary of what the diagram just did. This also makes p.11 match p.9's shape.
- **Severity:** Low

### Pattern 13: Two-Column Definition Comparisons
- **Status:** Followed
- **Evidence:** p.10 is a textbook side-by-side (register vs register-indirect, parallel `exampleblock`s, one unifying `\muted{}` takeaway about one memory read vs two). The seven-mode table (p.14) and the full single-vs-three-bus table (p.33) are the correct side-by-side treatment for families too wide for two columns. The trade-off frames (p.26, p.32) are *deliberately* consecutive rather than side-by-side, because the side-by-side verdict is already delivered at p.33 — that is build-up-then-compare, not the red-flag case.
- **Recommendation:** None. Note that the p.26/p.32 pair does need retitling, but that is CLAIM TITLES' edit (identical skeleton, opposite verdicts), reported once there.
- **Severity:** N/A

## Deck-Level Analysis

### MECHANISM → FIGURE
**Status: Partially applied.** Five TikZ diagrams (p.9 indirect chain, p.11 displacement adder, p.18 CPU blocks, p.22 single-bus datapath, p.29 three-bus datapath) plus four tables (p.14 modes, p.24 and p.30 traces, p.33 comparison). Every mechanism has a visual except one:

- **p.23 "How the Single Bus Works" + p.25 "Why Y and Z Exist" — the single-bus *timing* mechanism is prose-only.** The claim being made is temporal: `Y` exists because the bus delivers one operand per cycle while the ALU needs two; `Z` exists because the result cannot return on the bus in the cycle the bus is still carrying the second operand. That is a bus-occupancy timeline, and it is delivered as two bullet lists. Removing the prose from p.25 leaves nothing legible — which is the stated test. The datapath on p.22 shows the *wiring* of `Y` and `Z` but not *when* each is occupied, so it does not substitute.
- **Named figure that should replace it:** a 3-row bus-occupancy strip (rows `T_1/T_2/T_3`, columns `bus` / `Y` / `Z` / `ALU` / `R1`), i.e. p.24's table with one column per hardware unit instead of one prose column. That single figure would let p.24's trace, p.23's constraint, and p.25's "why" all collapse onto one picture.
- **Not flagged:** the two "Worked Trace" tables. They are step traces, and a step trace is a table by nature — the criteria's own carve-out. Their `On the bus` / `On the buses` columns are the mechanism's state per step, so they are the visual, not a substitute for one.
- **Not flagged:** the p.14 and p.33 tables. A well-built comparison table counts, and p.33 in particular is what makes "3 vs 1" land.
- **Observation, not a defect:** 9 figure-bearing frames out of 37 substantive pages (~24%) is below `create-lecture`'s "at least half of technical frames carry a diagram or a displayed derivation" authoring target. That target is additive guidance, not a review gate, and the trace/comparison tables close much of the gap — so this is recorded, not scored.
- **Course-KB clause uncheckable:** the "check the deck against `§12 Visual Grammar`" half of this check cannot run for CS401. See KB Gaps.

### CLAIM TITLES
**Status: Partially applied.** The deck is genuinely mixed, and the claim-carrying titles show what the deck can do: "Immediate Addressing — the Operand *Is* the Instruction" (p.7), "Displacement Addressing — How Arrays Actually Work" (p.11), "Why Y and Z Exist" (p.25), "Why Three Buses Are Faster" (p.31), "A Question Every Compiler Answers Millions of Times" (p.5). Titles like that do carry argument.

The frames where the title could carry its claim and does not:

| Page | Current title | Claim the frame actually makes |
|---|---|---|
| p.8 | Direct (Absolute) Addressing | The address is baked into the instruction, which is why it cannot relocate, point, or index |
| p.9 | Indirect Addressing — Pointer Dereference | Following a pointer costs a second memory read |
| p.24 | Worked Trace: `R1 ← R2+R3` on a Single Bus | One bus means three steps: park, then compute, then write back |
| p.30 | Worked Trace: `R1 ← R2+R3` on Three Buses | Two input buses and an output bus do it in one step |
| p.26 | Single-Bus Organization: Trade-offs | Cheap wires, three cycles |
| p.32 | Three-Bus Organization: Trade-offs | One cycle, three times the wiring |
| p.15 | Worked Example: Computing `EA` by Hand | (fine as genre+task; low priority) |

**Ownership:** p.24/p.30 and p.26/p.32 are the case the criteria assign to this check — pairs of identical skeleton with opposite verdicts. Retitling them **is** the whole fix; PREDICT → REVEAL and Pattern 13 defer to it and do not repeat it.
- **Recommendation:** Retitle the four pair members first (they are one edit with four cells and the highest payoff), then p.8 and p.9.
- **Severity:** Medium

### PREDICT → REVEAL
**Status: Fails the structural test — 0 of 5 questioning frames withholds its answer.** This is a labeling/architecture finding, not a content error:

- **p.5** — asks where `X` lives, answers on the next line.
- **p.12** — asks which mode and why not direct, answers in the two bullets beneath.
- **p.20** — asks whether two operands can reach the ALU in one cycle; offers the two conditional consequences, then "Let's build both and count" (closest to safe, because the verdict really is deferred to p.22-30 — but the bullet pair already tells the student which branch is true).
- **p.27** — asks for the cycle count, then literally prints "**Answer: 3 cycles**" with the decomposition.
- **p.34** — asks why not ten buses, answers immediately.

Per the criteria's own rule, a question that keeps its answer visible **is a worked example and is fine** — so this is not scored as a violation of a content pattern. But it does mean the deck teaches no prediction, and the "Socratic Check" label overclaims. Notably the two most valuable prediction moments are already structurally in place and cheap to split:

1. **p.12 ("Which Mode for `A[i]`?")** — split into question frame + answer frame. The seven-mode table does not arrive until p.14, so a student asked at p.12 has to reason from p.11's displacement diagram alone. This is real prediction, and the deck currently gives it away.
2. **p.20 ("One Bus, or Many?")** — drop the two conditional bullets to the frame after the divider (p.21/p.22). "Let's build both and count" is a perfect hand-off and currently has nothing left to reveal.

p.27 should stay as-is and be relabelled "Check" — it is a comprehension check on p.24, and putting the answer a frame away from the trace would separate a student from their own arithmetic.

- **Numbering:** the deck-local numbering clause does not apply — no check is numbered ("Socratic Check: Counting Cycles", not "Socratic Check 5"), so there is no numbering defect to report.
- **Overlays:** the recommendation is a second frame, never `\pause`, consistent with `no-pause-beamer.md`.
- **Severity:** Medium (labeling), Low (architecture)

### ONE RUNNING INSTANCE
**Status: Partially applied (low).** Acts 3-4 are exemplary: `R1 ← R2+R3` is declared as the thread on p.3, appears as the ALU's motivating instruction on p.17, is traced on the single bus (p.24, 3 steps), re-traced on three buses (p.30, 1 step), summarised as "3 vs 1" on p.33 and again on p.37, and hands off intact to Week 6, which reopens on the same trace (`06-hardwired-control.tex` reuses `R1 ← R2+R3` on 5 frames and repeats the 3-vs-1 row). Verified: no drift in the instruction, the cycle counts, or the `T_i` labels.

Act 1's anchor is weaker in exactly the way the check describes:
- `A[i] = A[i] + 1` opens the act on p.5 and is the stated reason addressing modes exist.
- The **first mechanism figure** of the act (p.9, indirect) does not use it — it invents `M[300] = 500 → M[500] = 42`, an unrelated numeric universe. The scenario is restored one frame later (p.10-11, "this is exactly how `A[i]` is compiled"), so it is abandoned for exactly one frame — a low-severity continuity break, but the check asks specifically that the opening scenario be the one the first mechanism figure uses.
- The **worked example** (p.15) invents a third universe: `[R2] = 1000`, `d = 20`, `EA = 1020`. `A[i]` would have made this concrete and continuous (`R2 = &A[0] = 1000`, `d = 4`, `EA = 1004`).
- **Severity:** Low. **Recommendation:** label the p.9 chain `p = &A[i]` → `*p` (or make `M[300]` hold the address of `A[i]`), and reuse `A`'s base address in p.15.
- **Scope discipline:** whether `R1`/`R2`/`R3` mean the same registers on p.24 and p.30 is NOT reported here — that is NOTATION CONSISTENCY's job, and it passes there.

### PROSE DENSITY
**Status: Pass.** Judged from the 38-page render, not word counts. The densest frames are all tabular — p.24 and p.30 (traces), p.33 (comparison), p.14 (modes) — which is the reliable signal working as intended. No frame is a paragraph with no visual element. Five frames are prose-only (p.17, p.23, p.31, p.34, p.35) and every one is ≤4 short bullets at full body size on a sparse canvas; none reads as a wall of text, and p.17 and p.35 are transitional frames where prose is the right medium.

One prose-only frame is an exception in kind rather than in density: **p.25 "Why Y and Z Exist"** explains a temporal mechanism in three bullets, on a frame with no figure, no table, and no equation. That is reported once, as MECHANISM → FIGURE, and is deliberately **not** re-scored here or as a pacing defect.

### NARRATIVE ARC
Coherent end to end, and the bookends close properly. Open: Week 4 left "address field" undefined and the internal datapath unbuilt (p.2). Roadmap: three questions plus a declared single example (p.3). Act 1 answers "where" (p.4-15); Act 2 pivots to "how" with a figure before the notation (p.16-20); Acts 3-4 answer "how much wiring, at what cost" with the same instruction traced twice (p.21-34); the conclusion ties back on **both** open threads — p.35 ("addressing modes have a bus-organization cost too") explicitly reunites Act 1 with Act 4, and p.36 hands the *unfinished* part (`something has to generate T_1,T_2,T_3`) to Week 6. The Summary (p.37) restates the 3-vs-1 result, which is the deck's one number.

### PACING
Healthy. Longest theory runs: Act 1 is 11 frames but breaks every 2-3 for a figure, table or worked example (p.9, 11, 14, 15). Act 3 runs p.22-27 as figure → prose → **trace table** → prose → prose → check, i.e. three consecutive prose frames (p.25-27) after the table — at the edge of the 3-4 guideline, not over it, and the trace table at p.24 is the internal breather. Dense → example → dense → application rhythm is visible across acts. Transition placement is handled under Pattern 6.

### VISUAL RHYTHM
Dividers at p.4, 16, 21, 28 → gaps of 11, 4, 6, 7, and then 7 to the end. Against the "every 5-8 slides" guide, the Act 1 run (p.5-15, 11 content frames) is the outlier — but it is a single topic carried by three visuals and a table, so it does not feel undivided. Balance is good: 5 diagrams + 4 tables + 4 dividers spread over 37 substantive pages, with no three consecutive box-heavy frames.

### BOX FATIGUE (DECK-LEVEL)
**Fails the ~50% guideline: 24 of 33 ordinary frames (73%) carry at least one colored box**, 28 colored boxes in total (12 `block`, 9 `exampleblock`, 7 `alertblock`). Only 9 frames are box-free (p.13 modes table, p.16 blocks diagram, p.19 datapath, p.22 Y/Z prose, p.25 three-bus datapath, p.27 why-faster prose, p.29 comparison table, p.33 summary, p.34 references). The effect is that the boxes stop discriminating: a definition, an idiom, a question and a running total all look equally important, and the genuinely important ones (p.6 definition, p.24/p.30 running totals) have no visual privilege.
- **Recommendation:** Demote three classes — (i) "Running total" alertblocks (p.24, p.30) to a `\key{}` sentence; (ii) the trade-off `block`s (p.26, p.32) to plain `\good`/`\bad` lists, since the p.33 table already box-wraps the verdict; (iii) the "next question"/transitional `block`s (p.17, p.35). That alone takes coverage from 73% to ~55% without losing a definition, an idiom, or a question.
- **Severity:** Medium

### NOTATION CONSISTENCY
Strong, and cross-lecture-verified. `EA`, `M[EA]`, `←`, `[X]`, `T_1,T_2,…`, `Y`, `Z`, `Bus A/B/C` all match `.claude/rules/knowledge-base-CS401.md`'s Symbol Reference and registry conventions, and all of them reappear unchanged in `06-hardwired-control.tex`. `\gets` is used for transfer, `=` only for equality/definition. `M[1020]` rather than `MEM(1020)`. `SELA`/`SELB`/`SELD` match Week 4's definitions (see Pattern 2). Three small drifts:
1. **The CPU's internal bus is renamed between frames** — "internal bus" on p.18, "common bus" on p.22. The KB's registry names the anti-pattern explicitly ("renaming buses mid-deck") and prescribes "the common bus" for the single-bus organization. Use one name on p.18.
2. **Displacement symbol:** the deck writes `d` (`EA = [R2] + d`, p.11, p.15, and the p.14 table's `[R2] + d`), while the KB registry's own example uses `disp`. Either is defensible; having both live in the course is not.
3. **`A` (the instruction's address field) is used on p.6, p.8, p.9 and p.14 (`EA = A`, `M[A]`) but is nowhere in the KB's Symbol Reference** — nor is it defined in prose beyond p.8's parenthetical "where `A` is the address field itself."

### PRE-EMPTING STUDENT CONCERNS
Well handled in the main: "why is `Z` needed at all" is answered on p.25; "why not ten buses" on p.34; "is one design correct?" on p.33 ("neither design is correct — different points on the same trade-off curve"); cost claims are quantified in cycles rather than adjectives throughout. Residual issues:
1. **p.15 commits an apples-to-oranges cost comparison** — "One register read (to get `[R2]`) + one memory read (to get `M[EA]`) = cheaper than indirect addressing's two *memory* reads." Register and memory accesses are not the same cost unit, so the arithmetic does not add up as stated. Compare memory accesses only: "1 memory access instead of 2."
2. **The seven-mode count and the seven-mode table disagree on autodecrement** — p.6 promises seven modes; p.13 introduces "Autoincrement / Autodecrement"; the p.14 table has a single "Autoincrement" row. A student counting rows gets 7, but a student reading p.13 gets 8 and may wonder which is missing.
3. **p.29's `SELD` label** assumes Week 4 fluency. The frame's own caption explains it ("the `SELD` decoder (dashed) independently drives that register's load-enable line"), so this is adequate — noting it only because the dashed-vs-solid convention on that figure is the deck's one convention that is not stated in words.
4. **Render defect (not pedagogy, but it reaches the student):** pages **6, 22 and 29 print `[?]` where `[1]`/`[2]` belong.** `.log` records "Citation `Hamacher2002_computer_organization' on page 6 undefined", same for `Mano1993_computer_system_architecture` on pages 22 and 29, and "There were undefined references"; the `.aux` already holds the correct `\bibcite` entries, so the shipped PDF is a **two-pass build of a document that needs its third `xelatex` pass.** Both keys exist in `Bibliography_base.bib` and both entries are in the `.bbl`, so the bibliography itself is fine. A student sees three frames that look broken.

## Knowledge-Base Gaps (report as KB gaps, not deck defects)

1. **No `§12 Visual Grammar` section.** `knowledge-base-CS401.md` runs Course Profile → Anchor Textbooks → Notation Registry → Symbol Reference → Lecture Progression → COs → Lab → Empirical Applications → Design Principles → Anti-Patterns → R Code Pitfalls. `knowledge-base-template.md` has `## 12. Visual Grammar` and `knowledge-base-CS502.md` has one, so CS401 is the holdout. Consequence: the "approved figure per concept class" half of MECHANISM → FIGURE cannot run for this course, and this review could only judge *whether* each mechanism has a figure, not whether it is the sanctioned one. For CS401 the grammar would need to name at least: datapath/organization diagram, address-translation path (EA computation), step/timing trace (bus occupancy, control-step sequence — the very class this deck is missing on p.25), and comparison table (design trade-off).
2. **Symbol Reference is missing three Week 4/5 symbols the deck relies on:** `SELA`, `SELB`, `SELD` (defined in `04-registers-instructions.tex`) and `A` (the instruction's address field). A reviewer checking notation against the KB alone would wrongly flag `SELD` as undefined in Week 5.
3. **Notation Registry says `disp`, the deck says `d`** (see NOTATION CONSISTENCY item 2) — the registry should either bless `d` or the deck should be aligned.

## Critical Recommendations (Top 3-5)

1. **Split two of the five Socratic Checks so the deck actually teaches prediction (PREDICT → REVEAL, Medium).** p.12 ("Which Mode for `A[i]`?") and p.20 ("One Bus, or Many?") each become two frames: question, then answer. Move p.12's `\bad`/`\good` bullets after the divider at p.16 — no new content, and the p.14 table means the answer frame is a confirmation rather than a reveal. Relabel p.27 "Check" and leave it whole.
2. **Retitle the two comparison pairs and two mode frames (CLAIM TITLES, Medium).** p.24 → "One bus, three steps: park, compute, write back"; p.30 → "Two input buses and an output bus: one step"; p.26 → "Cheap wires, three cycles"; p.32 → "One cycle, three times the wiring". Then p.8 → "The address is baked in, so nothing can move" and p.9 → "Following a pointer costs a second read". Reading the titles in order should then reproduce the argument.
3. **Draw the single-bus timing mechanism (MECHANISM → FIGURE, Medium).** One bus-occupancy figure (rows `T_1/T_2/T_3` × columns bus / `Y` / `Z` / ALU / `R1`) placed on p.23 or p.25 closes the only mechanism in the deck taught by prose alone, and lets p.23, p.24 and p.25 share one picture instead of three descriptions of it.
4. **Fix the shipped `[?]` and re-verify the build (render, Medium).** Run the third `xelatex` pass and confirm zero "Citation ... undefined" lines in the `.log` before this deck is used — three visible frames currently show broken references.
5. **Get box coverage from 73% down to ~55% and standardise question boxes (BOX FATIGUE deck-level / Pattern 9, Medium).** Demote "Running total" (p.24, p.30), the two trade-off blocks (p.26, p.32) and the transitional block on p.17/p.35 to plain `\key{}`/`\muted{}` text; make p.5's "Socratic question" an `alertblock` like the other four.

**Also worth doing (Low):** make `Z` gold like `Y` (Pattern 8); put p.11's diagram above its formula (Pattern 12); add a divider before Synthesis (Pattern 6); carry `A[i]`'s addresses into the p.9 chain and the p.15 worked example (ONE RUNNING INSTANCE); rename p.18's "internal bus" to "common bus" and fix p.15's register-vs-memory cost comparison (NOTATION CONSISTENCY / Student Concerns); add an RTL micro-example on p.19 (Pattern 3).

**Issue counts:** 0 Critical, 8 Medium, 9 Low, 1 inapplicable pattern.

## Reviewer Meta (criteria generalisation test)

- **Fired correctly:** MECHANISM → FIGURE found exactly one genuine gap (the single-bus timing mechanism, p.23/25) and correctly **did not** fire on the two "Worked Trace" tables — the "a step trace is a table by nature" carve-out was necessary and sufficient here, and without it the check would have produced two false positives on the deck's best frames. CLAIM TITLES' ownership clause also did real work: the p.24/p.30 and p.26/p.32 pairs would otherwise have been reported three times (here, in PREDICT → REVEAL, and in Pattern 13).
- **Fired falsely unless constrained:** a naive MECHANISM → FIGURE pass would flag `SELD`/`SELA`/`SELB` on p.29 as undocumented ad-hoc notation; they are defined on a Week 4 frame, and the CS401 KB's Symbol Reference does not list them, so **KB-only checking produces a false positive here** — the KB, not the deck, is stale. Similarly, "Socratic Check: Counting Cycles" (p.27) *is* legitimately a worked example — it re-derives the total of the trace one frame earlier — and must not be scored as a prediction failure; the correct verdict is "fine, but it is not evidence that this deck teaches prediction."
- **Inapplicable, not violated:** Pattern 5 cannot be scored on any Beamer deck — `no-pause-beamer.md` bans the overlay mechanism the pattern prescribes, and the criteria already route problem→solution through PREDICT → REVEAL's "second frame is the only legal implementation" clause. Recommend marking Pattern 5 N/A for `.tex` decks in the reviewer itself, or restating it mechanism-neutrally, so future runs do not report a phantom violation.
- **Numbering clause:** correct and inert — this deck uses no numerals on its checks, so there was nothing to misfire on. (It would misfire only if read as "a deck with unnumbered checks has missing checks".)
- **Course-awareness:** the `§12 Visual Grammar` clause is well-formed but silently unenforceable for any course whose KB predates the template's §12 (CS401 here; likely CS301 and CS502's siblings too). Recommend the check state what to do when §12 is absent — this report treated it as a KB gap and scored only "has a figure at all", which seems the intended fallback but is not written down.
