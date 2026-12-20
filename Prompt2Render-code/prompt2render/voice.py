"""Narration: synthesis, pacing and mastering.

Two ideas carry this module.

**Synthesise one sentence at a time.** kokoro's own `create()` phonemises the
whole text, splits it on *spaces* at a 510-phoneme ceiling, trims the silence
off each batch and concatenates — so the seams land mid-clause and the pacing
is whatever falls out. Going sentence by sentence and inserting the pauses
ourselves fixes the pacing, and it hands us something more valuable for free:
**sentence boundaries that are exact by construction**, sample-accurate rather
than estimated. Everything downstream stops guessing.

**Master the programme, not the section.** Integrated loudness is a
programme-level measurement; normalising each section to -14 LUFS separately
flattens the dynamics you wrote in and makes a short punchy section jump. So
sections are concatenated as PCM first, mastered once, and encoded to AAC
exactly once — which also removes the ~4 ms of encoder priming gap that every
per-section AAC concat was accumulating.
"""
from __future__ import annotations

import atexit
import hashlib
import json
import os
import sys
import tempfile
import wave
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from . import abbrev, cfg, lang as _lang, mathspeech, textseg, voiceblend
from .project import Script, Section

ENGINE = 4                      # math-aware speech rendering invalidates old TTS cache
KOKORO_SR = 24000
PHONEME_LIMIT = 500             # kokoro truncates at 510; leave headroom
FADE_MS = 8.0                   # raised-cosine edge on each sentence

#: 10*log10(2). The offset that keeps a dual-mono delivery at the same
#: integrated loudness as the mono master it was made from -- see
#: :func:`_upmix_args` for the measurement and the standard behind it.
_DUAL_MONO_OFFSET_DB = -3.01

# Word-count timing for the `estimate` backend (render-first workflow):
# visuals are generated against silent placeholder timing derived from the
# narration text, and the real voice-over is recorded afterwards + applied
# via `prompt2render retime`. Matches publish.py's "~140 wpm" assumption.
ESTIMATE_WPM_DEFAULT = 140.0
ESTIMATE_MIN_SENT_S = 1.0       # floor per sentence so "Why?" still holds a beat

RAW_EXTS = (".wav", ".flac", ".mp3", ".m4a", ".aac", ".ogg")

_kokoro = None


# ------------------------------------------------------------- backends ----

KOKORO_RELEASE = ("https://github.com/thewh1teagle/kokoro-onnx/releases/"
                  "download/model-files-v1.0")
#: name -> (url, approximate MB), same shape and same _download() as the
#: whisper models in asrmodel.py — sizes are sanity bounds, not checksums.
KOKORO_FILES = {
    "kokoro-v1.0.onnx":      (f"{KOKORO_RELEASE}/kokoro-v1.0.onnx", 326),
    "kokoro-v1.0.int8.onnx": (f"{KOKORO_RELEASE}/kokoro-v1.0.int8.onnx", 92),
    "voices-v1.0.bin":       (f"{KOKORO_RELEASE}/voices-v1.0.bin", 28),
}


def _kokoro_paths() -> tuple[Path, Path]:
    kdir = cfg.ROOT / Path(os.environ.get("P2R_KOKORO_DIR", "tools/kokoro"))
    model = kdir / os.environ.get("P2R_KOKORO_MODEL", "kokoro-v1.0.onnx")
    voices = kdir / "voices-v1.0.bin"
    return model, voices


def fetch_kokoro(force: bool = False, int8: bool = False) -> tuple[Path, Path]:
    """Download the kokoro weights `prompt2render models --kokoro` needs once.

    int8 gets you a ~92 MB model instead of ~326 MB, at a small quality cost —
    the right trade on a CPU-only box. Same atomic-download discipline as the
    whisper models: fetch to .part, size-check, then rename into place.
    """
    from . import asrmodel
    kdir = cfg.ROOT / Path(os.environ.get("P2R_KOKORO_DIR", "tools/kokoro"))
    mname = "kokoro-v1.0.int8.onnx" if int8 else "kokoro-v1.0.onnx"
    for fname in (mname, "voices-v1.0.bin"):
        dst = kdir / fname
        if dst.exists() and not force:
            cfg.say(f"{fname} already present ({dst.stat().st_size/1e6:.1f} MB)")
            continue
        url, mb = KOKORO_FILES[fname]
        asrmodel._download(url, dst, mb)
    return kdir / mname, kdir / "voices-v1.0.bin"


def _ort_threads() -> int:
    """Intra-op threads for the TTS session.

    onnxruntime's CPU provider defaults to one thread per *logical* core,
    which on a machine with SMT means half the threads are fighting their own
    siblings for the same execution units — measurably slower than asking for
    the physical count. There is no portable way to read that, so half the
    logical count is the standard approximation, floored at 2 because a
    single-threaded session is the one setting that is definitely wrong.
    """
    want = cfg.env_int("P2R_TTS_THREADS", 0)
    if want > 0:
        return want
    return max(2, (os.cpu_count() or 4) // 2)


def kokoro():
    """The Kokoro session, loaded once per process.

    Built through an explicit InferenceSession where the installed
    kokoro-onnx allows it, so the thread count above actually takes effect —
    synthesis is the single longest local step in a build and it is entirely
    this session. Any version that does not expose `from_session` falls back
    to the plain constructor and simply runs with onnxruntime's defaults.
    """
    global _kokoro
    if _kokoro is not None:
        return _kokoro
    model, voices = _kokoro_paths()
    if not model.exists() or not voices.exists():
        sys.exit(
            f"[prompt2render] kokoro model files not found under {model.parent}\n"
            "      run: python prompt2render.py models --kokoro  (~350 MB, one time)")
    try:
        from kokoro_onnx import Kokoro
    except ImportError:
        sys.exit("[prompt2render] kokoro-onnx not installed — pip install -r requirements.txt")

    _kokoro = _tuned_session(Kokoro, model, voices) or Kokoro(str(model),
                                                             str(voices))
    return _kokoro


def _tuned_session(Kokoro, model: Path, voices: Path):
    """A Kokoro bound to a thread-tuned onnxruntime session, or None."""
    if not hasattr(Kokoro, "from_session"):
        return None
    try:
        import onnxruntime as ort
        so = ort.SessionOptions()
        so.intra_op_num_threads = _ort_threads()
        so.inter_op_num_threads = 1          # one graph at a time; no gain here
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        sess = ort.InferenceSession(str(model), sess_options=so,
                                    providers=["CPUExecutionProvider"])
        return Kokoro.from_session(sess, str(voices))
    except Exception as e:                   # noqa: BLE001
        cfg.warn(f"could not tune the TTS session ({type(e).__name__}); "
                 "falling back to onnxruntime defaults")
        return None


def voices() -> list[str]:
    return sorted(kokoro().get_voices())


def phoneme_len(text: str) -> int:
    """How many phonemes kokoro would produce. The truncation guard needs this."""
    try:
        return len(kokoro().tokenizer.phonemize(text, "en-us"))
    except Exception:                            # noqa: BLE001
        # espeak can fail on odd input; a character-count proxy is a safe
        # over-estimate and only ever causes a harmless extra split.
        return len(text)


# ------------------------------------------------------------ synthesis ----

@dataclass
class Cue:
    """One spoken sentence, timed against the start of its section."""
    i: int
    text: str
    start: float
    end: float


def _fade(pcm: np.ndarray, sr: int) -> np.ndarray:
    """Raised-cosine edges. kokoro's per-batch trim leaves a click otherwise."""
    n = min(int(sr * FADE_MS / 1000), len(pcm) // 2)
    if n <= 1:
        return pcm
    ramp = 0.5 * (1 - np.cos(np.linspace(0, np.pi, n, dtype=np.float32)))
    out = pcm.copy()
    out[:n] *= ramp
    out[-n:] *= ramp[::-1]
    return out


def estimate_wpm() -> float:
    """Speaking rate for the `estimate` backend (``P2R_ESTIMATE_WPM`` overrides)."""
    return cfg.env_float("P2R_ESTIMATE_WPM", ESTIMATE_WPM_DEFAULT)


def estimate_section(sentences: list[textseg.Sentence], pauses: dict,
                     wpm: float, sr: int) -> tuple[np.ndarray, list[Cue]]:
    """Word-count timing for one section: silent audio + exact cues.

    No synthesiser runs here — duration is ``words / wpm`` per sentence
    (floored so very short sentences still hold a beat) plus the same
    sentence/paragraph pauses the TTS path inserts. Cue text stays the
    original narration so captions and alignment retain the source, and
    ``align`` later clamps to these exact boundaries via
    ``clamp_to_prior`` (the ASR of silence yields no tokens, so the
    estimate survives verbatim with source ``"exact"``).
    """
    chunks: list[np.ndarray] = []
    cues: list[Cue] = []
    cursor = 0                                   # in samples
    for n, sent in enumerate(sentences):
        if not sent.text.strip():
            continue
        dur = max(ESTIMATE_MIN_SENT_S,
                  len(sent.text.split()) / wpm * 60.0)
        nsamples = int(round(dur * sr))
        chunks.append(np.zeros(nsamples, dtype=np.float32))
        start = cursor / sr
        cursor += nsamples
        cues.append(Cue(i=len(cues), text=sent.text,
                        start=round(start, 4), end=round(cursor / sr, 4)))
        gap = pause_after(sent, n == len(sentences) - 1, pauses)
        if gap > 0:
            silence = np.zeros(int(round(gap * sr)), dtype=np.float32)
            chunks.append(silence)
            cursor += len(silence)
    track = np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)
    return track, cues


def pause_after(sent: textseg.Sentence, is_last: bool, pauses: dict) -> float:
    """Seconds of silence to place after this sentence."""
    if is_last:
        # A section ends into a dissolve; give the picture somewhere to land.
        return pauses["paragraph"] / 1000
    if sent.clause_continuation:
        return pauses["clause"] / 1000
    if sent.ends_question:
        return pauses["question"] / 1000
    return pauses["sentence"] / 1000


def _resolve_voice_arg(k, spec: str):
    """A voice name for ``create``, or a blended style vector.

    A plain name passes through untouched; a ``a+b`` / ``a:0.7+b:0.3``
    spec is averaged into one style array (see voiceblend.py). Both are
    validated here, and a bad spec exits with an actionable message since
    it is user input the build cannot recover from.
    """
    if voiceblend.is_blend(spec):
        try:
            return voiceblend.blend_style(k.voices, spec)
        except voiceblend.BlendSpecError as e:
            sys.exit(f"[prompt2render] {e}")
    if spec not in k.get_voices():
        sys.exit(f"[prompt2render] kokoro voice '{spec}' not available — "
                 "run: python prompt2render.py voices")
    return spec


def _synth_one(args: tuple) -> tuple[np.ndarray, int]:
    """Pool worker. Top-level and tuple-argued so it pickles on Windows.

    A dedicated process, not a thread: kokoro-onnx's tokenizer binds
    espeak-ng in-process via ctypes (phonemizer's EspeakWrapper), and that
    binding carries no documented thread-safety guarantee -- concurrent
    calls sharing one loaded library risk silently wrong phonemes, not just
    contention, the same class of hazard stills.py's own docstring notes
    for FreeType. A separate process gets its own espeak-ng load, sidestepping
    the question rather than gambling on it. Each worker pays kokoro()'s
    model-load cost once, amortised across every sentence it synthesises --
    the same tradeoff align.py's --asr-jobs already makes.
    """
    text, voice_name, speed, espeak_lang = args
    k = kokoro()
    pcm, sr = k.create(text, voice=_resolve_voice_arg(k, voice_name),
                       speed=speed, lang=espeak_lang)
    return np.asarray(pcm, dtype=np.float32), sr


# A process pool is expensive to stand up: every worker re-imports the module
# and reloads the ~350 MB kokoro model. `build()` calls `synthesise()` once per
# section, so a pool created (and torn down) inside `synthesise` would reload
# the model once *per section* -- the entire point of the pool is defeated and
# spawn overhead dominates. Keep one pool for the life of the process so each
# worker pays the model-load cost exactly once and reuses it for every
# sentence of every section in the build.
_voice_pool = None


def _voice_pool_get(n: int) -> "ProcessPoolExecutor":
    global _voice_pool
    if _voice_pool is None:
        _voice_pool = ProcessPoolExecutor(max_workers=n)
        atexit.register(_voice_pool_shutdown)
    return _voice_pool


def _voice_pool_shutdown() -> None:
    global _voice_pool
    if _voice_pool is not None:
        _voice_pool.shutdown(wait=False)
        _voice_pool = None


def synthesise(sentences: list[textseg.Sentence], voice: str, speed: float,
               pauses: dict, jobs: int | None = None,
               lang: str | None = None) -> tuple[np.ndarray, list[Cue]]:
    """Render sentences to one f32 track at KOKORO_SR, with measured cues."""
    k = kokoro()
    espeak_lang = _lang.get(lang).espeak
    _resolve_voice_arg(k, voice)             # validate name or blend up front
    if voiceblend.is_blend(voice):
        cfg.say(f"voice blend: {voiceblend.describe(voice)}")

    # Break anything the synthesiser could not take whole *before* rendering,
    # so a long sentence becomes two clauses with a short pause rather than a
    # silently truncated one.
    prepared: list[textseg.Sentence] = []
    for s in sentences:
        prepared.extend(textseg.fit_to_synthesiser(
            s, phoneme_len, PHONEME_LIMIT, lang))

    # The ONNX inference is what actually costs time; everything below stays
    # strictly sequential regardless (cursor position depends on every prior
    # sentence's length, so cue bookkeeping can't parallelise anyway) -- this
    # only precomputes each non-blank sentence's audio, in order, before that
    # loop runs. voice.py used to be the one pipeline stage with no
    # concurrency knob at all; every other stage (align, encode, scenes,
    # check) already has one.
    jobs = jobs or cfg.env_int("P2R_VOICE_JOBS", 1)
    # TTS receives a spoken rendering of recognized math spans. Cue text stays
    # as the original narration so captions and alignment retain the source.
    idx_text = [(i, mathspeech.speech_text(s.text, lang))
                for i, s in enumerate(prepared) if s.text.strip()]
    if jobs > 1 and len(idx_text) > 1:
        n = max(1, min(jobs, len(idx_text)))
        cfg.say(f"synthesising {len(idx_text)} sentences, {n} at a time")
        payload = [(t, voice, speed, espeak_lang) for _, t in idx_text]
        pool = _voice_pool_get(n)
        try:
            computed = list(pool.map(_synth_one, payload))
        except BrokenProcessPool:
            # A worker died (e.g. OOM). Rebuild the pool once and retry rather
            # than silently falling back to serial, which would hide a real
            # backend error and turn a failed build into a cache-looking one.
            cfg.warn("voice worker pool died — rebuilding and retrying")
            _voice_pool_shutdown()
            pool = _voice_pool_get(n)
            computed = list(pool.map(_synth_one, payload))
        except Exception as exc:
            # Do not silently fall back to serial synthesis after a worker
            # failure: a partial process pool can otherwise hide the real
            # backend error and make a failed build look like a cache issue.
            raise RuntimeError(
                f"parallel Kokoro synthesis failed with "
                f"{type(exc).__name__}: {exc}"
            ) from exc
    else:
        computed = [_synth_one((t, voice, speed, espeak_lang)) for _, t in idx_text]
    pcm_by_index = dict(zip((i for i, _ in idx_text), computed))

    chunks: list[np.ndarray] = []
    cues: list[Cue] = []
    cursor = 0                                   # in samples

    for n, sent in enumerate(prepared):
        if not sent.text.strip():
            continue
        pcm, sr = pcm_by_index[n]
        if sr != KOKORO_SR:                      # future-proof, not expected
            sys.exit(f"[prompt2render] kokoro returned {sr} Hz, expected {KOKORO_SR}")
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

    if not chunks:
        sys.exit("[prompt2render] nothing to synthesise — the section has no narration")
    return np.concatenate(chunks), cues


# ------------------------------------------------------------------ i/o ----

def _write_wav(pcm: np.ndarray, sr: int, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    data = (np.clip(pcm, -1.0, 1.0) * 32767.0).astype("<i2")
    with wave.open(str(dst), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(data.tobytes())


def _upmix_args() -> list[str]:
    """ffmpeg output args that deliver ``cfg.DELIVERY_CHANNELS`` channels.

    The whole synthesis and mastering chain is mono on purpose (the sample-exact
    timing arithmetic in this module and align.py assumes one channel), so the
    upmix happens once, here, on the file that leaves the pipeline.

    **Why the -3.01 dB.** A mono signal played on a stereo system is *dual
    mono*: the same signal out of two loudspeakers, which is +3.01 dB of
    acoustic power. BS.1770 measures a single-channel source 3.01 dB lower
    than the same signal duplicated across a stereo pair (the standard's own
    worked example: a 0 dBFS 997 Hz sine measures -3.01 LKFS in one channel
    and 0 LKFS in two). So naively duplicating the mono master into two
    channels does not preserve delivered loudness -- measured on this project's
    own ``build/master.wav``, mono read -14.24 LUFS and a plain dual-mono copy
    read **-11.24 LUFS**, i.e. 3 dB hot, which would make YouTube turn the
    whole video down.

    The correct handling is the one EBU Tech 3344 section 6.16 specifies for
    playback and which almost no consumer device actually implements: apply
    the -3 dB offset to the signal. Applying it here (rather than leaving it to
    the player) is what keeps the delivered integrated loudness at
    ``cfg.LUFS``; verified against the real master: mono -14.24 LUFS, dual-mono
    with this offset -14.25 LUFS, identical duration and sample alignment.

    ``DELIVERY_CHANNELS = 1`` returns the original ``["-ac", "1"]`` and
    restores the previous bytes exactly.
    """
    channels = int(cfg.DELIVERY_CHANNELS)
    if channels <= 1:
        return ["-ac", "1"]
    if channels == 2:
        # c0 = left = mono input, c1 = right = mono input, then the EBU offset.
        return ["-af", f"pan=stereo|c0=c0|c1=c0,volume={_DUAL_MONO_OFFSET_DB}dB",
                "-ac", "2"]
    # Generic N-channel dual-mono: every output channel copies the input.
    spec = f"{channels}c" + "".join(f"|c{i}=c0" for i in range(channels))
    return ["-af", f"pan={spec},volume={_DUAL_MONO_OFFSET_DB}dB",
            "-ac", str(channels)]


def _read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as w:
        if w.getsampwidth() != 2 or w.getnchannels() != 1:
            sys.exit(f"[prompt2render] {path} is not 16-bit mono PCM")
        sr = w.getframerate()
        raw = w.readframes(w.getnframes())
    return np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0, sr


_RESAMPLER: str | None = None


def _resampler() -> str:
    """aresample quality options: soxr when this ffmpeg was built with it,
    else swr's high-quality polyphase filter (ffmpeg 9 builds without libsoxr
    reject ``resampler=soxr`` and write no audio at all)."""
    global _RESAMPLER
    if _RESAMPLER is None:
        import subprocess
        try:
            conf = subprocess.run(["ffmpeg", "-hide_banner", "-buildconf"],
                                  capture_output=True, text=True).stdout
        except OSError:
            conf = ""
        _RESAMPLER = ("resampler=soxr:precision=28" if "libsoxr" in conf
                      else "filter_size=64:phase_shift=10:cutoff=0.97")
    return _RESAMPLER


def _resample_to_work(src: Path, dst: Path) -> None:
    """One high-quality resample to the delivery rate, done exactly once."""
    cfg.run(["ffmpeg", "-y", "-v", "error", "-i", str(src),
             "-af", f"aresample={_resampler()}:osr={cfg.AUDIO_SR}",
             "-ac", "1", "-c:a", "pcm_s16le", str(dst)])


def _decode_recording(src: Path, dst: Path) -> None:
    cfg.run(["ffmpeg", "-y", "-v", "error", "-i", str(src),
             "-af", f"aresample={_resampler()}:osr={cfg.AUDIO_SR}",
             "-ac", "1", "-c:a", "pcm_s16le", str(dst)])


#: Backends whose section output proves a same-named .m4a is ours, not yours
#: (see _is_legacy_preview). Recording-driven backends never produce
#: audio/NN.m4a outputs, so they can never create the ambiguity.
_TTS_BACKENDS = ("kokoro", "kokoclone", "chatterbox", "voicebox", "voicestudio",
                 "gemini", "edge")

#: A legacy preview slice still counts as ours when its measured duration
#: matches the mastered section duration within this tolerance. A real
#: user recording essentially never lands this close to the exact slice.
_LEGACY_PREVIEW_MATCH_S = 0.15


def _is_legacy_preview(path: Path, audio_dir: Path, sec: Section) -> bool:
    """Whether a stem-form ``NN.m4a`` is our own old preview, not a recording.

    Current previews are ``NN.preview.m4a`` and can never collide with a
    recording name (see _slice_previews). But previews written before that
    rename lived at ``NN.m4a`` -- the exact name a phone-recorded ``.m4a``
    also has. Re-ingesting one as a source would master stale audio over
    new narration, so a stem-form ``.m4a`` is still skipped when it
    provably is ours: the section's last voice build used a TTS backend
    *and* the file's measured duration matches audio_map's slice for this
    section. Anything else (no voice meta yet, own/estimate backend, a
    different duration) is your recording. Never raises.
    """
    try:
        proj = audio_dir.parent
        meta_p = proj / "build" / "voice" / sec.stem / "meta.json"
        amap_p = proj / "build" / "audio_map.json"
        if not meta_p.exists() or not amap_p.exists():
            return False
        meta = json.loads(meta_p.read_text(encoding="utf-8"))
        if str(meta.get("backend", "")).strip().lower() not in _TTS_BACKENDS:
            return False
        amap = json.loads(amap_p.read_text(encoding="utf-8"))
        section = (amap.get("sections", {}) or {}).get(sec.stem, {}) or {}
        if section.get("dur") is None:
            return False
        return abs(cfg.duration(path) - float(section["dur"])) <= _LEGACY_PREVIEW_MATCH_S
    # cfg.duration() surfaces a bad file as SystemExit (via cfg.run), not
    # Exception -- either way, doubt means "yours, accept it".
    except (Exception, SystemExit):  # noqa: BLE001
        return False


def find_recording(audio_dir: Path, sec: Section) -> Path | None:
    """A recording you made, if there is one. Never matches our own output.

    Our preview slices are ``<stem>.preview.m4a`` and can never equal a
    recording candidate name, so ``.m4a`` recordings -- the format phones
    and voice recorders produce -- now match like every other extension,
    for every section number. Only a legacy ``<stem>.m4a`` that still
    proves to be our own old preview slice is skipped (see
    _is_legacy_preview). This used to fail exactly at section 10+: for
    sections 1-9 the index-form name (``1.m4a``) dodged the old blanket
    ``.m4a`` exclusion, but at 10 stem and index coincide (``10.m4a``)
    and the recording was mistaken for our output.
    """
    for ext in RAW_EXTS:
        for name in (f"{sec.stem}{ext}", f"{sec.index}{ext}"):
            p = audio_dir / name
            if not p.exists():
                continue
            if (
                ext == ".m4a"
                and name == f"{sec.stem}.m4a"
                and _is_legacy_preview(p, audio_dir, sec)
            ):
                continue
            return p
    return None


# ------------------------------------------------------------- mastering ---

def _chain(profile: str) -> str:
    """The broadcast chain, in the order that actually works.

    HPF first: filtering after measurement would invalidate the measurement,
    which is what the old per-section `loudnorm,highpass` did.

    De-ess *after* the compressor: compression raises sibilance, so de-essing
    its output is what removes it. Note acompressor's threshold is linear
    (0.000976563-1), not dB — 0.089 is about -21 dBFS. Writing "-18dB" here is
    out of range and errors.
    """
    if profile == "voice":                       # a real microphone in a room
        return ("afftdn=nf=-28,"
                "highpass=f=90,"
                "acompressor=threshold=0.063:ratio=3:attack=8:release=150:"
                "makeup=2:knee=6:detection=rms,"
                "deesser=i=0.4:m=0.5:f=0.45:s=o")
    return ("highpass=f=85,"                     # tts: already even
            "acompressor=threshold=0.089:ratio=2.5:attack=12:release=200:"
            "makeup=1.8:knee=6:detection=rms,"
            "deesser=i=0.35:m=0.5:f=0.45:s=o")


def _read_loudnorm_stats(stats: Path) -> dict:
    if not stats.exists():
        sys.exit(f"[prompt2render] loudnorm wrote no stats to {stats}")
    text = stats.read_text(encoding="utf-8")
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        sys.exit(f"[prompt2render] loudnorm wrote invalid stats to {stats}")
    try:
        data = json.loads(text[start:end + 1])
    except json.JSONDecodeError as exc:
        sys.exit(f"[prompt2render] invalid loudnorm JSON in {stats}: {exc}")
    if "input_i" not in data or "input_tp" not in data:
        sys.exit(f"[prompt2render] loudnorm stats missing input_i/input_tp in {stats}")
    return data


def _measure(src: Path, chain: str, lufs: float) -> dict:
    # The stats file lives in a temp dir, not beside the programme: the
    # loudnorm stats_file option value passes through two rounds of
    # filtergraph quote removal on which no inline escaping of a literal
    # single quote survives (verified against ffmpeg 9: every candidate
    # encoding of ".../Einstein's Equations/loudnorm.json" either mangled
    # the path or failed silent while ffmpeg still exited 0 -- the
    # "loudnorm wrote no stats" failure). A system-temp path has no
    # special characters by construction, and nothing else reads the
    # stats file, so its location is an implementation detail.
    with tempfile.TemporaryDirectory(prefix="prompt2render-ln-") as td:
        tmp_stats = Path(td) / "loudnorm.json"
        cfg.run([
            "ffmpeg", "-hide_banner", "-nostats", "-v", "error", "-y",
            "-i", str(src),
            "-af", (f"{chain},loudnorm=I={lufs}:TP={cfg.TRUE_PEAK}:LRA={cfg.LRA}"
                    f":print_format=json:stats_file={cfg.filter_path(tmp_stats)}"),
            "-f", "null", "-",
        ])
        return _read_loudnorm_stats(tmp_stats)


def loudness_of(src: Path) -> dict:
    """Measure a finished file without applying anything. Used by qc."""
    with tempfile.TemporaryDirectory(prefix="prompt2render-ln-") as td:
        stats = Path(td) / "ln.json"
        cfg.run([
            "ffmpeg", "-hide_banner", "-nostats", "-v", "error", "-y",
            "-i", str(src), "-map", "0:a:0",
            "-af", (f"loudnorm=I={cfg.LUFS}:TP={cfg.TRUE_PEAK}:LRA={cfg.LRA}"
                    f":print_format=json:stats_file={cfg.filter_path(stats)}"),
            "-f", "null", "-",
        ])
        return _read_loudnorm_stats(stats)


def _apply(src: Path, dst: Path, chain: str, gain_db: float) -> None:
    """Chain, one static gain, then a peak limiter. Nothing dynamic."""
    # alimiter caps *sample* peaks; true peak is reconstructed between samples
    # and measures a few tenths higher. Give it that margin so the delivered
    # file really is under the target rather than just about.
    limit = 10 ** ((cfg.TRUE_PEAK - 0.3) / 20)   # -1.8 dB -> 0.813 linear
    cfg.run([
        "ffmpeg", "-y", "-hide_banner", "-v", "error", "-i", str(src),
        "-af", (
            f"{chain},"
            f"volume={gain_db:+.3f}dB,"
            # level=0 matters: the default auto-level normalises *up* to the
            # limit and would undo the gain staging. latency=1 compensates the
            # 5 ms lookahead so the limiter cannot shift the programme
            # relative to the alignment.
            f"alimiter=limit={limit:.4f}:attack=5:release=50:level=0:latency=1,"
            f"aresample={_resampler()}:osr={cfg.AUDIO_SR}"
        ),
        "-ar", str(cfg.AUDIO_SR), "-ac", "1", "-c:a", "pcm_s16le", str(dst),
    ])


def master(raw_master: Path, dst_wav: Path, dst_m4a: Path,
           lufs: float, profile: str) -> dict:
    """Measure, apply one static gain, limit the peaks, verify.

    Why not loudnorm's own two-pass `linear=true`: narration at -20 LUFS with
    peaks at -5 dBTP needs +6 dB to reach -14, which would put the peaks above
    0 dBFS. loudnorm sees that, silently gives up on linear, and falls back to
    `dynamic` — gain riding, which is exactly what flattens the pacing the
    pauses were inserted to create. Measured on this very programme.

    So the gain staging is explicit instead: one static gain (dynamics
    untouched, to the sample) followed by a lookahead limiter that only ever
    touches the loudest transients. That is what a mastering engineer does,
    and unlike loudnorm it cannot quietly change strategy on us.
    """
    if not raw_master.exists() or raw_master.stat().st_size <= 44:
        sys.exit(f"[prompt2render] empty or missing raw programme: {raw_master}")

    chain = _chain(profile)

    cfg.say("measuring programme loudness")
    m = _measure(raw_master, chain, lufs)
    gain = lufs - float(m["input_i"])
    cfg.say(f"  {float(m['input_i']):.2f} LUFS, peak {float(m['input_tp']):.2f} "
            f"dBTP -> applying {gain:+.2f} dB")

    _apply(raw_master, dst_wav, chain, gain)

    # Limiting removes a little energy, so verify and trim once rather than
    # assume. One extra audio-only pass; cheap, and it makes the loudness gate
    # deterministic instead of hopeful.
    #
    # The delivery AAC encode reads the same finished WAV and does not depend
    # on what the verification finds, so the two go at once. In the ordinary
    # case (no trim needed) that is one whole pass over the programme saved;
    # in the rare trim case both are simply redone, exactly as before. The
    # AAC is still encoded from the quantised 16-bit file rather than from the
    # filter graph, so the delivered bytes are unchanged.
    def encode_aac() -> None:
        # Upmix for delivery only (see cfg.DELIVERY_CHANNELS). `pan` duplicates
        # the mono channel rather than using `-ac 2`, which would depend on
        # ffmpeg's rematrix defaults; the result is dual-mono, so it is
        # sample-identical in level and timing to what the loudness trim above
        # measured.
        cfg.run(["ffmpeg", "-y", "-hide_banner", "-v", "error",
                 "-i", str(dst_wav), "-c:a", "aac", "-b:a", cfg.AAC_BITRATE,
                 "-ar", str(cfg.AUDIO_SR), *_upmix_args(), str(dst_m4a)])

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_aac = pool.submit(encode_aac)
        got = loudness_of(dst_wav)
        f_aac.result()

    err = lufs - float(got["input_i"])
    if abs(err) > 0.3:
        cfg.say(f"  landed at {float(got['input_i']):.2f} LUFS, "
                f"trimming {err:+.2f} dB")
        _apply(raw_master, dst_wav, chain, gain + err)
        with ThreadPoolExecutor(max_workers=2) as pool:
            f_aac = pool.submit(encode_aac)
            got = loudness_of(dst_wav)
            f_aac.result()

    return {**m, "applied_gain_db": round(gain, 3),
            "output_i": got["input_i"], "output_tp": got["input_tp"],
            "normalization_type": "linear+limit"}


# --------------------------------------------------------------- driver ----

def _meta(backend: str, voice: str, speed: float, text: str,
          pauses: dict, n: int, samples: int,
          lang: str | None = None) -> dict:
    meta = {
        "engine": ENGINE, "backend": backend, "voice": voice, "speed": speed,
        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "pauses": pauses, "n_sentences": n, "samples": samples,
    }
    # Only stamp a language key when it is not the default: that keeps every
    # existing English meta.json byte-identical (and therefore cache-valid).
    if lang and not _lang.is_default(lang):
        meta["lang"] = _lang.normalize(lang)
    return meta


def resolve_lang(script: Script, cli_lang: str | None = None) -> str:
    """Narration language: explicit CLI > script front matter > env > English."""
    raw = (cli_lang or script.meta.get("lang")
           or os.environ.get("P2R_TTS_LANG") or _lang.DEFAULT)
    return _lang.normalize(raw)


def settings(args=None, script: Script | None = None) -> dict:
    """Voice settings from flags, then script, then env, then defaults.

    ``--manual-voice`` is a convenience alias for ``--backend own``: your
    recordings from ``<project>/audio/`` instead of TTS. It wins over an
    explicit ``--backend`` with a warning rather than silently mixing.

    ``script`` (when given) lets ``script.md`` front matter pin the TTS
    backend -- ``tts_backend: edge``, as stamped by ``prompt2render new
    --lang hi-en``. Precedence: explicit ``--backend`` > front matter >
    ``P2R_TTS_BACKEND`` > the built-in default.
    """
    g = lambda n, d: getattr(args, n, None) or d   # noqa: E731
    backend = getattr(args, "backend", None)
    if not backend and script is not None:
        backend = (getattr(script, "meta", None) or {}).get("tts_backend")
    if not backend:
        backend = os.environ.get("P2R_TTS_BACKEND", "chatterbox")
    if getattr(args, "manual_voice", False):
        cli_backend = getattr(args, "backend", None)
        if cli_backend and str(cli_backend).strip().lower() != "own":
            cfg.warn(f"--manual-voice overrides --backend {cli_backend!r} with 'own'")
        backend = "own"
    _be = str(backend).strip().lower()
    if _be == "voicebox":
        default_voice = os.environ.get("P2R_VOICEBOX_PROFILE", "ProfLone").strip() or "ProfLone"
    elif _be == "voicestudio":
        from . import voicestudio_tts
        default_voice = voicestudio_tts.default_profile()
    elif _be == "chatterbox":
        default_voice = "default"
    elif _be == "gemini":
        from . import gemini_tts
        default_voice = gemini_tts.default_voice()
    elif _be == "edge":
        from . import edge_tts
        default_voice = edge_tts.default_voice()
    else:
        default_voice = "bm_george"
    if _be == "edge":
        # Language-aware: leave unset so voice.build resolves the voice from
        # the narration language (--lang hi-en -> hi-IN-MadhurNeural). Only an
        # explicit P2R_EDGE_VOICE pins a voice here.
        default_voice_env = os.environ.get("P2R_EDGE_VOICE", "").strip()
    elif _be == "voicestudio":
        # A profile name, not a kokoro voice: P2R_KOKORO_VOICE=bm_george
        # would only make it warn and fall back.
        default_voice_env = default_voice
    else:
        default_voice_env = os.environ.get("P2R_KOKORO_VOICE", default_voice)
    return {
        "backend": backend,
        "voice": g("voice", default_voice_env),
        "lang": getattr(args, "lang", None),
        "speed": float(g("speed", cfg.env_float("P2R_KOKORO_SPEED", 1.0))),
        "lufs": float(g("lufs", cfg.env_float("P2R_LUFS", cfg.LUFS))),
        "profile": g("audio_profile", "tts"),
        "pauses": {
            "sentence": int(g("pause_sentence",
                              cfg.env_int("P2R_PAUSE_SENTENCE_MS",
                                          cfg.PAUSE_SENTENCE_MS))),
            "question": cfg.PAUSE_QUESTION_MS,
            "clause": cfg.PAUSE_CLAUSE_MS,
            "paragraph": int(g("pause_paragraph",
                               cfg.env_int("P2R_PAUSE_PARAGRAPH_MS",
                                           cfg.PAUSE_PARAGRAPH_MS))),
        },
    }


def build(proj: Path, script: Script, opts: dict, only: str | None = None,
          force: bool = False) -> Path:
    """Synthesise, then master. Returns build/master.wav."""
    cfg.need("ffmpeg", "ffprobe")
    vdir = proj / "build" / "voice"
    vdir.mkdir(parents=True, exist_ok=True)
    audio_dir = proj / "audio"
    audio_dir.mkdir(exist_ok=True)

    backend, pauses = opts["backend"], opts["pauses"]
    lang_code = resolve_lang(script, opts.get("lang"))
    # Pronunciation overrides must be installed before anything computes a
    # spoken form or a cache fingerprint, or they'd only take effect on the
    # next run.
    abbrev.use_project(proj, script.meta)
    if not _lang.is_default(lang_code):
        cfg.say(f"narration language: {_lang.get(lang_code).label} ({lang_code})")
    if backend == "edge" and not str(opts.get("voice") or "").strip():
        from . import edge_tts
        opts["voice"] = edge_tts.default_voice(lang_code)
    used_own = False
    # Whether any section actually needed (re)synthesis this run. Remastering
    # touches build/master.wav's mtime, which both align.py's per-section
    # staleness signature (_section_sig) and generator_manim's cache check
    # treat as "the audio changed" -- if every section was cache-skipped but
    # the master gets rebuilt anyway, that mtime bump falsely invalidates
    # every section's alignment, which then falsely invalidates every
    # section's already-generated Manim code, cascading into a full
    # regenerate-everything run for a no-op rerun.
    changed = False

    for sec in script.sections:
        if only and sec.stem != only:
            continue
        sdir = vdir / sec.stem
        sdir.mkdir(parents=True, exist_ok=True)
        raw, cues_f, meta_f = sdir / "raw.wav", sdir / "sentences.json", sdir / "meta.json"

        own = find_recording(audio_dir, sec)
        if own or backend == "own":
            if not own:
                sys.exit(f"[prompt2render] backend 'own' but no recording for section "
                         f"{sec.stem} in {audio_dir}")
            used_own = True
            src_hash = hashlib.sha256(own.read_bytes()).hexdigest()
            want = {"engine": ENGINE, "backend": "own", "source_sha256": src_hash}
            if raw.exists() and meta_f.exists() and not force \
                    and json.loads(meta_f.read_text()) == want:
                cfg.say(f"section {sec.stem}: recording unchanged, skipping")
                continue
            changed = True
            cfg.say(f"section {sec.stem}: using your recording ({own.name})")
            _decode_recording(own, raw)
            # No exact cues: alignment falls to the ASR rank of the chain.
            cues_f.write_text(json.dumps([]), encoding="utf-8")
            meta_f.write_text(json.dumps(want, indent=2), encoding="utf-8")
            continue

        if backend == "estimate":
            # Render-first placeholder: silent timing from word count, no
            # synthesiser. The real voice-over is recorded after rendering
            # and applied via `prompt2render retime`.
            if not sec.narration.strip():
                sys.exit(f"[prompt2render] section {sec.stem} has no narration text")
            wpm = estimate_wpm()
            sents = textseg.sentences(sec.narration, lang_code)
            want = {
                "engine": ENGINE, "backend": "estimate", "wpm": wpm,
                "text_sha256": hashlib.sha256(
                    sec.narration.encode("utf-8")).hexdigest(),
                "pauses": pauses, "n_sentences": len(sents), "samples": 0,
            }
            if raw.exists() and meta_f.exists() and not force:
                have = json.loads(meta_f.read_text())
                if {k: v for k, v in have.items() if k != "samples"} == \
                   {k: v for k, v in want.items() if k != "samples"}:
                    cfg.say(f"section {sec.stem}: cached, skipping")
                    continue
            changed = True
            pcm, cues = estimate_section(sents, pauses, wpm, cfg.AUDIO_SR)
            _write_wav(pcm, cfg.AUDIO_SR, raw)
            cues_f.write_text(json.dumps([asdict(c) for c in cues], indent=2),
                              encoding="utf-8")
            want["samples"] = len(pcm)
            meta_f.write_text(json.dumps(want, indent=2), encoding="utf-8")
            cfg.say(f"section {sec.stem}: {len(cues)} estimated cues, "
                    f"{len(pcm)/cfg.AUDIO_SR:.1f}s silent @ {wpm:g} wpm")
            continue

        if backend not in ("kokoro", "kokoclone", "chatterbox", "voicebox",
                           "voicestudio", "gemini", "edge"):
            sys.exit(f"[prompt2render] backend '{backend}' is not supported for synthesis "
                     "— use kokoro, kokoclone, chatterbox, voicebox, voicestudio, "
                     "gemini, edge, "
                     "estimate, or record into <project>/audio/")

        if not sec.narration.strip():
            sys.exit(f"[prompt2render] section {sec.stem} has no narration text")

        sents = textseg.sentences(sec.narration, lang_code)
        # Cache on the *spoken* rendering rather than the raw script: that is
        # what actually determines the audio, so a pronunciation change
        # (a language's table, or this project's pronounce.txt) rebuilds
        # exactly the sections whose audio would differ -- and nothing else.
        spoken = "\n".join(mathspeech.speech_text(s.text, lang_code)
                           for s in sents)
        if backend == "kokoclone":
            from . import kokoclone_tts
            voice_id, base_voice, ref = kokoclone_tts.resolve(opts["voice"])
            want = kokoclone_tts.cache_meta(voice_id, base_voice, ref,
                                            spoken, opts["speed"],
                                            pauses, len(sents))
            native_sr = kokoclone_tts.KC_SR
        elif backend == "chatterbox":
            from . import chatterbox_tts
            voice_id, audio_prompt = chatterbox_tts.resolve_voice(opts["voice"])
            want = chatterbox_tts.cache_meta(voice_id, audio_prompt,
                                             spoken, opts["speed"],
                                             pauses, len(sents))
            native_sr = chatterbox_tts.CB_SR
        elif backend == "voicebox":
            from . import voicebox_tts
            profile_id, profile_name = voicebox_tts.resolve_profile(opts["voice"])
            want = voicebox_tts.cache_meta(profile_id, profile_name,
                                           spoken, opts["speed"],
                                           pauses, len(sents))
            native_sr = voicebox_tts.VB_SR
        elif backend == "voicestudio":
            from . import voicestudio_tts
            vs_profile = voicestudio_tts.resolve_profile(opts["voice"])
            want = voicestudio_tts.cache_meta(vs_profile, spoken,
                                              opts["speed"], pauses,
                                              len(sents), lang=lang_code)
            native_sr = voicestudio_tts.VS_SR
        elif backend == "gemini":
            from . import gemini_tts
            voice_id = gemini_tts.resolve_voice(opts["voice"])
            want = gemini_tts.cache_meta(voice_id, spoken,
                                         opts["speed"], pauses, len(sents))
            native_sr = gemini_tts.GM_SR
        elif backend == "edge":
            from . import edge_tts
            edge_voice = edge_tts.resolve_voice(opts["voice"], lang_code)
            want = edge_tts.cache_meta(edge_voice, spoken,
                                       opts["speed"], pauses, len(sents),
                                       lang=lang_code)
            native_sr = edge_tts.EDGE_SR
        else:
            # Canonicalise a blend spec so equivalent spellings ("a+b" and
            # "a:0.5+b:0.5") share one cache entry instead of re-synthesising.
            want_voice = opts["voice"]
            if voiceblend.is_blend(want_voice):
                try:
                    want_voice = voiceblend.canonical(want_voice)
                except voiceblend.BlendSpecError as e:
                    sys.exit(f"[prompt2render] {e}")
            want = _meta(backend, want_voice, opts["speed"], spoken,
                         pauses, len(sents), 0, lang=lang_code)
            native_sr = KOKORO_SR
        if raw.exists() and meta_f.exists() and not force:
            have = json.loads(meta_f.read_text())
            if {k: v for k, v in have.items() if k != "samples"} == \
               {k: v for k, v in want.items() if k != "samples"}:
                cfg.say(f"section {sec.stem}: cached, skipping")
                continue

        changed = True
        cfg.say(f"section {sec.stem}: {len(sents)} sentences "
                f"({opts['voice']} @ {opts['speed']:g}x)")
        if backend == "kokoclone":
            from . import kokoclone_tts
            pcm, cues = kokoclone_tts.synthesise(
                sents, opts["voice"], opts["speed"], pauses,
                jobs=opts.get("jobs"), lang=lang_code)
        elif backend == "chatterbox":
            from . import chatterbox_tts
            pcm, cues = chatterbox_tts.synthesise(
                sents, opts["voice"], opts["speed"], pauses,
                lang=lang_code)
        elif backend == "voicebox":
            from . import voicebox_tts
            pcm, cues = voicebox_tts.synthesise(
                sents, opts["voice"], opts["speed"], pauses,
                lang=lang_code)
        elif backend == "voicestudio":
            from . import voicestudio_tts
            pcm, cues = voicestudio_tts.synthesise(
                sents, opts["voice"], opts["speed"], pauses,
                jobs=opts.get("jobs"), lang=lang_code)
        elif backend == "gemini":
            from . import gemini_tts
            pcm, cues = gemini_tts.synthesise(
                sents, opts["voice"], opts["speed"], pauses,
                jobs=opts.get("jobs"), lang=lang_code)
        elif backend == "edge":
            from . import edge_tts
            pcm, cues = edge_tts.synthesise(
                sents, opts["voice"], opts["speed"], pauses,
                jobs=opts.get("jobs"), lang=lang_code)
        else:
            pcm, cues = synthesise(sents, opts["voice"], opts["speed"], pauses,
                                   jobs=opts.get("jobs"), lang=lang_code)

        with tempfile.TemporaryDirectory(prefix="prompt2render-tts-") as td:
            native = Path(td) / "native.wav"
            _write_wav(pcm, native_sr, native)
            _resample_to_work(native, raw)

        cues_f.write_text(json.dumps([asdict(c) for c in cues], indent=2),
                          encoding="utf-8")
        want["samples"] = len(pcm)
        meta_f.write_text(json.dumps(want, indent=2), encoding="utf-8")
        cfg.say(f"  {len(pcm)/native_sr:.1f}s across {len(cues)} measured cues")

    if only:
        # `--only` is a synthesis/cache operation, not a partial programme
        # master. A programme master necessarily needs every section in order.
        # Refuse here with a useful message instead of failing later on a
        # missing raw.wav from another section.
        missing = [
            sec.stem for sec in script.sections
            if not (vdir / sec.stem / "raw.wav").exists()
        ]
        if missing:
            sys.exit(
                f"[prompt2render] voice --only {only} produced no full master; "
                f"missing section audio: {', '.join(missing)}"
            )

    master_wav = proj / "build" / "master.wav"
    if not changed and not force and master_wav.exists():
        cfg.say("programme master unchanged, skipping remaster")
        return master_wav

    # All synthesis is done; release the worker processes (and their loaded
    # kokoro models) so the ~1.4 GB is not held through the heavy
    # align/Manim/encode stages that follow.
    _voice_pool_shutdown()

    if backend == "estimate":
        return _assemble_silent_master(proj, script, opts)

    return _assemble_master(proj, script, opts, used_own)


def _assemble_master(proj: Path, script: Script, opts: dict,
                     used_own: bool) -> Path:
    """Concat section PCM, master once, slice previews."""
    vdir = proj / "build" / "voice"
    build = proj / "build"
    raw_master = vdir / "raw_master.wav"

    tracks: list[np.ndarray] = []
    for sec in script.sections:
        p = vdir / sec.stem / "raw.wav"
        if not p.exists():
            sys.exit(f"[prompt2render] section {sec.stem} has no voice — run `prompt2render voice` "
                     "for every section before mastering")
        pcm, sr = _read_wav(p)
        if sr != cfg.AUDIO_SR:
            sys.exit(f"[prompt2render] {p} is {sr} Hz, expected {cfg.AUDIO_SR}")
        if pcm.size == 0:
            sys.exit(f"[prompt2render] {p} contains no audio samples")
        tracks.append(pcm)

    if used_own:
        tracks = _match_levels(tracks)

    # Concatenating PCM in memory is exact. Concatenating the encoded AAC (as
    # the old finish stage did) adds ~4 ms of encoder priming per section.
    _write_wav(np.concatenate(tracks), cfg.AUDIO_SR, raw_master)

    master_wav, master_m4a = build / "master.wav", build / "master.m4a"
    stats = master(raw_master, master_wav, master_m4a,
                   opts["lufs"], opts["profile"])

    offsets, clock = {}, 0.0
    for sec, pcm in zip(script.sections, tracks):
        offsets[sec.stem] = {"start": round(clock, 6),
                             "dur": round(len(pcm) / cfg.AUDIO_SR, 6),
                             "samples": len(pcm)}
        clock += len(pcm) / cfg.AUDIO_SR

    (build / "audio_map.json").write_text(json.dumps({
        "sample_rate": cfg.AUDIO_SR, "total": round(clock, 6),
        "lufs_target": opts["lufs"], "measured": stats, "sections": offsets,
    }, indent=2), encoding="utf-8")

    _slice_previews(proj, script, master_wav, offsets)
    cfg.say(f"master: {master_wav.name}  ({clock/60:.2f} min)  "
            f"{float(stats['output_i']):.2f} LUFS, "
            f"{float(stats['output_tp']):.2f} dBTP")

    # Pace is the one thing a synthesised voice gets wrong in a way that is
    # obvious to a listener and invisible in the logs. Say it out loud.
    wpm = script.word_count / (clock / 60) if clock else 0
    note = ""
    if wpm > 170:
        note = "  <- fast for an explainer; try --speed 0.85"
    elif wpm < 120:
        note = "  <- slow; try --speed 1.1"
    cfg.say(f"pace: {script.word_count} words in {clock/60:.1f} min "
            f"= {wpm:.0f} wpm{note}")
    return master_wav


def _assemble_silent_master(proj: Path, script: Script, opts: dict) -> Path:
    """Concat estimate-silence sections without loudness mastering.

    The broadcast chain in :func:`master` measures integrated loudness and
    applies a compensating static gain — on digital silence that gain is
    +infinity, so mastering is skipped deliberately: the concat is written
    as-is and encoded once to AAC. ``finish``/``align`` only need
    ``master.wav`` + ``master.m4a`` + ``audio_map.json`` to exist with the
    right clock, which they do. Recording the real voice-over later and
    running ``retime`` replaces all of this.
    """
    build = proj / "build"
    tracks: list[np.ndarray] = []
    for sec in script.sections:
        p = build / "voice" / sec.stem / "raw.wav"
        if not p.exists():
            sys.exit(f"[prompt2render] section {sec.stem} has no voice — run `prompt2render voice` "
                     "for every section before mastering")
        pcm, sr = _read_wav(p)
        if sr != cfg.AUDIO_SR:
            sys.exit(f"[prompt2render] {p} is {sr} Hz, expected {cfg.AUDIO_SR}")
        tracks.append(pcm)

    programme = np.concatenate(tracks) if tracks else np.zeros(0, dtype=np.float32)
    master_wav, master_m4a = build / "master.wav", build / "master.m4a"
    _write_wav(programme, cfg.AUDIO_SR, master_wav)
    cfg.run(["ffmpeg", "-y", "-hide_banner", "-v", "error",
             "-i", str(master_wav), "-c:a", "aac", "-b:a", cfg.AAC_BITRATE,
             "-ar", str(cfg.AUDIO_SR), "-ac", "1", str(master_m4a)])

    offsets, clock = {}, 0.0
    for sec, pcm in zip(script.sections, tracks):
        offsets[sec.stem] = {"start": round(clock, 6),
                             "dur": round(len(pcm) / cfg.AUDIO_SR, 6),
                             "samples": len(pcm)}
        clock += len(pcm) / cfg.AUDIO_SR

    (build / "audio_map.json").write_text(json.dumps({
        "sample_rate": cfg.AUDIO_SR, "total": round(clock, 6),
        "lufs_target": opts["lufs"],
        "measured": {"normalization_type": "none-estimate",
                     "note": "silent word-count placeholder; record the voice-over, "
                             "then run `prompt2render retime`"},
        "sections": offsets,
    }, indent=2), encoding="utf-8")

    _slice_previews(proj, script, master_wav, offsets)
    cfg.say(f"master: {master_wav.name}  ({clock/60:.2f} min)  "
            "silent estimate — no loudness mastering applied")
    return master_wav


def _match_levels(tracks: list[np.ndarray]) -> list[np.ndarray]:
    """Bring each section toward the programme median before concatenation.

    Sections recorded on different days sit at different levels; fixing that
    before a single programme-wide measurement is the professional order of
    operations.
    """
    def lufs_ish(x: np.ndarray) -> float:
        rms = float(np.sqrt(np.mean(np.square(x)) + 1e-12))
        return 20 * np.log10(max(rms, 1e-9))

    levels = [lufs_ish(t) for t in tracks]
    target = float(np.median(levels))
    out = []
    for t, lv in zip(tracks, levels):
        delta = target - lv
        if abs(delta) > 0.5:
            cfg.say(f"  level match: {delta:+.1f} dB")
            t = t * (10 ** (delta / 20))
        out.append(np.clip(t, -1.0, 1.0))
    return out


def _slice_previews(proj: Path, script: Script, master_wav: Path,
                    offsets: dict) -> None:
    """audio/NN.preview.m4a for auditioning. Never an input to anything.

    The ``.preview`` infix keeps our outputs in a separate namespace from
    your recordings: ``find_recording`` only ever probes ``<stem>`` /
    ``<index>`` + extension names, which can never equal a preview name --
    so a phone-recorded ``10.m4a`` is always yours (previews used to live
    at plain ``NN.m4a`` and shadowed section 10+ recordings; see
    _is_legacy_preview for that migration case).

    One short AAC encode per section, and no section depends on another, so
    they go out together rather than one after the next.
    """
    audio = proj / "audio"
    audio.mkdir(exist_ok=True)

    def slice_one(sec) -> None:
        o = offsets[sec.stem]
        dst = audio / f"{sec.stem}.preview.m4a"
        part = dst.with_name(dst.stem + ".part.m4a")
        cfg.run(["ffmpeg", "-y", "-v", "error",
                 "-ss", f"{o['start']:.6f}", "-t", f"{o['dur']:.6f}",
                 "-i", str(master_wav),
                 "-c:a", "aac", "-b:a", cfg.AAC_BITRATE,
                 "-ar", str(cfg.AUDIO_SR), "-ac", "1",
                 str(part)])
        part.replace(dst)

    cfg.parallel(slice_one, list(script.sections),
                 cfg.env_int("P2R_AUDIO_JOBS", 4), "preview")


def section_cues(proj: Path, stem: str) -> list[Cue]:
    """Exact synthesis cues for a section, or [] when there are none."""
    p = proj / "build" / "voice" / stem / "sentences.json"
    if not p.exists():
        return []
    return [Cue(**c) for c in json.loads(p.read_text(encoding="utf-8"))]


def audio_map(proj: Path) -> dict:
    p = proj / "build" / "audio_map.json"
    if not p.exists():
        sys.exit("[prompt2render] no build/audio_map.json — run `prompt2render voice` first")
    return json.loads(p.read_text(encoding="utf-8"))