"""Cinematic system: reusable camera behaviors, transitions, reveals.

Camera motion must have narrative purpose -- sparing, eased, deterministic.
"""
from __future__ import annotations

BEHAVIORS = (
    "static", "push_in", "pull_out", "orbit", "arc", "dolly",
    "fly_through", "focus", "follow", "look_at", "parallax",
    "reveal", "macro", "wide", "over_the_shoulder", "slow_orbit",
)

# Narrative purpose per behavior (planner guidance, not decoration).
PURPOSE = {
    "static": "clean explanation; default for equations/diagrams",
    "push_in": "focus attention on the key object",
    "pull_out": "reveal scale after a mechanism completes",
    "orbit": "show 3D structure (use slow_orbit; never spin freely)",
    "slow_orbit": "cinematic 3D reveal for major conceptual moments",
    "reveal": "staged emergence: dark -> particle -> object -> scale",
}

TRANSITIONS = (
    "cut", "dissolve", "diagram_to_3d", "equation_to_object",
    "network_2d_to_3d", "field_to_particles", "world_to_summary",
)

REVEAL_PATTERN = ["dark", "particle", "emerge", "scale_reveal",
                  "equation", "mechanism"]


def describe_camera(behavior: str, target: str = "") -> str:
    purpose = PURPOSE.get(behavior, "narrative camera move")
    return f"{behavior} on {target or 'scene'}: {purpose}"


def validate_transition(name: str) -> bool:
    return name in TRANSITIONS


def reveal_steps() -> list[str]:
    return list(REVEAL_PATTERN)
