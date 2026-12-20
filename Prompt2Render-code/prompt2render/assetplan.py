"""Asset-stage planning: identify-then-fetch, right after the script is ready.

Appended to ``prompt2render.freefetch``: front-matter plan parsing, one
cheap LLM suggestion call, and the ``run_asset_stage`` orchestrator both
pipelines (raw ``build``/``auto`` and the harness ``fetcher_assets``
plugin) call before any downstream step starts.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from . import freefetch as _freefetch


def max_icons() -> int:
    """Cap on auto-suggested icons per project (env override)."""
    try:
        return max(0, int(os.environ.get("P2R_ASSETS_MAX_ICONS", "4")))
    except ValueError:
        return 4


def max_photos() -> int:
    """Cap on auto-suggested photos per project (env override)."""
    try:
        return max(0, int(os.environ.get("P2R_ASSETS_MAX_PHOTOS", "6")))
    except ValueError:
        return 6


def max_videos() -> int:
    """Cap on auto-suggested stock videos per project (env override)."""
    try:
        return max(0, int(os.environ.get("P2R_ASSETS_MAX_VIDEOS", "2")))
    except ValueError:
        return 2


def max_required() -> int:
    """Cap on REQUIRED real-shot cues honoured per section (env override)."""
    try:
        return max(0, int(os.environ.get("P2R_ASSETS_MAX_REQUIRED", "3")))
    except ValueError:
        return 3


def read_plan(meta: dict | None) -> dict[str, Any]:
    """Producer asset plan from script front matter (``assets:`` key).

    - absent / ``"auto"`` -> ``{"mode": "auto"}`` (suggest + fetch, capped)
    - ``"off"`` / ``false`` / ``"none"`` -> ``{"mode": "off"}``
    - ``{"icons": [...], "photos": [...], "videos": [...]}`` ->
      ``{"mode": "pinned", ...}`` (exact IDs or search queries, no LLM call)
    Anything else degrades to ``auto`` -- never raises.
    """
    raw = (meta or {}).get("assets", "auto")
    if raw is False or (isinstance(raw, str)
                        and raw.strip().lower() in ("off", "none", "false")):
        return {"mode": "off", "icons": [], "photos": [], "videos": []}
    if isinstance(raw, dict):
        icons = [str(x) for x in (raw.get("icons") or []) if str(x).strip()]
        photos = [str(x) for x in (raw.get("photos") or []) if str(x).strip()]
        videos = [str(x) for x in (raw.get("videos") or []) if str(x).strip()]
        return {"mode": "pinned", "icons": icons, "photos": photos,
                "videos": videos}
    return {"mode": "auto", "icons": [], "photos": [], "videos": []}


VALID_MODES = ("auto", "manim", "meshy", "blender", "off")


def effective_mode(meta: dict | None = None,
                   cli_mode: str | None = None) -> str:
    """Asset strategy mode: front matter ``assets_mode`` > CLI flag > auto.

    auto     -- every backend on; Meshy used only when its env opt-in is on
    manim    -- no external assets at all; visuals are drawn by code
    meshy    -- explicit opt-in for generated 3D (warns when unavailable)
    blender  -- local Blender only; the generated-3D step is skipped
    off      -- skip fetching/rendering entirely
    """
    raw = str((meta or {}).get("assets_mode") or cli_mode or "auto"
              ).strip().lower()
    return raw if raw in VALID_MODES else "auto"


def suggest_queries(title: str, brief_text: str, *,
                    max_icon_n: int | None = None,
                    max_photo_n: int | None = None,
                    max_video_n: int | None = None) -> dict[str, list[str]]:
    """One cheap LLM call: which real-world visuals does this script need?

    Returns ``{"icons": [...], "photos": [...], "videos": [...]}`` --
    concrete visual nouns only (objects/places, never abstractions).
    ``videos`` holds subjects with real motion worth full-frame footage
    (factory lines, ocean waves, traffic). Any failure (no keys, bad JSON,
    empty) degrades to empty lists: suggestion is advisory, fetch simply
    finds nothing to do.
    """
    want_icons = max_icon_n if max_icon_n is not None else max_icons()
    want_photos = max_photo_n if max_photo_n is not None else max_photos()
    want_videos = max_video_n if max_video_n is not None else max_videos()
    if want_icons <= 0 and want_photos <= 0 and want_videos <= 0:
        return {"icons": [], "photos": [], "videos": []}
    try:
        from . import llm as _llm
    except Exception:
        return {"icons": [], "photos": [], "videos": []}
    prompt = (
        "You are a visual researcher for educational explainer videos.\n"
        f"Video title: {title}\n"
        "Brief and narration context (truncated):\n"
        f"{(brief_text or '')[:4000]}\n\n"
        "List the CONCRETE real-world things worth showing as real imagery "
        "(physical objects, places, devices -- never abstract concepts).\n"
        f"Return JSON only: {{\"icons\": [...up to {want_icons} short "
        "icon keywords like 'server', 'solar panel', 'plug'], "
        f"\"photos\": [...up to {want_photos} photo subjects like "
        "'data center hall', 'power lines at dusk'], "
        f"\"videos\": [...up to {want_videos} subjects with real motion "
        "worth full-frame footage like 'factory conveyor belt', "
        "'ocean waves aerial']}.")
    try:
        response = _llm.complete(
            prompt,
            max_tokens=600,
            label="asset-suggest",
            model_env="P2R_ASSET_MODEL",
            default_model="gemini-2.0-flash",
            json_object=True,
        )
        data = json.loads(response)
    except (Exception, SystemExit):
        # suggestion is advisory; a missing key (SystemExit) or any failure
        # simply means "nothing to fetch" -- never break an unattended build.
        return {"icons": [], "photos": [], "videos": []}
    if not isinstance(data, dict):
        return {"icons": [], "photos": [], "videos": []}

    def _clean(values: Any, cap: int) -> list[str]:
        if not isinstance(values, list):
            return []
        out = [str(v).strip() for v in values if str(v).strip()]
        return out[:max(0, cap)]

    return {"icons": _clean(data.get("icons"), want_icons),
            "photos": _clean(data.get("photos"), want_photos),
            "videos": _clean(data.get("videos"), want_videos)}


def collect_brief_text(sections: list) -> str:
    """Truncated title+brief text of all sections for the suggester."""
    parts = []
    for sec in sections or []:
        title = str(getattr(sec, "title", "") or "")
        anim = str(getattr(sec, "anim", "") or "")
        if title or anim:
            parts.append(f"{title}\n{anim}")
    return "\n\n".join(parts)[:6000]


def _fetch_cues(project_dir: Path | str, sections: list) -> tuple[
        dict[str, list[dict[str, Any]]], list[dict[str, Any]]]:
    """Fetch the script's real-shot cues, one lookup per cue.

    Returns ``(required, failures)`` where ``required`` maps ``stem`` to the
    resolved fetched key(s) for that section's ``PHOTO:``/``FOOTAGE:`` cues.
    One lookup per cue (``limit=1``) is what makes the cue -> key mapping
    exact; ``fetch_assets`` is cache-idempotent, so duplicates are cheap.
    Never raises: a failed cue is reported and simply not required.
    """
    required: dict[str, list[dict[str, Any]]] = {}
    failures: list[dict[str, Any]] = []
    cap = max_required()
    if cap <= 0:
        return required, failures
    for stem, cues in _freefetch.section_cues(sections).items():
        rows: list[dict[str, Any]] = []
        for kind, subject in cues[:cap]:
            try:
                if kind == _freefetch.CUE_VIDEO:
                    result = _freefetch.fetch_assets(
                        project_dir, videos=[subject], limit=1)
                else:
                    result = _freefetch.fetch_assets(
                        project_dir, photos=[subject], limit=1)
            except Exception as exc:  # noqa: BLE001 -- per-cue isolation
                failures.append({"query": subject, "error": str(exc)})
                continue
            records = result.get("fetched") or []
            if records:
                rows.append({
                    "kind": kind,
                    "key": str(records[0].get("key") or ""),
                    "query": subject,
                })
            else:
                failures.extend(result.get("failed") or [])
        rows = [r for r in rows if r.get("key")]
        if rows:
            required[str(stem)] = rows
    return required, failures


def max_objects() -> int:
    """Cap on photoreal Blender object stills per project (env override)."""
    try:
        return max(0, int(os.environ.get("P2R_BLENDER_MAX_OBJECTS", "8")))
    except ValueError:
        return 8


def _blender_step(project_dir: Path | str, meta: dict | None,
                  sections: list) -> dict[str, Any]:
    """Render the plan's photoreal object stills into the project cache.

    Advisory and never raises: any failure becomes a ``failed`` entry the
    scene generator can mention, matching the free-fetch contract.
    """
    summary: dict[str, Any] = {"planned": [], "rendered": [], "failed": [],
                               "promoted": []}
    try:
        from . import blender_assets as _ba
    except (Exception, SystemExit) as exc:  # noqa: BLE001 -- module absent
        summary["failed"].append(f"blender assets module unavailable: {exc}")
        return summary
    try:
        specs = _ba.plan_specs(sections, meta) or []
    except (Exception, SystemExit) as exc:  # noqa: BLE001 -- planning advisory
        summary["failed"].append(f"object planning failed: {exc}")
        return summary
    cap = max_objects()
    specs = specs[:cap] if cap else []
    summary["planned"] = [str(s.get("name") or "") for s in specs]
    if not specs:
        return summary
    try:
        entries, failures = _ba.resolve_many(specs, Path(project_dir))
    except (Exception, SystemExit) as exc:  # noqa: BLE001 -- never breaks
        summary["failed"].append(f"object resolve failed: {exc}")
        return summary
    summary["rendered"] = [str(e.get("key") or "") for e in entries
                           if e.get("key")]
    summary["failed"].extend(str(f) for f in (failures or []))
    # Accumulate this project's renders into the global, subject-indexed
    # catalog so later projects reuse them instead of re-rendering. Advisory:
    # a promotion failure must never break the build.
    try:
        summary["promoted"] = _ba.promote_many(entries)
    except (Exception, SystemExit) as exc:  # noqa: BLE001 -- advisory
        summary["failed"].append(f"catalog promotion failed: {exc}")
    return summary


def run_asset_stage(project_dir: Path | str, meta: dict | None,
                    sections: list, *, title: str = "",
                    mode: str | None = None) -> dict[str, Any]:
    """Identify-then-fetch: the asset stage gating downstream steps.

    Reads the producer plan from script front matter; ``auto`` runs one
    cheap suggestion call, ``pinned`` fetches verbatim, ``off`` skips.
    The strategy ``mode`` (``--assets`` / front matter ``assets_mode``)
    additionally allows ``manim`` (no external assets) and ``meshy`` /
    ``blender`` (which differ only downstream, in the Blender stage).
    Never raises -- returns a summary dict with ``mode``/``fetched``/
    ``failed``/``skipped`` for logging and findings.
    """
    plan = read_plan(meta)
    mode = effective_mode(meta, mode)
    if plan.get("mode") == "off":
        return {"mode": "off", "fetched": [], "failed": [],
                "skipped": "assets: off in script front matter"}
    if mode in ("manim", "off"):
        return {"mode": mode, "strategy": mode, "fetched": [], "failed": [],
                "skipped": f"assets: {mode} (no external assets)"}
    blender = _blender_step(project_dir, meta, sections)
    icons = list(plan.get("icons", []))
    photos = list(plan.get("photos", []) or [])
    videos = list(plan.get("videos", []) or [])
    auto = plan.get("mode") == "auto"
    if auto:
        suggested = suggest_queries(title, collect_brief_text(sections))
        icons = suggested["icons"][:max_icons()]
        photos = suggested["photos"][:max_photos()]
        videos = suggested["videos"][:max_videos()]

    # A brief that excludes filler/stock imagery wins over both the suggester
    # and any PHOTO:/FOOTAGE: cue an older outline already wrote into the
    # ANIM lines (those become REQUIRED shots below, which forced stock
    # photos into a lecture whose brief said "no filler").
    try:
        from .outline import _NO_STOCK

        no_stock = bool(_NO_STOCK.search(str((meta or {}).get("brief") or "")))
    except Exception:  # noqa: BLE001
        no_stock = False
    if no_stock:
        photos, videos = [], []

    # Real-shot cues the script stage wrote into the ANIM briefs
    # (``PHOTO:``/``FOOTAGE:``): fetch each and record its resolved key as
    # REQUIRED for that section, so generation can be held to using it.
    # Auto only -- an explicit pinned ``assets:`` plan is authoritative.
    required: dict[str, list[dict[str, Any]]] = {}
    cue_failures: list[dict[str, Any]] = []
    if auto and not no_stock:
        required, cue_failures = _fetch_cues(project_dir, sections)
    try:
        _freefetch.save_required(project_dir, required)
    except Exception:  # noqa: BLE001 -- requirement file is advisory
        pass

    if not icons and not photos and not videos and not required:
        return {"mode": plan.get("mode", "auto"), "strategy": mode,
                "fetched": [], "failed": cue_failures,
                "skipped": "suggester returned nothing",
                "blender": blender, "required": required}
    try:
        summary = _freefetch.fetch_assets(project_dir, icons=icons,
                                          photos=photos, videos=videos)
    except Exception as exc:  # noqa: BLE001 -- fetch never breaks a build
        return {"mode": plan.get("mode", "auto"), "strategy": mode,
                "fetched": [], "failed": [],
                "skipped": f"fetch error: {exc}", "blender": blender,
                "required": required}
    summary["mode"] = plan.get("mode", "auto")
    summary["strategy"] = mode
    summary["planned"] = {"icons": icons, "photos": photos, "videos": videos}
    summary.pop("skipped", None)
    summary["blender"] = blender
    summary["required"] = required
    if cue_failures:
        summary["failed"] = list(summary.get("failed") or []) + cue_failures
    return summary
