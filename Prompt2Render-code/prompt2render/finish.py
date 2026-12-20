"""Assemble encoded clips into sections and produce the final MP4.

The finish stage is intentionally conservative:

1. preflight every clip before any concatenation;
2. require one compatible video encoder profile for stream-copy concatenation;
3. concatenate clips into independent section files;
4. verify each section's frame count against the audio timeline;
5. concatenate sections into one silent programme;
6. optionally burn captions in a separate encode;
7. mux the single mastered audio track, subtitles, and chapter metadata.

The audio is never concatenated per section. ``build/master.m4a`` is the single
programme audio clock, avoiding cumulative AAC priming gaps.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import captions, cfg, music, theme, voice
from .project import Script


def _concat(
    files: list[str],
    dst: Path,
    cwd: Path,
) -> None:
    """Concatenate compatible MP4 files using stream copy.

    ``files`` are interpreted relative to ``cwd`` by ffmpeg's concat demuxer.
    The list is written beside the output and removed after a successful run.
    """
    if not files:
        raise ValueError(
            f"cannot concatenate an empty file list into {dst}"
        )

    cwd.mkdir(
        parents=True,
        exist_ok=True
    )
    dst.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    list_path = cwd / f".concat_{dst.stem}.txt"

    # Concat-demuxer paths need single-quote escaping. Keep the generated list
    # deterministic and safe for filenames containing spaces or apostrophes.
    def quote(path: str) -> str:
        return "'" + path.replace("'", "'\\''") + "'"

    list_path.write_text(
        "".join(
            f"file {quote(name)}\n"
            for name in files
        ),
        encoding="utf-8",
    )

    try:
        cfg.run(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(list_path),
                "-c",
                "copy",
                str(dst),
            ],
            cwd=str(cwd),
        )
    finally:
        list_path.unlink(
            missing_ok=True
        )

    if not dst.exists() or dst.stat().st_size <= 2048:
        raise RuntimeError(
            f"ffmpeg completed without producing a valid concat output: {dst}"
        )


def _preflight(
    proj: Path,
    rows: list[dict],
) -> None:
    """Verify clip freshness and stream-copy compatibility.

    Retired with ``finish()``: it asked ``encode._needs_encode`` whether each
    still-derived clip was stale, and ``encode`` is deleted.
    """
    raise SystemExit(
        "[prompt2render] finish._preflight is retired with the SceneKit "
        "renderer (it inspected per-still clip rows)"
    )
    if not rows:
        sys.exit(
            "[prompt2render] timeline contains no clips — "
            "run `prompt2render plan`"
        )

    stale = [
        r["clip"]
        for r in rows
        if encode._needs_encode(proj, r)
    ]

    if stale:
        shown = ", ".join(
            stale[:5]
        )
        extra = (
            f" (+{len(stale) - 5} more)"
            if len(stale) > 5
            else ""
        )
        sys.exit(
            "[prompt2render] clip(s) missing or older than the still they "
            f"were rendered from: {shown}{extra} — run "
            "`prompt2render encode --all`"
        )

    # video_params() is intentionally used rather than merely comparing codec
    # names. Stream-copy concatenation requires compatible codec/extradata
    # parameters, not just "all are H.264".
    all_params = cfg.parallel(
        lambda row: cfg.video_params(
            proj / row["clip"]
        ),
        rows,
        cfg.probe_jobs(),
        "preflight",
    )

    if len(all_params) != len(rows):
        raise RuntimeError(
            "preflight returned a different number of probe results "
            f"({len(all_params)}) than clips ({len(rows)})"
        )

    ref = all_params[0]
    ref_row = rows[0]

    for row, params in zip(
        rows[1:],
        all_params[1:],
    ):
        if params != ref:
            keys = set(ref) | set(params)
            diff = {
                key: (
                    ref.get(key),
                    params.get(key),
                )
                for key in sorted(keys)
                if ref.get(key) != params.get(key)
            }

            sys.exit(
                f"[prompt2render] {row['clip']} was encoded differently "
                f"from {ref_row['clip']} and cannot be stream-copy "
                "concatenated:\n"
                f"      {diff}\n"
                "      delete build/clips and re-run "
                "`prompt2render encode --all` "
                "(a --preview pass cannot be mixed with a final one)"
            )

    cfg.say(
        f"preflight: {len(rows)} clips share one encoder profile "
        f"({ref.get('codec_name', '?')} "
        f"{ref.get('profile', '?')} "
        f"{ref.get('pix_fmt', '?')})"
    )


def _chapters(
    proj: Path,
    script: Script,
    dst: Path,
    outro_duration: float = 0.0,
) -> Path:
    """Write FFmetadata chapters using the master-audio clock.

    ``outro_duration`` (seconds) adds one trailing "Outro" chapter covering
    the appended outro clip, when > 0.
    """
    amap = voice.audio_map(
        proj
    )

    lines = [
        ";FFMETADATA1",
        f"title={script.title}",
        "",
    ]

    for section in script.sections:
        try:
            info = amap["sections"][section.stem]
            start = float(info["start"])
            duration = float(info["dur"])
        except (KeyError, TypeError, ValueError) as exc:
            raise RuntimeError(
                f"audio map has no valid timing for section "
                f"{section.stem}"
            ) from exc

        if start < 0 or duration < 0:
            raise RuntimeError(
                f"invalid chapter timing for section "
                f"{section.stem}: start={start}, dur={duration}"
            )

        # FFmetadata chapter timestamps use the declared TIMEBASE. Rounding
        # here is intentional: chapter positions are integer milliseconds.
        start_ms = max(
            0,
            round(start * 1000)
        )
        end_ms = max(
            start_ms,
            round((start + duration) * 1000)
        )

        # FFmetadata treats '=' specially in values only in some contexts;
        # escaping backslash/newline/semicolon keeps titles robust.
        title = (
            str(section.title)
            .replace("\\", "\\\\")
            .replace("\n", "\\n")
            .replace(";", "\\;")
            .replace("=", "\\=")
        )

        lines.extend(
            [
                "[CHAPTER]",
                "TIMEBASE=1/1000",
                f"START={start_ms}",
                f"END={end_ms}",
                f"title={title}",
                "",
            ]
        )

    outro_ms = max(0, round(outro_duration * 1000))

    if outro_ms > 0:
        # end_ms is the last section's end timestamp; falls back to 0 if
        # script.sections is somehow empty, so this never references an
        # undefined name.
        program_end_ms = end_ms if script.sections else 0

        lines.extend(
            [
                "[CHAPTER]",
                "TIMEBASE=1/1000",
                f"START={program_end_ms}",
                f"END={program_end_ms + outro_ms}",
                "title=Outro",
                "",
            ]
        )

    dst.parent.mkdir(
        parents=True,
        exist_ok=True
    )
    dst.write_text(
        "\n".join(lines),
        encoding="utf-8",
    )
    return dst


def _thumbnail(
    proj: Path,
    rows: list[dict],
    dst: Path,
    title: str = "",
) -> None:
    """Use the longest-lived state/section still as the thumbnail, then
    compose designed cover candidates from all of them.

    ``title`` is optional: without it only the legacy single frame is written,
    which is what every existing caller and test expects."""
    if not rows:
        return

    # Clip-only timelines (threejs/hybrid passthrough) carry no stills:
    # rows have kind "clip" and an empty "png". Copying proj/"" would open
    # the project directory itself (PermissionError) -- grab a mid-frame
    # from the longest clip instead.
    png_rows = [row for row in rows if row.get("png")]
    if not png_rows:
        best = max(rows, key=lambda row: int(row.get("frames", 0)))
        for key in ("clip", "src"):
            raw = best.get(key)
            if not raw:
                continue
            src = proj / raw if not Path(str(raw)).is_absolute() else Path(raw)
            if not src.exists():
                continue
            try:
                half = max(0.0, float(best.get("seconds", 0) or 0) / 2)
            except (TypeError, ValueError):
                half = 0.0
            dst.parent.mkdir(parents=True, exist_ok=True)
            try:
                cfg.run([
                    "ffmpeg", "-y", "-v", "error",
                    "-ss", f"{half:.2f}", "-i", str(src),
                    "-frames:v", "1", str(dst),
                ])
            except BaseException as exc:
                cfg.warn(f"thumbnail frame grab failed: {exc}")
                return
            if not dst.exists() or dst.stat().st_size == 0:
                cfg.warn(f"thumbnail frame grab produced no image: {src}")
                return
            cfg.say(
                f"thumbnail from {best.get('name', clip_name(src))} "
                f"({best.get('seconds', '?')}s on screen)"
            )
            return
        cfg.warn("thumbnail skipped: clip-only timeline with no readable clip")
        return

    states = [
        row
        for row in png_rows
        if row.get("kind") in (
            "state",
            "section",
        )
    ] or png_rows

    best = max(
        states,
        key=lambda row: int(row.get("frames", 0)),
    )

    src = proj / best["png"]

    if not src.exists():
        cfg.warn(
            f"thumbnail source is missing: {src}"
        )
        return

    dst.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    # Copy the original PNG rather than extracting a compressed frame from
    # H.264. This preserves the quality of the scene renderer's output.
    shutil.copyfile(
        src,
        dst,
    )

    cfg.say(
        f"thumbnail from {best.get('name', best.get('png', 'still'))} "
        f"({best.get('seconds', '?')}s on screen)"
    )

    # Designed candidates on top of the legacy frame grab. Deliberately
    # additive and advisory: out/thumb_source.png stays exactly as it was for
    # every existing consumer, and a failure here can never fail the build.
    if title:
        try:
            from . import thumbnails as _thumbs

            sources = []
            for row in states + png_rows:
                candidate = proj / row["png"]
                if candidate.exists() and candidate not in sources:
                    sources.append(candidate)
            pack = _thumbs.build_pack(proj, title, sources)
            kept = sum(
                1 for c in pack["candidates"] if c.get("legible_at_preview")
            )
            cfg.say(
                f"thumbnails: {len(pack['candidates'])} candidate(s) in "
                f"{pack['dir']} ({kept} legible at "
                f"{_thumbs.PREVIEW_W}px) — see thumbnails.md"
            )
        except Exception as exc:  # noqa: BLE001 -- a cover must not fail a build
            cfg.warn(f"thumbnail pack skipped: {type(exc).__name__}: {exc}")


def clip_name(path) -> str:
    """Basename helper for thumbnail logging (kept tiny for testability)."""
    return Path(str(path)).name


def _section_rows(
    script: Script,
    rows: list[dict],
) -> dict[str, list[dict]]:
    """Group timeline clips by section while preserving plan order."""
    known = {
        section.stem
        for section in script.sections
    }

    grouped = {
        section.stem: []
        for section in script.sections
    }

    for row in rows:
        section = row.get("section")

        if section not in known:
            raise SystemExit(
                f"[prompt2render] timeline clip "
                f"{row.get('name', row.get('clip', '?'))} references "
                f"unknown section {section!r}"
            )

        grouped[section].append(row)

    return grouped


def _check_master_audio(
    proj: Path,
    path: Path,
) -> None:
    """Validate the required programme audio before video assembly."""
    if not path.exists():
        sys.exit(
            "[prompt2render] no build/master.m4a — "
            "run `prompt2render voice`"
        )

    if path.stat().st_size <= 2048:
        sys.exit(
            f"[prompt2render] master audio is empty/truncated: {path} — "
            "run `prompt2render voice`"
        )


def write_captions_enabled() -> bool:
    """Whether to write ``out/captions.srt``.

    Off by default: the channel ships no captions -- the on-screen explanation
    is carried by the short English labels drawn inside each scene, so a
    second set derived from the narration is unwanted. Set
    ``P2R_WRITE_CAPTIONS=1`` to emit the sidecar SRT again.
    """
    return cfg.env_bool("P2R_WRITE_CAPTIONS", False)


def mux_captions_enabled() -> bool:
    """Whether the final carries a selectable subtitle track.

    Off by default, matching ``write_captions_enabled``: no captions are
    shipped, so there is nothing to mux into the container. Set
    ``P2R_MUX_CAPTIONS=1`` for a soft, selectable track (which still writes
    the sidecar SRT beside the video).
    """

    return cfg.env_bool("P2R_MUX_CAPTIONS", False)


def strip_captions(path: Path) -> bool:
    """Remove subtitle streams from an already-built ``final.mp4``, in place.

    A stream copy, so it costs seconds rather than a re-encode, and it keeps
    chapters (which live in a data stream, not a subtitle one).  Used to bring
    masters built before the caption decision into line with it.  Returns
    False -- changing nothing -- when there is no subtitle stream to drop or
    ffmpeg fails, because a failed cleanup must never damage a good video.
    """

    path = Path(path)
    if not path.exists():
        return False

    try:
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "s",
             "-show_entries", "stream=index", "-of", "csv=p=0", str(path)],
            capture_output=True, text=True)
        if not (probe.stdout or "").strip():
            return False
    except Exception:
        return False

    temporary = path.with_name(
        path.stem + ".nocaps.mp4"
    )
    try:
        cfg.run(
            [
                "ffmpeg",
                "-y",
                "-v", "error",
                "-i", str(path),

                "-map", "0",
                "-map", "-0:s",

                "-c", "copy",
                "-movflags", "+faststart",
                str(temporary),
            ]
        )
        if temporary.exists() and temporary.stat().st_size > 2048:
            temporary.replace(path)
            return True
    except Exception:
        pass
    finally:
        temporary.unlink(
            missing_ok=True
        )
    return False


def _mux_final(
    video: Path,
    master: Path,
    srt: Path,
    metadata: Path,
    final: Path,
    captions: bool = True,
) -> None:
    """Mux the silent picture, master audio, captions and chapters."""
    final.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    temporary = final.with_name(
        final.stem + ".part.mp4"
    )
    temporary.unlink(
        missing_ok=True
    )

    # Captions are an input and a mapped stream or they are nothing at all --
    # there is no "mux it silently" -- so the argument list is assembled
    # rather than filtered afterwards.  The chapter input is positional, so
    # its index moves when the caption input is dropped: hardcoding "3" here
    # made ffmpeg fail with "Invalid input file index 3 while processing
    # metadata maps" the first time a producer turned captions off.
    args = [
        "ffmpeg",
        "-y",
        "-v",
        "error",

        "-i", str(video),
        "-i", str(master),
    ]
    if captions:
        args += ["-i", str(srt)]
    metadata_input = 2 + (1 if captions else 0)
    args += [
        "-i", str(metadata),

        "-map", "0:v:0",
        "-map", "1:a:0",
    ]
    if captions:
        args += ["-map", "2:s:0"]
    args += [
        "-map_metadata", str(metadata_input),

        "-c:v", "copy",
        "-c:a", "copy",
    ]
    if captions:
        args += [
            "-c:s", "mov_text",

            "-metadata:s:s:0",
            "language=eng",
        ]
    args += [
        "-movflags", "+faststart",
        str(temporary),
    ]

    try:
        cfg.run(
            args
        )

        if not temporary.exists() or temporary.stat().st_size <= 2048:
            raise RuntimeError(
                f"ffmpeg produced an invalid final output: {temporary}"
            )

        try:
            temporary.replace(final)
        except OSError:
            shutil.copyfile(
                temporary,
                final,
            )
            temporary.unlink(
                missing_ok=True
            )

    except BaseException:
        temporary.unlink(
            missing_ok=True
        )
        raise


# ------------------------------------------------------------- branding ----
#
# The outro (appended) is a pre-rendered, bundled asset -- see
# prompt2render/branding/render_assets.py -- never rendered per-video. Both
# the outro and the watermark are optional and independently toggleable;
# see _feature_enabled() below for the precedence (script.md front matter
# wins over the P2R_* env var, which wins over default-on).

def _outro_assets() -> tuple[Path, float]:
    """Resolve the bundled brand outro clip and its probed duration.

    Never hardcode the nominal ~5.8s target -- Manim's own per-beat frame
    rounding means the actual rendered asset can differ by a frame or two
    (see render_assets.py), and every downstream consumer (chapter
    timestamps, audio splicing) must agree on the same real number.
    """
    override = os.environ.get("P2R_OUTRO_CLIP", "").strip()
    clip = (
        Path(override) if override
        else cfg.ROOT / "prompt2render" / "assets" / "brand" / "outro.mp4"
    )

    if not clip.exists():
        sys.exit(
            f"[prompt2render] outro clip missing: {clip} — run "
            "`python -m prompt2render.branding.render_assets`"
        )

    return clip, cfg.duration(clip)


def _watermark_asset() -> Path:
    override = os.environ.get("P2R_WATERMARK_IMAGE", "").strip()
    image = (
        Path(override) if override
        else cfg.ROOT / "prompt2render" / "assets" / "brand" / "watermark.png"
    )

    if not image.exists():
        sys.exit(
            f"[prompt2render] watermark image missing: {image} — run "
            "`python -m prompt2render.branding.render_assets`"
        )

    return image


def _feature_enabled(script: Script, meta_key: str, env_var: str) -> bool:
    """script.md front matter wins, then the P2R_* env var, default-on."""
    raw = script.meta.get(meta_key)

    if raw is not None:
        return str(raw).strip().lower() not in ("0", "off", "false", "no")

    return cfg.env_bool(env_var, True)


def _ensure_clip_compatible(reference_clip: Path, clip: Path, label: str) -> None:
    """``clip`` must share the rest of this build's exact encoder profile --
    the same invariant _preflight() already checks for ordinary clips --
    otherwise stream-copy concatenation silently produces a corrupt or
    unplayable video. Fails loud rather than let a future cfg.VOPTS change
    quietly break every subsequent build's outro splice.
    """
    ref = cfg.video_params(reference_clip)
    got = cfg.video_params(clip)

    if ref != got:
        keys = set(ref) | set(got)
        diff = {
            key: (ref.get(key), got.get(key))
            for key in sorted(keys)
            if ref.get(key) != got.get(key)
        }
        sys.exit(
            f"[prompt2render] bundled {label}.mp4's encoder profile no "
            f"longer matches this build's clips and cannot be "
            f"stream-copy concatenated:\n      {diff}\n      regenerate "
            "it via `python -m prompt2render.branding.render_assets`"
        )


def _prune_finish_stage(stage: Path,
                        minimum_bytes: int = 2048,
                        minimum_age_seconds: float = 120.0) -> int:
    """Delete debris from the flat finish-stage directory before re-staging.

    Every section is re-copied here on each attempt, so a file in this
    directory that is under-sized and not brand new is left over from an
    aborted run -- and it poisons the concat demuxer::

        moov atom not found
        Impossible to open '.../build/manim_finish/01.mp4'

    Measured on lesson 32: a 0-byte ``01.mp4`` sat beside seven valid finish
    clips, and the assembly failed identically on every retry until it was
    removed by hand. ``minimum_age_seconds`` keeps a copy that is *currently*
    being written by another process from being treated as debris.
    """

    import time

    removed = 0

    try:
        entries = list(stage.glob("*.mp4")) + list(stage.glob(".concat_*"))
    except OSError:
        return 0

    for entry in entries:
        try:
            if not entry.is_file():
                continue
            if entry.stat().st_size >= minimum_bytes:
                continue
            if time.time() - entry.stat().st_mtime < minimum_age_seconds:
                continue
            entry.unlink()
            removed += 1
        except OSError:
            continue

    return removed


def _stage_and_concat_video(parts: list[Path], dst: Path, cwd: Path) -> Path:
    """Stream-copy 2+ compatible clips together, in order.

    Stages flat copies into ``cwd`` first, matching the flat-staging
    convention _concat()'s callers already use elsewhere in this module
    (finish_manim()'s build/manim_finish/ staging is the same shape).
    """
    names = []

    for part in parts:
        staged = cwd / part.name
        shutil.copyfile(part, staged)
        names.append(staged.name)

    _concat(names, dst, cwd)
    return dst


def _concat_audio(parts: list[Path], dst: Path) -> Path:
    """Concatenate 2+ audio-bearing files (plain audio, or a video
    container -- ffmpeg pulls just its audio stream) into one AAC track,
    in order. A small, one-shot audio re-encode -- not a video re-encode --
    so it stays cheap regardless of how many parts or the programme's
    length.

    Every input is forced to the delivery channel count, sample rate and
    layout before the concat: the branded outro is stereo while the mastered
    programme was historically mono, and ``concat`` refuses (or silently
    resamples into nonsense) when its inputs disagree. Normalising here is
    what makes appending the outro safe regardless of which side changes.
    """
    inputs: list[str] = []

    for part in parts:
        inputs += ["-i", str(part)]

    n = len(parts)
    channels = max(1, int(cfg.DELIVERY_CHANNELS))

    def _source_channels(i: int) -> int:
        """Channel count of input *i*, or 0 when it cannot be determined.

        Best-effort by design. This function originally built its filtergraph
        with no media inspection at all, and callers (and tests) accordingly
        stub ``cfg.probe``; a probe that fails or returns nothing useful must
        therefore degrade to "resample only", never break the mux. The output
        width is enforced independently by ``-ac`` below, so the concat stays
        valid regardless -- only the *upmix* decision is skipped.
        """
        try:
            info = cfg.probe(parts[i])
        except Exception:
            return 0
        if not isinstance(info, dict):
            return 0
        streams = info.get("streams")
        if not isinstance(streams, list):
            return 0
        for stream in streams:
            if isinstance(stream, dict) and stream.get("codec_type") == "audio":
                try:
                    return int(stream.get("channels") or 0)
                except (TypeError, ValueError):
                    return 0
        return 0

    def pad(i: int) -> str:
        """Normalise input *i* to the delivery layout and sample rate.

        An input already at (or above) the delivery width is passed through
        untouched -- downmixing the stereo branded outro into a mono programme
        would be a silent quality regression. Inputs known to be narrower are
        upmixed with the EBU Tech 3344 -3 dB offset, matching
        ``voice._upmix_args``, so an appended outro is never 3 dB hot.
        """
        have = _source_channels(i)
        if channels == 1 and have > 1:
            return (f"[{i}:a]aformat=channel_layouts=mono,"
                    f"aresample={cfg.AUDIO_SR}[a{i}];")
        if have and have < channels:
            target = "stereo" if channels == 2 else f"{channels}c"
            return (f"[{i}:a]pan={target}|c0=c0,"
                    f"volume={voice._DUAL_MONO_OFFSET_DB}dB,"
                    f"aresample={cfg.AUDIO_SR}[a{i}];")
        return f"[{i}:a]aresample={cfg.AUDIO_SR}[a{i}];"

    pads = "".join(pad(i) for i in range(n))
    joins = "".join(f"[a{i}]" for i in range(n))

    cfg.run(
        [
            "ffmpeg", "-y", "-v", "error",
            *inputs,
            "-filter_complex", f"{pads}{joins}concat=n={n}:v=0:a=1[a]",
            "-map", "[a]",
            "-c:a", "aac", "-b:a", cfg.AAC_BITRATE, "-ar", str(cfg.AUDIO_SR),
            "-ac", str(channels),
            str(dst),
        ]
    )

    if not dst.exists() or dst.stat().st_size <= 2048:
        raise RuntimeError(
            f"audio concat produced an invalid file: {dst}"
        )

    return dst


def _write_branding_manifest(
    build: Path,
    outro_duration: float,
) -> None:
    """Record what branding was applied. ``outro_duration`` isn't consumed
    by any gate today (nothing downstream of an appended clip needs
    re-aligning) but is recorded anyway, for the same reason this manifest
    exists at all: a human or a future check can see exactly what a given
    build applied.
    """
    build.mkdir(parents=True, exist_ok=True)
    (build / "branding.json").write_text(
        json.dumps(
            {
                "outro_duration_s": outro_duration,
            }
        ),
        encoding="utf-8",
    )


@contextlib.contextmanager
def _staged_for_burn(subtitle: Path):
    """Yield a filter-safe path for a subtitle file.

    The subtitles/ass filters mangle apostrophes in quoted paths (same
    filtergraph quote-removal class as the old loudnorm stats bug: every
    inline encoding of ``.../Einstein's ...`` fails). When the path is
    hostile, burn from a temp copy; the deliverable ``out/captions.*``
    stays where it is.
    """
    if "'" not in str(subtitle):
        yield subtitle
        return
    import tempfile
    with tempfile.TemporaryDirectory(prefix="prompt2render-subs-") as td:
        staged = Path(td) / ("captions" + subtitle.suffix)
        shutil.copy2(subtitle, staged)
        yield staged


def _brand_with_burn(
    video: Path,
    watermark: Path | None,
    subtitle: Path | None,
    style: str,
    dst: Path,
) -> Path:
    """Build the burn-in vf (if any) and run the branding re-encode."""
    if subtitle is None:
        return _apply_branding(video, watermark, None, dst)
    normalized_style = style.lower().strip()
    if normalized_style not in {"srt", "ass"}:
        raise ValueError(
            f"unsupported caption style {style!r}; expected 'srt' or 'ass'"
        )
    with _staged_for_burn(subtitle) as staged:
        if normalized_style == "ass":
            subtitle_vf = f"ass={cfg.filter_path(staged)}"
        else:
            # Font, size, colours, outline and vertical position all come
            # from cfg.caption_style(), which validates every override
            # rather than interpolating it (a malformed colour or an
            # embedded quote would break the filtergraph at the last stage
            # of the build). The default reproduces the previous literal.
            subtitle_vf = (
                f"subtitles={cfg.filter_path(staged)}:"
                f"force_style='{cfg.caption_style()}'"
            )
        return _apply_branding(video, watermark, subtitle_vf, dst)


def _apply_branding(
    video: Path,
    watermark: Path | None,
    subtitle_vf: str | None,
    dst: Path,
) -> Path:
    """One combined re-encode applying the watermark overlay (if enabled)
    and the caption burn-in (if requested), instead of two separate full-
    video re-encodes. The watermark is composited first so captions stay
    on top and legible. Runs over the FULL video -- outro included, once
    it has already been spliced in -- so the watermark
    (when enabled) really does cover the whole runtime, not just the
    original programme content.

    Returns ``video`` unchanged (no re-encode) when neither is requested,
    preserving the original fast path.
    """
    inputs = ["-i", str(video)]
    parts: list[str] = []
    pad = "[0:v]"

    if watermark is not None:
        opacity = cfg.env_float("P2R_WATERMARK_OPACITY", 0.30)
        margin = cfg.env_int("P2R_WATERMARK_MARGIN", 32)
        inputs += ["-i", str(watermark)]
        parts.append(f"[1:v]colorchannelmixer=aa={opacity}[wm]")
        parts.append(
            f"{pad}[wm]overlay=W-w-{margin}:H-h-{margin}:format=auto[base]"
        )
        pad = "[base]"

    if subtitle_vf is not None:
        parts.append(f"{pad}{subtitle_vf}[v]")
        pad = "[v]"

    if not parts:
        return video

    cfg.run(
        [
            "ffmpeg", "-y", "-v", "error",
            *inputs,
            "-filter_complex", ";".join(parts),
            "-map", pad,
            *cfg.pick_vopts(),
            str(dst),
        ]
    )

    if not cfg.media_valid(dst):
        raise RuntimeError(
            f"branding pass produced an invalid video: {dst}"
        )

    return dst


def finish(
    proj: Path,
    script: Script,
    burn: bool = False,
    style: str = "srt",
) -> Path:
    """Retired: the still-image assembly tail.

    ``finish_manim`` is the live path (driven by the harness's
    ``renderer_manim_finish`` stage) and shares every building block below.
    This one consumed ``timeline.load()``'s per-still clip plan and
    ``encode.encode()``, both of which are deleted with the SceneKit renderer.
    """
    raise SystemExit(
        "[prompt2render] finish() is retired with the SceneKit renderer -- "
        "Manim assembles through finish_manim(), which the harness runs "
        "automatically. Use `prompt2render build <slug>`."
    )


def fallback_card(proj: Path, stem: str, title: str) -> Path | None:
    """A plain title card the exact length of section ``stem``'s narration.

    Stands in for a section whose scene never produced a usable clip, so the
    lesson still assembles (the master audio always carries every section --
    omitting a clip would desync everything after it). Encoded through
    ``visuals.normalise``, the same path every Manim clip takes, so the card
    stream-copy concatenates with them. Returns ``None`` when the section's
    length is unknown (no ``build/audio_map.json`` entry).
    """
    try:
        amap = json.loads((proj / "build" / "audio_map.json").read_text(encoding="utf-8"))
        seconds = float(amap["sections"][stem]["dur"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if seconds <= 0:
        return None

    from PIL import Image, ImageDraw, ImageFont

    from .visuals import normalise

    stage = proj / "build" / "fallback"
    stage.mkdir(parents=True, exist_ok=True)
    w, h = cfg.WIDTH, cfg.HEIGHT
    img = Image.new("RGB", (w, h), theme.bg_rgb())
    draw = ImageDraw.Draw(img)

    def font(size: int):
        for name in ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"):
            try:
                return ImageFont.truetype(name, size)
            except OSError:
                continue
        return ImageFont.load_default()

    big = font(h // 12)
    text = (title or f"Section {stem}").strip()
    # wrap to ~80% of the width
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if line and draw.textlength(trial, font=big) > w * 0.8:
            lines.append(line)
            line = word
        else:
            line = trial
    lines.append(line)
    lh = int(h / 12 * 1.25)
    y = h // 2 - lh * len(lines) // 2
    for ln in lines:
        draw.text(((w - draw.textlength(ln, font=big)) / 2, y), ln, font=big, fill=(255, 255, 255))
        y += lh
    draw.rectangle((w * 0.4, y + lh * 0.3, w * 0.6, y + lh * 0.3 + 6), fill=(77, 184, 255))
    png = stage / f"{stem}.png"
    img.save(png)

    raw = stage / f"{stem}_raw.mp4"
    cfg.run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", str(cfg.FPS), "-i", str(png),
             "-t", f"{seconds:.3f}", "-an", *cfg.pick_vopts(), str(raw)])
    dst = stage / f"{stem}.mp4"
    normalise(raw, dst, seconds)
    return dst


def finish_manim(
    proj: Path,
    script: Script,
    section_clips: dict[str, Path],
    burn: bool = False,
    style: str = "srt",
    overlay: str = "off",
) -> Path:
    """Build and return ``out/final.mp4`` from Manim's own per-section clips.

    Tier 2 Phase 8-9 (docs/ARCHITECTURE_AUDIT.md SS17, F12: "--manim disables
    the production tail... not shippable"). Unlike ``finish()``, this does
    not depend on ``timeline.load()``'s per-frame clip plan at all -- Manim
    already renders one complete video per section, so there is no per-frame
    Ken-Burns concatenation stage to run first (that stage, and the
    ``stills.manifest()`` it reads, is exactly the piece that made the
    production tail stills-only). Reuses the same renderer-agnostic building
    blocks ``finish()`` itself already uses for its own final assembly --
    ``_concat``, ``_check_master_audio``, ``captions.write_srt``,
    ``_chapters``, and ``_mux_final`` -- confirmed by reading them directly:
    none touch ``stills.*`` or the per-frame clip plan.

    Deliberately smaller in scope than ``finish()``: no thumbnail extraction
    (``_thumbnail`` needs the stills-specific per-frame ``rows``, which
    doesn't exist here) -- a known, non-blocking gap, not an oversight.
    """

    cfg.need(
        "ffmpeg",
        "ffprobe",
    )

    out = proj / "out"
    build = proj / "build"
    out.mkdir(
        parents=True,
        exist_ok=True,
    )

    for section in script.sections:
        clip = section_clips.get(section.stem)

        if clip is None or not clip.exists():
            sys.exit(
                f"[prompt2render] no rendered clip for section "
                f"{section.stem} -- run the Manim renderer first"
            )

    master = build / "master.m4a"
    _check_master_audio(
        proj,
        master,
    )

    # Change-aware assembly: when nothing feeding the final changed since
    # the last build, skip the concat/brand/mux entirely. Any doubt builds.
    if _manim_finish_current(proj, script, section_clips, burn=burn,
                             style=style, overlay=overlay):
        return out / "final.mp4"

    # Manim clips live under scattered per-section directories
    # (build/manim/videos/scene_<stem>/...); _concat's ffmpeg concat demuxer
    # needs every input in one directory, so stage flat copies first -- the
    # same "one flat directory of clips" shape build/clips/ already has for
    # the stills pipeline.
    stage = build / "manim_finish"
    stage.mkdir(
        parents=True,
        exist_ok=True,
    )

    _prune_finish_stage(stage)

    filenames: list[str] = []

    for section in script.sections:
        destination = stage / f"{section.stem}.mp4"
        shutil.copyfile(
            section_clips[section.stem],
            destination,
        )
        filenames.append(destination.name)

    video = build / "video.mp4"
    _concat(
        filenames,
        video,
        stage,
    )

    # Branded outro (optional) -- see finish()'s matching block for the
    # full rationale; identical shape, staged into `stage` (this
    # function's own flat-copy directory) instead of build/clips.
    outro_duration = 0.0
    video_parts = [video]
    audio_parts = [master]

    if _feature_enabled(script, "outro", "P2R_OUTRO_ENABLED"):
        outro_video, outro_duration = _outro_assets()
        _ensure_clip_compatible(video, outro_video, "outro")
        video_parts.append(outro_video)
        audio_parts.append(outro_video)

    if len(video_parts) > 1:
        video = _stage_and_concat_video(
            video_parts,
            build / "video_branded.mp4",
            stage,
        )

    audio_for_mux = master
    if len(audio_parts) > 1:
        audio_for_mux = _concat_audio(
            audio_parts,
            build / "master_branded.m4a",
        )

    # Optional music bed, mixed after the outro so the bed runs under the
    # whole programme. Front matter `music: off`, or P2R_MUSIC=0, skips it;
    # any problem returns the narration untouched (see music.apply_bed).
    if _feature_enabled(script, "music", "P2R_MUSIC"):
        audio_for_mux = music.apply_bed(
            audio_for_mux,
            proj,
            build / "master_music.m4a",
            seed=proj.name,
        )

    _write_branding_manifest(build, outro_duration)

    srt: Path | None = None

    if write_captions_enabled():

        srt = captions.write_srt(
            proj,
            script,
            out / "captions.srt",
        )

        if not srt.exists() or srt.stat().st_size == 0:
            cfg.warn(
                "caption file is empty; final video will contain an empty "
                "subtitle stream"
            )

    metadata = _chapters(
        proj,
        script,
        build / "chapters.txt",
        outro_duration=outro_duration,
    )

    watermark = (
        _watermark_asset()
        if _feature_enabled(script, "watermark", "P2R_WATERMARK_ENABLED")
        else None
    )

    subtitle = None
    if burn and srt is not None:
        subtitle = (
            captions.write_ass(proj, script, out / "captions.ass")
            if style.lower().strip() == "ass"
            else srt
        )
    elif burn:
        cfg.warn(
            "caption burn requested but captions are disabled; skipping burn "
            "(set P2R_WRITE_CAPTIONS=1 to burn a subtitle track)"
        )

    final_video = _brand_with_burn(
        video,
        watermark,
        subtitle,
        style,
        build / "video_final.mp4",
    )

    _mux_final(
        final_video,
        audio_for_mux,
        srt,
        metadata,
        out / "final.mp4",
        captions=mux_captions_enabled() and srt is not None,
    )

    final = out / "final.mp4"

    # Optional real-life inserts, declared in build/footage.json. Runs on the
    # muxed programme before the caption/branding overlay so those sit on top
    # of the footage, and before QC so every gate validates the composited
    # file. Never raises: a missing clip or encoder failure keeps the plain
    # programme (same contract as remotion_overlay).
    try:
        from . import footage as footage_layer

        final = footage_layer.apply(proj, Path(final))
    except Exception as exc:  # noqa: BLE001
        cfg.warn(f"[footage] skipped: {exc!r}")

    # Optional post-finish Remotion overlay (animated captions + emoji +
    # branding). Runs on the muxed programme, before downstream QC, so every
    # final gate validates the composited file. It is a no-op unless
    # explicitly enabled, and never raises -- a Node/render failure returns
    # the un-overlayed programme rather than blocking delivery.
    try:
        from . import remotion_overlay
        final = remotion_overlay.apply_overlay(
            proj, Path(final), mode=remotion_overlay.resolve_mode(overlay)
        )
    except Exception as exc:  # noqa: BLE001
        cfg.warn(f"[overlay] skipped: {exc!r}")

    total = cfg.duration(
        final
    )

    cfg.say(
        f"final (manim): {final}  "
        f"({total / 60:.2f} min)"
    )

    _write_manim_finish_fingerprint(proj, script, section_clips,
                                    burn=burn, style=style, overlay=overlay)

    return final


def _stamp_file(path) -> list | None:
    """[size, mtime_ns] for change detection, or None when unreadable."""
    try:
        stat = Path(path).stat()
        if stat.st_size <= 0:
            return None
        return [stat.st_size, stat.st_mtime_ns]
    except OSError:
        return None


def _clips_dir_stamp(proj: Path) -> dict | None:
    """``{name: [size, mtime_ns]}`` for every encoded clip, or None.

    The whole ``build/clips`` directory is fingerprinted rather than only
    the clips the current plan references: ``encode`` writes into it and a
    plan edit that drops a row must still invalidate the assembled
    programme (the dropped clip is gone from the timeline, so its absence
    has to be visible). Directory sizes here are ~120-160 short clips, so
    this is a cheap stat sweep.
    """
    directory = proj / "build" / "clips"
    try:
        entries = sorted(
            (p for p in directory.iterdir() if p.is_file()),
            key=lambda p: p.name,
        )
    except OSError:
        return None
    if not entries:
        return None
    stamps: dict[str, list] = {}
    for entry in entries:
        stamp = _stamp_file(entry)
        if stamp is None:
            return None
        stamps[entry.name] = stamp
    return stamps


def _music_stamp(proj: Path):
    """Stamp of the bed track this project would use, or ``None``.

    Included in both finish fingerprints so swapping (or removing) a bed
    re-assembles the programme instead of silently keeping the old mix.
    """
    if not music.enabled():
        return None
    try:
        track = music.pick_track(proj, seed=proj.name)
    except (Exception, SystemExit):
        return None
    return _stamp_file(track) if track else None


def _stills_finish_fingerprint(proj: Path, script, rows: list, burn: bool,
                               style: str) -> dict | None:
    """Fingerprint of everything ``finish`` bakes into ``out/final.mp4``.

    Mirrors ``_manim_finish_fingerprint`` for the stills path. Anything
    unreadable means "unknown" (``None``) so the caller rebuilds rather
    than trusting a partial fingerprint. Never raises.

    ``finish()`` had no such guard even though ``finish_manim()`` did, so
    the commonest production action -- re-running a build after editing
    one scene -- paid for the full cascade every time: ~20 section
    concats, the programme concat, the branded concat, the branding
    re-encode, the mux with ``+faststart`` (which rewrites the whole
    multi-hundred-megabyte output) and the thumbnail.
    """
    try:
        build = proj / "build"
        fp: dict = {
            "kind": "stills",
            "burn": bool(burn),
            "style": str(style).lower().strip(),
            "captions": mux_captions_enabled(),
            "vertical": bool(want_vertical(proj)),
            "plan": _stamp_file(build / "plan.json"),
            "master": _stamp_file(build / "master.m4a"),
            "audio_map": _stamp_file(build / "audio_map.json"),
            "script": _stamp_file(proj / "script.md"),
            "clips": _clips_dir_stamp(proj),
            "music": _music_stamp(proj),
            "music_gain": music.volume() if music.enabled() else None,
            # Branding is env-driven (the manim fingerprint has the same
            # blind spot); include the knobs that change the picture so a
            # watermark tweak is not silently ignored.
            "watermark_opacity": cfg.env_float("P2R_WATERMARK_OPACITY", 0.30),
            "watermark_margin": cfg.env_int("P2R_WATERMARK_MARGIN", 32),
        }

        for switch, env in (("outro", "P2R_OUTRO_ENABLED"),
                            ("watermark", "P2R_WATERMARK_ENABLED")):
            try:
                enabled = _feature_enabled(script, switch, env)
            except (Exception, SystemExit):
                enabled = None
            fp[switch] = enabled
            if enabled:
                try:
                    asset = (_outro_assets()[0] if switch == "outro"
                             else _watermark_asset())
                    fp[f"{switch}_asset"] = _stamp_file(asset)
                except (Exception, SystemExit):
                    fp[f"{switch}_asset"] = None

        if not rows:
            return None
        for key in ("plan", "master", "clips"):
            if fp[key] is None:
                return None
        for switch in ("outro", "watermark"):
            if fp[switch] and fp.get(f"{switch}_asset") is None:
                return None
        return fp
    except (Exception, SystemExit):
        return None


def _finish_fingerprint_path(proj: Path) -> Path:
    return proj / "build" / "finish" / ".fingerprint.json"


def _stills_finish_current(proj: Path, script, rows: list, burn: bool,
                           style: str) -> bool:
    """True when ``out/final.mp4`` already matches current inputs.

    Never raises, never writes. Any missing/stale/unreadable input means
    "rebuild".
    """
    try:
        out = proj / "out"
        required_outputs = [out / "final.mp4"]
        if write_captions_enabled():
            required_outputs.append(out / "captions.srt")
        for required in required_outputs:
            if _stamp_file(required) is None:
                return False

        want = _stills_finish_fingerprint(proj, script, rows, burn, style)
        if want is None:
            return False

        stored = json.loads(
            _finish_fingerprint_path(proj).read_text(encoding="utf-8")
        )
        if stored == want:
            cfg.say(
                "finish: out/final.mp4 is current for this plan, master "
                "and clip set — skipping re-assembly"
            )
            return True
        return False
    except (Exception, SystemExit):
        return False


def _write_stills_finish_fingerprint(proj: Path, script, rows: list,
                                     burn: bool, style: str) -> None:
    """Persist today's fingerprint. Never raises, never blocks delivery."""
    try:
        fp = _stills_finish_fingerprint(proj, script, rows, burn, style)
        if fp is None:
            return
        dst = _finish_fingerprint_path(proj)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(json.dumps(fp, indent=2, sort_keys=True),
                       encoding="utf-8")
    except (Exception, SystemExit):
        pass


def _footage_stamp(proj: Path) -> dict | None:
    """Spec and clip stamps for ``build/footage.json``.

    Included in the finish fingerprint so editing an insert, swapping a clip
    file or adding footage to an already-finished lesson re-assembles the
    programme instead of returning the stale cached final. ``None`` means
    "no footage layer", which is distinct from a manifest that exists but
    cannot be parsed (that still invalidates, via its own file stamp).
    """
    try:
        spec_p = proj / "build" / "footage.json"

        if not spec_p.is_file():
            return None

        spec = json.loads(spec_p.read_text(encoding="utf-8"))
        clips: list = []

        for row in (spec.get("clips") or []) if isinstance(spec, dict) else []:
            if not isinstance(row, dict):
                continue
            name = str(row.get("file") or "").strip()
            if not name:
                continue
            path = Path(name)
            path = path if path.is_absolute() else proj / path
            clips.append(_stamp_file(path))

        return {"spec": _stamp_file(spec_p), "clips": clips}
    except (Exception, SystemExit):
        try:
            return {"spec": _stamp_file(proj / "build" / "footage.json"),
                    "clips": None}
        except Exception:
            return None


def _manim_finish_fingerprint(proj: Path, script, section_clips: dict,
                              burn: bool = False,
                              style: str = "srt",
                              overlay: str = "off") -> dict | None:
    """Fingerprint of everything ``finish_manim`` bakes in, or None.

    Any unreadable input means "unknown" (None) so the caller builds
    rather than trusting a partial fingerprint. Never raises.
    """
    try:
        build = proj / "build"
        fp: dict = {
            "burn": bool(burn),
            "style": str(style).lower().strip(),
            "overlay": str(overlay).lower().strip(),
            "write_captions": write_captions_enabled(),
            "captions": mux_captions_enabled(),
            "sections": {},
            "master": _stamp_file(build / "master.m4a"),
            "audio_map": _stamp_file(build / "audio_map.json"),
            "script": _stamp_file(proj / "script.md"),
            "music": _music_stamp(proj),
            "footage": _footage_stamp(proj),
        }
        for section in script.sections:
            clip = section_clips.get(section.stem)
            fp["sections"][section.stem] = (
                _stamp_file(clip) if clip else None)
        for switch, env in (("outro", "P2R_OUTRO_ENABLED"),
                            ("watermark", "P2R_WATERMARK_ENABLED")):
            try:
                enabled = _feature_enabled(script, switch, env)
            except (Exception, SystemExit):
                enabled = None
            fp[switch] = enabled
            if enabled:
                try:
                    asset = (_outro_assets()[0] if switch == "outro"
                             else _watermark_asset())
                    fp[f"{switch}_asset"] = _stamp_file(asset)
                except (Exception, SystemExit):
                    fp[f"{switch}_asset"] = None
        if fp["master"] is None:
            return None
        if any(v is None for v in fp["sections"].values()):
            return None
        return fp
    except (Exception, SystemExit):
        return None


def _manim_finish_current(proj: Path, script, section_clips: dict,
                          burn: bool = False, style: str = "srt",
                          overlay: str = "off") -> bool:
    """True when ``out/final.mp4`` already matches current inputs.

    Compares a stored fingerprint (written after every successful
    ``finish_manim``) against today's inputs. Anything missing, stale, or
    unreadable means "rebuild". Never raises; never writes.
    """
    try:
        final = proj / "out" / "final.mp4"
        if _stamp_file(final) is None:
            return False
        want = _manim_finish_fingerprint(proj, script, section_clips,
                                         burn=burn, style=style, overlay=overlay)
        if want is None:
            return False
        stored_p = proj / "build" / "manim_finish" / ".fingerprint.json"
        stored = json.loads(stored_p.read_text(encoding="utf-8"))
        if stored == want:
            cfg.say(f"finish (manim): {final.name} current, skipping "
                    f"re-assembly")
            return True
        return False
    except (Exception, SystemExit):
        return False


def _write_manim_finish_fingerprint(proj: Path, script, section_clips: dict,
                                    burn: bool = False,
                                    style: str = "srt",
                                    overlay: str = "off") -> None:
    """Persist today's fingerprint. Never raises, never blocks delivery."""
    try:
        fp = _manim_finish_fingerprint(proj, script, section_clips,
                                       burn=burn, style=style, overlay=overlay)
        if fp is None:
            return
        dst = proj / "build" / "manim_finish" / ".fingerprint.json"
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(json.dumps(fp, indent=2), encoding="utf-8")
    except (Exception, SystemExit):
        pass


def want_vertical(proj: Path) -> bool:
    """Whether this project wants the 9:16 shorts export.

    True when script.md front matter says ``format: shorts`` (stamped by
    ``new --shorts``). Read fresh from disk so pipeline callers never
    depend on a possibly stale in-memory Script.
    """
    try:
        from .project import parse_script

        script = parse_script(proj / "script.md")
        return (
            str((script.meta or {}).get("format", "")).strip().lower()
            == "shorts"
        )
    # parse_script reports problems as SystemExit, not Exception.
    except (Exception, SystemExit):  # noqa: BLE001 -- no script, no vertical
        return False


def _vertical_filter(subtitle_path: str) -> str:
    """Full-frame 9:16 filter: content-cropped fit + burned subtitles.

    Delegates to :mod:`prompt2render.vertical`, which crops the landscape frame
    to its real ink bounding box instead of scaling the whole thing (including
    its empty margins) and parks it on a blurred, stretched copy of itself.

    The blurred backdrop was the visible defect: a full-height blurred copy of
    the frame is a *second, blurry version of the same diagram* behind the sharp
    one, and on a phone that reads as a rendering fault. The replacement uses a
    solid palette fill and sizes the burned captions for a 1080-wide frame
    rather than reusing the landscape values.
    """
    from . import vertical as _vertical

    return _vertical.vertical_filter(
        # No still to measure here: this path re-encodes the finished video, so
        # the honest fallback is the whole-frame fit. The caption geometry
        # improvement still applies.
        None,
        subtitle_path,
    )


def export_vertical(proj: Path) -> Path:
    """Export ``out/final_9x16.mp4``: the full final video reframed to 9:16.

    Reads ``out/final.mp4`` + ``out/captions.srt`` (both written by
    finish/finish_manim) and re-encodes once with burned captions and a
    blurred-background fit. Returns the vertical path. Raises SystemExit
    with a useful message when the inputs are missing -- callers that
    want advisory behavior wrap this in try/except.
    """
    proj = Path(proj)
    out = proj / "out"
    final = out / "final.mp4"
    srt = out / "captions.srt"

    if not final.exists() or final.stat().st_size < 1024:
        raise SystemExit(
            f"[prompt2render] no usable out/final.mp4 in {out} -- "
            "run the build first"
        )
    if not srt.exists() or srt.stat().st_size == 0:
        raise SystemExit(
            f"[prompt2render] no usable out/captions.srt in {out} -- "
            "run the build first"
        )

    dst = out / "final_9x16.mp4"
    total = cfg.duration(final)
    cfg.run([
        "ffmpeg", "-y", "-v", "error",
        "-i", str(final),
        "-filter_complex", _vertical_filter(cfg.filter_path(srt)),
        "-map", "[v]", "-map", "0:a:0?", "-map_metadata", "-1",
        # Use the programme's own encoder choice. This hardcoded
        # libx264/veryfast/crf20/-r 30 pair re-encoded the entire
        # 9-minute programme on the CPU even when NVENC was selected for
        # the master, and its literal "-r 30" ignored cfg.FPS (so a 24 or
        # 60 fps programme silently drifted to 30).
        *cfg.pick_vopts(),
        "-c:a", "aac", "-b:a", "160k",
        "-movflags", "+faststart", str(dst),
    ])
    cfg.say(f"vertical: {dst.name} ({total:.1f}s, 1080x1920)")
    return dst


__all__ = [
    "finish",
    "finish_manim",
    "export_vertical",
    "want_vertical",
]