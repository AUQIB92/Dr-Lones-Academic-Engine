"""Capability-aware router with controlled fallback (spec sections 10, 28).

Simplest capable renderer wins; fallback never silent (records reason).
MANIM is the single primary renderer for 2D and 3D (Scene vs native
ThreeDScene is decided per scene inside the Manim pipeline). The
deprecated ``manim3d`` alias resolves to ``manim`` with 3D forced.
Chain: threejs -> manim (preserves meaning via ThreeDScene); hybrid needs
both worlds so it falls back to manim, never to a silent 2D downgrade
unless the scene has no 3D requirement.
"""
from __future__ import annotations

import shutil
from dataclasses import dataclass
from typing import Any

FALLBACK_CHAIN: dict[str, list[str]] = {
    # Unified pipeline: 3D-capable fallback is always "manim" (ThreeDScene
    # mode), never a separate renderer. "manim3d" entries survive only as
    # a deprecated alias hop.
    "threejs": ["manim"],
    "manim3d": ["manim"],
    "hybrid": ["manim"],
    "asset": ["manim"],
    "atlas": ["threejs", "manim"],
    "blender": ["manim"],
    "manim": [],
}

NEEDS_3D_TYPES = {"particle_flow", "signal", "orbit_reveal"}
NEEDS_3D_CAMERAS = {"orbit", "slow_orbit", "fly_through", "dolly", "arc", "parallax"}


@dataclass
class RouterDecision:
    requested: str
    selected: str
    fallback_reason: str = ""
    preflight_errors: list[str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.preflight_errors is None:
            self.preflight_errors = []


def _needs_3d(scene: Any) -> bool:
    anims = getattr(scene, "animations", []) or []
    if any(getattr(a, "type", "") in NEEDS_3D_TYPES for a in anims):
        return True
    camera = getattr(scene, "camera", None)
    if camera is not None and getattr(camera, "type", "") in NEEDS_3D_CAMERAS:
        return True
    return float(getattr(scene, "complexity", 0.5) or 0.5) >= 0.8


def _tool_ok(renderer: str) -> tuple[bool, str]:
    if renderer in ("manim", "manim3d", "hybrid"):
        if shutil.which("manim") is None:
            try:
                import manim  # noqa: F401
            except Exception:
                return False, "manim CLI and package both missing"
    if renderer in ("threejs", "hybrid"):
        if shutil.which("node") is None:
            return False, "`node` not found on PATH (threejs unavailable)"
    if renderer == "atlas":
        try:
            import playwright  # noqa: F401
        except Exception:
            return False, "playwright package missing (atlas unavailable)"
        from pathlib import Path as _Path
        if not (_Path(__file__).resolve().parent.parent.parent
                / "assets" / "human-atlas" / "atlas.json").exists():
            return False, "human-atlas data missing (see assets/human-atlas/ATTRIBUTION.md)"
    if renderer == "blender":
        from prompt2render import cfg as _cfg
        if not _cfg.blender_cmd():
            return False, "blender not installed (set P2R_BLENDER_CMD)"
    if shutil.which("ffmpeg") is None:
        return False, "ffmpeg not found on PATH (required for all renderers)"
    return True, ""


def select_renderer(scene: Any, requested: str = "auto",
                    check_tools: bool = True) -> RouterDecision:
    """Resolve requested -> selected, following FALLBACK_CHAIN on tool gaps.

    Never raises; a decision with selected == requested means no fallback.
    The deprecated ``manim3d`` request normalizes to ``manim`` (same unified
    pipeline, 3D mode forced at compile time).
    """
    from prompt2render.renderers.manim_mode import normalize_renderer_name
    from prompt2render.scene_ir import suggest_renderer
    requested = (requested or "auto").strip().lower()
    if requested == "manim3d":
        # Deprecated alias: same pipeline, explicit 3D is a compile-time
        # mode, not a renderer. Record the normalization as the decision.
        return RouterDecision(requested="manim3d", selected="manim",
                              fallback_reason="manim3d alias -> unified manim "
                                              "(ThreeDScene selected at compile time)")
    if requested == "auto":
        hint = ""
        try:
            hint = (scene.composition or {}).get("renderer_hint", "")
        except Exception:
            hint = ""
        hint = normalize_renderer_name(hint) if hint else ""
        selected = hint or suggest_renderer("", float(getattr(scene, "complexity", 0.5) or 0.5))
        selected = normalize_renderer_name(selected) or selected
        return RouterDecision(requested="auto", selected=selected)
    if requested not in ("manim", "manim3d", "threejs", "hybrid", "asset",
                           "atlas", "blender"):
        return RouterDecision(requested=requested, selected="manim",
                              fallback_reason=f"unknown renderer {requested!r}; using manim",
                              preflight_errors=[f"unknown renderer {requested!r}"])
    if not check_tools:
        return RouterDecision(requested=requested, selected=requested)
    ok, reason = _tool_ok(requested)
    if ok:
        return RouterDecision(requested=requested, selected=requested)
    chain = list(FALLBACK_CHAIN.get(requested, []))
    tried = [f"{requested}: {reason}"]
    for candidate in chain:
        # Unified pipeline: falling back to manim preserves 3D via native
        # ThreeDScene mode -- note it, but do not treat it as meaning lost.
        if candidate == "manim" and _needs_3d(scene):
            tried.append("manim: unified pipeline serves 3D via native "
                         "ThreeDScene (same explanation, Manim look)")
            return RouterDecision(requested=requested, selected="manim",
                                  fallback_reason="; ".join(tried))
        ok2, reason2 = _tool_ok(candidate)
        if ok2:
            return RouterDecision(requested=requested, selected=candidate,
                                  fallback_reason="; ".join(tried))
        tried.append(f"{candidate}: {reason2}")
    return RouterDecision(requested=requested, selected=requested,
                          fallback_reason="; ".join(tried) + " (no fallback available)",
                          preflight_errors=tried)
