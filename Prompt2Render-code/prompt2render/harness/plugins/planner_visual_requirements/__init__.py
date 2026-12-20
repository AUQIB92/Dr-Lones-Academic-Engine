"""Deterministic visual-requirement extraction + resolution.

Scans each scene's already-authored brief (``entry.anim`` +
``entry.narration_text``) for concepts a real capability/asset already
exists for, and resolves each one through
``visual_registry.resolve(...)`` -- storing only *verified* resolutions on
``context.visual_requirements`` for ``renderer_manim/generator.py`` to
inject into the generation prompt (see its ``_pattern_hints`` extension).

Deliberately no LLM call here, mirroring ``retriever_manim_rag``'s
keyword-match discipline rather than a new prompt round trip: the
vocabulary is exactly the set of concepts the registries themselves
already know about (``prompt2render.objects`` names + this package's
``registry.json`` ``subjects``), so a scene is only ever told about a
capability that genuinely exists -- never an open-ended NLP guess.

Off by default (see ``harness/config.yaml``); this plugin is the master
feature flag for the whole visual_registry subsystem's harness
integration -- disabled, nothing downstream changes.
"""
from __future__ import annotations

import re

from ...context import SceneContext
from ...plugin import Plugin

#: How confident a resolution must be before it's worth telling the
#: generator about. Below this, the match is too weak to be a useful
#: instruction (see visual_registry.resolver's own _MIN_SEMANTIC_MATCH
#: floor, which this threshold sits comfortably above).
_MIN_CONFIDENCE = 0.5

_CAMEL_BOUNDARY_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def _decamelize(name: str) -> str:
    """``"GravitationalLens"`` -> ``"gravitational lens"``."""
    return _CAMEL_BOUNDARY_RE.sub(" ", name).lower()


def _vocabulary() -> list[str]:
    """Every concept phrase a real resolution might exist for.

    Small and bounded on purpose (tens of entries, not an open-ended
    dictionary) -- see this module's docstring.
    """
    from ....visual_registry._text import tokenize
    from ....visual_registry.registry import get_asset_registry

    phrases: set[str] = set()

    for spec in get_asset_registry().list():
        phrases.update(spec.subjects)

    try:
        from ....objects.registry import get_registry

        for obj_spec in get_registry().list():
            phrases.add(_decamelize(obj_spec.name))
    except Exception:  # noqa: BLE001 - objects/ must never be a hard dependency
        pass

    return sorted(p for p in phrases if p and tokenize(p))


def _matches_scene_text(phrase: str, scene_words: set[str]) -> bool:
    from ....visual_registry._text import tokenize

    phrase_words = tokenize(phrase)
    return bool(phrase_words) and phrase_words <= scene_words


class PlannerVisualRequirementsPlugin(Plugin):
    name = "planner_visual_requirements"

    def declare_dependencies(self) -> list[str]:
        return ["scene_plan", "pedagogy_verified"]

    def declare_effects(self) -> list[str]:
        return ["visual_requirements"]

    def _default_gate(self) -> bool:
        return False  # advisory/additive -- see module docstring

    def run(self, context: SceneContext) -> SceneContext:
        from ....visual_registry._text import tokenize
        from ....visual_registry import resolve

        vocabulary = _vocabulary()
        if not vocabulary:
            return context

        requirements: dict[str, list[dict]] = dict(context.visual_requirements)

        for entry in context.scene_plan:
            scene_text = f"{entry.anim} {entry.narration_text}"
            scene_words = tokenize(scene_text)
            if not scene_words:
                continue

            resolved_for_stem: list[dict] = []
            seen_asset_ids: set[str] = set()

            for phrase in vocabulary:
                if not _matches_scene_text(phrase, scene_words):
                    continue

                resolution = resolve(phrase)
                if resolution.confidence < _MIN_CONFIDENCE:
                    continue
                if resolution.asset_id in seen_asset_ids:
                    continue

                seen_asset_ids.add(resolution.asset_id)
                resolved_for_stem.append(
                    {
                        "capability": resolution.capability,
                        "asset_id": resolution.asset_id,
                        "backend": resolution.backend,
                        "adapter": resolution.adapter,
                        "confidence": resolution.confidence,
                        "rationale": resolution.rationale,
                        "constraints": dict(resolution.constraints),
                    }
                )

            if resolved_for_stem:
                requirements[str(entry.stem)] = resolved_for_stem

        context.visual_requirements = requirements

        from ....visual_registry import logging_ as visual_logging

        visual_logging.write_jsonl(context.project_dir)

        return context
