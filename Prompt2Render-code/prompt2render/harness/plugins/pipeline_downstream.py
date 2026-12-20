"""Harness adapters for the remaining pipeline stages.

This brings voice, align, timeline, encode, finish, and publish inside the
harness, allowing them to be tracked in context history, gated, and skipped
cleanly if an earlier stage failed.
"""
from __future__ import annotations

import sys
from pathlib import Path

from .. import lineage
from ..context import AudioArtifact, SceneContext, VideoArtifact
from ..plugin import Plugin
from ... import align, encode, finish, publish, timeline, voice
from ... import cfg


def _resolve_backend(config: dict, script) -> str:
    """TTS backend precedence: config > script.md front matter > env > default.

    Mirrors ``voice.settings()``. The front-matter layer (``tts_backend:``,
    stamped by ``new --lang hi-en``) is what lets the harness honour the
    backend a lecture was authored with instead of the environment default.
    """
    import os

    env_default = (os.environ.get("P2R_TTS_BACKEND", "") or "").strip() or "chatterbox"
    script_backend = (getattr(script, "meta", None) or {}).get("tts_backend")
    return config.get("backend") or script_backend or env_default


def _default_voice_for(backend: str) -> str:
    """Per-backend default voice when neither config nor env pins one."""
    import os

    b = str(backend).strip().lower()
    if b == "voicebox":
        return (os.environ.get("P2R_VOICEBOX_PROFILE", "") or "").strip() or "ProfLone"
    if b == "voicestudio":
        from ... import voicestudio_tts as _vs
        return _vs.default_profile()
    if b == "chatterbox":
        return "default"
    if b == "gemini":
        from ... import gemini_tts as _gm
        return _gm.default_voice()
    if b == "edge":
        # Leave unset: voice.build resolves the Edge voice from the narration
        # language (hi-en -> hi-IN-MadhurNeural).
        return ""
    return "bm_george"


class GeneratorVoicePlugin(Plugin):
    name = "generator_voice"

    def declare_dependencies(self) -> list[str]:
        return ["scene_plan", "animation_plan"]

    def declare_effects(self) -> list[str]:
        return ["audio_artifacts"]

    def run(self, context: SceneContext) -> SceneContext:
        script = context.prompt
        from ...project import parse_script
        s = parse_script(script)

        # We parse CLI options via environment or config for the harness wrapper
        backend = _resolve_backend(self.config, s)
        _voice_default = _default_voice_for(backend)
        opts = {
            "backend": backend,
            "voice": self.config.get("kokoro_voice", _voice_default),
            "speed": float(self.config.get("kokoro_speed", 1.0)),
            "lufs": float(self.config.get("lufs", cfg.LUFS)),
            "profile": self.config.get("profile", "tts"),
            "jobs": self.config.get("jobs", cfg.env_int("P2R_VOICE_JOBS", 1)),
            "pauses": {
                "sentence": cfg.env_int("P2R_PAUSE_SENTENCE_MS", cfg.PAUSE_SENTENCE_MS),
                "question": cfg.PAUSE_QUESTION_MS,
                "clause": cfg.PAUSE_CLAUSE_MS,
                "paragraph": cfg.env_int("P2R_PAUSE_PARAGRAPH_MS", cfg.PAUSE_PARAGRAPH_MS),
            },
        }
        
        try:
            voice.build(context.project_dir, s, opts)
        except SystemExit as exc:
            cfg.warn(f"voice generation failed: {exc}")
            raise
            
        for entry in context.scene_plan:
            base = context.project_dir / "build" / "voice" / entry.stem
            context.audio_artifacts[entry.stem] = AudioArtifact(
                stem=entry.stem,
                raw_wav=base / "raw.wav" if (base / "raw.wav").exists() else None,
                sentences_json=base / "sentences.json" if (base / "sentences.json").exists() else None,
                meta_json=base / "meta.json" if (base / "meta.json").exists() else None,
            )
        return context


class GeneratorAlignPlugin(Plugin):
    name = "generator_align"

    def declare_dependencies(self) -> list[str]:
        return ["audio_artifacts"]

    def declare_effects(self) -> list[str]:
        # planner_audio consumes this through align.load().
        return ["alignment_artifact"]

    def run(self, context: SceneContext) -> SceneContext:
        from ...project import parse_script
        s = parse_script(context.prompt)

        try:
            align.align(
                context.project_dir, s,
                asr_jobs=self.config.get("jobs", cfg.env_int("P2R_ASR_JOBS", 1)),
                # The estimate backend carries exact word-count cues over a
                # silent master: transcribing that silence yields no tokens,
                # so the ASR pass is pure cost with an identical result.
                use_asr=not _is_estimate_programme(context.project_dir, s),
            )
        except SystemExit as exc:
            cfg.warn(f"alignment failed: {exc}")
            raise

        return context


def _is_estimate_programme(project_dir: Path, script) -> bool:
    """Every section's voice cache came from the estimate backend.

    Data-driven (reads ``build/voice/<stem>/meta.json``), so no flag
    plumbing is needed between the voice and align plugins: a missing or
    non-estimate section falls back to the normal ASR path.
    """
    import json

    stems = [sec.stem for sec in script.sections]
    if not stems:
        return False
    for stem in stems:
        meta = project_dir / "build" / "voice" / stem / "meta.json"
        try:
            if json.loads(meta.read_text(encoding="utf-8")).get("backend") != "estimate":
                return False
        except (OSError, ValueError):
            return False
    return True


class GeneratorTimelinePlugin(Plugin):
    name = "generator_timeline"

    def declare_dependencies(self) -> list[str]:
        return ["render_artifacts", "audio_artifacts", "alignment_artifact"]

    def declare_effects(self) -> list[str]:
        return ["timeline_plan"]

    def run(self, context: SceneContext) -> SceneContext:
        from ...project import parse_script
        s = parse_script(context.prompt)
        
        try:
            timeline.build(context.project_dir, s)
        except SystemExit as exc:
            cfg.warn(f"timeline planning failed: {exc}")
            raise
            
        return context


class RendererEncodePlugin(Plugin):
    name = "renderer_encode"

    def declare_dependencies(self) -> list[str]:
        return ["timeline_plan"]

    def declare_effects(self) -> list[str]:
        return ["video_artifacts"]

    def run(self, context: SceneContext) -> SceneContext:
        configured_jobs = self.config.get("jobs")
        jobs = int(configured_jobs) if configured_jobs is not None else cfg.env_int("P2R_ENCODE_JOBS", cfg.default_encode_jobs())
        
        try:
            left = encode.encode(context.project_dir, limit=None, jobs=jobs)
            if left != 0:
                raise SystemExit("encode did not finish all clips")
        except SystemExit as exc:
            cfg.warn(f"encoding failed: {exc}")
            raise
            
        for entry in context.scene_plan:
            clip = context.project_dir / "build" / "clips" / f"{entry.stem}.mp4"
            if clip.exists():
                if entry.stem not in context.video_artifacts:
                    context.video_artifacts[entry.stem] = VideoArtifact(stem=entry.stem)
                context.video_artifacts[entry.stem].clip_mp4 = clip
                
        return context


class RendererFinishPlugin(Plugin):
    name = "renderer_finish"

    def declare_dependencies(self) -> list[str]:
        return ["video_artifacts"]

    def declare_effects(self) -> list[str]:
        return ["final_video"]

    def run(self, context: SceneContext) -> SceneContext:
        from ...project import parse_script
        s = parse_script(context.prompt)
        
        burn = bool(self.config.get("burn", False))
        
        try:
            finish.finish(context.project_dir, s, burn=burn)
        except SystemExit as exc:
            cfg.warn(f"finishing failed: {exc}")
            raise
            
        final = context.project_dir / "out" / "final.mp4"
        srt = context.project_dir / "out" / "captions.srt"
        for entry in context.scene_plan:
            if entry.stem not in context.video_artifacts:
                context.video_artifacts[entry.stem] = VideoArtifact(stem=entry.stem)
            context.video_artifacts[entry.stem].final_mp4 = final if final.exists() else None
            context.video_artifacts[entry.stem].captions_srt = srt if srt.exists() else None

        # Program-level artifact, stamped with the scene revisions it was
        # built from -- this is what makes a later scene repair invalidate
        # out/final.mp4 automatically instead of leaving a stale file
        # looking authoritative.
        lineage.record_program(
            context,
            final_mp4=final,
            captions_srt=srt,
            chapters=context.project_dir / "build" / "chapters.txt",
        )

        return context


class VerifierFinalQCPlugin(Plugin):
    name = "verifier_final_qc"

    def declare_dependencies(self) -> list[str]:
        return ["final_video"]

    def declare_effects(self) -> list[str]:
        return ["final_qc"]

    def run(self, context: SceneContext) -> SceneContext:
        from ...project import parse_script
        from ... import qc
        script = parse_script(context.prompt)
        strict = bool(self.config.get("strict", False))
        status = qc.check(context.project_dir, script, strict=strict)
        if status:
            context.check_results[self.name] = [{
                "status": "fail",
                "finding_type": "final_qc_failure",
                "detail": "final QC reported a non-shippable result; inspect out/qc.json",
            }]
        else:
            context.check_results[self.name] = [{
                "status": "pass",
                "detail": "final QC reported a shippable result",
            }]
            
        # Generate the final self_correction_report.json using the same writer
        # that early hard-gate failures use.
        from ..logging_ import write_self_correction_report
        write_self_correction_report(context, final_pass=(status == 0))
        return context

    def _default_gate(self) -> bool:
        return True


class GeneratorPublishPlugin(Plugin):
    name = "generator_publish"

    def declare_dependencies(self) -> list[str]:
        return ["final_qc"]

    def declare_effects(self) -> list[str]:
        return ["publish_packet"]

    def run(self, context: SceneContext) -> SceneContext:
        from ...project import parse_script
        s = parse_script(context.prompt)
        
        try:
            publish.build_packet(context.project_dir, s)
        except SystemExit as exc:
            cfg.warn(f"publishing failed: {exc}")
            raise
            
        return context
