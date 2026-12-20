"""VerifierManimFinalQcPlugin -- final-container QC for --manim mode.

Split out of the former monolithic renderer_manim/__init__.py.
"""

from __future__ import annotations

import re

from ...context import SceneContext
from ...plugin import Plugin

from .assembly import _ffprobe_stream_types


class VerifierManimFinalQcPlugin(Plugin):
    """Superseded by the generic ``verifier_final_qc`` -- kept only so a saved
    config that still enables it does not crash the loader.

    This plugin existed because ``qc.check()`` (``qc.py``) re-inspected
    stills-specific ``.py`` scene modules through ``stills.*`` calls that do not
    exist on the Manim path, so the Manim pipeline had *no* final QC at all and
    this stopgap covered the gap by checking only that ``out/final.mp4`` existed
    with a video and an audio stream.

    That is no longer true: ``qc._gate_layout`` already SKIPs cleanly for a
    project with no scene modules, so every other gate in the suite -- container
    fidelity (resolution/fps/bitrate/channels), loudness, clipping, dead air,
    a/v sync, per-section sync, captions, pacing, black frames, frozen picture
    and caption drift -- is renderer-agnostic and now runs on the Manim path.
    ``cmd_harness`` therefore enables ``verifier_final_qc`` and leaves this one
    disabled; running both would be a strict subset of the work, and would
    collide on the ``final_qc`` effect anyway.

    It is intentionally left importable (and still functional) rather than
    deleted, because the harness re-reads ``config.yaml`` on every run and a
    user's saved config may still say ``enabled: true``.
    """

    name = "verifier_manim_final_qc"

    DEFAULT_TOLERANCE_SECONDS = 5.0

    def declare_dependencies(self) -> list[str]:
        return [
            "final_video",
        ]

    def declare_effects(self) -> list[str]:
        return [
            "check_results",
            "final_qc",
        ]

    def _default_gate(self) -> bool:
        return True

    def run(self, context: SceneContext) -> SceneContext:
        """Delegate to the full QC suite instead of the stream-only stopgap."""
        # Four dots: this module is prompt2render.harness.plugins.renderer_manim.
        # final_qc, so one dot is renderer_manim, two is plugins, three is
        # harness, and four is the prompt2render package that holds qc.
        from .... import qc
        from ....project import parse_script

        script = parse_script(context.prompt)
        status = qc.check(context.project_dir, script, strict=False)
        context.check_results[self.name] = [
            {
                "status": "fail" if status else "pass",
                "stem": "__all__",
                "finding_type": (
                    "final_qc_failure" if status else "final_qc_pass"
                ),
                "category": "TECHNICAL",
                "detail": (
                    "qc.check() reported FAIL gate(s); see out/qc.json"
                    if status
                    else "all qc.check() gates passed"
                ),
            }
        ]
        return context

