"""Genuineness guards: 3D must be real, timelines must move.

MANIM is the single primary renderer: 2D scenes subclass ``Scene`` and 3D
scenes subclass native ``ThreeDScene`` through the SAME pipeline. A 3D mode
scene that only subclasses ``ThreeDScene`` without any spatial object or
camera behavior is fake 3D; a Three.js page without a time-driven
``renderFrame`` is a static slide with narration over it. These
pure-function source checks reject both, with actionable messages.

They guard generated source (LLM freehand is the risk; the deterministic
builders are genuine by construction and self-assert through these same
checks). Harness repair treats a genuineness failure like any other
generation defect: rewrite the scene, not the router choice. A 3D failure
may additionally fall back to 2D (see ``suggest_2d_fallback``).
"""
from __future__ import annotations

import re

#: Genuine spatial objects: real Manim 3D mobjects with volume/depth, not
#: flat projections. (BlochSphere-as-circles does NOT qualify -- it is a
#: 2D projection and must stay MANIM.)
MANIM3D_PRIMITIVES: tuple[str, ...] = (
    "Surface", "ParametricFunction", "ParametricSurface", "Sphere",
    "Cube", "Cylinder", "Cone", "Torus", "Prism", "Tetrahedron",
    "Octahedron", "Dodecahedron", "Icosahedron", "Arrow3D", "Dot3D",
    "Line3D", "ThreeDAxes", "ThreeDScene",
)

#: Genuine camera behavior on a ThreeDScene.
MANIM3D_CAMERA_OPS: tuple[str, ...] = (
    "move_camera", "set_camera_orientation",
)

#: Time drivers in a Three.js page: without one of these, renderFrame(t)
#: cannot actually vary with t.
THREEJS_TIME_DRIVERS: tuple[str, ...] = (
    "requestAnimationFrame", "THREE.Clock", "clock.getElapsedTime",
    "clock.getDelta", "keyframe", "timeline", "renderFrame",
    "mixer.update", ".tick",
)

#: Timeline animation statements: object/camera/material changes driven by
#: time or interpolation. A page needs at least MIN_TIMELINE_EVENTS of them
#: or it is one static scene held for the whole narration.
THREEJS_ANIMATION_MARKERS: tuple[str, ...] = (
    "position.set", "position.copy", "position.x", "position.y",
    "position.z", "rotation.x", "rotation.y", "rotation.z",
    "scale.set", "opacity", "uniforms", "lookAt",
    "needsUpdate", "lerp", "ease(",
)
MIN_TIMELINE_EVENTS = 2


def _present(code: str, names: tuple[str, ...]) -> list[str]:
    return [name for name in names if re.search(r"\b" + re.escape(name), code)]


def _manim3d_object_kinds(code: str) -> list[str]:
    """Registered semantic objects that honestly support manim3d.

    ``build_object("Beam3D", ...)`` in generated code is a genuine 3D
    object iff the adapter declares manim3d support (see
    ObjectAdapter.get_supported_renderers). Registry import is lazy and
    guarded: without it, no kinds match rather than erroring.
    """
    kinds = re.findall(r"build_object\(\s*[\"']([\w]+)[\"']", code or "")
    if not kinds:
        return []
    try:
        from prompt2render.objects import get_registry
        registry = get_registry()
    except Exception:
        return []
    out = []
    for kind in kinds:
        try:
            spec = registry.get(kind)
            adapter = spec.adapter_cls() if spec else None
            if adapter is not None and "manim3d" in adapter.get_supported_renderers():
                out.append(kind)
        except Exception:
            continue
    return out


def check_manim_source(code: str, expect_3d: bool = False) -> list[str]:
    """Unified Manim genuineness check for the single primary pipeline.

    ``expect_3d=False`` (2D Scene): passes unless the code claims 3D without
    earning it is not checked here -- 2D is always genuine if it parses.
    ``expect_3d=True`` (ThreeDScene): requires a genuine spatial object, a
    real camera move, and no all-z=0 flat layout.
    """
    if not expect_3d:
        return []
    errors: list[str] = []
    text = code or ""
    if not re.search(r"class\s+\w+\s*\(\s*ThreeDScene\s*\)", text):
        errors.append(
            "manim 3D scene must subclass ThreeDScene (a flat Scene with "
            "3D-looking labels is fake 3D)")
    prims = [p for p in _present(text, MANIM3D_PRIMITIVES)
             if p != "ThreeDScene"]
    prims += _manim3d_object_kinds(text)
    if not prims:
        errors.append(
            "manim 3D scene has no genuine 3D object "
            f"(need one of: {', '.join(MANIM3D_PRIMITIVES[1:6])}, ...); "
            "2D projections do not qualify")
    if not _present(text, MANIM3D_CAMERA_OPS):
        errors.append(
            "manim 3D scene never moves the camera "
            "(need move_camera() or set_camera_orientation with "
            "phi/theta)")
    # A Z coordinate that is always literal 0 is a flat scene in disguise.
    coords = re.findall(r"\[\s*(-?[\d.]+)\s*,\s*(-?[\d.]+)\s*,\s*(-?[\d.]+)\s*\]", text)
    if coords and all(float(z) == 0.0 for _x, _y, z in coords):
        errors.append(
            "every explicit 3D point has z=0: the layout is flat despite "
            "the 3D scene class")
    # Lightweight guard: unbounded surfaces/particles make 3D slow/flaky.
    try:
        from .manim_mode import MAX_SURFACE_RESOLUTION
        for m in re.finditer(r"resolution\s*=\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)", text):
            if int(m.group(1)) > MAX_SURFACE_RESOLUTION or int(m.group(2)) > MAX_SURFACE_RESOLUTION:
                errors.append(
                    f"surface resolution {m.group(0)} exceeds lightweight "
                    f"budget ({MAX_SURFACE_RESOLUTION}x{MAX_SURFACE_RESOLUTION}); "
                    "keep 3D low-cost")
                break
    except Exception:
        pass
    if text.count("always_redraw") > 2 or text.count("add_updater") > 2:
        errors.append(
            "too many updaters/always_redraw in 3D scene: keep 3D "
            "deterministic with limited updaters")
    return errors


def check_manim3d_source(code: str) -> list[str]:
    """Deprecated alias: 3D genuineness through the unified checker."""
    return check_manim_source(code, expect_3d=True)


def suggest_2d_fallback(code: str, error_message: str = "") -> bool:
    """Whether a failed 3D scene should gracefully fall back to 2D.

    True when the source wanted 3D but the failure looks 3D-specific
    (missing ThreeDScene support, camera/surface errors) rather than a
    general syntax/layout bug that 2D would share.
    """
    text = f"{code or ''}\n{error_message or ''}"
    try:
        from .manim_mode import is_3d_failure
        if is_3d_failure(error_message):
            return True
    except Exception:
        pass
    wants_3d = bool(re.search(r"class\s+\w+\s*\(\s*ThreeDScene\s*\)", text))
    if not wants_3d:
        return False
    markers = ("ThreeDScene", "ThreeDAxes", "move_camera",
               "set_camera_orientation", "Surface", "ParametricFunction",
               "Line3D", "Dot3D", "Arrow3D", "OpenGL")
    return any(m in text for m in markers)


def check_threejs_source(code: str) -> list[str]:
    """Errors if a Three.js page has no genuine animation timeline."""
    errors: list[str] = []
    text = code or ""
    if not _present(text, THREEJS_TIME_DRIVERS):
        errors.append(
            "three.js page has no time driver (need renderFrame(t), "
            "requestAnimationFrame, THREE.Clock, keyframes, or a timeline)")
    events = sum(text.count(marker) for marker in THREEJS_ANIMATION_MARKERS)
    if events < MIN_TIMELINE_EVENTS:
        errors.append(
            f"three.js page has only {events} timeline animation "
            f"statement(s) (need >= {MIN_TIMELINE_EVENTS}): a static scene "
            "held for the whole narration is not an animation")
    return errors


def check_hybrid_sources(manim_code: str, threejs_code: str) -> list[str]:
    """Errors unless BOTH hybrid layers are non-trivial.

    The Manim layer must carry mathematical/symbolic content (that is the
    only reason to pay for a second renderer); the Three.js layer must be
    a genuine animated scene per check_threejs_source.
    """
    errors: list[str] = []
    math_markers = ("MathTex", "Tex(", "equation", "formula", "MobjectTable",
                    "SurroundingRectangle", "Indicate")
    if not _present(manim_code or "", math_markers):
        errors.append(
            "hybrid manim layer has no mathematical/symbolic content: "
            "without it the scene is three.js-only, not hybrid")
    errors.extend(f"three.js layer: {e}"
                  for e in check_threejs_source(threejs_code))
    return errors


__all__ = [
    "MANIM3D_CAMERA_OPS",
    "MANIM3D_PRIMITIVES",
    "MIN_TIMELINE_EVENTS",
    "THREEJS_ANIMATION_MARKERS",
    "THREEJS_TIME_DRIVERS",
    "check_hybrid_sources",
    "check_manim_source",
    "check_manim3d_source",
    "check_threejs_source",
    "suggest_2d_fallback",
]
