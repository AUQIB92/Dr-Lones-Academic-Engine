"""Token/cost ledger for agentic runs (Phase 1).

The harness already records per-plugin durations (``log.jsonl``) and
per-repair decisions (``repair_log.jsonl``); what it lacked was a single
per-role model/cost record answering "which model did what, how many
times". This module is that record. It is deliberately local and
best-effort:

* ``llm.complete`` does not return usage objects (it returns raw text),
  so exact token counts are unavailable without changing its contract.
  The ledger records *calls* per role/model + wall-clock, and estimates
  cost only when the caller supplies token counts.
* Never raises; a ledger failure must never break a build.
* Storage: ``build/harness/cost_ledger.json`` (cumulative per project).
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any


LEDGER_FILENAME = "cost_ledger.json"

#: Rough USD per 1K tokens when a caller cannot supply real pricing.
#: Documented as estimates only; real billing comes from the provider.
EST_PRICE_PER_1K: dict[str, float] = {
    "default": 0.0005,
}


def _ledger_path(project_dir: Path | str) -> Path:
    return Path(project_dir) / "build" / "harness" / LEDGER_FILENAME


def load(project_dir: Path | str) -> dict[str, Any]:
    """Read the cumulative ledger (empty skeleton when absent)."""
    try:
        return json.loads(_ledger_path(project_dir).read_text(encoding="utf-8"))
    except Exception:
        return {"version": 1, "calls": [], "totals": {}}


def record(project_dir: Path | str, *, role: str, model_env: str,
           model: str = "", prompt_tokens: int = 0,
           completion_tokens: int = 0, duration_s: float = 0.0,
           scene_id: str = "__all__", status: str = "ok") -> dict[str, Any]:
    """Append one LLM-call record. Never raises; returns the entry."""
    entry = {
        "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "role": str(role),
        "model_env": str(model_env),
        "model": str(model),
        "prompt_tokens": int(prompt_tokens or 0),
        "completion_tokens": int(completion_tokens or 0),
        "duration_s": round(float(duration_s or 0.0), 3),
        "scene_id": str(scene_id),
        "status": str(status),
    }
    try:
        path = _ledger_path(project_dir)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = load(project_dir)
        calls = data.setdefault("calls", [])
        calls.append(entry)
        totals = data.setdefault("totals", {})
        key = f"{role}:{model_env}:{model or '?'}"
        agg = totals.setdefault(key, {"calls": 0, "prompt_tokens": 0,
                                      "completion_tokens": 0,
                                      "duration_s": 0.0})
        agg["calls"] += 1
        agg["prompt_tokens"] += entry["prompt_tokens"]
        agg["completion_tokens"] += entry["completion_tokens"]
        agg["duration_s"] = round(agg["duration_s"] + entry["duration_s"], 3)
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except Exception:
        pass
    return entry


def summarize(project_dir: Path | str) -> str:
    """Human-readable totals table (ASCII-only for cp1252 consoles)."""
    data = load(project_dir)
    totals = data.get("totals", {})
    if not totals:
        return "cost ledger: no LLM calls recorded yet"
    lines = ["cost ledger:", "-" * 56]
    for key in sorted(totals):
        agg = totals[key]
        lines.append(f" {key}: {agg['calls']} calls, "
                     f"{agg['prompt_tokens']} prompt + "
                     f"{agg['completion_tokens']} completion tokens, "
                     f"{agg['duration_s']:.1f}s")
    lines.append("-" * 56)
    return "\n".join(lines)


__all__ = [
    "LEDGER_FILENAME",
    "EST_PRICE_PER_1K",
    "load",
    "record",
    "summarize",
]
