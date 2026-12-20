"""Image/transparent-asset adapter -- native ``manim.ImageMobject``.

Zero new dependency, same reasoning as ``svg.py``: ``ImageMobject`` ships
with manim and already passes the preflight validator as a real
``dir(manim)`` name.
"""
from __future__ import annotations

from typing import Any

from ..models import AdapterCapabilities, VisualAssetSpec
from .base import VisualAdapter


class ImageAdapter(VisualAdapter):
    key = "image"

    def capabilities(self) -> AdapterCapabilities:
        return AdapterCapabilities(
            available=True,
            scale=True,
            position=True,
            rotation=True,
            opacity=True,
            color_override=False,  # ImageMobject is a raster -- no per-pixel recolor
            animation=False,
            notes="Native manim.ImageMobject. Use a PNG with an alpha channel for transparency.",
        )

    def load(self, spec: VisualAssetSpec) -> Any:
        from manim import ImageMobject

        if not spec.path:
            raise ValueError(f"{spec.id}: image asset has no 'path'")

        try:
            return ImageMobject(spec.path)
        except Exception as exc:
            raise RuntimeError(f"{spec.id}: failed to load image {spec.path!r}: {exc}") from exc
