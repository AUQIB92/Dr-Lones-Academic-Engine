"""Pluggable finding-type -> repair-target routing policy.

The routing policy is deliberately separate from ``repair_router`` so the
repair strategy is inspectable, testable, and replaceable.

A policy receives a normalized finding dictionary and returns target plugin
names in execution order.

The default policy supports both the SceneKit and Manim backends: the repair
router may alias ``generator_code`` to ``generator_manim`` when the latter is
the active backend.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from copy import deepcopy
from typing import Any


class RoutingPolicy(ABC):
    """Abstract routing strategy."""

    @abstractmethod
    def decide(
        self,
        finding: dict[str, Any],
    ) -> list[str]:
        """Return repair target plugin names in call order.

        Expected finding fields include:

        - scene_id
        - finding_type
        - mismatch_subtype
        - category
        - severity
        - diagnostic_message/detail
        - source_plugin
        """
        raise NotImplementedError


class StaticTableRoutingPolicy(RoutingPolicy):
    """Deterministic, inspectable routing table.

    The table is intentionally data-driven rather than buried in the repair
    router. This makes the routing policy easy to test, log, compare, and
    replace with a learned or configurable policy later.

    ``generator_code`` is the canonical code-generation target. The repair
    router transparently maps it to ``generator_manim`` when Manim is the
    active backend.
    """

    DEFAULT_TABLE: dict[str, list[str]] = {
        "semantic_mismatch": ["generator_code"],
        "execution_failure": ["generator_code"],
        "spatial_conflict": ["generator_code"],
        # Tier 3 Phase 12: verifier_motion's finding -- rendered pixels
        # barely changed where a non-hold state's motion op was supposed to
        # execute. Same repair action as spatial_conflict: regenerate the
        # code.
        "motion_absence": ["generator_code"],
        # Temporal coverage (spec section 20): a long scene with almost no
        # planned beats, or a rendered clip whose pixels barely move. Repair
        # the temporal structure (more animation events) -- do NOT switch
        # renderers; a static three.js scene is still a bad scene.
        "temporal_coverage_gap": ["generator_code"],
        "static_scene": ["generator_code"],
        "lifecycle_violation": ["generator_code"],
        "temporal_mismatch": ["generator_code"],
        "manim_crash": ["generator_code"],
        "stills_render_failure": ["generator_code"],
        "pedagogy_review": ["reviser_script"],
        # A planner-stage repair only rewrites the storyboard; it does NOT
        # regenerate the scene code artifact. Without a following code
        # generation step, the candidate has no .py on disk, so
        # verifier_execution's pre-flight "generated scene artifact is
        # missing" check fails the candidate (execution_failure, BLOCKING)
        # and the repair is regression-rejected -- see semantic_plan_failure
        # below for the identical failure mode. Append generator_code so the
        # storyboard fix is turned into a real, renderable scene artifact
        # before render/verify run.
        "storyboard_failure": ["planner_llm", "generator_code"],
        "feedback_hitl": ["generator_code"],
        # Phase 3 (docs/ARCHITECTURE_AUDIT.md SS17): distinct from
        # storyboard_failure -- planner_llm doesn't know about CONTEXT/
        # ANTICIPATION/ACTION/CONSEQUENCE/HOLD phase tagging, so a semantic
        # plan failure must route to the plugin that actually owns that
        # repair action.
        #
        # A planner-stage repair only rewrites the plan (semantic_ir); it does
        # NOT regenerate the scene code artifact. Without a following code
        # generation step, the candidate has no .py on disk, so
        # verifier_execution's pre-flight "generated scene artifact is missing"
        # check fails the candidate (execution_failure, BLOCKING) and the
        # repair is regression-rejected -- leaving accepted at 0 and no scene
        # ever passing once it lands in the candidate folder. Append
        # generator_code so the planner fix is turned into a real,
        # renderable scene artifact before render/verify run.
        "semantic_plan_failure": ["planner_semantic", "generator_code"],
        # Layout taxonomy -- diagnosis-driven routing for geometric defects
        "layout_violation": ["generator_code"],
        "layout_warning": ["generator_code"],
        "layout_audit": ["generator_code"],
        "spatial_audit": ["generator_code"],
        "caption_collision": ["generator_code"],
        "caption_overflow": ["generator_code"],
        "layout_overflow": ["generator_code"],
        "text_overflow": ["generator_code"],
        "text_overlap": ["generator_code"],
        "crowding": ["generator_code"],
        "overlap": ["generator_code"],
        "out_of_bounds": ["generator_code"],
        # Deterministic preflight classes (Phase 18): code-local repairs
        "undefined_identifier": ["generator_code"],
        "undefined_method": ["generator_code"],
        "invalid_manim_api": ["generator_code"],
        "execution_trace_failure": ["generator_code"],
        # Content/temporal classes named by the evidence taxonomy
        "missing_visual_concept": ["generator_code"],
        "timing_mismatch": ["generator_code"],
    }

    #: Post-render VLM findings are routed back to the verifier that owns
    #: the corresponding Finding category. The verifier then decides what
    #: precise finding/repair information to emit.
    #:
    #: RESERVED -- no plugin emits ``vlm_post_render_defect`` today. This is
    #: deliberately kept rather than deleted: it is the repair destination
    #: for closed-loop visual grounding (sampling rendered frames and
    #: comparing observed object state against intended state), which has no
    #: implementation yet. A producer must set
    #: ``finding_type="vlm_post_render_defect"`` and a ``category`` drawn
    #: from the keys below; an unlisted category routes nowhere (``[]``).
    #: Until such a producer exists this table is exercised only by
    #: ``tests/harness/test_repair_router.py``.
    VLM_CATEGORY_ROUTE: dict[str, list[str]] = {
        "SPATIAL": ["verifier_spatial"],
        "LAYOUT": ["verifier_layout"],
        "TEMPORAL": ["verifier_lifecycle"],
        "SEMANTIC": ["verifier_semantic"],
        "AUDIO": ["verifier_audio"],
    }

    #: Explicit subtype routes for audio/visual mismatches.
    AUDIO_VISUAL_ROUTE: dict[str, list[str]] = {
        "narration_wrong": ["planner_audio"],
        "visual_wrong": ["generator_code"],
        "unclear": [
            "generator_code",
            "planner_audio",
        ],
    }

    def __init__(
        self,
        table: dict[str, list[str]] | None = None,
    ):
        # Deep-copy the supplied/default table so callers cannot accidentally
        # mutate the class-level routing policy.
        source = (
            table
            if table is not None
            else self.DEFAULT_TABLE
        )

        self.table: dict[str, list[str]] = {
            str(finding_type): [
                str(target)
                for target in targets
                if str(target).strip()
            ]
            for finding_type, targets in deepcopy(
                source
            ).items()
            if isinstance(targets, (list, tuple))
        }

    def decide(
        self,
        finding: dict[str, Any],
    ) -> list[str]:
        """Resolve repair targets deterministically."""

        if not isinstance(
            finding,
            dict,
        ):
            return []

        finding_type = str(
            finding.get(
                "finding_type",
                "",
            )
        ).strip()

        if not finding_type:
            return []

        # --------------------------------------------------------------
        # Audio/visual mismatch
        # --------------------------------------------------------------

        if finding_type == "audio_visual_mismatch":
            subtype = str(
                finding.get(
                    "mismatch_subtype",
                    "unclear",
                )
            ).strip().lower()

            targets = self.AUDIO_VISUAL_ROUTE.get(
                subtype
            )

            if targets is None:
                targets = self.AUDIO_VISUAL_ROUTE[
                    "unclear"
                ]

            return self._unique_targets(
                targets
            )

        # --------------------------------------------------------------
        # Post-render VLM defect
        # --------------------------------------------------------------

        if finding_type == "vlm_post_render_defect":
            category = str(
                finding.get(
                    "category",
                    "",
                )
            ).strip().upper()

            return self._unique_targets(
                self.VLM_CATEGORY_ROUTE.get(
                    category,
                    [],
                )
            )

        # --------------------------------------------------------------
        # Direct table lookup
        # --------------------------------------------------------------

        return self._unique_targets(
            self.table.get(
                finding_type,
                [],
            )
        )

    @staticmethod
    def _unique_targets(
        targets: list[str] | tuple[str, ...],
    ) -> list[str]:
        """Preserve routing order while removing duplicates/empty targets."""

        return list(
            dict.fromkeys(
                str(target).strip()
                for target in targets
                if str(target).strip()
            )
        )

    def explain(
        self,
        finding: dict[str, Any],
    ) -> dict[str, Any]:
        """Return an inspectable explanation of the routing decision.

        Useful for logs, experiments, and the methods/evaluation section of
        the project without changing the routing behaviour.
        """

        finding_type = str(
            finding.get(
                "finding_type",
                "",
            )
        ).strip()

        targets = self.decide(
            finding
        )

        return {
            "finding_type": finding_type,
            "mismatch_subtype": finding.get(
                "mismatch_subtype"
            ),
            "category": finding.get(
                "category"
            ),
            "targets": targets,
        }

    def as_dict(self) -> dict[str, Any]:
        """Return a serializable representation of this policy."""

        return {
            "type": self.__class__.__name__,
            "table": deepcopy(
                self.table
            ),
            "audio_visual_route": deepcopy(
                self.AUDIO_VISUAL_ROUTE
            ),
            "vlm_category_route": deepcopy(
                self.VLM_CATEGORY_ROUTE
            ),
        }