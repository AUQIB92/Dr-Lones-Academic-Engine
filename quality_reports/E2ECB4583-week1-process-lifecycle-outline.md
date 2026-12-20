# E2ECB4583 Week 1 — Process lifecycle and states: outline & citations

Course: Operating Systems Practice (E2ECB4583), Unit 1: Processes and Threads.
Lecture: Week 1, session 1 — "Process lifecycle and states" (syllabi/E2ECB4583.md).
Source of truth: Slides/E2ECB4583/01-process-lifecycle-and-states.tex
Derived: Notes/E2ECB4583/01-process-lifecycle-and-states-notes.tex

## Citation note (important)

There is no `master_supporting_docs/E2ECB4583/` index yet. No page below was
invented: every page was verified in the CS502 indexes for the same editions
on disk, and the deck/notes say so explicitly:

- `master_supporting_docs/CS502/supporting_books/SilberschatzOSC/index.md`
- `master_supporting_docs/CS502/supporting_books/StallingsOS/index.md`
- `master_supporting_docs/CS502/supporting_books/LinuxKernel/index.md`

Linux observation commands (`ps`, `/proc/<pid>/status`, `pstree`) are general
lab practice, labelled as such, with no textbook page claimed for them.

## Page-checked citations

| Claim | Source |
|---|---|
| Process = program in execution; process concept | Silberschatz 8e Ch.3 §3.1, p.101 |
| PCB fields; process states (five) | Silberschatz 8e Ch.3 §3.1, p.103 |
| Scheduling queues (ready/device) | Silberschatz 8e Ch.3 §3.2, pp.105-110 |
| Context switch | Silberschatz 8e Ch.3 §3.2, p.110 |
| Creation/termination, fork/exec | Silberschatz 8e Ch.3, p.110 |
| What is a process | Stallings 6e Ch.3 §3.1, p.108 |
| Two-/five-/seven-state models; waiting="blocked", terminated="exit" | Stallings 6e Ch.3 §3.2, p.111 |
| Process description / PCB | Stallings 6e Ch.3 §3.3, p.126 |
| Process control, mode vs process switch | Stallings 6e Ch.3 §3.4, p.135 |
| UNIX SVR4 process mgmt (parent/child, zombie context) | Stallings 6e Ch.3 §3.7, p.147 |
| Processes, task_struct, process switch, fork/clone, exit (chapter level) | Bovet & Cesati 3e Ch.3, pp.79-130 |

## Outline (smallest example first, GATE escalation last)

0. Opening: one lab terminal, `sleep 20` foreground then background, an
   editor and the shell; who is running, who is only runnable, who waits?
1. Program vs process; PCB as the kernel's memory of a process.
2. Five states (table + TikZ diagram), six legal transitions, two illegal
   ones; Socratic check 1 (woken != running).
3. Smallest hand trace: editor waiting for one keystroke (3 transitions).
4. Counting snapshot: 64 processes, 8 cores, 8 running, 19 ready, 5 new
   -> 32 waiting (arithmetic re-checked by execution).
5. Lifecycle operations: fork (create), exec (replace image), exit (end),
   wait (reap); zombie (exited, unreaped) vs orphan (parent gone, adopted).
6. Fork counting: 1 fork -> 2 processes; GATE escalation with a conditional
   second fork (only the child forks) -> 3 processes, 3 printed lines
   (flush assumption stated; count simulated by execution).
7. Practice observation: `ps -o pid,ppid,stat,comm` STAT mapping
   (R = ready-or-running merged, S = waiting, Z = zombie),
   `/proc/<pid>/status`, `pstree -p`; lab trace of `sleep 20 &`.
8. GATE-style combined question (30 processes, 3 cores: snapshot + illegal
   transition + zombie).
9. Misconceptions, takeaways, next lecture (Threads and concurrency basics),
   page-cited further reading, references.

## Quality gate

scripts/quality_score.py on the deck (target >= 80) + XeLaTeX 3 passes +
bibtex for Slides and Notes; PDF page counts reported. Not published to docs/.
