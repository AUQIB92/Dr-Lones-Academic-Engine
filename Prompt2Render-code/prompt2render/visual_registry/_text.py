"""Shared word-tokenization for deterministic keyword matching.

Every matcher in this package (``registry.py:search``,
``ranking.py:_semantic_match``, ``resolver.py``'s objects/ tier,
``adapters/procedural.py:find_capability``) needs the same thing: compare
a free-text subject/action (e.g. ``"gravitational lensing"``) against
space- or underscore-joined tags (e.g. ``"gravitational_lensing"``) without
either embeddings or exact-string equality, which would miss that overlap
entirely. One tiny, deterministic tokenizer shared everywhere keeps the
matching behavior consistent instead of each call site reinventing (and
subtly diverging from) its own.
"""
from __future__ import annotations

import re

_WORD_RE = re.compile(r"[a-z0-9]+")
#: Insert a boundary before an uppercase letter that follows a lowercase
#: one, so CamelCase registry names (e.g. ``GravitationalLens``) tokenize
#: into ``{"gravitational", "lens"}`` instead of one fused word.
_CAMEL_BOUNDARY_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def tokenize(text: str) -> set[str]:
    """Lowercase word set, splitting on CamelCase boundaries and any
    non-alphanumeric run (spaces, underscores, hyphens, ...)."""
    if not text:
        return set()
    spaced = _CAMEL_BOUNDARY_RE.sub(" ", text)
    return set(_WORD_RE.findall(spaced.lower()))


def tokenize_many(*texts: str) -> set[str]:
    words: set[str] = set()
    for text in texts:
        words |= tokenize(text)
    return words
