"""Narration for side-by-side lectures (``layout: lecture``).

The lecture path times every beat (one narration sentence) from the text and
its animation. When the project resolves to a real TTS backend instead of
``estimate``, this module voices each sentence once, so the timeline can make
every beat at least as long as its spoken sentence, and then lays the clips
at their beat times into one mastered programme track for Remotion.

Backend precedence matches ``voice.settings``: ``--backend`` > script.md
``tts_backend:`` > ``P2R_TTS_BACKEND``. ``estimate`` (or no backend) keeps the
lecture silent with ``voiceover_cues.md`` for recording, as before.

Work files: ``build/lecture/voice/<stem>/`` (one WAV per sentence at the
backend's native rate + ``meta.json`` fingerprint), ``build/lecture/voice/
raw_master.wav`` and ``narration.wav``; the delivered track is
``<public>/narration.m4a``.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
from pathlib import Path

import numpy as np

from . import cfg, textseg

#: Sentence clips are sliced by their measured cues, so pauses are not wanted.
_NO_PAUSES = {"sentence": 0, "question": 0, "clause": 0, "paragraph": 0}
_SILENT = ("", "estimate", "own", "none", "off")


def settings(script, args=None) -> dict | None:
    """Voice opts for this lecture, or None when it stays silent."""
    from . import voice
    opts = voice.settings(args, script)
    if str(opts["backend"]).strip().lower() in _SILENT:
        return None
    return opts


def _synth(backend: str, sents, voice_name: str, speed: float, lang: str | None):
    """(pcm, cues, native_sr) from the named backend, pauses off."""
    if backend == "voicestudio":
        from . import voicestudio_tts as m
        sr = m.VS_SR
    elif backend == "edge":
        from . import edge_tts as m
        sr = m.EDGE_SR
    elif backend == "voicebox":
        from . import voicebox_tts as m
        sr = m.VB_SR
    elif backend == "gemini":
        from . import gemini_tts as m
        sr = m.GM_SR
    elif backend == "chatterbox":
        from . import chatterbox_tts as m
        sr = m.CB_SR
    elif backend == "kokoclone":
        from . import kokoclone_tts as m
        sr = m.KC_SR
    elif backend == "kokoro":
        from . import voice as m
        sr = m.KOKORO_SR
    else:
        raise SystemExit(f"[prompt2render] lecture voice: unsupported backend {backend!r}")
    pcm, cues = m.synthesise(sents, voice_name, speed, _NO_PAUSES, lang=lang)
    return pcm, cues, sr


def _fingerprint(opts: dict, texts: list[str], lang: str | None) -> dict:
    backend = str(opts["backend"]).strip().lower()
    joined = "\n".join(texts)
    if backend == "voicestudio":
        from . import voicestudio_tts
        profile = voicestudio_tts.resolve_profile(opts["voice"])
        return voicestudio_tts.cache_meta(profile, joined, opts["speed"],
                                          _NO_PAUSES, len(texts), lang=lang)
    return {"backend": backend, "voice": opts["voice"], "speed": opts["speed"],
            "lang": lang, "n_sentences": len(texts),
            "text_sha256": hashlib.sha256(joined.encode("utf-8")).hexdigest()}


def section_durations(d: Path, script, section, opts: dict) -> list[float]:
    """Voice one section (cached) and return each sentence's spoken seconds."""
    from .voice import _write_wav

    lang = script.meta.get("lang")
    sents = textseg.sentences(section.narration, lang)
    texts = [s.text for s in sents]
    vdir = d / "build" / "lecture" / "voice" / section.stem
    meta_f = vdir / "meta.json"
    want = _fingerprint(opts, texts, lang)
    if meta_f.exists():
        have = json.loads(meta_f.read_text(encoding="utf-8"))
        if have.get("fingerprint") == want and all(
                (vdir / f"s{k}.wav").exists() for k in range(len(texts))):
            cfg.say(f"[lecture] voice {section.stem}: cached")
            return have["durations"]

    backend = str(opts["backend"]).strip().lower()
    cfg.say(f"[lecture] voice {section.stem}: {len(texts)} sentences via {backend}")
    pcm, cues, sr = _synth(backend, sents, opts["voice"], opts["speed"], lang)
    if len(cues) != len(texts):
        raise SystemExit(f"[prompt2render] lecture voice {section.stem}: "
                         f"{len(cues)} clips for {len(texts)} sentences")
    vdir.mkdir(parents=True, exist_ok=True)
    durations = []
    for k, c in enumerate(cues):
        clip = pcm[int(round(c.start * sr)):int(round(c.end * sr))]
        _write_wav(clip, sr, vdir / f"s{k}.wav")
        durations.append(round(len(clip) / sr, 3))
    meta_f.write_text(json.dumps({"fingerprint": want, "sr": sr,
                                  "durations": durations}, indent=2),
                      encoding="utf-8")
    return durations


def mixdown(d: Path, manifest: dict, public: Path, rel: str, opts: dict) -> str:
    """Lay every sentence at its beat time, master, return the manifest path."""
    from .voice import _read_wav, _resample_to_work, master

    sr = cfg.AUDIO_SR
    total = int(round(float(manifest["durationInSeconds"]) * sr))
    work = d / "build" / "lecture" / "voice"
    m4a = public / "narration.m4a"
    # Cached: a byte-identical narration.m4a keeps the final render cached too.
    h = hashlib.sha256(json.dumps([total, sr, opts.get("lufs"), opts.get("profile")]).encode())
    for sec in manifest["sections"]:
        for k, beat in enumerate(sec["beats"]):
            src = work / sec["stem"] / f"s{k}.wav"
            h.update(f"{sec['stem']}/{k}@{float(beat['abs']):.4f}".encode())
            h.update(src.read_bytes() if src.exists() else b"missing")
    stamp = work / "narration.fp"
    if m4a.exists() and stamp.exists() and stamp.read_text().strip() == h.hexdigest():
        cfg.say("[lecture] narration mixdown cached")
        return f"{rel}/narration.m4a"
    track = np.zeros(total, dtype=np.float32)
    with tempfile.TemporaryDirectory(prefix="prompt2render-lv-") as td:
        for sec in manifest["sections"]:
            for k, beat in enumerate(sec["beats"]):
                src = work / sec["stem"] / f"s{k}.wav"
                tmp = Path(td) / f"{sec['stem']}_{k}.wav"
                _resample_to_work(src, tmp)
                clip, _ = _read_wav(tmp)
                at = int(round(float(beat["abs"]) * sr))
                end = min(total, at + len(clip))
                if at + len(clip) > total:
                    cfg.warn(f"[lecture] voice {sec['stem']}/{k} runs past the end; trimmed")
                track[at:end] += clip[:end - at]
    from .voice import _write_wav
    raw = work / "raw_master.wav"
    _write_wav(track, sr, raw)
    public.mkdir(parents=True, exist_ok=True)
    master(raw, work / "narration.wav", m4a, float(opts["lufs"]), opts["profile"])
    stamp.write_text(h.hexdigest())
    return f"{rel}/narration.m4a"
