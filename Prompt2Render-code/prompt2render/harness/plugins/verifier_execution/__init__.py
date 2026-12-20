"""Deterministic pre-render verifier for generated scene modules.

This verifier is intentionally independent of an LLM.

For SceneKit modules it:
    1. Parses/validates the generated source.
    2. Validates documented SceneKit input contracts.
    3. Records literal ``k.*`` calls to a JSON trace.
    4. Emits deterministic blocking findings.

For Manim modules it:
    1. Detects the Manim backend conservatively.
    2. Runs the deterministic Manim source validator.
    3. Does not attempt SceneKit tracing.

This verifier does not prove arbitrary subject-matter correctness.
Semantic correctness belongs to a structured topic/profile verifier or an
optional semantic reviewer.
"""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path
from typing import Any

from ...context import SceneContext
from ...finding import (
    Category,
    Finding,
    Severity,
    next_finding_id,
)
from ...motion import find_storyboard_states
from ...plugin import Plugin
from ...timing import narration_span
from ....scenes import (
    trace_scene_source,
    validate_scene_source,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _is_manim_source(
    source: str,
) -> bool:
    """Detect Manim source using syntax-aware checks where possible."""

    if source and source[0] == "\ufeff":
        source = source.lstrip("\ufeff")
    # Fast string fallback: if source clearly imports manim and defines
    # a Scene class, treat as Manim even if ast.parse fails due to a
    # transient syntax error (e.g. missing colon). This ensures the
    # validator reports a proper Manim syntax error instead of falling
    # through to the SceneKit trace path which then obscures the cause
    # as "invalid syntax line 4" trace failure.
    lower = source.lower()
    has_manim_import = "from manim import" in lower or "import manim" in lower
    has_scene = "class scene" in lower
    try:
        tree = ast.parse(
            source
        )
    except SyntaxError:
        # If it looks like Manim, claim Manim so validate_manim_source
        # reports the syntax error directly.
        if has_manim_import and has_scene:
            return True
        return False

    imports_manim = False
    defines_scene = False

    for node in ast.walk(tree):

        if isinstance(
            node,
            ast.Import,
        ):
            if any(
                alias.name == "manim"
                or alias.name.startswith("manim.")
                for alias in node.names
            ):
                imports_manim = True

        elif isinstance(
            node,
            ast.ImportFrom,
        ):
            if node.module == "manim" or (
                node.module
                and node.module.startswith("manim.")
            ):
                imports_manim = True

        elif isinstance(
            node,
            ast.ClassDef,
        ):
            if node.name.startswith(
                "Scene"
            ):
                defines_scene = True

    return (
        imports_manim
        and defines_scene
    )


def _trace_path(
    artifact_path: Path,
) -> Path:
    return artifact_path.with_suffix(
        ".trace.json"
    )


#: These findings are deterministic static-analysis failures -- a
#: hallucinated Manim/numpy identifier, a nonexistent method, an invalid API
#: call -- not a conceptual/domain-correctness problem. Tagging them CODE
#: (rather than the old blanket SEMANTIC) lets repair_router hand out a
#: repair contract that says "fix the undefined name" instead of "correct
#: the conceptual content", which is what a SEMANTIC contract said and why
#: repair on this finding type kept failing to converge.
_CODE_FINDING_TYPES = {
    "undefined_identifier",
    "undefined_method",
    "invalid_manim_api",
}


#: Every message validate_manim_source/validate_scene_source produces
#: names its line via "line N" or "at line N" -- see scenes.py, every
#: error string ends with one of these. Extracting it here (once, for
#: every call site) rather than at each of the six places _finding() is
#: called is what lets a targeted repair (evidence.py's
#: classify_repair_scope -> build_change_contract -> generator.py) locate
#: the exact statement a finding is about instead of falling back to
#: "somewhere in the file", which is the difference between a scoped fix
#: and always regenerating the whole scene.
_LINE_RE = re.compile(r"\bline\s+(\d+)\b")


def _check_threejs_artifact(
    stem: str,
    artifact_path: Path,
    *,
    gate: bool,
) -> list[dict[str, Any]]:
    """Validate a deterministic Three.js/Hybrid section artifact.

    The artifact is a JSON record (Scene IR + routing decision + clip
    path) written by ``scenes._generate_threejs``, not Python source, so
    the Manim/SceneKit source checks do not apply. Validation is strict
    but static: valid JSON, valid Scene IR v1, a recorded routing
    decision for threejs/hybrid, and an existing clip.
    """

    def fail(message: str, finding_type: str = "execution_failure"):
        return [
            _finding(
                scene_id=stem,
                message=(
                    "PRE-FLIGHT EXECUTION CHECK (threejs): "
                    f"{message}"
                ),
                finding_type=finding_type,
                gate=gate,
            )
        ]

    try:
        record = json.loads(
            artifact_path.read_text(encoding="utf-8")
        )
    except Exception as exc:
        return fail(f"unreadable threejs artifact: {exc}")

    if not isinstance(record, dict) or record.get("backend") not in {
        "threejs", "hybrid", "atlas", "blender", "machine", "beat",
    }:
        return fail(
            "threejs artifact missing backend='threejs'/'hybrid'/'atlas'/'blender'")

    try:
        from ....scene_ir import load_scene_ir

        load_scene_ir(record.get("scene_ir") or {})
    except Exception as exc:
        return fail(f"invalid Scene IR v1: {exc}")

    routing = record.get("routing") or {}
    if routing.get("renderer") not in {"threejs", "hybrid", "atlas",
                                       "blender", "machine", "beat"}:
        return fail("threejs artifact missing a "
                    "threejs/hybrid/atlas/blender routing record")

    clip = record.get("clip")
    if not clip or not Path(str(clip)).exists():
        return fail(f"threejs clip missing on disk: {clip}")

    return []


def _finding(
    *,
    scene_id: str,
    message: str,
    finding_type: str,
    gate: bool,
) -> dict[str, Any]:
    """Create a normalized verifier finding."""

    category = (
        Category.CODE
        if finding_type in _CODE_FINDING_TYPES
        else Category.STRUCTURAL
    )

    result = Finding(
        finding_id=next_finding_id(
            "exec"
        ),
        scene_id=scene_id,
        category=category,
        severity=(
            Severity.BLOCKING
            if gate
            else Severity.WARNING
        ),
        message=message,
    ).as_check_result()

    result["finding_type"] = finding_type

    line_match = _LINE_RE.search(message)

    if line_match:
        result["line"] = int(line_match.group(1))

    return result


def _classify_manim_error(message: str) -> str:
    """Typed routing key for one deterministic Manim preflight error.

    Distinct types matter downstream: the repair router and the evidence
    layer map ``undefined_identifier`` to a code-local repair and
    ``invalid_manim_api`` to a Manim-API repair, instead of treating every
    static error as one undifferentiated execution failure.
    """

    text = str(message or "")

    if "is not defined" in text:
        return "undefined_identifier"

    if "does not exist" in text:
        return "undefined_method"

    if "does not accept" in text:
        return "invalid_manim_api"

    return "execution_failure"


def _safe_narration_cue(
    context: SceneContext,
    stem: str,
) -> int | None:
    """Return the maximum narration cue when available."""

    narration = getattr(
        context,
        "narration",
        {},
    ).get(
        stem
    )

    if not narration:
        return None

    sentences = getattr(
        narration,
        "sentences",
        None,
    )

    if not sentences:
        return None

    return len(sentences) - 1


def _storyboard_motion_by_state(
    context: SceneContext,
    stem: str,
    index: int | None = None,
) -> dict[str, list] | None:
    """Return {state name: motion list} for one storyboard section.

    ``None`` means the section itself could not be found (stem, and index
    when given, both missed) — distinct from a section that was found but
    whose states simply declare no motion.
    """

    states = find_storyboard_states(context, stem, index=index)

    if states is None:
        return None

    return {
        state.get("name"): state.get("motion", [])
        for state in states
        if isinstance(state, dict)
    }


def _safe_narration_duration(
    context: SceneContext,
    stem: str,
) -> float:
    """The section's wall-clock narration span, including inter-sentence
    silence.

    Delegates to ``harness.timing.narration_span`` so this, ``_load_timing``
    and ``verifier_temporal._target_duration`` cannot drift apart again --
    they previously disagreed, this one using the true end while the other
    two summed speech durations and silently dropped every gap.
    """

    narration = getattr(context, "narration", {}).get(stem)

    if not narration:
        return 0.0

    sentences = getattr(narration, "sentences", None)

    if not sentences:
        return 0.0

    return narration_span(sentences)


# ---------------------------------------------------------------------------
# Plugin
# ---------------------------------------------------------------------------

def check_scene_artifact(
    context: SceneContext,
    entry: Any,
    *,
    gate: bool,
) -> list[dict[str, Any]]:
    """Run the deterministic pre-render execution/source check on one scene.

    This is the same logic ``VerifierExecutionPlugin.run()`` applies to every
    entry in ``context.scene_plan``, extracted so ``generator_code`` can send
    a scene straight to the harness the instant its file is written, rather
    than waiting for the batch verifier stage to run over every scene at once.
    """

    findings: list[dict[str, Any]] = []

    artifact = context.code_artifacts.get(entry.stem)

    # ----------------------------------------------------------
    # Missing generated artifact
    # ----------------------------------------------------------

    if (
        artifact is None
        or artifact.path is None
        or not artifact.path.exists()
    ):
        # A previously generated/rendered candidate may exist on disk even
        # though the canonical source is gone (a repair interrupted before
        # promotion, or one the harness chose not to keep). Recover it onto
        # the accepted path rather than dead-ending the build.
        try:
            from ..workspace import recover_accepted_source

            recovered = recover_accepted_source(
                context, context.project_dir, entry.stem
            )
        except Exception:
            recovered = False

        artifact = context.code_artifacts.get(entry.stem)

        if not recovered or artifact is None or artifact.path is None \
                or not artifact.path.exists():
            findings.append(
                _finding(
                    scene_id=entry.stem,
                    message=(
                        "PRE-FLIGHT EXECUTION CHECK: "
                        "generated scene artifact is missing."
                    ),
                    finding_type="execution_failure",
                    gate=gate,
                )
            )

            return findings

    artifact_path = artifact.path

    # ----------------------------------------------------------
    # Three.js/Hybrid sections (deterministic, no LLM source)
    # ----------------------------------------------------------

    if str(artifact_path).endswith(".threejs.json"):
        findings.extend(
            _check_threejs_artifact(entry.stem, artifact_path, gate=gate)
        )

        return findings

    # ----------------------------------------------------------
    # Read source
    # ----------------------------------------------------------

    try:
        source = artifact_path.read_text(
            encoding="utf-8"
        )
        # Strip BOM / zero-width that PowerShell or LLM may inject
        # (U+FEFF) which makes ast.parse raise SyntaxError and
        # forces a false SceneKit path that then fails trace.
        if source and source[0] == "\ufeff":
            source = source.lstrip("\ufeff").lstrip()
            # persist clean file so next run doesn't re-hit
            try:
                artifact_path.write_text(source, encoding="utf-8")
            except Exception:
                pass
    except Exception as exc:
        findings.append(
            _finding(
                scene_id=entry.stem,
                message=(
                    "PRE-FLIGHT EXECUTION CHECK: "
                    f"could not read generated source: {exc}"
                ),
                finding_type="execution_failure",
                gate=gate,
            )
        )

        return findings

    if not source.strip():
        findings.append(
            _finding(
                scene_id=entry.stem,
                message=(
                    "PRE-FLIGHT EXECUTION CHECK: "
                    "generated source file is empty."
                ),
                finding_type="execution_failure",
                gate=gate,
            )
        )

        return findings

    # ----------------------------------------------------------
    # Backend detection
    # ----------------------------------------------------------

    is_manim = _is_manim_source(
        source
    )

    # ----------------------------------------------------------
    # Manim validation
    # ----------------------------------------------------------

    if is_manim:

        try:
            from ....scenes import (
                validate_manim_source,
            )

            errors = list(
                validate_manim_source(
                    source
                )
                or []
            )

        except Exception as exc:
            errors = [
                (
                    "Manim source validator failed: "
                    f"{exc}"
                )
            ]

        for message in errors:
            findings.append(
                _finding(
                    scene_id=entry.stem,
                    message=(
                        "PRE-FLIGHT EXECUTION CHECK: "
                        f"{message}"
                    ),
                    finding_type=_classify_manim_error(message),
                    gate=gate,
                )
            )

        # What the scene shows must agree with its own data and with the
        # brief's code. Routed as semantic_mismatch so the scene is
        # regenerated with the diagnostic, not nudged by a layout repair.
        try:
            from ...onscreen_claims import check as check_claims

            claims = check_claims(source, getattr(context, "project_dir", None))
        except Exception:
            claims = []

        for message in claims:
            result = Finding(
                finding_id=next_finding_id("claim"),
                scene_id=entry.stem,
                category=Category.SEMANTIC,
                severity=Severity.BLOCKING if gate else Severity.WARNING,
                message=f"PRE-FLIGHT CONTENT CHECK: {message}",
            ).as_check_result()
            result["finding_type"] = "semantic_mismatch"
            line_match = _LINE_RE.search(message)
            if line_match:
                result["line"] = int(line_match.group(1))
            findings.append(result)

        # Manim source is intentionally not sent through the
        # SceneKit primitive tracer.
        return findings

    # ----------------------------------------------------------
    # SceneKit validation
    # ----------------------------------------------------------

    max_cue = _safe_narration_cue(
        context,
        entry.stem,
    )

    try:
        errors = list(
            validate_scene_source(
                source,
                max_cue=max_cue,
            )
            or []
        )
    except Exception as exc:
        errors = [
            (
                "SceneKit source validator failed: "
                f"{exc}"
            )
        ]

    for message in errors:
        findings.append(
            _finding(
                scene_id=entry.stem,
                message=(
                    "PRE-FLIGHT EXECUTION CHECK: "
                    f"{message}"
                ),
                finding_type=(
                    "execution_failure"
                ),
                gate=gate,
            )
        )

    # ----------------------------------------------------------
    # Deterministic SceneKit trace
    # ----------------------------------------------------------

    try:
        trace = trace_scene_source(
            source
        )

        if not isinstance(
            trace,
            dict,
        ):
            raise TypeError(
                "trace_scene_source() "
                "did not return a dictionary."
            )

        trace["stem"] = (
            entry.stem
        )
        trace["source"] = str(
            artifact_path
        )
        trace["valid"] = not bool(
            errors
        )
        trace["backend"] = (
            "scenekit"
        )

        trace_path = _trace_path(
            artifact_path
        )

        trace_path.write_text(
            json.dumps(
                trace,
                indent=2,
                sort_keys=True,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    except Exception as exc:
        findings.append(
            _finding(
                scene_id=entry.stem,
                message=(
                    "PRE-FLIGHT EXECUTION CHECK: "
                    "could not write deterministic "
                    f"SceneKit trace: {exc}"
                ),
                finding_type=(
                    "execution_trace_failure"
                ),
                gate=gate,
            )
        )

    return findings


class VerifierExecutionPlugin(Plugin):
    """Deterministic pre-render execution/source verifier."""

    name = "verifier_execution"

    def declare_dependencies(self) -> list[str]:
        return [
            "code_artifacts",
        ]

    def declare_effects(self) -> list[str]:
        return [
            "check_results",
            "static_code_verified",
        ]

    def run(
        self,
        context: SceneContext,
    ) -> SceneContext:

        findings: list[dict[str, Any]] = []

        gate = self.is_gate()

        # Scenes whose generation already failed upstream (generator_manim
        # exhausted its retries) are recorded under "generator_manim:preflight".
        # Re-checking them here would just re-raise the same hard gate, so skip
        # them — they are already reported and will be omitted from the final
        # video rather than taking down every other section.
        preflight = context.check_results.get("generator_manim:preflight", [])
        failed_stems = {
            str(f.get("stem") or f.get("scene_id"))
            for f in preflight
            if isinstance(f, dict)
        }

        for entry in context.scene_plan:
            if str(entry.stem) in failed_stems:
                continue
            findings.extend(
                check_scene_artifact(
                    context,
                    entry,
                    gate=gate,
                )
            )

        # --------------------------------------------------------------
        # Publish result
        # --------------------------------------------------------------

        context.check_results[
            self.name
        ] = findings

        # Explicitly expose the aggregate result. This is informational;
        # acceptance remains the responsibility of downstream verification.
        context.static_code_verified = not any(
            finding.get("status") == "fail"
            for finding in findings
        )

        return context

    def _default_gate(self) -> bool:
        """Static source validation is a hard pre-render gate."""

        return True