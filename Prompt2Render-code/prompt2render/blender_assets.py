"""Registry of Blender-rendered object images, and what a video needs.

The workflow this exists for: Blender renders **one realistic still** of a
physical thing (a gear, a heart, a CPU die), and **Manim animates it** --
moving it, arrowing it, labelling it, putting equations beside it. Manim is
precise at animation and weak at realistic form; Blender is the reverse. One
raytraced frame each, instead of a thousand-frame photoreal section that costs
twenty minutes per section on CPU.

Two stores, because they answer two different questions:

``build/assets/blender/manifest.json`` (per project)
    Which objects does *this* video use, and where is each file. Generated
    Manim scenes reference entries by ``key`` -- never by a path they invent.

The global content-addressed store (``visual_registry/.cache``)
    "Have we already rendered this exact object?" A spec hash decides it, so a
    later video asking for the same brass gear in the same view gets an
    instant file copy and **no Blender run at all**. This is the part that
    makes the assets accumulate into a library across projects.

The hash covers the spec *and* the toolchain (``blenderkit.py`` + this
renderer's source + the Blender version), so a change that would alter the
image invalidates the cache, and a change that would not leaves it intact.

Rendering happens here, in the pre-generation asset stage -- never inside an
object adapter's ``create()``. ``create()`` also runs in-process during every
generation smoke test, where subprocess work is explicitly forbidden
(docs/EXTENSIBILITY.md 3.1).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
from functools import lru_cache
from pathlib import Path
from typing import Any

from . import cfg

#: Manifest ``kind`` for these entries.
KIND = "blender_object"
MANIFEST_NAME = "manifest.json"

#: Files whose bytes define how a spec turns into pixels. Editing either
#: invalidates cached renders whose output would genuinely differ.
_TOOLCHAIN_FILES = ("blenderkit.py", "renderers/blender.py")


# --------------------------------------------------------------- the spec ---

def normalize(spec: dict) -> dict:
    """Canonical form of an object spec: what the cache key is computed from.

    Ordered and defaulted deliberately, so two callers asking for the same
    picture in slightly different words get the same key and one render.
    """
    shape = str(spec.get("shape") or spec.get("kind") or "").strip().lower()
    view = str(spec.get("view") or "three_quarter").strip().lower()
    material = str(spec.get("material") or "").strip().lower()
    params = spec.get("params") if isinstance(spec.get("params"), dict) else {}
    return {
        "shape": shape,
        "view": view,
        "material": material,
        "transparent": bool(spec.get("transparent", True)),
        "size": int(spec.get("size") or cfg.env_int("P2R_BLENDER_STILL_SIZE",
                                                    1024)),
        "samples": int(spec.get("samples") or cfg.blender_samples(
            str(spec.get("quality") or "preview"))),
        "engine": str(spec.get("engine") or cfg.blender_engine()),
        "params": {k: params[k] for k in sorted(params)},
        "description": str(spec.get("description") or "").strip().lower(),
        # Fetched-model provenance: the bytes of the source GLB are part of
        # the cache identity (empty for procedurally drawn specs).
        "model": str(spec.get("model") or ""),
    }


def _toolchain_stamp() -> str:
    """Hash of the code that produces the image, so the cache cannot lie.

    A Blender-shape fix must not be served from a cache entry rendered by the
    old code; a documentation edit must not throw away every good render.
    """
    digest = hashlib.sha256()
    for rel in _TOOLCHAIN_FILES:
        path = cfg.ROOT / "prompt2render" / Path(rel)
        try:
            digest.update(path.read_bytes())
        except OSError:
            digest.update(f"missing:{rel}".encode())
    digest.update((cfg.blender_version() or "no-blender").encode())
    return digest.hexdigest()[:12]


def spec_key(spec: dict) -> str:
    """Stable manifest key for an object spec: ``blender:<name>:<hash8>``."""
    from .freefetch import safe_key

    norm = normalize(spec)
    payload = json.dumps({"v": 1, "spec": norm, "tool": _toolchain_stamp()},
                         sort_keys=True).encode("utf-8")
    name = safe_key(str(spec.get("name") or norm["shape"] or "object"))
    return f"blender:{name}:{hashlib.sha256(payload).hexdigest()[:8]}"


# ------------------------------------------------------------- the stores ---

def assets_dir(project_dir: Path) -> Path:
    return Path(project_dir) / "build" / "assets" / "blender"


def manifest_path(project_dir: Path) -> Path:
    return assets_dir(project_dir) / MANIFEST_NAME


def load_manifest(project_dir: Path) -> dict[str, Any]:
    path = manifest_path(project_dir)
    if not path.is_file():
        return {"version": 1, "assets": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"version": 1, "assets": {}}
    if not isinstance(data, dict):
        return {"version": 1, "assets": {}}
    data.setdefault("version", 1)
    if not isinstance(data.get("assets"), dict):
        data["assets"] = {}
    return data


def save_manifest(project_dir: Path, manifest: dict[str, Any]) -> Path:
    path = manifest_path(project_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.part")
    tmp.write_text(json.dumps(manifest, indent=2, sort_keys=True),
                   encoding="utf-8")
    tmp.replace(path)
    return path


def global_dir() -> Path:
    """Cross-project object library, beside the visual-registry cache."""
    from .visual_registry import cache as _cache

    root = _cache.get_cache_dir() / "blender"
    root.mkdir(parents=True, exist_ok=True)
    return root


def global_lookup(key: str) -> Path | None:
    """An already-rendered image for this exact spec, from any project."""
    from .freefetch import safe_key

    candidate = global_dir() / f"{safe_key(key)}.png"
    if candidate.is_file() and candidate.stat().st_size > 1024:
        return candidate
    return None


def global_store(key: str, png: Path) -> Path:
    from .freefetch import safe_key

    target = global_dir() / f"{safe_key(key)}.png"
    if not target.is_file():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(png, target)
    return target


# ------------------------------------------------------------- resolution ---

def render_spec(spec: dict) -> dict:
    """Render (or reuse) one object image; return the manifest entry.

    Cache order is deliberate: the global library first, because a hit there
    costs a file copy, and only then Blender, which costs a render.
    """
    from .renderers.blender import render_object_still

    key = spec_key(spec)
    norm = normalize(spec)
    stamp = _toolchain_stamp()
    cached = global_lookup(key)
    if cached is not None and not spec.get("force"):
        return {"key": key, "kind": KIND, "name": str(spec.get("name") or ""),
                "file": str(cached), "spec": norm, "toolchain": stamp,
                "bytes": cached.stat().st_size, "source": "blender-cache",
                "reused_at": time.strftime("%Y-%m-%dT%H:%M:%S")}

    import tempfile

    with tempfile.TemporaryDirectory(prefix="p2r-blender-still-") as tmp:
        out = Path(tmp) / "object.png"
        result = render_object_still({**spec, **norm}, out)
        if not result.ok:
            raise RuntimeError("; ".join(result.errors)
                               or result.fallback_reason
                               or "blender still failed")
        stored = global_store(key, out)
    return {"key": key, "kind": KIND, "name": str(spec.get("name") or ""),
            "file": str(stored), "spec": norm, "toolchain": stamp,
            "bytes": stored.stat().st_size, "source": "blender-render",
            "warnings": list(result.warnings)[:6],
            "render_s": round(result.render_time_s, 2),
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%S")}


def resolve(spec: dict, project_dir: Path, *, force: bool = False) -> dict:
    """Ensure the object exists and is registered in this project.

    The project copy is a hard link when the filesystem supports it and a copy
    otherwise, so a project's assets survive a global-cache clear.
    """
    entry = render_spec({**spec, "force": bool(force or spec.get("force"))})
    key = entry["key"]
    manifest = load_manifest(project_dir)
    existing = manifest["assets"].get(key)
    if (existing and existing.get("toolchain") == entry["toolchain"]
            and Path(str(existing.get("file", ""))).is_file()
            and not force):
        return existing

    from .freefetch import safe_key

    dest = assets_dir(project_dir) / f"{safe_key(key)}.png"
    dest.parent.mkdir(parents=True, exist_ok=True)
    source = Path(entry["file"])
    if dest.exists() or not _link_or_copy(source, dest):
        if not dest.is_file():
            raise RuntimeError(f"could not place the rendered image at {dest}")
    record = {k: v for k, v in entry.items() if k != "warnings"}
    record["file"] = str(dest.resolve())
    manifest["assets"][key] = record
    save_manifest(project_dir, manifest)
    return record


def register_asset_still(spec: dict, project_dir: Path, *, glb: Path | str,
                         task_id: str = "") -> dict:
    """Photograph a fetched 3D model (e.g. a Meshy GLB) into this project.

    The model's bytes join the cache identity (``normalize()["model"]``),
    so the same subject from a regenerated model is a different entry.
    The still is registered under the same manifest the scene generator
    reads: Manim animates the image; the raw model is recorded beside it.
    Raises on render failure -- the caller degrades (icon fallback).
    """
    from .renderers.blender import render_asset_still
    from .freefetch import safe_key

    glb = Path(glb)
    if not glb.is_file():
        raise RuntimeError(f"fetched model not found: {glb}")
    model_sha = hashlib.sha256(glb.read_bytes()).hexdigest()[:16]
    full = {**spec, "model": model_sha}
    norm = normalize(full)
    key = spec_key(full)
    stamp = _toolchain_stamp()
    project_dir = Path(project_dir)
    manifest = load_manifest(project_dir)
    existing = manifest["assets"].get(key)
    if (existing and existing.get("toolchain") == stamp
            and Path(str(existing.get("file", ""))).is_file()):
        return existing

    dest = assets_dir(project_dir) / f"{safe_key(key)}.png"
    result = render_asset_still(glb, dest, full)
    if not result.ok:
        raise RuntimeError("; ".join(result.errors)
                           or result.fallback_reason
                           or "asset still render failed")
    record = {
        "key": key,
        "kind": KIND,
        "name": str(spec.get("name") or ""),
        "file": str(dest.resolve()),
        "spec": norm,
        "toolchain": stamp,
        "bytes": dest.stat().st_size,
        "source": "meshy" if task_id or "meshy" in str(spec.get("source", ""))
        else "asset-import",
        "model_file": str(glb.resolve()),
        "model_sha256": model_sha,
        "task_id": task_id,
        "warnings": list(result.warnings)[:6],
        "render_s": round(result.render_time_s, 2),
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    manifest["assets"][key] = record
    save_manifest(project_dir, manifest)
    return record


def _link_or_copy(src: Path, dst: Path) -> bool:
    try:
        os.link(src, dst)
        return True
    except OSError:
        try:
            shutil.copy2(src, dst)
            return True
        except OSError:
            return False


def resolve_many(specs: list[dict], project_dir: Path,
                 *, force: bool = False) -> tuple[list[dict], list[str]]:
    """Resolve a batch, never raising: one bad object must not lose the video.

    Returns ``(entries, failures)``; a failure degrades the section to
    Manim-drawn shapes rather than aborting the build.
    """
    entries: list[dict] = []
    failures: list[str] = []
    for spec in specs:
        try:
            entries.append(resolve(spec, project_dir, force=force))
        except Exception as exc:
            name = str(spec.get("name") or spec.get("shape") or "?")
            failures.append(f"{name}: {str(exc)[:300]}")
            cfg.warn(f"blender object {name!r} unavailable — the section "
                     "falls back to drawn shapes")
    return entries, failures


# ------------------------------------------------- global catalog promotion ---

def catalog_dir() -> Path:
    """The repo-global, browsable Blender catalog (reused across projects).

    Distinct from :func:`global_dir`: that is a content-addressed blob store
    keyed by an exact spec hash; this is the subject-indexed catalog that
    ``needs.blender_subjects()`` and the visual_registry resolver read, so a
    later project can reuse an object it describes rather than reproducing
    the identical spec.
    """
    return cfg.ROOT / "prompt2render" / "visual_registry" / "assets" / "blender"


def catalog_registry_path() -> Path:
    return cfg.ROOT / "prompt2render" / "visual_registry" / "registry.json"


def _catalog_subjects(entry: dict) -> list[str]:
    """Retrievable noun phrases for one rendered object (description, name)."""
    spec = entry.get("spec") or {}
    out: list[str] = []
    for value in (spec.get("description"), entry.get("name")):
        phrase = " ".join(str(value or "").strip().lower().split())
        if phrase and phrase not in out:
            out.append(phrase)
    return out


def _catalog_tags(entry: dict) -> list[str]:
    spec = entry.get("spec") or {}
    tags: set[str] = set()
    for phrase in _catalog_subjects(entry):
        tags.update(phrase.replace("-", " ").split())
    shape = " ".join(str(spec.get("shape") or "").strip().lower().split())
    if shape:
        tags.add(shape)
    tags.update({"blender", "generated"})
    return sorted(t for t in tags if t)


def catalog_entry(entry: dict) -> dict:
    """Registry.json entry for a rendered object, id derived from its subject."""
    from .freefetch import safe_key

    spec = entry.get("spec") or {}
    base = (str(entry.get("name") or "").strip()
            or str(spec.get("description") or "").strip()
            or str(spec.get("shape") or "object").strip())
    asset_id = safe_key(base)
    return {
        "id": asset_id,
        "type": "image",
        "path": f"assets/blender/{asset_id}.png",
        "semantic_tags": _catalog_tags(entry),
        "subjects": _catalog_subjects(entry),
        "actions": ["reveal", "demonstrate"],
        "style": "photorealistic",
        "duration": None,
        "loop": False,
        "supports": {"transparent_background": True, "scaling": True,
                     "rotation": True, "color_override": False,
                     "animation": False, "position": True},
        "domains": ["general"],
        "adapter": "image",
        "quality": {"visual_quality": 0.85, "reliability": 0.9},
        "license": {"type": "original",
                    "source": "prompt2render/blender_assets",
                    "creator": "prompt2render",
                    "attribution_required": False},
    }


def promote_to_catalog(entry: dict) -> dict | None:
    """Copy one rendered object into the global catalog; register it.

    Idempotent by derived id: an id already present in ``registry.json`` is
    left untouched, so re-running a build never duplicates entries and never
    clobbers a hand-curated asset. Returns the new registry entry, or ``None``
    when nothing was added. Never raises.
    """
    src = Path(str(entry.get("file") or ""))
    if not src.is_file() or src.stat().st_size <= 1024:
        return None

    reg_path = catalog_registry_path()
    try:
        data = json.loads(reg_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    assets = data.setdefault("assets", [])
    if not isinstance(assets, list):
        return None

    record = catalog_entry(entry)
    asset_id = record["id"]
    if any(isinstance(a, dict) and a.get("id") == asset_id for a in assets):
        return None

    from .visual_registry.validation import validate_entry

    errors = validate_entry(record)
    if errors:
        cfg.warn(f"blender catalog: {asset_id} invalid: {'; '.join(errors)}")
        return None

    dest = catalog_dir() / f"{asset_id}.png"
    if not dest.is_file():
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not _link_or_copy(src, dest):
            return None

    assets.append(record)
    tmp = reg_path.with_suffix(".json.part")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    tmp.replace(reg_path)
    return record


def promote_many(entries: list[dict]) -> list[str]:
    """Promote a batch into the global catalog; never raises."""
    promoted: list[str] = []
    for entry in entries or []:
        try:
            record = promote_to_catalog(entry)
            if record:
                promoted.append(record["id"])
        except Exception as exc:  # noqa: BLE001 -- one bad object must not break
            cfg.warn(f"blender catalog promotion failed: {exc}")
    return promoted


# ------------------------------------------------- adapter-side discovery ---

def locate_manifest() -> Path | None:
    """Find this project's Blender manifest from inside a render subprocess.

    ``P2R_PROJECT_DIR`` (set by ``visuals.manim_scene`` when spawning Manim)
    wins; otherwise walk up from the cwd. Mirrors
    ``objects.domains.media.locate_manifest`` because a generated scene has no
    other way to know where its assets live.
    """
    override = os.environ.get("P2R_PROJECT_DIR", "").strip()
    if override:
        candidate = Path(override) / "build" / "assets" / "blender" / MANIFEST_NAME
        if candidate.is_file():
            return candidate
    current = Path.cwd().resolve()
    for base in (current, *current.parents):
        candidate = base / "build" / "assets" / "blender" / MANIFEST_NAME
        if candidate.is_file():
            return candidate
    return None


def read_manifest() -> dict[str, Any]:
    path = locate_manifest()
    if path is None:
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    assets = data.get("assets") if isinstance(data, dict) else None
    return assets if isinstance(assets, dict) else {}


# ------------------------------------------------------------- the prompt ---

def prompt_block(project_dir: Path) -> str:
    """The registered objects a generated Manim scene may reference."""
    assets = load_manifest(project_dir).get("assets") or {}
    if not assets:
        return ""
    lines = [
        "",
        "REGISTERED 3D OBJECT IMAGES (rendered by Blender, animate these in Manim):",
        "Use build_object(\"BlenderObject\", key=..., size=...) with these exact",
        "keys -- never invent a key or a file path. Each is a transparent PNG of",
        "one real 3D object: move, scale, rotate and label it with normal Manim.",
    ]
    for key in sorted(assets):
        entry = assets[key] or {}
        spec = entry.get("spec") or {}
        description = str(spec.get("description") or entry.get("name") or "")
        lines.append(f"  - {key}  [{spec.get('shape', '?')} "
                     f"{spec.get('view', '')}] {description[:90]}".rstrip())
    return "\n".join(lines)


# --------------------------------------------------- what needs an image? ---

#: Physical subjects whose *appearance* carries meaning, so a realistic render
#: beats a diagram. Keyed on the noun, valued with the Blender shape and a
#: default view. This is a routing table, not an ontology: an unmapped subject
#: simply stays with Manim, which is the safe default.
REAL_OBJECTS: dict[str, tuple[str, str]] = {
    # engineering / mechanisms
    "gear": ("gear", "three_quarter"), "gears": ("gear", "three_quarter"),
    "cog": ("gear", "three_quarter"),
    # "front" looked at the gear builder's disc edge-on and delivered a
    # toothed sliver, which is the same lie as a ball called a star: the
    # asset must look like the object from the view it is rendered in.
    "sprocket": ("sprocket", "three_quarter"),
    "pinion": ("pinion", "three_quarter"),
    # Subjects that were routed here as a *different* object and are gone:
    # gearbox/engine/camshaft/crankshaft -> one cylinder or one gear,
    # turbine -> cylinder, bridge/truss -> box, robot -> cube, heatsink ->
    # chip lid, satellite -> box, "black hole"/rocket/spacecraft -> sphere or
    # cone. Each delivered a shape whose defining feature (cams, blades,
    # spans, panels, an event horizon) was absent, which is the same lie as
    # the ball served under the name "star"; an unmapped subject stays with
    # Manim, which is the safe default.
    "piston": ("cylinder", "side"), "actuator": ("cylinder", "side"),
    "bearing": ("torus", "iso"),
    # computing hardware
    "cpu": ("chip", "iso"), "processor": ("chip", "iso"),
    "microchip": ("die", "top"),
    "ram": ("ram", "three_quarter"), "memory module": ("memory", "iso"),
    "cache": ("cache", "iso"), "register file": ("register", "front"),
    "server": ("server", "three_quarter"), "rack": ("rack", "side"),
    "hard drive": ("box", "iso"),
    "motherboard": ("motherboard", "top"), "transistor": ("transistor", "iso"),
    # science / environment
    # Anatomy/biology subjects (heart, brain, cell, molecule, dna, virus...)
    # are deliberately NOT here: a primitive stand-in (a sphere or torus) does
    # not look like the real organ, so the asset stage must not fabricate one.
    # See MODELED_SUBJECTS -- those route to a commissioned Blender builder.
    "planet": ("planet", "three_quarter"), "earth": ("planet", "three_quarter"),
    "mars": ("planet", "three_quarter"), "moon": ("sphere", "front"),
    "star": ("star", "front"), "asteroid": ("sphere", "iso"),
}

#: Subjects whose shape is not their own name, with the reason that shape
#: still *is* the object rather than a stand-in for it. Every other subject
#: here must name its own modelled shape. The rule exists because the value
#: was once taken on trust: "star" pointed at the sphere primitive, nothing
#: recorded the claim, and a blue ball was delivered as a star. A subject that
#: cannot be declared honestly is removed, not declared anyway -- see the note
#: in :data:`REAL_OBJECTS`.
HONEST_SHAPES: dict[str, str] = {
    "gears": "the plural of gear",
    "cog": "a cog is a gear",
    "actuator": "a linear actuator is a cylinder with a rod",
    "piston": "a piston crown and skirt are a cylinder; the rod is the detail",
    "bearing": "a bearing race is a ring, which is what the torus draws",
    "cpu": "a CPU *is* a chip package; the chip builder draws that package",
    "processor": "a processor is a chip package",
    "microchip": "a microchip is a die in a package",
    "memory module": "a module is the RAM stick the ram builder draws",
    "register file": "a register file is chip geometry at register scale",
    "hard drive": "a 3.5-inch drive is a flat box; the platters are inside it",
    "earth": "Earth is a planet",
    "mars": "Mars is a planet",
    "moon": "a moon is a sphere; craters are surface detail, not form",
    "asteroid": "an asteroid is a lumpy sphere, not a different form",
}

#: Subjects whose real geometry *is* the lesson, so a primitive stand-in
#: (sphere/torus/...) would teach the wrong shape. Kept out of
#: :data:`REAL_OBJECTS` on purpose; ``blender_kit.planner`` routes these to a
#: commissioned builder (``build_new``) or Meshy, and the ``builder_gen`` LLM
#: writes actual Blender geometry -- the same path that produced the real
#: server-rack / robotic-arm / qubit-chip stills. Falls back to a fetched
#: icon/photo when commissioning is unavailable.
MODELED_SUBJECTS = (
    "heart", "brain", "liver", "kidney", "lungs", "stomach",
    "cell", "neuron", "molecule", "protein", "dna", "virus",
)

#: Subjects that must stay in Manim: their value is the notation, not the form.
DIAGRAM_HINTS = (
    "equation", "formula", "derivation", "proof", "graph", "chart", "table",
    "pseudocode", "algorithm", "flowchart", "state machine", "truth table",
    "circuit diagram", "free body diagram", "plot", "histogram",
    # A topology is a drawing of how things connect -- the shape *is* the
    # notation, so a photoreal object teaches nothing the diagram does not.
    # Without this, "star topology" asked Blender for a star, which is how a
    # real JKSSB lesson ended up with a photoreal star in its asset set.
    "topology", "network diagram", "block diagram", "schematic",
    "wiring diagram", "architecture diagram",
)

#: Subjects whose name appears inside a longer word that is still that subject.
#: A word boundary is the right default -- it is what stops "start" matching
#: "star" and "program" matching "ram" -- but there is no boundary inside
#: "DRAM", and DRAM *is* RAM. Kept explicit and tiny on purpose: every entry
#: here is a decision that the longer word names the same physical object.
_SUBJECT_COMPOUNDS: dict[str, tuple[str, ...]] = {
    "ram": ("dram", "sdram", "vram", "gddr"),
    "chip": ("microchip", "chipset"),
    "board": ("motherboard", "mainboard"),
}


@lru_cache(maxsize=None)
def _subject_pattern(noun: str) -> "re.Pattern[str]":
    """A whole-word (optionally plural) matcher for one subject noun."""

    alternatives = [re.escape(noun) + r"(?:s|es)?"]
    alternatives += [re.escape(c) + r"s?"
                     for c in _SUBJECT_COMPOUNDS.get(noun, ())]
    return re.compile(
        r"(?<![\w-])(?:" + "|".join(alternatives) + r")(?![\w-])")


def subject_mentioned(noun: str, text: str) -> bool:
    """Whether ``text`` names this subject, as a word rather than a fragment.

    Case is folded here rather than at the call site: ``needs_real_object``
    happens to lowercase its input already, but a public predicate that only
    works on pre-lowered text is a trap for the next caller.
    """

    return bool(_subject_pattern(noun).search((text or "").lower()))


def needs_real_object(text: str) -> list[dict]:
    """Deterministically name the real objects a section asks for.

    No LLM and no quota: this is a keyword pass whose only job is to decide
    "is the *appearance* of this thing the point?" -- where it is, Blender
    renders one image; where it is not, Manim keeps drawing it. Deliberately
    conservative: an ambiguous section gets no Blender asset at all.
    """
    lowered = (text or "").lower()
    if not lowered:
        return []
    if any(hint in lowered for hint in DIAGRAM_HINTS):
        # Notation-first sections stay vector: a photo of an equation teaches
        # nothing that typesetting it does not.
        return []
    found: dict[str, dict] = {}
    for noun, (shape, view) in REAL_OBJECTS.items():
        if not subject_mentioned(noun, lowered):
            continue
        name = noun.replace(" ", "_")
        found[name] = {
            "name": name, "shape": shape, "view": view,
            "material": "metal" if shape in {"chip", "die", "ram", "cache",
                                             "server", "rack", "core",
                                             "register", "memory", "sprocket",
                                             "gear", "pinion", "bearing",
                                             "cylinder", "heatsink",
                                             "motherboard"} else "subject",
            "transparent": True,
            "description": noun,
        }
    return list(found.values())


def plan_specs(sections: list, meta: dict | None = None) -> list[dict]:
    """Union of every object the project's sections ask for, deduped by key."""
    specs: dict[str, dict] = {}
    for sec in sections or []:
        text = " ".join([str(getattr(sec, "title", "") or ""),
                         str(getattr(sec, "anim", "") or "")])
        for spec in needs_real_object(text):
            specs.setdefault(spec_key(spec), spec)
    for spec in _pinned_specs(meta):
        specs[spec_key(spec)] = spec
    return list(specs.values())


def _pinned_specs(meta: dict | None) -> list[dict]:
    """Objects named in script.md front matter, e.g.

    ``blender:``
    ``  - name: gear_pair``
    ``    shape: gear``
    ``    description: brass spur gear``

    Pinned specs win over suggested ones, and are the only way to request a
    subject the deterministic classifier does not know.
    """
    raw = (meta or {}).get("blender")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception:
            return []
    if not isinstance(raw, list):
        return []
    return [dict(item) for item in raw if isinstance(item, dict)]
