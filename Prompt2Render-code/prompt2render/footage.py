"""Real-life inserts — composite live footage into the finished programme.

Why this exists
---------------
Manim explains the mechanism; it cannot show the object. A 3–5 s shot of the
actual SSD, RAM stick or router is what makes a lesson feel like it is about
something real. Editing those in by hand after every build does not scale to a
catalogue, and hand edits are lost the next time ``finish`` re-assembles
``out/final.mp4``.

So inserts are a build input, declared once in ``build/footage.json``:

    {
      "version": 1,
      "clips": [
        {"file": "assets/footage/ssd_open.mp4",
         "section": "02", "sentence": 1, "offset": 0.0,
         "duration": 3.5, "fit": "cover", "fade": 0.15}
      ]
    }

An insert is anchored to the narration, not to a raw second, so a retime
moves it with the words it belongs to. ``section`` is the scene stem; the
``sentence`` is 1-based within that section's alignment, matching how the
script reads. ``at`` (absolute programme seconds) is still accepted for
shots that must land on a beat the alignment cannot express.

Compositing contract
--------------------
* the programme audio is untouched -- narration is the clock; inserts are
  muted (produce ambience separately if you want it);
* the base video is re-encoded once (CRF 18, faststart) and chapters and
  metadata are carried over, so a later glass/overlay pass still works;
* like the Remotion overlay, this pass never blocks delivery: a missing
  clip, bad JSON, absent ffmpeg or a failed encode leaves the pre-footage
  ``out/final.mp4`` in place with a warning.

The pre-footage programme is kept as ``out/final_plain.mp4`` for the glass
layout pass, matching that module's own convention.

Validate a manifest without building::

    python -m prompt2render.footage --check "projects/<course>/<lecture>"
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import cfg

__all__ = ["apply", "load_spec", "resolve_times", "validate"]

SPEC_NAME = Path("build") / "footage.json"
VERSION = "footage-1"

#: Default transition into and out of an insert. Long enough to read as a
#: cut rather than a hard frame, short enough not to eat the shot.
_DEFAULT_FADE = 0.15

#: A shot shorter than this cannot register; skip rather than flash.
_MIN_DURATION = 0.4


# ------------------------------------------------------------------ reading --


def load_spec(proj: Path) -> dict | None:
    """The parsed manifest, or None when there is nothing to do.

    A missing file is the normal "no footage" case. Unreadable JSON is a
    warning and a skip -- never a build failure.
    """

    path = Path(proj) / SPEC_NAME

    if not path.is_file():
        return None

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        cfg.warn(f"[footage] cannot read {path}: {exc}")
        return None

    if not isinstance(data, dict):
        cfg.warn(f"[footage] {path} must contain an object with 'clips'")
        return None

    clips = data.get("clips")

    if not isinstance(clips, list) or not clips:
        return None

    return data


def _section_offsets(proj: Path, script) -> dict[str, float]:
    """Absolute programme start of each section, from the master audio map.

    Same sample-offset arithmetic as ``captions._section_offset``; computed
    here rather than imported so this module stays usable without the caption
    stack (and so a caption change cannot silently move footage).
    """

    from . import voice

    amap = voice.audio_map(proj)
    rate = int(amap.get("sample_rate", 0) or 0)

    if rate <= 0:
        raise ValueError("audio_map has no usable sample_rate")

    sections = amap.get("sections") or {}
    offsets: dict[str, float] = {}
    samples = 0

    for section in script.sections:
        info = sections.get(section.stem)

        if info is None:
            raise KeyError(f"audio_map has no section {section.stem}")

        offsets[section.stem] = samples / rate
        samples += int(info.get("samples", 0))

    return offsets


def _sentence_start(proj: Path, stem: str, sentence: int) -> float | None:
    """Start of 1-based ``sentence`` within ``stem``'s alignment, or None."""

    from . import align

    try:
        data = align.load(proj, stem)
    except (Exception, SystemExit):
        return None

    rows = data.get("sentences") or []
    index = int(sentence) - 1

    if index < 0 or index >= len(rows):
        return None

    try:
        return max(0.0, float(rows[index].get("start", 0.0)))
    except (TypeError, ValueError):
        return None


def _probe_duration(path: Path) -> float | None:
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", str(path)],
            capture_output=True, text=True, timeout=30,
        )
        return float(out.stdout.strip())
    except Exception:
        return None


def _probe_size(path: Path) -> tuple[int, int] | None:
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=width,height",
             "-of", "csv=p=0:s=x", str(path)],
            capture_output=True, text=True, timeout=30,
        )
        width, height = out.stdout.strip().split("x")[:2]
        return int(width), int(height)
    except Exception:
        return None


# ----------------------------------------------------------------- resolving --


def resolve_times(proj: Path, script, spec: dict) -> list[dict]:
    """Every clip with a resolved ``at``, ``duration`` and absolute path.

    Entries that cannot be placed are dropped with a warning: one bad row
    must not take the whole layer down. The returned list is ordered by
    ``at`` so the overlay chain is deterministic.
    """

    offsets: dict[str, float] | None = None
    out: list[dict] = []

    for raw in spec.get("clips") or []:
        if not isinstance(raw, dict):
            continue

        name = str(raw.get("file") or "").strip()

        if not name:
            cfg.warn("[footage] clip without a 'file'; skipping")
            continue

        path = Path(name)
        path = path if path.is_absolute() else Path(proj) / path

        if not path.is_file():
            cfg.warn(f"[footage] missing clip {name}; skipping")
            continue

        at = raw.get("at")
        section = str(raw.get("section") or "").strip()
        sentence = raw.get("sentence")

        if at is None and section and sentence is not None:
            if offsets is None:
                try:
                    offsets = _section_offsets(proj, script)
                except (Exception, SystemExit) as exc:
                    cfg.warn(f"[footage] cannot resolve section times: {exc}")
                    return []

            if section not in offsets:
                cfg.warn(f"[footage] unknown section {section!r}; skipping {name}")
                continue

            local = _sentence_start(proj, section, sentence)

            if local is None:
                cfg.warn(
                    f"[footage] section {section} has no sentence {sentence}; "
                    f"skipping {name}"
                )
                continue

            at = offsets[section] + local

        try:
            at = max(0.0, float(at))
        except (TypeError, ValueError):
            cfg.warn(f"[footage] invalid 'at' for {name}; skipping")
            continue

        try:
            offset = max(0.0, float(raw.get("offset", 0.0) or 0.0))
        except (TypeError, ValueError):
            offset = 0.0
        at += offset

        clip_len = _probe_duration(path)

        if clip_len is None or clip_len <= 0:
            cfg.warn(f"[footage] cannot read duration of {name}; skipping")
            continue

        try:
            duration = float(raw["duration"]) if "duration" in raw else clip_len
        except (TypeError, ValueError):
            duration = clip_len

        duration = min(max(_MIN_DURATION, duration), clip_len)

        try:
            fade = max(0.0, float(raw.get("fade", _DEFAULT_FADE)))
        except (TypeError, ValueError):
            fade = _DEFAULT_FADE
        fade = min(fade, duration / 2.0)

        out.append({
            "file": path,
            "name": name,
            "at": at,
            "duration": duration,
            "fade": fade,
            "fit": "contain" if str(raw.get("fit", "cover")).lower() == "contain" else "cover",
            "position": str(raw.get("position", "center")).lower(),
        })

    out.sort(key=lambda row: (row["at"], row["name"]))

    return out


# ---------------------------------------------------------------- compositing --


def _insert_filter(index: int, row: dict, width: int, height: int) -> tuple[str, str]:
    """``(source_chain, label)`` for one insert's video stream."""

    w, h = width, height
    dur = row["duration"]
    fade = row["fade"]
    start = row["at"]

    chain = [
        f"[{index}:v]trim=duration={dur:.3f}",
        "setpts=PTS-STARTPTS",
    ]

    if row["fit"] == "contain":
        y = {
            "top": "0",
            "bottom": "oh-ih",
        }.get(row["position"], "(oh-ih)/2")
        chain.append(
            f"scale={w}:{h}:force_original_aspect_ratio=decrease"
        )
        chain.append(f"pad={w}:{h}:(ow-iw)/2:{y}:black")
    else:
        chain.append(
            f"scale={w}:{h}:force_original_aspect_ratio=increase"
        )
        chain.append(f"crop={w}:{h}")

    if fade > 0:
        chain.append(f"fade=t=in:st=0:d={fade:.3f}")
        chain.append(
            f"fade=t=out:st={max(0.0, dur - fade):.3f}:d={fade:.3f}"
        )

    chain.append(f"setpts=PTS-STARTPTS+{start:.3f}/TB")

    label = f"f{index}"
    return ",".join(chain), f"[{label}]"


def _spec_hash(rows: list[dict]) -> str:
    payload = []

    for row in rows:
        try:
            stat = row["file"].stat()
            stamp = [stat.st_size, int(stat.st_mtime)]
        except OSError:
            stamp = None
        payload.append([
            row["name"], round(row["at"], 3), round(row["duration"], 3),
            round(row["fade"], 3), row["fit"], row["position"], stamp,
        ])

    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:20]


def _stamp(path: Path) -> list | None:
    try:
        stat = path.stat()
        return [stat.st_size, int(stat.st_mtime)]
    except OSError:
        return None


def _state_path(proj: Path) -> Path:
    return Path(proj) / "build" / "footage" / "state.json"


def apply(proj: Path, final: Path) -> Path:
    """Composite ``build/footage.json`` into ``final`` and return the result.

    Returns the input unchanged when there is nothing to do or anything
    fails. The caller (``finish_manim``) treats this as an enhancement.
    """

    proj = Path(proj)
    final = Path(final)

    spec = load_spec(proj)

    if spec is None or not final.is_file():
        return final

    script = _load_script(proj)

    if script is None:
        cfg.warn("[footage] cannot read script.md; skipping inserts")
        return final

    rows = resolve_times(proj, script, spec)

    if not rows:
        return final

    digest = _spec_hash(rows)

    try:
        state = json.loads(_state_path(proj).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}

    if state.get("out") == _stamp(final) and state.get("spec") == digest:
        cfg.say("[footage] current, skipping")
        return final

    size = _probe_size(final)

    if size is None:
        cfg.warn("[footage] cannot read the programme's frame size; skipping")
        return final

    width, height = size
    work = proj / "build" / "footage"
    work.mkdir(parents=True, exist_ok=True)
    tmp = work / "final_footage.mp4"
    plain = proj / "out" / "final_plain.mp4"

    chain: list[str] = []
    current = "[0:v]"

    for index, row in enumerate(rows, start=1):
        source, label = _insert_filter(index, row, width, height)
        chain.append(source)
        out_label = f"[v{index}]"
        end = row["at"] + row["duration"]
        chain.append(
            f"{current}{label}overlay=0:0:eof_action=pass:shortest=0:"
            f"enable='between(t,{row['at']:.3f},{end:.3f})'{out_label}"
        )
        current = out_label

    chain.append(f"{current}format=yuv420p[vout]")
    graph = ";".join(chain)

    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-i", str(final),
        *[arg for row in rows for arg in ("-i", str(row["file"]))],
        "-filter_complex", graph,
        "-map", "[vout]", "-map", "0:a?",
        "-map_metadata", "0", "-map_chapters", "0",
        "-c:v", "libx264", "-crf", "18", "-preset", "fast",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        str(tmp),
    ]

    cfg.say(
        f"[footage] compositing {len(rows)} insert(s) into "
        f"{final.name} ({width}x{height})"
    )

    try:
        _run(cmd, audio_copy=True)
    except Exception as exc:
        cfg.warn(f"[footage] first encode failed ({exc}); retrying with AAC audio")
        try:
            _run(cmd, audio_copy=False)
        except Exception as exc2:
            cfg.warn(f"[footage] skipped: {exc2}")
            tmp.unlink(missing_ok=True)
            return final

    if not tmp.is_file() or tmp.stat().st_size <= 2048:
        cfg.warn("[footage] encoder produced no usable file; keeping the plain programme")
        tmp.unlink(missing_ok=True)
        return final

    try:
        shutil.copy2(final, plain)
        os.replace(tmp, final)
    except OSError as exc:
        cfg.warn(f"[footage] could not replace the programme: {exc}")
        tmp.unlink(missing_ok=True)
        return final

    expected = _probe_duration(plain)
    actual = _probe_duration(final)

    if expected and actual and abs(actual - expected) > 0.25:
        cfg.warn(
            f"[footage] duration drifted {expected:.2f}s -> {actual:.2f}s; "
            "restoring the plain programme"
        )
        shutil.copy2(plain, final)
        return final

    try:
        _state_path(proj).write_text(
            json.dumps({"out": _stamp(final), "spec": digest}, indent=1),
            encoding="utf-8",
        )
    except OSError:
        pass

    cfg.say(f"[footage] wrote {final} ({len(rows)} insert(s))")

    return final


def _run(cmd: list[str], *, audio_copy: bool) -> None:
    audio = ["-c:a", "copy"] if audio_copy else ["-c:a", "aac", "-b:a", "192k"]
    full = cmd[:-1] + audio + [cmd[-1]]
    proc = subprocess.run(full, capture_output=True, text=True)

    if proc.returncode:
        raise RuntimeError((proc.stderr or proc.stdout or "").strip()[-500:])


def _load_script(proj: Path):
    try:
        from . import project

        return project.parse_script(Path(proj) / "script.md")
    except (Exception, SystemExit):
        return None


# ------------------------------------------------------------------- checking --


def validate(proj: Path) -> list[str]:
    """Human-readable problems with a manifest, for ``--check``/CI."""

    proj = Path(proj)
    spec = load_spec(proj)

    if spec is None:
        return [f"no usable {SPEC_NAME} (missing, empty or unreadable)"]

    script = _load_script(proj)

    if script is None:
        return ["cannot read script.md"]

    problems: list[str] = []
    missing: list[str] = []

    for raw in spec.get("clips") or []:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("file") or "").strip()
        if not name:
            continue
        path = Path(name)
        path = path if path.is_absolute() else proj / path
        if not path.is_file():
            missing.append(name)

    rows = resolve_times(proj, script, spec)

    for name in missing:
        problems.append(f"missing clip: {name}")

    if not rows:
        problems.append("no clip could be resolved")
        return problems

    total = _probe_duration(proj / "out" / "final.mp4") or 0.0

    for row in rows:
        where = f"{row['name']} @ {row['at']:.2f}s"
        if total and row["at"] + row["duration"] > total + 0.05:
            problems.append(f"{where}: runs past the end ({total:.1f}s)")

    if not problems:
        print(f"{len(rows)} insert(s) OK")
        for row in rows:
            print(
                f"  {row['at']:7.2f}s  {row['duration']:.2f}s  "
                f"{row['fit']:7s}  {row['name']}"
            )

    return problems


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)

    if not args or args[0] in {"-h", "--help"}:
        print("usage: python -m prompt2render.footage --check <project>")
        return 2

    if args[0] not in {"--check", "check"} or len(args) < 2:
        print("usage: python -m prompt2render.footage --check <project>")
        return 2

    problems = validate(Path(args[1]))

    for problem in problems:
        print(f"FAIL: {problem}")

    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
