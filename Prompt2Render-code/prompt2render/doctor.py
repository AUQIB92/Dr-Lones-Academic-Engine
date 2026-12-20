"""Preflight checks for prompt2render.

The doctor command is deliberately front-loaded: validate the external tools,
rendering stack, voice backend, alignment model, LLM access, optional tooling,
and disk space before an expensive build starts.

Warnings represent degraded-but-runnable paths. Failures represent missing
hard prerequisites.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from . import asrmodel, cfg, manimver


OK, WARN, FAIL = "ok", "warn", "fail"
_MARK = {
    OK: "  ok  ",
    WARN: " warn ",
    FAIL: " FAIL ",
}


class Report:
    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str]] = []

    def add(
        self,
        status: str,
        name: str,
        detail: str = "",
    ) -> None:
        if status not in _MARK:
            raise ValueError(
                f"invalid report status: {status!r}"
            )
        self.rows.append(
            (status, name, detail)
        )

    @property
    def failed(self) -> bool:
        return any(
            status == FAIL
            for status, _, _ in self.rows
        )

    def show(self) -> None:
        if not self.rows:
            return

        width = max(
            len(name)
            for _, name, _ in self.rows
        )

        for status, name, detail in self.rows:
            suffix = (
                f"  {detail}"
                if detail
                else ""
            )
            print(
                f"[{_MARK[status]}] "
                f"{name.ljust(width)}{suffix}"
            )


def _ffmpeg_version() -> str:
    proc = cfg.try_run([
        "ffmpeg",
        "-hide_banner",
        "-version",
    ])

    text = (
        proc.stdout
        or proc.stderr
        or ""
    )

    first = next(
        (
            line.strip()
            for line in text.splitlines()
            if line.strip()
        ),
        "",
    )

    parts = first.split()
    return (
        parts[2]
        if len(parts) >= 3
        else "?"
    )


def _has_filter(name: str) -> bool:
    """Check whether FFmpeg exposes a filter by name."""
    proc = cfg.try_run([
        "ffmpeg",
        "-hide_banner",
        "-filters",
    ])

    if proc.returncode != 0:
        return False

    for line in (
        proc.stdout or ""
    ).splitlines():
        fields = line.split()

        # Typical output contains:
        # "... T.C xfade ..."
        # "... A.C loudnorm ..."
        if len(fields) >= 2 and fields[-1] == name:
            return True

        # Be tolerant of FFmpeg formatting changes.
        if any(
            field == name
            for field in fields
        ):
            return True

    return False


def _check_ffmpeg(r: Report) -> None:
    if shutil.which("ffmpeg") is None:
        r.add(
            FAIL,
            "ffmpeg",
            "not on PATH",
        )
        return

    version = _ffmpeg_version()

    # FFmpeg builds differ in how configuration flags are exposed. Check both
    # the version configuration line and the actual filter inventory.
    version_proc = cfg.try_run([
        "ffmpeg",
        "-hide_banner",
        "-version",
    ])
    version_text = (
        version_proc.stdout
        or version_proc.stderr
        or ""
    )

    whisper_built = (
        "--enable-whisper" in version_text
        or _has_filter("whisper")
    )

    if whisper_built:
        r.add(
            OK,
            "ffmpeg",
            f"{version}, whisper filter built in",
        )
    else:
        r.add(
            WARN,
            "ffmpeg",
            f"{version}, no whisper filter — "
            "word-level alignment unavailable",
        )

    required_filters = (
        "xfade",
        "loudnorm",
        "alimiter",
        "acompressor",
        "deesser",
        "silencedetect",
        "aresample",
    )

    missing = [
        name
        for name in required_filters
        if not _has_filter(name)
    ]

    if missing:
        r.add(
            FAIL,
            "ffmpeg filters",
            f"missing: {', '.join(missing)}",
        )
    else:
        r.add(
            OK,
            "ffmpeg filters",
            "xfade, loudnorm, alimiter, deesser, "
            "silencedetect, aresample",
        )

    ffprobe_ok = (
        shutil.which("ffprobe") is not None
    )

    r.add(
        OK if ffprobe_ok else FAIL,
        "ffprobe",
        "" if ffprobe_ok else "not on PATH",
    )

    # Do not duplicate the NVENC probe here. cfg.gpu_encode_available()
    # performs the authoritative hardware test and is also what the encoder
    # selection path uses, so doctor and the actual build cannot disagree
    # because they tested different encoder arguments.
    has_nvenc = (
        _has_encoder("h264_nvenc")
    )

    if not has_nvenc:
        r.add(
            WARN,
            "gpu encode",
            "ffmpeg build does not support "
            "h264_nvenc",
        )
        return

    if cfg.gpu_encode_available():
        r.add(
            OK,
            "gpu encode",
            "h264_nvenc probe succeeded; "
            "NVENC is usable",
        )
    else:
        reason = (
            getattr(cfg, "_gpu_error", None)
            or "hardware/driver initialization failed"
        )
        r.add(
            WARN,
            "gpu encode",
            "ffmpeg has h264_nvenc, but "
            f"hardware failed: {reason}",
        )


def _has_encoder(name: str) -> bool:
    proc = cfg.try_run([
        "ffmpeg",
        "-hide_banner",
        "-h",
        f"encoder={name}",
    ])
    return proc.returncode == 0


def _check_render(r: Report) -> None:
    """Rendering prerequisites.

    This used to verify matplotlib and the SceneKit scene fonts, because the
    default renderer drew every frame with matplotlib and its layout audit
    depended on stable font metrics. That renderer is retired (scenekit.py and
    stills.py are deleted), so those checks are gone; the surviving renderer's
    own prerequisites -- Manim and its LaTeX toolchain -- are verified by
    ``_check_manim``.
    """
    try:
        import numpy
        r.add(
            OK,
            "numpy",
            numpy.__version__,
        )
    except ImportError:
        r.add(
            FAIL,
            "numpy",
            "not installed",
        )




def _check_voice(r: Report) -> None:
    backend = os.environ.get(
        "P2R_TTS_BACKEND",
        "chatterbox",
    ).strip().lower() or "chatterbox"

    r.add(
        OK,
        "voice backend",
        backend,
    )

    if backend != "kokoro":
        if backend == "edge":
            from . import edge_tts as edge_module
            ok, reason = edge_module.available()
            r.add(
                OK if ok else FAIL,
                "edge-tts",
                "ready" if ok else reason,
            )
        elif backend in ("kokoclone", "chatterbox"):
            from . import kokoclone_tts as kc_module
            from . import chatterbox_tts as cb_module
            mod = kc_module if backend == "kokoclone" else cb_module
            ok, reason = mod.available()
            r.add(
                OK if ok else FAIL,
                f"{backend} venv",
                "ready" if ok else reason,
            )
            if backend == "kokoclone":
                ref = kc_module.default_ref()
                r.add(
                    OK if ref is not None else FAIL,
                    "kokoclone reference",
                    str(ref) if ref is not None else
                    "no MyVoice.wav at repo root and "
                    "P2R_KOKOCLONE_AUDIO_PROMPT unset",
                )
        elif backend == "voicebox":
            from . import voicebox_tts as vb_module
            ok, reason = vb_module.available()
            r.add(
                OK if ok else FAIL,
                "voicebox server",
                "ready" if ok else reason,
            )
            if ok:
                try:
                    pid, pname = vb_module.resolve_profile(
                        os.environ.get("P2R_VOICEBOX_PROFILE", "ProfLone"))
                    r.add(OK, "voicebox profile", f"{pname} ({pid[:8]}…)")
                except SystemExit as e:
                    r.add(FAIL, "voicebox profile", str(e))
        elif backend == "voicestudio":
            from . import voicestudio_tts as vs_module
            ok, reason = vs_module.available()
            r.add(
                OK if ok else FAIL,
                "voicestudio server",
                "ready" if ok else reason,
            )
            if ok:
                try:
                    p = vs_module.resolve_profile(vs_module.default_profile())
                    ref = vs_module.reference(p)
                    r.add(OK, "voicestudio profile",
                          f"{p.get('name')} ({p['id']}, {ref['mode']} reference)")
                except SystemExit as e:
                    r.add(FAIL, "voicestudio profile", str(e))
        elif backend == "gemini":
            from . import gemini_tts as gm_module
            ok, reason = gm_module.available()
            r.add(
                OK if ok else FAIL,
                "gemini TTS",
                f"ready (model {gm_module.model()})" if ok else reason,
            )
            if ok:
                try:
                    vid = gm_module.resolve_voice(
                        os.environ.get("P2R_GEMINI_VOICE_ID", "")
                        or os.environ.get("P2R_GEMINI_VOICE", ""))
                    r.add(OK, "gemini voice", vid)
                except SystemExit as e:
                    r.add(FAIL, "gemini voice", str(e))
        return

    kokoro_dir = (
        cfg.ROOT
        / Path(
            os.environ.get(
                "P2R_KOKORO_DIR",
                "tools/kokoro",
            )
        )
    )

    model = (
        kokoro_dir
        / os.environ.get(
            "P2R_KOKORO_MODEL",
            "kokoro-v1.0.onnx",
        )
    )

    voices = (
        kokoro_dir
        / "voices-v1.0.bin"
    )

    missing = [
        path.name
        for path in (model, voices)
        if not path.exists()
    ]

    if missing:
        r.add(
            FAIL,
            "kokoro models",
            f"missing {', '.join(missing)} "
            f"under {kokoro_dir}",
        )
        return

    try:
        import kokoro_onnx  # noqa: F401
        import onnxruntime  # noqa: F401
    except ImportError as exc:
        r.add(
            FAIL,
            "kokoro-onnx",
            f"not installed ({getattr(exc, 'name', exc)})",
        )
        return

    r.add(
        OK,
        "kokoro models",
        f"{model.name}, {voices.name}",
    )

    wanted_voice = os.environ.get(
        "P2R_KOKORO_VOICE",
        "am_eric",
    )

    try:
        from . import voice

        available_voices = voice.voices()
    except Exception as exc:  # noqa: BLE001
        r.add(
            WARN,
            "kokoro load",
            f"{type(exc).__name__}: {exc}",
        )
        return

    from . import voiceblend

    if voiceblend.is_blend(wanted_voice):
        try:
            parts = voiceblend.parse(wanted_voice)
        except voiceblend.BlendSpecError as exc:
            r.add(
                FAIL,
                "kokoro voice",
                f"invalid blend '{wanted_voice}': {exc}",
            )
            return
        missing = [n for n, _ in parts if n not in available_voices]
        if missing:
            r.add(
                FAIL,
                "kokoro voice",
                f"blend '{wanted_voice}' names unknown "
                f"voice(s) {', '.join(missing)} — "
                "run: python prompt2render.py voices",
            )
        else:
            r.add(
                OK,
                "kokoro voice",
                f"blend {voiceblend.describe(wanted_voice)} "
                f"({len(parts)} of {len(available_voices)} voices)",
            )
    elif wanted_voice in available_voices:
        r.add(
            OK,
            "kokoro voice",
            f"{wanted_voice} "
            f"({len(available_voices)} available)",
        )
    else:
        r.add(
            FAIL,
            "kokoro voice",
            f"'{wanted_voice}' not in "
            f"{len(available_voices)} voices — "
            "run: python prompt2render.py voices",
        )


def _check_align(r: Report) -> None:
    name = os.environ.get(
        "P2R_WHISPER_MODEL",
        "base.en",
    )

    model = asrmodel.available(name)

    if model:
        r.add(
            OK,
            "ASR model",
            f"{model.name} "
            f"({model.stat().st_size / 1e6:.0f} MB)",
        )
    else:
        # Alignment is deliberately optional. The downstream pipeline can
        # still use the deterministic synthesis/sample clock.
        r.add(
            WARN,
            "ASR model",
            asrmodel.missing_note(name),
        )


def _check_scenes(r: Report) -> None:
    try:
        from . import llm as _llm

        provider = _llm.active_provider()
        key_env = provider.key_env
        provider_note = f" (provider: {provider.name})"
    except Exception:
        key_env = "GEMINI_API_KEY"
        provider_note = ""

    if os.environ.get(key_env):
        r.add(
            OK,
            key_env,
            "set" + provider_note,
        )
    else:
        r.add(
            WARN,
            key_env,
            "unset — "
            "`prompt2render scenes` cannot run"
            + provider_note,
        )

    try:
        import openai

        r.add(
            OK,
            "openai sdk",
            getattr(
                openai,
                "__version__",
                "installed",
            ),
        )
    except ImportError:
        r.add(
            FAIL,
            "openai sdk",
            "not installed — pip install openai",
        )

    # F15: llm.py previously exposed no temperature/seed control at all.
    # Unset (the default) is not a warning — most builds want the
    # provider's normal creative variation; this just makes the opt-in
    # visible for anyone running a reproducibility-focused build.
    temperature = os.environ.get("P2R_LLM_TEMPERATURE", "").strip()
    seed = os.environ.get("P2R_LLM_SEED", "").strip()

    r.add(
        OK,
        "LLM temperature",
        f"{temperature} (fixed)" if temperature else "unset (provider default)",
    )
    r.add(
        OK,
        "LLM seed",
        f"{seed} (best-effort determinism)" if seed else "unset",
    )


def _check_optional(r: Report) -> None:
    try:
        import cv2

        r.add(
            OK,
            "opencv (cv2)",
            cv2.__version__,
        )
    except ImportError:
        r.add(
            WARN,
            "opencv (cv2)",
            "not installed — observer_visual (Tier 3 Phase 11, "
            "--manim only) will report skip for every stem",
        )


def _check_manim(r: Report) -> None:
    target, installed, matches = manimver.status()

    if installed is None:
        r.add(
            OK,
            "manim",
            f"not installed (optional — target is {target})",
        )
        return

    if matches:
        r.add(
            OK,
            "manim",
            f"{installed} (matches target {target})",
        )
    else:
        # WARN, not FAIL: manim only drives the optional --manim backend
        # and the `prompt2render manim` escape hatch, matching this
        # function's existing "degraded but runnable" treatment of the
        # LaTeX check below. Any actual render call still hard-fails on
        # this mismatch (see visuals.manim_scene / scenes._render_manim)
        # so a stale install can't silently produce wrong-API renders.
        r.add(
            WARN,
            "manim",
            f"{installed} installed, but this build targets {target} — "
            f'pip install "manim=={target}" (or set '
            f"P2R_MANIM_VERSION={installed} to declare that version "
            "intentionally)",
        )

    latex = (
        shutil.which("latex")
        or shutil.which("pdflatex")
    )

    if latex:
        r.add(
            OK,
            "manim LaTeX",
            "available",
        )
    else:
        r.add(
            WARN,
            "manim LaTeX",
            "not available — Text only; MathTex/Tex will fail",
        )

    # Surface the configured Manim render backend and the GPU opportunity.
    renderer = cfg.manim_renderer()
    if renderer == "cairo":
        r.add(
            OK,
            "manim renderer",
            "cairo (CPU). Set P2R_MANIM_RENDERER=opengl to use the GPU "
            "(faster for complex scenes; needs a working OpenGL driver)",
        )
    else:
        r.add(
            OK if renderer == "opengl" else WARN,
            "manim renderer",
            f"{renderer} — GPU-accelerated path active; ensure a working "
            "OpenGL display context or the render will fail",
        )

    # Manim 0.22+ encoding configuration. Empty settings mean Manim's own
    # auto codec / pixel format, i.e. the historical default output.
    cap = manimver.describe()
    encoder_bits: list[str] = []
    if cap["video_codec"]:
        encoder_bits.append(f"codec={cap['video_codec']}")
    if cap["pixel_format"]:
        encoder_bits.append(f"pix_fmt={cap['pixel_format']}")
    encoder_bits += cap["encoder_options"]
    if cap["video_encoder"]:
        r.add(
            OK,
            "manim encoder",
            (" ".join(encoder_bits) if encoder_bits
             else "auto (Manim default codec / pixel format)")
            + " — configurable via P2R_MANIM_VIDEO_CODEC, "
              "P2R_MANIM_PIXEL_FORMAT, P2R_MANIM_ENCODER_OPTIONS",
        )
    else:
        r.add(
            OK,
            "manim encoder",
            f"target {cap['target']} predates --video-codec/--encoder-option; "
            "using Manim's default encoding",
        )


def _check_render_test(r: Report) -> None:
    target, installed, matches = manimver.status()

    if installed is None:
        r.add(FAIL, "manim render test", "manim is not installed")
        return

    if not matches:
        r.add(
            FAIL,
            "manim render test",
            f"skipped — installed {installed} does not match target {target}",
        )
        return

    import tempfile

    from . import manim_smoke

    try:
        with tempfile.TemporaryDirectory(prefix="p2r-manim-smoke-") as tmp:
            clip = manim_smoke.render_smoke_scene(Path(tmp))
            info = manim_smoke.probe_clip(clip)
    except Exception as exc:  # noqa: BLE001 - surface any failure as a doctor row
        r.add(FAIL, "manim render test", f"render failed: {exc}")
        return

    ok = (
        info["width"] == cfg.WIDTH
        and info["height"] == cfg.HEIGHT
        and abs(info["fps"] - cfg.FPS) < 0.01
        and info["size_bytes"] > 10_000
    )
    detail = (
        f"{info['width']}x{info['height']} @ {info['fps']:.2f}fps, "
        f"{info['size_bytes'] / 1024:.0f} KB"
    )
    r.add(OK if ok else FAIL, "manim render test", detail)


def _check_object_registry(r: Report) -> None:
    """Semantic Object Registry health: every adapter constructs at defaults.

    Cheap by design (adapter ``__init__``/``validate()`` never imports
    Manim), so this runs unconditionally, not just under ``--render-test``.
    """
    try:
        from .objects.registry import get_registry
    except Exception as exc:  # noqa: BLE001 - doctor must never crash on this
        r.add(FAIL, "object registry", f"could not import prompt2render.objects: {exc}")
        return

    registry = get_registry()
    specs = registry.list()
    broken = []
    for spec in specs:
        try:
            adapter = spec.adapter_cls(**spec.defaults())
            errors = adapter.validate()
            if errors:
                broken.append(f"{spec.name}: {'; '.join(errors)}")
        except Exception as exc:  # noqa: BLE001 - report, don't crash doctor
            broken.append(f"{spec.name}: {exc}")

    if broken:
        r.add(
            WARN,
            "object registry",
            f"{len(specs)} objects across {len(registry.domains())} domains — "
            f"{len(broken)} failed default construction: {'; '.join(broken[:3])}"
            + (" ..." if len(broken) > 3 else ""),
        )
    else:
        r.add(
            OK,
            "object registry",
            f"{len(specs)} objects across {len(registry.domains())} domains "
            f"({', '.join(registry.domains())})",
        )


def _check_visual_registry(r: Report) -> None:
    """Visual Asset & Animation Registry (visual_registry/registry.json).

    Cheap by design (just loads/validates the JSON catalog, no Manim/network
    I/O), so this runs unconditionally, mirroring ``_check_object_registry``.
    """
    try:
        from .visual_registry.registry import AssetRegistry
    except Exception as exc:  # noqa: BLE001 - doctor must never crash on this
        r.add(FAIL, "visual asset registry", f"could not import prompt2render.visual_registry: {exc}")
        return

    registry = AssetRegistry().load()
    errors = registry.load_errors()

    if errors:
        r.add(
            WARN,
            "visual asset registry",
            f"{len(registry.list())} asset(s) across {len(registry.domains())} domains — "
            f"{len(errors)} entrie(s) failed validation: {'; '.join(errors[:3])}"
            + (" ..." if len(errors) > 3 else ""),
        )
    else:
        r.add(
            OK,
            "visual asset registry",
            f"{len(registry.list())} asset(s) across {len(registry.domains())} domains "
            f"({', '.join(registry.domains())})",
        )


def _check_blender(r: Report) -> None:
    """Blender photoreal asset pipeline (prompt2render/blender_kit/).

    Required: Blender renders the photoreal inserts and Meshy GLB stills.
    The checked-in PNGs in visual_registry/assets/blender/ still cover
    existing scenes, but a missing Blender fails the check.
    """
    candidates: list[str] = []
    override = os.environ.get("P2R_BLENDER_EXE", "").strip()
    if override:
        candidates.append(override)
    candidates.append(
        str(cfg.ROOT / "build" / "blender" / "blender-4.2.0-windows-x64" / "blender.exe")
    )
    exe = next((c for c in candidates if c and shutil.which(c)), None)
    if exe is None:
        exe = shutil.which("blender")
    if exe is None:
        discovered = cfg.blender_cmd()
        exe = discovered[0] if discovered else None

    try:
        from pathlib import Path as _Path

        pngs = sorted((_Path(cfg.ROOT) / "prompt2render" / "visual_registry"
                       / "assets" / "blender").glob("*.png"))
    except OSError:
        pngs = []

    if exe:
        try:
            proc = cfg.try_run([exe, "--version"], timeout=30)
            first = (proc.stdout or "").strip().splitlines()
            detail = first[0] if first else exe
        except Exception:
            detail = exe
        r.add(
            OK,
            "blender",
            f"{detail} — {len(pngs)} blender_kit PNG(s) "
            "(re-render: python prompt2render/blender_kit/render_all.py --force)",
        )
    else:
        r.add(
            FAIL,
            "blender",
            "not found (PATH / P2R_BLENDER_EXE / build/blender portable) — "
            f"using {len(pngs)} checked-in PNG(s); "
            "run: python prompt2render/blender_kit/fetch_blender.py to install",
        )


def _check_plugins(r: Report) -> None:
    """Optional scientific/plugin library availability for semantic objects.

    Every row here is informational — an unavailable plugin degrades a
    handful of objects to their native fallback, it never fails a build.
    """
    try:
        from .objects.plugins import get_plugin_registry
    except Exception as exc:  # noqa: BLE001 - doctor must never crash on this
        r.add(WARN, "plugins", f"could not import prompt2render.objects.plugins: {exc}")
        return

    for info in get_plugin_registry().all():
        if info.installed:
            r.add(OK, f"plugin: {info.name}", info.version or "installed")
        else:
            provides = f" — enhances {', '.join(info.provided_objects)}" if info.provided_objects else ""
            r.add(
                WARN,
                f"plugin: {info.name}",
                f"not installed ({info.install_hint}){provides}",
            )


def _check_disk(r: Report) -> None:
    try:
        free = (
            shutil.disk_usage(cfg.ROOT).free
            / 1e9
        )
    except OSError as exc:
        r.add(
            WARN,
            "disk",
            f"could not determine free space: {exc}",
        )
        return

    # 5 GB is the minimum warning threshold retained from the original
    # preflight. Large renders can consume considerably more, so expose the
    # exact free space rather than hiding it behind a boolean.
    r.add(
        OK if free >= 5 else WARN,
        "disk",
        f"{free:.1f} GB free",
    )


def _check_avatar(r: Report) -> None:
    try:
        from . import avatar
    except Exception as exc:  # noqa: BLE001
        r.add(WARN, "avatar", f"avatar module failed to import: {exc}")
        return
    manifest = avatar.load_manifest()
    photo = avatar.photo_path()
    if manifest is None or not photo.exists():
        r.add(
            WARN,
            "avatar",
            "no narrator photo installed — run: "
            "python prompt2render.py avatar-init --photo <file>",
        )
        return
    stored = manifest.get("sha256", "")
    try:
        current = __import__("hashlib").sha256(
            photo.read_bytes()).hexdigest()
    except OSError:
        current = ""
    if stored and current and stored != current:
        r.add(
            FAIL,
            "avatar",
            "photo.png changed since manifest — re-run avatar-init",
        )
        return
    ok, findings, _ = avatar.preflight_photo(photo)
    if ok:
        r.add(OK, "avatar", f"{photo.name} preflight passed")
    else:
        r.add(FAIL, "avatar", "; ".join(findings))


def doctor(render_test: bool = False) -> int:
    r = Report()

    _check_ffmpeg(r)
    _check_render(r)
    _check_voice(r)
    _check_avatar(r)
    _check_align(r)
    _check_scenes(r)
    _check_optional(r)
    _check_manim(r)
    _check_blender(r)
    _check_object_registry(r)
    _check_visual_registry(r)
    _check_plugins(r)
    if render_test:
        _check_render_test(r)
    _check_disk(r)

    r.show()

    if r.failed:
        print(
            "\n[prompt2render] blockers above must be "
            "fixed before a build will run."
        )
        return 1

    warnings = sum(
        status == WARN
        for status, _, _ in r.rows
    )

    suffix = (
        f" ({warnings} warning(s))"
        if warnings
        else ""
    )

    print(
        f"\n[prompt2render] ready{suffix}."
    )
    return 0


def main() -> None:
    cfg.load_env()
    render_test = "--render-test" in sys.argv[1:]
    sys.exit(doctor(render_test=render_test))


__all__ = [
    "FAIL",
    "OK",
    "WARN",
    "Report",
    "doctor",
    "main",
]


if __name__ == "__main__":
    main()