#!/usr/bin/env python3
"""
audit_pdf.py — the checks a compiled talk deck must pass before it ships.

Page count, page geometry (a 16:9 deck that is secretly 4:3 projects with bars),
and font embedding (an unembedded Arial Black is substituted by whatever the venue
laptop has, and every title reflows).

    python3 audit_pdf.py deck.pdf --size 16x9 --expect-pages 12

Exit code 1 if anything is flagged.
"""

import argparse
import re
import subprocess
import sys


def run(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True).stdout
    except FileNotFoundError:
        sys.exit(f"missing tool: {cmd[0]}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--size", default="16x9", help="expected page size in cm, WxH")
    ap.add_argument("--expect-pages", type=int, default=None)
    ap.add_argument("--tolerance", type=float, default=0.02, help="cm")
    args = ap.parse_args()

    info = run(["pdfinfo", args.pdf])
    pages = int(re.search(r"^Pages:\s+(\d+)", info, re.M).group(1))
    m = re.search(r"^Page size:\s+([\d.]+)\s+x\s+([\d.]+)\s+pts", info, re.M)
    wpt, hpt = float(m.group(1)), float(m.group(2))
    wcm, hcm = wpt / 72 * 2.54, hpt / 72 * 2.54

    problems = []
    print(f"file    {args.pdf}")
    print(f"pages   {pages}" + (f"  (expected {args.expect_pages})"
                                if args.expect_pages else ""))
    print(f"size    {wcm:.2f} x {hcm:.2f} cm   ratio {wcm / hcm:.4f}"
          f"   ({wpt:.1f} x {hpt:.1f} pt)")

    want_w, want_h = (float(v) for v in args.size.lower().split("x"))
    if abs(wcm - want_w) > args.tolerance or abs(hcm - want_h) > args.tolerance:
        problems.append(f"page is {wcm:.2f}x{hcm:.2f} cm, expected {want_w}x{want_h}")
    if abs((wcm / hcm) - (want_w / want_h)) > 0.005:
        problems.append(f"aspect ratio {wcm / hcm:.4f} is not {want_w / want_h:.4f}")
    if args.expect_pages and pages != args.expect_pages:
        problems.append(f"{pages} pages, expected {args.expect_pages}")

    fonts = run(["pdffonts", args.pdf]).splitlines()[2:]
    unembedded, faces = [], set()
    for line in fonts:
        if not line.strip():
            continue
        cols = line.split()
        name, emb = cols[0], cols[-5]
        faces.add(name.split("+")[-1])
        if emb != "yes":
            unembedded.append(name)
    print(f"fonts   {len(faces)} face(s): {', '.join(sorted(faces)) or 'none'}")
    for f in unembedded:
        problems.append(f"font not embedded: {f}")

    if problems:
        print(f"\nFLAGGED ({len(problems)})")
        for p in problems:
            print("  !", p)
        return 1
    print("\nclean: pages, geometry and font embedding all pass")
    return 0


if __name__ == "__main__":
    sys.exit(main())
