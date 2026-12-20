"""Renderer abstraction: one Scene IR in, multiple backends out.

The planner never imports these implementations -- it only names renderers
via strings. Harness core is untouched; these renderers are consumed by the
`render scene.json` CLI and future pipeline stages.
"""
from __future__ import annotations

from .asset import AssetRenderer
from .atlas import AtlasRenderer
from .base import RenderResult, Renderer
from .blender import BlenderRenderer
from .compositor import check_sync, composite_overlay
from .genuineness import (
    check_hybrid_sources,
    check_manim3d_source,
    check_manim_source,
    check_threejs_source,
    suggest_2d_fallback,
)
from .hybrid import HybridRenderer
from .manim3d import Manim3DRenderer
from .manim_r import ManimRenderer
from .presets import QUALITY_PRESETS, QualityPreset, quality_preset
from .registry import (
    asset_registry,
    camera_behaviors,
    effect_registry,
    material_registry,
    object_registry,
    register_asset,
    register_camera_behavior,
    register_effect,
    register_material,
    register_object,
    register_renderer,
    renderer_registry,
    transition_registry,
)
from .router import RouterDecision, select_renderer
from .threejs import ThreeJSRenderer

__all__ = [
    "Renderer", "RenderResult",
    "ManimRenderer", "Manim3DRenderer", "ThreeJSRenderer",
    "HybridRenderer", "AssetRenderer", "AtlasRenderer", "BlenderRenderer",
    "register_renderer", "renderer_registry",
    "register_object", "object_registry",
    "register_camera_behavior", "camera_behaviors",
    "register_effect", "effect_registry",
    "register_material", "material_registry",
    "register_asset", "asset_registry",
    "transition_registry",
    "select_renderer", "RouterDecision",
    "composite_overlay", "check_sync",
    "check_manim_source", "check_manim3d_source",
    "check_threejs_source", "check_hybrid_sources",
    "suggest_2d_fallback",
    "QUALITY_PRESETS", "QualityPreset", "quality_preset",
]

# Self-register built-ins (import-time, no harness dependency).
# MANIM is the single primary renderer; "manim3d" is a deprecated alias
# that resolves to the same unified pipeline (see manim3d.py).
register_renderer("manim", ManimRenderer)
register_renderer("manim3d", Manim3DRenderer)
register_renderer("threejs", ThreeJSRenderer)
register_renderer("hybrid", HybridRenderer)
register_renderer("asset", AssetRenderer)
register_renderer("atlas", AtlasRenderer)
register_renderer("blender", BlenderRenderer)
