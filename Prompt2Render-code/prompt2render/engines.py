"""Per-section visual engine selection and dispatch.

Engines:
  beat     -- default drawer of every "manim" section: an LLM-written Manim
              scene against prompt2render/beat_kit.py, synced per narration
              sentence, measured, fact-checked and reviewed before it renders
              (prompt2render/beat.py). ``P2R_BEAT=off`` or ``> ENGINE: manim``
              restores the free-form scene below.
  manim    -- free-form LLM-written Manim scene (harness generator_manim);
              also the fallback when another engine fails
  machine  -- isometric /anatomy-kit machine (station line), coloured, with
              Manim labels; see prompt2render/machine/
  blender  -- 3D Blender clip (renderers/blender.py BlenderRenderer)
  atlas    -- human-atlas meshes (existing scenes._generate_atlas)

Precedence for a section's engine:
  1. ``> ENGINE: <name>`` line in script.md (Section.renderer)
  2. a ``[machine]`` / ``[blender]`` / ``[manim]`` / ``[atlas]`` tag in the
     ``> ANIM:`` brief
  3. the planner's choice in ``build/engines.json`` ({stem: engine})
  4. ``manim``

Clip engines (everything but manim) write the same record contract the
Three.js/atlas path uses -- ``build/scenes/scene_<stem>.threejs.json`` plus
``sections/<stem>.mp4`` -- so the harness renderer hydrates the clip and the
finish tail assembles it unchanged. When an engine's tools are missing it
falls back to manim with a warning; it never stops the build.
"""
from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

ENGINES = ("manim", "beat", "machine", "blender", "atlas", "template")
CLIP_ENGINES = ("beat", "machine", "blender", "atlas", "template")
_TAG = re.compile(r"\[(manim|beat|machine|blender|atlas|template)\]", re.I)


def plan_path(proj: Path) -> Path:
    return Path(proj) / "build" / "engines.json"


def load_plan(proj: Path) -> dict[str, str]:
    p = plan_path(proj)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): str(v).lower() for k, v in data.items()
            if str(v).lower() in ENGINES} if isinstance(data, dict) else {}


def requested_engine(sec, proj: Path | None = None) -> tuple[str, str]:
    """(engine, source) before availability checks."""
    explicit = str(getattr(sec, "renderer", "") or "").strip().lower()
    if explicit in ENGINES:
        return explicit, "script"
    m = _TAG.search(str(getattr(sec, "anim", "") or ""))
    if m:
        return m.group(1).lower(), "tag"
    if proj is not None:
        planned = load_plan(proj).get(getattr(sec, "stem", ""))
        if planned:
            return planned, "planner"
    return "manim", "default"


def availability(engine: str) -> str:
    """'' when the engine can run here, else the reason it cannot."""
    if engine in ("manim", "beat"):
        return ""
    if engine == "machine":
        from .machine import kit_dir
        if not shutil.which("node"):
            return "node not on PATH"
        if not kit_dir().exists():
            return f"anatomy kit not found at {kit_dir()} (set P2R_MACHINE_KIT)"
        return ""
    if engine == "template":
        try:
            import kiwisolver  # noqa: F401
        except ImportError:
            return "kiwisolver not installed (pip install kiwisolver)"
        return ""
    if engine in ("blender", "atlas"):
        from .renderers.router import _tool_ok
        ok, why = _tool_ok(engine)
        return "" if ok else why
    return f"unknown engine {engine!r}"


def engine_for(sec, proj: Path | None = None, warn=None, script=None) -> str:
    """The engine that will actually draw this section.

    A section left to Manim (by default, by the planner, by a ``[manim]`` tag,
    or because its clip engine cannot run here) is drawn by the beat engine;
    only ``> ENGINE: manim`` or ``P2R_BEAT=off`` keeps the free-form scene.
    """
    engine, source = requested_engine(sec, proj)

    def manim() -> str:
        from . import beat
        return "beat" if beat.enabled(script) else "manim"

    if engine == "manim":
        return "manim" if source == "script" else manim()
    if engine == "beat":
        return engine
    if os.environ.get("P2R_ENGINES", "").strip():
        allowed = {e.strip().lower() for e in os.environ["P2R_ENGINES"].split(",")}
        if engine not in allowed:
            if warn:
                warn(f"section {sec.stem}: engine {engine} disabled by P2R_ENGINES; using manim")
            return manim()
    gap = availability(engine)
    if gap:
        if warn:
            warn(f"section {sec.stem}: engine {engine} ({source}) unavailable: {gap}; using manim")
        return manim()
    return engine


def generate(proj: Path, script, index: int, engine: str) -> Path:
    """Render one section with a clip engine; returns the record path."""
    proj = Path(proj)
    if engine == "beat":
        from .beat import generate_section as _beat_section
        return _beat_section(proj, script, index)
    if engine == "machine":
        from .machine import generate_section
        return generate_section(proj, script, index)
    if engine == "blender":
        from .scenes import _generate_blender
        return _generate_blender(proj, script, index)
    if engine == "template":
        from .templates import generate_section as _template_section
        return _template_section(proj, script, index)
    if engine == "atlas":
        from .scenes import _generate_atlas
        return _generate_atlas(proj, script, index)
    raise ValueError(f"{engine} is not a clip engine")


# ------------------------------------------------------------- planner -----

PLAN_VERSION = "engines-4"
ENGINE_DESC = {
    "machine": ("a coloured isometric /anatomy machine: a conveyor bench whose 2-7 "
                "stations are the ordered steps of a PROCESS / PIPELINE / WORKFLOW "
                "(e.g. preprocessor -> compiler -> assembler -> linker; fetch, "
                "decode, execute; a request travelling through layers). Needs at "
                "least 2 distinct named steps."),
    "blender": ("a 3D Blender shot of a PHYSICAL object (disk platter, memory "
                "chip, CPU die, cable, server rack) seen from a moving camera. "
                "Only for sections whose point is what the object physically "
                "looks like or how it is arranged in space."),
    "template": ("a pre-built, layout-solved diagram, one of: MEMORY LAYOUT (address "
                 "spaces with stack/heap/data/text regions, variables, pointers, shared "
                 "vs isolated regions); STATE MACHINE (2-8 named states and labelled "
                 "transitions, e.g. process states, protocol/automaton states); CODE "
                 "TRACE (<=14 lines of code stepped line by line with a variable table). "
                 "Prefer it over manim whenever the section fits one of these."),
    "manim": ("everything else: maths, code, graphs, definitions, comparisons, "
              "stories, single concepts."),
}
PLAN_PROMPT = """You choose the visual engine for each section of an educational video.
Video recipe: {recipe}
Engines:
{engines}
Prefer manim unless a section clearly fits another engine's description.
At most: {caps}.
Sections:
{sections}
Use exactly the bracketed ids as keys (e.g. "03", not a slug).
Return JSON: {{"engines": {{"<id>": {choices}, ...}}}}"""


def apply_caps(chosen: dict, stems: list[str], allowed: list[str],
               caps: dict[str, int]) -> dict[str, str]:
    """Clamp an LLM answer to allowed engines and per-engine caps."""
    plan, used = {}, {}
    # LLMs often key by "03_the_boot_pipeline" or "[03]" instead of "03".
    norm = {}
    for k, v in chosen.items():
        key = str(k).strip().strip("[]").strip()
        for stem in stems:
            if key == stem or re.match(re.escape(stem) + r"(?![0-9A-Za-z])", key):
                norm.setdefault(stem, v)
                break
    for stem in stems:
        e = str(norm.get(stem, "manim")).lower()
        if e not in allowed or (e != "manim" and used.get(e, 0) >= caps.get(e, 0)):
            e = "manim"
        used[e] = used.get(e, 0) + 1
        plan[stem] = e
    return plan


def plan_engines(proj: Path, script, force: bool = False) -> dict[str, str]:
    """LLM picks machine/manim for sections with no explicit choice.

    Writes build/engines.json (cached by script content). Disabled with
    ``P2R_ENGINE_PLANNER=off`` or front matter ``engines: manim``.
    Never raises: on any failure it leaves the previous plan (or none).
    """
    import hashlib
    proj = Path(proj)
    if os.environ.get("P2R_ENGINE_PLANNER", "on").strip().lower() in ("off", "0", "false", "no"):
        return load_plan(proj)
    from . import recipes
    allowed = [e for e in recipes.allowed_engines(script) if e in ("manim", "machine", "blender")]
    if "manim" not in allowed:
        allowed.insert(0, "manim")
    if allowed == ["manim"]:
        return {}
    caps = recipes.caps(script, len(script.sections))
    open_secs = [s for s in script.sections
                 if requested_engine(s, None)[1] == "default"]
    if not open_secs:
        return load_plan(proj)
    text = "\n\n".join(f"[{s.stem}] {s.title}\nbrief: {s.anim}\nnarration: {s.narration[:1200]}" for s in open_secs)
    prompt = PLAN_PROMPT.format(
        recipe=str(getattr(script, "meta", {}).get("recipe", "") or "auto"),
        engines="\n".join(f"  {e} -- {ENGINE_DESC[e]}" for e in allowed),
        caps=", ".join(f"{n} {e} section(s)" for e, n in caps.items()),
        sections=text,
        choices=" | ".join(f'"{e}"' for e in allowed))
    key = hashlib.sha256((PLAN_VERSION + prompt).encode()).hexdigest()[:16]
    meta = Path(proj) / "build" / "engines.meta.json"
    try:
        if not force and json.loads(meta.read_text()).get("key") == key:
            return load_plan(proj)
    except (OSError, ValueError):
        pass
    try:
        from . import llm
        raw = llm.complete(prompt, max_tokens=1500, json_object=True, label="engine-plan")
        data = json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
        plan = apply_caps(data.get("engines") or {}, [s.stem for s in open_secs],
                          allowed, caps)
    except Exception as exc:  # pragma: no cover - network/LLM failures
        try:
            from . import cfg
            cfg.warn(f"engine planner skipped: {str(exc)[:200]}")
        except Exception:
            pass
        return load_plan(proj)
    plan_path(proj).parent.mkdir(parents=True, exist_ok=True)
    plan_path(proj).write_text(json.dumps(plan, indent=1, sort_keys=True), encoding="utf-8")
    meta.write_text(json.dumps({"key": key}), encoding="utf-8")
    return plan
