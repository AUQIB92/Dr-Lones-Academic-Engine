"""The Semantic Object Registry.

Domain modules under ``objects/domains/`` register their adapters here via
the ``@register(...)`` decorator at import time. Domain modules are only
imported lazily, the first time :func:`get_registry` is called, so importing
``prompt2render.objects`` itself stays cheap and side-effect free (a
requirement for the render-subprocess import-whitelist carve-out in
``scenes.py``).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Type

from .base import ObjectAdapter, ScientificAccuracy


@dataclass(frozen=True)
class ParamSpec:
    """One documented parameter of a semantic object."""

    name: str
    type_name: str
    default: Any
    description: str = ""


@dataclass(frozen=True)
class ObjectSpec:
    """Registered metadata for one semantic object kind, e.g. ``"GalaxyField"``."""

    name: str
    domain: str
    adapter_cls: Type[ObjectAdapter]
    description: str = ""
    scientific_accuracy: str = ScientificAccuracy.ILLUSTRATIVE.value
    params: tuple[ParamSpec, ...] = ()
    #: Name of the params entry that controls "how many visual elements",
    #: if any (e.g. ``"count"`` for GalaxyField/StarField/ParticleField).
    #: The resolver clamps this value against the active ComplexityBudget
    #: before the adapter is ever constructed.
    budget_param: str | None = None

    def defaults(self) -> dict[str, Any]:
        return {p.name: p.default for p in self.params}


class ObjectRegistry:
    def __init__(self) -> None:
        self._specs: dict[str, ObjectSpec] = {}

    def register(self, spec: ObjectSpec) -> None:
        if spec.name in self._specs:
            raise ValueError(f"semantic object {spec.name!r} is already registered")
        self._specs[spec.name] = spec

    def get(self, name: str) -> ObjectSpec | None:
        return self._specs.get(name)

    def has(self, name: str) -> bool:
        return name in self._specs

    def list(self, domain: str | None = None) -> list[ObjectSpec]:
        specs = list(self._specs.values())
        if domain:
            specs = [s for s in specs if s.domain == domain]
        return sorted(specs, key=lambda s: (s.domain, s.name))

    def domains(self) -> list[str]:
        return sorted({s.domain for s in self._specs.values()})


_REGISTRY = ObjectRegistry()
_DOMAINS_LOADED = False


def _ensure_domains_loaded() -> None:
    global _DOMAINS_LOADED
    if _DOMAINS_LOADED:
        return
    _DOMAINS_LOADED = True
    from .domains import (  # noqa: F401
        astronomy,
        biology,
        computer_science,
        core,
        custom,
        engineering,
        mathematics,
        media,
        physics,
        quantum,
    )


def get_registry() -> ObjectRegistry:
    _ensure_domains_loaded()
    return _REGISTRY


def register(
    name: str,
    *,
    domain: str,
    description: str = "",
    scientific_accuracy: str = ScientificAccuracy.ILLUSTRATIVE.value,
    params: tuple[ParamSpec, ...] = (),
    budget_param: str | None = None,
) -> Callable[[Type[ObjectAdapter]], Type[ObjectAdapter]]:
    """Class decorator registering an :class:`ObjectAdapter` under ``name``."""

    def deco(cls: Type[ObjectAdapter]) -> Type[ObjectAdapter]:
        spec = ObjectSpec(
            name=name,
            domain=domain,
            adapter_cls=cls,
            description=description,
            scientific_accuracy=scientific_accuracy,
            params=params,
            budget_param=budget_param,
        )
        _REGISTRY.register(spec)
        return cls

    return deco


def prompt_catalog(*, max_per_domain: int = 8) -> str:
    """A short, LLM-facing catalog of registered semantic objects.

    Used by both Manim prompt builders (``scenes.build_manim_prompt`` and
    ``GeneratorManimPlugin``) so the catalog text is always in sync with
    what is actually registered -- never hand-maintained twice.

    Each entry includes a short description, not just the name/params --
    dynamic selection (an LLM matching a brief's *concepts* to a *name* it
    has never seen before) depends on that description far more than on
    the parameter list.
    """
    registry = get_registry()
    lines = []
    for domain in registry.domains():
        specs = registry.list(domain)[:max_per_domain]
        lines.append(f"  {domain}:")
        for spec in specs:
            arg_names = ", ".join(p.name for p in spec.params) or "..."
            lines.append(f"    - {spec.name}({arg_names}) -- {spec.description}")
    return "\n".join(lines)


def manim_prompt_block() -> str:
    """The full SEMANTIC OBJECT CATALOG section for a Manim generation prompt.

    Shared verbatim by both Manim code-generation prompt builders
    (``scenes.build_manim_prompt`` and
    ``renderer_manim.generator.GeneratorManimPlugin``) so the instructions
    an LLM sees are identical regardless of which backend is active. Returns
    ``""`` if the registry is empty (never happens in practice, but keeps
    this function total).
    """
    catalog = prompt_catalog()
    if not catalog:
        return ""

    return (
        "SEMANTIC OBJECT CATALOG — MANDATORY MATCHING STEP:\n"
        "    Before writing any Manim code, re-read the ANIMATION BRIEF above and\n"
        "    identify every distinct visual concept it names (a galaxy field, an\n"
        "    orbit, a wave, a neural network, a circuit, whatever it actually\n"
        "    describes). For EACH concept, scan the catalog below by its\n"
        "    description — not just its name — for a matching registered object.\n"
        "    If one matches, call build_object() for that concept instead of\n"
        "    hand-authoring its low-level Manim primitives yourself; pick\n"
        "    parameters yourself from the brief's specifics (count, colors,\n"
        "    physical quantities, etc.) using each entry's own parameter list.\n"
        "    Only hand-author primitives for a concept that has no matching entry\n"
        "    below — do not default to hand-rolled code out of habit when a\n"
        "    catalog entry already covers the concept:\n\n"
        "        from prompt2render.objects import build_object\n"
        '        self.galaxies = build_object("GalaxyField", count=150, distribution="cosmic_web")\n\n'
        f"{catalog}\n\n"
        "    Rules:\n"
        "      * Only call build_object() with names from this catalog — never\n"
        "        invent an object name or a plugin that is not listed.\n"
        "      * Never request a huge count (e.g. count=50000) — pass a\n"
        "        reasonable number; build_object() will clamp it for render\n"
        "        safety regardless, but a reasonable request avoids a visible\n"
        "        downgrade.\n"
        "      * build_object() always returns a real Mobject/VGroup — treat its\n"
        "        result exactly like any other Mobject (add it, animate it,\n"
        "        position it with next_to()/move_to()).\n"
        "      * This is optional: plain Manim primitives remain fully valid for\n"
        "        everything else in the scene.\n"
    )
