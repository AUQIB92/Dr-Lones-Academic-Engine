#!/usr/bin/env python3
"""check-a11y.py — the accessibility gate the course site never had.

The site passes about 70-75% of WCAG 2.2 AA on structure and fails 1.4.3
contrast across its entire metadata family. This script makes both facts
checkable in CI instead of asserted in a doc.

WHAT IT CHECKS (WCAG 2.2 AA)
  structure   img alt (1.1.1), table caption/aria-label (1.3.1), heading order
              (1.3.1), one h1 (1.3.1), html lang (3.1.1), link text (2.4.4),
              iframe title (4.1.2)
  contrast    A curated set of foreground/background token pairs, because a
              real render is not available to a toolchain-free gate (1.4.3)

WHY A CURATED PAIR LIST
  Computing contrast for *rendered* text needs a browser. Instead the script
  reads the design tokens straight out of docs/assets/site.css and checks the
  pairs the stylesheet actually uses — `--secondary` on `--page-bg` for links,
  `--muted` for `.text-muted`, and the two `color-mix()` brass values used for
  eyebrows and accent badges. If a new selector introduces a pair nobody
  listed, this gate cannot see it; that limitation is stated rather than
  hidden.

USAGE
  python3 scripts/check-a11y.py            # exit 1 on any finding
  python3 scripts/check-a11y.py --advisory # report, always exit 0 (CI ramp)
  python3 scripts/check-a11y.py --only contrast
"""

import argparse
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DOCS = REPO / "docs"
CSS = DOCS / "assets" / "site.css"

# Normal text needs 4.5:1; large text (>=24px, or >=18.66px bold) needs 3:1.
AA_NORMAL = 4.5
AA_LARGE = 3.0

# Pairs the stylesheet actually uses. expr may be a token name, a hex, or
# mix(token N%, token).
PAIRS = [
    ("--secondary on page bg (links, p a, li a)", "secondary", "page-bg", AA_NORMAL),
    ("--muted on page bg (.text-muted, .facts span)", "muted", "page-bg", AA_NORMAL),
    ("--ink-soft on page bg", "ink-soft", "page-bg", AA_NORMAL),
    ("--ink on page bg (body copy)", "ink", "page-bg", AA_NORMAL),
    ("section eyebrow: mix(accent 45%, ink) on page bg", "mix(accent 45%,ink)", "page-bg", AA_NORMAL),
    ("badge accent: mix(accent 50%, ink) on page bg", "mix(accent 50%,ink)", "page-bg", AA_NORMAL),
    ("badge: --secondary on page bg", "secondary", "page-bg", AA_NORMAL),
    ("nav link on surface", "secondary", "surface", AA_NORMAL),
]


# --------------------------------------------------------------------------
# colour
# --------------------------------------------------------------------------

def hex_to_rgb(value: str):
    v = value.strip().lstrip("#")
    if len(v) == 3:
        v = "".join(c * 2 for c in v)
    return tuple(int(v[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def rgb_to_hex(rgb):
    return "#" + "".join(f"{round(c * 255):02x}" for c in rgb)


def linear(c: float) -> float:
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def luminance(rgb) -> float:
    r, g, b = (linear(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(fg: str, bg: str) -> float:
    l1, l2 = luminance(hex_to_rgb(fg)), luminance(hex_to_rgb(bg))
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def mix(a: str, b: str, pct: int) -> str:
    """color-mix(in srgb, a pct%, b) — sRGB, matching CSS behaviour closely."""
    ra, rb = hex_to_rgb(a), hex_to_rgb(b)
    w = pct / 100.0
    return rgb_to_hex(tuple(w * x + (1 - w) * y for x, y in zip(ra, rb)))


# --------------------------------------------------------------------------
# css tokens
# --------------------------------------------------------------------------

VAR_RE = re.compile(r"--([a-z0-9-]+)\s*:\s*(#[0-9a-fA-F]{3,6})\s*;")


def parse_tokens(css: str) -> dict:
    """Light-theme tokens from the first :root block; dark from the media block."""
    light, dark = {}, {}
    blocks = re.findall(r"\{([^{}]*)\}", css, flags=re.S)
    # First block with --page-bg is the light :root.
    for block in blocks:
        found = dict(VAR_RE.findall(block))
        if "page-bg" in found and not light:
            light = {("--" + k): ("#" + v if not v.startswith("#") else v) for k, v in found.items()}
        elif "page-bg" in found and light and not dark:
            dark = {("--" + k): ("#" + v if not v.startswith("#") else v) for k, v in found.items()}
    return {"light": light, "dark": dark}


def resolve(expr: str, tokens: dict) -> str:
    expr = expr.strip()
    m = re.match(r"mix\(\s*([a-z0-9-]+)\s+(\d+)%\s*,\s*([a-z0-9-]+)\s*\)", expr)
    if m:
        a = tokens["--" + m.group(1)]
        b = tokens["--" + m.group(3)]
        return mix(a, b, int(m.group(2)))
    if expr.startswith("#"):
        return expr
    return tokens["--" + expr]


# --------------------------------------------------------------------------
# html structure
# --------------------------------------------------------------------------

class Scanner(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.imgs, self.tables, self.iframes = [], [], []
        self.headings = []
        self.lang = None
        self.anchors = []
        self._anchor = None
        self._anchor_text = []
        self._table_stack = []
        self._table_has_caption = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        line = self.getpos()[0]
        if tag == "html":
            self.lang = a.get("lang")
        elif tag == "img":
            self.imgs.append((line, a.get("alt"), a.get("aria-hidden")))
        elif tag == "iframe":
            self.iframes.append((line, a.get("title")))
        elif tag == "table":
            label = a.get("aria-label") or a.get("aria-labelledby") or a.get("role") == "presentation"
            self._table_stack.append((line, bool(label), False))
        elif tag == "caption" and self._table_stack:
            line0, label, _ = self._table_stack.pop()
            self._table_stack.append((line0, True, True))
        elif tag in ("td", "tr") and self._table_stack:
            pass
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.headings.append((line, int(tag[1])))
        elif tag == "a":
            # Pandoc's code-line anchors are aria-hidden + tabindex=-1 on purpose;
            # they are not interactive and must not be counted as link-text failures.
            hidden = a.get("aria-hidden") == "true" or a.get("tabindex") == "-1"
            self._anchor = (line, a.get("aria-label"), hidden)
            self._anchor_text = []

    def handle_endtag(self, tag):
        if tag == "table" and self._table_stack:
            line, label, _ = self._table_stack.pop()
            self.tables.append((line, label))
        elif tag == "a" and self._anchor:
            line, aria, hidden = self._anchor
            text = "".join(self._anchor_text).strip()
            if not hidden:
                self.anchors.append((line, text, aria))
            self._anchor = None

    def handle_data(self, data):
        if self._anchor is not None:
            self._anchor_text.append(data)


def scan_html(path: Path):
    sc = Scanner()
    sc.feed(path.read_text(errors="replace"))
    findings = []

    rel = path.relative_to(REPO).as_posix()

    if not sc.lang:
        findings.append((rel, 0, "3.1.1", "no lang attribute on <html>"))

    for line, alt, hidden in sc.imgs:
        if hidden == "true":
            continue
        # alt="" is correct for a decorative image; only a *missing* attribute fails.
        if alt is None:
            findings.append((rel, line, "1.1.1", "<img> without an alt attribute"))

    for line, labelled in sc.tables:
        if not labelled:
            findings.append((rel, line, "1.3.1", "<table> with no caption or aria-label"))

    for line, title in sc.iframes:
        if not title:
            findings.append((rel, line, "4.1.2", "<iframe> without title"))

    h1s = [h for h in sc.headings if h[1] == 1]
    if len(h1s) != 1:
        findings.append((rel, 0, "1.3.1", f"expected exactly one <h1>, found {len(h1s)}"))

    prev = None
    for line, level in sc.headings:
        if prev is not None and level > prev + 1:
            findings.append((rel, line, "1.3.1", f"heading level jumps h{prev} → h{level}"))
        prev = level

    for line, text, aria in sc.anchors:
        if not text and not aria:
            findings.append((rel, line, "2.4.4", "link with no discernible text"))

    return findings


def load_baseline(path: Path):
    data = json.loads(path.read_text())
    counts = {}
    for e in data.get("entries", []):
        counts[(e["file"], e["sc"])] = e["count"]
    return counts


def split_known(findings, baseline):
    """Return (new, known, resolved) against a per-(file, SC) count baseline."""
    from collections import Counter
    current = Counter((f[0], f[2]) for f in findings)
    new, known = [], []
    seen = Counter()
    for f in findings:
        key = (f[0], f[2])
        seen[key] += 1
        if seen[key] <= baseline.get(key, 0):
            known.append(f)
        else:
            new.append(f)
    resolved = {k: v - current.get(k, 0) for k, v in baseline.items() if current.get(k, 0) < v}
    return new, known, resolved


def write_baseline(path: Path, findings) -> None:
    from collections import Counter
    counts = Counter((f[0], f[2]) for f in findings)
    entries = [
        {"file": file, "sc": sc, "count": n}
        for (file, sc), n in sorted(counts.items())
    ]
    path.write_text(json.dumps({
        "_comment": (
            "Known accessibility debt, per file and WCAG success criterion. "
            "A finding that exceeds its count here fails the gate; reducing one "
            "is welcome and should be committed by re-running --update-baseline."
        ),
        "total": len(findings),
        "entries": entries,
    }, indent=2) + "\n")


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--advisory", action="store_true", help="always exit 0")
    ap.add_argument("--only", choices=["structure", "contrast"], help="run one half")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--baseline", type=Path, help="JSON baseline of known findings")
    ap.add_argument("--update-baseline", type=Path, help="write current findings as the baseline")
    args = ap.parse_args()

    if not CSS.exists():
        print(f"error: {CSS} not found", file=sys.stderr)
        return 2

    tokens = parse_tokens(CSS.read_text())
    findings = []
    contrast_rows = []

    if args.only != "contrast":
        for page in sorted(DOCS.rglob("*.html")):
            findings.extend(scan_html(page))

    if args.only != "structure":
        for scheme, toks in (("light", tokens["light"]), ("dark", tokens["dark"])):
            if not toks:
                continue
            for label, fg_expr, bg_expr, need in PAIRS:
                try:
                    fg, bg = resolve(fg_expr, toks), resolve(bg_expr, toks)
                except KeyError as exc:
                    findings.append(("<css>", 0, "1.4.3", f"{scheme}: unknown token {exc}"))
                    continue
                ratio = contrast(fg, bg)
                contrast_rows.append({
                    "scheme": scheme, "pair": label, "fg": fg, "bg": bg,
                    "ratio": round(ratio, 2), "needs": need, "pass": ratio >= need,
                })
                if ratio < need:
                    findings.append((
                        "docs/assets/site.css", 0, "1.4.3",
                        f"{scheme}: {label} = {ratio:.2f}:1 (needs {need}:1) [{fg} on {bg}]",
                    ))

    if args.update_baseline:
        write_baseline(args.update_baseline, findings)
        print(f"baseline written: {args.update_baseline} ({len(findings)} finding(s) recorded as known)")
        return 0

    new, known, resolved = findings, [], {}
    if args.baseline:
        if not args.baseline.exists():
            print(f"error: baseline not found: {args.baseline}", file=sys.stderr)
            return 2
        new, known, resolved = split_known(findings, load_baseline(args.baseline))

    if args.json:
        print(json.dumps({
            "findings": findings,
            "new": new,
            "known": len(known),
            "resolved": resolved,
            "contrast": contrast_rows,
        }, indent=2))
    else:
        print("── check-a11y (WCAG 2.2 AA, curated pair list) ──")
        if contrast_rows:
            print("\ncontrast:")
            for row in contrast_rows:
                mark = "ok  " if row["pass"] else "FAIL"
                print(f"  {mark} {row['scheme']:5} {row['ratio']:5.2f}:1  {row['pair']}")
        if known:
            print(f"\nknown debt (baselined, not fixed): {len(known)}")
        for label, group in (("NEW", new),):
            if not group:
                continue
            print(f"\n{label} findings ({len(group)}):")
            by_code = {}
            for rel, line, code, msg in group:
                by_code.setdefault(code, []).append((rel, line, msg))
            for code in sorted(by_code):
                print(f"\n  SC {code}")
                for rel, line, msg in by_code[code][:40]:
                    where = f"{rel}:{line}" if line else rel
                    print(f"    {where}  {msg}")
                extra = len(by_code[code]) - 40
                if extra > 0:
                    print(f"    … and {extra} more")
        if resolved:
            print("\nresolved since baseline (re-run --update-baseline to lock the win):")
            for (file, sc), n in list(resolved.items())[:10]:
                print(f"  {file}  SC {sc}: {n} fewer")
        if not new and not known:
            print("\nno findings — all curated checks pass")

    if args.advisory:
        print("\n(advisory mode: exit 0 regardless)")
        return 0
    return 1 if new else 0


if __name__ == "__main__":
    sys.exit(main())
