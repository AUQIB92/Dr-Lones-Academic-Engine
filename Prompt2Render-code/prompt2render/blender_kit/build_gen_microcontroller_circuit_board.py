###OUTPUTS: microcontroller_board.png
###SUBJECTS: microcontroller circuit board
###TAGS: hardware, electronics, embedded systems, microchip, pcb

import os
import sys
import math
import bpy

sys.path.insert(0, os.path.dirname(__file__))
import studio

def build_microcontroller():
    # Base Materials
    # PCB Green
    pcb_mat = bpy.data.materials.new(name="PCB_Green")
    pcb_mat.use_nodes = True
    nodes = pcb_mat.node_tree.nodes
    bsdf = nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.02, 0.25, 0.08, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.25

    # Gold for traces / pads
    gold_mat = bpy.data.materials.new(name="Gold_Pads")
    gold_mat.use_nodes = True
    g_bsdf = gold_mat.node_tree.nodes.get("Principled BSDF")
    g_bsdf.inputs["Base Color"].default_value = (0.95, 0.75, 0.2, 1.0)
    g_bsdf.inputs["Metallic"].default_value = 0.95
    g_bsdf.inputs["Roughness"].default_value = 0.2

    # Black Plastic IC Body
    ic_mat = bpy.data.materials.new(name="IC_Black")
    ic_mat.use_nodes = True
    i_bsdf = ic_mat.node_tree.nodes.get("Principled BSDF")
    i_bsdf.inputs["Base Color"].default_value = (0.05, 0.05, 0.05, 1.0)
    i_bsdf.inputs["Roughness"].default_value = 0.4

    # Silver Metal Pin
    silver_mat = studio.steel_material(name="Pin_Silver", tint=(0.8, 0.85, 0.9, 1.0), roughness=0.15)
    dark_mat = studio.dark_material(name="Dark_Comp")

    # Wire Colors
    wire_mats = []
    colors = [(0.8, 0.1, 0.1, 1.0), (0.1, 0.4, 0.9, 1.0), (0.9, 0.8, 0.1, 1.0), (0.1, 0.1, 0.1, 1.0)]
    for idx, c in enumerate(colors):
        wm = bpy.data.materials.new(name=f"Wire_{idx}")
        wm.use_nodes = True
        wm.node_tree.nodes.get("Principled BSDF").inputs["Base Color"].default_value = c
        wm.node_tree.nodes.get("Principled BSDF").inputs["Roughness"].default_value = 0.3
        wire_mats.append(wm)

    # 1. Main PCB Substrate
    pcb = studio.box("PCB", (6.0, 4.0, 0.12), loc=(0, 0, 0.06), mat=pcb_mat)

    # Mounting Holes
    hole_positions = [(-2.7, -1.7), (-2.7, 1.7), (2.7, -1.7), (2.7, 1.7)]
    for x, y in hole_positions:
        bpy.ops.mesh.primitive_cylinder_add(radius=0.15, depth=0.15, location=(x, y, 0.06))
        ring = bpy.context.active_object
        ring.name = "Hole_Ring"
        ring.data.materials.append(gold_mat)

    # 2. Central MCU IC Chip (QFP Package)
    mcu = studio.box("MCU_Chip", (1.6, 1.6, 0.2), loc=(0, 0, 0.22), mat=ic_mat)
    
    # MCU Pins (10 pins per side)
    pins_per_side = 8
    spacing = 1.2 / (pins_per_side - 1)
    for i in range(pins_per_side):
        offset = -0.6 + i * spacing
        # Top / Bottom sides
        for y_side in [-0.9, 0.9]:
            studio.box("MCU_Pin", (0.06, 0.25, 0.05), loc=(offset, y_side, 0.14), mat=silver_mat)
        # Left / Right sides
        for x_side in [-0.9, 0.9]:
            studio.box("MCU_Pin", (0.25, 0.06, 0.05), loc=(x_side, offset, 0.14), mat=silver_mat)

    # IC Dot / Index
    bpy.ops.mesh.primitive_cylinder_add(radius=0.08, depth=0.02, location=(-0.6, -0.6, 0.32))
    dot = bpy.context.active_object
    dot.data.materials.append(dark_mat)

    # 3. Microcontroller Traces (Pads & Copper paths)
    for x_s in [-1.8, 1.8]:
        for y_s in [-1.2, -0.6, 0.0, 0.6, 1.2]:
            studio.box("Trace_Pad", (0.12, 0.08, 0.125), loc=(x_s, y_s, 0.06), mat=gold_mat)
            
    studio.box("Trace_Line1", (2.0, 0.04, 0.122), loc=(0.8, 0.5, 0.06), mat=gold_mat)
    studio.box("Trace_Line2", (0.04, 1.2, 0.122), loc=(1.8, -0.1, 0.06), mat=gold_mat)
    studio.box("Trace_Line3", (1.5, 0.04, 0.122), loc=(-0.8, -0.5, 0.06), mat=gold_mat)

    # 4. Surface Mount Components (Capacitors, Resistors, Crystal Oscillator)
    # Metallic Crystal Oscillator
    crystal = studio.box("Crystal", (0.8, 0.4, 0.3), loc=(-1.8, 1.0, 0.21), mat=silver_mat)
    
    # Small SMT Capacitors/Resistors
    smt_locs = [
        (-1.2, 0.8), (-1.2, 0.5), (-1.2, 0.2),
        (1.2, 0.8), (1.2, 0.5), (1.2, -0.8),
        (-0.5, 1.2), (0.5, 1.2), (-0.5, -1.2), (0.5, -1.2)
    ]
    for x, y in smt_locs:
        # Body
        studio.box("SMT_Body", (0.2, 0.12, 0.1), loc=(x, y, 0.17), mat=dark_mat)
        # End caps
        studio.box("SMT_Cap1", (0.04, 0.12, 0.105), loc=(x - 0.09, y, 0.17), mat=silver_mat)
        studio.box("SMT_Cap2", (0.04, 0.12, 0.105), loc=(x + 0.09, y, 0.17), mat=silver_mat)

    # 5. Header Pin Connector Strip
    for i in range(8):
        hx = -1.4 + i * 0.4
        hy = -1.6
        # Plastic base block
        studio.box("Header_Base", (0.35, 0.35, 0.25), loc=(hx, hy, 0.245), mat=ic_mat)
        # Gold Pin
        studio.box("Header_Pin", (0.08, 0.08, 0.7), loc=(hx, hy, 0.45), mat=gold_mat)

    # 6. Connecting Wires (Jumper Wires to Pin Header)
    wire_targets = [(-1.4, -1.6), (-1.0, -1.6), (-0.6, -1.6), (-0.2, -1.6)]
    for i, (wx, wy) in enumerate(wire_targets):
        w_mat = wire_mats[i % len(wire_mats)]
        
        # Simple curve approximation using small cylinder segments
        p1 = (wx, wy, 0.7)
        p2 = (wx - 0.3, wy - 0.8, 1.1)
        p3 = (wx - 0.8 - i * 0.2, wy - 1.5, 0.2)
        
        # Draw wire curve segments
        steps = 8
        for s in range(steps):
            t1 = s / steps
            t2 = (s + 1) / steps
            # Quadratic Bezier
            cx1 = (1-t1)**2 * p1[0] + 2*(1-t1)*t1 * p2[0] + t1**2 * p3[0]
            cy1 = (1-t1)**2 * p1[1] + 2*(1-t1)*t1 * p2[1] + t1**2 * p3[1]
            cz1 = (1-t1)**2 * p1[2] + 2*(1-t1)*t1 * p2[2] + t1**2 * p3[2]
            
            cx2 = (1-t2)**2 * p1[0] + 2*(1-t2)*t2 * p2[0] + t2**2 * p3[0]
            cy2 = (1-t2)**2 * p1[1] + 2*(1-t2)*t2 * p2[1] + t2**2 * p3[1]
            cz2 = (1-t2)**2 * p1[2] + 2*(1-t2)*t2 * p2[2] + t2**2 * p3[2]

            dx, dy, dz = cx2 - cx1, cy2 - cy1, cz2 - cz1
            length = math.sqrt(dx*dx + dy*dy + dz*dz)
            
            bpy.ops.mesh.primitive_cylinder_add(
                radius=0.04, 
                depth=length, 
                location=((cx1 + cx2)/2, (cy1 + cy2)/2, (cz1 + cz2)/2)
            )
            seg = bpy.context.active_object
            seg.data.materials.append(w_mat)
            
            # Align cylinder orientation to direction vector
            phi = math.atan2(dy, dx)
            theta = math.acos(max(-1.0, min(1.0, dz / max(length, 1e-6))))
            seg.rotation_euler = (0, theta, phi + math.pi/2)

def main():
    outdir = "./assets"
    if "--" in sys.argv:
        outdir = sys.argv[sys.argv.index("--") + 1]
    os.makedirs(outdir, exist_ok=True)

    studio.clear_scene()
    studio.setup_render()
    
    build_microcontroller()
    
    studio.frame_all(elev_deg=25, azim_deg=35)
    studio.setup_lights()
    studio.shadow_catcher()
    
    studio.render_png(os.path.join(outdir, "microcontroller_board.png"))

if __name__ == "__main__":
    main()