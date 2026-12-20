"""ManimRenderer: the single primary renderer for 2D and 3D.

Manim Community supports 3D natively through ThreeDScene/ThreeDAxes/Surface
etc. This renderer auto-detects when a scene needs 3D (depth, volumetric
geometry, 3D trajectories, surfaces, spatial relationships, camera movement
that materially improves the explanation) and compiles to ThreeDScene;
otherwise it stays on plain Scene. That keeps 2D scenes lightweight while
allowing the SAME renderer to handle mathematical 3D without any separate
``manim3d`` pipeline (``manim3d`` is a deprecated alias that resolves here
with 3D forced).

Mode selection lives in :mod:`prompt2render.renderers.manim_mode` so the
LLM only describes visual requirements while the compiler/router decides.
"""
from __future__ import annotations

import subprocess
import time
from pathlib import Path
from typing import Any

from .base import RenderResult, Renderer
from .manim_codegen import compile_manim_source
from .manim_mode import (
    MODE_3D_ANIM_TOKENS,
    MODE_3D_CAMERA_TYPES,
    MODE_3D_KIND_TOKENS,
    ManimModeDecision,
    capability_check,
    decide_manim_mode,
    is_3d_failure,
    normalize_renderer_name,
)
from .presets import quality_preset


def _discover_clips(media: Path, classname: str, ext: str) -> list[Path]:
    """The rendered clips under ``media``, found by artifact rather than by a
    hard-coded filename (Manim 0.22 renamed section outputs). Returns ``[]``
    when nothing usable exists so the caller can fall back or fail honestly.
    """
    from prompt2render.visuals import _discover_manim_video
    found = _discover_manim_video(media, classname, ext)
    return [found] if found is not None else []


class ManimRenderer(Renderer):
    name = "manim"

    # Kept for backward compatibility with callers/tests that read these.
    # Canonical values live in manim_mode; these mirror them.
    _3D_CAMERA_TYPES = MODE_3D_CAMERA_TYPES
    _3D_KIND_TOKENS = MODE_3D_KIND_TOKENS

    def _requires_3d(self, scene: Any, opts: dict[str, Any] | None = None) -> bool:
        """Whether this scene should be compiled as a ThreeDScene."""
        return decide_manim_mode(scene, opts).use_3d

    def decide_mode(
        self,
        scene: Any,
        opts: dict[str, Any] | None = None,
        requirements: Any = None,
    ) -> ManimModeDecision:
        """Scene-level 2D/3D decision with auditable reasons."""
        return decide_manim_mode(scene, opts, requirements)

    def preflight(self, scene: Any) -> list[str]:
        from prompt2render.scene_ir import preflight as _preflight
        result = _preflight(scene)
        return list(result.errors)

    def validate(self, scene: Any) -> list[str]:
        from prompt2render.scene_ir import preflight as _preflight
        errors = list(_preflight(scene, check_tools=False).errors)
        try:
            from prompt2render import scenes as _scenes
            from .genuineness import check_manim_source
            # Validate with the same 3D decision that render() will use.
            decision = decide_manim_mode(scene)
            src = compile_manim_source(scene, use_3d=decision.use_3d)
            errors += _scenes.validate_manim_source(src)
            errors += check_manim_source(src, expect_3d=decision.use_3d)
        except Exception as exc:
            errors.append(f"manim codegen failed: {exc}")
        return errors

    def _run_manim_cli(
        self,
        src_path: Path,
        classname: str,
        workdir: Path,
        preset: Any,
        transparent: bool,
        timeout_s: int,
    ) -> tuple[str, str, int]:
        """Run the Manim CLI once. Returns (stdout, stderr, returncode)."""
        from prompt2render import cfg as _cfgmod
        from prompt2render import manimver as _mv
        cmd = (_cfgmod.manim_cmd() + ["-qm" if preset.manim_quality == "m" else
                ("-ql" if preset.manim_quality == "l" else "-qh"),
                "--format", "mov" if transparent else "mp4",
                "--media_dir", str(workdir / "media")] +
               (["-t"] if transparent else [])
               # 0.22+ encoder config; transparent output keeps Manim's codec.
               + ([] if transparent else (_mv.encoder_args() + _mv.perf_args()))
               + [str(src_path), classname])
        try:
            from prompt2render import cfg as _cfg
            proc = subprocess.run(cmd, capture_output=True, text=True,
                                  timeout=timeout_s,
                                  env=_cfg.tex_enriched_env())
        except FileNotFoundError:
            raise
        except subprocess.TimeoutExpired:
            raise
        return proc.stdout or "", proc.stderr or "", proc.returncode

    def render(self, scene: Any, out: Path, **opts: Any) -> RenderResult:
        t0 = time.time()
        requested_raw = str(getattr(scene, "renderer", "") or opts.get("requested", "") or "manim")
        requested = normalize_renderer_name(requested_raw) or "manim"
        preset = quality_preset(str(opts.get("quality", "production")))
        errors = self.preflight(scene)
        if errors:
            return RenderResult(ok=False, requested_renderer=requested,
                                selected_renderer="manim", errors=errors,
                                duration=float(getattr(scene, "duration", 0.0) or 0.0))
        decision = decide_manim_mode(scene, opts)
        use_3d = decision.use_3d
        # Capability check: 3D without ThreeDScene support falls back to 2D
        # before spending minutes on a doomed render.
        fallback_reason = ""
        if use_3d and not bool(opts.get("no_fallback", False)):
            cap_errors = capability_check(require_3d=True)
            if cap_errors:
                fallback_reason = ("3D capability unavailable "
                                   f"({cap_errors[0]}); fell back to 2D Scene")
                use_3d = False
        from prompt2render import cfg as _cfgwd
        safe_id = _cfgwd.safe_path_component(scene.scene_id)
        workdir_req = Path(opts.get("workdir", out.parent / f".p2r_{safe_id}"))
        workdir, redirected = _cfgwd.manim_workdir(workdir_req)
        workdir.mkdir(parents=True, exist_ok=True)
        if redirected is not None:
            _cfgwd.warn(
                f"manim workdir redirected (quote in path breaks PyAV concat): "
                f"{redirected} -> {workdir}"
            )

        def _compile_and_run(want_3d: bool) -> tuple[Path, str, str, int]:
            src_path = workdir / ("scene_3d.py" if want_3d else "scene.py")
            src_path.write_text(compile_manim_source(
                scene, use_3d=want_3d, width=preset.width,
                height=preset.height, fps=preset.fps), encoding="utf-8")
            cls = "".join(c if c.isalnum() else "_" for c in scene.scene_id) or "Scene"
            classname = f"Scene{cls}"
            transparent = bool(opts.get("transparent", False))
            try:
                stdout, stderr, rc = self._run_manim_cli(
                    src_path, classname, workdir, preset, transparent,
                    int(opts.get("timeout_s", 600)))
            except FileNotFoundError:
                raise
            except subprocess.TimeoutExpired:
                raise
            return src_path, stdout, stderr, rc

        transparent = bool(opts.get("transparent", False))
        attempted_3d = use_3d
        try:
            _src, stdout, stderr, returncode = _compile_and_run(use_3d)
        except FileNotFoundError:
            from prompt2render import manimver as _manimver
            return RenderResult(ok=False, requested_renderer=requested,
                                selected_renderer="manim",
                                fallback_reason="manim CLI missing; install "
                                                f"manim=={_manimver.SUPPORTED_VERSION}",
                                errors=["manim CLI missing"],
                                duration=float(getattr(scene, "duration", 0.0) or 0.0))
        except subprocess.TimeoutExpired:
            return RenderResult(ok=False, requested_renderer=requested,
                                selected_renderer="manim",
                                errors=["manim render timed out"],
                                duration=float(getattr(scene, "duration", 0.0) or 0.0))
        if returncode != 0:
            diagnostics = (stderr or stdout or "")[-2000:]
            # Graceful 3D -> 2D fallback: a 3D-specific crash recompiles the
            # SAME scene as a 2D Scene once, preserving narration alignment,
            # caching, and the output contract. Non-3D failures pass through.
            if (attempted_3d and not bool(opts.get("no_fallback", False))
                    and is_3d_failure(diagnostics)):
                try:
                    _src2, stdout2, stderr2, rc2 = _compile_and_run(False)
                except FileNotFoundError:
                    return RenderResult(ok=False, requested_renderer=requested,
                                        selected_renderer="manim",
                                        errors=["manim CLI missing"],
                                        duration=float(getattr(scene, "duration", 0.0) or 0.0))
                except subprocess.TimeoutExpired:
                    return RenderResult(ok=False, requested_renderer=requested,
                                        selected_renderer="manim",
                                        errors=["manim 3D render timed out; "
                                                "2D fallback also timed out"],
                                        duration=float(getattr(scene, "duration", 0.0) or 0.0))
                if rc2 == 0:
                    fallback_reason = (fallback_reason + "; " if fallback_reason else "") + \
                        f"3D render failed ({diagnostics[:160]}...); fell back to 2D Scene"
                    use_3d = False
                    stdout, stderr, returncode = stdout2, stderr2, rc2
                else:
                    return RenderResult(ok=False, requested_renderer=requested,
                                        selected_renderer="manim",
                                        fallback_reason="3D failed and 2D fallback also failed",
                                        errors=[diagnostics, (stderr2 or stdout2 or "")[-2000:]],
                                        duration=float(getattr(scene, "duration", 0.0) or 0.0))
            else:
                return RenderResult(ok=False, requested_renderer=requested,
                                    selected_renderer="manim",
                                    fallback_reason=fallback_reason,
                                    errors=[diagnostics],
                                    duration=float(getattr(scene, "duration", 0.0) or 0.0))
        ext = "mov" if transparent else "mp4"
        cls = "".join(c if c.isalnum() else "_" for c in scene.scene_id) or "Scene"
        classname = f"Scene{cls}"
        clips = _discover_clips(workdir / "media", classname, ext)
        if not clips:
            # Missing output after a 3D attempt also qualifies for one 2D retry.
            if attempted_3d and use_3d and not bool(opts.get("no_fallback", False)):
                try:
                    _src2, stdout2, stderr2, rc2 = _compile_and_run(False)
                    clips = _discover_clips(workdir / "media", classname, ext)
                    if rc2 == 0 and clips:
                        fallback_reason = (fallback_reason + "; " if fallback_reason else "") + \
                            "3D produced no clip; fell back to 2D Scene"
                        use_3d = False
                    else:
                        return RenderResult(ok=False, requested_renderer=requested,
                                            selected_renderer="manim",
                                            fallback_reason="3D produced no clip; 2D fallback also failed",
                                            errors=[f"manim produced no {classname}.{ext}"],
                                            duration=float(getattr(scene, "duration", 0.0) or 0.0))
                except (FileNotFoundError, subprocess.TimeoutExpired):
                    return RenderResult(ok=False, requested_renderer=requested,
                                        selected_renderer="manim",
                                        errors=[f"manim produced no {classname}.{ext}"],
                                        duration=float(getattr(scene, "duration", 0.0) or 0.0))
            else:
                return RenderResult(ok=False, requested_renderer=requested,
                                    selected_renderer="manim",
                                    fallback_reason=fallback_reason,
                                    errors=[f"manim produced no {classname}.{ext}"],
                                    duration=float(getattr(scene, "duration", 0.0) or 0.0))
        out.parent.mkdir(parents=True, exist_ok=True)
        warnings: list[str] = []
        if fallback_reason:
            warnings.append(fallback_reason)
        if use_3d:
            warnings.append("manim 3D mode (ThreeDScene, native camera)")
        if transparent:
            # Alpha must survive: never route through the opaque normalise().
            import shutil
            shutil.copy2(clips[-1], out)
            return RenderResult(ok=True, requested_renderer=requested,
                                selected_renderer="manim", outputs=[out],
                                duration=float(getattr(scene, "duration", 0.0) or 0.0),
                                resolution=(preset.width, preset.height),
                                fps=preset.fps,
                                render_time_s=time.time() - t0,
                                warnings=warnings,
                                fallback_reason=fallback_reason)
        try:
            from prompt2render.visuals import normalise as _normalise
            _normalise(clips[-1], out, float(getattr(scene, "duration", 0.0) or 0.0))
        except Exception:
            import shutil
            shutil.copy2(clips[-1], out)
        return RenderResult(ok=True, requested_renderer=requested,
                            selected_renderer="manim", outputs=[out],
                            duration=float(getattr(scene, "duration", 0.0) or 0.0),
                            resolution=(preset.width, preset.height),
                            fps=preset.fps,
                            render_time_s=time.time() - t0,
                            warnings=warnings,
                            fallback_reason=fallback_reason)

    def export(self, scene: Any, outdir: Path, **opts: Any) -> list[Path]:
        preset = quality_preset(str(opts.get("quality", "production")))
        outdir.mkdir(parents=True, exist_ok=True)
        # Export with the same auto-detection so the dumped file is runnable.
        use_3d = self._requires_3d(scene, opts)
        path = outdir / f"{scene.scene_id}_manim.py"
        path.write_text(compile_manim_source(
            scene, use_3d=use_3d, width=preset.width,
            height=preset.height, fps=preset.fps), encoding="utf-8")
        return [path]
