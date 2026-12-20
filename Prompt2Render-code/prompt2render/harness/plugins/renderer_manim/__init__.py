"""Manim generation and rendering plugins for Prompt2Render.

This package provides four plugin roles, one per module:

1. :mod:`.generator` -- ``GeneratorManimPlugin``
   - LLM-driven alternative code generator.
   - Generates one Manim Scene per section.
   - Does NOT decide whether generated code is accepted.
   - Supports targeted repair through repair_router.

2. :mod:`.renderer` -- ``RendererManimPlugin``
   - Renders generated Manim scenes.
   - The manual ``prompt2render manim`` escape hatch remains available.
   - Emits blocking findings when Manim compilation/rendering fails.

3. :mod:`.assembly` -- ``RendererManimFinishPlugin``
   - Collects per-section clips and produces the final ``--manim`` video.

4. :mod:`.final_qc` -- ``VerifierManimFinalQcPlugin``
   - Final-container QC (video/audio stream presence) on that output.

Acceptance is intentionally downstream:

    generation
        ↓
    code artifact
        ↓
    render
        ↓
    spatial / visual verification
        ↓
    accepted

A generated Python file therefore does not automatically mean that the
scene is accepted.

:mod:`.motion_compiler` holds the shared construction-DSL/source-transform
internals (almost entirely consumed by ``GeneratorManimPlugin``, plus one
shared helper ``_find_section`` also used by ``RendererManimPlugin``).
:mod:`.ket_notation` and :mod:`.hitl_status` hold two small, independent
helpers. This module re-exports the public surface so
``prompt2render.harness.plugins.renderer_manim`` keeps working exactly as
before the split.
"""

from __future__ import annotations

from .ket_notation import MANIM_KET_PRELUDE
from .hitl_status import hitl_status_sets
from .motion_compiler import (
    _compile_construct_method,
    _layout_contract,
    _normalize_manim19,
    _repair_feedback,
    _state_cue_timings,
    _states_from_semantic_ir,
    _storyboard_states_for,
)
from .renderer import RendererManimPlugin, manim_scene
from .generator import GeneratorManimPlugin
from .assembly import RendererManimFinishPlugin, _ffprobe_stream_types
from .final_qc import VerifierManimFinalQcPlugin

__all__ = [
    "MANIM_KET_PRELUDE",
    "hitl_status_sets",
    "GeneratorManimPlugin",
    "RendererManimPlugin",
    "RendererManimFinishPlugin",
    "VerifierManimFinalQcPlugin",
    "manim_scene",
]
