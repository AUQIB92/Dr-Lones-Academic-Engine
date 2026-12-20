"""Procedural visual-capability registry.

A capability here is a plain Python callable (NumPy/SciPy/Astropy-backed,
typically) registered under a name via ``@register_capability`` -- the
shape the spec's section 11 example asks for directly. Deliberately
separate from ``prompt2render/objects/registry.py``'s ``@register``
(reusable *Manim object* adapters): this registry is for capabilities that
either produce data feeding a visual (see
``visual_registry/capabilities/astronomy.py``) or construct a Mobject
directly without going through the ``ObjectAdapter`` contract, and keeping
the two registration surfaces separate was a deliberate scope decision
(see the plan's Context section) so ``objects/`` needed zero changes.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from .._text import tokenize_many


@dataclass(frozen=True)
class CapabilityInfo:
    name: str
    func: Callable[..., Any]
    tags: tuple[str, ...] = ()
    domain: str = ""
    description: str = ""
    #: Optional third-party import names this capability needs (e.g.
    #: ``("astropy",)``) -- checked via ``objects/plugins.py``'s existing
    #: availability tracker, not reimplemented here.
    dependencies: tuple[str, ...] = ()


_CAPABILITIES: dict[str, CapabilityInfo] = {}
_DOMAINS_LOADED = False


def register_capability(
    name: str,
    *,
    tags: tuple[str, ...] = (),
    domain: str = "",
    description: str = "",
    dependencies: tuple[str, ...] = (),
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Decorator registering ``func`` as procedural capability ``name``."""

    def deco(func: Callable[..., Any]) -> Callable[..., Any]:
        if name in _CAPABILITIES:
            raise ValueError(f"procedural capability {name!r} is already registered")
        _CAPABILITIES[name] = CapabilityInfo(
            name=name,
            func=func,
            tags=tuple(tags),
            domain=domain,
            description=description,
            dependencies=tuple(dependencies),
        )
        return func

    return deco


def _ensure_domains_loaded() -> None:
    """Lazily import ``visual_registry/capabilities/*`` so their
    ``@register_capability`` decorators run -- mirrors
    ``objects/registry.py:_ensure_domains_loaded()`` exactly, for the same
    reason: importing this module must stay cheap and side-effect free.
    """
    global _DOMAINS_LOADED
    if _DOMAINS_LOADED:
        return
    _DOMAINS_LOADED = True
    from ..capabilities import astronomy  # noqa: F401


def is_capability_available(name: str) -> bool:
    _ensure_domains_loaded()
    info = _CAPABILITIES.get(name)
    if info is None:
        return False
    if not info.dependencies:
        return True
    from ...objects.plugins import get_plugin_registry

    registry = get_plugin_registry()
    return all(registry.is_available(dep) for dep in info.dependencies)


def get_capability(name: str) -> CapabilityInfo | None:
    _ensure_domains_loaded()
    return _CAPABILITIES.get(name)


def list_capabilities(domain: str | None = None) -> list[CapabilityInfo]:
    _ensure_domains_loaded()
    values = list(_CAPABILITIES.values())
    if domain:
        values = [c for c in values if c.domain == domain]
    return sorted(values, key=lambda c: c.name)


def find_capability(subject: str, action: str = "") -> tuple[str, bool] | None:
    """Best keyword-overlap match, mirroring ``resolver.py``'s objects/ tier.

    Returns ``(capability_name, is_available)`` or ``None`` if nothing
    matches at all.
    """
    _ensure_domains_loaded()
    terms = tokenize_many(subject, action)
    if not terms:
        return None

    best_name = None
    best_score = 0
    for info in _CAPABILITIES.values():
        haystack = tokenize_many(*info.tags, info.name)
        overlap = len(terms & haystack)
        if overlap > best_score:
            best_name, best_score = info.name, overlap

    if best_name is None:
        return None

    return best_name, is_capability_available(best_name)
