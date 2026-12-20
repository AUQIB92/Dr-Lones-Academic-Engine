###OUTPUTS: workstation_monitor.png
###SUBJECTS: workstation monitor
###TAGS: studio, electronics, workstation, monitor

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
import bpy
import studio

outdir = "./assets"
if "--" in sys.argv:
    idx = sys.argv.index("--")
    if idx + 1 < len(sys.argv):
        outdir = sys.argv[idx + 1]

os.makedirs(outdir, exist_ok=True)

studio.clear_scene()
studio.setup_render()

# Materials
dark_mat = studio.dark_material(name="ChassisDark", tint=(0.08, 0.09, 0.1, 1.0))
steel_mat = studio.steel_material(name="StandMetal", tint=(0.6, 0.63, 0.68, 1.0), roughness=0.25)

# Glossy Screen Material
screen_mat = bpy.data.materials.new(name="ScreenDisplay")
screen_mat.use_nodes = True
nodes = screen_mat.node_tree.nodes
bsdf = nodes.get("Principled BSDF")
if bsdf:
    bsdf.inputs["Base Color"].default_value = (0.02, 0.03, 0.04, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.05
    bsdf.inputs["Metallic"].default_value = 0.1

# 1. Base Plate
base = studio.box("StandBase", dims=(0.32, 0.22, 0.008), loc=(0.0, 0.02, 0.004), mat=dark_mat)

# 2. Stand Neck
neck = studio.box("StandNeck", dims=(0.05, 0.03, 0.32), loc=(0.0, 0.07, 0.16), mat=steel_mat)
neck.rotation_euler = (0.1, 0.0, 0.0)

# 3. Hinge Joint
hinge = studio.box("StandHinge", dims=(0.08, 0.04, 0.04), loc=(0.0, 0.05, 0.33), mat=steel_mat)

# 4. Monitor Body / Bezel (Widescreen 21:9 format)
body = studio.box("MonitorChassis", dims=(0.85, 0.03, 0.38), loc=(0.0, 0.02, 0.38), mat=dark_mat)

# 5. Screen Panel (Inset front face)
screen = studio.box("ScreenPanel", dims=(0.83, 0.002, 0.36), loc=(0.0, 0.004, 0.38), mat=screen_mat)

# 6. Status LED Light
led_mat = bpy.data.materials.new(name="StatusLED")
led_mat.use_nodes = True
bsdf_led = led_mat.node_tree.nodes.get("Principled BSDF")
if bsdf_led:
    bsdf_led.inputs["Base Color"].default_value = (0.2, 0.6, 1.0, 1.0)
    bsdf_led.inputs["Emission Color"].default_value = (0.2, 0.6, 1.0, 1.0)
    bsdf_led.inputs["Emission Strength"].default_value = 2.0

led = studio.box("StatusLED", dims=(0.01, 0.002, 0.003), loc=(0.38, 0.004, 0.195), mat=led_mat)

# Framing, Lighting, Shadow Catcher & Output
studio.frame_all(elev_deg=6, azim_deg=35)
studio.setup_lights()
studio.shadow_catcher()
studio.render_png(os.path.join(outdir, "workstation_monitor.png"))