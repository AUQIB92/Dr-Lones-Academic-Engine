"""Local single-user dashboard over the CLI pipeline (Phase 1 minimal).

Serves the read model the CLI already writes: director plan, scene
manifests/audits, QC report, script gate. Mutations are limited to
`approve` (the HITL script gate) — stage execution stays in the CLI so
the dashboard can never run two jobs at once by accident.
"""

from .app import app  # noqa: F401

__all__ = ["app"]
