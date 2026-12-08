# Post-Quantum Cryptography: The Career Window

A 12-frame, 16:9 Beamer talk for Dr. Auqib at the GCSCP Knowledge Session *The Quantum
Countdown*, Saturday 12 December 2026 (15 minutes + 5 minutes Q&A), for cybersecurity
students, early-career practitioners and career-switchers. It uses this repo's lecture
theme — `\input{header}`, `aspectratio=169`, XeLaTeX, blocks and columns, Latin Modern —
and keeps to one idea per frame: a single line of arithmetic, a single diagram, or a
single number, always tied to something a security team owns (a TLS certificate, a
patient record, a smart card, a DNS answer). The argument is in the `\note{}` speaker
notes, which carry the facts, the sources and the sentences to say.

## The twelve frames

| # | Frame | The one idea |
|---|---|---|
| 1 | Title | — |
| 2 | Three things you can do | Explain the risk, name the standards, start the plan |
| 3 | Multiply is easy. Factor is hard. | 61 × 53 = 3233 — the RSA in your TLS certificate |
| 4 | They cannot read it. They keep it. | A 30-year record, a 12-year machine — read the past, forge the future |
| 5 | The machine keeps getting smaller | 20 million qubits → under 1 million, in four years |
| 6 | Three names, two jobs | ML-KEM, ML-DSA, SLH-DSA |
| 7 | Two kinds of hard | lattice vs hash — two bets |
| 8 | Size is the migration's tax | 52× and 123× larger; breaks smart cards and DNSSEC |
| 9 | 2030 and 2035 are real | The first deadline already passed: 22 October 2026 |
| 10 | Six steps | Find, rank, agile, hybrid, test, govern — most firms cannot count their certificates |
| 11 | A clock you can actually hit | 90 days, 12 months, 36 months |
| 12 | The ask, this week | Five secrets, what protects them, who owns it |

Each frame carries one piece of evidence rather than a bullet list: the certificate chain in
the padlock (3), the NSA/Europol split on harvest-now (4, notes), a million qubits as a
building (5), 71% of Cloudflare's human traffic on ML-KEM (6), a 50 kB signature on a 32 kB
passport chip (8), OMB's 22 October 2026 deadline (9), and the certificate-inventory survey
(10).

## Rebuild

```bash
cd presentations/2026-12-12-gcscp-quantum/tex
TEXINPUTS=../../../Preambles:$TEXINPUTS xelatex -interaction=nonstopmode \
  The-Quantum-Countdown_GCSCP_2026-12-12.tex      # twice (page totals, overlays)
python3 ../../../.claude/skills/build-talk-deck/scripts/extract_notes.py \
  The-Quantum-Countdown_GCSCP_2026-12-12.tex -o speaker-notes.md
../../.claude/skills/build-talk-deck/scripts/render.sh \
  The-Quantum-Countdown_GCSCP_2026-12-12.pdf ../renders
```

## Fonts

Nothing to install: the deck uses the theme's Latin Modern Sans and Computer Modern
maths, both shipped with TeX Live and embedded in the PDF.

## Facts, and the three that the research corrected

| Was | Is |
|---|---|
| NIST IR 8547 is a draft | **Final, 27 Oct 2026** — deprecated after 2030, disallowed after 2035 |
| Migration takes 5–7 years for a large org | 5–7 is the **small**-org figure; large estates are **12–15** (Campbell 2025) |
| HQC is a settled backup standard | Selected Mar 2025, but **FIPS 207 has no public draft**; neither does FN-DSA (FIPS 206) |

## Files

| Path | What it is |
|---|---|
| `The-Quantum-Countdown_GCSCP_2026-12-12.pdf` | the deck, 12 pages, 16 × 9 cm |
| `tex/…tex` | source of truth |
| `tex/speaker-notes.md` | the notes, extracted for offline reading |
| `renders/slide-01…12.png` | 110 dpi frames from the QA pass |
