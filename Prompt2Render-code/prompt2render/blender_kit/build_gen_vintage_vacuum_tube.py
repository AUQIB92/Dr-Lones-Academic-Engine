###OUTPUTS: vintage_vacuum_tube.png
###SUBJECTS: vintage vacuum tube
###TAGS: electronics, computer history, vacuum tube, vintage, hardware, glass, filament

import sys
import os
import math
import os.path

sys.path.insert(0, os.path.dirname(__file__))
import bpy
import studio

def build_vacuum_tube():
    # Base Bakelite / Dark Plastic
    base_mat = bpy.data.materials.new("Bakelite")
    base_mat.use_nodes = True
    bsdf = base_mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (0.05, 0.04, 0.03, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.4

    # Pins (Brass/Goldish metal)
    pin_mat = bpy.data.materials.new("PinMetal")
    pin_mat.use_nodes = True
    bsdf_pin = pin_mat.node_tree.nodes["Principled BSDF"]
    bsdf_pin.inputs["Base Color"].default_value = (0.8, 0.6, 0.3, 1.0)
    bsdf_pin.inputs["Metallic"].default_value = 0.9
    bsdf_pin.inputs["Roughness"].default_value = 0.2

    # Glass Envelope
    glass_mat = bpy.data.materials.new("GlassEnvelope")
    glass_mat.use_nodes = True
    bsdf_g = glass_mat.node_tree.nodes["Principled BSDF"]
    bsdf_g.inputs["Base Color"].default_value = (0.95, 0.98, 1.0, 1.0)
    bsdf_g.inputs["Roughness"].default_value = 0.05
    bsdf_g.inputs["Transmission Weight"].default_value = 0.9
    bsdf_g.inputs["IOR"].default_value = 1.45

    # Metal internal elements
    plate_mat = studio.steel_material("InternalPlates", tint=(0.6, 0.6, 0.65, 1.0), roughness=0.3)

    # Glowing Filament
    fil_mat = bpy.data.materials.new("GlowingFilament")
    fil_mat.use_nodes = True
    nodes = fil_mat.node_tree.nodes
    links = fil_mat.node_tree.links
    nodes.clear()
    out_node = nodes.new("ShaderNodeOutputMaterial")
    em_node = nodes.new("ShaderNodeEmission")
    em_node.inputs["Color"].default_value = (1.0, 0.4, 0.05, 1.0)
    em_node.inputs["Strength"].default_value = 35.0
    links.new(em_node.outputs["Emission"], out_node.inputs["Surface"])

    # 1. Base Cylinder
    bpy.ops.mesh.primitive_cylinder_add(radius=1.2, depth=0.8, location=(0, 0, 0.4))
    base_obj = bpy.context.active_object
    base_obj.name = "TubeBase"
    base_obj.data.materials.append(base_mat)
    studio.shade_smooth(base_obj)

    # 2. Base Pins (8-pin Octal style)
    num_pins = 8
    for i in range(num_pins):
        angle = i * (2 * math.pi / num_pins)
        px = 0.7 * math.cos(angle)
        py = 0.7 * math.sin(angle)
        bpy.ops.mesh.primitive_cylinder_add(radius=0.08, depth=0.6, location=(px, py, -0.3))
        pin = bpy.context.active_object
        pin.name = f"Pin_{i}"
        pin.data.materials.append(pin_mat)

    # Center guide key pin
    bpy.ops.mesh.primitive_cylinder_add(radius=0.18, depth=0.7, location=(0, 0, -0.35))
    key_pin = bpy.context.active_object
    key_pin.name = "KeyPin"
    key_pin.data.materials.append(base_mat)

    # 3. Outer Glass Envelope
    bpy.ops.mesh.primitive_cylinder_add(radius=1.1, depth=2.8, location=(0, 0, 2.2))
    glass_body = bpy.context.active_object
    glass_body.name = "GlassBody"
    studio.shade_smooth(glass_body)
    
    # Glass Dome Top
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1.1, location=(0, 0, 3.6))
    glass_top = bpy.context.active_object
    glass_top.name = "GlassTop"
    studio.shade_smooth(glass_top)
    
    # Join Glass parts or apply material
    glass_body.data.materials.append(glass_mat)
    glass_top.data.materials.append(glass_mat)

    # 4. Internal Mica Insulators (Top & Bottom discs)
    mica_mat = studio.dark_material("MicaDisc", tint=(0.1, 0.1, 0.12, 1.0))
    for z in [1.2, 3.2]:
        bpy.ops.mesh.primitive_cylinder_add(radius=0.95, depth=0.05, location=(0, 0, z))
        mica = bpy.context.active_object
        mica.name = "MicaDisc"
        mica.data.materials.append(mica_mat)

    # 5. Internal Metal Anode Plate (Cylinder cage)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.65, depth=1.8, location=(0, 0, 2.2))
    plate = bpy.context.active_object
    plate.name = "AnodePlate"
    plate.data.materials.append(plate_mat)

    # 6. Glowing Center Filament
    bpy.ops.mesh.primitive_cylinder_add(radius=0.08, depth=1.6, location=(0, 0, 2.2))
    filament = bpy.context.active_object
    filament.name = "GlowingFilament"
    filament.data.materials.append(fil_mat)

    # 7. Getter Flash (Getter ring at top inside)
    bpy.ops.mesh.primitive_torus_add(major_radius=0.7, minor_radius=0.04, location=(0, 0, 3.3))
    getter = bpy.context.active_object
    getter.name = "GetterRing"
    getter.data.materials.append(plate_mat)


def main():
    outdir = "./assets"
    if "--" in sys.argv:
        idx = sys.argv.index("--")
        if idx + 1 < len(sys.argv):
            outdir = sys.argv[idx + 1]

    os.makedirs(outdir, exist_ok=True)

    studio.clear_scene()
    studio.setup_render()

    build_vacuum_tube()

    studio.frame_all(elev_deg=10, azim_deg=30)
    studio.setup_lights()
    studio.shadow_catcher()
    
    out_path = os.path.join(outdir, "vintage_vacuum_tube.png")
    studio.render_png(out_path)

if __name__ == "__main__":
    main()