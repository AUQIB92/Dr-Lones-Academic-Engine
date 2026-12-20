"""Flat Prompt2Render plugin registry.

Each entry corresponds to one top-level plugin boundary. Pipeline ordering is
determined by declared dependencies/effects; dictionary order is only a stable
tie-breaker for the loader.

``repair_router`` is intentionally excluded from the ordinary pipeline. It is
an event subscriber and must be constructed through the dedicated loader path.
"""

from __future__ import annotations

from .chunker_scene import ChunkerScenePlugin
from .planner_llm import PlannerLlmPlugin
from .planner_script import (
    PlannerScriptPlugin,
    PlannerVisualPlugin,
)
from .pedagogy import (
    PlannerPedagogyPlugin,
    ReviserScriptPlugin,
    VerifierPedagogyPlugin,
)
from .verifier_storyboard import (
    VerifierStoryboardPlugin,
)
from .verifier_animation_ir import (
    VerifierAnimationIrPlugin,
)
from .planner_semantic import (
    PlannerSemanticPlugin,
)
from .planner_temporal import (
    PlannerTemporalPlugin,
)
from .planner_audio import PlannerAudioPlugin
from .retriever_manim_rag import (
    RetrieverManimRagPlugin,
)
from .planner_visual_requirements import (
    PlannerVisualRequirementsPlugin,
)
from .fetcher_assets import (
    FetcherAssetsPlugin,
)
from .verifier_semantic import (
    VerifierSemanticPlugin,
)
from .verifier_execution import (
    VerifierExecutionPlugin,
)
from .verifier_object_registry import (
    ObjectRegistryVerifierPlugin,
)
from .verifier_visual_registry import (
    VerifierVisualRegistryPlugin,
)
from .observer_visual import (
    ObserverVisualPlugin,
)
from .verifier_spatial import (
    VerifierSpatialPlugin,
)
from .verifier_layout import (
    VerifierLayoutPlugin,
)
from .verifier_motion import (
    VerifierMotionPlugin,
)
from .verifier_temporal_coverage import (
    VerifierTemporalCoveragePlugin,
)
from .verifier_lifecycle import (
    VerifierLifecyclePlugin,
)
from .verifier_temporal import (
    VerifierTemporalPlugin,
)
from .verifier_audio import (
    VerifierAudioPlugin,
)
from .renderer_manim import (
    GeneratorManimPlugin,
    RendererManimPlugin,
    RendererManimFinishPlugin,
    VerifierManimFinalQcPlugin,
)
from .feedback_hitl import FeedbackHitlPlugin
from .verifier_hitl_approval import VerifierHitlApprovalPlugin
from .repair_router import RepairRouterPlugin
from .pipeline_downstream import (
    GeneratorVoicePlugin,
    GeneratorAlignPlugin,
    GeneratorTimelinePlugin,
    RendererEncodePlugin,
    RendererFinishPlugin,
    GeneratorPublishPlugin,
    VerifierFinalQCPlugin,
)


# ---------------------------------------------------------------------------
# Ordinary pipeline
# ---------------------------------------------------------------------------

REGISTRY: dict[str, type] = {
    # ---------------------------------------------------------------
    # Planning
    # ---------------------------------------------------------------
    "chunker_scene": ChunkerScenePlugin,

    "planner_script": PlannerScriptPlugin,
    "planner_pedagogy": PlannerPedagogyPlugin,
    "reviser_script": ReviserScriptPlugin,

    "verifier_pedagogy": VerifierPedagogyPlugin,

    "planner_llm": PlannerLlmPlugin,
    "verifier_storyboard": VerifierStoryboardPlugin,
    "verifier_animation_ir": VerifierAnimationIrPlugin,
    "planner_semantic": PlannerSemanticPlugin,
    "planner_temporal": PlannerTemporalPlugin,

    "planner_visual": PlannerVisualPlugin,
    "planner_audio": PlannerAudioPlugin,

    "retriever_manim_rag": RetrieverManimRagPlugin,
    "planner_visual_requirements": PlannerVisualRequirementsPlugin,

    # Identify-then-fetch: real-world imagery (free keyless APIs) right
    # after the script is ready, before voice/generation start, so every
    # downstream step references exact manifest keys. Advisory only.
    "fetcher_assets": FetcherAssetsPlugin,

    # ---------------------------------------------------------------
    # Generation
    # ---------------------------------------------------------------
    # generator_code (the SceneKit/matplotlib scene generator) was removed
    # along with renderer_stills: Manim is the only code generator now. Its
    # plugin module, its `renderer_stills` counterpart and scenekit.py/stills.py
    # are deleted, not merely disabled.
    "generator_manim": GeneratorManimPlugin,

    # ---------------------------------------------------------------
    # Pre-render verification
    # ---------------------------------------------------------------
    "verifier_execution": VerifierExecutionPlugin,
    "verifier_object_registry": ObjectRegistryVerifierPlugin,
    "verifier_visual_registry": VerifierVisualRegistryPlugin,

    # ---------------------------------------------------------------
    # Rendering
    # ---------------------------------------------------------------
    "renderer_manim": RendererManimPlugin,

    # ---------------------------------------------------------------
    # Post-generation / rendered verification
    # ---------------------------------------------------------------
    "verifier_semantic": VerifierSemanticPlugin,
    # Tier 3 Phase 11 (F3/F4): populates RenderArtifact.audit for Manim
    # stems before verifier_spatial reads it -- REGISTRY dict order is the
    # tie-break that guarantees this ordering (see loader.resolve_order's
    # own docstring), the same mechanism the rest of this section already
    # relies on.
    "observer_visual": ObserverVisualPlugin,
    "verifier_spatial": VerifierSpatialPlugin,
    "verifier_layout": VerifierLayoutPlugin,
    # Tier 3 Phase 12: reads RenderArtifact.motion, also populated by
    # observer_visual above -- same dict-order dependency as verifier_spatial.
    "verifier_motion": VerifierMotionPlugin,
    # Temporal coverage + static-scene detection (spec sections 18-20):
    # reads storyboard motion ops and samples rendered frames. Disabled by
    # default like verifier_motion; enable deliberately per run.
    "verifier_temporal_coverage": VerifierTemporalCoveragePlugin,
    "verifier_lifecycle": VerifierLifecyclePlugin,
    "verifier_temporal": VerifierTemporalPlugin,
    "verifier_audio": VerifierAudioPlugin,

    # ---------------------------------------------------------------
    # Human feedback
    # ---------------------------------------------------------------
    "feedback_hitl": FeedbackHitlPlugin,
    # Tier 4 (HUMAN_APPROVAL mode): disabled by default, toggled by
    # --hitl-mode human_approval. See its own docstring for why its default
    # gate is a deliberate exception to this migration's usual
    # advisory-first posture.
    "verifier_hitl_approval": VerifierHitlApprovalPlugin,

    # ---------------------------------------------------------------
    # Downstream production
    # ---------------------------------------------------------------
    "generator_voice": GeneratorVoicePlugin,
    "generator_align": GeneratorAlignPlugin,
    "generator_timeline": GeneratorTimelinePlugin,

    "renderer_encode": RendererEncodePlugin,
    "renderer_finish": RendererFinishPlugin,

    "renderer_manim_finish": RendererManimFinishPlugin,
    "verifier_manim_final_qc": VerifierManimFinalQcPlugin,

    "generator_publish": GeneratorPublishPlugin,
    "verifier_final_qc": VerifierFinalQCPlugin,

    # ---------------------------------------------------------------
    # Event-driven repair infrastructure
    # ---------------------------------------------------------------
    #
    # Kept in REGISTRY so the loader can discover the class, but excluded
    # from ordinary topological execution by NON_PIPELINE below.
    "repair_router": RepairRouterPlugin,
}


# ---------------------------------------------------------------------------
# Non-pipeline plugins
# ---------------------------------------------------------------------------

#: Plugins that are discoverable but are not executed by the normal DAG.
NON_PIPELINE: frozenset[str] = frozenset(
    {
        "repair_router",
    }
)


# ---------------------------------------------------------------------------
# Registry invariants
# ---------------------------------------------------------------------------

def validate_registry() -> None:
    """Validate structural registry invariants.

    Called by the loader/tests rather than at import time so importing the
    package cannot unexpectedly terminate a CLI invocation.
    """

    if not NON_PIPELINE.issubset(
        REGISTRY
    ):
        missing = sorted(
            NON_PIPELINE - REGISTRY.keys()
        )

        raise RuntimeError(
            "NON_PIPELINE contains unregistered "
            f"plugins: {missing}"
        )

    duplicate_classes: dict[type, list[str]] = {}

    for name, plugin_cls in REGISTRY.items():
        duplicate_classes.setdefault(
            plugin_cls,
            [],
        ).append(name)

    # Duplicate classes are allowed only when they intentionally provide
    # separate compatibility names. Keep the check informational rather than
    # rejecting the registry because PlannerScript/PlannerVisual are separate
    # classes and no accidental alias should silently enter the registry.
    accidental = {
        cls: names
        for cls, names in duplicate_classes.items()
        if len(names) > 1
        and cls.__name__
        not in {
            "PlannerScriptPlugin",
            "PlannerVisualPlugin",
        }
    }

    if accidental:
        raise RuntimeError(
            "Multiple registry names point to the same "
            f"plugin class: {accidental}"
        )


def pipeline_registry() -> dict[str, type]:
    """Return only plugins participating in normal DAG execution."""

    return {
        name: plugin_cls
        for name, plugin_cls in REGISTRY.items()
        if name not in NON_PIPELINE
    }


__all__ = [
    "REGISTRY",
    "NON_PIPELINE",
    "pipeline_registry",
    "validate_registry",
]