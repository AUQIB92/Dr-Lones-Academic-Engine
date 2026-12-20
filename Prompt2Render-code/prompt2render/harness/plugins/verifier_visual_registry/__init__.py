"""Static, advisory checker for ``load_visual_asset(...)`` calls in generated code.

Structural mirror of ``verifier_object_registry`` (see that module's
docstring for the full rationale) applied to the Visual Asset & Animation
Registry instead of the Semantic Object Registry: scan every Manim code
artifact for literal ``load_visual_asset("id", ...)`` calls and surface
``VISUAL_ASSET_RESOLUTION_FAILURE``/``missing_dependency_fallback``
diagnostics through the same ``Finding``/``check_results`` mechanism every
other verifier uses, and populate ``SceneContext.visual_asset_table``.

Deliberately non-blocking by default (``_default_gate() -> False``, same as
``verifier_object_registry``/``planner_semantic``): additive functionality
on top of an already-shipping pipeline. Only calls with a literal asset-id
string are checked; a dynamically computed id is skipped, never flagged.
"""
from __future__ import annotations

import ast
from typing import Any

from ...context import SceneContext
from ...finding import Category, Finding, Severity, next_finding_id
from ...plugin import Plugin


def _scan_load_visual_asset_calls(source: str) -> list[dict[str, Any]]:
    """Best-effort AST scan for ``load_visual_asset("id", ...)`` calls."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []

    calls: list[dict[str, Any]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        is_load_call = (isinstance(func, ast.Name) and func.id == "load_visual_asset") or (
            isinstance(func, ast.Attribute) and func.attr == "load_visual_asset"
        )
        if not is_load_call:
            continue
        if not node.args or not isinstance(node.args[0], ast.Constant) or not isinstance(node.args[0].value, str):
            continue  # dynamically computed id -- cannot statically check

        calls.append({"asset_id": node.args[0].value, "lineno": node.lineno})
    return calls


def _check_one_call(stem: str, call: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    from ....visual_registry.adapters import get_adapter_availability
    from ....visual_registry.adapters.procedural import get_capability, is_capability_available
    from ....visual_registry.registry import get_asset_registry

    findings: list[dict[str, Any]] = []
    asset_id = call["asset_id"]
    lineno = call["lineno"]

    spec = get_asset_registry().get(asset_id)

    if spec is not None:
        if spec.type not in ("manim_object", "procedural"):
            availability = get_adapter_availability()
            if not availability.get(spec.adapter, True):
                findings.append(
                    Finding(
                        finding_id=next_finding_id("visreg"),
                        scene_id=str(stem),
                        category=Category.CODE,
                        severity=Severity.WARNING,
                        message=(
                            f"VISUAL_ASSET_RESOLUTION_FAILURE: {asset_id} uses adapter "
                            f"'{spec.adapter}', which reports itself unavailable (line "
                            f"{lineno}). load_visual_asset() will raise at render time."
                        ),
                        finding_type="visual_asset_resolution_failure",
                        object_id=asset_id,
                    ).as_check_result()
                )
        elif spec.type == "procedural":
            capability_name = spec.capability or spec.id
            if get_capability(capability_name) is None:
                findings.append(
                    Finding(
                        finding_id=next_finding_id("visreg"),
                        scene_id=str(stem),
                        category=Category.CODE,
                        severity=Severity.WARNING,
                        message=(
                            f"VISUAL_ASSET_RESOLUTION_FAILURE: {asset_id} names procedural "
                            f"capability '{capability_name}', which is not registered "
                            f"(line {lineno})."
                        ),
                        finding_type="visual_asset_resolution_failure",
                        object_id=asset_id,
                    ).as_check_result()
                )
            elif not is_capability_available(capability_name):
                findings.append(
                    Finding(
                        finding_id=next_finding_id("visreg"),
                        scene_id=str(stem),
                        category=Category.CODE,
                        severity=Severity.INFO,
                        message=(
                            f"{asset_id}: procedural capability '{capability_name}' has an "
                            f"unavailable optional dependency (line {lineno}); it will raise "
                            "at render time unless the dependency is installed."
                        ),
                        finding_type="missing_dependency_fallback",
                        object_id=asset_id,
                    ).as_check_result()
                )

        row = {
            "id": f"{stem}:{asset_id}:{lineno}",
            "asset_id": asset_id,
            "backend": spec.type,
            "created_at_scene": str(stem),
        }
        return findings, row

    # Not in registry.json -- try it as a direct prompt2render.objects/ name
    # or a procedural capability name, exactly like
    # visual_registry.load_visual_asset()'s own fallback lookup.
    try:
        from ....objects.registry import get_registry as _get_objects_registry

        if _get_objects_registry().has(asset_id):
            row = {
                "id": f"{stem}:{asset_id}:{lineno}",
                "asset_id": asset_id,
                "backend": "objects",
                "created_at_scene": str(stem),
            }
            return findings, row
    except Exception:  # noqa: BLE001 - objects/ must never be a hard dependency
        pass

    if get_capability(asset_id) is not None:
        row = {
            "id": f"{stem}:{asset_id}:{lineno}",
            "asset_id": asset_id,
            "backend": "procedural",
            "created_at_scene": str(stem),
        }
        return findings, row

    findings.append(
        Finding(
            finding_id=next_finding_id("visreg"),
            scene_id=str(stem),
            category=Category.CODE,
            severity=Severity.WARNING,
            message=(
                f"VISUAL_ASSET_RESOLUTION_FAILURE: '{asset_id}' is not a registered "
                f"visual asset, semantic object, or procedural capability (line {lineno})."
            ),
            finding_type="visual_asset_resolution_failure",
            object_id=asset_id,
        ).as_check_result()
    )
    return findings, None


class VerifierVisualRegistryPlugin(Plugin):
    """Advisory static checker + visual_asset_table producer for the Visual Asset Registry."""

    name = "verifier_visual_registry"

    def declare_dependencies(self) -> list[str]:
        return ["code_artifacts"]

    def declare_effects(self) -> list[str]:
        return ["check_results", "visual_asset_table"]

    def _default_gate(self) -> bool:
        return False

    def run(self, context: SceneContext) -> SceneContext:
        findings: list[dict[str, Any]] = []
        rows: list[dict[str, Any]] = list(context.visual_asset_table)

        for entry in context.scene_plan:
            artifact = context.code_artifacts.get(str(entry.stem))
            if artifact is None or artifact.path is None:
                continue
            try:
                source = artifact.path.read_text(encoding="utf-8")
            except OSError:
                continue
            if "load_visual_asset" not in source:
                continue

            for call in _scan_load_visual_asset_calls(source):
                call_findings, row = _check_one_call(entry.stem, call)
                findings.extend(call_findings)
                if row is not None:
                    rows.append(row)

        context.check_results[self.name] = findings
        context.visual_asset_table = rows
        return context
