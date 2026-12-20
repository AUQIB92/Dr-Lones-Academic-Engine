"""Deterministic renderer routing hints (capability-aware, Phase 7 stub).

Pedagogical purpose and capabilities outrank raw complexity. The planner
must never depend on renderer internals -- only on this table.
"""
from __future__ import annotations

SUPPORTED_RENDERERS = ("auto", "manim", "manim3d", "threejs", "hybrid", "asset",
                       "atlas", "blender")

RENDERER_CAPABILITIES: dict[str, dict] = {
    # MANIM is the single primary renderer: 2D (Scene) + native 3D
    # (ThreeDScene) through one pipeline. Scene-level 2D/3D is decided per
    # scene by manim_mode.decide_manim_mode after routing.
    "manim": {
        "equation": True, "graph_2d": True, "diagram": True,
        "surface_3d": True, "particles": False, "environment_3d": False,
        "needs_node": False, "needs_latex": True,
    },
    # Deprecated alias for manim 3D mode (kept for old hints/configs).
    "manim3d": {
        "equation": True, "graph_2d": True, "diagram": True,
        "surface_3d": True, "particles": False, "environment_3d": False,
        "needs_node": False, "needs_latex": True,
    },
    "threejs": {
        "equation": False, "graph_2d": False, "diagram": False,
        "surface_3d": True, "particles": True, "environment_3d": True,
        "needs_node": True, "needs_latex": False,
    },
    "hybrid": {
        "equation": True, "graph_2d": True, "diagram": True,
        "surface_3d": True, "particles": True, "environment_3d": True,
        "needs_node": True, "needs_latex": True,
    },
    "asset": {
        "equation": False, "graph_2d": False, "diagram": False,
        "surface_3d": False, "particles": False, "environment_3d": False,
        "needs_node": False, "needs_latex": False,
    },
    "atlas": {
        "equation": False, "graph_2d": False, "diagram": False,
        "surface_3d": True, "particles": True, "environment_3d": True,
        "needs_node": True, "needs_latex": False,
    },
    "blender": {
        "equation": False, "graph_2d": False, "diagram": False,
        "surface_3d": True, "particles": False, "environment_3d": True,
        "needs_node": False, "needs_latex": False,
        "needs_blender": True,
    },
}


def suggest_renderer(kind: str = "", complexity: float = 0.5) -> str:
    """Smallest renderer capable of expressing the idea (spec section 10).

    MANIM covers both 2D and mathematical 3D (Scene vs native ThreeDScene is
    decided per scene at compile time). ``manim3d`` is never suggested: it
    is a deprecated alias for manim 3D mode.
    """
    kind = (kind or "").strip().lower()
    if kind in ("equation", "graph", "matrix", "diagram"):
        return "manim"
    if kind in ("mechanism", "molecule", "assembly", "hardware", "engine"):
        return "blender"
    if kind in ("surface", "vector_field"):
        return "manim" if complexity < 0.8 else "hybrid"
    if kind in ("planetary", "particles", "network_3d", "environment"):
        return "threejs"
    if kind in ("hybrid", "equation_3d"):
        return "hybrid"
    if kind in ("lottie", "svg", "rive", "asset"):
        return "asset"
    if complexity >= 0.9:
        return "hybrid"
    if complexity >= 0.8:
        return "threejs"
    return "manim"
