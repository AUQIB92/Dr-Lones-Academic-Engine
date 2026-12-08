#!/usr/bin/env python3
"""slide_metrics.py — deterministic density metrics for a Beamer deck.

`quality_score.py` checks syntax, citations and hardcoded paths; it does NOT
measure whether a slide is readable. This script does the opposite: it measures
the things a student actually experiences — words per frame, how many frames
carry a diagram, how many coloured boxes compete for attention, and the
smallest font in the file.

It exists so "less text, more visual" is a number that can be checked before
and after a redesign, not an impression.

"Frames" means every slide the audience sees: content frames, a title frame,
`\transitionslide` slides and `\sectiondivider` slides. PDF pages can exceed
frames when a frame uses `allowframebreaks`.

USAGE
  python3 scripts/slide_metrics.py Slides/CS502/13-classical-problems-monitors.tex
  python3 scripts/slide_metrics.py <file.tex> --json out.json
  python3 scripts/slide_metrics.py <file.tex> --baseline before.json --check
        # exit 1 if the frame count moved more than 5% or density got worse

THRESHOLDS (warn-only unless --check)
  words/frame      > 80   too much prose for one slide
  boxes/frame      > 2    INV-7 (max two coloured boxes)
  tiny fonts       \\tiny / \\scriptsize anywhere
"""

import argparse
import json
import re
import statistics
import sys
from pathlib import Path

TEXT_LIMIT = 80
BOX_LIMIT = 2
TINY = ("\\tiny", "\\scriptsize")


def strip_noise(frame: str) -> str:
    """Remove TikZ bodies, code, tables and LaTeX comments so only prose remains."""
    f = re.sub(r"\\begin\{tikzpicture\}.*?\\end\{tikzpicture\}", " ", frame, flags=re.S)
    f = re.sub(r"\\begin\{lstlisting\}.*?\\end\{lstlisting\}", " ", f, flags=re.S)
    # A table is structured data, not prose: its cells are read as a grid, not
    # as sentences, so they must not inflate the "wall of text" count.
    f = re.sub(r"\\begin\{tabular\}.*?\\end\{tabular\}", " ", f, flags=re.S)
    f = re.sub(r"\\begin\{verbatim\}.*?\\end\{verbatim\}", " ", f, flags=re.S)
    # LaTeX comments are source, not slide text. Strip them before counting
    # (an escaped \%% is a literal percent sign and is left alone).
    f = re.sub(r"(?<!\\)%.*", " ", f)
    f = re.sub(r"\\[a-zA-Z@]+\*?(\[[^\]]*\])?", " ", f)
    f = re.sub(r"[{}$&%_^~\\]", " ", f)
    return f


def words(s: str) -> int:
    return len([w for w in re.split(r"\s+", s) if w.strip()])


def analyse(path: Path) -> dict:
    text = path.read_text()
    frames = re.findall(r"\\begin\{frame\}(\[[^\]]*\])?(.*?)\\end\{frame\}", text, re.S)
    title_frames = len(re.findall(r"\\frame\{\\titlepage\}", text))
    trans = len(re.findall(r"\\transitionslide\{", text))
    dividers = len(re.findall(r"\\sectiondivider\{", text))

    per = []
    for _, body in frames:
        w = words(strip_noise(body))
        per.append({
            "words": w,
            "tikz": body.count("\\begin{tikzpicture}"),
            "boxes": sum(body.count(e) for e in
                         ("\\begin{block}", "\\begin{exampleblock}", "\\begin{alertblock}")),
            "tables": body.count("\\begin{tabular}"),
            "code": body.count("\\begin{lstlisting}") + body.count("\\begin{verbatim}"),
            "columns": body.count("\\begin{columns}"),
        })

    ws = [p["words"] for p in per] or [0]
    # Every slide the audience sees: content frames, a title frame, transition
    # frames (\transitionslide) and section dividers (\sectiondivider). The
    # frame-count budget (create-lecture constraint 12) is measured over all of
    # them, not just \begin{frame} bodies.
    total_frames = len(frames) + title_frames + trans + dividers
    # A diagram frame is a content frame that actually contains a picture.
    # Transition/divider slides are not diagrams.
    tikz_frames = sum(1 for p in per if p["tikz"])
    heavy = sum(1 for p in per if p["words"] > TEXT_LIMIT)
    over_boxes = sum(1 for p in per if p["boxes"] > BOX_LIMIT)

    return {
        "file": str(path),
        "frames": total_frames,
        "prose_frames": len(frames),
        "pages": None,
        "mean_words": round(statistics.mean(ws), 1),
        "median_words": round(statistics.median(ws), 1),
        "max_words": max(ws),
        "heavy_frames": heavy,
        "heavy_pct": round(100 * heavy / max(1, len(frames))),
        "tikz_frames": tikz_frames,
        "tikz_pct": round(100 * tikz_frames / max(1, total_frames)),
        "tikz_total": text.count("\\begin{tikzpicture}"),
        "boxes_total": sum(p["boxes"] for p in per),
        "frames_over_2_boxes": over_boxes,
        "table_frames": sum(1 for p in per if p["tables"]),
        "code_frames": sum(1 for p in per if p["code"]),
        "columns_frames": sum(1 for p in per if p["columns"]),
        "tiny_font_uses": sum(text.count(t) for t in TINY),
        "frames_detail": per,
    }


def pdf_pages(tex: Path):
    pdf = tex.with_suffix(".pdf")
    if not pdf.exists():
        return None
    try:
        import subprocess
        out = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout
        m = re.search(r"^Pages:\s+(\d+)", out, re.M)
        return int(m.group(1)) if m else None
    except Exception:
        return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("tex", type=Path)
    ap.add_argument("--json", type=Path)
    ap.add_argument("--baseline", type=Path)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    if not args.tex.exists():
        print(f"error: {args.tex} not found", file=sys.stderr)
        return 2

    m = analyse(args.tex)
    m["pages"] = pdf_pages(args.tex)

    if args.json:
        args.json.write_text(json.dumps(m, indent=2) + "\n")
        print(f"metrics written: {args.json}")

    if not args.quiet:
        print(f"── {args.tex.name} ──")
        print(f"  frames          {m['frames']}  ({m['pages'] or '?'} PDF pages)")
        print(f"  words/frame     mean {m['mean_words']}, median {m['median_words']}, max {m['max_words']}")
        print(f"  heavy frames    {m['heavy_frames']} >{TEXT_LIMIT} words ({m['heavy_pct']}%)")
        print(f"  frames w/ TikZ  {m['tikz_frames']} ({m['tikz_pct']}%), {m['tikz_total']} pictures")
        print(f"  boxes           {m['boxes_total']} total, {m['frames_over_2_boxes']} frames >{BOX_LIMIT}")
        print(f"  code frames     {m['code_frames']}")
        print(f"  tiny fonts      {m['tiny_font_uses']} use(s) of \\tiny/\\scriptsize")

    problems = []
    if m["tiny_font_uses"]:
        problems.append(f"{m['tiny_font_uses']} tiny-font use(s) — below back-of-room legibility")
    if m["frames_over_2_boxes"]:
        problems.append(f"{m['frames_over_2_boxes']} frame(s) exceed INV-7's two-box limit")

    if args.check:
        if not args.baseline or not args.baseline.exists():
            print("error: --check needs --baseline", file=sys.stderr)
            return 2
        base = json.loads(args.baseline.read_text())
        drift = abs(m["frames"] - base["frames"]) / max(1, base["frames"])
        if drift > 0.05:
            problems.append(
                f"frame count drifted {base['frames']} → {m['frames']} ({drift*100:.1f}%, limit 5%)")
        if m["mean_words"] > base["mean_words"] + 2:
            problems.append(
                f"mean words rose {base['mean_words']} → {m['mean_words']}")
        if m["tikz_frames"] < base["tikz_frames"]:
            problems.append(
                f"diagram frames fell {base['tikz_frames']} → {m['tikz_frames']}")

    if problems:
        print("\nfindings:")
        for p in problems:
            print(f"  - {p}")
        return 1 if args.check else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
