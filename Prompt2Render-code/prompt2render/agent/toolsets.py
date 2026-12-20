"""The concrete tool surface an agent gets over a Prompt2Render project.

Every tool here wraps something that already exists and is already tested:
the typed finding taxonomy, ``scene_quality.classify`` for the blocking
rule, the ``RepairController`` for regression-safe repair, and the harness's
final-video reachability invariant. Nothing in this module re-implements a
decision the pipeline already owns -- the agent's job is to *choose* and
*order* those operations under a budget, not to replace them.

The registry is the complete surface: if a tool is not registered here, the
agent cannot do it. That is what makes the budget meaningful.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .narration import lint_script
from .tools import Tool, ToolRegistry


@dataclass
class AgentSession:
    """Everything a tool may read or change during one agent run."""

    project_dir: Path
    context: Any = None                 # harness.context.SceneContext
    script: Any = None                  # project.Script
    repair_controller: Any = None       # harness.repair_controller.RepairController
    #: Free-form goal the operator gave, echoed into the report.
    goal: str = ""
    #: Findings loaded from disk / context, grouped by stem. Refreshed by
    #: the loop's observation step, never cached across steps.
    extra: dict[str, Any] = field(default_factory=dict)

    def report_dir(self) -> Path:
        return self.project_dir / "build" / "agent"


# ---------------------------------------------------------------------------
# Finding helpers (shared with the loop's observation step)
# ---------------------------------------------------------------------------

def _scene_stem(finding: dict[str, Any]) -> str:
    return str(finding.get("stem") or finding.get("scene_id") or "").strip()


def classify(finding: dict[str, Any]) -> str:
    """Blocking / warning / clean, using the pipeline's own rule."""
    from ..harness.scene_quality import classify as _classify

    return _classify(finding)


def collect_findings(session: AgentSession) -> list[dict[str, Any]]:
    """Every finding currently known for this project, from both sources.

    The live ``SceneContext`` is authoritative when it exists (it is what
    the runner acted on). Per-scene reports on disk fill the gap for a
    post-hoc run, where no context was ever built in this process.
    """
    findings: list[dict[str, Any]] = []

    context = session.context
    if context is not None:
        for plugin_name, results in (getattr(context, "check_results", {}) or {}).items():
            if not isinstance(results, list):
                continue
            for finding in results:
                if not isinstance(finding, dict):
                    continue
                enriched = dict(finding)
                enriched.setdefault("source_plugin", plugin_name)
                findings.append(enriched)

    if not findings:
        findings = _findings_from_reports(session.project_dir)

    return findings


def _findings_from_reports(project_dir: Path) -> list[dict[str, Any]]:
    """Read ``build/reports/scenes/*.json`` into the finding shape."""
    reports = project_dir / "build" / "reports" / "scenes"
    if not reports.is_dir():
        return []

    collected: list[dict[str, Any]] = []

    for path in sorted(reports.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue

        stem = str(data.get("scene_id") or path.stem)

        for finding in data.get("findings", []) or []:
            if isinstance(finding, dict):
                enriched = dict(finding)
                enriched.setdefault("stem", stem)
                enriched.setdefault("source_plugin", "scene_report")
                collected.append(enriched)

    return collected


def blocking_findings(session: AgentSession) -> list[dict[str, Any]]:
    return [
        finding for finding in collect_findings(session)
        if classify(finding) == "blocking"
    ]


def group_by_stem(findings: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for finding in findings:
        stem = _scene_stem(finding)
        if stem:
            grouped.setdefault(stem, []).append(finding)
    return grouped


# ---------------------------------------------------------------------------
# Observation
# ---------------------------------------------------------------------------

def observe(session: AgentSession) -> dict[str, Any]:
    """Build the structured state the loop reasons over.

    This is the agent's *perception*: counts and identities, never prose.
    Everything here is checkable by a reader against the artifacts.
    """
    all_findings = collect_findings(session)
    blocking = [f for f in all_findings if classify(f) == "blocking"]
    warnings = [f for f in all_findings if classify(f) == "warning"]

    by_stem = group_by_stem(blocking)

    narration: dict[str, Any] | None = None
    if session.script is not None:
        try:
            narration = lint_script(session.script).to_dict()
        except (Exception, SystemExit):
            narration = None

    final = session.project_dir / "out" / "final.mp4"
    final_bytes = 0
    try:
        final_bytes = final.stat().st_size
    except OSError:
        final_bytes = 0

    return {
        "blocking_count": len(blocking),
        "warning_count": len(warnings),
        "scenes_with_blocking": sorted(by_stem),
        "blocking_by_stem": {
            stem: len(items) for stem, items in sorted(by_stem.items())
        },
        "finding_types": sorted({
            str(f.get("finding_type") or "untyped") for f in blocking
        }),
        "final_video": {
            "exists": final.exists(),
            "bytes": final_bytes,
        },
        "narration": narration,
        "repairs_used": (
            getattr(session.repair_controller, "total_repairs", 0)
            if session.repair_controller is not None else 0
        ),
    }


def observation_summary(state: dict[str, Any]) -> str:
    """A compact, single-string rendering of an observation."""
    lines = [
        f"blocking findings: {state['blocking_count']} "
        f"({state['warning_count']} warnings)",
        f"finding types: {', '.join(state['finding_types']) or 'none'}",
        f"scenes with blocking findings: "
        f"{', '.join(state['scenes_with_blocking']) or 'none'}",
        f"final video: "
        f"{'present, ' + str(state['final_video']['bytes']) + ' bytes' if state['final_video']['exists'] else 'missing'}",
    ]

    narration = state.get("narration")
    if narration:
        lines.append(
            f"narration: {narration['sentences']} sentences, mean "
            f"{narration['mean_sentence_words']} words, longest "
            f"{narration['longest_sentence_words']}, "
            f"{len(narration['issues'])} lint issue(s)"
        )

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------

def build_registry(session: AgentSession) -> ToolRegistry:
    """Register every capability this agent has. Order is documentation."""
    registry = ToolRegistry()

    # -- perception ----------------------------------------------------

    registry.register(Tool(
        name="status",
        description=(
            "Summarise the project's current verification state: blocking "
            "and warning finding counts, which scenes are affected, the "
            "finding types, and whether out/final.mp4 exists."
        ),
        parameters={"type": "object", "properties": {}},
        handler=lambda args: observe(session),
    ))

    registry.register(Tool(
        name="list_findings",
        description=(
            "List findings. Optionally filter to one scene (stem) or one "
            "severity. Returns each finding's type, severity, message and "
            "location."
        ),
        parameters={
            "type": "object",
            "properties": {
                "stem": {"type": "string"},
                "severity": {
                    "type": "string",
                    "enum": ["blocking", "warning", "clean"],
                },
            },
        },
        handler=lambda args: _list_findings(session, args),
    ))

    registry.register(Tool(
        name="lint_narration",
        description=(
            "Run the deterministic narration linter over script.md: "
            "over-long sentences, filler openers, unspeakable parentheticals, "
            "repeated openers, missing terminal punctuation. No model call."
        ),
        parameters={"type": "object", "properties": {}},
        handler=lambda args: _lint(session),
    ))

    registry.register(Tool(
        name="read_scene_source",
        description=(
            "Read the first N lines of a scene's generated source, for "
            "evidence when deciding whether a finding is real."
        ),
        parameters={
            "type": "object",
            "properties": {
                "stem": {"type": "string"},
                "lines": {"type": "integer"},
            },
            "required": ["stem"],
        },
        handler=lambda args: _read_scene(session, args),
    ))

    registry.register(Tool(
        name="check_final_video",
        description=(
            "Verify the reachability invariant: out/final.mp4 exists, is "
            "non-trivial, and was built from the current scene revisions."
        ),
        parameters={"type": "object", "properties": {}},
        handler=lambda args: _check_final(session),
    ))

    # -- action --------------------------------------------------------

    registry.register(Tool(
        name="repair_scene",
        description=(
            "Run one complete regression-safe repair cycle for one scene "
            "through the harness RepairController (snapshot, regenerate, "
            "re-verify, compare, accept or roll back). MUTATES artifacts. "
            "Requires the scene to have blocking findings and remaining "
            "repair budget."
        ),
        parameters={
            "type": "object",
            "properties": {
                "stem": {"type": "string"},
                "dry_run": {"type": "boolean"},
            },
            "required": ["stem"],
        },
        mutates=True,
        costs_llm=True,
        handler=lambda args: _repair(session, args),
    ))

    registry.register(Tool(
        name="write_report",
        description=(
            "Persist the agent run report (JSON + Markdown) under "
            "build/agent/. Terminal action: call it once, last."
        ),
        parameters={
            "type": "object",
            "properties": {"summary": {"type": "string"}},
        },
        handler=lambda args: _write_report(session, args),
    ))

    return registry


# ---------------------------------------------------------------------------
# Handlers
# ---------------------------------------------------------------------------

def _list_findings(session: AgentSession, args: dict[str, Any]) -> dict[str, Any]:
    wanted_stem = str(args.get("stem") or "").strip()
    wanted_severity = str(args.get("severity") or "").strip().lower()

    rows: list[dict[str, Any]] = []
    for finding in collect_findings(session):
        severity = classify(finding)
        stem = _scene_stem(finding)

        if wanted_stem and stem != wanted_stem:
            continue
        if wanted_severity and severity != wanted_severity:
            continue

        rows.append({
            "stem": stem,
            "severity": severity,
            "finding_type": finding.get("finding_type", ""),
            "category": finding.get("category", ""),
            "message": str(
                finding.get("detail")
                or finding.get("message")
                or finding.get("reason")
                or ""
            )[:400],
            "source_plugin": finding.get("source_plugin", ""),
        })

    return {"count": len(rows), "findings": rows}


def _lint(session: AgentSession) -> dict[str, Any]:
    if session.script is None:
        return {"error": "no script loaded"}

    report = lint_script(session.script)
    return report.to_dict() | {"summary": report.describe()}


def _read_scene(session: AgentSession, args: dict[str, Any]) -> dict[str, Any]:
    stem = str(args["stem"]).strip()
    limit = int(args.get("lines") or 120)
    limit = max(1, min(limit, 600))

    candidates = [
        session.project_dir / "build" / "scenes" / stem / f"scene_{stem}.py",
        session.project_dir / "build" / "manim" / f"scene_{stem}.py",
    ]

    for path in candidates:
        if path.is_file():
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError as exc:
                return {"error": f"cannot read {path}: {exc}"}
            lines = text.splitlines()
            return {
                "path": str(path),
                "total_lines": len(lines),
                "text": "\n".join(lines[:limit]),
            }

    return {
        "error": f"no scene source found for stem {stem!r}",
        "looked_in": [str(p) for p in candidates],
    }


def _check_final(session: AgentSession) -> dict[str, Any]:
    from ..harness.runner import HarnessRunner

    context = session.context
    if context is None:
        final = session.project_dir / "out" / "final.mp4"
        try:
            size = final.stat().st_size
        except OSError:
            size = 0
        return {
            "reachable": size > 2048,
            "reason": "" if size > 2048 else "out/final.mp4 missing or empty",
            "bytes": size,
        }

    problem = HarnessRunner._finalization_problem(context)
    return {"reachable": problem is None, "reason": problem or ""}


def _repair(session: AgentSession, args: dict[str, Any]) -> dict[str, Any]:
    stem = str(args["stem"]).strip()
    dry_run = bool(args.get("dry_run", False))

    controller = session.repair_controller
    if controller is None:
        return {"error": "no repair controller available for this run"}
    if session.context is None:
        return {"error": "no scene context available for this run"}

    findings = group_by_stem(blocking_findings(session)).get(stem, [])
    if not findings:
        return {
            "error": f"scene {stem!r} has no blocking findings to repair",
            "repaired": False,
        }

    if not dry_run and not controller.budget_remaining(stem):
        return {
            "error": f"scene {stem!r} has exhausted its repair budget",
            "repaired": False,
        }

    record = controller.repair_scene(
        session.context,
        stem,
        findings,
        "agent",
        dry_run=dry_run,
    )

    if record.accepted:
        from ..harness import lineage

        lineage.invalidate_scene(session.context, stem)

    return {
        "stem": stem,
        "decision": record.decision,
        "accepted": bool(record.accepted),
        "dry_run": dry_run,
        "rejection_reason": record.rejection_reason,
        "changed_files": list(record.changed_files),
        "repaired": True,
    }


def _write_report(session: AgentSession, args: dict[str, Any]) -> dict[str, Any]:
    summary = str(args.get("summary") or session.extra.get("summary") or "")
    payload = {
        "goal": session.goal,
        "project": session.project_dir.name,
        "summary": summary,
        "observation": observe(session),
        "run": session.extra.get("run") or {},
    }

    directory = session.report_dir()
    directory.mkdir(parents=True, exist_ok=True)

    json_path = directory / "agent_run.json"
    md_path = directory / "agent_run.md"

    json_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    md_path.write_text(_render_markdown(payload), encoding="utf-8")

    return {"json": str(json_path), "markdown": str(md_path)}


def _render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# Agent run",
        "",
        f"- **Project:** {payload.get('project', '')}",
        f"- **Goal:** {payload.get('goal') or '(none given)'}",
        "",
        "## Summary",
        "",
        payload.get("summary") or "_no summary recorded_",
        "",
        "## Final observation",
        "",
    ]

    observation = payload.get("observation") or {}
    lines.append(observation_summary(observation))
    lines.append("")

    run = payload.get("run") or {}
    if run:
        lines.append("## Budget")
        lines.append("")
        lines.append(
            f"- steps: {run.get('steps', 0)}/{run.get('max_steps', 0)}"
        )
        lines.append(
            f"- llm calls: {run.get('llm_calls', 0)}/{run.get('max_llm_calls', 0)}"
        )
        lines.append(
            f"- mutations: {run.get('mutations', 0)}/{run.get('max_mutations', 0)}"
        )
        lines.append(f"- stop reason: {run.get('stop_reason') or '(none)'}")
        lines.append("")

    return "\n".join(lines)


__all__ = [
    "AgentSession",
    "blocking_findings",
    "build_registry",
    "classify",
    "collect_findings",
    "group_by_stem",
    "observe",
    "observation_summary",
]
