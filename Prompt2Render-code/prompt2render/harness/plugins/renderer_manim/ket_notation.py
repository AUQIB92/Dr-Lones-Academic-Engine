"""Ket / Dirac notation (qubit states) runtime helper for generated Manim scenes.

Split out of the former monolithic renderer_manim/__init__.py.
"""

from __future__ import annotations


# ---------------------------------------------------------------------------
# Ket / Dirac notation (qubit states) runtime helper
# ---------------------------------------------------------------------------
# Injected (prepended) into every generated Manim scene so qubit kets such as
# ``|0>``, ``|1>`` or ``|\psi>`` render correctly *at runtime* -- the helper
# normalises ASCII ket notation into proper LaTeX (``|0\rangle``) for MathTex
# or the Unicode ket glyph (``|0⟩``) for Text. This is dynamic (it lives in the
# generated scene and runs when the mobject is built), not a static patch over
# the source. Generated scenes are told to route any ket-bearing string through
# ``p2r_tex`` / ``p2r_text`` instead of bare ``MathTex`` / ``Text``.
MANIM_KET_PRELUDE = r'''import re as _p2r_re
_P2R_KET_RE = _p2r_re.compile(r"\|([^\s|>⟨⟩]+)>")
def _p2r_ket_to_latex(s):
    s = s.replace("⟩", r"\rangle").replace("⟨", r"\langle")
    return _P2R_KET_RE.sub(r"|\1\\rangle", s)
def _p2r_ket_to_unicode(s):
    return _P2R_KET_RE.sub(r"|\1⟩", s)
def p2r_ket(label, **kwargs):
    "Render a qubit state label as a proper ket glyph via Text (no LaTeX)."
    from manim import Text
    return Text(_p2r_ket_to_unicode("|" + str(label) + ">"), **kwargs)
def p2r_text(s, **kwargs):
    "Text that renders qubit ket notation correctly (|0> -> |0⟩); no LaTeX."
    from manim import Text
    return Text(_p2r_ket_to_unicode(s), **kwargs)
def p2r_tex(*args, **kwargs):
    "MathTex for full math; falls back to Unicode Text if LaTeX/dvisvgm missing."
    from manim import MathTex, Text
    latex_args = tuple(_p2r_ket_to_latex(a) if isinstance(a, str) else a for a in args)
    try:
        return MathTex(*latex_args, **kwargs)
    except Exception:
        text = " ".join(_p2r_ket_to_unicode(a) if isinstance(a, str) else "" for a in args)
        safe = {k: v for k, v in kwargs.items() if k in ("color", "font_size", "font", "weight", "slant")}
        return Text(text, **safe)
'''
