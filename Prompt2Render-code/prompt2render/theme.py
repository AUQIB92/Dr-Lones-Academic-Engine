"""House look for every rendered scene: background and type.

One place for the values that every frame shares, so the render preamble,
the pixel observers (which measure "ink" against the background) and the
fallback card agree. Before this the background was Manim's default pure
black and Text fell back to Pango's serif -- the look of every long-form
video. ``P2R_THEME=off`` restores plain Manim.
"""

from __future__ import annotations

import os

#: Deep navy, the same family as the shortforge Shorts and the thumbnails.
BG_HEX = "#0B1020"
#: Pango family for Text/MarkupText/Paragraph. Code keeps its monospace.
FONT = "Segoe UI"


def enabled() -> bool:
    return (os.environ.get("P2R_THEME", "on") or "on").strip().lower() not in {"0", "off", "false", "no"}


def bg_rgb() -> tuple[int, int, int]:
    """The rendered background as RGB (black when the theme is off)."""
    if not enabled():
        return (0, 0, 0)
    h = BG_HEX.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


#: Injected after a scene's imports at render time (motion_compiler.
#: render_time_preamble). Module-level config is read when the Scene's camera
#: is built, so this reaches every scene, including ones generated long ago.
#: A scene that passes its own font= or background still wins.
PREAMBLE_MARKER = "# --- p2r theme ---"


def manim_preamble() -> str:
    if not enabled():
        return ""
    return "\n".join([
        PREAMBLE_MARKER,
        f'config.background_color = "{BG_HEX}"',
        "for _p2r_cls in (Text, MarkupText, Paragraph):",
        "    try:",
        f'        _p2r_cls.set_default(font="{FONT}")',
        "    except Exception:",
        "        pass",
    ])


#: Injected next to the theme at render time, independent of P2R_THEME.
#: Generated scenes regularly pass a keyword the Manim class does not take
#: (``Rectangle(corner_radius=...)``, an Arrow with a ManimGL-only option).
#: That is a TypeError at construction, the whole section dies, and the LLM
#: repair loop has been measured swapping one invalid keyword for another
#: until the budget runs out. Dropping the unknown keyword (and honouring
#: ``corner_radius`` on rectangles) renders the scene as intended instead.
COMPAT_MARKER = "# --- p2r compat ---"


def compat_preamble() -> str:
    return "\n".join([
        COMPAT_MARKER,
        "import inspect as _p2r_inspect",
        "def _p2r_install_kw_guard():",
        "    _init = Mobject.__init__",
        "    if getattr(_init, '_p2r_guard', False):",
        "        return",
        "    _ok = set(_p2r_inspect.signature(_init).parameters) - {'self'}",
        "    def _guarded(self, *args, **kwargs):",
        "        _bad = [k for k in kwargs if k not in _ok]",
        "        for _k in _bad:",
        "            kwargs.pop(_k)",
        "        if _bad:",
        "            print(f'[p2r] {type(self).__name__}: ignored unsupported '",
        "                  f'argument(s) {_bad}')",
        "        _init(self, *args, **kwargs)",
        "    _guarded._p2r_guard = True",
        "    Mobject.__init__ = _guarded",
        "    for _cls in (Rectangle, Square):",
        "        _rinit = _cls.__init__",
        "        def _rounded(self, *args, _rinit=_rinit, **kwargs):",
        "            _r = kwargs.pop('corner_radius', None)",
        "            _rinit(self, *args, **kwargs)",
        "            if _r:",
        "                try:",
        "                    self.round_corners(_r)",
        "                except Exception:",
        "                    pass",
        "        _cls.__init__ = _rounded",
        "try:",
        "    _p2r_install_kw_guard()",
        "except Exception:",
        "    pass",
    ])
