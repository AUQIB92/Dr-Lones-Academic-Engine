# Proofread Report — `Slides/CS301/08-searching-elementary-sorting.tex`

**Deck:** Week 8 — *Order Is a Superpower: Searching & the Elementary Sorts*
**File reviewed:** `Slides/CS301/08-searching-elementary-sorting.tex` (1,146 lines, 42 frames + 2 reference pages)
**Compiled artifact:** `Slides/CS301/08-searching-elementary-sorting.pdf` (52 pages)
**Reviewer:** proofreader agent (read-only; no source file was modified)
**Date:** 2026-12-07

**Verification method.** Full manual read of the source, cross-check of every worked trace and
code path by hand, page-grounded citation check against
`master_supporting_docs/CS301/supporting_books/{Wirth2004,Karumanchi2017,Sedgewick2011}/index.md`
and `Bibliography_base.bib`, and a **non-destructive recompile into a scratch directory**
(`/tmp/cs301chk`, reusing the deck's existing `.aux`/`.bbl`) to separate source defects from
stale-artifact defects. The shipped PDF was not altered.

**Compile status.** Clean recompile: 52 pages, **0 LaTeX warnings**, **0 overfull hbox**, **0
overfull vbox**, one underfull hbox (badness 3872, source line 624 — cosmetic; see L14).
No frame is at risk of vertical overflow.

---

## Summary

| Category | High | Medium | Low | Total |
|---|---:|---:|---:|---:|
| Citation / build artifact | 1 | – | 3 | 4 |
| Factual / numerical correctness | 2 | 3 | – | 5 |
| Diagram correctness | 1 | 3 | – | 4 |
| Consistency (notation, terminology, internal contradiction) | – | 7 | 9 | 16 |
| Grammar / typo / punctuation | 1 | 3 | 1 | 5 |
| Academic quality / register and code | – | – | 2 | 2 |
| Clarity | – | – | 1 | 1 |
| Overflow / spacing | – | – | 1 | 1 |
| **Total** | **5** | **16** | **17** | **38** |

**Nothing is below the 80/100 ship line** — the deck's spine (contract → cost → applications →
four sorts → properties) is sound, the traces are mostly right, and every Wirth/Sedgewick page
citation checks out against the indexed textbooks. The High items are one stale build and four
places where a student who does what the slides ask (trace it, compute it, count it) lands on a
different answer than the slide.

---

## HIGH severity

### Issue 1: Every in-text citation renders as `[?]` in the shipped PDF
- **File:** `08-searching-elementary-sorting.tex` (compiled PDF, all 14 `\cite` sites)
- **Location:** e.g. slide 7 "Searching a Sequence: The Contract" → `Definition — the search
  operation (Karumanchi Ch. 11, pp.547–589 PDF; Wirth Sec. 1.9.1, p. 34) [?, ?]`; also slides 11,
  29, 30, 33, 36, 43 and the Sedgewick/Knuth `\muted` lines on slides 13 and 29
- **Current:** `[?]` and `[?, ?]` where `[2]`, `[5]`, `[2, 5]`, `[3]`, `[4]` should be. The
  References pages print all five entries correctly, so the bibliography itself is fine.
- **Cause (diagnosed, not guessed):** the shipped PDF is one pass behind its own `.aux`. The `.aux`
  now carries all five `\bibcite` lines and the `.bbl` carries all five `\bibitem`s, but the last
  run still logged 15 `Citation ... undefined` warnings — so LaTeX never saw the resolved keys.
- **Proposed:** run **one more** `xelatex` pass after `bibtex` (4 passes total for this deck, not
  3), then re-ship. Verified: recompiling from the deck's own `.aux` yields **0 warnings** and
  renders `[2, 5]`, `[3]`, `[4]`, etc. correctly. **No source change needed.**
- **Category:** Citation format / build artifact
- **Severity:** High

### Issue 2: Linear search's three cases are all claimed to be Θ(n) — the best case is Θ(1)
- **File:** `08-searching-elementary-sorting.tex`
- **Location:** slide "Linear Search: Scan Until You Find It", lines 158–159
- **Current:** `All three are $\Theta(n)$: linear search is a linear scan, and no ordering can
  change that.`
- **Proposed:** `Worst and average are $\Theta(n)$; the best case is $\Theta(1)$ --- the first
  element happens to match. No amount of ordering improves the worst case.`
- **Why it matters:** the same slide's own bullet list says best = "1 comparison", and three
  slides later the "Search Cost, Side by Side" table gives linear search best = $O(1)$. The
  sentence also violates the course rule that every complexity claim names its case
  (`.claude/rules/knowledge-base-CS301.md`, l.89). A student who memorises this line will write
  "linear search is Θ(n) in all cases" in the exam.
- **Category:** Factual correctness / internal consistency
- **Severity:** High

### Issue 3: Insertion sort is called the only comparison sort with a linear best case — bubble sort on this deck has one too
- **File:** `08-searching-elementary-sorting.tex`
- **Location:** slide "Insertion Sort: The Bill", line 712–713
- **Current:** `\good{Adaptive}: cost falls to $O(n)$ on nearly-sorted input --- the only one of
  the three comparison sorts with a linear best case.`
- **Proposed:** `\good{Adaptive}: cost falls to $O(n)$ on \emph{nearly}-sorted input --- the only
  one of the three that stays linear when only a few elements are out of place. (Bubble sort is
  linear only on input that is already sorted: one clean pass, then the early exit.)`
- **Why it matters:** the very next slide's table gives bubble sort best case $n-1$ comparisons,
  and "The Four Sorts, Compared" (line 1007) gives bubble best $O(n)$. As written the two claims
  cannot both be true, and the distinction that actually matters — *nearly* sorted (insertion)
  versus *perfectly* sorted (bubble) — is exactly the Week 8 exam point, so losing it costs marks.
- **Category:** Factual correctness / internal contradiction
- **Severity:** High

### Issue 4: The drawn binary-search trace cannot be reproduced from the code taught on the previous slide
- **File:** `08-searching-elementary-sorting.tex`
- **Location:** slide "Binary Search, Drawn: The Range Shrinks", lines 252–284
- **Current:** rows labelled `$0..7$: mid $3$`, `$0..3$: mid $1$`, `$2..3$: mid $2$`,
  `found at $3$`, drawn against rectangles `(0,2.15)–(8,2.65)`, `(0,1.35)–(4,1.85)`,
  `(2,0.55)–(4,1.05)`, `(3,-0.25)–(4,0.25)`:
  - the **labels** use inclusive `[lo,hi]` semantics with `mid = lo + (hi-lo)/2` (0..7→3,
    0..3→1, 2..3→2), which matches the code on the previous slide (`hi = n-1`, `hi = mid - 1`);
  - the **rectangles** shrink by half-open rules, `[0,8) → [0,4) → [2,4) → [3,4)`, which
    corresponds to `hi = mid` — a *different* invariant;
  - under the code's inclusive rule, after `mid = 3` going left the live range is `0..2`, never
    `0..3`, so the second row is unreachable.
  - the blue `mid` rule is drawn at the **right edge** of the middle slot (`x = 4` for mid 3,
    `x = 2` for mid 1, `x = 3` for mid 2) instead of that slot's centre (`3.5`, `1.5`, `2.5`).
- **Proposed:** pick the inclusion convention the code teaches and make geometry, labels and rule
  positions agree, e.g. rows `0..7: mid 3` (rect `0→8`, rule at `3.5`), `0..2: mid 1` (rect
  `0→3`, rule `1.5`), `2..2: mid 2` (rect `2→3`, rule `2.5`), `found at 2` (rect `2→3`). Also
  state the key being searched (e.g. "search $A[2] = 40$") so the left-left-… path is derivable
  rather than asserted — the course convergence rule for search traces explicitly asks for
  "low/high/mid markers redrawn per step" (KB l.202), and this slide has none of the three.
- **Category:** Diagram correctness / consistency with code
- **Severity:** High

### Issue 5: "the three 3s" in an array that holds two 3s
- **File:** `08-searching-elementary-sorting.tex`
- **Location:** slide "Before You Go: Predict", line 1127–1128
- **Current:** `Sorting \texttt{[3, 1, 3, 2]} --- which of insertion, selection, bubble, counting
  is stable, and what order do the three $3$s/ties take?`
- **Proposed:** `Sorting \texttt{[3, 1, 3, 2]} --- which of insertion, selection, bubble, counting
  is stable, and what order do the two $3$s end up in?`
- **Why it matters:** `[3,1,3,2]` contains two 3s. On a slide students read in the last minute
  before the lab, a wrong count makes them re-derive the array and doubt the question. (The
  underlying answer is sound: selection swaps `A[1]` with `A[3]` and reverses the two 3s, so
  "selection may reorder equal keys" is demonstrable on this exact input — worth saying so.)
- **Category:** Typo / factual slip
- **Severity:** High

---

## MEDIUM severity

### Issue 6: "Bubble's comparison count equals insertion sort's on average" — it is about twice as large
- **Location:** slide "Bubble Sort: The Bill", line 888
- **Current:** `\good{In-place}. Comparison count equals insertion sort's on average, but bubble
  does far more \emph{swaps}; insertion sort is the better practical choice among the three.`
- **Proposed:** `\good{In-place}. Bubble's comparison count equals insertion sort's only in the
  worst case ($n(n-1)/2$ each); on random input it makes roughly twice as many (about $n^2/2$
  versus $n^2/4$), and far more swaps. Insertion sort is the better practical choice.`
- **Category:** Factual correctness
- **Severity:** Medium

### Issue 7: Selection sort — "exactly n−1 swaps, always" versus "0 swaps (already sorted)"
- **Location:** line 608 ("The Three Comparison Sorts, at a Glance": `exactly $n-1$ swaps, always`),
  the table at lines 799–800 (`best & $\Theta(n^2)$ & $0$ (already sorted)`), line 1019–1020
  ("minimal writes … exactly $n-1$ swaps"), and the code at line 732 (`swap(&A[i], &A[m]);`,
  unconditional)
- **Current:** three mutually inconsistent statements about the same quantity. With the code as
  shown, a sorted input still executes $n-1$ swap calls (self-swaps), so the best-case cell
  "$0$" can hold only if the swap is guarded.
- **Proposed (pick one, then propagate):**
  `if (m != i) swap(&A[i], &A[m]);   // skip the self-swap: sorted input writes nothing`
  and keep the table's `$0$ (already sorted)`; or keep the unconditional swap and change the cell
  to `$n-1$ (self-swaps included)`. Also fix the unit slip two bullets later: line 806–807 says
  "the minimum number of \emph{writes} ($n-1$ swaps)" — a swap is two or three writes, so state
  "$n-1$ swaps, i.e. $3(n-1)$ assignments".
- **Category:** Consistency / correctness
- **Severity:** Medium

### Issue 8: Bubble-sort pass diagram marks the wrong adjacent pairs
- **Location:** slide "Bubble Sort, Drawn", line 848
- **Current:** `\foreach \i in {0,1,2,4}` draws the red swap arrows over pairs (0,1), (1,2),
  (2,3), (4,5). Tracing the pass on `[5,2,4,6,1,3]`: the comparisons are j = 0…4 and the **swaps**
  are j = 0, 1, 3, 4 (5↔2, 5↔4, 6↔1, 6↔3) — the pair (2,3) is a comparison that does **not**
  swap, and the swap at j = 3 is unmarked.
- **Proposed:** `\foreach \i in {0,1,3,4}` if the arrows mean swaps; if they mean comparisons,
  `{0,...,4}` plus a legend. Either way add the one-line legend "red $=$ swap" (the arrows are
  0.1 cm long and read as a tick mark at slide size).
- **Category:** Diagram correctness
- **Severity:** Medium

### Issue 9: Counting-sort trace bullet assigns slot 0 to a value that never occurs
- **Location:** slide "Counting Sort, Drawn: From Tallies to Positions", lines 963–966
- **Current:** `The prefix row says the $1$st slot belongs to value $0$, the slots $1$--$2$ to
  value $2$, and so on.`
- **Proposed:** `The prefix row says value $0$ never occurs (its count is $0$), so slot $0$
  belongs to the single $1$, slots $1$--$2$ to the two $2$s, slots $3$--$4$ to the two $3$s, and
  so on.`
- **Why it matters:** the tally on the same slide is `0 1 2 2 1 1` for values `0..5`, so count[0]
  = 0 and **no** slot belongs to value 0; slot 0 belongs to value 1 (prefix 1). The sentence also
  mixes ordinals ("the 1st slot") with indices ("slots 1–2"), which is the exact confusion this
  slide exists to clear up.
- **Category:** Factual correctness / notation
- **Severity:** Medium

### Issue 10: Square-root diagram colours k = 5 as "false" although the table says P(5) = true
- **Location:** slide "The Square-Root Search Space, Drawn", lines 439–446
- **Current:** `\draw[positive, fill=positive!20] (0, 0) rectangle (1.0, 0.6);` then
  `\draw[negative, fill=negative!15] (1.0, 0) rectangle (5.4, 0.6);` — with 0.2 cm per unit,
  x = 1.0 is k = 5, so the red "false" band starts **at** k = 5. The table on the same slide
  reads `$P(k)$ & T & T & T & T & T & T & F & F` (false from k = 6), and the caption says
  "$25 \le 27 < 36$, so the boundary sits at $k = 5$".
- **Proposed:** start the red rectangle at `x = 1.2` (k = 6) and move the boundary rule to `x =
  1.2`; put the `$\lfloor\sqrt{27}\rfloor$` label at `x = 1.1` (the centre of k = 5, the last true
  value). Add "true for $0 \le k \le 5$, false from $k = 6$" to the caption so the boundary is
  stated, not inferred.
- **Category:** Diagram correctness
- **Severity:** Medium

### Issue 11: LCP diagram fills every letter gold, so the shared prefix is not distinguished
- **Location:** slide "Longest Common Prefix, Drawn", lines 519–533
- **Current:** all three rows use `fill=primary-gold!25` on **every** cell — `flight`, `flow`,
  `flower` are entirely gold, including `ight`, `ow`, `wer`. The header comment claims the
  "shared prefix 'fl' (highlighted gold)". Only the brace under the last row marks `fl`.
- **Proposed:** fill only `\i = 0,1` gold in each row (`f`, `l`) and give the rest
  `fill=white` (or `fill=light-bg`), so the eye reads "two columns shared, everything after
  diverges" — the whole point of the slide.
- **Category:** Diagram correctness
- **Severity:** Medium

### Issue 12: LCP query cost is stated as O(m) on one slide and O(m log m) on the next
- **Location:** line 483 ("So: sort the set once … then answer each prefix query in $O(m)$ using
  first and last") versus lines 506–508 ("`prefixEq` … costs $O(L)$; trying $O(\log m)$ lengths
  makes the query $O(m \log m)$ — or $O(m)$ if each check is incremental")
- **Current:** two different complexities for the same operation, two slides apart, with no
  signal that they are the same fact under different assumptions.
- **Proposed:** on line 483, `then answer each prefix query in $O(m\log m)$ ($O(m)$ if the
  equality checks are made incremental)`.
- **Category:** Consistency
- **Severity:** Medium

### Issue 13: The closing muted line of "Bubble Sort: The Bill" is garbled
- **Location:** lines 892–894
- **Current:** `All three comparison sorts hit the same $\Theta(n^2)$ wall. Week 9 asks whether
  any comparison sort can do better --- and shows counting sort, next, sidestepping comparisons
  entirely.`
- **Proposed:** `All three comparison sorts hit the same $\Theta(n^2)$ wall. Week 9 asks whether
  \emph{any} comparison sort can beat it. Counting sort --- next --- sidesteps comparisons
  entirely.`
- **Why it matters:** as written, "Week 9 … shows counting sort, next" says counting sort belongs
  to Week 9 (it is the next slide, Week 8), and the mid-sentence "next," reads as an appositive
  error. The deck is otherwise scrupulous about not borrowing Week 9's material.
- **Category:** Grammar / clarity
- **Severity:** Medium

### Issue 14: Table column headed "signature" contains behaviour, not a signature
- **Location:** slide "The Three Comparison Sorts, at a Glance", line 603
- **Current:** `\textbf{sort} & \textbf{idea} & \textbf{signature}`
- **Proposed:** `\textbf{sort} & \textbf{idea} & \textbf{what decides its cost}` (or
  `\textbf{distinguishing behaviour}`)
- **Category:** Terminology
- **Severity:** Medium

### Issue 15: The summary promises a "Dictionary at the end" that does not exist in this deck
- **Location:** slide "Week 8 Summary", line 1109
- **Current:** `\item \key{Dictionary at the end}: stable, in-place, best/worst case --- the three
  properties that decide which sort fits an input.`
- **Proposed:** either `\item \key{The comparison table}: stable, in-place, best/worst case ---
  the three properties that decide which sort fits an input.` (pointing at "The Four Sorts,
  Compared"), or add the missing one-frame dictionary of the four sorts. No `Dictionary` frame
  exists anywhere in the deck (`grep -i dictionary` returns only this line).
- **Category:** Consistency / dangling reference
- **Severity:** Medium

### Issue 16: Sentence fragment and misattributed overflow in the isqrt bullet
- **Location:** slide "Integer Square Root: Code and Predicate", lines 424–427
- **Current:** `The \texttt{(long long)} cast widens \emph{before} the multiply: \texttt{mid} can
  reach $n$, and $n^2$ overflows \texttt{int} --- and even a 32-bit \texttt{long} on Windows
  (LLP64); Week 1's arithmetic caution again.`
- **Proposed:** `The \texttt{(long long)} cast widens \emph{before} the multiply. \texttt{mid}
  can reach $n$, so \texttt{mid * mid} can reach $n^2$ and overflow \texttt{int} --- and a 32-bit
  \texttt{long} on Windows (LLP64) would not save you either. Week 1's arithmetic caution, again.`
- **Why it matters:** the trailing clause has no verb, and "$n^2$ overflows `int`" names the wrong
  expression: it is `mid * mid` that overflows, at $n^2$ only in the worst case.
- **Category:** Grammar / precision
- **Severity:** Medium

### Issue 17: "searching 9 feels the way linear search works"
- **Location:** slide "Searching a Sequence: The Contract", lines 131–133
- **Current:** `Worked example: in \texttt{[7, 3, 9, 1, 5, 8]}, searching $9$ feels the way linear
  search works --- scan left to right.`
- **Proposed:** `Worked example: in \texttt{[7, 3, 9, 1, 5, 8]}, searching $9$ works the way
  linear search does --- scan left to right. (It happens to sit at index $2$, so this scan is
  quick; the next slides show a scan that is not.)`
- **Category:** Grammar / awkward phrasing
- **Severity:** Medium

### Issue 18: "the inner loop runs once" describes the opposite of what happens
- **Location:** slide "Insertion Sort, Drawn", lines 689–691
- **Current:** `When the prefix is already sorted, the inner loop runs \emph{once} --- which is
  the whole point of an adaptive sort.`
- **Proposed:** `When the next key is already larger than the last element of the prefix, the
  inner loop shifts nothing: it makes a single comparison and stops. That is the whole point of
  an adaptive sort.`
- **Why it matters:** on sorted input the `while` body executes **zero** times; only the condition
  is tested once. Students who take "runs once" literally conclude that insertion sort performs a
  shift even when nothing moves, which breaks the best-case count $n-1$ given on the next slide.
- **Category:** Precision / consistency
- **Severity:** Medium

### Issue 19: "Selection or bubble would be Θ(n²) on both" — bubble is not Θ(n²) on (i)
- **Location:** slide "Check Your Prediction: Which Sort?", line 1037
- **Current:** `Selection or bubble would be $\Theta(n^2)$ on both --- the wrong tool for either
  input.`
- **Proposed:** `Selection would be $\Theta(n^2)$ on both. Bubble gains nothing over insertion on
  (i) and degrades to $\Theta(n^2)$ on (ii) --- the wrong tool for either input.`
- **Why it matters:** the deck's own table gives bubble best case $O(n)$, and for input (i) a
  pass or two with early exit is near-linear; the blanket claim invites the "but you said bubble
  was adaptive" objection in class.
- **Category:** Factual correctness / consistency
- **Severity:** Medium

### Issue 20: "Correct: C. The answer … is 2" conflates the MCQ answer with the LCP
- **Location:** slide "Check Your Prediction: Prefix Length", lines 563–565
- **Current:** `\muted{Correct: C. The answer (longest common length) is $2$, the largest $L$ that
  is still true --- binary search returns $L_{\text{true}}$ and the prefix is its first $L$
  characters.}`
- **Proposed:** `\muted{Correct: C --- the first length that fails is $3$. The LCP itself is $2$:
  the largest $L$ still true. Binary search returns that $L$, and the prefix is its first $L$
  characters.}`
- **Category:** Clarity / consistency
- **Severity:** Medium

### Issue 21: T(n) is listed as a new symbol although it is Week 2's
- **Location:** slide "Handoff: What Week 7 Left Open", lines 76–78
- **Current:** `New symbols today: the search bounds \texttt{lo}, \texttt{hi}, \texttt{mid}; the
  properties \key{stable} and \key{in-place}; and $T(n)$ for the four elementary sorts.`
- **Proposed:** `New symbols today: the search bounds \texttt{lo}, \texttt{hi}, \texttt{mid};
  the properties \key{stable} and \key{in-place}; plus the cost functions $T(n)$ for binary
  search and the four elementary sorts --- Week 2's $T(n)$, now applied.`
- **Why it matters:** $T(n)$ is introduced in Week 2 ("The Cost Function $T(n)$", week-2 slide
  127), and this deck's own header comment says it does not re-teach Week 2's notation. The list
  also omits that $T(n)$ is used for binary search four slides later.
- **Category:** Consistency
- **Severity:** Medium

---

## LOW severity

### Issue 22: `tabular` declares four columns for three-column content
- **Location:** "Counting Sort: The Bill", line 973
- **Current:** `\begin{tabular}{llll}`
- **Proposed:** `\begin{tabular}{lll}` — the header is `phase & work & cost` and every row has
  three cells. (Harmless, but it will look like a bug to anyone editing the table.)
- **Category:** Typo
- **Severity:** Low

### Issue 23: Citation placed inside its own parenthetical yields "([4], order-of-growth table …)"
- **Location:** "Why Binary Search Is $O(\log n)$", lines 306–309
- **Current:** `(\cite{Sedgewick2011_algorithms}, order-of-growth table, p.~187; cost model,
  Sec.~1.4, p.~172)`
- **Proposed:** the deck's own house style puts the citation last: `(order-of-growth table, p.~187;
  cost model, Sec.~1.4, p.~172) \cite{Sedgewick2011_algorithms}` — or, if `natbib` is loaded,
  `\cite[order-of-growth table, p.~187]{Sedgewick2011_algorithms}`.
- **Category:** Citation format
- **Severity:** Low

### Issue 24: Knuth cited with no chapter, while Horowitz & Sahni gets one
- **Location:** "The Three Comparison Sorts, at a Glance", lines 622–623
- **Current:** `Reference treatment: Knuth, \emph{TAOCP} Vol.~3 \cite{Knuth1998_taocp_volume3};
  Horowitz \& Sahni Ch.~7.`
- **Proposed:** `Reference treatment: Knuth, \emph{TAOCP} Vol.~3, Ch.~5 (Sorting)
  \cite{Knuth1998_taocp_volume3}; Horowitz \& Sahni Ch.~7.` — the file header promises
  chapter-level attribution for Knuth; as written it gives less than for the other book.
- **Category:** Citation format / consistency
- **Severity:** Low

### Issue 25: Karumanchi page ranges used as backing for content the chapter map does not place there
- **Location:** slides "Binary Search Variants" (l.315), "Integer Square Root" (l.409), "Longest
  Common Prefix: Code" (l.491)
- **Current:** e.g. `Floor of the square root by binary search on the answer (standard treatment;
  Karumanchi Ch.~11, pp.547--589 PDF)`
- **Proposed:** keep "standard treatment" in front and downgrade the book to a chapter-level
  pointer (`see Karumanchi Ch.~11 for binary search`), since the indexed chapter map for Ch.11
  lists only unordered/sorted linear, binary and interpolation search plus symbol tables — not
  first/last-occurrence variants, not isqrt-on-the-answer-space, and Ch.15 is string *matching*
  (brute force, KMP, Rabin–Karp, tries), not LCP-by-binary-search. This matters under the repo's
  textbook-grounding rule: a page range asserts presence on those pages.
- **Category:** Citation accuracy (academic quality)
- **Severity:** Low

### Issue 26: "Bubble the Max Up" — the maximum moves right, to the end
- **Location:** slide title "Bubble Sort: Swap Neighbours, Bubble the Max Up" (l.815)
- **Current:** `Bubble Sort: Swap Neighbours, Bubble the Max Up`
- **Proposed:** `Bubble Sort: Swap Neighbours, Bubble the Max to the End` — consistent with the
  deck's own description at l.609 ("the largest 'bubbles' to the end") and with the diagram, which
  pushes $6$ to index 5.
- **Category:** Terminology consistency
- **Severity:** Low

### Issue 27: The defined terms change capitalisation on reuse
- **Location:** defined lowercase at lines 77–78 and 618–620 (`\key{stable}`, `\key{in-place}`),
  then `\key{Stable}` (l.1055), `\good{Stable}` (l.1070), `\bad{Not stable}` (l.1070)
- **Current:** mixed.
- **Proposed:** keep the term lowercase whenever it is used as the term (`\key{stable}`,
  `\good{stable}`, `\bad{not stable}`), reserving a capital only at sentence start.
- **Category:** Consistency
- **Severity:** Low

### Issue 28: Counting sort's space is Θ(n+k) in prose and O(n+k) in tables
- **Location:** l.906 (`$\Theta(n + k)$ extra space`), l.1069 (`$\Theta(n+k)$`), versus l.1008 and
  l.1018 (`$O(n+k)$`)
- **Current:** two bound types for one quantity.
- **Proposed:** use $\Theta(n+k)$ throughout (the algorithm's use is exactly $n+k$: an $n$-slot
  output buffer and a $k$-slot tally).
- **Category:** Consistency
- **Severity:** Low

### Issue 29: "Lower bound" names two unrelated things in one course
- **Location:** l.314 (`Lower bound --- first index with \texttt{A[i] >= key}`) versus Week 9's
  comparison lower bound (l.993, l.1084)
- **Current:** the binary-search variant is called a "lower bound"; the asymptotic lower bound of
  the comparison model is called the same thing two slides apart at the end of the deck.
- **Proposed:** gloss the variant as `first index with \texttt{A[i] >= key} (the C++/STL name
  \texttt{lowerBound})` and avoid the bare phrase "lower bound" in prose before Week 9.
- **Category:** Terminology
- **Severity:** Low

### Issue 30: The symbol k carries three meanings
- **Location:** $k$ = the integer-square-root answer (l.388–402, 457–460), $k$ = the counting-sort
  key range (l.905, 922, 978, 1036), $k$ = the number of halvings (l.292)
- **Current:** one letter, three roles, all in this deck.
- **Proposed:** use $r$ or $K$ for the counting-sort key range (`keys in $0..K-1$`), or state the
  reuse explicitly the first time the range appears. Also worth adding the new symbols
  (`lo`, `hi`, `mid`, `stable`, `in-place`) to the KB Symbol Reference, which currently has no
  row for any of them and still dates "in-place / auxiliary space" to Week 9 (KB l.119) even
  though this Week 8 deck introduces it.
- **Category:** Notation consistency
- **Severity:** Low

### Issue 31: "weeks 3--10" lowercased, unlike every other deck in the course
- **Location:** l.101
- **Current:** `\muted{Running application (weeks 3--10): one calculator, rebuilt each week. Week 8
  asks what its identifier table should do to look things up fast.}`
- **Proposed:** `Running application (Weeks 3--10): one calculator, rebuilt each week. Week 8 asks
  what its identifier table must do to look things up fast.` — matches weeks 9–12, which all write
  "Weeks"; also removes the awkward "should do to look things up fast".
- **Category:** Consistency / phrasing
- **Severity:** Low

### Issue 32: Dividers are numbered "Section 1–4" but the deck has five sections
- **Location:** l.45, 110, 382, 573, 1049 versus the four `\sectiondivider{Section $n$}` calls
- **Current:** `\section{Motivation and the Handoff}` has no numbered divider; the navigation bar
  shows five sections while the body labels only four.
- **Proposed:** either label the dividers "Section 2–5", or move the motivation section under
  Act 1 / fold it into the divider sequence so the numbering on the slides matches the outline.
- **Category:** Consistency
- **Severity:** Low

### Issue 33: Title states a bare bound; the body states a case-and-bound
- **Location:** "Why Binary Search Is $O(\log n)$" (l.286) versus the conclusion `$\Theta(\log n)$
  worst and average case` (l.293)
- **Current:** title $O(\log n)$, body $\Theta(\log n)$ worst case.
- **Proposed:** `Why Binary Search Is $\Theta(\log n)$ in the Worst Case` — the deck insists
  everywhere else that a bound is paired with its case.
- **Category:** Consistency
- **Severity:** Low

### Issue 34: Register slips — four informal or compressed phrasings
- **Location / Current:**
  1. l.988: `counting sort is worse than useless`
  2. l.834: `The \texttt{swapped} flag is the practical touch`
  3. l.247–248: `--- Week 1's caution about C arithmetic in disguise.`
  4. l.1041: `not memorizing the update loops`
- **Proposed:**
  1. `counting sort is the wrong tool`
  2. `The \texttt{swapped} flag is what makes the early exit work`
  3. `--- Week 1's caution about C arithmetic, back again.`
  4. `not memorising the inner loops`
- **Category:** Academic quality / register
- **Severity:** Low

### Issue 35: Underfull hbox on the "Reference treatment" line
- **Location:** source line 624 (badness 3872), the short justified `\muted` paragraph on "The
  Three Comparison Sorts, at a Glance"
- **Current:** one badly stretched interword space.
- **Proposed:** `\muted{\raggedright Reference treatment: Knuth, \emph{TAOCP} Vol.~3
  \cite{Knuth1998_taocp_volume3}; Horowitz \& Sahni Ch.~7.\par}` (or split into two items).
- **Category:** Overflow / spacing
- **Severity:** Low

### Issue 36: The C snippets do not compile as printed
- **Location:** l.922–930 (counting sort), l.493–502 (`lcp2`)
- **Current:** `calloc`/`malloc`/`free` without `#include <stdlib.h>`; `strlen`/`min` without
  `#include <string.h>`; `min(...)` is not standard C; the `calloc` return value is never checked
  before `count[A[i]]++`.
- **Proposed:** add a one-line `// needs <stdlib.h>, <string.h>` comment (the deck already does
  this kind of thing with "Week 1: every malloc freed") and either define
  `#define min(a,b) ((a)<(b)?(a):(b))` or write the comparison out; optionally add
  `if (!count) return;` to model the allocation check Week 1 taught.
- **Category:** Academic quality / correctness of code
- **Severity:** Low

### Issue 37: "binary search (iterative)" qualifier is never explained
- **Location:** "Search Cost, Side by Side", l.362
- **Current:** `binary search (iterative) & sorted & $O(1)$ & $\Theta(\log n)$ & $O(1)$`
- **Proposed:** keep the qualifier but add the contrast in the bullet — `a recursive version costs
  $O(\log n)$ stack space` — otherwise students wonder why the word is there.
- **Category:** Clarity
- **Severity:** Low

### Issue 38: Section 2's divider title differs from its section title
- **Location:** l.382–384
- **Current:** `\section{Two Applications}` … `\sectiondivider{Section 2}{Two Applications of
  Binary Search}`
- **Proposed:** make them identical (`Two Applications of Binary Search` in both) so the PDF
  outline and the divider slide agree, as they do for Sections 1, 3 and 4.
- **Category:** Consistency
- **Severity:** Low

---

## Verified correct (no action)

Recorded so a future reviewer does not re-check these:

- **Page-grounded citations (all confirmed against the indexed textbooks):**
  Wirth §1.9.1 Linear Search p.34; §1.9.2 Binary Search pp.34–36; §2.2.1 Insertion p.46; §2.2.2
  Selection p.48; §2.2.3 Exchange p.50 — exact matches. Sedgewick order-of-growth table p.187 and
  §1.4 p.172 — exact matches. Karumanchi Ch.10 pp.504–546 (Sorting), Ch.11 pp.547–589 (Searching),
  Ch.15 pp.640–684 (String Algorithms) — exact matches to the chapter map. Knuth Vol. 3 (not
  Vol. 1) is cited, per the KB's explicit rule.
- **Citation keys:** all five resolve in `Bibliography_base.bib` to the intended books (INV-5
  satisfied; no per-lecture `.bib`).
- **Handoff accuracy:** the quoted Week 7 promise ("Searching — linear versus binary, and the
  elementary sorts that put data in the order binary search needs") is verbatim from
  `07-linked-lists-doubly-applications.tex` l.787, and the Week 7 content summary (doubly list,
  two-link invariant, circular rings, list-backed stack/queue, polynomials) matches that deck.
- **Traces re-derived by hand and correct:** linear search on `[7,3,9,1,5,8]` for key 1 (4
  comparisons, index 3); the unsorted-binary-search failure trace (mid 2 → discard 3..5 → −1);
  insertion sort of `[5,2,4,6,1,3]` over two steps; selection sort over two steps including the
  `[1,2,4,6,5,3] → [1,2,3,6,5,4]` swap; one full bubble pass → `[2,4,5,1,3,6]`; counting sort's
  tally `0,1,2,2,1,1` and prefix sums `0,1,3,5,6,7` for `A=[4,2,2,5,3,3,1]`; the stable reverse
  scatter (`out[--count[A[i]]]`) including the empty slot for the absent value 0.
- **Stability claims:** insertion (shift only on `>`), bubble (swap only on strict `>`), counting
  (reverse scatter) all sound; selection's instability is demonstrated correctly by both
  `[2,2,1]` (l.810) and, as it happens, by the `[3,1,3,2]` prediction input (l.1127).
- **Code invariants and bounds:** lowerBound's half-open loop and `n`-when-absent return; isqrt's
  `(long long) mid * mid` cast placement; the `lo + (hi - lo)/2` overflow avoidance; counting
  sort's calloc-to-zero rationale and the `free`/`free` pair.
- **Overflow:** 0 overfull hbox and 0 overfull vbox in a clean recompile; 8 of the 9 `tabular`s
  have column specs matching their content (the exception is Issue 22); no frame carries more
  than two coloured boxes (INV-7); no `\pause`/`\only`/`\visible`/`\onslide` anywhere (INV-6); no
  doubled words or misspellings found by scan; British spelling ("neighbours") is consistent with
  weeks 3, 4, 6, 7, 12.
- **Arithmetic:** $\log_2 2000 \approx 11$ and $2000/11 \approx 180\times$; the $n,n\log n$,
  $\Theta(n+k)$ and $k=121 \ll n$ figures all check out.

---

## Recommended fix order

1. **Recompile once more with `xelatex` after `bibtex`** (Issue 1) — one command from 15 warnings
   and 14 `[?]`s to clean. Do this before anything else, since a re-ship is cheap.
2. **The three contradictions a student will catch in class** (Issues 2, 3, 7): "all three are
   Θ(n)", "only one with a linear best case", "0 swaps / exactly n−1 swaps".
3. **The drawn binary-search trace** (Issue 4) — pick one index convention and make labels,
   rectangles and the `mid` rule agree; state the key.
4. **The two wrong counts** (Issues 5, 9) and the **counting-sort slot assignment** — small edits,
   both on slides students will re-read.
5. Diagrams (Issues 8, 10, 11) and the two cost statements (Issues 6, 12), then the language pass.
