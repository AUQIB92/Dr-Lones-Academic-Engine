"""Chatterbox TTS backend: orchestration in the main venv.

Chatterbox (torch-based) lives in ``.chatterbox-venv`` because its
dependency set conflicts with the main pipeline's. This module never
imports it: per section it spawns one worker subprocess
(``chatterbox_worker.py``) with the venv interpreter -- the model loads
once, every sentence is synthesised, and pacing/fades/pauses/cues are
measured here with the exact same bookkeeping as the Kokoro path, so
everything downstream (align, timeline, encode, QC) is backend-agnostic.

Voice selection: ``voice`` is either ``"default"`` (stock voice) or a
path to an audio file for cloning. Empty string also means stock.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path

import numpy as np

from . import cfg

CB_SR = 24000
CB_MAX_CHARS = 400  # split longer sentences at clause boundaries

_WORKER = Path(__file__).resolve().parent / "chatterbox_worker.py"


def venv_python() -> Path:
    """Interpreter of the chatterbox venv (env override first)."""
    override = os.environ.get("P2R_CHATTERBOX_PYTHON", "").strip()
    if override:
        return Path(override)
    root = cfg.ROOT / ".chatterbox-venv"
    if cfg.IS_WINDOWS:
        return root / "Scripts" / "python.exe"
    return root / "bin" / "python"


def available() -> tuple[bool, str]:
    """(ok, reason): is the chatterbox backend usable right now?"""
    exe = venv_python()
    if not exe.exists():
        return False, (
            f"chatterbox interpreter not found at {exe} — "
            "create .chatterbox-venv with torch + chatterbox, or set "
            "P2R_CHATTERBOX_PYTHON / P2R_TTS_BACKEND=kokoro")
    proc = subprocess.run(
        [str(exe), "-c", "import chatterbox"],
        capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        return False, (
            "chatterbox package not importable in "
            f"{exe} — pip install chatterbox-tts there")
    return True, ""


def require_available() -> None:
    ok, reason = available()
    if not ok:
        sys.exit(f"[prompt2render] {reason}")


def default_audio_prompt() -> Path | None:
    """Clone source: explicit env, else repo-root MyVoice file, else stock."""
    env = os.environ.get("P2R_CHATTERBOX_AUDIO_PROMPT")
    if env is not None:
        if not env.strip():
            return None
        candidate = Path(env.strip()).expanduser()
        if not candidate.exists() or not candidate.is_file():
            sys.exit(f"[prompt2render] P2R_CHATTERBOX_AUDIO_PROMPT not found: "
                     f"{candidate}")
        return candidate
    for name in ("MyVoice.wav", "MyVoice.m4a"):
        candidate = cfg.ROOT / name
        if candidate.exists() and candidate.is_file():
            return candidate
    return None


def resolve_voice(voice: str | None) -> tuple[str, Path | None]:
    """(voice_id, audio_prompt_path): path-like voice means cloning.

    A bare name that is neither "default" nor an audio path (e.g. a
    leftover Kokoro voice like ``am_eric`` from an existing config) has
    no meaning to Chatterbox: warn once and fall through to default
    resolution rather than synthesising with a meaningless label.
    """
    value = (voice or "default").strip()
    # CLI convenience: --voice chatterbox means the stock default voice.
    if value.lower() == "chatterbox":
        value = "default"
    candidate = Path(value).expanduser()
    if value not in ("default", "") and (
            candidate.exists() or value.lower().endswith(
                (".wav", ".mp3", ".m4a", ".flac", ".ogg"))):
        if not candidate.exists() or not candidate.is_file():
            sys.exit(f"[prompt2render] chatterbox voice file not found: "
                     f"{candidate}")
        return f"clone:{candidate.name}", candidate
    if value not in ("default", ""):
        cfg.warn(f"chatterbox has no voice {value!r} — using default "
                 f"voice resolution instead (P2R_CHATTERBOX_AUDIO_PROMPT "
                 f"or repo-root MyVoice file for cloning)")
    prompt = default_audio_prompt()
    if prompt is not None:
        cfg.say(f"chatterbox: cloning voice from {prompt.name} "
                f"(P2R_CHATTERBOX_AUDIO_PROMPT overrides, empty = stock)")
        return f"clone:{prompt.name}", prompt
    return "default", None


def params() -> dict:
    """Generation params from env (documented in .env.example)."""
    def _float(key: str, default: float) -> float:
        try:
            return float(os.environ.get(key, default))
        except (TypeError, ValueError):
            return default
    return {
        "exaggeration": _float("P2R_CHATTERBOX_EXAGGERATION", 0.5),
        "cfg_weight": _float("P2R_CHATTERBOX_CFG", 0.5),
        "temperature": _float("P2R_CHATTERBOX_TEMPERATURE", 0.5),
        "device": os.environ.get("P2R_CHATTERBOX_DEVICE", "cpu").strip() or "cpu",
    }


def cache_meta(voice_id: str, audio_prompt: Path | None, text: str,
               speed: float, pauses: dict, n: int) -> dict:
    """Cache fingerprint: any input change (incl. clone source bytes)
    invalidates the section cache, mirroring voice._meta's contract."""
    prompt_hash = None
    if audio_prompt is not None:
        prompt_hash = hashlib.sha256(
            audio_prompt.read_bytes()).hexdigest()
    return {
        "engine": "chatterbox",
        "backend": "chatterbox",
        "voice": voice_id,
        "voice_prompt_sha256": prompt_hash,
        "speed": speed,
        "params": params(),
        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "pauses": pauses,
        "n_sentences": n,
    }


def chatterbox_voices() -> list[str]:
    """Voices this backend offers: stock default, or any audio file."""
    prompt = default_audio_prompt()
    voices = ["default"]
    if prompt is not None:
        voices.append(f"clone:{prompt.name} (auto-detected)")
    voices.append("<path-to-audio-file> for cloning")
    return voices


def _atempo(src: Path, speed: float, dst: Path) -> None:
    """Exact tempo change via ffmpeg (cue measurement happens after)."""
    if not 0.5 <= speed <= 2.0:
        sys.exit(f"[prompt2render] chatterbox speed {speed} outside "
                 "ffmpeg atempo range 0.5-2.0")
    cfg.run(["ffmpeg", "-y", "-v", "error", "-i", str(src),
             "-af", f"atempo={speed}", "-ac", "1", "-c:a", "pcm_s16le",
             str(dst)])


def synthesise(sentences, voice: str, speed: float,
               pauses: dict, jobs: int | None = None,
               lang: str | None = None) -> tuple[np.ndarray, list]:
    """Render sentences to one f32 track at CB_SR, with measured cues.

    Same contract as ``voice.synthesise`` (pcm, cues) so ``voice.build``
    treats both backends identically downstream.
    """
    from . import textseg
    from .voice import Cue, _fade, pause_after

    require_available()
    voice_id, audio_prompt = resolve_voice(voice)
    cfg.say(f"chatterbox voice: {voice_id}")

    prepared = []
    for s in sentences:
        prepared.extend(textseg.fit_to_synthesiser(s, len, CB_MAX_CHARS, lang))

    from . import mathspeech
    idx_text = [(i, mathspeech.speech_text(s.text, lang))
                for i, s in enumerate(prepared) if s.text.strip()]
    if not idx_text:
        sys.exit("[prompt2render] nothing to synthesise — "
                 "the section has no narration")

    cfg.say(f"chatterbox: synthesising {len(idx_text)} sentences "
            f"(model loads once)")
    with tempfile.TemporaryDirectory(prefix="prompt2render-cb-") as td:
        workdir = Path(td)
        manifest = {
            "sentences": [{"i": i, "text": t} for i, t in idx_text],
            "audio_prompt": str(audio_prompt) if audio_prompt else None,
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
            raise SystemExit("[prompt2render] chatterbox worker failed "
                             f"(rc={proc.returncode})")
        done_path = outdir / "done.json"
        if not done_path.exists():
            raise SystemExit("[prompt2render] chatterbox worker produced "
                             "no done.json")
        done = json.loads(done_path.read_text(encoding="utf-8"))
        if len(done.get("items", [])) != len(idx_text):
            raise SystemExit(
                "[prompt2render] chatterbox worker returned "
                f"{len(done.get('items', []))} wavs for {len(idx_text)} "
                "sentences")

        from .voice import _read_wav
        wavs: dict[int, Path] = {}
        for item in done["items"]:
            path = outdir / item["file"]
            if not path.exists():
                raise SystemExit(f"[prompt2render] chatterbox worker "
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
            if sr != CB_SR:
                sys.exit(f"[prompt2render] chatterbox returned {sr} Hz, "
                         f"expected {CB_SR}")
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
