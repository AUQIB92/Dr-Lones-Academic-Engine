"""The file-backed Visual Asset Registry.

Loads ``registry.json`` (a small, hand-curated proof-of-concept catalog --
see ``docs/VISUAL_REGISTRY.md``) into an in-memory index. Mirrors
``objects/registry.py``'s lazy-singleton pattern
(``get_registry()``/``_ensure_domains_loaded()``) so importing this module
stays cheap and side-effect free, which matters because
``prompt2render.visual_registry`` is allowlisted for import inside the
Manim render subprocess (see ``scenes.py:_is_p2r_visual_registry_module``).
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from ._text import tokenize_many
from .models import VisualAssetSpec
from .validation import validate_entry

logger = logging.getLogger(__name__)

_DEFAULT_REGISTRY_PATH = Path(__file__).resolve().parent / "registry.json"


class AssetRegistry:
    """In-memory index over a loaded ``registry.json``."""

    def __init__(self) -> None:
        self._specs: dict[str, VisualAssetSpec] = {}
        self._load_errors: list[str] = []

    def load(self, path: str | Path | None = None) -> "AssetRegistry":
        """(Re)load entries from ``path`` (default: the bundled registry.json).

        Never raises: a missing file loads an empty registry (with a logged
        error), and a malformed individual entry is skipped -- one bad
        entry must never take down every other registered asset.
        """
        self._specs = {}
        self._load_errors = []

        registry_path = Path(path) if path is not None else _DEFAULT_REGISTRY_PATH

        try:
            raw = json.loads(registry_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self._load_errors.append(f"registry file not found: {registry_path}")
            return self
        except (json.JSONDecodeError, OSError) as exc:
            self._load_errors.append(f"could not read/parse {registry_path}: {exc}")
            return self

        entries = raw.get("assets", raw) if isinstance(raw, dict) else raw
        if not isinstance(entries, list):
            self._load_errors.append(
                f"{registry_path}: expected a list of assets (or {{'assets': [...]}})"
            )
            return self

        for entry in entries:
            if not isinstance(entry, dict):
                self._load_errors.append(f"skipping non-object entry: {entry!r}")
                continue

            errors = validate_entry(entry)
            if errors:
                self._load_errors.append(
                    f"skipping invalid entry {entry.get('id', '?')!r}: {'; '.join(errors)}"
                )
                continue

            # A relative `path` is anchored at registry.json's own directory,
            # never at the process's current working directory -- generated
            # Manim scenes render in a subprocess whose cwd is the project
            # directory, not the repo root, so a bare relative path would
            # silently break there while working fine from a repo-root shell.
            path_value = entry.get("path")
            if path_value and not Path(path_value).is_absolute():
                entry = {**entry, "path": str((registry_path.parent / path_value).resolve())}

            try:
                spec = VisualAssetSpec.from_dict(entry)
            except Exception as exc:  # noqa: BLE001 - one bad entry must not break the load
                self._load_errors.append(
                    f"skipping entry {entry.get('id', '?')!r}: {exc}"
                )
                continue

            if spec.id in self._specs:
                self._load_errors.append(f"duplicate asset id {spec.id!r}; keeping first")
                continue

            self._specs[spec.id] = spec

        for error in self._load_errors:
            logger.warning("visual_registry: %s", error)

        return self

    def load_errors(self) -> list[str]:
        return list(self._load_errors)

    def get(self, asset_id: str) -> VisualAssetSpec | None:
        return self._specs.get(asset_id)

    def has(self, asset_id: str) -> bool:
        return asset_id in self._specs

    def list(self, domain: str | None = None, type: str | None = None) -> list[VisualAssetSpec]:
        specs = list(self._specs.values())
        if domain:
            specs = [s for s in specs if domain in s.domains]
        if type:
            specs = [s for s in specs if s.type == type]
        return sorted(specs, key=lambda s: s.id)

    def domains(self) -> list[str]:
        domains: set[str] = set()
        for spec in self._specs.values():
            domains.update(spec.domains)
        return sorted(domains)

    def search(
        self,
        *,
        tags: tuple[str, ...] = (),
        subject: str = "",
        action: str = "",
        domain: str | None = None,
    ) -> list[VisualAssetSpec]:
        """Cheap keyword-overlap prefilter -- ``ranking.py`` does the real scoring.

        Returns every spec with at least one tag/subject/action term overlap
        (or every spec in ``domain`` if no terms are given), so ranking
        always has real candidates to score rather than an empty list from
        an overly strict filter.
        """
        terms = tokenize_many(subject, action, *tags)

        candidates = self.list(domain=domain)
        if not terms:
            return candidates

        results = []
        for spec in candidates:
            haystack = tokenize_many(
                *spec.semantic_tags, *spec.subjects, *spec.actions, spec.id, spec.style
            )
            if terms & haystack:
                results.append(spec)
        return results


_REGISTRY: AssetRegistry | None = None


def get_asset_registry() -> AssetRegistry:
    """Lazily load-and-cache the default (bundled) asset registry."""
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = AssetRegistry().load()
    return _REGISTRY


def reset_asset_registry() -> None:
    """Drop the cached singleton -- for tests that load a custom registry.json."""
    global _REGISTRY
    _REGISTRY = None
