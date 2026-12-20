###OUTPUTS: oled_pixel_layer.png
###SUBJECTS: OLED pixel layer
###TAGS: oled, pixel, display, electronics, cross-section

import os
import sys
import bpy

# Insert current directory to import studio
sys.path.insert(0, os.path.dirname(__file__))
import studio

def create_emissive_material(name, color, strength=8.0):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    nodes.clear()
    
    node_bsdf = nodes.new(type='ShaderNodeBsdfPrincipled')
    node_bsdf.inputs['Base Color'].default_value = (color[0]*0.1, color[1]*0.1, color[2]*0.1, 1.0)
    node_bsdf.inputs['Emission Color'].default_value = color
    node_bsdf.inputs['Emission Strength'].default_value = strength
    
    node_output = nodes.new(type='ShaderNodeOutputMaterial')
    mat.node_tree.links.new(node_bsdf.outputs['BSDF'], node_output.inputs['Surface'])
    return mat

def create_glass_material(name):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    nodes.clear()
    
    node_bsdf = nodes.new(type='ShaderNodeBsdfPrincipled')
    node_bsdf.inputs['Base Color'].default_value = (0.9, 0.95, 1.0, 1.0)
    node_bsdf.inputs['Roughness'].default_value = 0.05
    node_bsdf.inputs['Transmission Weight'].default_value = 0.9
    node_bsdf.inputs['IOR'].default_value = 1.5
    
    node_output = nodes.new(type='ShaderNodeOutputMaterial')
    mat.node_tree.links.new(node_bsdf.outputs['BSDF'], node_output.inputs['Surface'])
    return mat

def build_oled_pixel_layer():
    # Base Substrate
    substrate_mat = studio.dark_material(name="SubstrateMat", tint=(0.1, 0.11, 0.13, 1.0))
    studio.box("Substrate", (4.0, 4.0, 0.4), (0.0, 0.0, 0.2), mat=substrate_mat)
    
    # Anodes (Shiny Gold/Reflective)
    anode_mat = studio.steel_material(name="AnodeMat", tint=(0.95, 0.75, 0.3, 1.0), roughness=0.1)
    studio.box("Anode_R", (0.9, 3.6, 0.08), (-1.1, 0.0, 0.44), mat=anode_mat)
    studio.box("Anode_G", (0.9, 3.6, 0.08), (0.0, 0.0, 0.44), mat=anode_mat)
    studio.box("Anode_B", (0.9, 3.6, 0.08), (1.1, 0.0, 0.44), mat=anode_mat)
    
    # Pixel Defining Layer (PDL) - Dark insulating barriers
    pdl_mat = studio.dark_material(name="PDLMat", tint=(0.05, 0.05, 0.06, 1.0))
    studio.box("PDL_1", (0.2, 3.6, 0.3), (-1.65, 0.0, 0.55), mat=pdl_mat)
    studio.box("PDL_2", (0.2, 3.6, 0.3), (-0.55, 0.0, 0.55), mat=pdl_mat)
    studio.box("PDL_3", (0.2, 3.6, 0.3), (0.55, 0.0, 0.55), mat=pdl_mat)
    studio.box("PDL_4", (0.2, 3.6, 0.3), (1.65, 0.0, 0.55), mat=pdl_mat)
    
    # Organic Emissive Layers (Self-emissive subpixels)
    red_mat = create_emissive_material("Red_EML", (1.0, 0.15, 0.15, 1.0), strength=10.0)
    green_mat = create_emissive_material("Green_EML", (0.15, 1.0, 0.2, 1.0), strength=10.0)
    blue_mat = create_emissive_material("Blue_EML", (0.15, 0.4, 1.0, 1.0), strength=10.0)
    
    studio.box("EML_R", (0.9, 3.6, 0.2), (-1.1, 0.0, 0.58), mat=red_mat)
    studio.box("EML_G", (0.9, 3.6, 0.2), (0.0, 0.0, 0.58), mat=green_mat)
    studio.box("EML_B", (0.9, 3.6, 0.2), (1.1, 0.0, 0.58), mat=blue_mat)
    
    # Cathode Layer (Semi-transparent common electrode)
    cathode_mat = studio.steel_material(name="CathodeMat", tint=(0.85, 0.9, 0.95, 1.0), roughness=0.15)
    studio.box("Cathode", (4.0, 4.0, 0.05), (0.0, 0.0, 0.705), mat=cathode_mat)
    
    # Encapsulation Glass Layer
    glass_mat = create_glass_material("EncapsulationGlass")
    studio.box("Glass", (4.0, 4.0, 0.3), (0.0, 0.0, 0.88), mat=glass_mat)

def main():
    outdir = "./assets"
    if len(sys.argv) > 1:
        # Find the double dash and extract output directory
        try:
            idx = sys.argv.index("--")
            if idx + 1 < len(sys.argv):
                outdir = sys.argv[idx + 1]
        except ValueError:
            pass
    os.makedirs(outdir, exist_ok=True)
    
    # Scene 1: OLED Pixel Layer Still
    studio.clear_scene()
    studio.setup_render()
    
    build_oled_pixel_layer()
    
    # Frame the layered structure nicely from a high angle to see the cross-section depth
    studio.frame_all(elev_deg=22.0, azim_deg=38.0, margin=1.15)
    studio.setup_lights()
    studio.shadow_catcher()
    
    studio.render_png(os.path.join(outdir, "oled_pixel_layer.png"))

if __name__ == "__main__":
    main()
