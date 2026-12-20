"""Imperfect (initially crooked) column under eccentric load.

Usage:
    blender --background --python build_imperfect.py -- <outdir>

Output: column_imperfect.png
Same matched column framing as build_column.py. Initial bow a0 = 0.12 m
(n=1 shape, stress-free) plus a top loading block offset +0.16 m in X so
the eccentricity is visible. What Manim overlays: P x Delta moment arrows.
"""
from __future__ import annotations

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy  # noqa: E402

import studio  # noqa: E402
from build_column import COL_L, COL_W  # noqa: E402

A0 = 0.12
ECC = 0.16


def build(outdir):
    studio.clear_scene()
    studio.setup_render()
    studio.setup_camera(
        target=studio.COLUMN_TARGET, dist=studio.COLUMN_DIST,
        elev_deg=studio.COLUMN_ELEV_DEG,
    )
    studio.setup_lights()
    steel = studio.steel_material(tint=(0.66, 0.62, 0.58, 1.0))
    dark = studio.dark_material()

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, COL_L / 2.0))
    obj = bpy.context.active_object
    obj.name = "ImperfectColumn"
    obj.scale = (COL_W, COL_W, COL_L)
    studio.subdivide(obj, cuts=90)
    mesh = obj.data
    sx = obj.scale.x
    for v in mesh.vertices:
        wz = COL_L / 2.0 + v.co.z * COL_L
        s = max(0.0, min(1.0, wz / COL_L))
        v.co.x += (A0 * math.sin(math.pi * s)) / sx
    mesh.update()
    studio.shade_smooth(obj)
    obj.data.materials.append(steel)

    # Eccentric loader: top block shifted +X, platen beneath it.
    top_x = A0 * math.sin(math.pi * 1.0) + ECC  # == ECC (sine is 0 at top)
    studio.box("LoaderBlock", (0.5, 0.5, 0.4), (top_x, 0.0, COL_L + 0.36), dark)
    studio.box("PlatenBottom", (1.1, 1.1, 0.16), (0.0, 0.0, -0.08), dark)
    studio.shadow_catcher()
    studio.render_png(os.path.join(outdir, "column_imperfect.png"))


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    outdir = argv[0] if argv else os.path.join(os.getcwd(), "assets")
    os.makedirs(outdir, exist_ok=True)
    build(outdir)


if __name__ == "__main__":
    main()
