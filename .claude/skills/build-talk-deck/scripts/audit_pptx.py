#!/usr/bin/env python3
"""
audit_pptx.py — geometry, notes and consistency checks for a built talk deck.

Catches the things a human eye misses at 2 am: shapes hanging off the canvas,
text inside the edge exclusion zone, a slide with no speaker notes, titles that
drift by 0.1 in, and footers that only exist on some slides.

    python3 audit_pptx.py deck.pptx --size 13.333x7.5 --edge 0.4

Exit code 1 if anything is flagged, so it can gate a build.
"""

import argparse
import sys

from pptx import Presentation
from pptx.enum.text import MSO_AUTO_SIZE
from pptx.util import Emu

EMU = 914400.0


def inches(v):
    return None if v is None else v / EMU


def shape_text(shape):
    try:
        if shape.has_text_frame:
            return " ".join(p.text for p in shape.text_frame.paragraphs).strip()
    except Exception:
        pass
    return ""


def iter_shapes(shapes):
    for sh in shapes:
        if sh.shape_type is not None and str(sh.shape_type).startswith("GROUP"):
            yield from iter_shapes(sh.shapes)
        else:
            yield sh


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pptx")
    ap.add_argument("--size", default="13.333x7.5", help="WxH in inches")
    ap.add_argument("--edge", type=float, default=0.4,
                    help="keep-clear zone from every edge, inches")
    ap.add_argument("--footer-zone", type=float, default=0.58,
                    help="bottom band exempt from the edge rule, inches")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    W, H = (float(x) for x in args.size.lower().split("x"))
    prs = Presentation(args.pptx)
    sw, sh = inches(prs.slide_width), inches(prs.slide_height)

    problems = []
    notes_report = []
    title_ys = []
    rules = []

    print(f"file      {args.pptx}")
    print(f"canvas    {sw:.2f} x {sh:.2f} in  "
          f"({'OK' if abs(sw - W) < 0.01 and abs(sh - H) < 0.01 else 'MISMATCH ' + args.size})")
    print(f"slides    {len(prs.slides._sldIdLst)}")
    print()

    if abs(sw - W) > 0.01 or abs(sh - H) > 0.01:
        problems.append(f"canvas is {sw:.2f}x{sh:.2f}, expected {W}x{H}")

    for n, slide in enumerate(prs.slides, start=1):
        shapes = list(iter_shapes(slide.shapes))
        for sp in shapes:
            x, y = inches(sp.left), inches(sp.top)
            w, h = inches(sp.width), inches(sp.height)
            if None in (x, y, w, h):
                continue
            name = shape_text(sp)[:34] or sp.shape_type
            # off-canvas / negative
            if x < -0.01 or y < -0.01 or x + w > sw + 0.01 or y + h > sh + 0.01:
                problems.append(f"s{n}: off-canvas  {name!r} "
                                f"({x:.2f},{y:.2f}) {w:.2f}x{h:.2f}")
            # full-bleed background is allowed to touch every edge
            if w >= sw - 0.02 and h >= sh - 0.02:
                continue
            # footer strip exempt
            if y >= sh - args.footer_zone:
                continue
            if x < args.edge - 0.005 or y < args.edge - 0.005 \
               or x + w > sw - args.edge + 0.005 or y + h > sh - args.edge + 0.005:
                problems.append(f"s{n}: inside {args.edge}in edge zone  {name!r} "
                                f"({x:.2f},{y:.2f}) {w:.2f}x{h:.2f}")
            # autofit / margins, the two silent reflow causes
            if sp.has_text_frame and shape_text(sp):
                tf = sp.text_frame
                if tf.auto_size not in (None, MSO_AUTO_SIZE.NONE):
                    problems.append(f"s{n}: autofit on  {name!r}")
                m = (tf.margin_left, tf.margin_right, tf.margin_top, tf.margin_bottom)
                if any(v not in (0, None) for v in m):
                    problems.append(f"s{n}: non-zero text margins  {name!r}")

        # notes
        notes = ""
        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_text_frame.text.strip()
        notes_report.append((n, len(notes.split())))
        if len(notes.split()) < 25:
            problems.append(f"s{n}: speaker notes missing or too thin "
                            f"({len(notes.split())} words)")

        # title heuristic: largest top-of-slide text run
        best = None
        for sp in shapes:
            t = shape_text(sp)
            if not t or not sp.has_text_frame:
                continue
            y = inches(sp.top) or 0
            if not (0.6 <= y <= 1.6):
                continue
            size = max((r.font.size.pt for p in sp.text_frame.paragraphs
                        for r in p.runs if r.font.size), default=0)
            if size >= 24 and (best is None or size > best[1]):
                best = (y, size, t[:30])
        if best:
            title_ys.append((n, best[0], best[1], best[2]))

        # horizontal rules in the footer band
        for sp in shapes:
            w, h = inches(sp.width) or 0, inches(sp.height) or 0
            y = inches(sp.top) or 0
            if h <= 0.03 and w >= 6 and y >= sh - args.footer_zone:
                rules.append((n, round(y, 3)))

    print("speaker notes (words)")
    print("  " + "  ".join(f"{n:02d}:{c}" for n, c in notes_report))
    print()

    if title_ys:
        ys = sorted({round(y, 2) for _, y, _, _ in title_ys})
        sizes = sorted({s for _, _, s, _ in title_ys})
        print(f"titles    {len(title_ys)} slides, y={ys}, sizes={sizes}")
        if len(ys) > 1:
            problems.append(f"title y varies across slides: {ys}")
        print()

    if rules:
        uniq = sorted({y for _, y in rules})
        print(f"rules     footer-band rules at y={uniq}")
        for y in uniq:
            missing = [n for n in range(1, len(prs.slides._sldIdLst) + 1)
                       if (n, y) not in rules]
            if missing:
                print(f"          note: y={y} absent on slides {missing} "
                      f"(expected only on a title slide)")
        print()

    if problems:
        print(f"FLAGGED ({len(problems)})")
        for p in problems:
            print("  !", p)
        return 1

    print("clean: geometry, edges, notes and consistency all pass")
    return 0


if __name__ == "__main__":
    sys.exit(main())
