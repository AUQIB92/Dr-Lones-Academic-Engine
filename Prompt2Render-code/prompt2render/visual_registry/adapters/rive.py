"""Rive adapter -- honest stub, deliberately not implemented this pass.

Investigation finding: Rive's own supported runtimes are C++, Web (WASM),
Flutter, iOS, and Android -- there is no first-party Python runtime, and no
unofficial one has matured into something reliable enough to depend on for
a rendering pipeline (the spec explicitly says: "Do NOT invent an API" and
"do not add a fragile dependency merely to claim Rive support"). This
adapter exists so the registry schema/resolver can talk about a
``type="rive"`` asset uniformly with every other type, but it always
reports itself unavailable.

If a verified runtime/bridge becomes available in the future (e.g. a
maintained Python binding to Rive's C runtime, or a server-side Rive
render-to-frames service Prompt2Render is allowed to depend on), the
integration shape would mirror ``lottie.py``'s documented bridge: Rive
asset -> render/conversion stage -> transparent frame sequence -> Manim
composition. Until then, this stays a stub by design, not by omission.
"""
from __future__ import annotations

from typing import Any

from ..models import AdapterCapabilities, VisualAssetSpec
from .base import VisualAdapter


class RiveAdapter(VisualAdapter):
    key = "rive"

    def capabilities(self) -> AdapterCapabilities:
        return AdapterCapabilities(
            available=False,
            notes=(
                "No mature Python runtime for Rive exists (Rive ships C++/Web/"
                "Flutter/iOS/Android runtimes only) -- not implemented by design, "
                "not omission. See this module's docstring."
            ),
        )

    def load(self, spec: VisualAssetSpec) -> Any:
        raise NotImplementedError(
            f"{spec.id}: Rive support is not implemented -- no verified Python "
            "runtime/bridge exists (see adapters/rive.py's docstring). The "
            "resolver should never have selected this adapter."
        )
