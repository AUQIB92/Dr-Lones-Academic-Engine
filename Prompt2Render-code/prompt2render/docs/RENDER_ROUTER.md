# Renderer Routing: Intent -> Requirements -> Best Renderer

The router answers one question **before** any renderer-specific code is
generated: *what does this scene need to show?* The Harness remains the
authority everywhere else (preflight, verification, repair, assembly).

```
storyboard brief + narration
  -> VisualRequirements  (prompt2render/render_router.py, deterministic)
  -> RendererRouter.select (capability matrix + availability)
  -> RoutingDecision (renderer, confidence, reasons)
  -> renderer-specific generator (scenes.py)
  -> Harness validation -> render -> encode -> final QC
```

## Why auto used to mean MANIM

`scenes.select_renderer()` only knew two backends (`manim`,
`matplotlib`) and matched animation keywords; the `--renderer auto` CLI
flag was accepted but never consumed in the harness path. Any brief
mentioning motion, camera, or trajectories became MANIM -- including
spatial scenes Manim renders poorly, which then burned LLM quota on
hallucinated APIs. The capability router replaces that keyword default
wherever the pipeline can consume more backends.

## Visual requirements

`classify_requirements(brief, narration, title)` scores eight axes
0..1 (mathematical_content, equations_overlay, diagram_2d,
spatial_depth, dynamic_particles, complex_3d_geometry, camera_motion,
cinematic) from weighted **visual-property** phrases. No LLM, no quota,
fully deterministic. Signals describe what is SHOWN (trajectories,
particles, equations, camera moves), never bare topic nouns: a section
*about* black holes that only derives equations still routes to MANIM.

## Capability matrix

`CAPABILITY_MATRIX` declares each renderer's strengths:

- **manim** (PRIMARY 2D+3D): equations, MathTex, diagrams, transforms,
  plus native 3D (ThreeDScene: surfaces, volumes, trajectories, coordinate
  systems, orbit/dolly/zoom camera). Scene-level 2D/3D auto-selected per
  scene (needs: manim)
- **manim3d**: DEPRECATED alias for manim 3D mode (same unified pipeline,
  never a separate renderer)
- **threejs**: cinematic 3D, particles, environments, camera (needs: playwright + ffmpeg)
- **hybrid**: three.js world + manim overlay, composited (needs: both)
- **matplotlib**: mature 2D stills backend (needs: nothing)

`RendererRouter.select()` scores every *available* renderer and returns
`(renderer, confidence, reasons)`. Confidence is the normalized margin
between the top two scores. HYBRID is never the default: it requires a
genuinely valuable Three.js spatial/cinematic component (spatial_depth
plus cinematic/camera/particles) AND a genuinely valuable Manim
mathematical/annotation component (mathematical_content or
equations_overlay). Math-only routes to MANIM, mathematical 3D without
cinematic motion routes to MANIM3D, and cinematic 3D without math
overlay routes to THREEJS. Mathematical 3D without cinematic motion routes
to MANIM with ThreeDScene selected at compile time (never to a separate
renderer).

## Availability and fallback

Routing is constrained to renderers the active pipeline can consume
(`P2R_RENDERERS`, published by the harness from its enabled plugins via
`allowed_from_plugins()`; tool-gated again at generation with an
explicit recorded fallback). Explicit `--renderer X` always wins when
consumable; otherwise it falls back with a recorded reason -- never
silently. Without `P2R_RENDERERS` (raw CLI, existing tests), the
historical manim/matplotlib rule runs bit-for-bit unchanged.

## Three.js sections in the harness

Three.js/Hybrid generation is deterministic (no LLM): Scene IR is built
from the storyboard (`scenes._ir_from_section`, verbatim brief text
only -- equations are quoted, never invented), the clip is captured
immediately to `sections/<stem>.mp4`, and the record lands at
`build/scenes/scene_<stem>.threejs.json`. Downstream:

- `verifier_execution` validates the JSON record (IR schema + routing +
  clip) instead of Python source checks.
- `renderer_manim` hydrates the pre-rendered clip (never calls Manim on it).
- `renderer_stills` records the clip and skips stills rendering.
- `verifier_temporal` checks the clip duration as usual; spatial/layout
  verifiers treat the missing stills audit as verification-unavailable.
- The stills tail consumes the clip via a timeline passthrough row
  (`kind: "clip"`, hard cut) encoded with the shared delivery vector;
  manim-finish assembly reads `sections/<stem>.mp4` natively.

## Three.js setup (optional)

```bash
.venv/Scripts/python -m pip install playwright
.venv/Scripts/playwright install chromium
```

`python prompt2render.py capabilities` reports per-renderer
AVAILABLE/UNAVAILABLE with reasons. Missing tools fall back
(threejs -> manim, hybrid -> manim) with the reason recorded on the
decision; a failed 3D scene may additionally fall back to 2D Scene within
the unified Manim pipeline.

## CLI

```bash
# capability routing (default); explicit values override when consumable
python prompt2render.py auto "Topic" --renderer auto --harness
python prompt2render.py auto "Topic" --renderer threejs --harness
python prompt2render.py capabilities   # availability + matrix
```

Each routed section prints a SCENE card (requirements, renderer,
confidence, reasons); `generator_code` closes with an AUTO RENDER PLAN
table. `P2R_RENDERER` / `P2R_RENDERERS` / `P2R_THREEJS_QUALITY`
(default `preview`) are honored; brief tags `[manim]`/`[manim3d]`/
`[threejs]`/`[hybrid]`/`[matplotlib]` force a renderer per section.
