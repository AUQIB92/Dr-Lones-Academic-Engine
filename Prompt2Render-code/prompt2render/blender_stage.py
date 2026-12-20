"""Blender real-object stage: ``--blender`` for build/auto.

When a project's narration names a physical object the Blender kit knows
(``blender_kit`` vocabulary + ``visual_registry``), this stage renders the
missing outputs with headless Blender automatically during the build --
no manual ``needs.py --render`` step.

Anything Blender cannot produce falls back to an Iconify vector icon
fetched into the project's free-asset cache, so every real-object need
ends the stage either Blender-built or icon-backed: never silently
dropped. Priority per gap is always Blender first, Iconify second:

* gap owned by a builder + Blender exe found -> render with Blender.
  Still missing afterwards (or the render raised) -> Iconify fallback.
* gap with no owning builder, or no Blender exe -> Iconify fallback.
* Iconify search/fetch fails too -> recorded in ``failed``.

Advisory by design (mirrors ``assetplan.run_asset_stage``): never raises,
never blocks a build. A project whose script names no Blender-known
physical object ends with ``built == fallback == failed == []``.

Producer opt-out: ``blender: off`` (or ``false``/``none``) in script.md
front matter skips the stage even when ``--blender`` is passed.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any


def _apply_planner_overlay(gap_pngs: dict[str, str],
                           plans: list[dict[str, Any]],
                           subjects: dict[str, str]) -> list[dict[str, str]]:
    """Fold LLM planner decisions into the keyword gap map.

    * ``reuse`` + on-disk PNG -> drop from gaps (already covered).
    * ``fetch`` / ``build_new`` -> drop any keyword-mapped PNG for the
      phrase (no double handling) and return the subject as an extra
      Iconify fallback item (no builder owns ``build_new`` subjects yet --
      Phase A2 commissions builders for them).
    * ``none`` / ``reuse``-missing -> keyword flow unchanged.

    Returns extra fallback items: [{"phrase", "reason", "decision",
    "spec"}]. Never raises.
    """
    extras: list[dict[str, str]] = []
    try:
        for plan in plans:
            decision = plan.get("decision")
            if decision == "reuse":
                png = subjects.get(str(plan.get("asset") or ""))
                if png and png in gap_pngs:
                    del gap_pngs[png]
            elif decision == "meshy":
                phrase = str(plan.get("subject") or "").strip()
                if not phrase:
                    continue
                png = subjects.get(phrase)
                if png and png in gap_pngs:
                    del gap_pngs[png]
                reason = "planner: realistic 3D asset requested"
                extras.append({"phrase": phrase, "reason": reason,
                               "decision": decision,
                               "stem": str(plan.get("stem") or ""),
                               "spec": plan.get("spec")})
            elif decision in ("fetch", "build_new"):
                phrase = str(plan.get("subject") or "").strip()
                if not phrase:
                    continue
                png = subjects.get(phrase)
                if png and png in gap_pngs:
                    del gap_pngs[png]
                reason = ("planner: no Blender builder owns this subject yet"
                          if decision == "build_new"
                          else "planner: no fitting Blender asset")
                extras.append({"phrase": phrase, "reason": reason,
                               "decision": decision,
                               "stem": str(plan.get("stem") or ""),
                               "spec": str(plan.get("spec") or "")})
    except Exception:  # noqa: BLE001 -- advisory, never breaks
        pass
    return extras


def _fallback_phrase(project_dir: Path, phrase: str, reason: str,
                     fallback: list[dict[str, Any]],
                     failed: list[dict[str, Any]]) -> None:
    """Iconify fallback for a planner subject with no PNG. Never raises."""
    try:
        record = _iconify_fallback(project_dir, "", phrase)
        fallback.append({"png": "", "phrase": phrase,
                         "key": record.get("key"), "reason": reason})
    except Exception as exc:  # noqa: BLE001 -- per-gap isolation
        failed.append({"png": "", "phrase": phrase,
                       "error": f"{reason}; iconify: {exc}"})


def read_switch(meta: dict | None) -> str:
    """``"on"`` (default) or ``"off"`` from script front matter."""
    raw = (meta or {}).get("blender", "on")
    if raw is False or (isinstance(raw, str)
                        and raw.strip().lower() in ("off", "none", "false")):
        return "off"
    return "on"


def _iconify_fallback(project_dir: Path, png: str, phrase: str) -> dict[str, Any]:
    """Best-effort Iconify icon for a Blender gap; never raises.

    Delegates to freefetch.fallback_icon, which walks the query ladder,
    a curated keyword map, and finally a local placeholder -- so one
    obscure subject phrase can no longer fail a build.
    """
    from . import freefetch as _freefetch

    query = phrase or Path(png).stem.replace("_", " ")
    return _freefetch.fallback_icon(query, project_dir)


def _record_sections(project_dir: Path,
                     sections: dict[str, list[dict[str, Any]]]) -> None:
    """Persist per-section assignments for the scene generator. Never raises."""
    try:
        from .blender_kit import prompting as _prompting

        _prompting.save_plan(project_dir, sections)
    except Exception:  # noqa: BLE001 -- advisory, never breaks a build
        pass


def _meshy_resolve(project_dir: Path, extra: dict) -> tuple[dict | None, str]:
    """Generate (or reuse) one Meshy model and photograph it into the project.

    Lifecycle: CHECK CACHE -> GENERATE -> VALIDATE -> PREPARE (Blender
    still) -> register in the rendered-object manifest the scene
    generator reads. Returns ``(manifest_entry, "")`` on success, or
    ``(None, reason)`` -- callers degrade, this never raises.
    """
    from . import assetplan as _assetplan
    from . import blender_assets as _ba
    from . import cfg as _cfg
    from . import meshy_provider as _meshy

    subject = str(extra.get("phrase") or "").strip()
    if not subject:
        return None, "empty subject"
    _cfg.say(f"[assets] Planning visual asset: {subject}")
    _cfg.say("[assets] Provider selected: Meshy")
    raw = extra.get("spec")
    spec_dict = {"subject": subject}
    if isinstance(raw, dict):
        spec_dict.update({k: v for k, v in raw.items() if k != "subject"})
    spec = _meshy.AssetSpec.from_dict(spec_dict)
    try:
        asset = _meshy.generate(spec)
    except _meshy.MeshyError as exc:
        return None, f"{exc.kind}: {exc}"
    except Exception as exc:  # noqa: BLE001 -- provider contract is MeshyError
        return None, f"unexpected: {exc}"
    from .freefetch import safe_key as _safe_key

    still_spec = {
        "name": _safe_key(subject),
        "shape": "asset",
        "description": subject,
        "view": "three_quarter",
        "source": "meshy",
    }
    try:
        entry = _ba.register_asset_still(still_spec, project_dir,
                                         glb=asset.path,
                                         task_id=asset.task_id)
    except Exception as exc:  # noqa: BLE001 -- still prep failed
        return None, f"still-prep failed: {exc}"
    _cfg.say(f"[assets] Passing asset to Blender/Manim: {entry.get('key')} "
             f"({asset.path.name}, cached={asset.from_cache})")
    return entry, ""


def run_blender_stage(project_dir: Path | str,
                      meta: dict | None = None,
                      mode: str | None = None) -> dict[str, Any]:
    """Audit real-object needs, Blender-render gaps, Iconify-fallback rest.

    Returns a summary ``{"mode", "gaps", "built", "fallback", "failed",
    "skipped", "meshy"}`` for logging and findings. Never raises.

    ``mode`` (or front matter ``assets_mode``) selects the asset strategy:
    ``auto``/``meshy`` allow the Meshy generated-3D step (provider opt-in
    decides), ``blender`` skips it, ``manim``/``off`` also skip commission.
    Every Meshy decision degrades along
    existing asset -> Meshy -> Blender commission -> Iconify -> none,
    so the stage never fails the build over an unavailable provider.
    """
    project_dir = Path(project_dir)
    from . import assetplan as _assetplan
    from . import cfg as _cfg

    strategy = _assetplan.effective_mode(meta, mode)

    if read_switch(meta) == "off":
        return {"mode": "blender", "gaps": {}, "built": [], "fallback": [],
                "failed": [],
                "skipped": "blender: off in script front matter"}

    try:
        from .blender_kit import needs as _needs
        from .blender_kit import render_all as _render_all

        rows = _needs.audit_path(project_dir)
        subjects = _needs.blender_subjects()
    except (Exception, SystemExit) as exc:  # noqa: BLE001 -- advisory, never breaks
        return {"mode": "blender", "gaps": {}, "built": [], "fallback": [],
                "failed": [], "skipped": f"blender audit failed: {exc}"}

    # phrase gaps -> owning PNG (script-matched gaps only: unlike the
    # needs.py CLI, a build must not render the whole global catalog when
    # this project's script names nothing).
    gap_pngs: dict[str, str] = {}
    for row in rows:
        for phrase in row.get("gaps", []):
            png = subjects.get(phrase)
            if png:
                gap_pngs.setdefault(png, phrase)

    # LLM planner overlay (Phase A1): reuse/fetch/build_new decisions refine
    # the keyword gaps. Advisory -- any failure keeps the keyword result.
    planner_extras: list[dict[str, str]] = []
    planner_fallback: bool | None = None
    try:
        from .blender_kit import planner as _planner

        plan = _planner.plan_project(project_dir, meta)
        planner_fallback = bool(plan.get("fallback"))
        if not plan.get("skipped") and plan.get("plans"):
            planner_extras = _apply_planner_overlay(
                gap_pngs, plan["plans"], subjects)
    except (Exception, SystemExit):  # noqa: BLE001 -- advisory, never breaks
        pass

    # Sections that already have their still on disk. These are the ones the
    # scene generator must actually be told about (see blender_kit.prompting),
    # so the stage records them per stem alongside whatever it builds below.
    sections: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        items = []
        for phrase in (row.get("covered") or {}):
            png = subjects.get(phrase)
            if png:
                items.append({"png": png, "phrase": phrase, "source": "reuse"})
        if items:
            sections[str(row.get("stem"))] = items

    # The keyword audit only knows the hand-written vocabulary. When it finds
    # nothing, the LLM planner is the ONLY thing that can recognize a real
    # object the script names (a cryostat, a turbine, a qubit chip) -- so its
    # decisions must be honored here. Returning early on an empty keyword gap
    # map silently discarded every one of them, which is why builds that
    # needed new builders produced no Blender imagery at all.
    if not gap_pngs and not planner_extras:
        _record_sections(project_dir, sections)
        return {"mode": "blender", "gaps": {}, "built": [], "fallback": [],
                "failed": [], "skipped": "no Blender-known real objects",
                "sections": {k: len(v) for k, v in sections.items()}}

    owned: set[str] = set()
    for outputs in _needs.builders().values():
        owned.update(outputs)

    out_dir = _needs.OUT_DIR
    try:
        blender_exe = _render_all.blender_exe()
    except Exception:  # noqa: BLE001 -- no exe means all-Iconify below
        blender_exe = None

    built: list[str] = []
    fallback: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    meshy_summary: dict[str, list[str]] = {"requested": [], "generated": [],
                                           "failed": []}

    def _assign(stem: str, png: str, phrase: str, source: str) -> None:
        """Attach a usable still to its section so the generator sees it."""
        if not png or not (out_dir / png).exists():
            return
        items = sections.setdefault(str(stem), [])
        if png not in {i["png"] for i in items}:
            items.append({"png": png, "phrase": phrase, "source": source})

    def _fallback(png: str, reason: str) -> None:
        phrase = gap_pngs[png]
        try:
            record = _iconify_fallback(project_dir, png, phrase)
            fallback.append({"png": png, "phrase": phrase,
                             "key": record.get("key"), "reason": reason})
        except Exception as exc:  # noqa: BLE001 -- per-gap isolation
            failed.append({"png": png, "phrase": phrase,
                           "error": f"{reason}; iconify: {exc}"})

    renderable = sorted(p for p in gap_pngs if p in owned)
    if renderable:
        if blender_exe is None:
            for png in renderable:
                _fallback(png, "no Blender executable found")
        else:
            try:
                _needs.render_gaps(set(renderable))
            except Exception as exc:  # noqa: BLE001 -- fall back per gap
                for png in renderable:
                    _fallback(png, f"blender render failed: {exc}")
                renderable = []
            for png in renderable:
                try:
                    if (out_dir / png).exists():
                        if png not in built:
                            built.append(png)
                    else:
                        _fallback(png, "blender render did not produce file")
                except Exception as exc:  # noqa: BLE001
                    _fallback(png, f"blender output check failed: {exc}")

    for png in sorted(p for p in gap_pngs if p not in owned):
        _fallback(png, "no Blender builder owns this subject")

    for extra in planner_extras:
        # Realistic-3D requests: existing cached asset (already handled as
        # reuse by validate_plan) -> Meshy -> Blender commission -> Iconify.
        # The strategy gates provider use; failures always degrade, never
        # fail the stage.
        if extra.get("decision") == "meshy":
            meshy_summary["requested"].append(extra["phrase"])
            if strategy in ("blender", "manim", "off"):
                extra = {**extra, "decision":
                         "build_new" if strategy == "blender" else "fetch"}
                if strategy != "blender":
                    _fallback_phrase(project_dir, extra["phrase"],
                                     f"{extra['reason']}; assets: "
                                     f"{strategy} (Meshy skipped)",
                                     fallback, failed)
                    continue
            else:
                entry, reason = _meshy_resolve(project_dir, extra)
                if entry is not None:
                    meshy_summary["generated"].append(
                        str(entry.get("key") or ""))
                    continue
                if strategy == "meshy":
                    _cfg.warn(f"Meshy requested but unavailable for "
                              f"{extra['phrase']!r}: {reason}; degrading")
                meshy_summary["failed"].append(f"{extra['phrase']}: {reason}")
                extra = {**extra, "decision": "build_new"}
        # Phase A2: novel subjects get one commission attempt (needs a
        # Blender executable) before degrading to the Iconify fallback.
        if extra.get("decision") == "build_new":
            if strategy in ("manim", "off"):
                _fallback_phrase(
                    project_dir, extra["phrase"],
                    f"{extra['reason']}; assets: {strategy} "
                    "(Blender commission skipped)", fallback, failed)
                continue
            spec = extra.get("spec")
            if isinstance(spec, dict):  # degraded Meshy spec: keep as prose
                spec = (f"{spec.get('purpose') or ''} "
                        f"{spec.get('style') or ''} "
                        f"{spec.get('manim_role') or ''}").strip() or None
            try:
                from .blender_kit import builder_gen as _gen

                result = _gen.commission(extra["phrase"], spec or None)
            except (Exception, SystemExit) as exc:  # noqa: BLE001 -- advisory
                result = {"ok": False, "error": str(exc)}
            if result.get("ok"):
                for png in result.get("pngs", []) or []:
                    if png not in built:
                        built.append(png)
                    _assign(extra.get("stem") or "", png,
                            extra["phrase"], "commissioned")
                continue
            _fallback_phrase(
                project_dir, extra["phrase"],
                f"{extra['reason']}; commission: "
                f"{result.get('error', 'failed')}",
                fallback, failed)
            continue
        _fallback_phrase(project_dir, extra["phrase"], extra["reason"],
                         fallback, failed)

    # Anything this run rendered for a script-named gap belongs to whichever
    # section named it; record it so the generator can reference the still.
    for png, phrase in gap_pngs.items():
        for stem, items in sections.items():
            if any(i.get("phrase") == phrase for i in items):
                _assign(stem, png, phrase, "built")

    _record_sections(project_dir, sections)

    return {"mode": "blender",
            "gaps": dict(gap_pngs),
            "built": sorted(built),
            "fallback": fallback,
            "failed": failed,
            "meshy": meshy_summary,
            "strategy": strategy,
            "planner_fallback": planner_fallback,
            "planner_extras": [e["phrase"] for e in planner_extras],
            "sections": {k: len(v) for k, v in sections.items()},
            "skipped": None}
