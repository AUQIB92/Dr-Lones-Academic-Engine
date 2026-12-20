"""Cross-run experience memory -- Tier 3 Phase 15.

The audit's own grounding (SS3, "State ownership" gaps: "there is no field
for... cross-run experience/memory (``repair_context`` is per-run and is
actively *deleted* on success, ``runner.py:744-748``)"). Confirmed further
by reading ``logging_.write_self_correction_report``: it ``path.write_text``
-overwrites ``out/self_correction_report.json`` every single run, and
nothing anywhere reads that file back in on a later run. A project that
hits the same class of problem across two separate builds starts the
second build's repair loop with zero memory of the first ever having
happened.

This module is the durable half: an append-only, per-project experience
log (``build/harness/experience_memory.jsonl``, sibling to
``repair_router``'s own per-run ``repair_log.jsonl``) that survives across
builds, plus a pure summarizer surfacing which finding_type/
mismatch_subtype combinations recur most often for this specific project.

Deliberately **not** wired into any live prompt or repair decision yet --
the same "accumulate first, decide what to do with it later" discipline
Phase 10 established for ``quality_report.py`` (Phase 13 only designed the
real scoring formula once the aggregation existed to design it against). A
future phase can feed :func:`summarize_recurring`'s output into
``planner_llm``/``generator_code``'s repair prompts once this module exists
to feed from -- this phase's job is making the memory durable and
inspectable, not yet acting on it.

Deliberately excludes ``scene_id``/stem from what it persists: a stem
identifier is per-run arbitrary noise (section numbering shifts across
script edits), not a portable insight across builds. ``finding_type``/
``mismatch_subtype`` are the portable signal -- "this project's storyboard
tends to trigger ``spatial_conflict``/overlap" survives a section being
renumbered; "stem 03 had a problem" does not.
"""

from __future__ import annotations

import dataclasses
import json
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

#: Experience record schema version.
EXPERIENCE_SCHEMA_VERSION = "1.0"


@dataclass
class ExperienceRecord:
    """One resolved-or-exhausted repair episode, durable across runs."""

    finding_type: str
    mismatch_subtype: str
    routed_to: list[str]
    outcome: str
    cycles_used: int
    diagnostic_message: str
    recorded_at: str
    schema_version: str = EXPERIENCE_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @staticmethod
    def from_dict(data: dict[str, Any]) -> "ExperienceRecord":
        return ExperienceRecord(
            finding_type=str(data.get("finding_type", "")),
            mismatch_subtype=str(data.get("mismatch_subtype", "") or ""),
            routed_to=[str(t) for t in (data.get("routed_to") or [])],
            outcome=str(data.get("outcome", "")),
            cycles_used=int(data.get("cycles_used", 0) or 0),
            diagnostic_message=str(data.get("diagnostic_message", "") or ""),
            recorded_at=str(data.get("recorded_at", "")),
            schema_version=str(
                data.get("schema_version", EXPERIENCE_SCHEMA_VERSION)
            ),
        )


def from_repair_records(
    repair_records: list[dict[str, Any]],
    *,
    recorded_at: str | None = None,
) -> list[ExperienceRecord]:
    """Convert one run's ``ctx.repair_records`` into durable records.

    Pure function -- no file I/O, no ``SceneContext``. Skips malformed
    entries defensively rather than raising: ``repair_records`` is a plain,
    unvalidated ``list[dict]`` written by ``repair_router``, the same
    defensive posture ``write_self_correction_report`` already applies to
    it.
    """

    timestamp = recorded_at or time.strftime(
        "%Y-%m-%dT%H:%M:%SZ", time.gmtime()
    )

    records: list[ExperienceRecord] = []

    for entry in repair_records:
        if not isinstance(entry, dict):
            continue

        finding_type = entry.get("finding_type")

        if not finding_type:
            continue

        records.append(
            ExperienceRecord(
                finding_type=str(finding_type),
                mismatch_subtype=str(
                    entry.get("mismatch_subtype", "") or ""
                ),
                routed_to=[
                    str(t) for t in (entry.get("routed_to") or [])
                ],
                outcome=str(entry.get("outcome", "")),
                cycles_used=int(entry.get("cycles_used", 0) or 0),
                diagnostic_message=str(
                    entry.get("diagnostic_message", "") or ""
                ),
                recorded_at=timestamp,
            )
        )

    return records


def from_decision_records(
    decisions: "list[Any]",
) -> list[ExperienceRecord]:
    """Convert the CURRENT repair controller's decision log into durable records.

    Bug fix: :func:`from_repair_records` was always fed ``ctx.repair_records``,
    a list only the *old* router-owned repair path ever populated. Since
    :class:`~prompt2render.harness.repair_controller.RepairController`
    replaced that path, ``ctx.repair_records`` has stayed permanently
    empty and no project has ever produced a real
    ``experience_memory.jsonl``. The authoritative record of what actually
    happened during repair is
    ``RepairController.decisions`` (``list[RepairDecisionRecord]``); this
    is the adapter for that shape, kept separate from
    :func:`from_repair_records` rather than changing its contract, since
    that function has its own callers/tests built against the older
    dict shape and may still see it from historical/replayed data.

    Accepts ``RepairDecisionRecord`` instances or their ``.to_dict()``
    dicts, so a caller reading decisions back from ``repair_log.jsonl``
    can reuse this without re-inflating dataclasses first.
    """

    records: list[ExperienceRecord] = []

    for entry in decisions:
        data = entry.to_dict() if hasattr(entry, "to_dict") else entry

        if not isinstance(data, dict):
            continue

        finding_type = data.get("trigger_finding_type")

        if not finding_type:
            continue

        triggering = data.get("triggering_findings") or []
        first = triggering[0] if triggering and isinstance(triggering[0], dict) else {}

        records.append(
            ExperienceRecord(
                finding_type=str(finding_type),
                mismatch_subtype=str(first.get("mismatch_subtype", "") or ""),
                routed_to=[str(t) for t in (data.get("routed_to") or [])],
                outcome=str(data.get("decision", "")),
                # Each RepairDecisionRecord is exactly one repair cycle --
                # unlike the old router shape, there is no separate
                # per-finding-type cumulative counter to report instead.
                cycles_used=1,
                diagnostic_message=str(data.get("rejection_reason", "") or ""),
                recorded_at=str(
                    data.get("timestamp", "")
                ) or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            )
        )

    return records


def _experience_path(project_dir: Path) -> Path:
    return Path(project_dir) / "build" / "harness" / "experience_memory.jsonl"


def load_experience(
    project_dir: Path | None,
) -> list[ExperienceRecord]:
    """All durable experience records for this project, oldest first.

    Never raises: a missing or corrupt file degrades to ``[]`` -- experience
    memory is advisory context, not a load-bearing dependency for any build.
    """

    if project_dir is None:
        return []

    path = _experience_path(Path(project_dir))

    if not path.exists():
        return []

    records: list[ExperienceRecord] = []

    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []

    for line in text.splitlines():
        line = line.strip()

        if not line:
            continue

        try:
            records.append(ExperienceRecord.from_dict(json.loads(line)))
        except (json.JSONDecodeError, TypeError, ValueError):
            continue

    return records


def append_experience(
    project_dir: Path | None,
    records: list[ExperienceRecord],
) -> Path | None:
    """Append this run's records to the project's durable experience log.

    Append-only by design -- accumulation across runs is the entire point,
    unlike ``self_correction_report.json``'s per-run overwrite. Never
    raises: a logging bug here must not mask the real outcome of a harness
    run, same posture as ``quality_report.write_quality_report``.
    """

    if project_dir is None or not records:
        return None

    try:
        path = _experience_path(Path(project_dir))
        path.parent.mkdir(parents=True, exist_ok=True)

        with path.open("a", encoding="utf-8") as handle:
            for record in records:
                handle.write(
                    json.dumps(record.to_dict(), sort_keys=True) + "\n"
                )

        return path
    except Exception:
        return None


def summarize_recurring(
    records: list[ExperienceRecord],
) -> list[dict[str, Any]]:
    """Which ``(finding_type, mismatch_subtype)`` pairs recur most often.

    Pure. Most-frequent first. A pair seen only once is not "recurring" and
    is excluded -- surfacing every one-off would just relocate the noise
    ``self_correction_report.json`` already produces per-run, not add
    anything a reader couldn't already see there.
    """

    counter: Counter[tuple[str, str]] = Counter(
        (record.finding_type, record.mismatch_subtype)
        for record in records
    )

    return [
        {
            "finding_type": finding_type,
            "mismatch_subtype": mismatch_subtype,
            "occurrences": occurrences,
        }
        for (finding_type, mismatch_subtype), occurrences in counter.most_common()
        if occurrences > 1
    ]


#: Cap for the prompt-injected memory block: past proven fixes, not a log
#: dump. Each item is one line; the whole block stays under ~10 lines so
#: it can ride every codegen call without crowding the contract.
_MEMORY_MAX_ITEMS = 5
_MEMORY_DIAGNOSTIC_CHARS = 160


def project_memory_block(
    project_dir: Path | None,
    max_items: int = _MEMORY_MAX_ITEMS,
) -> str:
    """A prompt-ready "what kept failing here" block, or ``""``.

    Reads this project's durable ``experience_memory.jsonl`` and surfaces
    recurring ``(finding_type, mismatch_subtype)`` pairs with the most
    recent diagnostic hint for each. Only pairs seen more than once are
    included (see :func:`summarize_recurring`); a fresh project with no
    history gets ``""`` and its prompts are byte-identical to before.

    Never raises: memory is advisory context, and a logging-format bug
    must not change what the model is asked.
    """
    try:
        records = load_experience(project_dir)
    except Exception:
        return ""
    if not records:
        return ""
    try:
        recurring = summarize_recurring(records)[:max(0, max_items)]
    except Exception:
        return ""
    if not recurring:
        return ""
    latest: dict[tuple[str, str], str] = {}
    for record in records:
        key = (record.finding_type, record.mismatch_subtype)
        hint = (record.diagnostic_message or "").strip().replace("\n", " ")
        if hint:
            latest[key] = hint[:_MEMORY_DIAGNOSTIC_CHARS]
    lines = [
        "PROJECT MEMORY (recurring failures in this project's past builds -- "
        "avoid repeating them):"
    ]
    for item in recurring:
        key = (item["finding_type"], item["mismatch_subtype"])
        what = item["finding_type"]
        if item["mismatch_subtype"]:
            what += f"/{item['mismatch_subtype']}"
        hint = latest.get(key, "")
        lines.append(
            f"- {what} (x{item['occurrences']})"
            + (f": {hint}" if hint else "")
        )
    try:
        return "\n".join(lines)
    except Exception:
        return ""


# ---------------------------------------------------------------------------
# Global memory (Phase C2): cross-project distillation.
# ---------------------------------------------------------------------------
# Per-project logs stay where they are; this layer aggregates them into one
# repo-local shared library so a brand-new project benefits from every
# previous project's repairs on its very first build. The store lives
# outside git (``build/.global_memory/``) -- learned behavior, not source.

#: A global pattern needs independent evidence from this many projects.
_GLOBAL_MIN_PROJECTS = 2
#: ... and this many total occurrences.
_GLOBAL_MIN_OCCURRENCES = 3
_GLOBAL_DIAGNOSTIC_CHARS = 160
_GLOBAL_MAX_ITEMS = 5


def _global_store_path() -> Path:
    import os as _os

    try:
        override = _os.environ.get("P2R_GLOBAL_MEMORY_DIR", "").strip()
    except Exception:
        override = ""
    if override:
        return Path(override) / "patterns.json"
    try:
        from prompt2render import cfg as _cfg

        return _cfg.ROOT / "build" / ".global_memory" / "patterns.json"
    except Exception:
        return Path("build") / ".global_memory" / "patterns.json"


def _project_memory_files(projects_root: Path) -> list[tuple[str, Path]]:
    """(project_name, experience_memory.jsonl) for projects that have one.

    Covers standalone ``projects/<slug>/`` and course lectures
    ``projects/<course>/<lecture>/``. Never raises.
    """
    found: list[tuple[str, Path]] = []
    try:
        top = sorted(p for p in Path(projects_root).iterdir() if p.is_dir())
    except OSError:
        return found
    for entry in top:
        if entry.name.startswith("."):
            continue
        direct = entry / "build" / "harness" / "experience_memory.jsonl"
        if direct.is_file():
            found.append((entry.name, direct))
            continue
        try:
            subs = sorted(p for p in entry.iterdir() if p.is_dir())
        except OSError:
            continue
        for sub in subs:
            if sub.name.startswith("."):
                continue
            nested = sub / "build" / "harness" / "experience_memory.jsonl"
            if nested.is_file():
                found.append((f"{entry.name}/{sub.name}", nested))
    return found


def _hitl_veto(project_dir: Path) -> bool:
    """True when a human reject is outstanding -- that project's recent
    experience is suspect and must not teach the global brain."""
    try:
        raw = (project_dir / "hitl_feedback.json").read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, ValueError):
        return False
    if not isinstance(data, dict):
        return False
    try:
        return any(
            isinstance(v, dict) and str(v.get("status", "")).strip().lower() == "reject"
            for v in data.values()
        )
    except Exception:
        return False


def distill_global(projects_root: Path | None = None) -> dict[str, Any]:
    """Aggregate all projects' experience into the global pattern store.

    Returns a summary ``{"patterns", "projects_seen", "projects_used",
    "vetoed"}``. Writes ``patterns.json`` (best-effort; a write failure
    still returns the in-memory summary). Never raises.
    """
    from collections import Counter as _Counter
    from collections import defaultdict as _dd

    try:
        from prompt2render import cfg as _cfg

        root = Path(projects_root) if projects_root else _cfg.PROJECTS
    except Exception:
        root = Path(projects_root) if projects_root else Path("projects")
    agg: dict[tuple[str, str], dict[str, Any]] = {}
    seen = 0
    used: list[str] = []
    vetoed: list[str] = []
    try:
        files = _project_memory_files(root)
    except Exception:
        files = []
    for name, path in files:
        seen += 1
        try:
            project_dir = path.parent.parent.parent
            if _hitl_veto(project_dir):
                vetoed.append(name)
                continue
            records = [ExperienceRecord.from_dict(json.loads(ln))
                       for ln in path.read_text(encoding="utf-8").splitlines()
                       if ln.strip()]
        except Exception:
            continue
        if not records:
            continue
        used.append(name)
        for record in records:
            key = (record.finding_type, record.mismatch_subtype)
            slot = agg.setdefault(key, {
                "projects": set(), "occurrences": 0,
                "outcomes": _Counter(), "hints": _Counter()})
            slot["projects"].add(name)
            slot["occurrences"] += 1
            slot["outcomes"][str(record.outcome or "unknown")] += 1
            hint = (record.diagnostic_message or "").strip().replace("\n", " ")
            if hint:
                slot["hints"][hint[:_GLOBAL_DIAGNOSTIC_CHARS]] += 1
    patterns = []
    for (finding, subtype), slot in sorted(
            agg.items(), key=lambda kv: (-len(kv[1]["projects"]),
                                         -kv[1]["occurrences"], kv[0])):
        if len(slot["projects"]) < _GLOBAL_MIN_PROJECTS:
            continue
        if slot["occurrences"] < _GLOBAL_MIN_OCCURRENCES:
            continue
        outcomes = dict(slot["outcomes"])
        top_outcome = max(outcomes, key=lambda k: outcomes[k])
        hint = slot["hints"].most_common(1)[0][0] if slot["hints"] else ""
        patterns.append({
            "finding_type": finding, "mismatch_subtype": subtype,
            "projects": sorted(slot["projects"]),
            "occurrences": slot["occurrences"],
            "top_outcome": top_outcome, "hint": hint,
        })
    summary: dict[str, Any] = {"patterns": patterns, "projects_seen": seen,
                               "projects_used": sorted(used),
                               "vetoed": sorted(vetoed)}
    try:
        store = _global_store_path()
        store.parent.mkdir(parents=True, exist_ok=True)
        store.write_text(json.dumps({
            "schema_version": EXPERIENCE_SCHEMA_VERSION,
            "distilled_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "patterns": patterns,
        }, indent=2), encoding="utf-8")
        summary["store"] = str(store)
    except Exception as exc:
        summary["store_error"] = str(exc)
    return summary


def global_memory_block(max_items: int = _GLOBAL_MAX_ITEMS) -> str:
    """A prompt-ready cross-project pattern block, or ``""``.

    Never raises. Empty until ``distill_global`` (or
    ``tools/distill_experience.py``) has produced a store.
    """
    try:
        raw = _global_store_path().read_text(encoding="utf-8")
        patterns = json.loads(raw).get("patterns", []) or []
    except (OSError, ValueError, AttributeError):
        return ""
    if not isinstance(patterns, list):
        return ""
    lines = ["GLOBAL MEMORY (patterns seen across past projects -- "
             "prefer these fixes first):"]
    for item in patterns[:max(0, max_items)]:
        if not isinstance(item, dict):
            continue
        what = str(item.get("finding_type", ""))
        if item.get("mismatch_subtype"):
            what += f"/{item['mismatch_subtype']}"
        if not what:
            continue
        projects = item.get("projects", []) or []
        line = (f"- {what} ({len(projects)} projects): "
                f"usually {item.get('top_outcome', 'repaired')}")
        if item.get("hint"):
            line += f": {item['hint']}"
        lines.append(line)
    return "\n".join(lines) if len(lines) > 1 else ""


__all__ = [
    "EXPERIENCE_SCHEMA_VERSION",
    "ExperienceRecord",
    "append_experience",
    "distill_global",
    "from_decision_records",
    "from_repair_records",
    "global_memory_block",
    "load_experience",
    "project_memory_block",
    "summarize_recurring",
]
