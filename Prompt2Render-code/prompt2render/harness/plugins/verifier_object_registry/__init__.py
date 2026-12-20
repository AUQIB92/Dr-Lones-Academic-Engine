"""Static, advisory checker for ``build_object(...)`` calls in generated code.

Complements the runtime safety net already inside
``prompt2render.objects.resolve_object`` (which never lets a bad name/param/
count crash a render) with a *pre-render* pass: scan every Manim code
artifact for literal ``build_object("Name", ...)`` calls and surface
``OBJECT_RESOLUTION_FAILURE``/``COMPLEXITY_WARNING``/
``missing_dependency_fallback`` diagnostics through the same
``Finding``/``check_results`` mechanism every other verifier uses, and
finally give ``SceneContext.object_table`` (declared in ``harness/context.py``,
populated by nothing until now) its first producer.

Deliberately non-blocking by default (``_default_gate() -> False``, same as
``planner_semantic``/``observer_visual``): this is new, additive
functionality layered on top of an already-shipping pipeline, and a false
positive here must never be able to halt an existing run. Only calls with a
literal object-name string are checked; a dynamically computed name or
keyword value is skipped, never flagged -- this checker proves problems, it
does not guess at them.
"""
from __future__ import annotations

import ast
from typing import Any

from ...context import ObjectRow, SceneContext
from ...finding import Category, Finding, Severity, next_finding_id
from ...plugin import Plugin


def _scan_build_object_calls(source: str) -> list[dict[str, Any]]:
    """Best-effort AST scan for ``build_object("Name", key=literal, ...)`` calls."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []

    calls: list[dict[str, Any]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        is_build_object = (isinstance(func, ast.Name) and func.id == "build_object") or (
            isinstance(func, ast.Attribute) and func.attr == "build_object"
        )
        if not is_build_object:
            continue
        if not node.args or not isinstance(node.args[0], ast.Constant) or not isinstance(node.args[0].value, str):
            continue  # dynamically computed name -- cannot statically check

        params: dict[str, Any] = {}
        dynamic = False
        for kw in node.keywords:
            if kw.arg is None:
                dynamic = True
                continue
            try:
                params[kw.arg] = ast.literal_eval(kw.value)
            except (ValueError, TypeError):
                dynamic = True

        calls.append(
            {
                "name": node.args[0].value,
                "params": params,
                "dynamic": dynamic,
                "lineno": node.lineno,
            }
        )
    return calls


def _check_one_call(stem: str, call: dict[str, Any]) -> tuple[list[dict[str, Any]], ObjectRow | None]:
    from ....objects.budget import DEFAULT_BUDGET, downgrade_count
    from ....objects.plugins import get_plugin_registry
    from ....objects.registry import get_registry

    findings: list[dict[str, Any]] = []
    name = call["name"]
    lineno = call["lineno"]
    registry = get_registry()
    spec = registry.get(name)

    if spec is None:
        findings.append(
            Finding(
                finding_id=next_finding_id("objreg"),
                scene_id=str(stem),
                category=Category.CODE,
                severity=Severity.WARNING,
                message=(
                    f"OBJECT_RESOLUTION_FAILURE: '{name}' is not a registered semantic "
                    f"object (line {lineno}). Known domains: {', '.join(registry.domains())}."
                ),
                finding_type="object_resolution_failure",
                object_id=name,
            ).as_check_result()
        )
        return findings, None

    budget = str(call["params"].get("_budget", DEFAULT_BUDGET.value))

    if spec.budget_param and spec.budget_param in call["params"] and not call["dynamic"]:
        requested = call["params"][spec.budget_param]
        try:
            _final, downgraded = downgrade_count(requested, budget)
        except ValueError:
            downgraded = False
        if downgraded:
            findings.append(
                Finding(
                    finding_id=next_finding_id("objreg"),
                    scene_id=str(stem),
                    category=Category.CODE,
                    severity=Severity.WARNING,
                    message=(
                        f"COMPLEXITY_WARNING: {name} requested {spec.budget_param}="
                        f"{requested} (line {lineno}); will be reduced at render time "
                        f"under the {budget} budget."
                    ),
                    finding_type="complexity_warning",
                    object_id=name,
                ).as_check_result()
            )

    try:
        merged = {**spec.defaults(), **call["params"]}
        adapter = spec.adapter_cls(**merged)
        errors = adapter.validate()
        deps = adapter.get_dependencies()
    except Exception:  # noqa: BLE001 - this checker is advisory; never crash the pipeline
        errors, deps = [], []

    if errors and not call["dynamic"]:
        findings.append(
            Finding(
                finding_id=next_finding_id("objreg"),
                scene_id=str(stem),
                category=Category.CODE,
                severity=Severity.WARNING,
                message=(
                    f"OBJECT_RESOLUTION_FAILURE: {name} parameters look invalid "
                    f"(line {lineno}): {'; '.join(errors)}. build_object() will "
                    f"substitute a placeholder at render time rather than crash."
                ),
                finding_type="object_resolution_failure",
                object_id=name,
            ).as_check_result()
        )

    if deps:
        plugin_registry = get_plugin_registry()
        missing = [d for d in deps if not plugin_registry.is_available(d)]
        if missing:
            findings.append(
                Finding(
                    finding_id=next_finding_id("objreg"),
                    scene_id=str(stem),
                    category=Category.CODE,
                    severity=Severity.INFO,
                    message=(
                        f"{name}: optional {'dependency' if len(missing) == 1 else 'dependencies'} "
                        f"{', '.join(missing)} not installed (line {lineno}); the native "
                        f"fallback implementation will render instead."
                    ),
                    finding_type="missing_dependency_fallback",
                    object_id=name,
                ).as_check_result()
            )

    row = ObjectRow(id=f"{stem}:{name}:{lineno}", kind=name, created_at_scene=str(stem))
    return findings, row


class ObjectRegistryVerifierPlugin(Plugin):
    """Advisory static checker + object_table producer for the Semantic Object Registry."""

    name = "verifier_object_registry"

    def declare_dependencies(self) -> list[str]:
        return ["code_artifacts"]

    def declare_effects(self) -> list[str]:
        return ["check_results", "object_table"]

    def _default_gate(self) -> bool:
        return False

    def run(self, context: SceneContext) -> SceneContext:
        findings: list[dict[str, Any]] = []
        rows: list[ObjectRow] = list(context.object_table)

        for entry in context.scene_plan:
            artifact = context.code_artifacts.get(str(entry.stem))
            if artifact is None or artifact.path is None:
                continue
            try:
                source = artifact.path.read_text(encoding="utf-8")
            except OSError:
                continue
            if "build_object" not in source:
                continue

            for call in _scan_build_object_calls(source):
                call_findings, row = _check_one_call(entry.stem, call)
                findings.extend(call_findings)
                if row is not None:
                    rows.append(row)

        context.check_results[self.name] = findings
        context.object_table = rows
        return context
