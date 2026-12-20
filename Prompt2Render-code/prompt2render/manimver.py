"""Single source of truth for which Manim release this build targets.

``P2R_MANIM_VERSION`` declares the target; it does not silence a mismatch.
Setting it re-targets the generator prompts, the static verifier's messages,
and the render guard all at once -- this is how the Manim 0.19.0 Code2Video
comparison (docs/MANIM_EXPERIMENT_PROTOCOL.md) stays reproducible after the
project default moved to 0.22.0.

This module is also the small compatibility adapter: rather than scattering
``if version >= ...`` checks through the renderer, callers ask for a named
capability (``supports_video_encoder()``, ``cache_clear_argv()``, ...). Every
capability is derived from :func:`target_version`, so an intentional
``P2R_MANIM_VERSION=0.19.0`` run keeps emitting only flags that release
understands.

Manim Community 0.22.0 is the default target. Its breaking changes relative to
0.21.0 that this project cares about (see the 0.22.0 changelog):

* output selection is unified under ``--format`` (``auto|none|png|
  png-sequence|gif|mp4|webm|mov``); ``--write_to_movie``, ``-g/--save_pngs``,
  ``-i/--save_as_gif`` and ``--force_window`` are gone;
* video encoding is configurable via ``--video-codec``, ``--pixel-format`` and
  repeatable ``--encoder-option KEY=VALUE`` (``[video_encoder]`` in config);
* ``manim cache clear`` replaces ``--flush_cache``;
* the ``[ffmpeg]`` config section is now ``[media]`` and
  ``config.ffmpeg_loglevel`` is ``config.media_loglevel``;
* ``--custom_folders``/``config.custom_folders`` were removed;
* section videos now include the section name, so filenames must be read from
  the section JSON rather than constructed.

Prompt2Render does not use a ``manim.cfg`` (all settings are passed on the
command line), so the config-file migrations do not apply here; the render
adapter in :mod:`prompt2render.visuals` passes flags explicitly.
"""

from __future__ import annotations

import os
import re

SUPPORTED_VERSION = "0.22.0"

#: The release that first understands the unified ``--format`` selector.
_FORMAT_VERSION = (0, 22, 0)
#: The release that first understands ``--video-codec``/``--encoder-option``.
_VIDEO_ENCODER_VERSION = (0, 22, 0)
#: The release that first understands ``-l``/``--live-preview``.
_LIVE_PREVIEW_VERSION = (0, 22, 0)
#: The release that first ships ``manim cache clear``.
_CACHE_CLEAR_VERSION = (0, 22, 0)


def target_version() -> str:
    """Return the Manim version this build declares itself to target."""

    return os.environ.get("P2R_MANIM_VERSION", "").strip() or SUPPORTED_VERSION


def installed_version() -> str | None:
    """Return the installed Manim's ``__version__``, or None if absent."""

    try:
        import manim
    except ImportError:
        return None

    return getattr(manim, "__version__", None)


def status() -> tuple[str, str | None, bool]:
    """Return ``(target, installed, matches)``.

    ``matches`` is True only when Manim is installed and its version equals
    the declared target exactly.
    """

    target = target_version()
    installed = installed_version()
    return target, installed, installed == target


# ---------------------------------------------------------------------------
# Version parsing + capability adapter
# ---------------------------------------------------------------------------


def version_tuple(version: str | None) -> tuple[int, int, int]:
    """Parse ``"0.22.0"``/``"v0.22"`` into ``(0, 22, 0)``; missing parts are 0.

    Unparseable input yields ``(0, 0, 0)`` so every ``at_least`` check is
    False rather than raising -- the adapter must never be the thing that
    crashes a build.
    """

    if not version:
        return (0, 0, 0)
    parts = re.findall(r"\d+", str(version))
    nums = [int(p) for p in parts[:3]]
    while len(nums) < 3:
        nums.append(0)
    return (nums[0], nums[1], nums[2])


def target_at_least(major: int, minor: int, patch: int = 0) -> bool:
    """Whether the *target* release is >= the given version.

    Derived from :func:`target_version` (not the installed release): the render
    guard already enforces target == installed, and a deliberate
    ``P2R_MANIM_VERSION`` override must suppress newer-only flags.
    """

    return version_tuple(target_version()) >= (major, minor, patch)


def supports_output_format() -> bool:
    """Whether ``--format`` is the single output selector (0.22+)."""

    return target_at_least(*_FORMAT_VERSION)


def supports_video_encoder() -> bool:
    """Whether ``--video-codec``/``--pixel-format``/``--encoder-option`` exist."""

    return target_at_least(*_VIDEO_ENCODER_VERSION)


def supports_live_preview() -> bool:
    """Whether ``-l``/``--live-preview`` exists (0.22+; older: ``--force_window``)."""

    return target_at_least(*_LIVE_PREVIEW_VERSION)


def supports_png_sequence() -> bool:
    """Whether ``--format png-sequence`` exists (0.22+)."""

    return target_at_least(*_FORMAT_VERSION)


# ---------------------------------------------------------------------------
# Encoder configuration (0.22+)
# ---------------------------------------------------------------------------

#: Conservative defaults: emit nothing, so Manim's own ``auto`` codec/pixel
#: format is used and the existing output pipeline is unchanged.
DEFAULT_VIDEO_CODEC = ""
DEFAULT_PIXEL_FORMAT = ""


def video_codec() -> str:
    """``P2R_MANIM_VIDEO_CODEC`` (e.g. ``libx264``), or ``""`` for Manim's auto."""

    return (os.environ.get("P2R_MANIM_VIDEO_CODEC", "") or "").strip()


def pixel_format() -> str:
    """``P2R_MANIM_PIXEL_FORMAT`` (e.g. ``yuv420p``), or ``""`` for auto."""

    return (os.environ.get("P2R_MANIM_PIXEL_FORMAT", "") or "").strip()


def encoder_options() -> list[tuple[str, str]]:
    """Parse ``P2R_MANIM_ENCODER_OPTIONS`` into ordered ``KEY=VALUE`` pairs.

    Accepts comma- or whitespace-separated pairs, e.g.
    ``"crf=18,preset=slow"`` or ``"crf=18 preset=slow"``. Malformed entries
    (no ``=``) are skipped rather than failing the render. Repeatable:
    ``--encoder-option`` is emitted once per pair.
    """

    raw = (os.environ.get("P2R_MANIM_ENCODER_OPTIONS", "") or "").strip()
    if not raw:
        return []
    pairs: list[tuple[str, str]] = []
    for chunk in re.split(r"[,\s]+", raw):
        if not chunk:
            continue
        key, sep, value = chunk.partition("=")
        key, value = key.strip(), value.strip()
        if sep and key and value:
            pairs.append((key, value))
    return pairs


def encoder_args() -> list[str]:
    """The extra Manim argv for the configured encoder, or ``[]``.

    Returns ``[]`` on any target older than 0.22.0 (the flags do not exist
    there), and only emits options that were actually set, so the default
    command line is byte-for-byte what it was before this adapter existed.
    """

    if not supports_video_encoder():
        return []

    args: list[str] = []
    codec = video_codec()
    if codec:
        args += ["--video-codec", codec]
    pix = pixel_format()
    if pix:
        args += ["--pixel-format", pix]
    for key, value in encoder_options():
        args += ["--encoder-option", f"{key}={value}"]
    return args


def encoder_fingerprint() -> str:
    """Stable string for cache keys: codec + pixel format + encoder options."""

    parts = [p for p in (video_codec(), pixel_format()) if p]
    parts += [f"{k}={v}" for k, v in encoder_options()]
    return "|".join(parts)


def render_env_stamp() -> dict:
    """The render toolchain identity a cached clip was produced with.

    Written next to each project's Manim build after a successful render and
    compared before reusing a cached ``sections/<stem>.mp4``: a targeted-Manim
    or encoder-settings change makes the stamp differ, so the clip is
    re-rendered rather than reused from a different toolchain.
    """

    return {
        "manim": target_version(),
        "encoder": encoder_fingerprint(),
    }


def perf_args() -> list[str]:
    """Encoder-throughput argv (0.22+), or ``[]``.

    ``--max-inflight-encoders`` (overlap encoding with rendering) and
    ``--encoder-queue-size`` (bound the frame-buffer memory). These affect
    wall-clock and peak memory only, never the output bytes, so they are
    deliberately *not* part of :func:`encoder_fingerprint`.
    """

    if not supports_video_encoder():
        return []

    args: list[str] = []
    inflight = (os.environ.get("P2R_MANIM_INFLIGHT_ENCODERS", "") or "").strip()
    if inflight.isdigit() and int(inflight) >= 1:
        args += ["--max-inflight-encoders", inflight]
    queue = (os.environ.get("P2R_MANIM_ENCODER_QUEUE", "") or "").strip()
    if queue.isdigit() and int(queue) >= 1:
        args += ["--encoder-queue-size", queue]
    return args


# ---------------------------------------------------------------------------
# Cache maintenance
# ---------------------------------------------------------------------------


def cache_clear_argv(*, src: str | None = None, scene: str | None = None) -> list[str]:
    """Argv (minus the ``manim`` prefix) that clears Manim's segment cache.

    ``manim cache clear [FILE] [SCENE]`` on 0.22+; the pre-0.22 equivalent was
    the ``--flush_cache`` render flag. Callers append this to
    :func:`prompt2render.cfg.manim_cmd`.
    """

    if supports_output_format():
        argv = ["cache", "clear"]
        if src:
            argv.append(src)
        if scene:
            argv.append(scene)
        return argv
    argv = ["--flush_cache"]
    if src:
        argv += [src]
    if scene:
        argv += [scene]
    return argv


# ---------------------------------------------------------------------------
# Diagnostics
# ---------------------------------------------------------------------------


def describe() -> dict:
    """Machine-readable version + capability report for diagnostics/doctor."""

    target, installed, matches = status()
    return {
        "target": target,
        "installed": installed,
        "matches": matches,
        "output_format": supports_output_format(),
        "video_encoder": supports_video_encoder(),
        "live_preview": supports_live_preview(),
        "png_sequence": supports_png_sequence(),
        "video_codec": video_codec(),
        "pixel_format": pixel_format(),
        "encoder_options": [f"{k}={v}" for k, v in encoder_options()],
    }


__all__ = [
    "SUPPORTED_VERSION",
    "cache_clear_argv",
    "describe",
    "encoder_args",
    "encoder_fingerprint",
    "encoder_options",
    "installed_version",
    "perf_args",
    "pixel_format",
    "render_env_stamp",
    "status",
    "supports_live_preview",
    "supports_output_format",
    "supports_png_sequence",
    "supports_video_encoder",
    "target_at_least",
    "target_version",
    "version_tuple",
    "video_codec",
]
