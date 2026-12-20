"""Lottie adapter -- honest stub, not a fragile half-integration.

Investigation (this environment, checked at implementation time): no
``lottie``/``python-lottie`` package is installed, and Prompt2Render's
``requirements.txt`` does not depend on one. A reliable *direct*
Lottie-in-Manim rendering path does not exist -- Lottie is a
frame-interpolated JSON animation format with no native Manim Mobject
equivalent.

The documented bridge design, per the spec, for whenever this is picked
back up:

    Lottie JSON
      -> render each frame via a Lottie player (e.g. ``python-lottie``'s
         SVG/raster exporter) to a transparent PNG sequence
      -> assemble the sequence into a short video/frame-swap Mobject
         (an ``ImageMobject`` per frame driven by an ``UpdateFromFunc``,
         or a pre-encoded transparent-WebM via ``VideoMobject`` once one
         ships in the pinned manim version)
      -> compose that Mobject into the scene like any other

That bridge is real engineering (a new optional dependency, a frame-cache
step using ``cache.py``, and a render-time cost for every use) and is
deliberately *not* implemented in this pass -- adding it only to "claim
support" would be exactly the fragile dependency the spec itself warns
against. This adapter instead reports itself unavailable so the resolver
skips it cleanly and falls back to SVG/procedural/Manim, and the registry
can still list Lottie-typed entries for a future pass without ever
resolving to a broken adapter today.

To enable a real implementation later: install the bridge dependency,
implement ``load()`` following the pipeline above, and flip
``P2R_VISUAL_REGISTRY_ENABLE_LOTTIE=1`` (checked here, off by default) --
no other module needs to change.
"""
from __future__ import annotations

import os
from typing import Any

from ..models import AdapterCapabilities, VisualAssetSpec
from .base import VisualAdapter


class LottieAdapter(VisualAdapter):
    key = "lottie"

    def capabilities(self) -> AdapterCapabilities:
        enabled = os.environ.get("P2R_VISUAL_REGISTRY_ENABLE_LOTTIE", "").strip() == "1"
        installed = False
        if enabled:
            import importlib.util

            installed = importlib.util.find_spec("lottie") is not None

        return AdapterCapabilities(
            available=enabled and installed,
            scale=True,
            position=True,
            opacity=True,
            animation=True,
            rotation=False,
            color_override=False,
            notes=(
                "No reliable direct Lottie->Manim path exists; requires the "
                "JSON->frame-sequence->Mobject bridge documented in this module's "
                "docstring, which is not implemented in this pass."
            ),
        )

    def load(self, spec: VisualAssetSpec) -> Any:
        raise NotImplementedError(
            f"{spec.id}: Lottie support is a documented stub (see "
            "adapters/lottie.py's docstring) -- no frame-sequence bridge is "
            "implemented yet. The resolver should never have selected this "
            "adapter; capabilities().available reports False."
        )
