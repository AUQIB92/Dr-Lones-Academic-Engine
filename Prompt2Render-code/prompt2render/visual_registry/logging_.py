"""Research-quality, machine-readable logging of resolver decisions.

Mirrors ``llm.py``'s ``_FALLBACK_RECORDS``/``fallback_records()`` pattern
(process-level, append-only list of small JSON-native dicts) rather than
extending ``harness/journal.py``'s ``EventJournal`` -- that journal's
``VALID_EVENT_TYPES`` is a deliberately closed, scene-*lifecycle*
vocabulary several other modules (``lifecycle.py``, ``repair_controller.py``,
``selfcheck.py``) already depend on; a resolver decision is a different
kind of record (a ranking/fallback trace, not a lifecycle transition), so
it gets its own small, separate log file, the same way ``journal.py``
itself is deliberately separate from ``log.jsonl``/``repair_log.jsonl``.

Intended for exactly the ablation-style comparisons the architecture is
meant to support later (Manim-only vs. Asset Registry vs. Asset Registry +
Procedural vs. + Harness): every record is flat, JSON-native, and
timestamped so it can be concatenated across runs and grouped by
``capability``/``backend``.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

#: Process-level, in-memory record of every resolution this process has
#: made since start/last reset -- readable via :func:`records` without
#: needing a project directory (useful in tests and interactive use).
_RECORDS: list[dict[str, Any]] = []


def _utc_timestamp() -> str:
    import datetime

    return (
        datetime.datetime.now(datetime.timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def record(
    *,
    event: str,
    capability: str,
    asset_id: str | None,
    backend: str,
    confidence: float,
    rationale: str = "",
    resolve_time_seconds: float | None = None,
    scene_id: str | None = None,
    failure_reason: str | None = None,
    reused: bool = False,
    repair_count: int | None = None,
    render_time_seconds: float | None = None,
) -> dict[str, Any]:
    """Append one telemetry record. Never raises."""
    try:
        entry = {
            "timestamp": _utc_timestamp(),
            "event": str(event),
            "capability": str(capability),
            "asset_id": asset_id,
            "backend": str(backend),
            "confidence": float(confidence),
            "rationale": str(rationale),
            "resolve_time_seconds": resolve_time_seconds,
            "scene_id": scene_id,
            "failure_reason": failure_reason,
            "reused": bool(reused),
            "repair_count": repair_count,
            "render_time_seconds": render_time_seconds,
        }
    except Exception:  # noqa: BLE001 - telemetry must never break the caller
        return {}

    _RECORDS.append(entry)
    return entry


def records() -> list[dict[str, Any]]:
    """A copy of every record since process start / :func:`clear_records`."""
    return list(_RECORDS)


def clear_records() -> None:
    _RECORDS.clear()


def write_jsonl(project_dir: Path | str | None, filename: str = "visual_registry_log.jsonl") -> Path | None:
    """Append every in-memory record to ``<project_dir>/build/harness/<filename>``.

    Never raises -- a logging failure must not affect the build. Returns
    the path written to, or ``None`` if ``project_dir`` is falsy or the
    write failed.
    """
    if not project_dir:
        return None

    try:
        path = Path(project_dir) / "build" / "harness" / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            for entry in _RECORDS:
                handle.write(json.dumps(entry, sort_keys=True) + "\n")
        return path
    except OSError:
        return None


def timer() -> "_Timer":
    """``with timer() as t: ...; t.elapsed`` -- a tiny perf_counter wrapper
    so callers don't each re-derive the same three lines."""
    return _Timer()


class _Timer:
    def __enter__(self) -> "_Timer":
        self._start = time.perf_counter()
        self.elapsed: float = 0.0
        return self

    def __exit__(self, *exc: Any) -> None:
        self.elapsed = time.perf_counter() - self._start
