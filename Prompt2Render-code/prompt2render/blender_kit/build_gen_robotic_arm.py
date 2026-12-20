###OUTPUTS: robotic_arm.png
###SUBJECTS: industrial robotic arm
###TAGS: robot, industrial, automation, mechanical, gripper

import sys
import os
import math
import bpy

sys.path.insert(0, os.path.dirname(__file__))
import studio

def build_robotic_arm():
    # Materials
    yellow_mat = bpy.data.materials.new(name="YellowCasing")
    yellow_mat.use_nodes = True
    nodes = yellow_mat.node_tree.nodes
    bsdf = nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.9, 0.6, 0.05, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.1
    bsdf.inputs["Roughness"].default_value = 0.3

    dark_metal = studio.dark_material(name="ServoDark")
    steel_mat = studio.steel_material(name="JointSteel")

    # Base Pedestal
    base = studio.box("Base", (1.2, 1.2, 0.4), (0, 0, 0.2), mat=dark_metal)
    
    # Base Swivel (Axis 1)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.45, depth=0.3, location=(0, 0, 0.55))
    swivel = bpy.context.active_object
    swivel.data.materials.append(yellow_mat)
    studio.shade_smooth(swivel)

    # Shoulder Joint Housing (Axis 2)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.35, depth=0.5, location=(0, 0, 0.85), rotation=(math.radians(90), 0, 0))
    shoulder_joint = bpy.context.active_object
    shoulder_joint.data.materials.append(dark_metal)
    studio.shade_smooth(shoulder_joint)

    # Lower Arm (Link 1) - tilted forward slightly
    arm1 = studio.box("LowerArm", (0.35, 0.3, 1.6), (0, 0.15, 1.7), mat=yellow_mat)
    arm1.rotation_euler = (math.radians(15), 0, 0)

    # Elbow Joint (Axis 3)
    elbow_pos = (0, 0.55, 2.4)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.28, depth=0.45, location=elbow_pos, rotation=(math.radians(90), 0, 0))
    elbow_joint = bpy.context.active_object
    elbow_joint.data.materials.append(dark_metal)
    studio.shade_smooth(elbow_joint)

    # Upper Arm (Link 2) - angled down/forward
    arm2 = studio.box("UpperArm", (0.28, 0.25, 1.3), (0, 1.05, 2.1), mat=yellow_mat)
    arm2.rotation_euler = (math.radians(-45), 0, 0)

    # Wrist Assembly (Axes 4, 5, 6)
    wrist_pos = (0, 1.55, 1.6)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.2, depth=0.3, location=wrist_pos, rotation=(0, math.radians(90), 0))
    wrist1 = bpy.context.active_object
    wrist1.data.materials.append(steel_mat)
    studio.shade_smooth(wrist1)

    bpy.ops.mesh.primitive_cylinder_add(radius=0.15, depth=0.25, location=(0, 1.75, 1.6), rotation=(math.radians(90), 0, 0))
    wrist2 = bpy.context.active_object
    wrist2.data.materials.append(dark_metal)
    studio.shade_smooth(wrist2)

    # Gripper Base
    gripper_base = studio.box("GripperBase", (0.35, 0.15, 0.25), (0, 1.9, 1.6), mat=dark_metal)

    # Gripper Fingers (Two-prong parallel gripper)
    finger1 = studio.box("Finger1", (0.06, 0.25, 0.08), (-0.1, 2.05, 1.6), mat=steel_mat)
    finger2 = studio.box("Finger2", (0.06, 0.25, 0.08), (0.1, 2.05, 1.6), mat=steel_mat)


def main():
    outdir = "./assets"
    if "--" in sys.argv:
        idx = sys.argv.index("--")
        if idx + 1 < len(sys.argv):
            outdir = sys.argv[idx + 1]

    os.makedirs(outdir, exist_ok=True)

    studio.clear_scene()
    studio.setup_render()

    build_robotic_arm()

    studio.frame_all(elev_deg=12, azim_deg=35)
    studio.setup_lights()
    studio.shadow_catcher()
    studio.render_png(os.path.join(outdir, "robotic_arm.png"))

if __name__ == "__main__":
    main()