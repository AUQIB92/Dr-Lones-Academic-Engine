"""BlenderRenderer: realistic 3D via a headless Blender subprocess.

Pipeline: Scene IR -> a *story* dict (pure Python, testable) -> one fixed
driver script executed by ``blender -b -P driver.py -- config.json`` -> PNG
frames -> ``visuals.normalise()`` -> the standard delivery clip.

Two decisions worth stating:

*The interesting logic never runs inside Blender.* ``compile_story`` turns a
Scene IR into a plain data dict here, where it can be unit-tested, diffed and
repaired without a Blender install. The driver is a constant: it interprets
that dict with :mod:`prompt2render.blenderkit` and cannot contain a syntax
error, because it is not generated per scene. That inverts the usual risk of
LLM-authored render code, and it is why a broken section fails as a data
problem (repairable at LOCAL scope) rather than as a code problem.

*Frames, not video.* Every other backend hands ``visuals.normalise()`` raw
output and lets it own resolution, fps, pixel format and exact frame count.
Blender does the same, so ``encode``/``finish``/the temporal verifier stay
completely unaware that a third renderer exists.

Blender is optional throughout: no Blender, no error -- routing reports the
gap and falls back. See :mod:`prompt2render.render_router`.
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .base import RenderResult, Renderer
from .presets import quality_preset

#: Marker the driver prints so the parent can find its own report line in a
#: very chatty Blender stdout.
_REPORT = "P2R_BLENDER_REPORT"

#: Fallback object kind for an IR type this kit has no shape for. A shape
#: worth warning about beats a section that renders empty.
_DEFAULT_KIND = "cube"

#: IR object type -> blenderkit primitive. Deliberately keyed on what the
#: thing *looks like*, not on the subject: "planet" and "atom" are both a
#: sphere, and the driver should not need a taxonomy of the curriculum.
_KIND_BY_TYPE: dict[str, tuple[str, dict]] = {
    "sphere": ("sphere", {}), "ball": ("sphere", {}), "planet": ("sphere", {}),
    # A star is its points and a sun is its light, so neither is a sphere
    # alias: aliasing is how a blue ball shipped under the name "star"
    # without tripping the missing-shape warning below (an alias is not a
    # *missing* shape). Both now have real geometry in blenderkit.
    "star": ("star", {"points": 5, "outer": 1.4, "inner": 0.6,
                      "thickness": 0.6, "inset": 0.76}),
    "sun": ("sun", {"radius": 1.2, "rays": 16, "ray_length": 0.7}),
    "atom": ("sphere", {"radius": 0.45}), "nucleus": ("sphere", {"radius": 0.7}),
    "cell": ("sphere", {"radius": 1.1}), "vesicle": ("sphere", {}),
    "cube": ("cube", {}), "box": ("cube", {}), "block": ("cube", {}),
    # Real hardware geometry (blenderkit._build_chip/_build_ram): a scaled
    # cube renders as an anonymous slab, which is exactly what a CPU and a
    # RAM stick must not look like.
    "chip": ("chip", {}), "processor": ("chip", {}), "die": ("chip", {}),
    "cpu": ("chip", {}), "core": ("chip", {"lid": 0.95}),
    "register": ("chip", {"width": 1.4, "depth": 1.4, "lid": 0.9}),
    "cache": ("chip", {"width": 1.2, "depth": 1.2, "lid": 0.8}),
    "ram": ("ram", {}), "memory": ("ram", {}), "memory module": ("ram", {}),
    # A discrete transistor is a D-shaped package with three leads, not the
    # anonymous cube the generic default would otherwise draw.
    "transistor": ("transistor", {"radius": 0.45, "height": 0.72, "legs": 3}),
    "laptop": ("laptop", {}), "notebook": ("laptop", {}),
    "mainframe": ("mainframe", {}), "server rack": ("mainframe", {}),
    "supercomputer": ("supercomputer", {}), "hpc": ("supercomputer", {}),
    # A server was a bare scaled cube, which is the anonymous slab the comment
    # above warns about: the producer reported the "server" image as wrong, and
    # it is -- at any close camera angle the render is one flat grey face,
    # measured on lesson 35 as a 1024x1024 image containing nothing but a plane.
    # The kit already builds a real cabinet for "server rack"; use it.
    "server": ("mainframe", {}), "rack": ("mainframe", {}),
    "board": ("cube", {"scale": [2.6, 2.6, 0.1]}),
    "motherboard": ("motherboard", {}), "mainboard": ("motherboard", {}),
    "node": ("cube", {"scale": [0.7, 0.7, 0.7]}),
    "cylinder": ("cylinder", {}), "pipe": ("cylinder", {"radius": 0.25}),
    "wire": ("cylinder", {"radius": 0.06}), "cable": ("cylinder", {"radius": 0.09}),
    "shaft": ("cylinder", {"radius": 0.2}), "piston": ("cylinder", {"radius": 0.5}),
    "tank": ("cylinder", {"radius": 0.9, "depth": 2.4}),
    "cone": ("cone", {}), "nozzle": ("cone", {"radius_bottom": 0.6}),
    "plane": ("plane", {}), "ground": ("plane", {"size": 14.0}),
    "floor": ("plane", {"size": 14.0}), "table": ("plane", {"size": 6.0}),
    "surface": ("plane", {"size": 6.0}), "wall": ("plane", {"size": 8.0}),
    "torus": ("torus", {}), "ring": ("torus", {"minor_radius": 0.12}),
    "gear": ("gear", {"teeth": 14, "outer": 1.0, "root": 0.76,
                      "thickness": 0.34}),
    "sprocket": ("gear", {"teeth": 18, "outer": 1.0, "root": 0.82}),
    "pinion": ("gear", {"teeth": 8, "outer": 0.62, "root": 0.44,
                        "thickness": 0.34}),
    "coil": ("torus", {"major_radius": 1.2, "minor_radius": 0.1}),
    "loop": ("torus", {"major_radius": 1.4, "minor_radius": 0.08}),
    "grid": ("grid", {"size": 10.0}), "lattice": ("grid", {"size": 8.0}),
    "axes": ("axes", {}), "coordinate_axes": ("axes", {}),
    "coordinate_system": ("axes", {}), "frame": ("axes", {}),
    "trajectory": ("polyline", {}), "orbit_path": ("polyline", {}),
    "ray": ("polyline", {"bevel": 0.03}), "beam": ("polyline", {"bevel": 0.05}),
    "link": ("polyline", {"bevel": 0.05}), "edge": ("polyline", {"bevel": 0.04}),
    "path": ("polyline", {}), "wave": ("polyline", {"bevel": 0.05}),
}

#: Types whose Blender kind is another *name for the same form*: a ball is a
#: sphere, a wire is a cylinder, a die is a chip package. Every type whose
#: kind is not its own name must appear here or in :data:`_STAND_INS`, and
#: ``test_blender_renderer`` asserts that partition. The defect this guards
#: was invisible precisely because nothing recorded the claim: "star" pointed
#: at the sphere primitive and no line said whether a ball was a star or a
#: lie, so nothing warned and the ball shipped.
_SAME_FORM_TYPES: frozenset[str] = frozenset({
    # Round bodies: a ball, a planet, a nucleus and a vesicle are all spheres
    # -- only the surface detail differs, never the form.
    "ball", "planet", "nucleus", "vesicle",
    # Boxes and slabs: a node, a board, a tower case and a cabinet are boxes.
    "box", "block", "node", "board", "server", "rack",
    # A mainboard is a motherboard: same object, other name. Declared here
    # because the renderer refuses undeclared substitutions, which is how
    # this was caught.
    "mainboard",
    # Tubes and cones: a pipe, wire, cable, shaft, piston and tank are
    # cylinders; a nozzle is a cone.
    "pipe", "wire", "cable", "shaft", "piston", "tank", "nozzle",
    # Flat references: a ground, floor, table, surface and wall are planes,
    # and a bare board is a plane too.
    "ground", "floor", "table", "surface", "wall", "motherboard",
    # Lines: a ray, beam, link, edge, path, orbit, trajectory and wave are
    # polylines -- a wave is only honest because a polyline can curve, and
    # the compiler already warns when one is drawn as a straight span.
    "ray", "beam", "link", "edge", "path", "orbit_path", "trajectory", "wave",
    # Rings and grids.
    "loop", "ring", "lattice",
    # The three axes drawn as one frame.
    "coordinate_axes", "coordinate_system", "frame",
    # Hardware words for the same modelled package: a CPU, processor, die,
    # core, register and cache are the kit's chip geometry; memory and a
    # memory module are the RAM stick; a notebook is a laptop; a sprocket and
    # a pinion are toothed wheels; a server rack is the cabinet builder; HPC
    # is a supercomputer.
    "cpu", "processor", "die", "core", "register", "cache",
    "memory", "memory module", "notebook", "sprocket", "pinion",
    "server rack", "hpc",
})

#: Types the kit has no honest geometry for, kept out of
#: :data:`_SAME_FORM_TYPES` so the substitution is *announced* rather than
#: silent. A scene that asks for an atom must not lose the atom -- but nothing
#: may pretend a ball is one either, so the producer is told what is missing.
_STAND_INS: dict[str, str] = {
    "atom": "a ball is not an atom; the orbiting electrons are the lesson",
    "cell": "a ball is not a cell; the membrane and organelles are the lesson",
    "coil": "a ring is not a coil; the turns of a helix are the lesson",
}


def shape_substitution(obj_type: str, kind: str) -> str:
    """Why ``obj_type`` is not drawn as itself; '' when it honestly is.

    Called by both compilers so a section render and an object still agree on
    what is real. Anything that reaches a primitive without a same-form
    declaration is reported, which is what turns a silent alias into a
    recorded one.
    """
    if not obj_type or kind == obj_type or obj_type in _SAME_FORM_TYPES:
        return ""
    reason = _STAND_INS.get(obj_type, "the kit has no geometry for it")
    return f"{obj_type!r} is drawn as a {kind} stand-in: {reason}"


#: Types that read as mechanism rather than geometry, so they get metal.
_METALLIC = {"gear", "shaft", "piston", "engine", "robot", "arm", "turbine",
             "rack", "server", "chassis", "bracket", "bearing", "rod", "pipe",
             "nozzle", "coil", "cylinder"}

_LABEL_BY_TYPE = {"label": "label", "caption": "caption", "text": "label",
                  "mathtex": "label"}


#: Label colour used when an object carries a label but no explicit colour.
_TEXT_COLOUR = (0.92, 0.94, 0.97, 1.0)

#: Palette shared with the driver through the story dict, never imported from
#: it: ``blenderkit`` imports ``bpy`` and so cannot be loaded in this process.
#: A planner says "subject"; the story carries the actual colour.
_PALETTE = {
    "subject": (0.16, 0.45, 0.95, 1.0),
    "secondary": (0.30, 0.80, 0.55, 1.0),
    "accent": (1.00, 0.72, 0.20, 1.0),
    "warning": (0.94, 0.28, 0.24, 1.0),
    "neutral": (0.72, 0.74, 0.78, 1.0),
    "metal": (0.55, 0.57, 0.60, 1.0),
    "text": _TEXT_COLOUR,
    "x": (0.90, 0.24, 0.24, 1.0),
    "y": (0.30, 0.80, 0.40, 1.0),
    "z": (0.24, 0.48, 0.95, 1.0),
}


def _colour(name: str | None) -> tuple | None:
    """Resolve a palette name or a literal [r,g,b] into an RGBA tuple."""
    if name is None:
        return None
    if isinstance(name, (list, tuple)):
        parts = [float(v) for v in name][:3]
        if not parts:
            return None
        while len(parts) < 4:
            parts.append(1.0)
        return tuple(parts)
    key = str(name).strip().lower()
    if key in _PALETTE:
        return _PALETTE[key]
    # A 0xRRGGBB / #RRGGBB literal from a planner, scaled to Blender's 0..1.
    match = re.fullmatch(r"#?([0-9a-f]{6})", key)
    if match:
        value = int(match.group(1), 16)
        return (((value >> 16) & 255) / 255.0, ((value >> 8) & 255) / 255.0,
                (value & 255) / 255.0, 1.0)
    return None


def _params(obj: Any) -> dict:
    raw = getattr(obj, "params", None)
    if isinstance(raw, dict):
        return dict(raw)
    if isinstance(raw, str):
        try:
            loaded = json.loads(raw)
            if isinstance(loaded, dict):
                return loaded
        except Exception:
            pass
    return {}


def _vec(value, default):
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        return [float(value[0]), float(value[1]), float(value[2])]
    return list(default)


def _orbit_points(radius: float, count: int = 64, plane: str = "xy") -> list:
    """A closed circle of points: an orbit or a path, drawn as a tube."""
    pts = []
    for i in range(count + 1):
        angle = 2.0 * math.pi * i / count
        if plane == "xz":
            pts.append([radius * math.cos(angle), 0.0, radius * math.sin(angle)])
        elif plane == "yz":
            pts.append([0.0, radius * math.cos(angle), radius * math.sin(angle)])
        else:
            pts.append([radius * math.cos(angle), radius * math.sin(angle), 0.0])
    return pts


def compile_story(scene: Any) -> dict:
    """Translate a Scene IR into the driver's story: plain JSON, no code.

    This is where renderer-independent meaning becomes 3D. The mapping is
    driven by shape keywords, so a new subject needs no new code -- and an
    unmapped object still appears, as a cube with a warning, rather than
    silently vanishing from the frame.
    """
    objects: list[dict] = []
    warnings: list[str] = []
    camera_target = ""
    ring_seen = False

    for spec in list(getattr(scene, "objects", []) or []):
        obj_type = str(getattr(spec, "type", "") or "").strip().lower()
        params = _params(spec)
        name = str(getattr(spec, "id", "") or obj_type or "object")
        label = str(getattr(spec, "label", "") or "").strip()
        kind, base = _KIND_BY_TYPE.get(obj_type, (_DEFAULT_KIND, {}))
        if obj_type not in _KIND_BY_TYPE:
            warnings.append(
                f"object {name!r} has no Blender shape for type "
                f"{obj_type!r}; drawn as a {_DEFAULT_KIND}")
        else:
            note = shape_substitution(obj_type, kind)
            if note:
                warnings.append(f"object {name!r}: {note}")
        entry = {"kind": kind, "name": name, "params": dict(base)}
        entry["params"].update({k: v for k, v in params.items()
                                if k in ("location", "position", "size",
                                         "radius", "depth", "scale", "rotation",
                                         "points", "major_radius", "minor_radius",
                                         "subdivisions", "vertices")})
        if "position" in entry["params"]:
            entry["params"]["location"] = entry["params"].pop("position")
        colour = _colour(params.get("color") or params.get("colour"))
        if colour is None and label:
            colour = _colour("text")
        entry["material"] = {
            "color": list(colour) if colour else None,
            "metallic": 0.85 if obj_type in _METALLIC else 0.0,
            "roughness": 0.25 if obj_type in _METALLIC else 0.5,
            "emission": float(params.get("emission", 0.0)),
        }
        if kind == "axes":
            entry["params"].setdefault("length", float(params.get("length", 3.0)))
        if kind == "polyline" and not entry["params"].get("points"):
            if obj_type in ("orbit_path", "trajectory", "loop", "coil"):
                entry["params"]["points"] = _orbit_points(
                    float(params.get("radius", 2.5)))
                ring_seen = True
            else:
                entry["params"]["points"] = [[-2, 0, 0], [2, 0, 0]]
                warnings.append(f"polyline {name!r} had no points; drew a span")
        if kind == "sphere":
            entry["params"].setdefault("radius", float(params.get("radius", 1.0)))
        objects.append(entry)
        if not camera_target and float(getattr(spec, "importance", 0.0) or 0.0) >= 0.5:
            camera_target = name

    overlays: list[dict] = []
    for spec in list(getattr(scene, "overlays", []) or []):
        kind = _LABEL_BY_TYPE.get(str(getattr(spec, "type", "")).lower())
        content = str(getattr(spec, "content", "") or "").strip()
        if not content:
            continue
        if kind is None:
            # An arrow overlay is geometry in 3D, not a billboard sticker.
            if str(getattr(spec, "type", "")).lower() == "arrow":
                overlays.append({"kind": "arrow", "text": content,
                                 "target": getattr(spec, "target", ""),
                                 "start": float(getattr(spec, "start", 0.0) or 0.0),
                                 "end": float(getattr(spec, "end", 0.0) or 0.0),
                                 "params": _params(spec)})
                continue
            warnings.append(f"overlay type {getattr(spec, 'type', '')!r} is not "
                            "renderable in 3D; skipped")
            continue
        # The span travels with the label: the driver gates visibility on it,
        # otherwise every caption in the scene is on screen for the whole clip.
        overlays.append({"kind": kind, "text": content,
                         "target": getattr(spec, "target", ""),
                         "start": float(getattr(spec, "start", 0.0) or 0.0),
                         "end": float(getattr(spec, "end", 0.0) or 0.0),
                         "params": _params(spec)})

    animations: list[dict] = []
    camera = getattr(scene, "camera", None)
    cam_type = str(getattr(camera, "type", "") or "static").lower()
    for spec in list(getattr(scene, "animations", []) or []):
        anim_type = str(getattr(spec, "type", "") or "").lower()
        detail = dict(getattr(spec, "detail", {}) or {})
        refs_fn = getattr(spec, "refs", None)
        refs = list(refs_fn()) if callable(refs_fn) else []
        extra = detail.get("objects")
        if isinstance(extra, (list, tuple)):
            refs += [str(r) for r in extra if str(r)]
        start = float(getattr(spec, "start", 0.0) or 0.0)
        end = float(getattr(spec, "end", 0.0) or 0.0)
        if anim_type in ("orbit", "spin", "rotate", "rotation", "orbit_reveal"):
            animations.append({"kind": "spin", "refs": refs or [camera_target],
                               "axis": detail.get("axis", "z"),
                               "turns": float(detail.get("turns", 1.0)),
                               "start": start, "end": end})
        elif anim_type in ("particle_flow", "signal", "flow", "trace"):
            animations.append({"kind": "travel", "refs": refs,
                               "start": start, "end": end,
                               "loops": float(detail.get("loops", 1.0))})
        elif anim_type in ("transform", "morph"):
            animations.append({"kind": "transform", "refs": refs,
                               "scale": detail.get("scale", [1, 1, 1]),
                               "start": start, "end": end})
        elif anim_type in ("reveal", "fade", "grow", "push_in"):
            animations.append({"kind": "grow", "refs": refs or [camera_target],
                               "start": start, "end": end})
        elif anim_type not in ("hold", "highlight", ""):
            warnings.append(f"animation type {anim_type!r} has no Blender "
                            "equivalent; skipped")

    if cam_type in ("orbit", "slow_orbit", "arc", "fly_through", "dolly",
                    "follow") and not any(a["kind"] == "camera" for a in animations):
        animations.append({"kind": "camera", "motion": cam_type,
                           "detail": dict(getattr(camera, "detail", {}) or {}),
                           "target": camera_target, "start": 0.0,
                           "end": float(getattr(scene, "duration", 5.0) or 5.0)})

    return {
        "objects": objects,
        "overlays": overlays,
        "animations": animations,
        "target": camera_target or (objects[0]["name"] if objects else ""),
        "camera": {"type": cam_type,
                   "detail": dict(getattr(camera, "detail", {}) or {})},
        "lighting": dict(getattr(scene, "lighting", {}) or {}),
        "warnings": warnings,
        "orbit_ring": ring_seen,
    }


#: Camera framings for an object still, in Blender's Z-up world with the
#: camera on -Y. A still is composed by choosing a view, not by animating.
VIEWS: dict[str, list[float]] = {
    "front": [0.0, -7.5, 0.4],
    "three_quarter": [5.6, -5.6, 3.6],
    "side": [-7.5, 0.0, 0.4],
    "top": [0.02, 0.02, 7.5],
    "iso": [6.2, -6.2, 6.2],
}


def compile_object_story(spec: dict) -> dict:
    """A single object spec -> the same story dict a Scene IR compiles to.

    Deliberately the *same* shape, so the driver, the failure classes and the
    repair path are shared between "render a section" and "render one image
    of this object" -- there is no second pipeline to keep honest.
    """
    shape = str(spec.get("shape") or spec.get("kind") or "").strip().lower()
    kind, base = _KIND_BY_TYPE.get(shape, (_DEFAULT_KIND, {}))
    from prompt2render import cfg

    name = cfg.safe_path_component(
        str(spec.get("name") or shape or "object")) or "object"
    warnings = []
    if shape and shape not in _KIND_BY_TYPE:
        warnings.append(
            f"no Blender shape for {shape!r}; rendering a {_DEFAULT_KIND} "
            f"(known: {', '.join(sorted(_KIND_BY_TYPE)[:12])}...)")
    else:
        note = shape_substitution(shape, kind)
        if note:
            warnings.append(note)
    colour = _colour(spec.get("material") or spec.get("color"))
    metallic = 0.85 if (shape in _METALLIC
                        or str(spec.get("material", "")).lower() == "metal") else 0.0
    view = str(spec.get("view") or "three_quarter").strip().lower()
    if view not in VIEWS:
        warnings.append(f"unknown view {view!r}; using three_quarter")
        view = "three_quarter"
    return {
        "objects": [{
            "kind": kind, "name": name,
            "params": {**base, "location": [0.0, 0.0, 0.0]},
            "material": {
                "color": list(colour) if colour else None,
                "metallic": metallic,
                "roughness": 0.25 if metallic else float(
                    spec.get("roughness", 0.5)),
                "emission": float(spec.get("emission", 0.0)),
            },
        }],
        "overlays": [],
        "animations": [],
        "target": name,
        "camera": {"type": "static", "detail": {"location": list(VIEWS[view])}},
        "lighting": {},
        "warnings": warnings,
        "orbit_ring": False,
    }


def render_object_still(spec: dict, out_png: Path,
                        workdir: Path | None = None,
                        timeout_s: int | None = None) -> RenderResult:
    """Render one realistic image of one object, for Manim to animate.

    This is the primary Blender role in the pipeline: a photoreal gear, heart
    or CPU die as a single transparent PNG, which Manim then moves, labels and
    reasons over. One raytraced frame instead of a thousand.
    """
    from prompt2render import cfg

    t0 = time.time()
    out_png = Path(out_png)
    errors: list[str] = []
    if not cfg.blender_cmd():
        errors.append("Blender not found (install it, or set P2R_BLENDER_CMD)")
    if errors:
        return RenderResult(ok=False, requested_renderer="blender",
                            selected_renderer="blender", errors=errors,
                            fallback_reason="; ".join(errors))

    size = int(spec.get("size") or cfg.env_int("P2R_BLENDER_STILL_SIZE", 1024))
    quality = str(spec.get("quality") or "preview")
    transparent = bool(spec.get("transparent", True))
    story = compile_object_story(spec)
    workdir = Path(workdir or out_png.parent / f".p2r_{out_png.stem}_still")
    render_cfg = {
        "mode": "still",
        "out_path": str(out_png.resolve() if not out_png.is_absolute()
                        else out_png),
        "width": size, "height": size, "fps": 1, "duration": 1.0,
        "engine": str(spec.get("engine") or cfg.blender_engine()),
        "samples": int(spec.get("samples")
                       or cfg.blender_samples(quality)),
        "device": str(spec.get("device") or cfg.blender_device()),
        "transparent": transparent,
        "package_root": str(cfg.ROOT),
        "frames_dir": str(workdir / "frames"),
        "view_transform": "Standard",
        # A near-black world would show through as dark fringing on an
        # alpha-overlaid image, so a transparent film gets a clear background.
        "background": [0.0, 0.0, 0.0, 0.0] if transparent else None,
    }
    out_png.parent.mkdir(parents=True, exist_ok=True)
    driver = build_blender_script(story, render_cfg, workdir)
    config = workdir / "p2r_blender.config.json"

    result = launch_blender(driver, config, workdir, timeout_s=timeout_s,
                            threads=cfg.blender_threads())
    produced = Path(render_cfg["out_path"])
    if not result.ok or not produced.is_file() or produced.stat().st_size <= 1024:
        finding_type, message, line = classify_failure(
            result.log, result.returncode,
            result.exception or (result.errors[0] if result.errors else ""))
        if produced.is_file() and produced.stat().st_size <= 1024:
            finding_type, message = ("blender_zero_frames",
                                     "still render produced an empty image")
        detail = message + (f" [line {line}]" if line else "")
        return RenderResult(
            ok=False, requested_renderer="blender", selected_renderer="blender",
            errors=[f"{finding_type}: {detail}"[:2000]] + result.errors[:6],
            fallback_reason=f"{finding_type}: {message}"[:2000],
            render_time_s=time.time() - t0)

    return RenderResult(
        ok=True, requested_renderer="blender", selected_renderer="blender",
        outputs=[produced], duration=1.0, resolution=(size, size), fps=1,
        warnings=[str(w) for w in story.get("warnings", [])]
        + [str(e) for e in result.errors[:8]],
        render_time_s=time.time() - t0)


def render_asset_still(model_path: Path | str, out_png: Path,
                       spec: dict | None = None,
                       workdir: Path | None = None,
                       timeout_s: int | None = None) -> RenderResult:
    """Render one transparent studio still of a fetched 3D model (GLB).

    Meshy (or any future provider) supplies realistic geometry; Blender
    lights, frames and photographs it; Manim animates the image. One
    frame, same contract as render_object_still.
    """
    from prompt2render import cfg

    t0 = time.time()
    out_png = Path(out_png)
    spec = dict(spec or {})
    errors: list[str] = []
    model = Path(model_path)
    if not cfg.blender_cmd():
        errors.append("Blender not found (install it, or set P2R_BLENDER_CMD)")
    if not model.is_file():
        errors.append(f"3D model not found: {model}")
    if errors:
        return RenderResult(ok=False, requested_renderer="blender",
                            selected_renderer="blender", errors=errors,
                            fallback_reason="; ".join(errors))

    size = int(spec.get("size") or cfg.env_int("P2R_BLENDER_STILL_SIZE", 1024))
    quality = str(spec.get("quality") or "preview")
    transparent = bool(spec.get("transparent", True))
    name = str(spec.get("name") or model.stem or "asset")
    story = {
        "objects": [{"name": name, "kind": "gltf", "role": "subject",
                     "params": {"path": str(model.resolve())},
                     "material": {}}],
        "overlays": [],
        "animations": [],
        "target": name,
        "camera": {"type": "static",
                   "detail": {"location": list(VIEWS.get(
                       str(spec.get("view") or "three_quarter"),
                       VIEWS["three_quarter"]))}},
        "lighting": {},
        "warnings": [],
        "orbit_ring": False,
    }
    workdir = Path(workdir or out_png.parent / f".p2r_{out_png.stem}_asset")
    render_cfg = {
        "mode": "still",
        "out_path": str(out_png.resolve() if not out_png.is_absolute()
                        else out_png),
        "width": size, "height": size, "fps": 1, "duration": 1.0,
        "engine": str(spec.get("engine") or cfg.blender_engine()),
        "samples": int(spec.get("samples") or cfg.blender_samples(quality)),
        "device": str(spec.get("device") or cfg.blender_device()),
        "transparent": transparent,
        "package_root": str(cfg.ROOT),
        "frames_dir": str(workdir / "frames"),
        "view_transform": "Standard",
        "background": [0.0, 0.0, 0.0, 0.0] if transparent else None,
    }
    out_png.parent.mkdir(parents=True, exist_ok=True)
    driver = build_blender_script(story, render_cfg, workdir)
    config = workdir / "p2r_blender.config.json"

    result = launch_blender(driver, config, workdir, timeout_s=timeout_s,
                            threads=cfg.blender_threads())
    produced = Path(render_cfg["out_path"])
    if not result.ok or not produced.is_file() or produced.stat().st_size <= 1024:
        finding_type, message, line = classify_failure(
            result.log, result.returncode,
            result.exception or (result.errors[0] if result.errors else ""))
        if produced.is_file() and produced.stat().st_size <= 1024:
            finding_type, message = ("blender_zero_frames",
                                     "still render produced an empty image")
        detail = message + (f" [line {line}]" if line else "")
        return RenderResult(
            ok=False, requested_renderer="blender", selected_renderer="blender",
            errors=[f"{finding_type}: {detail}"[:2000]] + result.errors[:6],
            fallback_reason=f"{finding_type}: {message}"[:2000],
            render_time_s=time.time() - t0)

    return RenderResult(
        ok=True, requested_renderer="blender", selected_renderer="blender",
        outputs=[produced], duration=1.0, resolution=(size, size), fps=1,
        warnings=[str(w) for w in story.get("warnings", [])]
        + [str(e) for e in result.errors[:8]],
        render_time_s=time.time() - t0)


@dataclass
class LaunchResult:
    """What one headless Blender invocation produced."""

    ok: bool
    frames: int = 0
    returncode: int = 0
    errors: list[str] = field(default_factory=list)
    report: dict = field(default_factory=dict)
    log: str = ""
    exception: str = ""


def _driver_text() -> str:
    """The fixed driver, written beside each generated scene.

    It is a constant rather than a template, so nothing about a scene can
    make Blender's own code fail: all per-scene variation lives in the JSON
    it reads.
    """
    return f'''"""Prompt2Render Blender driver -- generated, do not edit by hand.

Run by Blender, not by Prompt2Render:
    blender -b --factory-startup -P this.py -- config.json

Reads a story dict and executes it through prompt2render.blenderkit. Every
failure is recorded and reported on stdout rather than raised, so a partially
built scene still yields frames.
"""
import json
import os
import sys
import traceback

_CONFIG = sys.argv[-1] if sys.argv and sys.argv[-1].endswith(".json") else None
if _CONFIG is None:
    print("{_REPORT} " + json.dumps({{"ok": False, "written": 0,
          "errors": ["no config path passed after --"]}}))
    raise SystemExit(2)

with open(_CONFIG, "r", encoding="utf-8") as handle:
    cfg = json.load(handle)

report = {{"ok": False, "written": 0, "errors": []}}
try:
    # Blender's embedded interpreter puts PYTHONPATH in os.environ but not on
    # sys.path, so the package root is passed through the config and inserted
    # here -- without this, `import prompt2render` fails inside Blender only.
    _ROOT = (cfg.get("render") or {{}}).get("package_root")
    if _ROOT and _ROOT not in sys.path:
        sys.path.insert(0, str(_ROOT))
    from prompt2render import blenderkit as kit

    render = cfg.get("render") or {{}}
    story = cfg.get("story") or {{}}
    scene = kit.Scene(
        width=render.get("width", 1920), height=render.get("height", 1080),
        fps=render.get("fps", 30), duration=render.get("duration", 5.0),
        engine=render.get("engine", "cycles"),
        samples=render.get("samples", 32), device=render.get("device", "cpu"),
        transparent=render.get("transparent", False),
        background=render.get("background"))
    scene.set_color_management(render.get("view_transform", "Standard"))

    named = {{}}
    for item in story.get("objects") or []:
        kind = item.get("kind")
        params = dict(item.get("params") or {{}})
        name = item.get("name")
        material = item.get("material") or {{}}
        if kind == "gltf":
            # A fetched realistic model (e.g. Meshy GLB): its own materials
            # travel inside the file, so no set_material pass here.
            obj = scene.add_gltf(params.get("path"), name=name)
            if obj is not None:
                named[name] = obj
            continue
        if kind == "axes":
            made = scene.add_axes(name=name, **params)
            if made:
                named[name] = made[0]
            continue
        obj = scene.add_primitive(kind, name=name, **params) \\
            if kind not in ("polyline", "arrow", "text") else None
        if kind == "polyline" and params.get("points"):
            obj = scene.add_polyline(params.get("points"), name=name,
                                    bevel=params.get("bevel", 0.03))
        elif kind == "arrow":
            obj = scene.add_arrow(params.get("tail", (0, 0, 0)),
                                 params.get("head", (2, 0, 0)), name=name)
        elif kind == "text":
            obj = scene.add_text(params.get("body", ""), name=name,
                                location=params.get("location", (0, 0, 0)),
                                size=params.get("size", 0.6))
        if obj is None:
            continue
        named[name] = obj
        if (not obj.get("p2r_material_locked")
                and (material.get("color") is not None
                     or material.get("emission"))):
            scene.set_material(obj, color=material.get("color"),
                               metallic=material.get("metallic", 0.0),
                               roughness=material.get("roughness", 0.5),
                               emission=material.get("emission", 0.0))

    for item in story.get("overlays") or []:
        target = named.get(item.get("target"))
        if item.get("kind") == "arrow":
            params = item.get("params") or {{}}
            scene.add_arrow(params.get("tail", (0, 0, 0)),
                            params.get("head", (2, 0, 0)),
                            name="overlay_arrow", color=(0.9, 0.6, 0.2, 1.0))
            continue
        location = (item.get("params") or {{}}).get("location")
        if location is None and target is not None:
            # Up *and* toward the default camera: straight above the origin
            # lands inside the object's own silhouette at three-quarter view.
            location = (target.location.x, target.location.y - 0.9,
                        target.location.z + 1.35)
        label = scene.add_text(item.get("text", ""), name="label_" + str(item.get("target") or "x"),
                               location=location or (0, -2.5, 2.4),
                               size=(item.get("params") or {{}}).get("size", 0.5),
                               color=(0.92, 0.94, 0.97, 1.0))
        # A label is only on screen for its own span; without this every
        # caption in the scene renders for the entire clip. `duration`/`total`
        # are bound further down this script, so read them from source here.
        if label is not None:
            label_span = float(render.get("duration", 5.0) or 5.0)
            start_s = float(item.get("start") or 0.0)
            end_s = float(item.get("end") or 0.0) or label_span
            scene.show_between(label,
                               int(round(start_s * scene.fps)),
                               int(round(end_s * scene.fps)),
                               scene.frames)

    lighting = story.get("lighting") or {{}}
    if not lighting.get("none"):
        scene.lights_preset(energy=float(lighting.get("energy", 1000.0)),
                            sun_energy=float(lighting.get("sun", 3.0)))

    target_obj = named.get(story.get("target"))
    camera = scene.camera_add(
        location=(story.get("camera") or {{}}).get("detail", {{}}).get(
            "location", render.get("camera_location", [7.5, -7.5, 5.0])),
        lens=float((story.get("camera") or {{}}).get("detail", {{}}).get(
            "lens", render.get("lens", 50.0))),
        target=target_obj if target_obj is not None else None)

    duration = float(render.get("duration", 5.0) or 5.0)
    total = scene.frames
    for item in ([] if render.get("mode") == "still"
                 else story.get("animations") or []):
        first = max(1, int(round((item.get("start") or 0.0) * scene.fps))) + 1
        # Clamp `last` to at least one frame past `first`. A span shorter than
        # a frame (or one clipped by a shortened render) otherwise lands keys
        # out of order, and the curve then holds the *end* value from frame 1
        # -- measured as a "grows in at 28s" object sitting at full size from
        # the very first frame.
        last = max(first, min(total, max(1, int(round(
            (item.get("end") or duration) * scene.fps)))))
        refs = [named.get(ref) for ref in (item.get("refs") or [])]
        refs = [ref for ref in refs if ref is not None]
        kind = item.get("kind")
        if kind == "spin":
            for obj in refs or ([target_obj] if target_obj else []):
                scene.spin(obj, axis=item.get("axis", "z"),
                           turns=float(item.get("turns", 1.0)),
                           first_frame=first, last_frame=last)
        elif kind == "grow":
            for obj in refs or ([target_obj] if target_obj else []):
                scene.move(obj, "scale.x", first, last, 0.01, 1.0)
                scene.move(obj, "scale.y", first, last, 0.01, 1.0)
                scene.move(obj, "scale.z", first, last, 0.01, 1.0)
        elif kind == "travel" and refs:
            obj = refs[0]
            scene.spin(obj, axis="z", turns=float(item.get("loops", 1.0)),
                       first_frame=first, last_frame=last)
        elif kind == "transform" and refs:
            goal = item.get("scale") or [1, 1, 1]
            for obj in refs:
                for index, axis in enumerate("xyz"):
                    scene.move(obj, "scale." + axis, first, last,
                               getattr(obj.scale, axis), float(goal[index]))
        elif kind == "camera" and camera is not None:
            motion = item.get("motion")
            radius = float((item.get("detail") or {{}}).get("radius", 9.0))
            if motion in ("orbit", "slow_orbit", "arc"):
                scene.track_to(camera, target_obj) if target_obj else None
                scene.move(camera, "location.x", first, last, radius, radius * 0.55)
                scene.move(camera, "location.y", first, last, -radius, -radius * 0.55)
                scene.look_at(camera, (0, 0, 0))
            elif motion in ("dolly", "push_in", "fly_through"):
                near = float((item.get("detail") or {{}}).get("distance", 3.0))
                scene.move(camera, "location.z", first, last, 6.0, near)
            elif motion == "follow":
                scene.parent(camera, target_obj) if target_obj else None

    if render.get("mode") == "still":
        # Manim animates; Blender only has to supply one good image.
        framed = scene.frame_all(target_size=float(render.get("target_size", 2.0)))
        if framed:
            scene.fit_camera(camera, framed.get("size", 2.0),
                             fill=float(render.get("fill", 0.72)))
        still = str(render.get("out_path") or "")
        wrote = bool(still) and scene.render_still(still)
        report["written"] = 1 if wrote else 0
    else:
        report["written"] = scene.render_anim(
            render.get("frames_dir"), prefix=render.get("prefix", "f"))
    report["errors"] = list(scene.errors)
    report["ok"] = report["written"] > 0
except Exception:
    report["errors"].append(traceback.format_exc()[-4000:])

print("{_REPORT} " + json.dumps(report))
raise SystemExit(0 if report.get("ok") else 1)
'''


def build_blender_script(story: dict, render_cfg: dict, workdir: Path) -> Path:
    """Write the driver and its config sidecar; return the driver path.

    Config travels as JSON rather than argv or environment: Blender's embedded
    interpreter re-reads ``sys.argv`` after ``--``, and a file survives both
    that and a rerun of the exact same scene.
    """
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    driver = workdir / "p2r_blender.py"
    driver.write_text(_driver_text(), encoding="utf-8")
    config = workdir / "p2r_blender.config.json"
    config.write_text(json.dumps({"story": story, "render": render_cfg},
                                 indent=2, sort_keys=True), encoding="utf-8")
    return driver


def blender_command(driver: Path, config: Path, threads: int = 0) -> list[str]:
    """The headless argv. Never opens a window: ``-b`` is Blender's own flag."""
    from prompt2render import cfg

    cmd = [*cfg.blender_cmd(), "-b", "--factory-startup"]
    if int(threads or 0) > 0:
        cmd += ["-t", str(int(threads))]
    cmd += ["--python", str(driver), "--", str(config)]
    return cmd


def _blender_env() -> dict:
    """Environment for the subprocess: repo root on PYTHONPATH, UTF-8 stdout.

    The driver imports ``prompt2render.blenderkit``, so Blender's bundled
    interpreter has to be able to find the package -- which it will, via
    PYTHONPATH, without needing Prompt2Render's heavy dependencies installed
    into Blender's own site-packages.
    """
    from prompt2render import cfg

    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        [str(cfg.ROOT)] + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
    env["PYTHONIOENCODING"] = "utf-8"
    return env


# Error classes, in the order the parser applies them. Each maps to a
# harness finding_type so evidence classification and repair scoping work
# without the harness knowing what Blender is.
_ERROR_CLASSES = (
    ("blender_disk_full", ("No space left on device", "Errno 28",
                           "could not write", "Permission denied")),
    ("blender_timeout", ("Timed out after",)),
    ("blender_asset_missing", ("Cannot read '", "No such file or directory",
                               "could not open", "Failed loading",
                               "Can't load")),
    ("blender_syntax", ("SyntaxError", "IndentationError", "invalid syntax")),
    ("blender_crash", ("Traceback (most recent call last)",
                       "AttributeError", "TypeError", "ValueError",
                       "RuntimeError", "Error: Python:")),
)

#: A ``File ".../scene_04.py", line 88`` style location, deepest match wins.
_LINE_RE = re.compile(r'File "(?P<path>[^"]*)", line (?P<line>\d+)')


def parse_error_location(text: str) -> int | None:
    """Extract the line the driver failed on, for LOCAL-scope repair.

    Same idea as ``renderer_manim._crash_line_in_scene``: the harness can only
    patch one region when it is handed a line number, so a traceback without
    one costs a whole-scene regeneration instead of a targeted fix.
    """
    matches = list(_LINE_RE.finditer(text or ""))
    if not matches:
        return None
    return int(matches[-1].group("line"))


def classify_failure(log: str, returncode: int,
                     exception: str = "") -> tuple[str, str, int | None]:
    """Pure function: Blender's output -> (finding_type, message, line).

    Deterministic and tested directly, because what the harness does with a
    failure -- which repair it attempts, and how much of the scene it throws
    away -- follows from this classification.
    """
    blob = f"{exception}\n{log}"
    lowered = blob.lower()
    # `exception` arrives as a formatted string from launch_blender, so this
    # matches on content rather than a live type: a missing binary must read
    # as an environment gap (blender_missing), never as a scene crash the
    # harness would waste its repair budget trying to rewrite.
    if "filenotfounderror" in lowered or "blender not installed" in lowered:
        return ("blender_missing",
                "Blender executable not found (install it or set "
                f"P2R_BLENDER_CMD): {exception or log}"[:2000], None)
    for finding_type, needles in _ERROR_CLASSES:
        if finding_type == "blender_timeout":
            if "Timed out after" in blob:
                return ("blender_timeout",
                        "Blender render exceeded P2R_BLENDER_TIMEOUT; raise it "
                        "or lower P2R_BLENDER_SAMPLES"[:2000], None)
            continue
        if any(needle.lower() in lowered for needle in needles):
            line = parse_error_location(blob) if finding_type in (
                "blender_crash", "blender_syntax") else None
            detail = next((ln.strip() for ln in blob.splitlines()
                           if any(n.lower() in ln.lower() for n in needles)),
                          "")
            return (finding_type,
                    f"Blender {finding_type.replace('blender_', '')} "
                    f"{'near line ' + str(line) if line else ''}"
                    f"{': ' + detail[:1200] if detail else ''}"[:2000], line)
    if returncode != 0:
        tail = "\n".join(blob.strip().splitlines()[-12:])
        return ("blender_crash",
                f"Blender exited with code {returncode}: {tail}"[:2000],
                parse_error_location(blob))
    return ("blender_zero_frames",
            "Blender produced no frames (empty or corrupt render)"[:2000], None)


def launch_blender(driver: Path, config: Path, workdir: Path,
                   timeout_s: int | None = None,
                   threads: int = 0) -> LaunchResult:
    """Run one headless Blender render and report what came back.

    Returns a result rather than raising on every failure class, because the
    harness treats a render failure as evidence to repair from. A missing
    executable is the exception worth surfacing distinctly: no amount of
    scene repair fixes it, so it must not look like a code bug.
    """
    from prompt2render import cfg

    cmd = blender_command(driver, config, threads)
    if not cmd or cmd[0] in ("", None):
        return LaunchResult(ok=False,
                            errors=["blender not installed (set P2R_BLENDER_CMD)"],
                            exception="FileNotFoundError: blender not on PATH")
    timeout_s = int(timeout_s or cfg.blender_timeout())
    frames_dir = Path(workdir) / "frames"
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=timeout_s, env=_blender_env(),
            cwd=str(cfg.ROOT))
    except subprocess.TimeoutExpired as exc:
        return LaunchResult(ok=False, returncode=124,
                            errors=[f"Timed out after {timeout_s}s"],
                            exception=f"Timed out after {timeout_s}s",
                            log=str(exc.stdout or "")[-8000:])
    except FileNotFoundError as exc:
        return LaunchResult(ok=False, returncode=127,
                            errors=[f"Blender executable missing: {exc}"],
                            exception=f"FileNotFoundError: {exc}")
    except OSError as exc:
        return LaunchResult(ok=False, returncode=1,
                            errors=[f"could not launch Blender: {exc}"],
                            exception=f"OSError: {exc}")

    log = (proc.stdout or "") + "\n" + (proc.stderr or "")
    report: dict = {}
    for line in log.splitlines():
        if _REPORT in line:
            try:
                report = json.loads(line.split(_REPORT, 1)[1].strip())
            except Exception:
                pass
    written = int(report.get("written") or 0)
    counted = len(list(frames_dir.glob("f[0-9][0-9][0-9][0-9][0-9].png"))) \
        if frames_dir.is_dir() else 0
    frames = min(written, counted) if (written and counted) else max(written, counted)
    errors = [str(e) for e in (report.get("errors") or [])]
    ok = bool(report.get("ok")) and frames > 0
    return LaunchResult(ok=ok, frames=frames, returncode=proc.returncode,
                        errors=errors, report=report, log=log[-20000:])


class BlenderRenderer(Renderer):
    """Realistic 3D sections: physically-lit objects, assemblies, molecules."""

    name = "blender"

    def preflight(self, scene: Any) -> list[str]:
        from prompt2render import cfg

        errors: list[str] = []
        try:
            from prompt2render.scene_ir import preflight as _preflight
            errors.extend(_preflight(scene, check_tools=False).errors)
        except Exception as exc:  # pragma: no cover - schema is already valid
            errors.append(f"scene IR could not be preflighted: {exc}")
        if not cfg.blender_cmd():
            errors.append("Blender not found (install it, or set "
                          "P2R_BLENDER_CMD to the blender executable)")
        if shutil.which("ffmpeg") is None:
            errors.append("ffmpeg not found on PATH (required to encode frames)")
        duration = float(getattr(scene, "duration", 0.0) or 0.0)
        if duration <= 0:
            errors.append("scene has no duration to render")
        return errors

    def validate(self, scene: Any) -> list[str]:
        from prompt2render.scene_ir import preflight as _preflight
        return list(_preflight(scene, check_tools=False).errors)

    def render(self, scene: Any, out: Path, **opts: Any) -> RenderResult:
        from prompt2render import cfg

        t0 = time.time()
        duration = float(getattr(scene, "duration", 0.0) or 0.0)
        errors = self.preflight(scene)
        if errors:
            return RenderResult(ok=False, requested_renderer="blender",
                                selected_renderer="blender", errors=errors,
                                fallback_reason="; ".join(errors),
                                duration=duration)

        preset = quality_preset(str(opts.get("quality", "production")))
        safe_id = cfg.safe_path_component(getattr(scene, "scene_id", "scene"))
        workdir = Path(opts.get("workdir",
                                Path(out).parent / f".p2r_{safe_id}_bl")).resolve()
        out = Path(out)
        out = out.resolve() if not out.is_absolute() else out

        engine = str(opts.get("engine") or cfg.blender_engine())
        device = str(opts.get("device") or cfg.blender_device())
        samples = int(opts.get("samples") or cfg.blender_samples(preset.name))
        fps = int(opts.get("fps") or preset.fps)
        story = compile_story(scene)
        render_cfg = {
            "width": preset.width, "height": preset.height, "fps": fps,
            "duration": duration, "engine": engine, "samples": samples,
            "device": device,
            "transparent": bool(opts.get("transparent", False)),
            "frames_dir": str(workdir / "frames"), "prefix": "f",
            "package_root": str(cfg.ROOT),
            "view_transform": story.get("camera", {}).get(
                "detail", {}).get("view_transform", "Standard"),
        }
        driver = build_blender_script(story, render_cfg, workdir)
        config = workdir / "p2r_blender.config.json"

        result = launch_blender(driver, config, workdir,
                                timeout_s=opts.get("timeout_s"),
                                threads=cfg.blender_threads())
        warnings = [str(w) for w in story.get("warnings", [])]
        if not result.ok or result.frames <= 0:
            finding_type, message, line = classify_failure(
                result.log, result.returncode,
                result.exception or "; ".join(result.errors))
            detail = message + (f" [line {line}]" if line else "")
            return RenderResult(
                ok=False, requested_renderer="blender",
                selected_renderer="blender",
                errors=[f"{finding_type}: {detail}"[:2000]] + result.errors[:6],
                fallback_reason=f"{finding_type}: {message}"[:2000],
                duration=duration, render_time_s=time.time() - t0)

        # Blender's own per-object failures are real signal: the clip is
        # usable, but a missing part is exactly what a reviewer should see.
        warnings.extend(result.errors[:8])

        frames = workdir / "frames"
        raw = workdir / "raw.mp4"
        try:
            from .threejs import encode_frames
            encode_frames(frames, raw, fps)
        except Exception as exc:
            return RenderResult(ok=False, requested_renderer="blender",
                                selected_renderer="blender",
                                errors=[f"frame encode failed: {exc}"[:2000]],
                                duration=duration,
                                render_time_s=time.time() - t0)
        try:
            from prompt2render.visuals import normalise as _normalise
            _normalise(raw, out, duration)
        except Exception:
            shutil.copy2(raw, out)
        return RenderResult(ok=True, requested_renderer="blender",
                            selected_renderer="blender", outputs=[out],
                            duration=duration,
                            resolution=(preset.width, preset.height), fps=fps,
                            warnings=warnings,
                            render_time_s=time.time() - t0)

    def export(self, scene: Any, outdir: Path, **opts: Any) -> list[Path]:
        """Write the driver + config without rendering (inspect / debug)."""
        from prompt2render import cfg

        preset = quality_preset(str(opts.get("quality", "production")))
        target = Path(outdir)
        target.mkdir(parents=True, exist_ok=True)
        story = compile_story(scene)
        render_cfg = {"width": preset.width, "height": preset.height,
                      "fps": int(cfg.FPS),
                      "duration": float(getattr(scene, "duration", 5.0) or 5.0),
                      "engine": cfg.blender_engine(),
                      "samples": cfg.blender_samples(preset.name),
                      "device": "cpu", "frames_dir": str(target / "frames"),
                      "package_root": str(cfg.ROOT)}
        driver = build_blender_script(story, render_cfg, target)
        return [driver, target / "p2r_blender.config.json"]

    def cleanup(self, workdir: Path) -> None:
        try:
            if Path(workdir).is_dir():
                shutil.rmtree(workdir, ignore_errors=True)
        except Exception:
            pass
