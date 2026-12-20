"""Straight + first-mode buckled steel column (matched camera/lighting).

Usage:
    blender --background --python build_column.py -- <outdir> [--preview]

Outputs: column_steel_straight.png, column_steel_buckled.png
Column: 0.22 x 0.22 x 5.0 m box at x=y=0, base z=0. Buckle: n=1 sine in +X,
amplitude 0.55 m. Platens top/bottom included so Manim needs no extra work.
"""
from __future__ import annotations

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy  # noqa: E402

import studio  # noqa: E402

COL_W = 0.22
COL_L = 5.0
BUCKLE_AMP = 0.55


def column_mesh(name, buckle_amp=0.0):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, COL_L / 2.0))
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = (COL_W, COL_W, COL_L)
    studio.subdivide(obj, cuts=90)
    if buckle_amp:
        mesh = obj.data
        sx = obj.scale.x
        for v in mesh.vertices:
            wz = COL_L / 2.0 + v.co.z * COL_L  # world z in [0, L]
            s = max(0.0, min(1.0, wz / COL_L))
            v.co.x += (buckle_amp * math.sin(math.pi * s)) / sx
        mesh.update()
    studio.shade_smooth(obj)
    return obj


def platens(mat):
    studio.box("PlatenBottom", (1.1, 1.1, 0.16), (0.0, 0.0, -0.08), mat)
    studio.box("PlatenTop", (1.1, 1.1, 0.16), (0.0, 0.0, COL_L + 0.08), mat)


def build(outdir, buckled: bool):
    studio.clear_scene()
    studio.setup_render()
    studio.setup_camera(
        target=studio.COLUMN_TARGET, dist=studio.COLUMN_DIST,
        elev_deg=studio.COLUMN_ELEV_DEG,
    )
    studio.setup_lights()
    steel = studio.steel_material()
    dark = studio.dark_material()
    column_mesh("Column", buckle_amp=BUCKLE_AMP if buckled else 0.0).data.materials.append(steel)
    platens(dark)
    studio.shadow_catcher()
    name = "column_steel_buckled.png" if buckled else "column_steel_straight.png"
    studio.render_png(os.path.join(outdir, name))


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    outdir = argv[0] if argv else os.path.join(os.getcwd(), "assets")
    os.makedirs(outdir, exist_ok=True)
    build(outdir, buckled=False)
    build(outdir, buckled=True)


if __name__ == "__main__":
    main()
