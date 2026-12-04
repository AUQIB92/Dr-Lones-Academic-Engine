# Notes Critic — Round 2 (re-audit, manual-fallback)

**Artifact re-audited:** `Notes/CS301/12-graphs-traversal-mst-shortest-path-notes.tex`
**Gold standard:** `Slides/CS301/12-graphs-traversal-mst-shortest-path.tex`
**Mode:** manual-fallback (in-line critic; `notes-critic` subagent unavailable)
**Round-1 report:** `quality_reports/CS301_12-graphs-traversal-mst-shortest-path_notes_critic_round1.md`
**Date:** 2026-12-04

## Fix verification (round-1 findings)

| ID | Finding | Status | Evidence |
|----|---------|--------|----------|
| C1 | Six questions not enumerated | **FIXED** | Ordered list of the six questions added in §12.1, each mapped to the answering section; `pdftotext` shows all six stems. |
| C2 | Nine section cross-references off by one | **FIXED** | All 9 rewritten; every `Sections?~12.x` token in the file resolves to a heading present in the produced PDF (script check: 9 distinct refs, 0 unresolved). |
| M1 | Bellman–Ford pass count | **FIXED** | Solution 5(b) now relaxes all three arcs inside one pass and reports `[0,-5,5]` after pass 1; the n-th-pass negative-cycle test stated correctly. |
| M2 | Citation set drift (10 vs 9; locators dropped) | **FIXED** | Multiset of `key + locator` pairs now identical to the deck: 9/9 (`Counter` equality, script check). Duplicate Horowitz/Aho cites removed; Karumanchi Ch.8 cite restored; all locators restored. |
| m1 | Overfull hbox 10.82 pt | **FIXED** | Compile log: `Overfull` count = 0. |
| m2 | Clumsy cycle-length footnote | **FIXED** | Footnote removed; §12.2.4 now states lengths 3 (`2,3,4,2`), 4 (`0,1,3,2,0`), 5 (`0,1,3,4,2,0`) in one sentence. |

## Fresh audit of the whole artifact

| Gate | Verdict | Evidence |
|------|---------|----------|
| Content parity | PASS | 48 titled frames traced one-by-one to a Notes location (mapping below). Automated numeric sweep: of 183 numeric tokens in the deck, every content-bearing one appears in the Notes; the only absences are layout constants (`aspectratio=169`, `0.08`, `0.12`, column widths `0.40`/`0.56`). |
| No invention | PASS | Reverse sweep: 28 numeric tokens in the Notes are absent from the deck. Each audited and legitimate: derived arithmetic (`30−6=24`, `2m=26`, `log₂10⁵≈17`, `≈1.9×10⁷`), Notes section numbers (`12.2`–`12.8`), the new exercise instances' arrays (`[0,2,5,6,10]`, `[0,4,8,9,11,13]`, `[0,1,1,2,2]`), the deck's own prediction answer `[0,4,8,9,6,1]`, one traced cycle (`0,1,3,4,2,0`), one neighbour tie-break order (`5,4,2,1`), the reading pointer `p.566` (Sedgewick §4.2, a listed section start), and preamble constants (`0.3`, `2.5`). |
| Citation parity | PASS | 9/9 exact `key + locator` multiset match: Sedgewick `[\S4.1, p.~518]` ×2, `[\S4.3, p.~604]`, `[\S4.4, p.~638]`; Karumanchi `[Ch.~9, pp.~426--503 (PDF)]` ×2, `[Ch.~8, pp.~409--425 (PDF)]`; Horowitz `[Ch.~6]`; Aho `[Ch.~6--7]`. No new key, no dropped key. |
| Notation fidelity | PASS | Symbol audit against `.claude/rules/knowledge-base-CS301.md`: `$G=(V,E)$`, `$n$`, `$m$`, `$\deg(v)$`, `$\alpha(n)$`, `\texttt{key[v]}`, `\texttt{dist[v]}`, `\texttt{d[v]}`, `\texttt{parent[v]}`, `\texttt{adj[v]}`, `\texttt{colour[MAXV]}`, `\texttt{NULL}`, 0-based arrays; `\log` always an operator (0 bare italic `log`); every complexity claim carries a case and a structure. |
| Textbook-page honesty | PASS | All 9 locators inherited verbatim; no page upgraded beyond the built indexes (`Sedgewick2011/index.md` section starts 518/604/638/566; `Karumanchi2017/index.md` chapter ranges 409–425, 426–503). Horowitz Ch.6 and Aho Ch.6–7 remain chapter-level. |
| Figure fidelity | PASS | 18 `tikzpicture` blocks extracted from both files and compared after whitespace normalisation: **18/18 byte-identical**. 16 numbered figures; every figure appears in the same textual position as the deck frame that carried it. |
| Detail Bar | PASS | 6 numbered `Example` environments, each fully solved (no elided traces); 5 Exercises + 5 Solutions + 3 Quick Checks; "Read alongside" line at every one of the 8 sections; BFS/DFS/Prim/Kruskal/Dijkstra traces written step-by-step with every intermediate array state. |

## Frame → Notes mapping

| Deck frames | Notes location |
|---|---|
| 1–3 (questions, handoff, six stories) + transition | §12.1, §12.1.1 (six questions enumerated, Table 12.1) |
| 4–11 (graph, degree, directed, paths, components, tree, Euler, check-yourself) | §12.2.1–12.2.7, Fig. 12.1–12.6, Example 12.2.1 |
| 12–15 (matrix, list, trade-off, C) + transition | §12.3.1–12.3.4, Fig. 12.7–12.8, Table 12.4 |
| 16–22 (BFS idea, trace, tree/dist, uses, cost, C, check) + transition | §12.4.1–12.4.7, Fig. 12.9, Table 12.5, Example 12.4.1 |
| 23–28 (DFS idea, trace, back edges, uses, C/cost, BFS-vs-DFS) + transition | §12.5.1–12.5.6, Fig. 12.10, Table 12.6 |
| 29–36 (cable, MST, cut property, Prim, Prim trace, Kruskal, Kruskal trace, compare) + transition | §12.6.1–12.6.6, Fig. 12.11–12.13, Tables 12.7–12.8, Examples 12.6.1–12.6.2 |
| 37–42 (relaxation, Dijkstra idea, trace, two trees, cost, negatives) | §12.7.1–12.7.6, Fig. 12.14–12.15, Tables 12.9–12.10, Example 12.7.1 |
| 43–48 (calculator DAG, choose, course page, traps, predict, refs) | §12.8.1–12.8.5, Fig. 12.16, Tables 12.11–12.12, Example 12.8.1, §12.9, References |

## New findings this round

**None critical or major.** Two cosmetic items were cleaned inside this round
and are recorded rather than escalated:

- The `\cite` locators and the prose locators duplicated each other after the
  M2 repair ("Sedgewick, §4.1 [4, §4.1, p. 518]"). Prose now names the book and
  the bracket carries the locator, matching the deck's attribution exactly.
- Figure 12.1's caption was reorganised for the same reason (see rendered p.2).

## Compile / score evidence

- XeLaTeX 3 passes + BibTeX from `Notes/CS301/`: **0 errors, 0 overfull hboxes,
  0 undefined references or citations** (`grep -c` on the final `.log`; `??`
  count in the PDF text = 0).
- `python3 scripts/quality_score.py` → **100/100 [EXCELLENCE]**, 0 critical.
- Published: `docs/notes/CS301/12-graphs-traversal-mst-shortest-path-notes.pdf`
  (27 pages).

## Round-2 verdict

**APPROVED.** Zero new critical/major findings; loop-until-dry satisfied on the
first re-audit (round 1 → fixes → round 2 clean). Total rounds: **2**.

### Errata in the deck

**None found.** Every number in the deck was independently recomputed and
matched, including the non-obvious ones: 29 spanning trees (minimum 19, next
22, unique despite the repeated weight 5), the BFS/DFS orders and back-edge
sets, `d=[0,4,8,9,11,16]` with sum 48, the 19-vs-25 two-tree comparison, and
all three "predict" answers (15 with the extra edge; `[0,4,8,9,6,1]`; 12 list
cells / weight 3 for K₄).
