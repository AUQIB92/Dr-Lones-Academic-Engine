###OUTPUTS: dilution_refrigerator.png
###SUBJECTS: dilution refrigerator
###TAGS: cryostat, physics, quantum, gold, copper, laboratory

import os
import sys
import math
import bpy

sys.path.insert(0, os.path.dirname(__file__))
import studio

def build_dilution_refrigerator():
    # Materials
    gold_mat = bpy.data.materials.new(name="GoldPlate")
    gold_mat.use_nodes = True
    nodes = gold_mat.node_tree.nodes
    bsdf = nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.95, 0.75, 0.15, 1.0)
    bsdf.inputs["Metallic"].default_value = 1.0
    bsdf.inputs["Roughness"].default_value = 0.15

    copper_mat = bpy.data.materials.new(name="CopperPlate")
    copper_mat.use_nodes = True
    c_bsdf = copper_mat.node_tree.nodes.get("Principled BSDF")
    c_bsdf.inputs["Base Color"].default_value = (0.85, 0.45, 0.25, 1.0)
    c_bsdf.inputs["Metallic"].default_value = 0.95
    c_bsdf.inputs["Roughness"].default_value = 0.25

    steel_mat = studio.steel_material()
    dark_mat = studio.dark_material()

    # Base top plate (Frame mounting)
    top_disk = studio.box("TopPlate", (4.0, 4.0, 0.2), (0, 0, 5.0), mat=steel_mat)
    
    stages = [
        {"z": 4.8, "r": 1.8, "h": 0.1, "mat": gold_mat},  # Room temp flange / 50K
        {"z": 3.8, "r": 1.6, "h": 0.08, "mat": gold_mat}, # 4K stage
        {"z": 2.8, "r": 1.4, "h": 0.08, "mat": copper_mat}, # Still stage
        {"z": 1.8, "r": 1.2, "h": 0.08, "mat": gold_mat}, # Cold plate
        {"z": 0.8, "r": 1.0, "h": 0.1, "mat": gold_mat},  # Mixing chamber stage
    ]

    # Create cylindrical plates for stages
    for i, stage in enumerate(stages):
        bpy.ops.mesh.primitive_cylinder_add(
            radius=stage["r"], 
            depth=stage["h"], 
            location=(0, 0, stage["z"])
        )
        plate = bpy.context.active_object
        plate.name = f"Stage_{i}"
        plate.data.materials.append(stage["mat"])
        studio.shade_smooth(plate)

    # Support rods connecting stages
    num_rods = 4
    for i in range(len(stages) - 1):
        z_start = stages[i]["z"]
        z_end = stages[i+1]["z"]
        z_mid = (z_start + z_end) / 2.0
        length = z_start - z_end
        r_pos = stages[i+1]["r"] * 0.85
        
        for r in range(num_rods):
            angle = (2 * math.pi / num_rods) * r
            rx = r_pos * math.cos(angle)
            ry = r_pos * math.sin(angle)
            
            bpy.ops.mesh.primitive_cylinder_add(
                radius=0.03,
                depth=length,
                location=(rx, ry, z_mid)
            )
            rod = bpy.context.active_object
            rod.data.materials.append(steel_mat)

    # Coaxial cables and wiring weaves hanging down
    num_cables = 12
    for c in range(num_cables):
        angle = (2 * math.pi / num_cables) * c
        r_pos = 0.6 + (c % 3) * 0.25
        cx = r_pos * math.cos(angle)
        cy = r_pos * math.sin(angle)
        
        bpy.ops.mesh.primitive_cylinder_add(
            radius=0.015,
            depth=4.2,
            location=(cx, cy, 2.8)
        )
        cable = bpy.context.active_object
        cable.data.materials.append(copper_mat)

    # Mixing chamber detail at the bottom stage
    bpy.ops.mesh.primitive_cylinder_add(radius=0.3, depth=0.5, location=(0, 0, 0.45))
    mc = bpy.context.active_object
    mc.data.materials.append(steel_mat)
    studio.shade_smooth(mc)

    # Sample puck / QPU module target at the very bottom
    bpy.ops.mesh.primitive_cylinder_add(radius=0.4, depth=0.15, location=(0, 0, 0.12))
    puck = bpy.context.active_object
    puck.data.materials.append(gold_mat)
    
    # Shield canister around the bottom (cutaway or small guard)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.5, depth=0.25, location=(0, 0, -0.1))
    guard = bpy.context.active_object
    guard.data.materials.append(dark_mat)

def main():
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    outdir = args[0] if args else "./assets"
    os.makedirs(outdir, exist_ok=True)

    studio.clear_scene()
    studio.setup_render()

    build_dilution_refrigerator()

    studio.frame_all(elev_deg=10.0, azim_deg=35.0)
    studio.setup_lights()
    studio.shadow_catcher()
    
    studio.render_png(os.path.join(outdir, "dilution_refrigerator.png"))

if __name__ == "__main__":
    main()