"""Semantic Object Registry — the Prompt2Render extensibility layer.

Generated Manim scenes call ``build_object(name, **params)`` to request a
validated, complexity-budgeted, domain-organized visual object (a
``GalaxyField``, a ``BlochSphere``, a ``NeuralNetwork``, ...) instead of hand
authoring dozens of low-level Manim primitives. See ``docs/EXTENSIBILITY.md``
for the full architecture and how to add a new object or plugin adapter.

This module performs no filesystem, network, or subprocess I/O at import
time -- it is imported both by ``prompt2render``'s own tooling and by
generated Manim scene modules inside the render subprocess, where
``scenes.py``'s static import-whitelist specifically permits
``from prompt2render.objects import build_object`` and nothing else under
``prompt2render.*``.
"""
from __future__ import annotations

from .base import ObjectAdapter, ScientificAccuracy
from .budget import BUDGET_CAPS, DEFAULT_BUDGET, ComplexityBudget, budget_cap, downgrade_count
from .plugins import PluginInfo, PluginRegistry, get_plugin_registry
from .registry import ObjectRegistry, ObjectSpec, ParamSpec, get_registry, prompt_catalog, register
from .resolver import Diagnostic, ResolvedObject, resolve_object
from .runtime import build_object
from .scene_ir import Scene, SceneObjectSpec, compile_scene

__all__ = [
    "ObjectAdapter",
    "ScientificAccuracy",
    "ComplexityBudget",
    "BUDGET_CAPS",
    "DEFAULT_BUDGET",
    "budget_cap",
    "downgrade_count",
    "PluginInfo",
    "PluginRegistry",
    "get_plugin_registry",
    "ObjectRegistry",
    "ObjectSpec",
    "ParamSpec",
    "get_registry",
    "register",
    "prompt_catalog",
    "Diagnostic",
    "ResolvedObject",
    "resolve_object",
    "build_object",
    "Scene",
    "SceneObjectSpec",
    "compile_scene",
]
