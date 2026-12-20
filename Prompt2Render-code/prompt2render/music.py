"""Background music bed with narration ducking.

The pipeline had no music and no sound design of any kind — a comment in
``branding/render_assets.py`` is the only place the word "music" appeared,
and it exists to say that no such asset does. A narrated explainer without
a bed reads as a screen recording; the fix is cheap, fully local, and costs
nothing per video.

Borrowed directly from MoneyPrinterTurbo's model (``resource/songs`` +
"random, local, or AI-generated background music with independent volume
control"), with two deliberate differences:

* **Deterministic selection.** MPT picks a random track per job. A build
  here is re-run many times (repair cycles, re-assembly, previews), so the
  pick is seeded from the project name: the same video always gets the
  same bed, which makes re-runs reproducible and keeps the ``finish()``
  fingerprint honest.
* **True sidechain ducking.** MPT exposes a single music volume. Volume
  alone cannot work for narration: quiet enough to hear the voice is
  inaudible, loud enough to hear is under the voice. The bed is instead
  compressed *by* the narration, so it lifts in the gaps and drops under
  speech automatically.

Failure policy: music is a nicety, and a build must never fail because of
it. Every path here returns the original audio untouched on any problem —
missing library, unreadable track, ffmpeg failure — and says so once.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

from . import cfg

#: Audio extensions considered playable as a bed.
TRACK_SUFFIXES = (".mp3", ".m4a", ".aac", ".opus", ".ogg", ".wav", ".flac")

#: Relative locations searched, in order. A project-local library overrides
#: the shared one, so one video can have its own theme without touching the
#: channel-wide bed.
_LIBRARY_DIRS = (
    Path("assets") / "music",
    Path("prompt2render") / "assets" / "music",
)

#: Default linear gain applied to the bed before ducking. Low on purpose:
#: the bed should be felt, not heard, and ducking does the rest.
DEFAULT_VOLUME = 0.12

#: Ducking parameters. Threshold is low so quiet speech still triggers it;
#: the long release (300 ms) is what stops the bed "pumping" between words.
DUCK_THRESHOLD = 0.05
DUCK_RATIO = 8.0
DUCK_ATTACK_MS = 5
DUCK_RELEASE_MS = 300


def enabled() -> bool:
    """Whether a bed may be mixed. ``P2R_MUSIC=0`` disables it."""
    return os.environ.get("P2R_MUSIC", "1").strip().lower() not in {
        "0", "false", "off", "no",
    }


def volume() -> float:
    """Linear bed gain, clamped to 0..1."""
    return max(0.0, min(1.0, cfg.env_float("P2R_MUSIC_VOLUME", DEFAULT_VOLUME)))


def ducking() -> bool:
    """Whether sidechain ducking is applied (default: yes)."""
    return os.environ.get("P2R_MUSIC_DUCK", "1").strip().lower() not in {
        "0", "false", "off", "no",
    }


def library(project_dir: Path | None = None) -> list[Path]:
    """Every usable bed track, sorted, project-local first.

    An explicit ``P2R_MUSIC_FILE`` short-circuits the search entirely, which
    is the "local" half of MPT's random/local choice.
    """
    override = os.environ.get("P2R_MUSIC_FILE", "").strip()
    if override:
        path = Path(override).expanduser()
        return [path] if path.is_file() else []

    roots: list[Path] = []
    if project_dir is not None:
        roots.append(Path(project_dir))

    explicit_dir = os.environ.get("P2R_MUSIC_DIR", "").strip()
    if explicit_dir:
        roots.append(Path(explicit_dir).expanduser())

    roots.append(cfg.ROOT)

    found: list[Path] = []
    seen: set[Path] = set()

    for root in roots:
        for relative in _LIBRARY_DIRS:
            directory = root / relative
            try:
                entries = sorted(directory.iterdir())
            except OSError:
                continue
            for entry in entries:
                if (
                    entry.is_file()
                    and entry.suffix.lower() in TRACK_SUFFIXES
                    and entry not in seen
                ):
                    seen.add(entry)
                    found.append(entry)

    return found


def pick_track(project_dir: Path | None = None, seed: str = "") -> Path | None:
    """Choose one bed deterministically, or ``None`` when there is none.

    The pick is a hash of the seed (the project name by default) modulo the
    library size: random-looking across the channel, identical for the same
    project on every run.
    """
    tracks = library(project_dir)
    if not tracks:
        return None

    key = (seed or (Path(project_dir).name if project_dir else "")).strip()
    if not key:
        return tracks[0]

    digest = hashlib.sha256(key.encode("utf-8")).digest()
    return tracks[int.from_bytes(digest[:4], "big") % len(tracks)]


def build_filter(
    channels: int,
    duration_s: float,
    *,
    gain: float | None = None,
    duck: bool | None = None,
    sample_rate: int | None = None,
) -> str:
    """The ffmpeg filtergraph mixing the bed under the narration.

    Input 0 is the narration, input 1 the (looped) bed.
    """
    layout = "stereo" if int(channels) >= 2 else "mono"
    rate = int(sample_rate or cfg.AUDIO_SR)
    applied_gain = volume() if gain is None else max(0.0, min(1.0, gain))
    applied_duck = ducking() if duck is None else bool(duck)

    parts = [
        # The bed is opened with -stream_loop -1, so it is cut to the
        # programme length here rather than relying on -shortest alone
        # (which would also truncate on a bed shorter than the video).
        f"[1:a]atrim=0:{float(duration_s):.3f},asetpts=N/SR/TB,"
        f"aresample={rate},aformat=channel_layouts={layout},"
        f"volume={applied_gain:.4f}[bed]"
    ]

    if applied_duck:
        parts.append("[0:a]asplit=2[narr][sc]")
        parts.append(
            f"[bed][sc]sidechaincompress=threshold={DUCK_THRESHOLD}:"
            f"ratio={DUCK_RATIO}:attack={DUCK_ATTACK_MS}:"
            f"release={DUCK_RELEASE_MS}[ducked]"
        )
        parts.append(
            "[ducked][narr]amix=inputs=2:duration=first:"
            "dropout_transition=0:normalize=0,alimiter=limit=0.95[out]"
        )
    else:
        parts.append("[0:a]anull[narr]")
        parts.append(
            "[bed][narr]amix=inputs=2:duration=first:"
            "dropout_transition=0:normalize=0,alimiter=limit=0.95[out]"
        )

    return ";".join(parts)


def apply_bed(
    narration: Path,
    project_dir: Path | None,
    dst: Path,
    *,
    seed: str = "",
) -> Path:
    """Mix a music bed under ``narration``. Returns the audio to mux.

    Returns ``narration`` unchanged whenever music is disabled, no track is
    available, the narration has no audio stream, or the mix fails. The
    caller never has to check: it can always mux the returned path.
    """
    if not enabled():
        return narration

    if not cfg.media_valid(narration, "audio"):
        cfg.warn(
            f"music: {narration.name} has no readable audio stream; "
            "skipping the music bed"
        )
        return narration

    track = pick_track(project_dir, seed=seed)
    if track is None:
        return narration

    try:
        channels = _channel_count(narration)
        total = cfg.duration(narration)
    except (Exception, SystemExit) as exc:
        cfg.warn(f"music: cannot inspect {narration.name} ({exc}); skipping")
        return narration

    if total <= 0:
        return narration

    filter_graph = build_filter(channels, total)

    result = cfg.try_run([
        "ffmpeg", "-y", "-v", "error",
        "-i", str(narration),
        "-stream_loop", "-1",
        "-i", str(track),
        "-filter_complex", filter_graph,
        "-map", "[out]",
        "-c:a", "aac", "-b:a", cfg.AAC_BITRATE,
        "-ar", str(cfg.AUDIO_SR),
        "-ac", str(channels),
        "-t", f"{total:.3f}",
        str(dst),
    ])

    if result.returncode != 0 or not cfg.media_valid(dst, "audio"):
        cfg.warn(
            f"music: mixing {track.name} failed; delivering the narration "
            "without a bed"
        )
        try:
            dst.unlink(missing_ok=True)
        except OSError:
            pass
        return narration

    cfg.say(
        f"music: {track.name} under the narration "
        f"(gain {volume():.2f}"
        + (", ducked" if ducking() else "")
        + ")"
    )
    return dst


def _channel_count(path: Path) -> int:
    """Audio channel count of ``path`` (1 when it cannot be determined)."""
    try:
        info = cfg.probe(path)
    except (Exception, SystemExit):
        return 1

    for stream in info.get("streams", []) or []:
        if stream.get("codec_type") == "audio":
            try:
                return max(1, int(stream.get("channels") or 1))
            except (TypeError, ValueError):
                return 1

    return 1


def describe(project_dir: Path | None = None, seed: str = "") -> str:
    """One-line status, for logs and ``doctor``."""
    if not enabled():
        return "music: disabled (P2R_MUSIC=0)"

    track = pick_track(project_dir, seed=seed)
    if track is None:
        return (
            "music: no bed available — add tracks to "
            f"{cfg.ROOT / _LIBRARY_DIRS[0]} or set P2R_MUSIC_FILE"
        )

    return (
        f"music: {track.name} (gain {volume():.2f}"
        + (", ducked" if ducking() else ", no ducking")
        + f", {len(library(project_dir))} track(s) available)"
    )


__all__ = [
    "DEFAULT_VOLUME",
    "DUCK_ATTACK_MS",
    "DUCK_RATIO",
    "DUCK_RELEASE_MS",
    "DUCK_THRESHOLD",
    "TRACK_SUFFIXES",
    "apply_bed",
    "build_filter",
    "describe",
    "ducking",
    "enabled",
    "library",
    "pick_track",
    "volume",
]
