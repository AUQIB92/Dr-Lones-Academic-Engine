"""Adapter contract for semantic visual objects.

Every domain adapter (``GalaxyField``, ``Wave``, ``BlochSphere``, ...)
subclasses :class:`ObjectAdapter` and registers itself through
``registry.register(...)``. Adapters must stay cheap and side-effect free:
``create()`` runs not only inside the real ``manim`` render subprocess but
also inside ``scenes._smoke_test_manim_source``'s in-process
``construct()`` execution on every generation attempt, so no adapter may
touch the filesystem, network, or a subprocess, and none may be slow.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from enum import Enum
from typing import Any


class ScientificAccuracy(str, Enum):
    """How literally a viewer should read this object's physics/science.

    Per the extensibility brief: visualization is not simulation unless it
    says so. ``ILLUSTRATIVE`` is the safe default for every adapter that has
    not been deliberately validated against a real physical model.
    """

    ILLUSTRATIVE = "illustrative"
    PHYSICALLY_BASED = "physically_based"
    SIMULATION = "simulation"


class ObjectAdapter(ABC):
    """Base class every semantic object adapter implements.

    Instances are short-lived: constructed with keyword params, asked to
    ``validate()``, asked to ``create()`` once, then discarded.
    """

    def __init__(self, **params: Any) -> None:
        self.params: dict[str, Any] = dict(params)

    def validate(self) -> list[str]:
        """Return human-readable parameter errors. Must never raise."""
        return []

    def estimate_complexity(self) -> int:
        """Rough visual-element count this object will create.

        Used for the `objects inspect` CLI and the harness's complexity
        checks; the actual budget clamp happens on the registry's declared
        ``budget_param`` before construction, not from this estimate, so
        adapters do not need to reconstruct themselves after the fact.
        """
        return 1

    def get_dependencies(self) -> list[str]:
        """Optional third-party import names this adapter prefers.

        Every name here MUST have a native (no-optional-dependency)
        fallback inside ``create()`` -- an unavailable plugin degrades the
        result, it never raises.
        """
        return []

    def get_supported_renderers(self) -> list[str]:
        return ["manim"]

    @abstractmethod
    def create(self) -> Any:
        """Build and return the real Manim ``Mobject``/``VGroup``."""

    def get_bounding_box(self) -> tuple[float, float, float, float]:
        """``(x_min, y_min, x_max, y_max)`` in Manim scene units.

        Best-effort static estimate (no Manim call required); override when
        an adapter's footprint is not roughly a 2x2-unit box around origin.
        """
        return (-1.0, -1.0, 1.0, 1.0)

    def animate(self, kind: str = "reveal") -> Any:
        """A reasonable default ``Animation`` for this object.

        ``kind`` is a loose convention (``"reveal"``, ``"pulse"``,
        ``"expand"``) -- adapters may ignore kinds they don't implement and
        fall back to a plain reveal.
        """
        from manim import FadeIn

        return FadeIn(self.create())

    def cleanup(self) -> None:
        """Release any adapter-held resources. Default: no-op."""
        return None
