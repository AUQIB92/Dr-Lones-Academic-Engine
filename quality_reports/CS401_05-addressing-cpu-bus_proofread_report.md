# Proofreading Report — CS401/05-addressing-cpu-bus.tex

**File:** `Slides/CS401/05-addressing-cpu-bus.tex` (736 lines, 38 PDF pages)
**Reviewer:** proofreader agent (`/proofread` protocol)
**Date:** 2026-12-07
**Artifacts checked:** source `.tex`; `05-addressing-cpu-bus.log` / `.blg` / `.bbl`; compiled `05-addressing-cpu-bus.pdf` (text layer + page images at pages 2, 9, 10, 11, 13, 14, 18, 19, 22, 24, 29, 30, 33, 35, 37, 38)
**Cross-checked against:** `Bibliography_base.bib`; `master_supporting_docs/CS401/supporting_books/Mano1993/index.md`; `master_supporting_docs/CS401/supporting_books/Hamacher2002/index.md`; `.claude/rules/knowledge-base-CS401.md` (Notation Registry + Symbol Reference); `syllabi/CS401.md`
**Prior pass:** `quality_reports/05-addressing-cpu-bus.tex_proofread_report.md` (2026-10-28, 18 issues) — its findings are tracked in the "Repeat findings" table at the end.
**No source files were edited.**

---

## Summary

| Category | High | Medium | Low | Total |
|---|---|---|---|---|
| Grammar | 0 | 1 | 6 | 7 |
| Typo | 0 | 0 | 0 | 0 |
| Overflow / Typography | 0 | 1 | 2 | 3 |
| Consistency (notation, terminology, citation format) | 1 | 7 | 4 | 12 |
| Academic Quality (citations, claims, diagram accuracy) | 2 | 3 | 7 | 12 |
| **Total** | **3** | **12** | **19** | **34** |

Headline: **the deck does not currently cite anything successfully** — all three `\cite` calls render as `[?]` in the shipped PDF (Issue 1), and the References slide prints internal repository housekeeping text to students (Issue 3). Both are build/bibliography defects, not writing defects. The writing itself is clean: no misspellings, no duplicated words, no search-and-replace artifacts, and no overfull hbox above 10 pt (only one underfull hbox, at line 658).

---

## HIGH severity

### Issue 1: All three citations render as `[?]` in the compiled PDF
- **File:** 05-addressing-cpu-bus.tex
- **Location:** line 113 (`Hamacher2002_computer_organization`), line 449, line 592 (`Mano1993_...`, `Hamacher2002_...`) → PDF pages 6, 22, 29
- **Current:** `[?].` (page 6, end of the "Definition: Addressing Mode" bullet); `[?] --- cf. Fig.~5-4, p.129` (page 22); `Hamacher Ch.~7 [?, ?].` (page 29)
- **Proposed:** Fix the build: run one further XeLaTeX pass so the `.bbl` written by BibTeX is absorbed into the `.aux` (`cd Slides/CS401 && TEXINPUTS=../../Preambles:$TEXINPUTS xelatex -interaction=nonstopmode 05-addressing-cpu-bus.tex`). No source edit needed. Verify pages 6/22/29 show `[1]`/`[2]` and that `LaTeX Warning: There were undefined references` disappears from the log.
- **Category:** Consistency (citation format / build)
- **Severity:** **High**
- **Evidence:** `05-addressing-cpu-bus.log` lines 1008, 1048, 1067, 1071 (`Citation ... undefined`), line 1128 (`There were undefined references`), line 1131 (`Label(s) may have changed. Rerun ...`). `05-addressing-cpu-bus.bbl` exists and is correct, so this is a missing final pass only. **This contradicts the prior report's "citation keys resolve correctly" positive finding** — the keys *are* valid, but nothing is rendered.

### Issue 2: "Hamacher Ch. 7" is the wrong chapter for the three-bus principle (repeat of the exact error class already fixed twice in this course)
- **File:** 05-addressing-cpu-bus.tex
- **Location:** line 591 (student-facing); also the header comment, lines 6–7
- **Current:** "the same three-bus principle is also presented in Hamacher Ch.~7" / header: `% Anchor reading: Hamacher Ch. 7 (addressing modes, bus organization);`
- **Proposed:** Re-verify against the 6th-edition table of contents, then either (a) cite the chapter that actually carries the processing-unit / multiple-bus datapath material, or (b) drop the chapter number and write "the same three-bus principle is standard treatment (see Mano, Fig.~8-2; Hamacher, processing-unit chapter)". Per the repo's own index, Hamacher 6th ed. **Ch. 7 is "Input/Output Organization"** (§7.1 Bus Structure, §7.2 Bus Operation, §7.3 Arbitration, §7.4 Interface Circuits, printed pp. 227–242) — an *external* bus, not the CPU-internal register/ALU buses this slide is about.
- **Category:** Academic Quality (citation points to the wrong chapter)
- **Severity:** **High**
- **Evidence:** `master_supporting_docs/CS401/supporting_books/Hamacher2002/index.md` line 32 (Ch. 7 = I/O Organization, page-verified 2026-08-11) and lines 5–15 (edition notice: the file on disk is the **6th** ed.; the Weeks 4–7 citations were built against a **5th**-edition file no longer present, and `.claude/rules/knowledge-base-CS401.md` flags "Weeks 1-2, 4-7, 9-11 ... citations built against a different, no-longer-present edition — need re-verification, not just re-indexing"). The `.bib` entry the citation resolves to explicitly describes the **6th** edition, so the reader is being pointed at the wrong chapter of the right book. Note the same "Ch. 7" anchor is carried by `syllabi/CS401.md` Week 5 and `04-registers-instructions.tex` line 570 — a cross-file fix, hence worth flagging loudly rather than patching silently.

### Issue 3: Internal repository housekeeping text is printed on the References slide
- **File:** 05-addressing-cpu-bus.tex (source of the text: `Bibliography_base.bib` lines 45–51, `note` field)
- **Location:** line 730–734 (References frame) → PDF page 38, under the Hamacher entry
- **Current:** "ISBN 978-0-07-338065-0. Bib key retained as Hamacher2002\_computer\_organization for citation-key stability across existing lectures; the file indexed under master\_supporting\_docs/CS401/supporting\_books/Hamacher2002/ and page-cited by Week 8 is this 6th edition, not the 5th ed. (2002) the key name suggests -- see that folder's index.md Edition notice, 2026-08-11."
- **Proposed:** Move that maintenance note out of the printed bibliography — convert it to a `%` comment in `Bibliography_base.bib` (or a non-printing field such as `annote`, or `note = {}` with the provenance recorded in the index file instead). Student-facing slide should read: "V. Carl Hamacher, Zvonko G. Vranesic, Safwat G. Zaky, and Naraig Manjikian. *Computer Organization and Embedded Systems*. McGraw-Hill, 6th edition, 2012."
- **Category:** Academic Quality
- **Severity:** **High**
- **Rationale:** this is the one slide a student is most likely to screenshot for a reference list; it currently exposes internal file paths, a 2026-08-11 audit date, and an admission about "citation-key stability across existing lectures". Fixing the `.bib` note (not this deck) also cleans up every other CS401 deck that cites the same key.

---

## MEDIUM severity

### Issue 4: "Displacement addressing" is renamed "indexed/based addressing" two slides later, never reconciled (repeat)
- **File:** 05-addressing-cpu-bus.tex
- **Location:** line 205 (frame title "Displacement Addressing --- How Arrays Actually Work") vs. lines 245 and 248–249 ("Indexed/based addressing wins"; "This is why indexed addressing exists")
- **Current:** `\good{Indexed/based addressing wins}` / "This is why indexed addressing exists"
- **Proposed:** `\good{Displacement (indexed/based) addressing wins}` and "This is why the indexed/based form of displacement addressing exists", or add to the "Family" block at line 206: "\emph{indexed} and \emph{based} are the two common special cases."
- **Category:** Consistency (terminology)
- **Severity:** Medium
- **Rationale:** the side-by-side table (line 279) has only a "Displacement" row, so a student looking the term up finds no "indexed" entry — and GATE-style questions use both names.

### Issue 5: Autodecrement is taught but missing from the comparison table; "seven modes" is therefore ambiguous (repeat)
- **File:** 05-addressing-cpu-bus.tex
- **Location:** lines 253–265 (frame "Autoincrement / Autodecrement Addressing") vs. lines 274–281 (table rows); "seven modes" at lines 112 and 701
- **Current:** prose: "Autoincrement steps forward (array traversal, stack pop); autodecrement steps backward (stack push)." — table has rows Immediate / Direct / Indirect / Register / Register-indirect / Displacement / Autoincrement (no autodecrement row)
- **Proposed:** Relabel the table row ``Autoincrement / Autodecrement`` with EA `$[R2]$, then $R2{\pm}n$ (or $R2{\pm}n$, then $[R2]$)`, **or** add an eighth row and change lines 112/701 from "seven" to "eight".
- **Category:** Consistency
- **Severity:** Medium
- **Rationale:** the deck's own count of seven only works if the two decrement/increment behaviours are folded together — but the table shows only one of them, and the frame title advertises both. Mano's Table 8-6 (the indexed source for this material) lists them as separate modes, so students revising from the table will come up one mode short.

### Issue 6: `M[EA]` is defined as "the memory cell", then used to mean "the contents of the cell"
- **File:** 05-addressing-cpu-bus.tex
- **Location:** definition at line 367; conflicting uses at line 138, line 167, line 276, line 297
- **Current:** line 367: "`$M[\text{EA}]$` means the memory cell at address `EA`." — but line 138: "One memory read to fetch the operand from `$M[\text{EA}]$`"; line 167: "`$M[500] = 42$`\\(operand)"; line 276 (table): `$M[A]$`; line 297: "Operand fetched from `$M[1020]$`"
- **Proposed:** line 367 → "`$M[\text{EA}]$` denotes the \emph{contents} of the memory cell at address `EA` (same convention as `$[X]$` for registers)." Then all four downstream uses are correct as written.
- **Category:** Consistency (notation)
- **Severity:** Medium
- **Rationale:** the deck defines a *cell* and then writes equations in which the same symbol is a *value*; on a pointer-dereference slide where the whole point is "the word stored there is itself an address", this ambiguity is exactly where students get lost. `.claude/rules/knowledge-base-CS401.md` (Notation Registry, "Memory reference") already fixes the form as `M[address]`, so the fix is compatible with the course registry.

### Issue 7: "route any register onto any of the three buses" contradicts the deck's own Bus C definition
- **File:** 05-addressing-cpu-bus.tex
- **Location:** line 632–633 ("Three-Bus Organization: Trade-offs")
- **Current:** "\bad{Con}: three times the bus wiring, plus the multiplexers needed to route any register onto any of the three buses."
- **Proposed:** "\bad{Con}: three times the bus wiring, plus the multiplexers and decoder needed to drive two buses from the register file and route the result back on the third."
- **Category:** Consistency (technical)
- **Severity:** Medium
- **Rationale:** line 587 and page 29's diagram specify Bus C as **data out only** (ALU result → register file, no register drives it), and `.claude/rules/knowledge-base-CS401.md` encodes the same rule ("Bus A, Bus B (ALU inputs), Bus C (ALU output)"; anti-pattern: "renaming buses mid-deck"). As written, the trade-off slide tells students the opposite of the diagram two slides earlier.

### Issue 8: Register names switch between `\texttt{}` and math italic, sometimes within one bullet
- **File:** 05-addressing-cpu-bus.tex
- **Location:** line 364 vs. line 366 (same block, two typefaces for two register symbols); trace tables at lines 477–479, 601, 647; compare prose usage at lines 74, 471, 595
- **Current:** line 364: "`$\text{R1} \gets [\text{R2}]$`" (note: monospace R1, math-italic R2 in the *same expression*); line 366: "`$[\text{X}]$` always means ..."; table cells: "`$Y \gets [R2]$`", "`$Z \gets [Y] + [R3]$`", "`$R1 \gets [R2] + [R3]$`", "`$R1 \gets R2{+}R3$`"
- **Proposed:** Pick one convention for registers inside math/RTL: either `$\mathtt{R1} \gets [\mathtt{R2}]$` throughout the trace tables, or state once on the RTL slide that italic $R1$ in formulas means the same register as `\texttt{R1}` in prose. At minimum make line 364 internally consistent (it currently mixes both in one line).
- **Category:** Consistency (notation/typography)
- **Severity:** Medium
- **Rationale:** `knowledge-base-CS401.md` Notation Registry: "Registers — Uppercase abbreviation, `\texttt{}` in prose"; the trace tables are the one place the convention is dropped, and page 19 visibly mixes upright and italic R/X inside one box.

### Issue 9: The instruction-format shift from `ADD R1, #5` to `ADD R1, R2, R3` is still unflagged (repeat)
- **File:** 05-addressing-cpu-bus.tex
- **Location:** Act 1 examples (lines 119, 133, 147, 181, 191, 255) vs. line 314 ("From 'Where' to 'How'") and every later trace
- **Current:** "An instruction like `ADD R1, R2, R3` needs a register file, an ALU, and a \emph{path} connecting them"
- **Proposed:** "An instruction like `ADD R1, R2, R3` (three-operand form; the addressing-mode examples above used the two-operand `ADD R1, X`, where R1 is also a source) needs a register file, an ALU, and a path connecting them."
- **Category:** Academic Quality
- **Severity:** Medium
- **Rationale:** the RTL traces are only readable if the destination is distinct from both sources; a student who has just internalised `ADD R1, 1000` will read `$R1 \gets [R2]+[R3]$` as overwriting one of its own sources without noticing. Also note `04-registers-instructions.tex` line 509 already tabulates 1/2/3-address formats — a one-clause callback is cheap.

### Issue 10: Two absolute claims about array compilation that do not hold for load-store ISAs
- **File:** 05-addressing-cpu-bus.tex
- **Location:** line 232 and lines 248–249
- **Current:** "\key{This is exactly how \texttt{A[i]} is compiled}: base register holds \texttt{\&A[0]}, index register holds \texttt{i}, hardware adds them." / "it is the hardware primitive underneath every array access in every high-level language."
- **Proposed:** "\key{This is one standard way \texttt{A[i]} is compiled}: a base register holds \texttt{\&A[0]}, and an index register (or a scaled displacement) supplies \texttt{i}." / "it is the hardware primitive underneath most array accesses."
- **Category:** Academic Quality (overclaim)
- **Severity:** Medium
- **Rationale:** on the load-store ISA this course uses elsewhere (P\&H LEGv8/ARM, `knowledge-base-CS401.md` Anchor Textbooks), `A[i]` is usually compiled as base + **scaled immediate** (`LDR X0, [X1, X2, LSL #3]` or base+offset after an address-computation instruction) — there is no index register. "Exactly … every … every" is the kind of absolutism GATE-style distractors exploit, and it is the one claim on the slide a sharp student can falsify from Week 4's material.

### Issue 11: Two table typography defects visible on the projected slide (one underfull hbox)
- **File:** 05-addressing-cpu-bus.tex
- **Location:** line 597–604 (PDF page 30) and line 642–652 (PDF page 33; `Underfull \hbox (badness 10000) ... lines 658--658` in the log)
- **Current:** page 30, last column: "Both operands read *and* the ALU / output written back, all in one cy- / cle" (a justified `p{4.6cm}` column hyphenating "cycle"). Page 33, first column: "Cycles     for R1 ←" / "R2+R3" (a justified `p{3.2cm}` column stretching one three-word label across two lines, leaving the arrow dangling at a line end).
- **Proposed:** Page 30: shorten to "Both operands read *and* the result written back, in one cycle" (or add `\raggedright`). Page 33: shorten the row label to "Cycles for one `ADD`" — or declare the column as `>{\raggedright\arraybackslash}p{3.2cm}` so the label breaks naturally instead of being justified.
- **Category:** Overflow / Typography
- **Severity:** Medium
- **Rationale:** no overfull box, so nothing technically overflows — but page 33 is the deck's payoff comparison slide and "cy-cle" is the deck's only hyphenation break on a slide; both read as typesetting accidents on a projector.

### Issue 12: Citation format is inconsistent and misuses "cf."
- **File:** 05-addressing-cpu-bus.tex
- **Location:** line 113, line 449, line 590–592
- **Current:** line 113: "each is motivated by a code idiom you already know `\cite{Hamacher2002_computer_organization}`." — line 449: "`\cite{Mano1993_computer_system_architecture}` --- cf.\ Fig.~5-4, p.129" — line 590: "cf.\ Mano, Fig.~8-2, p.243 (``Registers with common ALU''); the same three-bus principle is also presented in Hamacher Ch.~7 `\cite{Mano1993_...,Hamacher2002_...}`"
- **Proposed:** Use author-name citation where a name appears in the sentence and parenthetical citation where it does not, e.g. line 449 → "cf.\ Mano `\cite[p.~129]{Mano1993_computer_system_architecture}`, Fig.~5-4"; line 590–592 → "cf.\ `\citet[Fig.~8-2, p.~243]{Mano1993_...}` (`Registers with common ALU`) ...; the same three-bus principle is presented in `\citet{Hamacher2002_...}`." Replace "cf." (= *compare*, used to flag a differing source) with "see" where the point is "this figure shows the same thing". Add `~` before page numbers (`p.~129`).
- **Category:** Consistency (citation format)
- **Severity:** Medium
- **Rationale:** once Issue 1 is fixed, page 22 opens its footnote with a bare numeric marker standing in for an author name, and page 29 carries two hand-typed "cf." locators plus a trailing two-key `\cite` that appears to source the *first* clause but actually follows the second — a reader cannot tell which claim each reference supports.

### Issue 13: "Multiple-bus" (section, roadmap, summary) vs. "three-bus" (every technical slide) — the instantiation is never stated (repeat)
- **File:** 05-addressing-cpu-bus.tex
- **Location:** line 485 ("we compare it to the **multi-bus** trace shortly"), section title line 536, frame titles lines 538/595/613/626/640, summary line 723, and roadmap line 69
- **Current:** "\textbf{3 control steps} for one `ADD` on the single-bus organization. Keep this number --- we compare it to the multi-bus trace shortly." (followed by five frames that all say "three-bus")
- **Proposed:** line 485 → "...we compare it to the three-bus trace shortly." Add one clause at line 536 or in "From 'Where' to 'How'": "the multiple-bus family's canonical instance is the three-bus datapath (Bus A, Bus B, Bus C) — that is the design we build." Then keep "multiple-bus" only where the general family is meant (line 69, line 723).
- **Category:** Consistency (terminology)
- **Severity:** Medium
- **Rationale:** the deck's own Socratic slide (line 660, "Why Not *N* Buses?") treats "multiple-bus" as the general class, so the reader meets three names ("multi-bus", "multiple-bus", "three-bus") for two concepts with no statement connecting them. Reported in the prior pass and still present at line 485.

### Issue 14: "Everything on the next several slides zooms into the box you have not seen yet" — unclear referent
- **File:** 05-addressing-cpu-bus.tex
- **Location:** lines 357–358 ("The CPU's Internal Building Blocks")
- **Current:** "Everything on the next several slides zooms into the box you have not seen yet: \emph{how the register file, ALU, and buses actually wire together}."
- **Proposed:** "The next several slides zoom in on what this picture glosses over: \emph{exactly how the register file, the ALU, and the buses are wired together}."
- **Category:** Grammar / clarity
- **Severity:** Medium
- **Rationale:** there is no unnamed box on the diagram — the register file and ALU are the boxes just shown — so "the box you have not seen yet" sends students hunting for a box that does not exist. Separately, "everything ... zooms into" does not collocate (a camera zooms; content does not zoom into a box).

### Issue 15: The recap diagram wires the Register File into MAR/MDR, implying all memory traffic passes through it
- **File:** 05-addressing-cpu-bus.tex
- **Location:** line 352–354 ("The CPU's Internal Building Blocks"), arrow `(REG.east) -- (MEM.west)`
- **Current:** `\draw[->, thick] (REG.east) -- (MEM.west);` — i.e. Register File → "MAR / MDR ↔ Memory"
- **Proposed:** Tap MAR/MDR off the internal bus instead (as PC and IR already are: `\draw[<->] (MAR.south) -- ...` to the bus), or draw the arrow from the bus line to MAR/MDR. Label the MEM box "to memory (via MAR/MDR)".
- **Category:** Academic Quality (diagram accuracy)
- **Severity:** Medium
- **Rationale:** fetch is PC → MAR, and the operand path is memory → MDR → bus; nothing needs to route through the register file to reach memory. On a slide whose entire purpose is to establish which block talks to which, a wrong arrow is the thing students will remember. (The rest of the diagram — CU/ALU/RF on a short internal bus — is fine.)

---

## LOW severity

### Issue 16: Three informal contractions (repeat)
- **File:** 05-addressing-cpu-bus.tex
- **Location:** line 96, line 389, line 707
- **Current:** "The instruction format alone doesn't say." / "Let's build both and count." / "`\begin{exampleblock}{What's still missing}`"
- **Proposed:** "The instruction format alone does not say." / "Let us build both and count." / "{What Is Still Missing}"
- **Category:** Academic Quality
- **Severity:** Low
- **Rationale:** the deck's register is deliberately conversational, so these may be a house-style choice — but they are the only three contractions in 38 pages, which reads as inconsistency rather than voice.

### Issue 17: `-ly` adverb hyphenated (repeat)
- **File:** 05-addressing-cpu-bus.tex
- **Location:** line 141
- **Current:** "statically-allocated global variables."
- **Proposed:** "statically allocated global variables."
- **Category:** Grammar (hyphenation style)
- **Severity:** Low

### Issue 18: `R0..Rn-1` reads as "Rn minus 1"
- **File:** 05-addressing-cpu-bus.tex
- **Location:** line 52
- **Current:** "`\texttt{R0..Rn-1}`"
- **Proposed:** "`\texttt{R0}`\dots`\texttt{R}$_{n-1}$" (or `$R0 \ldots R_{n-1}$`)
- **Category:** Consistency (notation)
- **Severity:** Low
- **Rationale:** page 2 renders "R0..Rn−1", and `knowledge-base-CS401.md` registers the register file as "R0..Rn-1" only as an index shorthand; in a slide about field-width and arithmetic, "Rn-1" invites a subtraction reading.

### Issue 19: The instruction cycle is drawn as `PC → MAR → IR`, skipping the memory/MDR hop
- **File:** 05-addressing-cpu-bus.tex
- **Location:** line 48–49
- **Current:** "driven by `\texttt{PC}` $\to$ `\texttt{MAR}` $\to$ `\texttt{IR}` $\to$ \dots"
- **Proposed:** "driven by `\texttt{PC}` $\to$ `\texttt{MAR}` $\to$ memory $\to$ `\texttt{MDR}` $\to$ `\texttt{IR}` $\to$ \dots"
- **Category:** Academic Quality
- **Severity:** Low
- **Rationale:** there is no MAR → IR transfer; the ellipsis signals shorthand, but Week 4 introduced MDR precisely for this hop and Week 6 will need the correct chain.

### Issue 20: Missing articles and a comma splice on the displacement slide
- **File:** 05-addressing-cpu-bus.tex
- **Location:** line 232–233
- **Current:** "\key{This is exactly how \texttt{A[i]} is compiled}: base register holds \texttt{\&A[0]}, index register holds \texttt{i}, hardware adds them."
- **Proposed:** "`\key{This is one standard way \texttt{A[i]} is compiled}`: the base register holds `\texttt{\&A[0]}`, the index register holds `\texttt{i}`, and the hardware adds them."
- **Category:** Grammar
- **Severity:** Low
- **Rationale:** two clauses joined by a comma, and both "base register"/"index register" lack articles. (Overclaim handled separately in Issue 10.)

### Issue 21: Verbless fragment plus a self-contradicting parenthetical (autoincrement)
- **File:** 05-addressing-cpu-bus.tex
- **Location:** line 259–260
- **Current:** "Register-indirect \emph{plus} an automatic $\pm 1$ (or $\pm$ operand size) on the register, as a side effect of the instruction."
- **Proposed:** "Register-indirect, plus an automatic increment of the register by $\pm1$ — or by the operand size — as a side effect of the instruction."
- **Category:** Grammar
- **Severity:** Low
- **Rationale:** no main verb; and "±1 (or ± operand size)" reads as though both happen, when the intent is "one or the other, depending on the ISA".

### Issue 22: Undefined symbol `n`, and abbreviated table entries (repeat)
- **File:** 05-addressing-cpu-bus.tex
- **Location:** line 280; also lines 274 and 277
- **Current:** "`$[R2]$, then $R2 {+}{=} n$`" — with "--- (value in instr.)" and "--- (value in reg.)" in the EA column
- **Proposed:** "`$[R2]$, then $R2 \gets [R2] + d$`" (tying `d` to the displacement already used at line 279) or "…then `R2` $\gets$ `R2` + operand size"; and spell out "value embedded in the instruction" / "value in a register".
- **Category:** Consistency
- **Severity:** Low
- **Rationale:** `n` appears nowhere else in the deck (the worked slide says "operand size", line 256), and this table is the one slide students photograph.

### Issue 23: "Fastest mode" vs. "Cheapest mode" — the two modes are ranked on different criteria
- **File:** 05-addressing-cpu-bus.tex
- **Location:** line 125 (immediate) vs. line 185 (register)
- **Current:** "\key{Fastest} mode (zero extra bus/memory cycles)" / "Cheapest mode after immediate."
- **Proposed:** "Fastest mode (zero extra bus/memory cycles), and cheapest" / "Second-fastest (and second-cheapest) mode after immediate."
- **Category:** Consistency
- **Severity:** Low
- **Rationale:** the deck's whole framing is a cost/speed trade-off, so ranking slide 7 by speed and slide 10 by cost blurs the very axis being taught — especially since "cheapest" invites the question "cheaper than immediate, or than direct?".

### Issue 24: An equation between a sum of reads and an adjective
- **File:** 05-addressing-cpu-bus.tex
- **Location:** line 300–301 ("Worked Example", "Cost accounting" block)
- **Current:** "One register read (to get `\texttt{[R2]}`) $+$ one memory read (to get `$M[\text{EA}]$`) $=$ cheaper than indirect addressing's two \emph{memory} reads."
- **Proposed:** "One register read (to get `[R2]`) plus one memory read (to get `$M[\text{EA}]$`): cheaper than indirect addressing's two **memory** reads — register reads are far cheaper than memory reads, but they are not free."
- **Category:** Grammar
- **Severity:** Low
- **Rationale:** "$+$ ... $=$" sets up an arithmetic identity whose right-hand side is a comparative adjective, so the sentence does not parse as an equation; adding the caveat also pre-empts "but a register read still costs a cycle".

### Issue 25: "multi-operand" where "two-operand" is meant; "not for free" mixed construction (repeat)
- **File:** 05-addressing-cpu-bus.tex
- **Location:** line 508, line 633, line 665–667, line 505
- **Current:** "every multi-operand instruction takes several control steps"; "cost grows roughly with the number of buses, not for free."; "one bus $=$ one set of wires and multiplexers"
- **Proposed:** "every two-operand instruction takes several control steps"; "cost grows roughly with the number of buses, and none of that growth is free."; "one bus $=$ one set of wires and multiplexers" is acceptable, but consider "one bus means one set of wires and multiplexers"
- **Category:** Grammar
- **Severity:** Low

### Issue 26: Two clipped closers (repeat)
- **File:** 05-addressing-cpu-bus.tex
- **Location:** line 59 ("The gap we left open"), line 710 ("Bridge to Week 6")
- **Current:** "That is this week." / "That ````something'' is the \textbf{control unit} --- hardwired control, next week."
- **Proposed:** "That is this week's topic." / "That ``something'' is the \textbf{control unit} — specifically, the hardwired control unit we build next week."
- **Category:** Academic Quality
- **Severity:** Low

### Issue 27: "added to the course registry" is internal jargon
- **File:** 05-addressing-cpu-bus.tex
- **Location:** line 362
- **Current:** "`\begin{block}{RTL notation (added to the course registry)}`"
- **Proposed:** "{RTL notation (new this week)}"
- **Category:** Academic Quality
- **Severity:** Low
- **Rationale:** "the course registry" is a repository artifact (`knowledge-base-CS401.md`); students have no such object.

### Issue 28: Parenthesis stranded after `\quad` on the worked example
- **File:** 05-addressing-cpu-bus.tex
- **Location:** line 291
- **Current:** "`\texttt{LOAD R1, 20(R2)}` \quad (displacement addressing), given $[\text{R2}] = 1000$"
- **Proposed:** "`\texttt{LOAD R1, 20(R2)}` --- displacement addressing, with $[\text{R2}] = 1000$"
- **Category:** Grammar
- **Severity:** Low
- **Rationale:** "given" followed by a comma-then-nothing reads as a dangling participle stub; the bracketed phrase also detaches from the instruction it labels.

### Issue 29: `EA` is set in two different typefaces
- **File:** 05-addressing-cpu-bus.tex
- **Location:** `\texttt{EA}` at lines 66, 104, 111, 245, 684, 716 vs. `$\text{EA}$` at lines 109, 124, 137, 170, 194, 207, 225, 229, 294, 296, 301, 367, 719
- **Current:** "(the effective address (`EA`))" on one slide, "$\text{EA}$ does not apply" three slides later
- **Proposed:** keep `\texttt{EA}` in running prose and `$\text{EA}$` only inside displayed equations, and say so once on the RTL/notation slide; or switch entirely to `$\text{EA}$`.
- **Category:** Consistency (typography)
- **Severity:** Low
- **Rationale:** the visual difference is monospace-vs-roman, and `EA` is the deck's central new symbol — `.claude/rules/knowledge-base-CS401.md` registers it without prescribing a typeface, so this is a free choice worth making deliberately.

### Issue 30: Orphan arrow on the recap bullet
- **File:** 05-addressing-cpu-bus.tex
- **Location:** line 48–49 → PDF page 2
- **Current:** the bullet "...driven by PC → MAR → IR →" wraps so that "$\to$ \dots" alone occupies the second line
- **Proposed:** shorten to "driven by `PC → MAR → IR → ⋯`" on a single line, or use `\mbox{$\to$\dots}` to keep the last arrow with its predecessor
- **Category:** Overflow / Typography
- **Severity:** Low

### Issue 31: Diagram label crowding (two spots)
- **File:** 05-addressing-cpu-bus.tex
- **Location:** line 170 (page 9) and line 578 (page 29)
- **Current:** page 9: "`$\text{EA} = 500$`" placed `below` `mem500.south` sits ~0.1 cm under the box, crowding the operand line; page 29: the "Bus C" label is ~0.9 cm of text on a 0.7 cm segment, so it starts inside the ALU box's right edge and overhangs the bus corner
- **Proposed:** page 9: `\node[below=0.15cm, font=\scriptsize]`; page 29: move the label off the short segment, e.g. `\node[font=\scriptsize, right] at (7.5,-0.5) {Bus C};` (or lengthen the run before it turns down)
- **Category:** Overflow / Typography
- **Severity:** Low

### Issue 32: Only three `\cite` calls in 38 pages; the analysis frames cite nothing (repeat)
- **File:** 05-addressing-cpu-bus.tex
- **Location:** citations at lines 113, 449, 592 only — absent from "How the Single Bus Works" (455–469), "Why Y and Z Exist" (489–500), "Single-Bus Organization: Trade-offs" (502–514), "Why Three Buses Are Faster" (613–624), "Three-Bus Organization: Trade-offs" (626–638)
- **Current:** canonical textbook analysis (bus contention, operand buffering, trade-off lists) presented with no attribution
- **Proposed:** add a trailing `\cite` to each analysis frame, matching the datapath frames — Mano §8-2/Table 8-1 for the common-bus material, Hamacher's processing-unit chapter for the single- vs multiple-bus comparison
- **Category:** Academic Quality
- **Severity:** Low
- **Rationale:** the diagram frames are cited but the five frames that make the *claims* are not, which inverts the usual pattern; note this also interacts with Issue 2, since adding citations is the moment to fix the chapter number.

### Issue 33: The synthesis slide overstates what a memory read costs on a single bus
- **File:** 05-addressing-cpu-bus.tex
- **Location:** line 685–687 ("The Two Threads Meet")
- **Current:** "On a single-bus CPU, each of those reads is itself another multi-step bus transaction"
- **Proposed:** "On a single-bus CPU, each of those reads also needs bus steps of its own — the word fetched into `MDR` must still be moved across the shared bus to a register."
- **Category:** Academic Quality
- **Severity:** Low
- **Rationale:** a memory read is not itself multi-step on the internal bus; what costs extra steps is the MDR → register transfer plus the MAR setup, since MAR and MDR both hang off the same bus. The softened wording keeps the (correct) compounding argument intact.

### Issue 34: `EA` is defined unconditionally, then declared inapplicable (repeat)
- **File:** 05-addressing-cpu-bus.tex
- **Location:** line 109 vs. lines 124, 274, 277
- **Current:** "$\text{EA}$ = the computed address of the real operand" ... then "$\text{EA}$ does not apply; the value is embedded in the instruction word." / table cells "--- (value in instr.)", "--- (value in reg.)"
- **Proposed:** at line 109, add "(for modes where the operand has an address at all — immediate and register modes supply it directly)"; the downstream "does not apply" lines then read as a reminder rather than a contradiction.
- **Category:** Academic Quality
- **Severity:** Low

---

## Repeat findings from the 2026-10-28 pass — status

`quality_reports/05-addressing-cpu-bus.tex_proofread_report.md` raised 18 issues. Current status after this re-read:

| Prior issue | Status in current file |
|---|---|
| 1. "multi-bus" vs "three-bus" drift (line 544) | **Still present** — now line 485 (Issue 13) |
| 2. Unflagged 2-operand → 3-operand instruction switch | **Still present** (Issue 9) |
| 3. "Displacement" vs "indexed" naming drift | **Still present** (Issue 4) |
| 4–6. Contractions "doesn't", "Let's", "What's" | **Still present** (Issue 16) |
| 7. `-ly` adverb hyphenated ("statically-allocated") | **Still present** (Issue 17) |
| 8. "ISA" unexpanded | **Cleared** — ISA is used unexpanded in `01-intro-performance.tex` (line 228) and `04-registers-instructions.tex` (line 386), so it is course-established by Week 1; no action |
| 9. "Compiler use:" bullet only on Immediate/Direct | **Still present** — structural asymmetry at lines 127/141 vs. the other five mode frames (subsumed into Issue 32's low-severity polish; not re-raised separately) |
| 10. Autodecrement missing from the table | **Still present** (Issue 5) |
| 11. Undefined `n` in the table | **Still present** (Issue 22) |
| 12. "not for free" | **Still present** (Issue 25) |
| 13. "That is this week." | **Still present** (Issue 26) |
| 14. "control unit --- hardwired control, next week" | **Still present** (Issue 26) |
| 15. EA defined, then "does not apply" | **Still present** (Issue 34) |
| 16. Overflow risk, recap slide | **Not reproduced** — page 2 fits; only the orphan-arrow wrap remains (Issue 30) |
| 17. Overflow risk, synthesis slide | **Not reproduced** — page 35 fits comfortably |
| 18. Sparse citation coverage (3 `\cite`) | **Still present** (Issue 32) — and see Issues 1–3, which are new findings about those three citations |

Also correcting one prior positive finding: "Citation keys resolve correctly against `Bibliography_base.bib`" is true of the *keys*, but **nothing renders** (Issue 1). The prior pass evidently did not inspect the compiled PDF.

---

## Checked and cleared

- **Typos:** no misspellings, no duplicated words, no search-and-replace/colour-replacement artifacts (grep for doubled tokens returned nothing; all 16 rendered pages read clean).
- **Overflow:** no overfull hbox > 10 pt; the only box warning is the one underfull hbox at line 658 (Issue 11). Tables at lines 270–282, 473–481, 597–605 and 642–652 all fit within the text block on the rendered pages.
- **Diagrams:** all five TikZ figures render as their coordinate comments intend; no drawn element collides with a node except the two label-crowding spots in Issue 31. The Bus C write-back loop and the dashed `SELD`/load-enable path are correctly separated (the historical bug noted in the source comment at lines 545–547 is genuinely fixed).
- **Citations to Mano:** Fig. 5-4, p.129 and Fig. 8-2, p.243 both match the page-verified entries in `Mano1993/index.md` — correct book, correct edition, correct pages.
- **Arithmetic:** `EA = 1000 + 20 = 1020` (line 296) checks; the 3-step / 1-step cycle counts are internally consistent across lines 484, 524, 608, 647, 725.
- **Forward references:** "Week 6" for hardwired control (lines 373, 710) and "Week 11" for pipelining (line 673) both match `syllabi/CS401.md` (Weeks 6 and 11).
- **Hyphenation of compound modifiers:** "single-bus organization", "three-bus datapath", "register-indirect addressing", "two-operand" are applied consistently; no bare-vs-compound slips found beyond Issues 17 and 25.
- **Box discipline:** no frame uses more than two coloured boxes; `block`/`exampleblock`/`alertblock` usage matches the semantic convention (definition / idiom+example / question+takeaway).
- **Notation registry:** "common bus", "Bus A/B/C", `Y`/`Z`, `\gets`, `[X]`, `T_1, T_2, …` all match `knowledge-base-CS401.md` — the deviations are the three logged in Issues 6, 8 and 29.

---

## Priority order for the author

1. **Rebuild** (Issue 1) — one extra XeLaTeX pass; nothing on pages 6/22/29 is citable until this is done.
2. **Fix the `.bib` `note`** (Issue 3) — one edit in `Bibliography_base.bib` cleans every CS401 deck.
3. **Re-verify "Hamacher Ch. 7"** (Issue 2) — the only finding that could put a wrong reference in front of a class; it is also a cross-file fix (`syllabi/CS401.md`, `04-registers-instructions.tex`, `06-hardwired-control.tex`).
4. Then the seven medium consistency items (4–8, 12, 13), which cluster around this deck's three recurring themes: *one name per concept*, *one typeface per symbol*, *one citation style*.
