"""LLM Blender planner: decide per section what real-object visuals to make.

Replaces the keyword-subset audit (``needs.audit_path``) with a judgment
call when quota allows, and degrades to it when not. For every script
section the planner chooses exactly one decision:

* ``reuse``   -- a registry Blender PNG already covers the need (asset_id).
* ``fetch``   -- no Blender asset fits; use an Iconify/Commons fallback
  (subject phrase for the fetcher).
* ``build_new`` -- the need is real, Blender-renderable, but no builder
  owns it yet (subject + framing/materials/motion spec for the
  builder generator in Phase A2).
* ``meshy``   -- a realistic generated 3D model would materially improve
  the shot (asset spec: subject/purpose/style/format; optional reference
  image). The stage degrades it to ``build_new``/``fetch`` when the Meshy
  provider is disabled, keyless or failing.
* ``none``    -- the section needs no real-object imagery.

One LLM call per project (not per section): the whole catalog (subjects
-> PNG + builder ownership) plus every section's ANIM + narration goes in,
one JSON plan comes out. Advisory by design (mirrors
``blender_stage.run_blender_stage``): never raises -- any failure (no key,
bad JSON, unknown asset) degrades to the keyword audit mapped onto the
same decision shape, so the build always has a plan.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from . import needs as _needs

ROOT = _needs.ROOT

VALID_DECISIONS = ("reuse", "fetch", "build_new", "meshy", "none")

_PLAN_MODEL_ENV = "P2R_ASSET_MODEL"
_PLAN_DEFAULT_MODEL = "gemini-3-flash-preview"
_PLAN_MAX_TOKENS = 4000


def catalog() -> dict[str, dict[str, Any]]:
    """Blender subject catalog: phrase -> {png, builder|None, registered}."""
    subjects = _needs.blender_subjects()
    owned: dict[str, str] = {}
    for script, outputs in _needs.builders().items():
        for png in outputs:
            owned[png] = script
    out: dict[str, dict[str, Any]] = {}
    for phrase, png in sorted(subjects.items()):
        out[phrase] = {
            "png": png,
            "builder": owned.get(png),
            "on_disk": bool((_needs.OUT_DIR / png).exists()),
        }
    return out


def prompt_for(sections: list[dict[str, str]],
               catalog: dict[str, dict[str, Any]]) -> str:
    """The single planner prompt: catalog + sections -> JSON plan."""
    cat_lines = []
    for phrase, info in catalog.items():
        owned = info["builder"] or "no-builder"
        disk = "on-disk" if info["on_disk"] else "missing"
        cat_lines.append(f"- {phrase!r} -> {info['png']} ({owned}, {disk})")
    sec_lines = []
    for sec in sections:
        sec_lines.append(
            f"[{sec['stem']}] {sec['title']}\n"
            f"ANIM: {sec.get('anim', '')}\n"
            f"NARRATION: {sec.get('narration', '')}"
        )
    return (
        "You are the real-object visual planner for an explainer-video "
        "pipeline. Photorealistic Blender stills exist for some physical "
        "subjects (catalog below); everything else must fall back to a "
        "fetched icon/photo, be built by a new Blender builder script, or "
        "be generated as a realistic 3D model via an optional Meshy "
        "provider (asset_type: realistic_3d_object).\n\n"
        "CATALOG (subject phrase -> PNG, owning builder, disk status):\n"
        + "\n".join(cat_lines)
        + "\n\nSECTIONS:\n"
        + "\n\n".join(sec_lines)
        + "\n\nFor EACH section output exactly one decision:\n"
        '- "meshy" (with "subject" + "spec") when a REAL, SOLID physical '
        "object appears on screen and realistic 3D geometry would "
        "MATERIALLY improve comprehension: complex hardware and machines "
        "(quantum computer, dilution refrigerator, server rack, GPU, "
        "computer workstation, robot arm, satellite, DNA molecule), body "
        "organs/specimens (human heart, liver), and any object whose "
        "recognizable real-world shape is the lesson. Put in \"spec\": "
        "purpose (one line), style (default 'realistic scientific "
        "visualization'), format (default 'glb'), animation_required "
        "(false unless the model itself must move), manim_role (what "
        "Manim overlays on it), reference_image (null or an image path). "
        "NEVER choose meshy for arrows, graphs, equations, mathematical "
        "diagrams, labels, timelines, charts, interfaces or abstract "
        "concepts -- those are Manim-native. The pipeline pays credits "
        "for a meshy task, so reserve it for objects that truly need it.\n"
        '- "build_new" (with "subject" + "spec": one-line framing/material '
        "notes) when the section shows a real thing that Blender's "
        "primitive-based studio rendering expresses well: machined parts "
        "and simple apparatus (gear, bearing, valve, column, plate, "
        "support, piston, battery, circuit board). Name the subject as a "
        "short noun phrase.\n"
        '- "reuse" (with "asset": catalog phrase) ONLY when a catalog '
        "subject already in the catalog genuinely appears in that section "
        "AND its PNG is on-disk. Do not reuse a catalog asset that the "
        "section does not actually mention.\n"
        "- \"fetch\" (with \"subject\": free-text phrase) is a LAST RESORT, "
        "only for abstract concepts, icons and logos, UI/symbol glyphs, "
        "generic data or UI metaphors, or a specific real place/vehicle/"
        "product that a photograph would serve better than a model.\n"
        "- \"none\" when the section needs no real-object imagery (pure "
        "math, code, arrows, graphs, or abstract diagram).\n\n"
        "Reply with ONLY a JSON object, no fences, no prose:\n"
        '{"plans": [{"stem": "01", "decision": '
        '"reuse|fetch|build_new|meshy|none", '
        '"asset": null, "subject": null, "spec": null}]}'
    )


def parse_plan(text: str, stems: list[str]) -> list[dict[str, Any]] | None:
    """Parse + shape-check one planner reply. None when unusable."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[1:-1]
        else:
            lines = lines[1:]
        cleaned = "\n".join(lines)
    try:
        payload = json.loads(cleaned)
    except (json.JSONDecodeError, ValueError):
        return None
    plans = payload.get("plans") if isinstance(payload, dict) else None
    if not isinstance(plans, list):
        return None
    by_stem = {str(sec): None for sec in stems}
    out: list[dict[str, Any]] = []
    for entry in plans:
        if not isinstance(entry, dict):
            return None
        stem = str(entry.get("stem", "")).strip()
        decision = str(entry.get("decision", "")).strip()
        if stem not in by_stem or by_stem[stem] is not None:
            return None  # unknown or duplicate stem
        if decision not in VALID_DECISIONS:
            return None
        by_stem[stem] = True
        out.append({
            "stem": stem,
            "decision": decision,
            "asset": entry.get("asset"),
            "subject": entry.get("subject"),
            "spec": entry.get("spec"),
        })
    if any(v is None for v in by_stem.values()) or len(out) != len(stems):
        return None  # a section is missing a decision
    return out


def validate_plan(plans: list[dict[str, Any]],
                  catalog: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Cross-check decisions against the on-disk catalog; downgrade the bad.

    * ``reuse`` with an unknown/missing PNG -> ``fetch`` on the same phrase.
    * ``build_new`` for a subject a builder already owns -> ``reuse``/``fetch``
      depending on disk status (never commission a duplicate builder).
    Never raises; unknown shapes degrade to ``none``.
    """
    fixed: list[dict[str, Any]] = []
    for plan in plans:
        try:
            decision = plan.get("decision")
            if decision == "reuse":
                info = catalog.get(str(plan.get("asset") or ""))
                if info is not None and info.get("on_disk"):
                    fixed.append(plan)
                else:
                    fixed.append({**plan, "decision": "fetch",
                                  "subject": str(plan.get("asset") or ""),
                                  "asset": None})
            elif decision == "build_new":
                subject = str(plan.get("subject") or "").strip().lower()
                owned = [p for p, i in catalog.items()
                         if i.get("builder") and subject and subject in p.lower()]
                if owned:
                    info = catalog[owned[0]]
                    if info.get("on_disk"):
                        fixed.append({**plan, "decision": "reuse",
                                      "asset": owned[0], "subject": None})
                    else:
                        fixed.append({**plan, "decision": "fetch"})
                else:
                    fixed.append(plan)
            elif decision == "meshy":
                subject = str(plan.get("subject") or "").strip().lower()
                # An existing cached asset outranks a paid generation.
                match = next((p for p in catalog
                              if subject and (subject in p.lower()
                                              or p.lower() in subject)), None)
                info = catalog.get(match) if match else None
                if info is not None and info.get("on_disk"):
                    fixed.append({**plan, "decision": "reuse",
                                  "asset": match, "subject": None,
                                  "spec": plan.get("spec")})
                else:
                    fixed.append(plan)
            elif decision in ("fetch", "none"):
                fixed.append(plan)
            else:
                fixed.append({**plan, "decision": "none"})
        except Exception:  # noqa: BLE001 -- advisory, degrade
            fixed.append({"stem": str(plan.get("stem", "")),
                          "decision": "none",
                          "asset": None, "subject": None, "spec": None})
    return fixed


def keyword_fallback(project_dir: Path | str) -> list[dict[str, Any]]:
    """Map the legacy keyword audit onto the planner decision shape."""
    rows = _needs.audit_path(project_dir)
    subjects = _needs.blender_subjects()
    owned_pngs: set[str] = set()
    for outputs in _needs.builders().values():
        owned_pngs.update(outputs)
    plans: list[dict[str, Any]] = []
    for row in rows:
        covered = row.get("covered", {}) or {}
        gaps = row.get("gaps", []) or []
        if covered:
            phrase = sorted(covered)[0]
            plans.append({"stem": row["stem"], "decision": "reuse",
                          "asset": phrase, "subject": None, "spec": None})
        elif gaps:
            phrase = gaps[0]
            png = subjects.get(phrase)
            if png in owned_pngs:
                plans.append({"stem": row["stem"], "decision": "build_new",
                              "asset": None, "subject": phrase,
                              "spec": "transparent studio still, EEVEE"})
            else:
                plans.append({"stem": row["stem"], "decision": "fetch",
                              "asset": None, "subject": phrase, "spec": None})
        else:
            plans.append({"stem": row["stem"], "decision": "none",
                          "asset": None, "subject": None, "spec": None})
    return plans


def plan_project(project_dir: Path | str,
                 meta: dict | None = None) -> dict[str, Any]:
    """LLM plan with keyword fallback. Never raises.

    Returns ``{"mode", "plans", "fallback"}`` where ``fallback`` is True
    when the keyword audit stood in for the model.
    """
    from prompt2render import project as _project

    project_dir = Path(project_dir)
    try:
        script = _project.parse_script(project_dir / "script.md")
        sections = [{"stem": s.stem, "title": s.title,
                     "anim": getattr(s, "anim", ""),
                     "narration": s.narration} for s in script.sections]
    except (Exception, SystemExit):  # noqa: BLE001, SystemExit -- advisory
        return {"mode": "planner", "plans": [], "fallback": True,
                "skipped": "no parseable script.md"}
    if not sections:
        return {"mode": "planner", "plans": [], "fallback": True,
                "skipped": "script has no sections"}

    cat = catalog()
    stems = [s["stem"] for s in sections]
    try:
        from prompt2render import llm as _llm

        reply = _llm.complete(
            prompt_for(sections, cat),
            max_tokens=_PLAN_MAX_TOKENS,
            model_env=_PLAN_MODEL_ENV,
            default_model=_PLAN_DEFAULT_MODEL,
            label="blender-plan",
            json_object=True,
            temperature=0.2,
        )
        plans = parse_plan(reply, stems)
        if plans is None:
            raise ValueError("unparseable planner reply")
        return {"mode": "planner",
                "plans": validate_plan(plans, cat), "fallback": False}
    except (Exception, SystemExit) as exc:  # noqa: BLE001, SystemExit
        # llm.complete sys-exits when no API key is configured; the planner
        # is advisory and must degrade to the keyword audit, never kill a
        # build (observed: killed a running harness at the asset stage).
        from prompt2render import cfg as _cfg

        _cfg.warn(f"blender planner fell back to keyword audit: {exc}")
        return {"mode": "planner", "plans": keyword_fallback(project_dir),
                "fallback": True}
