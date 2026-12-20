"""Edge-TTS backend: Microsoft Edge neural voices via the ``edge-tts`` library.

Free and keyless (the Edge read-aloud endpoint), and the practical choice for
Hindi / Hinglish and Urdu narration where the local Kokoro voices have no
coverage. Per sentence this module generates one clip, decodes it to PCM at
``EDGE_SR``, and measures pacing / fades / pauses / cues with the exact same
bookkeeping as the Kokoro and Voicebox paths, so everything downstream
(align, timeline, encode, QC) stays backend-agnostic.

Voice selection: ``voice`` is an Edge voice name (e.g. ``hi-IN-MadhurNeural``).
Empty / ``"default"`` resolves per narration language -- see
:func:`default_voice` -- so ``--lang hi`` picks ``hi-IN-MadhurNeural`` and
``--lang ur`` picks ``ur-PK-AsadNeural`` automatically. ``P2R_EDGE_VOICE``
overrides.

Professor-style pacing: explainer narration reads best a touch faster with a
slightly lower, more authoritative pitch, so the defaults are
``P2R_EDGE_RATE=+8%`` and ``P2R_EDGE_PITCH=-3Hz``. Edge exposes only these
three knobs (rate / volume / pitch); there is no SSML, so sentence pauses are
assembled downstream like every other backend.

Only the ``edge-tts`` package is needed beyond ffmpeg (already required by
``voice.build``, which decodes the MP3 clips).
"""
from __future__ import annotations

import hashlib
import os
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

from . import cfg

EDGE_SR = 24000

#: Lang-agnostic fallback (English professor-ish multilingual male voice).
DEFAULT_VOICE = "en-US-AndrewMultilingualNeural"

#: Per-narration-language defaults. ``hi-en`` (Hinglish) uses the same Hindi
#: voice -- edge-tts reads mixed Devanagari + Latin English correctly.
LANG_VOICES: dict[str, str] = {
    "en": DEFAULT_VOICE,
    "hi": "hi-IN-MadhurNeural",
    "hi-en": "hi-IN-MadhurNeural",
    "ur": "ur-PK-AsadNeural",
}


def default_voice(lang: str | None = None) -> str:
    """Configured default voice: ``P2R_EDGE_VOICE`` wins, else per-language."""
    env = os.environ.get("P2R_EDGE_VOICE", "").strip()
    if env:
        return env
    if lang:
        code = lang.strip().lower()
        if code in LANG_VOICES:
            return LANG_VOICES[code]
    return DEFAULT_VOICE


def rate() -> str:
    """Speech rate, e.g. ``+8%`` (``P2R_EDGE_RATE``)."""
    return os.environ.get("P2R_EDGE_RATE", "+8%").strip() or "+0%"


def volume() -> str:
    """Speech volume, e.g. ``+0%`` (``P2R_EDGE_VOLUME``)."""
    return os.environ.get("P2R_EDGE_VOLUME", "+0%").strip() or "+0%"


def pitch() -> str:
    """Speech pitch, e.g. ``-3Hz`` (``P2R_EDGE_PITCH``)."""
    return os.environ.get("P2R_EDGE_PITCH", "-3Hz").strip() or "+0Hz"


def max_retries() -> int:
    """Fresh-generation retries per sentence after a transient failure."""
    try:
        return max(0, int(os.environ.get("P2R_EDGE_RETRIES", "2")))
    except (TypeError, ValueError):
        return 2


def available() -> tuple[bool, str]:
    """(ok, reason): is the edge backend usable right now?"""
    try:
        import edge_tts  # noqa: F401  (absolute import: the PyPI package)
    except ImportError:
        return False, "edge-tts not installed -- pip install edge-tts"
    return True, ""


def require_available() -> None:
    ok, reason = available()
    if not ok:
        sys.exit(f"[prompt2render] {reason}")


def resolve_voice(voice: str | None, lang: str | None = None) -> str:
    """Voice name for synthesis: explicit name, else per-language default.

    A stale Kokoro name (e.g. ``bm_george``) warns once and falls back to the
    language default rather than synthesising under a meaningless label.
    """
    value = (voice or "").strip()
    default = default_voice(lang)
    if value.lower() in ("", "default", "edge"):
        return default
    # Kokoro voices are lowercase words (bm_george, af_heart); Edge names are
    # CamelCase with a Neural suffix -- anything else undermines the intent.
    if "_" in value and "Neural" not in value:
        cfg.warn(f"edge has no voice {value!r} -- using {default!r} instead "
                 "(set P2R_EDGE_VOICE or pass an Edge name like "
                 "hi-IN-MadhurNeural)")
        return default
    return value


def cache_meta(voice: str, text: str, speed: float, pauses: dict, n: int,
               lang: str | None = None) -> dict:
    """Cache fingerprint mirroring voice._meta's contract."""
    return {
        "engine": "edge",
        "backend": "edge",
        "voice": voice,
        "lang": lang,
        "rate": rate(),
        "volume": volume(),
        "pitch": pitch(),
        "speed": speed,
        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "pauses": pauses,
        "n_sentences": n,
    }


def _synth_mp3(text: str, voice: str) -> bytes:
    """One sentence of MP3 audio from the Edge endpoint.

    ``save_sync`` drives edge-tts's own event loop, so this is safe to call
    straight from the (synchronous) build.
    """
    import edge_tts

    communicate = edge_tts.Communicate(
        text, voice, rate=rate(), volume=volume(), pitch=pitch())
    with tempfile.TemporaryDirectory(prefix="p2r-edge-") as td:
        out = Path(td) / "clip.mp3"
        communicate.save_sync(str(out))
        if not out.exists() or out.stat().st_size == 0:
            raise RuntimeError("edge-tts produced no audio")
        return out.read_bytes()


def _mp3_to_pcm(data: bytes) -> tuple[np.ndarray, int]:
    """Decode MP3 bytes to (f32 mono, EDGE_SR) via ffmpeg."""
    with tempfile.TemporaryDirectory(prefix="p2r-edge-") as td:
        src = Path(td) / "clip.mp3"
        src.write_bytes(data)
        dst = Path(td) / "decoded.wav"
        cfg.run(["ffmpeg", "-y", "-v", "error", "-i", str(src),
                 "-ar", str(EDGE_SR), "-ac", "1", "-c:a", "pcm_s16le",
                 str(dst)])
        from .voice import _read_wav
        return _read_wav(dst)


def _atempo(src: Path, speed: float, dst: Path) -> None:
    """Exact tempo change via ffmpeg (cue measurement happens after)."""
    if not 0.5 <= speed <= 2.0:
        sys.exit(f"[prompt2render] edge speed {speed} outside "
                 "ffmpeg atempo range 0.5-2.0")
    cfg.run(["ffmpeg", "-y", "-v", "error", "-i", str(src),
             "-af", f"atempo={speed}", "-ac", "1", "-c:a", "pcm_s16le",
             str(dst)])


def _fetch_one(text: str, voice: str, label: str) -> bytes:
    """Synthesise one sentence with retries; exits with context on failure."""
    attempts = 1 + max_retries()
    last_err = ""
    for attempt in range(1, attempts + 1):
        try:
            return _synth_mp3(text, voice)
        except Exception as exc:  # noqa: BLE001 -- network/endpoint flakiness
            last_err = f"{type(exc).__name__}: {exc}"
            if attempt < attempts:
                cfg.warn(f"edge: {label} attempt {attempt}/{attempts} failed "
                         f"({last_err}) -- retrying")
                time.sleep(min(2.0 * attempt, 8.0))
    preview = text[:120] + ("..." if len(text) > 120 else "")
    sys.exit(f"[prompt2render] edge synthesis failed after {attempts} "
             f"attempt(s) ({label}): {last_err} (text: {preview!r}) -- check "
             "your internet connection or raise P2R_EDGE_RETRIES")


def synthesise(sentences, voice: str, speed: float, pauses: dict,
               jobs: int | None = None, lang: str | None = None
               ) -> tuple[np.ndarray, list]:
    """Render sentences to one f32 track at EDGE_SR, with measured cues.

    Same contract as ``voice.synthesise`` (pcm, cues) so ``voice.build`` treats
    every backend identically downstream. ``jobs`` is accepted for signature
    parity and ignored: the Edge endpoint is rate-limited per connection, so
    sentences generate sequentially.
    """
    from . import mathspeech
    from .voice import Cue, _fade, pause_after, _read_wav, _write_wav

    voice_name = resolve_voice(voice, lang)
    cfg.say(f"edge voice: {voice_name} "
            f"(rate {rate()}, pitch {pitch()})")
    require_available()

    prepared = list(sentences)
    idx_text = [(i, mathspeech.speech_text(s.text, lang))
                for i, s in enumerate(prepared) if s.text.strip()]
    if not idx_text:
        sys.exit("[prompt2render] nothing to synthesise -- "
                 "the section has no narration")

    cfg.say(f"edge: synthesising {len(idx_text)} sentences (sequential)")

    wavs: dict[int, tuple[np.ndarray, int]] = {}
    with tempfile.TemporaryDirectory(prefix="p2r-edge-") as td:
        workdir = Path(td)
        for k, (i, text) in enumerate(idx_text, 1):
            data = _fetch_one(text, voice_name, f"sentence {k}/{len(idx_text)}")
            pcm, sr = _mp3_to_pcm(data)
            if speed != 1.0:
                tmp = workdir / f"s{k}.raw.wav"
                sped = workdir / f"s{k}.atempo.wav"
                _write_wav(pcm, sr, tmp)
                _atempo(tmp, speed, sped)
                pcm, sr = _read_wav(sped)
            wavs[i] = (pcm, sr)

        chunks: list[np.ndarray] = []
        cues: list = []
        cursor = 0
        for n, sent in enumerate(prepared):
            if not sent.text.strip():
                continue
            pcm, sr = wavs[n]
            if sr != EDGE_SR:
                sys.exit(f"[prompt2render] edge returned {sr} Hz, "
                         f"expected {EDGE_SR}")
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
        sys.exit("[prompt2render] nothing to synthesise -- "
                 "the section has no narration")
    return np.concatenate(chunks), cues


#: A small curated set for `prompt2render voices --backend edge`; query the
#: live list with `python -m edge_tts --list-voices`.
CURATED_VOICES = (
    "hi-IN-MadhurNeural", "hi-IN-SwaraNeural",
    "ur-PK-AsadNeural", "ur-PK-UzmaNeural",
    "ur-IN-SalmanNeural", "ur-IN-GulNeural",
    "en-IN-PrabhatNeural", "en-US-AndrewMultilingualNeural",
)


def edge_voices() -> list[str]:
    """Voices this backend offers: language defaults plus a curated set."""
    out: list[str] = []
    for name in (default_voice(), *LANG_VOICES.values(), *CURATED_VOICES):
        if name not in out:
            out.append(name)
    return out
