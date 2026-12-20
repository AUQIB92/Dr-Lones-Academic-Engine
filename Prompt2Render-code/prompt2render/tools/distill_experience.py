"""Distill cross-project repair experience into the global memory store.

Reads every project's durable ``build/harness/experience_memory.jsonl``
(skipping projects with an outstanding human ``reject`` in
``hitl_feedback.json``), keeps ``(finding_type, mismatch_subtype)`` pairs
seen across at least two projects, and writes the shared pattern library
the generator consults on every codegen call.

Usage:
    python prompt2render/tools/distill_experience.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from prompt2render import cfg
from prompt2render.harness import experience


def main() -> int:
    cfg.load_env()
    summary = experience.distill_global()
    print(f"[prompt2render] distilled {len(summary['patterns'])} pattern(s) "
          f"from {len(summary['projects_used'])}/{summary['projects_seen']} "
          f"project(s)", flush=True)
    if summary.get("vetoed"):
        print(f"[prompt2render] vetoed (open HITL reject): "
              f"{', '.join(summary['vetoed'])}", flush=True)
    for item in summary["patterns"]:
        print(f"  - {item['finding_type']}/{item['mismatch_subtype'] or '-'} "
              f"({len(item['projects'])} projects, "
              f"x{item['occurrences']})", flush=True)
    if summary.get("store_error"):
        print(f"[prompt2render] ! store write failed: "
              f"{summary['store_error']}", flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
