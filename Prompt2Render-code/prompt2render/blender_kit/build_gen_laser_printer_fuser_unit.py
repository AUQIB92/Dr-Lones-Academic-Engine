###OUTPUTS: fuser_unit.png
###SUBJECTS: laser printer fuser unit
###TAGS: printer, fuser, mechanical, educational

import os
import sys
import math
from os.path import dirname

# Ensure local directory is in path for studio import
sys.path.insert(0, dirname(__file__) if dirname(__file__) else ".")

import bpy
import studio

def create_arrow(name, loc, rot, scale, mat):
    # Simple curved or straight arrow using primitives
    # Shaft
    bpy.ops.mesh.primitive_cylinder_add(radius=0.04, depth=0.4, location=(0, 0, 0))
    shaft = bpy.context.active_object
    shaft.name = f"{name}_shaft"
    
    # Head
    bpy.ops.mesh.primitive_cone_add(radius1=0.1, radius2=0.0, depth=0.2, location=(0, 0, 0.25))
    head = bpy.context.active_object
    head.name = f"{name}_head"
    
    # Join
    shaft.select_set(True)
    head.select_set(True)
    bpy.context.view_layer.objects.active = head
    bpy.ops.object.join()
    
    arrow = head
    arrow.name = name
    arrow.location = loc
    arrow.rotation_euler = rot
    arrow.scale = scale
    arrow.data.materials.append(mat)
    return arrow

def build_fuser_unit():
    # Materials
    # Heated roller: Orange-red glowing metal
    hot_mat = bpy.data.materials.new(name="HeatedRoller")
    hot_mat.use_nodes = True
    nodes = hot_mat.node_tree.nodes
    nodes.clear()
    out = nodes.new(type='ShaderNodeOutputMaterial')
    principled = nodes.new(type='ShaderNodeBsdfPrincipled')
    principled.inputs['Base Color'].default_value = (0.9, 0.2, 0.05, 1.0)
    principled.inputs['Metallic'].default_value = 0.9
    principled.inputs['Roughness'].default_value = 0.25
    principled.inputs['Emission Color'].default_value = (0.8, 0.1, 0.0, 1.0)
    principled.inputs['Emission Strength'].default_value = 0.5
    hot_mat.node_tree.links.new(principled.outputs['BSDF'], out.inputs['Surface'])

    # Pressure roller: Dark rubber
    rubber_mat = studio.dark_material(name="PressureRoller", tint=(0.15, 0.15, 0.16, 1.0))
    rubber_mat.node_tree.nodes["Principled BSDF"].inputs['Roughness'].default_value = 0.8
    rubber_mat.node_tree.nodes["Principled BSDF"].inputs['Metallic'].default_value = 0.0

    # Paper material
    paper_mat = bpy.data.materials.new(name="Paper")
    paper_mat.use_nodes = True
    paper_mat.node_tree.nodes["Principled BSDF"].inputs['Base Color'].default_value = (0.95, 0.95, 0.95, 1.0)
    paper_mat.node_tree.nodes["Principled BSDF"].inputs['Roughness'].default_value = 0.9
    paper_mat.node_tree.nodes["Principled BSDF"].inputs['Metallic'].default_value = 0.0

    # Toner material (black/dark grey)
    toner_mat = studio.dark_material(name="Toner", tint=(0.05, 0.05, 0.05, 1.0))
    toner_mat.node_tree.nodes["Principled BSDF"].inputs['Roughness'].default_value = 0.7

    # Indicator/Arrow material (Cyan/Blue for rotation, Red for temp)
    arrow_mat = bpy.data.materials.new(name="ArrowMat")
    arrow_mat.use_nodes = True
    arrow_mat.node_tree.nodes["Principled BSDF"].inputs['Base Color'].default_value = (0.0, 0.6, 1.0, 1.0)
    arrow_mat.node_tree.nodes["Principled BSDF"].inputs['Emission Color'].default_value = (0.0, 0.3, 0.8, 1.0)
    arrow_mat.node_tree.nodes["Principled BSDF"].inputs['Emission Strength'].default_value = 0.3

    # 1. Heated Roller (Top, X-aligned)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.6, depth=3.0, rotation=(0, math.radians(90), 0), location=(0, 0, 0.62))
    top_roller = bpy.context.active_object
    top_roller.name = "Heated_Roller"
    top_roller.data.materials.append(hot_mat)
    studio.shade_smooth(top_roller)

    # 2. Pressure Roller (Bottom, X-aligned)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.58, depth=3.0, rotation=(0, math.radians(90), 0), location=(0, 0, -0.58))
    bottom_roller = bpy.context.active_object
    bottom_roller.name = "Pressure_Roller"
    bottom_roller.data.materials.append(rubber_mat)
    studio.shade_smooth(bottom_roller)

    # 3. Paper (Passing through the center Y-axis)
    # Paper moves from Y+ (right/back) to Y- (left/front)
    paper = studio.box(name="Paper", dims=(2.6, 3.2, 0.01), loc=(0, 0, 0.02), mat=paper_mat)

    # 4. Toner Particles
    # Unmelted toner (spheres) on the incoming side (Y > 0)
    for i in range(12):
        x = -1.0 + (i % 4) * 0.6 + (0.05 * (i % 3))
        y = 0.5 + (i // 4) * 0.4
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.04, location=(x, y, 0.06))
        toner_part = bpy.context.active_object
        toner_part.name = f"Toner_Unmelted_{i}"
        toner_part.data.materials.append(toner_mat)
        studio.shade_smooth(toner_part)

    # Melted toner (flat discs) on the outgoing side (Y < 0)
    for i in range(12):
        x = -1.0 + (i % 4) * 0.6 + (0.05 * (i % 3))
        y = -0.5 - (i // 4) * 0.4
        bpy.ops.mesh.primitive_cylinder_add(radius=0.06, depth=0.005, location=(x, y, 0.03))
        toner_part = bpy.context.active_object
        toner_part.name = f"Toner_Melted_{i}"
        toner_part.data.materials.append(toner_mat)
        studio.shade_smooth(toner_part)

    # 5. Rotation Arrows
    # Top roller rotates counter-clockwise (when looking from -X)
    create_arrow("RotArrow_Top", loc=(1.6, 0.0, 1.4), rot=(0, math.radians(90), math.radians(-45)), scale=(1.5, 1.5, 1.5), mat=arrow_mat)
    # Bottom roller rotates clockwise
    create_arrow("RotArrow_Bottom", loc=(1.6, 0.0, -1.3), rot=(0, math.radians(90), math.radians(135)), scale=(1.5, 1.5, 1.5), mat=arrow_mat)

def main():
    # Parse output directory
    outdir = "./assets"
    if "--" in sys.argv:
        args = sys.argv[sys.argv.index("--") + 1:]
        if args:
            outdir = args[0]
    os.makedirs(outdir, exist_ok=True)

    # Render pipeline
    studio.clear_scene()
    studio.setup_render()
    
    build_fuser_unit()
    
    studio.frame_all(elev_deg=15.0, azim_deg=45.0)
    studio.setup_lights()
    studio.shadow_catcher()
    
    studio.render_png(os.path.join(outdir, "fuser_unit.png"))

if __name__ == "__main__":
    main()