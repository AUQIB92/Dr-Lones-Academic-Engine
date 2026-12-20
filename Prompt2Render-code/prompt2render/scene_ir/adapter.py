"""Adapter: existing planner / harness state -> Scene IR v1.

Existing Manim workflow is untouched; this only *describes* the same scene
declaratively so future renderers can consume it.
"""
from __future__ import annotations

from typing import Any

from .capabilities import suggest_renderer
from .schema import (
    AnimationSpec,
    AssetSpec,
    CameraSpec,
    NarrationSpec,
    ObjectSpec,
    OverlaySpec,
    PedagogicalSpec,
    SceneIR,
    TransitionSpec,
)


def from_planner_brief(
    scene_id: str,
    title: str = "",
    anim_brief: str = "",
    narration: str = "",
    duration: float = 8.0,
    section: str = "",
    kind: str = "",
    complexity: float = 0.5,
) -> SceneIR:
    """Build a minimal valid SceneIR from a script.md section brief."""
    concept = title or scene_id
    scene = SceneIR(
        scene_id=scene_id,
        duration=float(duration),
        purpose=f"Explain {concept}: {anim_brief}".strip(),
        renderer="auto",
        complexity=float(complexity),
        objects=[
            ObjectSpec(id="subject", type="diagram_node", role="subject",
                       params={"label": concept}, importance=0.9, label=concept),
        ],
        animations=[
            AnimationSpec(type="reveal", start=0.0,
                          end=min(float(duration), 2.0),
                          detail={"target": "subject"}),
        ],
        overlays=[],
        camera=CameraSpec(type="static", target="subject"),
        narration=NarrationSpec(text=narration, start=0.0, end=float(duration)),
        pedagogy=PedagogicalSpec(
            concept=concept,
            visual_metaphor=anim_brief,
            key_visual="subject",
            takeaway=f"Understand {concept}",
        ),
        section=section,
    )
    # Suggest (not force) the simplest capable renderer as a hint.
    scene.composition = {"renderer_hint": suggest_renderer(kind, float(complexity))}
    return scene


def from_harness_scene(entry: Any, narration_text: str = "",
                       duration: float = 8.0) -> SceneIR:
    """Adapt a harness ScenePlanEntry (stem/title/anim) to Scene IR."""
    stem = str(getattr(entry, "stem", "scene"))
    title = str(getattr(entry, "title", stem))
    anim = str(getattr(entry, "anim", ""))
    index = getattr(entry, "index", 0)
    return from_planner_brief(
        scene_id=f"scene_{stem}",
        title=title,
        anim_brief=anim,
        narration=narration_text,
        duration=duration,
        section=stem,
        complexity=0.4,
    )


def from_legacy_object_scene(legacy: Any) -> SceneIR:
    """Adapt the pre-existing objects.Scene (renderer-independent) to SceneIR v1."""
    objects = [
        ObjectSpec(id=o.id, type=o.kind, params=dict(o.params),
                   importance=0.5)
        for o in getattr(legacy, "objects", [])
    ]
    animations = [
        AnimationSpec(type="reveal", start=0.0,
                      end=float(getattr(legacy, "duration", 8.0)),
                      detail={"hint": hint})
        for hint in getattr(legacy, "animations", [])
    ]
    return SceneIR(
        scene_id="legacy_scene",
        duration=float(getattr(legacy, "duration", 8.0)),
        purpose="Legacy object scene carried into Scene IR v1",
        renderer="manim",
        complexity=0.4,
        objects=objects,
        animations=animations,
        camera=CameraSpec(type="static"),
        narration=NarrationSpec(text=getattr(legacy, "narration", "")),
        pedagogy=PedagogicalSpec(
            concept="legacy", takeaway="Preserve existing object-scene behavior"),
    )


def scene_ir_to_legacy_dict(scene: SceneIR) -> dict[str, Any]:
    """Lossy export back to the legacy objects.Scene dict shape (compat)."""
    return {
        "duration": scene.duration,
        "narration": scene.narration.text,
        "objects": [
            {"id": o.id, "kind": o.type, "params": dict(o.params)}
            for o in scene.objects
        ],
        "animations": [a.detail.get("hint", a.type) for a in scene.animations],
        "camera": {"type": scene.camera.type, "target": scene.camera.target},
        "transitions": [t.type for t in scene.transitions],
        "constraints": {},
        "complexity_budget": "MEDIUM",
    }
