"""Shared Blender studio: scene, camera, lights, materials, render settings.

Imported by every ``build_*.py`` script (``sys.path`` includes this dir).
Guarantees one consistent look across all assets so Manim can crossfade
straight -> buckled with zero camera/lighting pop.

Conventions (Blender 4.2, Z-up, meters):
* Camera looks at ``target`` from the -Y side with a slight elevation.
* Column assets: vertical, base at z=0, matched framing via ``COLUMN_FRAMING``.
* Film is transparent (RGBA PNG) so Manim composites over its own background.
* EEVEE for speed; 64 render samples is plenty for clean steel at 720p.
"""
from __future__ import annotations

import math

import bpy

RES_X, RES_Y = 1280, 720
SAMPLES = 64

# Matched framing for the tall column family (straight / buckled / imperfect).
COLUMN_TARGET = (0.0, 0.0, 2.5)
# 85mm lens, VERTICAL sensor fit -> vertical FOV ~16 deg; a 5.4 m column
# needs dist ~= 5.4 / (2*tan(8 deg)) ~= 19; 20 adds a safe margin.
COLUMN_DIST = 20.0
COLUMN_ELEV_DEG = 4.0


def clear_scene() -> None:
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    # Purge orphan datablocks so repeated background runs stay clean.
    for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.images):
        for x in list(coll):
            try:
                coll.remove(x)
            except Exception:
                pass


def setup_render() -> None:
    scene = bpy.context.scene
    # Blender >= 4.2 renamed EEVEE to EEVEE Next (id BLENDER_EEVEE_NEXT).
    for engine_id in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
        try:
            scene.render.engine = engine_id
            break
        except TypeError:
            continue
    try:
        scene.eevee.taa_render_samples = SAMPLES
    except AttributeError:
        pass
    scene.render.resolution_x = RES_X
    scene.render.resolution_y = RES_Y
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"


def setup_camera(target=(0.0, 0.0, 2.5), dist=11.0, elev_deg=4.0,
                 azim_deg=0.0) -> None:
    elev = math.radians(elev_deg)
    azim = math.radians(azim_deg)
    # Orbit the camera around the target's vertical axis: azim_deg=0 keeps
    # the historical straight-on -Y placement, and any other value swings the
    # camera sideways so a three-quarter view of a symmetric object (cryostat,
    # column, sphere) does not read as a flat elevation.
    loc = (
        target[0] - dist * math.cos(elev) * math.sin(azim),
        target[1] - dist * math.cos(elev) * math.cos(azim),
        target[2] + dist * math.sin(elev),
    )
    bpy.ops.object.camera_add(location=loc)
    cam = bpy.context.active_object
    # Track-to empty at the target: robust look-at without euler math.
    bpy.ops.object.empty_add(location=target)
    empty = bpy.context.active_object
    con = cam.constraints.new(type="TRACK_TO")
    con.target = empty
    con.track_axis = "TRACK_NEGATIVE_Z"
    con.up_axis = "UP_Y"
    bpy.context.scene.camera = cam
    cam.data.lens = 85.0  # long lens ~ orthographic feel, minimal perspective
    # Force vertical fit: with 16:9 output Blender would otherwise fit
    # horizontally and silently shrink the vertical FOV (~13.6 vs 16 deg),
    # cropping tall columns. VERTICAL guarantees vfov = 2*atan(12/85).
    cam.data.sensor_fit = "VERTICAL"


def scene_bounds():
    """World-space (min, max) corners of every visible mesh, or None.

    Ignores the ground/shadow-catcher plane and any parent empty, so the
    result is the subject's own extents -- which is what framing needs.
    """
    points = []
    deps = bpy.context.evaluated_depsgraph_get()
    for obj in bpy.context.scene.objects:
        if obj.type != "MESH" or obj.hide_render:
            continue
        if obj.name.lower().startswith(("ground", "shadow", "backdrop")):
            continue
        try:
            evaluated = obj.evaluated_get(deps)
            mesh = evaluated.to_mesh()
        except Exception:
            continue
        if mesh is None:
            continue
        try:
            matrix = evaluated.matrix_world
            for vertex in mesh.vertices:
                points.append(matrix @ vertex.co)
        except Exception:
            pass
        finally:
            try:
                evaluated.to_mesh_clear()
            except Exception:
                pass
    if not points:
        return None
    lo = [min(p[i] for p in points) for i in range(3)]
    hi = [max(p[i] for p in points) for i in range(3)]
    return tuple(lo), tuple(hi)


def _fit_resolution(width: float, height: float,
                    min_side: int = 480) -> tuple[int, int]:
    """Render resolution whose aspect matches the subject, long side = RES_X.

    A tall thin object (cryostat, ladder, column) letterboxed inside a fixed
    16:9 frame occupies a fraction of the pixels, so the composited still is
    small and soft on screen. Matching the output aspect to the subject
    spends every pixel on the object instead. The aspect is clamped so a
    needle-thin or pancake-flat subject still gets a sane frame.
    """
    if width <= 0 or height <= 0:
        return RES_X, RES_Y
    aspect = max(0.5, min(2.0, width / height))
    if aspect >= 1.0:
        long_side, short_side = RES_X, int(round(RES_X / aspect))
    else:
        long_side, short_side = RES_X, int(round(RES_X * aspect))
    short_side = max(min_side, min(short_side, RES_X))
    return (long_side, short_side) if aspect >= 1.0 else (short_side, long_side)


def frame_all(margin=1.18, elev_deg=6.0, azim_deg=0.0, match_aspect=True):
    """Frame the whole scene, whatever its size, and return (target, dist).

    Generated builders cannot know how tall their subject will be, and a
    guessed ``dist`` silently crops it (a 3.4 m cryostat shot from 3.8 m
    fills the frame edge-to-edge and loses its top and bottom stages). This
    measures the actual bounding box and solves the distance from the lens
    FOV instead, so any subject comes out fully visible with a consistent
    margin. Call it AFTER building the geometry, in place of a hand-picked
    target/dist. With ``match_aspect`` the output frame is reshaped to the
    subject so tall or wide objects are not letterboxed.
    """
    bounds = scene_bounds()
    if bounds is None:
        setup_camera()
        return (0.0, 0.0, 2.5), 11.0
    (lo, hi) = bounds
    target = tuple((lo[i] + hi[i]) / 2.0 for i in range(3))
    extent = max(hi[i] - lo[i] for i in range(3))
    # 85mm lens with VERTICAL sensor fit -> vfov ~= 16 deg at 16:9. Solve for
    # the distance that fits `extent` (plus margin) vertically, and take the
    # larger of that and the horizontal requirement so wide subjects are
    # never cropped either.
    vfov = math.radians(16.0)
    res_x, res_y = (RES_X, RES_Y)
    if match_aspect:
        res_x, res_y = _fit_resolution(hi[0] - lo[0], hi[2] - lo[2])
    hfov = 2.0 * math.atan(math.tan(vfov / 2.0) * (res_x / res_y))
    need = max(
        (extent * margin / 2.0) / math.tan(vfov / 2.0),
        (max(hi[0] - lo[0], hi[1] - lo[1]) * margin / 2.0)
        / math.tan(hfov / 2.0),
    )
    dist = max(need, 0.1)
    if match_aspect:
        scene = bpy.context.scene
        scene.render.resolution_x = res_x
        scene.render.resolution_y = res_y
    setup_camera(target=target, dist=dist, elev_deg=elev_deg,
                 azim_deg=azim_deg)
    return target, dist


def setup_lights() -> None:
    def area(name, loc, energy, size, color=(1.0, 1.0, 1.0, 1.0)):
        bpy.ops.object.light_add(type="AREA", location=loc)
        lamp = bpy.context.active_object
        lamp.name = name
        lamp.data.energy = energy
        lamp.data.size = size
        lamp.data.color = color[:3]
        return lamp

    area("Key", (4.0, -5.0, 6.0), 900.0, 3.0, (1.0, 0.97, 0.93, 1.0))
    area("Fill", (-5.0, -4.0, 3.0), 280.0, 4.0, (0.9, 0.94, 1.0, 1.0))
    area("Rim", (1.0, 5.0, 5.0), 650.0, 2.5, (1.0, 1.0, 1.0, 1.0))
    world = bpy.context.scene.world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg is not None:
        bg.inputs["Strength"].default_value = 0.25


def steel_material(name="Steel", tint=(0.70, 0.74, 0.80, 1.0), roughness=0.38) -> bpy.types.Material:
    # NOTE: true metallic (1.0) renders near-black without an HDRI
    # environment to reflect. 0.55 reads as brushed/painted steel under the
    # 3-point area rig and stays legible over dark Manim backgrounds.
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = tint
    bsdf.inputs["Metallic"].default_value = 0.55
    bsdf.inputs["Roughness"].default_value = roughness
    return mat


def dark_material(name="DarkSteel", tint=(0.16, 0.17, 0.19, 1.0)) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = tint
    bsdf.inputs["Metallic"].default_value = 0.75
    bsdf.inputs["Roughness"].default_value = 0.5
    return mat


def shadow_catcher(size=30.0) -> None:
    """No-op: EEVEE has no shadow-catcher support (renders as a visible lit
    plane); transparent film alone gives clean Manim inserts, so no ground."""
    return


def box(name, dims, loc, mat=None) -> bpy.types.Object:
    """dims=(sx, sy, sz) full extents; returns the object."""
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = (dims[0], dims[1], dims[2])
    # primitive_cube_add size=1 -> 1x1x1 cube, so scale == full extents.
    if mat is not None:
        obj.data.materials.append(mat)
    return obj


def shade_smooth(obj) -> None:
    for poly in obj.data.polygons:
        poly.use_smooth = True


def subdivide(obj, cuts=80) -> None:
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.subdivide(number_cuts=cuts)
    bpy.ops.object.mode_set(mode="OBJECT")


def render_png(path: str) -> None:
    bpy.context.scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    print(f"[blender_kit] wrote {path}", flush=True)
