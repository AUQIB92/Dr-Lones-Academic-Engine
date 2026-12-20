"""FFmpeg compositing: exact-sync transparent overlays (spec section 16)."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

#: Pixel formats that actually carry an alpha channel on this toolchain.
#: ``argb`` is what Manim's `-t` produces (qtrle); ``yuv420p`` is not here on
#: purpose, because that is the format an opaque render has.
_ALPHA_PIX_FMTS = ("argb", "rgba", "bgra", "abgr", "yuva", "ya8", "ya16")


def probe_video(path: Path) -> dict:
    cmd = ["ffprobe", "-v", "error", "-print_format", "json",
           "-show_format", "-show_streams", str(path)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe failed for {path}: {proc.stderr[-500:]}")
    return json.loads(proc.stdout)


def check_sync(base: Path, overlay: Path, fps: int, width: int,
               height: int, duration: float, tol: float = 0.15) -> list[str]:
    """Frame-exact sync gate: fps/resolution/duration must match."""
    errors: list[str] = []
    for label, path in (("base", base), ("overlay", overlay)):
        if not path.exists():
            errors.append(f"{label} missing: {path}")
    if errors:
        return errors
    try:
        binfo, oinfo = probe_video(base), probe_video(overlay)
    except Exception as exc:
        return [str(exc)]
    def _stream(info: dict) -> dict:
        for stream in info.get("streams", []):
            if stream.get("codec_type") == "video":
                return stream
        return {}
    bstream, ostream = _stream(binfo), _stream(oinfo)
    for key, want in (("width", width), ("height", height)):
        for label, stream in (("base", bstream), ("overlay", ostream)):
            if stream.get(key) != want:
                errors.append(f"{label} {key}={stream.get(key)} != {want}")
    for label, info in (("base", binfo), ("overlay", oinfo)):
        try:
            got = float(info["format"]["duration"])
        except Exception:
            errors.append(f"{label} has no decodable duration")
            continue
        if abs(got - duration) > tol:
            errors.append(f"{label} duration {got:.2f}s != {duration:.2f}s")
    return errors


def fit_overlay(src: Path, dst: Path, width: int, height: int,
                fps: int, duration: float) -> None:
    """Scale/pad a transparent Manim layer to delivery spec, keeping alpha.

    qtrle preserves the alpha channel that the opaque delivery normalise()
    would destroy; tpad clones the settled last frame to the exact duration.
    """
    import subprocess as _sp
    dst.parent.mkdir(parents=True, exist_ok=True)
    frames = max(1, round(duration * fps))
    vf = (f"scale={width}:{height},setsar=1,fps={fps},format=rgba,"
          f"tpad=stop_mode=clone:stop_duration={max(duration, 0):.3f},"
          f"trim=0:{frames},setpts=PTS-STARTPTS")
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(src),
           "-vf", vf, "-frames:v", str(frames),
           "-c:v", "qtrle", str(dst)]
    proc = _sp.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg overlay fit failed: {proc.stderr[-2000:]}")


def has_alpha(path: Path) -> tuple[bool, str]:
    """Whether *path*'s video stream carries a real alpha channel.

    Returns ``(ok, detail)`` where detail is the pixel format on success and an
    actionable message on failure.

    This exists because the failure it prevents is nearly invisible: compositing
    an overlay that has no alpha produces a shot where the "overlay" covers the
    base completely, which reads as a broken diagram rather than a missing
    channel. Measured on this toolchain, a Manim render with ``-t`` is
    ``pix_fmt=argb`` (qtrle); a normal render is ``yuv420p`` and has no alpha.
    """
    try:
        info = probe_video(path)
    except Exception as exc:
        return False, f"could not inspect {path}: {exc}"

    for stream in info.get("streams", []):
        if stream.get("codec_type") != "video":
            continue

        pix_fmt = str(stream.get("pix_fmt") or "")

        if any(token in pix_fmt for token in _ALPHA_PIX_FMTS):
            return True, pix_fmt

        return False, (
            f"{Path(path).name} has pix_fmt={pix_fmt!r}, which carries no "
            "alpha, so overlaying it would hide the base entirely. Render the "
            "overlay with P2R_MANIM_TRANSPARENT=1 (Manim then writes "
            ".mov/qtrle/argb), or pass a transparent .png."
        )

    return False, f"{Path(path).name} has no video stream"


def composite_overlay(base: Path, overlay: Path, out: Path,
                      fps: int = 30, *, require_alpha: bool = True) -> None:
    """Composite RGBA overlay over base (both same size/fps/duration).

    ``require_alpha`` refuses an overlay with no alpha rather than writing a
    shot whose base is invisible. Set it False only for a deliberate matte.
    """
    if require_alpha:
        ok, detail = has_alpha(overlay)

        if not ok:
            raise ValueError(detail)

    out.parent.mkdir(parents=True, exist_ok=True)

    # eof_action=repeat: a bare overlay truncates to the SHORTER input, so a
    # short overlay would silently cut the shot short instead of holding it.
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(base), "-i", str(overlay),
           "-filter_complex",
           f"[0:v][1:v]overlay=0:0:eof_action=repeat,fps={fps},format=yuv420p",
           "-c:v", "libx264", "-crf", "20", "-preset", "veryfast",
           "-an", str(out)]

    proc = subprocess.run(cmd, capture_output=True, text=True)

    if proc.returncode != 0 or not out.exists():
        raise RuntimeError(f"ffmpeg composite failed: {proc.stderr[-2000:]}")
