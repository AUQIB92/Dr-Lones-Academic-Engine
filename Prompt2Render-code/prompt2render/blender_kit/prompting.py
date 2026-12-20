"""Per-section Blender asset assignments, and the prompt block that uses them.

The gap this closes: the blender stage *knew* section 01 of the buckling
video needed ``column_steel_buckled``, rendered nothing (the PNG was already
on disk), and then said nothing to the scene generator. The generator only
ever saw the generic object catalog, so it drew a hand-made rectangle and
the photoreal still never reached the video. Detecting an asset and then not
telling anyone about it is the same as not detecting it.

This module is the missing half. :func:`section_assignments` resolves, per
script section, which Blender PNGs the section should show; :func:`prompt_block`
formats them as exact ``build_object("BlenderPhoto", key=...)`` lines for the
Manim generation prompt, the same way ``freefetch.prompt_block`` does for
fetched imagery.

Assignments come from two sources, in priority order:

* a **planner plan** written by ``blender_stage`` (``build/blender_plan.json``)
  -- the LLM's per-section decisions, including assets it commissioned during
  this very build;
* the **keyword audit** (``needs.audit_path``) -- deterministic fallback that
  needs no plan file, so a fresh checkout still routes known subjects.

Only PNGs that actually exist on disk are ever advertised: promising the
generator a key that ``BlenderPhoto.validate`` would reject turns a quality
win into a render failure.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import needs as _needs

PLAN_NAME = "blender_plan.json"


def plan_path(project_dir: Path | str) -> Path:
    """Where the blender stage records its per-section decisions."""
    return Path(project_dir) / "build" / PLAN_NAME


def load_plan(project_dir: Path | str) -> dict[str, Any]:
    """The stage's plan (``{"sections": {stem: [entry, ...]}}``), or ``{}``.

    Never raises: a missing or corrupt plan is simply no plan, and the
    keyword audit takes over.
    """
    try:
        raw = plan_path(project_dir).read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, json.JSONDecodeError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    sections = data.get("sections")
    return {"sections": sections} if isinstance(sections, dict) else {}


def save_plan(project_dir: Path | str,
              sections: dict[str, list[dict[str, Any]]]) -> bool:
    """Persist per-section assignments. Best effort; never raises."""
    try:
        path = plan_path(project_dir)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"sections": sections}, indent=2) + "\n",
            encoding="utf-8",
        )
        return True
    except OSError:
        return False


def _png_ok(png: str) -> bool:
    try:
        return bool(png) and (_needs.OUT_DIR / png).is_file()
    except OSError:
        return False


def _entry(png: str, phrase: str, source: str) -> dict[str, Any] | None:
    """One usable assignment, or None when the PNG isn't on disk."""
    if not _png_ok(png):
        return None
    return {"png": png, "phrase": phrase, "source": source}


def _from_plan(project_dir: Path | str) -> dict[str, list[dict[str, Any]]]:
    """Assignments recorded by the blender stage during this build."""
    out: dict[str, list[dict[str, Any]]] = {}
    for stem, entries in (load_plan(project_dir).get("sections") or {}).items():
        if not isinstance(entries, list):
            continue
        items = []
        seen: set[str] = set()
        for raw in entries:
            if not isinstance(raw, dict):
                continue
            made = _entry(
                str(raw.get("png") or ""),
                str(raw.get("phrase") or ""),
                str(raw.get("source") or "plan"),
            )
            if made and made["png"] not in seen:
                seen.add(made["png"])
                items.append(made)
        if items:
            out[str(stem)] = items
    return out


def _from_audit(project_dir: Path | str) -> dict[str, list[dict[str, Any]]]:
    """Deterministic fallback: the keyword audit's covered subjects."""
    try:
        rows = _needs.audit_path(project_dir)
        subjects = _needs.blender_subjects()
    except (Exception, SystemExit):  # noqa: BLE001 -- advisory, never blocks
        return {}
    out: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        items = []
        seen: set[str] = set()
        for phrase in sorted(row.get("covered") or {}):
            made = _entry(subjects.get(phrase, ""), phrase, "audit")
            if made and made["png"] not in seen:
                seen.add(made["png"])
                items.append(made)
        if items:
            out[str(row.get("stem"))] = items
    return out


def section_assignments(project_dir: Path | str) -> dict[str, list[dict[str, Any]]]:
    """stem -> [{png, phrase, source}] for Blender stills that exist on disk.

    Plan first (it knows about assets commissioned during this build),
    keyword audit second, merged per section with duplicates dropped. Never
    raises; ``{}`` when the project names no Blender-known object.
    """
    merged = _from_audit(project_dir)
    for stem, items in _from_plan(project_dir).items():
        seen = {i["png"] for i in merged.get(stem, [])}
        combined = list(merged.get(stem, []))
        for item in items:
            if item["png"] not in seen:
                seen.add(item["png"])
                combined.append(item)
        merged[stem] = combined
    return merged


def assets_for_stem(project_dir: Path | str,
                    stem: str) -> list[dict[str, Any]]:
    """Assignments for one section (empty when it needs no real object)."""
    try:
        return list(section_assignments(project_dir).get(str(stem), []))
    except (Exception, SystemExit):  # noqa: BLE001 -- advisory
        return []


def _describe(png: str) -> str:
    """One-line human description for a PNG, from registry or kit metadata."""
    try:
        from prompt2render.visual_registry.registry import AssetRegistry

        for spec in AssetRegistry().load().list():
            path = str(getattr(spec, "path", "") or "").replace("\\", "/")
            if "assets/blender/" in path and path.endswith(png):
                tags = [str(t) for t in (getattr(spec, "semantic_tags", None) or [])]
                if tags:
                    return ", ".join(tags[:6])
    except Exception:  # noqa: BLE001 -- description is cosmetic
        pass
    return png.rsplit(".", 1)[0].replace("_", " ")


def prompt_block(project_dir: Path | str,
                 stem: str,
                 max_items: int = 3) -> str:
    """LLM-facing block for one section's Blender stills ("" when none).

    Mirrors ``freefetch.prompt_block``: exact keys, never invented ids, plus
    the placement guidance that makes a photoreal still read as part of the
    composition instead of a sticker dropped on top of it.
    """
    try:
        items = assets_for_stem(project_dir, stem)[:max_items]
    except (Exception, SystemExit):  # noqa: BLE001 -- advisory
        return ""
    if not items:
        return ""
    phrases = ", ".join(
        f"{i['phrase'] or _describe(i['png'])}" for i in items
    )
    lines = [
        "PHOTOREAL BLENDER STILLS -- already rendered for THIS section; "
        "use them instead of drawing the object by hand. THEY MUST MOVE "
        "THE WHOLE TIME THEY ARE VISIBLE -- a frozen still is a failure:",
    ]
    for item in items:
        lines.append(
            f'  - build_object("BlenderPhoto", key={item["png"]!r}) -- '
            f"photorealistic {_describe(item['png'])} (transparent PNG, "
            "studio lighting)."
        )
    lines.append(
        "  These stills are the visual anchor for "
        f"{phrases}: place at least one of them in the frame, sized "
        "proportionally (size=3.0-5.0 scene units for a full subject), and "
        "keep Manim for everything around it -- labels, arrows, equations, "
        "highlights on top. Do NOT redraw the object with primitive shapes, "
        "and never invent a key that is not listed above.\n"
        "  MOTION CONTRACT (HARD): every BlenderPhoto in this scene gets "
        "continuous motion for its full screen time, e.g. FadeIn then a "
        "slow push-in (.animate.scale(1.0 -> 1.12) spread over the whole "
        "sentence window), a slow lateral drift (.animate.shift(RIGHT*0.6) "
        "with a matching run_time), or a gentle arc (.animate.shift(UP*0.4 "
        "+ RIGHT*0.5). Chain the moves so there is no dead interval: while "
        "the narration explains one property, the still drifts; when the "
        "next sentence starts, move or re-frame it -- never park it. A "
        "BlenderPhoto that appears without a same-window .animate move is "
        "wrong; a scene whose primary visual never changes position or "
        "scale for more than ~2s is wrong."
    )
    return "\n".join(lines)
