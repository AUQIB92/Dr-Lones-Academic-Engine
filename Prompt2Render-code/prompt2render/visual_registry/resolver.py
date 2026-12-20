"""The one entry point that decides *how* to satisfy a visual requirement.

``resolve()`` gathers every candidate implementation of the requested
capability from all three sources -- (1) the existing Semantic Object
Registry (``prompt2render.objects`` -- reusable Manim objects and
procedural generators that already exist and work), (2) this package's
file-backed asset registry (SVG/image now; Lottie/Rive/3D only once a real
adapter is available), (3) a registered procedural capability
(``adapters.procedural``) -- and ranks them together with one call to
``ranking.rank()``, exactly matching the spec's "choose based on ranking
rather than rigid priority" guidance rather than a hard-coded tier order
that would always let ``objects/`` win merely by being asked first. If
nothing matches at all, it returns a ``confidence=0.0`` resolution -- the
caller (the ``planner_visual_requirements`` harness plugin) treats that as
"fall through to freehand Manim generation," not an error. This function
never raises.
"""
from __future__ import annotations

import time
from typing import Any

from ._text import tokenize_many
from .models import (
    AdapterCapabilities,
    Diagnostic,
    QualityInfo,
    VisualAssetSpec,
    VisualResolution,
)
from .ranking import rank
from .registry import get_asset_registry

#: Priors for tiers whose native metadata has no explicit quality/reliability
#: score of its own (objects/ ObjectSpec, a bare procedural capability with
#: no registry.json entry). Deliberately a bit above the asset registry's
#: per-entry default (0.5/0.5) -- these are already-shipping, tested code
#: paths, not freshly-registered content -- without being so high they can
#: never lose to a genuinely better-matching, richly-tagged asset entry.
_OBJECTS_TIER_QUALITY = QualityInfo(visual_quality=0.8, reliability=0.9)
_PROCEDURAL_TIER_QUALITY = QualityInfo(visual_quality=0.7, reliability=0.8)

#: Minimum semantic_match (word-overlap fraction of the query) a candidate
#: must clear to be resolved at all. Without this floor, a single
#: incidental word overlap (e.g. "up" in a gibberish query happening to
#: also appear in some unrelated description) can still win overall once
#: the other, mostly-neutral-by-default ranking factors are added in --
#: exactly the "arbitrarily select a nonexistent/irrelevant asset" outcome
#: the spec explicitly says must never happen. 0.34 == at least one
#: matching word out of three query terms, or better.
_MIN_SEMANTIC_MATCH = 0.34


def _objects_candidates(subject: str, action: str) -> list[VisualAssetSpec]:
    """Every ``prompt2render.objects/`` entry, as synthetic ranking candidates.

    Imported lazily so this module has no import-time dependency on
    ``prompt2render.objects``. A synthetic spec's ``id``/``capability`` is
    the real registered object name (e.g. ``"GalaxyField"``) -- resolving
    back to a concrete ``build_object(...)`` call needs nothing else.
    """
    try:
        from ..objects.registry import get_registry
    except Exception:  # noqa: BLE001 - objects/ must never be a hard dependency
        return []

    terms = tokenize_many(subject, action)
    if not terms:
        return []

    candidates = []
    for spec in get_registry().list():
        haystack = tokenize_many(spec.name, spec.description)
        if not (terms & haystack):
            continue
        candidates.append(
            VisualAssetSpec(
                id=spec.name,
                type="manim_object",
                capability=spec.name,
                semantic_tags=tuple(haystack),
                domains=(spec.domain,),
                adapter="manim",
                quality=_OBJECTS_TIER_QUALITY,
                supports=AdapterCapabilities(
                    available=True,
                    scale=True,
                    position=True,
                    rotation=False,
                    opacity=True,
                    color_override=True,
                    animation=True,
                    notes="prompt2render.objects/ Semantic Object Registry entry",
                ),
            )
        )
    return candidates


def _procedural_candidates(subject: str, action: str) -> list[VisualAssetSpec]:
    """Every registered ``adapters.procedural`` capability, as ranking candidates.

    Includes capabilities that also have a richer ``registry.json`` entry
    (``registry.search`` already returns those); this only needs to add the
    ones that don't, so every registered procedural capability is at least
    matchable even before someone gets around to cataloging it.
    """
    from .adapters.procedural import list_capabilities

    terms = tokenize_many(subject, action)
    if not terms:
        return []

    already_cataloged = {
        spec.capability
        for spec in get_asset_registry().list(type="procedural")
    }

    candidates = []
    for info in list_capabilities():
        if info.name in already_cataloged:
            continue
        haystack = tokenize_many(*info.tags, info.name)
        if not (terms & haystack):
            continue
        candidates.append(
            VisualAssetSpec(
                id=info.name,
                type="procedural",
                capability=info.name,
                semantic_tags=info.tags,
                domains=(info.domain,) if info.domain else (),
                adapter="procedural",
                quality=_PROCEDURAL_TIER_QUALITY,
                supports=AdapterCapabilities(
                    available=True,
                    scale=True,
                    position=True,
                    opacity=True,
                    animation=True,
                    notes="registered procedural capability",
                ),
            )
        )
    return candidates


def _resolution_for(spec: VisualAssetSpec, confidence: float, rationale: str, capability: str) -> VisualResolution:
    """Build the caller-facing :class:`VisualResolution` for a winning spec."""
    if spec.type == "manim_object":
        return VisualResolution(
            capability=capability,
            asset_id=spec.id,
            backend="objects",
            adapter="manim",
            path=None,
            confidence=confidence,
            rationale=rationale,
            constraints={"call": f'build_object("{spec.capability}", ...)'},
        )
    if spec.type == "procedural":
        return VisualResolution(
            capability=capability,
            asset_id=spec.id,
            backend="procedural",
            adapter="procedural",
            path=None,
            confidence=confidence,
            rationale=rationale,
            constraints={"call": f'load_visual_asset("{spec.id}")'},
        )
    return VisualResolution(
        capability=capability,
        asset_id=spec.id,
        backend="visual_registry",
        adapter=spec.adapter,
        path=spec.path,
        confidence=confidence,
        rationale=rationale,
        constraints={"call": f'load_visual_asset("{spec.id}")'},
    )


def resolve(
    subject: str,
    action: str = "",
    *,
    style: str = "",
    duration: float | None = None,
    requirements: dict[str, Any] | None = None,
) -> VisualResolution:
    """Resolve one semantic visual requirement to a concrete, verified call.

    Never raises. An unresolved requirement is a normal, expected outcome
    (``confidence=0.0``, ``backend="none"``) -- most scenes will still need
    freehand Manim generation for at least some of their visuals.

    Every call is recorded via ``logging_.record`` for the research-quality
    telemetry the architecture is meant to support (ablation-style
    Manim-only vs. Asset Registry comparisons) -- see that module's
    docstring for why this is a separate, small log rather than an
    extension of ``harness/journal.py``'s closed lifecycle vocabulary.
    """
    from . import logging_

    start = time.perf_counter()
    result = _resolve_impl(subject, action, style=style, duration=duration, requirements=requirements)
    elapsed = time.perf_counter() - start

    logging_.record(
        event="resolve",
        capability=result.capability,
        asset_id=result.asset_id,
        backend=result.backend,
        confidence=result.confidence,
        rationale=result.rationale,
        resolve_time_seconds=elapsed,
        failure_reason=None if result.resolved else "no_match",
    )

    return result


def _resolve_impl(
    subject: str,
    action: str = "",
    *,
    style: str = "",
    duration: float | None = None,
    requirements: dict[str, Any] | None = None,
) -> VisualResolution:
    requirements = requirements or {}
    capability_label = subject or action

    try:
        candidates: list[VisualAssetSpec] = []
        candidates.extend(_objects_candidates(subject, action))
        candidates.extend(get_asset_registry().search(subject=subject, action=action))
        candidates.extend(_procedural_candidates(subject, action))
    except Exception:  # noqa: BLE001 - candidate gathering must never crash the caller
        candidates = []

    if not candidates:
        return VisualResolution(
            capability=capability_label,
            asset_id=None,
            backend="none",
            adapter=None,
            path=None,
            confidence=0.0,
            rationale="no registered capability/asset matched; fall back to freehand Manim generation",
            diagnostics=[
                Diagnostic(
                    "info",
                    "no_match",
                    f"no visual_registry match for subject={subject!r} action={action!r}",
                )
            ],
        )

    try:
        from .adapters import get_adapter_availability

        availability = get_adapter_availability()
        from .adapters.procedural import is_capability_available

        for spec in candidates:
            if spec.type == "procedural" and spec.adapter not in availability:
                availability = {**availability, spec.capability: is_capability_available(spec.capability)}

        scored = rank(
            candidates,
            subject=subject,
            action=action,
            style=style,
            duration=duration,
            requirements=requirements,
            availability=availability,
        )
    except Exception:  # noqa: BLE001 - ranking must never crash the caller
        return VisualResolution(
            capability=capability_label,
            asset_id=None,
            backend="none",
            adapter=None,
            path=None,
            confidence=0.0,
            rationale="ranking failed; fall back to freehand Manim generation",
        )

    for entry in scored:
        if entry.breakdown.get("semantic_match", 0.0) < _MIN_SEMANTIC_MATCH:
            continue
        # Per-spec availability: procedural specs are keyed by capability
        # name (checked above), everything else by adapter key.
        available = (
            availability.get(entry.spec.capability, True)
            if entry.spec.type == "procedural"
            else availability.get(entry.spec.adapter, True)
        )
        if not available:
            continue
        return _resolution_for(entry.spec, entry.total, entry.rationale(), capability_label)

    return VisualResolution(
        capability=capability_label,
        asset_id=None,
        backend="none",
        adapter=None,
        path=None,
        confidence=0.0,
        rationale="every matching candidate's backend is unavailable; fall back to freehand Manim generation",
    )
