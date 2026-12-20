"""Plugin (optional-dependency) registry.

Tracks the third-party scientific libraries semantic-object adapters can
optionally lean on -- ``scipy``, ``sympy``, ``networkx``, ``astropy``,
``manim_physics`` -- without ever importing the heavy package itself just to
check availability (``importlib.util.find_spec`` only touches the finder,
not the module body). An unavailable plugin is reported, never raised: every
adapter that declares a dependency here must have a native fallback.
"""
from __future__ import annotations

import importlib.metadata
import importlib.util
from dataclasses import dataclass


@dataclass(frozen=True)
class PluginInfo:
    name: str
    installed: bool
    version: str | None
    supported_domains: tuple[str, ...]
    provided_objects: tuple[str, ...]
    reliability: str  # "stable" | "experimental"
    install_hint: str


#: Static metadata for every optional library the object registry knows
#: about. ``numpy``/``matplotlib`` are already hard requirements of
#: Prompt2Render (see requirements.txt) and are listed here only so
#: `doctor`/`plugins list` give one complete picture.
_TRACKED: dict[str, dict] = {
    "numpy": dict(
        supported_domains=("core", "mathematics", "physics", "astronomy", "quantum"),
        provided_objects=(),
        reliability="stable",
        install_hint="already a core dependency (requirements.txt)",
    ),
    "matplotlib": dict(
        supported_domains=("core",),
        provided_objects=(),
        reliability="stable",
        install_hint="already a core dependency (requirements.txt)",
    ),
    "scipy": dict(
        supported_domains=("physics", "engineering"),
        provided_objects=("Wave", "ElectricField", "MagneticField"),
        reliability="stable",
        install_hint='pip install "prompt2render[science]"',
    ),
    "sympy": dict(
        supported_domains=("mathematics",),
        provided_objects=("FunctionPlot",),
        reliability="stable",
        install_hint='pip install "prompt2render[science]"',
    ),
    "networkx": dict(
        supported_domains=("computer_science", "mathematics"),
        provided_objects=("NeuralNetwork", "GraphNet", "Tree"),
        reliability="stable",
        install_hint='pip install "prompt2render[science]"',
    ),
    "astropy": dict(
        supported_domains=("astronomy",),
        provided_objects=("Orbit", "Planet", "CosmicExpansion"),
        reliability="experimental",
        install_hint='pip install "prompt2render[astronomy]"',
    ),
    "manim_physics": dict(
        supported_domains=("physics",),
        provided_objects=("Wave", "ElectricField", "MagneticField"),
        reliability="experimental",
        install_hint='pip install "prompt2render[physics]"',
    ),
}


def _probe(name: str) -> tuple[bool, str | None]:
    try:
        spec = importlib.util.find_spec(name)
    except (ImportError, ValueError, ModuleNotFoundError, AttributeError):
        return False, None
    if spec is None:
        return False, None
    dist_name = name.replace("_", "-")
    for candidate in (dist_name, name):
        try:
            return True, importlib.metadata.version(candidate)
        except importlib.metadata.PackageNotFoundError:
            continue
        except Exception:  # noqa: BLE001 - version lookup is best-effort only
            continue
    return True, None


class PluginRegistry:
    """Detected availability of every tracked optional library."""

    def __init__(self) -> None:
        self._infos: dict[str, PluginInfo] = {}
        for name, meta in _TRACKED.items():
            installed, version = _probe(name)
            self._infos[name] = PluginInfo(
                name=name,
                installed=installed,
                version=version,
                supported_domains=tuple(meta["supported_domains"]),
                provided_objects=tuple(meta["provided_objects"]),
                reliability=meta["reliability"],
                install_hint=meta["install_hint"],
            )

    def all(self) -> list[PluginInfo]:
        return sorted(self._infos.values(), key=lambda p: p.name)

    def get(self, name: str) -> PluginInfo | None:
        return self._infos.get(name)

    def is_available(self, name: str) -> bool:
        info = self._infos.get(name)
        if info is not None:
            return info.installed
        # An adapter dependency we don't have static metadata for yet --
        # probe it directly rather than silently reporting "unavailable".
        installed, _ = _probe(name)
        return installed


_REGISTRY: PluginRegistry | None = None


def get_plugin_registry() -> PluginRegistry:
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = PluginRegistry()
    return _REGISTRY
