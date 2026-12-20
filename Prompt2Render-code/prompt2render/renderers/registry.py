"""Plugin registries: renderer/object/animation/transition/asset/camera/material/effect."""
from __future__ import annotations

from typing import Any

renderer_registry: dict[str, Any] = {}
object_registry: dict[str, Any] = {}
animation_registry: dict[str, Any] = {}
transition_registry: dict[str, Any] = {}
asset_registry: dict[str, Any] = {}
camera_behaviors: dict[str, Any] = {}
material_registry: dict[str, Any] = {}
effect_registry: dict[str, Any] = {}


def _put(registry: dict, name: str, value: Any, kind: str) -> None:
    if not str(name).strip():
        raise ValueError(f"{kind} name must be non-empty")
    if name in registry:
        raise ValueError(f"{kind} {name!r} already registered")
    registry[name] = value


def register_renderer(name: str, cls: Any) -> None:
    _put(renderer_registry, name, cls, "renderer")


def register_object(name: str, cls: Any) -> None:
    _put(object_registry, name, cls, "object")


def register_animation(name: str, cls: Any) -> None:
    _put(animation_registry, name, cls, "animation")


def register_transition(name: str, cls: Any) -> None:
    _put(transition_registry, name, cls, "transition")


def register_asset(name: str, cls: Any) -> None:
    _put(asset_registry, name, cls, "asset")


def register_camera_behavior(name: str, fn: Any) -> None:
    _put(camera_behaviors, name, fn, "camera")


def register_material(name: str, cls: Any) -> None:
    _put(material_registry, name, cls, "material")


def register_effect(name: str, cls: Any) -> None:
    _put(effect_registry, name, cls, "effect")
