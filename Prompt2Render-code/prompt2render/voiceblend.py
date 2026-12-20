"""Kokoro voice blending: mix named voice style vectors by weight.

Kokoro-onnx keeps one style embedding per voice in ``voices-v1.0.bin``
(shape ``(510, 1, 256)`` float32) and ``Kokoro.create`` accepts either a
voice *name* or a style *array*. A blend is therefore just a weighted
average of the named vectors, handed straight back to ``create`` through
voice.py's normal worker path -- no second synthesiser, no post-hoc
crossfade, and the same measured-cue bookkeeping as any single voice.

Spec grammar (spaces around names, weights and separators are ignored)::

    af_heart                     a plain voice (not a blend)
    bm_george+af_heart           equal-weight blend
    bm_george:0.7+af_heart:0.3   weighted blend
    bm_george:70+af_heart:30     weights may be percentages

A comma may be used instead of ``+`` (``bm_george:0.7,af_heart:0.3``), so
the older comma-syntax blends keep working.

Weights are relative; they are normalised to sum to 1. A voice listed
twice is summed, and components are sorted by name, so
``bm_george+af_heart`` and ``af_heart:0.5+bm_george:0.5`` canonicalise to
the same cache key and produce identical audio.

Only Kokoro has style vectors, so this module is Kokoro-only by design;
every other backend treats a spec as a literal voice/profile name.
"""
from __future__ import annotations

from typing import Mapping

import numpy as np

SEP = "+"
ALT_SEP = ","                       # accepted synonym for SEP
_WEIGHT_SEP = ":"


class BlendSpecError(ValueError):
    """A blend spec the user wrote but we cannot parse."""


def is_blend(spec: str | None) -> bool:
    """Whether ``spec`` names a blend rather than a single voice."""
    s = spec or ""
    return SEP in s or ALT_SEP in s


def parse(spec: str) -> list[tuple[str, float]]:
    """[(name, weight), ...] normalised to sum 1.0, sorted by name.

    Raises :class:`BlendSpecError` for anything malformed so callers can
    turn it into one actionable CLI failure instead of a traceback.
    """
    if not is_blend(spec):
        raise BlendSpecError(f"{spec!r} is not a blend (no {SEP!r})")
    weights: dict[str, float] = {}
    for raw in spec.replace(ALT_SEP, SEP).split(SEP):
        part = raw.strip()
        if not part:
            raise BlendSpecError(f"empty component in blend {spec!r}")
        name, _, weight_text = part.partition(_WEIGHT_SEP)
        name = name.strip()
        if not name:
            raise BlendSpecError(f"missing voice name in blend {spec!r}")
        if not weight_text.strip():
            weight = 1.0
        else:
            try:
                weight = float(weight_text)
            except ValueError:
                raise BlendSpecError(
                    f"weight {weight_text.strip()!r} for {name!r} is not a "
                    f"number in blend {spec!r}") from None
        if weight <= 0:
            raise BlendSpecError(
                f"weight for {name!r} must be positive (got {weight:g}) "
                f"in blend {spec!r}")
        weights[name] = weights.get(name, 0.0) + weight
    if len(weights) < 2:
        raise BlendSpecError(
            f"a blend needs at least two distinct voices: {spec!r}")
    total = sum(weights.values())
    return [(n, weights[n] / total) for n in sorted(weights)]


def canonical(spec: str) -> str:
    """The stable cache form of a blend spec (non-blends pass through)."""
    if not is_blend(spec):
        return spec
    return SEP.join(f"{n}:{w:.4f}" for n, w in parse(spec))


def describe(spec: str) -> str:
    """Human-readable blend line, e.g. ``bm_george 70% + af_heart 30%``."""
    return " + ".join(f"{n} {w * 100:.0f}%" for n, w in parse(spec))


def blend_style(voices: Mapping[str, "np.ndarray"], spec: str) -> "np.ndarray":
    """Weighted average of the named voices' style vectors.

    ``voices`` is ``Kokoro.voices`` (name -> ndarray). Unknown components
    raise :class:`BlendSpecError` listing what is available.
    """
    parts = parse(spec)
    missing = [n for n, _ in parts if n not in voices]
    if missing:
        available = ", ".join(sorted(str(v) for v in voices)) or "(none)"
        raise BlendSpecError(
            f"unknown voice(s) {', '.join(missing)} in blend {spec!r} — "
            f"available: {available}")
    total: np.ndarray | None = None
    for name, weight in parts:
        vec = np.asarray(voices[name], dtype=np.float32)
        total = vec * weight if total is None else total + vec * weight
    assert total is not None
    return total
