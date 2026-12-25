---
name: course-explainer-video
description: Create a narrated, captioned lecture explainer with the Prompt2Render-code video engine. Use for a course lecture video when the instructor wants a finished MP4, narration, animation, subtitles, chapter markers, or a multilingual explanation. Distinct from render-lecture-video, which makes a silent GIF from existing TikZ figure steps.
argument-hint: "<CODE>/<lecture> [minutes] [language]"
allowed-tools: ["Read", "Write", "Grep", "Glob", "Bash"]
effort: high
---

# Create a course explainer video

Use the Prompt2Render engine bundled with AcadEng to create and render an explainer. Work from the course workspace root and save deliverables in Videos/<CODE>/.

## 1. Locate the engine and check its environment

Find the engine in this order:

1. The `PROMPT2RENDER_CODE_HOME` environment variable configured by AcadEng.
2. <workspace>/Prompt2Render-code
3. <workspace>/../Prompt2Render-code
4. ~/Prompt2Render-code
5. ~/Prompt2Render

Confirm prompt2render.py exists in the engine folder. AcadEng provisions the compact engine source under its app-data folder and sets `PROMPT2RENDER_CODE_HOME` for every job. Python environment provisioning is handled by AcadEng (Settings → Voice & Video → Provision): it creates the managed venv at `$STUDIO_DATA_DIR/toolchain/venv` (already on PATH for jobs) and installs the engine's `requirements-app.txt` plus the Kokoro/ASR models. Prefer that venv's python (`$STUDIO_DATA_DIR/toolchain/venv/bin/python`, or `Scripts\python.exe` on Windows) when it exists; otherwise reuse the engine's `.venv` if present; otherwise find Python 3.11 or newer, create a virtual environment inside the engine folder, and install only requirements-app.txt. Never install Python packages globally or install a second copy of the engine. If provisioning is incomplete, write the script/storyboard and report that the instructor should run Provision in Settings → Voice & Video — do not attempt multi-hundred-MB downloads ad hoc mid-job unless the instructor asks.

If the bundled engine source is missing, still write the narration script and beat-by-beat visual plan under Videos/<CODE>/, then name the exact missing path or dependency in the job summary. Never report a video as complete unless the MP4 exists and passes output checks.

## 2. Prepare a project from course sources

Use the course code and stable lecture identifier to make a slug such as cs502-05-process-concept-pcb. Check for an existing project with that slug inside the engine's projects/ before creating it. Reuse it only when it belongs to this exact course lecture. Preserve instructor edits to an existing script. Never overwrite another lecture's project.

Read the matching lecture plan in syllabi/<CODE>-plans/, the lecture schedule and syllabus. Read the slide source and notes under Slides/<CODE>/ and Notes/<CODE>/. Consult indexed textbook page references in master_supporting_docs/<CODE>/supporting_books/ when available. Use only evidence in these sources. Keep assignment solutions, keys and instructor handouts out of the student-facing narration.

Write a concise, teachable explainer. Prefer the requested duration if supplied, otherwise target 2–3 minutes. Introduce a learning question, explain the mechanism in visual steps, walk through one accurate worked example and close with a retrieval question. Use readable labels and equations, clear pacing and the course's notation. Save the human-readable script and scene plan to Videos/<CODE>/<lecture>-explainer-script.md before rendering.

## 3. Render with Prompt2Render

Plan an anatomy-style sequence for mechanisms. Show the whole system, isolate and label a part, animate one change, trace the effect and ask for a prediction. Keep colors and positions consistent. Use short labels instead of copying narration. Wrap long headings at word boundaries or split across beats before shrinking. Fit both width and height of every label and its destination. Leave 5% side margins and reserve the bottom 15% for player captions. Check the densest frame and transition endpoints at preview resolution. Repair only affected sections and reuse unchanged narration and alignment. Verify the assembled video with captions visible.

Render speed comes from `ACADENG_VIDEO_SPEED` (fast|balanced|quality, Settings → Voice & Video) with matching engine env (`P2R_MANIM_QUALITY` l/m/h = 480p15/720p30/1080p30, `P2R_MAX_SCENE_ATTEMPTS` 1/2/3). The engine default is 1080p30 with unlimited attempts — respect the injected profile instead of overriding it: in fast mode render once at draft quality and do not loop repairs; the manim CLI reads P2R_MANIM_QUALITY and accepts no quality flag. Balanced (720p30) is the default for a reason: text and diagrams stay crisp at roughly a third of the 1080p render time.

### Accelerated diagram path

For Auto (default) when the mechanism fits or when Diagram is requested, use this path in either provider mode. For explicit Manim or unsupported Auto topics use the fallback below. Run voice then align on the approved project. Read build/align/NN.json. Write anatomy.json beside script.md, with one board per zero-padded section. Example:

    {"01":{"kind":"layers","title":"Inside a pixel","parts":["Backlight","Shutter","Filter"],"cues":[{"sentence":1,"part":1,"note":"White light enters."},{"sentence":2,"part":2,"note":"The shutter controls brightness."},{"sentence":3,"part":3,"tag":"Predict","note":"Which color gets through?"}]}}

Choose layers (bottom to top) or flow (left to right) for 2–5 parts. For circuit, parts must be source, switch and lamp in order and each cue needs boolean closed. For light use Red, Green, Blue and include rgb with three integers 0–255 on each cue. Use 1-based indexes. Start at sentence 1 and increase using real alignment entries. One cue may span sentences. Only show accurate states. Use a prediction then reveal. Keep notes under 65 characters.

Run python prompt2render.py diagram <slug> --preview 1 for a five-second visual check in build/diagrams/preview.mp4. Then run python prompt2render.py diagram <slug> to assemble narrated, captioned out/final.mp4. For corrections edit just the affected cue, repeat diagram and inspect the repaired scene. Skip the Manim workflow on success. Keep the editable board beside the project. Continue at section 4.

### Manim fallback

FIRST decide the generation mode from the environment AcadEng injected (`printenv ACADENG_LLM_MODE P2R_LLM_PROVIDER`):
- **`ACADENG_LLM_MODE=agent` (subscription runner — Claude Code / Codex / OpenCode): YOU author the scenes.** Write the narration script (section 2), then write real Manim scene code yourself per section from the ANIM briefs (one Scene subclass per section, timed to the narration beats), and render through the engine stages: `voice` → `align` → the `manim` escape hatch (`prompt2render manim <slug> <file.py> <Class> <section-index>`) → `finish <slug> --no-burn` (selectable captions via P2R_WRITE_CAPTIONS=1 and P2R_MUX_CAPTIONS=1). Do NOT run the harness `build` — its LLM storyboard/critic stages need a provider API key that agent mode deliberately does not have. This path needs no keys at all: your subscription *is* the brain.
- **`ACADENG_LLM_MODE=harness`:** `P2R_LLM_PROVIDER` (gemini/claude/deepseek/local) and its key (engine `.env`, saved via Settings → Voice & Video) are configured — run the full CLI build workflow below with `--manim`.

Use Prompt2Render's actual CLI and its configured language, voice profile and scene renderer. Voice backend, voice, speed and language are injected by AcadEng into this job's environment from Settings → Voice & Video (`P2R_TTS_BACKEND`, `P2R_KOKORO_VOICE`, `P2R_EDGE_VOICE`, `P2R_KOKORO_SPEED`, `P2R_TTS_LANG`, and for Kokoro `P2R_KOKORO_MODEL`) — the engine's own precedence (CLI flag > script front matter > env) still applies, so only pass explicit `--backend`/`--voice` flags when the instructor asks for a different voice for this one video. Backends: `kokoro` (local, recommended), `chatterbox` (local expressive), `edge` (online neural), `voicestudio` (local cloned profile), `gemini` (paid API; key lives in the engine `.env`, never copy AcadEng provider credentials there), `own` (instructor recordings). Ensure its project directory points inside the selected Prompt2Render-code repository. Populate the project script.md from the course-grounded narration and visual briefs. Only in harness mode, run the CLI build workflow for that project — always pass `--manim` explicitly (e.g. `python prompt2render.py build <slug> --manim --assets off`): in the current engine, `generator_manim` is hot-swapped in for the disabled `generator_code` only in `--manim` mode, and without the flag DAG resolution fails with a `code_artifacts` DependencyError. Voice backend/voice/speed already come from the injected `P2R_*` env (see above) — pass `--backend/--voice` only to override for this one video. Run `prompt2render approve <slug>` after the script is reviewed (the build's script gate requires the approval marker). For a fresh project, use new only to scaffold, then replace its placeholder script with the reviewed narration before build. Do not use auto --ai to invent course content from only a title. If the build fails at an LLM stage with ProviderExhausted/401/402, the engine `.env` keys (Gemini/Anthropic/DeepSeek) are dead or quota-exhausted — report exactly that (which provider, which stage) instead of retrying blindly; voice/align stages already completed remain valid and reusable.

Let the engine load its own credentials. Never display secrets. Agent mode requires no storyboard API key. Respect the configured voice backend and model size. For missing models, direct the instructor to Provision in Settings → Voice & Video. FFmpeg and FFprobe must be available on PATH. Do not run the full system-modifying setup scripts from the Prompt2Render repository.

Keep the render within one active job for the course. Stream useful build progress. After an interruption, check the project's run state and outputs before launching any duplicate paid or voice-generation job.

## 4. Validate and place the output

Before delivery, check every technical claim against the assigned source, independently calculate each numeric example, and compare intermediate states to the diagram and narration. Record source locations, computations, assumptions and unresolved issues in the private project file review.md. Inspect the densest frame and transition endpoints for each scene with subtitles displayed. If a claim cannot be verified, omit or qualify it and flag it for instructor review. Repair discrepancies before copying the result. Require a nonempty out/final.mp4. Inspect its video dimensions, duration and audio stream using Prompt2Render's checks or ffprobe. Confirm captions/subtitles exist in the release bundle. Copy the verified MP4 to Videos/<CODE>/<lecture>-explainer.mp4 and keep the generated script/storyboard beside it.

Report duration, dimensions, file size, voice backend and any failed quality checks. If validation fails, keep project files for repair and clearly report the incomplete state.
