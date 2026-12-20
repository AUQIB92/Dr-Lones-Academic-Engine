"""Append-only JSONL transcript of an agent run.

The transcript is the difference between "the agent said it was done" and
"here is every observation, decision, action and result, in order, with
timings". It is written incrementally (flushed per line) so a crashed or
interrupted run still leaves a complete account of what it did before it
died -- which is exactly when the transcript matters most.

It is deliberately not a log: entries are structured records keyed by
``kind``, so a later tool can replay the sequence, diff two runs, or diff a
run against a golden fixture without parsing prose.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

#: The step kinds the loop emits. Kept as a tuple (not an Enum) so a new
#: kind is a one-line change and old transcripts stay readable.
KINDS = (
    "run.started",
    "observe",
    "decide",
    "act",
    "reflect",
    "run.finished",
)


class Transcript:
    """A JSONL record of one agent run."""

    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path is not None else None
        self.entries: list[dict[str, Any]] = []
        self._started = time.monotonic()
        self._step = 0

        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------

    def record(self, kind: str, **fields: Any) -> dict[str, Any]:
        """Append one entry and return it."""
        if kind not in KINDS:
            raise ValueError(
                f"unknown transcript kind {kind!r}; expected one of {KINDS}"
            )

        entry = {
            "kind": kind,
            "step": self._step,
            "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "elapsed_s": round(time.monotonic() - self._started, 3),
        }
        entry.update({k: v for k, v in fields.items() if v is not None})

        self.entries.append(entry)

        if self.path is not None:
            try:
                with self.path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(entry, ensure_ascii=False))
                    handle.write("\n")
                    handle.flush()
            except OSError:
                # An unwritable transcript must not stop the run; the
                # in-memory copy still reports it.
                pass

        return entry

    def next_step(self) -> int:
        """Advance the step counter and return the new value."""
        self._step += 1
        return self._step

    # ------------------------------------------------------------------

    def of_kind(self, kind: str) -> list[dict[str, Any]]:
        return [entry for entry in self.entries if entry["kind"] == kind]

    def to_dict(self) -> dict[str, Any]:
        return {"entries": list(self.entries)}

    def summary_lines(self) -> list[str]:
        """One human-readable line per entry, for a CLI tail."""
        lines: list[str] = []
        for entry in self.entries:
            detail = entry.get("summary") or entry.get("reason") or ""
            lines.append(
                f"[{entry['step']:02d}] {entry['kind']:<14} "
                f"{str(detail)[:110]}"
            )
        return lines


__all__ = ["KINDS", "Transcript"]
