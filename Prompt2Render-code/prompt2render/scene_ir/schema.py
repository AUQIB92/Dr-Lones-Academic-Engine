"""Scene IR v1 schema: strict, versioned, renderer-independent.

Covers spec section 5: what/why, timing, objects, relationships,
animations, camera, lighting, equations, labels, assets, renderer hints,
transitions, narration sync, composition, visual importance.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any

SCHEMA_VERSION = "1.0"

VALID_RENDERERS = ("auto", "manim", "manim3d", "threejs", "hybrid", "asset",
                   "atlas", "blender")
VALID_ANIMATION_TYPES = (
    "reveal", "fade", "particle_flow", "signal", "orbit_reveal",
    "push_in", "highlight", "transform", "trace", "hold",
)
VALID_OVERLAY_TYPES = ("mathtex", "label", "caption", "arrow", "badge")
VALID_CAMERA_TYPES = (
    "static", "push_in", "pull_out", "orbit", "slow_orbit", "arc",
    "dolly", "fly_through", "focus", "follow", "look_at", "parallax",
    "reveal", "macro", "wide", "over_the_shoulder",
)
VALID_ASSET_TYPES = ("svg", "lottie", "rive", "png", "jpg", "video", "gltf",
                     "glb", "blend")
VALID_ACCURACY = ("conceptual", "mathematical", "physical", "simplified")


@dataclass
class ObjectSpec:
    id: str
    type: str
    role: str = ""
    params: dict[str, Any] = field(default_factory=dict)
    importance: float = 0.5
    label: str = ""


@dataclass
class AnimationSpec:
    type: str
    start: float = 0.0
    end: float = 0.0
    detail: dict[str, Any] = field(default_factory=dict)

    def refs(self) -> list[str]:
        out = []
        for key in ("from", "to", "target", "object", "object_id"):
            value = self.detail.get(key)
            if isinstance(value, str) and value:
                out.append(value)
        return out


@dataclass
class OverlaySpec:
    type: str
    content: str = ""
    start: float = 0.0
    end: float = 0.0
    target: str = ""


@dataclass
class CameraSpec:
    type: str = "static"
    target: str = ""
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass
class AssetSpec:
    semantic_role: str
    type: str = "svg"
    style: str = "scientific"
    renderer: str = "auto"
    ref: str = ""


@dataclass
class TransitionSpec:
    type: str
    start: float = 0.0
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass
class NarrationSpec:
    text: str = ""
    start: float = 0.0
    end: float = 0.0
    emphasis_points: list[float] = field(default_factory=list)
    visual_cues: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class PedagogicalSpec:
    concept: str = ""
    prior_concept: str = ""
    visual_metaphor: str = ""
    abstraction_level: str = "concrete"
    key_visual: str = ""
    takeaway: str = ""
    accuracy: str = "conceptual"


@dataclass
class SceneIR:
    schema_version: str = SCHEMA_VERSION
    scene_id: str = ""
    duration: float = 0.0
    purpose: str = ""
    renderer: str = "auto"
    complexity: float = 0.5
    objects: list[ObjectSpec] = field(default_factory=list)
    animations: list[AnimationSpec] = field(default_factory=list)
    overlays: list[OverlaySpec] = field(default_factory=list)
    camera: CameraSpec = field(default_factory=CameraSpec)
    lighting: dict[str, Any] = field(default_factory=dict)
    assets: list[AssetSpec] = field(default_factory=list)
    transitions: list[TransitionSpec] = field(default_factory=list)
    narration: NarrationSpec = field(default_factory=NarrationSpec)
    composition: dict[str, Any] = field(default_factory=dict)
    pedagogy: PedagogicalSpec = field(default_factory=PedagogicalSpec)
    section: str = ""

    # -- validation (strict, never coerces, never raises) --
    def validate(self) -> list[str]:
        errors: list[str] = []
        if self.schema_version != SCHEMA_VERSION:
            errors.append(f"schema_version must be {SCHEMA_VERSION!r}, got {self.schema_version!r}")
        if not self.scene_id or not str(self.scene_id).strip():
            errors.append("scene_id must be a non-empty string")
        if (not isinstance(self.duration, (int, float)) or isinstance(self.duration, bool)
                or not math.isfinite(self.duration) or self.duration <= 0):
            errors.append(f"duration must be a positive finite number, got {self.duration!r}")
        if not self.purpose or not str(self.purpose).strip():
            errors.append("purpose must state why this visual exists (pedagogical intent)")
        if self.renderer not in VALID_RENDERERS:
            errors.append(f"renderer {self.renderer!r} must be one of {list(VALID_RENDERERS)}")
        if (not isinstance(self.complexity, (int, float)) or isinstance(self.complexity, bool)
                or not math.isfinite(self.complexity) or not 0.0 <= self.complexity <= 1.0):
            errors.append(f"complexity must be in [0,1], got {self.complexity!r}")

        seen: set[str] = set()
        for obj in self.objects:
            if not obj.id:
                errors.append("object has an empty id")
            elif obj.id in seen:
                errors.append(f"duplicate object id {obj.id!r}")
            else:
                seen.add(obj.id)
            if not obj.type:
                errors.append(f"object {obj.id!r} has an empty type")
            if (not isinstance(obj.importance, (int, float)) or isinstance(obj.importance, bool)
                    or not 0.0 <= obj.importance <= 1.0):
                errors.append(f"object {obj.id!r} importance must be in [0,1]")

        def _check_span(label: str, start: Any, end: Any) -> None:
            for name, value in (("start", start), ("end", end)):
                if (not isinstance(value, (int, float)) or isinstance(value, bool)
                        or not math.isfinite(value) or value < 0):
                    errors.append(f"{label} {name} must be a finite number >= 0")
                    return
            if end < start:
                errors.append(f"{label} end ({end}) < start ({start})")
            if isinstance(self.duration, (int, float)) and self.duration > 0:
                if start > self.duration or end > self.duration:
                    errors.append(f"{label} exceeds duration {self.duration}")

        for i, anim in enumerate(self.animations):
            label = f"animations[{i}] ({anim.type})"
            if anim.type not in VALID_ANIMATION_TYPES:
                errors.append(f"{label} unknown type {anim.type!r}")
            _check_span(label, anim.start, anim.end)
            for ref in anim.refs():
                if ref not in seen:
                    errors.append(f"{label} references unknown object {ref!r}")

        for i, overlay in enumerate(self.overlays):
            label = f"overlays[{i}] ({overlay.type})"
            if overlay.type not in VALID_OVERLAY_TYPES:
                errors.append(f"{label} unknown type {overlay.type!r}")
            if not overlay.content:
                errors.append(f"{label} has empty content")
            _check_span(label, overlay.start, overlay.end)
            if overlay.target and overlay.target not in seen:
                errors.append(f"{label} targets unknown object {overlay.target!r}")

        if self.camera.type not in VALID_CAMERA_TYPES:
            errors.append(f"camera type {self.camera.type!r} must be one of {list(VALID_CAMERA_TYPES)}")
        if self.camera.target and self.camera.target not in seen:
            errors.append(f"camera targets unknown object {self.camera.target!r}")

        for i, asset in enumerate(self.assets):
            label = f"assets[{i}]"
            if not asset.semantic_role:
                errors.append(f"{label} needs a semantic_role")
            if asset.type not in VALID_ASSET_TYPES:
                errors.append(f"{label} unknown type {asset.type!r}")

        for i, transition in enumerate(self.transitions):
            if not transition.type:
                errors.append(f"transitions[{i}] has an empty type")

        narration = self.narration
        if narration.text:
            _check_span("narration", narration.start, narration.end)
            for point in narration.emphasis_points:
                if not isinstance(point, (int, float)) or not math.isfinite(point):
                    errors.append(f"narration emphasis_point {point!r} must be finite")
                elif narration.end and not narration.start <= point <= narration.end:
                    errors.append(f"narration emphasis_point {point} outside narration span")

        if self.pedagogy.accuracy not in VALID_ACCURACY:
            errors.append(f"pedagogy.accuracy {self.pedagogy.accuracy!r} must be one of {list(VALID_ACCURACY)}")
        if not self.pedagogy.concept:
            errors.append("pedagogy.concept must name the concept being taught")
        if not self.pedagogy.takeaway:
            errors.append("pedagogy.takeaway must state the expected viewer takeaway")
        return errors

    # -- serialization --
    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "scene_id": self.scene_id,
            "duration": self.duration,
            "purpose": self.purpose,
            "renderer": self.renderer,
            "complexity": self.complexity,
            "objects": [asdict(o) for o in self.objects],
            "animations": [asdict(a) for a in self.animations],
            "overlays": [asdict(o) for o in self.overlays],
            "camera": asdict(self.camera),
            "lighting": dict(self.lighting),
            "assets": [asdict(a) for a in self.assets],
            "transitions": [asdict(t) for t in self.transitions],
            "narration": asdict(self.narration),
            "composition": dict(self.composition),
            "pedagogy": asdict(self.pedagogy),
            "section": self.section,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SceneIR":
        if not isinstance(data, dict):
            raise ValueError("SceneIR.from_dict requires a mapping")
        camera = data.get("camera") or {}
        narration = data.get("narration") or {}
        pedagogy = data.get("pedagogy") or {}
        return cls(
            schema_version=data.get("schema_version", SCHEMA_VERSION),
            scene_id=data.get("scene_id", ""),
            duration=data.get("duration", 0.0),
            purpose=data.get("purpose", ""),
            renderer=data.get("renderer", "auto"),
            complexity=data.get("complexity", 0.5),
            objects=[ObjectSpec(**o) for o in data.get("objects", [])],
            animations=[AnimationSpec(**a) for a in data.get("animations", [])],
            overlays=[OverlaySpec(**o) for o in data.get("overlays", [])],
            camera=CameraSpec(**camera) if isinstance(camera, dict) else CameraSpec(),
            lighting=dict(data.get("lighting", {}) or {}),
            assets=[AssetSpec(**a) for a in data.get("assets", [])],
            transitions=[TransitionSpec(**t) for t in data.get("transitions", [])],
            narration=NarrationSpec(**narration) if isinstance(narration, dict) else NarrationSpec(),
            composition=dict(data.get("composition", {}) or {}),
            pedagogy=PedagogicalSpec(**pedagogy) if isinstance(pedagogy, dict) else PedagogicalSpec(),
            section=data.get("section", ""),
        )


def load_scene_ir(data: dict[str, Any]) -> SceneIR:
    """Parse and strictly validate; raises ValueError with all errors."""
    scene = SceneIR.from_dict(data)
    errors = scene.validate()
    if errors:
        raise ValueError("invalid SceneIR v1: " + "; ".join(errors))
    return scene
