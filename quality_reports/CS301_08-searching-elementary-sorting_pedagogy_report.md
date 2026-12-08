# Pedagogical Review: Slides/CS301/08-searching-elementary-sorting.tex
**Date:** 2026-12-07
**Reviewer:** pedagogy-reviewer agent
**Deck:** `Order Is a Superpower` — Week 8, Searching & the Elementary Sorts (51 frames, 52 PDF pages; compiled PDF read at 150 dpi, all 52 pages rasterised)
**KB read:** `.claude/rules/knowledge-base-CS301.md` (227 lines, mtime 2026-12-07 23:15 — **including** the `## Visual Grammar` section; see "KB version note" below)
**Also read:** `.claude/rules/no-pause-beamer.md`, `.claude/rules/knowledge-base-template.md` §12 (the presentation floor that CS301 §12 defers to)

## Summary
- **Content patterns followed:** 10/13 (Patterns 1, 2, 3, 4, 6, 7, 9, 10, 11, 13)
- **Patterns violated:** 0/13
- **Patterns partially applied:** 2/13 (Patterns 8, 12)
- **Patterns not applicable:** 1/13 (Pattern 5 — overlays banned repo-wide; substitute present)
- **Deck-level checks:** mechanism→figure **Partially** · claim titles **Partially** · predict→reveal **Violated (4 frames)** · one running instance **Partially** · prose density **Partially (fails the "densest frames are never paragraphs" test in the closing act)**
- **Deck-level assessment:** This is the strongest pedagogy of the CS301 decks reviewed so far — motivation genuinely precedes formalism, every mechanism gets a figure, every definition gets a worked trace, the sort bills are cases-plus-examples rather than Big-O slogans, and it explicitly pays off a KB anti-pattern ("teach binary search before the sorted precondition" → precondition stated as a contract *and* a failure trace shown). Its weakness is concentrated and mechanical, not structural: **four prediction frames that print their own answers**, five figures with a specific accuracy defect, and a closing act that abandons figures for prose. Nothing here needs re-teaching; all of it is fixable frame-by-frame.

---

## Pattern-by-Pattern Assessment

### Pattern 1: Motivation Before Formalism
- **Status:** Followed (exemplary)
- **Evidence:** p.4 `The Calculator Looks Up an Identifier` (tex 86–103) carries the whole "why" as a number: a 2,000-identifier table costs up to 2,000 comparisons per token by list walk, ~11 by binary search, "roughly 180× fewer". Only then (p.7, tex 121–129) does the formal `search(A, n, key)` contract appear. Act 3 repeats the move: p.28 `Why Sort at All?` (tex 577–596) prices the sort before any sort is defined, and frames the four algorithms as answers to "what is the cheapest way, given *this* input?" rather than a list to memorise.
- **Recommendation:** None. This is the pattern's best instance in the course so far — the motivation is a *quantity*, not a gesture.
- **Severity:** —

### Pattern 2: Incremental Notation
- **Status:** Followed
- **Evidence:** p.3 `Handoff: What Week 7 Left Open` (tex 76–78) explicitly pre-declares today's new symbols — the bounds `lo`, `hi`, `mid`; the properties `stable` / `in-place`; `T(n)` for the four sorts — and each then appears only where it is needed. Only three index symbols arrive together, and each is defined on screen at first use in the code listing (p.11, tex 232: `int lo = 0, hi = n - 1; // current [lo, hi], inclusive`). Complexity notation is reused from Week 2, never re-taught.
- **Recommendation:** None. (KB maintenance note under "KB Gaps" — `lo`/`hi`/`mid` are new this week but absent from the Symbol Reference.)
- **Severity:** —

### Pattern 3: Worked Example After Every Definition
- **Status:** Followed
- **Evidence:** Definition (p.7) → inline example in the same frame (`[7,3,9,1,5,8]` vs `[1,3,5,7,8,9]`); precondition (p.10) → failure trace in the same frame; `stable`/`in-place` (p.47) → the `[(A,2),(B,1),(C,2)]` exampleblock; each sort's code frame names the trace that follows ("traced on the next slide", tex 648–649). No two consecutive definition frames.
- **Recommendation:** None.
- **Severity:** —

### Pattern 4: Progressive Complexity
- **Status:** Followed
- **Evidence:** Contract → linear (upper bound, then trace, then bill) → precondition failure → binary (code, trace, recurrence, variants) → cost comparison → *predicate* generalisation (√n) → string predicate (LCP) → the four sorts (O(n²) family first, non-comparison sort last) → stability as the deciding vocabulary. Counting sort is correctly last in Act 3, after all three comparison sorts have "hit the same Θ(n²) wall" (p.38 muted note), so it arrives as an escape rather than an oddity.
- **Recommendation:** None.
- **Severity:** —

### Pattern 5: Fragment Reveals for Problem → Solution
- **Status:** Not applicable — repo rule
- **Evidence:** `.claude/rules/no-pause-beamer.md` bans `\pause`/`\onslide`/`\only`/`\uncover` outright and directs authors to "use multiple slides for progressive builds … and standout slides for pacing". This deck therefore has no overlays; the pattern's *function* is covered by four `\transitionslide` beats (tex 105, 377, 568, 1044) and by the code → "Drawn" → "The Bill" triplet used for every algorithm.
- **Recommendation:** Do not ask for `\pause`. See the PREDICT→REVEAL check below for the one place where a multi-slide build is genuinely owed.
- **Severity:** —

### Pattern 6: Standout Slides at Conceptual Pivots
- **Status:** Followed
- **Evidence:** Four `\transitionslide` beats land exactly on the pivots and each states the pivot as a claim: "Every lookup so far has been a walk. Today: what does order buy?" (p.5) · "Order halves the search. But binary search is not only for arrays of data." (p.17) · "Two answers found by halving. Now: how do we create the order they need?" (p.26) · "Four sorts, one job. Now the vocabulary that decides between them." (p.45). Four `\sectiondivider` frames follow each.
- **Recommendation:** None.
- **Severity:** —

### Pattern 7: Two-Slide Strategy for Dense Theorems
- **Status:** Followed (no candidate arises; one near-miss)
- **Evidence:** The deck has no theorem frame requiring a split — the recurrence on p.13 (tex 286–310) is a recurrence plus an unrolling sentence, not a jammed theorem. It is nevertheless the frame closest to the red flag: statement, recurrence, unrolling, a 5-column table, and a Sourced note all on one page. It survives because the animation of the argument is only two bullets.
- **Recommendation:** If p.13 is edited at all, prefer adding the missing growth-rate *figure* (see MECHANISM→FIGURE) over splitting the frame.
- **Severity:** Low

### Pattern 8: Semantic Color Usage
- **Status:** Partially Applied
- **Evidence (good):** `\good`/`\bad` are used for verdicts throughout and always on the right side ("best: the first element matches", "Not stable: selection", p.47). Gold = the element under discussion (sorted prefix on p.31, current minimum on p.34, the tally/prefix rows on p.41); green = finalised/found (p.12 "found at 3", p.34 finalised smallest); red = the failure avoided (p.9 `≠ key`, p.48 "Three Classic Mistakes"). Rendered p.31 confirms the gold prefix reads instantly as "these are sorted".
- **Evidence (defects):**
  1. **p.24 `Longest Common Prefix, Drawn` (tex 518–533): the gold fill is decoration, not meaning.** Every letter cell of all three strings is filled `primary-gold!25`, so the fill distinguishes nothing — the shared prefix "fl" is claimed by the caption and marked only by a small brace under the third row. Compare p.31/p.34/p.41, where the same colour does real work. This is precisely the §12 rule "colour carries meaning, never decoration".
  2. **p.12 binary trace:** the `mid` rule is drawn `primary-blue` while §12 fixes blue = "the structure itself" and gold = "the operation being taught on this slide". The rule *is* the operation; the rects should be blue and the rule gold.
  3. **p.37 bubble trace:** the swap arrows are `negative` (red) `<->` pairs. §12 fixes arrow semantics to three: solid = flow, gold = step under discussion, dashed neutral = blocked/counterfactual. A red double-headed arrow is a fourth, undefined meaning.
- **Recommendation:** Recolour p.24 so only the shared "fl" cells are gold and the remaining characters are plain (the brace already does the pointing); swap blue↔gold on p.12; restyle p.37's arrows as `cs-flow` gold (they mark the step under discussion) or keep red but make them single-headed and add the legend line already present on p.41.
- **Severity:** Medium (p.24) / Low (p.12, p.37)

### Pattern 9: Box Hierarchy
- **Status:** Followed (one minor mismatch)
- **Evidence:** `block` = definitions, contracts, code listings; `alertblock` = "this is a precondition that will bite you" (p.10 `Precondition`, tex 210–215; p.19 `binary search on a monotone predicate`, tex 399–403); `exampleblock` = plans, worked examples, revision advice, next-week trailers. The hierarchy is consistent and the alertblocks are reserved for genuinely dangerous content. Attribution is present on every quoted/derived box ("Karumanchi Ch. 11, pp.547–589 PDF", "Sedgewick …, p. 187").
- **Minor:** the four question frames put the question in a `block` (a definition-style box). No "question" box exists in the repo's Beamer vocabulary, so this is a constraint, not a fault — but `exampleblock` would at least signal "this one is yours to work".
- **Recommendation:** Optional: p.15, p.25, p.44, p.50 → `exampleblock`.
- **Severity:** Low

### Pattern 10: Box Fatigue (Per-Slide)
- **Status:** Followed
- **Evidence:** Inspected all 51 frames: **no frame carries more than one coloured box.** Frames with a box always pair it with bullets, a figure, or a code listing — never with another box. Transitional remarks are correctly demoted to plain `\muted{}` (p.4 footer note, p.13 sourcing note, p.29 reference line, p.50 answers) rather than boxed.
- **Recommendation:** None.
- **Severity:** —

### Pattern 11: Socratic Embedding
- **Status:** Followed
- **Evidence:** Four question moments, deck-wide: p.15 `Check Your Prediction: The Unsorted Array`, p.25 `Check Your Prediction: Prefix Length`, p.44 `Check Your Prediction: Which Sort?`, p.50 `Before You Go: Predict` (three questions). Well above the 2–3 target, and each question is about a *decision* (which sort, what a broken precondition does) rather than a definition recall.
- **Recommendation:** None for this pattern. Their *answer visibility* is a different check's business — see PREDICT→REVEAL. Not double-counted here.
- **Severity:** —

### Pattern 12: Visual-First for Complex Concepts
- **Status:** Partially Applied (by design, and I would not change it)
- **Evidence:** Every mechanism is introduced code-first, figure-second: linear search p.8 → p.9; binary search p.11 → p.12; √n p.20 → p.21; LCP p.23 → p.24; insertion p.30 → p.31; selection p.33 → p.34; bubble p.36 → p.37; counting p.40 → p.41. The pattern's red flag is "notation before the visualization has been shown"; here what precedes the figure is executable C, which for an `intro`-difficulty C course is itself the concrete artifact, and the figure's job is to make the *trace* of that listing visible. The order is consistent, deliberate, and the figures read as re-explanations rather than as decoration. A literal reading of the pattern would ask for eight reorderings that would each weaken the deck.
- **Recommendation:** None. Flagged only so the pattern's application is on record as a considered deviation, not an oversight.
- **Severity:** Low (informational)

### Pattern 13: Two-Column Definition Comparisons
- **Status:** Followed
- **Evidence:** The comparisons that *are* the pedagogical point are presented side by side: p.16 `Search Cost, Side by Side` (linear vs binary across precondition/best/worst/space), p.29 `The Three Comparison Sorts, at a Glance` (idea vs signature), p.43 `The Four Sorts, Compared` (best/worst/space/stable/in-place in one grid), p.47 stable vs in-place in one frame. The three sort "Bills" are consecutive rather than side-by-side, but p.43 exists precisely to do that job, so the consecutive order is a build-then-summarise rhythm, not a missed comparison.
- **Recommendation:** None. (The identical-skeleton Bills are a *retitling* matter and are reported once, under CLAIM TITLES, per the ownership rule.)
- **Severity:** —

---

## Deck-Level Analysis

### Narrative Arc
Coherent, and unusually well-braced at both ends. Act 0 pays the Week 7 handoff *verbatim* — Week 7's closing promise ("Searching — linear versus binary, and the elementary sorts that put data in the order binary search needs") is quoted on p.3 and is genuinely what this deck delivers. The arc then runs deficiency → contract → mechanism → cost → generalisation → the price of the precondition → how to pay that price → how to choose among the ways to pay it.

The one arc gap is the **closing loop**. The deck opens by asserting that order turns an O(n) scan into an O(log n) probe "roughly 180× fewer" (p.4) and closes with a Summary that restates the contract and the four sorts but never returns to that 180× number, to the 2,000-identifier table, or to the two questions posed on p.4 ("how much does sorted order speed up search, and how do we get data sorted without paying more than we save?"). The final two frames are the weakest in the deck — a prose Summary and a prose prediction frame — so the lecture ends on recall, not on the opening claim. The `Before You Go: Predict` Q1 ("1,000 elements: how many comparisons, and how many would linear search need?") is the right instinct but arrives after the Summary rather than as the closing beat.

### Pacing
Content-frame runs between dividers: **11 / 8 / 16 / 4**.

- Act 1 (11 frames) alternates correctly — dense/reasoning/code/figure in a 2–1 rhythm; never three theory frames without a visual.
- Act 2 (8) is the cleanest: each application is motivation → code → figure.
- Act 3 (16) is long but internally rhythmic: code → Drawn → Bill, three times, then counting's four frames. Its problem is length, not sequencing.
- Act 4 (4) is the only flat stretch: four consecutive prose frames.

Reported once, as PROSE DENSITY below, per the no-double-count rule — the fix for both readings is the same single edit.

### Visual Rhythm
- **Section dividers appear at gaps of 11, 8, 16, 4 frames** — outside the 5–8 guideline at both ends. The 16-frame Act 3 gap is the practical problem: there is a real pivot inside it (p.39 `Counting Sort: Sort Without Comparing`, where the deck stops comparing keys altogether) that carries no `\transitionslide`. Recommendation: insert one transition before p.39 and let Act 3 become 11 + 5.
- **Balance of visual vs text:** 8 TikZ figures + 9 tables across 51 frames is healthy for an `intro` deck; 31 of 51 frames carry a visual element (figure, table, or code listing). The imbalance is wholly in Act 4 (0 figures in 4 frames) and in the four question frames, which are prose-only by construction.
- **Grid consistency:** the sorting traces all use the same 6-cell, 1.0 cm pitch — [5,2,4,6,1,3] appears identically on p.31, p.34 and p.37, so the three figures are directly comparable frame to frame. That is a real strength (and worth preserving through any redraw).

### Notation Consistency
- Satisfies the KB registry on the points that are mechanically checkable: 0-based indexing with `A[0..n-1]` (tex 211), `A[i]` in math / `\texttt{A[i]}` in prose (tex 124–128 vs 143), `\log` as an operator, `T(n)` reserved for the exact cost function and asymptotic classes only inside `O/Ω/Θ` (tex 288–293).
- **Complexity claims are paired with case**, per the KB anti-pattern: "Θ(log n) worst and average case, and O(1) best case" (tex 293–294), "all Θ(n²) worst case" (tex 1085), "search is O(n) worst case" as the deficiency claim (tex 75). No bare "binary search is O(log n)" anywhere.
- **Two cross-frame inconsistencies:**
  1. **The LCP query cost is stated twice, differently, and the second is worse than the first.** p.22 says "answer each prefix query in *O(m)* using first and last" (tex 484); p.23 then says `prefixEq` costs O(L) and "trying O(log m) lengths makes the query *O(m log m)* — or O(m) if each check is incremental" (tex 506–508). Both can be true only of different routines, and as written the deck's chosen routine (binary search on the length) is *more expensive* than the O(m) single scan of first vs last that p.22 just motivated. See Student Concerns.
  2. **Half-open vs inclusive range convention inside one figure.** The source comment on p.12 (tex 254) says the range is `[0,8)` while every on-slide label says `0..7` with `mid 3` — correct for the inclusive `lo + (hi-lo)/2` code on p.11, but the figure's own source comment disagrees with it. Student-invisible today; a trap for the next editor.
- The `n` in "for an array of n integers" is consistently the element count, as the KB requires; `m` for string length and `k` for the key range are stated where introduced (tex 482, 922).

### Student Concerns
A student with Weeks 1–7 would follow this. Four objections are foreseeable, three of which the deck answers:

1. **"Why binary-search the prefix *length* when comparing first and last directly is already O(m)?"** (p.22 vs p.23). **Not answered, and the deck's own numbers make it self-undermining.** The honest framing is that √n needs the predicate trick because the answer space is huge, while the LCP case *does not* — the LCP example is really "sortedness collapses an n-way comparison to a 2-way one" (fact 1 on p.22, which is correct and does the work), with the binary search on length being a redundant second use. Either state that ordering plainly, or drop the length-binary-search and keep the sorted-set fact as the point.
2. **"The symbol table is insert-heavy — doesn't keeping it sorted cost more than it saves?"** The deck gets close ("it must be maintained after every insertion", tex 369–370; "if the identifier table is sorted once and read many times, that price is amortized away", tex 579–580) but a compiler inserts constantly, so the caveat is doing a lot of quiet work. One forward sentence — "for an insert-heavy table the real fix is Week 11's balanced BST or Week 10's hash table, where lookup is logarithmic or constant *and* insertion stays cheap" — would close it and pay off the course thread instead of undermining it.
3. **"Does counting sort belong with the elementary sorts?"** Answered at p.28 and p.38 ("the Θ(n log n) comparison lower bound of Week 9 does not apply to it") — good, explicit, and correctly deferred.
4. **"Is binary search's Θ(log n) really the comparison to make, given sorting precedes it?"** Answered at p.16 ("once you own sorted data … the rest of this deck is about that cost") — the frame explicitly refuses the cheat, which is the right instinct.

---

## Deck-Level Checks

### MECHANISM → FIGURE — **Partially applied**
Coverage is complete: **every mechanism has a visual.** Eight TikZ figures, one per mechanism class — linear scan (p.9), binary halving (p.12), predicate boundary (p.21), prefix (p.24), and one trace per sort (p.31, p.34, p.37, p.41) — plus nine tables that do real work. Nothing in this deck is taught by prose alone. That is a substantial improvement over a deck that would have described the swap in words.

Against the KB's `§12 Visual Grammar` (which now exists — see KB version note), the verdicts are:

| Concept class | Approved figure | This deck | Verdict |
|---|---|---|---|
| Search trace | "array with low/high/mid markers redrawn per step" | p.12: rows of gold range-rects, **no array values, no lo/hi markers**, one blue rule per row | **Diverges** on two of three requirements |
| Sorting trace | "one array row per pass, moved elements highlighted, comparison counts in the margin" | p.31/34/37: one row per pass ✓, moved elements highlighted ✓, **no comparison counts** | **Diverges** on the count annotation |
| Growth-rate comparison | "curves on shared axes with the crossover marked"; "do not use: a table of Big-O values as the only visual" | p.13: a 5-column `n` vs `≈log₂ n` table, no curve, no crossover, no linear-search column | **Diverges** — this is the KB's named anti-figure |

Specific figure defects (all verified against the render, not the source):

1. **p.12 — `mid` lands on a cell boundary, so the student cannot tell which cell is probed.** Row 1 is labelled "0..7: mid 3" but the blue rule is drawn at x = 4, i.e. exactly between cell 3 and cell 4; row 2 says "mid 1" with the rule at x = 2; row 3 says "mid 2" with the rule at x = 3. The offset is +0.5 cells in every row. Because the final row *does* highlight a whole cell ("found at 3"), the two conventions on one figure contradict each other. Compounding this, the figure never shows an array or a key, so it illustrates "halving" rather than binary search: a student cannot verify that `A[3]` was compared to anything.
2. **p.24 — the colour carries no information** (see Pattern 8), and the figure asserts the sorted-set fact in a blue caption rather than drawing the comparison it claims: "LCP of all = LCP(first, last)" is *stated*, and only three strings sitting in rows show it. The mechanism has a figure in name; the argument is in the caption.
3. **p.37 — the swap marks annotate the wrong pairs.** Arrows are drawn at `\i in {0,1,2,4}`, i.e. between cells (0,1), (1,2), (2,3), (4,5). The actual first pass over `[5,2,4,6,1,3]` swaps (0,1), (1,2), **(3,4)**, (4,5) — so the mark between 5 and 6 flags a comparison that does *not* swap, and the 6↔1 swap that does the work is unmarked. The result row `[2,4,5,1,3,6]` is correct, so the reader sees an output that is right and a picture that does not produce it.
4. **p.37 — the arrow glyphs are unreadable.** They are drawn 0.45→0.55 on x, a 0.1 cm double-headed arrow at `thick`; at 150 dpi they render as small red "×" glyphs. Whatever their position, they cannot currently be read as arrows.
5. **p.41 — a narrative error the figure exposes.** The tally row shows value 0 occurring **zero** times, yet the prose reads "The prefix row says the 1st slot belongs to value 0, the slots 1–2 to value 2". With `count[0] = 0` there is no slot for value 0. (The figure itself is correct: tally `0,1,2,2,1,1` → prefix `0,1,3,5,6,7`, total = n = 7. Only the sentence is wrong.)
6. **p.31 — the insertion trace stops at 3 of 5 passes** (rows shown: start, insert 2, insert 4; inserts of 6, 1, 3 never appear), so "one array row per pass" is not met and the student never sees the interesting insert of 1 that shifts four elements.
7. **§12 legibility floor breached in all 8 figures.** `knowledge-base-template.md` §12 rule 2: "`\tiny` and `\scriptsize` are banned in a frame; use `\footnotesize`". This deck sets `every node/.style={font=\scriptsize}` on **8 of 8** `tikzpicture`s and uses `\tiny` **16 times**. Precedent exists in the course (`03` 3×`\scriptsize`, `05` 4× + 3×`\tiny`, `07` 7× + 4×`\tiny`), so this is course-wide floor debt of which Week 8 is the heaviest instance — not a defect unique to this deck, and not something to fix in isolation.

**What is not flagged, deliberately:** `Counting Sort: The Bill`, `Insertion/Selection/Bubble Sort: The Bill`, `Search Cost, Side by Side`, `The Four Sorts, Compared` and `The Three Comparison Sorts, at a Glance` are cost decompositions and comparisons, not mechanisms; none requires a figure. The 2×6 tally/prefix grid on p.41 **is** the mechanism — a table by nature — and counts as the figure. The √n figure (p.21) is excellent: green true-region, red false-region, boundary at 5, and a table that confirms `25 ≤ 27 < 36`. Do not touch it.

### CLAIM TITLES — **Partially applied**
Of 40 content titles, **9 state a claim** and they are the ones that matter: `Linear Search: Scan Until You Find It` · `The Sorted Precondition — and What Its Absence Costs` · `Binary Search: Halve the Range` · `Why Binary Search Is O(log n)` · `Insertion Sort: Grow a Sorted Prefix` · `Selection Sort: Repeatedly Pick the Minimum` · `Bubble Sort: Swap Neighbours, Bubble the Max Up` · `Counting Sort: Sort Without Comparing` · `Counting Sort, Drawn: From Tallies to Positions`. The rest are genre+topic, but two genre conventions are load-bearing and should **not** be "fixed":

- **`X, Drawn`** (7 frames) is a promise to the class ("what you were reading as code is now a picture") and is a consistent house rhythm.
- **`X: The Bill`** (4 frames) is a claim in itself — the deck's whole thesis is that each algorithm must be priced honestly.

Reading the titles in order gives a good outline but not the argument: a reader would not learn from the title list that *sorted order is a precondition that fails silently*, which is the deck's single sharpest idea. Four frames have a specific, available claim in them:

| Frame | Current title | Claim it could carry |
|---|---|---|
| p.15 | `Check Your Prediction: The Unsorted Array` | `Unsorted input returns −1, not an error` |
| p.25 | `Check Your Prediction: Prefix Length` | `The boundary sits at L = 3, and only the boundary matters` |
| p.44 | `Check Your Prediction: Which Sort?` | `Nearly-sorted input and tiny key ranges want different sorts` |
| p.50 | `Before You Go: Predict` | `Order is worth a hundredfold, and you can now say why` |

**Ownership (per the criterion):** the three `{Sort}: The Bill` frames have identical skeletons and three different verdicts, so the retitle belongs to this check and is reported here **once** — e.g. `Insertion Sort: you pay only for disorder`, `Selection Sort: the scan does not care what you give it`, `Bubble Sort: the flag is what buys the sorted case`. It is **not** reported again as a Pattern 13 or box-fatigue defect.

- **Severity:** Medium (it is the cheapest available improvement to the deck's read-through.)

### PREDICT → REVEAL — **Violated (4 frames / 4 opportunities, 0 genuine predictions)**
Structural test applied to every frame that asks for a prediction:

| Frame | Predicts? | Answer printed on the same frame? |
|---|---|---|
| p.15 `Check Your Prediction: The Unsorted Array` | yes — "What does it return? A / B / C" | **yes** — all three explanations *and* a verdict line "Correct: B." |
| p.25 `Check Your Prediction: Prefix Length` | yes — "For which L is it first false?" | **yes** — "Correct: C." |
| p.44 `Check Your Prediction: Which Sort?` | yes — "Which sort fits each best?" | **yes** — both answers named in bold in the list below |
| p.50 `Before You Go: Predict` | yes — three questions | **yes** — a muted block giving all three answers |

Renaming does not satisfy the criterion, and this deck is the exact case the clause was written for: three frames are *called* "Check Your Prediction" and all three print "Correct: X." before the student has committed. As the criterion also says, these are **legitimate worked examples** that happen to be labelled as predictions — they are not wrong content, they are miscategorised content. **Consequence: this deck teaches no prediction at all, and should not be credited with four prediction moments.**

Implementation is available and cheap, because overlays are banned and multi-slide is the sanctioned alternative: split each into `(question frame)` → `(answer frame)`, keeping the existing bullet-by-bullet explanations as the answer frame's body. That is 4 frames → 8, an Act-1, Act-2 and Act-3 gain of one frame each plus one at the close. For p.50 the fix is even cheaper and better: the frame's own instruction is "Answer from the algorithms, then **check in the lab**" — delete the three-line muted answer block and put those answers in the Week 8 lab sheet. Deferred answers are exactly what that frame promised.

- **Numbering:** no defect. No frame numbers its checks ("Socratic Check 5" pattern absent), so there is no deck-local numbering inconsistency.
- **Severity:** High — this is the deck's only outright violated check, and it is also the one that most changes what the student does during the lecture.

### ONE RUNNING INSTANCE — **Partially applied**
The course's running artifact is the calculator, and the deck is on-thread **narratively** at five frames:

- p.4 — the opening deficiency: a 2,000-identifier table answered by an O(n) list walk, 180× fewer with binary search. This is a genuinely good instance: concrete, quantified, and it *is* the week's question.
- p.3 — the handoff names the symbol table as "a list since Week 6".
- p.28 — "The calculator's symbol table, its autocomplete set, and its report of repeated declarations all begin with a sort."
- p.22 — autocomplete motivation for the LCP application.
- p.39 — "Counting the frequency of each byte or token class, and bucketing identifiers by length".

**The defect is that no figure ever uses it.** The first mechanism figure in the deck (p.9, `Linear Search, Drawn`) draws `[7, 3, 9, 1, 5, 8]` — six unrelated integers — not the 2,000-identifier table the opening frame just made the student care about. The criterion is explicit that "the opening scenario is the one the first mechanism figure uses"; here the opening scenario is abandoned at the first figure and thereafter survives only as an aside. A student leaves knowing that sorted order helps *some array* and that a calculator has a symbol table, but never sees the two in one picture.

**Correctly exempted, not flagged:**
- `n = 27` for √n (p.21) and `{"flight","flow","flower"}` for LCP (p.24) — two applications, each with its own canonical instance; the "two applications" act is *built* from two instances.
- `[4,2,2,5,3,3,1]` for counting sort — the trace needs repeated small keys, which `[5,2,4,6,1,3]` does not have. Canonical-instance exemption applies.
- `[5,2,4,6,1,3]` shared across insertion, selection and bubble (p.31, 34, 37) — **strength**: same input, three mechanisms, directly comparable. Explicitly preserve this if any figure is redrawn.

**Recommendation:** redraw p.9 as the symbol-table lookup it already describes in prose — five or six identifier names, one probe arrow walking the list, and the count "5 of 2,000" — and let the 180× number on p.4 be the thing the figure proves. That single change closes the check and costs one figure.
- **Severity:** Medium

### PROSE DENSITY — **Partially applied (the reliable signal fails in one region)**
Judged from the 150 dpi render, not from word counts.

For 47 of 51 frames the criterion's reliable signal holds: **the densest frames are code, tables or derivations.** The C listings (p.8, 11, 14, 20, 23, 30, 33, 36, 40) are dense in the right way; the Bills (p.32, 35, 38, 42) are 3–4 row tables; p.13 is a recurrence plus a 5-column table; p.29's three-column table reads cleanly. No frame in Acts 0–3 is a paragraph with nothing to look at, and no numeric threshold was applied.

**The exception is the closing act.** Four consecutive frames carry no visual element, and two of them are the densest prose in the deck:

- **p.48 `Three Classic Mistakes` — the densest frame in the deck by render:** three long bold-lead bullets (each 2–3 lines of running prose) plus an `exampleblock` of three more lines. Nothing to look at. → **Name the replacement:** a 3-row `mistake | what it looks like on screen | what to write instead` table; the middle column can reuse the failure trace already drawn on p.10 (binary search "returns −1 with the 1 still at index 3"), which turns the deck's best earlier figure into the closing argument.
- **p.49 `Week 8 Summary`** — four prose bullets, each restating a table that already exists. → **Name the replacement:** the frame is already drawn, at p.43 (`The Four Sorts, Compared`); make the summary that grid with a `stable`/`in-place` column and add one gold annotation naming the workload each row wins. Saves a wall of text and re-shows the table the exam will ask about.
- **p.47, p.50** — prose-plus-box, acceptable but part of the same flat stretch. p.50's muted answer block (5 lines) is the second-densest prose on screen and is being deleted anyway under PREDICT→REVEAL, which fixes both problems with one edit.
- **p.15, p.25, p.44** — question frames whose explanation list runs 3 numbered items plus a muted verdict line. Legitimate as answer frames (see PREDICT→REVEAL), but they are the reason Acts 1–3 are not *entirely* free of paragraph frames.

- **Severity:** Medium, and **not** double-counted as a pacing defect (the Act-4 flat stretch is the same observation; it is reported only here).

---

## KB Gaps and KB↔Deck Divergences
*(reported as KB issues, not as deck defects, per the brief — but note the brief's premise changed mid-review, see KB version note)*

1. **No Symbol Reference entries for `lo`, `hi`, `mid`, or "monotone predicate".** The deck announces `lo/hi/mid` as new symbols on p.3 and introduces "binary search on a monotone predicate" as a named technique with its own alertblock (p.19, tex 399–403) that Weeks 9–12 could reuse. Neither is registered. The Symbol Reference does already log `Stable sort … Week 8 (confirmed 08-searching-elementary-sorting)` and `in-place`, so this deck was half-registered.
2. **§12's "growth-rate comparison" row says "First used: Weeks 2, 9" — Week 8 uses that concept class** (p.13's `n` vs `log₂ n` table, and p.16's side-by-side). Row is stale by one lecture.
3. **§12's "Search trace" row and this deck's figure disagree about what a search trace is.** Row: "array with low/high/mid markers redrawn per step". Deck: rows of range bars, no values, no lo/hi. One of the two must move — either the row's wording ("one row per narrowing, with the probed index marked inside its cell") or the figure. Flagging the divergence rather than assuming the deck is wrong; the row is also the only place in §12 where a *three-marker* requirement is stated for a figure that has to fit 16:9.
4. **§12's "Sorting trace" row requires "comparison counts in the margin", which no deck in the course draws.** Either the floor is aspirational and should say so, or it is a real target and Week 8 should add count annotations to p.31/34/37 — the counts already exist on the immediately following Bill frames, so the two frames are currently doing one job between them.
5. **The §12 legibility floor (`\footnotesize`; `\tiny`/`\scriptsize` banned) is breached course-wide**, not just here (see MECHANISM→FIGURE item 7). Worth one course-wide sweep rather than eight per-deck findings.

## Incidental Render Defects (outside the 13 patterns; for the deck owner)
1. **Every in-text citation renders as `[?]`** in the shipped PDF — p.7 shows `[?, ?]` after "Wirth Sec. 1.9.1, p. 34", p.13 shows `([?])` after the Sedgewick page reference, p.29 shows "Knuth, *TAOCP* Vol. 3 `[?]`". Cause: the build ran bibtex and then a **single** XeLaTeX pass — the log records `Citation ... undefined` for all five keys while the fresh `.aux` now holds all five `\bibcite` lines, so **one more pass fixes it**. This matters more than a cosmetic glitch because the deck's authority rests on page-verified anchors: a student reading "p. 187 `[?]`" cannot tell whether the page or the citation is broken.
2. **p.50, item 2: "the three 3s" for `[3, 1, 3, 2]`** — that array contains **two** 3s. Either the array or the count is wrong.
3. **p.15, answer B: "the range collapses to {0}"** — after narrowing to indices 0–1 the search probes `mid = 0` and then empties the range (`hi = −1`); "collapses to {0}" describes an intermediate state as if it were final. One-word fix: "collapses past 0".

---

## Critical Recommendations (Top 5)

1. **Split the four prediction frames into question-frame → answer-frame (p.15, p.25, p.44, p.50).** This is the only check the deck outright violates, it is the cheapest edit in this report, and the 8-frame result is strictly better teaching than 4 frames that answer themselves. For p.50, prefer deleting the answer block entirely and moving those answers to the lab sheet — the frame already says "then check in the lab".
2. **Fix the three figure defects that make a correct trace look wrong: p.12 (`mid` rule on the cell boundary — put it *inside* the probed cell and add lo/hi markers), p.37 (swap marks on the wrong pairs, and 0.1 cm arrows that render as ×), and p.24 (gold fill applied to every letter, so the shared prefix is carried by the caption alone).** Then add the comparison counts to the margin of p.31/34/37 so the trace figures carry the cost claim the Bill frames currently carry alone.
3. **Redraw p.9 as the 2,000-identifier symbol-table lookup** that p.4 makes the student care about, so the opening scenario is the scenario the first figure draws. Keep the shared `[5,2,4,6,1,3]` across p.31/34/37 — that reuse is already exactly right.
4. **Rebuild the closing act around visuals instead of prose:** p.48 → a `mistake | symptom on screen | what to write instead` table (reusing p.10's failure trace), p.49 → the p.43 comparison grid with the workload each row wins annotated, and one new closing beat that returns to the opening 180× number. The lecture currently ends on recall; the deck's thesis is a *quantity* and the close should land on it.
5. **One more XeLaTeX pass before shipping** (all in-text citations currently render `[?]`), plus the two content fixes: the LCP query cost contradiction between p.22 (O(m)) and p.23 (O(m log m)), and "the 1st slot belongs to value 0" on p.41 where the tally is 0.

---

## Reviewer META — generalisation test of the 5 new checks

**Did any check fire falsely?** One near-miss, one genuine framing trap, one premise that expired mid-run.

- **MECHANISM→FIGURE nearly fired falsely twice, and the exemption clause saved it both times.** (a) `Counting Sort, Drawn` (p.41) is a 2×6 grid of numbers — a naive reading of "a list of numbers does not count as a figure" would flag it as *missing* a figure. It is in fact the mechanism (tally → prefix sums *is* the algorithm) and the clause "a safety-run trace is a table by nature" generalises cleanly from Banker's to counting sort. (b) The four `X: The Bill` frames and `Search Cost, Side by Side` are tables that are *not* mechanisms (cost decompositions, comparisons); a check that simply counted "table = needs figure" would have produced four false positives. The rule as written ("a mechanism has a visual; the visual carries the argument") handles both directions correctly — but only because "mechanism" is doing precise work. **This is the check most dependent on reviewer judgement, and the one I would most expect a weaker reviewer to misfire.**
- **The clause "a table that IS the mechanism" needed to be applied in the opposite direction too, and the criterion doesn't say so.** The KB's *growth-rate comparison* row forbids "a table of Big-O values as the only visual" — which means p.13 is a table that is *not* excused. Distinguishing "table as mechanism (fine)" from "table standing in for a mechanism (not fine)" is the actual skill; the criterion states only the first half.
- **PREDICT→REVEAL fired four times, all correctly, but it came within one clause of not firing at all.** Without the sentence "a question that keeps its answer visible is a worked example, and is fine — but then it is not evidence that this deck teaches prediction", the natural reading would have been "four question frames → Pattern 11 satisfied, check passes", and the deck would have been credited with four prediction moments while teaching zero. The clause converts the check from binary to a *classification*, and that is what made it useful here. It also correctly prevented me from calling good content bad: these frames are legitimate worked examples, and the finding is "miscategorised, not wrong".
- **PREDICT→REVEAL also correctly declined to fire on sequencing.** p.15's question is a *second* pass over the failure trace already shown on p.10; a strict reading ("relevant answer appears anywhere earlier in the deck") would have flagged p.10 as a spoiler. The criterion's "on the same frame" wording is the right scope and saved a false positive.
- **ONE RUNNING INSTANCE fired once, on the real gap, and correctly ignored four decoys.** The canonical-instance exemption earned its place: `n = 27`, the three words, and the duplicate-heavy counting array are all defensible, and a check phrased as "one scenario per deck" would have produced four false positives on a deck that is *more* coherent than most. The scope note ("continuity of the scenario only; `P1`-means-the-same-`P1` is NOTATION CONSISTENCY's job") also stopped me from double-reporting the mid/label mismatch, which is a figure-precision issue — I reported it once, under MECHANISM→FIGURE.
- **PROSE DENSITY's "judge from the render, not the word count" changed the answer and the "the densest frame may be visually the emptiest" clause did not apply.** A word count would have flagged p.29 (a big table — fine in the render) and under-flagged p.48 (three 3-line bullets and a box). Judging from the render put p.48 first, which is correct. But note the asymmetry: the "padded block that looks empty" case never materialised on this deck, so that half of the clause went untested. On an `intro`-difficulty C course the deck is honest about its density — dense frames look dense. **The clause is untested here rather than validated.**
- **CLAIM TITLES fired partially, as intended, and the ownership clause was the load-bearing part.** Three `{Sort}: The Bill` frames share a skeleton with three different verdicts; without "CLAIM TITLES owns the fix (retitle)", that one edit would have been reported three times as a retitle, a Pattern 13 defect and a box-fatigue symptom. I complied, and the report contains no duplicate. Worth keeping verbatim.
- **KB version note — the brief's premise expired during the run, and the check silently changed meaning.** The brief said "CS301's KB has no Visual Grammar section yet — report that as a KB gap, not as a deck defect." The KB was 210 lines with no §12 at my first read; by my second read (minutes later) it was 227 lines **with** a `## Visual Grammar` section, including a "Search trace" row this deck diverges from. That flipped MECHANISM→FIGURE from "nothing to check against" into three concrete grammar divergences (search trace, growth-rate curves, legibility floor) that are now the substance of the finding. **The lesson for the criteria: a check whose rubric lives in a per-course file is only as stable as that file at read time — the reviewer should record the KB's version/mtime it scored against, and the brief should not pre-commit to the KB's shape.** A parent session editing the KB mid-review is exactly the generalisation hazard worth naming.
- **Not tested by this deck:** the "identical skeletons with opposite verdicts" case in its pure form (no two frames are a true A/B pair with contrary conclusions), the "table that is itself the mechanism" in a non-sorting course (Banker's-style), and the "visually empty but padded" density case. A deck with a single side-by-side counterexample pair would exercise the first properly.
