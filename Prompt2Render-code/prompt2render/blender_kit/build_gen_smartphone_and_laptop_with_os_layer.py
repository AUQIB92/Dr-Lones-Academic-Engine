###OUTPUTS: smartphone_laptop_os.png
###SUBJECTS: smartphone, laptop, glowing translucent OS layer, app icons, hardware components
###TAGS: technology, studio, photorealistic, os, devices

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
import studio


def make_emissive(name, color, strength=2.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = color
    bsdf.inputs["Emission Color"].default_value = color
    bsdf.inputs["Emission Strength"].default_value = strength
    bsdf.inputs["Roughness"].default_value = 0.25
    return mat


def make_glass(name, color, alpha=0.35):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = color
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.08
    bsdf.inputs["Alpha"].default_value = alpha
    bsdf.inputs["Emission Color"].default_value = color
    bsdf.inputs["Emission Strength"].default_value = 1.2
    mat.blend_method = 'BLEND'
    return mat


def make_plastic(name, color, rough=0.35):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = color
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = rough
    return mat


def build_laptop():
    body_mat = studio.steel_material(name='LaptopBody', tint=(0.55, 0.58, 0.62, 1.0), roughness=0.32)
    screen_mat = make_emissive('LaptopScreen', (0.15, 0.45, 0.85, 1.0), strength=2.5)
    key_mat = make_plastic('LaptopKeys', (0.08, 0.09, 0.11, 1.0), rough=0.5)

    # Base
    base = studio.box("LaptopBase", (3.4, 2.3, 0.14), (0.0, 0.0, 0.07), body_mat)
    # Keyboard area
    studio.box("Keyboard", (2.9, 1.5, 0.03), (0.0, -0.25, 0.16), key_mat)
    # Trackpad
    studio.box("Trackpad", (1.0, 0.6, 0.02), (0.0, 0.75, 0.16), key_mat)

    # Screen (tilted back)
    screen = studio.box("LaptopScreen", (3.4, 0.08, 2.2), (0.0, -1.15, 1.2), body_mat)
    screen.rotation_euler = (1.30, 0.0, 0.0)
    # Screen display
    display = studio.box("LaptopDisplay", (3.15, 0.02, 1.95), (0.0, -1.19, 1.2), screen_mat)
    display.rotation_euler = (1.30, 0.0, 0.0)


def build_smartphone():
    body_mat = studio.dark_material(name='PhoneBody', tint=(0.05, 0.05, 0.06, 1.0))
    screen_mat = make_emissive('PhoneScreen', (0.2, 0.7, 0.95, 1.0), strength=2.8)

    phone = studio.box("PhoneBody", (1.0, 0.06, 2.0), (2.4, 0.6, 1.0), body_mat)
    phone.rotation_euler = (0.0, 0.0, -0.35)
    screen = studio.box("PhoneScreen", (0.9, 0.02, 1.85), (2.4, 0.63, 1.0), screen_mat)
    screen.rotation_euler = (0.0, 0.0, -0.35)


def build_os_layer():
    glass = make_glass('OSLayer', (0.25, 0.75, 1.0, 1.0), alpha=0.28)

    # Main floating OS panel
    panel = studio.box("OSPanel", (4.2, 2.6, 0.06), (0.0, 0.0, 2.6), glass)

    # App icon grid on the OS layer
    icon_colors = [
        (0.95, 0.35, 0.35, 1.0),
        (0.35, 0.85, 0.45, 1.0),
        (0.95, 0.75, 0.25, 1.0),
        (0.55, 0.45, 0.95, 1.0),
        (0.95, 0.55, 0.85, 1.0),
        (0.35, 0.75, 0.95, 1.0),
    ]
    positions = [
        (-1.4, 0.8), (-0.5, 0.8), (0.4, 0.8), (1.3, 0.8),
        (-1.4, -0.1), (-0.5, -0.1),
    ]
    for i, (x, y) in enumerate(positions):
        mat = make_emissive(f'Icon{i}', icon_colors[i], strength=2.0)
        studio.box(f"AppIcon{i}", (0.6, 0.6, 0.05), (x, y, 2.65), mat)

    # Hardware components below the OS layer
    hw_mat = studio.steel_material(name='Hardware', tint=(0.65, 0.68, 0.72, 1.0), roughness=0.4)
    chip_mat = make_emissive('Chip', (0.9, 0.6, 0.2, 1.0), strength=1.5)

    studio.box("Motherboard", (3.0, 1.8, 0.05), (0.0, 0.0, 0.55), hw_mat)
    studio.box("CPU", (0.6, 0.6, 0.12), (-0.8, 0.3, 0.63), chip_mat)
    studio.box("RAM1", (0.9, 0.15, 0.1), (0.7, 0.5, 0.62), hw_mat)
    studio.box("RAM2", (0.9, 0.15, 0.1), (0.7, 0.2, 0.62), hw_mat)
    studio.box("Storage", (0.7, 0.5, 0.1), (0.7, -0.5, 0.62), hw_mat)

    # Connection beams between layers
    beam_mat = make_glass('Beam', (0.4, 0.85, 1.0, 1.0), alpha=0.2)
    for x in (-1.2, 0.0, 1.2):
        studio.box(f"Beam{x}", (0.08, 0.08, 1.9), (x, 0.0, 1.55), beam_mat)


def main():
    argv = sys.argv
    outdir = "./assets"
    if "--" in argv:
        rest = argv[argv.index("--") + 1:]
        if rest:
            outdir = rest[0]
    os.makedirs(outdir, exist_ok=True)

    studio.clear_scene()
    studio.setup_render()

    build_laptop()
    build_smartphone()
    build_os_layer()

    studio.frame_all(elev_deg=6, azim_deg=35)
    studio.setup_lights()
    studio.shadow_catcher()
    studio.render_png(os.path.join(outdir, "smartphone_laptop_os.png"))


if __name__ == "__main__":
    main()