"""Support kit: pin, fixed clamp, loading platen (short column stubs for scale).

Usage:
    blender --background --python build_supports.py -- <outdir>

Outputs: support_pin.png, support_fixed.png, platen.png
Each asset is a small vignette (2.2 m column stub) framed identically so
Manim can line them up in the 4-up boundary-condition panel (Sec 8).
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy  # noqa: E402

import studio  # noqa: E402

STUB_W, STUB_L = 0.22, 2.2


def stub(mat):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, STUB_L / 2.0))
    obj = bpy.context.active_object
    obj.name = "Stub"
    obj.scale = (STUB_W, STUB_W, STUB_L)
    obj.data.materials.append(mat)
    return obj


def ground(mat):
    studio.box("Ground", (1.6, 1.6, 0.18), (0.0, 0.0, -0.30), mat)


def pin_joint(mat):
    bpy.ops.mesh.primitive_uv_sphere_add(
        radius=0.17, segments=32, ring_count=16, location=(0.0, 0.0, -0.10))
    ball = bpy.context.active_object
    ball.name = "PinBall"
    ball.data.materials.append(mat)
    # bracket cheeks
    studio.box("CheekL", (0.10, 0.5, 0.34), (-0.20, 0.0, -0.12), mat)
    studio.box("CheekR", (0.10, 0.5, 0.34), (0.20, 0.0, -0.12), mat)


def fixed_clamp(mat):
    studio.box("ClampL", (0.28, 0.7, 0.9), (-0.25, 0.0, 0.45), mat)
    studio.box("ClampR", (0.28, 0.7, 0.9), (0.25, 0.0, 0.45), mat)
    studio.box("ClampBase", (0.9, 0.7, 0.18), (0.0, 0.0, -0.09), mat)


def framing():
    studio.setup_camera(target=(0.0, 0.0, 1.0), dist=11.5, elev_deg=6.0)


def build(outdir, kind: str):
    studio.clear_scene()
    studio.setup_render()
    framing()
    studio.setup_lights()
    steel = studio.steel_material()
    dark = studio.dark_material()
    if kind == "pin":
        stub(steel)
        pin_joint(dark)
        ground(dark)
    elif kind == "fixed":
        stub(steel)
        fixed_clamp(dark)
        ground(dark)
    elif kind == "platen":
        stub(steel)
        studio.box("PlatenTop", (1.0, 1.0, 0.14), (0.0, 0.0, STUB_L + 0.07), dark)
        ground(dark)
    studio.shadow_catcher()
    studio.render_png(os.path.join(outdir, f"{kind if kind != 'platen' else 'platen'}.png"
                                     if kind == "platen" else f"support_{kind}.png"))


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    outdir = argv[0] if argv else os.path.join(os.getcwd(), "assets")
    os.makedirs(outdir, exist_ok=True)
    build(outdir, "pin")
    build(outdir, "fixed")
    build(outdir, "platen")


if __name__ == "__main__":
    main()
