"""Persisted per-scene revision history.

``SceneContext.scene_versions`` (see :mod:`lineage`) is the authoritative
*current* revision, but it lives only in memory -- it does not survive a
process restart, and it records no more than an integer. There is no
answer on disk to "what changed between revision 1 and revision 2 of scene
07, and why", short of grepping ``repair_log.jsonl`` for matching
``candidate_revision`` values.

This module is the durable counterpart: one JSON file per project,
``build/harness/revisions.json``, recording every repair attempt for every
scene -- not just the accepted ones, so a rejected attempt's reasoning is
not lost the moment ``workspace.discard`` removes its sidecar files.

Deliberately kept separate from :mod:`lineage`: that module's own docstring
states its design discipline plainly -- "No plugin imports and no side
effects beyond mutating the ``SceneContext`` fields it is explicitly asked
to mutate" (with one documented exception). Adding file I/O there would
break that discipline for every caller, not just the ones that want
persisted history.

Automatic migration: :func:`seed_from_context` populates a synthetic
revision-1 entry for any scene that has a positive ``scene_versions`` value
but no history yet -- an existing project gains history from its current
state rather than needing anything hand-edited.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from .context import SceneContext

REVISION_HISTORY_SCHEMA_VERSION = "1.0"


@dataclass
class RevisionEntry:
    """One repair attempt's outcome for one scene.

    Extended for the research harness (sections 5/15/16): beyond the
    original revision/parent/reason/decision, this now records the full
    machine-readable evidence needed to reconstruct a trajectory --
    triggering finding, changed files, render status, verifier statuses,
    findings, quality before/after, and rejection reason -- so
    ``revisions.json`` alone answers the paper's "what was attempted"
    without re-running anything. All new fields default to empty so
    older code reading this file remains compatible.
    """

    revision: int
    parent_revision: int
    timestamp: str
    reason: str
    decision: str
    repair_contract: dict[str, Any] = field(default_factory=dict)
    finding_diff: dict[str, Any] = field(default_factory=dict)
    quality: dict[str, Any] = field(default_factory=dict)
    # Research extensions -- see module docstring
    triggering_finding: dict[str, Any] = field(default_factory=dict)
    changed_files: list[str] = field(default_factory=list)
    render_status: str = ""
    verifier_statuses: dict[str, str] = field(default_factory=dict)
    findings: list[dict[str, Any]] = field(default_factory=list)
    quality_before: dict[str, Any] = field(default_factory=dict)
    quality_after: dict[str, Any] = field(default_factory=dict)
    rejection_reason: str = ""
    #: SHA-256 of the scene source ON DISK at the moment this entry was
    #: written (the newly-promoted source for an accepted decision; the
    #: restored, unchanged prior source for a rejected one). This is what
    #: lets a later process ask "does the code currently on disk match a
    #: revision where verifier X already passed?" without re-running X --
    #: see last_pass_for_verifier().
    source_sha256: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _path(project_dir: Path) -> Path:
    return Path(project_dir) / "build" / "harness" / "revisions.json"


def _empty() -> dict[str, Any]:
    return {"schema_version": REVISION_HISTORY_SCHEMA_VERSION, "scenes": {}}


def load_revision_history(project_dir: Path | None) -> dict[str, Any]:
    """Read ``revisions.json``. Never raises: a missing or corrupt file
    degrades to an empty structure, matching ``experience.load_experience``'s
    fail-safe posture -- history is explanatory, not load-bearing."""

    if project_dir is None:
        return _empty()

    path = _path(project_dir)

    if not path.exists():
        return _empty()

    try:
        data = json.loads(path.read_text(encoding="utf-8"))

        if isinstance(data, dict) and isinstance(data.get("scenes"), dict):
            return data
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        pass

    return _empty()


def save_revision_history(project_dir: Path, data: dict[str, Any]) -> None:
    """Write ``revisions.json``. Never raises."""

    try:
        path = _path(project_dir)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True),
            encoding="utf-8",
        )
    except OSError:
        return


def record_revision(
    project_dir: Path | None,
    stem: str,
    entry: RevisionEntry,
    *,
    accepted: bool,
) -> None:
    """Append one attempt to a scene's persisted history. Never raises.

    ``accepted`` advances the scene's ``current``/``accepted`` pointer;
    a rejected attempt is still appended to ``revisions`` (the audit trail
    the brief asks for -- "what was attempted" survives even when nothing
    changed), but does not move the pointer.
    """

    if project_dir is None:
        return

    try:
        data = load_revision_history(project_dir)
        scenes = data.setdefault("scenes", {})
        record = scenes.setdefault(
            str(stem), {"current": 0, "accepted": 0, "revisions": []}
        )

        record["revisions"].append(entry.to_dict())
        record["current"] = int(entry.revision)

        if accepted:
            record["accepted"] = int(entry.revision)

        save_revision_history(project_dir, data)
    except Exception:
        # Never let a persistence failure derail a repair cycle.
        return


def last_pass_for_verifier(
    project_dir: Path | None,
    stem: str,
    verifier_name: str,
    source_hash: str | None,
) -> int | None:
    """The most recent revision where ``verifier_name`` recorded "pass"
    against source matching ``source_hash``, or ``None`` on any miss.

    A caller uses this to skip re-running an LLM-backed verifier on a fresh
    process restart when nothing about the scene's code has changed since
    it last cleanly passed that exact check. Deliberately conservative:
    misses (rather than stale hits) on every ambiguous case --

    - ``source_hash`` is ``None`` (file unreadable): always a miss.
    - No entry at all: a miss, not an error -- most commonly a scene that
      has never gone through a repair cycle (see the "record on clean
      pass" write path in ``runner.py``, since historically only repaired
      scenes got an entry here at all) or a project written before
      ``source_sha256`` existed.

    Scans every revision (not just the latest) because the *latest*
    revision for a stem may have been triggered by a completely different
    verifier's finding -- e.g. a layout repair after semantic already
    passed leaves semantic's most recent "pass" a few revisions back, still
    valid as long as the source hash still matches current disk.

    No cache-key/version tag: ``verifier_statuses`` is a plain
    ``dict[str, str]`` shared by every verifier and already consumed
    elsewhere (reports, ``scene_quality``) expecting exactly
    "pass"/"fail"/"warn"/"skip"/"unknown" -- overloading its format for
    this one caller's benefit would leak into every other reader. If a
    verifier's rubric changes meaningfully, clearing ``revisions.json``
    (already handled gracefully -- a missing file is just a cold start)
    is the correct manual reset.
    """

    if project_dir is None or not source_hash:
        return None

    data = load_revision_history(project_dir)
    record = data.get("scenes", {}).get(str(stem))

    if not isinstance(record, dict):
        return None

    best: int | None = None

    for raw in record.get("revisions", []):
        if not isinstance(raw, dict):
            continue

        statuses = raw.get("verifier_statuses")
        if not isinstance(statuses, dict):
            continue

        if str(statuses.get(str(verifier_name), "")) != "pass":
            continue

        if str(raw.get("source_sha256", "")) != str(source_hash):
            continue

        revision = int(raw.get("revision", 0) or 0)

        if revision > 0 and (best is None or revision > best):
            best = revision

    return best


def record_clean_pass(
    project_dir: Path | None,
    stem: str,
    revision: int,
    verifier_name: str,
    source_hash: str | None,
) -> None:
    """Record that ``verifier_name`` passed the current accepted revision
    with no repair needed.

    ``record_revision`` is normally only reached from inside a completed
    repair cycle (``repair_controller.py``), so a scene that passes every
    verifier cleanly on its very first pass previously got no
    ``revisions.json`` entry at all -- meaning even a project that is fully
    built and completely untouched had nothing for a fresh process to
    consult, and every LLM-backed verifier re-ran cold on every restart.
    This is the write path for that case. Never raises (delegates to
    ``record_revision``, which never raises).

    A no-op when ``revision`` is not positive (nothing accepted yet for
    this scene) or ``source_hash`` is unavailable -- there would be
    nothing for a later ``last_pass_for_verifier`` lookup to match against.
    """

    if project_dir is None or revision <= 0 or not source_hash:
        return

    entry = RevisionEntry(
        revision=int(revision),
        parent_revision=int(revision),
        timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        reason=f"verified: {verifier_name} passed, no repair needed",
        decision="accepted",
        verifier_statuses={str(verifier_name): "pass"},
        source_sha256=str(source_hash),
    )

    record_revision(project_dir, stem, entry, accepted=True)


def seed_from_context(project_dir: Path | None, context: "SceneContext") -> None:
    """Automatic migration for a project with no ``revisions.json`` yet.

    For every scene whose in-memory ``scene_versions`` is already positive
    (i.e. it has been generated/accepted at least once, in this run or a
    prior one whose lineage survived some other way) but which has no
    history entry, seed a synthetic revision-1 record. No manual project
    editing is required for existing projects to gain history going
    forward.
    """

    if project_dir is None:
        return

    try:
        data = load_revision_history(project_dir)
        scenes = data.setdefault("scenes", {})
        changed = False

        for stem, revision in (context.scene_versions or {}).items():
            revision = int(revision or 0)

            if revision <= 0 or str(stem) in scenes:
                continue

            scenes[str(stem)] = {
                "current": revision,
                "accepted": revision,
                "revisions": [
                    RevisionEntry(
                        revision=revision,
                        parent_revision=0,
                        timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                        reason="seeded: pre-existing revision at first harness run "
                        "with revision_history enabled",
                        decision="accepted",
                    ).to_dict()
                ],
            }
            changed = True

        if changed:
            save_revision_history(project_dir, data)
    except Exception:
        return


__all__ = [
    "REVISION_HISTORY_SCHEMA_VERSION",
    "RevisionEntry",
    "last_pass_for_verifier",
    "load_revision_history",
    "record_clean_pass",
    "record_revision",
    "save_revision_history",
    "seed_from_context",
]
