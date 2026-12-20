"""Unified Manim 2D/3D mode selection: one renderer, two scene classes.

MANIM is the single primary renderer for both 2D and 3D. There is deliberately
no separate ``manim3d`` rendering pipeline: ``manim3d`` survives only as a
deprecated alias that resolves to ``manim`` with 3D mode forced.

The LLM describes *visual requirements* (depth, volumetric geometry,
3D trajectories, surfaces, spatial relationships, camera movement). The
compiler/router -- this module -- decides whether Manim needs ``Scene``
(2D) or native ``ThreeDScene`` (3D). The decision is deterministic,
auditable, and cheap (<1ms): no LLM, no subprocess.

Rules (in priority order):
  1. Explicit ``use_3d`` / ``force_3d`` opts win (CLI, tests, repair fallback).
  2. Deprecated ``renderer="manim3d"`` forces 3D (alias path).
  3. Any genuine 3D signal forces 3D: 3D object kinds, 3D camera types,
     3D animation types, or strong spatial/visual-requirement scores.
  4. Otherwise 2D.

Genuine native Manim 3D means real mobjects with volume/depth
(Sphere, Surface, ParametricFunction, Line3D, Dot3D, ThreeDAxes, Cube,
Cylinder, Cone, Torus, Arrow3D, ...) plus real camera behavior
(set_camera_orientation / move_camera / begin_ambient_camera_rotation).
Placing 2D objects at z=0 is fake 3D and is rejected by genuineness.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


#: Deprecated alias: kept so old configs/CLI/tests keep working.
MANIM3D_ALIAS = "manim3d"
PRIMARY_RENDERER = "manim"


def normalize_renderer_name(name: str | None) -> str:
    """Map the deprecated ``manim3d`` alias to the primary ``manim``.

    Returns the normalized lowercase renderer name. ``manim3d`` (any case)
    becomes ``manim``; everything else passes through lowercased.
    """
    norm = str(name or "").strip().lower()
    if norm == MANIM3D_ALIAS:
        return PRIMARY_RENDERER
    return norm


def is_manim_family(name: str | None) -> bool:
    """Whether a renderer name belongs to the unified Manim pipeline."""
    return normalize_renderer_name(name) == PRIMARY_RENDERER or str(
        name or "").strip().lower() == MANIM3D_ALIAS


#: Camera types that materially benefit from a 3D scene. ``static``,
#: ``push_in``/``pull_out``/``focus``/``follow``/``look_at`` on flat diagrams
#: stay 2D; orbit/arc/parallax/dolly/fly-through/reveal/wide imply depth.
MODE_3D_CAMERA_TYPES = frozenset({
    "orbit", "slow_orbit", "arc", "parallax", "dolly",
    "fly_through", "reveal", "wide",
})

#: Object kind substrings that are inherently volumetric/spatial.
MODE_3D_KIND_TOKENS = (
    "3d", "surface", "parametricsurface", "parametricfunction",
    "parametric", "sphere", "cube", "cylinder", "cone", "torus",
    "prism", "tetrahedron", "octahedron", "dodecahedron", "icosahedron",
    "manifold", "mesh", "axis", "threeaxes", "vectorfield", "volume",
    "arrow3d", "dot3d", "line3d",
)

#: Animation type substrings that need depth to read correctly.
MODE_3D_ANIM_TOKENS = (
    "orbit", "3d", "surface", "vectorfield", "parametric",
    "volume", "depth", "spatial",
)

#: Lightweight budgets that keep 3D fast and deterministic.
#: The code generator clamps to these; the checker warns above them.
MAX_SURFACE_RESOLUTION = 24  # per-axis samples for Surface/ParametricFunction
MAX_3D_OBJECTS = 12          # genuine 3D mobjects per scene
MAX_PARTICLES_3D = 200       # bounded particle/dot clouds
MAX_AMBIENT_RATE = 0.25      # ambient camera rotation rate cap
MAX_3D_RUN_TIME = 3.0        # single 3D play() should not exceed this


@dataclass
class ManimModeDecision:
    """Scene-level 2D/3D decision with auditable reasons."""

    mode: str = "2d"  # "2d" -> Scene, "3d" -> ThreeDScene
    confidence: float = 1.0
    reasons: list[str] = field(default_factory=list)
    visual_requirements: dict[str, Any] = field(default_factory=dict)

    @property
    def use_3d(self) -> bool:
        return self.mode == "3d"

    @property
    def base_class(self) -> str:
        return "ThreeDScene" if self.use_3d else "Scene"

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "base_class": self.base_class,
            "confidence": self.confidence,
            "reasons": list(self.reasons),
            "visual_requirements": dict(self.visual_requirements),
        }


def _camera_type_of(scene: Any) -> str:
    cam = getattr(scene, "camera", None)
    if cam is None:
        return ""
    if isinstance(cam, dict):
        return str(cam.get("type", "") or "").lower()
    return str(getattr(cam, "type", "") or "").lower()


def _iter_objects(scene: Any) -> list[Any]:
    try:
        objs = getattr(scene, "objects", []) or []
    except Exception:
        return []
    return list(objs)


def _iter_animations(scene: Any) -> list[Any]:
    try:
        anims = getattr(scene, "animations", []) or []
    except Exception:
        return []
    return list(anims)


def _object_blob(obj: Any) -> str:
    kind = str(getattr(obj, "kind", "") or getattr(obj, "type", "") or "").lower()
    oid = str(getattr(obj, "id", "") or "").lower()
    return f"{kind} {oid}"


def _object_requests_3d(obj: Any) -> str:
    """Return the matched 3D token, or '' when this object is 2D."""
    blob = _object_blob(obj).replace("_", "").replace("-", "").replace(" ", "")
    compact_tokens = tuple(t.replace("_", "").replace("-", "") for t in MODE_3D_KIND_TOKENS)
    for raw, compact in zip(MODE_3D_KIND_TOKENS, compact_tokens):
        if raw in _object_blob(obj) or compact in blob:
            return raw
    params = getattr(obj, "params", None)
    if params is None:
        params = getattr(obj, "parameters", None)
    if isinstance(params, dict):
        try:
            if params.get("dim") == 3:
                return "dim=3"
        except Exception:
            pass
    return ""


def _anim_requests_3d(anim: Any) -> str:
    if isinstance(anim, dict):
        atype = str(anim.get("type", "") or "").lower()
    else:
        atype = str(getattr(anim, "type", "") or "").lower()
    for tok in MODE_3D_ANIM_TOKENS:
        if tok in atype:
            return tok
    return ""


def decide_manim_mode(
    scene: Any = None,
    opts: dict[str, Any] | None = None,
    requirements: Any = None,
) -> ManimModeDecision:
    """Decide Scene (2D) vs ThreeDScene (3D) for one scene.

    ``scene`` is a SceneIR-like object (objects/animations/camera/renderer).
    ``opts`` may carry ``use_3d`` (bool) or ``force_3d`` (truthy string).
    ``requirements`` is an optional VisualRequirements (or dict) with
    0..1 axes: spatial_depth, complex_3d_geometry, camera_motion.
    """
    opts = dict(opts or {})
    reasons: list[str] = []

    # 1. Explicit opt-in/out wins (CLI, tests, repair 2D fallback).
    if "use_3d" in opts:
        want = bool(opts["use_3d"])
        return ManimModeDecision(
            mode="3d" if want else "2d",
            confidence=1.0,
            reasons=[f"explicit use_3d={want}"],
        )
    force = str(opts.get("force_3d", "") or "").strip().lower()
    if force in {"1", "true", "yes", "3d"}:
        return ManimModeDecision(
            mode="3d", confidence=1.0, reasons=["explicit force_3d"])

    # 2. Deprecated alias forces 3D (same pipeline, different base class).
    renderer = str(getattr(scene, "renderer", "") or "").lower() if scene is not None else ""
    if renderer == MANIM3D_ALIAS:
        return ManimModeDecision(
            mode="3d", confidence=1.0,
            reasons=["deprecated renderer 'manim3d' alias: same Manim "
                     "pipeline, ThreeDScene base class"])

    # 3a. Camera cue: orbit/arc/parallax/dolly/fly-through need depth.
    ctype = _camera_type_of(scene) if scene is not None else ""
    if ctype in MODE_3D_CAMERA_TYPES:
        return ManimModeDecision(
            mode="3d", confidence=0.95,
            reasons=[f"camera '{ctype}' needs depth/volume to read"])

    # 3b. Object kinds: genuine volumetric/spatial geometry.
    if scene is not None:
        for obj in _iter_objects(scene):
            hit = _object_requests_3d(obj)
            if hit:
                oid = str(getattr(obj, "id", "?"))
                return ManimModeDecision(
                    mode="3d", confidence=0.95,
                    reasons=[f"object '{oid}' kind needs volume/depth ({hit})"])

    # 3c. Animation types: orbit/3D/surface/vector-field choreography.
    if scene is not None:
        for anim in _iter_animations(scene):
            hit = _anim_requests_3d(anim)
            if hit:
                return ManimModeDecision(
                    mode="3d", confidence=0.9,
                    reasons=[f"animation '{hit}' is 3D-centric"])

    # 3d. Visual-requirement scores (LLM-described, router-measured).
    req_map: dict[str, float] = {}
    if requirements is not None:
        if isinstance(requirements, dict):
            req_map = {k: float(v) for k, v in requirements.items()
                       if isinstance(v, (int, float))}
        else:
            for axis in ("spatial_depth", "complex_3d_geometry",
                         "camera_motion", "dynamic_particles"):
                try:
                    req_map[axis] = float(getattr(requirements, axis, 0.0) or 0.0)
                except (TypeError, ValueError):
                    continue
    spatial = req_map.get("spatial_depth", 0.0)
    geo = req_map.get("complex_3d_geometry", 0.0)
    cam = req_map.get("camera_motion", 0.0)
    if spatial >= 0.4 and (geo >= 0.4 or cam >= 0.4):
        return ManimModeDecision(
            mode="3d", confidence=0.85,
            reasons=[f"visual requirements need depth "
                     f"(spatial={spatial:.2f}, geo={geo:.2f}, cam={cam:.2f})"],
            visual_requirements=dict(req_map),
        )
    if geo >= 0.7 or spatial >= 0.8:
        return ManimModeDecision(
            mode="3d", confidence=0.8,
            reasons=[f"strong 3D visual requirement "
                     f"(spatial={spatial:.2f}, geo={geo:.2f})"],
            visual_requirements=dict(req_map),
        )

    # 4. Default: 2D Scene (lightweight, exact, fast).
    reasons.append("no depth/volumetric/trajectory/surface/camera signal: "
                   "2D Scene is clearer and faster")
    return ManimModeDecision(mode="2d", confidence=0.9, reasons=reasons,
                             visual_requirements=dict(req_map))


def capability_check(require_3d: bool = False) -> list[str]:
    """Cheap (<1s) capability check for the unified Manim pipeline.

    Returns blocking errors (empty = ready). Never raises. 2D needs the
    manim package/CLI; 3D additionally needs ThreeDScene + 3D mobjects.
    """
    errors: list[str] = []
    try:
        import manim  # noqa: F401
    except Exception:
        errors.append("manim package missing (pip install manim)")
        return errors
    if require_3d:
        try:
            import manim as _m
            missing = [n for n in ("ThreeDScene", "ThreeDAxes", "Sphere",
                                   "Surface")
                       if not hasattr(_m, n)]
            if missing:
                errors.append(
                    "installed manim lacks native 3D "
                    f"({', '.join(missing)} missing); falling back to 2D")
        except Exception as exc:
            errors.append(f"manim 3D capability probe failed: {exc}")
    return errors


def is_3d_failure(message: str) -> bool:
    """Whether a render failure looks 3D-specific (eligible for 2D fallback)."""
    text = str(message or "")
    markers = (
        "ThreeDScene", "ThreeDAxes", "move_camera",
        "set_camera_orientation", "begin_ambient_camera_rotation",
        "Surface", "ParametricFunction", "ParametricSurface",
        "Line3D", "Dot3D", "Arrow3D", "OpenGL", "WebGL",
    )
    return any(m in text for m in markers)


__all__ = [
    "MANIM3D_ALIAS",
    "PRIMARY_RENDERER",
    "MAX_SURFACE_RESOLUTION",
    "MAX_3D_OBJECTS",
    "MAX_PARTICLES_3D",
    "MAX_AMBIENT_RATE",
    "MAX_3D_RUN_TIME",
    "MODE_3D_CAMERA_TYPES",
    "MODE_3D_KIND_TOKENS",
    "MODE_3D_ANIM_TOKENS",
    "ManimModeDecision",
    "normalize_renderer_name",
    "is_manim_family",
    "decide_manim_mode",
    "capability_check",
    "is_3d_failure",
]
