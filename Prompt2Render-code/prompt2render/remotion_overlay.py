"""Optional Remotion overlay pass for the finished programme.

Post-finish compositing layer: takes ``out/final.mp4`` (Manim video + master
audio, already assembled by ``finish.finish_manim``) and re-renders it through
the isolated ``remotion/`` project to add word-synced animated captions, a
title chip, and animated emoji emphasis driven by the *same* aligned word
timings the scenes were built against.

Design contract
---------------
* **Opt-in, default off.** Controlled by ``--overlay remotion`` or
  ``P2R_OVERLAY=remotion``. Any other value (including unset) is a no-op.
* **Post-finish, so QC validates the result.** It runs inside the finish
  stage, before ``verifier_manim_final_qc`` / ``verifier_audio`` -- every gate
  runs on the composited ``final.mp4``.
* **Never blocks delivery.** Node missing, render crash, timeout, bad output
  -- each logs a warning and returns the *un-overlayed* ``final.mp4`` so a
  Node outage can never stop a publish.
* **No caption duplication.** The pipeline already reserves the bottom band
  and suppresses in-frame narration captions by default
  (``motion_compiler.hide_narration_captions``), so this band is empty and
  waiting for the producer's captions.

The heavy lifting (word chunking, karaoke highlight, emoji pop) lives in the
Remotion project; this module only turns P2R artifacts into ``props.json``.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import cfg

OVERLAY_ENV = "P2R_OVERLAY"
REMOTION_DIR_ENV = "P2R_REMOTION_DIR"
CONCURRENCY_ENV = "P2R_OVERLAY_CONCURRENCY"

REPO = Path(__file__).resolve().parent.parent
DEFAULT_REMOTION_DIR = REPO / "remotion"

# Keyword -> (emoji asset name, short label). Names must match the
# ``<name>-1x.webm`` files copied into ``remotion/public``.
KEYWORD_EMOJI: dict[str, tuple[str, str]] = {
    "found": ("direct-hit", "Target found"),
    "find": ("direct-hit", "Target"),
    "target": ("direct-hit", "Target"),
    "match": ("check-mark", "Match"),
    "matches": ("check-mark", "Match"),
    "correct": ("check-mark", "Correct"),
    "complete": ("check-mark", "Done"),
    "unsorted": ("construction", "Unsorted!"),
    "arbitrary": ("construction", "Careful"),
    "requirement": ("construction", "Required"),
    "must": ("construction", "Required"),
    "impossible": ("cross-mark", "Impossible"),
    "cannot": ("cross-mark", "Cannot"),
    "error": ("cross-mark", "Error"),
    "wrong": ("cross-mark", "Wrong"),
    "million": ("glowing-star", "Huge scale"),
    "thousand": ("glowing-star", "Scale"),
    "instantly": ("glowing-star", "Instant"),
    "immediately": ("glowing-star", "Instant"),
    "important": ("glowing-star", "Key idea"),
    "key": ("glowing-star", "Key idea"),
    "foundation": ("glowing-star", "Core idea"),
    "fast": ("fire", "Fast"),
    "faster": ("fire", "Fast"),
    "worst": ("fire", "Worst case"),
    "algorithm": ("graduation-cap", "Algorithm"),
    "strategy": ("gear", "Strategy"),
    "divide": ("gear", "Split"),
    "splits": ("gear", "Split"),
    "middle": ("gear", "Midpoint"),
    "iteration": ("gear", "Step"),
}

MIN_EMOJI_GAP = 1.6

#: Cinematic bookends added by the overlay. The intro scrim is deliberately
#: not opaque, so the first Manim beat stays visible underneath it.
INTRO_SECONDS = 5.0
OUTRO_SECONDS = 4.5

DEFAULT_BRAND = {
    "bg1": "#0b1020",
    "bg2": "#131a35",
    "accent": "#ffd54a",
    "text": "#f5f7ff",
    "captionBg": "rgba(8, 12, 26, 0.72)",
}
RENDER_TIMEOUT_S = 3600

#: Quality of the seek-friendly intermediate handed to the compositor. High
#: enough that the extra generation is invisible; see apply_overlay.
OVERLAY_INPUT_CRF = 14

#: Attempts for the Remotion render itself. Its compositor is intermittently
#: unreliable on a long programme, and a retry costs minutes where a
#: regression costs the whole overlay.
RENDER_ATTEMPTS = 2


def _env_float(name: str, default: float) -> float:
    """Non-negative float from the environment, else ``default``."""
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return max(0.0, float(raw))
    except ValueError:
        return default


def _truthy(raw: object) -> bool:
    return str(raw or "").strip().lower() in {"1", "true", "yes", "on", "remotion"}


def resolve_mode(config_value: object = None) -> str:
    """Resolve the overlay mode to ``"remotion"`` or ``"off"``.

    Explicit config (``--overlay``) wins; otherwise the ``P2R_OVERLAY`` env
    var. Unknown values resolve to ``"off"`` -- the safe default is always
    "produce exactly what the pipeline produced before".
    """
    if config_value not in (None, ""):
        return "remotion" if _truthy(config_value) else "off"
    return "remotion" if _truthy(os.environ.get(OVERLAY_ENV)) else "off"


def remotion_dir() -> Path:
    override = os.environ.get(REMOTION_DIR_ENV)
    return Path(override) if override else DEFAULT_REMOTION_DIR


def _node_available(rdir: Path) -> tuple[bool, str]:
    if not (rdir / "package.json").exists():
        return False, f"no Remotion project at {rdir}"
    if not (rdir / "node_modules" / "remotion").exists():
        return False, f"Remotion deps not installed in {rdir} (run `npm install`)"
    if shutil.which("npx") is None:
        return False, "npx/Node is not on PATH"
    return True, ""


def _probe(path: Path) -> dict:
    """Best-effort {duration, fps, width, height} from ffprobe."""
    info = {"duration": 0.0, "fps": 30.0, "width": 1920, "height": 1080}
    try:
        result = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-select_streams", "v:0",
                "-show_entries", "stream=width,height,r_frame_rate:format=duration",
                "-of", "json", str(path),
            ],
            capture_output=True, text=True, check=True, timeout=60,
        )
        data = json.loads(result.stdout or "{}")
        fmt = data.get("format") or {}
        if fmt.get("duration"):
            info["duration"] = float(fmt["duration"])
        streams = data.get("streams") or [{}]
        stream = streams[0] if streams else {}
        if stream.get("width"):
            info["width"] = int(stream["width"])
        if stream.get("height"):
            info["height"] = int(stream["height"])
        rate = stream.get("r_frame_rate") or "30/1"
        if "/" in rate:
            num, den = rate.split("/", 1)
            if float(den or 1) > 0:
                info["fps"] = float(num) / float(den)
    except Exception:
        pass
    return info


def _norm(word: str) -> str:
    return re.sub(r"[^a-z0-9']", "", word.lower())


def _script_title(project_dir: Path) -> str | None:
    script_md = project_dir / "script.md"
    try:
        text = script_md.read_text(encoding="utf-8")
    except OSError:
        return None
    m = re.search(r"^title:\s*(.+)$", text, flags=re.MULTILINE)
    return m.group(1).strip().strip('"') if m else None


def _script_topic(project_dir: Path) -> str | None:
    """The front-matter ``topic:`` line, used as the intro card subtitle."""
    try:
        text = (project_dir / "script.md").read_text(encoding="utf-8")
    except OSError:
        return None
    m = re.search(r"^topic:\s*(.+)$", text, flags=re.MULTILINE)
    if not m:
        return None
    topic = m.group(1).strip().strip('"')
    return topic or None


def _section_titles(project_dir: Path) -> dict[str, tuple[int, str]]:
    """``{stem: (index, title)}`` from the real parser, else the raw headings.

    Falls back to the ``## N - Title`` heading regex so a project whose parser
    would reject it still gets lower-thirds rather than silently losing them.
    """
    try:
        from .project import parse_script

        script = parse_script(project_dir / "script.md")
        return {
            sec.stem: (int(sec.index), str(sec.title))
            for sec in script.sections
        }
    except Exception:
        pass

    try:
        text = (project_dir / "script.md").read_text(encoding="utf-8")
    except OSError:
        return {}

    found: dict[str, tuple[int, str]] = {}
    for m in re.finditer(r"^##\s+(\d+)\s*[-–]\s*(.+?)\s*$", text, flags=re.MULTILINE):
        index = int(m.group(1))
        found[f"{index:02d}"] = (index, m.group(2).strip())
    return found


def _chapters(
    project_dir: Path,
    sections: dict,
    duration: float,
) -> list[dict]:
    """Rebase per-section offsets into global chapter spans for lower-thirds."""
    titles = _section_titles(project_dir)
    ordered = sorted(
        sections.items(),
        key=lambda kv: float((kv[1] or {}).get("start", 0.0)),
    )

    chapters: list[dict] = []
    for position, (stem, info) in enumerate(ordered):
        start = float((info or {}).get("start", 0.0))
        sec_dur = float((info or {}).get("dur", 0.0))

        # Prefer the next section's start as the boundary: it absorbs the
        # inter-section silence that `dur` alone would leave uncovered.
        if position + 1 < len(ordered):
            nxt = ordered[position + 1][1] or {}
            end = float(nxt.get("start", start + sec_dur))
        else:
            end = max(start + sec_dur, duration)
        if end <= start:
            end = start + max(sec_dur, 0.1)

        index, title = titles.get(stem, (position + 1, f"Section {stem}"))
        chapters.append({
            "index": index,
            "stem": stem,
            "title": title,
            "start": round(start, 3),
            "end": round(end, 3),
        })
    return chapters


def build_props(project_dir: Path, duration: float, fps: float) -> dict:
    """Assemble whole-video overlay props from the aligned transcripts.

    Reads ``build/audio_map.json`` for section offsets (global time) and each
    ``build/align/<stem>.json`` for word-level timings, rebasing both onto the
    programme timeline. Missing/partial data degrades gracefully to "fewer
    captions", never to an exception.
    """
    build = project_dir / "build"
    audio_map = {}
    try:
        audio_map = json.loads((build / "audio_map.json").read_text(encoding="utf-8"))
    except Exception:
        audio_map = {}
    sections = audio_map.get("sections") or {}

    captions: list[dict] = []
    events: list[dict] = []
    last_t = -999.0
    last_emoji = ""

    for stem in sorted(sections):
        offset = float((sections.get(stem) or {}).get("start", 0.0))
        align_path = build / "align" / f"{stem}.json"
        if not align_path.exists():
            continue
        try:
            align = json.loads(align_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        for sent in align.get("sentences", []):
            words = []
            for w in sent.get("words") or []:
                ws = float(w["s"]) + offset
                we = float(w["e"]) + offset
                words.append({"w": w["w"], "s": round(ws, 3), "e": round(we, 3)})
                key = _norm(w["w"])
                if key in KEYWORD_EMOJI and ws - last_t >= MIN_EMOJI_GAP:
                    emoji, label = KEYWORD_EMOJI[key]
                    if not (emoji == last_emoji and ws - last_t < MIN_EMOJI_GAP * 1.5):
                        events.append({
                            "emoji": emoji,
                            "at": round(ws, 3),
                            "hold": 1.4,
                            "label": label,
                        })
                        last_t = ws
                        last_emoji = emoji
            if words:
                captions.append({
                    "text": sent.get("text", ""),
                    "start": round(float(sent["start"]) + offset, 3),
                    "end": round(float(sent["end"]) + offset, 3),
                    "words": words,
                })

    chapters = _chapters(project_dir, sections, duration)
    signal_glow_on = os.environ.get(
        "P2R_OVERLAY_SIGNAL_GLOW", ""
    ).strip().lower() in {"1", "true", "yes", "on"}

    return {
        "audio": "p2r_program.m4a",
        "backgroundVideo": "p2r_program.mp4",
        "muteBackground": True,
        "title": _script_title(project_dir),
        "subtitle": _script_topic(project_dir),
        "brand": DEFAULT_BRAND,
        "captions": captions,
        "emoji": events,
        "chapters": chapters,
        "introSeconds": _env_float("P2R_OVERLAY_INTRO_SECONDS", INTRO_SECONDS),
        # Set to 0 when the programme already ends on the branded outro clip,
        # so the film does not close with two different end cards.
        "outroSeconds": _env_float("P2R_OVERLAY_OUTRO_SECONDS", OUTRO_SECONDS),
        # The word timings are still published (other tooling reads them), but
        # the finished programme is delivered without a subtitle bar.
        "showCaptions": os.environ.get("P2R_OVERLAY_CAPTIONS", "").strip().lower()
        in {"1", "true", "yes", "on"},
        "showSignalGlow": signal_glow_on,
        "stagePanels": _signal_glow_panels(chapters) if signal_glow_on else [],
        "signalPulses": _signal_glow_pulses(project_dir, chapters) if signal_glow_on else [],
        "fps": round(float(fps), 3) or 30,
        "durationInSeconds": round(float(duration), 3),
    }


# Cycled per chapter when a project doesn't specify its own stage colours --
# cold blue (power/POST) -> amber (firmware handoff) -> hot white (kernel/OS).
_SIGNAL_GLOW_PALETTE = ["#5ab4ff", "#5ab4ff", "#ffb74a", "#ffffff", "#ffffff"]


def _signal_glow_panels(chapters: list[dict]) -> list[dict]:
    """One glassmorphism stage panel per chapter, labelled from its title."""
    panels = []
    for i, ch in enumerate(chapters):
        accent = _SIGNAL_GLOW_PALETTE[i % len(_SIGNAL_GLOW_PALETTE)]
        panels.append({
            "label": ch["title"],
            "start": ch["start"],
            "end": ch["end"],
            "accent": accent,
        })
    return panels


def _signal_glow_pulses(project_dir: Path, chapters: list[dict]) -> list[dict]:
    """Per-chapter glowing signal paths, hand-authored per project.

    Looked up from ``build/signal_glow_paths.json`` -- a list of
    ``{"path": "<svg d>", "color": "#.."}`` in a 1000x1778 viewBox, one per
    chapter in order. A project with no such file (most of them) simply gets
    no pulses; the stage panels still render on their own.
    """
    paths_file = project_dir / "build" / "signal_glow_paths.json"
    try:
        raw = json.loads(paths_file.read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(raw, list):
        return []

    pulses = []
    for i, ch in enumerate(chapters):
        if i >= len(raw):
            break
        entry = raw[i] or {}
        path = entry.get("path")
        if not path:
            continue
        color = entry.get("color") or _SIGNAL_GLOW_PALETTE[i % len(_SIGNAL_GLOW_PALETTE)]
        pulses.append({
            "path": path,
            "start": ch["start"],
            "end": ch["end"],
            "color": color,
        })
    return pulses


def _log_say(msg: str) -> None:
    try:
        cfg.say(msg)
    except Exception:
        print(msg)


def _log_warn(msg: str) -> None:
    try:
        cfg.warn(msg)
    except Exception:
        print(msg, file=sys.stderr)


def apply_overlay(
    project_dir: Path,
    final_mp4: Path,
    mode: str = "off",
) -> Path:
    """Composite the Remotion overlay onto ``final_mp4`` (in place).

    Returns ``final_mp4`` unchanged on success *or* on any failure -- callers
    never need to branch on the outcome.
    """
    if mode != "remotion":
        return final_mp4

    # Remotion renders with cwd = the Remotion project, so a relative output
    # path would resolve there instead of the caller's tree. Everything this
    # function hands to Node must be absolute.
    project_dir = Path(project_dir).resolve()
    final_mp4 = Path(final_mp4).resolve()

    rdir = remotion_dir().resolve()
    ok, why = _node_available(rdir)
    if not ok:
        _log_warn(f"[overlay] skipped (remotion unavailable): {why}")
        return final_mp4

    if shutil.which("ffmpeg") is None:
        _log_warn("[overlay] skipped: ffmpeg is not on PATH")
        return final_mp4

    try:
        info = _probe(final_mp4)
        duration = info["duration"] or 0.0
        if duration <= 0:
            _log_warn("[overlay] skipped: could not determine final duration")
            return final_mp4

        public = rdir / "public"
        public.mkdir(parents=True, exist_ok=True)

        program = public / "p2r_program.mp4"

        # Hand the compositor a seek-friendly intermediate instead of a copy.
        # Remotion extracts background frames by seeking, and on a
        # concatenated programme -- whose stream copy keeps each section's own
        # keyframe spacing (measured: 25/28/83/98/110/116/135/150 frames apart)
        # -- its Rust compositor intermittently dies with "No frame found at
        # position N" (3 of 6 runs, at frames 91 / 2671, with clean PTS and a
        # full-decode pass). Re-encoding with a keyframe every second and no
        # B-frames makes any frame reachable in one step. The programme's own
        # PTS is already an exact 1/30 grid, so this is purely about seek
        # indexability, not timing.
        fps_int = max(1, int(round(float(info["fps"]) or 30.0)))
        subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", str(final_mp4),
                "-map", "0:v:0", "-map", "0:a:0?",
                "-c:v", "libx264", "-preset", "veryfast",
                "-crf", str(OVERLAY_INPUT_CRF),
                "-pix_fmt", "yuv420p",
                "-g", str(fps_int), "-bf", "0",
                "-c:a", "copy", "-movflags", "+faststart",
                str(program),
            ],
            check=True, timeout=1800,
        )

        audio = public / "p2r_program.m4a"
        subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", str(final_mp4), "-vn", "-c:a", "aac", "-b:a", "192k",
                str(audio),
            ],
            check=True, timeout=300,
        )

        props = build_props(project_dir, duration, info["fps"])
        props_path = public / "props.json"
        props_path.write_text(json.dumps(props, indent=2), encoding="utf-8")

        # Render inside the Remotion project's own tree (its out/ is a known
        # writable, AV-tolerated location) and move the result onto the
        # programme from Python. Writing straight into the project's out/
        # tripped a Windows "permission denied" during Remotion's fast-start
        # finalisation on this machine.
        safe_slug = re.sub(r"[^A-Za-z0-9_.-]", "_", project_dir.name)
        rendered = rdir / "out" / f"p2r_overlay_{safe_slug}.mp4"
        rendered.parent.mkdir(parents=True, exist_ok=True)

        env = dict(os.environ)
        local_tmp = rdir / ".tmp"
        local_tmp.mkdir(parents=True, exist_ok=True)
        env["TEMP"] = env["TMP"] = str(local_tmp)

        cmd = [
            "npx", "remotion", "render", "Overlay", str(rendered),
            f"--props={props_path}",
        ]

        # A long programme drives the compositor hard: at the default 8x on a
        # 5.7-minute 1080p source this render died at frame 2671/10221 with
        # "No frame found at position ..." -- the same range re-rendered alone
        # without error, so it is resource contention, not a bad frame.
        # P2R_OVERLAY_CONCURRENCY=4 trades a little wall-clock for a render
        # that finishes.
        concurrency = os.environ.get(CONCURRENCY_ENV, "").strip()
        if concurrency.isdigit() and int(concurrency) > 0:
            cmd.append(f"--concurrency={int(concurrency)}")

        _log_say(
            f"[overlay] rendering {duration:.1f}s overlay "
            f"({len(props['captions'])} caption blocks, "
            f"{len(props['emoji'])} emoji)..."
        )

        # Retry the render itself. A compositor failure is worth a second
        # attempt: the whole overlay is only lost if the last one fails too.
        last_error: Exception | None = None
        for attempt in range(1, RENDER_ATTEMPTS + 1):
            try:
                subprocess.run(
                    cmd, cwd=str(rdir), check=True, shell=os.name == "nt", env=env,
                    timeout=RENDER_TIMEOUT_S,
                )
                last_error = None
                break
            except (subprocess.CalledProcessError,
                    subprocess.TimeoutExpired) as exc:
                last_error = exc
                _log_warn(
                    f"[overlay] render attempt {attempt}/{RENDER_ATTEMPTS} "
                    f"failed: {exc}"
                )

        if last_error is not None:
            raise last_error

        if not rendered.exists() or rendered.stat().st_size < 1024:
            _log_warn("[overlay] skipped: render produced no usable file")
            return final_mp4

        shutil.copy2(rendered, final_mp4)
        try:
            rendered.unlink()
        except OSError:
            pass
        _log_say(f"[overlay] composited -> {final_mp4.name}")
        return final_mp4

    except subprocess.TimeoutExpired:
        _log_warn("[overlay] skipped: remotion render timed out")
        return final_mp4
    except subprocess.CalledProcessError as exc:
        _log_warn(f"[overlay] skipped: remotion render failed ({exc})")
        return final_mp4
    except Exception as exc:  # noqa: BLE001 -- never block delivery
        _log_warn(f"[overlay] skipped: {exc!r}")
        return final_mp4
