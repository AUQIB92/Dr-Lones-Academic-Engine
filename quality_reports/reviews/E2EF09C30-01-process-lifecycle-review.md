# E2EF09C30/01 Process lifecycle and states — Multi-agent review (Stage 3)

Artefacts reviewed: `Slides/E2EF09C30/01-process-lifecycle-and-states.tex`,
`Notes/E2EF09C30/01-process-lifecycle-and-states-notes.tex`.

## Mechanical gate
- `scripts/quality_score.py`: **100/100 (EXCELLENCE)**, 0 critical issues.
- `scripts/slide_metrics.py`: 35 frames / 35 PDF pages, 3 TikZ pictures,
  0 frames with >2 boxes, 0 `\tiny`/`\scriptsize` uses, 5 code frames.
- Palette sync: OK. XeLaTeX logs: 0 Overfull, 0 undefined citations.

## Round 1 — three reviewers (pedagogy/domain, proofread/visual, citations/arithmetic)
Blocker/major findings, all auto-fixed before Round 2:
1. `getchar` in canonical tty mode returns only after Enter — demo now
   says "type + Enter", code adds `fflush(stdout)` after the prompt.
2. Conditional-fork snippet never assigned `pid` — now
   `pid_t pid = fork(); if (pid == 0) (void)fork();` in slides, notes,
   and GATE part (d); fork/exec snippet gains `pid < 0` and failed-exec
   `_exit(127)` paths.
3. Queue-membership trace dropped `sort` at $t_2,t_5$ — `sort` now shown
   ready there and at $t_6$; claim scoped to tracked PCBs.
4. State-counting premises — "none terminated and none suspended" added
   to the worked snapshot, GATE question, and Notes exercise.
5. Zombie actor ("echo1's child") — rewritten as an explicit demo parent
   that sleeps without waiting; "gone" now "after its parent (or an
   adoptive PID 1, if orphaned) reaps it".
6. Prerequisites before use — new primer frame/subsection (fork, exec,
   dispatch, wait) before the `echo1` trace; PID/PPID glossed in the lab
   section; textbook `new -> ready` admission labeled an abstraction
   vs Linux fork+exec.
7. Lab transcript — split into two frames (overflow risk removed);
   `S` -> `S+` with the `+` modifier explained; incorrect `ps` leaf in
   `pstree` output removed (root-filtered `pstree -p 5001`).
8. Suspended-state rationale — rewritten as memory pressure handled by
   the medium-term scheduler.
9. GATE escalation repeats the worked subtraction — added part (d),
   conditional-fork count (answer 3).
10. Proofread minors — "An 8-core", "blocked until" -> "stopped until",
    "sched." spelled out, "labelled" -> "labeled",
    "(not among the five textbook states)".
11. Bovet citation — removed Bovet from the fork/exec clause (Ch. 3
    covers fork/exit; exec is not claimed for Bovet Ch. 3).

## Round 2 — re-review
- Pedagogy/domain: **all 11 Round-1 items resolved; no still-open
  blocker or major.** One minor residual noted (simplified `pstree`
  sample omits pstree's own leaf — correct for the root-filtered
  `-p 5001` form used).
- Citations/arithmetic: Bovet clause, pid fix, and counting premises
  confirmed resolved; all arithmetic recomputed correct. One low item
  remained: Silberschatz §3.2 pp.105–110 is index-supported by its
  endpoints (p.105, p.110) rather than page-by-page. Fixed by adding an
  explicit endpoint caveat to the slides' Further Reading frame and the
  Notes bibliography, then recompiling both PDFs clean.
- Proofread/visual: **no Medium issues remain.** Three minors were
  raised; minors 1–2 fixed post-Round-2 in both files ("stopped until"
  -> "waits until" so "stopped" (`T`) stays unambiguous; queue bullet
  qualified for $t_6$ with the reap aligned to $t_7$), and minor 3
  (Welcome-frame density) verified against the compiled rasterised
  page: the frame fits with clear margin, no trim needed. Both PDFs
  recompiled clean after these fixes (see below).

## Compile verification (Stage 4)
- Slides: XeLaTeX 3 passes + bibtex, `--no-shell-escape`, exit 0 ×4,
  **35 PDF pages**, 0 Overfull, 0 undefined citations. Two compile bugs
  found and fixed during verification: frame title
  `{\texttt{echo1}}'s …` extra brace; `[fragile]` missing on the
  conditional-fork listing frame.
- Notes: XeLaTeX 3 passes, exit 0, **8 PDF pages**, 0 Overfull.
- Visual spot-checks (rasterised pages): state-transition table, fork
  hand-trace, both lab frames, GATE frame, reading frame — no overflow
  or clipping.

## Verdict
**100/100 mechanical; no open blocker/major after Round 2. Ships
(≥80 gate passed). Not published to docs/.**
