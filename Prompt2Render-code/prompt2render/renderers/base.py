"""Renderer interface: preflight/validate/render/render_segment/export/cleanup."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class RenderResult:
    ok: bool
    requested_renderer: str = "auto"
    selected_renderer: str = ""
    fallback_reason: str = ""
    outputs: list[Path] = field(default_factory=list)
    duration: float = 0.0
    resolution: tuple[int, int] = (1920, 1080)
    fps: int = 30
    render_time_s: float = 0.0
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "requested_renderer": self.requested_renderer,
            "selected_renderer": self.selected_renderer,
            "fallback_reason": self.fallback_reason,
            "outputs": [str(p) for p in self.outputs],
            "duration": self.duration,
            "resolution": list(self.resolution),
            "fps": self.fps,
            "render_time_s": self.render_time_s,
            "warnings": list(self.warnings),
            "errors": list(self.errors),
        }


class Renderer(ABC):
    name: str = "base"

    @abstractmethod
    def preflight(self, scene: Any) -> list[str]:
        """Return blocking errors (empty = ready). Must be cheap (<1s)."""

    @abstractmethod
    def validate(self, scene: Any) -> list[str]:
        """Strict Scene IR validation scoped to this renderer's needs."""

    @abstractmethod
    def render(self, scene: Any, out: Path, **opts: Any) -> RenderResult:
        """Render a whole scene to `out` (mp4)."""

    def render_segment(self, scene: Any, out: Path, start: float,
                       end: float, **opts: Any) -> RenderResult:
        """Render a time slice; default re-renders whole scene (override)."""
        return self.render(scene, out, **opts)

    def export(self, scene: Any, outdir: Path, **opts: Any) -> list[Path]:
        """Export source (code/html) without encoding; default empty."""
        return []

    def cleanup(self, workdir: Path) -> None:
        """Best-effort temp cleanup; never raises."""
        try:
            import shutil
            if workdir.is_dir():
                shutil.rmtree(workdir, ignore_errors=True)
        except Exception:
            pass
