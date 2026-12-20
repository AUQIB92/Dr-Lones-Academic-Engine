###OUTPUTS: superconducting_qubit_chip.png
###SUBJECTS: superconducting qubit chip
###TAGS: quantum, computing, microchip, electronics, technology, sci-fi

import os
import sys
import math
import bpy

sys.path.insert(0, os.path.dirname(__file__))
import studio

def build_qubit_chip():
    # Substrate (Silicon / Sapphire base)
    substrate_mat = bpy.data.materials.new(name="Substrate")
    substrate_mat.use_nodes = True
    bsdf = substrate_mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs['Base Color'].default_value = (0.02, 0.05, 0.1, 1.0)
    bsdf.inputs['Roughness'].default_value = 0.1
    bsdf.inputs['Metallic'].default_value = 0.2
    
    substrate = studio.box("Substrate", (10.0, 10.0, 0.4), (0.0, 0.0, 0.2), mat=substrate_mat)
    
    # Superconducting Niobium/Aluminum Metal Circuitry
    niobium_mat = studio.steel_material(name="Niobium", tint=(0.75, 0.88, 1.0, 1.0), roughness=0.15)
    
    # Ground plane with cutouts / central processor frame
    gnd_frame1 = studio.box("GND_Left", (3.8, 8.8, 0.05), (-2.5, 0.0, 0.425), mat=niobium_mat)
    gnd_frame2 = studio.box("GND_Right", (3.8, 8.8, 0.05), (2.5, 0.0, 0.425), mat=niobium_mat)
    
    # Transmon Qubits (Cross shapes in central cavities)
    for i in range(4):
        x = -1.2 + (i % 2) * 2.4
        y = -1.2 + (i // 2) * 2.4
        
        # Qubit center cross
        q_h = studio.box(f"Qubit_{i}_H", (1.2, 0.25, 0.05), (x, y, 0.43), mat=niobium_mat)
        q_v = studio.box(f"Qubit_{i}_V", (0.25, 1.2, 0.05), (x, y, 0.43), mat=niobium_mat)
        
        # Readout Resonator (Meander line representation)
        for step in range(5):
            sy = y + 0.8 + step * 0.15
            m_bar = studio.box(f"Res_{i}_{step}", (0.8, 0.04, 0.05), (x, sy, 0.43), mat=niobium_mat)

    # Control / Readout Coplanar Waveguide Traces extending to edges
    for angle in [0, 45, 90, 135, 180, 225, 270, 315]:
        rad = math.radians(angle)
        dx = math.cos(rad)
        dy = math.sin(rad)
        
        # Trace line
        length = 3.5
        cx = dx * (2.0 + length / 2.0)
        cy = dy * (2.0 + length / 2.0)
        
        trace = studio.box(f"Trace_{angle}", (length, 0.1, 0.05), (cx, cy, 0.43), mat=niobium_mat)
        trace.rotation_euler[2] = rad
        
        # Wirebond pad at peripheral end
        px = dx * 4.4
        py = dy * 4.4
        pad = studio.box(f"Pad_{angle}", (0.3, 0.3, 0.06), (px, py, 0.43), mat=niobium_mat)
        pad.rotation_euler[2] = rad

def main():
    outdir = "./assets"
    if "--" in sys.argv:
        idx = sys.argv.index("--")
        if idx + 1 < len(sys.argv):
            outdir = sys.argv[idx + 1]
            
    os.makedirs(outdir, exist_ok=True)
    
    studio.clear_scene()
    studio.setup_render()
    
    build_qubit_chip()
    
    studio.frame_all(elev_deg=25.0, azim_deg=35.0)
    studio.setup_lights()
    
    # Custom cold blue light touch for quantum aesthetic
    cold_light_data = bpy.data.lights.new(name="ColdBlueKey", type='POINT')
    cold_light_data.energy = 1500.0
    cold_light_data.color = (0.2, 0.6, 1.0)
    cold_light_obj = bpy.data.objects.new(name="ColdBlueKey", object_data=cold_light_data)
    bpy.context.collection.objects.link(cold_light_obj)
    cold_light_obj.location = (4.0, -3.0, 6.0)

    studio.shadow_catcher()
    studio.render_png(os.path.join(outdir, "superconducting_qubit_chip.png"))

if __name__ == "__main__":
    main()