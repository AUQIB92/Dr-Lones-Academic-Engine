###OUTPUTS: nic.png
###SUBJECTS: network interface card
###TAGS: hardware, networking, pcb, studio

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


def pcb_material():
    mat = bpy.data.materials.new("PCBGreen")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.02, 0.22, 0.06, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.55
    return mat


def gold_material():
    mat = bpy.data.materials.new("Gold")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.95, 0.72, 0.22, 1.0)
    bsdf.inputs["Metallic"].default_value = 1.0
    bsdf.inputs["Roughness"].default_value = 0.22
    return mat


def chip_material():
    mat = bpy.data.materials.new("ChipBlack")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.03, 0.03, 0.035, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.1
    bsdf.inputs["Roughness"].default_value = 0.45
    return mat


def port_material():
    mat = bpy.data.materials.new("PortMetal")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.62, 0.64, 0.68, 1.0)
    bsdf.inputs["Metallic"].default_value = 1.0
    bsdf.inputs["Roughness"].default_value = 0.3
    return mat


studio.clear_scene()
studio.setup_render()

pcb = pcb_material()
gold = gold_material()
chip = chip_material()
port = port_material()
bracket_mat = studio.steel_material(name="Bracket", tint=(0.72, 0.74, 0.78, 1.0), roughness=0.32)

# PCB board (flat, lying in XY, thin in Z)
board = studio.box("PCB", (3.6, 2.2, 0.08), (0.0, 0.0, 0.0), mat=pcb)

# Gold edge connector fingers along -Y edge
for i in range(14):
    x = -1.55 + i * 0.235
    finger = studio.box("Finger_%d" % i, (0.14, 0.35, 0.02), (x, -1.02, 0.05), mat=gold)

# Metal bracket along -Y edge (the mounting bracket)
bracket = studio.box("Bracket", (3.6, 0.06, 0.9), (0.0, -1.22, 0.42), mat=bracket_mat)

# Bracket tab (screw tab)
tab = studio.box("BracketTab", (0.5, 0.06, 0.35), (0.0, -1.22, 0.95), mat=bracket_mat)

# Controller chip (large square IC)
ctrl = studio.box("Controller", (0.85, 0.85, 0.14), (-0.55, 0.35, 0.11), mat=chip)

# Smaller support chips
for i, (cx, cy) in enumerate([(0.55, 0.55), (0.55, -0.15), (1.25, 0.55), (1.25, -0.15)]):
    studio.box("Chip_%d" % i, (0.32, 0.32, 0.09), (cx, cy, 0.085), mat=chip)

# RJ45 port (metal housing) on +Y edge
rj = studio.box("RJ45", (0.75, 0.55, 0.42), (0.0, 0.78, 0.25), mat=port)
rj_inner = studio.box("RJ45Inner", (0.55, 0.35, 0.28), (0.0, 0.95, 0.22), mat=chip)

# Capacitors (small cylinders)
for i, (cx, cy) in enumerate([(-1.35, 0.7), (-1.35, 0.35), (-1.35, 0.0), (1.55, 0.7), (1.55, 0.35)]):
    bpy.ops.mesh.primitive_cylinder_add(radius=0.09, depth=0.22, location=(cx, cy, 0.15))
    cap = bpy.context.active_object
    cap.name = "Cap_%d" % i
    cap.data.materials.append(port)

# Small resistor blocks
for i, (cx, cy) in enumerate([(-0.05, -0.55), (0.35, -0.55), (0.75, -0.55), (1.15, -0.55)]):
    studio.box("Res_%d" % i, (0.16, 0.08, 0.05), (cx, cy, 0.065), mat=chip)

studio.frame_all(elev_deg=6, azim_deg=35)
studio.setup_lights()
studio.shadow_catcher()
studio.render_png(os.path.join(outdir, "nic.png"))