###OUTPUTS: 3d_printer.png
###SUBJECTS: 3D printer
###TAGS: technology, manufacturing, 3d printing, machinery, engineering

import sys
import os
import math
import bpy

sys.path.insert(0, os.path.dirname(__file__))
import studio

def build_3d_printer():
    # Materials
    mat_frame = studio.dark_material(name="FrameMat", tint=(0.08, 0.08, 0.1, 1.0))
    mat_metal = studio.steel_material(name="MetalMat", tint=(0.85, 0.88, 0.9, 1.0), roughness=0.2)
    mat_belt = studio.dark_material(name="BeltMat", tint=(0.02, 0.02, 0.02, 1.0))
    
    # Bed Glass/Build Plate
    mat_bed = bpy.data.materials.new(name="BedMat")
    mat_bed.use_nodes = True
    nodes = mat_bed.node_tree.nodes
    bsdf = nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.1, 0.12, 0.15, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.1
    bsdf.inputs["Metallic"].default_value = 0.1

    # Printed Object Material (Vibrant Cyan Plastic)
    mat_printed = bpy.data.materials.new(name="PrintedMat")
    mat_printed.use_nodes = True
    nodes_p = mat_printed.node_tree.nodes
    bsdf_p = nodes_p.get("Principled BSDF")
    bsdf_p.inputs["Base Color"].default_value = (0.0, 0.6, 0.9, 1.0)
    bsdf_p.inputs["Roughness"].default_value = 0.3

    # Base Box
    studio.box("Base", dims=(3.2, 3.2, 0.4), loc=(0, 0, 0.2), mat=mat_frame)
    
    # Heatbed
    studio.box("BedSupport", dims=(2.6, 2.6, 0.1), loc=(0, 0, 0.45), mat=mat_metal)
    studio.box("BuildPlate", dims=(2.4, 2.4, 0.05), loc=(0, 0, 0.525), mat=mat_bed)

    # Vertical Frame Profile Columns (Z-axis)
    studio.box("Column_L", dims=(0.2, 0.2, 3.2), loc=(-1.3, 0, 1.8), mat=mat_frame)
    studio.box("Column_R", dims=(0.2, 0.2, 3.2), loc=(1.3, 0, 1.8), mat=mat_frame)

    # Top Cross Beam
    studio.box("TopBeam", dims=(2.8, 0.2, 0.2), loc=(0, 0, 3.3), mat=mat_frame)

    # Z-axis Lead Screws
    bpy.ops.mesh.primitive_cylinder_add(radius=0.04, depth=2.8, location=(-1.15, 0, 1.8))
    screw_l = bpy.context.active_object
    screw_l.data.materials.append(mat_metal)

    bpy.ops.mesh.primitive_cylinder_add(radius=0.04, depth=2.8, location=(1.15, 0, 1.8))
    screw_r = bpy.context.active_object
    screw_r.data.materials.append(mat_metal)

    # X-axis Gantry Rail
    gantry_y = 0.0
    gantry_z = 1.6
    studio.box("GantryRail", dims=(2.8, 0.15, 0.2), loc=(0, gantry_y, gantry_z), mat=mat_frame)
    
    # Smooth rods for X-axis
    bpy.ops.mesh.primitive_cylinder_add(radius=0.025, depth=2.6, location=(0, gantry_y - 0.05, gantry_z + 0.05), rotation=(0, math.radians(90), 0))
    rod_top = bpy.context.active_object
    rod_top.data.materials.append(mat_metal)

    bpy.ops.mesh.primitive_cylinder_add(radius=0.025, depth=2.6, location=(0, gantry_y - 0.05, gantry_z - 0.05), rotation=(0, math.radians(90), 0))
    rod_bot = bpy.context.active_object
    rod_bot.data.materials.append(mat_metal)

    # Extruder / Print Head
    head_x = -0.2
    studio.box("PrintHeadBody", dims=(0.5, 0.6, 0.5), loc=(head_x, gantry_y - 0.1, gantry_z), mat=mat_frame)
    studio.box("PrintHeadFront", dims=(0.4, 0.1, 0.4), loc=(head_x, gantry_y - 0.4, gantry_z), mat=mat_metal)
    
    # Hotend Nozzle
    bpy.ops.mesh.primitive_cone_add(radius1=0.08, radius2=0.01, depth=0.15, location=(head_x, gantry_y - 0.1, gantry_z - 0.325))
    nozzle = bpy.context.active_object
    nozzle.data.materials.append(mat_metal)

    # Filament Spool Holder & Spool on top
    studio.box("SpoolHolder", dims=(0.1, 0.6, 0.1), loc=(0.8, 0, 3.55), mat=mat_frame)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.4, depth=0.3, location=(0.8, 0.2, 3.8), rotation=(math.radians(90), 0, 0))
    spool = bpy.context.active_object
    spool.data.materials.append(mat_printed)

    # Partial Printed Object on the bed (Layer-by-layer effect)
    # A pyramid/vase shape partially built up to nozzle height
    print_height = (gantry_z - 0.4) - 0.55
    obj_z = 0.55 + print_height / 2.0
    studio.box("PrintedBase", dims=(0.8, 0.8, print_height), loc=(head_x, gantry_y - 0.1, obj_z), mat=mat_printed)
    
    # Additional finer layer details on printed object
    for i in range(5):
        lz = 0.55 + print_height - (i * 0.03)
        scale = 0.8 + (i * 0.01)
        studio.box(f"Layer_{i}", dims=(scale, scale, 0.015), loc=(head_x, gantry_y - 0.1, lz), mat=mat_printed)

def main():
    outdir = "./assets"
    if "--" in sys.argv:
        idx = sys.argv.index("--")
        if idx + 1 < len(sys.argv):
            outdir = sys.argv[idx + 1]

    os.makedirs(outdir, exist_ok=True)

    studio.clear_scene()
    studio.setup_render()

    build_3d_printer()

    studio.frame_all(elev_deg=15, azim_deg=35)
    studio.setup_lights()
    studio.shadow_catcher()
    
    studio.render_png(os.path.join(outdir, "3d_printer.png"))

if __name__ == "__main__":
    main()