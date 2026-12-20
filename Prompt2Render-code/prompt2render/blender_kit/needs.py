"""needs.py -- decide which real-object images a video requires, then Blender-generate them.

Decision point (same match discipline as the harness's
``planner_visual_requirements`` plugin, which runs after ``scene_plan`` +
``pedagogy_verified``): per script.md section, tokenize ``ANIM`` +
narration, match the blender_kit subject vocabulary, resolve via
``visual_registry.resolve()``, keep confidence >= 0.5. A section
"requires" a real-object image when its own brief/narration names a
physical object the registry knows as a Blender asset.

Covered = resolves to a ``type: image`` asset under ``assets/blender/``.
Gap = names the physical object but nothing Blender-backed resolves
(or the PNG is missing from disk). Gaps are what ``--render`` fixes:
it runs the owning ``build_*.py`` headless under Blender and registers
any new outputs -- so generation is driven by the decision, never by
guesswork, and Manim freehand is never asked to fake photoreal steel.

Usage:
    python prompt2render/blender_kit/needs.py euler-buckling            # audit table
    python prompt2render/blender_kit/needs.py euler-buckling --strict   # exit 1 on gaps (pre-build gate)
    python prompt2render/blender_kit/needs.py euler-buckling --render   # audit + Blender-build gaps + register
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

KIT_DIR = Path(__file__).resolve().parent
ROOT = KIT_DIR.parent.parent
OUT_DIR = ROOT / "prompt2render" / "visual_registry" / "assets" / "blender"
REGISTRY_JSON = ROOT / "prompt2render" / "visual_registry" / "registry.json"

MIN_CONFIDENCE = 0.5

# Builder script -> PNG outputs it produces. The single source of truth
# for "which builder owns which real object"; --render uses it to build
# exactly the gaps instead of re-rendering the world.
BUILDERS: dict[str, list[str]] = {
    "build_column.py": ["column_steel_straight.png", "column_steel_buckled.png"],
    "build_supports.py": ["support_pin.png", "support_fixed.png", "platen.png"],
    "build_imperfect.py": ["column_imperfect.png"],
    "build_plate_shell.py": ["plate_buckled.png", "shell_buckled.png"],
}


def builders() -> dict[str, list[str]]:
    """Hand-written BUILDERS plus commissioned (generated) ones.

    Generated builders live in ``generated.json`` (see ``builder_gen``);
    a corrupt sidecar degrades to hand-only rather than breaking the
    audit. Never raises.
    """
    merged = dict(BUILDERS)
    try:
        from prompt2render.blender_kit import builder_gen as _gen

        for script, outputs in _gen.load_generated().get("scripts", {}).items():
            if script not in merged and isinstance(outputs, list):
                merged[script] = [str(o) for o in outputs]
    except Exception:
        pass
    return merged


def generated_meta() -> dict[str, dict]:
    """png -> {id, subjects, actions, tags} for commissioned builders."""
    try:
        from prompt2render.blender_kit import builder_gen as _gen

        meta = _gen.load_generated().get("meta", {})
        return meta if isinstance(meta, dict) else {}
    except Exception:
        return {}

# Output PNG -> registry subjects/actions for newly registered entries.
OUTPUT_META: dict[str, dict] = {
    "column_steel_straight.png": {
        "id": "column_steel_straight",
        "subjects": ["steel column", "slender column", "compression member"],
        "actions": ["compress", "reveal", "support"],
        "tags": ["column", "steel_column", "compression", "pinned_pinned", "straight", "buckling"],
    },
    "column_steel_buckled.png": {
        "id": "column_steel_buckled",
        "subjects": ["buckled column", "first eigenmode", "column failure"],
        "actions": ["buckle", "bend", "reveal"],
        "tags": ["column", "steel_column", "buckled", "eigenmode", "first_mode", "buckling", "instability"],
    },
    "support_pin.png": {
        "id": "support_pin",
        "subjects": ["pin support", "hinged support", "pinned end"],
        "actions": ["support", "reveal"],
        "tags": ["support", "pin", "pinned", "hinge", "boundary_condition", "column_base"],
    },
    "support_fixed.png": {
        "id": "support_fixed",
        "subjects": ["fixed support", "clamp", "fixed end"],
        "actions": ["support", "clamp", "reveal"],
        "tags": ["support", "fixed", "clamp", "cantilever", "boundary_condition", "column_base"],
    },
    "platen.png": {
        "id": "loading_platen",
        "subjects": ["loading platen", "press plate", "axial load"],
        "actions": ["compress", "load", "reveal"],
        "tags": ["platen", "loading", "compression", "press", "axial_load"],
    },
    "column_imperfect.png": {
        "id": "column_imperfect",
        "subjects": ["imperfect column", "crooked column", "eccentric loading"],
        "actions": ["bend", "reveal", "demonstrate"],
        "tags": ["column", "imperfect", "crooked", "eccentric", "p_delta", "imperfection", "buckling"],
    },
    "plate_buckled.png": {
        "id": "plate_buckled",
        "subjects": ["buckled plate", "thin plate", "plate buckling"],
        "actions": ["buckle", "reveal", "demonstrate"],
        "tags": ["plate", "thin_plate", "buckled", "ripple", "2d_buckling", "post_buckling"],
    },
    "shell_buckled.png": {
        "id": "shell_buckled",
        "subjects": ["buckled shell", "cylindrical shell", "shell buckling"],
        "actions": ["buckle", "collapse", "reveal"],
        "tags": ["shell", "cylinder", "cylindrical_shell", "dimpled", "snap_through", "buckling",
                 "imperfection_sensitive"],
    },
}


def blender_subjects() -> dict[str, str]:
    """subject phrase -> owning PNG, for registry specs backed by Blender output."""
    sys.path.insert(0, str(ROOT))
    from prompt2render.visual_registry.registry import AssetRegistry

    mapping: dict[str, str] = {}
    for spec in AssetRegistry().load().list():
        path = str(getattr(spec, "path", "") or "")
        if spec.type == "image" and "assets/blender/" in path.replace("\\", "/"):
            png = path.replace("\\", "/").split("assets/blender/")[-1]
            for subject in spec.subjects:
                mapping.setdefault(subject, png)
    # Fold in known-but-unregistered outputs so gaps still map to builders.
    for png, meta in OUTPUT_META.items():
        for subject in meta["subjects"]:
            mapping.setdefault(subject, png)
    # Fold in commissioned builders (registered or not).
    for png, meta in generated_meta().items():
        if isinstance(meta, dict):
            for subject in meta.get("subjects", []) or []:
                mapping.setdefault(str(subject), png)
    return mapping


def audit(slug: str):
    """Audit a project by slug (CLI entry point; see audit_path)."""
    sys.path.insert(0, str(ROOT))
    from prompt2render import cfg

    return audit_path(cfg.project_dir(slug))


def audit_path(project_dir: Path | str) -> list[dict]:
    """Audit an already-resolved project directory.

    Same row shape as audit(): [{"stem", "title", "covered", "gaps"}].
    Import-safe so pipeline stages (e.g. --blender) can reuse the audit
    without going through slug lookup or subprocesses.
    """
    sys.path.insert(0, str(ROOT))
    from prompt2render import project
    from prompt2render.visual_registry import resolve
    from prompt2render.visual_registry._text import tokenize

    script = project.parse_script(Path(project_dir) / "script.md")
    subjects = blender_subjects()

    rows = []
    for sec in script.sections:
        words = tokenize(f"{sec.anim} {sec.narration}")
        covered: dict[str, str] = {}
        gaps: list[str] = []
        for phrase, png in sorted(subjects.items()):
            phrase_words = tokenize(phrase)
            if not phrase_words or not phrase_words <= words:
                continue
            res = resolve(phrase)
            if (res.resolved and res.confidence >= MIN_CONFIDENCE
                    and (res.adapter or "") == "image"
                    and (OUT_DIR / png).exists()):
                covered[phrase] = res.asset_id or png
            else:
                gaps.append(phrase)
        rows.append({"stem": sec.stem, "title": sec.title,
                     "covered": covered, "gaps": gaps})
    return rows


def print_report(rows) -> int:
    total_gaps = 0
    for row in rows:
        cov = ", ".join(sorted(set(row["covered"].values()))) or "-"
        gap = ", ".join(row["gaps"]) or "-"
        total_gaps += len(row["gaps"])
        print(f"Sec {row['stem']} {row['title']}\n"
              f"  Blender-required (covered): {cov}\n"
              f"  Blender-required (gap)    : {gap}")
    print(f"\n{len(rows)} sections, {total_gaps} gap(s)")
    return total_gaps


def entry_for(png: str) -> dict:
    meta = OUTPUT_META[png]
    return {
        "id": meta["id"],
        "type": "image",
        "path": f"assets/blender/{png}",
        "semantic_tags": meta["tags"],
        "subjects": meta["subjects"],
        "actions": meta["actions"],
        "style": "photorealistic",
        "duration": None,
        "loop": False,
        "supports": {"transparent_background": True, "scaling": True, "rotation": True,
                     "color_override": False, "animation": False, "position": True},
        "domains": ["engineering", "mechanics"],
        "adapter": "image",
        "quality": {"visual_quality": 0.9, "reliability": 0.99},
        "license": {"type": "original", "source": "prompt2render/blender_kit",
                    "creator": "prompt2render", "attribution_required": False},
    }


def render_gaps(gap_pngs: set[str]) -> bool:
    """Run owning builders headless under Blender; register new outputs."""
    sys.path.insert(0, str(ROOT))
    from prompt2render.blender_kit.render_all import blender_exe
    from prompt2render.visual_registry.validation import validate_entry

    exe = blender_exe()
    if exe is None:
        print("[needs] no Blender found -- cannot render gaps", flush=True)
        return False
    todo = {s: o for s, o in builders().items() if set(o) & gap_pngs}
    if not todo:
        print("[needs] no builder owns the gaps; add one under blender_kit/", flush=True)
        return False
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for script, outputs in todo.items():
        cmd = [str(exe), "--background", "--python", str(KIT_DIR / script),
               "--", str(OUT_DIR)]
        print(f"[needs] {' '.join(cmd)}", flush=True)
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=900)
        if proc.returncode != 0:
            print(f"[needs] FAILED {script}:\n{(proc.stderr or '')[-2000:]}", flush=True)
            return False
    # Register outputs that now exist on disk but lack a catalog entry.
    data = json.loads(REGISTRY_JSON.read_text(encoding="utf-8"))
    have_ids = {a.get("id") for a in data.get("assets", [])}
    added = []
    for script, outputs in todo.items():
        for png in outputs:
            meta = OUTPUT_META.get(png)
            if not meta or meta["id"] in have_ids:
                continue
            if not (OUT_DIR / png).exists():
                print(f"[needs] builder ran but {png} missing -- skipped", flush=True)
                continue
            entry = entry_for(png)
            errors = validate_entry(entry)
            if errors:
                print(f"[needs] entry for {png} invalid: {errors}", flush=True)
                continue
            data["assets"].append(entry)
            have_ids.add(meta["id"])
            added.append(meta["id"])
    if added:
        REGISTRY_JSON.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        print(f"[needs] registered: {', '.join(added)}", flush=True)
    return True


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip().splitlines()[0])
        print("usage: needs.py <slug> [--strict] [--render]")
        return 2
    slug = argv[0]
    rows = audit(slug)
    gap_pngs: set[str] = set()
    subjects = blender_subjects()
    for row in rows:
        for phrase in row["gaps"]:
            gap_pngs.add(subjects[phrase])
    # A gap also counts when the owning PNG is simply missing from disk.
    for png in set(subjects.values()):
        if not (OUT_DIR / png).exists():
            gap_pngs.add(png)
    total_gaps = print_report(rows)
    missing_files = sorted(p for p in gap_pngs if not (OUT_DIR / p).exists())
    if missing_files:
        print(f"missing PNGs: {', '.join(missing_files)}")
    if "--render" in argv and (total_gaps or missing_files):
        if not render_gaps(gap_pngs):
            return 1
        rows = audit(slug)
        total_gaps = print_report(rows)
    if "--strict" in argv and (total_gaps or missing_files):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
