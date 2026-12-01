---
paths:
  - "syllabi/**"
  - "Slides/**/*.tex"
  - "Notes/**/*.tex"
  - ".claude/skills/syllabus/**"
  - ".claude/skills/create-lecture/**"
---

# Lecture-Count Policy — 5 Lectures Per Unit

**Applies to every course authored from 2026-12-01 onward.**

## The rule

- A course is organized into the institution's official units.
- **Each unit is delivered as exactly 5 lectures**, unless the instructor
  explicitly approves an exception.
- Each lecture is one classroom session and covers **two adjacent source
  topics** (roughly two textbook sections or two rows of the official
  syllabus).
- A 4-unit course therefore has 20 delivered sessions; a 5-unit course has 25.
- Do **not** expand a unit into ten 1-hour source lectures, and do not compress
  it below five: five is the depth/coverage balance.

## Coverage is still mandatory

- Every topic in the official syllabus must appear in the delivered five.
- The syllabus must show a **delivered-lecture table** with a `Source` column
  mapping each delivered lecture to the official topic rows it covers.
- The original long-form topic list is kept as a **source map**, not deleted.
- Before a unit is marked done, record a coverage audit (the CS502 model is
  `quality_reports/CS502-unit2-syllabus-coverage.md`).

## Grandfathering

- Courses already built under another count keep their existing decks until
  the instructor asks for a rebuild.
- `CS502` Unit I keeps its nine built sessions; Units II–IV use five each
  (24 delivered sessions total).

## How this affects the skills

- `/syllabus`: when converting a topic list into a schedule, group source
  topics in pairs and emit five lectures per unit, with the source-map column.
- `/create-lecture`: a lecture argument now means one of those five sessions;
  do not split it into the original ten.
- `/build-week`: build the five-session unit, not a ten-session unit.
