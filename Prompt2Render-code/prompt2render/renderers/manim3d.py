"""Deprecated alias: ``manim3d`` resolves to the unified Manim renderer.

There is no separate Manim3D rendering pipeline. MANIM is the single primary
renderer for both 2D (``Scene``) and 3D (native ``ThreeDScene``). This module
survives only so old imports, configs, and ``--renderer manim3d`` requests
keep working: it subclasses :class:`ManimRenderer` and forces 3D mode.

New code must use ``ManimRenderer`` (``renderer="manim"``) and let
:mod:`prompt2render.renderers.manim_mode` decide Scene vs ThreeDScene.
"""
from __future__ import annotations

import warnings
from pathlib import Path
from typing import Any

from .base import RenderResult
from .manim_r import ManimRenderer


class Manim3DRenderer(ManimRenderer):
    """Deprecated alias for :class:`ManimRenderer` with 3D forced.

    Same pipeline, same validator, same output contract -- the only
    difference is ``use_3d=True`` unless the caller overrides it.
    """

    name = "manim3d"

    def _warn_deprecated(self) -> None:
        warnings.warn(
            "renderer 'manim3d' is deprecated: use renderer 'manim' "
            "(the unified Manim pipeline auto-selects ThreeDScene when "
            "depth/volume/trajectories/surfaces/camera need it). "
            "The alias still works but will be removed in a future release.",
            DeprecationWarning,
            stacklevel=3,
        )

    def render(self, scene: Any, out: Path, **opts: Any) -> RenderResult:
        self._warn_deprecated()
        opts = dict(opts)
        opts.setdefault("use_3d", True)
        result = super().render(scene, out, **opts)
        # Preserve the old requested/selected labels for callers that assert
        # on them, while recording that the unified pipeline served it.
        result.requested_renderer = "manim3d"
        result.selected_renderer = "manim"
        if result.fallback_reason:
            result.fallback_reason += " (manim3d alias -> unified manim)"
        else:
            result.fallback_reason = "manim3d alias -> unified manim pipeline"
        return result

    def export(self, scene: Any, outdir: Path, **opts: Any) -> list[Path]:
        self._warn_deprecated()
        opts = dict(opts)
        opts.setdefault("use_3d", True)
        return super().export(scene, outdir, **opts)
