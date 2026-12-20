# CS402 `new-what-is-dbms` — Notes Critic Report (Round 1)

- **Role:** `notes-critic` in the `/qa-notes` workflow (fresh independent pass, read-only except this report)
- **Beamer (gold standard):** `Slides/CS402/new-what-is-dbms.tex` — 25 frame-producing items
  (1 `\frame{\titlepage}` + 22 `\begin{frame}` + 2 `\transitionslide`)
- **Lecture Notes:** `Notes/CS402/new-what-is-dbms-notes.tex`
- **Method:** both files read end-to-end; `\cite`/page/TikZ/table/number checks run mechanically
  (comment-stripped text used for citation and page assertions); `master_supporting_docs/CS402/supporting_books/`
  inspected directly (empty, 0 entries, no `index.md` anywhere under `master_supporting_docs/CS402/`).

## Verdict

**APPROVED**

| Severity | Count |
|---|---|
| Critical | 0 |
| Major | 0 |
| Minor (advisory, non-blocking) | 3 |

All seven hard gates pass. The three Minor items below are flagged illustrative instantiations /
derived glosses / byline metadata; none introduces a substantive claim absent from the deck and
none blocks the gate.

---

## Gate-by-gate results

### Gate 1 — Content parity: PASS

Every Beamer frame's core idea appears in the Notes. Socratic and transition frames are folded
into prose exactly as intended; nothing is dropped.

| # | Beamer frame | Notes location |
|---|---|---|
| 1 | Title page (l.38) | Title/author block (ll.48–51); subtitle folded into §1 |
| 2 | Opening: One Student, Two Records (ll.45–56) | §1 Introduction (ll.56–69) — opening situation + all three questions verbatim in substance |
| 3 | Roadmap (ll.58–69) | §1 prose (ll.64–69): smallest example → definitions → three file failures → who uses a DBMS; running-example sentence preserved |
| 4 | Smallest Example: Three Students (ll.76–94) | §2.1 (ll.76–112): register table + Record/Field definition boxes from "each row… each column" |
| 5 | Hunting for All CSE Students (ll.96–108) | §2.2 Example (ll.121–131): keep/keep/skip steps + full-scan/missed-row block |
| 6 | Socratic Predict (ll.110–121) | §2.2 prose (ll.133–138): 3→3{,}000 rows, two copies, all three predict questions |
| 7 | Socratic Answer (ll.123–134) | §2.2 prose (ll.140–147): first one-sided change diverges; finding/full-scan, changing/per-copy bullets folded |
| 8 | Transition: "We flipped pages by hand…" (l.136) | l.146–147 folded into closing prose of §2.2 |
| 9 | Definition: Database (ll.143–155) | §3.1 (ll.154–176): definition box verbatim; organised/related gloss; folder counterexample |
| 10 | Definition: DBMS (ll.157–169) | §3.2 (ll.178–194): define/construct/store/retrieve/manage verbatim + per-verb bullets; deferral preserved |
| 11 | Worked Mapping: Register → Database (ll.171–189) | §3.3 (ll.196–222): table identical (see Gate 6 note on tables); closing sentence preserved |
| 12 | Socratic Check: Folder of Photos (ll.191–202) | §3.1 Example (ll.170–176): 500 photos, answer "No — relatedness decides" |
| 13 | Transition: "definitions are one line each…" (l.204) | ll.224–228 folded prose |
| 14 | Failure 1: Two Copies Diverge (ll.211–238) | §4.1 (ll.232–273): redundancy/inconsistency boxes + TikZ Fig. 1 |
| 15 | Failure 2: Phone-Update Anomaly (ll.240–259) | §4.2 (ll.275–298): Before/After table converted to a 3-step trace (see Gate 7) |
| 16 | Failure 3: Lost Update (ll.261–296) | §4.3 (ll.300–363): TikZ Fig. 2 + 4-step trace + Lost Update box |
| 17 | GATE-Style Variant (ll.298–316) | §4.4 (ll.365–387): question, options A–D, Answer D, all identical; original-practice disclaimer preserved (ll.369–371) |
| 18 | Three Kinds of Users (ll.323–339) | §5.1 (ll.391–420): table identical |
| 19 | One Shared Database Through the DBMS (ll.341–373) | §5.2 (ll.422–462): TikZ Fig. 3 + both bullets in prose |
| 20 | Preview Only: Three-Schema Stack (ll.375–404) | §5.3 (ll.464–507): TikZ Fig. 4 + preview-only deferral |
| 21 | What the DBMS Is For (ll.406–422) | §5.4 (ll.509–536): table identical; internal-mechanism deferral preserved |
| 22 | The Running Thread, Closed (ll.429–439) | §6.1 (ll.540–549) |
| 23 | Bridge: What Organises the Data Inside? (ll.441–449) | §6.2 (ll.551–558): data models pointer + schema preview payoff |
| 24 | Summary (ll.451–461) | §6.3 (ll.560–569): all five summary bullets present |
| 25 | References and Reading Guidance (ll.463–476) | §1 source note (ll.71–74) + final "References and Source Boundaries" (ll.625–642) |

### Gate 2 — No invention: PASS (with sanctioned exceptions only)

Outside the sanctioned Exercises/Solutions block, a mechanical sweep finds **no new proper noun,
example, or numeric value** other than:

- **Internal cross-references and formatting numbers** (`1.1`, `1.3`, `1.4`, `1.4.3`, `1.5.3`,
  `11pt`, `\arraystretch{1.15}`) — Notes-internal apparatus, not claims about the subject.
- **"Hostel Block A / Hostel Block B"** (old/new address in the lost-update trace): explicitly
  flagged as illustrative at Notes ll.306–309 — *"``Hostel Block A'' and ``Hostel Block B'' are
  illustrative values for the old and new address, exactly as the phone numbers are illustrative
  placeholders; no other fact about Aarav is asserted."* The address **field** itself is the
  deck's ("A writes new address", TikZ label); only the values are instantiated, and they are flagged.
- **Phone placeholders** (`98111-00001…3`, `98222-00001`): flagged at Notes ll.83–85
  (*"illustrative placeholders, used consistently throughout the chapter"*) — mirroring the deck's
  own flag (Beamer l.92) — and again at ll.637–639.

**Sanctioned Exercises/Solutions block (Notes ll.571–623)** — present and correctly confined:

- Ex. 1 is explicitly headed *"Hunt, new instance"* (l.573): rolls 104–107 (Sana/CSE, Vikram/ECE,
  Ira/CSE, Dev/MECH) — a genuine new instance as the Detail Bar requires, reusing the deck's hunt trace.
- Ex. 2 (library loan records), Ex. 3 (email instead of phone), Ex. 4 (lost update reordered)
  reuse deck traces/terms inside the block; solutions (ll.596–623) answer each completely.

All other Notes prose is expansion/paraphrase of deck content (definitions glossed verbatim
boxes, captions summarising the adjacent deck figure/table, bullets folded into sentences).
See Minor findings for the two places where that expansion specifies deck-implied detail.

### Gate 3 — Citation parity: PASS — both files have zero real `\cite{}`

Verified on comment-stripped text:

- **Beamer:** 0 real `\cite{}` commands, 0 `\bibliography` commands. (Raw text has 1 mention —
  `\cite{}` inside the header comment at l.16, "no bibtex pass is needed while there are no
  `\cite{}` keys" — comments do not count.)
- **Notes:** 0 real `\cite{}` commands, 0 `\bibliography` commands. (Raw text has 2 mentions —
  ll.29–31 and l.649, both inside comments explaining why no bibtex pass exists; ll.644–650
  comment block likewise contains only commented-out `\bibliographystyle`/`\bibliography` text.)

Citation-key sets match trivially: **∅ = ∅**. The Notes' claim at ll.29–31 that bibtex during QA
reported "no \citation commands", matching the deck, is consistent with this count.

### Gate 4 — Notation / symbol fidelity: PASS

Names, rolls, phones, and terms are identical wherever they appear in the chapter body:

- Rolls **101 / 102 / 103** (Aarav/CSE, Meera/CSE, Kabir/ECE) — identical table and hunt steps.
- Phones **98111-00001 / -00002 / -00003** initially; **98222-00001** as Aarav's new number —
  identical in table, Fig. 1 labels (CSE copy 98222-00001 vs Examination copy 98111-00001),
  phone-update trace, lost-update starting record, and summary.
- Scale figures identical: *thousand rows* (hunt), *3{,}000 rows* (predict), *500 photographs*
  (folder check).
- Terms identical throughout: record, field, database, DBMS (define, construct, store, retrieve,
  manage), redundancy, inconsistency, update anomaly, lost update, end user, application
  programmer, database administrator (DBA), external/conceptual/internal, data models.
- New rolls/names (104–107, Sana, Vikram, Ira, Dev, MECH) occur **only** inside the sanctioned
  Exercises block — not in the chapter body.

### Gate 5 — Textbook-page honesty: PASS — no page number is asserted anywhere

- `master_supporting_docs/CS402/supporting_books/` is **empty** (0 entries; no `index.md` exists
  under `master_supporting_docs/CS402/`), exactly as both files state.
- Mechanical check: **zero** matches for `page(s)/p./pp. <digit>` or any numeric page assertion
  in the comment-stripped text of either file. Every occurrence of the word "page" is either the
  negated source note ("no page citation asserted", "no indexed textbook page exists") or the
  deck's own "flip every page / flipping pages" imagery.
- No page number in the Notes therefore needs tracing to an index — none is asserted. Both files
  correctly phrase definitions as standard treatment only.

### Gate 6 — Figures verbatim: PASS — 4/4 TikZ diagrams identical

Each Notes `tikzpicture` block is **whitespace-normalized identical** to the corresponding Beamer
block (extracted and compared mechanically, in order):

| # | Diagram | Normalized length | SHA-256 (first 12) | Match |
|---|---|---|---|---|
| 1 | Two department copies (CSE vs Examination) | 650 chars | `e3dfb9beff95` | identical |
| 2 | Lost-update timeline | 773 chars | `99be49ee2883` | identical |
| 3 | Users → DBMS → shared database | 805 chars | `e1d72e79c957` | identical |
| 4 | Three-schema stack | 894 chars | `0643a3327a5c` | identical |

Supporting table check: the register, mapping, users, and purposes `tabular` blocks are likewise
whitespace-normalized identical (Notes adds only `\renewcommand{\arraystretch}` outside the
`tabular`). The fifth Beamer table (phone Before/After) is intentionally converted to an
enumerated trace in Notes §4.2 with identical values — see Gate 7, not a drop.

### Gate 7 — Derivation completeness: PASS

Every deck trace is expanded step-by-step with intermediate states; every worked example ends
with a complete answer; Exercises + Solutions are present.

- **Register hunt** (Notes ll.121–131): row 101 keep → row 102 keep → row 103 skip →
  explicit answer "Aarav and Meera" → full-scan cost and no-warning point spelled out.
- **Phone update** (Notes ll.281–293): Before (both 98111-00001, stored twice) → the change
  (98222-00001) → After (CSE copy updated, Examination copy stale) → conclusion (two asserted
  truths). All deck-table cell values preserved; the table-to-trace conversion adds the
  intermediate "change" state the deck table compresses.
- **Lost update** (Notes ll.338–357): starting record stated → A reads → B reads stale copy →
  A writes new address (intermediate shared state named: new address saved) → B writes whole
  record from stale copy → final record contents stated (B's phone change present, old address
  restored, A's change lost). Step order matches the TikZ timeline exactly (A-read, B-read,
  A-write, B-overwrite). See Minor-1 on the B-field instantiation.
- **Worked examples closed:** folder-of-photos ("No" + deciding word, ll.174–175); GATE variant
  (Answer D + per-option reasoning, ll.383–386); mapping and purposes tables complete.
- **Exercises + Solutions** (ll.571–623): 4 questions, 4 matching solutions, each terminating in
  a complete answer (Ex. 1 enumerates all four keep/skip decisions; Ex. 4 names whose change is
  lost and the final record contents).

---

## Findings

### Critical (0)

None.

### Major (0)

None.

### Minor — advisory only, non-blocking (3)

- **Minor-1 — Lost-update trace specifies Clerk B's field (Notes ll.344–353).** The deck's TikZ
  and bullets say only that B reads a stale copy and "writes the whole record back — A's change
  is lost"; they do not name B's own intended change. The Notes instantiate it as a phone-number
  change and state the final record as "B's new phone number and the old address". This is a
  concrete instantiation of a deck abstraction using the chapter's explicitly flagged phone
  placeholders (ll.83–85, 306–309), and it is what makes the required step-by-step intermediate
  states statable — sanctioned under Gate 2 as flagged. Recorded here only so the fixer loop is
  aware the specification is Notes-side, not deck-side.
- **Minor-2 — Three-schema lead-in glosses (Notes ll.468–469).** *"a programmer needs a stable
  way to store and retrieve, and only the DBA needs the whole"* synthesises the users table
  (Beamer ll.330–332) with the schema labels (Beamer l.391) in words the deck does not use
  ("stable", "only the DBA needs the whole"). No new factual claim about the system's behaviour
  is asserted, and the preview-only disclaimer (Notes ll.474–476) is intact.
- **Minor-3 — Byline honorific dropped (Notes l.49 vs Beamer ll.25–27).** The deck's author block
  reads "Dr. Auqib Hamid Lone"; the Notes byline reads "Auqib Hamid Lone" (department and
  institution preserved). The personal name itself is identical; metadata only, no content impact.

---

**Final verdict: APPROVED** — Critical 0, Major 0, Minor 3 (advisory). Content parity, citation
parity (0 = 0), notation fidelity, page honesty (no page asserted; supporting-books folder empty),
figure fidelity (4/4 TikZ verbatim), and derivation completeness all pass; the only Notes-only
material is the flagged Hostel/phone placeholders and the sanctioned Exercises/Solutions block.
