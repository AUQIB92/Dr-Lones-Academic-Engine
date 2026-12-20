"""A goal-directed, tool-using agent layer over the harness.

The harness already knows how to *detect* defects and how to *repair* one
scene safely. What it did not have was a component that decides, from the
project's real state, what to do next and when to stop -- the pipeline
walks a fixed stage list and the repair controller is invoked by whichever
stage happens to be running.

This package supplies that missing component:

``Budget``      hard ceilings on steps, model calls and artifact mutations.
``ToolRegistry`` a typed, validated surface -- an agent can only do what is
                registered, and a malformed call is rejected, not guessed at.
``Critique``    confidence-gated self-review (1-3) that names the evidence
                it is missing instead of guessing.
``Transcript``  append-only JSONL of every observation, decision, action and
                reflection, flushed as it goes.
``AgentLoop``   observe -> decide -> act -> observe -> reflect, bounded, with
                a deterministic policy that needs no model at all.
``narration``   a deterministic linter for the one artifact every other
                stage depends on and nothing checked: the script.

The zero-cost property is structural, not aspirational: ``Budget`` defaults
to ``max_llm_calls=0``, and the loop's policy is complete without a model.
"""

from __future__ import annotations

from .budget import Budget
from .critique import Critique, parse_critique
from .loop import AgentLoop, AgentRun
from .narration import NarrationReport, lint_script, lint_text
from .tools import Tool, ToolRegistry, ToolResult, validate_args
from .toolsets import AgentSession, build_registry, observe
from .transcript import Transcript

__all__ = [
    "AgentLoop",
    "AgentRun",
    "AgentSession",
    "Budget",
    "Critique",
    "NarrationReport",
    "Tool",
    "ToolRegistry",
    "ToolResult",
    "Transcript",
    "build_registry",
    "lint_script",
    "lint_text",
    "observe",
    "parse_critique",
    "validate_args",
]
