# Pedagogical Review: 14-deadlock.tex (CS502, Lecture 14)
**Date:** 2026-12-07
**Reviewer:** pedagogy-reviewer agent
**Source reviewed:** `Slides/CS502/14-deadlock.tex` @ 777 lines / 33 frames (title page + 30 `frame` + 2 `transitionslide`), PDF `14-deadlock.pdf` 33 pp., re-read after the post-review revision (frame 9 → 2×2 grid; p5, p10, p15–p18, p20–p25 regained definitions). Read-only: no file was modified.

## Summary
- **Content patterns followed:** 9/13
- **Patterns violated:** 0/13
- **Patterns partially applied:** 3/13 (Patterns 2, 9, 11) — **N/A:** 1/13 (Pattern 5, per the Beamer carve-out)
- **Deck-level checks (status after the final revision — see *Verification of the Final Revision*):**
  - mechanism→figure — **PASS** (was "pass with one frame defect": p10 and p24 both fixed)
  - claim titles — **PASS** (p18/p19 frictions fixed)
  - predict→reveal — **PASS** (p28/p29 now answers both questions it poses)
  - one running instance — **PARTIAL** (Act 5's opening scenario is still dropped after one frame; Act 6's avoidance instance remains the deck's strongest asset)
  - prose density — **PASS** (p24 is now a table — no frame whose densest element is a paragraph)
- **Deck-level assessment:** This is a genuinely well-built deck. The figure-first rebuild works: 28 of 31 teaching frames put a diagram, table, Gantt bar-set or definition grid at the centre, prose is reduced to a two-to-three sentence caption plus a page citation, and the claim titles read as a continuous argument (`Two processes can freeze while every lock is correct` → `With one instance per resource, a cycle is deadlock` → `An extra instance can break the cycle` → `P4's request is legal and still refused`). Nothing ships broken. The three things worth fixing are all local: the p10 figure contradicts its own claim, the p24 detection mechanism is taught by a vector soup in prose, and the Socratic reveal answers only the first of the two questions it poses. No pattern is violated; the partials are refinements, not repairs.

## Pattern-by-Pattern Assessment

### Pattern 1: Motivation Before Formalism
- **Status:** Followed
- **Evidence:** p2 (`We can exclude, order, limit, communicate — and still freeze`, l.43) names the failure class first and shows the four-response roadmap as a chain. p4 (l.79) gives the concrete printer/scanner freeze *before* the word "resource-allocation graph"; the formalism lands at p6 (l.137). The definition of a resource type is deferred to p5 (l.128: "A resource type has identical instances — printers, tape drives, memory frames, CPU cores") — i.e. after the scenario, not before it.
- **Recommendation:** None.
- **Severity:** —

### Pattern 2: Incremental Notation
- **Status:** Partially Applied
- **Evidence:** p6 (l.137) introduces four vertices plus two named edge types plus the dot-per-instance convention — at the guide's limit, and it now passes because l.157–159 defines each edge ("A request edge points at the resource; an assignment edge points at the holder") in the caption. The frame that still exceeds it is p18 (l.437), which lands **seven** new named objects in one frame: `Max`, `Allocation`, `Need`, `Available`, `Work`, plus `n` and `m` in the callout. The added glosses at l.455–458 ("Available is free, Max is the maximum claim, Allocation is what is held") help a lot, but the frame is still a five-array fan-out.
- **Recommendation:** Drop the `n processes, m types` callout (l.451) from p18 — p19's table already shows 5 processes × 3 types, and `n`/`m` are never used again in the deck — and move `n`/`m` to first use in prose on p19. That leaves five named objects on p18, introduced one at a time by the equation row before the Work/Available row.
- **Severity:** Low

### Pattern 3: Worked Example After Every Definition
- **Status:** Followed
- **Evidence:** RAG defined p6 → cycles p7, p8 immediately. Four conditions p9 (2×2 grid, each with a one-line plain-language gloss) → numeric instance p10 → prevention techniques p12–p16 (each an instantiated timeline or chain). Safety p17 → arrays p18 → data p19 → run p20 → request cases p21, p22. Detection p23 → scan p24. Recovery p25. No two consecutive definition frames without an example between them.
- **Recommendation:** None. Keep the p19 → p20 → p21/p22 ladder as-is; it is the deck's best stretch.
- **Severity:** —

### Pattern 4: Progressive Complexity
- **Status:** Followed
- **Evidence:** Concrete freeze (p4) → abstract vertex/edge language (p6) → single-instance cycle (p7) → multi-instance counterexample (p8) → the four conditions (p9) → a GATE-flavoured arithmetic instance (p10) → technique catalogue (p12–p16) → state-space (p17) → algorithm (p18–p22) → detection (p23–p24) → recovery (p25) → real-OS practice (p26) → the `n(k−1)+1` sufficiency bound (p27). Each step consumes the previous one.
- **Recommendation:** None.
- **Severity:** —

### Pattern 5: Fragment Reveals for Problem → Solution
- **Status:** N/A
- **Evidence:** Beamer deck with overlays banned repo-wide (`no-pause-beamer.md`); `grep` for `\pause`, `\only<`, `\uncover<` returns nothing. The problem→solution beat is routed to PREDICT→REVEAL (p28/p29), which is the sanctioned implementation.
- **Recommendation:** None — scored N/A, not a violation.
- **Severity:** —

### Pattern 6: Standout Slides at Conceptual Pivots
- **Status:** Followed (low note)
- **Evidence:** Two `\transitionslide` frames for 31 teaching frames: p3 (l.71) at the Unit-II-tools → deadlock pivot, p11 (l.260) at the model → handling pivot. The p11 text ("If we cannot prevent it, we can at least refuse to enter an unsafe state") is a textbook transition: it hands the student the reason the next act exists. Note that `\section{}` (l.76, l.265) produces nav entries but **no visible divider frame** — so those two transitions are the only dark frames in the deck.
- **Recommendation:** See Visual Rhythm. The avoidance → detection pivot (before p23) is the one uncovered seam; treat as optional (frame budget below).
- **Severity:** Low

### Pattern 7: Two-Slide Strategy for Dense Theorems
- **Status:** Followed
- **Evidence:** Banker's is spread over four frames by design: p18 structure + term glosses, p19 the data table with `Need` computed row by row, p20 the greedy finish order with the Work-growth strip beneath it, p21/p22 the two request cases. The four conditions frame (p9) is no longer a single overloaded theorem slide — the 2×2 grid gives each condition a headline + a plain-language line + the "break any one" verdict in a callout. No frame crams a theorem and all its definitions together.
- **Recommendation:** None.
- **Severity:** —

### Pattern 8: Semantic Color Usage
- **Status:** Followed
- **Evidence:** Consistent throughout and consistent with the KB's arrow/colour contract: green `positive` = safe/GRANT/`\good{safe}` (p20, p21), red `negative` = unsafe/WAIT/deadlock/refused/dashed-forbidden (p15, p16, p22, p24, p25), gold `cs-flow` = the operation under discussion (the four cycle edges on p7, all three wait-for edges on p23), neutral grey = blocked or context (`neutral!20` bars on p14/p15, `\muted{}` citations). The binary contrast in the P1/P4 pair is green-vs-red with identical skeletons — exactly right, and the titles differ (see Claim Titles).
- **Recommendation:** None.
- **Severity:** —

### Pattern 9: Box Hierarchy
- **Status:** Partially Applied
- **Evidence:** Seven blocks in the deck, all the plain blue `block`: `What we can already do` (l.47), `Algorithm` (l.591), `Question` (l.697), `Key sentence` (l.713), `Necessary conditions` / `Four responses` (l.722, l.729), `Reading for next time` (l.749). Zero `exampleblock`, zero `alertblock`. Two of these are semantically not generic information: p29's "Key sentence" is the lecture's takeaway (the header documents `alertblock` = gold key takeaway/caution), and p28's `Question` is a prompt, not a definition. Because every box looks identical, a student cannot tell at a glance which box is the thing to memorise.
- **Recommendation:** Promote p29's `Key sentence` to `alertblock` (gold) and p28's `Question` to `alertblock` as well. Both are one-line environment swaps; no frame count, no layout change.
- **Severity:** Low

### Pattern 10: Box Fatigue (Per-Slide)
- **Status:** Followed
- **Evidence:** Maximum block count on any frame is 2 (p30's two-column recap, l.722/l.729). Every other frame carries 0–1 block. The gold `cs-callout` shapes inside the figures (p4, p6, p7, p9, p10, p13, p16, p17, p23, p25, p26) are figure elements, not block environments, and they carry the slide's one sentence — they earn their place.
- **Recommendation:** None.
- **Severity:** —

### Pattern 11: Socratic Embedding
- **Status:** Partially Applied
- **Evidence:** One Socratic Check in the deck, correctly implemented as two frames: p28 (l.695) asks with **no answer printed**, p29 (l.705) answers. Numbering is deck-local (unnumbered, so no "Check 5 in a deck with one check" defect). Two issues: (a) the count is 1 against a target of 2–3, so the deck is a dialogue only in its last third — the whole prevention act (p12–p16) is delivered as assertions; (b) **Q2 is not answered.** p28 asks "Can an unsafe state always be recognised before deadlock happens?" p29 answers "Unsafe is not deadlock: no safe sequence is guaranteed" — which answers *is unsafe deadlock*, not *can unsafe be recognised*. A student who commits to the second question gets no verdict, and the honest verdict is the interesting one: yes, the safety algorithm decides it exactly *if* every maximum claim is declared in advance, which is why avoidance needs a priori maxima (a point the deck makes at p17, l.425–429).
- **Recommendation:** On p29, replace bullet 2 with two lines: "Yes — if every maximum claim is known, the safety algorithm decides it exactly; that is why avoidance needs Max up front." / "But 'unsafe' predicts risk, not deadlock: no safe sequence is guaranteed." That answers both asked questions and re-uses the `safe sequence` term the revision just added on p17. If a second check is wanted, p10's "Is the system deadlocked?" prompt (see below) is a candidate to promote, but that costs nothing extra only if it becomes a question frame — do not add frames for this (see guardrail).
- **Severity:** Medium (the unanswered question is a real comprehension gap; the count is Low)

### Pattern 12: Visual-First for Complex Concepts
- **Status:** Followed
- **Evidence:** The strongest dimension of this deck. Every mechanism has a picture before or with its notation: RAG (p6) is a graph before `P1 → R1 → P2 → R2 → P1` is written (p7); cycle-vs-deadlock is drawn twice with the same coordinates so the only change is the extra dot (p7 → p8 — a genuinely elegant pair); the four conditions are a 2×2 definition grid, which the review guide explicitly counts as a figure (p9); prevention techniques are timelines and chains (p14, p15, p16) rather than bullet lists; safety is nested ellipses, not a paragraph (p17); the wait-for graph collapses the RAG visually (p23). The KB Visual Grammar's "scheduling policy → Gantt bars on a shared time axis" row is honoured literally on p14/p15 (shared `time` axis, arrival marked, bars labelled).
- **Recommendation:** None, except p10 (below) where the figure stops short of carrying the argument.
- **Severity:** —

### Pattern 13: Two-Column Definition Comparisons
- **Status:** Followed
- **Evidence:** Side-by-side used where the comparison *is* the point: p2 (what we can do / the exception), p17 (state-space ellipse / definition), p24 (algorithm block / trace), p26 (application vs kernel resources lanes), p30 (conditions / responses). The P1-vs-P4 request pair (p21/p22) is deliberately sequential rather than side-by-side, and that is the right call: each is a full four-number worked run, not a definition — squeezing them into two columns would shrink both below the `\footnotesize` floor. Their claim titles carry the contrast, so CLAIM TITLES owns that pair and this pattern does not re-report it.
- **Recommendation:** None.
- **Severity:** —

## Deck-Level Analysis

### Mechanism → Figure
**PASS with one frame defect.**

Checked against the KB `Visual Grammar` table (`.claude/rules/knowledge-base-CS502.md`, l.198–224). Concept classes in this lecture: deadlock graph / RAG, wait-for graph, scheduling-style timelines, state-space, algorithm trace. All are present as figures, and all use the approved house vocabulary (`cs-node`, `cs-arrow`, `cs-flow`, `cs-callout`, `cs-bar`) rather than hand-drawn rectangles, so rule 2 (fixed arrow semantics) and rule 3 (colour carries meaning) are satisfied.

- **p10 (l.236) fails rule 4 — "a figure must carry the argument."** The frame's claim is `Free = total − held: zero free …`, i.e. held = 3, free = 0. The figure draws `resource type R` with three blue instance dots **inside** the box and three request arrows labelled `wants`; there are no assignment edges and no `holds` labels anywhere. Under the deck's own convention (p6 defines a dot in the rectangle as an instance, and assignment edges as the holder link), three dots with no assignment edges read as three **free** instances — the exact opposite of the callout `free = 3 − 3 = 0`. The frame now explicitly asks "Check: P1 holds 1 and wants 2 …" (l.256) and the reader cannot check anything: the held counts live only in the caption. Removing the prose leaves the idea illegible *and* misleading.
  - Fix (no new frame): mirror p4's vocabulary — draw three assignment edges from the resource to each process labelled `holds`, then three request edges labelled `wants 2` / `wants 1` / `wants 1`, and mark the dots held vs free (as p8 already does with one filled + one hollow dot). Then `free = 0` becomes visible, not asserted.
- **p24 (l.587)** is the second-order case: the detection mechanism's state (which processes hold what, which request what) is given as a prose run of vectors. The Work-growth strip shows only the *outcome* of the scan, not the state being scanned. Counted once, under Prose Density, because the fix is the same.

**KB gap (not a deck defect):** the Visual Grammar row `Page tables / TLB / deadlock graph → use the templates/tikz-snippets/ families` names families that do not exist — `templates/tikz-snippets/` contains no deadlock/RAG snippet (`ls` shows `dag-basic`, `cs-memory-stack-heap`, `timeline`, … and no resource-allocation-graph family). The deck's inline TikZ is therefore the only available implementation, and it is a correct one. This should be logged against the KB, not the deck.

### Claim Titles
**PASS.** Read in order, the titles give the lecture's argument, and the genre prefixes are almost all carrying a claim after them:

`We can exclude, order, limit, communicate — and still freeze` → `Two processes can freeze while every lock is correct` → `A resource is requested, used, then released` → `The resource-allocation graph makes the wait visible` → `With one instance per resource, a cycle is deadlock` → `An extra instance can break the cycle` → `Deadlock needs all four conditions at once` → `Free = total − held: zero free and every want positive is deadlock` → `Four responses trade restriction against runtime cost` → `Spooling removes the exclusive hold on the printer` → `All-or-nothing kills hold-and-wait but idles resources` → `Preemption works only when the state can be saved` → `Ordering resources makes a backward request impossible` → `Safety is a guarantee about the future, not the present` → `Banker's algorithm is four arrays and one subtraction` → `The classic state: Need = Max − Allocation` → `A greedy finish order proves the state safe` → `P1's request passes all three checks` → `P4's request is legal and still refused` → `Collapse the RAG to a wait-for graph` → `A Banker-style scan finds deadlock with multiple instances` → `Recovery is abort or preempt, then choose a victim` → `General-purpose OSes ignore application deadlock` → `n(k−1)+1 instances guarantee progress` → `Socratic Check: can a safe state become unsafe?` → `Answer: safe can become unsafe; unsafe is not yet deadlock`.

Two low-severity frictions:
- **p18 (l.437) — "four arrays" against a five-box figure.** The diagram gives `Max`, `Allocation`, `Need`, `Available` *and* `Work` identical `cs-node` styling, so the count in the title contradicts the count on screen. Silberschatz's four arrays are the first four (`Work`/`Finish` are algorithm locals). Either retitle (`Banker's algorithm is five vectors and one subtraction`) or restyle `Work` as a local (dashed border) so the figure agrees with the title.
- **p19 (l.462) — "The classic state: Need = Max − Allocation".** This is a formula label, and it repeats the mechanism p18 just stated; it does not say what the table is *for*. A claim would be: `This table is the state the safety check must prove safe` — which then sets up p20's "A greedy finish order proves the state safe" as the payoff.

### Predict → Reveal
**PASS (structural test).** p28 (l.695) asks and prints no answer; the answer frame p29 (l.705) follows. No overlays were used to fake it (`grep` for `\pause`/`\only<` returns nothing), which is the only legal implementation here. Numbering is deck-local: the single check is unnumbered, so there is no "Check 5 with one check" defect.

Two calibration notes, neither a violation:
- **p10's "Is the system deadlocked? … so yes" (l.256) is a worked example, not prediction evidence.** The question and its answer sit on the same frame. Per the guide: a question that keeps its answer visible is fine, but it does not count toward this deck's prediction teaching. Do not cite it as such.
- The reveal's *content* under-delivers on Q2 — reported once, under Pattern 11.

### One Running Instance
**PARTIAL.** The deck runs on two solid instances and one weak seam.

- **Act 6 avoidance — strong, and the model for the rest of the deck.** The P0–P4 / (A,B,C) state opens at p19 as a full table, is consumed by p20 (safe sequence `P1, P3, P4, P0, P2`), and is re-consumed by p21 (P1's `(1,0,2)` request granted) and p22 (P4's `(3,3,0)` request refused with the post-grant Available `(0,0,2)`). The same five processes, the same three resource types, four frames, arithmetic verified: Allocation sums `(7,2,5)` + Available `(3,3,2)` = `(10,5,7)`; every Work increment in p20 checks out; the P4 refusal is genuine (post-grant Need `(1,0,1)` exceeds `(0,0,2)` on A). This is exactly the "one concrete scenario carries the act" property.
- **Act 5 model — the seam.** The printer/scanner freeze (p4) is the act's opening scenario and the first mechanism figure uses it — but it is **abandoned one frame later** at p6, which switches to abstract `P1`/`P2` with `R1`/`R2`, and Act 5's remaining mechanism frames (p6–p8) all run on the abstract pair. The real-world device returns only much later, at p13 (spooling, now with three processes and a spooler). A student reading p4 gets "printer + scanner"; reading p7 gets "P1 → R1 → P2 → R2 → P1" and has to reconstruct that this is the same story with the device names stripped. The pair is otherwise excellent (identical coordinates p6→p7→p8, with the only change being the extra dot), so the fix is cheap.
  - Recommendation: add one clause to p7's caption, not a frame — *"the same freeze, with the devices renamed R1 and R2"* — or better, keep the printer/scanner *names* on the `R1`/`R2` boxes for one more frame and only abstract at p8. (Whether `P1` on p4 is the same process as `P1` on p6 is an identity question, reported once under Notation Consistency.)
- **Act 6 prevention — five micro-instances, by design, and therefore not a violation.** p13 spooler, p14 `R1–R3` all-at-once vs incremental, p15 `R1`/`R2` preemption, p16 `R0–R3` ordering. Prevention is one technique per necessary condition, so each frame needs its own object; the frames are also visually distinct. This is the legitimate case of "where a topic genuinely needs a canonical instance per mechanism", and I am not flagging it.
- **Act 6 detection — a third instance, now scaffolded but still unscaffolded as a *table*.** p24's state is new (three processes, two resource types, `Available (0,0)`), which is fine and unavoidable, and the revision correctly added the data in prose (l.613–615). It is no longer unverifiable: P3 holds `(1,1)` wants `(0,0)` → Work `(0,0)` → P3 finishes → Work `(1,1)` → P1 `(0,1)`, then P2 `(1,0)`. But the numbers arrive as a paragraph, which is the p24 density finding below.

### Prose Density
**PASS except p24.** Judged from the 100 dpi render, not from word counts.

The densest frames are, correctly, **code, tables and derivations**: p19's 10-column `Need` table, p20's five-row Work table plus the badge strip, p18's equation row. Those are dense *and* legible at `\footnotesize` — that is the right kind of density. Frames p11 (transition) and p28 (question) are the visually emptiest, which is also right for their job. No frame anywhere is a bulleted wall. Two-to-three-sentence caption + `\muted{}` page citation is the deck-wide rhythm, and it is consistent.

The one exception is **p24 (l.587 / render p.24)**. Its body is a single paragraph of seven vectors:

> `Available (0,0); P1 holds (1,0) wants (0,1); P2 holds (0,1) wants (1,0); P3 holds (1,1) wants (0,0). P3 finishes, Work grows to (1,1): no deadlock. If P3 requests (1,0), nothing fits: deadlock.`

This is the frame whose *mechanism* — the detection scan over a state — is carried by prose, with a four-box Work strip standing in for the outcome. It is the only paragraph in the deck that a figure should replace, and replacing it also restores Visual-Grammar compliance (same fix, counted once). Fix: a four-row `Request` / `Allocation` table in the right column (the same shape as p19, 3 columns instead of 10), with the Work strip beneath it — the deck already owns this table idiom two frames earlier, so it costs no new vocabulary. If the table will not fit beside the `Algorithm` block, demote the block to a caption line: the algorithm text is one sentence and the table is the mechanism.

### Narrative Arc
Strong, and unusually honest about failure modes. Act 5: *correct tools can still freeze* → *here is the shape of the freeze* → *here is what a cycle does and does not prove* → *all four conditions are needed* → *here is the arithmetic*. Act 6: *four responses, each buying safety with a cost* → *prevention, one condition at a time, each with its limit* → *if you cannot prevent, refuse unsafe states* → *the safety algorithm on one state* → *when a legal request is still refused* → *detection when prevention is too expensive* → *recovery and victim choice* → *what real OSes actually do* → *the sufficiency bound* → *recap*.

The closing loop is *almost* complete. p2's claim is that every tool so far assumed progress; p30's gold line is `Model the wait, then choose your restriction.` That is a good rule, but it answers "what should I do?" and not the opening's question, which was "why did none of my Unit II tools prevent this?". A single clause on p30 would close it — e.g. *"Mutex, semaphores and monitors cannot prevent deadlock: they only make the wait safe. Deadlock is a property of the wait graph, so you must model the graph."* That is a content edit to an existing frame, not a new frame.

### Pacing
Mostly good, one six-frame run.
- Consecutive theory/technique frames without a numeric worked example: **p12 → p17** is six frames (four responses, spooling, all-or-nothing, preemption, ordering, safety) before the p19 table. The review guide's ceiling is 3–4. In mitigation, each of those six carries its own figure and several carry a timeline (so the run does not *feel* heavy), and p16's ordering frame now includes the concrete `hold R2 → ask for R4, never R1` instance.
- The rest of the deck breathes properly: dense table (p19/p20) → paired worked cases (p21/p22) → graph (p23) → algorithm+strip (p24) → tree (p25) → two-lane comparison (p26) → bound (p27) → question (p28) → answer (p29) → recap (p30).
- Recommendation: do **not** add a frame here. The cheapest de-loading is to move p16 (ordering) to immediately after p13 (spooling), so the four *prevention* techniques sit together and p17 (safety) opens the avoidance act — same 33 frames, and the run of six becomes a run of four plus a short avoidance act that starts on a state diagram.
- Not double-counted with Prose Density (per the guide), and p24's density is not re-scored here.

### Visual Rhythm
- **Standout slides are too sparse for 33 frames.** Two `\transitionslide` frames (p3, p11) means one break per ~15 frames against a target of every 5–8. The whole of Act 6 (p12–p33, 22 frames) is a single unbroken dark-free stretch containing five distinct sub-acts: prevention (p12–p16), avoidance (p17–p22), detection (p23–p24), recovery (p25), consolidation (p26–p31).
- The two `\section{}` calls (l.76, l.265) do **not** render a divider frame — they only create PDF bookmarks. So the deck has no visible act marker at all beyond the two transitions, which is why 22 frames read as one act.
- Recommendation (guardrail applied): add **one** `\transitionslide` before p23, at the avoidance→detection seam, carrying the claim *"A safe-state check needs every maximum claim in advance. Detection needs no promises at all — only a graph to search."* That is 34 frames = +3% on the planned 33, inside `/create-lecture` constraint 12's ±5% window, so **no merge is required to pay for it**. If you prefer to stay at exactly 33, the merge candidate is p9's four-condition grid into p10 — but I would not do that; p9 is now the deck's cleanest definition frame and p10 needs the room for its figure fix. Grow to 34 instead.
- Text-vs-visual balance is otherwise excellent: 28 of 31 teaching frames are figure/table/grid-led, with no frame that is only bullets.

### Notation Consistency
Checked against the KB's `Notation Registry` and `Symbol Reference`. Largely compliant:
- Processes: `P1`, `P2`, `P0`–`P4` — capitalised, never lowercase. ✓
- Deadlock matrices: `Available`, `Max`, `Allocation`, `Need` capitalised as named objects, and `Need = Max − Allocation` ✓ (p19 heading + l.455 code line); `Work` capitalised consistently ✓.
- Resource types: `R1`, `R2`, `R_j`, `R0`–`R3`, `R` ✓; `W_j` for instance count is introduced once (l.115) and never reused — either register it or drop it (Low).
- KB term "RAG" used from p26 onward and spelled out on p6 ✓.

**Two findings:**
1. **Label reuse across instances (Medium).** `P1`, `P2`, `P3` mean different objects on different frames. `P1`/`P2` are the printer/scanner pair on p4, then an unrelated pair on p6–p8. Worse, `P3` is a row in the P0–P4 table on p19–p22 (Allocation `(2,1,1)`, Need `(0,1,1)`) and then, two frames later on **p24**, a process that "holds `(1,1)` wants `(0,0)`" in a different state. A student who has just spent four frames with the P0–P4 table will carry `P3 = Need (0,1,1)` into the detection algorithm and fail to reproduce Work `(0,0) → (1,1)`. Fix: give the p24 instance its own letters (`Q1, Q2, Q3`) or state explicitly at p24 that these are three new processes; and add the "devices renamed" clause at p7 (p4→p6) noted under One Running Instance. (The `P1`-identity question between p4 and p6 is reported **here only**, per the guide's scope rule.)
2. **`Need` vs `request` on the two algorithms (Medium).** p18's safety check finishes "a process whose **Need** fits" (max-claim residual); p24's detection scan finishes "any process whose **request** ≤ `Work`" (current outstanding request). Both are correct in Silberschatz, but the deck never says *why* the quantity differs, and p24's title (`A Banker-style scan…`) invites the student to blur them — which is precisely the exam trap (avoidance uses declared maxima; detection uses actual requests). Fix: one clause on p24 — *"detection uses each process's current request, not its maximum claim — that is the only difference from the safety check."*

### Student Concerns / Pre-empting Objections
This is where the deck is strongest, and the revision improved it further. Each mechanism states where it breaks: spooling fails for a tape drive or a file write (p13); all-or-nothing idles resources and starves large requests (p14); preemption fails for a printer mid-job and can starve the victim (p15); ordering is explicitly tied to the dining-philosophers trick (p16); avoidance needs maximum claims *in advance* (p17); a legal request can still be refused (p22); detection needs multiple-instance machinery because the wait-for graph is insufficient (p23); the safety check is greedy and "greed is safe here" (p20). The `safe ⇒ no deadlock; unsafe ⇏ deadlock` key sentence (p29) pre-empts the single most common misreading.

Residual student questions, none fatal:
- *"When is a multi-instance cycle actually deadlock?"* p8 says a cycle is "only a warning" with multiple instances, and the answer (you need the detection scan) arrives eleven frames later at p23 with no forward pointer. One clause on p8 ("whether it is deadlock then needs the scan in §7.6") would hold the thread.
- *"Why is `unsafe` not `deadlock`?"* p17 asserts it in the ellipse (the red dot sits inside `unsafe` but outside `safe`), which is exactly right visually — but the frame's prose says "unsafe states *may* deadlock" and never says why. The p29 answer supplies it. Consider hoisting that one clause to p17.
- *GATE escalation:* the deck carries three exam-facing prompts ("Exam habit: draw the graph, then look for a directed cycle" l.183; "that subtraction is where most exam mistakes happen" l.481; "Exam answer: name all four strategies…" l.665), but no labelled past-year/GATE-pattern item. p10 is the closest (a `free = total − held` instance) and would be the natural home for one 2-mark GATE-style item. This is a paper-trail suggestion, not a pattern violation — the KB's "plain → trace → GATE variant" ladder is otherwise present.

## Critical Recommendations (top 4)

> **STATUS after the final revision (2026-12-07, 23:43): all four are resolved.** See *Verification of the Final Revision* below for the re-check, and *Remaining Pedagogy Defects* for what is actually still open. This list is retained for the record only.

1. **Fix p10's figure so it can carry its own claim (l.236, render p.10).** The frame says `free = 3 − 3 = 0` but draws three unassigned dots with only `wants` arrows, which reads as three free instances — the figure contradicts the title under the deck's own dot/edge convention. Add three `holds` assignment edges and mark held vs free dots as p8 already does. No frame change; this is the only frame in the deck that fails the "removing the prose leaves the idea legible" test.
2. **Replace p24's vector paragraph with a small Request/Allocation table (l.587, render p.24).** It is simultaneously the deck's only prose-density defect and the only mechanism whose state is not visualised. Reuse p19's table idiom (4 rows × 2 columns + Available + Work strip). Counted once, under Prose Density.
3. **Answer the second Socratic question on p29 (l.705).** "Can an unsafe state always be recognised before deadlock happens?" currently gets an answer to a different question. Two lines: *yes, exactly, if maximum claims are known — which is why avoidance needs `Max`* / *but unsafe predicts risk, not deadlock.* Low-risk edit to an existing frame; closes the lecture's one comprehension gap.
4. **Resolve the label collisions (p24 `P3` vs the P0–P4 table; p4→p6 `P1`/`P2`), and distinguish `Need` from `request` in one clause on p24.** One sentence each; this is the difference between a student who can reproduce the detection trace and one who cannot.

**Optional, inside the frame budget (guardrail):** one `\transitionslide` before p23 (avoidance → detection) takes the deck to 34/33 = +3%, inside constraint 12's ±5%, so no merge is required. Preferred cheaper alternatives, in order: promote p29's `Key sentence` and p28's `Question` to `alertblock` (visual hierarchy, zero frames); retitle p19 to a claim; add one clause to p30 closing the p2 motivator; move p16 next to p13 to shorten the six-frame definitional run. Retitle p18 if you keep five boxes in its figure (`four arrays` vs five drawn).

---

## META — checks that fired falsely, were inapplicable, or were resolved by the revision

1. **Pattern 5 (fragment reveals) — N/A, not a failure.** Beamer deck, overlays banned repo-wide, `\pause`/`\only<`/`\uncover<` all absent. Scored N/A per the guide's explicit Beamer carve-out; the problem→solution beat is correctly routed to the two-frame check at p28/p29.
2. **Pattern 13 did not re-report the P1/P4 comparison pair.** p21/p22 have identical skeletons and opposite verdicts, which is Pattern 13's red flag, but the guide assigns that pair to CLAIM TITLES when titles already carry the contrast — they do (`P1's request passes all three checks` / `P4's request is legal and still refused`). No triple-report.
3. **One Running Instance did *not* re-report identity drift.** The guide's scope note puts "is `P1` the same process on two frames" under Notation Consistency. It is reported once, there (finding 1).
4. **Prevention's five micro-instances were deliberately not flagged** under One Running Instance: prevention is one technique per necessary condition, so each frame needs its own object. Flagging it would be a false positive.
5. **p10's "Is the system deadlocked? … so yes" is not predict→reveal evidence.** The answer is printed on the same frame, which makes it a worked example (fine, and it now reads well) — but it must not be counted toward the deck's prediction teaching. Flagged as a calibration note, not a defect.
6. **p9's 2×2 grid was *not* flagged as "no figure".** The guide explicitly accepts a well-built 2×2 definition table as a mechanism visual; each of the four cells now carries a plain-language line, so it qualifies.
7. **`\section{}` produces no divider frame in this theme.** Two `\section` calls (l.76, l.265) create PDF bookmarks only; the deck's *visible* standout frames are the two `\transitionslide`s. The Visual Rhythm finding is therefore about transitions, not about `\section` frequency — a check that would have mis-scored this deck had it counted `\section` occurrences.
8. **KB gap, not a deck defect:** Visual Grammar's `deadlock graph → templates/tikz-snippets/ families` row names a family that does not exist in `templates/tikz-snippets/` (no RAG/deadlock snippet). The deck's inline `cs-node` TikZ is a correct, house-compliant implementation; log this against the KB.
9. **Revision reconciliation (post-review re-read).** The 2×2 four-conditions grid and the regained definitions (p5 instance list, p10 "Check:" prompt, p18 array glosses, p20 "safe sequence" + greed clause, p24 data vectors, p25 victim criteria, p23 detection triggers) were all re-scored against the current PDF, not the earlier render. Net effect: Pattern 7 and Pattern 12 strengthened, Pattern 2's severity dropped (p6 now defines its edge types), and the p24 finding changed from "unverifiable instance" to "verifiable but prosaic" — it is now a density/visualisation issue, not a correctness one.
10. **One description/artifact mismatch, flagged for the author:** the revision was described as regaining "definitions/details (GATE question …)". `grep -n "GATE"` on the current source returns **zero** hits — the exam-facing material is present as `Exam habit` (l.183), `most exam mistakes` (l.481) and `Exam answer` (l.665), plus the new "Check: … Is the system deadlocked?" on p10 (l.256). If a labelled GATE item was intended, it is not in this file; if the intent was the p10 check, it is there but unlabelled. Not scored either way — recorded so the claim is not mistaken for a review miss.

---

## Verification of the Final Revision

Re-read against the current source (`Slides/CS502/14-deadlock.tex`, 791 lines, mtime 23:43) and a fresh 100 dpi raster of all 33 pages of `14-deadlock.pdf` (33 pp., 23:43). None of the four fixes regressed anything, and no fix bought its frame at the cost of another.

| # | Fix claimed | Verified in the render | Verdict |
|---|---|---|---|
| 1 | **p10** now draws assignment arrows with "needs N more", no free-looking dots | `resource type R: 3 instances` with three **filled** dots and three assignment arrows into `P1: holds 1 / needs 2 more`, `P2: holds 1 / needs 1 more`, `P3: holds 1 / needs 1 more` (l.236–252). Caption now states the reading: "every instance is assigned (three arrows, no free dot), and every process needs more. No process can finish, so the system is deadlocked." The figure alone now yields `free = 3 − 3 = 0`. **Bonus:** filled-dot = assigned vs hollow-dot = free is now a stated, deck-wide convention (p8's hollow dot, p10's three filled dots), which the earlier version only implied. | **FIXED** — this frame no longer fails the "removing the prose leaves the idea legible" test. |
| 2 | **p24** vectors are a table plus an outcome | `Holds` / `Requests` table, 3 rows + `Available = (0,0)` footer (l.611–620), Work strip beside it, prose down to two clauses. Arithmetic re-verified from the table: totals A = 2, B = 2; `Work (0,0) → P3 Request (0,0) → Work (1,1) → P1 (0,1) → P2 (1,0)`; the counterfactual `P3 Request (1,0)` fits nothing. The block's key term is now capitalised `Request`, matching the column header. Densest element is now a **table**, i.e. the right kind of density. | **FIXED** — Prose Density and mechanism→figure both clear on this frame; the deck now has no paragraph-carried mechanism. |
| 3 | **p29** answers Q2 with the max-claim / recognition point | Three bullets, the middle one: "Not always: recognising an unsafe state needs every process's maximum claim in advance, so an OS that does not demand it cannot check." That is a direct, correct answer to p28's second question, and it ties back to p17's "with the process set fixed" clause. The `safe ⇒ no deadlock; unsafe ⇏ deadlock` key sentence is retained. | **FIXED** — predict→reveal now delivers on both questions it asks, not one. |
| 4 | **p18/p19** titles tightened | p18 → `Banker's algorithm: four arrays, one subtraction, one Work vector` (resolves the four-vs-five friction by naming `Work` a *vector*, and the arrow now carries no overlapping label — the earlier `initialise`/arrow collision is gone). p19 → `Compute Need row by row; the subtraction is where errors start`, which states the claim *and* keeps the exam warning the previous title had buried in the caption. | **FIXED** — title/figure friction gone; the titles still read as an argument in sequence. |

**Bonus improvements observed in the same pass (not requested, all correct):** p20 now says the safe sequence "is not unique: either P1 or P3 could start" and justifies greed — verified: from `Work (3,3,2)` only P1 `(1,2,2)` and P3 `(0,1,1)` fit. p22 now lists all five `Need` vectors against the post-grant Available, closing the gap where only three were shown. p27 adds the necessary caveat that `n(k−1)+1` is "a single-type bound; it does not compose across resource types" (true, and Silberschatz's statement is single-type). p17 adds "with the process set fixed". p26 names the ostrich algorithm. p6's caption defines both edge directions. Citations were tightened to the KB's recorded ranges (p8 → §7.2 p. 289, p23/p24 → §7.6 pp. 301–303; p21 → §7.5 pp. 298–300) — all inside the index's §7.2/§7.5/§7.6 spans, though exact-page accuracy is a `/verify-claims` question, not a pedagogy one.

**No regressions:** still 33 frames (30 `frame` + title page + 2 `transitionslide`), still no overlays (`\pause`/`\only<`/`\uncover<` absent), still ≤ 2 blocks per frame and 7 blocks deck-wide, no figure left without a caption, and the new p24 table and Work strip do not collide at `\footnotesize`.

## Remaining Pedagogy Defects

After the final revision the deck has **no high-severity and no medium-severity pedagogy defect, and no pattern violation.** Seven low-severity refinements remain, listed in the order I would spend effort. None blocks teaching the deck as it stands.

1. **`P1`/`P2`/`P3` still denote different objects in the two worked instances (Low, the one I would fix).** `P3` is a row in the P0–P4 table on p19–p22 (Allocation `(2,1,1)`, Need `(0,1,1)`, three resource types) and then, one frame later on p24, a process holding `(1,1)` in a two-resource state. p24's new table makes the reuse *more* visible than before, because it now prints `P1`/`P2`/`P3` with explicit vectors a frame after the same letters meant something else. A student carrying `P3 = Need (0,1,1)` into the detection trace cannot reproduce `Work (0,0) → (1,1)`. Fix: `Q1, Q2, Q3` on p24, or one clause — "three new processes, two resource types".
2. **Three words for the same quantity, one of them new (Low).** `Allocation` (p19–p22) → `Holds` (p24's column header) → and on p10 the boxes say "holds 1 / **needs** 2 more" while that frame's own title and callout say "**request**". So p10 is internally inconsistent (request vs needs) and "needs" is one letter from the formal `Need` of p18–p22, which means something else (max-claim residual). Fix: p10's boxes → "requests 2 more"; p24's column → `Allocation` (or `Held`), matching the block's own "adding its allocation" and the KB registry's mandated `Allocation`.
3. **The `Request`-vs-`Need` distinction is visible but never stated (Low).** p24's scan finishes a process whose *current* `Request` fits, where p18–p20's safety check finishes one whose *maximum-claim residual* `Need` fits. Both are right in Silberschatz; the table now shows the difference, but nothing says why the two algorithms look at different quantities — and p24's title still says "Banker-style", which invites the blur. One clause on p24 would close it.
4. **Pattern 9 — box hierarchy is flat (Low).** All seven blocks are the plain blue `block`. p29's `Key sentence` is the lecture's takeaway and p28's `Question` is a prompt; both should be `alertblock` (gold), which the header documents as the takeaway/caution colour. Two environment swaps, zero frames, zero layout risk.
5. **Pattern 11 — one Socratic check against a 2–3 target (Low).** The dialogue is confined to the last third; the whole prevention act (p12–p16) remains assertion-only. Acceptable for a 45-minute session, but if a second check is ever added it should go in prevention (e.g. "spooling removed the printer — why can it not remove a tape drive?"), where the deck currently makes a claim the student never has to test.
6. **Pattern 2 — p18 still lands five arrays plus `n` and `m` on one frame (Low).** The fix already identified remains available and untouched: drop the `n processes, m types` callout (never used again) and let p19's 5 × 3 table supply `n` and `m` by inspection.
7. **Visual rhythm and the Act 5 seam (Low, two cosmetic-structural items).** Act 6 is still 22 frames with no division between its five sub-acts (2 standout frames per 33); the optional divider before p23 remains +3%, inside constraint 12. And p4's printer/scanner is still replaced at p6 by `R1`/`R2` with no "same freeze, devices renamed" clause — the deck's one remaining running-instance seam.

**Out of scope for this reviewer (visual audit, listed only so they are not lost):** p8's hollow free dot overlaps the `R2` label (`○R2`); p23's `cycle ⇔ deadlock` callout sits on top of the P3→P1 edge and hides its arrowhead, so the closing edge's direction cannot be read; p25's `choose victim` and `roll back` boxes touch, crushing the arrow between them. None of these affects the pedagogy; all three are one-line coordinate fixes.
