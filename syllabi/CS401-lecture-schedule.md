# CS401 — Lecture Schedule
> 36 lectures · 4 units · 12 weeks at 3/week · aligned to University BoS

## Unit I — Performance, number systems & arithmetic (9 lectures)

| # | Lecture title | Key subtopics | Readings | Deliverable |
|---|---|---|---|---|
| 1 | Architecture vs. organisation: one machine, two views | Architecture vs. organisation distinction; classes of computers; basic structure (CPU, memory, buses) | Stallings 11e Ch. 1, pp. 1–36 | Assignment 1 issued |
| 2 | Timing a program: clock, cycles and CPI | Basic Performance Equation; clock rate; CPU time, CPI and MIPS; performance measurement | Stallings 11e Ch. 2, pp. 37–71; P&H §1.6, p. 28 | — |
| 3 | Amdahl's Law: where the speedup ceiling is | Amdahl's Law worked limits; comparing two machines on the same workload; measurement pitfalls | Stallings 11e §2.3, pp. 45–47; P&H §1.6, p. 28 | — |
| 4 | Counting in binary: signed and fixed-point numbers | Positional number systems and base conversion; sign-magnitude, 1s' and 2s' complement; fixed-point format, range and precision | Stallings 11e Ch. 10, pp. 334–343; Ch. 11 §11.3 (PDF 432); P&H §2.4, p. 75 | — |
| 5 | Adders, the ALU and Booth multiplication | Arithmetic and logical operations in hardware; adder circuits and ALU design; Booth's multiplication algorithm as the signed shortcut over shift-and-add | Stallings 11e Ch. 11 §11.3 (PDF 432), Booth (PDF 442–446); P&H §3.2, p. 188; §3.3, p. 191; App. A §A.5, p. A-26 and §A.6, p. A-37 | — |
| 6 | Division the hardware way: restoring vs. non-restoring | Restoring division hand trace; non-restoring division on the same dividend and divisor; quotient/remainder sign handling | P&H §3.4, p. 197 (restoring); non-restoring — | — |
| 7 | Fixed vs. floating point: reading IEEE 754 | Fixed vs. floating point trade-off; IEEE 754 single-precision fields (sign, biased exponent, fraction); encode/decode by hand | Stallings 11e §11.4 (PDF 450); P&H §3.5, p. 205 | — |
| 8 | Floating-point arithmetic without tears | IEEE 754 addition/multiplication steps; alignment, normalisation and rounding; overflow vs. underflow traps | Stallings 11e §11.5 (PDF 459); P&H §3.5, p. 205 | — |
| 9 | Unit I review: performance and arithmetic problem-solving | Mixed Unit I numericals (performance, integer arithmetic, IEEE 754); common-error clinic | — | **Class Test 1 (Unit I)** |

## Unit II — Registers, instructions, CPU & control (12 lectures)

| # | Lecture title | Key subtopics | Readings | Deliverable |
|---|---|---|---|---|
| 10 | Registers and the instruction cycle, end to end | Register organisation and roles; fetch–decode–execute cycle traced on one instruction | Mano Ch. 8 §8-2, pp. 242–246; Stallings 11e §16.2 (PDF 657) | Assignment 2 issued |
| 11 | Stacks and operand types | Stack organisation (push/pop trace); accumulator, stack, register and memory operand types | Mano Ch. 8 §8-3, pp. 247–254; Stallings 11e Ch. 13, pp. 432–475; App. E, pp. 788–794 | — |
| 12 | Instruction formats: decoding a word by hand | Instruction set vocabulary; instruction formats and field encoding; decode a short instruction field by field | Mano Ch. 8 §8-4, p. 255; Stallings 11e §14.3 (PDF 595); P&H §2.5, p. 82 | — |
| 13 | Addressing modes I: finding the operand | Immediate, direct, indirect and register modes; effective-address computation by hand | Mano Ch. 8 §8-5, pp. 256–266 (Table 8-6); Stallings 11e §14.1 (PDF 582) | — |
| 14 | Addressing modes II: indexed, base and relative | Index, base-register, displacement, relative and autoindex modes; GATE-style effective-address numericals | Mano Ch. 8 §8-5, pp. 256–266 (Table 8-6); Stallings 11e §14.1 (PDF 582) | — |
| 15 | Inside the CPU: one bus, then many | CPU organisation on a common bus; single-bus vs. multiple-bus organisation; bus-selection encoding | Mano Ch. 8 §8-2, pp. 242–246 (Fig. 8-2, p. 243); §5-2, pp. 127–129 (Fig. 5-4, p. 129); Stallings 11e App. A, pp. 768–776 | — |
| 16 | Control signals: what the control unit must say, step by step | Control step sequence; control unit functions; register load/clear/increment and bus-selection signals on one fetch sequence | Mano Ch. 5 §5-4, p. 135 text and Figs. 5-6–5-7, pp. 137–138; Stallings 11e Ch. 19, pp. 669–700 | — |
| 17 | Hardwired control I: sequence counter and decoders | Sequence counter and one-hot timing signals; operation decoder; control logic gates combining timing and opcode | Mano Ch. 5 §5-4, Figs. 5-6–5-7, pp. 137–138; P&H App. C §C.2, p. C-4 | — |
| 18 | Hardwired control II: gating registers, memory and the bus | Control of registers and memory; control of single flip-flops and the common bus; derive a control equation for a given instruction | Mano Ch. 5 §5-9, pp. 157–164; §5-10, pp. 164–167; Stallings 11e §19.3 (PDF 826) | — |
| 19 | Microprogrammed control I: control memory and sequencing | Control memory and microinstruction; CAR and the four address-sequencing paths | Mano Ch. 7 §7-1, p. 213; §7-2, pp. 215–224; Stallings 11e §19.4 (PDF 830) | — |
| 20 | Microprogrammed control II: horizontal vs. vertical | Horizontal vs. vertical microinstructions; worked microprogram for a small instruction set; field-decoded control | Mano Ch. 7 §7-3, pp. 219–229; §7-4, pp. 230–239; Stallings 11e §19.4 (PDF 830); P&H App. C §C.5, p. C-28 | — |
| 21 | Hardwired vs. microprogrammed, and Unit II review | Head-to-head comparison (speed, flexibility, cost); mixed Unit II problem-solving on addressing and control | — | **Class Test 2 (Unit II)** |

## Unit III — I/O & memory hierarchy (9 lectures)

| # | Lecture title | Key subtopics | Readings | Deliverable |
|---|---|---|---|---|
| 22 | Talking to devices: synchronous vs. asynchronous I/O | Device interface registers (data, status, control); synchronous bus timing; asynchronous handshake timing | Hamacher 6e §7.2.1, pp. 230–233; §7.2.2, pp. 233–236; §3.1.1, p. 97; Stallings 11e Ch. 8, pp. 245–290 | Assignment 3 issued |
| 23 | Polling vs. interrupts: who asks first? | Program-controlled I/O and the polling loop; interrupt transfer and ISR; vectored interrupts for multiple devices | Hamacher 6e §3.1.2, pp. 97–100; §3.2, pp. 103–104; §§3.2.1–3.2.2, pp. 106–109; Stallings 11e §8.3 (PDF 312); §8.4, p. 256 | — |
| 24 | DMA and I/O processors: letting devices move data | DMA and cycle stealing direct to/from memory; I/O channels and I/O processors; choosing polling, interrupt, DMA or IOP for a device | Stallings 11e §8.5, p. 265; §8.7 (PDF 342); Hamacher 6e §7.3, pp. 237–238 (bus-master analogue) | — |
| 25 | The memory hierarchy and ROM kinds | Hierarchy characteristics (locality, cost/size/speed); main memory; ROM, PROM, EPROM, EEPROM and flash | Stallings 11e Ch. 4, pp. 112–137 (§§4.2–4.3); §6.1 (PDF 226–236); P&H §5.2, p. 392 | — |
| 26 | Cache mapping: tag, index, offset | Cache organisation; direct mapping by hand; fully associative and k-way set-associative mapping; CAM hardware | Stallings 11e §5.1 (PDF 180–183); §5.2 mapping (PDF 187–203); P&H §5.3, p. 397 | — |
| 27 | Cache replacement and AMAT: the numbers | LRU, FIFO, LFU and Random traced on one reference string; write-through vs. write-back; hit-ratio/AMAT computation; Optimal and Belady's anomaly (general treatment) | Stallings 11e §5.2 replacement (PDF 203) and write policy (PDF 203–205); §5.5 (PDF 215–218); Optimal/Belady's anomaly — | — |
| 28 | Associative look-up and virtual memory | Associative memory via CAM search; virtual memory idea; logical vs. physical addresses and the page table | Stallings 11e §5.2 CAM (PDF 193–194); §9.3 (PDF 376–389); P&H §5.7, p. 441 | — |
| 29 | Paging and segmentation: two ways to share main memory | Main memory allocation and partitioning; paging and address translation; segmentation; TLB role | Stallings 11e §9.3 (PDF 376–389); P&H §5.7, p. 441 | — |
| 30 | Secondary storage, plus Unit III review | HDD geometry and timing; RAID levels; optical storage (CD/DVD); mixed Unit III problem-solving | Stallings 11e Ch. 7 (§7.1, PDF 265; §7.2, PDF 276–288; §7.4, PDF 292); P&H §5.11, p. 481 | **Class Test 3 (Unit III)** |

## Unit IV — Parallelism & pipelining (6 lectures)

| # | Lecture title | Key subtopics | Readings | Deliverable |
|---|---|---|---|---|
| 31 | Flynn's classes and parallel processing | SISD, SIMD, MISD and MIMD classified on small examples; multiprocessor concepts | P&H §6.3, p. 523; Stallings 11e §20.1 (PDF 847) | Assignment 4 issued |
| 32 | Pipelines and hazards: five stages, three traps | Pipeline processing introduction; five-stage trace of one instruction; structural, data and control hazards | Stallings 11e §16.4 (PDF 667–685); P&H §4.5, p. 283; §4.7, p. 316; §4.8, p. 328 | — |
| 33 | Pipeline design issues: forwarding, stalls, branches | Forwarding vs. stalling cost; branch prediction and delayed branch; cycle-count trade-offs | Stallings 11e §16.4 (PDF 667–685); P&H §4.6, p. 297; §§4.7–4.8, pp. 316, 328 | — |
| 34 | Instruction pipelining worked examples | Multi-instruction timing diagrams; hazard-stall cycle counting; CPI and speedup computation | Stallings 11e §16.4 (PDF 667–685); P&H §4.6, p. 297 | — |
| 35 | RISC vs. CISC: two philosophies, one workload | RISC and CISC characteristics side by side; justify a design choice for a given workload | Stallings 11e Ch. 17 (§17.5, PDF 730; §17.9, PDF 752); Mano Ch. 8 §8-8, pp. 283–298; P&H App. D, pp. D-2–D-43 | — |
| 36 | Course review and doubt-clearing | Cumulative mixed problem-solving across Units I–IV; end-semester pattern rehearsal | — | Assignments due; review sheet issued |

## Sequencing notes

- **Pacing risk — Lecture 6 (division):** the densest hand-trace hour in Unit I; teach restoring first on a 4-bit example, then non-restoring on the *same* numbers so the shortcut is visible. If the cohort is slow, borrow the Lecture 9 review hour's first half for a second division drill rather than rushing Lecture 7.
- **Pacing risk — Lecture 30 (secondary storage + review + test):** RAID/optical content shares the unit-end lecture with Unit III review; pre-issue the RAID worked example as the Lecture 30 opener's take-home so class time stays on problem-solving for Class Test 3.
- **Doubts and revision rhythm:** each unit closes with review + class test (Lectures 9, 21, 30) and the course closes with cumulative doubt-clearing (Lecture 36); keep one floating doubt slot per week inside Lectures 3, 12, 24 and 33 (the natural “second example” lectures) rather than adding lectures.
- **Assignments pair with lectures as issued:** Assignment 1 at Lecture 1 (performance numericals due before Lecture 9), Assignment 2 at Lecture 10 (addressing/control numericals due before Lecture 21), Assignment 3 at Lecture 22 (I/O technique choice due before Lecture 30), Assignment 4 at Lecture 31 (pipeline timing due before Lecture 36); all due by Lecture 36 per the syllabus Week 12 marker.
- **Labs pair by build order, with two known lags:** Lab 1 (Weeks 1–2, gates) runs under Lectures 1–6; Lab 2 (Weeks 3–4, ALU) trails Lecture 5 by a fortnight — use its viva to re-test adder/ALU traces; Lab 3 (Weeks 5–7, sequential logic/memory) runs under Lectures 13–21; Lab 4 (Weeks 8–9, Hack assembly) trails the addressing deep dive (Lectures 13–14) — name the lag in class so students map assembly mnemonics back to Lecture 14 modes; Lab 5 capstone (Weeks 10–12) runs under Lectures 28–36.
- **Cited chapters follow the indexed editions, not the syllabus's older numbers:** Hamacher citations are the 6th-edition numbering on disk (Ch. 3 and §7.1–7.4 only, page-verified); Stallings citations are 11th-edition numbering (cache Ch. 5, IEEE 754 Ch. 11, control Ch. 19, pipelining §16.4, RISC Ch. 17). Where an indexed book does not cover a syllabus term — Hamacher never names DMA/IOP, Stallings omits Optimal/Belady, and non-restoring division is general treatment beyond P&H §3.4 — the Readings cell says so instead of inventing a page.
- **Escalation pattern to hold in every lecture:** open with the smallest hand-traceable case (one clock cycle of timing, one 4-bit dividend, one effective address), then escalate to the GATE/exam variant of the same skill by the final third of the hour; Lectures 8, 14, 18, 27, 29 and 34 are the deliberate “trap” lectures where the escalated variant *is* the lecture.
