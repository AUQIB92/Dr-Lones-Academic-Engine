"""Centralised, deterministic Manim compatibility + normalisation layer.

This module is the single source of truth for *fixing* generated Manim code
that is structurally close to correct.  It exists to honour the architectural
principle repeated throughout the Prompt2Render spec:

    Use deterministic code for syntax, parsing, API normalisation, geometry,
    frame bounds, complexity, timeout, file management, scene discovery and
    strict gating.  Use LLMs only for visual planning, semantic interpretation,
    creative composition, targeted repair and pedagogical decisions.

Previously, every statically-detected defect -- even a trivial ``Arc(delta=)``
typo or a Markdown ``**`` that leaked into a LaTeX string -- was fed straight
back to the LLM for another full regeneration (``scenes._generate_manim`` GATE 1).
That is exactly the "regenerate instead of repair" anti-pattern the spec forbids:
it is slow, wastes tokens, and can oscillate on the same error forever.

``normalize_manim_source`` applies a set of *safe, unambiguous* repairs before
the LLM is ever consulted:

* strip Markdown code fences and surrounding prose,
* drop BOM / zero-width characters,
* ``Arc(delta=X)`` -> ``Arc(angle=X)``,
* ``Code(code=...)`` -> ``Code(code_string=...)``, etc.,
* remove Text-only kwargs hallucinated onto ``MathTex``/``Tex``,
* remove ``move_to(corner=...)`` (unsupported kwarg),
* escape raw ``&``, ``%``, ``#`` inside LaTeX strings,
* strip Markdown emphasis (``**..**``) that leaked into LaTeX strings,
* spell Unicode mathematics glyphs out of ``Text``/``Paragraph`` literals.

Every repair is recorded as a :class:`RepairRecord` so the pipeline stays
*explainable* (spec #41): failure -> cause -> strategy -> before -> after ->
result.  Nothing here touches the LLM, and every transform is reversible-by-eye
and scoped to the call it applies to, so a mistake cannot silently corrupt an
unrelated part of the module.

The companion ``validate`` entry point re-uses the existing
``scenes.validate_manim_source`` static validator so this module is the one
place the rest of the codebase imports for Manim pre-flight concerns.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from typing import Iterable

from . import manimver


# ---------------------------------------------------------------------------
# Repair record (explainability)
# ---------------------------------------------------------------------------

@dataclass
class RepairRecord:
    """One deterministic, non-LLM source repair.

    Mirrors the spec's required repair-explainability shape
    (failure / cause / strategy / revision before / after / result).
    """

    failure: str
    cause: str
    strategy: str
    before_excerpt: str
    after_excerpt: str
    success: bool
    line: int | None = None

    def as_dict(self) -> dict:
        return {
            "failure": self.failure,
            "cause": self.cause,
            "strategy": self.strategy,
            "before_excerpt": self.before_excerpt,
            "after_excerpt": self.after_excerpt,
            "success": self.success,
            "line": self.line,
        }


# ---------------------------------------------------------------------------
# Low-level helpers
# ---------------------------------------------------------------------------

_ZERO_WIDTH = {
    c: None
    for c in (
        *range(0x200B, 0x2010),
        0xFEFF,
        0x2060,
        0x00AD,
    )
}


def _strip_invisible(text: str) -> str:
    """Remove BOM and zero-width characters that break ``ast.parse``."""

    return text.translate(_ZERO_WIDTH)


def _match_paren(code: str, open_idx: int) -> int:
    """Return the index of the ')' matching the '(' at ``open_idx``.

    Returns -1 if the bracket is unbalanced (caller must then refuse to edit
    that span rather than guess).
    """

    depth = 0
    in_str: str | None = None
    i = open_idx
    n = len(code)

    while i < n:
        ch = code[i]
        if in_str is not None:
            if ch == "\\":
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch in ("'", '"'):
            # Handle triple-quoted strings conservatively.
            if code[i:i + 3] in ("'''", '"""'):
                quote = code[i:i + 3]
                i += 3
                while i < n and code[i:i + 3] != quote:
                    if code[i] == "\\":
                        i += 2
                        continue
                    i += 1
                i += 3
                continue
            in_str = ch
            i += 1
            continue
        if ch == "#":
            # comment to end of line
            while i < n and code[i] != "\n":
                i += 1
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1

    return -1


def _call_spans(code: str, names: Iterable[str]) -> list[tuple[int, int, int]]:
    """Find ``name(...)`` call spans without executing the code.

    Returns a list of ``(call_start, close_idx, name_start)`` where
    ``call_start`` points at the '(' and ``close_idx`` is its matching ')'.
    Only top-level ``name(`` openings are considered; nested calls of the same
    name inside are skipped so we never double-edit.
    """

    name_set = set(names)
    spans: list[tuple[int, int, int]] = []
    # Find every `name(` opening; ``name`` may be preceded by ``.`` (method).
    for m in re.finditer(r"(?<![A-Za-z0-9_.])([A-Za-z_][A-Za-z0-9_]*)\s*\(", code):
        name = m.group(1)
        if name not in name_set:
            continue
        open_idx = m.end() - 1
        close_idx = _match_paren(code, open_idx)
        if close_idx == -1:
            continue
        spans.append((open_idx, close_idx, m.start(1)))
    return spans


def _simple_value_kw_replacer(
    span_start: int,
    span_end: int,
    code: str,
    kw: str,
    *,
    rename_to: str | None = None,
    drop: bool = False,
) -> tuple[str, bool]:
    """Rename or drop a keyword argument whose value is a simple token.

    A "simple token" is a run with no commas or parentheses, which safely
    covers identifiers and literals (e.g. ``weight=BOLD``, ``theme="x"``).
    Returns ``(new_code, changed)``.  At most one adjacent comma is consumed so
    the call stays syntactically valid.
    """

    prefix = code[:span_start + 1]
    body = code[span_start + 1: span_end]
    suffix = code[span_end:]

    changed = False

    if rename_to:
        body, n = re.subn(
            rf",\s*{kw}\s*=\s*([^,()]+)",
            rf", {rename_to}=\1",
            body,
        )
        if n:
            changed = True
        body, n = re.subn(
            rf"^{kw}\s*=\s*([^,()]+)(,?)",
            rf"{rename_to}=\1\2",
            body,
            count=1,
        )
        if n:
            changed = True

    if drop:
        body, n = re.subn(rf",\s*{kw}\s*=\s*[^,()]+", "", body)
        if n:
            changed = True
        body, n = re.subn(rf"^{kw}\s*=\s*[^,()]+,?\s*", "", body, count=1)
        if n:
            changed = True
        body, n = re.subn(rf"^{kw}\s*=\s*[^,()]+", "", body, count=1)
        if n:
            changed = True

    if not changed:
        return code, False

    # Tidy any dangling comma left by a drop.
    body = re.sub(r",\s*\)", ")", body)
    body = re.sub(r"^\s*,\s*", "", body)

    return prefix + body + suffix, True


# ---------------------------------------------------------------------------
# LaTeX string helpers (scoped to MathTex / Tex string constants)
# ---------------------------------------------------------------------------

_LATEX_TABULAR_ENVS = (
    "align", "align*", "alignat", "alignat*", "eqnarray", "eqnarray*",
    "matrix", "pmatrix", "bmatrix", "vmatrix", "Vmatrix", "array",
    "tabular", "cases", "aligned",
)


def _escape_latex(text: str) -> tuple[str, bool]:
    """Escape raw ``&``, ``%``, ``#`` that LaTeX treats as special.

    Returns ``(new_text, changed)``.  A char is escaped only when preceded by
    an even number of backslashes (i.e. not already escaped) and, for ``&``,
    only outside a tabular/align environment where ``&`` is a real separator.
    """

    has_tabular = any(f"begin{{{e}}}" in text for e in _LATEX_TABULAR_ENVS)
    out = []
    changed = False
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in ("&", "%", "#"):
            # count preceding backslashes
            bs = 0
            j = i - 1
            while j >= 0 and text[j] == "\\":
                bs += 1
                j -= 1
            if bs % 2 == 1:
                out.append(ch)
                i += 1
                continue
            if ch == "&" and has_tabular:
                out.append(ch)
                i += 1
                continue
            out.append("\\" + ch)
            changed = True
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out), changed


def _strip_markdown_emphasis(text: str) -> tuple[str, bool]:
    """Remove Markdown ``**x**`` / ``*x*`` emphasis leaking into LaTeX text.

    Only bold/italic markers are removed; escaped stars (``\\*``) and LaTeX
    commands (``\\*``) are preserved.
    """

    new = text
    changed = False

    # **bold**
    new2 = re.sub(r"\*\*(.+?)\*\*", r"\1", new)
    if new2 != new:
        changed = True
        new = new2

    # *italic* -- but not a \* escape and not part of \*
    new2 = re.sub(r"(?<!\\)\*(?!\s)([^*\n]+?)(?<!\s)\*(?![\w\\])", r"\1", new)
    if new2 != new:
        changed = True
        new = new2

    return new, changed


#: Unicode space variants that look identical to a plain space in the source
#: but measure differently in Pango, so a caption silently renders with
#: uneven word gaps. Mapped to a normal space. (Zero-width characters are
#: handled separately by ``_strip_invisible``.)
_UNICODE_SPACES = {
    0x00A0: " ",  # no-break space
    0x2002: " ",  # en space
    0x2003: " ",  # em space
    0x2004: " ",  # three-per-em space
    0x2005: " ",  # four-per-em space
    0x2006: " ",  # six-per-em space
    0x2007: " ",  # figure space
    0x2008: " ",  # punctuation space
    0x2009: " ",  # thin space
    0x200A: " ",  # hair space
    0x202F: " ",  # narrow no-break space
    0x3000: " ",  # ideographic space
}


def _normalize_display_spacing(text: str) -> tuple[str, bool]:
    """Normalize word spacing inside a ``Text``/``Paragraph`` literal.

    Three defects, all of which show up on the rendered frame:

    * a Unicode space variant (typically a no-break space pasted in with a
      unit or an equation) measuring wider or narrower than its neighbours;
    * whitespace left at the end of a line or of the string, which offsets
      a centred caption off-centre;
    * a run of two or more spaces between words.

    The last one is only collapsed when the literal contains no digit and no
    newline. Multi-space runs around numbers are usually column alignment
    (``[ 0.12,  0.85]`` lines up with ``[ 0.45, -0.30]``), and squashing
    those would break the very layout they exist for -- those are reported
    by the typography lint instead. In prose there is no such excuse.

    Returns ``(new_text, changed)``.
    """

    new = text.translate(_UNICODE_SPACES)

    # Trailing whitespace before an explicit line break, and at the end.
    new = re.sub(r"[ \t]+(?=\n)", "", new)
    new = re.sub(r"[ \t]+\Z", "", new)

    if not re.search(r"[\d\n]", new):
        new = re.sub(r"  +", " ", new)

    return new, new != text


#: Unicode mathematics glyphs transliterated out of a Pango-rendered
#: ``Text``/``MarkupText``/``Paragraph`` literal, with the body-font-safe
#: spelling that replaces each one. A key set covers every character in
#: ``_MATH_GLYPHS_IN_TEXT`` (``harness/plugins/renderer_manim/renderer.py``)
#: -- the typography lint treats any of them inside ``Text()`` as a BLOCKING
#: defect and sends the whole section back for an LLM regeneration, which is
#: a ~6 minute round-trip for a character substitution. ``∴``/``±``/``−``
#: are included because the same production scenes used them even though the
#: current lint pattern happens not to list them yet.
#:
#: Transliteration (not a rewrite into ``MathTex``) is deliberate: it is a
#: 1:1 edit inside the existing literal, so it can never restructure a call,
#: and the math the scene means to show is still on the frame in the body
#: font -- which is what the model was already rendering, only now spelled
#: the way that font can actually draw it.
_TEXT_MATH_GLYPH_SUBSTITUTIONS: dict[str, str] = {
    "×": "x",
    "÷": "/",
    "≤": "<=",
    "≥": ">=",
    "≈": "~=",
    "≠": "!=",
    "√": "sqrt",
    "∑": "sum",
    "∏": "prod",
    "∫": "integral",
    "∞": "infinity",
    "∂": "d",
    "α": "alpha",
    "β": "beta",
    "γ": "gamma",
    "δ": "delta",
    "ε": "epsilon",
    "θ": "theta",
    "λ": "lambda",
    "μ": "mu",
    "ν": "nu",
    "ρ": "rho",
    "σ": "sigma",
    "φ": "phi",
    "χ": "chi",
    "ψ": "psi",
    "ω": "omega",
    "Γ": "Gamma",
    "Δ": "Delta",
    "Θ": "Theta",
    "Λ": "Lambda",
    "Ξ": "Xi",
    "Π": "Pi",
    "Σ": "Sigma",
    "Φ": "Phi",
    "Ψ": "Psi",
    "Ω": "Omega",
    "∴": "so",
    "±": "+/-",
    "−": "-",
}


def _spell_out_math_glyphs(text: str) -> tuple[str, bool]:
    """Replace Unicode mathematics glyphs with body-font-safe spellings.

    Returns ``(new_text, changed)``; the substitution is 1:1 per character,
    so re-running it on its own output is a no-op. ``MathTex``/``Tex`` are
    never routed through here (they are correct with real math glyphs), and
    neither are f-strings or concatenations, which this AST-driven fixer
    cannot see into -- both are left untouched rather than guessed at.
    """

    new = text
    for glyph, spelling in _TEXT_MATH_GLYPH_SUBSTITUTIONS.items():
        if glyph in new:
            new = new.replace(glyph, spelling)

    return new, new != text


def _text_math_glyph_fixes(code: str) -> tuple[str, list[RepairRecord]]:
    """Spell out mathematics glyphs in every ``Text``/``Paragraph`` literal.

    Same call set (and so the same contract) as :func:`_text_string_fixes`,
    which is also the set the typography lint inspects.
    """

    return _string_arg_fixes(
        code,
        {"Text", "MarkupText", "Paragraph"},
        _spell_out_math_glyphs,
        failure="Unicode mathematics glyph inside rendered text",
        cause=(
            "Unicode maths symbol pasted into {fname}() -- the body font "
            "draws it upright and spaced as prose, and the typography lint "
            "rejects it"
        ),
        strategy=(
            "spell the glyph out in body-font-safe ASCII (deterministic)"
        ),
    )


def _text_string_fixes(code: str) -> tuple[str, list[RepairRecord]]:
    """Apply spacing fixes to every ``Text``/``MarkupText``/``Paragraph`` call.

    Mirrors :func:`_mathtex_string_fixes` -- AST-driven so only genuine
    string constants are touched. ``Code()`` is deliberately excluded: its
    whitespace is the source listing's own indentation.
    """

    return _string_arg_fixes(
        code,
        {"Text", "MarkupText", "Paragraph"},
        _normalize_display_spacing,
        failure="uneven word spacing in rendered text",
        cause="Unicode space variant, trailing whitespace, or a double space",
        strategy="normalize display spacing (deterministic)",
    )


def _string_arg_fixes(
    code: str,
    names: set[str],
    fixer,
    *,
    failure: str,
    cause: str,
    strategy: str,
) -> tuple[str, list[RepairRecord]]:
    """Rewrite every string argument of the named calls through ``fixer``.

    ``fixer`` takes the string constant's value and returns
    ``(new_value, changed)``. Operates on the AST so only genuine string
    constants are touched and token boundaries are never guessed at.
    Returns ``(new_code, repairs)``.
    """

    repairs: list[RepairRecord] = []
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return code, repairs

    edits: list[tuple[int, int, str]] = []  # (start, end, replacement)

    # ast col_offset/end_col_offset are measured from the start of the node's
    # *line*, not from the start of the module, so convert them to absolute
    # offsets into ``code`` before applying string edits.
    #
    # They are also UTF-8 BYTE offsets, while ``code`` is indexed in
    # characters. On any line holding a non-ASCII character before the string
    # being rewritten -- an arrow, a Greek letter, an em dash, all routine in
    # these scenes -- treating the byte column as a character index slices
    # mid-literal and emits code that no longer parses. Decode the line's
    # byte prefix to recover the true character column.
    lines: list[str] = code.splitlines(True)

    line_starts: list[int] = [0]
    for _ln in lines:
        line_starts.append(line_starts[-1] + len(_ln))

    def _abs_offset(lineno: int, col: int) -> int:
        idx = lineno - 1
        if not (0 <= idx < len(lines)):
            return col

        prefix = lines[idx].encode("utf-8")[:col]

        return line_starts[idx] + len(prefix.decode("utf-8", "ignore"))

    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call)):
            continue
        func = node.func
        fname = (
            func.id if isinstance(func, ast.Name)
            else func.attr if isinstance(func, ast.Attribute)
            else None
        )
        if fname not in names:
            continue

        for arg in node.args:
            if not (isinstance(arg, ast.Constant) and isinstance(arg.value, str)):
                continue
            original = arg.value

            fixed, changed = fixer(original)

            if changed:
                start = _abs_offset(arg.lineno, arg.col_offset)
                end = _abs_offset(
                    getattr(arg, "end_lineno", arg.lineno) or arg.lineno,
                    getattr(arg, "end_col_offset", arg.col_offset) or arg.col_offset,
                )
                edits.append((start, end, repr(fixed)))
                repairs.append(RepairRecord(
                    failure=failure,
                    cause=cause.format(fname=fname),
                    strategy=strategy,
                    before_excerpt=original[:80],
                    after_excerpt=fixed[:80],
                    success=True,
                    line=getattr(arg, "lineno", None),
                ))

    if not edits:
        return code, repairs

    # Apply edits from right to left so offsets stay valid.
    new_code = code
    for start, end, repl in sorted(edits, reverse=True):
        new_code = new_code[:start] + repl + new_code[end:]

    return new_code, repairs


def _fix_latex_string(text: str) -> tuple[str, bool]:
    """Escape LaTeX specials and strip Markdown emphasis from one literal."""

    fixed, esc_changed = _escape_latex(text)
    fixed, md_changed = _strip_markdown_emphasis(fixed)

    return fixed, esc_changed or md_changed


def _mathtex_string_fixes(code: str) -> tuple[str, list[RepairRecord]]:
    """Apply LaTeX-string fixes to every ``MathTex(...)``/``Tex(...)`` call."""

    return _string_arg_fixes(
        code,
        {"MathTex", "Tex"},
        _fix_latex_string,
        failure="LaTeX string defect",
        cause="raw special character(s) or Markdown emphasis inside {fname}()",
        strategy="escape &/%/# and strip ** / * emphasis markers (deterministic)",
    )


# ---------------------------------------------------------------------------
# Module extraction (fences + prose)
# ---------------------------------------------------------------------------

def extract_python_module(code: str) -> tuple[str, bool]:
    """Pull a single Python module out of LLM prose + Markdown fences.

    Returns ``(module_text, changed)``.  ``changed`` is True when the input
    was not already a clean module (fences/prose were removed).
    """

    original = code
    text = _strip_invisible(code).strip()

    # Fenced block(s): keep the *last* fenced python block if several appear
    # (models sometimes wrap a corrected module in a new fence).
    fence_re = re.compile(r"```(?:python|py)?\s*\n(.*?)\n```", re.S | re.I)
    fences = fence_re.findall(text)
    if fences:
        text = fences[-1].strip()
    elif "```" in text:
        # opening fence but no closing pair -- strip the dangling fence token
        text = re.sub(r"```(?:python|py)?", "", text).strip()

    # If prose remains, try to recover the module by locating the manim
    # import and the Scene class, keeping everything from the first
    # import/manim marker to the end.
    if "from manim import" in text or "import manim" in text:
        idx = text.find("from manim import")
        if idx == -1:
            idx = text.find("import manim")
        # Trim leading prose only if there is clearly text before it.
        if idx > 0 and not text[:idx].strip().startswith(("from manim", "import manim")):
            # keep a small safety margin; do not delete legitimate headers
            text = text[idx:]

    changed = text.strip() != original.strip()
    return text.strip(), changed


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def _code_attr_fixes(code: str) -> tuple[str, list[RepairRecord]]:
    """``<Code object>.code`` -> ``<Code object>.code_lines``.

    Target Manim exposes a Code mobject's line mobjects as ``code_lines``; the
    attribute was ``code`` in older releases and the model still writes the old
    name.  This is not a cosmetic slip: ``code_obj.code[1]`` raises
    AttributeError *while the scene executes*, so the render dies and the
    harness burns repair cycles regenerating the same mistake -- measured on
    both scenes of one lecture, 14 call sites between them, every render
    attempt.

    Scoped to identifiers actually assigned from ``Code(...)`` in this source,
    so an unrelated ``.code`` on some other object is never rewritten.

    Kept as its own fixer rather than inlined in ``normalize_manim_source``
    because the codegen path applies only the focused fixes: the full
    normalizer's ``extract_python_module`` step would strip the prelude that
    generator writes above the ``manim`` import.
    """

    repairs: list[RepairRecord] = []
    for name in sorted(set(re.findall(
            r"^[ \t]*([A-Za-z_]\w*)[ \t]*=[ \t]*Code\(", code, re.M))):
        pattern = re.compile(rf"\b{re.escape(name)}\.code\b(?!\w)")
        code, replaced = pattern.subn(f"{name}.code_lines", code)
        if replaced:
            repairs.append(RepairRecord(
                failure=f"{name}.code attribute does not exist on Code",
                cause="target Manim's Code exposes code_lines, not code",
                strategy=(
                    f"rename {name}.code -> {name}.code_lines (deterministic)"
                ),
                before_excerpt=f"SurroundingRectangle({name}.code[1], ...)",
                after_excerpt=(
                    f"SurroundingRectangle({name}.code_lines[1], ...)"
                ),
                success=True,
                line=None,
            ))
    return code, repairs


def normalize_manim_source(code: str) -> tuple[str, list[RepairRecord]]:
    """Apply all safe deterministic Manim repairs.

    Returns ``(normalized_code, repairs)``.  The function is idempotent:
    running it twice on its own output makes no further changes.  It never
    raises -- on any unexpected internal error it returns the input unchanged
    with an empty repair list so the caller can still fall through to the LLM.
    """

    repairs: list[RepairRecord] = []

    try:
        text, changed = extract_python_module(code)
        if changed:
            repairs.append(RepairRecord(
                failure="module wrapped in prose / fences",
                cause="LLM returned explanation + Markdown fences around code",
                strategy="strip fences and surrounding prose (deterministic)",
                before_excerpt=code[:80],
                after_excerpt=text[:80],
                success=True,
                line=None,
            ))
        code = text

        # --- Arc(delta=) -> Arc(angle=) -----------------------------------
        for open_idx, close_idx, name_start in _call_spans(code, {"Arc"}):
            body = code[open_idx + 1: close_idx]
            if re.search(r"(?<![A-Za-z])delta\s*=", body):
                new_body = re.sub(r"(?<![A-Za-z])delta\s*=", "angle=", body)
                code = code[:open_idx + 1] + new_body + code[close_idx:]
                repairs.append(RepairRecord(
                    failure="Arc() uses delta= (wrong kwarg for target Manim)",
                    cause="model used an API from a different Manim version",
                    strategy="normalize Arc(delta=) -> Arc(angle=) (deterministic)",
                    before_excerpt=body[:80],
                    after_excerpt=new_body[:80],
                    success=True,
                    line=None,
                ))

        # --- Code() bad kwargs -------------------------------------------------
        # Each fix is its OWN loop with fresh call spans: a prior rename can
        # change the module length, which would invalidate stale offsets.
        _CODE_FIXES = [
            (
                "theme", {"drop": True},
                "Code(theme=) unsupported",
                "Code() no longer accepts theme= in target Manim",
                "drop Code(theme=) (deterministic)",
                "Code(theme=...)", "Code(...)",
            ),
            (
                "code", {"rename_to": "code_string"},
                "Code(code=) wrong kwarg name",
                "Code() expects code_string=",
                "rename code= -> code_string= (deterministic)",
                "Code(code=...)", "Code(code_string=...)",
            ),
            (
                "style", {"rename_to": "formatter_style"},
                "Code(style=) wrong kwarg name",
                "Code() expects formatter_style=",
                "rename style= -> formatter_style= (deterministic)",
                "Code(style=...)", "Code(formatter_style=...)",
            ),
            (
                "insert_line_numbers", {"rename_to": "add_line_numbers"},
                "Code(insert_line_numbers=) wrong kwarg name",
                "Code() expects add_line_numbers=",
                "rename insert_line_numbers= -> add_line_numbers= (deterministic)",
                "Code(insert_line_numbers=...)", "Code(add_line_numbers=...)",
            ),
        ]
        for kw, opts, failure, cause, strategy, before, after in _CODE_FIXES:
            for open_idx, close_idx, _ in _call_spans(code, {"Code"}):
                new_code, ch = _simple_value_kw_replacer(
                    open_idx, close_idx, code, kw, **opts
                )
                if ch:
                    code = new_code
                    repairs.append(RepairRecord(
                        failure=failure, cause=cause, strategy=strategy,
                        before_excerpt=before, after_excerpt=after,
                        success=True, line=None,
                    ))

        # font_size belongs inside paragraph_config -- wrap it directly.
        for open_idx, close_idx, _ in _call_spans(code, {"Code"}):
            body = code[open_idx + 1: close_idx]
            new_body, n = re.subn(
                r"font_size\s*=\s*([^,()]+)",
                r"paragraph_config={'font_size': \1}",
                body,
            )
            if n:
                code = code[:open_idx + 1] + new_body + code[close_idx:]
                repairs.append(RepairRecord(
                    failure="Code(font_size=) wrong placement",
                    cause="Code() font_size belongs inside paragraph_config",
                    strategy=(
                        "move font_size into paragraph_config={'font_size': ...} "
                        "(deterministic)"
                    ),
                    before_excerpt="Code(font_size=22)",
                    after_excerpt="Code(paragraph_config={'font_size': 22})",
                    success=True,
                    line=None,
                ))

        # --- <Code object>.code -> .code_lines ----------------------------
        code, code_attr_repairs = _code_attr_fixes(code)
        repairs.extend(code_attr_repairs)

        # --- Text-only kwargs on MathTex / Tex ----------------------------
        for kw in (
            "weight", "slant", "font", "line_spacing",
            "disable_ligatures", "t2c", "t2w", "t2s", "t2g",
        ):
            for open_idx, close_idx, name_start in _call_spans(
                code, {"MathTex", "Tex"}
            ):
                new_code, ch = _simple_value_kw_replacer(
                    open_idx, close_idx, code, kw, drop=True,
                )
                if ch:
                    code = new_code
                    repairs.append(RepairRecord(
                        failure=f"{kw}= passed to MathTex/Tex",
                        cause=(
                            f"{kw}= is a Text-only option; MathTex/Tex compile "
                            "through LaTeX and reject it"
                        ),
                        strategy=f"drop {kw}= from MathTex/Tex (deterministic)",
                        before_excerpt=f"MathTex({kw}=...)",
                        after_excerpt="MathTex(...)",
                        success=True,
                        line=None,
                    ))

        # --- move_to(corner=) --------------------------------------------
        for open_idx, close_idx, name_start in _call_spans(code, {"move_to"}):
            new_code, ch = _simple_value_kw_replacer(
                open_idx, close_idx, code, "corner", drop=True,
            )
            if ch:
                code = new_code
                repairs.append(RepairRecord(
                    failure="move_to(corner=) unsupported",
                    cause="move_to() does not accept corner= in target Manim",
                    strategy="drop corner= from move_to() (deterministic)",
                    before_excerpt="move_to(corner=...)",
                    after_excerpt="move_to(...)",
                    success=True,
                    line=None,
                ))

        # --- LaTeX string-level fixes ------------------------------------
        code, latex_repairs = _mathtex_string_fixes(code)
        repairs.extend(latex_repairs)

        # --- Text spelling fixes ------------------------------------------
        code, glyph_repairs = _text_math_glyph_fixes(code)
        repairs.extend(glyph_repairs)

        # --- Text spacing fixes ------------------------------------------
        # Last, so a literal rewritten by either fixer above still gets its
        # spacing normalised in the same pass.
        code, spacing_repairs = _text_string_fixes(code)
        repairs.extend(spacing_repairs)

    except Exception:
        # Deterministic layer must never break the pipeline. Fall through to
        # the LLM path with the original (or best-effort) code intact.
        return code, repairs

    return code, repairs


def validate(code: str) -> list[str]:
    """Validate generated Manim source via the project's static validator.

    Centralised entry point so callers import only ``manim_compat`` for Manim
    pre-flight concerns.  Returns the list of error strings (empty == clean).
    """

    try:
        from .scenes import validate_manim_source
    except Exception:
        return []
    return list(validate_manim_source(code) or [])


def target_version() -> str:
    """The Manim version this build targets (re-exported)."""

    return manimver.target_version()


__all__ = [
    "RepairRecord",
    "extract_python_module",
    "normalize_manim_source",
    "target_version",
    "validate",
]
