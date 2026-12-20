"""Shared configuration, paths, subprocess helpers, and encoder selection.

All stages that produce clips intended for concat must use the same VOPTS vector.
GPU encoding is selected only after a real NVENC probe succeeds; otherwise the
pipeline falls back to libx264.
"""

from __future__ import annotations

import contextlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


IS_WINDOWS = platform.system() == "Windows"


def _ensure_stdio_utf8() -> None:
    """Make console output Unicode-tolerant (Windows cp1252 crashes).

    Production crash: the harness died with
    ``UnicodeEncodeError: 'charmap' codec can't encode '\\u03a3'`` while
    printing a Manim validator message containing a Sigma. The default
    Windows console encoding (cp1252) cannot represent it, and a single
    unprintable character killed an hours-long run. Reconfiguring stdio
    to UTF-8 with replacement keeps every log line printable; file
    artifacts were always UTF-8 and are untouched.
    """
    for stream_name in ("stdout", "stderr"):
        try:
            stream = getattr(sys, stream_name, None)
            if stream is not None and hasattr(stream, "reconfigure"):
                try:
                    stream.reconfigure(encoding="utf-8", errors="replace")
                except Exception:
                    pass
        except Exception:
            pass


_ensure_stdio_utf8()

def _ensure_on_path(binary: str, candidates: list[Path]) -> None:
    """Prepend the first candidate dir containing ``binary`` to PATH.

    The old code only looked at ``sys.prefix/Scripts``, so running with a
    system interpreter silently missed the project's ``.venv`` tools and
    every Manim re-render failed with "missing required tool(s): manim".
    Search the active env first, then the repo's own ``.venv``.
    """
    if shutil.which(binary) is not None:
        return
    for cand in candidates:
        try:
            if cand.exists():
                os.environ["PATH"] = (
                    str(cand) + os.path.pathsep + os.environ.get("PATH", "")
                )
                if shutil.which(binary) is not None:
                    return
        except OSError:
            continue


if shutil.which("manim") is None:
    _scripts = "Scripts" if IS_WINDOWS else "bin"
    _ensure_on_path("manim", [
        Path(sys.prefix) / _scripts,
        # ROOT is defined below; resolve lazily to keep import order stable.
        Path(__file__).resolve().parent.parent / ".venv" / _scripts,
    ])


def manim_cmd() -> list[str]:
    """Argv prefix that launches Manim regardless of PATH/interpreter.

    Prefers the ``manim`` console script; falls back to
    ``sys.executable -m manim`` when only the package is installed
    (e.g. a system interpreter without the venv's Scripts dir on PATH).
    """
    exe = shutil.which("manim")
    if exe is not None:
        return [exe]
    try:
        import manim  # noqa: F401
        return [sys.executable, "-m", "manim"]
    except ImportError:
        return ["manim"]

if IS_WINDOWS and shutil.which("ffmpeg") is None:
    winget_pkg = Path(os.path.expanduser("~")) / "AppData" / "Local" / "Microsoft" / "WinGet" / "Packages"
    if winget_pkg.exists():
        for p in winget_pkg.glob("**/ffmpeg.exe"):
            p_dir = str(p.parent)
            if p_dir not in os.environ.get("PATH", ""):
                os.environ["PATH"] = p_dir + os.path.pathsep + os.environ.get("PATH", "")
            break

ROOT = Path(__file__).resolve().parent.parent


def _blender_install_candidates() -> list[Path]:
    """Well-known Blender install locations, newest version first."""
    cands: list[Path] = [ROOT / "build" / "blender" / "blender-4.2.0-windows-x64" / "blender.exe"]
    bases: list[Path] = []
    if IS_WINDOWS:
        for env_key in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            base = os.environ.get(env_key, "").strip()
            if base:
                bases.append(Path(base) / "Blender Foundation")
    else:
        cands.append(Path("/Applications/Blender.app/Contents/MacOS/Blender"))
        cands.append(Path("/usr/local/bin/blender"))
        cands.append(Path("/usr/bin/blender"))
        cands.append(Path("/snap/bin/blender"))
    for base in bases:
        try:
            if not base.is_dir():
                continue
            installs = sorted((d for d in base.iterdir() if d.is_dir()),
                              key=lambda d: d.name, reverse=True)
        except OSError:
            continue
        for d in installs:
            exe = d / "blender.exe"
            if exe.is_file():
                cands.append(exe)
    return cands


def blender_cmd() -> list[str]:
    """Blender executable (list form) or ``[]`` when genuinely absent.

    Order: ``$P2R_BLENDER_CMD`` / ``$P2R_BLENDER_EXE`` pin, PATH, the
    portable ``build/blender`` copy, then standard install locations
    (``C:\\Program Files\\Blender Foundation\\Blender *`` on Windows,
    /Applications on macOS, /usr|/snap on Linux) newest first.
    """
    pin = (os.environ.get("P2R_BLENDER_CMD", "").strip()
           or os.environ.get("P2R_BLENDER_EXE", "").strip())
    if pin:
        return [pin]
    found = shutil.which("blender")
    if not found:
        for cand in _blender_install_candidates():
            try:
                if cand.is_file():
                    found = str(cand)
                    break
            except OSError:
                continue
    return [found] if found else []


def blender_engine(default: str = "cycles") -> str:
    """Render engine name; unknown engines degrade loudly to the default."""
    raw = os.environ.get("P2R_BLENDER_ENGINE", "").strip().lower()
    if raw in ("cycles", "eevee", "workbench"):
        return raw
    if raw:
        print(f"[prompt2render] ! P2R_BLENDER_ENGINE={raw!r} unsupported; "
              f"using {default!r}", flush=True)
    return default


_BLENDER_QUALITY_SAMPLES = {"draft": 8, "preview": 24, "final": 64,
                            "cinematic": 128}


def blender_samples(quality: str = "preview") -> int:
    """Cycles samples for a quality tier; $P2R_BLENDER_SAMPLES wins."""
    override = os.environ.get("P2R_BLENDER_SAMPLES", "").strip()
    if override:
        try:
            return max(1, int(override))
        except ValueError:
            pass
    return _BLENDER_QUALITY_SAMPLES.get(
        str(quality or "preview").strip().lower(),
        _BLENDER_QUALITY_SAMPLES["preview"])


def blender_device() -> str:
    """Render device: $P2R_BLENDER_DEVICE, else gpu when the probe sees one."""
    raw = os.environ.get("P2R_BLENDER_DEVICE", "").strip().lower()
    if raw in ("cpu", "gpu"):
        return raw
    return "gpu" if blender_gpu_available() else "cpu"


def blender_threads() -> int:
    """CPU threads per Blender frame (0 = Blender decides)."""
    return env_int("P2R_BLENDER_THREADS", 0)


def blender_timeout() -> int:
    """Per-render wall-clock budget in seconds."""
    return env_int("P2R_BLENDER_TIMEOUT", 900)


_blender_version_cache: dict[str, str | None] = {}


def blender_version() -> str | None:
    """Blender version string ('5.2.0') or None; one --version call cached."""
    pin = (os.environ.get("P2R_BLENDER_CMD", "").strip()
           or os.environ.get("P2R_BLENDER_EXE", "").strip())
    key = pin or "\0"
    if key in _blender_version_cache:
        return _blender_version_cache[key]
    version: str | None = None
    cmd = [pin] if pin else blender_cmd()
    if cmd:
        try:
            proc = subprocess.run([cmd[0], "--version"], capture_output=True,
                                  text=True, encoding="utf-8", errors="replace",
                                  timeout=30)
            for line in (proc.stdout or "").splitlines():
                parts = line.strip().split()
                if len(parts) >= 2 and parts[0].lower() == "blender":
                    version = parts[1]
                    break
        except Exception:
            version = None
    _blender_version_cache[key] = version
    return version


_blender_gpu: bool | None = None
_blender_gpu_error: str | None = None


def _blender_gpu_probe() -> tuple[bool, str]:
    """Ask Blender for compute devices once; (available, detail)."""
    cmd = blender_cmd()
    if not cmd:
        return False, "blender not installed"
    script = (
        "import sys\n"
        "ok = False\n"
        "detail = ''\n"
        "try:\n"
        "    import bpy\n"
        "    prefs = bpy.context.preferences.addons['cycles'].preferences\n"
        "    for ctype in ('OPTIX', 'CUDA', 'HIP', 'METAL', 'ONEAPI'): \n"
        "        try:\n"
        "            prefs.compute_device_type = ctype\n"
        "        except Exception:\n"
        "            continue\n"
        "        prefs.get_devices_for_type(ctype)\n"
        "        devices = [d for d in prefs.devices if d.type == ctype]\n"
        "        if devices:\n"
        "            ok = True\n"
        "            detail = ctype + ': ' + ', '.join(d.name for d in devices)\n"
        "            break\n"
        "    if not ok:\n"
        "        detail = 'no GPU compute device found'\n"
        "except Exception as exc:\n"
        "    detail = str(exc)\n"
        "print('P2R_GPU ' + ('1' if ok else '0') + ' ' + detail)\n"
    )
    try:
        proc = subprocess.run([cmd[0], "-b", "--factory-startup",
                               "--python-expr", script],
                              capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=120)
        for line in (proc.stdout or "").splitlines():
            if line.startswith("P2R_GPU "):
                parts = line.split(" ", 2)
                ok = parts[1] == "1"
                return ok, (parts[2] if len(parts) > 2 else "")
        return False, f"probe returned no marker (rc={proc.returncode})"
    except Exception as exc:
        return False, f"probe failed: {exc}"


def blender_gpu_available() -> bool:
    """Memoised GPU-compute probe; logged once, answered from memory after."""
    global _blender_gpu, _blender_gpu_error
    if _blender_gpu is None:
        _blender_gpu, _blender_gpu_error = _blender_gpu_probe()
        print(f"[prompt2render] blender GPU: "
              f"{'yes' if _blender_gpu else 'no'} ({_blender_gpu_error})",
              flush=True)
    return _blender_gpu

PROJECTS = ROOT / "projects"
MODELS = ROOT / "models"


# ---------------------------------------------------------------- video ----

def _env_int_early(key: str, default: int) -> int:
    """Read an int from the environment before the env helpers exist.

    Needed because the delivery resolution is a module constant read by
    ``encode``, ``visuals``, ``qc`` and ``captions``, while ``env_int`` is
    defined further down this file.  A real process environment variable is
    visible here; ``.env`` is not, because ``load_env`` runs from ``main()``
    long after import.
    """
    raw = os.environ.get(key)

    if raw is None or not raw.strip():
        return default

    try:
        return int(float(raw))
    except ValueError:
        sys.exit(
            f"[prompt2render] {key} must be a number, got {raw!r}"
        )


#: Delivery resolution.  Overridable per environment (``P2R_WIDTH`` /
#: ``P2R_HEIGHT`` / ``P2R_FPS``) so one project can ship 720p while others stay
#: 1080p.  Every stage that scales a clip or gates the container reads these,
#: so they must agree -- and a Manim render at a lower quality preset must
#: match, or ``visuals.normalise`` silently upscales it back.
WIDTH = _env_int_early("P2R_WIDTH", 1920)
HEIGHT = _env_int_early("P2R_HEIGHT", 1080)
FPS = _env_int_early("P2R_FPS", 30)
CRF = "20"

#: Delivery floor for ``qc._gate_container``, in bits per pixel per frame
#: (video bitrate / (width * height * fps)). Deliberately a *normalised* unit
#: so one number stays meaningful at 720p, 1080p and 4K -- a fixed Mbps floor
#: would be far too lenient at 4K and far too strict at 720p.
#:
#: Calibration: a real shipped build measured ~1.03 Mbps at 1920x1080x30, i.e.
#: 0.0166, and that was a mostly-static diagram video which YouTube re-encodes
#: into visible banding on the dark background. Ordinary 1080p30 H.264 at a
#: comfortable CRF sits around 0.06-0.15. 0.05 flags "this will not survive
#: re-encoding" without failing legitimately efficient encodes.
MIN_BITS_PER_PIXEL_FRAME = 0.05

# One encoder vector for all clips that will later be concatenated with
# -c copy. Do not change this independently in individual stages.
# Delivery bitrate floor. Mostly-static diagram video compresses to ~0.003
# bits/pixel/frame under CRF alone, and YouTube's re-encode then bands the dark
# background (qc 'container' gate). A constant-bitrate floor at YouTube's own
# 1080p SDR recommendation keeps every clip above MIN_BITS_PER_PIXEL_FRAME.
# Set P2R_DELIVERY_BITRATE=off to fall back to pure CRF.
DELIVERY_BITRATE = os.environ.get("P2R_DELIVERY_BITRATE", "8M")

if DELIVERY_BITRATE.lower() in ("", "off", "0", "crf"):
    VOPTS = [
        "-c:v", "libx264",
        "-crf", CRF,
        "-preset", "veryfast",
        "-pix_fmt", "yuv420p",
        "-r", str(FPS),
        "-g", str(FPS * 5),
        "-x264-params", "scenecut=0",
    ]
else:
    _br_k = int(float(DELIVERY_BITRATE.rstrip("Mm")) * 1000) if DELIVERY_BITRATE[-1:] in "Mm" else int(DELIVERY_BITRATE.rstrip("Kk"))
    VOPTS = [
        "-c:v", "libx264",
        "-b:v", f"{_br_k}k",
        "-minrate", f"{_br_k}k",
        "-maxrate", f"{_br_k}k",
        "-bufsize", f"{_br_k * 2}k",
        "-preset", "veryfast",
        "-pix_fmt", "yuv420p",
        "-r", str(FPS),
        "-g", str(FPS * 5),
        "-x264-params", "scenecut=0:nal-hrd=cbr:force-cfr=1",
    ]

# Fast preview only. Preview clips must never be mixed with final libx264
# clips in a concat-copy operation.
VOPTS_PREVIEW = [
    "-c:v", "h264_nvenc",
    "-preset", "p1",
    "-cq", "28",
    "-pix_fmt", "yuv420p",
    "-r", str(FPS),
    "-g", str(FPS * 5),
    "-bf", "0",
]

VOPTS_PREVIEW_CPU = [
    "-c:v", "libx264",
    "-preset", "ultrafast",
    "-crf", "28",
    "-pix_fmt", "yuv420p",
    "-r", str(FPS),
    "-g", str(FPS * 5),
    "-x264-params", "scenecut=0",
]

# Conservative NVENC final vector. The probe below uses these same encoder
# settings so "GPU available" means the settings we actually intend to use
# can open successfully, rather than merely proving that ffmpeg was compiled
# with NVENC support.
VOPTS_GPU = [
    "-c:v", "h264_nvenc",
    "-preset", "p4",
    "-profile:v", "main",
    "-rc", "vbr",
    "-cq", "21",
    "-b:v", "0",
    "-pix_fmt", "yuv420p",
    "-r", str(FPS),
    "-g", str(FPS * 5),
    "-bf", "0",
]


# ---------------------------------------------------------------- audio ----

AUDIO_SR = 48000
TTS_SR = 24000
AAC_BITRATE = "192k"
LUFS = -14.0
TRUE_PEAK = -1.5
LRA = 9.0

#: Channels for the *delivered* programme. Synthesis, per-section PCM, the
#: aligned previews and the measured master stay mono -- that is the shape all
#: the sample-exact timing arithmetic in voice.py/align.py assumes, and
#: doubling it internally would be pure cost. Only the file that leaves the
#: pipeline is upmixed, via ``voice._upmix_args()``.
#:
#: 2 is not cosmetic: a mono master plays ~3 dB quieter and narrower on
#: YouTube (which folds mono into the centre) and, more concretely, it is a
#: different channel layout from ``assets/brand/outro.mp4`` (which is stereo),
#: so ``finish._concat_audio`` was concatenating mismatched layouts
#: whenever the branded outro was enabled.
DELIVERY_CHANNELS = 2


# ------------------------------------------------------------- timing -----

PAUSE_SENTENCE_MS = 320
PAUSE_QUESTION_MS = 380
PAUSE_CLAUSE_MS = 120
PAUSE_PARAGRAPH_MS = 650
VISUAL_LEAD_MS = 120


# ------------------------------------------------------------- captions ---

CAPTION_LINE = 42
CAPTION_LINES = 2
CAPTION_MIN_S = 0.833
CAPTION_MAX_S = 7.0
CAPTION_CPS = 20.0

#: Burn-in style defaults (ASS override values). The burn was previously a
#: hardcoded literal in finish._brand_with_burn, so font, size, colours,
#: outline and vertical position were all unchangeable without editing code.
CAPTION_SIZE = 22
CAPTION_COLOUR = "&HFFFFFF&"          # opaque white (ASS is &HAABBGGRR&)
CAPTION_OUTLINE_COLOUR = "&H80000000&"  # 50% black
CAPTION_OUTLINE = 1
CAPTION_BACK_COLOUR = "&H80000000&"     # used by BorderStyle=3 (opaque box)
#: 1 = outline + drop shadow, 3 = opaque box behind the text. 3 is the
#: default because captions sit over diagrams, not over sky.
CAPTION_BORDER_STYLE = 3
CAPTION_MARGIN_V = 40                   # px from the bottom of the frame

#: Characters that would break the ffmpeg filtergraph or the ASS override
#: block: quotes end the filtergraph's quoted argument, ``:`` and ``,``
#: separate override fields, and ``\`` starts an escape.
_ASS_UNSAFE = re.compile(r"['\\:,\r\n]")


def _ass_safe(value: str, name: str, default: str) -> str:
    """Strip anything that would break the filtergraph, loudly."""
    raw = str(value)
    cleaned = _ASS_UNSAFE.sub("", raw).strip()

    if cleaned != raw:
        warn(
            f"{name}: removed characters that cannot appear in an ASS "
            f"style value ({raw!r} -> {cleaned!r})"
        )

    return cleaned or default


def _ass_colour(value: str, name: str, default: str) -> str:
    """Validate an ``&HAABBGGRR&`` colour, falling back with a warning."""
    raw = str(value or "").strip()
    if not raw:
        return default

    body = raw.strip("&")
    if body[:1].upper() == "H":
        body = body[1:]

    if not re.fullmatch(r"[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?", body):
        warn(
            f"{name}: {raw!r} is not an ASS colour (&HAABBGGRR& or "
            f"&HBBGGRR&); using {default}"
        )
        return default

    return f"&H{body.upper()}&"


def caption_style() -> str:
    """The ``force_style`` block for burned-in captions.

    Every field is overridable from the environment, mirroring what
    MoneyPrinterTurbo's UI exposes for subtitles (font, size, colour,
    outline, position). Values are validated rather than interpolated: a
    malformed colour or an embedded quote would otherwise break the
    filtergraph and fail the whole build at the last stage.
    """
    font = _ass_safe(env_str("P2R_CAPTION_FONT", CAPTION_FONT), "P2R_CAPTION_FONT", CAPTION_FONT)
    size = max(6, min(120, env_int("P2R_CAPTION_SIZE", CAPTION_SIZE)))
    outline = max(0, min(10, env_int("P2R_CAPTION_OUTLINE", CAPTION_OUTLINE)))
    border = env_int("P2R_CAPTION_BORDER_STYLE", CAPTION_BORDER_STYLE)
    if border not in (1, 3):
        warn(
            f"P2R_CAPTION_BORDER_STYLE: {border!r} is not 1 (outline) or "
            f"3 (opaque box); using {CAPTION_BORDER_STYLE}"
        )
        border = CAPTION_BORDER_STYLE
    margin_v = max(0, min(1000, env_int("P2R_CAPTION_MARGIN_V", CAPTION_MARGIN_V)))

    fields = [
        f"FontName={font}",
        f"FontSize={size}",
        "PrimaryColour=" + _ass_colour(
            env_str("P2R_CAPTION_COLOUR", CAPTION_COLOUR),
            "P2R_CAPTION_COLOUR",
            CAPTION_COLOUR,
        ),
        "OutlineColour=" + _ass_colour(
            env_str("P2R_CAPTION_OUTLINE_COLOUR", CAPTION_OUTLINE_COLOUR),
            "P2R_CAPTION_OUTLINE_COLOUR",
            CAPTION_OUTLINE_COLOUR,
        ),
        "BackColour=" + _ass_colour(
            env_str("P2R_CAPTION_BACK_COLOUR", CAPTION_BACK_COLOUR),
            "P2R_CAPTION_BACK_COLOUR",
            CAPTION_BACK_COLOUR,
        ),
        f"BorderStyle={border}",
        f"Outline={outline}",
        f"MarginV={margin_v}",
    ]

    return ",".join(fields)


# ------------------------------------------------------- stills camera ----
#
# A slow push-in on every still clip. This is the cheapest change that turns a
# slide into a *shot*: it needs no LLM and no re-render (the PNGs are
# unchanged), only an extra ffmpeg filter -- and it incidentally lifts the
# delivered bitrate, because a picture that changes every frame cannot
# compress away the way a frozen one does. A real shipped build measured
# 1.03 Mbps at 1080p30 (~0.017 bits/pixel/frame), which YouTube re-encodes
# into banding on the dark background.
#
# Amplitude is deliberately small. 3-7% over a 1.5-12 second hold reads as
# "shot with intent"; more reads as a screensaver and starts cropping content
# the layout audit already certified as in-bounds. The move is also clamped
# for short clips, so a 1.1s reveal does not visibly lurch.
STILL_ZOOM_MIN = 1.03
STILL_ZOOM_MAX = 1.07
#: Fraction of the available pannable slack to travel; 0 is a pure push-in.
STILL_DRIFT = 0.35
#: Upscale headroom applied before zoompan. zoompan works in integer pixels,
#: so zooming a 1920px frame by 1.04 rounds to visible steps; 2x removes it.
#: Only enabled when the encode is already re-encoding every clip, which it is.
STILL_ZOOM_SUPERSAMPLE = 2


def still_motion_enabled() -> bool:
    """Whether stills get a camera move (``P2R_STILL_MOTION=0`` disables)."""
    raw = os.environ.get("P2R_STILL_MOTION", "").strip().lower()
    return raw not in ("0", "false", "no", "off")


def caption_line() -> int:
    """Max characters per caption line (``P2R_CAPTION_LINE`` overrides)."""
    return env_int("P2R_CAPTION_LINE", CAPTION_LINE)


def caption_lines() -> int:
    """Max lines per caption card (``P2R_CAPTION_LINES`` overrides)."""
    return env_int("P2R_CAPTION_LINES", CAPTION_LINES)


def caption_min_s() -> float:
    """Min seconds per caption card (``P2R_CAPTION_MIN_S`` overrides)."""
    return env_float("P2R_CAPTION_MIN_S", CAPTION_MIN_S)


def caption_max_s() -> float:
    """Max seconds per caption card (``P2R_CAPTION_MAX_S`` overrides)."""
    return env_float("P2R_CAPTION_MAX_S", CAPTION_MAX_S)


def caption_cps() -> float:
    """Target characters-per-second (``P2R_CAPTION_CPS`` overrides)."""
    return env_float("P2R_CAPTION_CPS", CAPTION_CPS)

CAPTION_FONT = "Arial" if IS_WINDOWS else "DejaVu Sans"

_FONT_CANDIDATES = (
    r"C:\Windows\Fonts\arial.ttf",
    r"C:\Windows\Fonts\segoeui.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/TTF/DejaVuSans.ttf",
    "/Library/Fonts/Arial.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
)


def font_file() -> str | None:
    """Return an existing TTF/TTF-compatible font path, if available."""
    for candidate in _FONT_CANDIDATES:
        if Path(candidate).exists():
            return candidate
    return None


def filter_path(p: Path | str) -> str:
    """Quote and escape a filesystem path for an FFmpeg filtergraph.

    Single quotes use the documented backslash escape (``\\'``). Note:
    the loudnorm ``stats_file`` option demonstrably swallows every inline
    quote encoding on ffmpeg 9 (two rounds of quote removal), so code that
    needs a stats file beside an apostrophe path must write it to a temp
    dir instead (see ``voice._measure``) -- this helper cannot fix that
    case, it only keeps the common cases (subtitles, whisper, drawtext)
    correct.
    """
    value = str(p).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")
    return f"'{value}'"


def drawtext_font_arg() -> str:
    """Return the escaped fontfile= fragment for FFmpeg drawtext."""
    font = font_file()
    if not font:
        return ""
    return f"fontfile={filter_path(font)}:"


# ------------------------------------------------------------------ env ----

def load_env(path: Path | None = None) -> None:
    """Minimal .env loader without requiring python-dotenv at import time.

    Duplicate keys are reported rather than silently resolved. The loader
    has always been first-wins (``os.environ.setdefault``), which turns two
    lines with the same name into a trap: this repository's own ``.env``
    declared ``P2R_TTS_BACKEND`` twice, ``kokoro`` (free, local) at line 12
    and ``gemini`` (paid, per-character) at line 57. Reordering those two
    lines -- an edit with no visible effect on anything else -- silently
    switches narration to a paid backend and starts a bill.

    A conflict is fatal only under ``P2R_STRICT_ENV=1``; by default it is a
    loud warning naming both line numbers and the winning value, so an
    existing working setup keeps working while the mistake stays visible.
    """
    path = path or (ROOT / ".env")
    if not path.exists():
        return

    seen: dict[str, tuple[int, str]] = {}
    conflicts: list[str] = []

    for number, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        line = line.strip()
        if (
            not line
            or line.startswith("#")
            or "=" not in line
        ):
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")

        previous = seen.get(key)

        if previous is not None and previous[1] != value:
            conflicts.append(
                f"{key}: line {previous[0]} = {previous[1]!r} "
                f"vs line {number} = {value!r}"
            )

        seen.setdefault(key, (number, value))

        os.environ.setdefault(
            key,
            value,
        )

    if conflicts:
        detail = "; ".join(conflicts)
        message = (
            f"duplicate keys in {path.name} with conflicting values â€” "
            f"the FIRST declaration wins ({detail}). Delete the duplicate "
            "line, or it will silently change behaviour when the file is "
            "reordered."
        )

        if env_bool("P2R_STRICT_ENV", False):
            sys.exit(f"[prompt2render] {message}")

        warn(message)


def env_float(key: str, default: float) -> float:
    raw = os.environ.get(key)

    if raw is None or not raw.strip():
        return default

    try:
        return float(raw)
    except ValueError:
        sys.exit(
            f"[prompt2render] {key} must be a number, "
            f"got {raw!r}"
        )


def env_int(key: str, default: int) -> int:
    return int(env_float(key, default))


def env_bool(key: str, default: bool) -> bool:
    raw = os.environ.get(key)

    if raw is None or not raw.strip():
        return default

    return raw.strip().lower() not in ("0", "false", "no", "off")


def env_str(key: str, default: str) -> str:
    """A string setting; blank or missing falls back to ``default``."""
    raw = os.environ.get(key)

    if raw is None or not raw.strip():
        return default

    return raw.strip()


# ------------------------------------------------------------ run lock ----

LOCK_FILENAME = ".run.lock"


def _pid_alive(pid: int) -> bool:
    """Best-effort process-liveness check (stdlib only, Windows + POSIX)."""
    if not isinstance(pid, int) or pid <= 0:
        return False
    if IS_WINDOWS:
        # os.kill(pid, 0) is not usable on Windows: signal 0 is invalid
        # (OSError 22 / winerror 87) for live and dead PIDs alike, so the
        # old code treated every lock as alive and stale locks piled up.
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            STILL_ACTIVE = 259
            try:
                kernel32.OpenProcess.argtypes = [
                    ctypes.c_ulong,
                    ctypes.c_bool,
                    ctypes.c_ulong,
                ]
                kernel32.OpenProcess.restype = ctypes.c_void_p
                kernel32.GetExitCodeProcess.argtypes = [
                    ctypes.c_void_p,
                    ctypes.POINTER(ctypes.c_ulong),
                ]
                kernel32.GetExitCodeProcess.restype = ctypes.c_bool
                kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
                kernel32.CloseHandle.restype = ctypes.c_bool
                kernel32.GetLastError.argtypes = []
                kernel32.GetLastError.restype = ctypes.c_ulong
            except OSError:
                pass
            handle = kernel32.OpenProcess(
                PROCESS_QUERY_LIMITED_INFORMATION, False, pid
            )
            if not handle:
                # 5 = ACCESS_DENIED: PID exists but we may not query it.
                # 87 = INVALID_PARAMETER: no such PID -> stale lock.
                return kernel32.GetLastError() == 5
            try:
                exit_code = ctypes.c_ulong(0)
                if not kernel32.GetExitCodeProcess(
                    handle, ctypes.byref(exit_code)
                ):
                    return True  # conservatively assume alive
                return exit_code.value == STILL_ACTIVE
            finally:
                kernel32.CloseHandle(handle)
        except OSError:
            pass
        except Exception:
            pass
        # Fallback: tasklist reports live PIDs; spawn is fine (once per run).
        try:
            completed = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if completed.returncode != 0:
                return True  # conservatively assume alive
            return f'"{pid}"' in (completed.stdout or "")
        except Exception:
            return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return True
    return True


@contextlib.contextmanager
def project_lock(project_dir: Path):
    """Fail-fast exclusive lock for full-pipeline runs on one project.

    Two concurrent harness runs on the same project duplicate hours of
    LLM/render/VLM work and clobber each other's artifacts (observed
    live: twin runs fighting over one project, both appearing to "loop
    forever"). Stage-level commands (voice/align/verify/...) stay
    unlocked -- their outputs are content-cached and safe to share.
    A lock whose PID is dead is stale (killed run) and is taken over
    with a warning, never waited on.
    """
    import time

    project_dir = Path(project_dir)
    lock_path = project_dir / "build" / "harness" / LOCK_FILENAME
    lock_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        raw = lock_path.read_text(encoding="utf-8")
        data = json.loads(raw) if raw.strip() else {}
    except (OSError, ValueError):
        data = {}

    holder = data.get("pid")
    if isinstance(holder, int) and _pid_alive(holder):
        started = data.get("started", "?")
        sys.exit(
            "[prompt2render] another pipeline run (PID "
            f"{holder}, started {started}) holds {lock_path}. Refusing "
            "a concurrent run on the same project -- it would duplicate "
            "render/verify work and corrupt shared artifacts. If that "
            "process is gone, delete the lock file and retry."
        )

    if holder:
        warn(
            f"stale run lock from dead PID {holder} -- taking over {lock_path}"
        )

    try:
        lock_path.write_text(
            json.dumps(
                {
                    "pid": os.getpid(),
                    "started": time.strftime(
                        "%Y-%m-%dT%H:%M:%SZ", time.gmtime()
                    ),
                    "argv": list(sys.argv),
                },
                indent=2,
            ),
            encoding="utf-8",
        )
    except OSError as exc:
        sys.exit(f"[prompt2render] cannot write run lock {lock_path}: {exc}")

    try:
        yield lock_path
    finally:
        try:
            # Only remove our own lock -- a newer run may have taken over
            # (e.g. ours was killed and its stale lock recycled).
            current = json.loads(lock_path.read_text(encoding="utf-8") or "{}")
            if current.get("pid") == os.getpid():
                lock_path.unlink()
        except (OSError, ValueError):
            pass


# ------------------------------------------------------------ processes ----

def need(*binaries: str) -> None:
    missing = [
        binary
        for binary in binaries
        if shutil.which(binary) is None
    ]

    if missing:
        sys.exit(
            "[prompt2render] missing required tool(s): "
            f"{', '.join(missing)} â€” run setup, then: "
            "python prompt2render.py doctor"
        )


def run(
    cmd: list[str],
    **kwargs,
) -> subprocess.CompletedProcess:
    """Run a command and surface useful stderr on failure."""
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        **kwargs,
    )

    if proc.returncode != 0:
        sys.stderr.write(
            (proc.stderr or "")[-4000:] + "\n"
        )
        raise SystemExit(
            "[prompt2render] command failed: "
            f"{' '.join(cmd[:6])} ..."
        )

    return proc


def try_run(
    cmd: list[str],
    **kwargs,
) -> subprocess.CompletedProcess:
    """Run a command without turning a non-zero exit into SystemExit."""
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        **kwargs,
    )


# -------------------------------------------------------------- GPU --------

_gpu_ok: bool | None = None
_gpu_error: str | None = None
_gpu_lock = threading.Lock()


def _nvenc_probe() -> tuple[bool, str | None]:
    """Perform a real NVENC encode using the intended final settings.

    Merely finding ``h264_nvenc`` in ``ffmpeg -encoders`` is insufficient:
    driver/API incompatibility, unavailable hardware, or a failed NVENC
    initialization can still make the encoder unusable.
    """
    command = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel", "error",
        "-f", "lavfi",
        "-i", f"color=c=black:s={WIDTH}x{HEIGHT}:r={FPS}",
        "-frames:v", "30",
        *VOPTS_GPU,
        "-f", "null",
        "-",
    ]

    try:
        proc = try_run(
            command,
            timeout=20,
        )
    except Exception as exc:
        return False, str(exc)

    if proc.returncode == 0:
        return True, None

    lines = [
        line.strip()
        for line in (proc.stderr or "").splitlines()
        if line.strip()
    ]

    # Prefer the actual encoder error instead of returning the whole log.
    keywords = (
        "error",
        "failed",
        "cannot",
        "unknown",
        "nvenc",
        "cuda",
    )

    diagnostic = next(
        (
            line
            for line in lines
            if any(
                keyword in line.lower()
                for keyword in keywords
            )
        ),
        lines[-1] if lines else None,
    )

    return False, diagnostic or "NVENC probe failed"


def gpu_encode_available() -> bool:
    """Return whether the intended NVENC final encoder currently works.

    The result is cached for the lifetime of this process. This prevents every
    clip from spawning a separate hardware probe.
    """
    global _gpu_ok, _gpu_error

    if _gpu_ok is not None:
        return _gpu_ok

    with _gpu_lock:
        if _gpu_ok is not None:
            return _gpu_ok

        _gpu_ok, _gpu_error = _nvenc_probe()

    return _gpu_ok


def pick_vopts(preview: bool = False) -> list[str]:
    """Select one encoder vector for the complete encoding pass.

    GPU capability is tested once. A failed NVENC probe falls back to CPU.
    The returned list is a copy so callers cannot accidentally mutate the
    shared constants.
    """
    if gpu_encode_available():
        return list(
            VOPTS_PREVIEW if preview else VOPTS_GPU
        )

    if not getattr(
        pick_vopts,
        "_warned",
        False,
    ):
        reason = (
            _gpu_error
            or "unsupported build or hardware"
        )

        if preview:
            warn(
                "no working NVENC encoder found "
                f"({reason}) -- preview falling back "
                "to a fast CPU preset"
            )
        else:
            warn(
                "no working NVENC encoder found "
                f"({reason}) -- encoding on CPU "
                "(libx264); this will be slower"
            )

        pick_vopts._warned = True

    return list(
        VOPTS_PREVIEW_CPU if preview else VOPTS
    )


def default_encode_jobs() -> int:
    """Choose a conservative default encode concurrency.

    Every timeline row is its own ``ffmpeg`` process, so this stage is
    already embarrassingly parallel; the previous CPU default of ``1``
    left a 16-core machine encoding ~120-160 short clips strictly one
    after another. Short clips scale badly *within* one ffmpeg (few
    frames, all threads idle at the tail), so the parallelism belongs
    between clips. Capped at half the cores to leave headroom, and always
    overridable with ``P2R_ENCODE_JOBS``.
    """
    override = env_int("P2R_ENCODE_JOBS", 0)
    if override > 0:
        return override
    if gpu_encode_available():
        return 3
    return max(1, min(8, (os.cpu_count() or 1) // 2))


#: Manim render backends.  ``cairo`` is the safe CPU default and matches the
#: historical deterministic output.  ``opengl`` uses the GPU and is typically
#: several times faster for complex scenes, but requires a working OpenGL
#: context (a real display / GPU driver) and can differ slightly in output,
#: so it is opt-in rather than the default.
_MANIM_RENDERERS = ("cairo", "opengl", "webgl")


def tex_bin_dirs() -> list[str]:
    """Common MiKTeX / TeX Live binary directories.

    Manim's LaTeX pipeline (``latex``, ``dvisvgm``, ``dvipng``) is launched as a
    child subprocess that inherits this process's ``PATH``. If the harness is
    started from a context that does not inherit the *user* ``PATH`` (an
    elevated prompt, an IDE/service, or a different account), those binaries are
    missing and Manim fails with a misleading "does not support converting ...
    to SVG" message. Returning the known install locations lets callers inject
    them into the child environment explicitly.
    """
    candidates: list[str] = []
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(
            os.path.join(local, "Programs", "MiKTeX", "miktex", "bin", "x64")
        )
    candidates += [
        r"C:\Program Files\MiKTeX\miktex\bin\x64",
        r"C:\Program Files (x86)\MiKTeX\miktex\bin",
        r"C:\texlive\2024\bin\windows",
        r"C:\texlive\2023\bin\windows",
    ]
    return [c for c in candidates if os.path.isdir(c)]


# ---------------------------------------------------------------------------
# Audience groups
# ---------------------------------------------------------------------------
# Generic, extensible audience presets. Each maps a group key to
# (human-readable label, prompt-tuning hint). Users select one or more via
# ``--audience``; multiple selections form "build groups" that generate one
# video variant per selected audience. Add your own groups here, or override
# the whole table at runtime with the ``P2R_AUDIENCE_GROUPS`` JSON env var.

_DEFAULT_AUDIENCE_PRESETS: dict[str, tuple[str, str]] = {
    "general": (
        "a general audience",
        "Assume no specialist background; plain language and everyday analogies.",
    ),
    "kids": (
        "young children",
        "Very simple words, playful tone, concrete examples, no jargon or formalism.",
    ),
    "high-school": (
        "high-school students",
        "High-school level; minimal prerequisites, intuitive explanations.",
    ),
    "undergraduate": (
        "undergraduate students",
        "Undergraduate level; some domain basics assumed but explain the core clearly.",
    ),
    "graduate": (
        "graduate students",
        "Graduate level; comfortable with formalism and prior coursework.",
    ),
    "expert": (
        "domain experts",
        "Expert practitioners; precise terminology, skip the basics.",
    ),
    "phd": (
        "PhD researchers",
        "Research level; dense, rigorous, citation-grade framing.",
    ),
}


def audience_presets() -> dict[str, tuple[str, str]]:
    """Return the active audience presets, allowing an env override."""

    presets: dict[str, tuple[str, str]] = dict(_DEFAULT_AUDIENCE_PRESETS)
    raw = os.environ.get("P2R_AUDIENCE_GROUPS")
    if raw:
        try:
            extra = json.loads(raw)
            if isinstance(extra, dict):
                for k, v in extra.items():
                    if isinstance(v, (list, tuple)) and len(v) == 2:
                        presets[str(k)] = (str(v[0]), str(v[1]))
        except Exception:
            pass
    return presets


def resolve_audience(name: str) -> tuple[str, str]:
    """Resolve an audience key/label to ``(label, hint)``.

    Known group keys return their preset label + hint. An unknown name is
    treated as a literal custom label with no hint, so arbitrary audiences
    still work.
    """

    presets = audience_presets()
    key = str(name).strip().lower()
    if key in presets:
        return presets[key]
    return (str(name).strip() or "a general audience", "")


def tex_enriched_env() -> dict:
    """A copy of the current environment for the Manim subprocess.

    TeX bin dirs are prepended to ``PATH`` (so dvisvgm/latex are found even
    when the harness is launched from a context with a minimal PATH), and
    the repo root is added to ``PYTHONPATH``.

    The ``PYTHONPATH`` addition matters: the Manim subprocess's own
    ``sys.path`` has no reason to include the repo root -- Manim's console
    script entry point does not add it, and even the ``python -m manim``
    call site (``scenes.py``) only benefits from ``-m``'s cwd-on-sys.path
    behavior when it happens to run with the repo root as cwd, which it
    does not (it runs with the project directory as cwd). Without this, any
    generated scene calling ``from prompt2render.objects import
    build_object`` or ``from prompt2render.visual_registry import
    load_visual_asset`` crashes the render with
    ``ModuleNotFoundError: No module named 'prompt2render'`` the first time
    it actually renders -- confirmed in production (harness build hit this
    on every section that used ``build_object``).

    Safe to pass as ``env=`` to the Manim subprocess: it never removes
    existing entries, only adds the ones that are missing.
    """
    env = dict(os.environ)

    path = env.get("PATH", "")
    path_entries = path.split(os.pathsep) if path else []
    missing = [d for d in tex_bin_dirs() if d not in path_entries]
    if missing:
        env["PATH"] = os.pathsep.join([*missing, *path_entries])

    repo_root = str(ROOT)
    pythonpath = env.get("PYTHONPATH", "")
    pythonpath_entries = pythonpath.split(os.pathsep) if pythonpath else []
    if repo_root not in pythonpath_entries:
        env["PYTHONPATH"] = os.pathsep.join([repo_root, *pythonpath_entries])

    return env


def manim_renderer() -> str:
    """The Manim render backend to use.

    Controlled by ``P2R_MANIM_RENDERER`` (``cairo`` | ``opengl`` | ``webgl``);
    defaults to ``cairo`` so existing deterministic output is unchanged.  An
    unrecognised value falls back to ``cairo`` with a warning rather than
    risking a cryptic Manim CLI error.
    """

    value = (os.environ.get("P2R_MANIM_RENDERER", "") or "").strip().lower()
    if not value:
        return "cairo"
    if value not in _MANIM_RENDERERS:
        say(
            f"[prompt2render] P2R_MANIM_RENDERER={value!r} unknown; "
            f"using 'cairo' (valid: {', '.join(_MANIM_RENDERERS)})"
        )
        return "cairo"
    return value


# -------------------------------------------------------------- streaming ---

def stream_run(
    cmd: list[str],
    **kwargs,
) -> int:
    """Run a command while forwarding combined output live."""
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        **kwargs,
    )

    if proc.stdout is not None:
        for line in proc.stdout:
            print(
                line,
                end="",
                flush=True,
            )

    proc.wait()
    return proc.returncode


def parallel(
    fn,
    items: list,
    jobs: int,
    label: str = "",
) -> list:
    """Apply fn concurrently while preserving input order."""
    if not items:
        return []

    n = max(
        1,
        min(int(jobs), len(items)),
    )

    if n == 1:
        return [
            fn(item)
            for item in items
        ]

    with ThreadPoolExecutor(
        max_workers=n,
        thread_name_prefix=(
            label or "prompt2render"
        ),
    ) as pool:
        return list(
            pool.map(fn, items)
        )


def probe_jobs() -> int:
    """Return ffprobe concurrency from P2R_PROBE_JOBS or a safe default."""
    wanted = env_int(
        "P2R_PROBE_JOBS",
        0,
    )

    return (
        wanted
        if wanted > 0
        else max(
            2,
            min(
                8,
                (os.cpu_count() or 2) * 2,
            ),
        )
    )


# -------------------------------------------------------------- ffprobe ----

_probe_cache: dict = {}
_probe_lock = threading.Lock()


def _stamp(
    path: Path,
    kind: str,
):
    try:
        stat = path.stat()
    except OSError:
        return None

    return (
        kind,
        str(path),
        stat.st_size,
        stat.st_mtime_ns,
    )


def _cached(
    key,
    produce,
):
    if key is None:
        return produce()

    with _probe_lock:
        cached = _probe_cache.get(key)

    if cached is not None:
        return cached

    value = produce()

    with _probe_lock:
        _probe_cache[key] = value

    return value


def duration(path: Path) -> float:
    """Return media duration from ffprobe; never infer it from filenames.

    Cached on ``(size, mtime_ns)`` like :func:`probe` and
    :func:`frame_count`: a build asks for the same clip's duration several
    times (``align`` twice back to back, then ``finish`` re-probes the
    master and the sections), and each miss is a full ffprobe process
    spawn. The stamp makes the cache correct across rewrites -- a clip
    re-encoded in place changes both size and mtime and re-probes.
    """

    def probe_duration() -> float:
        output = run([
            "ffprobe",
            "-v", "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ]).stdout.strip()

        try:
            return float(output)
        except ValueError:
            output = run([
                "ffprobe",
                "-v", "error",
                "-select_streams", "v:0",
                "-show_entries",
                "stream=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(path),
            ]).stdout.strip()

            try:
                return float(output)
            except ValueError:
                sys.exit(
                    "[prompt2render] ffprobe reported no "
                    f"usable duration for {path}"
                )

    return _cached(
        _stamp(path, "duration"),
        probe_duration,
    )


def frame_count(path: Path) -> int:
    """Return exact video packet/frame count."""
    def probe_frames() -> int:
        output = run([
            "ffprobe",
            "-v", "error",
            "-select_streams", "v:0",
            "-count_packets",
            "-show_entries",
            "stream=nb_read_packets",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ]).stdout.strip()

        return int(output)

    return _cached(
        _stamp(path, "frames"),
        probe_frames,
    )


def probe(path: Path) -> dict:
    """Return cached ffprobe JSON for a media file."""
    def do_probe() -> dict:
        return json.loads(
            run([
                "ffprobe",
                "-v", "error",
                "-print_format", "json",
                "-show_format",
                "-show_streams",
                str(path),
            ]).stdout
        )

    return _cached(
        _stamp(path, "probe"),
        do_probe,
    )


def media_valid(path: Path | str, kind: str = "video") -> bool:
    """Whether ``path`` is a readable media container holding ``kind``.

    The historical idiom for "did the encode work?" was a raw byte floor
    (``stat().st_size <= 2048``). That is not a validity test: a
    legitimate one-second test clip, a short silent tail, or a low-bitrate
    15 fps black frame all encode to under 2 KiB and were rejected as
    invalid (this is exactly what made
    ``test_staged_burn_apostrophe_dir`` fail â€” a correct ffmpeg run was
    reported as a broken one). Probing the container is simultaneously
    stricter (a truncated or zero-filled file has no readable stream) and
    more permissive (a small but well-formed file passes).

    ``kind`` is ``"video"``, ``"audio"``, or ``"any"``.

    Returns ``True`` when ``ffprobe`` is unavailable: this is a
    correctness check, never a new hard dependency.
    """

    p = Path(path)

    try:
        if not p.exists() or p.stat().st_size == 0:
            return False
    except OSError:
        return False

    wanted = {"video", "audio"} if kind == "any" else {kind}

    try:
        proc = try_run(
            [
                "ffprobe",
                "-v", "error",
                "-show_entries", "stream=codec_type",
                "-of", "default=noprint_wrappers=1:nokey=1",
                str(p),
            ]
        )
    except (OSError, ValueError):
        return True

    if proc.returncode != 0:
        return False

    found = {
        line.strip()
        for line in (proc.stdout or "").splitlines()
        if line.strip()
    }

    return bool(found & wanted)


def video_params(path: Path) -> dict:
    """Return video codec fields relevant to safe concat-copy."""
    info = probe(path)

    video = next(
        (
            stream
            for stream in info.get("streams", [])
            if stream.get("codec_type") == "video"
        ),
        None,
    )

    if video is None:
        sys.exit(
            f"[prompt2render] no video stream in {path}"
        )

    params = {
        key: video.get(key)
        for key in (
            "codec_name",
            "profile",
            "level",
            "pix_fmt",
            "width",
            "height",
            "time_base",
            "sample_aspect_ratio",
            "field_order",
            "color_range",
        )
    }

    # Square pixels are the only SAR that is semantically unambiguous, yet
    # ffprobe reports them three different ways depending on whether the
    # encoder wrote the field explicitly: "1:1" (e.g. visuals.py's setsar=1),
    # "0:1", or absent/None (e.g. Manim's own ffmpeg pass). For stream-copy
    # concat safety these are all the same picture, so normalize them to one
    # canonical value -- otherwise the bundled outro clip (setsar=1) and a
    # Manim-rendered section clip (unset) spuriously refuse to concatenate.
    sar = params.get("sample_aspect_ratio")
    if sar in (None, "", "0:1", "1:1"):
        params["sample_aspect_ratio"] = "1:1"

    return params


# --------------------------------------------------------------- paths -----

#: Windows device names that may never appear as a path component (or its
#: stem before an extension, e.g. "CON.txt").
WINDOWS_RESERVED = frozenset(
    {
        "CON", "PRN", "AUX", "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)


def safe_path_component(name: str, max_length: int = 100) -> str:
    """Sanitize ONE path component derived from AI/human free text.

    The single centralized implementation: every place that turns a title,
    slug, scene id, or other generated string into a directory/file name
    must go through here. Human-readable metadata (script.md titles, IR
    purpose fields) is never touched -- only filesystem components.

    Pure string operations on purpose, so the Windows rules hold on any
    host OS. Unicode is preserved; only filesystem-invalid characters go.
    """
    import re

    name = re.sub(r'[<>:"/\\|?*]', "", str(name)).strip()
    name = re.sub(r"[\x00-\x1f]", "", name)
    name = re.sub(r"\s+", " ", name).strip()
    # Windows forbids trailing spaces and periods.
    name = name.rstrip(". ")
    stem = name.rsplit(".", 1)[0] if "." in name else name
    if name.upper() in WINDOWS_RESERVED or stem.upper() in WINDOWS_RESERVED:
        name = f"_{name}_" if name else "_reserved_"
    name = name[:max_length].rstrip(". ")

    return name or "untitled"


def split_course_slug(slug: str, course: str | None = None) -> tuple[str | None, str]:
    """Split a lecture reference into ``(course, lecture)``.

    Accepts either ``--course <course>`` plus a bare lecture slug, or a
    combined ``"course/lecture"`` slug (explicit ``--course`` wins on
    conflict). Returns ``(None, slug)`` for standalone projects. Both
    components are sanitized to single filesystem-safe path components.
    """
    slug = str(slug or "").strip()
    course = str(course or "").strip() or None
    if "/" in slug:
        slug_course, _, lecture = slug.partition("/")
        if course is None:
            course = slug_course.strip() or None
        slug = lecture.strip()
    if course:
        return safe_path_component(course), safe_path_component(slug)
    return None, safe_path_component(slug)


def course_dir(course: str) -> Path:
    """The ``projects/<course>/`` directory (created on demand)."""
    d = PROJECTS / safe_path_component(course)
    d.mkdir(parents=True, exist_ok=True)
    return d


def project_dir(slug: str, course: str | None = None) -> Path:
    parsed_course, lecture = split_course_slug(slug, course)
    if parsed_course:
        directory = course_dir(parsed_course) / lecture
        display = f"{parsed_course}/{lecture}"
    else:
        directory = PROJECTS / lecture
        display = lecture

    if not directory.exists():
        sys.exit(
            f"[prompt2render] no project '{display}' â€” "
            "run: python prompt2render.py new "
            f"{display}"
        )

    return directory


def list_projects() -> dict:
    """Scan ``projects/`` into ``{"courses": {course: [lectures]}, "standalone": [...]}``.

    A directory counts as a project when it holds ``script.md``. A
    top-level directory whose children hold ``script.md`` counts as a
    course. Never raises: an unreadable projects dir yields empty lists.
    """
    courses: dict[str, list[str]] = {}
    standalone: list[str] = []
    try:
        entries = sorted(PROJECTS.iterdir()) if PROJECTS.exists() else []
    except OSError:
        entries = []
    for entry in entries:
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        if (entry / "script.md").is_file():
            standalone.append(entry.name)
            continue
        try:
            lectures = sorted(
                sub.name for sub in entry.iterdir()
                if sub.is_dir() and (sub / "script.md").is_file()
            )
        except OSError:
            lectures = []
        if lectures:
            courses[entry.name] = lectures
    return {"courses": courses, "standalone": standalone}


def manim_workdir(requested: Path) -> tuple[Path, Path | None]:
    """Return an effective Manim workdir safe for the PyAV concat demuxer.

    Manim 0.21 writes ``partial_movie_file_list.txt`` with lines like
    ``file 'file:<abs path>'`` and re-opens it via ``av.open(..., format="concat")``.
    A single quote anywhere in the absolute path (e.g. a project dir such as
    ``... Einstein's Equations ...``) makes that step fail with
    ``FileNotFoundError: ... partial_movie_file_list.txt`` even though the file
    was just written -- reproduced with a minimal scene in a quoted vs clean
    path. Plain file copies handle quotes fine, so only Manim's internal
    ``media_dir`` needs redirecting; the final clip is still copied to ``out``.

    Returns ``(effective, redirected_from)`` where ``redirected_from`` is None
    when no redirect was needed.
    """
    requested = Path(requested)
    raw = str(requested)
    try:
        probe = str(requested.resolve())
    except OSError:
        probe = raw
    # A quote breaks Manim's PyAV concat list; a "~" (an 8.3 short-name
    # component such as %TEMP%'s ``DRE6C9~1.AUQ``) is an active TeX character,
    # so MiKTeX emergency-stops on it (reported as "latex failed but did not
    # produce a log file"). Either one means the media tree must move to a
    # clean path. Both the raw and resolved strings are checked because
    # ``resolve()`` expands an 8.3 name to its long form -- the "~" is gone
    # from ``probe`` yet the raw path Manim is handed still contains it.
    for text in (raw, probe):
        if "'" in text or '"' in text or "~" in text:
            break
    else:
        return requested, None
    import hashlib
    import tempfile

    def _expand_long(path: Path) -> Path:
        # %TEMP% is often stored in 8.3 short form (e.g. DRE6C9~1.AUQ).
        # The "~" is fatal to (MiK)TeX -- it is an active character -- so
        # expand short names to the long form before using a temp fallback.
        if not IS_WINDOWS:
            return path
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32
            buf = ctypes.create_unicode_buffer(32768)
            n = kernel32.GetLongPathNameW(str(path), buf, 32768)
            if n and n < 32768:
                return Path(buf.value)
        except Exception:
            pass
        return path

    try:
        key_src = str(requested.resolve())
    except OSError:
        key_src = str(requested)
    digest = hashlib.sha1(key_src.encode("utf-8", "replace")).hexdigest()[:16]
    # Prefer a repo-local safe dir: D:\Explainify-Studio\... has no spaces,
    # quotes, or 8.3 tildes, unlike %TEMP% (short-name "~" breaks MiKTeX:
    # latex emergency-stop on "**C:/...DRE6C9~1.AUQ/..."). Repo-local also
    # keeps the Tex cache persistent across runs (keyed by source hash).
    repo_safe = ROOT / "build" / ".manim_safe" / digest / requested.name
    if (
        "'" not in str(repo_safe)
        and '"' not in str(repo_safe)
        and "~" not in str(repo_safe)
    ):
        return repo_safe, requested
    safe = (
        _expand_long(Path(tempfile.gettempdir()))
        / "p2r_manim"
        / digest
        / requested.name
    )
    return safe, requested


def say(message: str) -> None:
    print(
        f"[prompt2render] {message}",
        flush=True,
    )


def warn(message: str) -> None:
    print(
        f"[prompt2render] ! {message}",
        flush=True,
    )


__all__ = [
    "AUDIO_SR",
    "AAC_BITRATE",
    "CAPTION_CPS",
    "CAPTION_FONT",
    "CAPTION_LINE",
    "CAPTION_LINES",
    "CAPTION_MAX_S",
    "CAPTION_MIN_S",
    "caption_cps",
    "caption_line",
    "caption_lines",
    "caption_max_s",
    "caption_min_s",
    "CRF",
    "FPS",
    "HEIGHT",
    "IS_WINDOWS",
    "LRA",
    "LUFS",
    "MODELS",
    "PROJECTS",
    "ROOT",
    "TTS_SR",
    "TRUE_PEAK",
    "VOPTS",
    "VOPTS_GPU",
    "VOPTS_PREVIEW",
    "VOPTS_PREVIEW_CPU",
    "WIDTH",
    "default_encode_jobs",
    "drawtext_font_arg",
    "duration",
    "env_float",
    "env_int",
    "filter_path",
    "font_file",
    "frame_count",
    "gpu_encode_available",
    "load_env",
    "need",
    "parallel",
    "pick_vopts",
    "probe",
    "probe_jobs",
    "project_dir",
    "run",
    "safe_path_component",
    "say",
    "stream_run",
    "try_run",
    "video_params",
    "warn",
    "WINDOWS_RESERVED",
]