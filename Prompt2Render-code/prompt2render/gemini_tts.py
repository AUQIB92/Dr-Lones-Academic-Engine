"""Gemini TTS backend: cloud synthesis via the Gemini API.

Uses ``gemini-3.8-flash-tts`` by default (``P2R_GEMINI_TTS_MODEL`` overrides)
with a persistent voice -- either a replicated ``voice_...`` ID from Voice
replication (your voice, the pilot path) or a prebuilt name (e.g. ``Kore``).

Why this shape:

* Per-sentence ``generateContent`` calls, one sentence at a time, so cue
  boundaries stay exact by construction -- the same contract as the Kokoro
  and Voicebox paths. Everything downstream (align, timeline, encode, QC)
  stays backend-agnostic.
* Verbatim transcript only. Gemini 3.8 treats input text strictly as a
  verbatim transcript: inline directions like ``"Say cheerfully: Hi"`` may
  be spoken aloud. Expressive identity lives in the Voice design persona,
  not per-request style, so this module sends the sentence text untouched
  (after the shared ``mathspeech`` pass) with an empty style.
* Stdlib only (urllib), like ``voicebox_tts`` -- the main venv needs no new
  dependency. ffmpeg (already required by ``voice.build``) decodes and
  handles the optional speed change.

Voice selection: ``voice`` is a ``voice_...`` ID, a prebuilt name, or empty
/ ``"default"`` (resolves to ``P2R_GEMINI_VOICE_ID`` /
``P2R_GEMINI_VOICE``, else ``"Kore"``). A file path is rejected with
replication instructions -- cloning happens once in AI Studio (30 s
reference + verbal consent clip), not per build.

Keys: ``GEMINI_API_KEY`` plus any ``GEMINI_API_KEY_BACKUP*`` var (same
rotation as scene generation) plus optional ``P2R_GEMINI_KEYS`` (CSV/JSON).
On 429/quota the sentence rotates to the next key instead of dying.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import sys
import tempfile
import urllib.error
import urllib.request
import wave
from pathlib import Path

import numpy as np

from . import cfg

GM_SR = 24000
DEFAULT_MODEL = "gemini-3.8-flash-tts"
DEFAULT_VOICE = "Kore"

REPLICATION_HELP = (
    "gemini backend needs a voice ID, not an audio file: replicate once in "
    "Google AI Studio (Voice replication: 30 s reference + verbal consent "
    "recording from the voice owner), copy the resulting voice_... ID, and "
    "set P2R_GEMINI_VOICE_ID=<voice_...> (or pass --voice <voice_...>). "
    "See https://ai.google.dev/gemini-api/docs/voice-design"
)


def model() -> str:
    """TTS model id (``P2R_GEMINI_TTS_MODEL`` overrides)."""
    return os.environ.get("P2R_GEMINI_TTS_MODEL", "").strip() or DEFAULT_MODEL


def default_voice() -> str:
    """Configured voice: explicit ID wins, else prebuilt fallback."""
    for key in ("P2R_GEMINI_VOICE_ID", "P2R_GEMINI_VOICE"):
        value = os.environ.get(key, "").strip()
        if value:
            return value
    return DEFAULT_VOICE


def language() -> str:
    """BCP-47 language code for the speech config (``P2R_GEMINI_LANGUAGE``)."""
    return os.environ.get("P2R_GEMINI_LANGUAGE", "en-US").strip() or "en-US"


def style() -> str:
    """Per-request style. Empty by default -- see module docstring."""
    return os.environ.get("P2R_GEMINI_STYLE", "").strip()


def timeout_s() -> float:
    try:
        return float(os.environ.get("P2R_GEMINI_TIMEOUT", "120"))
    except (TypeError, ValueError):
        return 120.0


def max_retries() -> int:
    """Fresh-key retries per sentence after a retryable failure."""
    try:
        return max(0, int(os.environ.get("P2R_GEMINI_RETRIES", "1")))
    except (TypeError, ValueError):
        return 1


def jobs_count(jobs: int | None, n_sentences: int) -> int:
    """Parallel sentence workers: explicit arg, else P2R_GEMINI_JOBS (4)."""
    if jobs is None:
        try:
            jobs = int(os.environ.get("P2R_GEMINI_JOBS", "4"))
        except (TypeError, ValueError):
            jobs = 4
    return max(1, min(int(jobs), max(1, n_sentences)))


def api_keys() -> list[str]:
    """Unique Gemini keys: primary + backups + P2R_GEMINI_KEYS, in order."""
    values: list[str] = []
    seen: set[str] = set()

    def _add(raw: str | None) -> None:
        value = (raw or "").strip().strip('"').strip("'")
        if value and value not in seen:
            seen.add(value)
            values.append(value)

    _add(os.environ.get("GEMINI_API_KEY", ""))
    for name in sorted(os.environ):
        if name.startswith("GEMINI_API_KEY_BACKUP"):
            _add(os.environ.get(name))
    extra = os.environ.get("P2R_GEMINI_KEYS", "").strip()
    if extra:
        try:
            parsed = json.loads(extra)
            items = parsed if isinstance(parsed, list) else [extra]
        except Exception:  # noqa: BLE001 -- CSV fallback
            items = extra.strip("[]").split(",")
        for item in items:
            _add(str(item))
    return values


def available() -> tuple[bool, str]:
    """(ok, reason): is the gemini backend usable right now?"""
    if not api_keys():
        return False, "GEMINI_API_KEY not set (it lives in .env)"
    if not model().strip():
        return False, "P2R_GEMINI_TTS_MODEL is empty"
    return True, ""


def require_available() -> None:
    ok, reason = available()
    if not ok:
        sys.exit(f"[prompt2render] {reason}")


def resolve_voice(voice: str | None) -> str:
    """Voice ID for synthesis: ``voice_...`` ID or prebuilt name.

    File paths are rejected with replication instructions -- the clone step
    is a one-time AI Studio action, not something a build can do inline.
    A leftover Kokoro name (e.g. ``bm_george``) warns and falls back to the
    configured default instead of synthesising under a meaningless label.
    """
    value = (voice or "").strip()
    if value.lower() in ("", "default", "gemini"):
        return default_voice()
    lowered = value.lower()
    if lowered.endswith((".wav", ".mp3", ".m4a", ".flac", ".ogg")) or Path(
        value
    ).expanduser().exists():
        sys.exit(f"[prompt2render] {REPLICATION_HELP}")
    if value.startswith("voice_"):
        return value
    if "_" in value and value != default_voice():
        cfg.warn(
            f"gemini has no voice {value!r} -- using {default_voice()!r} "
            "instead (set P2R_GEMINI_VOICE_ID to a voice_... ID or a "
            "prebuilt name like Kore)"
        )
        return default_voice()
    return value


def cache_meta(
    voice_id: str, text: str, speed: float, pauses: dict, n: int
) -> dict:
    """Cache fingerprint mirroring voice._meta's contract."""
    return {
        "engine": "gemini",
        "backend": "gemini",
        "voice": voice_id,
        "model": model(),
        "language": language(),
        "style": style(),
        "speed": speed,
        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "pauses": pauses,
        "n_sentences": n,
    }


def _endpoint(model_id: str, key: str) -> str:
    base = (
        os.environ.get("P2R_GEMINI_TTS_ENDPOINT", "").strip()
        or "https://generativelanguage.googleapis.com/v1beta"
    ).rstrip("/")
    return f"{base}/models/{model_id}:generateContent?key={key}"


class _RetryableError(Exception):
    """A single key/attempt failed transiently; rotate and retry."""


def _request_body(transcript: str, voice_id: str) -> dict:
    # Verbatim transcript only -- no "Say ..." prefix (3.8 would speak it).
    return {
        "contents": [{"parts": [{"text": transcript}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {
                    "prebuiltVoiceConfig": {"voiceName": voice_id}
                },
                "languageCode": language(),
            },
        },
    }


def _extract_audio(payload: dict) -> tuple[bytes, str]:
    """(raw_bytes, mime) from a generateContent response.

    Collects every inlineData part across candidates. Raises
    _RetryableError when the shape carries no audio (quota-shaped or
    transient), SystemExit for hard request errors surfaced in the body.
    """
    chunks: list[bytes] = []
    mime = "audio/wav"
    candidates = payload.get("candidates") or []
    for cand in candidates:
        content = (cand or {}).get("content") or {}
        for part in content.get("parts") or []:
            inline = part.get("inlineData") or part.get("inline_data") or {}
            data = inline.get("data")
            if data:
                mime = str(inline.get("mimeType") or inline.get("mime_type") or mime)
                try:
                    chunks.append(base64.b64decode(data))
                except Exception as exc:  # noqa: BLE001
                    raise _RetryableError(f"invalid base64 audio: {exc}") from exc
    if chunks:
        return b"".join(chunks), mime
    # Hard errors arrive with no candidates: surface, don't rotate forever.
    err = payload.get("error") or {}
    msg = str(err.get("message") or payload)[:500]
    status = str(err.get("status") or err.get("code") or "")
    if status in ("RESOURCE_EXHAUSTED", "UNAVAILABLE", "DEADLINE_EXCEEDED") or "429" in msg:
        raise _RetryableError(f"transient API error ({status or 'no-audio'}): {msg}")
    sys.exit(f"[prompt2render] gemini TTS returned no audio: {msg}")


def _synth_with_key(transcript: str, voice_id: str, key: str) -> tuple[bytes, str]:
    body = json.dumps(_request_body(transcript, voice_id)).encode("utf-8")
    req = urllib.request.Request(
        _endpoint(model(), key),
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s()) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:800]
        if exc.code in (429, 500, 502, 503, 504):
            raise _RetryableError(f"HTTP {exc.code}: {detail[:200]}") from exc
        if exc.code in (400, 401, 403, 404):
            sys.exit(
                f"[prompt2render] gemini TTS failed HTTP {exc.code}: "
                f"{detail[:500]} -- check GEMINI_API_KEY and "
                f"P2R_GEMINI_TTS_MODEL={model()!r}"
            )
        raise _RetryableError(f"HTTP {exc.code}: {detail[:200]}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise _RetryableError(f"{type(exc).__name__}: {exc}") from exc
    return _extract_audio(payload)


def synth_text(transcript: str, voice_id: str) -> tuple[bytes, str]:
    """One sentence of audio, rotating across keys on transient failures."""
    require_available()
    keys = api_keys()
    attempts = 1 + max_retries()
    last_err = ""
    for _ in range(attempts):
        for key in keys:
            try:
                return _synth_with_key(transcript, voice_id, key)
            except _RetryableError as exc:
                last_err = str(exc)
                continue
    preview = transcript[:120] + ("..." if len(transcript) > 120 else "")
    sys.exit(
        "[prompt2render] gemini TTS failed after "
        f"{attempts} attempt(s) across {len(keys)} key(s): {last_err} "
        f"(text: {preview!r}) -- if 429s persist, add a "
        "GEMINI_API_KEY_BACKUP* key or wait for the quota window"
    )


def _pcm_from_response(data: bytes, mime: str) -> tuple[np.ndarray, int]:
    """WAV bytes (3.8 default) or headerless PCM -> (f32 mono, sr)."""
    if data[:4] == b"RIFF":
        return _wav_bytes_to_pcm(data)
    if mime.replace("_", "").lower().startswith("audio/l16") or mime.lower() in (
        "audio/pcm",
        "audio/x-pcm",
        "audio/lpcm",
    ):
        # Headerless s16le mono at the pipeline rate; wrap so the shared
        # decoder below measures exact samples.
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(GM_SR)
            w.writeframes(data)
        return _wav_bytes_to_pcm(buf.getvalue())
    # Unknown container (mp3/opus/wav-variant): let ffmpeg decode.
    return _wav_bytes_to_pcm(data)


def _wav_bytes_to_pcm(data: bytes) -> tuple[np.ndarray, int]:
    try:
        with wave.open(io.BytesIO(data), "rb") as w:
            if w.getsampwidth() == 2 and w.getnchannels() == 1:
                sr = w.getframerate()
                raw = w.readframes(w.getnframes())
                return (
                    np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0,
                    sr,
                )
    except wave.Error:
        pass
    with tempfile.TemporaryDirectory(prefix="prompt2render-gm-") as td:
        src = Path(td) / "src_audio"
        src.write_bytes(data)
        dst = Path(td) / "decoded.wav"
        cfg.run(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-i",
                str(src),
                "-ac",
                "1",
                "-c:a",
                "pcm_s16le",
                str(dst),
            ]
        )
        from .voice import _read_wav

        return _read_wav(dst)


def _atempo(src: Path, speed: float, dst: Path) -> None:
    """Exact tempo change via ffmpeg (cue measurement happens after)."""
    if not 0.5 <= speed <= 2.0:
        sys.exit(
            f"[prompt2render] gemini speed {speed} outside "
            "ffmpeg atempo range 0.5-2.0"
        )
    cfg.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(src),
            "-af",
            f"atempo={speed}",
            "-ac",
            "1",
            "-c:a",
            "pcm_s16le",
            str(dst),
        ]
    )


def synthesise(sentences, voice: str, speed: float, pauses: dict,
               jobs: int | None = None, lang: str | None = None
               ) -> tuple[np.ndarray, list]:
    """Render sentences to one f32 track at GM_SR, with measured cues.

    Same contract as ``voice.synthesise`` (pcm, cues) so ``voice.build``
    treats every backend identically downstream.
    """
    from . import mathspeech
    from .voice import Cue, _fade, pause_after

    voice_id = resolve_voice(voice)
    cfg.say(f"gemini voice: {voice_id} (model {model()})")
    require_available()

    prepared = list(sentences)
    idx_text = [
        (i, mathspeech.speech_text(s.text, lang))
        for i, s in enumerate(prepared)
        if s.text.strip()
    ]
    if not idx_text:
        sys.exit("[prompt2render] nothing to synthesise -- the section has no narration")

    n_workers = jobs_count(jobs, len(idx_text))
    cfg.say(f"gemini: synthesising {len(idx_text)} sentences ({n_workers} at a time)")

    payloads = [(k, i, text) for k, (i, text) in enumerate(idx_text, 1)]

    def _fetch_one(item: tuple[int, int, str]) -> tuple[int, bytes, str]:
        _k, i, text = item
        data, mime = synth_text(text, voice_id)
        return i, data, mime

    fetched: list[tuple[int, bytes, str]] = cfg.parallel(
        _fetch_one, payloads, n_workers, "gemini"
    )
    raw_by_index = {i: (data, mime) for i, data, mime in fetched}

    wavs: dict[int, tuple[np.ndarray, int]] = {}
    with tempfile.TemporaryDirectory(prefix="prompt2render-gm-") as td:
        workdir = Path(td)
        for i, _text in idx_text:
            data, mime = raw_by_index[i]
            pcm, sr = _pcm_from_response(data, mime)
            if sr != GM_SR:
                raw_p = workdir / f"s{i}.wav"
                conv_p = workdir / f"s{i}.24k.wav"
                from .voice import _read_wav, _write_wav

                _write_wav(pcm, sr, raw_p)
                cfg.run(
                    [
                        "ffmpeg",
                        "-y",
                        "-v",
                        "error",
                        "-i",
                        str(raw_p),
                        "-ar",
                        str(GM_SR),
                        "-ac",
                        "1",
                        "-c:a",
                        "pcm_s16le",
                        str(conv_p),
                    ]
                )
                pcm, sr = _read_wav(conv_p)
            if speed != 1.0:
                tmp = workdir / f"s{i}.raw.wav"
                sped = workdir / f"s{i}.atempo.wav"
                from .voice import _read_wav, _write_wav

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
            if sr != GM_SR:
                sys.exit(f"[prompt2render] gemini returned {sr} Hz, expected {GM_SR}")
            pcm = _fade(pcm, sr)
            start = cursor / sr
            chunks.append(pcm)
            cursor += len(pcm)
            cues.append(
                Cue(
                    i=len(cues),
                    text=sent.text,
                    start=round(start, 4),
                    end=round(cursor / sr, 4),
                )
            )
            gap = pause_after(sent, n == len(prepared) - 1, pauses)
            if gap > 0:
                silence = np.zeros(int(round(gap * sr)), dtype=np.float32)
                chunks.append(silence)
                cursor += len(silence)

    if not chunks:
        sys.exit("[prompt2render] nothing to synthesise -- the section has no narration")
    return np.concatenate(chunks), cues


def gemini_voices() -> list[str]:
    """Voices this backend offers: the configured ID plus prebuilts."""
    out: list[str] = []
    for name in (default_voice(), "Kore", "Puck", "Charon",
                 "<voice_... ID> for your clone"):
        if name not in out:
            out.append(name)
    return out
