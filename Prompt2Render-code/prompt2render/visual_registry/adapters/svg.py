"""SVG adapter -- a first-class backend per the spec, since Manim already
has a native, well-supported ``SVGMobject``.

No new dependency: ``SVGMobject`` ships with ``manim`` itself (confirmed
installed, ``manim==0.21.0``), and it already passes the harness preflight
validator as-is -- ``scenes.py``'s undefined-name check
(``_check_undefined_manim_names``) works off ``dir(manim)``, and
``SVGMobject`` is a real name there. Only the *import of this adapter
module* needed a preflight carve-out (``scenes.py:
_is_p2r_visual_registry_module``), not the Mobject class itself.
"""
from __future__ import annotations

from typing import Any

from ..models import AdapterCapabilities, VisualAssetSpec
from .base import VisualAdapter

#: Safety ceiling on SVG path/element complexity -- an SVG with tens of
#: thousands of paths can make Manim's render silently hang or blow up
#: memory in exactly the way ``objects/budget.py`` exists to prevent for
#: semantic objects. Conservative on purpose (see that module's docstring
#: for the same reasoning).
_MAX_SVG_ELEMENTS = 2000


class SVGAdapter(VisualAdapter):
    key = "svg"

    def capabilities(self) -> AdapterCapabilities:
        return AdapterCapabilities(
            available=True,
            scale=True,
            position=True,
            rotation=True,
            opacity=True,
            color_override=True,
            animation=False,
            notes=(
                "Native manim.SVGMobject. No frame-by-frame animation support -- "
                "it is a static vector Mobject, animate it the same way any other "
                "Mobject is animated (Create/FadeIn/.animate)."
            ),
        )

    def _check_complexity(self, path: str) -> None:
        try:
            import svgelements  # noqa: F401 -- optional, used only for a pre-parse element count
        except ImportError:
            return  # complexity guard is best-effort; SVGMobject's own parser is the real gate

        try:
            svg = svgelements.SVG.parse(path)
            count = sum(1 for _ in svg.elements())
        except Exception:
            return  # best-effort: a parse hiccup here is not this adapter's job to diagnose

        if count > _MAX_SVG_ELEMENTS:
            raise ValueError(
                f"{path}: {count} SVG elements exceeds the {_MAX_SVG_ELEMENTS} "
                "safety ceiling -- simplify the asset before registering it"
            )

    def load(self, spec: VisualAssetSpec) -> Any:
        from manim import SVGMobject

        if not spec.path:
            raise ValueError(f"{spec.id}: svg asset has no 'path'")

        self._check_complexity(spec.path)

        try:
            return SVGMobject(spec.path)
        except Exception as exc:  # re-raise with asset context; caller decides how to degrade
            raise RuntimeError(f"{spec.id}: failed to load SVG {spec.path!r}: {exc}") from exc
