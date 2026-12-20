"""HybridRenderer: Three.js world + Manim explanatory layer (PRIMARY feature).

Transparent RGBA Manim overlay composited over the 3D base with exact
fps/resolution/duration sync. Frame sync failures are BLOCKING, never
silent.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from .base import RenderResult, Renderer
from .compositor import check_sync, composite_overlay
from .presets import quality_preset


class HybridRenderer(Renderer):
    name = "hybrid"

    def preflight(self, scene: Any) -> list[str]:
        from prompt2render.scene_ir import preflight as _preflight
        return list(_preflight(scene).errors)

    def validate(self, scene: Any) -> list[str]:
        from prompt2render.scene_ir import preflight as _preflight
        errors = list(_preflight(scene, check_tools=False).errors)
        if not scene.overlays:
            errors.append("hybrid scene has no overlays: nothing for the Manim layer to explain")
        if not scene.objects:
            errors.append("hybrid scene has no 3D objects: nothing for the Three.js layer to show")
        return errors

    def render(self, scene: Any, out: Path, **opts: Any) -> RenderResult:
        from .manim_r import ManimRenderer
        from .threejs import ThreeJSRenderer, build_threejs_project
        t0 = time.time()
        preset = quality_preset(str(opts.get("quality", "production")))
        errors = self.preflight(scene)
        if errors:
            return RenderResult(ok=False, requested_renderer="hybrid",
                                selected_renderer="hybrid", errors=errors,
                                duration=float(scene.duration or 0.0))
        from prompt2render import cfg as _cfgwd
        safe_id = _cfgwd.safe_path_component(scene.scene_id)
        workdir = Path(opts.get("workdir", out.parent / f".p2r_{safe_id}_hy"))
        workdir.mkdir(parents=True, exist_ok=True)
        # Fail fast: the Three.js base needs Playwright+Chromium; never spend
        # minutes on the Manim overlay first when the composite is doomed.
        try:
            import playwright  # noqa: F401
        except Exception:
            build_threejs_project(scene, workdir / "threejs",
                                  preset.width, preset.height, preset.fps)
            return RenderResult(
                ok=False, requested_renderer="hybrid",
                selected_renderer="hybrid",
                errors=["threejs base unavailable: playwright package missing "
                        "(pip install playwright; playwright install chromium)"],
                fallback_reason="hybrid needs the Three.js base; project generated, "
                                "no capture backend installed",
                warnings=[f"threejs project at {workdir / 'threejs'} "
                          "(overlay skipped by fail-fast)"],
                duration=float(scene.duration or 0.0))
        base = workdir / "base.mp4"
        overlay = workdir / "overlay.mov"
        # Base: three.js project is always generated (deterministic artifact).
        build_threejs_project(scene, workdir / "threejs",
                              preset.width, preset.height, preset.fps)
        # Overlay: Manim explanatory layer, transparent so the 3D base
        # shows through (an opaque overlay would hide the world entirely).
        from prompt2render.renderers.compositor import fit_overlay
        manim = ManimRenderer()
        mres = manim.render(scene, workdir / "overlay_raw.mov",
                            quality=preset.name, workdir=workdir / "manim",
                            transparent=True)
        if not mres.ok:
            return RenderResult(ok=False, requested_renderer="hybrid",
                                selected_renderer="hybrid",
                                errors=["manim overlay failed: " + "; ".join(mres.errors)],
                                fallback_reason="hybrid needs the Manim layer",
                                duration=float(scene.duration or 0.0))
        from prompt2render import cfg as _cfg0
        overlay = workdir / "overlay.mov"
        try:
            fit_overlay(mres.outputs[0], overlay, _cfg0.WIDTH, _cfg0.HEIGHT,
                        _cfg0.FPS, float(scene.duration or 0.0))
        except Exception as exc:
            return RenderResult(ok=False, requested_renderer="hybrid",
                                selected_renderer="hybrid",
                                errors=[f"overlay fit failed: {exc}"],
                                duration=float(scene.duration or 0.0))
        # Without a capture backend there is no base footage yet: report the
        # actionable state instead of faking a composite.
        three = ThreeJSRenderer()
        tres = three.render(scene, base, quality=preset.name,
                            workdir=workdir / "threejs")
        if not tres.ok:
            return RenderResult(
                ok=False, requested_renderer="hybrid",
                selected_renderer="hybrid",
                errors=["threejs base unavailable: " + "; ".join(tres.errors)],
                fallback_reason="hybrid needs the Three.js base; " + tres.fallback_reason,
                warnings=[f"manim overlay ready at {mres.outputs[0]}; "
                          f"threejs project at {workdir / 'threejs'}"],
                duration=float(scene.duration or 0.0))
        # The base passes through visuals.normalise() and the overlay
        # through fit_overlay(), so the sync gate is the delivery spec.
        from prompt2render import cfg as _cfg
        sync_errors = check_sync(base, overlay, _cfg.FPS,
                                 _cfg.WIDTH, _cfg.HEIGHT,
                                 float(scene.duration or 0.0))
        if sync_errors:
            return RenderResult(ok=False, requested_renderer="hybrid",
                                selected_renderer="hybrid",
                                errors=["layer sync mismatch: " + "; ".join(sync_errors)],
                                duration=float(scene.duration or 0.0))
        composite_overlay(base, overlay, out, _cfg.FPS)
        return RenderResult(ok=True, requested_renderer="hybrid",
                            selected_renderer="hybrid", outputs=[out],
                            duration=float(scene.duration or 0.0),
                            resolution=(_cfg.WIDTH, _cfg.HEIGHT),
                            fps=_cfg.FPS,
                            render_time_s=time.time() - t0)
