"""VoiceStudio TTS backend: local VoiceStudio (OmniVoice) server as the synthesiser.

VoiceStudio (http://127.0.0.1:3900 by default, the same app that serves
the ``voicestudio`` MCP server at ``/mcp/``) owns the cloned voice
profile (Dr.Lone unless overridden). Per section this module generates
one clip per sentence via ``POST /generate`` (multipart; the response
body is the WAV itself) and measures pacing / fades / pauses / cues with
the exact same bookkeeping as the Voicebox and Edge paths, so everything
downstream (align, timeline, encode, QC) stays backend-agnostic.

Reference handling: OmniVoice conditions on at most ``max_ref_seconds``
(20 s) of reference audio. For a longer profile clip the engine picks
its own window and must transcribe it with a local Whisper model that a
fresh install does not have, so generation fails. Instead this module
trims the profile clip once at a natural pause inside the limit,
transcribes the trimmed clip with VoiceStudio's own ``POST /transcribe``
(the small ASR model it ships), caches both outside the repo
(``~/.cache/prompt2render/voicestudio/``, ``P2R_VOICESTUDIO_CACHE``), and sends them as ``ref_audio`` +
``ref_text`` on every request. A profile clip already within the limit
is used as-is via ``profile_id``.

The MCP ``generate_speech`` tool is not used: in VoiceStudio 1.29 it
proxies to ``http://127.0.0.1/generate`` (port dropped) and fails with
HTTP 500, while the REST endpoint works.

Only the standard library is used for HTTP (urllib) so the main venv
needs no new dependency; ffmpeg (already required by voice.build) does
the trimming, pause detection and any resampling.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import sys
import tempfile
import threading
import urllib.error
import urllib.request
import uuid
import wave
from pathlib import Path

import numpy as np

from . import cfg

VS_SR = 24000
DEFAULT_PROFILE = "Dr.Lone"
#: Fallback when the server does not report the active engine's limit.
DEFAULT_MAX_REF_S = 20.0
#: Trimmed references shorter than this carry too little voice to clone.
MIN_REF_S = 4.0

_ref_lock = threading.Lock()
_ref_memo: dict[str, dict] = {}


def base_url() -> str:
    return os.environ.get("P2R_VOICESTUDIO_URL", "http://127.0.0.1:3900").rstrip("/")


def client_id() -> str:
    return os.environ.get("P2R_VOICESTUDIO_CLIENT_ID", "claude-code")


def default_profile() -> str:
    return os.environ.get("P2R_VOICESTUDIO_PROFILE", DEFAULT_PROFILE).strip() or DEFAULT_PROFILE


def language(lang: str | None = None) -> str:
    """ISO code for the request: P2R_VOICESTUDIO_LANGUAGE, else narration lang."""
    env = os.environ.get("P2R_VOICESTUDIO_LANGUAGE", "").strip()
    if env:
        return env
    code = (lang or "en").strip().lower()
    # Hinglish is read by the Hindi model; OmniVoice handles the Latin words.
    return "hi" if code == "hi-en" else (code or "en")


def seed() -> int | None:
    """Fixed seed so every sentence (and every rerun) gets the same take."""
    raw = os.environ.get("P2R_VOICESTUDIO_SEED", "42").strip()
    if raw.lower() in ("", "none", "random"):
        return None
    try:
        return int(raw)
    except ValueError:
        return 42


def effect_preset() -> str:
    return os.environ.get("P2R_VOICESTUDIO_EFFECT", "broadcast").strip() or "broadcast"


def num_steps() -> int | None:
    raw = os.environ.get("P2R_VOICESTUDIO_STEPS", "").strip()
    try:
        return int(raw) if raw else None
    except ValueError:
        return None


def timeout_s() -> float:
    try:
        return float(os.environ.get("P2R_VOICESTUDIO_TIMEOUT", "600"))
    except (TypeError, ValueError):
        return 600.0


def max_retries() -> int:
    """Fresh-generation retries per sentence after a failure."""
    try:
        return max(0, int(os.environ.get("P2R_VOICESTUDIO_RETRIES", "2")))
    except (TypeError, ValueError):
        return 2


def jobs_count(jobs: int | None, n_sentences: int) -> int:
    """Parallel sentence requests: explicit arg, else P2R_VOICESTUDIO_JOBS (1).

    One GPU (MPS) model serves every request, so the default is serial;
    raise it only if the server is configured for concurrent inference.
    """
    if jobs is None:
        try:
            jobs = int(os.environ.get("P2R_VOICESTUDIO_JOBS", "1"))
        except (TypeError, ValueError):
            jobs = 1
    return max(1, min(int(jobs), max(1, n_sentences)))


_warned: set[str] = set()


def _warn_once(message: str) -> None:
    if message not in _warned:
        _warned.add(message)
        cfg.warn(message)


class _RetryableError(Exception):
    """A single generation attempt failed; retry it."""


def _headers(extra: dict | None = None) -> dict:
    h = {"X-OmniVoice-Client-Id": client_id()}
    if extra:
        h.update(extra)
    return h


def _unreachable(e: Exception) -> str:
    return (f"voicestudio unreachable at {base_url()} "
            f"({type(e).__name__}: {e}) — start the VoiceStudio app "
            "(127.0.0.1:3900) or use another --backend")


def _get(path: str, timeout: float = 30.0) -> bytes:
    req = urllib.request.Request(base_url() + path, headers=_headers())
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:500]
        sys.exit(f"[prompt2render] voicestudio GET {path} failed "
                 f"HTTP {e.code}: {body}")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        sys.exit(f"[prompt2render] {_unreachable(e)}")


def _get_json(path: str, timeout: float = 30.0):
    return json.loads(_get(path, timeout).decode("utf-8"))


def _multipart(fields: dict, files: dict) -> tuple[bytes, str]:
    """Encode form fields + {name: (filename, bytes)} as multipart/form-data."""
    boundary = "p2r" + uuid.uuid4().hex
    out = io.BytesIO()
    for name, value in fields.items():
        if value is None:
            continue
        out.write(f"--{boundary}\r\nContent-Disposition: form-data; "
                  f"name=\"{name}\"\r\n\r\n".encode())
        out.write(str(value).encode("utf-8"))
        out.write(b"\r\n")
    for name, (filename, data) in files.items():
        out.write(f"--{boundary}\r\nContent-Disposition: form-data; "
                  f"name=\"{name}\"; filename=\"{filename}\"\r\n"
                  "Content-Type: audio/wav\r\n\r\n".encode())
        out.write(data)
        out.write(b"\r\n")
    out.write(f"--{boundary}--\r\n".encode())
    return out.getvalue(), f"multipart/form-data; boundary={boundary}"


def _post_form(path: str, fields: dict, files: dict | None = None,
               timeout: float = 120.0) -> tuple[bytes, str]:
    """POST multipart; returns (body, content-type). HTTP 5xx is retryable."""
    body, ctype = _multipart(fields, files or {})
    req = urllib.request.Request(base_url() + path, data=body, method="POST",
                                 headers=_headers({"Content-Type": ctype}))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read(), r.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:1000]
        if e.code >= 500:
            raise _RetryableError(f"POST {path} HTTP {e.code}: {detail}")
        sys.exit(f"[prompt2render] voicestudio POST {path} failed "
                 f"HTTP {e.code}: {detail}")
    except TimeoutError as e:
        raise _RetryableError(f"POST {path} timed out after {timeout:.0f}s") from e
    except (urllib.error.URLError, OSError) as e:
        sys.exit(f"[prompt2render] {_unreachable(e)}")


def available() -> tuple[bool, str]:
    """(ok, reason): is the voicestudio backend usable right now?"""
    try:
        health = _get_json("/health", timeout=10.0)
        if str(health.get("status", "ok")).lower() not in ("ok", "healthy"):
            return False, f"voicestudio health: {health}"
        if not list_profiles():
            return False, "voicestudio has no voice profiles — clone one first"
        return True, ""
    except SystemExit as e:
        return False, str(e).replace("[prompt2render] ", "")
    except Exception as e:  # noqa: BLE001
        return False, _unreachable(e)


def require_available() -> None:
    ok, reason = available()
    if not ok:
        sys.exit(f"[prompt2render] {reason}")


def list_profiles() -> list[dict]:
    data = _get_json("/profiles")
    if isinstance(data, dict):
        data = data.get("items") or data.get("profiles") or []
    return list(data)


def resolve_profile(voice: str | None) -> dict:
    """Profile record for a name or id, defaulting to Dr.Lone.

    Matching is exact on id first, then case-insensitive on name. A stale
    name from another backend (e.g. ``bm_george``) warns once and falls
    through to the default instead of failing the build.
    """
    value = (voice or "").strip()
    if value.lower() in ("", "default", "voicestudio"):
        value = default_profile()
    profiles = list_profiles()
    if not profiles:
        sys.exit("[prompt2render] voicestudio has no voice profiles — clone one first")
    for p in profiles:
        if value == p.get("id"):
            return p
    named = [p for p in profiles
             if str(p.get("name", "")).lower() == value.lower()]
    if named:
        # Re-recording a voice in VoiceStudio adds a profile with the same
        # name; the newest take is the one meant. Pin an id to override.
        named.sort(key=lambda p: p.get("created_at") or 0, reverse=True)
        if len(named) > 1:
            _warn_once(f"voicestudio has {len(named)} profiles named {value!r} "
                       f"— using the newest ({named[0]['id']}); set "
                       "P2R_VOICESTUDIO_PROFILE to an id to pin another")
        return named[0]
    names = ", ".join(sorted(str(p.get("name", "?")) for p in profiles))
    cfg.warn(f"voicestudio has no profile {value!r} — using {default_profile()!r} "
             f"instead (available: {names})")
    for p in profiles:
        if str(p.get("name", "")).lower() == default_profile().lower() \
                or p.get("id") == default_profile():
            return p
    return profiles[0]


def ref_cache_dir() -> Path:
    """Trimmed references live outside the repo so a voice never gets committed."""
    env = os.environ.get("P2R_VOICESTUDIO_CACHE", "").strip()
    return Path(env).expanduser() if env else \
        Path.home() / ".cache" / "prompt2render" / "voicestudio"


def max_ref_seconds() -> float:
    try:
        info = _get_json("/engines/tts", timeout=15.0)
        active = info.get("active")
        for b in info.get("backends") or []:
            if b.get("id") == active and b.get("max_ref_seconds"):
                return float(b["max_ref_seconds"])
    except (SystemExit, Exception):  # noqa: BLE001 — limit is advisory
        pass
    return DEFAULT_MAX_REF_S


def _duration(path: Path) -> float:
    out = cfg.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                   "-of", "default=nw=1:nk=1", str(path)])
    return float(out.stdout.strip())


def _silences(path: Path) -> list[tuple[float, float]]:
    """(start, end) of pauses >= 0.3 s, via ffmpeg silencedetect."""
    out = cfg.run(["ffmpeg", "-v", "info", "-i", str(path), "-af",
                   "silencedetect=noise=-35dB:d=0.3", "-f", "null", "-"])
    text = (out.stderr or "") + (out.stdout or "")
    starts = [float(x) for x in re.findall(r"silence_start: ([0-9.]+)", text)]
    ends = [float(x) for x in re.findall(r"silence_end: ([0-9.]+)", text)]
    return list(zip(starts, ends))


def _trim_window(src: Path, limit: float) -> tuple[float, float]:
    """(start, end) of a reference window <= limit that ends at a pause."""
    total = _duration(src)
    pauses = _silences(src)
    start = 0.0
    if pauses and pauses[0][0] <= 0.05:
        start = max(0.0, pauses[0][1] - 0.15)
        pauses = pauses[1:]
    budget = start + limit - 0.5
    end = None
    for s, e in pauses:
        mid = (s + min(e, s + 0.6)) / 2
        if mid <= budget and mid - start >= MIN_REF_S:
            end = mid
    if end is None:
        end = min(total, budget)
    return round(start, 3), round(end, 3)


def reference(profile: dict) -> dict:
    """Conditioning for a profile: ``{"profile_id"}`` or trimmed ref + text.

    Memoised per process and cached on disk by the profile clip's sha, so
    the trim + transcribe happens once per voice, not once per build.
    """
    pid = str(profile["id"])
    with _ref_lock:
        if pid in _ref_memo:
            return _ref_memo[pid]
        audio = _get(f"/profiles/{pid}/audio", timeout=60.0)
        sha = hashlib.sha256(audio).hexdigest()
        limit = max_ref_seconds()
        cache = ref_cache_dir()
        cache.mkdir(parents=True, exist_ok=True)
        src = cache / f"{pid}-{sha[:12]}.src.wav"
        if not src.exists():
            src.write_bytes(audio)
        dur = _duration(src)
        if dur <= limit:
            ref = {"mode": "profile", "profile_id": pid, "ref_sha256": sha}
        else:
            wav = cache / f"{pid}-{sha[:12]}.ref.wav"
            txt = cache / f"{pid}-{sha[:12]}.ref.txt"
            if not (wav.exists() and txt.exists() and txt.read_text().strip()):
                t0, t1 = _trim_window(src, limit)
                cfg.say(f"voicestudio: profile clip is {dur:.1f}s (> {limit:g}s); "
                        f"using {t0:.1f}-{t1:.1f}s as the reference")
                cfg.run(["ffmpeg", "-y", "-v", "error", "-i", str(src),
                         "-ss", str(t0), "-to", str(t1), "-ac", "1",
                         "-c:a", "pcm_s16le", str(wav)])
                try:
                    body, _ = _post_form("/transcribe", {}, {
                        "audio": (wav.name, wav.read_bytes())}, timeout=300.0)
                except _RetryableError as e:
                    sys.exit(f"[prompt2render] voicestudio could not transcribe the "
                             f"reference window: {e}")
                text = str(json.loads(body.decode("utf-8")).get("text", "")).strip()
                if not text:
                    sys.exit("[prompt2render] voicestudio returned an empty transcript "
                             "for the reference window")
                txt.write_text(text + "\n", encoding="utf-8")
            ref = {"mode": "trimmed", "profile_id": pid, "ref_sha256": sha,
                   "ref_audio": str(wav),
                   "ref_text": txt.read_text(encoding="utf-8").strip()}
        _ref_memo[pid] = ref
        return ref


def cache_meta(profile: dict, text: str, speed: float, pauses: dict, n: int,
               lang: str | None = None) -> dict:
    """Cache fingerprint mirroring voice._meta's contract."""
    ref = reference(profile)
    return {
        "engine": "voicestudio",
        "backend": "voicestudio",
        "voice": profile.get("name", profile["id"]),
        "profile_id": profile["id"],
        "ref_sha256": ref["ref_sha256"],
        "ref_text": ref.get("ref_text"),
        "language": language(lang),
        "seed": seed(),
        "effect": effect_preset(),
        "steps": num_steps(),
        "speed": speed,
        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "pauses": pauses,
        "n_sentences": n,
    }


def _generate(text: str, ref: dict, lang_code: str, speed: float) -> bytes:
    fields = {"text": text, "language": lang_code, "speed": speed,
              "seed": seed(), "effect_preset": effect_preset(),
              "num_step": num_steps()}
    files = {}
    if ref["mode"] == "profile":
        fields["profile_id"] = ref["profile_id"]
    else:
        fields["ref_text"] = ref["ref_text"]
        files["ref_audio"] = (Path(ref["ref_audio"]).name,
                              Path(ref["ref_audio"]).read_bytes())
    body, ctype = _post_form("/generate", fields, files, timeout=timeout_s())
    if "json" in ctype or not body.startswith(b"RIFF"):
        raise _RetryableError(f"/generate returned {ctype or 'no type'}: "
                              f"{body[:300].decode('utf-8', 'replace')}")
    return body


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
    with tempfile.TemporaryDirectory(prefix="prompt2render-vs-") as td:
        src = Path(td) / "src_audio"
        src.write_bytes(data)
        dst = Path(td) / "decoded.wav"
        cfg.run(["ffmpeg", "-y", "-v", "error", "-i", str(src),
                 "-ar", str(VS_SR), "-ac", "1", "-c:a", "pcm_s16le", str(dst)])
        from .voice import _read_wav
        return _read_wav(dst)


def synthesise(sentences, voice: str, speed: float,
               pauses: dict, jobs: int | None = None,
               lang: str | None = None) -> tuple[np.ndarray, list]:
    """Render sentences to one f32 track at VS_SR, with measured cues.

    Same contract as ``voice.synthesise`` (pcm, cues) so ``voice.build``
    treats every backend identically downstream.
    """
    from . import mathspeech
    from .voice import Cue, _fade, pause_after

    require_available()
    profile = resolve_profile(voice)
    name = profile.get("name", profile["id"])
    ref = reference(profile)
    lang_code = language(lang)
    if not 0.5 <= speed <= 2.0:
        sys.exit(f"[prompt2render] voicestudio speed {speed} outside 0.5-2.0")

    prepared = list(sentences)
    idx_text = [(i, mathspeech.speech_text(s.text, lang))
                for i, s in enumerate(prepared) if s.text.strip()]
    if not idx_text:
        sys.exit("[prompt2render] nothing to synthesise — "
                 "the section has no narration")

    n_workers = jobs_count(jobs, len(idx_text))
    attempts = 1 + max_retries()
    cfg.say(f"voicestudio: synthesising {len(idx_text)} sentences "
            f"({n_workers} at a time, profile {name}, lang {lang_code})")
    payloads = [(k, i, text) for k, (i, text) in enumerate(idx_text, 1)]

    def _fetch_one(item: tuple[int, int, str]) -> tuple[int, int, bytes | None, str]:
        k, i, text = item
        last_err = ""
        for attempt in range(1, attempts + 1):
            try:
                data = _generate(text, ref, lang_code, speed)
                cfg.say(f"voicestudio: sentence {k}/{len(idx_text)} done")
                return i, k, data, ""
            except _RetryableError as e:
                last_err = str(e)
                if attempt < attempts:
                    cfg.warn(f"voicestudio: sentence {k}/{len(idx_text)} "
                             f"attempt {attempt}/{attempts} failed "
                             f"({last_err[:200]}) — retrying")
        preview = text[:120] + ("…" if len(text) > 120 else "")
        return i, k, None, f"{last_err} (sentence {k}/{len(idx_text)}: {preview!r})"

    fetched = cfg.parallel(_fetch_one, payloads, n_workers, "voicestudio")
    failed = [(k, err) for _, k, data, err in fetched if data is None]
    if failed:
        _, err = sorted(failed)[0]
        sys.exit(f"[prompt2render] voicestudio generation failed after "
                 f"{attempts} attempt(s): {err} — check VoiceStudio's "
                 "Settings > Logs, or raise P2R_VOICESTUDIO_RETRIES / "
                 "P2R_VOICESTUDIO_TIMEOUT")
    raw_by_index = {i: data for i, _, data, _ in fetched}

    chunks: list[np.ndarray] = []
    cues: list = []
    cursor = 0
    for n, sent in enumerate(prepared):
        if not sent.text.strip():
            continue
        pcm, sr = _wav_bytes_to_pcm(raw_by_index[n])
        if sr != VS_SR:
            with tempfile.TemporaryDirectory(prefix="prompt2render-vs-") as td:
                from .voice import _read_wav, _write_wav
                src, dst = Path(td) / "in.wav", Path(td) / "out.wav"
                _write_wav(pcm, sr, src)
                cfg.run(["ffmpeg", "-y", "-v", "error", "-i", str(src),
                         "-ar", str(VS_SR), "-ac", "1", "-c:a", "pcm_s16le",
                         str(dst)])
                pcm, sr = _read_wav(dst)
        pcm = _fade(pcm, sr)
        start = cursor / sr
        chunks.append(pcm)
        cursor += len(pcm)
        cues.append(Cue(i=len(cues), text=sent.text,
                        start=round(start, 4), end=round(cursor / sr, 4)))
        gap = pause_after(sent, n == len(prepared) - 1, pauses)
        if gap > 0:
            silence = np.zeros(int(round(gap * sr)), dtype=np.float32)
            chunks.append(silence)
            cursor += len(silence)

    return np.concatenate(chunks), cues


def voicestudio_voices() -> list[str]:
    """Profile names this backend offers."""
    try:
        return [str(p.get("name", p.get("id"))) for p in list_profiles()]
    except SystemExit:
        return [default_profile()]
