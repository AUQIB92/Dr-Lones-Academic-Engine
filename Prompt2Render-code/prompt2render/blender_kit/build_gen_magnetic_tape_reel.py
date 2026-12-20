###OUTPUTS: magnetic_tape_reel.png
###SUBJECTS: magnetic tape reel
###TAGS: studio, still, product, hardware, retro

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
import math
import studio


def make_tape_material():
    mat = bpy.data.materials.new("TapeSurface")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.02, 0.02, 0.025, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.32
    return mat


def make_plastic_material():
    mat = bpy.data.materials.new("DarkPlastic")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.045, 0.05, 0.06, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.45
    return mat


def make_brushed_metal():
    mat = bpy.data.materials.new("BrushedMetal")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.72, 0.75, 0.79, 1.0)
    bsdf.inputs["Metallic"].default_value = 1.0
    bsdf.inputs["Roughness"].default_value = 0.28
    return mat


def build_reel(z_center, radius, tape_radius, hub_radius, metal_mat, tape_mat, plastic_mat):
    # Outer flange (bottom)
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=96, radius=radius, depth=0.06,
        location=(0.0, 0.0, z_center - 0.16))
    flange_b = bpy.context.active_object
    flange_b.name = "FlangeBottom"
    flange_b.data.materials.append(metal_mat)

    # Outer flange (top)
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=96, radius=radius, depth=0.06,
        location=(0.0, 0.0, z_center + 0.16))
    flange_t = bpy.context.active_object
    flange_t.name = "FlangeTop"
    flange_t.data.materials.append(metal_mat)

    # Wound tape spool
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=96, radius=tape_radius, depth=0.24,
        location=(0.0, 0.0, z_center))
    tape = bpy.context.active_object
    tape.name = "TapeSpool"
    tape.data.materials.append(tape_mat)

    # Hub
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=64, radius=hub_radius, depth=0.30,
        location=(0.0, 0.0, z_center))
    hub = bpy.context.active_object
    hub.name = "Hub"
    hub.data.materials.append(plastic_mat)

    # Hub center spindle hole
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=48, radius=hub_radius * 0.35, depth=0.34,
        location=(0.0, 0.0, z_center))
    spindle = bpy.context.active_object
    spindle.name = "Spindle"
    spindle.data.materials.append(metal_mat)

    # Three spoke windows on the top flange (dark plastic inserts)
    for i in range(3):
        ang = i * (2.0 * math.pi / 3.0)
        r = (radius + hub_radius) * 0.5
        x = math.cos(ang) * r
        y = math.sin(ang) * r
        bpy.ops.mesh.primitive_cylinder_add(
            vertices=32, radius=(radius - hub_radius) * 0.28, depth=0.02,
            location=(x, y, z_center + 0.20))
        win = bpy.context.active_object
        win.name = "SpokeWindow_%d" % i
        win.data.materials.append(plastic_mat)

    return tape


def build_read_head(metal_mat, plastic_mat, tape_mat):
    # Head housing
    bpy.ops.mesh.primitive_cube_add(
        size=1.0, location=(2.05, 0.0, 0.55))
    housing = bpy.context.active_object
    housing.name = "HeadHousing"
    housing.scale = (0.30, 0.55, 0.42)
    housing.data.materials.append(plastic_mat)

    # Head pole piece (metal)
    bpy.ops.mesh.primitive_cube_add(
        size=1.0, location=(1.72, 0.0, 0.55))
    pole = bpy.context.active_object
    pole.name = "HeadPole"
    pole.scale = (0.10, 0.30, 0.22)
    pole.data.materials.append(metal_mat)

    # Head gap (thin dark strip)
    bpy.ops.mesh.primitive_cube_add(
        size=1.0, location=(1.66, 0.0, 0.55))
    gap = bpy.context.active_object
    gap.name = "HeadGap"
    gap.scale = (0.015, 0.20, 0.16)
    gap.data.materials.append(tape_mat)

    # Mounting arm
    bpy.ops.mesh.primitive_cube_add(
        size=1.0, location=(2.35, 0.0, 0.30))
    arm = bpy.context.active_object
    arm.name = "HeadArm"
    arm.scale = (0.55, 0.18, 0.10)
    arm.data.materials.append(metal_mat)


def build_tape_path(metal_mat, tape_mat):
    # Guide roller 1
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=48, radius=0.10, depth=0.30,
        location=(1.35, 0.55, 0.55))
    r1 = bpy.context.active_object
    r1.name = "GuideRoller1"
    r1.data.materials.append(metal_mat)

    # Guide roller 2
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=48, radius=0.10, depth=0.30,
        location=(1.35, -0.55, 0.55))
    r2 = bpy.context.active_object
    r2.name = "GuideRoller2"
    r2.data.materials.append(metal_mat)

    # Tape segment running from reel to head (thin flat strip)
    bpy.ops.mesh.primitive_cube_add(
        size=1.0, location=(1.55, 0.0, 0.55))
    seg = bpy.context.active_object
    seg.name = "TapeSegment"
    seg.scale = (0.55, 0.05, 0.005)
    seg.data.materials.append(tape_mat)


def main():
    argv = sys.argv
    if "--" in argv:
        args = argv[argv.index("--") + 1:]
    else:
        args = []
    outdir = args[0] if args else "./assets"
    os.makedirs(outdir, exist_ok=True)

    studio.clear_scene()
    studio.setup_render()

    metal_mat = make_brushed_metal()
    tape_mat = make_tape_material()
    plastic_mat = make_plastic_material()

    # Lower reel (larger, more tape wound)
    build_reel(
        z_center=-0.55,
        radius=1.05,
        tape_radius=0.82,
        hub_radius=0.30,
        metal_mat=metal_mat,
        tape_mat=tape_mat,
        plastic_mat=plastic_mat,
    )

    # Upper reel (smaller, less tape wound - shows sequential winding)
    build_reel(
        z_center=0.55,
        radius=0.85,
        tape_radius=0.52,
        hub_radius=0.26,
        metal_mat=metal_mat,
        tape_mat=tape_mat,
        plastic_mat=plastic_mat,
    )

    # Read head assembly
    build_read_head(metal_mat, plastic_mat, tape_mat)

    # Tape path guides
    build_tape_path(metal_mat, tape_mat)

    studio.frame_all(elev_deg=6, azim_deg=35)
    studio.setup_lights()
    studio.shadow_catcher()
    studio.render_png(os.path.join(outdir, "magnetic_tape_reel.png"))


main()