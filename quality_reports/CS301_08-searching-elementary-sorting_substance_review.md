# Substance Review: 08-searching-elementary-sorting.tex
**Date:** 2026-12-07
**Reviewer:** domain-reviewer agent
**Target:** `Slides/CS301/08-searching-elementary-sorting.tex` (1 146 lines, 52 pages) + `08-searching-elementary-sorting.pdf`
**Topic:** linear/binary search, binary search on a monotone predicate, insertion/selection/bubble/counting sort

## Summary
- **Overall assessment:** **MAJOR ISSUES** (no algorithm is wrong; five taught *numbers/claims* are, two of them self-contradictions inside the deck)
- **Total issues:** 20
- **Blocking issues (prevent teaching):** 4
- **Non-blocking issues (should fix when possible):** 16
- **Claims independently re-derived:** 67 (see the ledger below) — 58 PASS, 9 FAIL

Nothing in the deck's asymptotic conclusions, the four C implementations, or its invariant *maintenance* arguments is wrong. The failures are concentrated in (a) one trace figure's swap annotations, (b) three "all/only" totality claims the deck's own tables refute two slides later, and (c) one derived slot-mapping sentence. Those are exactly the kind of inherited numbers Lens 4 exists to catch, and every one is a one-line fix.

---

## Technical Claim Ledger (PASS / FAIL, re-derived by hand)

Binary search and the arithmetic were re-traced by hand; every sorting trace was re-run against the exact C on the slide; every table sum was recomputed; every citation was checked against the built `index.md` of the named book.

| # | Claim (line) | Verdict | Check |
|---|---|---|---|
| C1 | 2 000 identifiers → up to 2 000 comparisons/token (L92) | **PASS** | — |
| C2 | `log₂ 2000 ≈ 11` (L95) | **PASS** | 10.97 |
| C3 | "roughly 180× fewer" (L96) | **PASS** | 2000/11 = 182 |
| C4 | linear: best 1, worst n, average (n+1)/2 (L154–156) | **PASS** | uniform-hit average |
| C5 | "All three are Θ(n)" (L158) | **FAIL** | best case is 1 comparison = **Θ(1)**, and it contradicts L154 and Week 2 (`02-algorithm-analysis.tex` L449, L472) |
| C6 | drawn linear search of [7,3,9,1,5,8] for key 1 → 4 comparisons, return 3 (L181–193) | **PASS** | 3 misses then hit at idx 3 |
| C7 | unsorted binary search for 1: mid=2 (9), discards 3..5, reports miss (L217–219) | **PASS** | lo0 hi5 mid2=9 → hi1; mid0=7 → hi−1 → −1 |
| C8 | prediction answer **B**: range collapses to {0}, 7>3, returns −1 (L343–346) | **PASS** | lo0 hi5 mid2=9→hi1; mid0=7→hi−1 |
| C9 | `bsearch` code; `lo+(hi-lo)/2` overflow-safe (L231–240) | **PASS** | standard; terminates |
| C10 | "range shrinks" figure: `0..7: mid 3` → `0..3: mid 1` → `2..3: mid 2` → found at 3 (L261–279) | **FAIL** | row 1→row 2 unreachable under this deck's `hi = mid - 1`; see 4.2 |
| C11 | `T(n)=T(⌈n/2⌉)+1, T(1)=1 ⇒ Θ(log n)` (L291–294) | **PASS** | ⌈log₂n⌉+1 |
| C12 | table `≈log₂n` = 4, 7, 10, 20 for 10/10²/10³/10⁶ (L300–303) | **PASS** | ceil(3.32/6.64/9.97/19.93) |
| C13 | `lowerBound` half-open code; count = upper−lower, O(log n); "n if every element < key" (L317–331) | **PASS** | traced; terminates since mid<hi |
| C14 | cost table: linear O(1)/Θ(n)/O(1); binary O(1)/Θ(log n)/O(1) (L356–364) | **PASS** | iterative ⇒ O(1) space |
| C15 | `⌊√n⌋` = largest k with k²≤n; P monotone; answer space 0..n (L388–397) | **PASS** | — |
| C16 | `isqrt` code returns largest feasible k (L411–420) | **PASS** | traced n=0,1,2,3,4,27 |
| C17 | `(long long)` before multiply; n² overflows int; "32-bit `long` on Windows (LLP64)" (L424–427) | **PASS** | LLP64 is correct |
| C18 | `isqrt` cost O(log n) probes, O(1) space (L428–429) | **PASS** | range n+1 |
| C19 | √27 figure: true k≤5, false k≥6, ticks at 0.2 cm/unit (0,5,…,25,27); 25≤27<36 (L435–464) | **PASS (numbers)** / **MINOR FAIL (geometry)** | see 4.5 |
| C20 | k² and P(k) rows for k=0..7 (L457–461) | **PASS** | 0,1,4,9,16,25,36,49 |
| C21 | sorted set ⇒ LCP(all) = LCP(first,last) (L474–477) | **PASS** | true under lexicographic order |
| C22 | "sort once: O(n log n · m)" (L482) | **PASS** | comparison cost O(m) |
| C23 | "answer each prefix query in **O(m)**" (L483) | **FAIL (minor)** | disagrees with L506–508 (`O(m log m)` naive) and omits the O(m log n) range search |
| C24 | `lcp2` code = largest true L (L493–501) | **PASS** | traced: hi=6 → L=3 false → L=1 T → L=2 T → 2 |
| C25 | LCP figure: flight < flow < flower, prefix "fl", brace over cells 0–1 (L518–537) | **PASS** | 'i'(105) < 'o'(111); brace 0.02→1.2 = cells 0–1 exactly |
| C26 | first false at L=3; LCP length 2 (L550–565) | **PASS** | "fli" vs "flo" |
| C27 | selection: exactly n−1 swaps, always Θ(n²) comparisons (L608) | **PASS** (as swap *calls*) | see 4.3 for the 0-vs-n−1 clash |
| C28 | insertion code; stable on strict `>`; in-place (L632–641, L714–716) | **PASS** | traced |
| C29 | insertion invariant "before iteration i, A[0..i−1] is sorted" (L645–646) | **FAIL (major)** | true but insufficient for correctness; see 1.1 |
| C30 | insertion trace: start [5,2,4,6,1,3] → [2,5,…] → [2,4,5,…] (L660–681) | **PASS** | matches code exactly |
| C31 | "when the prefix is already sorted, the inner loop runs once" (L688–690) | **FAIL (minor)** | body runs **zero** times; one *comparison* |
| C32 | insertion bill: n−1 / n(n−1)/2 / Θ(n²) (L705–707) | **PASS** | reverse sorted ⇒ Σi |
| C33 | "the **only one** of the three comparison sorts with a linear best case" (L712–713) | **FAIL** | bubble with the flag is also Θ(n) best — deck's own L877 and L1007 |
| C34 | selection code; comparisons n(n−1)/2 (L726–734, L791) | **PASS** | Σ(n−1−i) |
| C35 | selection invariant "A[0..i] holds the i+1 smallest, final" (L738–740) | **PASS** | stronger than insertion's; maintained by the swap |
| C36 | selection trace: min 1@4 → [1,2,4,6,5,3]; then [1,2,3,6,5,4] via "swap 4,3" (L753–775) | **PASS** | j-scan + swap to A[2] with the 3 at idx 5 |
| C37 | selection bill: best swaps **0** (already sorted) (L799–800) | **FAIL (major)** | code always executes n−1 `swap` calls |
| C38 | selection unstable; `[2,2,1]` reverses the 2s (L809–810) | **PASS** | [2a,2b,1] → [1,2b,2a] |
| C39 | bubble code with `swapped` flag; inner bound `n-1-i` (L821–827) | **PASS** | last pair n−2−i, n−1−i |
| C40 | bubble one pass → [2,4,5,1,3,6], 6 at idx 5 (L845–856) | **PASS** | traced j=0..4 |
| C41 | bubble swap arrows at gaps 0,1,2,4 (L848–850) | **FAIL (critical)** | true swaps at gaps **0,1,3,4**; see 4.1 |
| C42 | bubble bill: n−1 / n(n−1)/2 / Θ(n²); naive always Θ(n²) (L877–885) | **PASS** | — |
| C43 | "bubble does far more **swaps**" than insertion (L888–890) | **FAIL (minor)** | both do exactly one relocation per inversion (≈n²/4); a swap is 3 writes vs a shift's 1 |
| C44 | counting sort precondition 0..k−1, Θ(n+k) space, stability precondition (L899–907) | **PASS** | — |
| C45 | counting sort code (tally → prefix → reverse scatter) implements stable sort (L921–931) | **PASS** | hand-run on [4,2,2,5,3,3,1] → [1,2,2,3,3,4,5] |
| C46 | tally row `[0,1,2,2,1,1]` (L947–949) | **PASS** | 0⁰ 1¹ 2² 3² 4¹ 5¹ |
| C47 | prefix row `[0,1,3,5,6,7]` (L951–953) | **PASS** | running sums |
| C48 | "the 1st slot belongs to value 0, the slots 1–2 to value 2" (L963–965) | **FAIL (major)** | value 0 has count 0 ⇒ owns no slot; slot 0 belongs to **value 1** |
| C49 | counting bill Θ(n)+Θ(k)+Θ(n) = Θ(n+k) time, Θ(n+k) space (L970–981) | **PASS** | — |
| C50 | all 20 cells of "The Four Sorts, Compared" (L997–1010) | **PASS** | re-derived each |
| C51 | prediction (i) insertion, (ii) counting, k = 121 ≪ n (L1027–1038) | **PASS** | — |
| C52 | "nearly sorted ⇒ O(n)" (L712, L1033) | **PASS (minor caveat)** | exactly O(n+I); see 1.2 |
| C53 | stability example [(A,2),(B,1),(C,2)] → [(B,1),(A,2),(C,2)] (L1060–1064) | **PASS** | — |
| C54 | in-place: insertion/selection/bubble yes; counting no (L1067–1069) | **PASS** | — |
| C55 | "the elementary sorts are **all** Θ(n²) worst case" (L1085) | **FAIL (minor)** | counting is Θ(n+k); the next clause hedges |
| C56 | prediction (1): ≈10 vs up to 1 000, "hundredfold" (L1124–1134) | **PASS** | 1000/10 = 100 |
| C57 | prediction (2): "the **three** 3s/ties" in [3,1,3,2] (L1127–1128) | **FAIL (minor)** | two 3s; and the key never states the resulting tie order it asks for |
| C58 | prediction (2) key: insertion/bubble/counting stable, selection may reorder (L1134–1135) | **PASS** | selection on [3,1,3,2] → [1,2,3_b,3_a]: unstable *here*, not just "may" |
| C59 | prediction (3): candidate-`mid` variant finds the first match (L1129–1137) | **PASS** | — |
| C60 | Wirth §1.9.1 p.34, §1.9.2 pp.34–36, §2.2.1 p.46, §2.2.2 p.48, §2.2.3 p.50 | **PASS** | Wirth `index.md` L27, L29 verbatim |
| C61 | Karumanchi Ch.10 pp.504–546, Ch.11 pp.547–589 | **PASS** | Karumanchi `index.md` L23–24 |
| C62 | Karumanchi Ch.15 pp.640–684 for *LCP by binary search* (L490–491) | **FAIL (minor)** | Ch.15 is string *matching*; LCP-by-length-search is not in the indexed map |
| C63 | Sedgewick order-of-growth table p.187 with binary search as the log example; §1.4 p.172 | **PASS** | Sedgewick `index.md` L45–46 |
| C64 | Knuth **Vol. 3** (not Vol. 1) for sorting; H&S Ch.7 chapter-level only | **PASS** | matches KB L34 and the syllabus Week 8 row |
| C65 | Week 7 handoff promise quoted verbatim (L71–72 vs `07-…tex` L786–788) | **PASS** | exact match |
| C66 | compiled PDF renders the citations | **FAIL** | 8 blocks print `[?, ?]`; see BUILD-1 |
| C67 | KB symbol "In-place / auxiliary space — Week 9" | **FAIL** | KB stale; this deck introduces it in Week 8 (KB L119) |

---

## Lens 1: Assumption / Precondition Stress Test
### Issues Found: 2

#### Issue 1.1: Insertion sort's loop invariant is true but cannot prove correctness
- **Slide:** "Insertion Sort: Grow a Sorted Prefix" (L645–646)
- **Severity:** **MAJOR**
- **Claim on slide:** "Invariant: before iteration $i$, the subarray $A[0..i-1]$ is sorted. The outer loop extends it by one…"
- **Problem:** Sortedness alone is not the invariant that establishes sorting correctness; correctness needs *sorted prefix + the prefix holds exactly the original first $i$ elements* (multiset preservation). As written, an implementation that copied in the $i$ smallest values from anywhere, or dropped duplicates, would satisfy the stated invariant and still not sort. The KB lists "loop-invariant argument" as this week's Key Method (KB L165), so this is the one place where an incomplete invariant costs exam marks — and note that **selection sort's invariant on L738–740 does include the missing half** ("holds the $i+1$ smallest elements"), so the two sorts are taught to different standards one slide apart.
- **Suggested fix:** "Invariant: $A[0..i-1]$ is sorted **and contains exactly the elements originally in $A[0..i-1]$**." (One clause; the bubble invariant on L832–833 needs the same conjunct.)

#### Issue 1.2: "Nearly sorted" is never defined, so the $O(n)$ best-case claim is unfalsifiable
- **Slide:** "Insertion Sort: The Bill" (L712–713), "Check Your Prediction: Which Sort?" (L1033–1034)
- **Severity:** MINOR
- **Claim on slide:** "cost falls to $O(n)$ on nearly-sorted input"
- **Problem:** Insertion sort's exact cost is $O(n + I)$ where $I$ is the inversion count. "Nearly sorted" with $I = \Theta(n^2)$ (e.g. $n/2$ elements each displaced $n/2$ places) is still $\Theta(n^2)$. The deck is entitled to the textbook shorthand, but the surrounding slides count comparisons and shifts exactly, so a student can construct the counterexample.
- **Suggested fix:** One parenthetical: "precisely $O(n + I)$, where $I$ is the number of inversions, so 'nearly sorted' must mean $I = O(n)$."

---

## Lens 2: Derivation Verification
### Issues Found: 4

#### Issue 2.1: "All three are $\Theta(n)$" is false for the best case
- **Slide:** "Linear Search: Scan Until You Find It" (L158–159)
- **Severity:** **MAJOR**
- **Claim on slide:** "All three are $\Theta(n)$: linear search is a linear scan, and no ordering can change that."
- **Problem:** The three cases listed one bullet above are 1, $n$, $(n+1)/2$. The best case is 1 comparison $= \Theta(1)$, not $\Theta(n)$. This also breaks the deck's own notation contract (KB L89: "Always paired with the case") and directly contradicts Week 2, which taught "Linear search is $\Omega(1)$ in the best case" and "Best case: 1 comparison" (`02-algorithm-analysis.tex` L449, L472) — and contradicts this deck's own table on L361 (`linear search … best $O(1)$`).
- **Suggested fix:** "Worst and average are $\Theta(n)$ **— and the best case $\Theta(1)$ is not achievable for an absent key**" (or simply: "All three cases are linear in the worst case; the best case is $1$ comparison, $\Theta(1)$").

#### Issue 2.2: "The only one of the three comparison sorts with a linear best case" — the deck refutes this twice
- **Slide:** "Insertion Sort: The Bill" (L712–713)
- **Severity:** **MAJOR** (blocking)
- **Claim on slide:** "…the only one of the three comparison sorts with a linear best case."
- **Problem:** Bubble sort with the early-exit flag the deck teaches has best case $n-1$ comparisons — printed on L877 ("best $n-1$, sorted input: pass 1 swaps nothing, early exit") and again on L1007 ("bubble … best $O(n)$"). Two slides later the same deck says bubble is "Adaptive only *with* the early-exit flag" (L884). A student revising from this slide writes down a false dichotomy.
- **Suggested fix:** "…the only one of the three that is adaptive **on unsorted-but-almost-ordered input**: bubble's $O(n)$ best case needs a *fully* sorted array (one clean pass), whereas insertion sort is already fast when only a few keys are out of place."

#### Issue 2.3: Bubble does not do "far more swaps" than insertion sort
- **Slide:** "Bubble Sort: The Bill" (L888–890)
- **Severity:** MINOR
- **Claim on slide:** "Comparison count equals insertion sort's on average, but bubble does far more *swaps*; insertion sort is the better practical choice."
- **Problem:** Both sorts perform exactly one element relocation per inversion: bubble's swap count and insertion's shift count are both the inversion count (≈ $n^2/4$ on average). They are equal, not "far more/fewer". The real cost difference is per relocation: a swap is 3 assignments, a shift is 1. (The conclusion — insertion is the better practical choice — is correct.)
- **Suggested fix:** "…but each of bubble's relocations is a 3-assignment swap while each of insertion's is a 1-assignment shift, so bubble moves roughly three times as much data for the same inversion count."

#### Issue 2.4: "The elementary sorts are all $\Theta(n^2)$ worst case" includes counting sort
- **Slide:** "Three Classic Mistakes" (L1085)
- **Severity:** MINOR
- **Problem:** Counting sort is one of the four elementary sorts this deck defines (L589) and is $\Theta(n+k)$ (L981, L1008). The very next clause ("check whether the algorithm even compares keys") repairs the intent, but the universal as written is false — and Week 9's deck states the correct version ("all priced at $\Theta(n^2)$ worst case **except counting**", `09-efficient-sorting.tex` L71–72).
- **Suggested fix:** "the three *comparison* sorts are all $\Theta(n^2)$ worst case."

#### Issue 2.5: The counting-sort slot mapping misassigns slot 0 to value 0
- **Slide:** "Counting Sort, Drawn: From Tallies to Positions" (L963–965)
- **Severity:** **MAJOR** (blocking)
- **Claim on slide:** "The prefix row says the 1st slot belongs to value 0, the slots 1–2 to value 2, and so on."
- **Problem:** Both rows are numerically correct (tally `[0,1,2,2,1,1]`, prefix `[0,1,3,5,6,7]`), and the sentence then misreads its own correct table. `count[0] = 0` means value 0 occurs **zero** times — it owns no slot at all. Slot 0 is the single `1`, i.e. **value 1** owns `[0,1)`. Value 2 owns `[1,3)` = slots 1–2 ✓. So the sentence is off by one *value*: it should either say "value 0 owns no slot (its count is 0), value 1 owns slot 0, value 2 owns slots 1–2", or start from value 1. As written, a student applying "prefix $[v]$ = slot where value $v$ goes" will scatter value 1 to slot 1 and corrupt the sort.
- **Suggested fix:** "The prefix row says value 0's count is 0 so it owns no slot; value 1 owns slot 0; the slots 1–2 belong to value 2; and so on."

---

## Lens 3: Citation / Textbook Fidelity
### Issues Found: 2

#### Issue 3.1: Karumanchi Ch. 15 is cited for a technique its indexed map does not contain
- **Slide:** "Longest Common Prefix: Code" (L490–491)
- **Severity:** MINOR
- **Claim on slide:** "LCP of two strings by binary search on the length (standard treatment; Karumanchi Ch.~15, pp.640--684 PDF, string search)"
- **Problem:** Karumanchi Ch. 15 (pp. 640–684) is indexed as *String Algorithms*: brute-force matching, tries, ternary search trees, suffix trees, Rabin–Karp, KMP, Boyer–Moore (`index.md` L28). LCP-by-binary-search-on-length is not in that inventory. Every other page range in this deck survives a check against its book's index (C60–C63), which makes this one the odd one out: it is the only place a page-verified anchor is used to prop a technique the anchor does not appear to cover. The hedge "standard treatment" is doing the real work here.
- **Suggested fix:** Drop the page range and cite the chapter for *string algorithms* only: "(standard treatment; Karumanchi Ch.~15 for string algorithms generally — the LCP-by-length-search technique is not from a cited page)". Or cite Wirth §1.9.4 (Straight String Search, p.37), which is the honest neighbour.

#### Issue 3.2: The search-contract block cites only Wirth §1.9.1 for a claim that includes binary search
- **Slide:** "Searching a Sequence: The Contract" (L121–122)
- **Severity:** MINOR
- **Claim on slide:** "Definition --- the search operation (Karumanchi Ch. 11, pp.547--589 PDF; Wirth Sec.~1.9.1, p.~34)" — the block then asserts binary search's sortedness precondition.
- **Problem:** Wirth §1.9.1 is *Linear Search* (p.34); the sortedness precondition is §1.9.2 (pp.34–36), which the deck cites correctly on the next slide (L227). Trivial to fix and worth fixing, because the block is the deck's one "contract" definition.
- **Suggested fix:** "Wirth Sec.~1.9.1--1.9.2, pp.~34--36".

**Verified clean:** Wirth pages 34 / 34–36 / 46 / 48 / 50 (all five match `Wirth2004/index.md` L27 and L29 exactly, in *printed* numbering per the KB offset rule); Karumanchi Ch.10 504–546 and Ch.11 547–589 (match L23–24, correctly labelled "PDF"); Sedgewick p.187 (order-of-growth table, binary search as the logarithmic example) and §1.4 p.172 (match `Sedgewick2011/index.md` L45–46); Knuth named as **Vol. 3** per the KB warning at L34; Horowitz & Sahni Ch.7 kept chapter-level, which is what the syllabus's Week 8 row itself prescribes.

---

## Lens 4: Code / Worked-Example Alignment
### Issues Found: 7

#### Issue 4.1: The bubble-sort figure marks a non-swap as a swap and misses a real swap
- **Slide:** "Bubble Sort, Drawn" (L844–860; arrows at L848–850)
- **Severity:** **CRITICAL** (blocking)
- **Claim on slide:** `\draw[<->]` arrows over the gaps after cells `{0,1,2,4}`, i.e. the pairs $(A[0],A[1])$, $(A[1],A[2])$, $(A[2],A[3])$, $(A[4],A[5])$; the source comment says "swap arrows between adjacent cells in row 1".
- **Problem:** Re-running the deck's own `bubbleSort` on `[5,2,4,6,1,3]`:
  - $j=0$: $5>2$ → swap → `[2,5,4,6,1,3]` — arrow ✓
  - $j=1$: $5>4$ → swap → `[2,4,5,6,1,3]` — arrow ✓
  - $j=2$: $5>6$? **no swap** — arrow ✗ *(arrow drawn)*
  - $j=3$: $6>1$ → **swap** → `[2,4,5,1,6,3]` — **no arrow** ✗
  - $j=4$: $6>3$ → swap → `[2,4,5,1,3,6]` — arrow ✓

  So the true swap gaps are `{0,1,3,4}`, not `{0,1,2,4}`: one gap is falsely marked and one is missing. The rendered "result" row (`[2,4,5,1,3,6]`, 6 gold at index 5) is **correct**, which is what makes this insidious — the picture agrees with the answer while contradicting the mechanism in between. This matters more than usual because the deck closes by telling students "trace one pass by hand" (L1091–1092) and then puts the wrong pass in front of them.
- **Suggested fix:** `\foreach \i in {0,1,3,4}` (one-character-set change), or if the arrows are meant to mark *comparisons* rather than swaps, mark all of `{0,1,2,3,4}` and colour the non-swap one differently.

#### Issue 4.2: The binary-search range figure cannot be produced by the deck's own `bsearch`
- **Slide:** "Binary Search, Drawn: The Range Shrinks" (L252–284)
- **Severity:** **MAJOR**
- **Claim on slide:** row 1 "$0..7$: mid $3$", row 2 "$0..3$: mid $1$", row 3 "$2..3$: mid $2$", row 4 "found at $3$".
- **Problem:** Rows 2–4 are individually faithful to `bsearch` ($\text{mid}=(lo+hi)/2$: $(0+3)/2=1$, $(2+3)/2=2$) and row 3 → row 4 is a correct `lo = mid+1` step. **Row 1 → row 2 is not reachable**: probing `mid = 3` on $[0..7]$ and going *left* sets `hi = mid - 1 = 2`, so the live range becomes $[0..2]$ — three slots — whereas the figure draws a four-slot $[0..3]$. $[0..3]$ is only reachable under the `hi = mid` (candidate-keeping) convention, which is the *lower-bound* variant two frames earlier (L319–323), not `bsearch`. Under the figure's own reading the search can neither lose three slots going left nor keep the probe.
  A single number repairs it: with row 1 read as **mid 4** (the position the blue rule is drawn at), `hi = 3` gives exactly the drawn $[0..3]$; then $A[1]<key \Rightarrow [2..3]$ ✓, $A[2]<key \Rightarrow [3..3]$ ✓, found at 3 ✓, and the key is monotone ($A[4] > key$, $A[1] < key$, $A[2] < key$, $A[3] = key$). The alternative repair (label row 1 as "mid 4" and move rows 2–3's rules to $x=1$ and $x=2$) also works if the rules are meant to sit on the probed slot rather than at the split.
- **Suggested fix:** Change row 1's label to "$0..7$: mid $4$" and place the three blue rules at the probed slot's left edge consistently ($x=4,1,2$); the four rectangles, the sizes $8\to4\to2\to1$, and "found at 3" then match `bsearch` exactly.
- **Self-check note:** I first read the rules as off-by-one against the labels; that reading is wrong — as *split points* the rules are exactly right for every row. The defect is confined to the row 1 → row 2 transition, and only one of {row 1's mid number, row 2's rectangle width} can survive.

#### Issue 4.3: Selection sort's best-case swap count is 0 on the bill, $n-1$ in the code and everywhere else
- **Slide:** "Selection Sort: The Bill (and a Warning)" (L793–807) vs "The Three Comparison Sorts, at a Glance" (L608), "Selection Sort, Drawn" code (L732), "The Four Sorts, Compared" (L1020)
- **Severity:** **MAJOR** (blocking)
- **Claim on slide:** table row "best & $\Theta(n^2)$ & $0$ (already sorted)".
- **Problem:** The code on L727–734 calls `swap(&A[i], &A[m])` **once per iteration unconditionally**, so it performs exactly $n-1$ swap invocations on *every* input, including a sorted one (where $m = i$, so each is a self-swap: 3 wasted assignments). The deck says this three times — "exactly $n-1$ swaps, always" (L608), "the minimum number of \emph{writes} ($n-1$ swaps)" (L807), "exactly $n-1$ swaps" (L1020) — and then puts **0** in the best-case cell without the `if (m != i)` guard that would make 0 true. A student asked "how many swaps does selection sort do on sorted input?" gets two answers from the same deck.
- **Suggested fix:** Either print "best: $n-1$ swap *calls* ($0$ data movements if the self-swap is skipped)" or add the guard to the code — `if (m != i) swap(&A[i], &A[m]);` — and keep 0. Do not leave the count and the code disagreeing.

#### Issue 4.4: "The inner loop runs once" — it runs zero times
- **Slide:** "Insertion Sort, Drawn" (L688–690)
- **Severity:** MINOR
- **Claim on slide:** "When the prefix is already sorted, the inner loop runs \emph{once} — which is the whole point of an adaptive sort."
- **Problem:** With the prefix sorted, the `while (j >= 0 && A[j] > key)` test fails immediately: the body executes **0** times and exactly **1** comparison is made. "Runs once" understates the payoff and contradicts the deck's own best-case count of $n-1$ *comparisons* with 0 *shifts* (L705).
- **Suggested fix:** "…the inner loop's body runs **zero** times — a single comparison per key, which is the whole point of an adaptive sort."

#### Issue 4.5: The √n diagram puts the true→false boundary on the k = 5 tick
- **Slide:** "The Square-Root Search Space, Drawn" (L439–449)
- **Severity:** MINOR
- **Claim on slide:** green `[0,1.0]`, red `(1.0,5.4]`, boundary rule at `x=1.0`; axis is point-mapped at 0.2 cm per unit.
- **Problem:** Every number checks ($5\times0.2=1.0$, $27\times0.2=5.4$, $25\le27<36$, ticks 0/5/10/15/20/25/27 all land correctly), but because the axis maps the *value* $k$ to the point $0.2k$, the tick "5" **is** $x=1.0$ — the same x as the boundary rule and the start of the red band. The picture therefore paints $P(5)$ as false while the table immediately below prints $P(5) = \mathrm{T}$. The boundary lies between $k=5$ and $k=6$, i.e. at $x=1.1$.
- **Suggested fix:** Move the rule and the red band's left edge to $x=1.1$ (green `[0,1.1)`, red `[1.1,5.4]`), keeping the gold $\lfloor\sqrt{27}\rfloor$ label at $x=1.0$.

#### Issue 4.6: The final prediction asks about "the three 3s" in an array that has two
- **Slide:** "Before You Go: Predict" (L1127–1128)
- **Severity:** MINOR
- **Claim on slide:** "Sorting `[3, 1, 3, 2]` --- … what order do the **three** 3s/ties take?"
- **Problem:** `[3,1,3,2]` contains two 3s. The question also *asks for* the resulting tie order, and the answer key (L1134–1135) never gives it for this array — it only states which sorts are stable. The concrete answer is worth printing because it is the sharpest possible demonstration: selection sort returns `[1,2,3_b,3_a]`, i.e. it **does** reverse the two 3s here, while insertion and bubble return `[1,2,3_a,3_b]`.
- **Suggested fix:** "…what order do the **two** 3s take?" and add to the key: "insertion/bubble/counting → `[1,2,3,3]` with the original first 3 first; selection → `[1,2,3,3]` with them **swapped** (unstable *on this input*, not merely 'may')."

#### Issue 4.7: The LCP figure's "gold = shared prefix" convention is not realised
- **Slide:** "Longest Common Prefix, Drawn" (L518–537)
- **Severity:** MINOR
- **Claim on slide:** source comment "shared prefix `fl` highlighted gold"; in the drawing *every* letter cell of all three words is `fill=primary-gold!25`.
- **Problem:** The rendered figure (page 24) shows eleven identically tinted cells, so the fill carries no information; only the brace marks "fl". Anything that relies on reading the gold as "the prefix" reads as "all of every word is the prefix".
- **Suggested fix:** Fill only cells 0–1 gold and leave the rest `white` (or `light-bg`), matching the brace.

---

## Lens 5: Backward Logic Check
### Issues Found: 1

#### Issue 5.1: "Selection sort's one virtue is the minimum number of writes" is not supported by the code shown
- **Slide:** "Selection Sort: The Bill (and a Warning)" (L805–808), "The Four Sorts, Compared" (L1019–1020), Week 8 Summary (L1106–1107)
- **Severity:** MAJOR (same root cause as 4.3 — listed separately because it is the *conclusion* that loses its support)
- **Problem:** Reading backwards from "minimal writes → selection sort": the only defensive property the deck leans on in three places is the $n-1$-write claim, and the implementation on the facing slide writes 3 words per swap without the `m != i` guard, so on sorted input it performs $3(n-1)$ writes where insertion sort performs $n-1$. The recommendation is only true for the guarded version.
- **Suggested fix:** Same as 4.3 — add the guard, then the claim stands and the recommendation is safe.

**No circular arguments found.** The chain conclusion → justification → precondition reads cleanly: "binary search is Θ(log n) *once you own sorted data*" (L367–370) → "sorting is the price" (L579) → four sorts with costs → "state the workload, then choose" (L1022–1024). The integer-square-root and LCP applications each trace back to the stated monotone-predicate precondition, and the prediction slides' answers are all supported by the preceding slides.

---

## Cross-Lecture Consistency
### Issues Found: 4

#### Issue X1: This deck's "all three cases are $\Theta(n)$" contradicts Week 2
- **Severity:** MAJOR
- **Detail:** `02-algorithm-analysis.tex` L449 teaches "Linear search is $\Omega(1)$ in the best case" and L472 "Best case: 1 comparison". The Week 2 slide "Reading Notation Correctly" is explicitly about not doing what L158 of this deck does. This is the deck's only hard conflict with a prior week.

#### Issue X2: Knowledge base is stale on `in-place`, and on `stable`'s second confirmation
- **Severity:** MINOR (KB, not deck)
- **Detail:** KB L119 records "In-place / auxiliary space … **Week 9 (confirmed 09-efficient-sorting)**"; this deck introduces the term, defines it correctly (L618–620, L1067–1069) and uses it as one of the two vocabulary items of the week (handoff slide L77–78). KB L119 should be re-dated to "Week 8 (confirmed 08-searching-elementary-sorting) / Week 9 (confirmed)".

#### Issue X3: The forward pointer says Week 9 "shows counting sort", which Week 8 has just taught
- **Severity:** MINOR
- **Detail:** L892–894: "Week 9 asks whether any comparison sort can do better --- and shows counting sort, next, sidestepping comparisons entirely." Week 9 does not introduce counting sort; it reuses it as a radix pass ("a stable counting sort (Week 8)", `09-efficient-sorting.tex` L950, L1023). Suggested: "…and shows how radix sort reuses this week's counting sort to sidestep comparisons entirely."

#### Issue X4: Week 7's handoff promise is honoured verbatim
- **Severity:** (none — PASS)
- **Detail:** `07-linked-lists-doubly-applications.tex` L786–788 promises "Searching --- linear versus binary, and the elementary sorts that put data in the order binary search needs"; this deck quotes it exactly (L71–72) and delivers all four sorts the syllabus names (syllabus Week 8 row: "insertion, selection, bubble, counting sort and their analysis"). The expression-processor thread (symbol table → sorted table) is continued correctly from Weeks 6–7 and handed to Week 10's hash table (KB L175).

---

## Build / Deliverable Issues
### Issues Found: 1

#### BUILD-1: The compiled PDF renders 8 citations as `[?, ?]`
- **File:** `Slides/CS301/08-searching-elementary-sorting.pdf` (52 pages)
- **Severity:** **MAJOR** (blocking for teaching — three slide attributions are visually blank)
- **Evidence:** `pdftotext` finds `[?, ?]` in the definition block (p.7), the bsearch block (p.11), `Sedgewick` (p.13), `Knuth` (p.29), and all four sort-code blocks (pp.30, 33, 36, 40) — e.g. `Bubble sort with an early exit in C (Wirth Sec. 2.2.3, p. 50; Karumanchi Ch. 10, pp.504–546 PDF) [?, ?]`. The `.log` shows 14 "Citation … undefined" warnings on the final pass, while `.aux` now holds all five `\bibcite` entries and `.bbl` is complete — i.e. the PDF is exactly **one XeLaTeX pass stale**. Additionally: zero `Overfull` warnings, so no layout hazard is masked by this.
- **Fix:** run one more `xelatex -interaction=nonstopmode` in `Slides/CS301/` (the 3-pass rule in `CLAUDE.md` was not completed), then re-verify with `pdftotext … | grep '\[?\]'` → expect 0.

---

## Critical Recommendations (Priority Order)
1. **[CRITICAL]** Bubble-sort figure, L848: `{0,1,2,4}` → `{0,1,3,4}`. The arrows currently mark the one comparison that does *not* swap ($5$ vs $6$) and skip the one that does ($6$ vs $1$). The result row is right, so nothing else on the slide will reveal it.
2. **[MAJOR]** Insertion-sort bill, L712–713: delete "the only one of the three comparison sorts with a linear best case" — bubble's own bill (L877) and the comparison table (L1007) say otherwise; replace with the *reason* insertion wins (bubble needs a fully sorted array, insertion tolerates a few displaced keys).
3. **[MAJOR]** Counting-sort prose, L963–965: fix the slot mapping — value 0 owns no slot, value 1 owns slot 0, value 2 owns slots 1–2. As written it teaches a scatter that corrupts the sort.
4. **[MAJOR]** Selection-sort swaps, L799–800 vs L608/L807/L1020: make the count and the code agree — add `if (m != i)` to L732 and keep "0", or print "$n-1$ swap calls ($0$ movements if skipped)". Three "minimum writes" claims depend on this.
5. **[MAJOR]** Re-run XeLaTeX once so the PDF stops showing `[?, ?]` (BUILD-1).
6. **[MAJOR]** (a) Insertion invariant, L645: add "…and contains exactly the original elements of $A[0..i-1]$". (b) Linear search, L158: "all three are $\Theta(n)$" → worst/average $\Theta(n)$, best $\Theta(1)$.
7. **[MAJOR]** Binary-search range figure, L265: row 1's mid is 4 (or row 2 is 3 slots wide) — the $[0..7]$→$[0..3]$ transition cannot come out of `hi = mid - 1`.
8. **[MINOR]** L688–690 ("runs once" → zero shifts); L888–890 ("far more swaps" → 3× the writes); L1085 ("elementary sorts all $\Theta(n^2)$" → comparison sorts); L1127 ("three 3s" → two, and print the resulting tie orders); L483 (O(m) → O(m log m) or "incremental"); L490 (drop the Karumanchi Ch.15 page range); L121–122 (cite Wirth §1.9.1–1.9.2); L439–441 (rule at $x=1.1$); L518–537 (gold only on cells 0–1); L892–894 (Week 9 reuses, not introduces, counting sort); KB L119 (stamp `in-place` as Week 8).

---

## Positive Findings
1. **The failure-mode pedagogy is exactly right, and the trace is exact.** The deck refuses to let binary search be "the fast one" and instead builds two slides around the same six-element array to show a *silent* wrong answer on unsorted input (L217–219 for key 1, L343–346 for key 3). I re-derived both: mid 2 (value 9), discard 3..5, collapse to $\{0\}$, return $-1$ — correct to the index, and the second one even demonstrates the loss of a value sitting in the discarded *right* half before the range collapses left. This matches the KB's standing anti-pattern entry (KB L195) and closes it properly.
2. **All four C implementations are faithful, and their cost claims are actually derivable from them.** `bsearch` uses the overflow-safe midpoint with a correct reason (LLP64 noted, L424–427); `selectionSort`'s comparison count $n(n-1)/2$ and `insertionSort`'s $\sum_{i=1}^{n-1} i$ both fall straight out of the loops as written (I recomputed both sums); and `countingSort` is the genuine stable variant — reverse scatter, `out[--count[A[i]]]`, both allocations freed — hand-run on `[4,2,2,5,3,3,1]` giving `[1,2,2,3,3,4,5]`. The tally and prefix rows on L947–953 are both numerically correct, which is why Issue 2.5 is a prose slip rather than a broken derivation.
3. **Page-grounded citation discipline holds under audit.** Five Wirth page numbers, two Karumanchi chapter page-ranges, and two Sedgewick pages all match their built `index.md` entries exactly, in the correct (printed vs PDF) numbering, with Knuth correctly moved to Vol. 3 per the KB's explicit warning and Horowitz & Sahni honestly kept chapter-level because no PDF exists. Only one citation (Issue 3.1) does not survive the check.

---

## META: Applicability of the Updated Criteria to This Topic

Two of the updated Lens-1/Lens-4 checks are **inapplicable** to this deck and I am stating that explicitly rather than manufacturing findings:

1. **Concurrency lock-order check (Lens 4, "for concurrent code, write down each process's acquisition order")** — **INAPPLICABLE.** This deck contains no processes, threads, locks, monitors, condition variables, or shared state. Every line of code is single-threaded C operating on one array (`lsearch`, `bsearch`, `lowerBound`, `isqrt`, `lcp2`, `insertionSort`, `selectionSort`, `bubbleSort`, `countingSort`). There is no acquisition order to enumerate and no deadlock to find. Nothing in the CS301 arc through Week 8 introduces concurrency (the KB's Weeks 1–12 topic list is single-threaded throughout), so this check will stay inapplicable for this course unless a future lecture adds a concurrent structure. The `if`-vs-`while` monitor sub-check is inapplicable for the same reason.
2. **Hardware/RTL timing checks (Lens 1's "timing/mutual-exclusion assumptions", Lens 2's "RTL/microoperation traces", "no two non-orthogonal transfers sharing a bus in one cycle")** — **INAPPLICABLE.** These are CS401 (computer organisation) lenses; this deck has no datapath, control-signal, or register-transfer content.
3. **Master Theorem / recurrence-case check** — *partially* applicable and applied: the deck contains exactly one recurrence, $T(n)=T(\lceil n/2\rceil)+1$ with $T(1)=1$ (L291), which is verified by unrolling rather than by the Master Theorem (no $a$, $b$ form). No misapplied case exists to find.
4. **Resource-index figure check (Lens 4, `fork[i]`/`P_i`)** — **applicable in spirit and applied in full**, translated to this domain's indexing units: array indices, adjacent-pair indices, and slot ranges. That is what produced Issue 4.1 (gap set `{0,1,2,4}` vs `{0,1,3,4}`), Issue 4.2 (live range `[0..3]` vs `[0..2]`), and Issue 2.5 (slot 0 attributed to value 0 instead of value 1). This is the check that earned its keep on this deck: three of the five blocking/major findings came from it, and all three were invisible to prose reading — the bubble arrows and the counting prefix row both sit next to *correct* numbers.

**Method note.** Every numeric claim was recomputed rather than read: the four sorting traces were re-run against the exact C on the slides (not against "what bubble sort does"), all six TikZ figures were checked coordinate-by-coordinate against their labels, and the two controversial figures (pages 12, 37) plus three others (21, 34, 41) were rendered to PNG and inspected visually to confirm the PDF matches the source. One finding was withdrawn after self-check: I initially read the binary-search figure's blue rules as off-by-one against their mid labels; re-deriving showed the rules are correct as *split points* and the real defect is confined to the single row-1→row-2 transition (Issue 4.2). That correction is recorded in the issue itself.
