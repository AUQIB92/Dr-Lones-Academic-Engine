"""Plate + cylindrical shell buckling vignettes.

Usage:
    blender --background --python build_plate_shell.py -- <outdir>

Outputs: plate_buckled.png, shell_buckled.png
Plate: 3.2 x 3.2 m, 48x48 grid, first-mode ripple
  z = a * sin(pi*x/W) * sin(pi*y/H), a = 0.22.
Shell: open cylinder R=1.1, H=3.0, dimpled with 8 circumferential waves
  r = R + a * cos(8*theta) * sin(pi*z/H), a = 0.09.
"""
from __future__ import annotations

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy  # noqa: E402

import studio  # noqa: E402


def build_plate(outdir):
    studio.clear_scene()
    studio.setup_render()
    studio.setup_camera(target=(0.0, 0.0, 0.2), dist=8.5, elev_deg=28.0)
    studio.setup_lights()
    steel = studio.steel_material(tint=(0.58, 0.64, 0.72, 1.0))
    W = H = 3.2
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=48, y_subdivisions=48,
                                    size=W, location=(0.0, 0.0, 0.0))
    obj = bpy.context.active_object
    obj.name = "Plate"
    mesh = obj.data
    for v in mesh.vertices:
        x, y = v.co.x, v.co.y
        v.co.z = 0.22 * math.sin(math.pi * (x / W + 0.5)) * math.sin(math.pi * (y / H + 0.5))
    mesh.update()
    studio.shade_smooth(obj)
    solid = obj.modifiers.new("Solid", "SOLIDIFY")
    solid.thickness = 0.05
    obj.data.materials.append(steel)
    # edge frame to read as "supported edges"
    dark = studio.dark_material()
    studio.box("FrameN", (W + 0.3, 0.15, 0.12), (0.0, H / 2 + 0.07, 0.0), dark)
    studio.box("FrameS", (W + 0.3, 0.15, 0.12), (0.0, -H / 2 - 0.07, 0.0), dark)
    studio.shadow_catcher()
    studio.render_png(os.path.join(outdir, "plate_buckled.png"))


def build_shell(outdir):
    studio.clear_scene()
    studio.setup_render()
    studio.setup_camera(target=(0.0, 0.0, 1.5), dist=12.0, elev_deg=10.0)
    studio.setup_lights()
    steel = studio.steel_material(tint=(0.64, 0.60, 0.55, 1.0))
    R, HH = 1.1, 3.0
    bpy.ops.mesh.primitive_cylinder_add(radius=R, depth=HH, vertices=96,
                                        end_fill_type="NOTHING",
                                        location=(0.0, 0.0, HH / 2.0))
    obj = bpy.context.active_object
    obj.name = "Shell"
    mesh = obj.data
    for v in mesh.vertices:
        x, y, z = v.co.x, v.co.y, v.co.z
        theta = math.atan2(y, x)
        s = max(0.0, min(1.0, (z + HH / 2.0) / HH))
        dr = 0.09 * math.cos(8.0 * theta) * math.sin(math.pi * s)
        r = math.hypot(x, y)
        if r > 1e-6:
            v.co.x += x / r * dr
            v.co.y += y / r * dr
    mesh.update()
    studio.shade_smooth(obj)
    solid = obj.modifiers.new("Solid", "SOLIDIFY")
    solid.thickness = 0.04
    obj.data.materials.append(steel)
    dark = studio.dark_material()
    studio.box("BaseRing", (2.8, 2.8, 0.16), (0.0, 0.0, -0.08), dark)
    studio.shadow_catcher()
    studio.render_png(os.path.join(outdir, "shell_buckled.png"))


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    outdir = argv[0] if argv else os.path.join(os.getcwd(), "assets")
    os.makedirs(outdir, exist_ok=True)
    build_plate(outdir)
    build_shell(outdir)


if __name__ == "__main__":
    main()
