"""Renderer/plugin registries (ecmanim-inspired, spec section 24).

Core planner must not import renderer implementations; it only refers to
these string-keyed registries. Renderers register themselves.
"""
from __future__ import annotations

from typing import Any, Callable

renderer_registry: dict[str, Any] = {}
camera_registry: dict[str, Any] = {}
transition_registry: dict[str, Any] = {}
animation_registry: dict[str, Any] = {}


def register_renderer(name: str, cls: Any) -> None:
    if not name or not str(name).strip():
        raise ValueError("renderer name must be non-empty")
    if name in renderer_registry:
        raise ValueError(f"renderer {name!r} already registered")
    renderer_registry[name] = cls


def register_animation(name: str, cls: Any) -> None:
    if not name or not str(name).strip():
        raise ValueError("animation name must be non-empty")
    if name in animation_registry:
        raise ValueError(f"animation {name!r} already registered")
    animation_registry[name] = cls


def register_camera(name: str, fn: Callable) -> None:
    if not name or not str(name).strip():
        raise ValueError("camera name must be non-empty")
    if name in camera_registry:
        raise ValueError(f"camera {name!r} already registered")
    camera_registry[name] = fn


def register_transition(name: str, cls: Any) -> None:
    if not name or not str(name).strip():
        raise ValueError("transition name must be non-empty")
    if name in transition_registry:
        raise ValueError(f"transition {name!r} already registered")
    transition_registry[name] = cls
