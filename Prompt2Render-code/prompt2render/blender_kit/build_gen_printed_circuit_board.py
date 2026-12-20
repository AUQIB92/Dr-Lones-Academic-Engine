###OUTPUTS: pcb.png
###SUBJECTS: printed circuit board
###TAGS: electronics, pcb, microchip, circuit, hardware

import sys
import os
import random
import math
from os.path import dirname

sys.path.insert(0, dirname(__file__))
import bpy
import studio

def get_outdir():
    args = sys.argv
    if "--" in args:
        return args[args.index("--") + 1]
    return "./assets"

def create_pcb_material():
    mat = bpy.data.materials.new(name="PCB_Green")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    bsdf = nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.01, 0.15, 0.04, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.25
    return mat

def create_gold_material():
    mat = bpy.data.materials.new(name="PCB_Gold")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    bsdf = nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.9, 0.7, 0.2, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.95
    bsdf.inputs["Roughness"].default_value = 0.2
    return mat

def create_ic_material():
    mat = bpy.data.materials.new(name="IC_Plastic")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    bsdf = nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.05, 0.05, 0.05, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.4
    return mat

def create_solder_material():
    mat = bpy.data.materials.new(name="Solder")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    bsdf = nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.8, 0.82, 0.85, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.9
    bsdf.inputs["Roughness"].default_value = 0.25
    return mat

def create_cap_material():
    mat = bpy.data.materials.new(name="Capacitor_Ceramic")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    bsdf = nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.6, 0.45, 0.3, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.3
    return mat

def build_pcb():
    pcb_mat = create_pcb_material()
    gold_mat = create_gold_material()
    ic_mat = create_ic_material()
    solder_mat = create_solder_material()
    cap_mat = create_cap_material()

    # Main PCB Substrate
    board = studio.box("PCB_Board", (6.0, 4.0, 0.1), (0.0, 0.0, 0.0), mat=pcb_mat)

    # Gold Edge Connectors
    for i in range(24):
        x = -2.6 + i * 0.22
        studio.box(f"GoldPin_{i}", (0.1, 0.4, 0.02), (x, -1.7, 0.051), mat=gold_mat)

    # Central Processor IC (QFP Package)
    studio.box("Main_IC_Body", (1.4, 1.4, 0.2), (0.0, 0.2, 0.15), mat=ic_mat)
    # IC Pins
    for side in range(4):
        angle = side * (math.pi / 2)
        for p in range(8):
            offset = -0.52 + p * 0.15
            if side % 2 == 0:
                px = offset
                py = 0.8 * (1 if side == 0 else -1) + 0.2
            else:
                px = 0.8 * (1 if side == 1 else -1)
                py = offset + 0.2
            pin = studio.box(f"IC_Pin_{side}_{p}", (0.06, 0.06, 0.05), (px, py, 0.08), mat=solder_mat)

    # Secondary Microchips (SOP Package)
    ic_positions = [(-1.8, 0.8), (1.8, 0.8), (-1.8, -0.6), (1.8, -0.6)]
    for idx, (cx, cy) in enumerate(ic_positions):
        studio.box(f"Small_IC_{idx}", (0.8, 0.5, 0.12), (cx, cy, 0.11), mat=ic_mat)
        for pin_i in range(4):
            px = cx - 0.3 + pin_i * 0.2
            studio.box(f"Small_IC_Pin1_{idx}_{pin_i}", (0.05, 0.08, 0.04), (px, cy + 0.28, 0.07), mat=solder_mat)
            studio.box(f"Small_IC_Pin2_{idx}_{pin_i}", (0.05, 0.08, 0.04), (px, cy - 0.28, 0.07), mat=solder_mat)

    # Surface Mount Capacitors / Resistors
    random.seed(42)
    for i in range(45):
        rx = random.uniform(-2.6, 2.6)
        ry = random.uniform(-1.4, 1.6)
        # Avoid center IC area
        if abs(rx) < 1.0 and abs(ry - 0.2) < 1.0:
            continue
        is_cap = random.random() > 0.4
        c_mat = cap_mat if is_cap else ic_mat
        sz_x, sz_y = (0.16, 0.08) if random.random() > 0.5 else (0.08, 0.16)
        
        # Component body
        studio.box(f"SMD_{i}", (sz_x, sz_y, 0.08), (rx, ry, 0.09), mat=c_mat)
        # Solder pads at ends
        if sz_x > sz_y:
            studio.box(f"SMD_Pad1_{i}", (0.04, sz_y, 0.081), (rx - sz_x/2, ry, 0.09), mat=solder_mat)
            studio.box(f"SMD_Pad2_{i}", (0.04, sz_y, 0.081), (rx + sz_x/2, ry, 0.09), mat=solder_mat)
        else:
            studio.box(f"SMD_Pad1_{i}", (sz_x, 0.04, 0.081), (rx, ry - sz_y/2, 0.09), mat=solder_mat)
            studio.box(f"SMD_Pad2_{i}", (sz_x, 0.04, 0.081), (rx, ry + sz_y/2, 0.09), mat=solder_mat)

    # Cylindrical Electrolytic Capacitors
    cap_cyl_pos = [(-2.2, 1.4), (-1.2, 1.4), (2.2, 1.4)]
    for idx, (cx, cy) in enumerate(cap_cyl_pos):
        bpy.ops.mesh.primitive_cylinder_add(radius=0.25, depth=0.5, location=(cx, cy, 0.3))
        cap_obj = bpy.context.active_object
        cap_obj.name = f"Cyl_Cap_{idx}"
        cap_obj.data.materials.append(solder_mat)
        studio.shade_smooth(cap_obj)

    # Copper / Gold Trace Lines
    for i in range(20):
        tx = random.uniform(-2.5, 2.5)
        ty = random.uniform(-1.5, 1.5)
        length = random.uniform(0.3, 1.2)
        is_vert = random.random() > 0.5
        dims = (0.03, length, 0.005) if is_vert else (length, 0.03, 0.005)
        studio.box(f"Trace_{i}", dims, (tx, ty, 0.052), mat=gold_mat)

def main():
    outdir = get_outdir()
    os.makedirs(outdir, exist_ok=True)

    studio.clear_scene()
    studio.setup_render()
    build_pcb()
    studio.frame_all(elev_deg=25, azim_deg=30)
    studio.setup_lights()
    studio.shadow_catcher()
    studio.render_png(os.path.join(outdir, "pcb.png"))

if __name__ == "__main__":
    main()