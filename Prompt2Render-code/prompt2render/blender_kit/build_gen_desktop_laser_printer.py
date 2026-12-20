###OUTPUTS: laser_printer.png
###SUBJECTS: desktop laser printer
###TAGS: printer, office, hardware, device, output

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
import studio


def make_abs_material(name="ABSPlastic", tint=(0.86, 0.86, 0.83, 1.0), roughness=0.55):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = tint
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = roughness
    return mat


def make_paper_material(name="Paper", tint=(0.95, 0.95, 0.93, 1.0)):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = tint
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.85
    return mat


def make_led_material(name="LED", tint=(0.15, 0.85, 0.35, 1.0)):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = tint
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.25
    bsdf.inputs["Emission Color"].default_value = tint
    bsdf.inputs["Emission Strength"].default_value = 2.5
    return mat


def make_dark_panel_material(name="DarkPanel", tint=(0.08, 0.09, 0.10, 1.0)):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = tint
    bsdf.inputs["Metallic"].default_value = 0.1
    bsdf.inputs["Roughness"].default_value = 0.35
    return mat


def build_printer():
    body_mat = make_abs_material()
    dark_mat = make_dark_panel_material()
    paper_mat = make_paper_material()
    led_green = make_led_material("LEDGreen", (0.15, 0.85, 0.35, 1.0))
    led_amber = make_led_material("LEDAmber", (0.95, 0.65, 0.10, 1.0))

    # Main housing body
    body = studio.box("PrinterBody", (4.0, 3.2, 2.2), (0.0, 0.0, 1.1), body_mat)

    # Slightly recessed top plate (output area)
    top_plate = studio.box("TopPlate", (3.6, 2.6, 0.12), (0.0, 0.0, 2.24), body_mat)

    # Output slot recess on top
    out_slot = studio.box("OutputSlot", (3.0, 0.35, 0.10), (0.0, -0.9, 2.28), dark_mat)

    # Emerging paper sheet
    paper = studio.box("PaperSheet", (2.4, 1.6, 0.02), (0.0, -0.55, 2.55), paper_mat)
    paper.rotation_euler = (0.12, 0.0, 0.0)

    # Paper input tray (front lower)
    tray = studio.box("InputTray", (3.4, 1.4, 0.35), (0.0, -2.1, 0.55), body_mat)
    tray_lip = studio.box("TrayLip", (3.4, 0.15, 0.5), (0.0, -2.75, 0.75), body_mat)

    # Front control panel strip
    panel = studio.box("ControlPanel", (3.6, 0.15, 0.55), (0.0, 1.62, 1.75), dark_mat)

    # Control panel display
    display = studio.box("Display", (1.1, 0.06, 0.32), (-0.9, 1.71, 1.78), dark_mat)

    # Buttons
    for i, x in enumerate((-0.2, 0.15, 0.5, 0.85)):
        studio.box("Button_%d" % i, (0.18, 0.06, 0.18), (x, 1.71, 1.78), body_mat)

    # LEDs
    studio.box("LED_Green", (0.10, 0.05, 0.10), (1.35, 1.71, 1.85), led_green)
    studio.box("LED_Amber", (0.10, 0.05, 0.10), (1.55, 1.71, 1.85), led_amber)

    # Ventilation slits on side
    for i in range(6):
        studio.box(
            "Vent_%d" % i,
            (0.06, 2.2, 0.08),
            (2.02, 0.0, 0.55 + i * 0.22),
            dark_mat,
        )

    # Feet
    for sx in (-1.7, 1.7):
        for sy in (-1.3, 1.3):
            studio.box("Foot_%s_%s" % (sx, sy), (0.35, 0.35, 0.12), (sx, sy, 0.06), dark_mat)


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
    build_printer()
    studio.frame_all(elev_deg=6, azim_deg=35)
    studio.setup_lights()
    studio.shadow_catcher()
    studio.render_png(os.path.join(outdir, "laser_printer.png"))


main()