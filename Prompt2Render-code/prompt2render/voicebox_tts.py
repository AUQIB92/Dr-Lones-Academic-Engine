"""Voicebox TTS backend: local Voicebox server as the synthesiser.

Voicebox (http://127.0.0.1:17493 by default) owns the voice profile
(ProfLone unless overridden). Per section this module generates one
clip per sentence via ``POST /generate``, polls ``GET /history/{id}``
until completed, downloads ``GET /audio/{id}``, and measures pacing /
fades / pauses / cues with the exact same bookkeeping as the Kokoro and
Chatterbox paths, so everything downstream (align, timeline, encode,
QC) stays backend-agnostic.

Profile selection: ``voice`` is a Voicebox profile name or id.
Empty / "default" resolves to ``P2R_VOICEBOX_PROFILE`` (default
"ProfLone"). A stale Kokoro name (e.g. ``bm_george``) warns once and
falls through to the default instead of failing the build.

Only the standard library is used for HTTP (urllib) so the main venv
needs no new dependency; ffmpeg (already required by voice.build)
handles the optional speed change and is also the WAV decoder fallback.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

import numpy as np

from . import cfg

VB_SR = 24000
DEFAULT_PROFILE = "ProfLone"
TERMINAL_OK = {"completed", "done", "ready", "succeeded"}
TERMINAL_FAIL = {"failed", "error", "cancelled", "canceled"}


def base_url() -> str:
    return os.environ.get("P2R_VOICEBOX_URL", "http://127.0.0.1:17493").rstrip("/")


def client_id() -> str:
    return os.environ.get("P2R_VOICEBOX_CLIENT_ID", "claude-code")


def default_profile() -> str:
    return os.environ.get("P2R_VOICEBOX_PROFILE", DEFAULT_PROFILE).strip() or DEFAULT_PROFILE


def engine_override() -> str | None:
    eng = os.environ.get("P2R_VOICEBOX_ENGINE", "").strip()
    return eng or None


def language() -> str:
    return os.environ.get("P2R_VOICEBOX_LANGUAGE", "en").strip() or "en"


def timeout_s() -> float:
    try:
        return float(os.environ.get("P2R_VOICEBOX_TIMEOUT", "1800"))
    except (TypeError, ValueError):
        return 1800.0


def poll_interval_s() -> float:
    try:
        return float(os.environ.get("P2R_VOICEBOX_POLL", "5"))
    except (TypeError, ValueError):
        return 5.0


def max_retries() -> int:
    """Fresh-generation retries per sentence after a hang/failure."""
    try:
        return max(0, int(os.environ.get("P2R_VOICEBOX_RETRIES", "2")))
    except (TypeError, ValueError):
        return 2


def jobs_count(jobs: int | None, n_sentences: int) -> int:
    """Parallel sentence workers: explicit arg, else P2R_VOICEBOX_JOBS (4)."""
    if jobs is None:
        try:
            jobs = int(os.environ.get("P2R_VOICEBOX_JOBS", "4"))
        except (TypeError, ValueError):
            jobs = 4
    return max(1, min(int(jobs), max(1, n_sentences)))


class _RetryableError(Exception):
    """A single generation attempt hung or failed; retry with a fresh id."""


def _headers(json_body: bool = False) -> dict:
    h = {"X-Voicebox-Client-Id": client_id()}
    if json_body:
        h["Content-Type"] = "application/json"
    return h


def _get_json(path: str, timeout: float = 30.0):
    req = urllib.request.Request(base_url() + path, headers=_headers())
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:500]
        sys.exit(f"[prompt2render] voicebox GET {path} failed "
                 f"HTTP {e.code}: {body}")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        sys.exit(f"[prompt2render] voicebox unreachable at {base_url()} "
                 f"({type(e).__name__}: {e}) — start the local Voicebox app "
                 "on 127.0.0.1:17493 or use another --backend")


def _post_json(path: str, payload: dict, timeout: float = 120.0) -> dict:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(base_url() + path, data=data,
                                 headers=_headers(json_body=True), method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:1000]
        sys.exit(f"[prompt2render] voicebox POST {path} failed "
                 f"HTTP {e.code}: {body}")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        sys.exit(f"[prompt2render] voicebox unreachable at {base_url()} "
                 f"({type(e).__name__}: {e}) — start the local Voicebox app "
                 "on 127.0.0.1:17493 or use another --backend")


def available() -> tuple[bool, str]:
    """(ok, reason): is the voicebox backend usable right now?"""
    try:
        req = urllib.request.Request(base_url() + "/health",
                                     headers=_headers())
        with urllib.request.urlopen(req, timeout=10) as r:
            if r.status != 200:
                return False, f"voicebox health returned HTTP {r.status}"
        profiles = _get_json("/profiles", timeout=15.0)
        if not profiles:
            return False, "voicebox has no voice profiles — create one first"
        return True, ""
    except SystemExit as e:
        return False, str(e).replace("[prompt2render] ", "")
    except Exception as e:  # noqa: BLE001
        return False, (f"voicebox unreachable at {base_url()} "
                       f"({type(e).__name__}: {e})")


def require_available() -> None:
    ok, reason = available()
    if not ok:
        sys.exit(f"[prompt2render] {reason}")


def list_profiles() -> list[dict]:
    return _get_json("/profiles")


def resolve_profile(voice: str | None) -> tuple[str, str]:
    """(profile_id, profile_name): name or id, defaulting to ProfLone.

    Matching is exact on id first, then case-insensitive on name.
    """
    value = (voice or "").strip()
    if value.lower() in ("", "default", "voicebox"):
        value = default_profile()
    profiles = list_profiles()
    for p in profiles:
        if value == p.get("id"):
            return p["id"], p.get("name", p["id"])
    lowered = value.lower()
    for p in profiles:
        if str(p.get("name", "")).lower() == lowered:
            return p["id"], p.get("name", p["id"])
    if value not in ("default", ""):
        names = ", ".join(sorted(str(p.get("name", "?")) for p in profiles))
        cfg.warn(f"voicebox has no profile {value!r} — using {default_profile()!r} "
                 f"instead (available: {names})")
    for p in profiles:
        if str(p.get("name", "")).lower() == default_profile().lower() \
                or p.get("id") == default_profile():
            return p["id"], p.get("name", p["id"])
    first = profiles[0]
    return first["id"], first.get("name", first["id"])


def cache_meta(profile_id: str, profile_name: str, text: str,
               speed: float, pauses: dict, n: int) -> dict:
    """Cache fingerprint mirroring voice._meta's contract."""
    return {
        "engine": "voicebox",
        "backend": "voicebox",
        "voice": profile_name,
        "profile_id": profile_id,
        "profile": default_profile(),
        "voicebox_engine": engine_override(),
        "language": language(),
        "speed": speed,
        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "pauses": pauses,
        "n_sentences": n,
    }


def _generate(text: str, profile_id: str) -> str:
    payload: dict = {"profile_id": profile_id, "text": text,
                     "language": language()}
    eng = engine_override()
    if eng:
        payload["engine"] = eng
    resp = _post_json("/generate", payload)
    gid = resp.get("id")
    if not gid:
        sys.exit(f"[prompt2render] voicebox /generate returned no id: "
                 f"{str(resp)[:300]}")
    return gid


def _cancel(generation_id: str) -> None:
    """Best-effort cancel so a hung attempt frees the server queue."""
    data = b"{}"
    req = urllib.request.Request(
        base_url() + f"/generate/{generation_id}/cancel", data=data,
        headers=_headers(json_body=True), method="POST")
    try:
        with urllib.request.urlopen(req, timeout=15):
            pass
    except Exception:  # noqa: BLE001 — cleanup must never fail the build
        pass


def _wait_completed(generation_id: str) -> dict:
    deadline = time.time() + timeout_s()
    interval = max(1.0, poll_interval_s())
    last = ""
    while True:
        rec = _get_json(f"/history/{generation_id}", timeout=30.0)
        if isinstance(rec, dict) and "items" in rec and "total" in rec:
            items = rec.get("items") or []
            rec = items[0] if items else {}
        status = str(rec.get("status", ""))
        if status != last:
            cfg.say(f"voicebox: generation {generation_id[:8]}… {status}")
            last = status
        if status in TERMINAL_OK:
            return rec
        if status in TERMINAL_FAIL or rec.get("error"):
            raise _RetryableError(
                f"generation {generation_id} failed "
                f"(status={status} error={rec.get('error')})")
        if time.time() > deadline:
            raise _RetryableError(
                f"generation {generation_id} timed out "
                f"after {timeout_s():.0f}s (last={status})")
        time.sleep(interval)


def _download_wav_bytes(generation_id: str) -> bytes:
    for path in (f"/audio/{generation_id}",
                 f"/history/{generation_id}/export-audio"):
        req = urllib.request.Request(base_url() + path, headers=_headers())
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (404, 500):
                continue
            body = e.read().decode("utf-8", "replace")[:300]
            sys.exit(f"[prompt2render] voicebox download failed "
                     f"HTTP {e.code}: {body}")
    raise _RetryableError(
        f"audio for {generation_id} not ready at /audio/{{id}} "
        "nor /history/{id}/export-audio")


def _wav_bytes_to_pcm(data: bytes) -> tuple[np.ndarray, int]:
    try:
        with wave.open(io.BytesIO(data), "rb") as w:
            if w.getsampwidth() == 2 and w.getnchannels() == 1:
                sr = w.getframerate()
                raw = w.readframes(w.getnframes())
                return (np.frombuffer(raw, dtype="<i2").astype(np.float32)
                        / 32768.0, sr)
    except wave.Error:
        pass
    with tempfile.TemporaryDirectory(prefix="prompt2render-vb-") as td:
        src = Path(td) / "src_audio"
        src.write_bytes(data)
        dst = Path(td) / "decoded.wav"
        cfg.run(["ffmpeg", "-y", "-v", "error", "-i", str(src),
                 "-ac", "1", "-c:a", "pcm_s16le", str(dst)])
        from .voice import _read_wav
        return _read_wav(dst)


def _atempo(src: Path, speed: float, dst: Path) -> None:
    """Exact tempo change via ffmpeg (cue measurement happens after)."""
    if not 0.5 <= speed <= 2.0:
        sys.exit(f"[prompt2render] voicebox speed {speed} outside "
                 "ffmpeg atempo range 0.5-2.0")
    cfg.run(["ffmpeg", "-y", "-v", "error", "-i", str(src),
             "-af", f"atempo={speed}", "-ac", "1", "-c:a", "pcm_s16le",
             str(dst)])


def synthesise(sentences, voice: str, speed: float,
               pauses: dict, jobs: int | None = None,
               lang: str | None = None) -> tuple[np.ndarray, list]:
    """Render sentences to one f32 track at VB_SR, with measured cues.

    Same contract as ``voice.synthesise`` (pcm, cues) so ``voice.build``
    treats every backend identically downstream.

    All sentences of the section generate in parallel (ThreadPoolExecutor,
    ``P2R_VOICEBOX_JOBS`` workers, default 4): each worker owns one
    sentence's generate -> poll -> download with its own retries, so the
    server queue fills once instead of once per sentence. Decoding,
    resampling and cue bookkeeping stay sequential in narration order,
    so output bytes and timings are identical to the serial path.
    """
    from . import mathspeech, textseg
    from .voice import Cue, _fade, pause_after

    profile_id, profile_name = resolve_profile(voice)
    cfg.say(f"voicebox voice: {profile_name}")
    require_available()

    prepared = list(sentences)
    idx_text = [(i, mathspeech.speech_text(s.text, lang))
                for i, s in enumerate(prepared) if s.text.strip()]
    if not idx_text:
        sys.exit("[prompt2render] nothing to synthesise — "
                 "the section has no narration")

    n_workers = jobs_count(jobs, len(idx_text))
    attempts_per_sentence = 1 + max_retries()
    cfg.say(f"voicebox: synthesising {len(idx_text)} sentences "
            f"({n_workers} at a time, profile {profile_name})")

    # Position (1-based) is only for logs/errors; i is the narration index
    # that cue assembly below uses to restore order.
    payloads = [(k, i, text)
                for k, (i, text) in enumerate(idx_text, 1)]

    def _fetch_one(item: tuple[int, int, str]) -> tuple[int, int, bytes | None, str]:
        k, i, text = item
        last_err = ""
        for attempt in range(1, attempts_per_sentence + 1):
            gid = _generate(text, profile_id)
            try:
                _wait_completed(gid)
                return i, k, _download_wav_bytes(gid), ""
            except _RetryableError as e:
                last_err = str(e)
                _cancel(gid)
                if attempt < attempts_per_sentence:
                    cfg.warn(f"voicebox: sentence {k}/{len(idx_text)} "
                             f"attempt {attempt}/{attempts_per_sentence} "
                             f"hung/failed ({last_err}) — cancelling "
                             f"{gid[:8]}… and retrying with a fresh generation")
        preview = text[:120] + ("…" if len(text) > 120 else "")
        return i, k, None, f"{last_err} (sentence {k}/{len(idx_text)}: {preview!r})"

    fetched: list[tuple[int, int, bytes | None, str]] = cfg.parallel(
        _fetch_one, payloads, n_workers, "voicebox")

    failed = [(k, err) for _, k, data, err in fetched if data is None]
    if failed:
        _, err = sorted(failed)[0]
        sys.exit(
            f"[prompt2render] voicebox generation failed after "
            f"{attempts_per_sentence} attempt(s): {err} — "
            "the server left a hung task behind before; if this "
            "repeats, restart the Voicebox app, or raise "
            "P2R_VOICEBOX_RETRIES / P2R_VOICEBOX_TIMEOUT")
    raw_by_index = {i: (data, k) for i, k, data, _ in fetched
                    if data is not None}

    wavs: dict[int, tuple[np.ndarray, int]] = {}
    with tempfile.TemporaryDirectory(prefix="prompt2render-vb-") as td:
        workdir = Path(td)
        for i, text in idx_text:
            data, k = raw_by_index[i]
            assert data is not None
            pcm, sr = _wav_bytes_to_pcm(data)
            if sr != VB_SR:
                raw_p = workdir / f"s{k}.wav"
                conv_p = workdir / f"s{k}.24k.wav"
                raw_p.write_bytes(data)
                cfg.run(["ffmpeg", "-y", "-v", "error", "-i", str(raw_p),
                         "-ar", str(VB_SR), "-ac", "1", "-c:a", "pcm_s16le",
                         str(conv_p)])
                from .voice import _read_wav
                pcm, sr = _read_wav(conv_p)
            if speed != 1.0:
                tmp = workdir / f"s{k}.raw.wav"
                sped = workdir / f"s{k}.atempo.wav"
                from .voice import _write_wav
                _write_wav(pcm, sr, tmp)
                _atempo(tmp, speed, sped)
                from .voice import _read_wav
                pcm, sr = _read_wav(sped)
            wavs[i] = (pcm, sr)

        chunks: list[np.ndarray] = []
        cues: list = []
        cursor = 0
        for n, sent in enumerate(prepared):
            if not sent.text.strip():
                continue
            pcm, sr = wavs[n]
            if sr != VB_SR:
                sys.exit(f"[prompt2render] voicebox returned {sr} Hz, "
                         f"expected {VB_SR}")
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


def voicebox_voices() -> list[str]:
    """Profile names this backend offers."""
    try:
        return [str(p.get("name", p.get("id"))) for p in list_profiles()]
    except SystemExit:
        return [default_profile()]
