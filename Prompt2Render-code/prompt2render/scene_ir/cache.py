"""Deterministic segment caching helpers for Scene IR v1 (spec section 29)."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

from .schema import SceneIR


def _canonical(scene: SceneIR, extra: dict[str, Any] | None = None) -> str:
    payload = {"scene": scene.to_dict(), "extra": extra or {}}
    return json.dumps(payload, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, default=str)


def _default_renderer_version() -> str:
    """Cache-invalidating renderer stamp: Manim target + encoder settings.

    Bumping the targeted Manim version, or changing the configured video
    codec / pixel format / encoder options, changes this string and therefore
    every cache key -- so a segment rendered by one toolchain is never reused
    by another (Manim 0.22's own segment cache does the same internally).
    """
    try:
        from prompt2render import manimver
        base = f"manim-{manimver.target_version()}"
        enc = manimver.encoder_fingerprint()
        return f"{base}+{enc}" if enc else base
    except Exception:
        return "manim-unknown"


def cache_key(scene: SceneIR, renderer_version: str | None = None,
              config: dict[str, Any] | None = None) -> str:
    if renderer_version is None:
        renderer_version = _default_renderer_version()
    blob = _canonical(scene, {"renderer_version": renderer_version,
                              "config": config or {}}).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:32]


def cache_root() -> Path:
    root = os.environ.get("P2R_CACHE_DIR", "").strip()
    if root:
        return Path(root)
    from prompt2render import cfg as _cfg
    return Path(_cfg.ROOT) / "build" / "scene_ir_cache"


def cache_path_for(scene: SceneIR, **kwargs: Any) -> Path:
    from prompt2render import cfg as _cfg
    return (cache_root() / _cfg.safe_path_component(scene.scene_id)
            / (cache_key(scene, **kwargs) + ".json"))


def clear_cache(scene_id: str | None = None) -> int:
    from prompt2render import cfg as _cfg
    root = cache_root()
    if not root.exists():
        return 0
    removed = 0
    targets = ([root / _cfg.safe_path_component(scene_id)]
               if scene_id else [root])
    for target in targets:
        if target.is_file():
            target.unlink()
            removed += 1
        elif target.is_dir():
            for child in sorted(target.rglob("*")):
                if child.is_file():
                    child.unlink()
                    removed += 1
    return removed
