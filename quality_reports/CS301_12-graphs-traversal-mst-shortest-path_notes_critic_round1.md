# Notes Critic — Round 1 (manual-fallback)

**Artifact under review:** `Notes/CS301/12-graphs-traversal-mst-shortest-path-notes.tex`
**Gold standard:** `Slides/CS301/12-graphs-traversal-mst-shortest-path.tex`
**Mode:** manual-fallback — the `notes-critic` subagent was unavailable in this
session, so the critic protocol below was executed in-line by the generating
agent against the five hard gates in `.claude/skills/qa-notes/SKILL.md`.
**Date:** 2026-12-04

## Gate-by-gate verdict (round 1)

| Gate | Verdict | Evidence |
|------|---------|----------|
| Content parity | **FAIL** (1 finding) | 47 of 48 titled frames fully represented; frame 1's six numbered questions were summarised in prose ("one graph, six questions") but never enumerated. `grep` for the six question stems found none. |
| No invention | PASS | Every factual claim traces to a frame, an expanded derivation step, or a verified recomputation (see Annex A). Two additions are sanctioned by `/lecture-notes`: per-section "Read alongside" pointers, and Exercise 1's genuinely new five-vertex graph. |
| Citation parity | **FAIL** (2 findings) | Notes held 10 `\cite` commands vs. the deck's 9: the deck's `\cite[Ch.~8, pp.~409--425 (PDF)]` (Kruskal/DSU) was missing, one duplicate `\cite[Ch.~6]{HorowitzSahni...}` and one duplicate `\cite[Ch.~6--7]{Aho...}` had been added in §12.1/§12.8, and 6 of the remaining cites had lost their optional locator argument. |
| Notation fidelity | PASS | `$n$`, `$m$`, `$\deg(v)$`, `$G=(V,E)$`, `\texttt{key[v]}`, `\texttt{d[v]}`, `\texttt{dist[v]}`, `\texttt{parent[v]}`, `\texttt{adj[v]}`, `\texttt{NULL}`, 0-based indexing all match the deck 1:1; `\log` is an operator everywhere (no bare italic `log`). |
| Textbook-page honesty | PASS | The 9 cited locators are inherited verbatim from the deck: Sedgewick §4.1 p.518 / §4.3 p.604 / §4.4 p.638 (all section-start pages in the built `Sedgewick2011/index.md`); Karumanchi Ch.9 pp.426–503 (PDF) / Ch.8 pp.409–425 (PDF) (chapter ranges in the built `Karumanchi2017/index.md`); Horowitz & Sahni Ch.6 and Aho–Hopcroft–Ullman Ch.6–7 at chapter level only. One added reading pointer (§12.8.1: Sedgewick §4.2, p.566) also traces to a listed section start and asserts no more than "general treatment". |

## Findings

### Critical

**C1 — Frame 1's six questions not enumerated.** `/lecture-notes` Phase 2 forbids
keeping presentation frames as headings, but the *content* of "Today's Six
Questions" is the chapter's contract with the reader and must survive folding.
Fixed by inserting an ordered list of the six questions, each mapped to the
section that answers it.

**C2 — Nine section cross-references pointed at the wrong section.** The Notes
regroup the deck's seven acts into eight numbered sections (vocabulary,
representations, BFS, DFS, MST, shortest paths, course close), so every
"Section~12.x" written against the deck's act numbering was off by one from
§12.6 onward. Affected: `12.7→12.8`, `12.6→12.7`, `12.3/12.4→12.4/12.5`,
`12.5→12.6`, `12.6→12.7`, `12.5.2→12.6.2`, `12.6.5→12.7.5`, `12.5→12.6`,
`12.4.4→12.5.4`.

### Major

**M1 — Bellman–Ford pass count wrong in the Exercise 5 solution.** The text
claimed `d=[0,4,5]` after pass 1 and `[0,-5,5]` after pass 2. With the arcs
relaxed in the order `0→1, 0→2, 2→1`, the negative arc is applied inside the
first pass, so the distances are already `[0,-5,5]` after pass 1. Fixed, and the
negative-cycle test (the n-th pass) now stated correctly.

**M2 — Citation set drifted from the deck.** See the gate table. Restored to an
exact multiset match: 9 commands, 9 identical `key + locator` pairs.

### Minor

**m1 — One overfull hbox (10.82 pt)** in the Exercise 1 BFS solution paragraph,
caused by unbreakable `\texttt{dist[1]}=\texttt{dist[2]}` runs. Reworded.

**m2 — Clumsy cycle-length sentence in §12.2.4** carried a footnote that
apologised for the dealer's own example. Replaced with the plain statement that
the graph has cycle lengths 3 (`2,3,4,2`), 4 (`0,1,3,2,0`) and 5
(`0,1,3,4,2,0`).

## Annex A — recomputations used to license "no invention"

Verified mechanically rather than by eye:

- Spanning trees of the running graph: **29**, minimum **19**, next **22**
  (exhaustive enumeration of all 56 five-edge subsets) — matches the deck's
  claim, so the Notes may assert it.
- BFS from 0: order `0,1,2,3,4,5`, `dist=[0,1,1,2,2,3]`, tree edges
  `0-1,0-2,1-3,2-4,3-5` — matches deck.
- DFS from 0 (increasing neighbour order): order `0,1,3,2,4,5`, tree
  `0-1,1-3,3-2,2-4,4-5`, back edges `0-2,3-4,3-5` — matches deck.
- Prim from 0 and Kruskal: same five edges, total 19 — matches deck.
- Dijkstra from 0: `d=[0,4,8,9,11,16]`, sum 48, path to 5 via `0,2,4,5` = 16;
  two-tree comparison 19 vs 25, and `0→2` = 11 vs 8 — matches deck.
- Deck "predict" answers: with edge `0-5(1)` added, MST = **15** (non-unique),
  `d=[0,4,8,9,6,1]`, `K_4` list cells `2m=12`, MST weight 3 — matches deck.
- New instances written for the Exercises (five-vertex graph: MST 10, unique,
  `d=[0,2,5,6,10]`; running graph with `3-5` re-weighted to 4: MST 18 unique,
  `d=[0,4,8,9,11,13]`) — each recomputed and, for the MSTs, re-enumerated.

## Round-1 verdict

**NOT APPROVED** — 2 critical, 2 major, 2 minor. Handed to the fixer pass.
