###OUTPUTS: flash_memory_chip.png
###SUBJECTS: exposed NAND flash die on PCB with bond wires and transistor array
###TAGS: electronics, semiconductor, storage, hardware, macro

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
import studio

argv = sys.argv
outdir = "./assets"
if "--" in argv:
    rest = argv[argv.index("--") + 1:]
    if rest:
        outdir = rest[0]
os.makedirs(outdir, exist_ok=True)


def gold_material(name="Gold"):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (1.0, 0.76, 0.28, 1.0)
    bsdf.inputs["Metallic"].default_value = 1.0
    bsdf.inputs["Roughness"].default_value = 0.18
    return mat


def silicon_material(name="Silicon"):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.22, 0.28, 0.42, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.85
    bsdf.inputs["Roughness"].default_value = 0.22
    return mat


def epoxy_material(name="Epoxy"):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.02, 0.02, 0.025, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.72
    return mat


def pcb_material(name="PCB"):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.05, 0.18, 0.09, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.55
    return mat


studio.clear_scene()
studio.setup_render()

gold = gold_material()
silicon = silicon_material()
epoxy = epoxy_material()
pcb = pcb_material()

# PCB substrate
studio.box("pcb", (3.2, 2.4, 0.14), (0.0, 0.0, 0.07), pcb)

# Gold contact pads along bottom edge
for i in range(7):
    x = -1.2 + i * 0.4
    studio.box("pad_%d" % i, (0.22, 0.28, 0.02), (x, -1.05, 0.15), gold)

# Gold contact pads along top edge
for i in range(7):
    x = -1.2 + i * 0.4
    studio.box("pad_t_%d" % i, (0.22, 0.28, 0.02), (x, 1.05, 0.15), gold)

# Die cavity walls (matte black epoxy)
studio.box("cavity_wall_l", (0.12, 1.6, 0.22), (-1.1, 0.0, 0.25), epoxy)
studio.box("cavity_wall_r", (0.12, 1.6, 0.22), (1.1, 0.0, 0.25), epoxy)
studio.box("cavity_wall_b", (2.32, 0.12, 0.22), (0.0, -0.8, 0.25), epoxy)
studio.box("cavity_wall_t", (2.32, 0.12, 0.22), (0.0, 0.8, 0.25), epoxy)

# Exposed silicon die
die = studio.box("die", (1.9, 1.4, 0.06), (0.0, 0.0, 0.20), silicon)
studio.shade_smooth(die)

# Transistor array detail: small raised blocks on the die surface
rows = 8
cols = 11
for r in range(rows):
    for c in range(cols):
        x = -0.82 + c * 0.164
        y = -0.58 + r * 0.166
        studio.box("cell_%d_%d" % (r, c), (0.10, 0.10, 0.02), (x, y, 0.245), silicon)

# Bond wires from die edges to pads
wire_mat = gold
wire_positions = [
    (-0.95, -0.70, 0.23, -0.95, -1.05, 0.16),
    (-0.55, -0.70, 0.23, -0.55, -1.05, 0.16),
    (-0.15, -0.70, 0.23, -0.15, -1.05, 0.16),
    (0.25, -0.70, 0.23, 0.25, -1.05, 0.16),
    (0.65, -0.70, 0.23, 0.65, -1.05, 0.16),
    (-0.95, 0.70, 0.23, -0.95, 1.05, 0.16),
    (-0.55, 0.70, 0.23, -0.55, 1.05, 0.16),
    (-0.15, 0.70, 0.23, -0.15, 1.05, 0.16),
    (0.25, 0.70, 0.23, 0.25, 1.05, 0.16),
    (0.65, 0.70, 0.23, 0.65, 1.05, 0.16),
]
for i, (x1, y1, z1, x2, y2, z2) in enumerate(wire_positions):
    mid_x = (x1 + x2) * 0.5
    mid_y = (y1 + y2) * 0.5
    mid_z = max(z1, z2) + 0.10
    dx = x2 - x1
    dy = y2 - y1
    dz = z2 - z1
    length = (dx * dx + dy * dy + dz * dz) ** 0.5
    bpy.ops.mesh.primitive_cylinder_add(
        radius=0.012, depth=length, location=(mid_x, mid_y, mid_z)
    )
    wire = bpy.context.active_object
    wire.name = "wire_%d" % i
    wire.data.materials.append(wire_mat)
    import math
    from mathutils import Vector
    direction = Vector((dx, dy, dz))
    wire.rotation_mode = "QUATERNION"
    wire.rotation_quaternion = direction.to_track_quat("Z", "Y")

# Die attach fillet (epoxy under die)
studio.box("underfill", (2.0, 1.5, 0.04), (0.0, 0.0, 0.16), epoxy)

# Small orientation dot on PCB
bpy.ops.mesh.primitive_cylinder_add(
    radius=0.08, depth=0.03, location=(-1.35, 1.05, 0.16)
)
dot = bpy.context.active_object
dot.name = "orient_dot"
dot.data.materials.append(gold)

studio.frame_all(elev_deg=6, azim_deg=35)
studio.setup_lights()
studio.shadow_catcher()
studio.render_png(os.path.join(outdir, "flash_memory_chip.png"))