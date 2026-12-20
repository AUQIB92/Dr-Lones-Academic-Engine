"""KokoClone TTS backend: orchestration in the main venv.

Your voice in Kokoro, via zero-shot voice conversion: each sentence is first
synthesised with the local Kokoro session (same tuned session, same phoneme
guard, same math-aware text as the stock path), then re-voiced to sound like
your reference clip through a Kanade model
(``frothywater/kanade-12.5hz`` by default) running in ``.kokoclone-venv``.

The split mirrors ``chatterbox_tts``: torch lives in its own venv because
its dependency set conflicts with the main pipeline's. This module never
imports it: per section it spawns one worker subprocess
(``kokoclone_worker.py``) with the venv interpreter -- Kanade + vocoder
load once, the reference voice is embedded once, every sentence is
converted. Pacing/fades/pauses/cues are measured here on the converted
audio with the exact same bookkeeping as the Kokoro path, so everything
downstream (align, timeline, encode, QC) is backend-agnostic.

Voice selection: ``voice`` is either ``"default"`` (stock base voice +
auto-detected ``MyVoice.wav`` reference), a Kokoro base voice name (e.g.
``am_eric`` -- converted to your reference all the same), or a path to a
reference audio file for cloning. Empty string also means default.

Setup (once):
    python -m venv .kokoclone-venv
    .kokoclone-venv\\Scripts\\python -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu
    .kokoclone-venv\\Scripts\\python -m pip install "git+https://github.com/frothywater/kanade-tokenizer" soundfile huggingface_hub
then drop your 3-70 s reference clip at ``MyVoice.wav`` (repo root) or set
``P2R_KOKOCLONE_AUDIO_PROMPT``. Kanade + vocoder weights download from
Hugging Face on first use.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

from . import cfg

KC_SR = 24000  # Kanade runs at 24 kHz, same as Kokoro -- no resample gap
KC_MAX_CHARS = 400  # split longer sentences at clause boundaries
BASE_VOICE = "af_bella"  # KokoClone's English base voice; the reference decides the timbre
DEFAULT_MODEL = "frothywater/kanade-12.5hz"

_WORKER = Path(__file__).resolve().parent / "kokoclone_worker.py"

REF_EXTS = (".wav", ".flac", ".ogg")  # what soundfile (the worker's loader) reads
CONVERTIBLE_EXTS = (".m4a", ".mp3", ".aac")  # ffmpeg-converted to wav first


def venv_python() -> Path:
    """Interpreter of the kokoclone venv (env override first)."""
    override = os.environ.get("P2R_KOKOCLONE_PYTHON", "").strip()
    if override:
        return Path(override)
    root = cfg.ROOT / ".kokoclone-venv"
    if cfg.IS_WINDOWS:
        return root / "Scripts" / "python.exe"
    return root / "bin" / "python"


def available() -> tuple[bool, str]:
    """(ok, reason): is the kokoclone backend usable right now?"""
    exe = venv_python()
    if not exe.exists():
        return False, (
            f"kokoclone interpreter not found at {exe} — "
            "create .kokoclone-venv with torch + kanade-tokenizer (see "
            "kokoclone_tts docstring), or set "
            "P2R_KOKOCLONE_PYTHON / P2R_TTS_BACKEND=kokoro")
    proc = subprocess.run(
        [str(exe), "-c", "import kanade_tokenizer"],
        capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        return False, (
            "kanade-tokenizer not importable in "
            f"{exe} — pip install git+https://github.com/frothywater/kanade-tokenizer there")
    return True, ""


def require_available() -> None:
    ok, reason = available()
    if not ok:
        sys.exit(f"[prompt2render] {reason}")


def default_ref() -> Path | None:
    """Clone source: explicit env, else repo-root MyVoice.wav, else None."""
    env = os.environ.get("P2R_KOKOCLONE_AUDIO_PROMPT")
    if env is not None:
        if not env.strip():
            return None
        candidate = Path(env.strip()).expanduser()
        if not candidate.exists() or not candidate.is_file():
            sys.exit("[prompt2render] P2R_KOKOCLONE_AUDIO_PROMPT not found: "
                     f"{candidate}")
        return candidate
    candidate = cfg.ROOT / "MyVoice.wav"
    if candidate.exists() and candidate.is_file():
        return candidate
    return None


def _check_ref_readable(ref: Path) -> None:
    if ref.suffix.lower() not in REF_EXTS + CONVERTIBLE_EXTS:
        sys.exit(f"[prompt2render] kokoclone reference {ref} has extension "
                 f"{ref.suffix} — use .wav (or .m4a/.mp3, auto-converted)")


def resolve(voice: str | None) -> tuple[str, str, Path | None]:
    """(voice_id, base_voice, ref_path): path-like voice means cloning.

    A Kokoro voice name selects the *base* voice for the TTS stage (the
    reference decides the final timbre); a file path selects the reference
    clip instead. With neither, the repo-root ``MyVoice.wav`` is used.
    """
    value = (voice or "default").strip()
    candidate = Path(value).expanduser()
    if value not in ("default", "") and (
            candidate.exists() or value.lower().endswith(
                REF_EXTS + CONVERTIBLE_EXTS)):
        if not candidate.exists() or not candidate.is_file():
            sys.exit("[prompt2render] kokoclone reference file not found: "
                     f"{candidate}")
        _check_ref_readable(candidate)
        return f"clone:{candidate.name}", BASE_VOICE, candidate
    base = BASE_VOICE
    if value not in ("default", ""):
        base = value  # a Kokoro base voice; validated at synthesis time
    ref = default_ref()
    if ref is None:
        sys.exit("[prompt2render] kokoclone backend needs your voice: put "
                 "MyVoice.wav in the repo root or set "
                 "P2R_KOKOCLONE_AUDIO_PROMPT (P2R_TTS_BACKEND=kokoro for a "
                 "stock voice)")
    _check_ref_readable(ref)
    if base == BASE_VOICE:
        return f"clone:{ref.name}", base, ref
    return f"{base}+clone:{ref.name}", base, ref


def params() -> dict:
    """Generation params from env."""
    def _float(key: str, default: float) -> float:
        try:
            return float(os.environ.get(key, default))
        except (TypeError, ValueError):
            return default
    return {
        "model": os.environ.get("P2R_KOKOCLONE_MODEL", DEFAULT_MODEL).strip()
        or DEFAULT_MODEL,
        "ref_seconds": _float("P2R_KOKOCLONE_REF_SECONDS", 12.0),
        "device": os.environ.get("P2R_KOKOCLONE_DEVICE", "cpu").strip() or "cpu",
    }


def cache_meta(voice_id: str, base_voice: str, ref: Path | None, text: str,
               speed: float, pauses: dict, n: int) -> dict:
    """Cache fingerprint: any input change (incl. reference bytes)
    invalidates the section cache, mirroring voice._meta's contract."""
    ref_hash = None
    if ref is not None:
        ref_hash = hashlib.sha256(ref.read_bytes()).hexdigest()
    return {
        "engine": "kokoclone",
        "backend": "kokoclone",
        "voice": voice_id,
        "base_voice": base_voice,
        "ref_sha256": ref_hash,
        "speed": speed,
        "params": params(),
        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "pauses": pauses,
        "n_sentences": n,
    }


def kokoclone_voices() -> list[str]:
    """Voices this backend offers: stock base, or your reference."""
    ref = default_ref()
    voices = [f"default ({BASE_VOICE} -> your voice)"]
    if ref is not None:
        voices.append(f"clone:{ref.name} (auto-detected)")
    voices.append("<path-to-audio-file> for cloning")
    return voices


def _ensure_wav(ref: Path, workdir: Path) -> Path:
    """Worker-readable wav for the reference (ffmpeg-convert if needed)."""
    if ref.suffix.lower() in REF_EXTS:
        return ref
    dst = workdir / f"ref{ref.stem}.wav"
    cfg.run(["ffmpeg", "-y", "-v", "error", "-i", str(ref),
             "-ac", "1", "-ar", str(KC_SR), "-c:a", "pcm_s16le", str(dst)])
    return dst


def _atempo(src: Path, speed: float, dst: Path) -> None:
    """Exact tempo change via ffmpeg (cue measurement happens after)."""
    if not 0.5 <= speed <= 2.0:
        sys.exit(f"[prompt2render] kokoclone speed {speed} outside "
                 "ffmpeg atempo range 0.5-2.0")
    cfg.run(["ffmpeg", "-y", "-v", "error", "-i", str(src),
             "-af", f"atempo={speed}", "-ac", "1", "-c:a", "pcm_s16le",
             str(dst)])


def synthesise(sentences, voice: str, speed: float,
               pauses: dict, jobs: int | None = None,
               lang: str | None = None) -> tuple[np.ndarray, list]:
    """Render sentences to one f32 track at KC_SR, with measured cues.

    Same contract as ``voice.synthesise`` (pcm, cues) so ``voice.build``
    treats both backends identically downstream. The TTS stage runs in this
    process on the shared Kokoro session; only the voice-conversion stage
    goes to the worker subprocess.
    """
    from . import mathspeech, textseg
    from .voice import Cue, _fade, _read_wav, _synth_one, pause_after
    from .voice import _voice_pool_get, kokoro

    require_available()
    voice_id, base_voice, ref = resolve(voice)
    if ref is None:  # resolve() exits above; the guard is for type-checkers
        sys.exit("[prompt2render] kokoclone backend needs a reference voice")
    cfg.say(f"kokoclone voice: {voice_id}")
    if base_voice not in kokoro().get_voices():
        sys.exit(f"[prompt2render] kokoclone base voice '{base_voice}' not "
                 "available — run: python prompt2render.py voices")

    prepared = []
    for s in sentences:
        prepared.extend(textseg.fit_to_synthesiser(s, len, KC_MAX_CHARS, lang))

    idx_text = [(i, mathspeech.speech_text(s.text, lang))
                for i, s in enumerate(prepared) if s.text.strip()]
    if not idx_text:
        sys.exit("[prompt2render] nothing to synthesise — "
                 "the section has no narration")

    # TTS stage in-process (the ONNX session this pipeline already tunes).
    # Speed stays 1.0 here; the requested tempo lands via atempo after
    # conversion, exactly like the chatterbox path.
    n_jobs = max(1, jobs or cfg.env_int("P2R_VOICE_JOBS", 1))

    # ``voice._synth_one`` unpacks a FOUR-tuple: (text, voice_name, speed,
    # espeak_lang). This built three-tuples and omitted the language, so
    # ``--backend kokoclone`` died with "ValueError: not enough values to
    # unpack (expected 4, got 3)" before converting anything -- and had it not
    # died, the base Kokoro stage would have phonemised Hinglish with the
    # default language. Mirror ``voice.build``'s own payload (voice.py:321/349):
    # resolve the espeak code through the language registry, falling back to the
    # code itself rather than failing the build over a phonemiser hint.
    try:
        from . import lang as _lang

        espeak_lang = _lang.get(lang).espeak
    except Exception:
        espeak_lang = lang

    payload = [(t, base_voice, 1.0, espeak_lang) for _, t in idx_text]
    if n_jobs > 1 and len(payload) > 1:
        n = min(n_jobs, len(payload))
        cfg.say(f"kokoclone: synthesising {len(payload)} base sentences, "
                f"{n} at a time")
        computed = list(_voice_pool_get(n).map(_synth_one, payload))
    else:
        computed = [_synth_one(p) for p in payload]

    from .voice import _write_wav

    cfg.say(f"kokoclone: converting {len(idx_text)} sentences "
            f"(model loads once)")
    with tempfile.TemporaryDirectory(prefix="prompt2render-kc-") as td:
        workdir = Path(td)
        srcdir = workdir / "src"
        srcdir.mkdir()
        for (i, _), (pcm, sr) in zip(idx_text, computed):
            if sr != KC_SR:
                sys.exit(f"[prompt2render] kokoro returned {sr} Hz, "
                         f"expected {KC_SR}")
            _write_wav(pcm, KC_SR, srcdir / f"src_{i:04d}.wav")

        ref_wav = _ensure_wav(ref, workdir)
        manifest = {
            "src_dir": str(srcdir),
            "sentences": [{"i": i, "file": f"src_{i:04d}.wav"}
                          for i, _ in idx_text],
            "ref_audio": str(ref_wav),
            **params(),
        }
        manifest_path = workdir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False),
                                 encoding="utf-8")
        outdir = workdir / "wavs"
        proc = subprocess.run(
            [str(venv_python()), str(_WORKER),
             "--in", str(manifest_path), "--out", str(outdir)],
            capture_output=True, text=True, timeout=3600,
            cwd=str(cfg.ROOT),
            env={**os.environ, "PYTHONPATH": str(cfg.ROOT) + os.pathsep +
                 os.environ.get("PYTHONPATH", "")})
        if proc.returncode != 0:
            sys.stderr.write((proc.stderr or "")[-4000:] + "\n")
            raise SystemExit("[prompt2render] kokoclone worker failed "
                             f"(rc={proc.returncode})")
        done_path = outdir / "done.json"
        if not done_path.exists():
            raise SystemExit("[prompt2render] kokoclone worker produced "
                             "no done.json")
        done = json.loads(done_path.read_text(encoding="utf-8"))
        if len(done.get("items", [])) != len(idx_text):
            raise SystemExit(
                "[prompt2render] kokoclone worker returned "
                f"{len(done.get('items', []))} wavs for {len(idx_text)} "
                "sentences")

        wavs: dict[int, Path] = {}
        for item in done["items"]:
            path = outdir / item["file"]
            if not path.exists():
                raise SystemExit("[prompt2render] kokoclone worker "
                                 f"missing {item['file']}")
            if speed != 1.0:
                sped = path.with_name(path.stem + ".atempo.wav")
                _atempo(path, speed, sped)
                path = sped
            wavs[int(item["i"])] = path

        chunks: list[np.ndarray] = []
        cues: list = []
        cursor = 0
        for n, sent in enumerate(prepared):
            if not sent.text.strip():
                continue
            pcm, sr = _read_wav(wavs[n])
            if sr != KC_SR:
                sys.exit("[prompt2render] kokoclone returned "
                         f"{sr} Hz, expected {KC_SR}")
            pcm = _fade(pcm, sr)
            start = cursor / sr
            chunks.append(pcm)
            cursor += len(pcm)
            cues.append(Cue(i=len(cues), text=sent.text,
                            start=round(start, 4),
                            end=round(cursor / sr, 4)))
            gap = pause_after(sent, n == len(prepared) - 1, pauses)
            if gap > 0:
                silence = np.zeros(int(round(gap * sr)), dtype=np.float32)
                chunks.append(silence)
                cursor += len(silence)

    if not chunks:
        sys.exit("[prompt2render] nothing to synthesise — "
                 "the section has no narration")
    return np.concatenate(chunks), cues
