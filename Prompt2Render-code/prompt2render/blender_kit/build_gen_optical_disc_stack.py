###OUTPUTS: optical_disc_stack.png
###SUBJECTS: optical disc stack (CD, DVD, Blu-ray)
###TAGS: optical disc, CD, DVD, Blu-ray, polycarbonate, iridescent, macro, studio, educational

import os
import sys
import math

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
import studio


def make_iridescent_material(name, base_tint, ring_tint, roughness=0.12):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (600, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (300, 0)
    bsdf.inputs["Base Color"].default_value = base_tint
    bsdf.inputs["Metallic"].default_value = 0.85
    bsdf.inputs["Roughness"].default_value = roughness
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = 0.6
        bsdf.inputs["Coat Roughness"].default_value = 0.05
    if "IOR" in bsdf.inputs:
        bsdf.inputs["IOR"].default_value = 1.55

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    tex_coord.location = (-800, 0)
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.location = (-600, 0)
    mapping.inputs["Scale"].default_value = (1.0, 1.0, 1.0)
    nt.links.new(tex_coord.outputs["Object"], mapping.inputs["Vector"])

    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.location = (-400, 0)
    wave.wave_type = "RINGS"
    wave.bands_direction = "X"
    wave.wave_profile = "SIN"
    wave.inputs["Scale"].default_value = 60.0
    wave.inputs["Distortion"].default_value = 0.0
    wave.inputs["Detail"].default_value = 2.0
    wave.inputs["Detail Scale"].default_value = 1.0
    nt.links.new(mapping.outputs["Vector"], wave.inputs["Vector"])

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.location = (-150, 0)
    ramp.color_ramp.interpolation = "LINEAR"
    e0 = ramp.color_ramp.elements[0]
    e1 = ramp.color_ramp.elements[1]
    e0.position = 0.35
    e0.color = (base_tint[0], base_tint[1], base_tint[2], 1.0)
    e1.position = 0.65
    e1.color = (ring_tint[0], ring_tint[1], ring_tint[2], 1.0)
    nt.links.new(wave.outputs["Color"], ramp.inputs["Fac"])

    mix = nt.nodes.new("ShaderNodeMixRGB")
    mix.location = (100, 0)
    mix.blend_type = "MIX"
    mix.inputs["Fac"].default_value = 0.55
    mix.inputs["Color1"].default_value = base_tint
    nt.links.new(ramp.outputs["Color"], mix.inputs["Color2"])
    nt.links.new(mix.outputs["Color"], bsdf.inputs["Base Color"])

    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def make_hub_material(name, tint):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    if bsdf is None:
        for n in nt.nodes:
            if n.type == "BSDF_PRINCIPLED":
                bsdf = n
                break
    bsdf.inputs["Base Color"].default_value = tint
    bsdf.inputs["Metallic"].default_value = 0.9
    bsdf.inputs["Roughness"].default_value = 0.28
    return mat


def build_disc(name, radius, thickness, loc, base_tint, ring_tint, hub_tint):
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=128,
        radius=radius,
        depth=thickness,
        location=loc,
    )
    disc = bpy.context.active_object
    disc.name = name
    disc.rotation_euler = (0.0, 0.0, 0.0)

    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.subdivide(number_cuts=1)
    bpy.ops.object.mode_set(mode="OBJECT")

    mat = make_iridescent_material(name + "_mat", base_tint, ring_tint)
    disc.data.materials.append(mat)

    hub_r = radius * 0.16
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=64,
        radius=hub_r,
        depth=thickness * 1.02,
        location=(loc[0], loc[1], loc[2] + thickness * 0.001),
    )
    hub = bpy.context.active_object
    hub.name = name + "_hub"
    hub_mat = make_hub_material(name + "_hub_mat", hub_tint)
    hub.data.materials.append(hub_mat)

    return disc, hub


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

    disc_specs = [
        ("CD", 0.60, 0.012, (-0.75, 0.0, 0.0),
         (0.72, 0.78, 0.86, 1.0), (0.55, 0.85, 0.75, 1.0),
         (0.85, 0.88, 0.92, 1.0)),
        ("DVD", 0.60, 0.012, (0.0, 0.0, 0.0),
         (0.78, 0.72, 0.88, 1.0), (0.85, 0.55, 0.80, 1.0),
         (0.90, 0.85, 0.92, 1.0)),
        ("Blu-ray", 0.60, 0.012, (0.75, 0.0, 0.0),
         (0.70, 0.82, 0.90, 1.0), (0.45, 0.70, 0.95, 1.0),
         (0.82, 0.90, 0.95, 1.0)),
    ]

    for name, radius, thickness, loc, base_tint, ring_tint, hub_tint in disc_specs:
        build_disc(name, radius, thickness, loc, base_tint, ring_tint, hub_tint)

    studio.frame_all(elev_deg=6, azim_deg=35)
    studio.setup_lights()
    studio.shadow_catcher()
    studio.render_png(os.path.join(outdir, "optical_disc_stack.png"))


if __name__ == "__main__":
    main()