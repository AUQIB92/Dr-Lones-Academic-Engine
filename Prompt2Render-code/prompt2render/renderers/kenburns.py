"""Ken Burns renderer: cached still photo -> slow zoom/pan section clip.

Turns a fetched raster (``build/assets/free/`` manifest ``kind="raster"``)
into a real 1920x1080@30fps mp4 with continuous motion, so photo sections
stop being frozen dissolves. The clip flows through the timeline
``kind=clip`` passthrough (same shape as Three.js section clips) and the
generic encode path -- no stills module, no manifest.json needed.

* Offline: only reads the cached photo + ffmpeg. Never network.
* Deterministic: motion is picked from a sha1 of (stem + photo key) unless
  pinned; the same inputs always produce the same clip.
* Concat-safe: encoded with ``cfg.VOPTS`` (the single delivery vector).
* Motion amplitude is deliberate: zoom 1.00 -> ~1.12 (or a full-width pan)
  so every frame differs well above the QC freezedetect noise floor.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from .. import cfg

MOTIONS = ("zoom_in", "zoom_out", "pan_left", "pan_right", "pan_up",
           "pan_down")

#: Sections opt in with any of these (case-insensitive) in the ANIM brief,
#: an explicit ``stock:``/``photo:`` key reference, or a pin record from
#: ``prompt2render kb``. Without opt-in the timeline never hijacks a stills
#: section into a Ken Burns clip.
TRIGGERS = ("kenburns", "ken burns", "ken-burns", "slow zoom", "slow pan",
            "real footage", "real-footage", "stock footage", "stock:",
            "photo:")

RECORD_SUFFIX = ".kb.json"


def kenburns_dir(proj: Path | str) -> Path:
    root = Path(proj) / "build" / "kenburns"
    root.mkdir(parents=True, exist_ok=True)
    return root


def clip_path(proj: Path | str, stem: str) -> Path:
    return kenburns_dir(proj) / f"{stem}.mp4"


def record_path(proj: Path | str, stem: str) -> Path:
    return kenburns_dir(proj) / f"{stem}{RECORD_SUFFIX}"


def pick_motion(seed_text: str) -> str:
    """Deterministically pick a motion from free text (stem + photo key)."""
    digest = hashlib.sha1(str(seed_text or "").encode("utf-8")).hexdigest()
    return MOTIONS[int(digest, 16) % len(MOTIONS)]


def _zoompan_filter(motion: str, frames: int) -> str:
    """ffmpeg video filter: upscale headroom, then zoompan over N frames.

    ``d=1`` advances the effect once per input frame; with ``-loop 1`` the
    input supplies exactly ``frames`` frames, so the output is exactly
    ``frames`` frames of continuous motion. ``on`` is the output frame
    counter (0-based).
    """
    n = max(1, int(frames))
    if motion == "zoom_out":
        z = f"max(1.12 - 0.12*on/{n},1.0)"
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"
    elif motion in ("pan_left", "pan_right"):
        z = "1.12"
        if motion == "pan_left":
            x = f"(iw-iw/zoom)*(1-on/{n})"
        else:
            x = f"(iw-iw/zoom)*on/{n}"
        y = "ih/2-(ih/zoom/2)"
    elif motion in ("pan_up", "pan_down"):
        z = "1.12"
        x = "iw/2-(iw/zoom/2)"
        if motion == "pan_up":
            y = f"(ih-ih/zoom)*(1-on/{n})"
        else:
            y = f"(ih-ih/zoom)*on/{n}"
        _ = y
    else:  # zoom_in (default)
        z = f"min(1.0 + 0.12*on/{n},1.12)"
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"
    return (
        f"scale=2560:-2,"
        f"zoompan=z='{z}':x='{x}':y='{y}':d=1:s={cfg.WIDTH}x{cfg.HEIGHT}:fps={cfg.FPS},"
        f"setsar=1,format=yuv420p"
    )


def conform_clip(proj: Path | str, stem: str, src_video: Path | str,
                 duration_s: float) -> Path:
    """Loop/trim stock footage to the section's exact frame count.

    A stock file is rarely the narration's exact length: shorter footage
    would end early (a frozen tail in the concat), longer footage wastes
    encode. This conforms once, cached by (source mtime+size, frames), to
    ``build/kenburns/<stem>.mp4`` with the delivery geometry + ``VOPTS``,
    so the timeline row and encode path treat it exactly like any other
    ``kind=clip`` source. Raises ``RuntimeError`` (never ``SystemExit``).
    """
    if shutil.which("ffmpeg") is None:
        raise RuntimeError("kenburns: ffmpeg not on PATH")
    src = Path(src_video)
    if not src.is_file():
        raise RuntimeError(f"kenburns: stock footage missing: {src}")
    frames = max(1, round(float(duration_s) * cfg.FPS))
    out = clip_path(proj, stem)
    try:
        stat = src.stat()
        fingerprint = {
            "src_mtime_ns": stat.st_mtime_ns,
            "src_bytes": stat.st_size,
            "frames": frames,
            "kind": "conform",
            "geometry": [cfg.WIDTH, cfg.HEIGHT, cfg.FPS],
            "vopts": list(cfg.VOPTS),
        }
        if out.is_file() and out.stat().st_size > 2048:
            sidecar = out.with_suffix(".json")
            if sidecar.is_file():
                try:
                    if json.loads(sidecar.read_text(encoding="utf-8")) == fingerprint:
                        return out
                except Exception:
                    pass
    except OSError as exc:
        raise RuntimeError(f"kenburns: cannot stat {src}: {exc}") from exc

    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_name(out.stem + ".part.mp4")
    try:
        if part.exists():
            part.unlink()
    except OSError:
        pass
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-stream_loop", "-1", "-i", str(src),
        "-vf", f"scale={cfg.WIDTH}:{cfg.HEIGHT}:force_original_aspect_ratio=decrease,"
               f"pad={cfg.WIDTH}:{cfg.HEIGHT}:(ow-iw)/2:(oh-ih)/2:color=black,"
               f"setsar=1,fps={cfg.FPS},format=yuv420p",
        "-frames:v", str(frames),
        "-an",
        *cfg.VOPTS,
        str(part),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        try:
            if part.exists():
                part.unlink()
        except OSError:
            pass
        raise RuntimeError(
            f"kenburns: ffmpeg conform failed for section {stem}: "
            f"{(proc.stderr or '')[-800:]}")
    try:
        size = part.stat().st_size
    except OSError as exc:
        raise RuntimeError(
            f"kenburns: ffmpeg produced no output for section {stem}") from exc
    if size <= 2048:
        try:
            part.unlink()
        except OSError:
            pass
        raise RuntimeError(
            f"kenburns: suspiciously small conform ({size} bytes) for {stem}")
    part.replace(out)
    try:
        out.with_suffix(".json").write_text(json.dumps(fingerprint, indent=2),
                                            encoding="utf-8")
    except OSError:
        pass
    return out


def read_record(proj: Path | str, stem: str) -> dict[str, Any] | None:
    """Explicit pin record (``prompt2render kb``), or None."""
    try:
        return json.loads(record_path(proj, stem).read_text(encoding="utf-8"))
    except Exception:
        return None


def write_record(proj: Path | str, stem: str, photo_key: str,
                 motion: str = "auto") -> Path:
    """Pin a photo (+ optional motion) for a section. Returns record path."""
    path = record_path(proj, stem)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "stem": str(stem),
        "photo_key": str(photo_key),
        "motion": str(motion or "auto"),
    }, indent=2), encoding="utf-8")
    return path


def manifest_photo(proj: Path | str, key: str) -> Path | None:
    """Cached photo file for a manifest key, or None."""
    try:
        from .. import freefetch as _ff
        entry = _ff.load_manifest(proj)["assets"].get(str(key), {})
    except Exception:
        return None
    if entry.get("kind") not in ("raster", "svg"):
        return None
    path = Path(str(entry.get("file", "") or ""))
    return path if path.is_file() else None


def best_photo_for(proj: Path | str, stem: str, title: str = "",
                   brief: str = "") -> str | None:
    """Pick a manifest photo key for a section, or None.

    Explicit pin wins. Otherwise score cached rasters by keyword overlap
    between the photo title and the section title+brief; ties break by
    manifest order (deterministic). Returns None when the cache holds no
    usable photo.
    """
    pinned = read_record(proj, stem)
    if pinned and pinned.get("photo_key"):
        return str(pinned["photo_key"])
    try:
        from .. import freefetch as _ff
        assets = _ff.load_manifest(proj).get("assets", {})
    except Exception:
        return None
    photos = [(k, v) for k, v in assets.items()
              if v.get("kind") == "raster"
              and Path(str(v.get("file", ""))).is_file()]
    if not photos:
        return None
    words = {w for w in
             f"{title} {brief}".lower().replace("/", " ").split()
             if len(w) > 3}
    scored: list[tuple[int, str]] = []
    for key, entry in photos:
        hay = f"{entry.get('title', '')} {key}".lower()
        score = sum(1 for w in words if w in hay)
        scored.append((score, key))
    scored.sort(key=lambda kv: (-kv[0], kv[1]))
    return scored[0][1]


def wants_kenburns(brief: str = "", title: str = "") -> bool:
    """Whether a section opts into Ken Burns motion."""
    hay = f"{title}\n{brief}".lower()
    return any(t in hay for t in TRIGGERS)


def ensure_clip(proj: Path | str, stem: str, src_image: Path | str,
                duration_s: float, motion: str = "auto") -> Path:
    """Build (or reuse) the Ken Burns clip for a section.

    Cache key: image mtime+size, frame count, motion, delivery geometry.
    Raises ``RuntimeError`` (never ``SystemExit``) so the timeline can
    degrade to stills when ffmpeg or the photo is unavailable.
    """
    if shutil.which("ffmpeg") is None:
        raise RuntimeError("kenburns: ffmpeg not on PATH")
    src = Path(src_image)
    if not src.is_file():
        raise RuntimeError(f"kenburns: source photo missing: {src}")
    frames = max(1, round(float(duration_s) * cfg.FPS))
    if str(motion or "auto").strip().lower() in ("auto", ""):
        motion = pick_motion(f"{stem}:{src}")
    else:
        motion = str(motion).strip().lower()
        if motion not in MOTIONS:
            raise RuntimeError(
                f"kenburns: unknown motion {motion!r} (want one of {MOTIONS})")
    out = clip_path(proj, stem)
    try:
        stat = src.stat()
        fingerprint = {
            "src_mtime_ns": stat.st_mtime_ns,
            "src_bytes": stat.st_size,
            "frames": frames,
            "motion": motion,
            "geometry": [cfg.WIDTH, cfg.HEIGHT, cfg.FPS],
            "vopts": list(cfg.VOPTS),
        }
        if out.is_file() and out.stat().st_size > 2048:
            sidecar = out.with_suffix(".json")
            if sidecar.is_file():
                try:
                    if json.loads(sidecar.read_text(encoding="utf-8")) == fingerprint:
                        return out
                except Exception:
                    pass
    except OSError as exc:
        raise RuntimeError(f"kenburns: cannot stat {src}: {exc}") from exc

    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_name(out.stem + ".part.mp4")
    try:
        if part.exists():
            part.unlink()
    except OSError:
        pass
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-loop", "1", "-framerate", str(cfg.FPS), "-i", str(src),
        "-vf", _zoompan_filter(motion, frames),
        "-frames:v", str(frames),
        "-an",
        *cfg.VOPTS,
        str(part),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        try:
            if part.exists():
                part.unlink()
        except OSError:
            pass
        raise RuntimeError(
            f"kenburns: ffmpeg failed for section {stem}: "
            f"{(proc.stderr or '')[-800:]}")
    try:
        size = part.stat().st_size
    except OSError as exc:
        raise RuntimeError(
            f"kenburns: ffmpeg produced no output for section {stem}") from exc
    if size <= 2048:
        try:
            part.unlink()
        except OSError:
            pass
        raise RuntimeError(
            f"kenburns: suspiciously small clip ({size} bytes) for {stem}")
    part.replace(out)
    try:
        out.with_suffix(".json").write_text(json.dumps(fingerprint, indent=2),
                                            encoding="utf-8")
    except OSError:
        pass
    return out


__all__ = [
    "MOTIONS",
    "TRIGGERS",
    "best_photo_for",
    "clip_path",
    "conform_clip",
    "ensure_clip",
    "kenburns_dir",
    "manifest_photo",
    "pick_motion",
    "read_record",
    "record_path",
    "wants_kenburns",
    "write_record",
]
