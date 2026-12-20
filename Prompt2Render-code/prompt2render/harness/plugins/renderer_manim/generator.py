"""GeneratorManimPlugin -- LLM-driven Manim code generator.

Split out of the former monolithic renderer_manim/__init__.py.
"""

from __future__ import annotations

import ast
import hashlib
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from ... import hitl
from ...context import CodeArtifact, SceneContext
from ...finding import Category, Finding, Severity, next_finding_id
from ...plugin import Plugin
from ..verifier_execution import check_scene_artifact
from .renderer import _text_layout_lint, _text_typography_lint
from .... import manimver

from .ket_notation import MANIM_KET_PRELUDE
from .motion_compiler import (
    DEFAULT_MODEL,
    MANIM_BUILD_DIR,
    MAX_HARNESS_CHECK_RETRIES,
    REGION_SCOPE_LOCAL,
    REGION_SCOPE_REGIONAL,
    Region,
    _build_script,
    _compile_construct_method,
    _construction_required_ids,
    _ensure_llm_keys,
    _extract_json,
    _find_section,
    _inject_geometry_guard,
    _layout_contract,
    _load_timing,
    _normalize_manim19,
    _pattern_hints,
    _record_code_artifact,
    _record_failed_code_artifact,
    _remove_generated_scene,
    _repair_feedback,
    _scene_py_path,
    _splice_construct_method,
    _splice_region,
    _states_from_semantic_ir,
    _storyboard_states_for,
    _timings_for,
    _wrap_construction_lines,
    locate_region,
)


#: Sampling temperature for Manim source generation. The pipeline-wide default
#: (``P2R_LLM_TEMPERATURE``, usually unset) leaves the provider at ~1.0, which
#: is right for the planners that decide what a scene shows but wrong for
#: emitting 500 lines of API-exact Python -- it is what produces invented
#: kwargs and malformed literals. Only this call is pinned; planners keep
#: their variety.
#:
#: No seed is fixed here on purpose: generation is retried on failure, and a
#: frozen seed would make each retry reproduce the same broken module.
CODEGEN_TEMPERATURE = 0.2

#: Reasoning effort for Manim source generation, overriding the global
#: ``P2R_REASONING`` (``low``) for this one call. Writing a whole timed scene
#: is the heaviest reasoning task in the pipeline.
CODEGEN_REASONING = "medium"

#: Per-attempt timeout for Manim source generation, overriding the provider
#: default (300s). Unlike the advisory planner calls, this one has no safe
#: fallback (``require_complete=True``, no deterministic substitute for the
#: scene's code), so it can't be cut down to a few seconds -- but 300s is
#: still far more than a flash-tier model needs for a healthy response, and
#: a slow/degraded key retried in place against the full 300s (twice, with
#: backoff) before rotating away has been observed live 2026-09-03 costing
#: a single section's generation 700+ seconds. 120s is still 2-4x a normal
#: response's real wall-clock time.
CODEGEN_TIMEOUT_SECONDS = 120.0


def _codegen_temperature() -> float:
    raw = os.environ.get("P2R_CODEGEN_TEMPERATURE", "").strip()

    if not raw:
        return CODEGEN_TEMPERATURE

    try:
        return float(raw)
    except ValueError:
        return CODEGEN_TEMPERATURE


def _codegen_reasoning() -> str:
    return (
        os.environ.get("P2R_CODEGEN_REASONING", "").strip()
        or CODEGEN_REASONING
    )


def _codegen_timeout_seconds() -> float:
    raw = os.environ.get("P2R_CODEGEN_TIMEOUT_SECONDS", "").strip()

    if not raw:
        return CODEGEN_TIMEOUT_SECONDS

    try:
        return float(raw)
    except ValueError:
        return CODEGEN_TIMEOUT_SECONDS


def _first_parseable(candidates: list[str]) -> str:
    """Pick the first candidate that is valid Python, else the longest.

    Falling back to the longest rather than the first keeps the most
    complete text for the validator to report on, so the retry is told
    what is actually wrong instead of complaining about a fragment.
    """

    usable = [c.strip() for c in candidates if c and c.strip()]

    if not usable:
        return ""

    for candidate in usable:
        try:
            ast.parse(candidate)
        except SyntaxError:
            continue
        return candidate

    return max(usable, key=len)


class _PreWriteRejection(RuntimeError):
    """A generated module failed static validation before being written.

    Carries the rejected source and the validator's messages so the retry
    can show the model its own broken code instead of regenerating the
    section blind.
    """

    def __init__(self, stem: str, errors: list[str], source: str) -> None:
        super().__init__(
            f"section {stem}: rejected before write â€” {errors[0]}"
        )
        self.stem = stem
        self.errors = errors
        self.source = source


#: Shown to the model after its response was cut off at the token cap.
#: Retrying the identical prompt would just hit the same wall, so the retry
#: is told to aim smaller rather than to try again harder.
_TRUNCATION_FEEDBACK = (
    "YOUR PREVIOUS RESPONSE WAS CUT OFF BEFORE IT FINISHED.\n"
    "Return the COMPLETE module this time. Keep the same educational "
    "content and the same timings, but express it more compactly â€” build "
    "repeated shapes in a loop or a VGroup instead of naming each one, "
    "drop narrative comments â€” so the whole module fits in one response."
)


def _rejection_feedback(rejection: _PreWriteRejection) -> str:
    """Turn a pre-write rejection into repair instructions for the model."""

    return (
        "YOUR PREVIOUS MODULE WAS REJECTED BEFORE IT WAS EVEN SAVED.\n"
        "RETURN THE COMPLETE CORRECTED MODULE. NOT A PATCH. NO PROSE.\n\n"
        "ERRORS:\n"
        + "\n".join(f"- {err}" for err in rejection.errors)
        + "\n\nYOUR PREVIOUS ATTEMPT:\n```python\n"
        + rejection.source
        + "\n```\n\n"
        "Fix exactly these errors. Keep everything else â€” the same "
        "visuals, the same timings, the same educational content."
    )


def _extend_repair_context(
    context: SceneContext,
    stem: str,
    diagnostics: list[str],
) -> None:
    """Append post-write-check diagnostics to the scene's repair feedback.

    ``_generate_one`` reads ``context.repair_context[stem]`` when it builds the
    next prompt, so this is the channel that makes a retry informed rather than
    a repeat of the same request. Never raises: a context without
    ``repair_context`` (or a stubbed one in a test) must not turn a recoverable
    generation failure into a crash.
    """
    texts: list[str] = []
    for d in diagnostics:
        # `str(None)` is "None", which would put a literal "None" in front of
        # the model as if it were a diagnostic. Drop non-strings outright
        # rather than stringifying them.
        if d is None or not isinstance(d, str):
            continue
        text = d.strip()
        if text:
            texts.append(text)
    if not texts:
        return
    try:
        bucket = context.repair_context.setdefault(stem, [])
        if isinstance(bucket, list):
            bucket.extend(texts)
    except Exception:
        pass


def _draft_hitl_review(
    context: SceneContext,
    findings: list[dict[str, Any]],
) -> None:
    """Record a kept-but-flagged scene to ``hitl_review_needed.json``.

    A scene the gate keeps with residual layout findings is not a hard
    ``GateFailure``, so ``human_on_failure``'s draft never fires for it and the
    overlap would ship with nobody told which section to hand-fix. This is that
    worklist: ``review``/``adopt`` read it, and a rerun after the hand-fix
    regenerates only the touched section. Merged and ``needs_review``-status,
    so it is inert to ``feedback_hitl`` and never auto-triggers an LLM repair.
    Never raises.
    """
    try:
        hitl.merge_review_draft(
            getattr(context, "project_dir", None),
            findings,
        )
    except Exception:
        pass


def _report_timing_budget(
    stem: str,
    code: str,
    expected_seconds: float,
) -> None:
    """Warn when a generated scene's timing budget misses the section length.

    Reported, never fatal: ``visuals.normalise`` pads or truncates the rendered
    clip to the narration span, so a mismatched budget produces a frozen tail
    (under-run) or a cut-off ending (over-run) rather than a failed build --
    which is exactly why it went unnoticed. Saying it on the first pass gives
    the model a chance to fix its own pacing, and gives the operator a number
    to judge "is this scene actually animated?" by.

    Only fires on a *verifiable* total; a scene using computed waits is left
    alone rather than guessed at.
    """
    try:
        from .... import cfg
        from ....scenes import analyse_manim_timing

        audit = analyse_manim_timing(code, expected_seconds=expected_seconds)
        if not audit.get("verifiable"):
            return

        delta = audit.get("delta_seconds")
        if delta is None:
            return

        # 1.0s matches verifier_temporal's configured tolerance: inside it the
        # normalise pass is doing nothing perceptible.
        if abs(delta) <= 1.0:
            cfg.say(
                f"  section {stem}: timing budget "
                f"{audit['total_seconds']:.1f}s vs narration "
                f"{expected_seconds:.1f}s (ok)"
            )
            return

        direction = "short" if delta < 0 else "over"
        cfg.warn(
            f"section {stem}: timing budget is {abs(delta):.1f}s {direction} "
            f"-- sum(run_time)+sum(wait) = {audit['total_seconds']:.1f}s but "
            f"the narration runs {expected_seconds:.1f}s "
            f"({audit['play_count']} play, {audit['wait_count']} wait; "
            f"longest single hold {audit['longest_wait']:.1f}s). "
            + (
                "The clip will be padded with frozen frames -- add purposeful "
                "beats instead of leaving the picture still."
                if delta < 0
                else "The clip's ending will be cut off -- shorten run_times "
                "or waits."
            )
        )
    except Exception:
        pass


def _warn_geometry_guard_skipped(message: str) -> None:
    """Report a skipped geometry-guard injection without failing the build."""
    try:
        from .... import cfg
        cfg.warn(f"[geometry-guard] {message}")
    except Exception:
        pass


def _drop_scene(context: SceneContext, stem: str) -> None:
    """Mark a section as unusable so downstream stages skip it.

    A scene with no artifact is omitted from the final video rather than
    taking down every other section, so this must be the single way that
    decision is expressed -- it previously differed between the retry-budget
    and duplicate-source paths.
    """
    context.code_artifacts[stem] = CodeArtifact(
        stem=stem, path=None, accepted=False,
    )


class GeneratorManimPlugin(Plugin):
    """Generate Manim code for each validated scene.

    This is an alternative backend to generator_code.

    It is deliberately LLM-driven, but the LLM is constrained by:
    - the validated scene plan,
    - the storyboard/visual contract,
    - exact narration timing,
    - Manim CE compatibility rules (see manimver.py for the target version),
    - and repair feedback.

    Generated code is NOT automatically accepted.
    """

    name = "generator_manim"

    def __init__(self, config=None) -> None:
        super().__init__(config)

        # stem -> feedback about why that stem's last attempt was thrown
        # away, waiting to be shown to the model on the retry. Sections are
        # generated on separate threads but each stem is owned by exactly
        # one of them.
        self._retry_feedback: dict[str, str] = {}
        self._truncated_stems: dict[str, bool] = {}

    def declare_dependencies(self) -> list[str]:
        return [
            "scene_plan",
            "narration",
            # Documents the real data dependency now that the (opt-in)
            # motion-compiler path can consume animation_ir/semantic_ir.
            # Note: generator_manim is hot-swapped in for generator_code
            # AFTER DAG resolution (F13, unfixed -- Tier 2 Phase 8-9's job),
            # so this has no effect on today's actual ordering; it's
            # accurate documentation, not yet a functional guarantee.
            "animation_ir",
            "semantic_ir",
            "retrieval_context",
        ]

    def declare_effects(self) -> list[str]:
        return [
            "code_artifacts",
        ]

    def _get_llm_client(
        self,
    ):
        """Compatibility fallback for older llm implementations."""

        from .... import llm

        _ensure_llm_keys()

        keys = llm.keys()

        if not keys:
            raise RuntimeError(
                "No LLM API key configured for the active provider."
            )

        if hasattr(
            llm,
            "client",
        ):
            return (
                llm,
                llm.client(keys[0]),
                None,
            )

        try:
            if hasattr(
                llm,
                "model_chain",
            ):
                models = llm.model_chain(
                    "P2R_SCENE_MODEL",
                    DEFAULT_MODEL,
                )

                model = models[0]

            else:
                model = os.environ.get(
                    "P2R_SCENE_MODEL",
                    DEFAULT_MODEL,
                )

            if hasattr(
                llm,
                "complete",
            ):
                return (
                    llm,
                    None,
                    model,
                )

            from openai import OpenAI

            endpoint = (
                llm.active_provider().endpoint
                if hasattr(llm, "active_provider")
                else (
                    "https://generativelanguage."
                    "googleapis.com/v1beta/openai/"
                )
            )

            client = OpenAI(
                api_key=keys[0],
                base_url=endpoint,
                timeout=300.0,
                max_retries=2,
            )

            return (
                llm,
                client,
                model,
            )

        except ImportError as exc:
            raise RuntimeError(
                "Neither the project LLM client nor "
                "the OpenAI compatibility client is available."
            ) from exc

    def _objects_catalog_block(self) -> str:
        """The Semantic Object Registry catalog, formatted for this prompt.

        Shared with ``scenes.build_manim_prompt`` via
        ``objects.registry.manim_prompt_block`` so both Manim
        code-generation paths advertise the identical catalog. Never blocks
        generation if the registry import fails for any reason.
        """
        try:
            from ....objects.registry import manim_prompt_block

            return manim_prompt_block()
        except Exception:  # noqa: BLE001 - the registry is optional infrastructure
            return ""

    def _build_prompt(
        self,
        section,
        timing_table: str,
        duration: float,
        extra_feedback: str,
        sentences: list[dict[str, float]] | None = None,
    ) -> str:
        """Construct the deterministic Manim generation contract."""

        # Build exact per-sentence cue deltas so the LLM can emit precise
        # self.wait() values.  When necessary (i.e. when the narration has
        # >1 sentence) the animation for sentence N must start exactly at
        # sentences[N].start â€” the gap to the next cue is the source of
        # truth, not an estimated run_time.
        cue_block = ""
        if sentences and len(sentences) > 1:
            lines = []
            for idx, s in enumerate(sentences):
                st = float(s.get("start", 0))
                en = float(s.get("end", st + float(s.get("dur", 0))))
                dur = float(s.get("dur", en - st))
                nxt = float(sentences[idx + 1].get("start", en)) if idx + 1 < len(sentences) else duration
                gap = max(0.0, nxt - en)
                # Only emit a wait cue when the narration actually has a gap;
                # when sentences are back-to-back the gap is ~0 and no extra
                # wait is necessary. Emitting wait(0.0) crashes Manim
                # (ValueError: duration <=0), so suppress it.
                if idx + 1 < len(sentences):
                    if gap > 0.05:
                        lines.append(
                            f"  - After sentence {idx+1} ends at {en:.2f}s, wait {gap:.2f}s "
                            f"(until {nxt:.2f}s) before starting sentence {idx+2}'s animation."
                        )
                    else:
                        lines.append(
                            f"  - After sentence {idx+1} ends at {en:.2f}s, next sentence starts immediately at {nxt:.2f}s (gap â‰ˆ0, no wait needed)."
                        )
                # Highlight duration budget for this sentence's animation
                lines.append(
                    f"  - Sentence {idx+1} window: start {st:.2f}s, duration budget {dur:.2f}s "
                    f"(do not overrun {en:.2f}s)."
                )
            cue_block = "\n".join(lines)
        elif sentences and len(sentences) == 1:
            s = sentences[0]
            cue_block = (
                f"  - Single-sentence section: animation window is "
                f"{float(s.get('start',0)):.2f}s â†’ {float(s.get('end', duration)):.2f}s "
                f"(budget {float(s.get('dur', duration)):.2f}s)."
            )

        prompt = f"""
Write a Manim Community Edition {manimver.target_version()} script for this educational
video section.

TITLE:
{section.title}

VISUAL PLAN:
{section.anim}

{self._objects_catalog_block()}

NARRATION WITH EXACT TIMING:
{timing_table}

TOTAL DURATION:
{duration:.1f} seconds
"""
        if cue_block:
            prompt += f"""
EXACT CUE MAP (use these waits when they are necessary to keep sync):
{cue_block}
"""

        # NOT a raw f-string, deliberately: the LaTeX-escaping guidance below
        # writes `\\mathbb` so Python collapses it to the single backslash the
        # model must actually emit. A raw prefix would deliver `\\mathbb` and
        # teach the opposite of the intended convention (test_manim_prompt_
        # latex_guidance pins this). The SyntaxWarnings this file emits come
        # from other, non-semantic escapes and are harmless.
        prompt += f"""
REQUIREMENTS:

1. Use Manim Community Edition v{manimver.target_version()}.
   Use:
        from manim import *

   Do not use APIs introduced after v{manimver.target_version()}.

   IMPORTS (HARD â€” the pre-flight checker rejects anything else): only the
   following imports are permitted in your scene:
        from manim import *          (or: import manim)
        import math
        import numpy                (also: import numpy as np)
        import random, import itertools, import functools, import operator,
        import fractions, import decimal, import collections, import typing,
        import enum, import dataclasses, import string, import statistics
        from prompt2render.objects import build_object   (see SEMANTIC
        OBJECT CATALOG above)
   Never import os, sys, subprocess, pathlib, importlib, pickle, socket,
   time, datetime, or anything that touches the filesystem, processes, or
   network. If you think you need another module, rewrite the logic without
   it (manim and the safe set above cover all normal visualization needs).

2. Define exactly one class:
         Scene{section.stem}

    MANIM is the single primary renderer for 2D and 3D. Describe visual
    requirements clearly; the compiler/router decides Scene vs ThreeDScene,
    but as the author you MUST choose correctly: Scene for 2D, native
    ThreeDScene ONLY when depth, volumetric geometry, 3D trajectories,
    surfaces, spatial relationships, or camera movement (orbit, dolly, zoom,
    focus, viewpoint change) materially improve the explanation. Genuine
    ThreeDScene needs REAL native 3D -- Sphere, Surface, ParametricFunction,
    Line3D, Dot3D, ThreeDAxes, Cube/Cylinder/Cone/Torus, Arrow3D with real
    z-variation (never 2D at z=0) -- plus native camera
    (set_camera_orientation/move_camera/begin_ambient_camera_rotation). You
     may transition between 2D math (fixed-in-frame titles/equations) and
     genuine 3D when pedagogically useful. Keep 3D lightweight: bounded
     geometry/particles, low-cost surfaces (resolution<=24), no updater
     floods, deterministic motion.

     THREE D HYGIENE (CRITICAL in ThreeDScene): the tilted camera projects
     EVERYTHING not registered via self.add_fixed_in_frame_mobjects(...) onto
     the world plane -- titles, captions, labels, icons, panels and code
     blocks built with 2D mobjects must all be added fixed-in-frame, or they
     render skewed, drifting over/behind the 3D geometry and out of the
     caption band. Only the genuine 3D hero geometry lives in world space.
     Never connect a 2D line/arrow from a fixed-in-frame object to a 3D
     group using group.get_left()/get_right() -- those return UNPROJECTED
     3D coordinates, so the connector visibly misses the rendered
     silhouette; anchor 2D connectors to explicit screen-space points
     instead. Keep the camera flat (phi=0, theta=-90 deg) for every beat
     that has no depth claim, and close up 3D geometry (solid back panel,
     parts inside the frame) so it reads as an object, not floating wire
     fragments.

3. EXACT SYNCHRONIZATION (CRITICAL â€” when they are necessary):
   You MUST use the exact start times from the NARRATION table and CUE MAP above.
   - Do NOT start an animation before its corresponding narration sentence begins.
    - Between sentences, use `self.wait(gap)` where gap is the exact value from the CUE MAP.
      When sentences are back-to-back (gap â‰¤0.05), do NOT insert any self.wait at all â€” Manim
      rejects wait(0) with ValueError. Let the next animation start immediately, but still
      ensure the previous animation's run_time did not overrun its window. NEVER emit
      self.wait(0) or self.wait(0.0).
    - Set each `self.play(..., run_time=...)` so the animation fits inside its sentence's
      duration budget.  Prefer `run_time = min(budget*0.85, natural_duration)` and then
      `self.wait(remaining)` to fill to the exact cue (remaining must be >0).
    - For example, if sentence 2 starts at 4.50s and sentence 1 ends at 4.20s, insert
      `self.wait(0.30)` after sentence 1's animation before starting sentence 2's. If the gap
      is 0.00, insert no wait.
    - When `remaining` is large (> ~3s) after the primary reveal, do NOT spend it as one
      silent `self.wait(remaining)` â€” that reads as the video freezing. Chain 1-3 more small,
      purposeful animations that continue supporting the SAME sentence instead (see
      ANIMATION QUALITY below), and only `self.wait()` whatever small remainder is left after
      those.
   
   The total animation duration MUST equal:
        {duration:.1f} seconds
    - Budget check (do this arithmetic before writing code): sum every
      `run_time=` plus every `self.wait(...)`. That sum must equal the TOTAL
      DURATION above within 1s â€” no hidden extra time exists. `Flash`,
      `Indicate`, and `LaggedStart` all play INSIDE their enclosing
      `self.play(run_time=...)`; they never add time beyond it. If the sum is
      over, shorten run_times/waits first; if under, extend a wait.

4. LAYOUT (avoid overlap):
{_layout_contract()}
   - FILL THE FRAME (this is graded on the rendered picture):
     * The drawing must occupy the picture. Your content's bounding box should
       span at least 75% of the frame width and 60% of its height. A small
       diagram marooned in the middle of an empty frame reads as unfinished,
       and it is the single most common way a technically-correct scene still
       looks wrong.
     * No horizontal band of empty background may exceed 20% of the frame
       height between the title and the caption. If you have that much space
       left, scale the visual up or add a purposeful second element -- do not
       simply leave it blank.
     * Exactly ONE element must be the visual focus. Make it the largest,
       and let secondary labels/annotations be visibly smaller and quieter.
       A frame where everything is the same size has no focal point.
     * Use at least two different font sizes (a title/label level and a
       supporting level) so the eye has a hierarchy to follow. Never render
       every label at one size.
     * Prefer scaling a diagram up over adding whitespace around it. The safe
       area is generous: use it.
   - NO CAPTION BAND (producer requirement):
     * Do NOT create caption text objects at caption_y. No `caption = Text(...)`
       band, no sentence text across the bottom of the frame, no cross-fading
       sentence strip.
     * The narration is spoken by the voice track; it is not displayed. The
       producer supplies their own keyword captions separately, so a second set
       inside the picture is unwanted -- and with Devanagari narration it renders
       as Hindi subtitles burned into the video.
     * Express each sentence through the visuals alone. If a sentence needs a
       label, use a short label at normal font size beside the object it names --
       never a full sentence in the bottom band.
     * The bottom band stays empty. Rules below about keeping text out of the
       caption band still apply as geometry: nothing may extend below y=-2.55.
   - VISUAL STATE LIFECYCLE (HARD):
   - Treat each narration sentence as a visual state, not merely a new caption.
   - Before a new state's major visual appears, explicitly identify which prior
     mobjects remain conceptually necessary. Everything else MUST be faded out,
     transformed, or removed first.
   - Do not accumulate complete diagrams from earlier sentences. Normally keep
     ONE primary visual composition at a time.
   - If the next sentence changes the subject, clean up the previous composition
     BEFORE creating the new composition.
   - If the next sentence refines the same object, use Transform or
     ReplacementTransform instead of keeping both versions visible.
   - Prefer named visual groups such as `visual_group`, `annotation_group`, or
     `diagram_group`, so an obsolete composition can be removed with one
     `FadeOut(group)`.
   - Never assume that moving an old group to a corner makes it obsolete. If it
     is no longer part of the current idea, FadeOut it.
   - Before every new major visual beat, prefer:
       FadeOut(obsolete_group) before Create(new_group)
     or, for a genuinely related visual:
       ReplacementTransform(old_group, new_group)
   - A persistent title is allowed. The
     primary visual may persist when the new state genuinely builds on it.
     Unrelated previous diagrams MUST NOT persist.
   - Do not rely on the renderer to hide overlap. The generated scene itself
    - RUNTIME GEOMETRY GATE (HARD):
    - The scene is checked after every completed `self.play(...)` using actual
      Manim bounding boxes. Any stable text/text collision, any text crossing
      a shape border, and any shape entering the caption band (below y=-2.55)
      or the title band (above y=2.75) is a blocking error.
   - Do not create text first and hope later movement fixes it.
   - When changing visual states, clean obsolete text before creating new text.
   - Keep text within the declared safe frame and reserved title/caption bands.
   - A temporary overlap during Transform is acceptable only if it disappears
     when the animation completes.
     must explicitly manage object lifetime.


   - Title: `title.to_edge(UP, buff=0.35)`. Never place the title with an absolute
     `move_to(UP * <guess>)` â€” a guessed offset can collide with content below it
     depending on the actual rendered text height; `to_edge` cannot.
   - Title font_size: 40-48.
   - TITLE MATH (HARD): if the section title contains mathematics â€” LaTeX
     delimiters/commands (`$...$`, `\frac`, `\sigma`, ...), `^`/`_`
     scripts, unicode math glyphs (Ïƒ, Î£, âˆš, â€¦), or a formula fragment
     (`M/I = sigma/y = E/R`) â€” NEVER put it in a single `Text()`: raw `$`
     and backslash-commands render literally, and spelled-out Greek renders
     as a plain word. Split prose from math and arrange them:
     `VGroup(Text("The Complete Flexural Formula:", font_size=40),
     p2r_tex(r"M/I = \sigma/y = E/R", font_size=38)).arrange(RIGHT,
     buff=0.25).to_edge(UP, buff=0.35)`. Strip `$...$` delimiters (keep the
     inner math â€” MathTex takes raw LaTeX, a `$` crashes it) and convert
     spelled-out Greek names in formula context to symbols
     (`sigma`â†’`\sigma`). `p2r_tex` is pre-injected in every scene and falls
     back to Unicode Text if LaTeX is unavailable. If the group is wide,
     chain `.scale_to_fit_width(13.0)` after `to_edge`.
     - TEXT LIFECYCLE IS MANDATORY:
       * Every label/annotation/equation has an explicit visual lifetime.
      * Before a new auxiliary label appears, FadeOut or transform the old
        auxiliary label unless both are intentionally required by the visual plan.
      * Use ReplacementTransform/TransformMatchingTex for related equations
        rather than leaving the old equation visible underneath the new one.
      * Never use z_index as an overlap fix. Correct the geometry or lifecycle.
    - TEXT FITTING IS MANDATORY:
      * Fit long labels to their reserved region with
        scale_to_fit_width(...) or controlled font-size reduction.
      * Keep the title band and the main visual separate; nothing below y=-2.55.
      * For collections of labels use VGroup(...).arrange(...) before positioning.
      * Anchor annotations with next_to()/align_to() rather than unrelated
        guessed absolute coordinates.
    - OVERLAP BUDGET:
      * Normal state: title + primary visual + at most one
        auxiliary label/equation.
      * If more text is needed, sequence it and clean up obsolete text first.
      * Overlap is acceptable only during a Transform/ReplacementTransform
        transition and must not persist after that transition.
   - Never keep multiple floating labels/equations alive at independent absolute
     coordinates; if a new annotation is introduced, fade or transform the previous
     one out before the next beat or anchor it to `next_to(existing_mobject, ...)`.
   - Primary visual: centered or slightly above center, clear of the title band
     and the caption band.
   - Every OTHER text/label/equation introduced for a single narration beat
     (a side annotation, an equation, a call-out) must do ONE of:
       (a) be explicitly removed with `FadeOut` (or replaced via `Transform`)
           before or when the next beat's own annotations appear, OR
       (b) be positioned with `next_to(existing_mobject, DIRECTION, buff=...)`
       
       LABEL SEPARATION (HARD -- this is the most common defect in review):
         * A fixed buff is sized for the shape, not the text. A label wider than
           the gap lands on its own panel and on its neighbour. Measured across
           delivered lessons: "System RAM" overlapping "OS/files", "Virtual
           Memory" sitting on the Page Table's border, "Firmware (BIOS)" and
           "POST Passed" both drawn over the same central diamond.
         * Derive the offset from the label itself, not a constant:
               label.next_to(shape, UP, buff=label.height / 2 + 0.18)
           and for a label inside a panel, shrink the panel or shorten the text
           rather than letting the text cross the border.
         * Never place two labels closer than one text height apart. If two
           annotations would collide, combine them into one line, move one to the
           opposite side of the object, or drop the second -- a missing label is
           better than two illegible ones.
         * After positioning, leave at least 0.25 units of clear space between a
           label's bounding box and any other mobject it does not describe.
           relative to a persistent on-screen object â€” not an absolute
           `UP*k` / `DOWN*k` guess.
     Do not let more than one auxiliary label/equation sit simultaneously at
     independent absolute coordinates as the scene progresses â€” accumulating
     "floating" annotations that are never cleaned up is the most common cause
     of text overlapping other elements later in a scene.
   - Only the core recurring diagram (e.g. axes, nodes, a persistent graph) may
     legitimately stay on screen unmodified for the whole scene; everything else
     is transient and must be cleaned up per the rule above.
    - Build any legend or multi-part label as
      `VGroup(part1, part2, ...).arrange(RIGHT, buff=...)` (or `DOWN`) followed by
      ONE `.move_to(...)` on the group â€” never position each child of a group
      with its own separate absolute coordinate; `.arrange()` guarantees the
      children can't overlap each other by construction.
    - Center a frame/highlight on the CONTENT shape (e.g. `box.get_center()`),
      never on a group that also contains that shape's label: the group's
      center is pulled toward the label and the frame's stroke lands on the
      label text.
    - CONTAINMENT IS MANDATORY: a label placed inside a panel/box must fit
      ENTIRELY inside it with clear margin from all four borders â€” size the
      panel to the label (make nested boxes progressively LARGER, leaving a
      taller gap between each border than the label height), never park a
      label on top of a border stroke. Text touching or crossing any shape
      border is a blocking error.
    - BAND DISCIPLINE: no shape (box, stack, tape, arrow group, diagram) may
      extend below y=-2.55 (caption band) or above y=2.75 (title band). Keep
      tall diagrams inside the content zone; shrink or reposition them first.
    - A walker travelling with `MoveAlongPath` toward another object must stop
      SHORT of it (end the arc/line early, or add a final shift away) so the
      walker's badge/label never parks on top of the destination object or
      its text.

5. TEXT:
   - Break long sentences into multiple lines.
   - Scale text when necessary.
   - Never allow text to leave the 16:9 frame.
   - Prefer concise labels over paragraphs.
   - KEYWORDS, NOT SENTENCES (HARD): on-screen text is short labels
     (<= ~60 characters, <= 2 lines). The full narration is spoken audio and
     SRT subtitles, never pasted on screen (any single on-screen literal over
     120 characters fails verification).
    - One sentence per beat. If a sentence needs more than one line of label text,
      split it into a shorter narration beat or use a tighter label instead of a
      dense paragraph.
    - MATH NOTATION IN TEXT (HARD): on-screen Text() captions and labels must
      use proper Unicode math, never ASCII approximations or raw LaTeX.
      Write arrows as â†’ â† â‡’ (never ->, <-, =>), relations as â‰¤ â‰¥ â‰  (never
      <=, >=, !=), state names with subscripts (qâ‚€ qâ‚ qâ‚‚, never q0 q1 q2),
      Î´Ì‚ for delta-hat and Îµ for epsilon, â€¦ for prose ellipses. MathTex is
      for equations; plain Text() must still read correctly. Question numbers
      (Q1, Q2) and tape symbols ('...') keep their literal form.
   - Limit visible text to the current idea only; keep the title and at most
     one auxiliary label/equation alive at the same time.
   - Organize construct() with one comment block per narration sentence
     (e.g. `# SENTENCE 2`) so the structure is easy to review and regenerate.

REFERENCE PATTERN (imitate this structure â€” not the specific text/content):

    title = Text("...").to_edge(UP, buff=0.35)
    self.play(Write(title), run_time=1.0)

    # A transient annotation anchored to an existing object, not a guessed
    # absolute coordinate:
    note = Text("detail", font_size=20).next_to(some_node, RIGHT, buff=0.2)
    self.play(FadeIn(note), run_time=0.8)
    ...
    self.play(FadeOut(note), run_time=0.4)  # cleaned up before the next beat's annotations appear

    # A legend/group built with .arrange(), not per-child absolute coordinates:
    legend = VGroup(
        VGroup(Dot(color=BLUE), Text("Class 0", font_size=21)).arrange(RIGHT, buff=0.15),
        VGroup(Dot(color=RED), Text("Class 1", font_size=21)).arrange(RIGHT, buff=0.15),
    ).arrange(RIGHT, buff=0.5).move_to(DOWN * 1.9)  # stays above y=-2.55

6. MANIM API SAFETY:
   - Do not pass font_size or direction to Axes.get_x_label/get_y_label. Create Text labels and position them with next_to.
   - Use only real Manim class names: the dashed-line class is DashedLine (never DashLine), the highlight box is SurroundingRectangle (never SurroundingSubspace), glowing points are plain Dot (there is no GlowDot). Use only real kwargs: Text() has no 'alignment' â€” position with move_to/next_to/to_edge. If you call math.pi etc., write the explicit `import math` at the top (it is in the allowed list above).
   - Do not pass corner= to move_to. Use move_to(point) or align_to.
   - Code(code_string=..., language=..., formatter_style=..., add_line_numbers=True, paragraph_config={{"font_size": 24}}) is the correct call shape. Never pass code=, style=, theme=, insert_line_numbers=, or a bare font_size= â€” none of those exist on Code() anymore.
    - Do not pass row_height=, col_widths=, or include_background= to MobjectTable or Table. Scale the entire table using scale() or scale_to_fit_width() instead.
    - Do not pass stroke_dash_array= to Line, Circle, Arrow, or other Mobject constructors; it is not supported by Manim {manimver.target_version()}. Use stroke_width/color or create a dashed line with DashedLine.
    - Qubit ket notation (Dirac notation, e.g. |0>, |1>, |\psi>) MUST be rendered with the bundled helpers, never bare Text/MathTex. Use `p2r_tex(r"|0\rangle + |1\rangle")` for math and `p2r_text("state |0>")` for plain labels; both normalize `|x>` / `|xâŸ©` into a proper ket automatically. A bare `|0>` in Text reads as "greater than"; a raw `âŸ©` glyph in MathTex crashes LaTeX.
    - Animate instances, never classes: use `circle.animate.set_stroke(...)` only when `circle` is a constructed mobject variable. Never write `Circle.animate.set_stroke(...)`.
   - Do not pass include_background= to Text, MathTex, or Tex.
   - Do not pass max_width= to Text, MathTex, or Tex â€” it does not exist on
     any Mobject constructor and crashes with `TypeError: Mobject.__init__()
     got an unexpected keyword argument`. Build the object first, then chain
     `.scale_to_fit_width(...)` (or reduce font_size) as a separate call.
   - There is no `Axes.get_axes_labels`. The method is `get_axis_labels`
     (singular "axis"): `axes.get_axis_labels(x_label="t", y_label="v")`.
   - `Axes.get_riemann_rectangles(graph, x_range=, dx=, input_sample_type=,
     stroke_width=, stroke_color=, fill_opacity=, color=, show_signed_area=,
     bounded_graph=, blend=, width_scale_factor=)` â€” those are the ONLY
     keyword arguments. Never pass `fill_color=`, `area_opacity=`, or
     `sub_rects=`; they do not exist and crash with `TypeError`. Its `graph`
     argument must be produced with `axes.plot(...)` (so it is mapped through
     that axes' coordinate system) â€” never a bare `FunctionGraph(...)` or
     other unmapped `ParametricFunction`, which raises `ValueError: x=...
     not located in the range of the graph` because its points live in raw
     scene coordinates, not the axes' data coordinates.
   - MathTex/Tex LaTeX escaping: write the argument as a raw string, e.g.
     `MathTex(r"\\mathbb{{Z}}_{{23}} = \\{{0, 1, \\dots, 22\\}}")`. Inside that raw
     string, a literal LaTeX special character (`{{`, `}}`, `_`, `%`, `$`,
     `#`, `&`, `~`, `^`) needs exactly ONE backslash (`\\{{`, `\\}}`, `\\_`, ...)
     â€” never two. `\\\\{{` inside a raw string is LaTeX's own line-break
     command followed by a bare, unescaped brace, not an escaped brace â€”
     inside `align`/`align*` (or any environment where `\\\\` means newline)
     that breaks compilation outright (`latex error converting to dvi`).
     Never write `\\\\{{`, `\\\\}}`, `\\\\_`, `\\\\%`, `\\\\$`, `\\\\#`, `\\\\&`, `\\\\~`, or
     `\\\\^` inside a raw-string MathTex/Tex argument.
    - Never put raw Unicode math glyphs such as `âŸ¨`, `âŸ©`, `Î±`, `Î²`, `âˆš`, `Ã—`, `â‰¤`, or `â‰¥` inside `MathTex`/`Tex` strings; use ASCII LaTeX commands such as `\\langle`, `\\rangle`, `\\alpha`, `\\beta`, `\\sqrt{{}}`, `\\times`, `\\le`, and `\\ge` instead. Keep math superscripts outside `\\text{{}}`: use `180^\\circ\\text{{ rotation}}`, or use plain words such as `180 degrees` inside `\\text{{}}`.
    - Any plain-language string passed to Text() that itself contains a
      LaTeX-looking token (e.g. "\sin(x^2)") must be a raw string
      (`r"...\sin(x^2)..."`) â€” otherwise `\s` etc. is an invalid Python
      escape sequence.
    - EVERY string literal opens and closes on the SAME LINE. A `"` or `r"`
      string cannot continue onto the next line â€” that is a hard Python
      SyntaxError (`unterminated string literal`) and the whole module is
      thrown away. This bites hardest on multi-line LaTeX environments
      (`\\begin{{bmatrix}}`, `\\begin{{cases}}`, `\\begin{{align}}`). Write
      the environment on ONE line:
          `MathTex(r"x = \\begin{{bmatrix}} x_1 \\\\ x_2 \\end{{bmatrix}}")`
      or, if it is genuinely too long for one line, use a TRIPLE-quoted raw
      string (r followed by three double-quotes) â€” that is the only kind of
      literal allowed to span lines, and it must be closed by three more
      double-quotes. Never open `r"` and press enter.
    - MATHEMATICS NEVER GOES IN Text(). Text() is Pango prose: a `^` draws a
      literal caret, a `_` draws a literal underscore, and `â‰  â‰ˆ â‰¤ â‰¥ Ã— Ã· âˆš âˆ‘
      âˆ« âˆž` plus every Greek letter are drawn in the body font, upright and
      word-spaced, sitting next to real MathTex in the same frame. So:
        WRONG:  `Text("5^a mod 23")`, `Text("d_model")`, `Text("No (5 â‰  4)")`
        RIGHT:  `MathTex(r"5^a \\bmod 23")`, `MathTex(r"d_{{model}}")`,
                `MathTex(r"5 \\neq 4")`
      For a sentence with a symbol inside it, either use `Tex` and delimit
      the math (`Tex(r"The modulus $p$ is prime")`), or lay a Text and a
      MathTex side by side with
      `VGroup(Text("cost"), MathTex(r"\\le 4")).arrange(RIGHT, buff=0.15)`.
      Plain words, digits, `+ - = < >` and `->` are fine in Text().
    - NEVER PAD WITH SPACES. Two or more spaces in a row to line something up
      does not work â€” Text() is proportional, so the columns will not align.
      Use `VGroup(...).arrange(...)`, `next_to`, `align_to`, or a real
      `MathTex` matrix / `Table`. One space between words, always; no
      trailing space, and no space before punctuation.
    - Use UL/UR/DL/DR. Never use UP_LEFT/UP_RIGHT/DOWN_LEFT/DOWN_RIGHT.
   - Prefer Text(...).scale_to_fit_width(...) or a deterministic font_size reduction over a large fixed font_size â€” never assume a string fits just because a shorter one did.
   - Never call a method on a Mobject/VMobject/Axes unless it is a real,
     documented API (e.g. `move_to`, `align_to`, `next_to`, `shift`,
     `scale_to_fit_width`, `c2p`, `plot`). A plausible-sounding but invented
     name (e.g. `align_data_and_to`) raises `AttributeError` at render time â€”
     if unsure an API exists, use a simpler call you are certain of instead
     of guessing a name.

7. VECTOR SAFETY & SHAPES:
   - move_to() requires a coordinate vector.
   - put_start_and_end_on() requires coordinate vectors.
   - Never pass a scalar where a 3D coordinate is required.
   - SurroundingRectangle, BackgroundRectangle, and always_redraw require a Mobject (like a Text or Circle), NOT a coordinate array. Never pass number_to_point(), get_center(), or c2p() directly to them.

8. ANIMATION QUALITY (this is what separates a state-of-the-art explainer
   from a slideshow â€” treat it as a hard requirement, not decoration):
   - Build multi-part diagrams PROGRESSIVELY, never as one flat reveal.
     Instead of `Create(whole_group)` or `FadeIn(whole_group)`, stagger the
     pieces: `self.play(LaggedStart(*[Create(m) for m in group], lag_ratio=0.15), run_time=...)`.
     A diagram assembling itself piece by piece reads as intentional and
     alive; a whole diagram popping in at once reads as a slide.
   - Match the animation verb to what is actually happening, not just
     Create/FadeIn/Transform by default:
       * `Write` for text/equations being "spoken into existence".
       * `Create` for drawing a geometric shape/line/graph.
       * `GrowArrow` / `GrowFromCenter` for vectors, arrows, emphasis pops.
       * `Indicate`, `Circumscribe`, or `Flash` to draw the eye to
         whatever the CURRENT narration sentence is actually talking
         about â€” use these liberally as secondary beats, not just on
         first appearance.
       * `ReplacementTransform` or `TransformMatchingTex` when one
         equation morphs into a related one (e.g. simplifying, substituting
         a value) â€” never FadeOut the old one and FadeIn an unrelated new
         one when they are mathematically connected; a matching-transform
         visually shows the algebra happening.
   - Use `rate_func=` deliberately (e.g. `rate_func=smooth`,
     `rate_func=there_and_back` for a pulse/highlight) rather than leaving
     everything on Manim's raw default pacing â€” it is the difference between
     motion that feels considered and motion that feels mechanical.
   - Give every recurring concept (a class, a layer, a variable, a role) ONE
     fixed color used consistently for it everywhere it appears in this
     section â€” color should encode meaning, not be arbitrary decoration.
    - A long `run_time` window is an invitation to choreograph more, not to
      stretch one animation thin or sit on one `self.wait()`. If a beat's
      budget is generous, spend it on 2-4 small sequential animations
      (build â†’ emphasize a detail â†’ hold briefly) instead of a single slow
      `Create` or a single static freeze.
    - MINIMUM CHOREOGRAPHY (HARD): every narration sentence gets at least
      TWO `self.play()` beats (reveal/build + emphasize/focus â€” e.g. follow
      every construction with an `Indicate`, `Circumscribe`, or `Flash` on
      whatever the sentence is actually about). Never emit a single
      `self.wait()` longer than 3s â€” a frozen frame fails motion
      verification and blocks the build; split long spans into sequenced
      beats instead. Frozen waiting must stay well under half of the
      section's total duration.

9. Do not use:
   - undocumented keyword arguments
   - deprecated classes
   - unknown Manim APIs
   - .set_shadow(blur=...)
   - invented helper APIs

10. Preserve all numerical values and relationships from the visual plan.

11. Implement the storyboard progressively.
     Do not display unrelated major visual elements simultaneously.
     When a new sentence's visual builds on the previous, keep prior mobjects on screen
     and animate the delta â€” do not clear the scene between cues unless the brief
     explicitly demands it.
     This does NOT apply to text/labels: when a new step's text would occupy
     the same screen region as an earlier step's text, that earlier text is
     obsolete and MUST be explicitly FadeOut()'d, Uncreate()'d, or
     Transform()'d into the new text BEFORE the new text appears â€” never
     leave it on screen to be written over. "Keep prior mobjects" means
     persistent diagrams/labels that are still relevant, not stale text a
     new label is about to overlap.

12. The visual plan is authoritative.
     Do not reinterpret or replace its core visual claim.

13. TEXT READABILITY (graded on the rendered frame):
     Two simultaneously-visible text blocks must never share the same
     screen band â€” if a region is getting crowded, fade the old text out
     first or move the new text to open space, never shrink font size or
     change color as a substitute for actually clearing room. Prefer
     font_size 28-40 for primary labels/titles, 20-26 for secondary
     labels; below ~18 is unreadable at 1080p, much larger routinely
     clips the frame.

14. WORKED EXAMPLE â€” this is the shape, density and API discipline expected.
    Match its style; do not copy its content.

    from manim import *

    class SceneExample(Scene):
        def construct(self):
            title = Text("Linear Layers", font_size=38).to_edge(UP, buff=0.5)
            self.play(FadeIn(title, shift=DOWN * 0.3), run_time=0.8)

            # Matrix LaTeX on ONE line, single backslash escapes, raw string.
            weights = MathTex(
                r"W = \\begin{{bmatrix}} 2 & 0 \\\\ 1 & 1 \\end{{bmatrix}}",
                font_size=44,
            ).move_to(LEFT * 3.2)

            # Layout by relationship, never by guessed absolute coordinates.
            neurons = VGroup(*[Circle(radius=0.32, color=BLUE) for _ in range(3)])
            neurons.arrange(DOWN, buff=0.45).move_to(RIGHT * 2.6)

            # Progressive reveal â€” the diagram assembles, it does not pop in.
            self.play(Write(weights), run_time=1.2)
            self.play(
                LaggedStart(
                    *[GrowFromCenter(n) for n in neurons],
                    lag_ratio=0.2,
                ),
                run_time=1.4,
            )

            note = Text(
                "Each row scales one input.", font_size=24,
            ).next_to(weights, DOWN, buff=0.5)
            self.play(FadeIn(note), run_time=0.6)
            self.wait(1.2)

            # Prose and math side by side -- never "Text('bias b_1 shifts')",
            # which would draw a literal underscore in the body font.
            note_2 = VGroup(
                Text("The bias", font_size=24),
                MathTex(r"b_1", font_size=30),
                Text("shifts the result.", font_size=24),
            ).arrange(RIGHT, buff=0.18).move_to(note)

            # Swap in ONE play call (never a Transform between strings: the
            # glyph morph is unreadable), so the two never share the spot.
            self.play(FadeOut(note), FadeIn(note_2), run_time=0.8)
            self.wait(1.0)

            self.play(
                FadeOut(VGroup(title, weights, neurons, note_2)),
                run_time=0.7,
            )
            self.wait(0.3)

15. Output ONLY valid Python code.
    No Markdown fences.
    No explanation.
""".strip()

        if extra_feedback:
            prompt += (
                "\n\n"
                + extra_feedback
            )

        return prompt

    def _build_setup_prompt(
        self,
        section,
        states: list[dict[str, Any]],
        duration: float,
        extra_feedback: str,
    ) -> str:
        """Contract for the compiler-backed path.

        The LLM authors ONLY object construction/placement â€” one
        `_state_<name>(self)` method per storyboard state. Choreography
        (self.play/self.wait/run_time) is compiled deterministically
        afterward by `_compile_construct_method` from each state's fixed
        `motion` list; it is never authored by the LLM here, which removes
        the LLM as a source of choreography-driven overlap/timing bugs.
        """

        state_blocks = []

        for state_no, state in enumerate(states):
            name = state.get("name", "state")
            motion = state.get("motion") or []

            targets = sorted({
                op.get(key)
                for op in motion
                if isinstance(op, dict)
                for key in ("target", "into", "anchor")
                if op.get(key)
            })

            motion_desc = ", ".join(
                f"{op.get('op')}("
                + ", ".join(
                    f"{k}={op.get(k)}"
                    for k in ("target", "into", "anchor")
                    if op.get(k)
                )
                + ")"
                for op in motion
                if isinstance(op, dict)
            ) or "(none â€” this state only adjusts what is already visible)"

            required = [f"self.{t}" for t in targets]
            required.append(f"self.caption_{name}")

            structural_notes = [
                f"    MUST ALSO define `self.caption_{name}`: a short (<=8 word) "
                f"on-screen caption Text summarizing this state's teaching point, "
                f"positioned at the SAME fixed caption position used by every "
                f"other state's caption (e.g. `.move_to(DOWN * 3.15)`) â€” the "
                f"compiled choreography transforms it into/out of every other "
                f"state's caption automatically; do not position or size it "
                f"differently per state."
            ]

            if state_no == 0:
                required.append("self.title")
                structural_notes.append(
                    f"    MUST ALSO define `self.title`: the section title Text, "
                    f"positioned with `.to_edge(UP, buff=0.35)`. Only this first "
                    f"state may define it."
                )

            attrs = ", ".join(required)

            state_blocks.append(
                f"- _state_{name}(self):\n"
                f"    Visual: {state.get('visual', '')}\n"
                f"    Transition: {state.get('transition', '')}\n"
                f"    Motion for this state (compiled separately â€” context only, "
                f"do not implement it yourself): {motion_desc}\n"
                f"    MUST define these exact attributes so the compiled "
                f"choreography can reference them: {attrs}\n"
                + "\n".join(structural_notes)
            )

        states_block = "\n\n".join(state_blocks)

        # Not raw: see the note on the launch prompt above (LaTeX escapes are
        # written doubled so Python collapses them to the intended single
        # backslash in the delivered prompt text).
        prompt = f"""
Write the object-construction half of a Manim Community Edition
{manimver.target_version()} scene for this educational video section.

TITLE:
{section.title}

VISUAL PLAN:
{section.anim}

TOTAL DURATION:
{duration:.1f} seconds

You are authoring ONLY per-state setup methods, NOT the scene's
choreography. A separate deterministic compiler generates `construct(self)`
afterward from each state's fixed motion-op list, calling your methods in
order and animating the exact objects you define. Because of this:

- Do NOT define `construct(self)`.
- Do NOT call `self.play(`, `self.wait(`, or any other animation method
  anywhere in your code.
- Only CONSTRUCT and POSITION mobjects, assigning each one to a
  `self.<name>` attribute using `.move_to()` / `.to_edge()` / `.next_to()`
  / `.arrange()` etc. Positioning is required and expected; only
  *animating* is forbidden.

REQUIREMENTS:

1. Use Manim Community Edition v{manimver.target_version()}.
   Use:
        from manim import *

   Do not use APIs introduced after v{manimver.target_version()}.

   IMPORTS (HARD â€” the pre-flight checker rejects anything else): only the
   following imports are permitted in your scene:
        from manim import *          (or: import manim)
        import math
        import numpy                (also: import numpy as np)
        import random, import itertools, import functools, import operator,
        import fractions, import decimal, import collections, import typing,
        import enum, import dataclasses, import string, import statistics
        from prompt2render.objects import build_object   (see SEMANTIC
        OBJECT CATALOG below)
   Never import os, sys, subprocess, pathlib, importlib, pickle, socket,
   time, datetime, or anything that touches the filesystem, processes, or
   network. If you think you need another module, rewrite the logic without
   it (manim and the safe set above cover all normal visualization needs).

{self._objects_catalog_block()}

2. Define exactly one class:
         Scene{section.stem}

    MANIM is the single primary renderer for 2D and 3D. Describe visual
    requirements clearly; the compiler/router decides Scene vs ThreeDScene,
    but as the author you MUST choose correctly: Scene for 2D, native
    ThreeDScene ONLY when depth, volumetric geometry, 3D trajectories,
    surfaces, spatial relationships, or camera movement (orbit, dolly, zoom,
    focus, viewpoint change) materially improve the explanation. Genuine
    ThreeDScene needs REAL native 3D -- Sphere, Surface, ParametricFunction,
    Line3D, Dot3D, ThreeDAxes, Cube/Cylinder/Cone/Torus, Arrow3D with real
    z-variation (never 2D at z=0) -- plus native camera
    (set_camera_orientation/move_camera/begin_ambient_camera_rotation). You
     may transition between 2D math (fixed-in-frame titles/equations) and
     genuine 3D when pedagogically useful. Keep 3D lightweight: bounded
     geometry/particles, low-cost surfaces (resolution<=24), no updater
     floods, deterministic motion.

     THREE D HYGIENE (CRITICAL in ThreeDScene): the tilted camera projects
     EVERYTHING not registered via self.add_fixed_in_frame_mobjects(...) onto
     the world plane -- titles, captions, labels, icons, panels and code
     blocks built with 2D mobjects must all be added fixed-in-frame, or they
     render skewed, drifting over/behind the 3D geometry and out of the
     caption band. Only the genuine 3D hero geometry lives in world space.
     Never connect a 2D line/arrow from a fixed-in-frame object to a 3D
     group using group.get_left()/get_right() -- those return UNPROJECTED
     3D coordinates, so the connector visibly misses the rendered
     silhouette; anchor 2D connectors to explicit screen-space points
     instead. Keep the camera flat (phi=0, theta=-90 deg) for every beat
     that has no depth claim, and close up 3D geometry (solid back panel,
     parts inside the frame) so it reads as an object, not floating wire
     fragments.

3. Define exactly one method per state below, named exactly as given
   (`_state_<name>(self)`), in this order. Each method must define every
   `self.<name>` attribute listed for it â€” the compiled choreography
   references these attributes by name and will raise AttributeError at
   render time if any is missing.

STATES:

{states_block}

4. LAYOUT (avoid overlap):
   - Title: `self.title.to_edge(UP, buff=0.35)` in the first state only. Never
     place it with an absolute `move_to(UP * <guess>)` â€” a guessed offset can
     collide with content below it depending on the actual rendered text
     height; `to_edge` cannot.
   - Title font_size: 40-48.
   - TITLE MATH (HARD): if the section title contains mathematics â€” LaTeX
     delimiters/commands, `^`/`_` scripts, unicode math glyphs, or a formula
     fragment (`M/I = sigma/y = E/R`) â€” NEVER a single `Text()`: raw `$`
     and backslash-commands render literally. Build `self.title` as
     `VGroup(Text("<prose part>", font_size=40), p2r_tex(r"<math part>",
     font_size=38)).arrange(RIGHT, buff=0.25)`, stripping `$...$`
     delimiters (MathTex takes raw LaTeX) and converting spelled-out Greek
     in formula context to symbols. `p2r_tex` is pre-injected in every scene.
   - Every state's `self.caption_<name>` MUST use the exact same position
     (e.g. `.move_to(DOWN * 3.15)`) and font_size â€” the compiler Transforms
     the first one into every later one, so any difference in position/size
     between them will visibly jump. Do NOT write any Transform/FadeIn calls
     for captions yourself; the compiler does that for you from the
     `caption_<name>` attributes alone.
   - Keep a single core visual stable while adding one concept at a time.
   - Primary visual: centered or slightly above center, clear of the title
     band and the caption band.
   - At most one auxiliary text/equation/callout may be live at a time unless
     they are explicitly arranged as a VGroup. If the state contrasts
     irreversible vs reversible behavior, show the geometry of the contrast:
     broken/lost path versus identity/cancellation loop.
   - Every OTHER text/label/equation attribute a state defines must either
     be positioned with `next_to(existing_mobject, DIRECTION, buff=...)`
     relative to a persistent on-screen object, or reuse the fixed caption
     position â€” never an independent absolute `UP*k` / `DOWN*k` guess.
     Accumulating "floating" annotations at independent absolute
     coordinates is the most common cause of text overlapping other
     elements later in a scene. The compiled choreography will FadeOut/
     Transform objects per each state's motion, but only if you have not
     already placed them somewhere that collides with what comes next.
    - Build any legend or multi-part label as
      `VGroup(part1, part2, ...).arrange(RIGHT, buff=...)` (or `DOWN`)
      followed by ONE `.move_to(...)` on the group.
    - Center a frame/highlight on the CONTENT shape (e.g. `box.get_center()`),
      never on a group that also contains that shape's label: the group's
      center is pulled toward the label and the frame's stroke lands on the
      label text.
    - CONTAINMENT IS MANDATORY: a label placed inside a panel/box must fit
      ENTIRELY inside it with clear margin from all four borders â€” size the
      panel to the label (make nested boxes progressively LARGER, leaving a
      taller gap between each border than the label height), never park a
      label on top of a border stroke. Text touching or crossing any shape
      border is a blocking error.
    - BAND DISCIPLINE: no shape (box, stack, tape, arrow group, diagram) may
      extend below y=-2.55 (caption band) or above y=2.75 (title band). Keep
      tall diagrams inside the content zone; shrink or reposition them first.
    - A walker travelling with `MoveAlongPath` toward another object must stop
      SHORT of it (end the arc/line early, or add a final shift away) so the
      walker's badge/label never parks on top of the destination object or
      its text.

5. MANIM API SAFETY:
   - Do not pass font_size or direction to Axes.get_x_label/get_y_label. Create Text labels and position them with next_to.
   - Use only real Manim class names: the dashed-line class is DashedLine (never DashLine), the highlight box is SurroundingRectangle (never SurroundingSubspace), glowing points are plain Dot (there is no GlowDot). Use only real kwargs: Text() has no 'alignment' â€” position with move_to/next_to/to_edge. If you call math.pi etc., write the explicit `import math` at the top (it is in the allowed list above).
   - Do not pass corner= to move_to. Use move_to(point) or align_to.
   - Code(code_string=..., language=..., formatter_style=..., add_line_numbers=True, paragraph_config={{"font_size": 24}}) is the correct call shape. Never pass code=, style=, theme=, insert_line_numbers=, or a bare font_size= â€” none of those exist on Code() anymore.
   - Do not pass row_height=, col_widths=, or include_background= to MobjectTable or Table. Scale the entire table using scale() or scale_to_fit_width() instead.
   - Do not pass include_background= to Text, MathTex, or Tex.
   - Do not pass max_width= to Text, MathTex, or Tex â€” it does not exist on
     any Mobject constructor and crashes with `TypeError: Mobject.__init__()
     got an unexpected keyword argument`. Build the object first, then chain
     `.scale_to_fit_width(...)` (or reduce font_size) as a separate call.
   - There is no `Axes.get_axes_labels`. The method is `get_axis_labels`
     (singular "axis"): `axes.get_axis_labels(x_label="t", y_label="v")`.
   - `Axes.get_riemann_rectangles(graph, x_range=, dx=, input_sample_type=,
     stroke_width=, stroke_color=, fill_opacity=, color=, show_signed_area=,
     bounded_graph=, blend=, width_scale_factor=)` â€” those are the ONLY
     keyword arguments. Never pass `fill_color=`, `area_opacity=`, or
     `sub_rects=`; they do not exist and crash with `TypeError`. Its `graph`
     argument must be produced with `axes.plot(...)` (so it is mapped through
     that axes' coordinate system) â€” never a bare `FunctionGraph(...)` or
     other unmapped `ParametricFunction`, which raises `ValueError: x=...
     not located in the range of the graph` because its points live in raw
     scene coordinates, not the axes' data coordinates.
   - MathTex/Tex LaTeX escaping: write the argument as a raw string, e.g.
     `MathTex(r"\\mathbb{{Z}}_{{23}} = \\{{0, 1, \\dots, 22\\}}")`. Inside that raw
     string, a literal LaTeX special character (`{{`, `}}`, `_`, `%`, `$`,
     `#`, `&`, `~`, `^`) needs exactly ONE backslash (`\\{{`, `\\}}`, `\\_`, ...)
     â€” never two. `\\\\{{` inside a raw string is LaTeX's own line-break
     command followed by a bare, unescaped brace, not an escaped brace â€”
     inside `align`/`align*` (or any environment where `\\\\` means newline)
     that breaks compilation outright (`latex error converting to dvi`).
     Never write `\\\\{{`, `\\\\}}`, `\\\\_`, `\\\\%`, `\\\\$`, `\\\\#`, `\\\\&`, `\\\\~`, or
     `\\\\^` inside a raw-string MathTex/Tex argument.
   - Any plain-language string passed to Text() that itself contains a
     LaTeX-looking token (e.g. "\sin(x^2)") must be a raw string
     (`r"...\sin(x^2)..."`) â€” otherwise `\s` etc. is an invalid Python
     escape sequence.
   - EVERY string literal opens and closes on the SAME LINE. A `"` or `r"`
     string cannot continue onto the next line â€” that is a hard Python
     SyntaxError (`unterminated string literal`) and the whole module is
     thrown away. This bites hardest on multi-line LaTeX environments
     (`\\begin{{bmatrix}}`, `\\begin{{cases}}`, `\\begin{{align}}`). Write
     the environment on ONE line:
         `MathTex(r"x = \\begin{{bmatrix}} x_1 \\\\ x_2 \\end{{bmatrix}}")`
     or, if it is genuinely too long for one line, use a TRIPLE-quoted raw
     string (r followed by three double-quotes) â€” that is the only kind of
     literal allowed to span lines, and it must be closed by three more
     double-quotes. Never open `r"` and press enter.
   - MATHEMATICS NEVER GOES IN Text(). Text() is Pango prose: a `^` draws a
     literal caret, a `_` draws a literal underscore, and `â‰  â‰ˆ â‰¤ â‰¥ Ã— Ã· âˆš âˆ‘
     âˆ« âˆž` plus every Greek letter are drawn in the body font, upright and
     word-spaced, sitting next to real MathTex in the same frame. So:
       WRONG:  `Text("5^a mod 23")`, `Text("d_model")`, `Text("No (5 â‰  4)")`
       RIGHT:  `MathTex(r"5^a \\bmod 23")`, `MathTex(r"d_{{model}}")`,
               `MathTex(r"5 \\neq 4")`
     For a sentence with a symbol inside it, either use `Tex` and delimit
     the math (`Tex(r"The modulus $p$ is prime")`), or lay a Text and a
     MathTex side by side with
     `VGroup(Text("cost"), MathTex(r"\\le 4")).arrange(RIGHT, buff=0.15)`.
     Plain words, digits, `+ - = < >` and `->` are fine in Text().
   - NEVER PAD WITH SPACES. Two or more spaces in a row to line something up
     does not work â€” Text() is proportional, so the columns will not align.
     Use `VGroup(...).arrange(...)`, `next_to`, `align_to`, or a real
     `MathTex` matrix / `Table`. One space between words, always; no
     trailing space, and no space before punctuation.
   - Use UL/UR/DL/DR. Never use UP_LEFT/UP_RIGHT/DOWN_LEFT/DOWN_RIGHT.
   - Prefer Text(...).scale_to_fit_width(...) or a deterministic font_size reduction over a large fixed font_size â€” never assume a string fits just because a shorter one did.
   - Never call a method on a Mobject/VMobject/Axes unless it is a real,
     documented API (e.g. `move_to`, `align_to`, `next_to`, `shift`,
     `scale_to_fit_width`, `c2p`, `plot`). A plausible-sounding but invented
     name (e.g. `align_data_and_to`) raises `AttributeError` at render time â€”
     if unsure an API exists, use a simpler call you are certain of instead
     of guessing a name.

6. VECTOR SAFETY & SHAPES:
   - move_to() requires a coordinate vector.
   - put_start_and_end_on() requires coordinate vectors.
   - Never pass a scalar where a 3D coordinate is required.
   - SurroundingRectangle, BackgroundRectangle, and always_redraw require a Mobject (like a Text or Circle), NOT a coordinate array. Never pass number_to_point(), get_center(), or c2p() directly to them.

7. Do not use:
   - undocumented keyword arguments
   - deprecated classes
   - unknown Manim APIs
   - .set_shadow(blur=...)
   - invented helper APIs

8. Preserve all numerical values and relationships from the visual plan.

9. Output ONLY valid Python code.
   No Markdown fences.
   No explanation.
""".strip()

        if extra_feedback:
            prompt += (
                "\n\n"
                + extra_feedback
            )

        return prompt

    def _build_construction_prompt(
        self,
        section,
        states: list[dict[str, Any]],
        duration: float,
        extra_feedback: str,
    ) -> str:
        """Tier 2 Phase 6: construction-DSL variant of `_build_setup_prompt`.

        Same contract (one construction per state, `self.title` only in the
        first state, `self.caption_<name>` in every state) but the LLM
        emits schema-validated JSON (`harness.construction_ir`) instead of
        Python -- Manim's Python API becomes a compile target
        (`construction_ir.compile_construction`), not something the LLM
        writes directly.
        """

        from ...construction_ir import KNOWN_COLORS, OBJECT_REQUIRED_PROPS, OBJECT_REQUIRED_REFS

        state_blocks = []
        required_by_state = _construction_required_ids(states)

        for state_no, (state, (name, required_ids)) in enumerate(
            zip(states, required_by_state)
        ):
            state_blocks.append(
                f"- state {name!r}:\n"
                f"    Visual: {state.get('visual', '')}\n"
                f"    Transition: {state.get('transition', '')}\n"
                f"    Must define a node/repeat with exactly this id for "
                f"each of: {required_ids}"
                + (
                    " (title -- only this first state may define it)"
                    if state_no == 0
                    else ""
                )
            )

        states_block = "\n\n".join(state_blocks)
        kinds = sorted(set(OBJECT_REQUIRED_PROPS) | {"VGroup"})

        # Not raw: see the note on the launch prompt above.
        prompt = f"""
Describe the objects for this Manim Community Edition {manimver.target_version()} scene as
JSON -- do NOT write Python or Manim API calls yourself. A deterministic
compiler renders your JSON into the actual construction code.

TITLE:
{section.title}

VISUAL PLAN:
{section.anim}

TOTAL DURATION:
{duration:.1f} seconds

One id per object you define below (across all states) -- ids persist
across states, define each one exactly once, in whichever state first
needs it.

STATES (each needs the listed ids defined by SOME node or repeat):

{states_block}

Return ONLY valid JSON of this exact shape:
{{
  "repeats": [
    {{"id": "array", "count": 4, "kind": "Square",
      "props": {{"side_length": 0.9, "color": "BLUE"}},
      "arrange_direction": "RIGHT", "arrange_buff": 0.1,
      "position": {{"kind": "band", "band": "CENTER"}}}}
  ],
  "nodes": [
    {{"id": "title", "kind": "Text", "props": {{"content": "...", "font_size": 40}},
      "position": {{"kind": "band", "band": "TITLE"}}}},
    {{"id": "caption_introduce", "kind": "Text",
      "props": {{"content": "...", "font_size": 24}},
      "position": {{"kind": "band", "band": "CAPTION"}}}},
    {{"id": "pointer", "kind": "Arrow", "refs": {{"start_ref": "array", "end_ref": "title"}}}}
  ]
}}

RULES:
1. "kind" must be one of: {kinds}. Object kinds beyond this list (Axes,
   Code, Table, etc.) are not supported yet -- express the state's visual
   using only these.
2. Required props/refs per kind: {dict(OBJECT_REQUIRED_PROPS)}; ref-valued
   (point at another id): {dict(OBJECT_REQUIRED_REFS)}.
3. Optional props: "font_size" (number), "color" (one of {sorted(KNOWN_COLORS)}),
   "radius" (Circle), "side_length" (Square). Never any other prop key.
4. "position" is optional. "kind" must be "to_edge" (needs "direction" one
   of UP/DOWN/LEFT/RIGHT, optional "buff"), "next_to" (needs "direction"
   and "ref" -- an id already defined above), or "band" (needs "band" one
   of TITLE/CAPTION/CENTER -- there is no other way to place something at
   an absolute coordinate; never invent one).
5. "repeats" is for N structurally-identical instances (an array/list/
   sequence of elements) -- each repeat auto-creates a VGroup under its own
   "id"; other nodes reference that id directly, never the individual
   instances.
6. "VGroup" nodes need "children": a list of already-defined ids, and
   optionally "arrange_direction"/"arrange_buff".
7. ids must be short, stable Python identifiers, each defined exactly once,
   never referenced before they're defined (repeats first, then nodes in
   the order you list them).
8. Never include a duration/timestamp/numeric timing value anywhere.
9. Output ONLY the JSON object. No Markdown fences. No explanation.
""".strip()

        if extra_feedback:
            prompt += "\n\n" + extra_feedback

        return prompt

    def _generate_code(
        self,
        prompt: str,
        *,
        image_base64: str | None = None,
        role: str = "generator",
        context: Any = None,
        stem: str | None = None,
        max_tokens: int = 20000,
        label: str = "manim",
    ) -> str:
        """Generate code through the project's LLM abstraction.

        When ``image_base64`` is provided the preview image is sent alongside
        the text prompt (multimodal). The underlying ``llm.complete`` already
        supports this for verification; reuse it for generation so the model
        sees what the failure actually looks like, not just its description.

        ``role`` selects the model through ``model_routing`` (the repair role
        may use a different model than first-pass generation); when
        ``context``/``stem`` are given, provenance is recorded on
        ``context.generation_meta`` for the revision's ``generation.json``.
        """

        from .... import llm

        _ensure_llm_keys()

        try:
            from ...model_routing import effective_model_env

            model_env = effective_model_env(role)
        except Exception:
            model_env = "P2R_SCENE_MODEL"

        # Project memory (Phase C1): recurring past failures for THIS
        # project ride along so repairs stop rediscovering them. Empty for
        # fresh projects, leaving the prompt byte-identical.
        try:
            from ...experience import global_memory_block, project_memory_block

            memory = project_memory_block(
                getattr(context, "project_dir", None)
                if context is not None else None
            )
            shared = global_memory_block()
            if shared:
                memory = f"{memory}\n{shared}" if memory else shared
        except Exception:
            memory = ""
        if memory:
            prompt = f"{prompt}\n\n{memory}"

        if hasattr(
            llm,
            "complete",
        ):
            fallback_offset = len(
                getattr(llm, "fallback_records", lambda: [])()
            )

            code = llm.complete(
                prompt,
                max_tokens=max_tokens,
                model_env=model_env,
                default_model=os.environ.get(
                    model_env,
                    "",
                ).strip() or os.environ.get(
                    "P2R_SCENE_MODEL",
                    DEFAULT_MODEL,
                ),
                label=label,
                image_base64=image_base64,
                temperature=_codegen_temperature(),
                reasoning_effort=_codegen_reasoning(),
                require_complete=True,
                timeout_seconds=_codegen_timeout_seconds(),
            )

            try:
                if context is not None and stem:
                    site_default = (
                        os.environ.get(model_env, "").strip()
                        or os.environ.get("P2R_SCENE_MODEL", DEFAULT_MODEL)
                    )
                    primary = site_default
                    # Record the model the request actually resolved to: a
                    # pin that model_chain() ignored (wrong provider, stale
                    # id) must not appear in provenance as if it had run.
                    if hasattr(llm, "model_chain"):
                        try:
                            resolved = llm.model_chain(model_env, site_default)
                            if resolved:
                                primary = str(resolved[0])
                        except Exception:
                            pass
                    records = llm.fallback_records()[fallback_offset:]
                    meta = getattr(context, "generation_meta", None)

                    if not isinstance(meta, dict):
                        meta = {}
                        context.generation_meta = meta

                    meta[str(stem)] = {
                        "model_env": str(model_env),
                        "model_primary": str(primary),
                        "fallbacks": [dict(record) for record in records],
                    }
            except Exception:
                pass

            return str(code or "")

        _, client, model = (
            self._get_llm_client()
        )

        response = client.chat.completions.create(
            model=model,
            messages=[
                {
                    "role": "user",
                    "content": prompt,
                }
            ],
        )

        if not response.choices:
            return ""

        return str(
            response.choices[0].message.content
            or ""
        )

    def _clean_generated_code(
        self,
        code: str,
    ) -> str:
        """Remove fences and apply deterministic compatibility normalization."""

        code = (
            code
            or ""
        ).strip()

        # Strip Markdown code fences. The LLM is instructed to return only a
        # fenced code block, but sometimes wraps it in prose (e.g. "Here's
        # the scene:\n```python\n...\n```\nLet me know if..."), which the
        # old anchored ^...$ regex would reject outright -- leaving literal
        # ``` markers as the first line of code. Since the ket-notation
        # prelude always occupies lines 1-26, that first line lands on line
        # 27 of the assembled file, surfacing as an `ast.parse` SyntaxError
        # there on the pre-flight check. Search for a fenced block anywhere
        # in the response instead of requiring the whole string to be one.
        #
        # Taking the *first* fence pair is not safe either: a ``` appearing
        # inside the generated code (a Code() sample, a docstring) makes the
        # non-greedy match start from that inner fence and slice the module
        # in half, which lands mid-statement and produces exactly the same
        # line-27 SyntaxError. Prefer whichever candidate actually parses.
        candidates = [
            match.group(1)
            for match in re.finditer(
                r"```(?:python)?\s*\n(.*?)\n```",
                code,
                re.S,
            )
        ]

        # No well-formed fence pair (e.g. a truncated response missing its
        # closing fence) -- still strip stray markers at the edges.
        stripped = re.sub(r"^```(?:python)?\s*\n?", "", code)
        stripped = re.sub(r"\n?```\s*$", "", stripped)
        candidates.append(stripped)

        code = _first_parseable(candidates)

        code = _normalize_manim19(
            code
        ).strip()

        code = _inject_geometry_guard(
            code,
            # Surface a skipped injection instead of silently shipping an
            # unguarded scene: on this path the injected guard is the only
            # real overlap check (verifier_layout reads observer_visual's
            # ink-presence record, which carries no overlap kinds).
            warn=_warn_geometry_guard_skipped,
        ).strip()

        from ....scenes import (
            autofix_common_color_mistakes,
            autofix_common_identifier_mistakes,
            autofix_fadeout_group_members,
            autofix_growarrow_curved,
            autofix_replacement_transform_ghosts,
            autofix_side_length_kwarg,
            autofix_drop_align_kwarg,
            autofix_square_width_height,
            autofix_text_justify_spacing,
            autofix_vgroup_with_non_vmobjects,
        )

        code, color_fixes = autofix_common_color_mistakes(code)
        if color_fixes:
            from .... import cfg

            cfg.say(
                "manim: auto-fixed hallucinated color name(s): "
                + ", ".join(color_fixes)
            )

        code, identifier_fixes = autofix_common_identifier_mistakes(code)
        # GrowArrow on a CurvedArrow crashes on scale_tips every render.
        code, grow_fixes = autofix_growarrow_curved(code)
        identifier_fixes = list(identifier_fixes) + list(grow_fixes)
        if identifier_fixes:
            from .... import cfg

            cfg.say(
                "manim: auto-fixed hallucinated identifier(s): "
                + ", ".join(identifier_fixes)
            )

        # VGroup(...) holding a non-VMobject: `VGroup(ImageMobject(...),
        # label)` raises "Only values of type VMobject can be added as
        # submobjects of VGroup" mid-render, which costs a whole render
        # attempt (and then a regeneration) for what is provably a Group.
        code, vgroup_fixes = autofix_vgroup_with_non_vmobjects(code)
        if vgroup_fixes:
            from .... import cfg

            cfg.say(
                "manim: auto-fixed VGroup() with non-VMobject "
                "submobject(s): " + "; ".join(vgroup_fixes)
            )

        # Constructor kwargs the model invents. Measured on lesson 06:
        # Rectangle(side_length=0.25) crashed five separate renders with
        # "Mobject.__init__() got an unexpected keyword argument
        # 'side_length'". A rename is not worth a regeneration.
        code, kwarg_fixes = autofix_side_length_kwarg(code)
        # Square takes side_length; width/height crash it with a duplicate
        # argument. Measured in lesson 07 sections 01 and 06.
        code, square_fixes = autofix_square_width_height(code)
        code, justify_fixes = autofix_text_justify_spacing(code)
        # `align=` is not a Mobject kwarg; Text is centred by default.
        code, align_fixes = autofix_drop_align_kwarg(code)
        kwarg_fixes = (list(kwarg_fixes) + list(square_fixes)
                       + list(justify_fixes) + list(align_fixes))
        if kwarg_fixes:
            from .... import cfg

            cfg.say(
                "manim: auto-fixed invalid constructor kwarg(s): "
                + "; ".join(kwarg_fixes)
            )

        # ReplacementTransform only detaches its source from the scene, so a
        # source nested in a displayed group keeps rendering -- the stale
        # label prints under the new text for the rest of the scene. Measured
        # in lesson 04 section 07; the call shape is common across the course.
        # FadeOut hides a group member rather than removing it, so a later
        # Indicate on that group restores it and the label returns printed on
        # top of its own replacement. Measured in lesson 04 section 07, and
        # fixed there per scene.
        #
        # The general runtime guard is NOT yet proven -- see
        # replacement_ghost_guard()'s docstring -- so both the rename and the
        # subclass injection are gated together. Renaming the call without
        # injecting the subclass would be a NameError on every render.
        from .motion_compiler import replacement_ghost_guard

        if replacement_ghost_guard():
            code, fade_fixes = autofix_fadeout_group_members(code)
            if fade_fixes:
                from .... import cfg

                cfg.say(
                    "manim: routed FadeOut(s) through the group-detaching "
                    "subclass: " + ", ".join(fade_fixes)
                )

            code, ghost_fixes = autofix_replacement_transform_ghosts(code)
            if ghost_fixes:
                from .... import cfg

                cfg.say(
                    "manim: routed ReplacementTransform(s) through the "
                    "ghost-free subclass: " + ", ".join(ghost_fixes)
                )

        # Unicode mathematics glyphs inside Text()/Paragraph() literals: the
        # typography lint treats them as a blocking defect and the Pango body
        # font draws them wrong regardless, so spell them out before the
        # write instead of paying for a regeneration.
        from ....manim_compat import _text_math_glyph_fixes, _text_string_fixes

        code, glyph_fixes = _text_math_glyph_fixes(code)
        if glyph_fixes:
            from .... import cfg

            cfg.say(
                "manim: replaced mathematical symbol(s) in "
                f"{len(glyph_fixes)} text literal(s)"
            )

        # Word spacing inside Text()/Paragraph() literals: a no-break space
        # pasted in with a unit, whitespace left at the end of a centred
        # caption, a double space between words. Only `_text_string_fixes`
        # is used, never the whole `normalize_manim_source` -- its
        # `extract_python_module` step drops everything above the manim
        # import, which here would delete the ket prelude.
        code, spacing_fixes = _text_string_fixes(code)
        if spacing_fixes:
            from .... import cfg

            cfg.say(
                f"manim: normalized word spacing in {len(spacing_fixes)} "
                "text literal(s)"
            )

        # Code mobjects expose their line mobjects as `code_lines` on target
        # Manim; the model still writes the old `.code`, which raises
        # AttributeError while the scene executes -- so the render dies and the
        # repair loop regenerates the same mistake.  Focused fixer, not the
        # whole `normalize_manim_source`, for the same prelude reason as above.
        from ....manim_compat import _code_attr_fixes

        code, attr_fixes = _code_attr_fixes(code)
        if attr_fixes:
            from .... import cfg

            cfg.say(
                f"manim: repaired Code attribute(s) in {len(attr_fixes)} "
                "mobject(s): .code -> .code_lines"
            )

        return code

    def _try_construction_dsl(
        self,
        section,
        states: list[dict[str, Any]],
        duration: float,
        extra_feedback: str,
    ) -> str | None:
        """Tier 2 Phase 6: ask the LLM for construction-DSL JSON and compile
        it deterministically into setup_source Python.

        Returns ``None`` (never raises) on any parse/validation/compile
        failure -- the caller falls back to Phase 4's freehand
        `_build_setup_prompt`, matching the same graceful-degradation
        precedent as `_states_from_semantic_ir`/the motion compiler's own
        `_compile_construct_method` fallback. DSL failure never regresses
        below what Phase 4 already tolerates.
        """

        from .... import cfg
        from ...construction_ir import compile_construction_lines, validate_and_parse

        stem = section.stem
        prompt = self._build_construction_prompt(section, states, duration, extra_feedback)

        try:
            raw_response = self._generate_code(prompt)
            raw_dsl = _extract_json(raw_response)

            if raw_dsl is None:
                raise ValueError("LLM response was not valid JSON.")

            plan = validate_and_parse(raw_dsl)
            id_lines = compile_construction_lines(plan)

            return _wrap_construction_lines(section, states, id_lines)
        except Exception as exc:
            cfg.warn(
                f"section {stem}: construction DSL failed, falling back to "
                f"freehand setup-only prompt: {exc}"
            )
            return None

    # ------------------------------------------------------------------
    # Targeted repair: patch one region instead of regenerating the scene
    # ------------------------------------------------------------------
    #
    # See motion_compiler.py's locate_region/_splice_region docstrings for
    # the mechanics. This section only decides WHETHER a repair cycle is
    # eligible and builds/parses the small prompt; _try_targeted_repair is
    # the sole entry point, called first from _generate_one, and its
    # contract is strict: return True having already written a validated
    # file, or return False having changed nothing, so the caller falls
    # straight through to the existing full-regeneration path unmodified.

    _REGION_BEGIN_MARKER = "--- BEGIN REPLACEMENT ---"
    _REGION_END_MARKER = "--- END REPLACEMENT ---"

    def _build_region_repair_prompt(
        self,
        section,
        contract: dict[str, Any],
        region: "Region",
        region_source: str,
    ) -> str:
        from ...evidence import contract_prompt_text

        contract_text = contract_prompt_text(contract)

        return f"""
You are repairing ONE small part of an existing, mostly-correct Manim
Community Edition {manimver.target_version()} scene. Everything outside the
marked region below already passed verification -- change nothing except
what is inside the markers. Do not redesign, rename, or reflow anything
around it.

{contract_text}

THE EXACT CODE TO REPLACE (lines {region.start_line}-{region.end_line} of
scene_{section.stem}.py):

{self._REGION_BEGIN_MARKER}
{region_source}
{self._REGION_END_MARKER}

Return ONLY the corrected replacement for what was between the markers,
between the SAME two marker lines below, written flush-left starting at
column 0 -- it will be re-indented automatically to match its original
position, so do not add your own leading indentation. Do not return the
rest of the file. Do not return Markdown fences. Do not return an
explanation before or after the markers.

{self._REGION_BEGIN_MARKER}
<your corrected replacement code goes here>
{self._REGION_END_MARKER}
""".strip()

    def _extract_region_replacement(self, response: str) -> str | None:
        """Pull the model's proposed replacement out of its response.

        Verified against a real completion (2026-09-02 live test): even
        with the delimiters spelled out explicitly in the prompt and
        echoed as a template immediately before the expected answer, the
        model returned the bare corrected code with no delimiters at all
        -- a small, obvious code-fix response apparently reads to it as
        "just answer", dropping the wrapping. Delimiters are still tried
        first (unambiguous when present), but their absence is not
        treated as a hard failure the way it was in the first version of
        this method -- the response is very likely still the answer, just
        unwrapped.

        This is safe to be liberal about: whatever comes out of this
        function still has to survive ``_splice_region`` producing valid
        Python and then ``validate_manim_source`` (see
        ``_try_targeted_repair``) before it is ever written to disk. A
        response that turns out to be prose instead of code fails that
        gate and falls back to full regeneration, same as any other
        rejected candidate -- it does not fail *more* than the strict
        delimiter-only version did, it just gives a good bare answer a
        chance it previously didn't get.
        """

        start = response.find(self._REGION_BEGIN_MARKER)
        end = response.find(self._REGION_END_MARKER)

        if start != -1 and end != -1 and end > start:
            body = response[start + len(self._REGION_BEGIN_MARKER):end]
            body = body.strip("\n")

            return body if body.strip() else None

        # No delimiters: strip stray Markdown fences the same way
        # _clean_generated_code does for a full module, then use
        # whatever's left as-is.
        body = response.strip()

        if not body:
            return None

        body = re.sub(r"^```(?:python)?\s*\n?", "", body)
        body = re.sub(r"\n?```\s*$", "", body)
        body = body.strip("\n")

        return body if body.strip() else None

    def _try_targeted_repair(
        self,
        context: SceneContext,
        section,
    ) -> bool:
        """Attempt a small, region-scoped patch instead of full
        regeneration. Never raises.

        Returns ``True`` having already written a validated file at
        ``_scene_py_path`` on success. Any failure at any step -- no
        contract available (this is not a repair cycle, or the finding was
        SCENE-scoped), an ambiguous or unlocatable target, the model
        ignoring the delimiters, or the spliced result failing static
        validation -- returns ``False`` and changes nothing, so the
        caller's existing full-regeneration path runs exactly as before.
        """

        from .... import cfg

        stem = str(section.stem)

        # Consumed once: a stale contract must never leak into an
        # unrelated later call for the same stem.
        contract = context.repair_change_contract.pop(stem, None)

        if not isinstance(contract, dict):
            return False

        scope = contract.get("repair_scope")

        if scope not in (REGION_SCOPE_LOCAL, REGION_SCOPE_REGIONAL):
            return False

        targets = contract.get("targets") or []

        if len(targets) != 1:
            # 0 targets: nothing to locate. >1: findings disagree on where
            # the defect is -- not safely scopable to one small region.
            return False

        match = re.search(r"line\s+(\d+)\s*$", str(targets[0]))

        if not match:
            return False

        line = int(match.group(1))

        canonical_path = (
            Path(context.project_dir) / MANIM_BUILD_DIR / f"scene_{stem}.py"
        )

        try:
            canonical_source = canonical_path.read_text(encoding="utf-8")
        except OSError:
            return False

        region = locate_region(canonical_source, line, scope)

        if region is None:
            return False

        region_source = "\n".join(
            canonical_source.splitlines()[
                region.start_line - 1: region.end_line
            ]
        )

        prompt = self._build_region_repair_prompt(
            section, contract, region, region_source,
        )

        try:
            response = self._generate_code(
                prompt,
                role="repair",
                context=context,
                stem=stem,
                max_tokens=2000,
                label="manim-region-repair",
            )
        except Exception as exc:
            cfg.warn(
                f"section {stem}: targeted repair LLM call failed, "
                f"falling back to full regeneration: {exc}"
            )
            return False

        replacement = self._extract_region_replacement(response or "")

        if replacement is None:
            cfg.warn(
                f"section {stem}: targeted repair response missing "
                "delimiters, falling back to full regeneration"
            )
            return False

        try:
            spliced = _splice_region(canonical_source, region, replacement)
        except Exception as exc:
            cfg.warn(
                f"section {stem}: targeted repair splice failed "
                f"({exc}), falling back to full regeneration"
            )
            return False

        from ....scenes import validate_manim_source

        errors = validate_manim_source(spliced)

        if errors:
            cfg.warn(
                f"section {stem}: targeted repair result rejected by "
                f"static validation ({errors[0][:100]}), falling back "
                "to full regeneration"
            )
            return False

        py_file = _scene_py_path(context, stem)
        py_file.write_text(spliced, encoding="utf-8")

        _record_code_artifact(context, stem, py_file, accepted=False)

        cfg.say(
            f"section {stem}: targeted repair -- spliced {region.kind} "
            f"region lines {region.start_line}-{region.end_line} "
            f"({scope.lower()} scope); the rest of the scene is "
            "untouched"
        )

        return True

    def _generate_one(
        self,
        context: SceneContext,
        section,
    ) -> None:
        """Generate exactly one Manim scene."""

        from .... import cfg

        stem = section.stem

        if self._try_targeted_repair(context, section):
            return

        outdir = (
            context.project_dir
            / MANIM_BUILD_DIR
        )

        outdir.mkdir(
            parents=True,
            exist_ok=True,
        )

        # Candidate-aware: while a repair candidate for this stem is open the
        # accepted file must stay untouched. _scene_py_path handles this.
        py_file = _scene_py_path(context, stem)

        duration, timing_table, sentences = (
            _load_timing(
                context,
                stem,
            )
        )

        extra_feedback = (
            _repair_feedback(
                context,
                stem,
            )
        )

        # Why this stem's previous attempt was thrown away is the most
        # specific thing we know, so it outranks the generic repair
        # context. Consumed once: the next attempt gets a clean slate.
        hint = self._retry_feedback.pop(stem, "")

        if hint:
            extra_feedback = (
                f"{extra_feedback}\n\n{hint}"
                if extra_feedback
                else hint
            )

        # Tier 2 Phase 7: retrieved patterns come first, repair feedback (a
        # specific, already-diagnosed problem) stays the most prominent
        # thing at the end -- combined into the one `extra_feedback` string
        # every prompt builder already appends verbatim, so none of them
        # need a new parameter for this.
        pattern_hints = _pattern_hints(context, stem)

        if pattern_hints:
            extra_feedback = (
                f"{pattern_hints}\n\n{extra_feedback}"
                if extra_feedback
                else pattern_hints
            )

        # Fetched real-world assets (freefetch): when the producer ran
        # fetch-assets, the manifest keys below are the ONLY external
        # images the scene may reference, via build_object("Icon"/
        # "WorldPhoto"/"KenBurnsPhoto"/"StockVideoMotion"). StockVideo keys
        # are NOT mobjects
        # (timeline passthrough via `stock: <key>` in the brief).
        try:
            from ....freefetch import prompt_block as _assets_block

            assets_block = _assets_block(
                getattr(context, "project_dir", None) or "", stem)
        except Exception:
            assets_block = ""
        if assets_block:
            extra_feedback = (
                f"{extra_feedback}\n\n{assets_block}"
                if extra_feedback
                else assets_block
            )

        # Photoreal Blender stills assigned to THIS section by the blender
        # stage (or its keyword audit). Same contract as the freefetch block
        # above: without these exact build_object("BlenderPhoto", key=...)
        # lines the model has no idea a rendered still of the named object
        # exists, so it redraws the object with primitive shapes.
        try:
            from ....blender_kit import prompting as _blender_prompting

            blender_block = _blender_prompting.prompt_block(
                getattr(context, "project_dir", None) or "", stem)
        except Exception:
            blender_block = ""
        if blender_block:
            extra_feedback = (
                f"{extra_feedback}\n\n{blender_block}"
                if extra_feedback
                else blender_block
            )

        brief_block = _producer_brief_block(context)
        if brief_block:
            extra_feedback = (
                f"{brief_block}\n\n{extra_feedback}"
                if extra_feedback
                else brief_block
            )

        use_compiler = bool(
            self.config.get(
                "use_motion_compiler",
                False,
            )
        )
        use_dsl = use_compiler and bool(
            self.config.get(
                "use_construction_dsl",
                False,
            )
        )

        states: list[dict[str, Any]] = []
        dsl_code: str | None = None

        if use_compiler:
            states = (
                _states_from_semantic_ir(context, stem)
                or _storyboard_states_for(context, stem, index=section.index)
                or []
            )

            if use_dsl:
                dsl_code = self._try_construction_dsl(
                    section, states, duration, extra_feedback
                )

        if dsl_code is not None:
            prompt = None
        elif use_compiler:
            prompt = self._build_setup_prompt(
                section,
                states,
                duration,
                extra_feedback,
            )
        else:
            prompt = self._build_prompt(
                section,
                timing_table,
                duration,
                extra_feedback,
                sentences,
            )

        # The layout kit leads the prompt and closes it. Inside the brief
        # block, after pages of generic layout rules, about half the scenes
        # ignored it and drew their own full-frame layout.
        kit = _split_kit_block(context)
        if prompt and kit:
            prompt = (
                kit + "\n\n" + prompt + "\n\nFINAL CHECK: the scene MUST "
                "create `panel = CodePanel(...)` with the brief's code, keep it "
                "on screen, call panel.highlight(...) with each statement's "
                "animation, and keep every other object in the right half."
            )

        # Preview-aware regeneration: when this stem is under repair and a
        # preview exists, send it alongside the text prompt so the model sees
        # what the failure actually looks like (spec section 10).
        preview_b64: str | None = None
        try:
            if stem in (getattr(context, "repair_context", {}) or {}):
                from ...preview import preview_path_for, canonical_preview_path
                # Prefer candidate preview if open, otherwise canonical
                try:
                    pp = preview_path_for(context, stem)
                except Exception:
                    pp = canonical_preview_path(getattr(context, "project_dir", None), stem)
                if pp.exists() and pp.stat().st_size > 1024:
                    import base64 as _b64
                    preview_b64 = _b64.b64encode(pp.read_bytes()).decode("ascii")
        except Exception:
            preview_b64 = None

        try:
            if dsl_code is not None:
                code = dsl_code
            elif prompt is not None:
                code = self._generate_code(
                    prompt,
                    image_base64=preview_b64,
                    role=(
                        "repair"
                        if stem in (getattr(context, "repair_context", {}) or {})
                        else "generator"
                    ),
                    context=context,
                    stem=stem,
                    # A truncated first pass would just truncate again at the
                    # same cap, so the retry gets more headroom.
                    # High reasoning effort is the producer's requirement for
                    # scene quality, and thinking shares this budget with the
                    # scene. At 20000 the first pass regularly truncated and the
                    # retry then succeeded at 32000 -- one wasted attempt per
                    # scene, every scene. Give the first attempt the headroom it
                    # actually needs; a truncated scene is a quality loss, not a
                    # saving.
                    max_tokens=32000,
                )
            else:
                code = ""

            code = self._clean_generated_code(
                code
            )

            # Prepend the ket-notation runtime helper so generated scenes render
            # qubit states (|0>, |1>, |\psi>) correctly at render time.
            code = MANIM_KET_PRELUDE + "\n" + code

            if not code:
                raise RuntimeError(
                    "LLM returned empty Manim code."
                )

            if use_compiler:
                try:
                    timings = _timings_for(context, stem, states, sentences, duration)
                    construct_src = _compile_construct_method(
                        states,
                        timings,
                        setup_source=code,
                    )
                    code = _splice_construct_method(code, construct_src)
                except (SyntaxError, ValueError) as exc:
                    cfg.warn(
                        f"section {stem}: motion compiler failed, falling "
                        f"back to setup-only code: {exc}"
                    )

            # ----------------------------------------------------------
            # Nothing unparseable is allowed to touch the disk.
            #
            # verifier_execution runs the very same validator later, but
            # by then the broken file already exists, and a scene whose
            # retries all fail leaves it there for renderer_manim to trip
            # over. Running the gate here means a failed section ends
            # with no artifact at all, which is what the downstream
            # stages already expect.
            # ----------------------------------------------------------
            from ....scenes import validate_manim_source

            code = _ensure_registry_imports(code)
            static_errors = validate_manim_source(code)

            if static_errors:
                raise _PreWriteRejection(stem, static_errors, code)

            # Deterministic timing audit (no LLM, no render). The prompt states
            # as a hard requirement that sum(run_time) + sum(wait) equals the
            # section duration; nothing checked it, so a scene could be the
            # right *total* length while its beats landed anywhere. This is
            # reported rather than rejected: a non-literal wait is legitimate
            # and common, and `visuals.normalise` pads/truncates the clip to
            # the narration span downstream. Surfacing it on the FIRST pass is
            # what lets the model correct its own pacing without a repair
            # cycle (and without spending another generation).
            _report_timing_budget(stem, code, duration)

            py_file.write_text(
                code,
                encoding="utf-8",
            )

            # IMPORTANT:
            # Generated != accepted.
            _record_code_artifact(
                context,
                stem,
                py_file,
                accepted=False,
            )

            cfg.say(
                f"section {stem}: "
                "Manim code generated"
            )

        except Exception as exc:
            cfg.warn(
                f"Manim generation failed for "
                f"{stem}: {exc}"
            )

            from .... import llm

            if isinstance(exc, _PreWriteRejection):
                self._retry_feedback[stem] = _rejection_feedback(exc)
            elif isinstance(exc, llm.TruncatedCompletion):
                self._retry_feedback[stem] = _TRUNCATION_FEEDBACK
                self._truncated_stems[stem] = True

            _record_failed_code_artifact(
                context,
                stem,
            )

            # A spent provider is not this scene's defect. Swallowing it here
            # left no artifact, which verifier_execution then reported as
            # "generated scene artifact is missing" and the repair loop
            # "repaired" by calling the same spent provider -- the whole
            # budget gone in seconds, and the build failing only after
            # rendering and verifying everything else. Stop the stage now.
            if llm.is_provider_outage(exc):
                raise

    def _text_layout_findings(self, stem: str, path: Path | None) -> list[dict[str, Any]]:
        """Static pre-render smells for the recurring "obsolete text left on
        screen, overlapping new text" bug class.

        ``renderer_manim/renderer.py::_text_layout_lint`` implements these
        checks (multiple ``caption``/``caption_N`` variables in one scene;
        over-long on-screen literals; tiny font sizes; a suspiciously high
        Text/Paragraph count). Multiple simultaneous caption variables and
        over-long literals are close to guaranteed real overlaps (confirmed
        against production: ``verifier_layout`` findings for exactly this
        shape of bug), so they are escalated to BLOCKING and fed back into
        the same retry loop as any other harness-check finding, catching
        them before a render is ever attempted rather than only after
        ``verifier_layout`` inspects the rendered frame. The object count
        and tiny-font smells are advisory only (a legitimately dense
        diagram can have many Text objects) and never block a retry on
        their own.
        """
        if path is None:
            return []
        try:
            source = Path(path).read_text(encoding="utf-8")
        except OSError:
            return []

        findings: list[dict[str, Any]] = []
        for issue, blocking in _text_layout_lint(source):
            severity = Severity.BLOCKING if blocking else Severity.WARNING
            findings.append(
                Finding(
                    finding_id=next_finding_id("layout-lint"),
                    scene_id=stem,
                    category=Category.LAYOUT,
                    severity=severity,
                    message=f"TEXT LAYOUT LINT: {issue}",
                    finding_type="text_layout_risk",
                ).as_check_result()
            )

        for issue, blocking in _text_typography_lint(source):
            findings.append(
                Finding(
                    finding_id=next_finding_id("typography-lint"),
                    scene_id=stem,
                    category=Category.LAYOUT,
                    severity=Severity.BLOCKING if blocking else Severity.WARNING,
                    message=f"TEXT TYPOGRAPHY LINT: {issue}",
                    finding_type="text_typography_risk",
                ).as_check_result()
            )

        # Real geometry, measured before anything is rendered. The lints above
        # are static smells; they cannot see that two labels the model
        # positioned with explicit coordinates actually land on top of each
        # other. This builds the scene, steps it, and measures the mobjects --
        # no pixels, no model call. See layout_probe's module docstring for why
        # this exists and what it deliberately does not cover.
        try:
            from .layout_probe import measure_layout_cached as measure_layout

            # The scene file is <project>/build/manim/scene_NN.py, and without
            # this the probe cannot find the project's asset manifest: every
            # icon raises and the placeholder is measured instead of the real
            # icon, so icon-bearing scenes were judged on the wrong geometry.
            measured = measure_layout(
                source,
                project_dir=path.parents[2] if path else None,
            )
        except Exception:
            # A measurement gate must never break generation. The renderer and
            # the execution verifier own real scene failures.
            measured = []

        # `blocking` now comes from the probe: a measured overlap blocks only
        # when it is still present in the scene's final beat (see
        # layout_probe). 1663 pairs across 213 scenes were single-beat --
        # states the next beat resolves, which cost regenerations here.
        for issue, blocking in measured:
            # A measured OVERLAP is advisory, not blocking. Measured across all
            # 213 scenes: 1663 reported overlap pairs, 100% of them present in
            # exactly ONE beat and gone by the next -- so blocking on them sends
            # a scene to a repair loop that regenerates it wholesale (quota) for
            # a state the audience never sees. The loop's own record: "scene 04
            # exhausted its repair budget with an unresolved blocking finding"
            # (lesson 27), and lesson 29 sat failing sections on
            # "harness check failed -- MEASURED LAYOUT OVERLAP".
            #
            # The real defects found this session were fixed from the review
            # worklist after a look at a frame (lesson 26's blender label,
            # lesson 24's two labels, lesson 23's leaked caption) -- not by the
            # loop. Keeping the finding as a WARNING preserves all of that
            # visibility without spending the regenerations.
            #
            # Safe-area and title-band findings keep their own flag: those are
            # unambiguous and not transition artefacts.
            findings.append(
                Finding(
                    finding_id=next_finding_id("layout-measured"),
                    scene_id=stem,
                    category=Category.LAYOUT,
                    severity=Severity.BLOCKING if blocking else Severity.WARNING,
                    message=f"MEASURED LAYOUT OVERLAP: {issue}",
                    finding_type="text_overlap",
                ).as_check_result()
            )

        return findings

    def _required_assets_findings(
        self, context: SceneContext, stem: str, path: Path | None,
        brief: str = "",
    ) -> list[dict[str, Any]]:
        """BLOCKING findings for REQUIRED fetched shots the scene omitted.

        A section whose ANIM brief carried a ``PHOTO:``/``FOOTAGE:`` cue
        has one or more fetched keys recorded in ``required.json`` by the
        asset stage. If the generated source references none of them it has
        ignored an explicit, already-downloaded asset; feeding that back as
        a blocking diagnostic sends the section through the same retry loop
        as any other harness-check failure. Returns [] when the section has
        no requirements (the common case) or the artifacts are unreadable.

        ``brief`` counts as usage too: a video may legitimately be consumed
        by the timeline via a ``stock: <key>`` passthrough written into the
        ANIM brief rather than called from the scene source.
        """
        if path is None:
            return []
        try:
            from ....freefetch import required_for_stem
            required = required_for_stem(
                getattr(context, "project_dir", None) or "", stem)
        except Exception:  # noqa: BLE001 -- advisory
            return []
        if not required:
            return []
        try:
            source = Path(path).read_text(encoding="utf-8")
        except OSError:
            return []
        haystack = f"{source}\n{brief or ''}"
        missing = [
            r for r in required
            if str(r.get("key") or "") and str(r["key"]) not in haystack
        ]
        if not missing:
            return []
        lines = []
        for entry in missing:
            key = str(entry.get("key") or "")
            if entry.get("kind") == "video":
                lines.append(
                    f'build_object("StockVideoMotion", key={key!r}, '
                    f'motion="zoom_in") or `stock: {key}`')
            else:
                lines.append(f'build_object("WorldPhoto", key={key!r})')
        return [Finding(
            finding_id=next_finding_id("required-asset"),
            scene_id=stem,
            category=Category.STRUCTURAL,
            severity=Severity.BLOCKING,
            message=(
                "REQUIRED ASSET UNUSED: the section's brief calls for a real "
                "shot that was already fetched but the scene never references "
                "it. Add " + " and ".join(lines) + "."
            ),
            finding_type="required_asset_unused",
        ).as_check_result()]

    def _generate_and_check_one(
        self,
        context: SceneContext,
        section,
    ) -> None:
        """Generate one Manim scene, then send it to the harness immediately.

        ``_generate_one`` alone leaves the file completely unverified until
        the batch ``verifier_execution`` stage runs later in the pipeline â€”
        which meant a scene with a plain syntax error could sit unrewound
        long enough for ``renderer_manim`` to try (and crash on) it. This
        checks the file the instant it's written, retries once locally by
        feeding the harness's own diagnostics back as repair feedback, and
        otherwise logs the failure and moves on â€” the real
        ``verifier_execution`` pipeline stage remains the actual gate.
        """

        from .... import cfg

        stem = section.stem

        entry = next(
            (e for e in context.scene_plan if e.stem == stem),
            None,
        )

        attempt = 0
        #: sha256 of the source that failed the previous post-write check, so a
        #: byte-identical regeneration can stop the retry loop early.
        previous_digest = ""

        while True:
            self._generate_one(context, section)

            artifact = context.code_artifacts.get(stem)
            if entry is None or artifact is None or artifact.path is None:
                # Nothing on disk. Either the module was rejected before the
                # write or the response was cut off â€” both recoverable, and
                # _generate_one has already stashed what to tell the model â€”
                # or generation failed outright, which retrying will not fix.
                if (
                    entry is not None
                    and self._retry_feedback.get(stem)
                    and attempt < MAX_HARNESS_CHECK_RETRIES
                ):
                    attempt += 1
                    cfg.say(
                        f"section {stem}: nothing written, regenerating "
                        f"({attempt}/{MAX_HARNESS_CHECK_RETRIES})"
                    )
                    continue

                return

            findings = check_scene_artifact(context, entry, gate=True)
            findings.extend(self._text_layout_findings(stem, artifact.path))
            findings.extend(self._required_assets_findings(
                context, stem, artifact.path,
                brief=str(getattr(section, "anim", "") or "")))
            blocking = [
                f for f in findings
                if isinstance(f, dict) and str(f.get("status", "")).lower() == "fail"
            ]

            if not blocking:
                cfg.say(f"section {stem}: harness check passed")
                return

            # Layout-only defects are quality caveats on a renderable scene and
            # rarely converge on wholesale regeneration (each retry trades one
            # collision for another), so they get a single informed retry.
            layout_only = all(
                isinstance(f, dict)
                and str(f.get("category") or "").upper() == "LAYOUT"
                for f in blocking
            )
            # Two informed retries, not one: the probe's findings now name the
            # colliding strings, where they sit and how long they stay on
            # screen, so a retry has something concrete to fix instead of
            # "overlap 74% between Brace/Text at step 46".
            retry_cap = (
                min(2, MAX_HARNESS_CHECK_RETRIES)
                if layout_only
                else MAX_HARNESS_CHECK_RETRIES
            )

            if attempt >= retry_cap:
                # A scene that only ignored an explicitly-required fetched
                # shot, or that only carries a layout/overlap defect, is still
                # a *renderable* scene: keep it (warned) rather than dropping
                # the section from the video entirely. Dropping is reserved for
                # findings that mean no clip at all (a crash, a syntax error, a
                # bad import) -- a layout finding is a quality caveat, not a
                # reason to lose the narration. The overlap is still reported
                # and the VLM verifiers still judge the frame on its merits.
                def _non_fatal(f) -> bool:
                    if not isinstance(f, dict):
                        return False
                    if str(f.get("finding_type") or "") == "required_asset_unused":
                        return True
                    # The on-screen content check (wrong label, code drift,
                    # missing code panel, colour vocabulary) describes a scene
                    # that renders; it goes to the repair loop as a semantic
                    # mismatch rather than costing the section its clip.
                    if "PRE-FLIGHT CONTENT CHECK" in str(f.get("message") or ""):
                        return True
                    return str(f.get("category") or "").upper() == "LAYOUT"

                keepable = all(_non_fatal(f) for f in blocking)
                asset_only = all(
                    isinstance(f, dict)
                    and str(f.get("finding_type") or "") == "required_asset_unused"
                    for f in blocking
                )
                log = context.check_results.setdefault(
                    "generator_manim:preflight", []
                )
                log.extend(blocking)
                if keepable:
                    if asset_only:
                        reason = "a required fetched shot was not used"
                    else:
                        reason = "layout findings remain"
                    cfg.warn(
                        f"section {stem}: {reason} after "
                        f"{attempt + 1} attempt(s) â€” keeping the scene as-is"
                    )
                    # Record the diagnostics before returning so the rejection
                    # is visible to anything downstream (and to the next run).
                    _extend_repair_context(context, stem, blocking)

                    # Hand the producer an explicit worklist (see
                    # _draft_hitl_review): a kept-with-caveat scene is not a
                    # hard GateFailure, so the human_on_failure draft never
                    # fires for it.
                    _draft_hitl_review(context, blocking)

                    return
                cfg.say(
                    f"section {stem}: harness check failed after "
                    f"{attempt + 1} attempt(s) â€” logging and continuing"
                )
                # Mark generation as failed (no usable artifact) so downstream
                # stages skip this scene instead of re-checking the broken file
                # and crashing the whole build. The section is omitted from the
                # final video rather than taking down every other section.
                _drop_scene(context, stem)
                _extend_repair_context(context, stem, blocking)
                return

            # ----------------------------------------------------------
            # The retry is INFORMED. This block used to sit outside the
            # `while True:` (and every path inside it returned), so it was
            # unreachable: the post-write check's diagnostics were never
            # written anywhere, and each retry re-issued the identical prompt
            # against the identical failure. That burned up to
            # MAX_HARNESS_CHECK_RETRIES extra 20k-token/120s generations and
            # then dropped the section from the video, which is the most
            # expensive possible outcome on a rate-limited API.
            # ----------------------------------------------------------
            diagnostics = [
                str(f.get("detail") or f.get("message") or "").strip()
                for f in blocking
                if isinstance(f, dict)
            ]

            # Dedup: if the model hands back byte-identical source, another
            # attempt cannot help. scenes.py:_generate_manim already does this
            # (its `seen_digests`); the Manim path had no equivalent.
            try:
                raw = artifact.path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                raw = ""
            digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
            if digest and digest == previous_digest:
                cfg.warn(
                    f"section {stem}: model returned identical source after a "
                    f"failed check â€” stopping retries instead of spending "
                    f"another generation on it"
                )
                diagnostics.append(
                    "Your previous attempt returned byte-identical source, "
                    "which cannot pass. Change the implementation."
                )
                _extend_repair_context(context, stem, diagnostics)
                _drop_scene(context, stem)
                return
            previous_digest = digest

            _extend_repair_context(context, stem, diagnostics)

            attempt += 1
            first = str(
                blocking[0].get("detail") or blocking[0].get("message") or ""
            )[:110]
            cfg.say(
                f"section {stem}: harness check failed â€” {first} â€” retrying "
                f"({attempt}/{MAX_HARNESS_CHECK_RETRIES})"
            )

    def _jobs(self) -> int:
        from .... import cfg

        value = self.config.get("jobs")
        if value in (None, "", 0, "0"):
            value = cfg.env_int("P2R_MANIM_GEN_JOBS", 4)
        try:
            n = int(value)
        except (TypeError, ValueError):
            return 1
        return max(1, n)

    def run(
        self,
        context: SceneContext,
    ) -> SceneContext:

        if not context.scene_plan:
            raise RuntimeError(
                "GeneratorManimPlugin received "
                "an empty scene plan."
            )

        _ensure_llm_keys()

        script = _build_script(
            context
        )

        if not script.sections:
            raise RuntimeError(
                "No script sections remain "
                "after scene-plan filtering."
            )

        outdir = (
            context.project_dir
            / MANIM_BUILD_DIR
        )

        outdir.mkdir(
            parents=True,
            exist_ok=True,
        )

        repair_context = getattr(
            context,
            "repair_context",
            {},
        )
        # HITL file is authoritative: if a stem is still listed as reject,
        # it must be regenerated even if repair_context is empty at the
        # start of a fresh harness invocation (the previous rewind fix was
        # not reliably re-rendering before assembly).  Read once per run.
        hitl_rejects: set[str] = set()
        try:
            import json as _json
            _hf = context.project_dir / "hitl_feedback.json" if context.project_dir else None
            if _hf and _hf.exists():
                _data = _json.loads(_hf.read_text(encoding="utf-8") or "{}")
                if isinstance(_data, dict):
                    for _k, _v in _data.items():
                        if isinstance(_v, dict) and _v.get("status") == "reject":
                            hitl_rejects.add(str(_k))
        except Exception:
            hitl_rejects = set()

        todo: list = []

        # The planner may hand process-shaped sections to the machine
        # engine (build/engines.json); cached, never raises.
        try:
            from .... import engines as _engines
            if context.project_dir is not None:
                _engines.plan_engines(context.project_dir, script)
        except Exception:
            pass

        # Beat sections (the default drawer) are independent: write, check
        # and render several at once, so the per-section calls below are
        # cache hits. Never raises; a failure is reported by that call.
        try:
            from .... import beat as _beat, engines as _engines
            if context.project_dir is not None:
                _beat.prepare(
                    context.project_dir, script,
                    [s.index for s in script.sections
                     if _engines.engine_for(s, context.project_dir, script=script) == "beat"],
                )
        except Exception:
            pass

        for section in script.sections:

            stem = section.stem

            py_file = (
                outdir
                / f"scene_{stem}.py"
            )

            # Clip engines (machine / blender / atlas) draw the whole
            # section themselves and leave a pre-rendered record that the
            # renderer hydrates; Manim codegen is skipped for them. Any
            # failure falls back to the normal Manim path below.
            if self._clip_engine_section(context, script, section):
                continue

            is_repair = (
                stem in repair_context or stem in hitl_rejects
            )
            # If alignment was re-done (e.g. after voice re-synthesis,
            # narration 39s vs cached 5s code), the cached code is stale
            # even though hitl and repair_context are empty. Detect via
            # file mtimes: align JSON newer than code => must regenerate.
            if not is_repair and py_file.exists():
                try:
                    from .... import align as _align_mod
                    align_path = _align_mod.path_for(context.project_dir, stem)
                    if align_path.exists():
                        if align_path.stat().st_mtime > py_file.stat().st_mtime + 1.0:
                            is_repair = True
                except Exception:
                    pass

            # ----------------------------------------------------------
            # Cache handling
            # ----------------------------------------------------------

            if (
                py_file.exists()
                and not is_repair
            ):
                try:
                    cached_code = (
                        py_file.read_text(
                            encoding="utf-8"
                        )
                    )

                    normalized = (
                        _normalize_manim19(
                            cached_code
                        )
                    )

                    if normalized != cached_code:
                        py_file.write_text(
                            normalized,
                            encoding="utf-8",
                        )

                    # Cached code is generated, not automatically accepted.
                    _record_code_artifact(
                        context,
                        stem,
                        py_file,
                        accepted=False,
                    )

                    from .... import cfg

                    cfg.say(
                        f"section {stem}: "
                        "cached, skipping"
                    )

                    continue

                except Exception:
                    # A corrupt/unreadable cache should be regenerated.
                    py_file.unlink(
                        missing_ok=True
                    )

            todo.append(section)

        # Manim generation is LLM-bound and has no cross-section continuity
        # dependency, so sections are independent and safe to generate
        # concurrently (mirrors generator_code's parallel path).
        if not todo:
            return context

        n = self._jobs()
        if n <= 1 or len(todo) == 1:
            for section in todo:
                self._generate_and_check_one(context, section)
        else:
            from concurrent.futures import as_completed

            from .... import cfg as _cfg

            _cfg.say(
                f"generating {len(todo)} Manim scenes, {n} at a time"
            )
            with ThreadPoolExecutor(max_workers=min(n, len(todo))) as pool:
                futures = [
                    pool.submit(
                        self._generate_and_check_one,
                        context,
                        section,
                    )
                    for section in todo
                ]
                try:
                    for fut in as_completed(futures):
                        fut.result()
                except BaseException:
                    for f in futures:
                        f.cancel()
                    raise

        return context

    def _clip_engine_section(self, context, script, section) -> bool:
        """Render ``section`` with a non-Manim engine when one is chosen.

        Returns True when a record was produced and registered (the caller
        skips Manim codegen), False to continue with Manim.
        """
        from .... import cfg, engines
        proj = context.project_dir
        if proj is None:
            return False
        engine = engines.engine_for(section, proj, warn=cfg.warn, script=script)
        if engine == "manim":
            return False
        record = None
        # A failed clip engine falls to the beat engine first, then to the
        # free-form Manim path below.
        from .... import beat
        chain = [engine] + (["beat"] if engine != "beat" and beat.enabled(script) else [])
        for engine in chain:
            try:
                record = engines.generate(proj, script, section.index, engine)
                break
            except (Exception, SystemExit) as exc:
                cfg.warn(f"section {section.stem}: {engine} engine failed "
                         f"({str(exc)[:200]}); falling back")
        if record is None:
            return False
        _record_code_artifact(context, section.stem, Path(record), accepted=True)
        cfg.say(f"section {section.stem}: engine={engine.upper()} (clip ready)")
        return True

    def _default_gate(self) -> bool:
        # Generation itself is not a quality gate.
        return False

    # ------------------------------------------------------------------
    # repair_router hooks
    # ------------------------------------------------------------------

    def revert_scene(
        self,
        context: SceneContext,
        stem: str,
    ) -> None:
        """Remove exactly one generated scene."""

        plan = {
            str(entry.stem)
            for entry in context.scene_plan
        }

        if stem not in plan:
            raise KeyError(
                f"Unknown scene stem: {stem}"
            )

        _remove_generated_scene(
            context,
            stem,
        )

    def regenerate_one(
        self,
        context: SceneContext,
        stem: str,
    ) -> None:
        """Regenerate exactly one Manim scene.

        This does NOT call run() and does NOT regenerate unrelated scenes.
        """

        if not context.scene_plan:
            raise RuntimeError(
                "Cannot repair Manim scene: "
                "scene plan is empty."
            )

        entry = next(
            (
                item
                for item in context.scene_plan
                if str(item.stem) == str(stem)
            ),
            None,
        )

        if entry is None:
            raise KeyError(
                f"Unknown scene stem: {stem}"
            )

        _ensure_llm_keys()

        script = _build_script(
            context
        )

        section = _find_section(
            script,
            stem,
        )

        if section is None:
            raise ValueError(
                f"Scene '{stem}' is not "
                "present in the current script."
            )

        # Scene-plan visual contract remains authoritative.
        section.anim = entry.anim

        # Generate only this section.
        self._generate_and_check_one(
            context,
            section,
        )

        # Nothing written means there is no candidate to judge. Saying so
        # here makes the controller record an errored repair at once, instead
        # of rendering and running every verifier against a missing file only
        # to reject it as VERIFICATION_UNAVAILABLE.
        artifact = context.code_artifacts.get(stem)

        if (
            artifact is None
            or artifact.path is None
            or not Path(artifact.path).exists()
        ):
            raise RuntimeError(
                f"scene {stem}: regeneration produced no code"
            )

#: Registry helpers a scene may call, and the import that provides each.
_REGISTRY_IMPORTS = {
    "build_object": "from prompt2render.objects import build_object",
    "load_visual_asset": (
        "from prompt2render.visual_registry import load_visual_asset"
    ),
}

_SPLIT_IMPORT = (
    "from prompt2render.split_screen import "
    "CodePanel, fit_right, RIGHT_CENTER, RIGHT_WIDTH"
)

#: Allowed stdlib/numpy modules a scene uses as ``name.attr`` without importing.
_STDLIB_IMPORTS = {
    "random": "import random",
    "math": "import math",
    "itertools": "import itertools",
    "np": "import numpy as np",
}


def _producer_brief_block(context) -> str:
    """The producer brief, verbatim, as hard requirements for one scene.

    The scene prompt used to see only the section title and its one-line
    ANIM storyboard, so a brief's exact code, layout ("code LEFT, animation
    RIGHT, always"), colour vocabulary and facts never reached the model that
    draws the frames -- and every scene invented its own. Not truncated: code
    in the brief has to arrive line for line.
    """
    try:
        from ....project import parse_script

        project_dir = getattr(context, "project_dir", None)
        script = parse_script(Path(project_dir) / "script.md")
    except (Exception, SystemExit):
        return ""
    brief = (script.meta.get("brief") or "").strip()
    if not brief:
        return ""
    return (
        "PRODUCER REQUIREMENTS (HARD -- they override the generic layout "
        "rules below, including the single-focal-element rule, whenever they "
        "conflict. Apply every layout, colour, code and fact requirement that "
        "concerns this section; reproduce any code listed here exactly, line "
        "for line (with CodePanel(...) when the split-screen kit above is "
        "given, otherwise Code(...)); use the stated values, not invented "
        "ones):\n"
        f"{brief}"
    )


def _split_kit_block(context) -> str:
    """The split-screen kit instructions, when the brief demands a code panel.

    Prose layout rules were ignored by most scenes even with the brief in the
    prompt; the kit turns the layout into a function call.
    """
    try:
        from ....project import parse_script
        from ...onscreen_claims import _PANEL_REQUIRED
        from ....split_screen import PROMPT_BLOCK

        script = parse_script(Path(getattr(context, "project_dir", "")) / "script.md")
        brief = script.meta.get("brief") or ""
    except (Exception, SystemExit):
        return ""
    return PROMPT_BLOCK if _PANEL_REQUIRED.search(brief) else ""


def _ensure_registry_imports(code: str) -> str:
    """Add the import for a registry helper the scene calls but never imports.

    The model calls ``build_object(...)`` as the prompt asks and, now and
    then, forgets the import line -- and the pre-write validator then throws
    the whole scene away as a "hallucinated identifier" (seen on at least a
    dozen sections), spending a regeneration on one missing line.
    """

    anchor = re.search(
        r"^from\s+manim\s+import\s+\*[ \t]*$", code, re.MULTILINE
    )

    if anchor is None:
        return code

    missing = [
        line
        for name, line in _REGISTRY_IMPORTS.items()
        if re.search(rf"\b{name}\s*\(", code)
        and not re.search(
            rf"^\s*(?:from\s+\S+\s+import\s+[^\n]*\b{name}\b"
            rf"|def\s+{name}\b|{name}\s*=)",
            code,
            re.MULTILINE,
        )
    ]
    # Same failure, stdlib flavour: "'random' is not defined (line 1027)"
    # threw away a whole generated scene for one missing import line.
    missing += [
        line
        for name, line in _STDLIB_IMPORTS.items()
        if re.search(rf"(?<![\w.]){name}\.\w", code)
        and not re.search(
            rf"^\s*(?:import\s+[^\n]*\b{name}\b|from\s+\S+\s+import\s+[^\n]*\b{name}\b"
            rf"|{name}\s*=|def\s+{name}\b)",
            code,
            re.MULTILINE,
        )
    ]
    # The split-screen kit: one import line covers every name it exports.
    if (re.search(r"\b(?:CodePanel|fit_right|RIGHT_CENTER|RIGHT_WIDTH)\b", code)
            and not re.search(r"^\s*from\s+prompt2render\.split_screen\s+import",
                              code, re.MULTILINE)):
        missing.append(_SPLIT_IMPORT)

    if not missing:
        return code

    return (
        code[: anchor.end()]
        + "\n"
        + "\n".join(missing)
        + code[anchor.end():]
    )


# ---------------------------------------------------------------------------
# Manim-aware production tail (Tier 2 Phase 8-9, F12)
# ---------------------------------------------------------------------------

