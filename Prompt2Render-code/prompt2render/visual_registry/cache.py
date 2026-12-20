"""Content-hash cache for generated/converted visual-asset artifacts.

Kept deliberately separate from ``registry.json`` (source metadata) --
per the spec: "keep downloaded/generated assets separate from source
metadata." Nothing in the SVG/image adapters needs this yet (they read a
local file directly); it exists as the interface a future Lottie
frame-sequence bridge or a real asset-download step plugs into without
inventing a new cache scheme at that point.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

_DEFAULT_CACHE_DIR = Path(__file__).resolve().parent / ".cache"


def get_cache_dir() -> Path:
    """The cache directory, overridable via ``P2R_VISUAL_CACHE_DIR``."""
    override = os.environ.get("P2R_VISUAL_CACHE_DIR", "").strip()
    directory = Path(override) if override else _DEFAULT_CACHE_DIR
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def hash_source(data: bytes) -> str:
    """Stable content hash used as the cache key."""
    return hashlib.sha256(data).hexdigest()


def cache_path(key: str, suffix: str = "") -> Path:
    return get_cache_dir() / f"{key}{suffix}"


def is_cached(key: str, suffix: str = "") -> bool:
    return cache_path(key, suffix).exists()


def read_cached(key: str, suffix: str = "") -> bytes | None:
    path = cache_path(key, suffix)
    if not path.exists():
        return None
    try:
        return path.read_bytes()
    except OSError:
        return None


def write_cached(key: str, data: bytes, suffix: str = "") -> Path:
    path = cache_path(key, suffix)
    path.write_bytes(data)
    return path
