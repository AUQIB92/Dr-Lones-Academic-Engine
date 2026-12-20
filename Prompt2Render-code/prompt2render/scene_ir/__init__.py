"""Canonical versioned Scene Intermediate Representation (Scene IR v1).

AI describes WHAT should happen; renderers decide HOW. Strictly validated,
renderer-independent, deterministic (canonical JSON hashing).
"""
from __future__ import annotations

from .adapter import (
    from_harness_scene,
    from_legacy_object_scene,
    from_planner_brief,
    scene_ir_to_legacy_dict,
)
from .cache import cache_key, cache_path_for, cache_root, clear_cache
from .capabilities import (
    RENDERER_CAPABILITIES,
    SUPPORTED_RENDERERS,
    suggest_renderer,
)
from .preflight import PreflightResult, preflight
from .registry import (
    camera_registry,
    register_animation,
    register_camera,
    register_renderer,
    renderer_registry,
    transition_registry,
)
from .schema import (
    SCHEMA_VERSION,
    AnimationSpec,
    AssetSpec,
    CameraSpec,
    NarrationSpec,
    ObjectSpec,
    OverlaySpec,
    PedagogicalSpec,
    SceneIR,
    TransitionSpec,
    load_scene_ir,
)

__all__ = [
    "SCHEMA_VERSION",
    "SceneIR",
    "ObjectSpec",
    "AnimationSpec",
    "OverlaySpec",
    "CameraSpec",
    "AssetSpec",
    "TransitionSpec",
    "NarrationSpec",
    "PedagogicalSpec",
    "load_scene_ir",
    "from_planner_brief",
    "from_harness_scene",
    "from_legacy_object_scene",
    "scene_ir_to_legacy_dict",
    "SUPPORTED_RENDERERS",
    "RENDERER_CAPABILITIES",
    "suggest_renderer",
    "PreflightResult",
    "preflight",
    "cache_key",
    "cache_path_for",
    "cache_root",
    "clear_cache",
    "register_renderer",
    "register_animation",
    "register_camera",
    "renderer_registry",
    "camera_registry",
    "transition_registry",
]
