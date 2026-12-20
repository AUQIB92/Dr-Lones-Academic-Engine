"""Procedurally generated sound effects (no samples, no licences).

``cue_track(duration, cues)`` returns a stereo float32 array at ``SR`` with a
soft pad plus one effect per cue; ``write_wav`` saves it. Cue kinds:
  whoosh  section / station change        chime  a value lands (pitch = step)
  thump   a press / impact                riser  build-up into a moment
  tick    small counter tick
"""
from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

SR = 48000
_NOTES = [392.0, 440.0, 523.25, 587.33, 659.25, 783.99, 880.0]


def _lp(x: np.ndarray, k) -> np.ndarray:
    y = np.empty_like(x)
    acc = 0.0
    ks = np.broadcast_to(np.asarray(k, dtype=float), x.shape)
    for i in range(len(x)):
        acc += ks[i] * (x[i] - acc)
        y[i] = acc
    return y


def whoosh(rng, dur=0.7):
    n = int(dur * SR)
    t = np.linspace(0, 1, n)
    return _lp(rng.standard_normal(n), 0.02 + 0.25 * np.sin(np.pi * t) ** 2) * np.sin(np.pi * t) ** 1.5 * 1.2


def chime(f, dur=1.6):
    t = np.arange(int(dur * SR)) / SR
    return sum(a * np.sin(2 * np.pi * f * m * t) * np.exp(-t * d)
               for m, a, d in [(1, 1, 3), (2.01, .4, 5), (3.0, .2, 7), (4.2, .1, 9)]) * .35


def thump(rng):
    t = np.arange(int(.5 * SR)) / SR
    return (np.sin(2 * np.pi * (55 + 90 * np.exp(-t * 25)) * t) * np.exp(-t * 9)
            + .3 * _lp(rng.standard_normal(len(t)), .1) * np.exp(-t * 30)) * .9


def riser(rng, dur=1.5):
    t = np.arange(int(dur * SR)) / SR
    f = 200 + 1200 * (t / dur) ** 2
    return (np.sin(2 * np.pi * np.cumsum(f) / SR) * .15 + _lp(rng.standard_normal(len(t)), .05) * .6) * (t / dur) ** 2


def tick():
    t = np.arange(int(.025 * SR)) / SR
    return np.sin(2 * np.pi * 2400 * t) * np.exp(-t * 300) * .25


def cue_track(duration: float, cues: list[tuple[float, str, int]], pad: float = 0.025, seed: int = 3) -> np.ndarray:
    """cues: (time_s, kind, step). Returns float32 stereo, peak <= 0.9."""
    rng = np.random.default_rng(seed)
    n = int((duration + 0.5) * SR)
    out = np.zeros((n, 2))
    t = np.arange(n) / SR
    if pad > 0:
        p = sum(np.sin(2 * np.pi * f * t + np.sin(2 * np.pi * .07 * t * (i + 1)))
                for i, f in enumerate([65.4, 98, 130.8, 164.8])) * pad
        p *= np.clip(t / 3, 0, 1) * np.clip((duration - t) / 3, 0, 1)
        out[:, 0] += p
        out[:, 1] += p * .96

    def add(at, x, g, pan=0.0):
        i = int(max(0.0, at) * SR)
        x = x[: max(0, n - i)] * g
        out[i:i + len(x), 0] += x * (1 - pan) ** .5
        out[i:i + len(x), 1] += x * (1 + pan) ** .5

    for at, kind, step in cues:
        if kind == "whoosh":
            add(at - 0.25, whoosh(rng), .55, pan=-.3 + .1 * (step % 7))
        elif kind == "chime":
            add(at, chime(_NOTES[step % 7]), .5)
        elif kind == "thump":
            add(at, thump(rng), .7)
        elif kind == "riser":
            add(at - 1.5, riser(rng), .45)
        elif kind == "tick":
            add(at, tick(), .5)
    peak = float(np.abs(out).max() or 1.0)
    return (out / max(1.0, peak / 0.9)).astype(np.float32)


def write_wav(path: Path, data: np.ndarray) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(data, -1, 1) * 32767).astype("<i2").tobytes())
    return path
