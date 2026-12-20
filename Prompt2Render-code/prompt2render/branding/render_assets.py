"""One-time driver that (re)builds the bundled channel-branding assets.

Run manually, never from the per-video hot path::

    python -m prompt2render.branding.render_assets

Produces:
  - prompt2render/assets/brand/outro.mp4       (~5.8s, 1920x1080, solar
                                                 system + brain motif, with
                                                 a synthesized chime at its
                                                 "AHA!" moment)
  - prompt2render/assets/brand/watermark.png   (160x160, transparent)

Both are checked into the repo as binary assets. finish.py only ever
reads these files (or their P2R_OUTRO_CLIP / P2R_WATERMARK_IMAGE
overrides) -- it never invokes Manim or ffmpeg's audio synthesis itself.

Re-run this whenever the scene files change, or whenever cfg.VOPTS changes
(finish.py's _ensure_clip_compatible() will refuse a stale bundled clip
rather than silently corrupting a stream-copy concat).
"""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from .. import cfg

_HERE = Path(__file__).resolve().parent
_ASSETS = cfg.ROOT / "prompt2render" / "assets" / "brand"

_OUTRO_SCENE_FILE = _HERE / "scene_outro.py"
_OUTRO_SCENE_CLASS = "ChannelOutro"

_WATERMARK_SCENE_FILE = _HERE / "scene_watermark.py"
_WATERMARK_SCENE_CLASS = "ConceptsThatClickLogo"

#: Target instant (seconds) for the outro's own "AHA!" beat: end of beat 1
#: (1.0s) + the first two beat-2 sub-plays (1.0s + 0.35s) -- see
#: scene_outro.py's construct() timeline comments.
OUTRO_CLICK_MOMENT_S = 2.35

WATERMARK_SIZE_PX = 160


def _run_manim(cmd: list[str]) -> None:
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=300,
        env=cfg.tex_enriched_env(),
    )
    if proc.returncode != 0:
        diagnostics = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"manim render failed: {diagnostics}")


def _render_scene_silent(scene_file: Path, scene_class: str, media_dir: Path) -> Path:
    cfg.say(f"branding: rendering {scene_class} (silent) ...")
    _run_manim(
        [
            *cfg.manim_cmd(), "-qh", "--format", "mp4",
            "--fps", str(cfg.FPS),
            "-r", f"{cfg.WIDTH},{cfg.HEIGHT}",
            "--renderer", cfg.manim_renderer(),
            "--media_dir", str(media_dir),
            str(scene_file), scene_class,
        ]
    )

    found = sorted(
        media_dir.rglob(f"{scene_class}.mp4"),
        key=lambda p: p.stat().st_mtime_ns,
    )
    if not found:
        raise RuntimeError(f"manim produced no {scene_class}.mp4 under {media_dir}")
    return found[-1]


def _reencode_to_vopts(raw: Path, dst: Path) -> Path:
    """Re-encode through cfg.pick_vopts() so the bundled clip shares the
    exact encoder profile every other pipeline clip is produced with --
    required for finish.py to stream-copy it via _concat(). (cfg.VOPTS is
    the CPU vector only; on NVENC machines the pipeline emits Main
    profile while VOPTS emits High, which _ensure_clip_compatible
    correctly refuses.) ``setsar=1`` matches the
    convention prompt2render/visuals.py's own clip encode already uses --
    without it, cfg.video_params()'s sample_aspect_ratio field can come out
    unset here even when the real pipeline's own clips always carry an
    explicit 1:1, which _ensure_clip_compatible() then (correctly) refuses
    to concatenate.
    """
    cfg.run([
        "ffmpeg", "-y", "-v", "error",
        "-i", str(raw),
        "-an",
        "-vf", "setsar=1",
        *cfg.pick_vopts(),
        str(dst),
    ])
    return dst


def _generate_chime(dst: Path) -> Path:
    """Two-partial bell (C6 + E6, a bright major third) with an exponential
    decay each, mixed -- the channel's one recurring audio "brand sound".
    Undelayed and untrimmed; callers place and pad it themselves."""
    cfg.run([
        "ffmpeg", "-y", "-v", "error",
        "-f", "lavfi", "-i", "sine=frequency=1046.5:duration=0.55",
        "-f", "lavfi", "-i", "sine=frequency=1568.0:duration=0.45",
        "-filter_complex",
        (
            "[0:a]afade=t=out:st=0:d=0.55:curve=exp[c1];"
            "[1:a]afade=t=out:st=0:d=0.45:curve=exp[c2];"
            "[c1][c2]amix=inputs=2:duration=longest[chime]"
        ),
        "-map", "[chime]",
        str(dst),
    ])
    return dst


def _synthesize_outro_audio(dst: Path, work: Path, target_duration: float) -> Path:
    """The outro's own soundtrack: silence, with the channel's chime "brand
    sound" landing at its own AHA! beat. No external SFX/music asset exists
    or should be sourced here -- built entirely from ffmpeg's own lavfi
    audio generators."""
    cfg.say("branding: synthesizing outro audio ...")

    chime = work / "outro_chime.wav"
    _generate_chime(chime)

    delay_ms = round(OUTRO_CLICK_MOMENT_S * 1000)
    trim = f"{target_duration:.6f}"
    cfg.run([
        "ffmpeg", "-y", "-v", "error",
        "-i", str(chime),
        "-af",
        (
            f"adelay={delay_ms}|{delay_ms},"
            f"apad,loudnorm=I={cfg.LUFS}:TP={cfg.TRUE_PEAK}:LRA={cfg.LRA},"
            # loudnorm's single-pass mode can shift output duration by tens
            # to hundreds of ms (documented ffmpeg behavior, needs
            # lookahead buffering) -- trimming AFTER it, as the very last
            # stage, guarantees the published asset is exactly `trim`
            # seconds regardless of that drift.
            f"atrim=0:{trim}"
        ),
        "-ar", str(cfg.AUDIO_SR), "-ac", "2",
        "-c:a", "aac", "-b:a", cfg.AAC_BITRATE,
        str(dst),
    ])
    return dst


def _mux_and_publish(video: Path, audio: Path, work: Path, final_dst: Path, label: str) -> None:
    """Mux video+audio, verify frame-exact a/v match, then publish over the
    bundled asset."""
    muxed = work / f"{label}_muxed.mp4"
    cfg.run([
        "ffmpeg", "-y", "-v", "error",
        "-i", str(video), "-i", str(audio),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "copy", "-c:a", "copy",
        str(muxed),
    ])

    # Verify frame-exact a/v match before publishing -- this is exactly the
    # invariant finish.py's a/v-sync gate depends on downstream.
    info = cfg.probe(muxed)
    v_stream = next(s for s in info["streams"] if s["codec_type"] == "video")
    a_stream = next(s for s in info["streams"] if s["codec_type"] == "audio")
    v_len = float(v_stream.get("duration") or cfg.duration(muxed))
    a_len = float(a_stream.get("duration") or cfg.duration(muxed))
    if abs(v_len - a_len) > 1 / cfg.FPS:
        raise RuntimeError(
            f"{label} a/v mismatch after mux: video {v_len:.3f}s vs "
            f"audio {a_len:.3f}s -- refusing to publish"
        )

    try:
        muxed.replace(final_dst)
    except OSError:
        # Cross-drive publish (%TEMP% vs repo): fall back to copy.
        import shutil as _shutil
        _shutil.copyfile(muxed, final_dst)
        muxed.unlink(missing_ok=True)
    cfg.say(f"branding: wrote {final_dst} ({v_len:.3f}s)")


def _render_watermark_png(work: Path) -> Path:
    media_dir = work / "media_watermark"
    cfg.say(f"branding: rendering {_WATERMARK_SCENE_CLASS} (transparent PNG) ...")
    _run_manim(
        [
            *cfg.manim_cmd(), "-s", "-t", "--format", "png",
            "--renderer", cfg.manim_renderer(),
            "--media_dir", str(media_dir),
            str(_WATERMARK_SCENE_FILE), _WATERMARK_SCENE_CLASS,
        ]
    )

    # manim -s names its output "<Scene>_ManimCE_v<version>.png", not the
    # bare class name (unlike the mp4 render path above) -- match loosely.
    found = sorted(
        media_dir.rglob(f"{_WATERMARK_SCENE_CLASS}*.png"),
        key=lambda p: p.stat().st_mtime_ns,
    )
    if not found:
        raise RuntimeError(f"manim produced no {_WATERMARK_SCENE_CLASS}*.png under {media_dir}")
    return found[-1]


def _downsample_watermark(raw: Path, dst: Path) -> Path:
    cfg.run([
        "ffmpeg", "-y", "-v", "error",
        "-i", str(raw),
        "-vf", f"scale={WATERMARK_SIZE_PX}:{WATERMARK_SIZE_PX}",
        str(dst),
    ])
    return dst


def main() -> None:
    cfg.need("ffmpeg", "ffprobe")
    if cfg.manim_cmd() == ["manim"]:
        cfg.need("manim")
    _ASSETS.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="p2r-branding-") as td:
        work = Path(td)

        # --- Outro clip ----------------------------------------------------
        raw_outro = _render_scene_silent(_OUTRO_SCENE_FILE, _OUTRO_SCENE_CLASS, work / "media_outro")
        outro_video = _reencode_to_vopts(raw_outro, work / "outro_video.mp4")
        outro_frames = cfg.frame_count(outro_video)
        outro_duration = outro_frames / cfg.FPS
        cfg.say(f"branding: outro video is {outro_frames} frames ({outro_duration:.3f}s @ {cfg.FPS}fps)")

        outro_audio = _synthesize_outro_audio(work / "outro_audio.m4a", work, outro_duration)
        _mux_and_publish(outro_video, outro_audio, work, _ASSETS / "outro.mp4", "outro")

        # --- Watermark -------------------------------------------------------
        raw_png = _render_watermark_png(work)
        watermark_final = _ASSETS / "watermark.png"
        _downsample_watermark(raw_png, work / "watermark.png")
        try:
            (work / "watermark.png").replace(watermark_final)
        except OSError:
            import shutil as _shutil
            _shutil.copyfile(work / "watermark.png", watermark_final)
        cfg.say(f"branding: wrote {watermark_final}")


if __name__ == "__main__":
    main()
