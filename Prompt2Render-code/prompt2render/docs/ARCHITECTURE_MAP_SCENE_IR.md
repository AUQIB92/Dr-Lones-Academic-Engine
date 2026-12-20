# Prompt2Render — Architecture Map (Phase 1) + Scene IR v1 (Phase 2)

## CURRENT ARCHITECTURE (verified from repo)

```
script.md (project.py: Script/sections + ANIM brief)
  -> voice (kokoro TTS, sentence-exact) -> align (whisper force-align)
  -> scenes (scenes.py: Gemini storyboards vs scenekit k.* API + audit critic)
  -> stills (stills.py: execute scene_NN.py -> PNG + manifest; is_current() cache)
  -> plan (timeline.py: word-timed cuts) -> encode (ffmpeg, VOPTS, NVENC probe)
  -> finish (concat/mux/caption) -> check (qc.py gates)
```

Harness (sacred, preserved untouched):
- `harness/context.py` SceneContext = canonical handoff (plan/narration/code/
  render/audio/video artifacts, check_results, repair state, lineage revisions).
- `harness/loader.py` + `harness/plugins/__init__.py` REGISTRY + DAG
  (dependencies/effects, effect-collision enforces one backend at a time).
- `harness/runner.py` HarnessRunner owns repair lifecycle; GateFailure on
  BLOCKING findings; `config.yaml` toggles generator_code/generator_manim,
  renderer_stills/renderer_manim, finish variants.
- Existing planner chain: chunker -> planner_script/pedagogy/llm/semantic/
  temporal/visual/audio + retriever_manim_rag + planner_visual_requirements.
- Asset systems (preserved): `objects/` Semantic Object Registry
  (build_object, budget, domains, plugins) + `visual_registry/` (registry.json,
  resolve/search, adapters, cache). Lottie/Rive/SVG via visual_registry adapters.
- FFmpeg: `cfg.py` VOPTS/VOPTS_GPU/probe/video_params/duration/frame_count.
- Caching: stills is_current (mtime+hash), manim disk cache, ffprobe cache,
  P2R_* env knobs. No DB/microservices.
- CLI (`prompt2render.py`): new/draft/voice/align/scenes/stills/plan/encode/
  finish/check/build/auto/harness(+--manim)/verify/repair/replay/rollback/
  objects/plugins/assets/doctor + retired animate/manim/import/assemble.
  `--harness` semantics unchanged; `--manim` requires `--harness`.

## TARGET ARCHITECTURE (spec section 4, incremental)

```
Prompt -> AI Story Planner -> Educational Planner -> Scene IR v1
  -> Harness Preflight (NEW: scene_ir.preflight, fail in ~1s)
  -> Capability-Aware Router (NEW: suggest_renderer + renderer_hint)
  -> Renderers (ManimRenderer exists; Manim3D/ThreeJS/Hybrid/Asset = later)
  -> Compositor -> FFmpeg -> Harness Render/Final Validation -> Final Video
```

Ecmanim concepts inherited (not ported): one scene model (Scene IR v1),
renderer abstraction + string-keyed registries, capability-aware routing,
portable manifest (to_dict/from_dict + sha hashing), section-level caching.

## MIGRATION PLAN (status)

- [x] Phase 1 Reconnaissance (this file).
- [x] Phase 2 Scene IR v1 (`prompt2render/scene_ir/`: schema/adapter/
      capabilities/preflight/cache/registry + CLI preflight/capabilities/
      cache/render + --renderer accepted-but-informational).
- [ ] Phase 3 Renderer abstraction (wrap existing Manim behind ManimRenderer).
- [ ] Phase 4 Manim3D, Phase 5 Three.js (optional Node pipeline),
      Phase 6 Hybrid (RGBA sync), Phase 7 auto-routing, Phase 8 cinematic
      library, Phase 9 hashing/section cache, Phase 10 presets/docs/goldens.

## FILES CHANGED (Phase 2 only)

- `prompt2render.py`: added `--renderer` to build/auto/harness (default auto,
  no behavior change); added `preflight/capabilities/cache/render` commands.
- All harness, scenes, stills, encode, finish, qc, registries: UNTOUCHED.

## FILES ADDED (Phase 2 only)

- `prompt2render/scene_ir/{__init__,schema,adapter,capabilities,preflight,cache,registry}.py`
- `prompt2render/tests/test_scene_ir_v1.py`
- `examples/scene_ir_zkp_commitment.json` (golden hybrid example)
- This file.

## RISKS

- LLM planner must not depend on renderer impls: enforced via string
  registries + suggest_renderer table only.
- Silent fallback forbidden: preflight returns explicit errors; router records
  requested vs selected (render command prints both).
- Determinism: canonical JSON + sha cache keys; seeds/versions in cache key.

## TEST PLAN

- New: `prompt2render/tests/test_scene_ir_v1.py` (12 tests).
- Existing: full `prompt2render/tests/` suite must stay green; `objects`
  Scene tests untouched; `--manim --harness` path unchanged (flag preserved).
