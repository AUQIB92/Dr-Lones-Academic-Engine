"""HITL status-set lookup used by RendererManimPlugin.

Split out of the former monolithic renderer_manim/__init__.py.
"""

from __future__ import annotations

from pathlib import Path

from ... import hitl


def hitl_status_sets(project_dir: Path | None) -> tuple[set[str], set[str]]:
    """Read ``hitl_feedback.json`` and split stems by status.

    Returns ``(rejected, locked)``. A "reject" entry forces a fresh
    regenerate+rerender. An "accept" entry is a hard LOCK: once the user is
    satisfied with a section, it must never be swept into an unrelated
    regeneration pass again — e.g. the align-mtime staleness heuristic
    below, which otherwise cannot tell "this scene's code is stale" apart
    from "some other scene's narration was re-synced, bumping every align
    file's mtime". Without an explicit lock, that kind of incidental
    trigger silently re-runs the (non-deterministic) LLM on a scene the
    user already approved, and it can come back worse.

    Tier 4: a thin wrapper over ``harness.hitl.status_sets`` -- SS14 already
    documented this and ``feedback_hitl`` as two independent parsers of the
    same file; kept as a module-level function here (rather than deleted)
    for the one external call site below and so this stays the module's own
    established entry point.
    """

    return hitl.status_sets(project_dir)
