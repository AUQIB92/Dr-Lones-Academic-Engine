"""Object resolution: name + params -> a real, render-safe Manim Mobject.

``resolve_object`` is the one place the "never silently fail, never crash a
render" contract is enforced: an unknown name, a bad parameter, an
over-budget count, or an adapter that raises inside ``create()`` all degrade
to a small visible placeholder plus a diagnostic, instead of propagating an
exception into the caller's render subprocess.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .base import ObjectAdapter
from .budget import DEFAULT_BUDGET, downgrade_count
from .plugins import get_plugin_registry
from .registry import get_registry


@dataclass(frozen=True)
class Diagnostic:
    severity: str  # "info" | "warning" | "error"
    code: str  # "object_resolution_failure" | "complexity_warning" | "missing_dependency_fallback"
    message: str
    object_name: str | None = None


@dataclass
class ResolvedObject:
    mobject: Any
    diagnostics: list[Diagnostic]
    object_name: str
    resolved_via: str  # "native" | "plugin" | "fallback" | "placeholder"


def _placeholder(text: str = "P2R_OBJECT_PLACEHOLDER"):
    """Visible fallback mobject. Never a bare ``?``/``!`` glyph.

    The text names the deterministic ``P2R_*`` error so a placeholder that
    ever does reach the screen is diagnosable (and greppable in logs)
    instead of a mysterious symbol. Prefer raising in ``build_object``
    (which turns these paths into repair-loop findings); this fallback
    exists only for the never-raise ``resolve_object`` contract.
    """
    from manim import RED, Text

    return Text(text, color=RED, font_size=24)


def resolve_object(
    name: str,
    parameters: dict[str, Any] | None = None,
    *,
    budget: str = DEFAULT_BUDGET.value,
) -> ResolvedObject:
    """Resolve a semantic object name to a concrete, render-safe Mobject.

    Resolution order: registered native adapter -> (adapter decides whether
    an available plugin augments it) -> native fallback inside the same
    adapter when a declared optional dependency is missing -> a visible
    placeholder if resolution cannot succeed at all. This function never
    raises.
    """
    parameters = dict(parameters or {})
    diagnostics: list[Diagnostic] = []
    registry = get_registry()
    spec = registry.get(name)

    if spec is None:
        diagnostics.append(
            Diagnostic(
                "error",
                "object_resolution_failure",
                f"P2R_UNKNOWN_OBJECT: object={name!r} is not a registered semantic "
                f"object. Known domains: {', '.join(registry.domains()) or '(none registered)'}.",
                object_name=name,
            )
        )
        return ResolvedObject(
            _placeholder(f"P2R_UNKNOWN_OBJECT:{name}"), diagnostics, name, "placeholder"
        )

    merged = {**spec.defaults(), **parameters}

    if spec.budget_param and spec.budget_param in merged:
        requested = merged[spec.budget_param]
        final, downgraded = downgrade_count(requested, budget)
        if downgraded:
            diagnostics.append(
                Diagnostic(
                    "warning",
                    "complexity_warning",
                    f"COMPLEXITY_WARNING: {name} requested {spec.budget_param}={requested}; "
                    f"reduced to {final} for render safety under the {budget} budget.",
                    object_name=name,
                )
            )
        merged[spec.budget_param] = final

    try:
        adapter: ObjectAdapter = spec.adapter_cls(**merged)
    except Exception as exc:  # noqa: BLE001 - a bad adapter must not crash the render
        diagnostics.append(
            Diagnostic(
                "error",
                "object_resolution_failure",
                f"P2R_OBJECT_VALIDATION_FAILED: object={name!r} could not be constructed with "
                f"params {merged!r}: {exc}",
                object_name=name,
            )
        )
        return ResolvedObject(
            _placeholder(f"P2R_OBJECT_FAILED:{name}"), diagnostics, name, "placeholder"
        )

    errors = adapter.validate()
    if errors:
        diagnostics.append(
            Diagnostic(
                "error",
                "object_resolution_failure",
                f"P2R_OBJECT_VALIDATION_FAILED: object={name!r} rejected parameters: {'; '.join(errors)}",
                object_name=name,
            )
        )
        return ResolvedObject(
            _placeholder(f"P2R_OBJECT_FAILED:{name}"), diagnostics, name, "placeholder"
        )

    plugins = get_plugin_registry()
    resolved_via = "native"
    deps = adapter.get_dependencies()
    if deps:
        missing = [d for d in deps if not plugins.is_available(d)]
        if missing:
            resolved_via = "fallback"
            diagnostics.append(
                Diagnostic(
                    "info",
                    "missing_dependency_fallback",
                    f"{name}: optional {'dependency' if len(missing) == 1 else 'dependencies'} "
                    f"{', '.join(missing)} not installed; using the native fallback implementation.",
                    object_name=name,
                )
            )
        else:
            resolved_via = "plugin"

    try:
        mobject = adapter.create()
    except Exception as exc:  # noqa: BLE001 - adapter.create() must not crash the render
        diagnostics.append(
            Diagnostic(
                "error",
                "object_resolution_failure",
                f"P2R_OBJECT_VALIDATION_FAILED: object={name!r}.create() raised {exc!r}; "
                f"substituting a placeholder so the render can continue.",
                object_name=name,
            )
        )
        return ResolvedObject(
            _placeholder(f"P2R_OBJECT_FAILED:{name}"), diagnostics, name, "placeholder"
        )
    finally:
        try:
            adapter.cleanup()
        except Exception:  # noqa: BLE001 - cleanup is best-effort
            pass

    return ResolvedObject(mobject, diagnostics, name, resolved_via)
