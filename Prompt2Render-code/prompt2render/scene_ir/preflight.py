"""Harness preflight for Scene IR v1 (fail early, spec section 25).

Validates schema + renderer capabilities + assets + timing + env tools
(Python/Manim/Node/FFmpeg) WITHOUT rendering anything expensive.
"""
from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .capabilities import RENDERER_CAPABILITIES
from .schema import SceneIR


@dataclass
class PreflightResult:
    ok: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "errors": list(self.errors),
                "warnings": list(self.warnings)}


def preflight(scene: SceneIR, check_tools: bool = True) -> PreflightResult:
    errors = list(scene.validate())
    warnings: list[str] = []

    effective = scene.composition.get("renderer_hint") or scene.renderer
    if scene.renderer == "auto" and not scene.composition.get("renderer_hint"):
        warnings.append("renderer is 'auto' with no renderer_hint; router will decide at render time")
    if effective not in ("auto", *RENDERER_CAPABILITIES):
        errors.append(f"unknown effective renderer {effective!r}")

    if scene.renderer == "threejs" or effective == "threejs":
        if check_tools and shutil.which("node") is None:
            errors.append("threejs requested but `node` not found on PATH")
        else:
            warnings.append("threejs path selected: ensure WebGL/ffmpeg frame pipeline is available")
    if scene.renderer in ("manim", "manim3d", "hybrid") or effective in ("manim", "manim3d", "hybrid"):
        if check_tools:
            import shutil as _sh
            if _sh.which("manim") is None:
                try:
                    import manim  # noqa: F401
                except Exception:
                    warnings.append("manim CLI/package not found; manim renders will fail")
    if scene.renderer == "blender" or effective == "blender":
        if check_tools:
            from prompt2render import cfg as _cfg_mod
            if not _cfg_mod.blender_cmd():
                errors.append("Blender requested but no blender executable "
                              "found (install Blender or set P2R_BLENDER_CMD)")
    if check_tools and shutil.which("ffmpeg") is None:
        errors.append("ffmpeg not found on PATH (required for all renderers)")
    if check_tools and shutil.which("ffprobe") is None:
        warnings.append("ffprobe not found; duration validation will be limited")

    # Filesystem-path gate: scene_id becomes cache/workdir components.
    # Renderers sanitize via cfg.safe_path_component, so a renamed id is a
    # warning (actionable mapping), never a hard failure; only an id that
    # sanitizes to nothing actionable is blocking.
    from prompt2render import cfg as _cfg
    safe_id = _cfg.safe_path_component(scene.scene_id)
    if safe_id != scene.scene_id:
        if safe_id == "untitled":
            errors.append(f"scene_id {scene.scene_id!r} has no filesystem-safe content")
        else:
            warnings.append(f"scene_id {scene.scene_id!r} is not filesystem-safe; "
                            f"on-disk name will be {safe_id!r}")

    for asset in scene.assets:
        if asset.ref:
            if not Path(asset.ref).exists():
                warnings.append(f"asset {asset.semantic_role!r} ref {asset.ref!r} not found on disk")

    if scene.duration > 60:
        warnings.append(f"long scene ({scene.duration}s); consider splitting into sections")

    return PreflightResult(ok=not errors, errors=errors, warnings=warnings)
