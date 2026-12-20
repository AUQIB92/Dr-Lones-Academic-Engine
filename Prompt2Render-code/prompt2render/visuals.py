"""Escape hatches for pictures that did not come from the scene kit.

Everything here guarantees the same contract: silent, 1920x1080, 30 fps clips
named 01.mp4, 02.mp4 ... in <project>/sections/, each exactly as long as its
section's narration.

The Code2Video path that used to live here is retired — see docs/RETIRED.md.
What remains is the useful part: bring in clips from anywhere, stand in a
title card while a section is unwritten, and render a hand-authored Manim
scene for the one or two hero shots a video actually wants.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from . import cfg, manimver, voice
from .project import Script


def latest_manim_clip(project_dir: Path, stem: str) -> Path | None:
    """Find the most recently rendered ``Scene{stem}`` clip under a project.

    Manim names its output directory after the resolution/fps it actually
    rendered at (e.g. ``1080p30``), so a hardcoded literal stops matching the
    moment ``P2R_MANIM_QUALITY`` or the fps changes. Search instead, mirroring
    the same ``rglob``-by-mtime pattern ``manim_scene()`` uses to find its own
    freshly rendered clip.

    Both extensions are searched: ``.mp4`` for a normal render and ``.mov`` when
    ``P2R_MANIM_TRANSPARENT`` asked for an alpha overlay (Manim switches format
    itself to carry the alpha channel). Searching only ``.mp4`` silently missed
    every transparent render.
    """
    work = project_dir / "build" / "manim"
    if not work.is_dir():
        return None

    found: list[Path] = []

    for ext in ("mp4", "mov"):
        found.extend(work.rglob(f"Scene{stem}.{ext}"))

    found.sort(key=lambda p: p.stat().st_mtime_ns)
    return found[-1] if found else None


_PROGRESS = re.compile(r"^\s*Animation \d+: .*\|.*(it/s|s/it|\?it/s)\]?\s*$")
_ANIM_NAME = re.compile(r"^\s*(Animation \d+: .*?)(?:, etc\.)?:\s+\d+%")


def crash_digest(text: str, keep: int = 60) -> str:
    """Manim's stderr with the progress-bar noise removed.

    Raw stderr opens with one tqdm line per frame batch ("Animation 0:
    Write(Text(...)) 3%|2 | 2/75 ..."); the traceback the repair model needs
    sits at the very end and was regularly truncated away. Keep the last
    animation that was playing (it names the crash site) plus the tail.
    """
    last_anim = ""
    kept = []
    for ln in text.replace("\r", "\n").splitlines():
        ln = ln.rstrip()
        if _PROGRESS.match(ln):
            m = _ANIM_NAME.match(ln)
            last_anim = m.group(1) if m else last_anim
            continue
        if ln.strip():
            kept.append(ln)
    start = max((i for i, ln in enumerate(kept) if "Traceback" in ln), default=max(0, len(kept) - keep))
    tail = kept[start:][-keep:]
    head = [f"(crashed during {last_anim})"] if last_anim else []
    return "\n".join(head + tail)


def normalise(src: Path, dst: Path, seconds: float | None = None) -> None:
    """Letterbox to the delivery format, and optionally to an exact length."""
    dst.parent.mkdir(parents=True, exist_ok=True)

    vf = (
        f"scale={cfg.WIDTH}:{cfg.HEIGHT}:force_original_aspect_ratio=decrease,"
        f"pad={cfg.WIDTH}:{cfg.HEIGHT}:(ow-iw)/2:(oh-ih)/2:color=black,"
        f"setsar=1,fps={cfg.FPS}"
    )

    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(src)]

    if seconds is not None:
        frames = max(1, round(seconds * cfg.FPS))
        # tpad extends short clips; -frames:v gives an exact hard ceiling for
        # long clips. Together they guarantee the requested frame count.
        vf += f",tpad=stop_mode=clone:stop_duration={max(seconds, 0):.3f}"
        cmd += ["-vf", vf, "-frames:v", str(frames)]
    else:
        cmd += ["-vf", vf]

    cmd += ["-an", *cfg.pick_vopts(), str(dst)]
    cfg.run(cmd)


def _collect(search_root: Path, out_dir: Path,
             durations: list[float] | None = None) -> list[Path]:
    """Import MP4s in stable order, optionally locking each to a duration."""
    def keep(p: Path) -> bool:
        try:
            return "partial_movie_files" not in p.parts and p.stat().st_size > 1024
        except OSError:
            return False

    found = sorted(
        (p for p in search_root.rglob("*.mp4") if keep(p)),
        key=lambda p: (len(p.parts), str(p)),
    )
    if not found:
        raise SystemExit(f"[prompt2render] no .mp4 found under {search_root}")

    if durations is not None and len(found) != len(durations):
        raise SystemExit(
            f"[prompt2render] found {len(found)} imported clips but the project "
            f"has {len(durations)} sections; provide exactly one clip per section"
        )

    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    for i, src in enumerate(found, start=1):
        dst = out_dir / f"{i:02d}.mp4"
        seconds = durations[i - 1] if durations is not None else None
        detail = f" ({seconds:.3f}s)" if seconds is not None else ""
        cfg.say(f"normalising {src.name} -> {dst.name}{detail}")
        normalise(src, dst, seconds)
        written.append(dst)

    return written


def import_sections(proj: Path, src_dir: Path) -> list[Path]:
    """Import one clip per script section and lock each clip to narration time.

    If audio_map.json is not available yet, preserve the legacy behaviour and
    normalise without forcing a duration; the next voice/assemble pass can
    then enforce the section timing.
    """
    durations: list[float] | None = None
    try:
        amap = voice.audio_map(proj)
        script_path = proj / "script.md"
        if script_path.exists():
            from .project import parse_script
            script = parse_script(script_path)
            durations = [
                float(amap["sections"][sec.stem]["dur"])
                for sec in script.sections
            ]
    except (SystemExit, KeyError, TypeError, ValueError):
        durations = None

    return _collect(src_dir, proj / "sections", durations)


def _write_drawtext_file(proj: Path, index: int, text: str) -> Path:
    """Write drawtext content to a file so shell/filter escaping is irrelevant."""
    tmp_dir = proj / "build" / "import"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    path = tmp_dir / f"title_{index:02d}.txt"
    path.write_text(text[:200], encoding="utf-8")
    return path


def stock_card(proj: Path, index: int, text: str, seconds: float = 6.0) -> Path:
    """A placeholder so one unwritten section never blocks a whole assembly."""
    dst = proj / "sections" / f"{index:02d}.mp4"
    dst.parent.mkdir(parents=True, exist_ok=True)
    text_file = _write_drawtext_file(proj, index, text)

    # textfile= avoids drawtext's special handling of %, :, ', \\, brackets,
    # and other punctuation in arbitrary section titles.
    vf = (
        f"drawtext={cfg.drawtext_font_arg()}"
        f"textfile='{text_file.as_posix()}'"
        ":fontcolor=white:fontsize=64:"
        "x=(w-text_w)/2:y=(h-text_h)/2"
    )

    cfg.run([
        "ffmpeg", "-y", "-v", "error",
        "-f", "lavfi",
        "-i", f"color=c=0x0d1117:s={cfg.WIDTH}x{cfg.HEIGHT}:"
               f"d={seconds}:r={cfg.FPS}",
        "-vf", vf,
        "-an", *cfg.pick_vopts(), str(dst),
    ])
    return dst


# quality preset -> (width, height, fps). Manim's own -qX flag sets these too,
# but we pass them explicitly so the knob overrides cfg's 1080p default.
_MANIM_QUALITY = {
    "l": (854, 480, 15),
    "m": (1280, 720, 30),
    "h": (1920, 1080, 30),
}


def _prune_corrupt_partials(work: Path, scene: str,
                            minimum_bytes: int = 1024,
                            minimum_age_seconds: float = 90.0) -> int:
    """Delete truncated Manim partial movies that poison the concat step.

    Manim caches each animation as a partial ``.mp4`` and concatenates them
    through PyAV's concat demuxer on later runs. An interrupted or aborted
    render leaves a truncated file behind, and the demuxer then fails with::

        InvalidDataError: [Errno 1094995529] Invalid data found when
        processing input

    Worse, the cache is reused, so every subsequent attempt fails the same way
    no matter how much the *code* changes -- the scene becomes permanently
    unrenderable.

    Measured on lesson 08 section 07: one 48-byte partial inside an otherwise
    healthy 163-file cache (real partials ran 18 KB - 171 KB). It survived
    several restarts and full regenerations; the lesson never produced a clip.
    A sweep then found the same 48-byte signature in five scenes across four
    lessons.

    ``minimum_age_seconds`` matters when two builds share the machine: a
    partial is created empty and filled as it renders, so a *fresh* tiny file
    belongs to a render in progress and deleting it would break that render.
    Only files that have sat under-sized for this long are treated as debris.

    Returns the number of files removed.
    """

    import time

    roots = list(work.glob("videos/*/*/partial_movie_files/*"))

    if not roots:
        return 0

    removed = 0
    cutoff = time.time() - minimum_age_seconds

    for root in roots:
        # Only the scene being rendered: other scenes' caches are untouched.
        if root.name not in {scene, scene.lower()}:
            continue

        try:
            partials = list(root.glob("*.mp4"))
        except OSError:
            continue

        if not partials:
            continue

        poisoned = []

        for path in partials:
            try:
                stat = path.stat()
            except OSError:
                continue

            if stat.st_size < minimum_bytes and stat.st_mtime < cutoff:
                poisoned.append(path)

        if not poisoned:
            continue

        for path in poisoned:
            try:
                path.unlink()
                removed += 1
            except OSError:
                pass

        # The stale list still references the files just removed, so drop it
        # and let Manim rebuild it from what remains.
        try:
            (root / "partial_movie_file_list.txt").unlink()
        except OSError:
            pass

        if removed:
            from . import cfg as _cfg

            _cfg.warn(
                f"discarded {len(poisoned)} truncated partial movie(s) from "
                f"the {root.name} render cache -- a killed render leaves "
                "files the PyAV concat demuxer cannot read, which otherwise "
                "makes the scene unrenderable forever"
            )

    return removed


#: Manim never writes a usable clip smaller than this; anything under it is a
#: truncated/corrupt artifact from a killed render, not a real output.
_MANIM_MIN_ARTIFACT_BYTES = 1024


def _discover_manim_video(work: Path, scene: str, ext: str) -> Path | None:
    """Locate the primary video artifact Manim actually wrote under ``work``.

    Prefers the exact ``<scene>.<ext>`` the render contract expects. Manim
    0.22 renamed *section* outputs (``MyScene_0000_<name>.mp4``), so if the
    exact name is absent this falls back to the newest non-trivial ``*.<ext>``
    under ``work/videos`` rather than assuming a filename -- and refuses an
    empty/truncated file instead of returning a path ffmpeg later chokes on.

    Returns ``None`` when nothing usable exists, so the caller reports a real
    "produced no artifact" failure through the repair pipeline.
    """

    ext = "." + ext.lstrip(".")

    exact = [
        p for p in work.rglob(f"{scene}{ext}")
        if p.is_file() and p.stat().st_size >= _MANIM_MIN_ARTIFACT_BYTES
    ]
    if exact:
        return max(exact, key=lambda p: p.stat().st_mtime_ns)

    # 0.22 section-output naming, or any other unexpected filename: take the
    # newest real video under the media tree.
    fallback = [
        p for p in (work / "videos").rglob(f"*{ext}")
        if p.is_file() and p.stat().st_size >= _MANIM_MIN_ARTIFACT_BYTES
    ] if (work / "videos").is_dir() else [
        p for p in work.rglob(f"*{ext}")
        if p.is_file() and p.stat().st_size >= _MANIM_MIN_ARTIFACT_BYTES
    ]
    if not fallback:
        return None
    return max(fallback, key=lambda p: p.stat().st_mtime_ns)


def manim_scene(proj: Path, script: Script, py_file: Path, scene: str,
                index: int, out_dir: Path | None = None,
                quality: str | None = None,
                media_dir: Path | None = None) -> Path:
    """Render one Manim scene into the section contract.

    ``quality`` is one of ``l``/``m``/``h`` (low/medium/high). When omitted it
    is read from ``P2R_MANIM_QUALITY`` (default ``h``), so the env var applies
    to every render path — harness batch, manual CLI, and all regenerations.
    An explicit ``quality`` still overrides the env var.

    ``media_dir`` overrides where Manim's own ``--media_dir`` points --
    ``out_dir``-derived by default (unchanged from before this parameter
    existed). Manim caches each ``self.play()``/``self.wait()`` by content
    hash under ``<media_dir>/videos/.../partial_movie_files/``; a caller
    that wants that cache to survive across repeated renders of the same
    scene (e.g. successive repair attempts, whose ``out_dir`` is otherwise a
    fresh sidecar directory every time -- see workspace.py's candidate
    lifecycle) passes a stable, revision-independent directory here instead.
    The final clip is still copied to ``out_dir``/``{index:02d}.mp4`` either
    way -- this only changes where Manim's own cache lives, not this
    function's output contract.
    """
    if cfg.manim_cmd() == ["manim"]:
        cfg.need("manim")
    target, installed, matches = manimver.status()
    if not matches:
        raise SystemExit(
            f"[prompt2render] Manim version mismatch: installed "
            f"{installed or 'none'}, but this build targets {target}. "
            f"Run: pip install \"manim=={target}\" (or set "
            f"P2R_MANIM_VERSION={installed} to declare that version "
            "intentionally)."
        )
    # Every render path gets the render-time preamble (theme, kwarg guard,
    # caption suppression, VGroup fallback), not just renderer_manim's batch
    # render: the final-quality re-render, replay/repair and the semantic
    # preview called this directly and shipped black, serif, crash-prone
    # clips beside themed ones in the same lesson. Already-patched copies
    # live in a p2r-render-* temp dir and are left alone.
    # Beat-kit scenes carry their own theme and guards (prompt2render.beat_kit).
    try:
        kit_scene = "prompt2render.beat_kit" in Path(py_file).read_text(encoding="utf-8")[:4000]
    except OSError:
        kit_scene = False
    if "p2r-render-" not in str(py_file) and not kit_scene:
        try:
            from .harness.plugins.renderer_manim.motion_compiler import (
                render_time_preamble,
            )

            py_file = render_time_preamble(py_file)
        except Exception:
            pass
    work = (
        Path(media_dir)
        if media_dir is not None
        else Path(out_dir) / "manim"
        if out_dir is not None
        else proj / "build" / "manim"
    )
    work.mkdir(parents=True, exist_ok=True)

    _prune_corrupt_partials(work, scene)

    q = (quality or os.environ.get("P2R_MANIM_QUALITY", "h")).lower()
    w, h, fps = _MANIM_QUALITY.get(q, (cfg.WIDTH, cfg.HEIGHT, cfg.FPS))

    # Alpha overlay mode. With P2R_MANIM_TRANSPARENT=1 the clip is rendered with
    # a real alpha channel so it can be composited over a photographic plate
    # instead of sitting on Manim's own background. Measured on this install
    # (re-verified on Manim Community 0.22.0, ffmpeg 9.0.1):
    #
    #     manim render -t --format mov  ->  codec_name=qtrle, pix_fmt=argb
    #
    # i.e. genuine 4-channel alpha. mp4 and webm cannot carry it here, so the
    # format has to change with the flag -- that is why the caller must expect a
    # .mov, and why this is opt-in rather than the default.
    transparent = (os.environ.get("P2R_MANIM_TRANSPARENT", "") or "").strip().lower()
    transparent = transparent in {"1", "true", "yes", "on"}

    # manim_cmd() resolves the console script or falls back to
    # `sys.executable -m manim`, so renders no longer depend on whichever
    # interpreter/PATH launched the pipeline.
    cmd = [*cfg.manim_cmd(), f"-q{q}", "--format",
           "mov" if transparent else "mp4", "--fps", str(fps),
           "-r", f"{w},{h}"]

    if transparent:
        cmd.append("-t")
    else:
        # Manim 0.22+ encoder configuration (no-op on older targets, so the
        # command line is unchanged unless explicitly configured). Transparent
        # output keeps Manim's own qtrle/argb codec so the alpha survives.
        cmd += manimver.encoder_args()
        cmd += manimver.perf_args()

    cmd += [
        "--renderer", cfg.manim_renderer(),
        "--media_dir", str(work), str(py_file), scene,
    ]

    timeout = cfg.env_int("P2R_MANIM_TIMEOUT", 360)

    try:
        # Capture output because the repair router can use the actual Manim
        # diagnostics rather than a generic "render failed" message. Prepend
        # the TeX toolchain to PATH so dvisvgm/latex are found even when the
        # harness is launched from a context with a minimal PATH.
        # P2R_PROJECT_DIR lets fetched-asset objects (Icon/WorldPhoto)
        # locate the project's build/assets/free/manifest.json no matter
        # which cwd the subprocess inherits.
        env = cfg.tex_enriched_env()
        env["P2R_PROJECT_DIR"] = str(proj)
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
    except FileNotFoundError:
        cfg.need("manim")
        raise
    except subprocess.TimeoutExpired:
        raise SystemExit(
            f"Manim render for {scene} timed out after {timeout}s "
            "(set P2R_MANIM_TIMEOUT to raise this)"
        )

    if res.returncode != 0:
        diagnostics = crash_digest(res.stderr or res.stdout or "")
        raise SystemExit(
            f"Manim crashed with exit code {res.returncode}:\n{diagnostics}"
        )

    ext = "mov" if transparent else "mp4"
    found = _discover_manim_video(work, scene, ext)
    if found is None:
        raise SystemExit(
            f"[prompt2render] manim produced no usable {scene}.{ext} under {work}"
        )

    sec = next((s for s in script.sections if s.index == index), None)
    if sec is None:
        sys.exit(f"[prompt2render] no section {index} in script.md")

    seconds: float | None = None
    try:
        seconds = float(voice.audio_map(proj)["sections"][sec.stem]["dur"])
    except (SystemExit, KeyError, TypeError, ValueError):
        cfg.warn(
            "no audio yet — the clip will keep its own length; re-run after "
            "`prompt2render voice` to lock it to the narration"
        )

    dst = (
        Path(out_dir) / f"{index:02d}.mp4"
        if out_dir is not None
        else proj / "sections" / f"{index:02d}.mp4"
    )
    dst.parent.mkdir(parents=True, exist_ok=True)
    # When the harness is the caller, the raw Manim clip must already be
    # cue-synced; forcing the section to the narration length with a large
    # tpad would hide a temporal bug (sections 01/07 stale-assembly case).
    # Measure raw duration first and warn if the generator missed the target
    # by more than the verifier tolerance — the verifier will block assembly,
    # but this early warning makes the mismatch visible in logs.
    if seconds is not None:
        try:
            raw_dur = cfg.duration(found)
            gap = abs(raw_dur - seconds)
            if gap > 1.6:
                cfg.warn(
                    f"Manim raw clip for section {index:02d} is {raw_dur:.2f}s "
                    f"but narration is {seconds:.2f}s (gap {gap:.2f}s) — "
                    "generator did not hit exact cue timing; temporal verifier should flag this."
                )
        except Exception:
            pass
    normalise(found, dst, seconds)

    # Stamp the toolchain that produced this clip. A later change to the
    # targeted Manim version or the encoder settings makes this differ, so the
    # renderer adapter re-renders instead of reusing a clip from a different
    # toolchain (see manimver.render_env_stamp + renderer_manim hydration).
    try:
        stamp_path = proj / "build" / "manim" / ".p2r_render_env.json"
        stamp_path.parent.mkdir(parents=True, exist_ok=True)
        stamp_path.write_text(
            json.dumps(manimver.render_env_stamp(), indent=2),
            encoding="utf-8",
        )
    except Exception:
        pass

    # Extract the final frame as a preview image for visual layout auditing.
    # Robust, candidate-aware, and size-verified -- see harness.preview for
    # the full contract. Candidate renders must never clobber the accepted
    # preview; extraction failures are diagnosed explicitly rather than
    # swallowed, so downstream verifiers can report VERIFICATION_UNAVAILABLE
    # instead of crashing with FileNotFoundError or silently passing.
    try:
        from prompt2render.harness.preview import PREVIEW_MIN_BYTES, extract_preview
        import tempfile, shutil

        # Candidate-aware preview path: when out_dir is a sidecar
        # (build/harness/candidates/<stem>/rev<N>/render), keep the preview
        # isolated under that candidate's own previews/ directory so the
        # accepted build/manim/previews/SceneXX.png is never overwritten
        # before verification decides.
        if out_dir is not None and "candidates" in Path(out_dir).parts:
            # out_dir == <root>/render -> root is parent
            cand_root = Path(out_dir).parent
            preview_dst = cand_root / "previews"
            preview_img = preview_dst / f"Scene{sec.stem}.png"
            # Also ensure canonical preview is not touched -- nothing to do.
        else:
            preview_dst = proj / "build" / "manim" / "previews"
            preview_img = preview_dst / f"Scene{sec.stem}.png"

        preview_dst.mkdir(parents=True, exist_ok=True)

        ok, diag = extract_preview(dst, preview_img)
        if not ok:
            cfg.warn(f"preview extraction failed for {sec.stem}: {diag}")
            # Do not leave a truncated preview behind
            try:
                if preview_img.exists() and preview_img.stat().st_size < PREVIEW_MIN_BYTES:
                    preview_img.unlink(missing_ok=True)
            except Exception:
                pass
        # On success, verify again that the file meets the threshold
        elif preview_img.exists():
            try:
                sz = preview_img.stat().st_size
                if sz < PREVIEW_MIN_BYTES:
                    cfg.warn(f"preview for {sec.stem} too small ({sz} bytes) at {preview_img}")
            except OSError as exc:
                cfg.warn(f"preview for {sec.stem} not readable: {exc}")
    except Exception as exc:
        cfg.warn(f"preview extraction for {sec.stem} raised {type(exc).__name__}: {exc}")

    cfg.say(
        f"rendered {scene} -> {dst.name}"
        + (f" ({seconds:.1f}s to match the narration)" if seconds else "")
    )
    return dst