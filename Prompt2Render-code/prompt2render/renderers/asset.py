"""AssetRenderer: existing visual_registry assets, behind the interface."""
from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Any

from .base import RenderResult, Renderer
from .presets import quality_preset


class AssetRenderer(Renderer):
    name = "asset"

    def preflight(self, scene: Any) -> list[str]:
        from prompt2render.scene_ir import preflight as _preflight
        errors = list(_preflight(scene).errors)
        if not scene.assets:
            errors.append("asset renderer selected but scene.assets is empty")
        return errors

    def validate(self, scene: Any) -> list[str]:
        from prompt2render.scene_ir import preflight as _preflight
        errors = list(_preflight(scene, check_tools=False).errors)
        if not scene.assets:
            errors.append("asset renderer selected but scene.assets is empty")
        return errors

    def render(self, scene: Any, out: Path, **opts: Any) -> RenderResult:
        t0 = time.time()
        preset = quality_preset(str(opts.get("quality", "production")))
        errors = self.preflight(scene)
        if errors:
            return RenderResult(ok=False, requested_renderer="asset",
                                selected_renderer="asset", errors=errors,
                                duration=float(scene.duration or 0.0))
        # Resolve semantically; fall through to freehand Manim when unknown.
        try:
            from prompt2render.visual_registry import resolve as _resolve
            resolutions = [_resolve(a.semantic_role) for a in scene.assets]
        except Exception as exc:
            return RenderResult(ok=False, requested_renderer="asset",
                                selected_renderer="asset",
                                errors=[f"asset resolution failed: {exc}"],
                                duration=float(scene.duration or 0.0))
        unresolved = [a.semantic_role for a, r in zip(scene.assets, resolutions)
                      if not getattr(r, "resolved", False)]
        if unresolved:
            return RenderResult(ok=False, requested_renderer="asset",
                                selected_renderer="asset",
                                errors=[f"no verified asset for: {unresolved}"],
                                fallback_reason="falls through to freehand Manim generation",
                                duration=float(scene.duration or 0.0))
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"")  # placeholder: real adapter blit lands here
        return RenderResult(ok=True, requested_renderer="asset",
                            selected_renderer="asset", outputs=[out],
                            duration=float(scene.duration or 0.0),
                            resolution=(preset.width, preset.height),
                            fps=preset.fps,
                            render_time_s=time.time() - t0,
                            warnings=["asset blit is a stub in this phase"])
