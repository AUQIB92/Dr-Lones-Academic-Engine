"""RendererManimFinishPlugin -- final assembly for --manim mode.

Split out of the former monolithic renderer_manim/__init__.py.
"""

from __future__ import annotations

import os
from pathlib import Path

from ... import lineage
from ...context import RenderArtifact, SceneContext, VideoArtifact
from ...plugin import Plugin
from ....project import parse_script


class RendererManimFinishPlugin(Plugin):
    """Production finish stage for experimental Manim mode.

    Manim produces one complete MP4 per section. This stage validates the
    section clips, rejects missing/stale/invalid clips, assembles them in the
    authoritative scene-plan order, and records the final-video lineage.

    The normal stills -> timeline -> encode pipeline is intentionally bypassed.
    """

    name = "renderer_manim_finish"

    def declare_dependencies(self) -> list[str]:
        return [
            "render_artifacts",
            "audio_artifacts",
            "scene_plan",
        ]

    def declare_effects(self) -> list[str]:
        return [
            "final_video",
        ]

    @staticmethod
    def _clip_is_usable(clip: Path) -> tuple[bool, str]:
        """Perform a cheap container/stream sanity check before concatenation."""
        if not clip.exists():
            return False, f"clip does not exist: {clip}"

        if not clip.is_file():
            return False, f"clip is not a file: {clip}"

        try:
            if clip.stat().st_size < 1024:
                return False, f"clip is suspiciously small: {clip}"
        except OSError as exc:
            return False, f"could not stat clip {clip}: {exc}"

        import shutil
        import subprocess

        if shutil.which("ffprobe") is None:
            # Do not invent a failure when ffprobe is unavailable. The actual
            # finish_manim() call remains the authoritative media validator.
            return True, ""

        try:
            result = subprocess.run(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-show_entries",
                    "format=duration:stream=codec_type",
                    "-of",
                    "default=noprint_wrappers=1:nokey=1",
                    str(clip),
                ],
                capture_output=True,
                text=True,
                check=True,
                timeout=30,
            )
        except Exception as exc:
            return False, f"ffprobe could not inspect {clip}: {exc}"

        values = [
            line.strip()
            for line in result.stdout.splitlines()
            if line.strip()
        ]

        if not values:
            return False, f"ffprobe returned no media information for {clip}"

        # The output contains codec types and duration. We only require that
        # ffprobe sees a video stream; audio is handled by finish_manim().
        if "video" not in values:
            return False, f"clip has no video stream: {clip}"

        return True, ""

    def _record_fallback(self, context: SceneContext, stem: str, why: str) -> None:
        from ...finding import Category, Finding, Severity, next_finding_id

        finding = Finding(
            finding_id=next_finding_id("mfinish"),
            scene_id=stem,
            category=Category.RENDER,
            severity=Severity.WARNING,
            message=f"{why}; a fallback title card stands in for this section",
            finding_type="fallback_card",
        )
        context.check_results.setdefault(self.name, []).append(finding.as_check_result())

    def _record_finish_failure(
        self,
        context: SceneContext,
        message: str,
    ) -> None:
        from ...finding import Category, Finding, Severity, next_finding_id

        finding = Finding(
            finding_id=next_finding_id("mfinish"),
            scene_id="__all__",
            category=Category.RENDER,
            severity=Severity.BLOCKING,
            message=message,
            finding_type="manim_finish_failure",
        )

        context.check_results[self.name] = [
            finding.as_check_result()
        ]

    def run(self, context: SceneContext) -> SceneContext:
        from .... import finish as finish_module
        from ....project import parse_script

        script = parse_script(context.prompt)

        if not context.scene_plan:
            self._record_finish_failure(
                context,
                "Manim finish aborted: scene_plan is empty.",
            )
            return context

        section_clips: dict[str, Path] = {}
        failures: list[str] = []
        missing: list[str] = []
        #: stem -> why its clip cannot be used (a fallback card may stand in)
        unusable: dict[str, str] = {}
        # Human-accepted sections (hitl_feedback.json "accept") are used as
        # rendered even if automated findings are still pending.
        try:
            from ... import hitl as _hitl_mod
            _, _hitl_locked = _hitl_mod.status_sets(context.project_dir)
        except Exception:
            _hitl_locked = set()

        # Scene-plan order is authoritative. Never sort filenames
        # lexicographically because "10" vs "2" can otherwise reorder clips.
        for entry in context.scene_plan:
            artifact = context.render_artifacts.get(entry.stem)

            if artifact is None:
                # Two distinct reasons land here, and only one is safe to
                # omit-and-continue:
                #
                # 1. Deliberately dropped -- HarnessRunner exhausted this
                #    scene's repair budget on a genuine defect and gave up
                #    on it on purpose (runner.py::_drop_unrecoverable_scenes),
                #    marking it with the same CodeArtifact(path=None,
                #    accepted=False) shape generator_code/renderer_manim's
                #    own generator already use for "no usable code" (see
                #    e.g. generator.py's _generate_and_check_one). This is
                #    an explicit policy decision, not an unexplained gap:
                #    publish the rest of the video with this one section
                #    missing rather than not publish at all.
                # 2. Anything else -- a genuine pipeline bug (this stage
                #    ran before rendering reached this scene, a crash that
                #    left no artifact, ...). This must keep blocking: it is
                #    not a signal anyone ever decided to accept.
                code = context.code_artifacts.get(entry.stem)
                dropped = code is not None and code.path is None

                if dropped:
                    missing.append(entry.stem)
                else:
                    # an unexplained gap is a pipeline bug: never papered over
                    failures.append(
                        f"section {entry.stem}: no RenderArtifact"
                    )
                continue

            clip = artifact.clip_path()

            if clip is None:
                unusable[entry.stem] = f"section {entry.stem}: RenderArtifact has no clip"
                continue

            clip = Path(clip)

            # A failed repair must never leave an old successful clip eligible
            # for final assembly.
            # Degrade ladder (one-shot): a scene whose repairs ran out still
            # has a rendered clip; ship that last good render with a warning
            # rather than a title card. P2R_STRICT_STALE=1 restores refusal.
            if (
                entry.stem in context.repair_context
                and entry.stem not in _hitl_locked
                and os.environ.get("P2R_STRICT_STALE", "") != "1"
            ):
                _ok_stale, _ = self._clip_is_usable(clip)
                if _ok_stale:
                    from .... import cfg as _cfg
                    _cfg.warn(
                        f"section {entry.stem}: repair unresolved -- using "
                        "its last rendered clip (degrade ladder), not a title card"
                    )
                    section_clips[entry.stem] = clip
                    continue
            if (
                entry.stem in context.repair_context
                and entry.stem not in _hitl_locked
            ):
                unusable[entry.stem] = (
                    f"section {entry.stem}: pending repair diagnostics "
                    "still exist; refusing stale clip"
                )
                continue

            ok, reason = self._clip_is_usable(clip)
            if not ok:
                unusable[entry.stem] = f"section {entry.stem}: {reason}"
                continue

            section_clips[entry.stem] = clip

        # A deliberately dropped section is omitted from the final video
        # (warn) instead of failing the whole assembly — the other sections
        # are still valid. Anything in `failures` above still blocks below:
        # an unexplained gap or a stale/corrupt clip is not the same thing
        # as a scene someone already decided to give up on.
        for stem in missing:
            unusable[stem] = (
                f"section {stem}: dropped after exhausting its repair budget"
            )

        # The master audio always carries every section, so a section cannot
        # simply be omitted (finish_manim refuses, and everything after it
        # would desync). Stand a narration-length title card in for each
        # unusable clip so the lesson always assembles, and say so loudly.
        # P2R_FALLBACK_CARDS=0 restores the strict block.
        if unusable:
            from .... import cfg as _cfg

            use_cards = (os.environ.get("P2R_FALLBACK_CARDS", "1") or "1").strip().lower() not in {"0", "false", "no", "off"}
            titles = {s.stem: s.title for s in getattr(script, "sections", [])}
            titles.update({e.stem: e.title for e in context.scene_plan if getattr(e, "title", "")})
            for stem, why in unusable.items():
                card = None
                if use_cards:
                    try:
                        card = finish_module.fallback_card(context.project_dir, stem, titles.get(stem, ""))
                    except Exception as exc:  # a card is best-effort; the block below still reports
                        _cfg.warn(f"section {stem}: fallback card failed: {exc}")
                if card is None:
                    failures.append(why)
                    continue
                section_clips[stem] = card
                _cfg.warn(f"{why} — FALLBACK title card used in the final video")
                self._record_fallback(context, stem, why)
            # keep scene-plan order
            section_clips = {e.stem: section_clips[e.stem] for e in context.scene_plan if e.stem in section_clips}

        if failures:
            message = (
                "Manim final assembly blocked. No partial final.mp4 "
                "will be produced.\n- "
                + "\n- ".join(failures)
            )

            # Remove a stale final so downstream QC cannot accidentally
            # validate yesterday's successful programme.
            stale_final = context.project_dir / "out" / "final.mp4"
            try:
                stale_final.unlink(missing_ok=True)
            except OSError:
                pass

            self._record_finish_failure(
                context,
                message,
            )
            return context

        burn = bool(
            self.config.get("burn", False)
        )

        # Optional Remotion overlay pass (animated captions + emoji +
        # branding). Off unless explicitly requested; resolved here so both
        # the config key (--overlay) and P2R_OVERLAY are honoured. The pass
        # itself never blocks delivery -- see remotion_overlay.apply_overlay.
        from ....remotion_overlay import resolve_mode as _resolve_overlay

        overlay = _resolve_overlay(self.config.get("overlay"))

        try:
            final = finish_module.finish_manim(
                context.project_dir,
                script,
                section_clips,
                burn=burn,
                overlay=overlay,
            )
        except Exception as exc:
            self._record_finish_failure(
                context,
                "Manim final assembly failed:\n"
                + repr(exc),
            )
            return context

        final = Path(final)

        if not final.exists() or final.stat().st_size < 1024:
            self._record_finish_failure(
                context,
                "Manim final assembly returned an invalid final.mp4.",
            )
            return context

        # Final container sanity check. Require both streams because the
        # programme is expected to contain narration/audio.
        try:
            streams = _ffprobe_stream_types(final)
        except Exception as exc:
            self._record_finish_failure(
                context,
                f"Final Manim video could not be inspected: {exc}",
            )
            return context

        missing_streams = {"video", "audio"} - streams
        if missing_streams:
            self._record_finish_failure(
                context,
                "Final Manim video is missing stream(s): "
                + ", ".join(sorted(missing_streams)),
            )
            return context

        srt = (
            context.project_dir
            / "out"
            / "captions.srt"
        )

        for entry in context.scene_plan:
            if entry.stem not in context.video_artifacts:
                context.video_artifacts[entry.stem] = VideoArtifact(
                    stem=entry.stem
                )

            context.video_artifacts[entry.stem].final_mp4 = final
            context.video_artifacts[entry.stem].captions_srt = (
                srt if srt.exists() else None
            )

        lineage.record_program(
            context,
            final_mp4=final,
            captions_srt=srt,
            chapters=(
                context.project_dir
                / "build"
                / "chapters.txt"
            ),
        )

        # Success clears stale failures but keeps the fallback-card warnings,
        # so the report still names every section that shipped as a card.
        cards = [
            r for r in context.check_results.get(self.name, [])
            if isinstance(r, dict) and r.get("finding_type") == "fallback_card"
        ]
        if cards:
            context.check_results[self.name] = cards
        else:
            context.check_results.pop(self.name, None)

        return context

    def _default_gate(self) -> bool:
        return True


def _ffprobe_stream_types(clip_path: Path) -> set[str]:
    """The set of stream codec_types (e.g. {"video", "audio"}) ffprobe
    reports for a container -- same subprocess-wrapping style as
    verifier_temporal's own ``_ffprobe_duration``."""

    import shutil as _shutil
    import subprocess

    if _shutil.which("ffprobe") is None:
        raise RuntimeError("ffprobe is not available on PATH.")

    result = subprocess.run(
        [
            "ffprobe",
            "-v", "error",
            "-show_entries", "stream=codec_type",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(clip_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )

    return {line.strip() for line in result.stdout.splitlines() if line.strip()}
