"""Deterministic checks that what a scene SHOWS agrees with its own data.

The pedagogy gate reviews the narration script before any scene exists, and
the semantic reviewer is a vision LLM that samples a few frames (and is
skipped when the provider is rate-limited). Neither can prove a label such as
``Text("Min = 12")`` wrong when the scene's own array is ``[64, 25, 12, 22,
11]`` -- the narration was right, the animation was not. These checks read
the generated source with ``ast`` and only report what they can prove:

* **extremum claims** -- a min/smallest (max/largest) label whose value is not
  the minimum (maximum) of any trailing part of a numeric list the scene
  defines. A trailing part is what an "unsorted region" or "remaining
  elements" is, so legitimate per-pass claims pass; a running value during a
  scan has to say so ("current min", "min so far"). Only claims made before
  the scene first swaps/reorders anything are checked -- after that the
  array no longer matches its literal and nothing can be proven.
* **code drift** -- an on-screen C/C++/Java listing that starts with a
  function signature the producer brief spells out, but drops or changes any
  of that function's lines.

Nothing here guesses: an unparsable source, a claim whose value is not in the
data, or a listing the brief does not define is skipped, never flagged.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

_TEXT_CALLS = {"Text", "MarkupText", "Tex", "MathTex", "p2r_text", "Paragraph"}
_CODE_CALLS = {"Code", "CodePanel"}

_MIN_RE = re.compile(r"\b(min|minimum|smallest|lowest)\b\s*(?:value|element|is|=|:|-)?\s*(-?\d+(?:\.\d+)?)\b", re.I)
_MAX_RE = re.compile(r"\b(max|maximum|largest|biggest|highest)\b\s*(?:value|element|is|=|:|-)?\s*(-?\d+(?:\.\d+)?)\b", re.I)
_RUNNING = re.compile(r"\b(current|so far|till now|running|candidate|temp|abhi tak|ab tak|tentative)\b", re.I)
_REORDER = re.compile(r"swap|\w\[[^\]]+\]\s*,\s*\w+\[[^\]]+\]\s*=", re.I)
_SIGNATURE = re.compile(r"^[A-Za-z_][\w\s\*]*\b[A-Za-z_]\w*\s*\([^;{}]*\)\s*\{\s*$")


def _num(node: ast.AST) -> float | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) \
            and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        v = _num(node.operand)
        return -v if v is not None else None
    return None


def _call_name(node: ast.Call) -> str:
    f = node.func
    if isinstance(f, ast.Name):
        return f.id
    if isinstance(f, ast.Attribute):
        return f.attr
    return ""


def _numeric_lists(tree: ast.AST) -> list[list[float]]:
    out = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.List, ast.Tuple)) and len(node.elts) >= 3:
            vals = [_num(e) for e in node.elts]
            if all(v is not None for v in vals):
                out.append(vals)  # type: ignore[arg-type]
    return out


def _text_literals(tree: ast.AST) -> list[tuple[int, str]]:
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _call_name(node) in _TEXT_CALLS and node.args:
            a = node.args[0]
            if isinstance(a, ast.Constant) and isinstance(a.value, str):
                out.append((node.lineno, a.value))
            elif isinstance(a, ast.JoinedStr):  # f-strings: keep literal parts only
                lit = "".join(v.value for v in a.values
                              if isinstance(v, ast.Constant) and isinstance(v.value, str))
                if re.search(r"\d", lit):
                    out.append((node.lineno, lit))
    return out


def _fmt(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else str(v)


def extremum_claims(source: str) -> list[str]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    lists = _numeric_lists(tree)
    if not lists:
        return []
    src_lines = source.splitlines()
    problems = []
    for lineno, text in _text_literals(tree):
        if _RUNNING.search(text):
            continue
        # Once the scene has swapped elements the array no longer matches its
        # literal, so a claim about it cannot be proven wrong from source.
        if any(_REORDER.search(l) for l in src_lines[:lineno - 1]):
            continue
        for rx, pick, word in ((_MIN_RE, min, "minimum"), (_MAX_RE, max, "maximum")):
            for m in rx.finditer(text):
                claim = float(m.group(2))
                homes = [vals for vals in lists if claim in vals]
                if not homes:
                    continue
                ok = any(pick(vals[k:]) == claim for vals in homes for k in range(len(vals)))
                if ok:
                    continue
                vals = homes[0]
                problems.append(
                    f"WRONG ON-SCREEN CLAIM (line {lineno}): label {text!r} says the "
                    f"{word} is {_fmt(claim)}, but the scene's data "
                    f"{[_fmt(v) for v in vals]} contains {_fmt(pick(vals))}, and "
                    f"{_fmt(claim)} is not the {word} of any remaining/unsorted part "
                    f"of it. Show the true {word} and animate the full scan to it; if "
                    f"this is a running value mid-scan, label it 'current {word[:3]}'."
                )
    return problems


# ----------------------------------------------------------------- code drift --

def _norm(line: str) -> str:
    return re.sub(r"\s+", "", line)


def _brief_functions(brief: str) -> dict[str, list[str]]:
    """Signature (normalised) -> normalised body lines, for C-like functions
    written out verbatim in the brief."""
    lines = brief.splitlines()
    funcs: dict[str, list[str]] = {}
    i = 0
    while i < len(lines):
        if _SIGNATURE.match(lines[i].strip()):
            depth, body, j = 0, [], i
            while j < len(lines):
                ln = lines[j]
                depth += ln.count("{") - ln.count("}")
                if _norm(ln):
                    body.append(_norm(ln))
                j += 1
                if depth <= 0:
                    break
            if depth <= 0 and len(body) >= 3:
                funcs[body[0]] = body
            i = j
        else:
            i += 1
    return funcs


def _code_listings(tree: ast.AST) -> list[tuple[int, str]]:
    out = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and _call_name(node) in _CODE_CALLS):
            continue
        cands = list(node.args[:1]) + [k.value for k in node.keywords if k.arg in ("code_string", "code")]
        for c in cands:
            if isinstance(c, ast.Constant) and isinstance(c.value, str):
                out.append((node.lineno, c.value))
    # code strings are usually built in a variable first
    assigns = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                and isinstance(node.targets[0], ast.Name):
            v = node.value
            if isinstance(v, ast.Constant) and isinstance(v.value, str) and "\n" in v.value:
                assigns[node.targets[0].id] = (node.lineno, v.value)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _call_name(node) in _CODE_CALLS:
            refs = list(node.args[:1]) + [k.value for k in node.keywords if k.arg in ("code_string", "code")]
            for r in refs:
                if isinstance(r, ast.Name) and r.id in assigns:
                    out.append(assigns[r.id])
    return out


def code_drift(source: str, brief: str) -> list[str]:
    if not brief or "{" not in brief:
        return []
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    funcs = _brief_functions(brief)
    if not funcs:
        return []
    problems = []
    seen = set()
    for lineno, code in _code_listings(tree):
        shown = [_norm(l) for l in code.splitlines() if _norm(l)]
        shown_set = set(shown)
        for sig, body in funcs.items():
            if sig not in shown_set or (lineno, sig) in seen:
                continue
            seen.add((lineno, sig))
            missing = [b for b in body if b not in shown_set]
            if missing:
                raw = {_norm(l): l.strip() for l in brief.splitlines()}
                miss = "; ".join(f"`{raw.get(m, m)}`" for m in missing[:4])
                problems.append(
                    f"CODE LISTING DRIFT (line {lineno}): the on-screen code for "
                    f"`{raw.get(sig, sig)}` leaves out or alters line(s) the brief "
                    f"requires: {miss}. Show the brief's code exactly, line for line."
                )
    return problems


# ------------------------------------------------------------ layout contract --

_PANEL_REQUIRED = re.compile(
    r"code\s+panel[^.]*\b(?:every\s+section|always|at\s+the\s+same\s+time|whole\s+runtime)"
    r"|(?:every\s+section|always)[^.]*\bcode\s+panel", re.I | re.S)


def code_panel_missing(source: str, brief: str) -> list[str]:
    """The brief demands code on screen in every section; this scene has none."""
    if not brief or not _PANEL_REQUIRED.search(brief):
        return []
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    if _code_listings(tree):
        return []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _call_name(node) in _CODE_CALLS:
            return []
        # a hand-built listing: Text/Paragraph holding a C statement
        if isinstance(node, ast.Call) and _call_name(node) in _TEXT_CALLS - {"Tex", "MathTex"} \
                and node.args:
            a = node.args[0]
            if isinstance(a, ast.Constant) and isinstance(a.value, str) \
                    and re.search(r"[;{}]\s*$|\bfor\s*\(|\bif\s*\(", a.value):
                return []
    return [
        "LAYOUT CONTRACT: the brief requires the C code panel on screen in "
        "every section, side by side with the animation, but this scene shows "
        "no code at all. Use the split-screen kit: `from prompt2render."
        "split_screen import CodePanel, fit_right`; `panel = CodePanel(CODE)` "
        "with the brief's code, `self.play(FadeIn(panel))` first, then "
        "`self.play(panel.highlight(n), <animation>)` for each statement, and "
        "`fit_right(...)` for the animation so it stays in the right half."
    ]


_HUES = {  # name -> (lo, hi) hue degrees
    "red": [(0, 15), (345, 360)], "orange": [(15, 45)], "yellow": [(45, 70)],
    "green": [(70, 165)], "cyan": [(165, 200)], "blue": [(200, 255)],
    "purple": [(255, 290)], "violet": [(255, 290)], "pink": [(290, 345)],
    "magenta": [(290, 345)],
}
_PAIR = re.compile(r"\b([A-Za-z_]\w*)\s*(?:=|:|->|→|in)\s*(red|orange|yellow|green|cyan|blue|purple|violet|pink|magenta)\b", re.I)


def _colour_rules(brief: str) -> dict[str, str]:
    return {m.group(1): m.group(2).lower() for m in _PAIR.finditer(brief or "")}


def _hue_name(node: ast.AST) -> str | None:
    import colorsys

    hexv = None
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        hexv = node.value
    elif isinstance(node, ast.Name):
        try:
            import manim

            c = getattr(manim, node.id, None)
            hexv = c.to_hex() if c is not None and hasattr(c, "to_hex") else None
        except Exception:
            hexv = None
    if not hexv or not re.fullmatch(r"#?[0-9A-Fa-f]{6}", hexv.strip()):
        return None
    h = hexv.strip().lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    hue, light, sat = colorsys.rgb_to_hls(r, g, b)
    if sat < 0.25 or light < 0.12 or light > 0.92:
        return None  # greys/white/black carry no hue claim
    deg = hue * 360
    for name, spans in _HUES.items():
        if any(lo <= deg < hi for lo, hi in spans):
            return name
    return None


def colour_drift(source: str, brief: str) -> list[str]:
    """A label for a variable the brief colours, drawn in another hue."""
    rules = _colour_rules(brief)
    if not rules:
        return []
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    out, seen = [], set()
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and _call_name(node) in _TEXT_CALLS and node.args):
            continue
        a = node.args[0]
        if not (isinstance(a, ast.Constant) and isinstance(a.value, str)):
            continue
        label = a.value.strip()
        # only a bare variable label ("j") or "var = value" ("min_idx = 4")
        m = re.fullmatch(r"([A-Za-z_]\w*)(?:\s*=(?!=)\s*[\w.+\-]+)?", label)
        if not m or m.group(1) not in rules:
            continue
        var = m.group(1)
        col = next((k.value for k in node.keywords if k.arg in ("color", "fill_color")), None)
        got = _hue_name(col) if col is not None else None
        want = rules[var]
        same = {want} | ({"purple", "violet"} if want in ("purple", "violet") else set()) \
            | ({"pink", "magenta"} if want in ("pink", "magenta") else set())
        if got and got not in same and (var, got) not in seen:
            seen.add((var, got))
            out.append(
                f"COLOUR VOCABULARY (line {node.lineno}): the brief colours "
                f"`{var}` {want}, but the label {label!r} is drawn {got}. Use "
                f"{want} for `{var}` (label and marker) in every scene."
            )
    return out


def brief_text(project_dir: Path) -> str:
    """The producer brief (raw front matter, so multi-line code survives)."""
    p = Path(project_dir) / "script.md"
    try:
        text = p.read_text(encoding="utf-8")
    except OSError:
        return ""
    if not text.startswith("---"):
        return ""
    end = text.find("\n---", 3)
    return text[3:end] if end > 0 else ""


def check(source: str, project_dir: Path | None) -> list[str]:
    out = extremum_claims(source)
    if project_dir is not None:
        brief = brief_text(project_dir)
        out += code_drift(source, brief)
        out += code_panel_missing(source, brief)
        out += colour_drift(source, brief)
    return out
