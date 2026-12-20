"""The renderer-independent Scene Intermediate Representation.

A standalone, optional IR: ``Scene``/``SceneObjectSpec`` describe *what* a
scene contains (objects, animations, camera, complexity budget) without
committing to Manim source text. Nothing in the existing harness pipeline is
required to produce or consume this yet -- it exists so a planner (or a
human, or a test, or the Roman Space Telescope example) can describe a scene
declaratively and deterministically compile it down to the
``build_object(...)`` construction lines a generated Manim scene uses.

Modeled after ``harness/construction_ir.py``'s validation discipline
(explicit ``validate()``, no silent coercion) but kept independent of the
harness package so ``prompt2render.objects`` has no import-time dependency
on ``prompt2render.harness`` -- this module is imported by generated code
running inside the Manim render subprocess, which must stay lightweight.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any

from .budget import ComplexityBudget
from .registry import get_registry


@dataclass
class SceneObjectSpec:
    """One object placed in a scene: a stable id, a registered kind, params.

    ``position``, if set, is a plain ``(x, y, z)`` scene-unit offset applied
    after construction (``.move_to(position)``) -- kept separate from
    ``params`` since it is a placement concern, not an object parameter, and
    every registered object supports it identically.
    """

    id: str
    kind: str
    params: dict[str, Any] = field(default_factory=dict)
    position: tuple[float, float, float] | None = None


@dataclass
class Scene:
    """A renderer-independent description of one scene's content.

    ``animations``/``transitions`` are free-text choreography hints (e.g.
    ``"zoom_out"``, ``"activate_lensing"``) -- this IR does not itself
    compile choreography (the harness's existing motion-op vocabulary in
    ``harness/motion.py`` already owns that for the generator's compiled
    path); ``compile_scene`` below only emits object construction lines.
    """

    duration: float
    narration: str = ""
    objects: list[SceneObjectSpec] = field(default_factory=list)
    animations: list[str] = field(default_factory=list)
    camera: dict[str, Any] = field(default_factory=dict)
    transitions: list[str] = field(default_factory=list)
    constraints: dict[str, Any] = field(default_factory=dict)
    complexity_budget: str = ComplexityBudget.MEDIUM.value

    def validate(self) -> list[str]:
        """Return a list of validation errors. Never raises."""
        errors: list[str] = []

        if not isinstance(self.duration, (int, float)) or isinstance(self.duration, bool):
            errors.append(f"duration must be a number, got {self.duration!r}")
        elif not math.isfinite(self.duration) or self.duration <= 0:
            errors.append(f"duration must be a positive finite number, got {self.duration!r}")

        try:
            ComplexityBudget(str(self.complexity_budget).upper())
        except ValueError:
            errors.append(
                f"complexity_budget {self.complexity_budget!r} is not one of "
                f"{[b.value for b in ComplexityBudget]}"
            )

        registry = get_registry()
        seen_ids: set[str] = set()
        for obj in self.objects:
            if not obj.id:
                errors.append("object has an empty id")
            elif obj.id in seen_ids:
                errors.append(f"duplicate object id {obj.id!r}")
            else:
                seen_ids.add(obj.id)
            if not registry.has(obj.kind):
                errors.append(
                    f"unknown object kind {obj.kind!r} (id={obj.id!r}); "
                    f"known domains: {', '.join(registry.domains()) or '(none registered)'}"
                )

        return errors

    def to_dict(self) -> dict[str, Any]:
        return {
            "duration": self.duration,
            "narration": self.narration,
            "objects": [asdict(o) for o in self.objects],
            "animations": list(self.animations),
            "camera": dict(self.camera),
            "transitions": list(self.transitions),
            "constraints": dict(self.constraints),
            "complexity_budget": self.complexity_budget,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Scene":
        objects = [
            SceneObjectSpec(
                id=o["id"],
                kind=o["kind"],
                params=dict(o.get("params", {})),
                position=tuple(o["position"]) if o.get("position") is not None else None,
            )
            for o in data.get("objects", [])
        ]
        return cls(
            duration=data["duration"],
            narration=data.get("narration", ""),
            objects=objects,
            animations=list(data.get("animations", [])),
            camera=dict(data.get("camera", {})),
            transitions=list(data.get("transitions", [])),
            constraints=dict(data.get("constraints", {})),
            complexity_budget=data.get("complexity_budget", ComplexityBudget.MEDIUM.value),
        )


def compile_scene(scene: Scene) -> list[str]:
    """Deterministically emit ``self.<id> = build_object("<kind>", ...)`` lines.

    Raises :class:`ValueError` if ``scene.validate()`` reports any error --
    this function never emits code for an invalid scene.
    """
    errors = scene.validate()
    if errors:
        raise ValueError("invalid Scene: " + "; ".join(errors))

    lines = []
    for obj in scene.objects:
        arg_parts = [f"{key}={value!r}" for key, value in obj.params.items()]
        arg_parts.append(f"_budget={scene.complexity_budget!r}")
        args = ", ".join(arg_parts)
        line = f"self.{obj.id} = build_object({obj.kind!r}, {args})"
        if obj.position is not None:
            line += f".move_to({tuple(obj.position)!r})"
        lines.append(line)
    return lines
