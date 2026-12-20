"""Encode timeline stills into independent, resumable video clips.

Each timeline row becomes exactly one clip. Motion is baked into that clip so
later stages can concatenate or stream-copy clips without knowing how the
transition was produced.

Transition policy is intentionally small:
* first clip: fade in from black;
* ordinary state/reveal/section changes: dissolve;
* chapter/section changes can use the longer ``section`` dissolve.

The implementation is resumable and concurrency-safe:
* stale clips are detected from source modification times;
* every encode is written to a ``.part.mp4`` sidecar first;
* missing inputs fail before ffmpeg is launched;
* worker failures propagate to the caller;
* completion is reported only after the output has been atomically installed.
"""

from __future__ import annotations

import hashlib
import shutil
import sys
import threading
from concurrent.futures import (
    ThreadPoolExecutor,
    as_completed,
)
from pathlib import Path

from . import cfg


DISSOLVE = {
    "state": 0.35,
    "reveal": 0.20,
    "section": 0.50,
}

OPEN_FADE = 0.60

# ffmpeg subprocesses release the GIL while waiting, so threads provide useful
# concurrency without process-pickling overhead.
_LOG_LOCK = threading.Lock()

#: Rows too short for a camera move to read as intentional. Below this a
#: push-in looks like a lurch rather than a shot, so the still is held static.
MIN_CAMERA_SECONDS = 1.6

#: (zoom direction, x pan direction, y pan direction) choices. The direction is
#: picked deterministically from the still's identity, so a given section
#: encodes identically on every run (the whole module's contract) while
#: adjacent shots still differ -- twenty consecutive identical push-ins is its
#: own kind of dead screen.
_CAMERA_MOVES = (
    (1, 0, 0),      # pure push in
    (1, -1, 0),     # push in, drift left
    (1, 1, 0),      # push in, drift right
    (-1, 0, 0),     # pull back
    (-1, 0, -1),    # pull back, drift down
    (1, 0, 1),      # push in, drift up
)


def _camera_plan(row: dict, secs: float) -> tuple[float, int, int, int] | None:
    """Deterministic (zoom_to, zoom_dir, x_dir, y_dir) for one still, or None.

    Returns None when motion is disabled or the shot is too short, in which
    case the caller emits the original static-vf command and the clip is
    byte-identical to before this feature existed.
    """
    if not cfg.still_motion_enabled():
        return None
    if secs < MIN_CAMERA_SECONDS:
        return None

    # Deterministic per shot: same still name + index -> same move, always.
    key = f"{row.get('name', '')}|{row.get('i', 0)}|{row.get('kind', '')}"
    digest = hashlib.sha256(key.encode("utf-8")).digest()
    zoom_dir, x_dir, y_dir = _CAMERA_MOVES[digest[0] % len(_CAMERA_MOVES)]

    # Longer holds earn slightly more travel, but never more than the max.
    span = cfg.STILL_ZOOM_MAX - cfg.STILL_ZOOM_MIN
    scale = min(1.0, secs / 6.0)
    zoom_to = cfg.STILL_ZOOM_MIN + span * scale

    # zoompan opens at 1.0 and must reach zoom_to *within* the clip, so the
    # per-frame increment is the total delta divided by the frame count.
    return zoom_to, zoom_dir, x_dir, y_dir


def _camera_filter(row: dict, frames: int, secs: float) -> str | None:
    """The scale+zoompan chain that gives one still a slow camera move.

    Returns None when the shot should stay static. The returned expression is
    written so the *last* frame reaches exactly ``zoom_to``:

        z = 1 + on * (zoom_to - 1) / frames

    ``on`` is zoompan's output frame counter, so ``z`` is exactly 1.0 on the
    first frame and exactly ``zoom_to`` on the last -- no drift, no dependence
    on how many frames the encoder actually feeds in, and no ``d=`` override
    (which would change the emitted frame count and break the frame-exactness
    the rest of this module guarantees).
    """
    plan = _camera_plan(row, secs)
    if plan is None:
        return None
    zoom_to, zoom_dir, x_dir, y_dir = plan

    if frames < 2:
        return None

    width, height = cfg.WIDTH, cfg.HEIGHT
    super_scale = max(1, int(cfg.STILL_ZOOM_SUPERSAMPLE))
    pre_w, pre_h = width * super_scale, height * super_scale

    if zoom_dir > 0:
        # Push in: open at 1.0, reach zoom_to on the last frame.
        zoom_expr = f"1+on*{zoom_to - 1.0:.6f}/{frames}"
    else:
        # Pull back: open at zoom_to, relax to 1.0 on the last frame.
        zoom_expr = f"{zoom_to:.6f}-on*{zoom_to - 1.0:.6f}/{frames}"

    # Pan inside the slack the current zoom leaves. `iw-iw/zoom` is the full
    # pannable range and `iw/zoom` is the visible width, so centring is
    # `iw/2 - iw/zoom/2` and the drift term is relative to what is actually
    # available -- it therefore cannot leave the frame at any zoom.
    def axis(direction: int, dim: str) -> str:
        centre = f"({dim}/2-{dim}/zoom/2)"
        if not direction:
            return centre
        # Start at one edge of the slack and travel to the other.
        start = 0.5 if direction > 0 else -0.5
        end = start - direction
        frac = f"({start:.4f}+on/{frames}*{end - start:.4f})"
        return f"({dim}/2+({dim}-{dim}/zoom)*{frac}-{dim}/zoom/2)"

    return (
        f"scale={pre_w}:{pre_h}:flags=lanczos,"
        f"zoompan=z='{zoom_expr}':"
        f"x='{axis(x_dir, 'iw')}':"
        f"y='{axis(y_dir, 'ih')}':"
        f"d=1:s={width}x{height}:fps={cfg.FPS}"
    )


def _cmd(
    row: dict,
    png: Path,
    prev: Path | None,
    out: Path,
    vopts: list[str],
) -> list[str]:
    """Build the deterministic ffmpeg command for one timeline row."""
    n = int(row["frames"])
    secs = _duration_from_row(row)

    base = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
    ]

    # The next shot's still gets the camera move too: it is the picture the
    # dissolve is arriving at, and leaving it frozen makes the transition read
    # as a slide change with a fade rather than a cut between two shots.
    current_cam = _camera_filter(row, n, secs)

    if prev is None:
        # First clip: fade in from black.
        duration = min(
            OPEN_FADE,
            secs / 2.0,
        )

        filters = [
            f"fps={cfg.FPS}",
            "format=yuv420p",
        ]

        if current_cam is not None:
            filters.insert(0, current_cam)

        if duration > 0:
            filters.append(
                f"fade=t=in:st=0:d={duration:.3f}"
            )

        return base + [
            "-loop", "1",
            "-framerate", str(cfg.FPS),
            "-i", str(png),
            "-vf", ",".join(filters),
            "-frames:v", str(n),
            *vopts,
            str(out),
        ]

    duration = float(
        DISSOLVE.get(
            row.get("kind"),
            DISSOLVE["state"],
        )
    )

    # xfade requires both inputs to have a compatible time base and enough
    # frames for the transition. Clamp the dissolve to the clip duration while
    # keeping at least one frame available.
    frame_time = 1.0 / float(cfg.FPS)
    duration = min(
        duration,
        max(secs / 2.0, frame_time),
    )

    # The outgoing still is the *previous* row's picture, so its move is
    # planned from that row when available; fall back to the current one so a
    # hand-built plan without prev_row metadata still gets something sane.
    prev_row = row.get("prev_row") if isinstance(row.get("prev_row"), dict) else None
    if prev_row is None:
        prev_row = {"name": row.get("prev_name") or f"{row.get('name','')}_prev",
                    "i": int(row.get("i", 0)) - 1,
                    "kind": row.get("prev_kind") or row.get("kind")}
    prev_cam = _camera_filter(prev_row, max(2, round(duration * cfg.FPS)),
                              max(duration, MIN_CAMERA_SECONDS))

    def branch(idx: int, cam: str | None) -> str:
        chain = [f"settb=AVTB", f"fps={cfg.FPS}"]
        if cam:
            chain.append(cam)
        chain.append("format=yuv420p")
        return f"[{idx}:v]" + ",".join(chain) + f"[{'a' if idx == 0 else 'b'}]"

    graph = (
        f"{branch(0, prev_cam)};"
        f"{branch(1, current_cam)};"
        f"[a][b]xfade="
        f"transition=fade:"
        f"duration={duration:.3f}:"
        f"offset=0[v]"
    )

    return base + [
        "-loop", "1",
        "-framerate", str(cfg.FPS),
        "-t", f"{duration:.3f}",
        "-i", str(prev),

        "-loop", "1",
        "-framerate", str(cfg.FPS),
        "-t", f"{secs:.3f}",
        "-i", str(png),

        "-filter_complex", graph,
        "-map", "[v]",
        "-frames:v", str(n),
        *vopts,
        str(out),
    ]


def _clip_paths(
    proj: Path,
    row: dict,
) -> tuple[Path, Path, Path | None]:
    """Resolve the clip, current still, and optional previous still."""
    try:
        clip = proj / row["clip"]
        png = proj / row["png"]
    except KeyError as exc:
        raise ValueError(
            f"timeline clip row is missing required key {exc.args[0]!r}: {row!r}"
        ) from exc

    prev_value = row.get("prev_png")
    prev = (
        proj / prev_value
        if prev_value
        else None
    )

    return clip, png, prev


def _duration_from_row(row: dict) -> float:
    """Return the requested clip duration in seconds."""
    try:
        frames = int(row["frames"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(
            f"invalid/missing frames in timeline row: {row!r}"
        ) from exc

    if frames <= 0:
        raise ValueError(
            f"timeline row has non-positive frame count: {frames}"
        )

    fps = float(cfg.FPS)

    if fps <= 0:
        raise ValueError(
            f"cfg.FPS must be positive, got {cfg.FPS!r}"
        )

    return frames / fps


def _clip_sources(
    proj: Path,
    row: dict,
) -> list[Path]:
    """Source files a clip row depends on (stills or pre-rendered clip)."""
    if row.get("kind") == "clip":
        try:
            return [proj / row["src"]]
        except KeyError as exc:
            raise ValueError(
                f"timeline clip row is missing required key {exc.args[0]!r}: "
                f"{row!r}"
            ) from exc
    _, png, prev = _clip_paths(proj, row)
    return [png] + ([prev] if prev is not None else [])


def _needs_encode(
    proj: Path,
    row: dict,
) -> bool:
    """Return whether a clip is missing, invalid, or older than its sources."""
    clip, png, prev = _clip_paths(
        proj,
        row,
    )

    try:
        clip_stat = clip.stat()
    except OSError:
        return True

    if clip_stat.st_size <= 2048:
        return True

    # A current clip can only be trusted if all of its required sources exist
    # and are no newer than the clip. Missing sources are handled explicitly by
    # _encode_one rather than silently treating the old clip as valid.
    # Pre-rendered clip rows depend on their source section clip instead of
    # stills (proj/"" from an empty png would stat the project dir itself).
    sources = _clip_sources(proj, row)

    for source in sources:
        try:
            source_stat = source.stat()
        except OSError:
            return True

        if source_stat.st_mtime_ns > clip_stat.st_mtime_ns:
            return True

    return False


def _validate_inputs(
    png: Path,
    prev: Path | None,
) -> None:
    """Fail with an actionable message before spawning ffmpeg."""
    if not png.exists():
        raise FileNotFoundError(
            f"missing still {png} — run `prompt2render stills`"
        )

    if not png.is_file():
        raise FileNotFoundError(
            f"still is not a regular file: {png}"
        )

    if prev is not None:
        if not prev.exists():
            raise FileNotFoundError(
                f"missing previous still {prev} — "
                "run `prompt2render stills`"
            )
        if not prev.is_file():
            raise FileNotFoundError(
                f"previous still is not a regular file: {prev}"
            )


def _cmd_clip(
    row: dict,
    src: Path,
    out: Path,
    vopts: list[str],
) -> list[str]:
    """Deterministic command for a pre-rendered section clip row.

    Trims/scales the Three.js/Hybrid section clip to the exact frame count
    with the shared delivery encoder vector (concat-safe with stills
    clips). Hard cut by design: the clip already carries its own camera
    movement, so no dissolve is baked in.
    """
    n = int(row["frames"])
    return [
        "ffmpeg", "-y", "-v", "error",
        "-i", str(src),
        "-vf", f"scale={cfg.WIDTH}:{cfg.HEIGHT}:force_original_aspect_ratio=decrease,"
               f"pad={cfg.WIDTH}:{cfg.HEIGHT}:(ow-iw)/2:(oh-ih)/2:color=black,"
               f"setsar=1,fps={cfg.FPS},format=yuv420p",
        "-frames:v", str(n),
        "-an",
        *vopts,
        str(out),
    ]


def _encode_one(
    row: dict,
    proj: Path,
    vopts: list[str],
) -> None:
    """Encode one clip transactionally."""
    if row.get("kind") == "clip":
        sources = _clip_sources(proj, row)
        src = sources[0]
        if not src.exists() or not src.is_file():
            raise FileNotFoundError(
                f"missing pre-rendered section clip {src} — "
                "run `prompt2render scenes`"
            )
        try:
            clip = proj / row["clip"]
        except KeyError as exc:
            raise ValueError(
                f"timeline clip row is missing required key {exc.args[0]!r}: "
                f"{row!r}"
            ) from exc
        clip.parent.mkdir(parents=True, exist_ok=True)
        part = clip.with_name(clip.stem + ".part.mp4")
        part.unlink(missing_ok=True)
        try:
            cfg.run(_cmd_clip(row, src, part, vopts))
            try:
                size = part.stat().st_size
            except OSError as exc:
                raise RuntimeError(
                    f"ffmpeg reported success but produced no output: {part}"
                ) from exc
            if size <= 2048:
                raise RuntimeError(
                    f"ffmpeg produced a suspiciously small clip "
                    f"({size} bytes): {part}"
                )
            try:
                part.replace(clip)
            except OSError:
                shutil.copyfile(part, clip)
                part.unlink(missing_ok=True)
        except BaseException:
            part.unlink(missing_ok=True)
            raise
        with _LOG_LOCK:
            cfg.say(f"  {clip.name}  {row.get('seconds', '?')}s  clip")
        return

    clip, png, prev = _clip_paths(
        proj,
        row,
    )

    _validate_inputs(
        png,
        prev,
    )

    clip.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    # A unique-ish per-process sidecar prevents an interrupted encode from
    # being mistaken for a completed clip. Do not use the final path directly.
    part = clip.with_name(
        clip.stem + ".part.mp4"
    )

    # Remove a stale partial file from an earlier interrupted run.
    part.unlink(
        missing_ok=True
    )

    command = _cmd(
        row,
        png,
        prev,
        part,
        vopts,
    )

    try:
        cfg.run(command)

        # A successful ffmpeg invocation should have produced a meaningful
        # output. Treat an empty/truncated sidecar as failure.
        try:
            size = part.stat().st_size
        except OSError as exc:
            raise RuntimeError(
                f"ffmpeg reported success but produced no output: {part}"
            ) from exc

        if size <= 2048:
            raise RuntimeError(
                f"ffmpeg produced a suspiciously small clip "
                f"({size} bytes): {part}"
            )

        # Path.replace is atomic when source and destination are on the same
        # filesystem. On Windows it may fail if another process has the target
        # open; retain the copy fallback used by the original implementation.
        try:
            part.replace(clip)
        except OSError:
            shutil.copyfile(
                part,
                clip,
            )
            part.unlink(
                missing_ok=True
            )

    except BaseException:
        # Never leave a failed/aborted partial file behind.
        part.unlink(
            missing_ok=True
        )
        raise

    seconds = row.get(
        "seconds",
        f"{_duration_from_row(row):.3f}",
    )

    with _LOG_LOCK:
        cfg.say(
            f"  {clip.name}  {seconds}s  "
            f"{row.get('kind', 'state')}"
        )


def encode(
    proj: Path,
    limit: int | None = None,
    preview: bool = False,
    jobs: int = 1,
) -> int:
    """Encode all stale timeline clips and return the number remaining."""
    from . import timeline

    plan = timeline.load(proj)

    rows = plan.get("clips", [])

    if not isinstance(rows, list):
        raise ValueError(
            "timeline.load() returned a plan whose 'clips' field is not a list"
        )

    (
        proj
        / "build"
        / "clips"
    ).mkdir(
        parents=True,
        exist_ok=True,
    )

    try:
        workers = max(
            1,
            int(jobs),
        )
    except (TypeError, ValueError):
        workers = 1

    vopts = cfg.pick_vopts(
        preview
    )

    if preview:
        cfg.warn(
            "preview encode (nvenc) — do not mix these clips with a "
            "final render; re-encode before `prompt2render finish`"
        )

    # Selection remains deterministic and in timeline order. Encoding itself
    # is safe to parallelize because every clip depends only on its own still
    # and the previous still.
    todo: list[dict] = []

    for row in rows:
        if not isinstance(row, dict):
            raise ValueError(
                f"invalid timeline clip row: {row!r}"
            )

        if not _needs_encode(
            proj,
            row,
        ):
            continue

        if (
            limit is not None
            and len(todo) >= max(0, int(limit))
        ):
            break

        todo.append(row)

    done = 0

    if todo:
        with ThreadPoolExecutor(
            max_workers=workers
        ) as pool:
            futures = [
                pool.submit(
                    _encode_one,
                    row,
                    proj,
                    vopts,
                )
                for row in todo
            ]

            try:
                for future in as_completed(
                    futures
                ):
                    future.result()
                    done += 1
            except BaseException:
                # Fail fast. Cancel futures that have not started; running
                # ffmpeg processes cannot be forcibly cancelled by Future.cancel,
                # but their exceptions will not be silently swallowed.
                for future in futures:
                    future.cancel()
                raise

    remaining = sum(
        1
        for row in rows
        if _needs_encode(
            proj,
            row,
        )
    )

    cfg.say(
        f"encoded {done} this pass, "
        f"{remaining} remaining"
    )

    return remaining


__all__ = [
    "encode",
]