###OUTPUTS: server_rack.png
###SUBJECTS: server rack
###TAGS: hardware, network, IT, technology

import os
import sys
import math

sys.path.insert(0, os.path.dirname(__file__))
import bpy
import studio

def create_rack():
    # Helper to build materials
    def make_mat(name, color, roughness=0.3, metallic=0.0, emission=None, emission_strength=1.0):
        mat = bpy.data.materials.new(name=name)
        mat.use_nodes = True
        nodes = mat.node_tree.nodes
        bsdf = nodes.get("Principled BSDF")
        bsdf.inputs["Base Color"].default_value = color
        bsdf.inputs["Roughness"].default_value = roughness
        bsdf.inputs["Metallic"].default_value = metallic
        if emission:
            bsdf.inputs["Emission Color"].default_value = emission
            bsdf.inputs["Emission Strength"].default_value = emission_strength
        return mat

    dark_metal = studio.dark_material(name="RackDarkMetal", tint=(0.05, 0.05, 0.06, 1.0))
    light_metal = studio.steel_material(name="RackSteel", tint=(0.6, 0.62, 0.65, 1.0), roughness=0.25)
    black_plastic = make_mat("BlackPlastic", (0.02, 0.02, 0.02, 1.0), roughness=0.5, metallic=0.0)
    
    blue_led = make_mat("BlueLED", (0.0, 0.4, 1.0, 1.0), emission=(0.0, 0.5, 1.0, 1.0), emission_strength=5.0)
    green_led = make_mat("GreenLED", (0.0, 1.0, 0.2, 1.0), emission=(0.0, 1.0, 0.2, 1.0), emission_strength=5.0)
    amber_led = make_mat("AmberLED", (1.0, 0.5, 0.0, 1.0), emission=(1.0, 0.5, 0.0, 1.0), emission_strength=5.0)

    blue_cable = make_mat("BlueCable", (0.02, 0.15, 0.7, 1.0), roughness=0.4)
    yellow_cable = make_mat("YellowCable", (0.8, 0.6, 0.02, 1.0), roughness=0.4)

    # Main Dimensions
    width, depth, height = 0.8, 1.0, 2.0
    leg_w = 0.08

    # Frame Pillars
    for x in [-width/2 + leg_w/2, width/2 - leg_w/2]:
        for y in [-depth/2 + leg_w/2, depth/2 - leg_w/2]:
            studio.box("Frame_Pillar", (leg_w, leg_w, height), (x, y, height/2), dark_metal)

    # Frame Tops and Bottoms
    for z in [leg_w/2, height - leg_w/2]:
        studio.box("Frame_TopBot_X", (width, leg_w, leg_w), (0, -depth/2 + leg_w/2, z), dark_metal)
        studio.box("Frame_TopBot_X", (width, leg_w, leg_w), (0, depth/2 - leg_w/2, z), dark_metal)
        studio.box("Frame_TopBot_Y", (leg_w, depth - leg_w*2, leg_w), (-width/2 + leg_w/2, 0, z), dark_metal)
        studio.box("Frame_TopBot_Y", (leg_w, depth - leg_w*2, leg_w), (width/2 - leg_w/2, 0, z), dark_metal)

    # Side panels (semi-transparent mesh look / dark metal)
    studio.box("Side_Panel_L", (0.01, depth - leg_w*2, height - leg_w*2), (-width/2 + 0.005, 0, height/2), dark_metal)
    studio.box("Side_Panel_R", (0.01, depth - leg_w*2, height - leg_w*2), (width/2 - 0.005, 0, height/2), dark_metal)

    # Internal Mounting Rails
    rail_w = 0.04
    rail_x_offset = width/2 - leg_w - 0.02
    rail_y_offset = -depth/2 + 0.12
    for x in [-rail_x_offset, rail_x_offset]:
        studio.box("MountRail", (rail_w, rail_w, height - 0.2), (x, rail_y_offset, height/2), light_metal)

    # Populate Server Blades
    u_height = 0.08
    num_units = 20
    start_z = 0.15

    for i in range(num_units):
        z = start_z + i * u_height + u_height/2
        
        # Randomize blade style
        style = i % 4
        
        # Server Chassis Body
        studio.box(f"Server_{i}", (width - 0.18, depth - 0.2, u_height - 0.01), (0, 0, z), dark_metal)
        # Faceplate
        face_y = -depth/2 + 0.08
        studio.box(f"Faceplate_{i}", (width - 0.16, 0.01, u_height - 0.01), (0, face_y, z), light_metal)

        if style == 0:
            # High density drive bay unit
            for dx in [-0.22, -0.07, 0.07, 0.22]:
                studio.box("DriveBay", (0.13, 0.015, u_height - 0.02), (dx, face_y - 0.005, z), black_plastic)
                # LED
                led_mat = green_led if (i + int(dx*10)) % 3 != 0 else amber_led
                studio.box("DriveLED", (0.01, 0.002, 0.01), (dx + 0.05, face_y - 0.014, z + 0.02), led_mat)
        
        elif style == 1:
            # Vent grill unit
            studio.box("VentGrill", (0.4, 0.005, u_height - 0.03), (-0.08, face_y - 0.005, z), black_plastic)
            # Power button & status lights
            studio.box("PowerBtn", (0.02, 0.01, 0.02), (0.22, face_y - 0.005, z), light_metal)
            studio.box("Led1", (0.008, 0.002, 0.008), (0.26, face_y - 0.005, z + 0.015), blue_led)
            studio.box("Led2", (0.008, 0.002, 0.008), (0.26, face_y - 0.005, z - 0.015), green_led)

        elif style == 2:
            # Switch / Cable unit
            studio.box("SwitchPanel", (0.5, 0.005, u_height - 0.02), (-0.02, face_y - 0.005, z), black_plastic)
            # RJ45 Ports
            for px in range(12):
                port_x = -0.22 + px * 0.038
                studio.box("Port", (0.02, 0.008, 0.02), (port_x, face_y - 0.006, z), light_metal)
                
                # Add organized patch cables on some ports
                if px % 2 == 0:
                    c_mat = blue_cable if px < 6 else yellow_cable
                    # Cable head
                    studio.box("CableHead", (0.018, 0.02, 0.018), (port_x, face_y - 0.015, z), c_mat)
                    
                    # Cable curve (using small boxes to simulate bundle drops)
                    drop_z = z - (px * 0.015) - 0.05
                    studio.box("CableSeg1", (0.012, 0.012, 0.04), (port_x, face_y - 0.03, z - 0.02), c_mat)
                    studio.box("CableSeg2", (0.012, 0.04, 0.012), (port_x + (0.25 - port_x)*0.3, face_y - 0.05, drop_z), c_mat)

        else:
            # Blanking panel
            studio.box(f"Blanking_{i}", (width - 0.16, 0.005, u_height - 0.005), (0, face_y, z), dark_metal)

    # Vertical Cable Manager Side Duct
    studio.box("CableDuct_L", (0.05, 0.08, height - 0.2), (-width/2 + leg_w + 0.025, face_y - 0.02, height/2), black_plastic)
    studio.box("CableDuct_R", (0.05, 0.08, height - 0.2), (width/2 - leg_w - 0.025, face_y - 0.02, height/2), black_plastic)

def main():
    outdir = "./assets"
    if "--" in sys.argv:
        idx = sys.argv.index("--")
        if idx + 1 < len(sys.argv):
            outdir = sys.argv[idx + 1]
    os.makedirs(outdir, exist_ok=True)

    studio.clear_scene()
    studio.setup_render()
    
    create_rack()
    
    studio.frame_all(elev_deg=12, azim_deg=28)
    studio.setup_lights()
    studio.shadow_catcher()
    
    studio.render_png(os.path.join(outdir, "server_rack.png"))

if __name__ == "__main__":
    main()