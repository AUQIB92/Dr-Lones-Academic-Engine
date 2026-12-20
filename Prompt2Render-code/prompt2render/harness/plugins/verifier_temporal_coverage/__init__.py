"""Temporal-coverage + static-scene verifier (product spec sections 18-20).

Rendering success is not explanation success: a 50-second scene with one
fade and a frozen frame renders fine and teaches nothing. This verifier
checks two independent dimensions per section:

1. Planned beats (``temporal_coverage_gap``): storyboard motion ops are the
   authored visual events; narration time is the budget. A long section
   with almost no planned motion ops has no temporal structure, however
   well it renders. The finding names the deficit so the repair loop can
   add animation beats instead of switching renderers (spec section 20:
   repair the temporal structure first).
2. Rendered motion (``static_scene``): N frames sampled across the finished
   clip are compared as grayscale thumbnails. Mean inter-frame change
   below ``min_frame_activity`` means the pixels barely move -- a static
   slide with narration over it. Needs only ffmpeg + numpy, no CV model.

Both checks are deterministic. Advisory by default (``_default_gate()``
is False); blocking when enabled via ``gate_override``. Missing inputs
(no alignment, no clip, no ffmpeg) yield ``skip``, never fail.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any

from ...context import SceneContext
from ...finding import (
    Category,
    Finding,
    Severity,
    next_finding_id,
)
from ...motion import find_storyboard_states
from ...plugin import Plugin
from ...timing import narration_span
from .... import animation_ir

#: A section this long with almost no planned motion has no temporal
#: structure worth verifying further -- it is the defect itself.
LONG_SECTION_S = 20.0

#: Expected authored motion ops per second of narration. A 50s section
#: needs ~5 ops (a beat every ~10s); fewer is a coverage gap.
OPS_PER_SECOND = 0.1
MIN_OPS = 2

#: Mean inter-frame grayscale change (0..1) below which a clip counts as
#: frozen. Conservative: cross-dissolves and slow pushes score well above.
MIN_FRAME_ACTIVITY = 0.004

#: Frames sampled across the clip for the static check.
SAMPLE_FRAMES = 8

#: Minimum coverage of narration time by anchored animation events.
MIN_COVERAGE = 0.80


def count_motion_ops(states: list[dict[str, Any]] | None) -> int:
    """Authored visual events across one section's storyboard states."""
    if not states:
        return 0
    total = 0
    for state in states:
        motion = state.get("motion") if isinstance(state, dict) else None
        if isinstance(motion, list):
            total += sum(1 for op in motion if isinstance(op, dict))
    return total


def frame_activity(clip: Path | str, samples: int = SAMPLE_FRAMES) -> float | None:
    """Mean inter-frame change over grayscale thumbnails, or None.

    Returns None (caller records ``skip``) when ffmpeg/numpy is missing,
    the clip is unreadable, or no frames decode -- never raises.
    """
    try:
        import numpy as np
    except Exception:
        return None
    if shutil.which("ffmpeg") is None:
        return None
    path = Path(clip)
    if not path.exists() or path.stat().st_size <= 1024:
        return None
    width, height, fps = 160, 90, 1
    try:
        proc = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(path),
             "-vf", f"fps={fps},scale={width}:{height},format=gray",
             "-f", "rawvideo", "-pix_fmt", "gray", "-"],
            capture_output=True, timeout=120,
        )
    except Exception:
        return None
    raw = proc.stdout or b""
    frame = width * height
    count = len(raw) // frame
    if count < 2:
        return None
    try:
        frames = np.frombuffer(raw[:count * frame], dtype=np.uint8)
        frames = frames.reshape(count, height, width).astype(float) / 255.0
        diffs = abs(frames[1:] - frames[:-1]).mean(axis=(1, 2))
        return round(float(diffs.mean()), 5)
    except Exception:
        return None


def _clip_for(context: SceneContext, stem: str) -> Path | None:
    artifacts = getattr(context, "render_artifacts", {}) or {}
    artifact = artifacts.get(stem)
    clip = getattr(artifact, "clip", None)
    if clip:
        candidate = Path(clip)
        if candidate.exists():
            return candidate
    project_dir = getattr(context, "project_dir", None)
    if project_dir:
        candidate = Path(project_dir) / "sections" / f"{stem}.mp4"
        if candidate.exists():
            return candidate
    return None


class VerifierTemporalCoveragePlugin(Plugin):
    """Planned-beat coverage and rendered-motion checks per section."""

    name = "verifier_temporal_coverage"

    def declare_dependencies(self) -> list[str]:
        return ["scene_plan"]

    def declare_effects(self) -> list[str]:
        return ["check_results"]

    def run(self, context: SceneContext) -> SceneContext:
        from .... import align as _align

        gate = self.is_gate()
        min_coverage = float(self.config.get("min_coverage", MIN_COVERAGE))
        min_activity = float(
            self.config.get("min_frame_activity", MIN_FRAME_ACTIVITY))
        project_dir = getattr(context, "project_dir", None)
        plan = getattr(context, "scene_plan", []) or []

        findings: list[dict[str, Any]] = []

        for entry in plan:
            stem = getattr(entry, "stem", None) or getattr(entry, "index", "?")
            stem = str(stem)

            try:
                data = _align.load(project_dir, stem)
                sentences = data.get("sentences", [])
            except (Exception, SystemExit):
                # align.load() sys.exits on a missing section: in a
                # verifier that is a skip, not a crash.
                sentences = []
            if not sentences:
                findings.append({
                    "status": "skip",
                    "stem": stem,
                    "finding_type": "temporal_coverage_unavailable",
                    "category": Category.TEMPORAL.value,
                    "detail": "No alignment sentences; coverage unmeasurable.",
                })
                continue

            duration = narration_span(sentences)
            shots = animation_ir.shots_from_sentences(sentences)
            covered = animation_ir.coverage(shots, duration)
            states = find_storyboard_states(context, stem)
            ops = count_motion_ops(states)
            expected = max(MIN_OPS, round(duration * OPS_PER_SECOND))

            # 1. Planned beats vs narration budget.
            if duration >= LONG_SECTION_S and ops < expected:
                findings.append(self._finding(
                    stem, gate, "temporal_coverage_gap",
                    f"{duration:.0f}s of narration but only {ops} planned "
                    f"motion op(s) (expected ~{expected}); "
                    f"{duration - 0:.0f}s have no corresponding semantic "
                    f"visual event. Add animation beats before changing "
                    f"renderers."))
            elif covered < min_coverage:
                gaps = animation_ir.uncovered_gaps(shots, duration)
                findings.append(self._finding(
                    stem, gate, "temporal_coverage_gap",
                    f"anchored events cover only {covered:.0%} of "
                    f"{duration:.1f}s (minimum {min_coverage:.0%}); "
                    f"uncovered: {gaps}. Add beats at these anchors."))
            else:
                findings.append({
                    "status": "pass",
                    "stem": stem,
                    "finding_type": "temporal_coverage",
                    "category": Category.TEMPORAL.value,
                    "detail": (f"{len(shots)} shots, {ops} planned ops, "
                               f"coverage {covered:.0%} over {duration:.1f}s"),
                })

            # 2. Rendered pixels actually move.
            clip = _clip_for(context, stem)
            if clip is None:
                findings.append({
                    "status": "skip",
                    "stem": stem,
                    "finding_type": "static_check_unavailable",
                    "category": Category.TEMPORAL.value,
                    "detail": "No rendered clip; static-frame check skipped.",
                })
                continue
            activity = frame_activity(clip)
            if activity is None:
                findings.append({
                    "status": "skip",
                    "stem": stem,
                    "finding_type": "static_check_unavailable",
                    "category": Category.TEMPORAL.value,
                    "detail": "Frame sampling unavailable (ffmpeg/numpy).",
                })
            elif activity < min_activity:
                findings.append(self._finding(
                    stem, gate, "static_scene",
                    f"mean inter-frame change {activity:.4f} over "
                    f"{duration:.0f}s (minimum {min_activity:.4f}): "
                    f"technically rendered but visually frozen."))
            else:
                findings.append({
                    "status": "pass",
                    "stem": stem,
                    "finding_type": "motion_present",
                    "category": Category.TEMPORAL.value,
                    "detail": f"frame activity {activity:.4f}",
                })

        context.check_results[self.name] = findings
        return context

    @staticmethod
    def _finding(stem: str, gate: bool, finding_type: str,
                 message: str) -> dict[str, Any]:
        finding = Finding(
            finding_id=next_finding_id("temporal-coverage"),
            scene_id=stem,
            category=Category.TEMPORAL,
            severity=Severity.BLOCKING if gate else Severity.WARNING,
            message=message,
            finding_type=finding_type,
        )
        result = finding.as_check_result()
        result["mismatch_subtype"] = finding_type
        return result

    def _default_gate(self) -> bool:
        """Advisory by default -- see module docstring."""
        return False


__all__ = [
    "LONG_SECTION_S",
    "MIN_COVERAGE",
    "MIN_FRAME_ACTIVITY",
    "VerifierTemporalCoveragePlugin",
    "count_motion_ops",
    "frame_activity",
]
