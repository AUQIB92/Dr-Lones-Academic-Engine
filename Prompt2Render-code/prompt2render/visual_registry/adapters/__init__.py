"""Visual-asset backend adapters.

Each adapter answers for one ``registry.json`` ``adapter`` value. See
``base.py`` for the shared contract.
"""
from __future__ import annotations

from .base import VisualAdapter
from .image import ImageAdapter
from .lottie import LottieAdapter
from .rive import RiveAdapter
from .svg import SVGAdapter
from .three_d import ThreeDAdapter

_ADAPTERS: dict[str, VisualAdapter] = {
    "svg": SVGAdapter(),
    "image": ImageAdapter(),
    "lottie": LottieAdapter(),
    "rive": RiveAdapter(),
    "three_d": ThreeDAdapter(),
}

__all__ = [
    "VisualAdapter",
    "SVGAdapter",
    "ImageAdapter",
    "LottieAdapter",
    "RiveAdapter",
    "ThreeDAdapter",
    "get_adapter",
    "get_adapter_availability",
]


def get_adapter(key: str) -> VisualAdapter | None:
    return _ADAPTERS.get(key)


def get_adapter_availability() -> dict[str, bool]:
    """``adapter`` key -> is it actually usable right now.

    Read by ``ranking.py``/``resolver.py`` so the resolver never selects an
    asset whose adapter reports itself unavailable (e.g. Lottie/Rive/3D
    today).
    """
    return {key: adapter.is_available() for key, adapter in _ADAPTERS.items()}
