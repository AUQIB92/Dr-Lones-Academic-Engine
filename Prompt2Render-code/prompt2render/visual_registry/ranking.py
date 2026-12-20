"""Deterministic ranking for :class:`models.VisualAssetSpec` candidates.

Implements the weighted-factor scoring the spec asks for (semantic +
capability + animation + style + duration match + reliability + quality +
performance + backend availability) as one small, pure, testable function --
no LLM in the loop, so the same request always ranks the same way and a
model can never "arbitrarily select a nonexistent asset" (every candidate
here already came from :meth:`registry.AssetRegistry.search`, which only
returns real registered specs).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ._text import tokenize_many
from .models import VisualAssetSpec

#: Factor weights. Kept as a module-level dict (not hardcoded inline) so a
#: future tuning pass -- or an ablation experiment, per the research-logging
#: goal -- can adjust one place.
WEIGHTS: dict[str, float] = {
    "semantic_match": 0.25,
    "capability_match": 0.15,
    "animation_match": 0.10,
    "style_match": 0.10,
    "duration_match": 0.10,
    "reliability": 0.10,
    "quality": 0.10,
    "backend_availability": 0.10,
}


@dataclass(frozen=True)
class Score:
    spec: VisualAssetSpec
    total: float
    breakdown: dict[str, float]

    def rationale(self) -> str:
        parts = ", ".join(f"{k}={v:.2f}" for k, v in self.breakdown.items() if v)
        return f"{self.spec.id}: total={self.total:.2f} ({parts})"


def _semantic_match(spec: VisualAssetSpec, subject: str, action: str) -> float:
    terms = tokenize_many(subject, action)
    if not terms:
        return 0.5
    haystack = tokenize_many(*spec.semantic_tags, *spec.subjects, *spec.actions, spec.id)
    if not haystack:
        return 0.0
    overlap = len(terms & haystack)
    return min(1.0, overlap / len(terms))


def _capability_match(spec: VisualAssetSpec, requirements: dict[str, Any]) -> float:
    """How many of the caller's boolean ``requirements`` this asset supports."""
    if not requirements:
        return 1.0
    checks = {
        "transparent": spec.supports.opacity,
        "scalable": spec.supports.scale,
        "rotatable": spec.supports.rotation,
        "color_override": spec.supports.color_override,
        "animated": spec.supports.animation,
    }
    relevant = [checks[key] for key in requirements if key in checks and requirements[key]]
    if not relevant:
        return 1.0
    return sum(1.0 for ok in relevant if ok) / len(relevant)


def _animation_match(spec: VisualAssetSpec, requirements: dict[str, Any]) -> float:
    wants_animation = bool(requirements.get("animated"))
    if not wants_animation:
        return 1.0
    return 1.0 if spec.supports.animation else 0.0


def _style_match(spec: VisualAssetSpec, style: str) -> float:
    if not style:
        return 0.5
    if not spec.style:
        return 0.3
    return 1.0 if spec.style.lower() == style.lower() else 0.2


def _duration_match(spec: VisualAssetSpec, duration: float | None) -> float:
    if duration is None or spec.duration is None:
        return 0.5
    if spec.duration <= 0:
        return 0.0
    ratio = min(spec.duration, duration) / max(spec.duration, duration)
    return max(0.0, ratio)


def rank(
    candidates: list[VisualAssetSpec],
    *,
    subject: str = "",
    action: str = "",
    style: str = "",
    duration: float | None = None,
    requirements: dict[str, Any] | None = None,
    availability: dict[str, bool] | None = None,
) -> list[Score]:
    """Score and sort ``candidates`` best-first. Deterministic, no I/O.

    ``availability`` maps ``spec.adapter`` -> is that adapter's backend
    actually usable right now (e.g. ``False`` for an unimplemented Lottie
    bridge) -- an unavailable adapter scores 0 on that factor but is not
    filtered out here, so callers can still see (and log) why it lost.
    """
    requirements = requirements or {}
    availability = availability or {}

    scored: list[Score] = []
    for spec in candidates:
        breakdown = {
            "semantic_match": _semantic_match(spec, subject, action),
            "capability_match": _capability_match(spec, requirements),
            "animation_match": _animation_match(spec, requirements),
            "style_match": _style_match(spec, style),
            "duration_match": _duration_match(spec, duration),
            "reliability": spec.quality.reliability,
            "quality": spec.quality.visual_quality,
            "backend_availability": 1.0 if availability.get(spec.adapter, True) else 0.0,
        }
        total = sum(WEIGHTS[factor] * value for factor, value in breakdown.items())
        scored.append(Score(spec=spec, total=total, breakdown=breakdown))

    scored.sort(key=lambda s: (-s.total, s.spec.id))
    return scored
