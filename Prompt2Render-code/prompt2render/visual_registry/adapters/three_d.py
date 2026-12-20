"""3D asset adapter -- honest stub, out of scope for this pass.

Manim itself has a ``ThreeDScene``/limited 3D-Mobject surface, but loading
an external, reusable 3D asset (glTF/GLB/OBJ) is a materially different
problem (mesh import, materials, camera rigging) than the SVG/image cases
this pass focuses on, and no 3D-asset library (``trimesh``,
``pygltflib``, ...) is installed or depended on. Reports itself
unavailable rather than a half-working mesh loader.
"""
from __future__ import annotations

from typing import Any

from ..models import AdapterCapabilities, VisualAssetSpec
from .base import VisualAdapter


class ThreeDAdapter(VisualAdapter):
    key = "three_d"

    def capabilities(self) -> AdapterCapabilities:
        return AdapterCapabilities(
            available=False,
            notes="No 3D-asset dependency (trimesh/pygltflib/...) is installed; out of scope this pass.",
        )

    def load(self, spec: VisualAssetSpec) -> Any:
        raise NotImplementedError(
            f"{spec.id}: 3D asset support is not implemented in this pass "
            "(see adapters/three_d.py's docstring)."
        )
