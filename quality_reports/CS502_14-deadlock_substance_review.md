# Substance Review: CS502/14-deadlock.tex

**Date:** 2026-12-07 (pass 1) · 2026-12-07 (pass 2, verification)
**Reviewer:** domain-reviewer agent
**Artifact reviewed (current):** `Slides/CS502/14-deadlock.tex`, 791 lines, sha256 `97cbf5d38bc32d590efcab053caaf1942e594d964fc4bbe316fb0f4d321d51b6`; `14-deadlock.pdf` (same mtime) = 33 pages, 0 Overfull boxes, verified **in sync** with the source by text probes. Pass 1 reviewed sha256 `278998a79aaaedd98314c9ef82baa9c5ab6f99eaf7cd29deb5de1c6b79bbe5c6` (777 lines).
**Topic:** deadlock model, RAG, prevention, avoidance/Banker's, detection, recovery.

## Summary
- **Overall assessment (pass 2):** **SOUND** — all 13 pass-1 findings are verified fixed in the source *and* in the recompiled PDF, and no new substantive error was introduced by the revision. Three MINOR residual items remain (one of them a citation made load-bearing by the new "ostrich algorithm" sentence).
- **Pass-1 findings:** 13 (1 MAJOR, 12 MINOR) — **13/13 verified fixed**, see *Verification of the Final Revision*.
- **Remaining defects:** 3 MINOR (plus 2 deliberately-listed cosmetic/optional observations, not defects).
- **Blocking issues (prevent teaching):** 0
- **Notation/registry conformance:** conforms (`Available`, `Max`, `Allocation`, `Need`, `Need = Max − Allocation`, `P1…Pn` — `.claude/rules/knowledge-base-CS502.md` rows "Deadlock matrices" and "Processes").

---

## Re-Derivation Ledger (PASS/FAIL per claim, computed independently)

Every number below was recomputed from the frame's own data, not read off the slide.

| # | Claim (frame) | Independent re-derivation | Verdict |
|---|---|---|---|
| 1 | 3-process/3-instance case is deadlocked (L236–258) | Held = 1+1+1 = 3; free = 3−3 = 0; each pending request ≥ 1; nothing grantable ⇒ no process reaches completion ⇒ deadlock. Capacity argument correct (and it is the *right* argument — see #4). | **PASS** |
| 2 | "wants 2 / wants 1 / wants 1" label semantics (L249–251, 256–257) | Only self-consistent if "wants" = *pending request*. Read as max claim (the natural reading of "holds 1 and wants 1"), P2/P3 need 0 and finish ⇒ the frame's answer flips to "not deadlocked". | **FAIL (MINOR)** — Issue 2.1 |
| 3 | `Need = Max − Allocation`, all five rows (L462–482) | P0 (7,4,3); P1 (1,2,2); P2 (6,0,0); P3 (0,1,1); P4 (4,3,1) — all five correct. | **PASS** |
| 4 | Allocation sums + Available ⇒ totals (L480) | A: 0+2+3+2+0 = 7; B: 1+0+0+1+0 = 2; C: 0+0+2+1+2 = 5. (7,2,5)+(3,3,2) = (10,5,7). | **PASS** |
| 5 | Safety sequence, all 5 steps + Work-after (L484–496) | (3,3,2)+P1(2,0,0)=(5,3,2); +P3(2,1,1)=(7,4,3); +P4(0,0,2)=(7,4,5); +P0(0,1,0)=(7,5,5); +P2(3,0,2)=(10,5,7). Every "Need ≤ Work" test also re-checked component-wise (step 4: 7≤7 ✓). | **PASS** |
| 6 | "the safe sequence is P1,P3,P4,P0,P2 … not unique" (L513–514) | Valid; e.g. P3-first also completes ((3,3,2)+P3 = (5,4,3) → …). Non-uniqueness correct. | **PASS** |
| 7 | "P1 is first because its small Need fits the initial Work" (L514) | P3's Need (0,1,1) also fits (3,3,2) at step 1 and is *smaller* than P1's (1,2,2). The choice is arbitrary, not "smallest first". | **FAIL (MINOR)** — Issue 2.2 |
| 8 | P1 request (1,0,2) passes three checks, state stays safe (L518–539) | (1,0,2) ≤ Need (1,2,2) ✓ and ≤ Avail (3,3,2) ✓. Pretend: Avail (2,3,0), Alloc₁ (3,0,2), Need₁ (0,2,0). Work (2,3,0)+P1 → (5,3,2) → P3 → (7,4,3) → P4 → (7,4,5) → P0 → (7,5,5) → P2 → (10,5,7). Matches Silberschatz's worked sequence exactly. | **PASS** |
| 9 | P4 request (3,3,0) is legal but unsafe (L541–562) | (3,3,0) ≤ Need (4,3,1) ✓, ≤ Avail (3,3,2) ✓. Pretend: Avail (0,0,2); P4 new Need = (4,3,3)−(3,3,2) = (1,0,1) ✓ as printed. Work (0,0,2): P0 (7,4,3) ✗, P1 (1,2,2) ✗ (A=1>0), P2 (6,0,0) ✗, P3 (0,1,1) ✗ (B=1>0), P4 (1,0,1) ✗. Nothing fits ⇒ unsafe ⇒ WAIT. | **PASS** |
| 10 | "P1, P3 and P4 all exceed it" (L560) | True for the three named, but the inference "so the state is unsafe" needs *all five*; P0 and P2 are never mentioned though their rows are on the previous table. | **FAIL (MINOR)** — Issue 4.2 |
| 11 | Detection example, no-deadlock run (L587–617) | Avail (0,0); P1 (1,0)/(0,1); P2 (0,1)/(1,0); P3 (1,1)/(0,0). Totals = (2,2) ⇒ Avail (0,0) is consistent. Work (0,0): P1 ✗, P2 ✗, P3 (0,0) ✓ → Work (1,1); P1 (0,1) ✓ → (2,1); P2 (1,0) ✓ → (2,2). All finish ⇒ no deadlock. Deck's "Work grows to (1,1), P1 then P2" correct. | **PASS** |
| 12 | Detection example, deadlock run "If P3 requests (1,0), nothing fits" (L615) | Work (0,0): P1 (0,1) ✗, P2 (1,0) ✗, P3 (1,0) ✗ ⇒ nothing fits ⇒ all unfinished. Genuine RAG cycle: P1 waits B held by P2 and P3; P2 waits A held by P1 and P3; P3 waits A held by P1 and P2. | **PASS** |
| 13 | n(k−1)+1 with n=3, k=2 ⇒ 4 (L670–693) | 3(2−1)+1 = 4. Proof works: deadlock forces ≤ n(k−1) held < m, contradiction. | **PASS** (arithmetic) |
| 14 | Same formula stated *unqualified* (L670, 687–689) | False for multiple resource types. Counterexample: 2 processes, types A,B, 1 instance each (= 2(0)+1 per type), P1 holds A wants B, P2 holds B wants A ⇒ deadlock. | **FAIL (MAJOR)** — Issue 1.1 |
| 15 | 3-process/2-drive example: 3 drives deadlock, 4 progress (L690–692) | 3 drives: each holds 1, waits 1, free 0 ⇒ deadlock. 4 drives: free 1 ⇒ one process takes the 2nd, finishes, releases 2 ⇒ cascade. | **PASS** |
| 16 | RAG cycle ⟺ deadlock, single instance (L162–185) | Edges: P1→R1 (request), R1→P2 (assigned), P2→R2 (request), R2→P1 (assigned). Cycle P1→R1→P2→R2→P1 ✓; one dot per resource ✓; necessity+sufficiency scoped correctly to one instance. | **PASS** |
| 17 | Extra instance breaks the cycle (L187–210) | R2 drawn with 2 dots (1 filled, 1 hollow) ✓; P2 takes the free R2, completes, releases R1 ⇒ P1 proceeds. | **PASS** |
| 18 | Four necessary conditions + the 2×2 definitions (L212–234) | Four names and all four glosses are faithful to Silberschatz §7.2; "necessary, not sufficient" correct; "break any one ⇒ no deadlock" correct. | **PASS** |
| 19 | Wait-for graph, cycle ⟺ deadlock, O(n²) (L564–585) | Correct under the stated single-instance restriction; cycle detection with an adjacency matrix is Θ(n²). "Detection can run on every request / periodically / when CPU use drops" matches §7.6. | **PASS** |
| 20 | Detection algorithm uses `request`, not `Need` (L591–595) | Correct and correctly distinguished from the safety algorithm's `Need`. | **PASS** |
| 21 | Recovery: abort-all vs one-at-a-time; preempt; victim criteria (L619–646) | Faithful to §7.7; victim criteria (work done, resources held, priority, remaining needs) are the textbook cost factors; starvation guard on the figure ✓. | **PASS** |
| 22 | Ordering rule ⇒ no cycle (L380–403) | If every process acquires in strictly increasing type order, any cycle needs an edge that holds a higher index and waits for a lower one — impossible. Claim correct; matches L13 "Fix 2: lower-numbered fork first" exactly. | **PASS** |
| 23 | "This is the dining-philosophers ordering trick" (L402) | Backward reference is grounded: L13 (`13-classical-problems-monitors.tex`, L642–668) teaches the same rule as Fix 2 and forward-points here. | **PASS** |
| 24 | Text says "hold R2, may ask R4", figure offers R0–R3 (L385–401) | Figure has four nodes R0…R3; R4 does not exist in the picture. Index mismatch between text and figure. | **FAIL (MINOR)** — Issue 4.1 |
| 25 | "strictly increasing" and two instances of the same type (L399) | A process needing two instances of R2 cannot acquire them one at a time under a *strict* order; it must request count 2 atomically. Unstated. | **FAIL (MINOR)** — Issue 1.3 |
| 26 | Safety/unsafe/deadlock nesting (L405–435) | Dot at (0,−1.0) lies inside the unsafe ellipse (b=1.3) and outside safe (b=0.8) — geometrically correct; labels land in the right regions. | **PASS** |
| 27 | `safe ⇒ no deadlock; unsafe ⇏ deadlock` (L705–716) | Correct. | **PASS** |
| 28 | Code ↔ figure indexing | **INAPPLICABLE** — the deck contains no pseudocode, listing or executable snippet (no `lstlisting`). | **N/A** |
| 29 | Lock-acquisition order | **INAPPLICABLE as a code check** (no concurrent code in this deck). The conceptual analogue — the total order on resource types — was re-derived and passes (#22). | **N/A / PASS** |
| 30 | Figure ↔ table index check (badges vs safety table) | Badge strip Work-after values (5,3,2), (7,4,3), (7,4,5), (7,5,5), (10,5,7) are identical, index for index, to the table's column. | **PASS** |

---

## Verification of the Final Revision (pass 2)

Re-read `Slides/CS502/14-deadlock.tex` at sha256 `97cbf5d3…` (791 lines) and the matching 33-page PDF. Each fix was checked in the source *and* confirmed present in the rendered PDF text; the arithmetic affected by a fix was re-derived again from the new figures/tables.

| # | Pass-1 finding | Where (current line) | Status | Verification |
|---|---|---|---|---|
| 1.1 | `n(k−1)+1` scope (**MAJOR**) | L695–700 | **FIXED** | Now "For **one** resource type, with n processes each having maximum claim k … This is a single-type bound; it does not compose across resource types." The counterexample from pass 1 (multi-type generalisation) is now explicitly excluded. |
| 1.2 | Banker's fixed process set | L428 | **FIXED** | "…maximum claim in advance, with the process set fixed." |
| 1.3 | "Strictly increasing" vs several instances of one type | L397–398 | **FIXED** | "…strictly increasing resource-**type** numbers; several instances of one type are requested together." |
| 2.1 | "wants" ambiguity flips the answer | L236–258 | **FIXED** | Nodes now read "P1: holds 1 / needs 2 more", "P2: holds 1 / needs 1 more", "P3: holds 1 / needs 1 more"; title and callout use "request"; box reads "resource type R: 3 instances". Re-derived: 3 assignment arrows = 3 instances held, free 0, every need > 0 ⇒ deadlock (max claims 3, 2, 2 are feasible within 3 instances). No reading now yields "not deadlocked". |
| 2.2 | "P1 is first because its small Need fits" | L511–513 | **FIXED** | "It is not unique: either P1 or P3 could start. Greed is safe because Work only grows — a process that fits now still fits later." Both halves correct (P3's (0,1,1) ≤ (3,3,2) at step 1, and monotonicity is the right justification). |
| 2.3 | Inverted spectrum axis labels | L279–282 | **FIXED** | The two global labels are gone; only the per-box captions (design cost / per request / runtime / risk) remain, so nothing now asserts a left-to-right restriction gradient. |
| 3.1 | Three page citations ±1 vs the project index | L233, L536, L583, L624 | **FIXED** | Four conditions → p.285 ✓; P1 request worked example → pp.298–300 ✓; detection → pp.301–303 ✓ (both frames). Remaining pointers still match the index (p.283, §7.2 pp.283–284, §7.4–7.7 pp.291–306, §7.4 p.291, §7.5 p.294, §7.5 pp.295–297). |
| 3.2 | "§7.3, p.290 (Fig. 7.6)" misattribution | L209 | **FIXED** | Now "§7.2, p.289" and the unverifiable figure number is dropped. §7.2 is the RAG section; p.289 is the right neighbourhood for the cycle-but-not-deadlocked graph. |
| 4.1 | Text named R4, figure has R0–R3 | L400 | **FIXED** | "If you hold $R_2$, you may later ask for $R_3$, never $R_1$" — now inside the figure's index range. |
| 4.2 | P4 frame scanned 3 of 5 processes | L557–559 | **FIXED** | "no Need row fits — P0 (7,4,3), P1 (1,2,2), P2 (6,0,0), P3 (0,1,1), P4 (1,0,1) — so the state is unsafe." Re-checked all five against Work (0,0,2): each fails on its first non-zero component ✓. |
| 4.3 | `n(k−1)+1` figure superimposed two states | L684–691 | **FIXED** | The fourth instance is now a *dashed* gold "+1" bar, with two coloured captions: "$n(k−1)=3$ held ⇒ deadlock" (negative) and "add one ⇒ a process finishes" (positive). The deadlocked state and the cure are now separable. |
| 5.1 | Second Socratic question unanswered | L716–730 | **FIXED** | New second bullet: "Not always: recognising an unsafe state needs every process's maximum claim in advance, so an OS that does not demand it cannot check." Definitional bullet rewritten as "Unsafe ≠ deadlock: unsafe means no safe sequence exists; deadlock means every process is already blocked." Both correct and consistent with L428. |
| — | Detection data vectors were prose | L613–619 | **DONE (upgrade, not a finding)** | Now a Holds/Requests table (P1 (1,0)/(0,1), P2 (0,1)/(1,0), P3 (1,1)/(0,0), Available (0,0)). Re-derived unchanged: Work (0,0)→P3→(1,1)→P1→(2,1)→P2→(2,2); and the "P3 requests (1,0)" variant still yields a genuine three-way cycle. Table and strip agree index for index. |
| — | `Request` vs `request` | L591 | **FIXED** | Algorithm box now reads `\key{Request} ≤ Work`, matching the Banker figures and the table's "Requests" column. |
| — | L13 forward pointer said "Act 5" | `13-classical-problems-monitors.tex` L666 | **FIXED** | Now "the same rule Act 6 uses for deadlock prevention", matching this deck's Act 6 (L265). |

### Remaining defects (pass 2)

**R1. The new "ostrich algorithm" sentence is cited to the wrong section — MINOR.**
L673 now reads "This is the \key{ostrich algorithm}." and the frame's citation (L675) is `Silberschatz et al., Ch.~7 \S7.4 (general treatment)`. Per the project index, §7.4 is **deadlock prevention** (p.291); the "ignore the problem / allow it and recover" option — the one this frame teaches — is listed in **§7.3, Methods for Handling Deadlocks (p.290)**. The loose citation was defensible while the frame only said "general treatment"; now that it names a term, it should be exact.
*Fix:* cite `§7.3, p.290` (or "§7.3, p.290; §7.4–7.7 for the mechanisms").

**R2. "Ostrich algorithm" attribution is unverified against either anchor — MINOR.**
The term appears in neither `SilberschatzOSC/index.md` nor `StallingsOS/index.md`, and the book PDFs are not on disk, so the name cannot be confirmed in the primary anchor. It is standard in the literature, but the frame cites only Silberschatz while the term is the one Stallings introduces in Ch. 6.
*Fix:* add `; Stallings, Ch. 6 §6.1` to that frame's citation, or drop the label. (This is the only fix from pass 2 that needs a book in hand.)

**R3. Stallings Ch. 6 §6.3 is still not represented, while Further Reading claims §6.1–6.5 — MINOR (coverage gap, not an error).**
Pass 1 noted that the single-instance avoidance treatment (claim edges on the resource-allocation graph) has no counterpart frame; the revision did not add one and the Further-Reading frame (L777–779) still claims the whole §6.1–6.5 range.
*Fix:* one clause on the safety frame ("with one instance per type, avoidance adds a *claim edge* $P_i \dashrightarrow R_j$ for each resource the process may request, turning an unsafe claim into a cycle"), or narrow the citation to §6.1–6.2, §6.4–6.5.

### Observations that are not defects (listed so they are not re-raised)

- **L713 still says "Two questions, one sentence each", and the answer frame now gives three bullets.** Cosmetic: the third bullet answers the definitional half of question 2 and earns its place. If the mismatch matters, say "two questions, plus the distinction".
- **The p10 figure now carries its requests in the node labels, not as request edges.** Deliberate and self-consistent (three *assignment* arrows R→P, "needs N more" in the boxes, callout "every request > 0"); adding dashed $P_i \to R$ edges would be clearer against the convention taught on p7, but the frame needs no fix to be correct.
- The preemption frame (L373–375) mixes the prevention variant (refuse, release, retry) with the recovery variant (preempt from a waiting process). Both clauses are true; only the framing is loose. Not raised in pass 1 and not a defect.

---

> **Note on the sections below.** Lenses 1–5, Cross-Lecture Consistency and Critical Recommendations are the **pass-1 record**, keyed to pass-1 line numbers. Every issue in them is verified fixed in the current source (see *Verification of the Final Revision* above); they are retained so each fix can be audited against the finding that prompted it. The current open list is R1–R3 only.

## Lens 1: Assumption / Precondition Stress Test
### Issues Found: 3

#### Issue 1.1: `n(k−1)+1` is stated without its single-resource-type scope
- **Slide:** "n(k−1)+1 instances guarantee progress" (L670–693)
- **Severity:** **MAJOR**
- **Claim on slide:** `\[ n(k-1)+1 \]` with "Example: 3 processes, each needs at most 2 tape drives".
- **Problem:** The bound is a *single-resource-type* result: with n processes whose maximum claim is k instances of one type, n(k−1)+1 instances of that type prevent deadlock. Printed bare, it invites the misapplication "n(k−1)+1 of *each* type", which is false. Counterexample: 2 processes, types A and B, one instance of each (which is exactly 2(0)+1 per type); P1 holds A and wants B, P2 holds B and wants A — deadlock. The deck also never states that k is the per-process maximum claim, or that instances are identical and unshareable.
- **Suggested fix:** Title/first line: "For **one** resource type, n processes each with maximum claim k: n(k−1)+1 instances ⇒ no deadlock." Add "This is a single-type bound; it does not compose across resource types."

#### Issue 1.2: Banker's algorithm's remaining preconditions (fixed process set, no dynamic arrival) are unstated
- **Slide:** "Banker's algorithm is four arrays and one subtraction" (L437–460), "Safety is a guarantee about the future" (L425–429)
- **Severity:** MINOR
- **Claim on slide:** "Avoidance … needs every process's maximum claim in advance."
- **Problem:** The max-claim precondition is stated (good); the second half of the standard precondition — a **fixed** set of n processes and m resource types, with no arrivals/departures while the algorithm is deciding — is not. That is the other reason avoidance is unusable in a general-purpose OS, and the deck's own "why OSes ignore deadlock" frame (L264–266) would gain its third argument from it.
- **Suggested fix:** Add six words at L456: "…maximum claim in advance, with the process set fixed."

#### Issue 1.3: "Strictly increasing" silently forbids acquiring two instances of one type in sequence
- **Slide:** "Ordering resources makes a backward request impossible" (L380–403)
- **Severity:** MINOR
- **Claim on slide:** "Number every resource type and require strictly increasing requests."
- **Problem:** Under *strict* increase, a process holding R2 may not later request R2 again, so a process needing two instances of a multi-instance type must request both in one atomic request. The rule is correct as a resource-*type* ordering, but the strictness needs the caveat, otherwise the rule appears to forbid legal behaviour (e.g. taking two tape drives of the same type one at a time — which is the very model of frame L236).
- **Suggested fix:** "…strictly increasing resource-**type** numbers; several instances of one type are requested together in a single request."

---

## Lens 2: Derivation Verification
### Issues Found: 3

#### Issue 2.1: "wants" carries two readings, and one of them flips the frame's own answer
- **Slide:** "Free $=$ total $-$ held: zero free and every want positive is deadlock" (L236–258)
- **Severity:** MINOR (high fix value — this frame is now posed as a check question)
- **Claim on slide:** "Check: P1 holds 1 and wants 2; P2 and P3 each hold 1 and want 1. Is the system deadlocked? … no process can finish, so yes."
- **Problem:** Read "wants" as a **pending request** (consistent with the request edges taught at L150 and with the caption "every want > 0"), the state is deadlocked and the answer "yes" is right. Read "wants" as a **max claim** — the natural English reading of "holds 1 and wants 1" — P2 and P3 need 0 more, finish, release, and P1 completes: "no". The same verb therefore means "max claim" for P1 (to be a legal configuration, P1's max must be 3) and "additional request" for P2/P3. A student cannot tell which, and the frame's answer depends on it.
- **Verification note:** as printed, the configuration is feasible and genuinely deadlocked (P1 max 3, P2 max 2, P3 max 2; totals 3). So this is a labelling defect, not a wrong conclusion.
- **Suggested fix:** Label the arrows `request 2` / `request 1` / `request 1`, and write "P1 holds 1 and needs 2 more (Max 3)". If the intent was the canonical 3-processes/each-needs-at-most-2 case, use "wants 1" for P1 as well and say "Max 2 each" — that would also align it with the L690 example.

#### Issue 2.2: "P1 is first because its small Need fits the initial Work" is not the reason
- **Slide:** "A greedy finish order proves the state safe" (L513–515)
- **Severity:** MINOR
- **Claim on slide:** "P1 is first because its small Need fits the initial Work; the algorithm is greedy, and greed is safe here."
- **Problem:** At step 1, **P3** also satisfies Need (0,1,1) ≤ Work (3,3,2), and its Need is smaller than P1's (1,2,2). The first choice is arbitrary among eligible processes; the *reason* the arbitrary choice is safe is monotonicity (Work never decreases and Need is fixed, so an eligible process stays eligible), not smallness. The second clause is true but unexplained; the first clause is a plausible-but-wrong causal story, and a student who internalises "smallest Need first" will mis-execute a trace where a smaller-Need process is not eligible.
- **Suggested fix:** "Either P1 or P3 could start — the choice is arbitrary. Greed is safe because Work only grows: any process that fits now still fits later."

#### Issue 2.3: The four-response spectrum's axis labels are inverted relative to the drawn order
- **Slide:** "Four responses trade restriction against runtime cost" (L267–291)
- **Severity:** MINOR
- **Claim on slide:** Boxes left→right: Prevention · Avoidance · Detection · Ignore; with captions at y = +1.1 "more restriction and advance knowledge" and y = −1.1 "more runtime cost and risk".
- **Problem:** Placed as global axis labels above and below the row, they read left→right as "increasing restriction/knowledge" and "increasing runtime cost/risk". Both are backwards: Prevention (leftmost) carries the *most* restriction and advance knowledge and the *least* runtime cost/risk; Ignore (rightmost) carries the least restriction and the most risk. Only the per-box captions at y = −0.9 (design cost / per request / runtime / risk) are consistent.
- **Suggested fix:** Either delete the two y = ±1.1 labels (the per-box captions already carry the argument), or turn them into a labelled axis arrow pointing right→left for restriction.

---

## Lens 3: Citation / Textbook Fidelity
### Issues Found: 2 (grouped)

#### Issue 3.1: Three page citations disagree with the course's own page-verified index (the header claims page verification)
- **Severity:** MINOR
- **Authority available:** `master_supporting_docs/CS502/supporting_books/SilberschatzOSC/index.md` L24/L67 — system model p.283; RAG p.287; four conditions **p.285**; methods for handling p.290; prevention p.291; avoidance/Banker's pp.294–300 with the **worked example pp.298–300**; detection **p.301**; recovery p.304. The book PDF is not on disk, so exact-page checks below rest on the index, not on the book text.

| Frame / line | Deck citation | Index says | Verdict |
|---|---|---|---|
| L102 two-process freeze | §7.1, p.283 | system model p.283 | **PASS** |
| L133 request/use/release | §7.2, pp.283–284 | §7.2 starts ≈p.284 | **PASS** (acceptable range) |
| L209 extra instance | §7.3, p.290 (Fig. 7.6) | §7.3 = "Methods for Handling Deadlocks" p.290; RAG is §7.2.1 p.287 | **FAIL** — see Issue 3.2 |
| L233 four conditions | §7.2, p.286 | p.285 | **FAIL (1 page)** |
| L290 four responses | §7.4–7.7, pp.291–306 | 291 … 304, ch. ends 313 | **PASS** |
| L317 spooling | §7.4, p.291 | p.291 | **PASS** |
| L434 safe state | §7.5, p.294 | p.294 | **PASS** |
| L459 Banker arrays | §7.5, pp.295–297 | Banker pp.294–300 | **PASS** |
| L538 P1's request | §7.5, pp.297–299 | worked example pp.298–300 | **FAIL (1 page)** |
| L584, L616 detection | §7.6, pp.300–303 | detection p.301 | **FAIL (1 page)** |

- **Problem:** Four of twelve chapter-7 pointers are one page off the project's own index, while the file header (L12) and the Further-Reading frame assert page verification. A student checking the citation lands one page early.
- **Suggested fix:** Align to p.285 (four conditions), pp.298–300 (worked examples), pp.301–303 (detection). Where the deck genuinely cites the exact passage rather than the section start, footnote the page instead of the range.

#### Issue 3.2: "§7.3, p.290 (Fig. 7.6)" misattributes the multi-instance cycle example
- **Slide:** "An extra instance can break the cycle" (L187–210)
- **Severity:** MINOR
- **Claim on slide:** `\muted{Silberschatz et al., Ch.~7 \S7.3, p.~290 (Fig.~7.6).}`
- **Problem:** The cycle-but-not-deadlocked resource-allocation graph is part of the RAG subsection (§7.2.1, RAG begins p.287), not §7.3, which the same index identifies as "methods for handling" (p.290). The figure number cannot be confirmed: the index records no per-figure numbers for this chapter.
- **Suggested fix:** Cite §7.2 (graph with a cycle but no deadlock, ≈p.289), and either verify "Fig. 7.6" against the book or drop the figure number.

---

## Lens 4: Code / Worked-Example Alignment
### Issues Found: 3

#### Issue 4.1: Text names R4; the figure only offers R0–R3
- **Slide:** "Ordering resources makes a backward request impossible" (L380–403)
- **Severity:** MINOR
- **Claim on slide:** "If you hold $R_2$, you may later ask for $R_4$, never $R_1$." (L401–402)
- **Problem:** The figure (L385–388) draws exactly four resource nodes, R0…R3, and the forbidden edge R3→R1. R4 does not exist in the picture, so the worked illustration of the rule uses an out-of-range index — exactly the class of mismatch the "does the figure index the same elements the text does?" check is for.
- **Suggested fix:** Change the sentence to "…you may later ask for $R_3$, never $R_1$", or add R4 to the figure.

#### Issue 4.2: The P4-request frame's "nothing fits" argument names only 3 of the 5 processes
- **Slide:** "P4's request is legal and still refused" (L541–562)
- **Severity:** MINOR
- **Claim on slide:** "Available (0,0,2); P1 (1,2,2), P3 (0,1,1) and P4 (1,0,1) all exceed it, so the state is unsafe."
- **Problem:** Each named comparison is correct, and P4's new Need (1,0,1) is correctly recomputed. But "so the state is unsafe" requires that *no* process fits; P0 (7,4,3) and P2 (6,0,0) are on the table two frames earlier and are silently dropped. As written the frame models an incomplete scan while concluding the scan failed.
- **Suggested fix:** "…no Need row fits — P0 (7,4,3), P1 (1,2,2), P2 (6,0,0), P3 (0,1,1), P4 (1,0,1) — so the state is unsafe."

#### Issue 4.3: The `n(k−1)+1` figure draws the safe state while captioning the deadlocked one
- **Slide:** "n(k−1)+1 instances guarantee progress" (L670–693)
- **Severity:** MINOR
- **Claim on slide:** Figure shows three bars "$k-1=1$" plus a gold "1 free" bar, captioned "$n(k-1)=3$ held, none can finish" and "one more instance unwinds the chain".
- **Problem:** The drawn object has four instances, which is the *non*-deadlocked configuration; the caption "none can finish" describes the three-instance configuration that is not drawn. Two states are superimposed in one picture, so the figure as rendered contradicts its own caption on first read ("1 free" yet "none can finish").
- **Suggested fix:** Draw the three-instance state, then a dashed/gold fourth bar entering from the right, with the caption split as "3 held ⇒ deadlock" / "+1 ⇒ one finishes".

### Checks that are INAPPLICABLE here (recorded rather than forced)
- **Code ↔ figure indexing:** no pseudo-code, listing or executable snippet exists in this deck (`grep -c lstlisting` = 0), so the literal check has no target. Its structural analogue — do the figure's labels and the adjacent table agree index for index? — was applied to the safety-sequence badge strip vs the table (L502–504 vs L491–495) and to the detection strip vs its data sentence (L601–604 vs L613–615): **both PASS**.
- **Lock-acquisition order:** no concurrent code, so the "A-then-B vs B-then-A" check cannot be instantiated. The claim it would test — the total-order prevention rule — is itself correct (Ledger #22) and matches L13's Fix 2 verbatim.

---

## Lens 5: Backward Logic Check
### Issues Found: 2

#### Issue 5.1: The second Socratic question is never answered
- **Slide:** "Socratic Check: can a safe state become unsafe?" (L695–703) → "Answer: safe can become unsafe; unsafe is not yet deadlock" (L705–716)
- **Severity:** MINOR
- **Claim on slide:** Question 2 = "Can an unsafe state always be recognised before deadlock happens?" The frame promises "Two questions, one sentence each."
- **Problem:** The answer frame gives one bullet for question 1 (correct) and one bullet — "Unsafe is not deadlock: no safe sequence is guaranteed" — which answers *neither* question: it is a definitional remark, and its colon does not support its claim (unsafe meaning "no safe sequence" explains what unsafe *is*, not why it is not deadlock). The real answer to question 2 — *no*: recognising unsafe needs every process's maximum claim, which a general-purpose OS does not require, which is why avoidance is rare — is absent, though it is exactly the link back to L425–429 ("needs every process's maximum claim in advance") and forward to L264.
- **Suggested fix:** Replace the second bullet with two: "Not always: recognising an unsafe state needs every process's maximum claim in advance, so an OS that does not demand it cannot check." plus "Unsafe ≠ deadlock: unsafe means no safe sequence exists; deadlock means every process is already blocked."

#### Issue 5.2 (verified, no action): the deck's own claim titles are supported backwards
- Every takeaway on "Deadlock in one page" (L718–739) traces to an earlier frame: four conditions → L212; "one instance: cycle is deadlock, multiple: a warning" → L162/L187; the four responses → L267–646; "guard against starvation" → L644 and the victimisation callout at L638. The single key sentence at L738 ("Model the wait, then choose your restriction") is supported by the Act 5/Act 6 split. No circular justification found: avoidance is justified by the safe-state definition (L425), which is justified by the safety algorithm (L484), which is justified by `Need = Max − Allocation` (L437) — a clean dependency chain, and the max-claim requirement is stated at the point of use.

---

## Cross-Lecture Consistency

| Check | Result |
|---|---|
| Notation vs `.claude/rules/knowledge-base-CS502.md` | **PASS** — `Available`/`Max`/`Allocation`/`Need` capitalized as registered; `Need = Max − Allocation` verbatim; `P1…Pn`; RAG and four conditions registered as L18 topics, Banker's/safe sequence as L19 — exactly what this deck (source 18–19) delivers. |
| `Request` vs `request` | **MINOR** — the Banker figures capitalize "Request ≤ Need?" (L524, 546) while the detection algorithm box uses lowercase "request" (L592), and the registry has no `Request` row. Since `Need` vs `Request` is the one distinction the deck is at pains to teach (L591–595), capitalize both. |
| Backward reference to L13 (dining philosophers) | **PASS** — grounded at `13-classical-problems-monitors.tex` L642–668 ("Fix 2 … everyone takes the lower-numbered fork first"), which forward-points here. |
| **Pointer direction on the L13 side** | **MINOR defect in L13, flagged for the pair:** L13 L666 says "the same rule **Act 5** uses for deadlock prevention". In this deck prevention lives in **Act 6** ("DEADLOCK HANDLING", L263); Act 5 is "Deadlock: Model and Characterization" (L74). One of the two must move — most cheaply the L13 sentence ("Act 6"). |
| Syllabus coverage (source 18–19) | **PASS** — model, RAG, four conditions, prevention (4 conditions × 1 mechanism), avoidance/safe state/Banker's, detection (wait-for + multi-instance scan), recovery (abort/preempt/victim), plus ignorance. |
| Coverage of the cited Stallings reading | **MINOR (gap, not error)** — the Further Reading frame claims Stallings Ch. 6 §6.1–6.5, but the Stallings *single-instance avoidance* treatment (claim edges in the resource-allocation graph, §6.3) has no counterpart frame; the deck goes straight from safe states to Banker's. Either add one claim-edge sentence on the safety frame or narrow the claim. |
| Forward pointer to L15 | **PASS** — "Next" frame's Silberschatz Ch. 8 §8.1–8.3 (pp.315–328) matches `syllabi/CS502.md` row 21 and the knowledge-base L20–L22 mapping. |

---

## Critical Recommendations (Priority Order)

> **Status (pass 2):** items 1–7 below are all **verified fixed** — see *Verification of the Final Revision*. The open list is now the three MINOR residuals R1–R3 in that section (citation §7.3 for "ostrich", Stallings attribution for the term, and the §6.3 claim-edge coverage gap). The original pass-1 ranking is kept for traceability.

1. **[MAJOR]** Scope the `n(k−1)+1` result to **one resource type** with **k = per-process maximum claim** (L670/L687–690). This is the only closed-form formula in the deck and the only statement that becomes false when its unstated assumption is generalised (counterexample in Ledger #14).
2. **[MINOR, high value]** Disambiguate "wants" on the 3-process/3-instance frame (L249–251, 256) — the frame now asks "Is the system deadlocked?" and the answer flips if "wants" is read as a max claim. One word ("request 2") fixes it.
3. **[MINOR]** Complete the P4-request scan (name all five rows, L560) and fix "P1 is first because its small Need fits" (L514) — both are places where a student's own trace will disagree with the slide.
4. **[MINOR]** Answer the second Socratic question (L710) — it is the one live-pedagogy promise the deck does not keep, and the answer is already implied at L428.
5. **[MINOR]** Citation sweep: p.285 (four conditions), pp.298–300 (worked examples), p.301 (detection), and re-check "Fig. 7.6"/§7.3 at L209. The header asserts page verification, so these should match the project index exactly.
6. **[MINOR]** Figure/text hygiene: R4 → R3 (L401); split the `n(k−1)+1` figure into the deadlocked and the +1 states (L676–683); delete or reverse the inverted spectrum labels (L279–280).
7. **[MINOR]** Cross-lecture: reconcile L13's "Act 5" pointer with this deck's Act 6.

---

## Positive Findings

1. **The multi-instance detection example is now fully instantiated and correct — and it is the strongest frame in the deck.** Available (0,0) with P1 (1,0)/(0,1), P2 (0,1)/(1,0), P3 (1,1)/(0,0) is capacity-consistent (totals (2,2)), the no-deadlock run re-derives step by step to Work (2,2), and the deadlock variant at "P3 requests (1,0)" is a genuine three-way RAG cycle, not just a failed scan. Both claims are checkable by a student with a pencil, which is exactly what a detection frame must be.
2. **The "free = total − held" argument avoids the classic trap.** With one resource type and multiple instances, the RAG for this configuration is a 2-cycle per process (Pi→R→Pi), and a cycle is *not* sufficient for deadlock there. The deck correctly argues from capacity (free = 0, every pending request > 0) rather than from the cycle, and it flags the cycle rule's scope two frames earlier (L182–183) — a distinction most textbook presentations blur.
3. **The prevention section is one condition per frame, in order, each with the mechanism that breaks it** (spooling → mutual exclusion; all-or-nothing → hold-and-wait; preemption → no preemption; numbering → circular wait), and the ordering frame is the same rule L13 taught as the dining-philosophers fix, so the two lectures reinforce rather than duplicate. "Greed is safe here" (L514) is also a true, non-obvious claim that most decks omit entirely.
