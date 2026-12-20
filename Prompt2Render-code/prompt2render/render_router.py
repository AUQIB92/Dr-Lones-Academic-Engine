"""Capability-driven renderer routing: intent -> requirements -> best renderer.

Pipeline-facing router (no harness imports -- usable from ``scenes.py``,
the ``render`` CLI, and unit tests). Harness stays authoritative: this
module only *decides*; generation, rendering, and validation still run
through the existing plugins.

Routing happens BEFORE renderer-specific code generation::

    storyboard brief + narration
        -> VisualRequirements (deterministic classifier)
        -> RendererRouter.select (capability matrix + availability)
        -> RoutingDecision (renderer, confidence, reasons)
        -> renderer-specific generator

Signals describe VISUAL PROPERTIES (trajectories, particles, equations,
camera moves), never bare topic nouns: a section *about* black holes that
only derives equations routes to MANIM, while one that follows photon
trajectories through curved spacetime routes to THREEJS/HYBRID.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

#: MANIM is the single primary renderer for 2D (Scene) and 3D (native
#: ThreeDScene). ``manim3d`` is a deprecated alias that resolves to ``manim``
#: with 3D mode forced at compile time -- never a separate pipeline.
#: ``matplotlib``/``scenekit`` were removed: that renderer drew one static PNG
#: per beat and joined them with cross-dissolves, and it is no longer shipped.
ALL_RENDERERS = ("manim", "manim3d", "threejs", "hybrid",
                 "atlas", "blender")
PRIMARY_RENDERER = "manim"
MANIM3D_ALIAS = "manim3d"

LEGACY_RENDERERS = ("manim",)


def normalize_renderer(name: str | None) -> str:
    """Map the deprecated ``manim3d`` alias to the primary ``manim``."""
    norm = str(name or "").strip().lower()
    if norm == MANIM3D_ALIAS:
        return PRIMARY_RENDERER
    return norm


def is_manim_family(name: str | None) -> bool:
    return str(name or "").strip().lower() in (PRIMARY_RENDERER, MANIM3D_ALIAS)


# ---------------------------------------------------------------------------
# Visual requirements
# ---------------------------------------------------------------------------

@dataclass
class VisualRequirements:
    """Structured per-scene visual requirements, each axis 0..1."""

    mathematical_content: float = 0.0
    equations_overlay: float = 0.0
    diagram_2d: float = 0.0
    spatial_depth: float = 0.0
    dynamic_particles: float = 0.0
    complex_3d_geometry: float = 0.0
    camera_motion: float = 0.0
    cinematic: float = 0.0
    photoreal_3d: float = 0.0
    signals: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "mathematical_content": self.mathematical_content,
            "equations_overlay": self.equations_overlay,
            "diagram_2d": self.diagram_2d,
            "spatial_depth": self.spatial_depth,
            "dynamic_particles": self.dynamic_particles,
            "complex_3d_geometry": self.complex_3d_geometry,
            "camera_motion": self.camera_motion,
            "cinematic": self.cinematic,
            "photoreal_3d": self.photoreal_3d,
            "signals": list(self.signals),
        }


# Weighted visual-property phrases. Each entry: (axis, weight, phrases).
# Deliberately visual (what is SHOWN), not topical (what it is ABOUT).
_SIGNAL_TABLE: tuple[tuple[str, float, tuple[str, ...]], ...] = (
    ("mathematical_content", 1.0, (
        "equation", "derivation", "formula", "matrix", "matrices",
        "theorem", "symbolic", "mathematical", "calculate", "calculation",
        "compute", "algebra", "eigen", "fourier", "integral",
        "differential", "metric tensor", "schwarzschild metric",
        "geodesic equation", "deflection angle", "mathematics",
    )),
    ("equations_overlay", 1.0, (
        "equation", "formula", "overlay", "annotat", "label", "mathtex",
        "expression", "derive", "symbol",
    )),
    ("diagram_2d", 1.0, (
        "diagram", "graph", "chart", "plot", "schematic", "flowchart",
        "compare", "table", "2d", "steps", "algorithm", "walkthrough",
    )),
    ("spatial_depth", 1.0, (
        "3d", "three-dimension", "spatial", "orbit", "trajectory",
        "photon", "light ray", "ray tracing", "curved spacetime",
        "curvature", "surface", "volume", "field", "dimension",
        "environment", "world", "spacetime", "photon sphere",
        "event horizon", "einstein ring", "light cone", "embedding",
        "depth", "plane", "curved",
        "vortex", "vortex tube", "fluid", "blowup", "singularity",
        "vorticity", "turbulence", "streamline", "incompressible",
    )),
    ("dynamic_particles", 1.0, (
        "particle", "photon", "flow", "stream", "propagat", "signal",
        "pulse", "trajector", "orbit", "ray", "deflect", "bend",
        "vortex", "vortex tube", "fluid", "blowup", "vorticity",
        "turbulence", "streamline",
    )),
    ("complex_3d_geometry", 1.0, (
        "surface", "mesh", "parametric", "manifold", "coordinate system",
        "vector field", "geometry", "topology", "torus", "photon sphere",
        "event horizon", "embedding diagram", "3d geometry",
        "vortex tube", "fluid field", "vorticity", "blowup", "singularity",
        "streamline", "incompressible",
    )),
    ("camera_motion", 1.0, (
        "camera", "orbit", "fly", "dolly", "zoom", "reveal", "travel",
        "perspective", "pull back", "push in",
    )),
    ("cinematic", 1.0, (
        "cinematic", "immersive", "dramatic", "breathtaking", "vast",
        "scale", "environment", "visualization",
    )),
    ("photoreal_3d", 1.0, (
        "photoreal", "photorealistic", "realistic", "lifelike", "render",
        "cutaway", "exploded view", "macro", "metal material", "material",
        "machined", "assembly", "hardware", "refrigerator", "cryostat",
        "dewar", "chip", "sensor", "apparatus", "laboratory", "depth of field",
        "physically plausible", "photo", "camera orbit",
    )),
)


def classify_requirements(brief: str = "", narration: str = "",
                          title: str = "") -> VisualRequirements:
    """Deterministically score a section's visual requirements.

    No LLM, no quota: weighted phrase hits over the storyboard brief plus
    narration/title context, normalized per axis. Every score carries its
    matched signals so the decision is auditable.
    """
    text = f"{title}\n{brief}\n{narration}".lower()
    req = VisualRequirements()
    for axis, weight, phrases in _SIGNAL_TABLE:
        hits: list[str] = []
        for phrase in phrases:
            if phrase in text:
                hits.append(phrase)
        score = min(1.0, len(set(hits)) * 0.4 * weight)
        setattr(req, axis, round(score, 2))
        for hit in sorted(set(hits))[:4]:
            req.signals.append(f"{axis}:{hit}")
    return req


# ---------------------------------------------------------------------------
# Capability matrix (declarative)
# ---------------------------------------------------------------------------

CAPABILITY_MATRIX: dict[str, dict[str, Any]] = {
    "manim": {
        "summary": (
            "PRIMARY renderer: precise 2D (Scene) plus native 3D "
            "(ThreeDScene): equations, diagrams, transforms, surfaces, "
            "volumes, trajectories, coordinate systems, orbit/dolly/zoom "
            "camera. Scene-level 2D/3D is auto-selected per scene."
        ),
        "strong": [
            "mathematical_content", "equations_overlay", "diagram_2d",
            "spatial_depth", "complex_3d_geometry", "camera_motion",
        ],
        "weak": ["dynamic_particles", "cinematic"],
        "needs_tool": "manim",
    },
    # Deprecated alias: same unified Manim pipeline, kept only so old
    # configs/routes/tests resolve. Auto-routing never prefers it over
    # "manim" (see _score); explicit requests normalize to "manim".
    "manim3d": {
        "summary": "DEPRECATED alias for manim 3D mode (ThreeDScene via the "
                   "unified Manim pipeline, not a separate renderer)",
        "strong": ["mathematical_content", "spatial_depth",
                   "complex_3d_geometry", "camera_motion"],
        "weak": ["cinematic", "dynamic_particles"],
        "needs_tool": "manim",
    },
    "threejs": {
        "summary": "cinematic spatial 3D: particles, environments, camera",
        "strong": ["spatial_depth", "dynamic_particles",
                   "complex_3d_geometry", "camera_motion", "cinematic"],
        "weak": ["mathematical_content", "equations_overlay"],
        "needs_tool": "playwright",
    },
    "hybrid": {
        "summary": "three.js world plus manim mathematical overlay, composited",
        "strong": ["mathematical_content", "spatial_depth",
                   "equations_overlay", "cinematic"],
        "weak": [],
        "needs_tool": "playwright+manim",
    },
    "blender": {
        "summary": (
            "photorealistic 3D: physically-lit hardware, assemblies, "
            "cutaways, molecules and lab environments rendered in Blender "
            "(raytraced frames composited to clip)."
        ),
        "strong": ["photoreal_3d", "spatial_depth", "complex_3d_geometry",
                   "camera_motion", "cinematic"],
        "weak": ["mathematical_content", "equations_overlay", "diagram_2d"],
        "needs_tool": "blender",
    },
}


# ---------------------------------------------------------------------------
# Tool availability
# ---------------------------------------------------------------------------

_tool_cache: dict[str, bool] = {}


def tool_available(name: str) -> bool:
    """Whether a renderer tool dependency is importable/present (cached)."""
    if name in _tool_cache:
        return _tool_cache[name]
    ok = False
    try:
        if name == "manim":
            import manim  # noqa: F401
            ok = True
        elif name == "playwright":
            import playwright  # noqa: F401
            ok = True
        elif name == "ffmpeg":
            import shutil
            ok = shutil.which("ffmpeg") is not None
        elif name == "blender":
            from . import cfg as _cfg
            ok = bool(_cfg.blender_cmd())
    except Exception:
        ok = False
    _tool_cache[name] = ok
    return ok


def detect_availability() -> dict[str, bool]:
    """Per-renderer readiness (STEP 12 preflight data)."""
    manim_ok = tool_available("manim")
    tj_ok = tool_available("playwright") and tool_available("ffmpeg")
    import pathlib as _pl
    atlas_ok = tj_ok and (_pl.Path(__file__).resolve().parent.parent
                          / "assets" / "human-atlas" / "atlas.json").exists()
    return {
        "manim": manim_ok,
        "manim3d": manim_ok,
        "threejs": tj_ok,
        "hybrid": manim_ok and tj_ok,
        "atlas": atlas_ok,
        "blender": tool_available("blender") and tool_available("ffmpeg"),
    }


def availability_reason(renderer: str) -> str:
    if renderer in ("manim", "manim3d") and not tool_available("manim"):
        return "manim package missing (pip install manim)"
    if renderer == "blender" and not tool_available("blender"):
        return ("blender not installed (install Blender or set "
                "P2R_BLENDER_CMD)")
    if renderer in ("threejs", "hybrid"):
        missing = [t for t in ("playwright", "ffmpeg") if not tool_available(t)]
        if missing:
            return f"missing: {', '.join(missing)}"
    if renderer == "atlas":
        missing = [t for t in ("playwright", "ffmpeg") if not tool_available(t)]
        if missing:
            return f"missing: {', '.join(missing)}"
        import pathlib as _pl
        if not (_pl.Path(__file__).resolve().parent.parent
                / "assets" / "human-atlas" / "atlas.json").exists():
            return "missing: human-atlas data (see assets/human-atlas/ATTRIBUTION.md)"
    return ""


# ---------------------------------------------------------------------------
# Router
# ---------------------------------------------------------------------------

@dataclass
class RoutingDecision:
    renderer: str
    confidence: float
    reasons: list[str]
    requirements: VisualRequirements
    requested: str = "auto"
    fallback: str = ""
    # Full decision record (spec section 6): which alternatives lost and why
    # the winner fits. matches/conflicts name requirement axes against the
    # winner's capability entry (strong/weak); rejected lists every allowed
    # renderer that was not selected.
    rejected: list[str] = field(default_factory=list)
    capability_matches: list[str] = field(default_factory=list)
    capability_conflicts: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "renderer": self.renderer,
            "confidence": self.confidence,
            "reasons": list(self.reasons),
            "requirements": self.requirements.to_dict(),
            "requested": self.requested,
            "fallback": self.fallback,
            "rejected": list(self.rejected),
            "capability_matches": list(self.capability_matches),
            "capability_conflicts": list(self.capability_conflicts),
        }


def _decision_record(requirements: VisualRequirements, winner: str,
                     allowed: set[str]) -> dict[str, list[str]]:
    """Build the rejected/matches/conflicts record for `winner`."""
    entry = CAPABILITY_MATRIX.get(winner, {"strong": [], "weak": []})
    matches = [axis for axis in entry.get("strong", [])
               if getattr(requirements, axis, 0.0) >= 0.4]
    conflicts = [axis for axis in entry.get("weak", [])
                 if getattr(requirements, axis, 0.0) >= 0.4]
    return {
        "rejected": sorted(allowed - {winner}),
        "capability_matches": matches,
        "capability_conflicts": conflicts,
    }


def _score(requirements: VisualRequirements, renderer: str) -> float:
    r = requirements
    math = r.mathematical_content
    eq = r.equations_overlay
    dg = r.diagram_2d
    sp = r.spatial_depth
    part = r.dynamic_particles
    geo = r.complex_3d_geometry
    cam = r.camera_motion
    cine = r.cinematic
    if renderer == "manim":
        # PRIMARY renderer for 2D + mathematical 3D. Scene-level ThreeDScene
        # vs Scene is decided after routing (see manim_mode.decide_manim_mode),
        # so mathematical 3D (Bloch sphere, parametric surfaces, orbits)
        # routes to MANIM, not to an alias. Cinematic spectacle still belongs
        # to three.js/hybrid: when cinematic language is strong, Manim keeps
        # its historical spatial discount so HYBRID/THREEJS win; otherwise
        # depth/geometry/camera score positively toward ThreeDScene mode.
        base = 0.20 + math * 0.55 + eq * 0.25 + dg * 0.30
        if cine >= 0.40:
            s = base - sp * 0.30 - part * 0.40 - cine * 0.30
        else:
            s = base + sp * 0.30 + geo * 0.25 + cam * 0.15
            s -= part * 0.30 + cine * 0.20
    elif renderer == "manim3d":
        # Deprecated alias: deliberately scores just below "manim" on every
        # input so auto-routing always prefers the primary. Explicit
        # --renderer manim3d still works (normalized to manim + forced 3D).
        s = 0.10 + math * 0.45 + sp * 0.35 + geo * 0.30 + cam * 0.20
        s -= cine * 0.15 + part * 0.10
        s -= 0.05
    elif renderer == "threejs":
        s = 0.05 + sp * 0.40 + part * 0.30 + geo * 0.25
        s += cam * 0.20 + cine * 0.25
        s -= math * 0.25 + eq * 0.20
    elif renderer == "hybrid":
        # HYBRID is never the default: it requires a genuinely valuable
        # Three.js spatial/cinematic component AND a genuinely valuable
        # Manim mathematical/annotation component. High equations_overlay
        # alone must not route to HYBRID (that is MANIM). Mathematical 3D
        # geometry without cinematic motion/particles is MANIM3D, and
        # cinematic 3D without math overlay is THREEJS.
        math_side = math >= 0.40 or eq >= 0.40
        spatial_side = sp >= 0.40
        cinematic_side = cine >= 0.40 or cam >= 0.40 or part >= 0.40
        if not (math_side and spatial_side and cinematic_side):
            return 0.0
        # The cinematic side is what separates HYBRID from a MANIM3D scene
        # with equations: reward it explicitly.
        s = 0.05 + min(math, sp) * 0.90 + eq * 0.25 + cine * 0.25
    elif renderer == "blender":
        # Photorealistic hardware/assembly renderer: wins on real-object
        # language (photoreal/cutaway/material/assembly), keeps math and
        # 2D-diagram work firmly on MANIM -- heavy discount there means a
        # derivation never buys a raytraced render.
        pr = r.photoreal_3d
        s = 0.10 + pr * 0.85 + sp * 0.15 + geo * 0.20 + cam * 0.15
        s += cine * 0.15
        s -= math * 0.90 + eq * 0.45 + dg * 0.45 + part * 0.25
    else:
        s = 0.0
    return max(0.0, round(s, 3))


#: Simplicity order for exact score ties: the simplest capable renderer
#: wins (spec section 32.17), and ties resolve deterministically instead
#: of by set-iteration order.
_RENDERER_SIMPLICITY = ("manim", "manim3d", "threejs",
                        "blender", "hybrid", "atlas")


class RendererRouter:
    """Select the simplest renderer that satisfies the requirements."""

    def select(self, requirements: VisualRequirements,
               requested: str = "auto",
               available: tuple[str, ...] | list[str] | set[str] | None = None,
               ) -> RoutingDecision:
        requested = (requested or "auto").strip().lower()
        # Deprecated alias normalizes before any decision: same pipeline.
        if requested == MANIM3D_ALIAS:
            requested = PRIMARY_RENDERER
        allowed = set(available) if available else set(ALL_RENDERERS)
        allowed &= set(ALL_RENDERERS)
        # Collapse the alias inside the allowed set so auto-routing sees one
        # Manim entry; an explicit alias request already normalized above.
        if MANIM3D_ALIAS in allowed and PRIMARY_RENDERER in allowed:
            allowed.discard(MANIM3D_ALIAS)

        if requested != "auto":
            if requested not in ALL_RENDERERS:
                fallback = "manim" if "manim" in allowed else sorted(allowed)[0]
                return RoutingDecision(
                    renderer=fallback, confidence=0.4,
                    reasons=[f"unknown renderer {requested!r}; "
                             f"fell back to {fallback}"],
                    requirements=requirements, requested=requested,
                    fallback=f"unknown renderer {requested!r}",
                    **_decision_record(requirements, fallback, allowed))
            if requested in allowed:
                missing = availability_reason(requested)
                if not missing:
                    return RoutingDecision(
                        renderer=requested, confidence=1.0,
                        reasons=["explicit --renderer override"],
                        requirements=requirements, requested=requested,
                        **_decision_record(requirements, requested, allowed))
                chained = self._fallback_chain(requested, allowed)
                return RoutingDecision(
                    renderer=chained, confidence=0.5,
                    reasons=[f"explicit {requested} unavailable ({missing}); "
                             f"fell back to {chained}"],
                    requirements=requirements, requested=requested,
                    fallback=missing,
                    **_decision_record(requirements, chained, allowed))
            chained = self._fallback_chain(requested, allowed)
            return RoutingDecision(
                renderer=chained, confidence=0.5,
                reasons=[f"explicit {requested} not consumable by this "
                         f"pipeline; fell back to {chained}"],
                requirements=requirements, requested=requested,
                fallback=f"{requested} not in allowed set",
                **_decision_record(requirements, chained, allowed))

        scored = sorted(
            ((renderer, _score(requirements, renderer)) for renderer in allowed),
            key=lambda kv: (-kv[1], _RENDERER_SIMPLICITY.index(kv[0])
                            if kv[0] in _RENDERER_SIMPLICITY else 99))
        best, top = scored[0]
        second = scored[1][1] if len(scored) > 1 else 0.0
        margin = max(0.0, top - second)
        confidence = round(min(0.97, 0.55 + 0.45 * min(1.0, margin * 2)), 2)
        reasons = self._reasons(requirements, best)
        tool_gap = availability_reason(best)
        if tool_gap and best in ("threejs", "hybrid", "manim3d", "atlas",
                                 "blender"):
            chained = self._fallback_chain(best, allowed)
            return RoutingDecision(
                renderer=chained, confidence=0.5,
                reasons=reasons + [f"{best} unavailable ({tool_gap}); "
                                   f"fell back to {chained}"],
                requirements=requirements, requested=requested,
                fallback=tool_gap,
                **_decision_record(requirements, chained, allowed))
        return RoutingDecision(
            renderer=best, confidence=confidence, reasons=reasons,
            requirements=requirements, requested=requested,
            **_decision_record(requirements, best, allowed))

    @staticmethod
    def _fallback_chain(renderer: str,
                        allowed: set[str]) -> str:
        # Unified pipeline: every 3D-capable fallback lands on "manim"
        # (ThreeDScene mode), never on a separate renderer. The matplotlib
        # stills backend used to be the universal last resort; it is deleted,
        # so "manim" is the terminal fallback.
        chains = {
            "threejs": ["manim"],
            "hybrid": ["manim"],
            "atlas": ["threejs", "manim"],
            "blender": ["manim"],
            "manim3d": ["manim"],
            "manim": [],
        }
        for candidate in chains.get(renderer, []):
            if candidate in allowed:
                return candidate
        if PRIMARY_RENDERER in allowed:
            return PRIMARY_RENDERER
        return sorted(allowed)[0] if allowed else PRIMARY_RENDERER

    @staticmethod
    def _reasons(requirements: VisualRequirements, renderer: str) -> list[str]:
        axes = ["mathematical_content", "equations_overlay", "diagram_2d",
                "spatial_depth", "dynamic_particles", "complex_3d_geometry",
                "camera_motion", "cinematic", "photoreal_3d"]
        strong = CAPABILITY_MATRIX[renderer]["strong"]
        ranked = sorted(axes, key=lambda a: getattr(requirements, a),
                        reverse=True)
        out = [f"{a}={getattr(requirements, a):.2f}"
               for a in ranked if getattr(requirements, a) >= 0.4][:3]
        if not out:
            out = [f"highest compatible match ({renderer}); "
                   f"{CAPABILITY_MATRIX[renderer]['summary']}"]
        else:
            out = [f"requires {', '.join(out)}"] + [
                f"{renderer}: {CAPABILITY_MATRIX[renderer]['summary']}"]
        sigs = requirements.signals[:3]
        if sigs:
            out.append("signals: " + ", ".join(sigs))
        _ = strong
        return out


#: Anatomy vocabulary that routes a section to the atlas backend
#: (real BodyParts3D meshes) instead of primitive three.js shapes.
#: Covers the heart cast and the working-brain cast.
ATLAS_KEYWORDS = (
    "heart", "cardiac", "ventricle", "atrium", "atria", "valve",
    "aorta", "myocardium", "pericardium",
    "brain", "cerebral", "cerebellum", "cortex", "hippocampus",
    "amygdala", "thalamus", "neuron", "synapse", "corpus callosum",
    "brainstem", "hemisphere",
)


def wants_atlas(brief: str = "", narration: str = "", title: str = "") -> bool:
    """Whether section text asks for real anatomy meshes."""
    hay = f"{title}\n{brief}\n{narration}".lower()
    return any(k in hay for k in ATLAS_KEYWORDS)


def route_section(brief: str = "", narration: str = "", title: str = "",
                  requested: str = "auto",
                  available: tuple[str, ...] | list[str] | set[str] | None = None,
                  ) -> RoutingDecision:
    """Classify then route a single storyboard section (one call)."""
    requirements = classify_requirements(brief, narration, title)
    return RendererRouter().select(requirements, requested=requested,
                                   available=available)


# ---------------------------------------------------------------------------
# Observability (STEP 13 / STEP 14)
# ---------------------------------------------------------------------------

def _level(value: float) -> str:
    if value >= 0.7:
        return "HIGH"
    if value >= 0.4:
        return "MED"
    return "low"


def describe(decision: RoutingDecision, scene_label: str = "") -> str:
    r = decision.requirements
    lines = [
        "-" * 41,
        f"SCENE {scene_label}".rstrip(),
        "-" * 41,
        "",
        "Requirements:",
        f"  mathematics       {_level(r.mathematical_content)}",
        f"  equations_overlay {_level(r.equations_overlay)}",
        f"  spatial_depth     {_level(r.spatial_depth)}",
        f"  particles         {_level(r.dynamic_particles)}",
        f"  geometry_3d       {_level(r.complex_3d_geometry)}",
        f"  camera            {_level(r.camera_motion)}",
        "",
        f"Renderer:",
        f"  {decision.renderer.upper()}",
        "",
        f"Confidence:",
        f"  {decision.confidence:.2f}",
        "",
        "Reason:",
    ]
    lines.extend(f"  {reason}" for reason in decision.reasons)
    if decision.capability_matches:
        lines.append("Capability matches:")
        lines.append(f"  {', '.join(decision.capability_matches)}")
    if decision.capability_conflicts:
        lines.append("Capability conflicts:")
        lines.append(f"  {', '.join(decision.capability_conflicts)}")
    if decision.rejected:
        lines.append("Rejected:")
        lines.append(f"  {', '.join(sorted(decision.rejected))}")
    if decision.fallback:
        lines.append(f"Fallback: {decision.fallback}")
    lines.append("-" * 41)
    return "\n".join(lines)


def log_scene_decision(path: str | Path, scene_id: str,
                     decision: RoutingDecision,
                     shots: list | None = None,
                     duration: float = 0.0,
                     render_time_s: float | None = None) -> dict[str, Any]:
    """Append one per-scene observability record as JSONL (spec section 26).

    Records routing (renderer, confidence, matches/conflicts, rejected)
    together with temporal production stats (shots, events, camera events,
    coverage) so failures are diagnosable without re-running anything.
    Returns the record dict. Never raises: logging must not break a build.
    """
    from pathlib import Path as _Path

    from . import animation_ir as _air

    shots = list(shots or [])
    events = [e for s in shots for e in getattr(s, "events", [])]
    camera_events = sum(
        1 for e in events
        if getattr(e, "operation", "") in _air.CAMERA_OPERATIONS)
    record = {
        "scene_id": str(scene_id),
        "selected_renderer": decision.renderer,
        "renderer_confidence": decision.confidence,
        "visual_requirements": decision.requirements.to_dict(),
        "capability_matches": list(decision.capability_matches),
        "capability_conflicts": list(decision.capability_conflicts),
        "rejected_renderers": list(decision.rejected),
        "reason": "; ".join(str(r) for r in decision.reasons),
        "fallback_renderer": decision.fallback,
        "fallback_reason": decision.fallback,
        "shot_count": len(shots),
        "animation_event_count": len(events),
        "camera_event_count": camera_events,
        "object_state_changes": sum(
            1 for e in events
            if getattr(e, "operation", "") in
            ("state_change", "morph", "morph_geometry", "transform",
             "transform_equation", "deform")),
        "temporal_coverage_score": _air.coverage(shots, duration),
        "render_time_s": render_time_s,
    }
    try:
        dst = _Path(path)
        dst.parent.mkdir(parents=True, exist_ok=True)
        with dst.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")
    except Exception:
        pass
    return record


def render_plan_table(rows: list[tuple[str, str]]) -> str:
    """AUTO RENDER PLAN summary box over (scene_label, renderer) rows.

    ASCII-only: box-drawing characters crash Windows console output
    (cp1252), as proven by the status-block fix in prompt2render.py.
    """
    width = max(56, max((len(f"Scene {s:<10} {r.upper()}") for s, r in rows),
                        default=0) + 8)
    bar = "=" * width
    lines = [bar, "          AUTO RENDER PLAN", "-" * width]
    for scene, renderer in rows:
        lines.append(f" Scene {scene:<10} {renderer.upper()}")
    lines.append(bar)
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Pipeline availability (which tails can consume which renderers)
# ---------------------------------------------------------------------------

def allowed_from_plugins(plugin_names: set[str] | list[str]) -> set[str]:
    """Map enabled harness plugins to consumable renderers.

    ``manim`` is the only 2D/3D renderer now (the ``matplotlib`` stills tail and
    its ``renderer_stills`` plugin are deleted). ``threejs``/``hybrid``/``atlas``
    clips still flow through manim-finish assembly, and ``manim3d`` is never
    advertised because it is a deprecated alias for ``manim``.
    """
    names = set(plugin_names)
    allowed: set[str] = set()
    if "renderer_manim" in names:
        allowed.add("manim")
    if "renderer_finish" in names or "renderer_manim_finish" in names:
        # Tool-gated again at generation time with an explicit fallback.
        allowed.update({"threejs", "hybrid", "atlas"})
    return allowed or {"manim"}


def export_allowed_env(plugin_names: set[str] | list[str]) -> str:
    """Publish the allowed set for scenes.generate via P2R_RENDERERS."""
    value = ",".join(sorted(allowed_from_plugins(plugin_names)))
    os.environ["P2R_RENDERERS"] = value
    return value


def allowed_from_env() -> set[str] | None:
    """P2R_RENDERERS csv set by the harness; None = legacy behavior."""
    raw = os.environ.get("P2R_RENDERERS", "").strip()
    if not raw:
        return None
    values = {v.strip().lower() for v in raw.split(",") if v.strip()}
    values &= set(ALL_RENDERERS)
    return values or None
