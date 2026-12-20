"""Visual Asset & Animation Registry -- public API.

Two audiences:

* Prompt2Render's own planner/harness code calls :func:`resolve` (Python
  side, before generation) to decide *what* is available for a scene.
* Generated Manim scene code calls :func:`load_visual_asset` (inside the
  render subprocess) to actually construct the Mobject a prior
  :func:`resolve` call already verified exists -- the one and only runtime
  entry point, so generated code never invents an import path or a file
  path itself (see ``docs/VISUAL_REGISTRY.md``).

This module performs no filesystem/network/subprocess I/O at import time
(mirrors ``prompt2render/objects/__init__.py``'s same discipline), which is
required for the render-subprocess import-allowlist carve-out in
``scenes.py:_is_p2r_visual_registry_module``.
"""
from __future__ import annotations

from typing import Any

from . import logging_
from .models import AdapterCapabilities, Diagnostic, LicenseInfo, QualityInfo, VisualAssetSpec, VisualResolution
from .registry import AssetRegistry, get_asset_registry, reset_asset_registry
from .resolver import resolve

__all__ = [
    "AdapterCapabilities",
    "Diagnostic",
    "LicenseInfo",
    "QualityInfo",
    "VisualAssetSpec",
    "VisualResolution",
    "AssetRegistry",
    "get_asset_registry",
    "reset_asset_registry",
    "resolve",
    "load_visual_asset",
    "format_resolutions_block",
    "logging_",
]


def load_visual_asset(asset_id: str, **overrides: Any) -> Any:
    """Construct and return the real Mobject for a previously-resolved asset id.

    ``asset_id`` is whatever :class:`~.models.VisualResolution.asset_id`
    named: a ``registry.json`` id, a ``prompt2render.objects`` semantic
    object name, or a registered procedural capability name -- this
    function tries all three so generated code can call it uniformly
    without knowing which tier resolved it. Raises ``LookupError`` if
    nothing matches; callers (generated Manim code) are expected to have
    only ever been told about an id a prior :func:`resolve` call actually
    verified, so this should not happen in practice, but this function
    itself does not silently substitute a placeholder -- that degradation
    happens one layer up, in ``resolver.py``, where there is enough context
    to log a proper diagnostic.
    """
    registry = get_asset_registry()
    spec = registry.get(asset_id)

    if spec is not None:
        if spec.type == "manim_object":
            from ..objects import build_object

            return build_object(spec.capability, **overrides)

        if spec.type == "procedural":
            from .adapters.procedural import get_capability

            info = get_capability(spec.capability or spec.id)
            if info is None:
                raise LookupError(
                    f"visual asset {asset_id!r} names procedural capability "
                    f"{spec.capability or spec.id!r}, which is not registered"
                )
            return info.func(**overrides)

        from .adapters import get_adapter

        adapter = get_adapter(spec.adapter)
        if adapter is None:
            raise LookupError(f"no adapter registered for {spec.adapter!r} (asset {asset_id!r})")
        return adapter.load(spec)

    # Not in registry.json -- try it as a direct prompt2render.objects/ name
    # (tier 1) or a procedural capability name (tier 3), matching how
    # resolver.py's _resolve_via_objects/_resolve_via_procedural set
    # VisualResolution.asset_id.
    try:
        from ..objects.registry import get_registry as _get_objects_registry

        if _get_objects_registry().has(asset_id):
            from ..objects import build_object

            return build_object(asset_id, **overrides)
    except Exception:  # noqa: BLE001 - objects/ must never be a hard dependency here
        pass

    from .adapters.procedural import get_capability

    info = get_capability(asset_id)
    if info is not None:
        return info.func(**overrides)

    raise LookupError(
        f"visual asset {asset_id!r} was not found in the visual_registry catalog, "
        "prompt2render.objects, or the procedural capability registry"
    )


def format_resolutions_block(resolutions: list[VisualResolution]) -> str:
    """Render verified resolutions as a prompt-injectable block.

    Used by ``harness/plugins/planner_visual_requirements`` and
    ``renderer_manim/generator.py``'s ``_pattern_hints`` so the LLM is told
    the exact, verified call to make -- never asked to guess an asset id,
    an import, or a file path. Returns ``""`` for an empty list so callers
    can splice this in unconditionally.
    """
    resolved = [r for r in resolutions if r.resolved]
    if not resolved:
        return ""

    lines = [
        "VERIFIED VISUAL ASSETS -- MANDATORY REUSE STEP:",
        "    The following visual requirements for this scene already have a verified,",
        "    real implementation. Use the exact call shown -- do not hand-author these",
        "    concepts from scratch, and do not invent a different asset id or import:",
        "",
    ]
    for resolution in resolved:
        call = resolution.constraints.get("call", "")
        lines.append(
            f"      * {resolution.capability}: {call}  "
            f"(confidence={resolution.confidence:.2f} -- {resolution.rationale})"
        )
    lines.append("")
    lines.append(
        "    `load_visual_asset(\"id\")` and `build_object(\"Name\")` are the only two"
    )
    lines.append(
        "    calls that may reference an id/name from this block; both come from"
    )
    lines.append(
        "    `from prompt2render.visual_registry import load_visual_asset` /"
    )
    lines.append("    `from prompt2render.objects import build_object`.")
    return "\n".join(lines)
