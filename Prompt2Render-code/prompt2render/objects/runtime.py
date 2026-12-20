"""The one whitelisted call generated Manim scenes make: ``build_object``.

Kept in its own tiny module (no adapter/domain imports at module scope
beyond what :mod:`resolver` already needs) since this is the single import
target ``scenes.py``'s static import-whitelist carve-out permits inside
generated scene source: ``from prompt2render.objects import build_object``.
"""
from __future__ import annotations

import logging
from typing import Any

from .resolver import resolve_object

_LOG = logging.getLogger("prompt2render.objects")

_LEVELS = {
    "error": logging.WARNING,
    "warning": logging.WARNING,
    "info": logging.INFO,
}


def build_object(name: str, **params: Any) -> Any:
    """Resolve ``name`` through the semantic object registry and return a
    real Manim ``Mobject``/``VGroup``.

    Pass ``_budget="LOW"|"MEDIUM"|"HIGH"|"CINEMATIC"`` to override the
    default MEDIUM complexity budget for this one call.

    Unlike :func:`resolver.resolve_object` (which never raises, by contract,
    for tooling callers), this function -- the one whitelisted call
    generated scenes make -- raises a deterministic ``ValueError`` carrying
    a ``P2R_UNKNOWN_OBJECT`` / ``P2R_OBJECT_VALIDATION_FAILED`` message when
    the request cannot resolve. A silent on-screen ``!`` is never produced:
    the exception fails the smoke test / render, which the repair loop then
    fixes by rewriting the scene.
    """
    budget = params.pop("_budget", "MEDIUM")
    params.pop("_renderer", None)  # accepted for forward compatibility; unused
    resolved = resolve_object(name, params, budget=budget)
    for diag in resolved.diagnostics:
        _LOG.log(_LEVELS.get(diag.severity, logging.INFO), "%s: %s", diag.code, diag.message)
    if resolved.resolved_via == "placeholder":
        detail = "; ".join(d.message for d in resolved.diagnostics) or "resolution failed"
        raise ValueError(
            f"P2R_UNKNOWN_OBJECT: object={name!r}: {detail} Use a registered "
            f"semantic object name with valid parameters, or hand-author "
            f"Manim primitives instead of build_object()."
        )
    return resolved.mobject
