# Substance Review: Slides/CS401/05-addressing-cpu-bus.tex

**Date:** 2026-12-07
**Reviewer:** domain-reviewer agent
**Target:** `Slides/CS401/05-addressing-cpu-bus.tex` (736 lines) + compiled `05-addressing-cpu-bus.pdf` (38 pages, 2026-12-07 23:17)
**Context checked:** `syllabi/CS401.md` (Weeks 4-6, 11), `.claude/rules/knowledge-base-CS401.md`, `Bibliography_base.bib`, `master_supporting_docs/CS401/supporting_books/Mano1993/index.md`, `.../Hamacher2002/index.md`, `Slides/CS401/04-registers-instructions.tex`, `06-hardwired-control.tex`, `11-parallel-pipeline-hazards.tex`

---

## Summary

- **Overall assessment:** **MAJOR ISSUES** — but *none of them mathematical*. Every hardware/arithmetic claim in this deck re-derives correctly (see the claim-by-claim table below); the majors are one citation-chapter error repeated twice and a non-converged PDF that prints `[?]` where its only two citations belong.
- **Total issues:** 13 (3 MAJOR, 10 MINOR)
- **Blocking issues (prevent teaching):** 3 — 2.1 (Hamacher Ch. 7), 2.2 (`[?]` in shipped PDF), 1.1 (Week 4→5 prerequisite contradiction)
- **Non-blocking issues (should fix when possible):** 10
- **Re-derivation result:** all 9 numeric/address claims PASS. The `3 cycles vs. 1 cycle` comparison is not just asserted — it is the true minimum for the traced designs (argument in claim C7).
- **New-criteria verdict (see META note):** re-derive-every-number — **applicable, applied, all PASS**. Code↔figure index — **applicable in the RTL/diagram sense, applied, PASS** (one port-model mismatch, MINOR). Concurrency acquisition order — **not applicable to this topic**; the bus-arbitration analogue was checked instead and PASSES.

### Claim-by-claim verdicts (re-derived, not pattern-matched)

| # | Claim (slide, page) | Verdict | Re-derivation / note |
|---|---|---|---|
| C1 | Immediate: operand is in the instruction word, "zero extra bus/memory cycles" (p.7) | **PASS** | Instruction still must be fetched; "**extra**" is the operative word and is correct. |
| C2 | Direct: `EA = A`, one memory read of `M[EA]` (p.8, p.14) | **PASS** | One operand read beyond fetch. Correct. |
| C3 | Indirect: `A = 300`, `M[300] = 500`, `M[500] = 42`, `EA = 500`, two memory reads (p.9) | **PASS** | Chain is self-consistent: address field 300 → pointer 500 → operand 42; `EA` labelled as 500 = the *address*, not the value (consistent with the KB's `EA`-vs-operand anti-pattern rule). Read count = 2 ✓ (excludes fetch, and the slide says "to get the pointer, … the operand"). |
| C4 | Register-indirect: `EA = [R2]`, one read; "indirect's cheaper cousin … one memory read instead of two" (p.10) | **PASS** | Correct accounting. |
| C5 | Worked example: `[R2] = 1000`, `d = 20` ⇒ `EA = 1000 + 20 = 1020`, operand from `M[1020]` (p.15) | **PASS** | Arithmetic re-computed: `1000 + 20 = 1020` ✓. Cost line (1 register read + 1 memory read < 2 memory reads) ✓. |
| C6 | `A[i] = A[i] + 1` in a loop ⇒ direct fails (address baked in), indexed/based wins (EA recomputed from a register) (pp.11-12) | **PASS** (with MINOR 4.1) | Argument is correct. Simplification: raw `[Rindex]` add assumes element size 1; a byte-addressed `int` array needs `i×4`. See 4.1. |
| C7 | Single bus: `R1 ← R2 + R3` = **3** control steps; `T1 Y←[R2] / T2 Z←[Y]+[R3] / T3 R1←[Z]` (p.24) | **PASS** | Verified *minimal*, not just plausible: one value per bus cycle (p.23 constraint) ⇒ two sources need two cycles; the ALU result cannot be placed on the bus in `T2` because `[R3]` occupies it ⇒ a `Z` latch, and the write-back must be a third cycle. 3 is the true minimum for this datapath. Each step has exactly **one** bus driver (see Lens 2 / concurrency analogue). |
| C8 | Three-bus: same transfer = **1** control step, `A=[R2], B=[R3], C=result` (p.30) | **PASS** | Correct for Mano's register-file + combinational-ALU model: read and write-back overlap. Destination select is independent of the data buses (SELD), so no conflict. |
| C9 | "Three times the bus wiring, plus the multiplexers" (p.32, p.33) | **PASS** | Data-path wire count ×3, and the deck adds "plus the multiplexers"; ≥3× is the right direction. |
| C10 | Synthesis: on a single-bus CPU each of indirect's two memory reads is "another multi-step bus transaction" (p.35) | **PASS** | A memory read on a one-bus datapath needs ≥2 steps (address `→` MAR via bus, then `MDR ← M`), so it is genuinely multi-step. No number asserted, direction correct. |
| C11 | Trace counts are *consistent* across weeks: Week 6 reproduces `T1/T2/T3` and `Y_in=D_ADD·T_1, Z_in=D_ADD·T_2, R1_in=D_ADD·T_3` | **PASS** | `06-hardwired-control.tex` lines 226-228, 427-429, 444-447 match line-for-line. |
| C12 | Week 4 recap: opcode + address fields, fetch→decode→execute, `PC/IR/MAR/MDR/AC/SP` (p.2) | **PASS** | All five registers and the cycle are in `04-registers-instructions.tex` (lines 150-159, 537-569). |
| C13 | Forward pointer "pipelining (Week 11)" (p.34) | **PASS** | `11-parallel-pipeline-hazards.tex`: "Parallel Processing and Pipeline Hazards … Flynn's Taxonomy, Instruction-Level Parallelism". |
| C14 | Mano, Fig. 5-4, p.129 for the single-bus datapath (p.22) | **PARTIAL** | Page and figure identity are right (index: "Fig 5-4, p.129, registers and memory connected to the common bus system") — but that figure shows the *basic computer* (AR/PC/DR/AC/IR/TR), not a register file + Y/Z + ALU; and Week 4 already cited the same figure for its own, different common-bus drawing. See 4.3. |
| C15 | Mano, Fig. 8-2, p.243, "Registers with common ALU", SELA/SELB/SELD (p.29) | **PASS** | Index (verified 2026-08-06 by page-by-page read): Fig 8-2 p.243 "Registers with common ALU — MUX-selected Bus A/Bus B into the ALU, decoder-selected destination on the output bus". The deck's description matches exactly. |
| C16 | "Hamacher Ch. 7 (addressing modes, bus organization)" (header line 6; p.29) | **FAIL** | See 3.1. |
| C17 | "Seven addressing modes" (p.6, p.37) | **PARTIAL** | See 4.4. |

---

## Lens 1: Assumption / Precondition Stress Test

### Issues Found: 2

#### Issue 1.1: Week 4 taught two simultaneously-active bus select lines on a *single* bus — Week 5's central constraint contradicts it, and nothing reconciles them
- **Slide:** p.22-23 ("The Single-Bus Datapath", "How the Single Bus Works"); the contradiction is inherited from `04-registers-instructions.tex` pp. "Register-Selection Signals: SELA / SELB / SELD" and "Worked Example: R1 ← [R2] over the Bus"
- **Severity:** **MAJOR**
- **Claim on slide (Week 5):** "Only *one* value can be on the bus at any instant. Every transfer between registers happens *through* the bus, one at a time."
- **Claim on slide (Week 4, lines 207-215):** "`SELA` — which register's contents go to the ALU's *first* input. `SELB` — which register's contents go to the ALU's *second* input." — presented on the **single** common-bus diagram (`04-...tex` line 162-204, one ALU tap at x=3.3).
- **Problem:** Two ALU input selects on one shared bus is exactly what Week 5 says is impossible (and what motivates the whole three-bus Act). A student who read Week 4 arrives at p.23 believing the machine already delivers two operands per cycle, then is told it cannot — with no acknowledgement. Worse, the Week 5 trace (`T2: Z ← [Y]+[R3]`) uses a design with *no* SELA/SELB at all, while Week 4's transfer used SELA/SELD on the same bus. This is a prerequisite-level contradiction, not a simplification.
- **Suggested fix:** One sentence on p.22 or p.23: "In Week 4, `SELA`/`SELB` named which register fed the *ALU* on the shared bus — note that only one of them could be active per cycle there, which is exactly the bottleneck this week quantifies. `SELA`/`SELB` here are the two MUX selects of the three-bus design (p.29)." (Owner of the root cause: the Week 4 deck; but Week 5 is where it detonates.)

#### Issue 1.2: The single-cycle three-bus claim rests on an unstated assumption (combinational ALU + edge-triggered register-file write)
- **Slide:** p.30 (three-bus trace), p.31 ("Why Three Buses Are Faster"), p.33 (comparison table)
- **Severity:** MINOR
- **Claim on slide:** "Both operands read *and* the ALU output written back, all in one cycle"; "Bus C lets the result be written back *in the same cycle* it is computed".
- **Problem:** Both statements are true only if (a) the ALU's add settles within the clock period (no registered ALU inputs), and (b) the register-file write lands at the *end* of the cycle, after the reads that same cycle. Neither is stated; the deck never says "combinational ALU" anywhere. A sharp student will ask "can a register be read and written in the same cycle?" — and for `R1 ← R1 + R2` (destination also a source) the answer depends entirely on (b). The single-bus 3-step count has the same hidden premise in `T2` (bus transfer + ALU + `Z` latch in one cycle).
- **Suggested fix:** Add a half-line on p.19 (RTL/control-step slide) or p.22: "a control step assumes the ALU is combinational and the register file latches on the clock edge — read now, write at the end of the same cycle." That one sentence makes both the 1-cycle and the 3-cycle counts auditable.

*Assumptions that ARE properly stated (credit where due):* "only one value on the bus at any instant" is named explicitly as "the core constraint" (p.23); the register file's basis for parallelism ("2 read ports", "1 write port") is drawn on p.29; the `Y`/`Z` registers are labelled as a course simplification in the footnote rather than passed off as Mano's.

---

## Lens 2: Derivation Verification

### Issues Found: 3

#### Issue 2.1: Bibliography renders an internal repo note to students; two citations render as `[?]`
- **Slide:** p.38 (References); p.6, p.22
- **Severity:** **MAJOR** (citation/bibliographic half; see also 3.1 for the chapter error)
- **Claim / state on shipped artifact:** page 38 prints, under the real citation: "*ISBN 978-0-07-338065-0. Bib key retained as Hamacher2002\_computer\_organization for citation-key stability across existing lectures; the file indexed under master\_supporting\_docs/CS401/supporting\_books/Hamacher2002/ and page-cited by Week 8 is this 6th edition … see that folder's index.md Edition notice, 2026-08-11.*"
- **Problem:** (a) The `note = {...}` field in `Bibliography_base.bib` (lines 45-51) is editorial bookkeeping and is typeset verbatim on a student-facing slide — it references a directory path and `index.md` the student cannot open. (b) The shipped PDF prints `[?]` on p.6 ("…a code idiom you already know [?].") and p.22 ("[?] — cf. Fig. 5-4…") while p.29 prints `[2, 1]` — i.e. the delivered PDF is *not a converged build*. I verified this by rebuilding the deck from a copy in a scratch directory (3-pass XeLaTeX + BibTeX): the fresh build has **0** undefined-citation warnings and **no** `[?]` anywhere. The shipped `.log` also carries "There were undefined references" + "Rerun to get cross-references right", while `.pdf` (23:17) is newer than `.aux`/`.log` (23:14) — the artifacts are out of step.
- **Suggested fix:** Move the edition commentary out of the `note` field into a BibTeX comment or into the `Hamacher2002/index.md` (which already carries it); then re-run the full 3-pass compile (xelatex → bibtex → xelatex → xelatex) and confirm no `[?]` remains. This is a two-minute fix and it is the single most student-visible defect in the deck.

#### Issue 2.2: Displacement formula in the prose block and in the figure differ by the term that gives the mode its name
- **Slide:** p.11 ("Displacement Addressing — How Arrays Actually Work"), lines 205-233
- **Severity:** MINOR
- **Claim on slide:** block: `EA = [register] + displacement`; figure caption: `EA = [Rbase] + [Rindex]`.
- **Problem:** The general family formula has a *displacement field*; the figure's formula has two *registers* and no displacement term. Either reading is defensible on its own (an index register can hold the displacement), but presented together, the term `d` silently disappears between the definition and the picture — and the side-by-side table (p.14) then defines displacement as `EA = [R2] + d`. A student comparing p.11's picture with p.14's table sees two different formulas for one mode.
- **Suggested fix:** Pick one and make all three agree, e.g. keep `EA = [R_base] + d` on the figure and label `R_index` as "holds `d` (for `A[i]`, `d = i`)" — or state on the block that the family is "register + register-or-constant", listing `[R_base]+d` (displacement), `[R_base]+[R_index]` (indexed), `[PC]+d` (relative).

#### Issue 2.3: The single-bus trace's RTL is correct but the register file is drawn with two mutually exclusive models
- **Slide:** p.29 ("The Three-Bus Datapath"), lines 564-573
- **Severity:** MINOR
- **Claim on slide:** box label "R0..R3 / 2 read ports / 1 write port", with **four** distinct output lines leaving the box into two 2-input MUXes (`(1.0,1.2)→MUXA`, `(1.0,0.6)→MUXA`, `(1.0,-0.6)→MUXB`, `(1.0,-1.2)→MUXB`).
- **Problem:** A true 2-read-port register file is selected by two *register addresses* and needs no external MUX. Drawing per-register output lines into MUXes means the box is "4 registers with gated outputs" — no "ports" in the RAM sense. The two models have different cost stories (MUX vs. extra ports), which matters because p.32/p.33 charge the design for "multiplexers" while p.29's label charges it for "ports".
- **Suggested fix:** Keep the MUXes and relabel the box "R0..R3 (4 registers)" + "1 write port (SELD)" — or keep "2 read ports" and delete the MUXes, putting SELA/SELB on the register-address inputs. (Mano Fig 8-2 uses the MUX form, so the first option is the faithful one.)

*All other derivation checks PASS:* stepped trace ↔ stated cycle count (C7, C8), control-step numbering consistent with Week 6, no step in either trace puts two non-orthogonal transfers on one bus (checked step by step — `T1` driver = RF, `T2` driver = RF, `T3` driver = `Z`; `Y` is load-only and `Z` is an ALU-side latch, so neither can contend), and the `EA`-vs-contents discipline holds throughout (no slide writes "EA = 42" where 42 is the value).

---

## Lens 3: Citation / Textbook Fidelity

### Issues Found: 2

#### Issue 3.1: "Hamacher Ch. 7" is wrong for addressing modes in *any* edition, and wrong for CPU-internal bus organization in the edition this deck prints
- **Slide:** header comment line 6 ("Anchor reading: Hamacher Ch. 7 (addressing modes, bus organization)"); p.29 ("the same three-bus principle is also presented in Hamacher Ch. 7")
- **Severity:** **MAJOR**
- **Claim on slide:** Addressing modes and CPU single/multi-bus organization are in Hamacher **Ch. 7**.
- **Problem:** Two separate errors, one of which is an edition trap the repo has already documented:
  1. **Addressing modes are never Ch. 7.** In Hamacher's *Computer Organization and Embedded Systems* the material is Ch. 2 ("Machine Instructions and Programs") — in both the 5th and 6th editions. No edition places addressing modes in Ch. 7.
  2. **Ch. 7 means different things in the two editions, and the deck cites the wrong one.** `Bibliography_base.bib` lines 39-52 and `master_supporting_docs/CS401/supporting_books/Hamacher2002/index.md` (Edition notice, 2026-08-11) both record that **the file on disk is the 6th edition (2012)**, where **Ch. 7 = "Input/Output Organization"** — §7.1 "Bus Structure" is the *external* system bus (p.228), not the CPU-internal single/multi-bus datapath. The 6th-ed printing is what this deck's own References slide shows, so the citation is self-contradictory: the deck cites a chapter of a book it identifies by an edition in which that chapter contains something else. (The "Ch. 7 = CPU buses" reading matches the **5th** edition, whose Ch. 7 is "Basic Processing Unit" — which is why the stale citation survives.) For a register file + ALU datapath, the 6th-edition chapter is the processing-unit chapter, not Ch. 7.
- **Note:** this is *not* a new discovery — `Hamacher2002/index.md` line 44 and `knowledge-base-CS401.md` line 34 already flag "every 'Hamacher Ch. N' citation in `syllabi/CS401.md` and the CS401 Slides for Weeks 1-2, 4-7, 9-11 needs re-verification against the current 6th-edition file" as outstanding work. Week 5 is one of the un-reverified sites, and `syllabi/CS401.md` line 33/96 propagates it.
- **Suggested fix:** Delete "Ch. 7" from the header (keep "Mano Ch. 8" as the page-verified anchor and cite Hamacher at chapter level only after re-verification), and on p.29 either drop the Hamacher half of the citation or reword to "bus organization in Hamacher's processing-unit chapter". Then fix the syllabus rows 33 and 96 and KB lines 173-174 so the error stops propagating — the Mano cross-check of 2026-08-06 (`Mano Ch. 7` → `Ch. 8`) was applied; the Hamacher half of the same rows was not.

#### Issue 3.2: Fig. 5-4 is cited for a datapath the figure does not contain — and it is the same figure Week 4 already used for a different drawing
- **Slide:** p.22 ("The Single-Bus Datapath"), lines 449-452
- **Severity:** MINOR
- **Claim on slide:** "`\cite{Mano1993}` — cf. Fig. 5-4, p.129 (registers and memory on the common bus system); the `Y`/`Z` buffer registers shown here are this course's pedagogical simplification of the ALU operand path."
- **Problem:** Page and figure identity are verified correct (`Mano1993/index.md`: "Fig 5-4, p.129 — registers and memory connected to the common bus system"). But that figure is the *basic computer* register set (AR/PC/DR/AC/IR/TR + memory), with no register file R0..R3, no `Y`/`Z`, and no ALU hung off the bus. The hedging sentence covers `Y`/`Z` only; it does not cover the register file or the bus-fed ALU. Compounding it, `04-registers-instructions.tex` (lines 162-204) already cites **the same figure, same page** for a differently-shaped common-bus diagram — so a student who flips to p.129 expecting this week's picture finds last week's machine. (The deck also *drops* MDR from this datapath, which Week 4 had, so the drawn machine cannot execute the memory operands the deck's own synthesis slide discusses — see 4.2.)
- **Suggested fix:** Keep Fig. 5-4 for the *concept* but add a pointer to where the register-file-plus-ALU form actually lives (Mano §8-2, Fig. 8-2 / Table 8-3's microoperations, p.242-246), and extend the hedge from "`Y`/`Z` are a simplification" to "the register file and bus-fed ALU are a re-drawing; Mano's Fig. 5-4 shows the basic computer's own registers".

---

## Lens 4: Code / Worked-Example Alignment

### Issues Found: 3

#### Issue 4.1: The `A[i]` example silently assumes element size 1
- **Slide:** p.11 (figure and line 232-233: "base register holds `&A[0]`, index register holds `i`, hardware adds them"); p.12
- **Severity:** MINOR
- **Claim on slide:** "This is exactly how `A[i]` is compiled" with `EA = [Rbase] + [Rindex]`.
- **Problem:** For a real `int` array on a byte-addressed machine the offset is `i × 4` (or a shifted index / unscaled addressing mode), not `i`. This is the exact example the deck's motivating slide (p.5) opens with — `A[i] = A[i] + 1` on an `int` array — so the picture and the motivation disagree about scale by a factor of 4. Pedagogically defensible as a simplification, but it is an edge case a GATE-level student is graded on.
- **Suggested fix:** One parenthetical on p.11: "for 4-byte elements the hardware forms `[R_index]×4` (a shift, or an unscaled index mode); we show the scale-free form."

#### Issue 4.2: The single-bus datapath has no MDR, but the same deck reasons about memory reads over that bus
- **Slide:** p.22 (datapath) vs p.35 (synthesis) and p.18 ("The CPU's Internal Building Blocks")
- **Severity:** MINOR
- **Claim on slide:** p.22's datapath contains PC, MAR, IR, R0..R3, Y, ALU, Z — no MDR. p.35: "each of those reads is itself another multi-step bus transaction".
- **Problem:** Without MDR the drawn machine has no path for memory *data*; only addresses reach memory (via MAR). This is also a regression from Week 4, whose common-bus slide draws MAR **and** MDR (`04-...tex` lines 190-193). The synthesis argument (which is correct) presumes the MDR path the diagram omits.
- **Suggested fix:** Add MDR beside MAR on p.22 (Mano's Fig 5-4 has DR/MDR for exactly this reason), or add one clause: "memory operands are out of scope for today's trace — `MDR` reappears when we need `LOAD`/`STORE`."

#### Issue 4.3: p.18 draws a direct register-file → memory data path
- **Slide:** p.18 ("The CPU's Internal Building Blocks"), line 354: `\draw[->, thick] (REG.east) -- (MEM.west);`
- **Severity:** MINOR
- **Claim on diagram:** a direct arrow from the register file to the "MAR / MDR ↔ Memory" box.
- **Problem:** No such data path exists; data goes register ↔ bus ↔ MDR ↔ memory. Week 4 explicitly teaches "`MDR` (data in transit to/from memory)". The comment calls this establishing shot "deliberately low-detail", but low-detail is not the same as a wire that does not exist, and it is the one wrong arrow in an otherwise careful set of figures.
- **Suggested fix:** Delete the arrow, or route it from the internal bus to the MAR/MDR box.

*Code↔figure indexing check (new criterion) — **applicable and PASS:*** every element the trace tables name is drawn, with the same index: `R1/R2/R3` are members of the drawn `R0..R3` file; `Y` and `Z` are single instances (no `Y_i`/`Z_i` ambiguity); `Bus A/B/C` in the p.30 table map 1:1 onto the `Bus A (SELA)`/`Bus B (SELB)`/`Bus C` labels on p.29; the write-back target in `T1` is the SELD-selected destination, matching the dashed decoder line drawn to `RF.north`; and no trace step references a register or bus the figure does not contain. The only indexing-level defect is the port-count label (2.3), which is a model mismatch rather than a wrong element.

---

## Lens 5: Backward Logic Check

Reading from the takeaway backwards:

- p.37 ("Seven addressing modes…") ← p.6's count ← pp.7-13's slides: **breaks at the count** (see 4.4 below) but every *individual* mode is supported.
- p.37 ("needs `Y`/`Z` buffering, more cycles") ← p.24-25 ← p.23's single-bus constraint: **sound**; the constraint is stated before it is used, which is the right order.
- p.37 ("3 cycles vs. 1") ← p.33 table ← pp.24/30 traces: **sound and checkable**; both counts exclude fetch on both sides, so the comparison is apples-to-apples (worth saying explicitly — 4.5).
- p.29's Hamacher claim ← nothing earlier supports it ← `Bibliography_base.bib`: **circular/unverifiable** — the deck never establishes what Hamacher Ch. 7 contains (3.1).
- p.23's premise ← Week 4: **contradicted** (1.1).
- p.35's synthesis ← pp.9, 22: **sound** in direction, but assumes the MDR path p.22 does not draw (4.2).

### Issues Found: 2

#### Issue 5.1: "Seven addressing modes" over-counts what the deck motivates and under-counts what it names
- **Slide:** p.6 ("We will meet seven modes"), p.37 ("Seven addressing modes, each motivated by a real code idiom")
- **Severity:** MINOR
- **Problem:** The p.14 table has exactly 7 rows, but the deck elsewhere exercises **eight** modes: p.13 is titled "Autoincrement / **Autodecrement** Addressing" and defines autodecrement as "steps backward (stack push)" — a distinct mode with no table row and no idiom block. Conversely **relative** addressing is named twice (p.6 "relative jumps"; p.11 "Family: relative, based, indexed") but never given a slide, a table row, or an idiom — so "each motivated by a real code idiom" is false for it. Mano's own Table 8-6 tabulates eight modes, so a student checking the anchor text will find a different count.
- **Suggested fix:** Either say "seven modes" and drop the autodecrement sentence from p.13's bullet (or fold it as "(the direction reversed)"), or say "eight modes" and add an `Autodecrement` row to p.14 plus one line on relative addressing (it is genuinely useful — it is how PC-relative branches work, and Week 7/8 use it).

#### Issue 5.2: `EA` is defined as possibly-a-register, then declared inapplicable to register mode
- **Slide:** p.6 (definition) vs p.14 (table rows), lines 103-107 / 274-278
- **Severity:** MINOR
- **Claim on slide:** "the actual memory location **(or register)** holding the operand"; table then gives `EA = --- (value in reg.)` for Register and `---` for Immediate.
- **Problem:** If `EA` may be a register, register addressing has `EA = R2`; Mano's Table 8-6 lists `EA = R` for register mode. Declaring it "does not apply" contradicts the deck's own definition and the KB's rule that `EA` is *always* the computed address. (For immediate, "no `EA`" is defensible — the operand is not at an address.)
- **Suggested fix:** Say `EA = R2` in the register row, and for immediate say "the operand is the field itself — nothing to address."

*Additional MINOR from the backward read:*

#### Issue 5.3: Cycle counts are quoted as if they were whole-instruction counts
- **Slide:** p.24 alertblock ("**3 control steps** for one `ADD`"), p.33 table row "Cycles for `R1 ← R2+R3`: 3 / 1"
- **Severity:** MINOR
- **Problem:** Both figures are **execute-phase** only. Fetch and decode on a single bus are themselves ~4 steps (Mano's `T_0-T_3`), so "3 control steps for one ADD" and a bare row labelled "Cycles" overstate by omission. The hedging elsewhere ("complete *data movement* in a single control step") is right; the alertblock and the table are not hedged.
- **Suggested fix:** "3 control steps for the **execute phase** of one ADD (fetch not counted — same exclusion on both sides of the comparison)."

---

## Cross-Lecture Consistency

- **Week 4 (prerequisite):** recap claims all verified (C12). `RTL` is *not* actually new — Week 4 already wrote `R1 ← [R2]` (line 234) — so p.19's "RTL notation (added to the course registry)" is a formalization, not a first appearance. Harmless, but "formalized here" would be more accurate than "added".
- **Week 4 → 5 seam (MAJOR, 1.1):** `SELA`/`SELB`/`SELD` are introduced in Week 4 against a single common bus and re-used in Week 5 against two MUX-selected buses, with no reconciliation. See 1.1.
- **Week 6:** inherits the identical trace table and the identical `T_1/T_2/T_3` control equations — exact match (`06-...tex` 226-228 / 427-429 / 444-447). **PASS.** Week 5's promise ("we wrote `T_1,T_2,T_3` by hand; something must generate them") is paid off verbatim.
- **Week 11:** pipelining pointer accurate. **PASS.**
- **Notation registry:** `Bus A/B/C` naming and the "single-bus = the common bus, unlabeled" convention match `knowledge-base-CS401.md` line 60. `Y`, `Z`, `EA`, `T_i` all match the registry (lines 91-94). **PASS.** The one deviation is `EA = ---` for register mode (5.2).
- **Propagation:** the Hamacher Ch. 7 error also sits in `syllabi/CS401.md` lines 33 and 96, `knowledge-base-CS401.md` lines 173-174, and `04-registers-instructions.tex` line 11 — fixing only the deck will not stop it.

---

## Critical Recommendations (Priority Order)

1. **[MAJOR] Fix the two `[?]` citations by rebuilding, and move the edition note out of the printed bibliography.** Re-run xelatex → bibtex → xelatex → xelatex (I verified from a scratch copy that a clean 3-pass build resolves both citations and prints no `[?]`); move the `note={...}` text from `Bibliography_base.bib` lines 45-51 into a comment. Students currently see `[?]` on p.6 and p.22 — the deck's *only* two sources are invisible on half the slides that cite them.
2. **[MAJOR] Retire "Hamacher Ch. 7" for this week.** Addressing modes are Ch. 2 in every edition; CPU-internal bus organization is not Ch. 7 in the 6th edition on disk (where Ch. 7 is I/O Organization, §7.1 being the external bus). Remove it from header line 6 and reword p.29; then correct `syllabi/CS401.md` lines 33/96 and `knowledge-base-CS401.md` lines 173-174, and add Week 5 to the `Hamacher2002/index.md` re-verification follow-up.
3. **[MAJOR] Reconcile the `SELA`/`SELB` meaning across the Week 4→5 seam.** One sentence on p.22/23 that Week 4's two ALU-input selects could never be active together on one bus — the bottleneck this week quantifies. Without it, Week 5's central constraint reads as contradicting the prerequisite deck.
4. **[MINOR] Make the displacement formulas agree** (p.11 block vs figure vs p.14 table), and add the `×4` scale parenthetical.
5. **[MINOR] Fix the two datapath-figure inaccuracies:** add MDR to p.22 (or scope it out explicitly), delete the direct register-file→memory arrow on p.18, and choose one register-file model on p.29 (MUXes *or* 2 read ports).
6. **[MINOR] Tighten the accounting language:** "seven" vs autodecrement/relative (p.6/p.13/p.37); `EA = R` for register mode; "execute phase only, fetch excluded" on p.24 and p.33.
7. **[MINOR] State the combinational-ALU / end-of-cycle-write assumption once** (p.19 or p.22) — it is the premise behind both the 1-cycle and 3-cycle numbers.

---

## Positive Findings

- **The 3-vs-1 cycle comparison is real, not rhetorical, and I could not break it.** Re-deriving rather than accepting: with one bus and one source per cycle, two operands force two cycles, the ALU result cannot reach the bus while the second operand occupies it (hence `Z`), so the write-back must be a third — 3 is the true minimum for the drawn datapath, and 1 is genuinely achievable on the three-bus version because `SELD` decouples destination selection from the data path. The deck's central quantitative claim survives an adversarial re-derivation, which is exactly what this check exists to test.
- **The `Y`/`Z` honesty is exemplary.** Rather than smuggling a non-Mano construct into a Mano citation, p.22's footnote states outright that the buffer registers are "this course's pedagogical simplification of the ALU operand path", and the Mano citations it *does* make (Fig. 8-2, p.243, "Registers with common ALU"; Fig. 5-4, p.129) are page-accurate against the indexed sources (Fig. 8-2 was verified page-by-page in the 2026-08-06 indexing pass). The corrected Mano Ch. 7 → Ch. 8 fix from that pass is properly reflected here.
- **Every control step in both traces is bus-legal.** I have ticked each step of each trace: no step has two drivers on the common bus, no address/data pair collides, `Y` never drives and `Z` never contends, and the three-bus `T_1` drives exactly one source per bus with a single SELD-selected destination. This is the RTL analogue of a lock-ordering proof, and the deck passes it.

---

## META: applicability of the new criteria to this topic

- **Re-derive every number — applicable and applied.** All 9 numeric/address claims (1020; 300→500→42; 1/2/1/2 memory reads by mode; 3 vs 1 control steps; ×3 wiring; 38 pages) were recomputed or re-counted from the source, not carried over. All PASS. This is also where the deck is strongest.
- **Code↔figure indexing — applicable in the *hardware* sense and applied.** There is no program code in this deck, but the RTL trace tables are the "code" and the TikZ datapaths are the "figures", so the check translates directly: same register set, same single-instance buffers, same bus labels, same destination-select mechanism. Result: PASS, with one port-model mismatch (2.3) that is a modelling slip rather than a wrong-element indexing bug. **This check would have been wrong to mark inapplicable.**
- **Concurrency acquisition order — genuinely inapplicable, and I did not manufacture a finding.** There is no concurrent program, no monitor, no `while`-re-test, no lock here: **no process ever acquires anything**, so per-path acquisition order and A-then-B/B-then-A inversion have no referent. The nearest true analogue — *bus mutual exclusion / one driver at a time* — is covered by Lens 1's hardware clause and Lens 2's "no two non-orthogonal transfers sharing a bus in one step" bullet. I checked that analogue explicitly (each control step has exactly one bus driver, both traces, both designs) and it PASSES; the deck even names the constraint as "the core constraint" before using it. So: **concurrency check = N/A (declared, not forced); mutual-exclusion analogue = applicable and PASS.**
- **`if`-vs-`while` sub-check — inapplicable** for the same reason (no condition-variable wait exists in the material).

*In one line for the skill owner:* the three new criteria are not uniformly applicable to hardware decks — the numbers and index checks transfer cleanly and did real work here (one PARTIAL citation-fit finding and one port-model finding came out of them); the lock-ordering check does not transfer at all, and the honest disposition is "N/A, with the single-driver analogue checked instead", which is what this review did.
