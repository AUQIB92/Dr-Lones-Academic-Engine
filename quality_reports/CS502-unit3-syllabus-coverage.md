# CS502 Unit III — Syllabus Coverage Audit (5-Lecture Format)

**Audit date:** 2026-12-08
**Delivery model:** 5 lectures per unit; each delivered lecture covers two
adjacent source lectures.
**Delivered:** Lectures 15–19 (decks + notes + assignment + GATE set).
**Verdict:** **PASS — every official Unit III topic and every L20–L29 sub-topic appears in the delivered five.**

## Sources checked

1. `syllabi/CS502.md` — Unit III map and source rows 20–29.
2. `.claude/rules/knowledge-base-CS502.md` — notation, progression, Visual
   Grammar, textbook page-citation policy.
3. `.claude/rules/lecture-count-policy.md` — 5-per-unit delivery policy.
4. `master_supporting_docs/CS502/supporting_books/*/index.md` — page-cited
   anchor readings.

## Delivered map

| Delivered | Deck | Source covered | Frames | Notes |
|---|---|---|---|---|
| 15 | `15-memory-contiguous-allocation` | L20–L21 | 23 | 23 pp; notes 6 pp; assignment 2 pp; GATE 1/1 pp |
| 16 | `16-allocation-paging` | L22–L23 | 24 | 24 pp; notes 6 pp; assignment 2 pp; GATE 1/1 pp |
| 17 | `17-tlb-segmentation` | L24–L25 | 24 | 24 pp; notes 5 pp; assignment 2 pp; GATE 2/1 pp |
| 18 | `18-virtual-memory-page-replacement` | L26–L27 | 24 | 24 pp; notes 6 pp; assignment 2 pp; GATE 2/2 pp |
| 19 | `19-replacement-frames-thrashing` | L28–L29 | 24 | 24 pp; notes 5 pp; assignment 2 pp; GATE 2/1 pp |

## Official Unit III items

| # | Official item | Delivered in | Status |
|---|---|---|---|
| 1 | Memory-management background | L15 | Covered |
| 2 | Contiguous allocation (MFT/MVT) | L15 | Covered |
| 3 | Allocation strategies and fragmentation | L16 | Covered |
| 4 | Paging and address translation | L16 | Covered |
| 5 | TLB and effective access time | L17 | Covered |
| 6 | Page-table structures | L17 | Covered |
| 7 | Segmentation and segmentation with paging | L17 | Covered |
| 8 | Virtual memory and demand paging | L18 | Covered |
| 9 | Page replacement: FIFO, OPT, LRU; Belady | L18 | Covered |
| 10 | Clock/enhanced/counting replacement | L19 | Covered |
| 11 | Frame allocation, working set, thrashing | L19 | Covered |

## Source-map sub-topics (L20–L29)

| Source | Listed sub-topic | Delivered lecture | Status |
|---|---|---|---|
| L20 | Memory-management background: resident monitor, address binding, MMU, dynamic loading | L15 | Covered |
| L21 | Contiguous allocation: fixed (MFT) and variable (MVT) partitioning | L15 | Covered |
| L22 | Allocation strategies (first/best/worst-fit), fragmentation, compaction | L16 | Covered |
| L23 | Paging: concept and address translation | L16 | Covered |
| L24 | TLB, effective access time, and page-table structures | L17 | Covered |
| L25 | Segmentation and segmentation with paging; Intel Pentium example | L17 | Covered |
| L26 | Virtual memory and demand paging; page-fault handling; copy-on-write | L18 | Covered |
| L27 | Page replacement: FIFO, Optimal, LRU; Belady's anomaly | L18 | Covered |
| L28 | Page replacement: clock/second-chance, enhanced, counting algorithms | L19 | Covered |
| L29 | Allocation of frames, thrashing, working-set model, page-fault frequency | L19 | Covered |

## Verification

- [x] XeLaTeX 3-pass + BibTeX on all decks/notes/assignments/GATE sets
- [x] 0 undefined citations, 0 overfull > 10 pt, 0 `\tiny`/`\scriptsize`
- [x] `quality_score.py` 100/100 on every source
- [x] `slide_metrics.py` frame/prose/figure budgets (means 55.2–59.9, 0–4 frames >80, 7–8 diagrams each)
- [x] Rasterised page inspection
- [x] Docs copies published; hub shows 24/24 and every link resolves
