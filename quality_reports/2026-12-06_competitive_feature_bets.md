# What to Build Next — Competitive Feature Analysis

**Date:** 2026-12-06
**Benchmark:** Canvas (Instructure), Moodle, Overleaf, Turnitin, Gradescope
**Method:** 7-lens subagent fan-out, each briefed with the same repo ground truth; every repo claim cited to a file; every competitor claim tagged VERIFIED / REPORTED / UNVERIFIED. Independent spot-checks run by the orchestrator (counts, absent directories, `[FILL]` markers, Google Form presence).

---

## 0. The verdict in five lines

1. **The repo does not lose on pedagogy. It loses on paperwork.** Content is world-class; adoption surfaces, accessibility, and evidence export are missing.
2. **Four of seven lenses independently demanded the same missing primitive:** a machine-readable *item* with an ID, a CO tag, a Bloom level, a difficulty, and a verifiable answer. Nothing downstream works without it.
3. **The accreditation pipeline has never run.** Zero approved ledgers, zero `attainment-data.yaml`, 0 of 54 assignments carry a CO tag. Every attainment number is `[FILL]`.
4. **The integrity story is currently empty** — `/plagiarism-ai-detector` has no `SKILL.md` in this repo — but the *provenance* primitives that would make a defensible one already exist for a different purpose.
5. **The competitive frame moved in 2026.** Canvas was breached twice, AI is now paywalled behind opaque quotes, and Turnitin's detector is being abandoned by universities. Continuity and custody are live procurement arguments, not ideology.

---

## 1. Where the lenses converged

| Bet demanded by | The primitive | Why it is the keystone |
|---|---|---|
| Lens 2 (accreditation), Lens 4 (assessment), Lens 7 (student practice), Lens 5 (QTI export) | **`items/` — one file per question with `id, co, bloom, difficulty, marks, verify, provenance, answer`** | It is simultaneously: the accreditation evidence unit, the psychometric unit, the regrade unit, the QTI export unit, and the practice-runtime unit. Build it once; five lenses unblock. |

This is the single most important finding in the analysis. It is not a feature — it is the schema the repo is missing.

---

## 2. The honest scoreboard (verified this session)

### Real and working

| Asset | Evidence |
|---|---|
| 77 skills / 23 agents / 42 rules / 8 hooks, 10.3k lines of skill spec | `.claude/**` |
| 296 slide files, 248 notes, 333 assignment files, 71 lab files, 486 competitive-exam files, 60 videos | directory counts |
| Machine-checkable coding assignments (14 autograder dirs, hidden tests, `-Werror`, 60s timeout) | `Assignments/CS301/09-efficient-sorting-coding/` |
| Verified-key gate blocks publication of a wrong key | `create-minor-paper/SKILL.md:73-78` |
| Provenance-labelled GATE items (`[GATE CS 1987 Q1-vi, verified — GATEOverflow p.50]`) | `CompetitiveExam/CS401/06-hardwired-control-questions.tex:8-17` |
| Never-auto-finalize grading gate + PII posture (submissions gitignored) | `.claude/rules/grading-protocol.md`, `.gitignore:66-77` |
| Passport schema with PASS/FAIL/STALE dispositions (the grade-appeal schema, already built) | `.claude/rules/replication-protocol.md:123-174` |
| iCalendar export as a working "emit, don't depend" precedent | `docs/calendar/ics/cs401.ics` |
| No solution key has ever leaked into `docs/` | `find docs -iname "*solution*"` → empty |

### Stubbed, unexercised, or absent

| Claim | Verified reality |
|---|---|
| "Grading pipeline exists" | **0** `*-scores-approved.yaml` files; **no** `Submissions/` dir; `/grade` has never run |
| "Attainment is computed" | **0** `attainment-data.yaml` files; `Accreditation/CS502/` is a bare `.gitkeep` |
| "Assignments map to COs" | **0 of 54** assignment files contain a CO tag |
| "Solution keys exist" | **12 of 54** (CS301 6/28, CS401 **0/12**, CS502 6/14) |
| "Accreditation artifacts are complete" | 24 / 26 / 5 `[FILL]` occurrences in CS401 / CS301 / CSE TeX; one still says "no /grade skill has been built yet" |
| "Integrity tooling exists" | `/plagiarism-ai-detector` has **no `SKILL.md`** in this repo or `~/.claude/skills` |
| "Students have a practice loop" | 486 competitive-exam files are static PDFs; answers are public prose; **no** structured key, **no** runtime, **no** mastery state |
| "Accessible course site" | 31/35 images missing `alt`; 0/67 tables with `<caption>`; metadata text at **2.9–3.7:1** contrast; **all sampled PDFs untagged** |
| "LMS interop" | **0** hits for LTI / QTI / Common Cartridge / OneRoster / SCORM / xAPI |
| Count consistency | `README.md:364` says 76 skills; actual is 77 |

---

## 3. Ranked bets

Scores: Impact and Moat 1–5; Effort S/M/L/xL. "Beats them because" is the competitive argument, not a feature description.

| # | Bet | Beats them because | Impact | Effort | Moat | Depends on |
|---|---|---|---|---|---|---|
| **1** | **`items/` bank + generation-time CO/Bloom tagging** | Canvas banks carry no CO, no Bloom, no provenance, and no verifiable answer block. Here tagging is a *generation byproduct* — zero marginal faculty work | 5 | M | 5 | — |
| **2** | **First Real Number** — run `/grade → --approve → --tally → /accreditation` end-to-end on one real batch, until an attainment cell has a non-`[FILL]` value | The SaaS chain ends at a grade. Ours ends at a filing cell whose provenance an auditor can open | 5 | M | 5 | 1 (partial) |
| **3** | **Deterministic verifier scripts** (`symbolic_check.py`, `algo_check.py`, hashed output, `--reproduce <ID>`) | "Verified" becomes a re-runnable file, not an LLM's narration. No platform can refuse to publish a wrong key; we already can — now prove it mechanically | 4 | M | 5 | 1 |
| **4** | **Grading Passport** — per question: key line, student line, disposition, method, partial-credit rationale | Turnitin gives a number. This gives a re-executable argument a student can read and an appeal panel can test | 4 | M | 5 | 1, 3 |
| **5** | **Procurement pack** — QTI 3.0 export, Common Cartridge `.imscc`, CSV gradebook, `sitemap.xml`/`robots.txt` | "Import 486 verified PYQs, each cited, into your question bank" is better than what publishers sell; the 90-second `.imscc` demo ends the Canvas objection | 4 | M | 4 | 1 |
| **6** | **a11y gate + tagged-PDF pipeline** — axe/pa11y in CI, contrast tokens fixed, `\DocumentMetadata{tagging=on}` + `\figalt` in `Preambles/header.tex` | 496 PDFs re-tagged in one commit; no Canvas tenant could retrofit 496 hand-uploaded PDFs. A VPAT you regenerate per commit, not assert once | 4 | S+M | 5 | — |
| **7** | **Practice runtime over the item bank** — static, no-backend, `localStorage`, instant feedback, FSRS-lite queue | Provenance-verified GATE items Canvas never has, plus the instant-feedback loop it always has. No login | 4 | M | 4 | 1 |
| **8** | **Mistake → material loop** — real wrong answers and simulator stumbles feed a per-concept difficulty index that opens a patch ticket against the handout/deck that caused them | Commercial tools optimise an opaque model. Here every mistake maps to a citable, instructor-owned artifact | 4 | L | 5 | 2, 7 |
| **9** | **Psychometrics + coverage ledger** — p-value, point-biserial, KR-20, distractor tally, *key-suspect* detector, CO×Bloom coverage vs syllabus | Canvas reports stats but cannot say "this item is machine-verified, so the 40% failure is a teaching signal, not a key error" | 4 | S–M | 4 | 1, 2 |
| **10** | **Custody + reproducibility** — `--from-sha` rebuild, pinned toolchain, offline PWA, a public "your course cannot be cancelled by a vendor outage" page | Canvas was breached twice in eight months and was down during finals. This is a procurement argument in Spring 2027 renewals | 3 | M | 4 | — |
| **11** | **Cite-only course assistant** — RAG over the repo's own decks/notes, every answer carries a `file:page` | Only parity item where the repo is already ahead of every LMS. **Cite-only or not at all** | 3 | M–L | 5 | 1 |

**Recommended top five:** 1, 2, 3, 6, 5. Bets 7 and 8 are the student-facing moonshot; 4 and 9 are nearly free once 1 and 2 exist.

---

## 4. Sequence

**Phase 0 — Prove it (weeks 1–2).** Bet 2 on CS301 (the only course with keys and a handoff point), not CS401 — CS401 has zero solution keys, so `/grade` cannot start. Expect the chain to break in 3–5 places; fix them. Ship the a11y gate (Bet 6, first half) in the same window because it is small and finds real bugs.

**Phase 1 — Keystone (weeks 3–6).** Bet 1. Backfill CO/Bloom tags into the 54 existing assignments mechanically where possible, then make `/create-assignment`, `/create-minor-paper`, `/question-paper-sets` emit tags by default. Bet 3 alongside it, because an untagged item is cheap to invent and a wrong key is expensive to defend.

**Phase 2 — Evidence (weeks 7–10).** Bet 4 (passport), Bet 9 (psychometrics + coverage), Bet 6 second half (tagged PDFs). At the end of this phase, one course can produce a filing-grade CO-PO table with per-cell provenance and a zero-`[FILL]` count.

**Phase 3 — Adoption and students (weeks 11–16).** Bet 5 (QTI/imscc/CSV), Bet 7 (practice runtime), then Bet 8.

**Later / conditional.** Bet 10 when a procurement conversation is live; Bet 11 only if cite-only discipline holds.

---

## 5. What to refuse to build (and why)

| Refusal | Reason |
|---|---|
| **An LMS** — roster, gradebook of record, SSO, student portal | Every lens that touched it said no. It imports FERPA/DPDP obligations, destroys the "deployable in an afternoon" property, and competes where Canvas's incumbency is unbeatable. Export into their LMS; do not become one |
| **LTI 1.3 / OneRoster producer** (before exports) | LTI needs a server and a security surface to answer a question CSV answers at 5% of the cost. Emit *to* standards; never *depend* on them |
| **SCORM, xAPI** | Legacy, lock-in-shaped, no buyer, adds an LRS and a PII story |
| **Turnitin-style AI-probability score** | This is the exact failure mode being attacked. Turnitin's macro-accuracy is 0.61; Waterloo dropped it. Building an opaque score would import the weakness |
| **Proctoring of any kind** — webcam, keystroke logging, lockdown browser | Surveillance-grade, consent-heavy, breach-liable. It would make this project the thing it criticises |
| **Discussion forums, gamification, badges, streaks** | Forums die of zero participation; the audience is exam-motivated. `student-simulator` and `devils-advocate` produce better feedback than an empty thread |
| **Condorcet-style adaptive/IRT testing** | 30 students cannot identify a 3PL model. CTT (Bet 9) is the honest ceiling — say so in the skill text |
| **A cookie banner** | Analytics are already cookieless (GoatCounter + Cloudflare). A banner would *reduce* the privacy claim |

---

## 6. What to claim, and what not to claim

**Genuine advantages (say these):**
- **Custody** — the course is a git repo; a vendor outage cannot cancel a lecture.
- **Cost** — real marginal cost ~0 vs $21.79–30.34/FTE, $98–399/seat/yr, $220k campus licences.
- **Reproducibility** — a deck that rebuilds from a pinned SHA in 2031.
- **Accreditation evidence** — nobody else does NBA/AICTE CO-PO attainment from the artifacts that taught the course.
- **Defensible grading** — draft ≠ grade, approved ledger, mechanically re-derivable verification.

**Do not claim (it would not survive a sceptical reviewer):**
- "Private / local by default" — content still goes to a hosted model, and grades are PII with no DPA behind them.
- "Free" — it hides a model subscription and the instructor's labour.
- "Reproducible" as a blanket claim — artifacts compile deterministically; LLM output does not.
- "LMS replacement" — no roster, no SIS, no SSO. The honest positioning is **a single-instructor command centre that survives outages and produces accreditation evidence**.

---

## 7. Competitive intelligence (web-verified, 2025–26)

| Platform | Shipped 2025–26 | Price | Attack surface |
|---|---|---|---|
| **Canvas** | IgniteAI 3 tiers (Apr 2026); IgniteAI Agent over 500+ APIs on Bedrock; free window closed Jul/Sep 2026 | $21.79–30.34/FTE (public contracts) | **Breached twice in 8 months** (~9,000 institutions, finals disrupted, 24+ federal class actions) |
| **Moodle** | 5.3 LTS (Oct 2026): Claude provider in core, AI usage report, learning-outcomes MVP | Free / hosting | AI is plumbing not product; outcomes are activity alignment, not attainment arithmetic |
| **Overleaf** | AI in all plans (Jul 2026); MCP to Claude/ChatGPT "coming" | $8.25–33.25/mo | Still an editor: no pedagogy, no assessment, no CO mapping |
| **Turnitin** | Pivoting to process capture (Clarity); configurable AI settings | Institutional (CSU >$1.1M) | Detector credibility eroding: macro-accuracy **0.61**, near-zero recall on hybrid text, Waterloo dropped it Sept 2025 |
| **Gradescope** | Per-student tiers deleted; free tier stripped of autograder/AI/LMS | $220.5k→231.5k (Texas A&M) | The useful features are exactly the paywalled ones |
| **Real threat** | **Claude for Teachers** (Jul 2026, free to US educators to 2028, ships Agent Skills on GitHub); OpenAI College Educator plugin (Aug 2026) | Free with subscription | Commoditises the skill library; US/K-12-first, no LaTeX, no CO-PO attainment |

---

## 8. Three things to copy honestly

1. **A curated, versioned skill library with published guardrails** — Claude for Teachers and Learning Commons ship this free. 77 skills must be *better specified*, not merely more numerous. (Note: the library grew 76→77 without the README count moving — the surface-sync gate isn't catching this.)
2. **Governance as a feature** — a machine-readable ledger of who/what/when the model touched this artifact. Moodle's per-course AI usage report is the model.
3. **Process evidence over detection** — Turnitin's own pivot concedes the point. Git history, compile logs, and the passport *are* process capture; surface them.

---

## 9. Evidence appendix

**Verified this session (orchestrator):** skill/agent/rule/hook counts; `find docs -iname "*solution*"` empty; Google Forms in all three course hubs; `syllabi/CS401.progress.yaml` stage schema; zero `*-scores-approved.yaml`; zero `attainment-data.yaml`; `[FILL]` counts; zero CO tags across 54 assignments; solution coverage 6/28, 0/12, 6/14; `Submissions/` absent; `/plagiarism-ai-detector` absent from repo and `~/.claude/skills`; zero LTI/QTI/SCORM/WCAG hits; README skill count 76 vs actual 77.

**Verified by lens (file-cited):** accessibility measurements (contrast, alt text, captions, PDF tagging); NBA Table 3.8.1 averaging rule vs. repo's correlation-weighted formula; Canvas/Turnitin/Moodle/Overleaf/Gradescope 2025–26 releases and prices (URLs in lens 6 report).

**Stated gaps:** no 2026 Gradescope agentic relaunch found; no confirmed Turnitin AI-detection lawsuit (the active litigation is against Instructure for the breach); Turnitin institutional pricing not public.
