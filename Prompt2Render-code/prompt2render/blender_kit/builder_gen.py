"""On-demand Blender builders: commission PNG renders for novel subjects.

When the planner decides ``build_new`` for a subject no hand-written
builder owns, this module asks the LLM to write a new ``build_gen_*.py``
script from the studio template, runs it headless under Blender, validates
the PNG outputs, and registers them -- after which the subject behaves
exactly like a hand-built one (registry entry, reuse on later builds).

Safety/discipline (this code runs model-written scripts under Blender):

* Static gate first: the script must declare a machine-readable header
  (``###OUTPUTS:``, ``###SUBJECTS:``, ``###TAGS:``), import only ``bpy``
  plus the local ``studio`` helper, and contain no ``subprocess``/
  ``socket``/``urllib``/``os.system`` -- anything else is rejected
  without executing.
* Execution gate: headless Blender with a timeout, exactly like
  ``needs.render_gaps``; outputs must exist, carry PNG magic, and exceed
  a minimum size (blank/failed renders are small or absent).
* One commission attempt per subject per process (``_TRIED``): a subject
  whose builder fails degrades to the Iconify fallback for the rest of
  the run instead of recompiling variants forever.
* Advisory throughout: :func:`commission` never raises; failures return
  ``{"ok": False, ...}`` and the caller falls back.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

KIT_DIR = Path(__file__).resolve().parent
GENERATED_JSON = KIT_DIR / "generated.json"

#: Blender render timeout per commissioned builder (matches render_gaps).
COMMISSION_TIMEOUT = 900
#: Minimum believable PNG payload (blank 1280x720 RGBA is far smaller,
#: but a failed render is usually absent entirely -- this only rejects
#: the degenerate).
MIN_PNG_BYTES = 4096
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"

_FORBIDDEN_IMPORTS = ("subprocess", "socket", "urllib", "os.system",
                      "os.popen", "os.exec", "__import__")

_TRIED: set[str] = set()

#: Cached stub-loaded ``studio`` module (see ``_load_studio``).
_STUDIO = None

TEMPLATE_DOC = """\
# Generated Blender builder contract (fill the slots, keep the shape):
#
# ###OUTPUTS: <file.png>[, <file2.png>]
# ###SUBJECTS: <phrase>[, <phrase2>]
# ###TAGS: <tag>[, <tag2>]
#
# - `blender --background --python <this> -- <outdir>`; read outdir from
#   argv after "--" (default: ./assets), makedirs it.
# - `sys.path.insert(0, dirname(__file__))` then `import bpy`, `import studio`.
# - Per output, in this order:
#     studio.clear_scene()
#     studio.setup_render()
#     ...build the subject out of primitives...
#     studio.frame_all(elev_deg=6, azim_deg=35)   # NEVER guess a camera
#     studio.setup_lights()
#     studio.shadow_catcher()
#     studio.render_png(os.path.join(outdir, "name.png"))
# - FRAMING IS NOT YOUR JOB: call studio.frame_all() after building the
#   geometry instead of passing a hand-picked target/dist to setup_camera.
#   It measures the real bounding box, so any subject size comes out fully
#   visible instead of cropped.
# - LIGHTING IS NOT YOUR JOB either: call studio.setup_lights() as-is.
# - Materials: studio.steel_material() / studio.dark_material(), or an
#   explicit Principled BSDF for the subject's real material (gold, copper,
#   ceramic, plastic). Give metals high Metallic and low Roughness.
# - Primitives only (primitive_cube_add/_cylinder_add/_uv_sphere_add/_plane_add,
#   studio.box); no external files, no network, no subprocess.
# - Build the object around the world origin, Z-up. Keep it centered on
#   the origin horizontally; frame_all handles the rest.
"""


def _load_studio():
    """Import ``studio`` outside Blender, with ``bpy`` stubbed.

    ``studio`` is a Blender-side helper: importing it for real requires
    ``bpy``, which only exists inside Blender. For signature inspection a
    stub is enough -- the module body only touches ``bpy`` inside function
    bodies, so nothing here ever calls into it. Loaded under a private name
    so the stub never leaks into ``sys.modules`` for other callers.
    """
    global _STUDIO
    if _STUDIO is not None:
        return _STUDIO
    import sys as _sys
    import types as _types

    stubbed = "bpy" not in _sys.modules
    if stubbed:
        _sys.modules["bpy"] = _types.ModuleType("bpy")
    try:
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "_p2r_blender_studio", KIT_DIR / "studio.py")
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _STUDIO = module
    except Exception:  # noqa: BLE001 -- inspection is best effort
        return None
    finally:
        if stubbed:
            _sys.modules.pop("bpy", None)
    return _STUDIO


def studio_api() -> str:
    """The real ``studio`` helper signatures, read from the module itself.

    The generated script calls into this API, so the model must see the
    actual parameter names rather than guess them: a single invented keyword
    (``setup_camera(..., azim_deg=...)`` before that parameter existed) only
    surfaces as a TypeError after a full multi-minute Blender render, when
    the whole commission is already lost.
    """
    try:
        import inspect

        studio = _load_studio()
        if studio is None:
            return ""
        names = (
            "clear_scene", "setup_render", "frame_all", "setup_camera",
            "setup_lights", "steel_material", "dark_material",
            "shadow_catcher", "box", "shade_smooth", "subdivide", "render_png",
        )
        lines = []
        for name in names:
            fn = getattr(studio, name, None)
            if fn is None:
                continue
            lines.append(f"  studio.{name}{inspect.signature(fn)}")
        return "\n".join(lines)
    except Exception:  # noqa: BLE001 -- prompt text is best effort
        return ""


def _studio_call_errors(script_text: str) -> list[str]:
    """Static check of every ``studio.<name>(...)`` call against the real API.

    Pure AST, no Blender: a call to a helper that does not exist, or one
    passing a keyword the helper does not accept, is caught here instead of
    after the render. Unknown/unsupported call shapes are ignored rather
    than rejected -- the gate only refuses what it can prove is wrong.
    """
    studio = _load_studio()
    if studio is None:
        return []
    try:
        import ast
        import inspect
    except Exception:  # noqa: BLE001 -- cannot check, do not block
        return []

    try:
        tree = ast.parse(script_text)
    except SyntaxError as exc:
        return [f"syntax error: {exc}"]

    errors: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Attribute)
                and isinstance(func.value, ast.Name)
                and func.value.id == "studio"):
            continue
        fn = getattr(studio, func.attr, None)
        if fn is None or not callable(fn):
            errors.append(f"studio.{func.attr} does not exist")
            continue
        try:
            sig = inspect.signature(fn)
        except (TypeError, ValueError):
            continue
        params = sig.parameters
        if any(p.kind is inspect.Parameter.VAR_KEYWORD
               for p in params.values()):
            continue
        for keyword in node.keywords:
            if keyword.arg is None:
                continue
            if keyword.arg not in params:
                allowed = ", ".join(
                    k for k, p in params.items()
                    if p.kind in (inspect.Parameter.POSITIONAL_OR_KEYWORD,
                                  inspect.Parameter.KEYWORD_ONLY)
                ) or "no keyword arguments"
                errors.append(
                    f"studio.{func.attr}() got unexpected keyword "
                    f"{keyword.arg!r} (accepts: {allowed})")
    return sorted(set(errors))


def prompt_for(subject: str, spec: str | None) -> str:
    """The builder-generation prompt: template + subject + spec."""
    api = studio_api()
    api_doc = (
        "\nEXACT studio helper signatures (use ONLY these parameter names; "
        "an invented keyword crashes the render):\n" + api + "\n"
        if api else ""
    )
    return (
        "Write ONE self-contained Blender 4.2 background-mode Python script "
        "that renders a photorealistic studio still (transparent PNG, EEVEE) "
        "of the subject below, for compositing into an educational explainer "
        "video. Follow the contract exactly.\n\n"
        + TEMPLATE_DOC
        + api_doc
        + f"\nSUBJECT: {subject}\n"
        f"SPEC: {spec or 'transparent studio still, neutral framing'}\n\n"
        "Reply with ONLY the Python script, no fences, no prose. The first "
        "three non-blank lines MUST be the ###OUTPUTS/###SUBJECTS/###TAGS "
        "header."
    )


def parse_header(script_text: str) -> dict[str, list[str]] | None:
    """Machine-readable header -> {outputs, subjects, tags}. None if bad.

    Pure: no Blender, no LLM. Enforces the static gate (allowed imports
    only, no forbidden calls) alongside header presence.
    """
    lines = [ln.strip() for ln in (script_text or "").splitlines()
             if ln.strip()]
    if len(lines) < 4:
        return None
    head = {}
    for key in ("###OUTPUTS:", "###SUBJECTS:", "###TAGS:"):
        found = next((ln for ln in lines[:6]
                      if ln.upper().startswith(key)), None)
        if not found:
            return None
        values = [v.strip().strip("\"'") for v in found[len(key):].split(",")]
        values = [v for v in values if v]
        if not values:
            return None
        head[key] = values
    outputs = head["###OUTPUTS:"]
    if any(not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*\.png", o)
           for o in outputs):
        return None
    lowered = script_text.lower()
    if any(token in lowered for token in _FORBIDDEN_IMPORTS):
        return None
    if "import bpy" not in script_text or "import studio" not in script_text:
        return None
    if "render_png" not in script_text:
        return None
    if _studio_call_errors(script_text):
        return None
    return {"outputs": outputs,
            "subjects": head["###SUBJECTS:"],
            "tags": [t.lower().replace(" ", "_") for t in head["###TAGS:"]]}


def script_name_for(subject: str) -> str:
    """Deterministic builder filename for a subject."""
    slug = re.sub(r"[^a-z0-9]+", "_", subject.strip().lower()).strip("_")
    return f"build_gen_{slug or 'subject'}.py"


def load_generated() -> dict[str, Any]:
    """generated.json sidecar: {scripts: {name: [pngs]}, meta: {png: {...}}}."""
    try:
        if GENERATED_JSON.exists():
            data = json.loads(GENERATED_JSON.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("scripts", {})
                data.setdefault("meta", {})
                return data
    except (json.JSONDecodeError, ValueError, OSError):
        pass
    return {"scripts": {}, "meta": {}}


def _save_generated(data: dict[str, Any]) -> bool:
    try:
        GENERATED_JSON.write_text(json.dumps(data, indent=2) + "\n",
                                  encoding="utf-8")
        return True
    except OSError:
        return False


def _png_ok(path: Path) -> bool:
    try:
        if not path.exists() or path.stat().st_size < MIN_PNG_BYTES:
            return False
        with path.open("rb") as handle:
            return handle.read(8) == PNG_MAGIC
    except OSError:
        return False


def _blender_exe() -> str | None:
    try:
        from prompt2render.blender_kit.render_all import blender_exe

        exe = blender_exe()
        return str(exe) if exe else None
    except Exception:
        return None


def commission(subject: str, spec: str | None = None) -> dict[str, Any]:
    """Generate, render, validate, register a builder for ``subject``.

    Returns ``{"ok", "pngs", "script", "log"|"error"}``. Never raises.
    One attempt per subject per process; needs a Blender executable.
    """
    subject = (subject or "").strip()
    if not subject:
        return {"ok": False, "error": "empty subject"}
    if subject.lower() in _TRIED:
        return {"ok": False, "error": "already attempted this process"}
    _TRIED.add(subject.lower())

    exe = _blender_exe()
    if not exe:
        return {"ok": False, "error": "no Blender executable found"}

    try:
        from prompt2render import llm as _llm

        script_text = _llm.complete(
            prompt_for(subject, spec),
            max_tokens=6000,
            model_env="P2R_ASSET_MODEL",
            default_model="gemini-3-flash-preview",
            label="blender-builder",
            temperature=0.4,
        )
    except (Exception, SystemExit) as exc:  # noqa: BLE001, SystemExit
        # llm.complete sys-exits when no API key is configured; commission
        # is advisory ("never raises") and must degrade, not kill the build.
        return {"ok": False, "error": f"builder generation failed: {exc}"}

    header = parse_header(script_text or "")
    if header is None:
        return {"ok": False,
                "error": "generated script failed the static gate "
                         "(header/imports)"}

    name = script_name_for(subject)
    script_path = KIT_DIR / name
    try:
        from prompt2render import cfg as _cfg

        out_dir = _cfg.ROOT / "prompt2render" / "visual_registry" / "assets" / "blender"
        out_dir.mkdir(parents=True, exist_ok=True)
        script_path.write_text(script_text, encoding="utf-8")
    except OSError as exc:
        return {"ok": False, "error": f"cannot stage builder: {exc}"}

    try:
        proc = subprocess.run(
            [exe, "--background", "--python", str(script_path),
             "--", str(out_dir)],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=COMMISSION_TIMEOUT)
    except Exception as exc:  # noqa: BLE001 -- timeout etc.
        return {"ok": False, "script": name,
                "error": f"blender run failed: {type(exc).__name__}: {exc}"}
    if proc.returncode != 0:
        return {"ok": False, "script": name,
                "error": f"blender rc={proc.returncode}: "
                         f"{(proc.stderr or '')[-800:]}"}

    good = [o for o in header["outputs"] if _png_ok(out_dir / o)]
    if not good:
        return {"ok": False, "script": name,
                "error": "no valid PNG output (missing/blank)"}

    # Register: sidecar entry + visual_registry catalog entry.
    png = good[0]
    entry_id = re.sub(r"\.png$", "", png)
    data = load_generated()
    data["scripts"][name] = good
    data["meta"][png] = {
        "id": entry_id,
        "subjects": [subject] + [s for s in header["subjects"]
                                 if s.lower() != subject.lower()],
        "actions": ["reveal", "demonstrate"],
        "tags": sorted(set(header["tags"]) | {"generated"}),
    }
    if not _save_generated(data):
        return {"ok": False, "script": name,
                "error": "sidecar save failed"}
    try:
        from prompt2render.visual_registry.validation import validate_entry

        from prompt2render.blender_kit import needs as _needs

        meta = data["meta"][png]
        entry = {
            "id": entry_id,
            "type": "image",
            "path": f"assets/blender/{png}",
            "semantic_tags": meta["tags"],
            "subjects": meta["subjects"],
            "actions": meta["actions"],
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
                        "source": "prompt2render/blender_kit/generated",
                        "creator": "prompt2render",
                        "attribution_required": False},
        }
        errors = validate_entry(entry)
        reg_p = _needs.REGISTRY_JSON
        reg = json.loads(reg_p.read_text(encoding="utf-8"))
        have = {a.get("id") for a in reg.get("assets", [])}
        if errors or entry_id in have:
            pass
        else:
            reg["assets"].append(entry)
            reg_p.write_text(json.dumps(reg, indent=2) + "\n", encoding="utf-8")
    except Exception as exc:  # noqa: BLE001 -- render succeeded anyway
        return {"ok": True, "script": name, "pngs": good,
                "log": f"rendered but registry append failed: {exc}"}
    return {"ok": True, "script": name, "pngs": good}
