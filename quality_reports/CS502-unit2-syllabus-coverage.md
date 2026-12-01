# CS502 Unit II — Syllabus Coverage Audit (5-Lecture Format)

**Audit date:** 2026-12-01
**Delivery model:** 5 lectures per unit; each delivered lecture covers two
adjacent source lectures.
**Delivered:** Lectures 10–14 (decks + notes).
**Verdict:** **PASS — every official Unit II topic and every L10–L19 sub-topic
appears in the delivered five.**

## Sources checked

1. `syllabi/OS.pdf`, p. 69 of 142 — official PCC CS-502 sheet:
   > *Concurrent processes — principle of concurrency, Producer-consumer
   > problem, Critical section problem, Semaphores, Inter-process
   > communication, Classical problems in concurrency.
   > Deadlock: System model, Deadlock characterization, Prevention, Avoidance,
   > Detection and Recovery.*
2. `syllabi/CS502.md` — expanded L10–L19 source map and learning objectives.
3. `.claude/rules/knowledge-base-CS502.md` — Lecture Progression table.
4. `.claude/rules/lecture-count-policy.md` — 5-per-unit delivery policy.

## Delivered map

| Delivered | Deck | Source covered | Frames | Notes |
|---|---|---|---|---|
| 10 | `10-concurrency-critical-section` | L10–L11 | 23 | 25 pp |
| 11 | `11-synchronization-hardware-semaphores` | L12–L13 | 23 | 26 pp |
| 12 | `12-semaphore-patterns-ipc` | L14–L15 | 26 | 29 pp |
| 13 | `13-classical-problems-monitors` | L16–L17 | 33 | 37 pp |
| 14 | `14-deadlock` | L18–L19 | 30 | 33 pp |

## Official Unit II items

| # | Official item | Delivered in | Representative frames | Status |
|---|---|---|---|---|
| 1 | Principle of concurrency | L10 | "The Principle of Concurrency"; "Welcome: The Last Ticket Sold Twice" | Covered |
| 2 | Producer–consumer problem | L13 | "The Producer–Consumer Problem"; "The Buffer as a Ring"; "The Correct Solution: Three Semaphores"; "Trace: Capacity 3, Four Items"; "Why the Order of the Waits Matters" | Covered |
| 3 | Critical-section problem | L10 | "Race Condition and Critical Section"; "Every Process Has the Same Four-Part Shape"; "The Three Requirements"; "Socratic Check 1"; "GATE-Style Check: How Many Final Values?" | Covered |
| 4 | Semaphores | L11 (+ L12 patterns) | "Semaphore: An Integer with Two Atomic Operations"; "Counting vs. Binary Semaphore"; "How wait and signal Are Implemented"; "Pattern 1: Mutual Exclusion"; "Pattern 2: Ordering"; "Semaphore Arithmetic"; "Three Ways to Break a Semaphore Solution"; "Two More Semaphore Hazards"; L12 "Pattern 3: Multiplex"; "Pattern 4: Barrier" | Covered |
| 5 | Inter-process communication | L12 | "Why Processes Need to Communicate"; "Shared Memory vs. Message Passing"; "Message Passing: Three Design Choices"; "Shared Memory Is Fast but Naked"; "Anonymous Pipe"; "Named Pipe (FIFO)"; "Message Queue"; "Shared Memory: Map Once"; "Sockets"; "Client–Server in Practice"; "Signals"; "Choosing an IPC Mechanism" | Covered |
| 6 | Classical problems in concurrency | L13 | producer–consumer (frames 3–10); "The Readers–Writers Problem"; "First Readers–Writers: Code"; "Second Readers–Writers"; "The Dining Philosophers"; "Naive Solution"; "Fix 1/2/3"; "The Dining Philosophers as a Monitor" | Covered |
| 7 | Deadlock: system model | L14 | "A Story: Two Processes, Two Devices"; "System Model: Resources and Instances" | Covered |
| 8 | Deadlock characterization | L14 | "The Resource-Allocation Graph (RAG)"; "Cycle Means Deadlock (Single Instance)"; "A Cycle Is Not Always Deadlock (Multiple Instances)"; "The Four Necessary Conditions"; "GATE-Style Check: Is This System Deadlocked?" | Covered |
| 9 | Prevention | L14 | "Prevention 1: Break Mutual Exclusion"; "Prevention 2: Break Hold and Wait"; "Prevention 3: Break No Preemption"; "Prevention 4: Break Circular Wait" | Covered |
| 10 | Avoidance | L14 | "Avoidance: Safe and Unsafe States"; "Banker's Algorithm: The Data Structures"; "Worked Example: The Classic State"; "Running the Safety Algorithm"; "Request Example 1/2" | Covered |
| 11 | Detection | L14 | "Detection: Wait-For Graph"; "Detection with Multiple Instances" | Covered |
| 12 | Recovery | L14 | "Recovery: Break the Deadlock"; "The Ostrich Algorithm" | Covered |

## Source-map sub-topics (L10–L19)

| Source | Listed sub-topic | Delivered lecture | Status |
|---|---|---|---|
| L10 | Principle of concurrency; race conditions; critical-section problem | L10, frames 1–10 | Covered |
| L11 | Mutual-exclusion requirements (mutex, progress, bounded waiting); Peterson's solution | L10, frames 8–19 (requirements, proof, code, trace, limits, bakery) | Covered |
| L12 | Synchronization hardware: test-and-set, compare-and-swap, atomic variables | L11, frames 3–10 (atomic instruction, TAS, trace, CAS, bounded-waiting TAS, atomics, spin vs block) | Covered |
| L13 | Semaphores: counting vs binary, `wait`/`signal` | L11, frames 11–19 (definition, counting/binary, implementation, mutex, ordering, arithmetic, bugs, hazards, Socratic) | Covered |
| L14 | Semaphore usage patterns; IPC fundamentals: shared memory vs message passing | L12, frames 3–10 (multiplex, barrier, IPC motivation, shared vs message, naming/sync/buffering, sync warning, bridge, Socratic) | Covered |
| L15 | IPC in practice: pipes, message queues, sockets, client–server | L12, frames 11–22 (four mechanisms, pipe, shell, FIFO, queue, shared memory, socket, client–server, signals, comparison, log example, Socratic) | Covered |
| L16 | Classical problem I: bounded-buffer producer–consumer | L13, frames 3–10 | Covered |
| L17 | Classical problems II: readers–writers, dining philosophers; monitors | L13, frames 11–29 (both RW variants, starvation trace, GATE; philosophers + 3 fixes; monitors, condition variables, monitor solutions, signal semantics, Java) | Covered |
| L18 | Deadlock: system model, RAG, four necessary conditions | L14, frames 3–9 | Covered |
| L19 | Deadlock prevention, avoidance (Banker's), detection, recovery | L14, frames 10–26 (four strategies; all four prevention conditions; safe/unsafe; Banker's data, table, safety, two requests; wait-for graph; multi-instance detection; recovery; ostrich; GATE shortcut; Socratic) | Covered |

## Additional textbook sub-topics (beyond the minimum list)

| Topic | Delivered in |
|---|---|
| Lamport's bakery as the $n$-process extension | L10, "Beyond Two Processes" |
| TAS with bounded waiting (`waiting[]` array) | L11, "TAS Gives Exclusion but Not Bounded Waiting" |
| Spin-lock cost on one CPU | L11, "Busy Waiting vs. Blocking" and Socratic Check 3 |
| Semaphore deadlock from inconsistent order | L11, "Two More Semaphore Hazards" |
| Message-passing naming/synchronization/buffering | L12, "Message Passing: Three Design Choices" |
| Client–server loop, concurrency models, stateless vs stateful | L12, "Client–Server in Practice" |
| Writer starvation and the writer-priority turnstile | L13, readers–writers frames |
| Condition-variable semantics and lost signals | L13, "Condition Variables" |
| Hoare vs Mesa signalling | L13, "What Happens When signal Wakes Someone?" |
| Deadlock detection invocation policy | L14, "Detection with Multiple Instances" |
| Recovery victim selection and starvation guard | L14, "Recovery: Break the Deadlock" |

## Verification performed

- **Frame inventory:** 23 + 23 + 26 + 33 + 30 = 135 frames, each title reviewed
  against the matrices above.
- **Source alignment:** official `OS.pdf` Unit II text compared item by item;
  `CS502.md` L10–L19 sub-topics compared item by item.
- **Artefact checks:** all five decks XeLaTeX 3-pass + BibTeX; 0 undefined
  citations; 0 overfull hboxes; `scripts/quality_score.py` 100/100 each.
- **Visual checks:** new opening/roadmap frames and every diagram-bearing page
  rasterized at 100–110 dpi and inspected.
- **Numeric checks:** Banker's safety and both request decisions re-run
  through a checker; multi-instance detection example hand-verified.

## Deliberate scope boundaries

- Linux-internal details are cited as further reading, not required content.
- The ten original lecture slots remain in the syllabus **source map**; the
  delivered five are the classroom sessions.
- Units III–IV will use the same 5-lecture mapping (15–19 and 20–24).
