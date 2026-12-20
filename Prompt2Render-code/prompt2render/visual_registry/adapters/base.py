"""Adapter contract every visual-asset backend implements.

Mirrors ``prompt2render/objects/base.py:ObjectAdapter``'s discipline
(cheap to construct, explicit capability reporting, never silently pretend
to support an operation) but for file-backed assets: ``load()`` returns a
real Manim ``Mobject``/``VGroup`` given a resolved
:class:`models.VisualAssetSpec`, or raises -- callers (``resolver.py``'s
tiering and ``visual_registry.load_visual_asset``) are responsible for
catching and degrading, exactly like ``objects/resolver.py`` does around
``adapter.create()``.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from ..models import AdapterCapabilities, VisualAssetSpec


class VisualAdapter(ABC):
    """Base class every visual_registry backend adapter implements."""

    #: The ``adapter`` key this class answers for in ``registry.json``
    #: (e.g. ``"svg"``, ``"lottie"``). Subclasses must override.
    key: str = "base"

    @abstractmethod
    def capabilities(self) -> AdapterCapabilities:
        """What this adapter supports right now. Must never raise."""

    @abstractmethod
    def load(self, spec: VisualAssetSpec) -> Any:
        """Build and return a real Manim Mobject for ``spec``.

        May raise -- the caller is responsible for catching and degrading
        (see ``resolver.py``/``visual_registry.load_visual_asset``). An
        adapter must not itself return a placeholder; that decision belongs
        to the caller, which can log a proper diagnostic with full context.
        """

    def is_available(self) -> bool:
        return self.capabilities().available
