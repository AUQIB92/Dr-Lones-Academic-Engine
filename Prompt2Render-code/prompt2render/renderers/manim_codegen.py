"""Compile renderer-independent Scene IR into deterministic Manim source.

Unified 2D/3D compiler for the single primary ``manim`` renderer. ``use_3d``
selects native ``ThreeDScene`` with genuine Manim 3D mobjects (Sphere,
Surface, ParametricFunction, Line3D, Dot3D, ThreeDAxes, ...) and native
camera controls; otherwise a lightweight 2D ``Scene``. A scene may transition
between 2D mathematical explanation (fixed-in-frame titles/equations) and
genuine 3D visualization (world-space geometry) when pedagogically useful.

Lightweight/fast by construction: bounded surface resolution, bounded
particles/objects, no updaters, deterministic animation, capped run_times.
"""
from __future__ import annotations

from typing import Any

from .manim_mode import MAX_SURFACE_RESOLUTION

_MANIM_HEADER = """from manim import *
import math
import numpy as np
from prompt2render.objects import build_object
"""

_LAYOUT = """config.pixel_width = {w}
config.pixel_height = {h}
config.frame_rate = {fps}
"""


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def _scene_narration(scene: Any) -> str:
    narration = getattr(scene, "narration", "")
    if isinstance(narration, str):
        return narration
    return str(getattr(narration, "text", "") or "")


def _animation_type(item: Any) -> str:
    if isinstance(item, str):
        return item.lower().strip()
    if isinstance(item, dict):
        return str(item.get("type", "")).lower().strip()
    return str(getattr(item, "type", "")).lower().strip()


def _object_ids(scene: Any) -> dict[str, str]:
    result = {}
    for i, obj in enumerate(getattr(scene, "objects", []) or []):
        oid = str(getattr(obj, "id", f"obj_{i}"))
        safe = "".join(c if c.isalnum() or c == "_" else "_" for c in oid)
        if not safe or safe[0].isdigit():
            safe = f"obj_{i}"
        result[oid.lower()] = safe
    return result


def _registry_get(kind: str):
    """Registered spec for ``kind``, or None (never raises).

    Lazy import: the objects registry is optional infrastructure and must
    never break deterministic codegen when unavailable.
    """
    try:
        from prompt2render.objects import get_registry

        return get_registry().get(kind)
    except Exception:
        return None


#: Native 3D kinds emitted directly (not via build_object). Lowercase.
_NATIVE_3D_KINDS = frozenset({
    "sphere", "surface", "parametricsurface", "parametricfunction",
    "parametric", "line3d", "dot3d", "threedaxes", "cube", "cylinder",
    "cone", "torus", "arrow3d", "prism", "tetrahedron", "octahedron",
    "dodecahedron", "icosahedron",
})


def _clamp_surface_res(value: Any) -> int:
    """Clamp a surface resolution to the lightweight budget."""
    try:
        iv = int(value)
    except (TypeError, ValueError):
        return min(16, MAX_SURFACE_RESOLUTION)
    return max(4, min(int(iv), MAX_SURFACE_RESOLUTION))


def _emit_native_3d(safe: str, kind: str, params: dict) -> list[str]:
    """Emit one genuine native Manim 3D mobject (bounded, deterministic)."""
    k = str(kind or "").lower().replace("_", "").replace("-", "")
    lines: list[str] = []
    if k == "sphere":
        r = float(params.get("radius", 1.0) or 1.0)
        r = max(0.2, min(3.0, r))
        lines.append(f"        {safe} = Sphere(radius={r!r})")
    elif k in {"surface", "parametricsurface", "parametricfunction", "parametric"}:
        # Low-cost saddle demo surface; bounded resolution keeps 3D fast.
        # Real z-variation (x^2-y^2 scaled) -- never a flat z=0 sheet.
        res = _clamp_surface_res(params.get("resolution", 16))
        lines.append(
            f"        {safe} = Surface(")
        lines.append(
            f"            lambda u, v: np.array([u, v, 0.35 * (u**2 - v**2)]),")
        lines.append(
            f"            u_range=[-2, 2], v_range=[-2, 2], "
            f"resolution=({res}, {res}))")
    elif k == "line3d":
        # Genuine 3D trajectory with real depth (z varies along the path).
        lines.append(f"        {safe} = Line3D(start=[-3, -1, -1], end=[3, 1, 1])")
    elif k == "dot3d":
        lines.append(f"        {safe} = Dot3D(point=[0, 0, 0.5])")
    elif k == "threedaxes":
        lines.append(
            "        %s = ThreeDAxes(x_range=[-4,4,1], "
            "y_range=[-4,4,1], z_range=[-3,3,1])" % safe)
        lines.append(f"        {safe}.set_opacity(0.35)")
    elif k == "cube":
        side = max(0.3, min(3.0, float(params.get("side", 1.5) or 1.5)))
        lines.append(f"        {safe} = Cube(side_length={side!r})")
    elif k == "cylinder":
        lines.append(f"        {safe} = Cylinder(radius=0.6, height=2.0)")
    elif k == "cone":
        lines.append(f"        {safe} = Cone(base_radius=0.7, height=1.6)")
    elif k == "torus":
        lines.append(f"        {safe} = Torus(major_radius=1.2, minor_radius=0.35)")
    elif k == "arrow3d":
        lines.append(f"        {safe} = Arrow3D(start=[-2, 0, -0.5], end=[2, 0, 0.8])")
    else:
        # Prism-family fallback with real depth.
        lines.append(f"        {safe} = Prism(dimensions=[2.0, 1.0, 0.8])")
    return lines


def _camera_lines(cam_type: str) -> list[str]:
    """Native Manim 3D camera controls: orbit, dolly, zoom, focus, viewpoint."""
    cam_type = str(cam_type or "").lower()
    if cam_type in {"orbit", "slow_orbit"}:
        rate = 0.10 if cam_type == "slow_orbit" else 0.15
        return [
            "        self.move_camera("
            "phi=self.camera.get_phi(), "
            "theta=self.camera.get_theta() + 35 * DEGREES, "
            "run_time=2.0)",
            f"        self.begin_ambient_camera_rotation(rate={rate})",
        ]
    if cam_type in {"arc", "parallax"}:
        return [
            "        self.move_camera("
            "phi=self.camera.get_phi() - 12 * DEGREES, "
            "theta=self.camera.get_theta() + 40 * DEGREES, "
            "run_time=2.0)",
        ]
    if cam_type in {"dolly", "fly_through"}:
        return [
            "        self.move_camera("
            "distance=max(2.0, self.camera.get_distance() * 0.70), "
            "run_time=1.8)",
        ]
    if cam_type in {"zoom", "focus", "look_at", "follow"}:
        return [
            "        self.set_camera_orientation("
            "phi=62 * DEGREES, theta=-35 * DEGREES, zoom=1.15)",
            "        self.move_camera("
            "distance=max(2.0, self.camera.get_distance() * 0.85), "
            "run_time=1.5)",
        ]
    if cam_type in {"reveal", "wide"}:
        return [
            "        self.set_camera_orientation("
            "phi=68 * DEGREES, theta=-45 * DEGREES, distance=13)",
            "        self.move_camera("
            "theta=self.camera.get_theta() + 25 * DEGREES, "
            "run_time=1.8)",
        ]
    return []


def _animation_lines(scene: Any, use_3d: bool) -> list[str]:
    lines = []
    ids = _object_ids(scene)

    def find(prefixes):
        for oid, safe in ids.items():
            if any(p in oid for p in prefixes):
                return safe
        return None

    beam = find(("beam",))
    axis = find(("neutral", "axis"))
    fibers = find(("fiber",))
    stress = find(("stress",))
    stock = find(("stock", "video_motion", "kenburns", "worldphoto", "photo"))
    # Generic 3D finders
    surface = find(("surface", "parametric", "manifold", "mesh"))
    volume = find(("volume", "cube", "sphere", "torus"))
    vectorf = find(("vector", "field", "arrowfield"))
    trajectory = find(("trajectory", "path", "line3d", "orbit"))
    dots = find(("dot3d", "particle", "photon"))
    camera = getattr(scene, "camera", {}) or {}
    animations = getattr(scene, "animations", []) or []

    for item in animations:
        a = _animation_type(item)

        if "bend" in a and beam:
            # This is a visible semantic event. For true physical deformation,
            # a future Beam3D-specific deformation adapter can replace this.
            lines.append(f"        self.play({beam}.animate.rotate(0.08, axis=OUT), run_time=1.2)")
        elif ("neutral" in a or "highlight" in a) and axis:
            lines.append(f"        self.play(Indicate({axis}), run_time=1.0)")
        elif ("fiber" in a or "strain" in a) and fibers:
            lines.append(f"        self.play(Create({fibers}), run_time=1.4)")
        elif "stress" in a and stress:
            lines.append(f"        self.play(FadeIn({stress}), run_time=1.4)")
        elif stock and any(k in a for k in ("zoom_in", "zoom", "reveal", "fade")):
            # Stock photo/video-in-scene with motion: slow push-in over the
            # beat so fetched footage never sits frozen inside Manim.
            lines.append(f"        self.play({stock}.animate.scale(1.12), run_time=1.6)")
        elif stock and any(k in a for k in ("pan_left", "pan_right", "pan")):
            lines.append(f"        self.play({stock}.animate.shift(RIGHT * 0.6), run_time=1.6)")
        elif stock and any(k in a for k in ("zoom_out",)):
            lines.append(f"        self.play({stock}.animate.scale(0.9), run_time=1.6)")
        elif "compress" in a and fibers:
            lines.append(f"        self.play({fibers}.animate.scale(0.97), run_time=1.0)")
        elif "stretch" in a and fibers:
            lines.append(f"        self.play({fibers}.animate.scale(1.03), run_time=1.0)")
        elif use_3d and surface and any(k in a for k in ("surface", "parametric", "mesh", "manifold", "create", "reveal", "morph", "deform")):
            lines.append(f"        self.play(Create({surface}), run_time=1.6)")
        elif use_3d and vectorf and any(k in a for k in ("vector", "field", "flow", "create", "reveal")):
            lines.append(f"        self.play(Create({vectorf}), run_time=1.4)")
        elif use_3d and volume and any(k in a for k in ("volume", "reveal", "create", "build", "grow")):
            lines.append(f"        self.play(FadeIn({volume}), run_time=1.4)")
        elif use_3d and trajectory and any(k in a for k in ("trace", "trajectory", "path", "orbit", "follow", "reveal", "create")):
            lines.append(f"        self.play(Create({trajectory}), run_time=1.6)")
        elif use_3d and dots and any(k in a for k in ("particle", "photon", "flow", "spawn", "pulse", "propagat")):
            lines.append(f"        self.play(FadeIn({dots}), run_time=1.2)")
        elif use_3d and any(k in a for k in ("trace", "highlight", "transform", "emphasize", "pulse", "orbit_reveal")):
            # Generic fallback for 3D: highlight the first 3D object found.
            target = surface or trajectory or vectorf or volume or dots or beam or axis or fibers
            if target:
                lines.append(f"        self.play(Indicate({target}), run_time=1.0)")
        elif not use_3d and any(k in a for k in ("reveal", "fade", "highlight", "transform", "trace", "hold", "emphasize")):
            # 2D temporal beat: keep every narration sentence visually alive.
            target = beam or axis or fibers or stress or stock or surface or vectorf or volume
            if target:
                if "highlight" in a or "emphasize" in a or "trace" in a:
                    lines.append(f"        self.play(Indicate({target}), run_time=1.0)")
                else:
                    lines.append(f"        self.play(FadeIn({target}), run_time=0.8)")

    if use_3d:
        # CameraSpec is a dataclass in current SceneIR, a dict in older
        # callers/tests -- read either shape.
        if isinstance(camera, dict):
            cam_type = str(camera.get("type", "")).lower()
        else:
            cam_type = str(getattr(camera, "type", "") or "").lower()
        lines.extend(_camera_lines(cam_type))

    return lines


def _is_native_3d_kind(kind: str) -> bool:
    k = str(kind or "").lower().replace("_", "").replace("-", "")
    return k in {t.replace("_", "").replace("-", "") for t in _NATIVE_3D_KINDS}


def compile_manim_source(
    scene: Any,
    use_3d: bool = False,
    width: int = 1920,
    height: int = 1080,
    fps: int = 30,
) -> str:
    """Compile the Scene IR without an LLM or exec.

    In 3D mode, genuine native Manim 3D mobjects are emitted directly
    (Sphere/Surface/ParametricFunction/Line3D/Dot3D/ThreeDAxes/...) with a
    native ThreeDScene camera; other concepts go through build_object().
    Fixed-in-frame titles/equations allow one scene to transition between
    2D mathematical explanation and genuine 3D visualization. Everything is
    bounded and deterministic so 3D stays fast.
    """
    sid = "".join(c if c.isalnum() else "_" for c in scene.scene_id) or "Scene"
    base = "ThreeDScene" if use_3d else "Scene"

    lines = [
        _MANIM_HEADER.strip(),
        "",
        _LAYOUT.format(w=width, h=height, fps=fps).strip(),
        "",
        f"class Scene{sid}({base}):",
        "    def construct(self):",
    ]

    if use_3d:
        lines += [
            "        # --- Native 3D: ThreeDScene camera (Manim Community 0.21+) ---",
            "        # Genuine 3D below: volumetric mobjects + moving camera,",
            "        # never 2D objects parked at z=0.",
            "        self.set_camera_orientation(phi=68 * DEGREES, theta=-45 * DEGREES, distance=12)",
            "        # Keep titles/labels fixed in frame so they don't drift with the 3D camera",
        ]

    pedagogy = getattr(scene, "pedagogy", None)
    title_text = getattr(pedagogy, "concept", None) or getattr(scene, "scene_id", "Scene")
    if use_3d:
        lines.append(f'        title = Text("{_esc(str(title_text))}", font_size=34).to_edge(UP)')
        lines.append("        self.add_fixed_in_frame_mobjects(title)")
        lines.append("        self.play(Write(title), run_time=0.8)")
    else:
        lines.append(f'        title = Text("{_esc(str(title_text))}", font_size=34).to_edge(UP)')
        lines.append("        self.play(Write(title), run_time=0.8)")

    objects = getattr(scene, "objects", []) or []
    # Lightweight cap: at most MAX objects get full reveals; extras fade fast.
    from .manim_mode import MAX_3D_OBJECTS
    for i, obj in enumerate(objects):
        oid = str(getattr(obj, "id", f"obj_{i}"))
        safe = "".join(c if c.isalnum() or c == "_" else "_" for c in oid)
        if not safe or safe[0].isdigit():
            safe = f"obj_{i}"

        kind = str(getattr(obj, "kind", "") or getattr(obj, "type", "") or "")
        params = dict(getattr(obj, "params", {}) or getattr(obj, "parameters", {}) or {})

        if not kind or (_registry_get(kind) is None and not (use_3d and _is_native_3d_kind(kind))):
            # No resolvable kind: emitting build_object('') (or an
            # unregistered name) would fail validation and raise at render
            # time, so skip honestly with a comment instead.
            lines.append(
                f"        # object {safe!r} has no registered kind "
                f"({kind!r}); skipped -- no build_object call emitted"
            )
            continue

        if use_3d and _is_native_3d_kind(kind):
            lines.append(f"        # Native 3D object: {kind} (bounded, deterministic)")
            lines.extend(_emit_native_3d(safe, kind, params))
        else:
            args = ", ".join(f"{k}={v!r}" for k, v in params.items())
            if args:
                args += ", "
            args += f"_budget={getattr(scene, 'complexity_budget', 'MEDIUM')!r}"
            lines.append(f"        {safe} = build_object({kind!r}, {args})")

        pos = getattr(obj, "position", None)
        if pos is not None:
            # 3D positions may be 3-tuples; 2D positions are 2-tuples.
            try:
                pt = tuple(pos) if isinstance(pos, (list, tuple)) else (pos,)
                lines.append(f"        {safe}.move_to(np.array({pt!r}, dtype=float))")
            except Exception:
                lines.append(f"        {safe}.move_to(np.array({tuple(pos)!r}, dtype=float))")

        # In 3D, surface/volume objects live in world space; labels stay in frame.
        if use_3d and kind.lower() in {"text", "label", "caption", "badge"}:
            lines.append(f"        self.add_fixed_in_frame_mobjects({safe})")
        # Bounded reveal: keep every beat communicative, never a long static hold.
        reveal_time = 0.5 if i < MAX_3D_OBJECTS else 0.3
        lines.append(f"        self.play(FadeIn({safe}), run_time={reveal_time})")

    anim_lines = _animation_lines(scene, use_3d)
    lines.extend(anim_lines)
    # Temporal guarantee: a 3D scene with no derived beats still moves --
    # reveal the geometry AND move the camera rather than holding static.
    if use_3d and not anim_lines:
        lines.append("        # 2D->3D transition beat: geometry first, then viewpoint")
        lines.append("        self.move_camera("
                     "phi=self.camera.get_phi() - 10 * DEGREES, "
                     "theta=self.camera.get_theta() + 30 * DEGREES, "
                     "run_time=1.8)")

    # Keep compatibility with Scene variants that expose overlays.
    for overlay in getattr(scene, "overlays", []) or []:
        content = _esc(str(getattr(overlay, "content", "")))
        otype = str(getattr(overlay, "type", "") or "").lower()
        if otype == "mathtex":
            if use_3d:
                lines.append(f'        _math = MathTex(r"{content}").to_edge(DOWN)')
                lines.append("        self.add_fixed_in_frame_mobjects(_math)")
                lines.append("        self.add(_math)")
            else:
                lines.append(f'        self.add(MathTex(r"{content}").to_edge(DOWN))')
        elif content:
            if use_3d:
                lines.append(f'        _lbl = Text("{content}", font_size=24).to_edge(DOWN)')
                lines.append("        self.add_fixed_in_frame_mobjects(_lbl)")
                lines.append("        self.add(_lbl)")
            else:
                lines.append(f'        self.add(Text("{content}", font_size=24).to_edge(DOWN))')

    has_math_overlay = any(
        str(getattr(o, "type", "") or "").lower() == "mathtex"
        for o in (getattr(scene, "overlays", []) or []))
    if use_3d:
        # Axes are optional context, not the definition of 3D.  Low opacity so
        # they aid orientation without competing with the main objects.
        lines.append("        axes = ThreeDAxes(x_range=[-4,4,1], y_range=[-4,4,1], z_range=[-3,3,1])")
        lines.append("        axes.set_opacity(0.22)")
        # Played reveal (not a bare add): every 3D scene keeps at least two
        # communicative beats and never holds a static frame.
        lines.append("        self.play(Create(axes), run_time=0.8)")
        # Gentle ambient rotation helps reveal depth when the brief asks for orbit.
        # Bounded rate keeps 3D fast and deterministic (no free-spinning).
        cam = getattr(scene, "camera", {}) or {}
        ctype = str(cam.get("type", "") if isinstance(cam, dict) else getattr(cam, "type", "") or "").lower()
        if ctype in {"orbit", "slow_orbit"}:
            lines.append("        self.begin_ambient_camera_rotation(rate=0.12)")
        if has_math_overlay:
            lines.append("        # 2D<->3D transition: math stays fixed-in-frame while")
            lines.append("        # world-space geometry moves underneath it.")

    # Bounded hold: every beat must communicate; never freeze on a static
    # diagram. The encoder pads to the narration length -- the scene itself
    # stays alive with short, purposeful motion instead of a long wait.
    wait = max(0.5, min(float(getattr(scene, "duration", 2.0) or 2.0), 2.0))
    lines.append(f"        self.wait({wait})")

    narration = _scene_narration(scene)
    if narration:
        if use_3d:
            lines.append(f'        _nar = Text("{_esc(narration[:120])}", font_size=18).to_edge(DOWN)')
            lines.append("        self.add_fixed_in_frame_mobjects(_nar)")
            lines.append("        self.add(_nar)")
        else:
            lines.append(f'        self.add(Text("{_esc(narration[:120])}", font_size=20).to_edge(DOWN))')

    return "\n".join(lines) + "\n"
