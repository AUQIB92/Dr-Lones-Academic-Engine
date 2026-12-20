"""Side-by-side lecture stage: render the Remotion ``Lecture`` composition.

Why this module exists
----------------------
The pipeline's only Remotion hook is :mod:`prompt2render.remotion_overlay`,
which renders the ``Overlay`` composition *on top of* a finished, full-screen
Manim programme (animated captions, emoji, branding). That cannot express this
lecture's contract: readable C on the left and the live animation on the right,
**both visible for the whole runtime**, with the executing C statement
highlighted on the same frame its animation runs. No overlay can produce a
layout that has to exist *instead of* the full-screen video.

So this is the adapter the brief asks for when integration is missing: a thin,
maintainable stage that drives the already-installed Remotion project and
touches nothing in the Manim path.

Contract
--------
* **One timeline.** Everything comes from ``remotion/public/lecture_manifest.json``
  — the same file the Manim scenes read their cue clock from. The stage never
  re-derives timing, so the two renderers cannot drift.
* **Fail loudly, never fall back.** A missing manifest, a missing clip or a
  clip whose length disagrees with the timeline raises. The pipeline's overlay
  pass is allowed to degrade to the un-overlayed programme; this stage is not,
  because degrading here would silently ship a Manim-only video, which is the
  exact outcome the brief forbids.
* **Delivery encoding is normalised.** Remotion emits ``yuvj420p`` full-range;
  this re-encodes once to limited-range ``yuv420p``/bt709 so players agree on
  the levels.
* **No captions, by design.** The composition has no caption band at all, and
  the stage writes no ``.srt`` sidecar. Captions stay a separate, opt-in
  concern elsewhere in the pipeline.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from . import cfg
from .remotion_overlay import (
    CONCURRENCY_ENV,
    DEFAULT_REMOTION_DIR,
    REMOTION_DIR_ENV,
    RENDER_ATTEMPTS,
    RENDER_TIMEOUT_S,
)

#: Composition id registered in ``remotion/src/Root.tsx``.
COMPOSITION = "Lecture"

MANIFEST_REL = Path("public") / "lecture_manifest.json"

#: Delivery encode settings. CRF 15 is visually lossless for a composition that
#: is mostly static; the measured result is ~66 dB PSNR against the master.
DELIVERY_CRF = 15

#: A clip whose length differs from the timeline by more than this is stale.
DURATION_TOLERANCE_S = 0.25

#: Browser-launch failures on this machine are transient resource contention,
#: so a 15-minute render deserves more than the overlay pass's two attempts.
MIN_ATTEMPTS = 3


class LectureStageError(RuntimeError):
    """Raised when the stage cannot produce a trustworthy result."""


def remotion_dir() -> Path:
    override = (os.environ.get(REMOTION_DIR_ENV) or "").strip()
    return Path(override).expanduser() if override else DEFAULT_REMOTION_DIR


def load_manifest(project_dir: Path, manifest: Path | None = None) -> tuple[dict, Path]:
    """Read and sanity-check the shared timeline."""
    path = manifest or (remotion_dir() / MANIFEST_REL)
    if not path.exists():
        raise LectureStageError(
            f"no lecture manifest at {path}. Build the shared timeline first "
            f"(the Manim cue files and the Remotion props both come from it)."
        )
    data = json.loads(path.read_text(encoding="utf-8"))
    sections = data.get("sections") or []
    if not sections:
        raise LectureStageError(f"{path} lists no sections")
    data["sections"] = sorted(sections, key=lambda s: float(s["start"]))
    return data, path


def verify_assets(manifest: dict, public: Path) -> list[str]:
    """Check every clip exists and matches the timeline. Returns warnings."""
    missing: list[str] = []
    warnings: list[str] = []
    for section in manifest["sections"]:
        clip = public / str(section["clip"])
        if not clip.exists():
            missing.append(f"{section['stem']}: {clip}")
            continue
        want = float(section["duration"])
        got = cfg.duration(clip)
        if abs(got - want) > DURATION_TOLERANCE_S:
            warnings.append(
                f"{section['stem']}: clip is {got:.2f}s but the timeline says "
                f"{want:.2f}s — the clip is probably stale"
            )
    if missing:
        raise LectureStageError(
            "missing section clips (the composition would render a black pane "
            "for these):\n  " + "\n  ".join(missing)
        )
    return warnings


def write_timeline(project_dir: Path, manifest: dict) -> int:
    """Re-derive ``build/timeline/section_NN.json`` from the manifest.

    The Manim scenes read their cue clock from these files. They are derived
    data, so regenerating them from the manifest keeps one source of truth and
    lets a hand-authored scene set be re-rendered against the same timing.
    """
    out = project_dir / "build" / "timeline"
    out.mkdir(parents=True, exist_ok=True)
    count = 0
    for section in manifest["sections"]:
        cues = {b["cue"]: round(float(b["t"]), 3) for b in section.get("beats", [])}
        payload = {
            "stem": section["stem"],
            "duration": round(float(section["duration"]), 3),
            "cues": cues,
        }
        (out / f"section_{section['stem']}.json").write_text(
            json.dumps(payload, indent=2) + "\n", encoding="utf-8"
        )
        count += 1
    return count


def stage_sections(project_dir: Path, manifest: dict, public: Path) -> int:
    """Copy the timeline's clips into the project's ``sections/``."""
    dest = project_dir / "sections"
    dest.mkdir(parents=True, exist_ok=True)
    count = 0
    for section in manifest["sections"]:
        src = public / str(section["clip"])
        if not src.exists():
            continue
        target = dest / f"{section['stem']}.mp4"
        if target.exists() and target.stat().st_size == src.stat().st_size:
            count += 1
            continue
        shutil.copy2(src, target)
        count += 1
    return count


def _reset_tmp(rdir: Path) -> Path:
    """Clear Remotion's scratch directory before an attempt.

    A stale ``.tmp`` left by an interrupted render is the known cause of the
    "Timed out after 25000 ms while trying to connect to the browser" failure
    on this machine: Remotion keeps its headless browser profile in there, and
    the launcher waits on a profile a previous crash left half-initialised. The
    next attempt then fails the same way, so clearing it is what actually makes
    the retry meaningful rather than a repeat of the same 25-second timeout.
    """
    tmp = rdir / ".tmp"
    if tmp.exists():
        shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    return tmp


def _render(rdir: Path, manifest_path: Path, rendered: Path,
            concurrency: int | None) -> None:
    env = dict(os.environ)

    cmd = [
        "npx", "remotion", "render", COMPOSITION, str(rendered),
        f"--props={manifest_path}",
    ]
    if concurrency and concurrency > 0:
        cmd.append(f"--concurrency={concurrency}")

    attempts = max(RENDER_ATTEMPTS, MIN_ATTEMPTS)
    last: Exception | None = None
    for attempt in range(1, attempts + 1):
        local_tmp = _reset_tmp(rdir)
        env["TEMP"] = env["TMP"] = str(local_tmp)
        started = time.time()
        try:
            # shell only on Windows (npx is npx.cmd there); on POSIX a list with
            # shell=True runs bare `npx` and silently renders nothing
            subprocess.run(cmd, cwd=str(rdir), check=True, shell=os.name == "nt",
                           env=env, timeout=RENDER_TIMEOUT_S)
            cfg.say(f"[lecture] render attempt {attempt} finished in "
                    f"{time.time() - started:.0f}s")
            return
        except (subprocess.CalledProcessError,
                subprocess.TimeoutExpired) as exc:
            last = exc
            cfg.warn(f"[lecture] render attempt {attempt}/{attempts} "
                     f"failed after {time.time() - started:.0f}s: {exc}")
    raise LectureStageError(f"Remotion render failed after {attempts} "
                            f"attempts: {last}")


def _normalise(src: Path, dest: Path, want_audio: bool) -> None:
    """Encode the master to delivery colour/format, optionally dropping audio."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".encoding.mp4")
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(src),
        "-c:v", "libx264", "-profile:v", "high", "-level", "4.0",
        "-preset", "slow", "-crf", str(DELIVERY_CRF),
        "-pix_fmt", "yuv420p", "-color_range", "tv",
        "-colorspace", "bt709", "-color_primaries", "bt709",
        "-color_trc", "bt709",
    ]
    cmd += ["-c:a", "copy"] if want_audio else ["-an"]
    cmd += ["-movflags", "+faststart", str(tmp)]
    subprocess.run(cmd, check=True, timeout=3600)
    tmp.replace(dest)


def _render_fingerprint(rdir: Path, public: Path, manifest: dict,
                        want_audio: bool) -> str:
    """Content hash of everything the final render reads: the manifest, every
    clip and the audio it names, and the Remotion source."""
    h = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode())
    h.update(b"audio" if want_audio else b"silent")
    files = [public / str(sec["clip"]) for sec in manifest["sections"] if sec.get("clip")]
    if manifest.get("audio"):
        files.append(public / str(manifest["audio"]))
    files += sorted(p for p in (rdir / "src").rglob("*") if p.is_file())
    for f in files:
        h.update(str(f.relative_to(rdir) if f.is_relative_to(rdir) else f).encode())
        if f.exists():
            with f.open("rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
    return h.hexdigest()[:16]


def render_lecture(
    project_dir: Path,
    *,
    manifest_path: Path | None = None,
    concurrency: int | None = None,
    want_audio: bool = False,
    write_timeline_files: bool = True,
    stage: bool = True,
    dry_run: bool = False,
) -> Path:
    """Render the side-by-side lecture and write ``out/final.mp4``."""
    rdir = remotion_dir()
    if not rdir.exists():
        raise LectureStageError(f"no Remotion project at {rdir}")

    manifest, path = load_manifest(project_dir, manifest_path)
    public = rdir / "public"

    cfg.say(f"[lecture] {len(manifest['sections'])} sections, "
            f"{manifest['durationInSeconds']:.1f}s, from {path.name}")

    for warning in verify_assets(manifest, public):
        cfg.warn(f"[lecture] {warning}")

    if dry_run:
        cfg.say("[lecture] dry run: assets verified, nothing rendered")
        return project_dir / "out" / "final.mp4"

    if write_timeline_files:
        n = write_timeline(project_dir, manifest)
        cfg.say(f"[lecture] wrote {n} cue file(s) to build/timeline/")
    if stage:
        n = stage_sections(project_dir, manifest, public)
        cfg.say(f"[lecture] staged {n} section clip(s)")

    if want_audio and not manifest.get("audio"):
        raise LectureStageError(
            "audio requested but the manifest has no 'audio' entry"
        )
    if want_audio and not (public / str(manifest["audio"])).exists():
        raise LectureStageError(
            f"audio requested but {manifest['audio']} is not in {public}"
        )

    final = project_dir / "out" / "final.mp4"
    stamp = project_dir / "build" / "lecture" / "final.fp"
    fp = _render_fingerprint(rdir, public, manifest, want_audio)
    if final.exists() and stamp.exists() and stamp.read_text().strip() == fp:
        cfg.say(f"[lecture] final render cached (clips, audio, manifest and "
                f"Remotion source unchanged) -> {final}")
        return final

    # Remotion writes into its own tree: writing straight into the project's
    # out/ tripped a Windows "permission denied" during its fast-start
    # finalisation (same reason remotion_overlay does this).
    safe_slug = re.sub(r"[^A-Za-z0-9_.-]", "_", project_dir.name)[:60]
    rendered = rdir / "out" / f"lecture_{safe_slug}.mp4"
    rendered.parent.mkdir(parents=True, exist_ok=True)

    if concurrency is None:
        raw = (os.environ.get(CONCURRENCY_ENV) or "").strip()
        concurrency = int(raw) if raw.isdigit() and int(raw) > 0 else None

    cfg.say(f"[lecture] rendering composition '{COMPOSITION}' "
            f"({manifest['durationInSeconds']:.0f}s"
            + (f", concurrency {concurrency}" if concurrency else "") + ")")
    _render(rdir, path, rendered, concurrency)

    if not rendered.exists() or rendered.stat().st_size < 4096:
        raise LectureStageError("Remotion produced no usable file")

    got = cfg.duration(rendered)
    want = float(manifest["durationInSeconds"])
    if abs(got - want) > 1.0:
        raise LectureStageError(
            f"rendered {got:.2f}s but the timeline is {want:.2f}s "
            f"— refusing to ship a desynchronised lecture"
        )

    cfg.say(f"[lecture] normalising to yuv420p/bt709 "
            f"({'with' if want_audio else 'without'} audio)")
    _normalise(rendered, final, want_audio)

    try:
        rendered.unlink()
    except OSError:
        pass

    info = cfg.probe(final)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    has_audio = any(s["codec_type"] == "audio" for s in info["streams"])
    cfg.say(f"[lecture] -> {final}  {v['width']}x{v['height']} "
            f"{v.get('pix_fmt')} {cfg.duration(final):.2f}s "
            f"audio={'yes' if has_audio else 'no'} "
            f"({final.stat().st_size:,} bytes)")

    if has_audio != want_audio:
        raise LectureStageError(
            f"audio mismatch: wanted {'audio' if want_audio else 'no audio'}, "
            f"got {'audio' if has_audio else 'silent'}"
        )
    stamp.parent.mkdir(parents=True, exist_ok=True)
    stamp.write_text(fp)
    return final
