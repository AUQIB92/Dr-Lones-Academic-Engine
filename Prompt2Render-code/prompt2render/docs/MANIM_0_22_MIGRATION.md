# Manim 0.21.0 -> 0.22.0 migration

## Supported version

`manimver.py` is the single source of truth. Default target: **0.22.0**.
Override with `P2R_MANIM_VERSION` (e.g. `P2R_MANIM_VERSION=0.19.0` to
reproduce the Code2Video comparison in `docs/MANIM_EXPERIMENT_PROTOCOL.md`).
Setting it re-targets the generator prompts, the static verifier's error
messages, the encoder flags the render adapter emits, and the render guard in
`visuals.manim_scene()` / `scenes._render_manim()` all at once — a mismatch
between what's installed and what's declared is reported, never silently
ignored.

`manimver.py` is also the compatibility adapter. Rather than scattering
`if version >= ...` through the renderer, callers ask for a named capability
(`supports_video_encoder()`, `cache_clear_argv()`, `encoder_args()`,
`perf_args()`, `render_env_stamp()`); each derives from the *declared target*,
so an intentional `0.19.0` run keeps emitting only flags that release knows.

## Install

```
pip install "manim==0.22.0"
```

`requirements.txt` pins this by default; `setup.ps1`/`setup.sh` install
whatever `P2R_MANIM_VERSION` declares (default 0.22.0).

## Verify

```
prompt2render doctor                 # version + encoder config + LaTeX availability
prompt2render doctor --render-test   # renders a real smoke scene, verifies 1920x1080 @ 30fps via ffprobe
```

Both the doctor render-test and `prompt2render/tests/test_manim_smoke.py`
share the same scene and verification code (`manim_smoke.py`) so they can't
drift apart. The version-specific adapter unit tests live in
`prompt2render/tests/test_manim_022_compat.py`.

## What actually changed between 0.21 and 0.22

Confirmed against the real installed 0.22.0 package and its CLI (`manim
render --help`), not just the changelog:

- **Output selection is one `--format` value.** `--write_to_movie`,
  `-g/--save_pngs`, `-i/--save_as_gif` and `--force_window` were removed;
  `--format` is now `auto|none|png|png-sequence|gif|mp4|webm|mov`. `png`
  saves only the last frame; `png-sequence` writes every frame under
  `media/images/<module>/<Scene>/`. `-p/--preview` opens the finished file;
  `-l/--live-preview` is the old `--force_window`.
  - Prompt2Render always passed `--format mp4` (or `mov` for transparent
    output) explicitly, so the default path is unchanged. `-s` is still
    accepted (`-s -t --format png` is the watermark path).
- **Configurable video encoding.** New `--video-codec`, `--pixel-format` and
  repeatable `--encoder-option KEY=VALUE`, plus `--max-inflight-encoders` /
  `--encoder-queue-size`. Manim exposes these through the new
  `P2R_MANIM_VIDEO_CODEC`, `P2R_MANIM_PIXEL_FORMAT`,
  `P2R_MANIM_ENCODER_OPTIONS`, `P2R_MANIM_INFLIGHT_ENCODERS`,
  `P2R_MANIM_ENCODER_QUEUE`. **Unset is the default**, so the command line is
  byte-for-byte what it was before this adapter existed.
- **`manim cache clear` replaces `--flush_cache`.**
  `manimver.cache_clear_argv()` returns the right form per target.
- **Config rename.** `[ffmpeg]` → `[media]`, `config.ffmpeg_loglevel` →
  `config.media_loglevel`; `--custom_folders`/`config.custom_folders`/
  `[custom_folders]` removed. Prompt2Render keeps **no `manim.cfg`** (all
  settings are command-line), so none of these apply.
- **Output naming.** `-o/--output_file` is rejected when rendering more than
  one scene, and section videos now embed the section name
  (`MyScene_0000_<name>.mp4`) — read the `video` field of the section JSON
  rather than constructing the name. The main scene video is still
  `<Scene>.mp4`; `visuals._discover_manim_video()` finds it by searching
  (exact name first, then the newest real video under `videos/`) and refuses
  empty/truncated files instead of assuming a filename.
- **Renderer internals.** `Scene.render`/`play`/`next_section`/`add_sound`
  now delegate to `scene.manager`. The removed `manim.utils.file_ops` helpers
  (`is_mp4_format`, `write_to_movie`, …) are not used here. The injected scene
  guard only overrides public members (`play`, `add`, `clean_up_from_scene`)
  that still exist in 0.22; verified by importing them from the installed
  package.

## Cache invalidation

Manim 0.22's own segment cache now keys on the encoder settings, so a change
re-renders the affected partial movie files. Prompt2Render additionally stamps
each project's Manim build with `build/manim/.p2r_render_env.json`
(`manimver.render_env_stamp()`: targeted version + encoder fingerprint). The
harness render adapter compares that stamp before reusing a cached
`sections/<stem>.mp4`; a version or encoder change re-renders it. A missing
stamp (a project rendered before stamping existed) is treated as **current**,
so adding the feature never invalidates an existing project. The Scene-IR
cache key (`scene_ir.cache.cache_key`) derives its `renderer_version` from the
same target + fingerprint.

## Windows / `%TEMP%` short-name paths (`~`)

A `~` in an absolute path (an 8.3 short-name component such as
`C:\Users\DRE6C9~1.AUQ\...`) is an active TeX character and makes MiKTeX
emergency-stop ("latex failed but did not produce a log file"). The existing
Windows-safe-path workaround (`cfg.manim_workdir`) now also redirects when a
`~` is present in the raw **or** resolved path (`Path.resolve()` expands the
short name, so the raw string has to be checked too). `doctor --render-test`
routes its scratch directory through it.

## Encoding benchmark (measured)

A representative ~9 s 2D scene (title + `Axes`/graph + a `MathTex` integral +
labels), 1920x1080 @ 30 fps, cairo renderer, this machine:

| preset | flags | rc | wall (s) | mp4 (KB) | pix_fmt |
|---|---|---|---|---|---|
| default | (none) | 0 | 15.4 | 309 | yuv420p |
| quality | `--video-codec libx264 --encoder-option crf=18 --encoder-option preset=slow` | 0 | 15.0 | 387 | yuv420p |
| fast | `--video-codec libx264 --encoder-option crf=23 --encoder-option preset=veryfast` | 0 | 14.5 | 280 | yuv420p |

The flags are accepted and change the encoded output size (default 309 KB,
quality 387 KB, fast 280 KB), all staying `h264/yuv420p` (playback-safe).
Wall-clock differences are within noise on a short, render-bound scene — the
encoder settings govern Manim's *intermediate* partial files, and the final
programme is re-encoded by the project's own ffmpeg tail. Do not assume a
faster preset is faster end-to-end without measuring a long scene.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `doctor` warns "installed X, but this build targets Y" | `pip install "manim==Y"`, or set `P2R_MANIM_VERSION=X` if that's intentional |
| `latex failed but did not produce a log file` on a `~`-short path | ensure the work dir is long-form (the `cfg.manim_workdir` redirect now covers this) |
| `--flush_cache: no such option` in a hand-written script | `manim cache clear <file> <Scene>` on 0.22 (see `manimver.cache_clear_argv()`) |
| A `-o out.mp4 --format mp4` render writes `out.mp4.mp4` | the resolved format now determines the suffix; drop the extension from `-o` |
| A cached section re-renders after an upgrade | expected: the encoder-settings cache invalidation. Delete `build/manim/.p2r_render_env.json` only if you want to force it deliberately |
