"""Quality presets: draft/preview/production/cinematic (spec section 31)."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class QualityPreset:
    name: str
    width: int
    height: int
    fps: int
    manim_quality: str  # l/m/h -> 480p15 / 720p30 / 1080p30
    threejs_samples: int
    description: str


QUALITY_PRESETS: dict[str, QualityPreset] = {
    "draft": QualityPreset("draft", 854, 480, 15, "l", 1,
                           "fast iteration, low resolution"),
    "preview": QualityPreset("preview", 1280, 720, 30, "m", 2,
                             "review timing and composition"),
    "production": QualityPreset("production", 1920, 1080, 30, "h", 4,
                                "default 1080p delivery"),
    "cinematic": QualityPreset("cinematic", 3840, 2160, 30, "h", 8,
                               "4K maximum quality, slow"),
}


def quality_preset(name: str = "production") -> QualityPreset:
    key = (name or "production").strip().lower()
    if key not in QUALITY_PRESETS:
        raise ValueError(f"unknown quality preset {name!r}; "
                         f"known: {sorted(QUALITY_PRESETS)}")
    return QUALITY_PRESETS[key]
