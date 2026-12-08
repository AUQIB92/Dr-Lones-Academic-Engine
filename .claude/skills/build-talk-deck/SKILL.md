---
name: build-talk-deck
description: Build an event talk deck as LaTeX Beamer — the same way this repo builds lecture slides — from locked slide copy plus a poster or brand system, then compile to a 16:9 PDF, rasterise every page and look at it before shipping. Use whenever the user says "build the slide deck", "make the deck for this talk", "conference talk slides", "20-minute slot", "in latex like my lecture slides", "beamer version", "use the event's poster template", or hands over slide-by-slide copy with a palette/type spec. Also use when a talk must look like the poster it sits beside, when slides must be vector PDF for a venue laptop, or when the deck is 10–15 frames for a fixed time slot. NOT for course lectures with learning objectives and readings (use `/create-lecture`), NOT for the script or the talk itself (use `/talks-seminars`), and NOT for a `.pptx` unless the client explicitly demands PowerPoint — that path is in `references/pptx-fallback.md` and is a deliberate last resort.
argument-hint: "[presentations/YYYY-MM-DD-event-slug] [--poster path.png|pdf]"
allowed-tools: ["Read", "Write", "Edit", "Bash", "Glob", "Grep"]
effort: high
---

# Build a Talk Deck (LaTeX / Beamer)

Turn a locked copy deck and a visual system into a 16:9 Beamer file that compiles to
vector PDF. This is the lecture-slide toolchain — `\input{header}`, `aspectratio=169`,
XeLaTeX — pointed at a conference slot instead of a syllabus week.

Beamer is the right default here for the same reason it is for lectures: the source is
text, so it diffs, it versions, and a typo is a one-line fix rather than a shape to drag.
The PDF is vector, so it survives any projector at any resolution.

## What "done" means

- One `.tex` that compiles clean at 16:9 with the repo preamble, and a PDF beside it.
- Every frame is one idea, ≤ 12 words on screen, no paragraph longer than a line.
- Type sizes and margins derive from the poster, not from Beamer's defaults.
- The spoken argument is in `\note{}` on every frame, extracted to `speaker-notes.md`,
  so the talk survives a dead projector.
- You have looked at all N pages as images, not just at the compile log.

## Phase 0 — Intake

Read the poster first if one exists: sample the hex values, identify the display face,
measure the margin as a fraction of the width (that fraction is what transfers, not the
absolute inches). If the brief states the system in words, the words win.

| Question | Default |
|---|---|
| Aspect | `aspectratio=169` (16 × 9 cm page) |
| Frames | spoken minutes ÷ 1.25; 20 min = 12 frames at 75 s |
| Copy | locked — never rewrite; shrink type to the floor, then cut words |
| Notes | `\note{}` per frame, ≥ 60 words, with the numbers in them |
| Deliverables | `.tex`, `.pdf`, `speaker-notes.md`, `README.md` |
| Folder | `presentations/<YYYY-MM-DD>-<event-slug>/` |

Ask only whether the copy is final. Locked copy makes this a typographic fitting
exercise; open copy makes it a writing job, and they take different amounts of time.

## Phase 1 — Toolchain

```bash
which xelatex pdftoppm pdfinfo pdffonts
python3 -c "import fontspec" 2>/dev/null || true
ls "/System/Library/Fonts/Supplemental/Arial Black.ttf"
```

Compile from the directory holding the `.tex`, with the repo preamble on the path:

```bash
cd presentations/<slug>/tex
TEXINPUTS=../../../Preambles:$TEXINPUTS xelatex -interaction=nonstopmode deck.tex
```

Two passes minimum. `current page` in overlay TikZ is undefined on pass one, so a
single-pass PDF has every absolutely positioned element in the wrong place — or absent.
Three passes if the deck has a bibliography.

## Phase 2 — Map the poster onto the page

This is the whole trick, and it is arithmetic, so do it once and write it down.

```text
Beamer 169 page = 16 cm × 9 cm
Poster canvas   = 13.333 in × 7.5 in
⇒ 1 poster inch  = 1.2 cm on the page      (16 / 13.333)
⇒ 1 poster point = 0.4724 page points      (1.2 / 2.54)
```

Then every coordinate you measured on the poster transfers literally:

```latex
\newcommand{\X}[1]{{1.2*(#1)}}   % x in poster inches → page cm
\newcommand{\Y}[1]{{9-1.2*(#1)}} % y, flipped to TikZ's bottom-left origin
\newcommand{\dsp}[1]{\pgfmathsetmacro{\a}{#1*0.4724}\pgfmathsetmacro{\b}{\a*1.12}%
  \displayfont\fontsize{\a pt}{\b pt}\selectfont}
```

Keep the braces around `1.2*(…)`: an unbraced coordinate containing parentheses
(`(1.2*(7.98), …)`) is parsed by TikZ as a *node name*, and you get
`No shape named '1' is known`. With the braces, `({1.2*(7.98)},{9-1.2*(2.02)})` parses
as arithmetic. Write text widths as plain dimensions (`text width=14.08cm`); a
`\pgfmathparse` inside a key value breaks the key parser.

A 40 pt poster title becomes 18.9 pt on the page and looks identical when projected,
because everything shrank by the same factor. Do not "round up" to Beamer's comfortable
11 pt body size — that changes the design's density and every column will overflow.

Keep the design's margin as a fraction: 0.8 in on a 13.333 in poster is 6% of the width,
so 0.96 cm on the page.

## Phase 3 — The frame skeleton

Draw the furniture once, in an environment, so the title y and footer rule cannot drift
between frames. Plain frames, full-bleed background, hand-placed footer.

```latex
\newenvironment{talkframe}[3]{%  #1 label  #2 section  #3 title
  \begin{frame}[plain]
  \begin{tikzpicture}[remember picture, overlay]
    \fill[bgtone] (current page.south west) rectangle (current page.north east);
    \node[anchor=west,inner sep=0] at (\X{0.8},\Y{0.55}) {\monolab{#1}};
    \node[anchor=east,inner sep=0] at (\X{12.5333},\Y{0.55}) {\monolab{#2}};
    \begin{scope}[shift={(current page.south west)}]   % origin = page corner
    \node[anchor=north west,inner sep=0,text width=14.08cm,align=left]
      at (\X{0.8},\Y{0.95}) {\dsp{40}\color{fg} #3\par};
}{%
    \draw[rulecolor,line width=0.19pt] (\X{0.8},\Y{6.95}) -- (\X{12.5333},\Y{6.95});
    \node[anchor=west,inner sep=0] at (\X{0.8},\Y{7.08}) {\monofoot{GCSCP · PQC \& CYBERSECURITY}};
    \node[anchor=east,inner sep=0] at (\X{12.5333},\Y{7.08}) {\monofoot{\insertframenumber\ / 12}};
    \end{scope}
    \fill[accent] (current page.south west) rectangle ++(16,0.108);
  \end{tikzpicture}
  \end{frame}
}
```

The `shift` scope matters: without it every coordinate is relative to wherever the
frame's text cursor happens to be, so the artwork lands off-page. Draw the page-sized
fill and the bottom strip *outside* the scope, since they reference `current page`
directly.

`\begin{frame}[plain]` suppresses Beamer's headline, footline and sidebars but keeps the
background canvas, which is what you want when you are drawing everything yourself.

Do not wrap `\begin{frame}…\end{frame}` in a custom environment — Beamer collects frame
bodies and will fail with `File ended while scanning use of \beamer@collect@@body`. Use
paired macros instead: `\talkstart{label}{section}{title}` opens the picture and
`\talkend` closes it, both called inside a normal frame.
Override the project preamble's decorations after `\input{header}`:

```latex
\setbeamertemplate{background}{}          % kills the channel watermark
\setbeamertemplate{navigation symbols}{}
\setbeamertemplate{footline}{}
\setbeamercolor{background canvas}{bg=bgtone}
```

## Phase 4 — Primitives that keep it consistent

- Cards: `\fill` a rectangle, or `\draw[rulecolor]` it — never `\draw` with a fill colour
  change in the same path, or the outline inherits it.
- Hairlines: `line width=0.19pt`. In TikZ a "thin" line is 0.4 pt and reads as a heavy
  band at poster scale.
- Dots: `\fill (x,y) circle[radius=0.6mm];`.
- Charts: compute bar ends with `\pgfmathparse` and store them, or hard-code from the
  scale factor — do not eyeball.
- Tracking: `\addfontfeatures{LetterSpace=22}` works under XeLaTeX (verified: 43.2 pt →
  53.3 pt on a 7-character string at 8 pt). Values are percent of em, so a 1.5 pt track
  on a 7.5 pt footer is `LetterSpace=20`.
- Type floors at page scale: 11 pt title, 6.6 pt body, 4.7 pt caption, 3.5 pt footer.
  Those numbers look tiny in an editor and correct on a projector; resist inflating them.

## Phase 5 — Writing the frames

One frame per idea. The sequence that works for a talk (and the one the copy usually
implies): title → promise → problem in three beats → the standard/answer → what changes →
the plan → the clock → the ask. Every frame gets a mono label, a section number, a title,
and at most one visual argument.

Keep the visual grammar identical across frames: one accent fill per frame, rules only as
separators, nothing decorative. If a frame needs a second yellow element to work, the
frame is doing two things.

## Phase 6 — Compile, rasterise, look

```bash
TEXINPUTS=../../../Preambles:$TEXINPUTS xelatex -interaction=nonstopmode deck.tex
pdftoppm -r 110 -png deck.pdf renders/slide
```

Read every PNG. In order, look for: text running past its box, two elements overlapping,
a word orphaned on its own line, content inside the edge exclusion zone, a footer
colliding with body copy, and optical imbalance (heavy left column, empty right half).
Fix in the `.tex`, recompile, re-render. One pass means you did not look.

LaTeX will not stop you: overfull boxes are warnings, and an overflowing `\node` is not
even that. The rendered page is the only source of truth.

## Phase 7 — QA gate

```bash
python3 ../../.claude/skills/build-talk-deck/scripts/audit_pdf.py deck.pdf --size 16x9
python3 ../../.claude/skills/build-talk-deck/scripts/extract_notes.py deck.tex
```

The auditor checks page count, page size, and that every font is embedded (a venue
machine without Arial Black will otherwise substitute and reflow your titles). The
extractor proves every frame has notes and writes `speaker-notes.md`.

Then confirm by eye:

1. Every page looked at, at 110 dpi or better.
2. Furniture identical on every content frame; title baseline identical.
3. First frame has no footer; last frame's closing line clears the footer rule.
4. Notes exist for all frames and contain the numbers.
5. PDF opens, page count matches the frame count, page size is 16 × 9 cm.

## Failure modes

| Symptom | Cause | Fix |
|---|---|---|
| Everything stacked at the origin | `remember picture` with one pass | compile twice |
| Watermark text behind the content | repo preamble's background template | `\setbeamertemplate{background}{}` |
| White band at the page edge | canvas colour not set per frame | `\setbeamercolor{background canvas}{bg=...}` on a plain frame |
| Title reflows to two lines | Beamer's default text width | explicit `text width` + `align=left` |
| Weird gaps in a text node | `\\` inside a `text width` node | blank line (paragraph break), not `\\` |
| Footnote-sized label unreadable | judged on screen, not projected | compute page scale, trust it |
| Font silently substituted | system font absent on the venue laptop | embed + `pdffonts` check, and ship the PDF |
| Notes invisible in the PDF | `\note{}` is article-mode only | extract to `speaker-notes.md`; optional `show only notes` build |
| `No shape named '1' is known` | unbraced coordinate expression | `\X{1}` → `{{1.2*(#1)}}` |
| Artwork offset by a few cm | no page-origin scope | `\begin{scope}[shift={(current page.south west)}]` |
| `Incomplete \iffalse` | frame inside a custom environment | paired open/close macros |
| `Unknown function 'conservatively'` | comma inside a `\foreach` field | brace the field: `{sign, conservatively}` |

## Notes

Give every frame a title the extractor can find — `\frametitle{…}`, the third argument
of your frame macro, or a `% title: …` comment directly above the frame. Untitled frames
land in the notes file as "(untitled)".

Write `\note{}` as the talk, not as stage directions. "Say the statistic" is worthless
when the screen is gone; the number itself is the note. Keep braces balanced and avoid
nested braces inside notes so the extractor stays a simple parser.

## When PowerPoint is genuinely required

Read `references/pptx-fallback.md`. Build it last, from the finished Beamer copy, and
accept that you are now maintaining two sources — say so in the README rather than
pretending the PDF came from the PPTX.
