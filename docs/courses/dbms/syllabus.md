# DBMS — Database Management Systems: Detailed Syllabus

> **Course code:** DBMS
> **Level:** B.Tech
> **Duration:** 12 weeks (24 lectures, L01–L24; tutorial/laboratory slots as timetabled by the institute)
> **Exam alignment:** **University Board of Studies (BoS)** — minors and the end-semester examination follow the notified University BoS / institute pattern for this course. GATE-style items are retained only as a practice bank and as the escalation level inside lectures (§5); they do not govern the examination pattern.
> **Source file preserved:** every topic in the original import of this syllabus is retained and mapped in Appendix A — no official (institute/BoS) topic is dropped
> **Textbooks:** indexed books in `master_supporting_docs/DBMS/supporting_books/` only, cited by exact page from each book's `index.md` — see §1.3 (no book is indexed yet; no page is cited or invented until indexing is done)

---

## 1. Preservation, exam alignment, and textbook status — read first

### 1.1 Institute/BoS topics preserved

The imported syllabus contained 60 rows, ending mid-list at Relational Algebra
(outer joins and "more/less than some" queries). All 60 are scheduled in
Weeks 1–9 (§4) and audited row-by-row in Appendix A. Two rows are duplicates
in the import and are consolidated in delivery, not dropped:

- "Concept of Keys" appears twice (heading + first bullet) → taught as one
  two-part sequence in L03–L04.
- "Normalization" appears as a heading and again as a topic → heading in L11,
  topic content in L13.

One preserved row — "Database Management System for GATE" (L01, Appendix A
row 2) — is taught verbatim as course orientation in L01. It does not change
the governing alignment: **the University BoS pattern governs assessment**
(§3, §5).

### 1.2 Completion units beyond the imported list (flagged, not disguised)

The import stops at Relational Algebra. The following units are needed to
complete a DBMS course and to integrate the preserved topics (schema design →
normalised schema → executable SQL → transactional/indexed storage), but they
do not appear in the import and are **additions**, labelled
`[Completion]` in the schedule wherever they occur:

- relational calculus (L18),
- SQL: DDL/DML, constraints, joins, aggregation, subqueries (L19–L20),
- transactions, serializability, locking, recovery (L21–L22),
- indexing and file organisation, B/B+ trees (L23).

Conditions:

- Institute/BoS topics take precedence: additions never displace them.
- Before Minor 2 / the end-semester paper is set, the instructor reconciles
  L18–L23 against the notified BoS scheme for this course code and adjusts
  paper coverage to that scheme; the schedule above is the teaching plan,
  the notified BoS pattern is the examining authority.

### 1.3 Textbooks — indexed-source rule (verified status)

> **Verified status (14 Dec 2026):** `master_supporting_docs/DBMS/supporting_books/`
> is empty — no book and no `index.md` is present (`find` returns no files
> under it). Accordingly, this syllabus cites **no page numbers**, and none
> may be invented.

| Slot | Indexed source (the only citable source) | Status |
|---|---|---|
| Primary text | `master_supporting_docs/DBMS/supporting_books/<Book>/index.md` | **Not yet indexed** — index the book, then fill Appendix C |
| Secondary text | same pattern | **Not yet indexed** — index the book, then fill Appendix C |

Citation protocol, once a book is indexed:

1. Open that book's `index.md` in `master_supporting_docs/DBMS/supporting_books/<Book>/`.
2. Cite by exact page in the form `"<Author> Ch. <n>, p. <p>"`, taken from
   that index — never from memory, never from another edition, never guessed.
3. Until indexing is done, lectures, notes, and assignments cite chapter/topic
   names only, without page numbers, and Appendix C stays marked
   "pending indexing".
4. A book that is named in lecture preparation but is not indexed under the
   path above is a preparation reference, not a citable course textbook.

Unit-by-unit fill-in map: Appendix C.

### 1.4 Prerequisites and entry condition

- Discrete structures: sets, relations, functions, basic propositional logic.
- No prior SQL or programming is assumed; SQL is built from the Week 9
  relational-algebra queries (L17 → L19–L20).
- Entry check: the ungraded Q0 diagnostic in Week 1 (L01–L02) records the
  baseline; topics below the §4 exit checks are re-taught in tutorials, not
  assumed.

---

## 2. Course learning outcomes (CLOs)

On completing this course, the student will be able to:

| # | Outcome (measurable) | Bloom | Assessed |
|---|---|---|---|
| CLO1 | **Differentiate** file-system from DBMS storage, **classify** a workload as OLTP or OLAP, and **explain** the three-schema architecture and data independence, in a closed-book quiz, with ≥ 80% correct | Understand | Sprint W1, Minor 1, End-sem |
| CLO2 | **Compute** the number of super keys of a relation with *n* attributes (stating the key assumption used, e.g. 2^(*n*−\|*K*\|) for a candidate key *K*) and **apply** primary/alternate/foreign-key and referential-integrity rules to a given instance; exact answer to model questions of the "number of super keys" type | Apply | A1, Minor 1, End-sem |
| CLO3 | **Compute** attribute closure under a given FD set, **derive** all candidate keys, and **count** them, for relations of up to 8 attributes; exact attribute sets, no missing/extraneous attributes | Apply / Analyse | A1, Minor 1, End-sem |
| CLO4 | **Construct** an ER diagram from a one-page specification covering attributes, relationships, cardinality ratios, participation, self-referential and weak entities, and **justify** the minimum number of resulting tables with a mapping argument | Create | A2, Project M1, Minor 1, End-sem |
| CLO5 | **Test** FD-set equivalence, **compute** a canonical cover, **cite** Armstrong's axioms in a proof, and **decide** losslessness and dependency preservation of a given decomposition, with each step shown | Analyse | A3, Minor 1, End-sem |
| CLO6 | **Determine** the highest normal form (1NF–BCNF) of a relation under a given FD set and **produce** a decomposition into BCNF (or dependency-preserving 3NF where BCNF is impossible) with the lossless/preservation trade-off stated | Analyse / Evaluate | A3, Minor 1, End-sem |
| CLO7 | **Express** queries in relational algebra — selection, projection, set operations, rename, natural/conditional/outer joins, and division-style "more/less than some" (∀ / "at-least-all") queries — **evaluating** each expression by hand on a given instance, intermediate result by intermediate result | Apply / Analyse | A4 (issued W9), Minor 2, End-sem |
| CLO8 `[Completion]` | **Translate** the Week 9 relational-algebra queries into correct SQL (DDL with keys/constraints, joins, aggregation, subqueries) and **predict** the output on a given instance | Apply | A4, Lab 1, Project M2, Minor 2, End-sem |
| CLO9 `[Completion]` | **Classify** a given schedule as conflict-serialisable or not (precedence graph), **identify** locking/deadlock situations under 2PL, and **classify** recovery actions (undo/redo/undo-redo) from a log excerpt | Analyse | Sprints, End-sem |
| CLO10 `[Completion]` | **Trace** a search/insert in a B/B+ tree of given order and **estimate** block accesses for indexed vs sequential access on a stated file | Apply | Sprints, End-sem |
| CLO11 | **Integrate** CLO1–CLO10 in a design project: from a written specification, produce an ER diagram, a normalised relational schema with keys and FDs justified, and executable SQL DDL + queries, defending each mapping decision in writing and in viva | Create / Evaluate | Project M1–M2 + viva |

Every CLO states the task, the condition (given instance/FD set/specification),
and the correctness criterion. BoS-exam-level variants (short answer, worked
computation, design-from-specification, and — where the notified BoS pattern
includes objective items — MCQ/MSQ/NAT-pattern practice items) are the
escalation level in every lecture (§4 lecture design rule).

### 2.1 CLO ↔ unit ↔ assessment map

| Unit (weeks) | CLOs | Primary assessment |
|---|---|---|
| Foundations, architecture, three-schema (W1) | CLO1 | Sprint W1, Minor 1 |
| Keys and integrity (W2–W3) | CLO2, CLO3 | A1, Minor 1 |
| ER modelling and mapping (W4–W5) | CLO4 | A2, Project M1, Minor 1 |
| FD theory and decomposition tests (W6) | CLO5 | A3, Minor 1 |
| Normal forms 1NF–BCNF (W7) | CLO6 | A3, Minor 1 |
| Relational algebra and calculus (W8–W9) | CLO7 | Minor 2; A4 issued W9 |
| SQL (W10) `[Completion]` | CLO8 | A4, Lab 1, Project M2, Minor 2 |
| Transactions, locking, recovery (W11) `[Completion]` | CLO9 | Sprints, End-sem |
| Indexing, file organisation, revision (W12) `[Completion]` | CLO10, CLO1–CLO11 | Project viva, End-sem |

---

## 3. Assessment scheme

| Component | Weight | Coverage | Timing | CLOs |
|---|---|---|---|---|
| Weekly sprints / quizzes (best 10 of 12) | 10% | Current week + spaced retrieval of earlier weeks | Weekly, 15 min | CLO1–C10 |
| Assignments A1–A4 (AI-free, §6.2) | 20% | A1 keys & integrity (W3) · A2 ER design (W5) · A3 normalisation (W7) · A4 RA→SQL (W10) | As scheduled in §4 | CLO2–C8 |
| Design project (CLO11) | 10% | Milestone 1: ER diagram (W5) · Milestone 2: normalised schema + SQL (W10) · Final report + viva (W12) | W5/W10/W12 | CLO4, CLO6, CLO8, CLO11 |
| Minor 1 | 15% | Weeks 1–7 | Tutorial slot, Week 8 | CLO1–C6 |
| Minor 2 | 15% | Weeks 8–10 (RA, calculus, SQL) | Tutorial slot, Week 11 | CLO7, CLO8 |
| End-semester examination (University BoS pattern) | 30% | Full course per notified BoS scheme | After Week 12 | CLO1–C11 |
| **Total** | **100%** | | | |

Notes:

- Minors and the end-semester paper follow the **notified University BoS /
  institute pattern** for this course (sections, compulsory/optional
  questions, and objective-item format exactly as notified). BoS-pattern and
  GATE-style objective items (MCQ/MSQ/NAT) form the practice bank in sprints,
  assignments, and the Week 12 mock — practice format does not override the
  notified pattern.
- Sprint questions are drawn from a rotating bank; the two lowest sprint
  scores are dropped (best 10 of 12) to absorb a genuine missed week.
- No component may be compensated by another: CLO11's project viva is
  pass-gated by the instructor's rubric regardless of the written report.
- Transactions/indexing (W11–W12) are assessed in sprints and the end-semester
  examination; Minor 2 (Week 11) closes at Week 10 so that its coverage is
  fully taught before it is examined.
- Graded work is AI-free unless the assignment says otherwise and requires
  citation (§6.2).

---

## 4. Week-by-week schedule and deliverables

**Deliverable naming (all under the repository root).**
`S-Lnn` = Beamer source `Slides/DBMS/Lnn-<slug>.tex` (single source of truth);
`N-Lnn` = derived notes `Notes/DBMS/Lnn-<slug>.tex`;
`A#` = `Assignments/DBMS/A#-*.tex`; `Lab` = `Labs/DBMS/` practical sheet.
Compile from inside the lecture folder only, XeLaTeX, 3 passes + bibtex
between passes, always `--no-shell-escape`:

```sh
cd Slides/DBMS && TEXINPUTS=../../Preambles:$TEXINPUTS xelatex -interaction=nonstopmode --no-shell-escape L01-foundations.tex
# bibtex between passes; three xelatex passes in total.
# Same rule for Notes/DBMS/ and Assignments/DBMS/ with their own relative TEXINPUTS path.
```

| Wk | Lectures — topics (● = preserved institute/BoS topic) | BoS / exam emphasis | Deliverables | Exit check (measurable) |
|---|---|---|---|---|
| 1 | **L01** ● Detailed syllabus of DATABASE (DBMS) · ● Database Management System for GATE · ● Introductory · ● DBMS Syllabus · ● Intro to DBMS · **L02** ● File System vs DBMS · ● DBMS architectures · ● OLAP vs OLTP · ● Schema and three-schema architecture · ● What is Data Independence? | Orientation; architecture vocabulary (CLO1) | S/N L01–L02; Q0 diagnostic (ungraded) | Student states 3-schema levels and gives one independence example per level; diagnostic baseline recorded |
| 2 | **L03** ● Concept of Keys · ● Candidate Keys and Super Keys · ● Primary Key and Alternate Keys · ● Model Questions on Number of Super Keys · **L04** ● Foreign Keys · ● Referential (Key) Integrity Constraints | Keys & constraints — super-key counting is a high-yield exam item (CLO2) | S/N L03–L04; A1 issued | Student computes 2^(*n*−\|*K*\|) super keys for a named candidate key *K* (assumption stated) and validates FK instances row-by-row |
| 3 | **L05** ● Functional Dependency · ● Attribute Closure · **L06** ● How to find number of Candidate Keys · ● Model Questions on Number of Candidate Keys | FDs & candidate keys — counting all candidate keys under time (CLO3) | S/N L05–L06; **A1 due**; sprint: timed key-counting set | Student lists *all* candidate keys of an 8-attribute relation under given FDs, exactly |
| 4 | **L07** ● Intro to ER Model · ● Types of Attributes · ● Relationships in ER diagram · **L08** ● Cardinality Ratio and Participating Constraints · ● One-to-Many Mapping · ● One-to-One Mapping · ● Many-to-Many Mapping | ER modelling; instance-count prediction for 1:1, 1:M, M:N (CLO4) | S/N L07–L08; project spec issued | Student reads cardinality/participation off a diagram and predicts instance counts for 1:1, 1:M, M:N cases |
| 5 | **L09** ● Model questions on min. number of tables – I · ● Self-Referential · **L10** ● Weak Entity · ● Model questions on min. number of tables – II | ER→relational mapping; minimum-tables traps (CLO4) | S/N L09–L10; **A2 due**; project Milestone 1 due | Student derives min-table count for self-referential and weak-entity cases with the mapping rule cited per table |
| 6 | **L11** ● Normalization (heading) · ● Armstrong Axioms · ● Equivalence of FDs · ● Canonical Cover · **L12** ● Lossless Join Decomposition · ● Dependency Preserving Decomposition | FD theory; decomposition tests (CLO5) | S/N L11–L12; sprint: Armstrong-proof set | Student proves a derivable FD from Armstrong's axioms and tests a decomposition for losslessness (attribute-union + FD-closure method) |
| 7 | **L13** ● Normalization · ● First Normal Form · ● Second Normal Form · ● Third Normal Form · **L14** ● Boyce–Codd Normal Form · ● How to find Normal Form · ● Model Question on Highest Normal Form · ● Decomposition into Highest Normal Form | Normal forms — highest-NF identification and decomposition (CLO6) | S/N L13–L14; **A3 due** | Student states highest NF with the violating FD exhibited, and decomposes to BCNF/3NF with trade-off named |
| 8 | **L15** ● Intro to Relational Algebra · ● Selection and Projection · ● Cartesian Product · ● Union · ● Set-Difference · ● Rename · ● Intersection · **L16** (contd.) set-operation compatibility, expression simplification. *Minor 1 (Wks 1–7) this week* | RA foundations; hand evaluation (CLO7) | S/N L15–L16; Minor 1 | Student evaluates a 4-operator RA expression on a 3-row instance, set-compatibility checked first |
| 9 | **L17** ● Intro to Joins · ● Natural Join · ● Conditional Join · ● Outer Join · ● "More/Less than Some" type queries (division; ∀ / ≥ ALL forms) · **L18** `[Completion]` Relational calculus (tuple/domain) and RA↔calculus translation | Joins & quantified queries (CLO7) | S/N L17–L18; A4 issued | Student expresses "students who took *all* required courses" by division and by ALL-quantification, same result both ways |
| 10 | **L19** `[Completion]` SQL I: DDL, keys/foreign keys/referential actions, DML · **L20** `[Completion]` SQL II: joins, grouping/aggregation, subqueries, quantified queries; executing L17 queries in SQL. *Lab 1: hands-on SQL* | SQL — schema + query writing from specification (CLO8) | S/N L19–L20; Lab 1 sheet (`Labs/DBMS/`); **A4 due**; project Milestone 2 due | Student writes schema + 5 queries reproducing the L17 results on the lab database, outputs verified |
| 11 | **L21** `[Completion]` Transactions, ACID, schedules, conflict serialisability (precedence graph) · **L22** `[Completion]` Locking, 2PL, deadlock, recovery (log, undo/redo). *Minor 2 (Wks 8–10) this week* | Transactions & concurrency (CLO9) | S/N L21–L22; sprint: serialisability set | Student builds the precedence graph of a 2-transaction schedule and names the recovery action for a marked log line |
| 12 | **L23** `[Completion]` File organisation, indexing, B/B+ trees, access-cost estimation · **L24** Full-course BoS-pattern revision: mixed mock set (keys → normalisation → RA/SQL → transactions → indexing), decomposition clinic, project vivas | Mock paper under time, BoS pattern (CLO10, CLO11) | S/N L23–L24; **project final + viva due** | Student completes the mock set in the allotted time with ≥ 70% — the course's readiness criterion for the end-semester paper |

**Lecture design rule (applies to every L01–L24).** Each lecture starts from
the smallest hand-traceable example (2–3 rows, 2–3 attributes, one schedule,
one small tree) and escalates to a BoS-exam-level variant (with GATE-style
objective items as additional practice where the notified BoS pattern uses
them). Slides are the single source of truth; notes are derived from them,
never written in parallel.

---

## 5. University BoS alignment map

| BoS DBMS area | Where | Preserved or added |
|---|---|---|
| DBMS/architecture, OLTP-OLAP, three-schema, data independence | W1 | ● preserved |
| Keys, integrity constraints | W2–W3 | ● preserved |
| ER model, mapping to tables | W4–W5 | ● preserved |
| FDs, closure, candidate keys, canonical cover, Armstrong | W3, W6 | ● preserved |
| Normalisation 1NF–BCNF, highest NF, decomposition | W6–W7 | ● preserved |
| Relational algebra incl. joins, division/quantified queries | W8–W9 | ● preserved |
| Relational calculus | W9 (L18) | `[Completion]` |
| SQL | W10 | `[Completion]` |
| Transactions, serialisability, locking, recovery | W11 | `[Completion]` |
| Indexing, file organisation | W12 (L23) | `[Completion]` |

Sequencing note: the import places keys (W2) before FDs (W3). Keys are first
defined instance-wise in L03–L04; FDs then formalise candidate-key computation
in L05–L06 — the import's order is kept and made explicit.

Examination note: the notified University BoS pattern for this course code is
the authority for the minors and the end-semester paper (§3). GATE-style
objective practice is a preparation aid only; Lecture L01 covers the
preserved "Database Management System for GATE" row as orientation and states
this distinction explicitly to students in Week 1.

---

## 6. Course policies

### 6.1 Late work

- Assignments A1–A4 and project milestones: **−10% of the component's marks
  per calendar day**, up to 3 days late; submissions after day 3 score 0
  unless a documented, institute-recognised reason (medical certificate,
  institute-approved absence) is produced within 2 working days.
- Weekly sprints are in-class and are not made up; the best-10-of-12 rule
  (§3) is the remedy for a missed sprint.
- Project milestones gate the next milestone: a missing Milestone 1 must be
  submitted (late rules apply) before Milestone 2 is accepted.
- Minor/end-semester examinations follow University BoS / institute
  regulations; no instructor-level exception overrides them.

### 6.2 AI use

- **Graded work is AI-free unless the assignment explicitly says otherwise
  and requires citation.** Where an assignment permits AI assistance, the
  submission must carry a disclosure statement naming the tool, the tasks it
  was used for, and which parts were verified by hand. Undisclosed AI use in
  AI-free work is an integrity violation (§6.3), regardless of output quality.
- Formative self-testing (e.g. asking a tool to quiz you on definitions from
  L01–L10 *after* your own attempt) is permitted and encouraged; copying tool
  output into any graded artefact is not.
- In examinations, sprints, and the project viva, no AI tool or device is
  permitted unless the paper states otherwise.

### 6.3 Academic integrity

- Submitted work must be the student's own. Plagiarism, collusion (including
  sharing solution files), impersonation, and unauthorised assistance in any
  graded component are violations.
- Suspected violations are handled per institute discipline rules; the
  minimum course-level consequence is 0 for the component, with the case
  referred to the institute. Repeat offences escalate per institute policy.
- Collaboration is permitted only where an assignment says so (named group
  project work), and each member must still defend the work in the viva.
- Repository rule for all course material: no solution keys, answer keys, lab
  references, instructor handouts, or past minor papers are placed in
  student-facing folders (`docs/`); student-facing files only.

### 6.4 Accessibility

- Lecture slides and notes are distributed as accessible PDFs (tagged,
  selectable text, minimum body size); colour is never the sole carrier of
  meaning (the preamble's `\key{}`/`\good{}`/`\bad{}` cues are always paired
  with text labels).
- Students with documented accommodations (extended time, large print,
  alternate format, assistive technology) are served per
  institute/disability-cell provision on confidential request to the
  instructor in Week 1 or as soon as the need arises; requests are never
  disclosed to classmates.
- Any recorded or video material used in labs will carry captions; transcripts
  are provided on request.
- If a published file is found inaccessible, report it to the instructor —
  an accessible re-issue within one week is the course commitment.

---

## Appendix A — Coverage audit of the original import (60 rows)

Every row of the imported syllabus, mapped to its lecture. Nothing is dropped;
rows 11–12 and 34/40 are the consolidations noted in §1.1.

| Import rows | Topic(s) | Lecture |
|---|---|---|
| 1–5 | Detailed Syllabus of DATABASE · DBMS for GATE · Introductory · DBMS Syllabus · Intro to DBMS | L01 |
| 6–10 | File System vs DBMS · DBMS architectures · OLAP vs OLTP · Three-schema Architecture · Data Independence | L02 |
| 11–15 | Concept of Keys (×2 in import) · Candidate & Super Keys · Primary & Alternate Keys · Model Qs: Number of Super Keys | L03 |
| 16–17 | Foreign Keys · Referential (Key) Integrity Constraints | L04 |
| 18–19 | Functional Dependency · Attribute Closure | L05 |
| 20–21 | How to find number of Candidate Keys · Model Qs: Number of Candidate Keys | L06 |
| 22–25 | Intro to ER Model · Types of Attributes · Relationships in ER diagram | L07 |
| 26–29 | Cardinality & Participation · One-to-Many · One-to-One · Many-to-Many Mapping | L08 |
| 30–31 | Model Qs: min. number of tables – I · Self-Referential | L09 |
| 32–33 | Weak Entity · Model Qs: min. number of tables – II | L10 |
| 34–37 | Normalization (heading) · Armstrong Axioms · Equivalence of FDs · Canonical Cover | L11 |
| 38–39 | Lossless Join Decomposition · Dependency Preserving Decomposition | L12 |
| 40–43 | Normalization · 1NF · 2NF · 3NF | L13 |
| 44–47 | BCNF · How to find Normal Form · Model Q: Highest Normal Form · Decomposition into Highest Normal Form | L14 |
| 48–55 | Intro to RA · Selection & Projection · Cartesian Product · Union · Set-Difference · Rename · Intersection | L15–L16 |
| 56–60 | Intro to Joins · Natural Join · Conditional Join · Outer Join · "More/Less than Some" queries | L17 |
| — | Relational calculus `[Completion]` | L18 |
| — | SQL `[Completion]` | L19–L20 |
| — | Transactions, concurrency, recovery `[Completion]` | L21–L22 |
| — | Indexing & file organisation; BoS-pattern mock revision `[Completion]` | L23–L24 |

## Appendix B — Build and citation standards for this course's materials

- Beamer `.tex` in `Slides/DBMS/` is the single source of truth; `Notes/DBMS/`
  files are derived from the corresponding slide source.
- Compile with XeLaTeX only, three passes plus bibtex between passes, from
  inside the lecture folder (§4 command block), always with `--no-shell-escape`.
- Textbooks are cited by exact page from the indexes in
  `master_supporting_docs/DBMS/supporting_books/<Book>/index.md`
  in the form "Author, Ch. \<n\>, p. \<p\>" — never invented, never carried
  across editions. No book is indexed yet (§1.3); Appendix C is completed
  from the indexes as each book is indexed.
- Student-facing files only in `docs/` and in `Slides/`/`Notes/`/
  `Assignments/`/`Labs/` deliverables: never copy solution keys, answer
  keys, lab references, instructor handouts, or minor papers into them.
- Quality gate: no syllabus, slide set, note set, or assignment ships below
  **80/100**; the score is reported with the deliverable.

## Appendix C — Textbook chapter map (to be filled from the indexes only)

Fill one row per indexed book after indexing. The "Ch. / p." cells may only
be completed from that book's `index.md`; until then they remain empty and
lectures cite topic names only (§1.3).

| Unit (weeks) | Primary text — `<Author> Ch. <n>, p. <p>` (from `index.md`) | Secondary text — `<Author> Ch. <n>, p. <p>` (from `index.md`) | Status |
|---|---|---|---|
| Foundations & architecture (W1) | — | — | Pending indexing |
| Keys, FDs, candidate keys (W2–W3) | — | — | Pending indexing |
| ER model & mapping (W4–W5) | — | — | Pending indexing |
| FD theory & normalisation (W6–W7) | — | — | Pending indexing |
| Relational algebra & calculus (W8–W9) | — | — | Pending indexing |
| SQL (W10) `[Completion]` | — | — | Pending indexing |
| Transactions & recovery (W11) `[Completion]` | — | — | Pending indexing |
| Indexing & file organisation (W12) `[Completion]` | — | — | Pending indexing |
