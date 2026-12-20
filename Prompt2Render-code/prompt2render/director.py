"""Director agent: per-section render plan BEFORE code generation.

Phase 1 of the agentic video-engine plan. The director sits between the
script (``script.md``) and the generators (``scenes.generate`` / harness
``generator_code`` / ``generator_manim``):

    script section (title + ANIM brief + narration)
        -> render_router.classify_requirements (deterministic, no LLM)
        -> RendererRouter.select (capability matrix + availability)
        -> manim_mode.decide_manim_mode (Scene vs ThreeDScene, when manim)
        -> asset needs (freefetch keys already on disk vs to-fetch)
        -> repair budgets (per-scene / total, from harness config)
        -> per-role model resolution (harness.model_routing)
        -> SectionPlan (auditable JSON, written to build/director/)

Nothing here calls an LLM or renders anything. It only *decides* so the
generators, critics, and repair controller operate under an explicit plan
instead of implicit defaults. ``prompt2render plan <slug>`` prints it;
``_cmd_harness_locked`` records it to ``build/director/plan.json``.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class SectionPlan:
    """One section's decided production recipe."""

    stem: str
    title: str
    renderer: str
    manim_mode: str = "2d"  # 2d | 3d (only meaningful when renderer == manim)
    confidence: float = 0.0
    reasons: list[str] = field(default_factory=list)
    requirements: dict[str, Any] = field(default_factory=dict)
    assets_needed: list[str] = field(default_factory=list)
    assets_ready: list[str] = field(default_factory=list)
    camera: str = "static"
    budgets: dict[str, int] = field(default_factory=dict)
    models: dict[str, str] = field(default_factory=dict)
    fallback: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _camera_hint(brief: str, narration: str, title: str) -> str:
    text = f"{title}\n{brief}\n{narration}".lower()
    for hint in ("orbit", "fly_through", "fly", "dolly", "zoom", "reveal",
                 "pan", "arc", "parallax"):
        if hint in text:
            return hint
    return "static"


def _asset_hints(brief: str) -> list[str]:
    """Cheap deterministic asset-need hints (no LLM).

    The authoritative asset step stays ``assetplan.suggest_queries`` (one
    capped LLM call) + ``freefetch``; this only surfaces obvious photo/icon
    needs so the plan shows them before that step runs.
    """
    text = brief.lower()
    hints: list[str] = []
    photo_words = ("photo", "real-world", "real world", "microscope",
                   "telescope", "hospital", "factory", "satellite", "city")
    icon_words = ("icon", "logo", "diagram", "schematic")
    video_words = ("footage", "video clip", "b-roll", "broll", "on location",
                   "in motion", "flowing", "traffic", "waves")
    kb_words = ("kenburns", "ken burns", "slow zoom", "slow pan")
    if any(w in text for w in photo_words):
        hints.append("photo:WorldPhoto (via fetcher_assets)")
    if any(w in text for w in icon_words):
        hints.append("icon:Icon (via fetcher_assets)")
    if any(w in text for w in video_words):
        hints.append("video:StockVideo timeline passthrough (via "
                     "fetch-assets --video; write `stock: <key>` in brief)")
    if any(w in text for w in kb_words):
        hints.append("motion:KenBurnsPhoto (via `prompt2render kb`; "
                     "timeline slow zoom/pan clip)")
    return hints


def plan_section(title: str = "", brief: str = "", narration: str = "",
                 stem: str = "", requested: str = "auto",
                 available: set[str] | list[str] | tuple[str, ...] | None = None,
                 max_repairs_per_scene: int = 3,
                 max_total_repairs: int = 12) -> SectionPlan:
    """Decide one section's recipe. Deterministic; never raises on routing."""
    from .render_router import normalize_renderer, route_section

    requested = normalize_renderer(requested or "auto")
    decision = route_section(brief=brief, narration=narration, title=title,
                             requested=requested or "auto",
                             available=available)
    mode = "2d"
    if decision.renderer == "manim":
        try:
            from .renderers.manim_mode import decide_manim_mode
            mode = decide_manim_mode(brief=brief, narration=narration,
                                     title=title)
        except Exception:
            mode = "2d"

    try:
        from .harness import model_routing as _mr
        models = {
            "planner": _mr.effective_model_env("planner"),
            "generator": _mr.effective_model_env("generator"),
            "repair": _mr.effective_model_env("repair"),
            "verifier": _mr.effective_model_env("verifier"),
        }
    except Exception:
        models = {}

    return SectionPlan(
        stem=str(stem),
        title=str(title),
        renderer=decision.renderer,
        manim_mode=mode,
        confidence=decision.confidence,
        reasons=list(decision.reasons),
        requirements=decision.requirements.to_dict(),
        assets_needed=_asset_hints(brief),
        assets_ready=[],
        camera=_camera_hint(brief, narration, title),
        budgets={
            "max_repairs_per_scene": int(max_repairs_per_scene),
            "max_total_repairs": int(max_total_repairs),
        },
        models=models,
        fallback=decision.fallback,
    )


def plan_project(proj: Path, script: Any,
                 requested: str = "auto",
                 available: set[str] | list[str] | tuple[str, ...] | None = None,
                 max_repairs_per_scene: int = 3,
                 max_total_repairs: int = 12) -> list[SectionPlan]:
    """Plan every section of a parsed script."""
    plans: list[SectionPlan] = []
    for sec in getattr(script, "sections", []):
        narration = str(getattr(sec, "narration", "") or "")
        plans.append(plan_section(
            title=str(getattr(sec, "title", "") or ""),
            brief=str(getattr(sec, "anim", "") or ""),
            narration=narration,
            stem=str(getattr(sec, "stem", "") or ""),
            requested=requested,
            available=available,
            max_repairs_per_scene=max_repairs_per_scene,
            max_total_repairs=max_total_repairs,
        ))
        # A section-level engine (script line, brief tag, planner) overrides
        # the capability router for the plan table.
        try:
            from . import engines as _engines
            eng = _engines.engine_for(sec, proj)
            src = _engines.requested_engine(sec, proj)[1]
        except Exception:
            eng, src = "manim", "default"
        if eng != "manim":
            plans[-1].renderer = eng
            plans[-1].manim_mode = ""
            plans[-1].reasons = [f"engine {eng} chosen by {src}"] + plans[-1].reasons
    return plans


def write_plan(proj: Path, plans: list[SectionPlan]) -> Path:
    """Persist the director plan for audit/replay. Never raises."""
    out = Path(proj) / "build" / "director" / "plan.json"
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "sections": [p.to_dict() for p in plans],
        }
        out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    except Exception:
        pass
    return out


def read_plan(proj: Path) -> dict[str, Any] | None:
    """Read back the persisted plan, or None when absent/unparseable."""
    path = Path(proj) / "build" / "director" / "plan.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def render_plan_table(plans: list[SectionPlan]) -> str:
    """ASCII summary box (cp1252-safe, same convention as render_router)."""
    rows = [(p.stem or "?", f"{p.renderer.upper()}/{p.manim_mode}"
             if p.renderer == "manim" else p.renderer.upper())
            for p in plans]
    width = max(56, max((len(f"Section {s:<10} {r}") for s, r in rows),
                        default=0) + 8)
    bar = "=" * width
    lines = [bar, "          DIRECTOR PLAN", "-" * width]
    for scene, renderer in rows:
        lines.append(f" Section {scene:<10} {renderer}")
    lines.append(bar)
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# HITL script gate (preserves the human-script rule: README "Making a video")
# ---------------------------------------------------------------------------

GATE_FILENAME = "script.approved"
GATE_JSON = "script_gate.json"


def script_gate_status(proj: Path) -> dict[str, Any]:
    """Whether a human has approved script.md for this project.

    Approval is a ``script.approved`` marker file (written by
    ``prompt2render approve <slug>``) containing the approver + timestamp.
    ``auto`` (unattended topic-in-video-out) deliberately bypasses the gate;
    everything else warns when unapproved but still runs, unless
    ``--hitl-mode human_approval`` which blocks.
    """
    proj = Path(proj)
    marker = proj / GATE_FILENAME
    script_path = proj / "script.md"
    try:
        script_mtime = script_path.stat().st_mtime if script_path.exists() else 0.0
    except OSError:
        script_mtime = 0.0
    if not marker.exists():
        return {"approved": False, "reason": "no script.approved marker "
                "(run `prompt2render approve <slug>` after reading script.md)",
                "stale": False}
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
    except Exception:
        data = {}
    approved_mtime = float(data.get("script_mtime", 0.0) or 0.0)
    stale = _script_changed_since(script_path, data, script_mtime, approved_mtime)
    return {"approved": True, "by": data.get("by", ""),
            "at": data.get("at", ""), "stale": stale,
            "reason": "script.md changed after approval" if stale else "approved"}


def _sha256(path: Path) -> str:
    """Content hash of a file, or "" when it cannot be read."""
    try:
        import hashlib
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


def _script_changed_since(
    script_path: Path,
    marker: dict,
    script_mtime: float,
    approved_mtime: float,
) -> bool:
    """Has script.md been edited since it was approved?

    Prefers a **content hash**, because a timestamp comparison is genuinely
    ambiguous on Windows: ``st_mtime`` has ~1s granularity, so an edit made
    within the same tick as the approval leaves ``script_mtime`` exactly equal
    to ``approved_mtime``. A strict ``>`` then reports the gate as fresh when
    the script *has* been rewritten -- which is the one failure this gate exists
    to prevent -- and made
    ``tests/test_director.py::test_script_gate_approve_and_stale`` flaky.

    A hash removes the ambiguity entirely. Markers written before hashes were
    recorded fall back to the timestamp comparison, which is what they were
    created under.
    """
    recorded = str(marker.get("script_sha256") or "")
    if recorded:
        current = _sha256(script_path)
        # An unreadable script cannot be shown to be unchanged.
        return (not current) or current != recorded

    return bool(
        script_mtime and approved_mtime and script_mtime > approved_mtime
    )


def approve_script(proj: Path, by: str = "") -> Path:
    """Record human approval of the current script.md. Returns marker path."""
    import time as _time
    proj = Path(proj)
    script_path = proj / "script.md"
    try:
        mtime = script_path.stat().st_mtime if script_path.exists() else 0.0
    except OSError:
        mtime = 0.0
    marker = proj / GATE_FILENAME
    marker.write_text(json.dumps({
        "by": by or os.environ.get("USERNAME", "") or os.environ.get("USER", ""),
        "at": _time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime()),
        "script_mtime": mtime,
        # The authoritative staleness signal; see _script_changed_since.
        "script_sha256": _sha256(script_path),
    }, indent=2), encoding="utf-8")
    try:
        gate = proj / "build" / "director" / GATE_JSON
        gate.parent.mkdir(parents=True, exist_ok=True)
        gate.write_text(marker.read_text(encoding="utf-8"), encoding="utf-8")
    except Exception:
        pass
    return marker


__all__ = [
    "SectionPlan",
    "plan_section",
    "plan_project",
    "write_plan",
    "read_plan",
    "render_plan_table",
    "script_gate_status",
    "approve_script",
    "GATE_FILENAME",
]
