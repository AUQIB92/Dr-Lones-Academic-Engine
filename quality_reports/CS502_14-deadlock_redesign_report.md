# Rebuild report — CS502/14-deadlock

**Date:** 2026-12-07
**Contract:** `/redesign-lecture` — same topics, same citations, same numbers,
same frame count (±5%). Prose removed, mechanisms given figures.

## Before / after

| Metric | Before | After |
|---|---|---|
| Frames (incl. title/transitions) | 33 | **33** (0% drift) |
| Mean prose words/frame | 88.5 | **54.3** |
| Median prose words/frame | 90.5 | **55.0** |
| Max prose words/frame | 140 | **108** (avoidance definition; has a figure) |
| Frames > 80 words | 21 (70%) | **1 (3%)** |
| Frames with TikZ | 1 (3%) | **23 (70%)** |
| Code/listing frames | 0 | 0 (no code in this lecture) |
| `\tiny` / `\scriptsize` uses | 4 | **0** |
| `quality_score.py` | 100/100 | **100/100** |
| PDF pages | 33 | **33** |

Frame budget arithmetic: merge the recap and roadmap (−1), split the Socratic
check into question and answer (+1), net 0. Every added figure lives inside an
existing frame; no frame was added for overflow.

## What changed

- **Every mechanism now has a figure:** the printer/scanner RAG, the
  request→use→release lifecycle, the RAG, the cycle/no-cycle pair, the four
  conditions (2×2 with definitions), the held/free arithmetic, the four-response
  spectrum, spooling, hold-and-wait timelines, preemption timeline, resource
  ordering, safe/unsafe/deadlock nesting, Banker's arrays, the greedy Work
  strip, both request flows, the wait-for graph, the detection scan, the
  recovery tree, the application/kernel split, and the `n(k−1)+1` held/+1
  picture.
- **Claim titles** replace topic labels (e.g. “P4's request is legal and still
  refused”).
- **One Socratic check, two frames:** the question frame withholds the answer;
  the answer frame follows.
- **Code style** is not exercised: this lecture has no code block.

## Content preservation and corrections

All original citations, page ranges and numbers survive. The review re-derived
the arithmetic and corrected these inherited/precision defects:

| Defect | Fix |
|---|---|
| `n(k−1)+1` printed without its single-resource scope | Scoped to one resource type, `k` = per-process maximum claim, and stated that it does not compose across types |
| p10 “wants” could mean pending request or max claim | Boxes now say “holds 1 / needs N more”; callout says “every request > 0” |
| “P1 is first because its small Need fits” was false (P3 also fits) | “Either P1 or P3 could start; greed is safe because Work only grows” |
| P4-request scan named only 3 of 5 non-fitting rows | Names P0–P4 explicitly |
| “R4” in a figure with only R0–R3 | “R3” |
| “strictly increasing” hid the same-type atomic request | Added “resource-type numbers; several instances of one type are requested together” |
| Four-response spectrum labels read backwards | Removed the global axis labels; per-box cost labels remain |
| Second Socratic question unanswered | Added the max-claim recognition answer and the “unsafe ≠ deadlock” distinction |
| Four conditions had names only | 2×2 grid with a plain-language gloss for each |
| Detection data was a vector paragraph | Table (Holds/Requests/Available) plus the Work strip |
| `n(k−1)+1` figure drew 4 instances but captioned 3 held | Three held bars + dashed `+1`, captions split |
| Citations one page early (four conditions, worked examples, detection) | Aligned to the project index: p.285, pp.298–300, pp.301–303 |
| `§7.3, p.290 (Fig. 7.6)` misattributed the multi-instance example | `§7.2, p.289` |
| Banker's missing “fixed process set” precondition | Added |
| L13 forward pointer called prevention “Act 5” | Corrected to Act 6 |

**Pass-2 residuals closed:** the ostrich frame now cites §7.3 (not §7.4) and
attributes the term to Stallings Ch. 6 §6.1; the safety frame now carries the
Stallings claim-edge clause and cites §6.3, so the Further-Reading claim is
covered. No open substantive defect remains. The residual pedagogy notes (one
Socratic check against a 2–3 target, prevention as assertion-only, p18's array
count) are course-shape choices, not errors.

## Review

| Reviewer | Verdict |
|---|---|
| Pedagogy | 9/13 followed, 3 partial, 0 violated, 1 N/A; deck-level mechanism→figure, claim titles, predict→reveal pass; p10/p24/Q2 fixes verified in pass 2 |
| Domain | **SOUND (pass 2):** no CRITICAL error; all 13 pass-1 findings verified fixed; all Banker arithmetic, the safety sequence and both detection runs re-derive correctly; 3 residual MINORs closed (ostrich citation/attribution, Stallings claim edge) |
| Visual / TikZ | specialist pass 1: 1 High/5 Medium (visual) and 2 Critical/4 Major (TikZ); all critical/major fixed — p16 dashed edge routed below the boxes, p10 processes changed to circles, instance dots cleared, p21/22 boxes ±3.8, p9 gutter 0.7, p14 label, p20 pitch 1.85, p8 hollow dot, p25 gap, p17 boundary label. **Visual pass 2: APPROVED** (no High/Medium remains; p7 callout 2.3 mm clear, p16 edge 3.6 mm below the boxes, p10 dots 3.6 mm inside the border, p10 processes now circles). **TikZ pass 2: APPROVED** (0 critical, 0 major; all measured clearances verified). |

Design rubric (from inspection of all 33 rendered pages): legibility 19/20,
diagram-over-text 19/20, one-message 18/20, technical correctness 19/20 (the
Stallings claim-edge clause and ostrich citation are now present), cohort
consistency 19/20 — **94/100**.

## Verification

- `xelatex → bibtex → xelatex ×2`: exit 0, 33 pages, 0 undefined references,
  0 overfull hbox, 0 `[?]`.
- `slide_metrics.py --baseline --check`: exit 0.
- `quality_score.py`: 100/100 for both 14 and the corrected 13.
- `check-surface-sync.sh`: exit 0.
- `check-palette-sync.sh`: exit 0.
