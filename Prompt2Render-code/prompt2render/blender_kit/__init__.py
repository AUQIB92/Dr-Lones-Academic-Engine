"""prompt2render.blender_kit -- procedural Blender asset pipeline.

Source of truth for photorealistic structural assets (Euler buckling video
first): ``bpy`` scripts build ``.blend`` scenes procedurally, Blender renders
headless to PNG/MP4, and the outputs are registered in
``prompt2render/visual_registry/registry.json`` as ``type: image`` /
``type: video`` entries that Manim loads via ``load_visual_asset()``.

When Blender is unavailable, ``fallback_render.py`` produces stylized
placeholder PNGs at the same output paths so the registry + Manim pilot
keep working; real Blender renders overwrite them 1:1 later.
"""
