"""TEMPLATE engine: spec-first scenes rendered by hand-tested templates.

Pipeline per section (every arrow is a deterministic gate):

  narration --LLM--> semantic JSON spec --parse()--> schema + fact checks
     --resolve_cues()--> cue times --timing.solve/gate--> schedule (+-150 ms)
     --layout.solve--> solved boxes --layout.audit--> 0 overlaps
     --manim TemplateScene--> sections/<stem>.mp4  + record (cache key)

The LLM never writes coordinates or Manim code. When a gate fails during
planning, its typed errors go back to the LLM to repair the *spec* (scoped
repair, <= MAX_REPAIRS); after that the engine raises and the caller falls
back to free-form Manim, exactly as other clip engines do.

A hand-written spec at build/templates/<stem>.spec.json always wins
(instructor override, and the regression corpus).
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from . import layout, spec as specmod, timing

VERSION = "template-1"
FPS = 30
MAX_REPAIRS = 2
HERE = Path(__file__).resolve().parent
SCENES = {"memory_layout": HERE / "memory_layout_scene.py",
          "state_machine": HERE / "state_machine_scene.py",
          "code_trace": HERE / "code_trace_scene.py"}


def _sha(*parts) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(json.dumps(p, sort_keys=True, default=str).encode())
    return h.hexdigest()[:16]


class TemplateGateError(RuntimeError):
    def __init__(self, errors):
        self.errors = errors
        super().__init__("; ".join(f"{e['path']}: {e['rule']} ({e['value']})" for e in errors[:6]))


def compile_job(data: dict, sentences: list[dict], duration: float, measure=layout.default_measure) -> dict:
    """Spec dict -> render job, running every gate. Raises TemplateGateError
    with the combined typed errors (spec, cues, timing, layout)."""
    try:
        sp = specmod.parse(data)
    except specmod.SpecError as exc:
        raise TemplateGateError(exc.errors) from None
    try:
        cues = timing.resolve_cues(sp.beats, sentences)
    except timing.CueError as exc:
        raise TemplateGateError(exc.errors) from None
    slots = timing.solve(sp.beats, cues, duration)
    errs = timing.gate(slots, duration)
    try:
        lay = layout.solve(sp, measure)
    except layout.LayoutError as exc:
        errs.append({"path": "layout", "rule": "unsatisfiable", "value": str(exc)})
        lay = None
    if errs:
        raise TemplateGateError(errs)
    return {"spec": sp.model_dump(), "layout": lay, "duration": duration,
            "slots": [{"beat": s.beat, "start": s.start, "dur": s.dur, "drift": round(s.drift, 3)} for s in slots]}


PROMPT = """You design ONE animated scene for a section of an educational video.
Choose the ONE template that fits the narration best (memory_layout for where data lives in memory;
state_machine for states and transitions between them; code_trace for stepping through code and
watching variables change) and fill its spec. Output JSON only.

{schema}

Example (shape only):
{example}

Section narration, one sentence per line (index: text):
{sents}
"""

EXAMPLE = {
    "template": "memory_layout", "title": "Where variables live",
    "spaces": [{"id": "p", "label": "Process"}],
    "regions": [{"id": "stk", "kind": "stack", "label": "Stack", "space": "p"},
                {"id": "dat", "kind": "data", "label": "Data", "space": "p"}],
    "items": [{"id": "x", "region": "dat", "label": "int x"}],
    "relations": [],
    "facts": [{"kind": "in", "a": "x", "b": "dat"}],
    "beats": [{"cue": "address space", "show": ["p"]}, {"cue": "global x", "show": ["x"], "highlight": ["dat"]}],
}


def plan_spec(proj: Path, stem: str, sentences: list[dict], duration: float) -> dict:
    """Hand spec, else cached plan, else LLM with typed-error spec repair."""
    base = Path(proj) / "build" / "templates"
    hand = base / f"{stem}.spec.json"
    if hand.exists():
        return compile_job(json.loads(hand.read_text(encoding="utf-8")), sentences, duration)
    from .. import llm
    text = "\n".join(f"{i}: {s.get('text', '')}" for i, s in enumerate(sentences))
    prompt = PROMPT.format(schema=specmod.schema_prompt(), example=json.dumps(EXAMPLE), sents=text)
    cache = base / f"{stem}.plan.json"
    key = _sha(VERSION, prompt, duration)
    if cache.exists():
        old = json.loads(cache.read_text(encoding="utf-8"))
        if old.get("key") == key:
            return compile_job(old["spec"], sentences, duration)
    feedback, last = "", None
    for _ in range(1 + MAX_REPAIRS):
        raw = llm.complete(prompt + feedback, max_tokens=3000, json_object=True, label="template-plan")
        try:
            data = json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
            job = compile_job(data, sentences, duration)
        except json.JSONDecodeError as exc:
            last, feedback = exc, f"\n\nYour answer was not valid JSON ({exc}). Output JSON only."
            continue
        except TemplateGateError as exc:
            last = exc
            feedback = ("\n\nYour previous spec:\n" + json.dumps(data) +
                        "\nwas rejected by these checks; change only what they name:\n" +
                        json.dumps(exc.errors[:12]))
            continue
        base.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"key": key, "spec": data}, indent=1), encoding="utf-8")
        return job
    raise RuntimeError(f"section {stem}: no valid template spec after {MAX_REPAIRS} repairs ({last})")


def render(job: dict, work: Path, out_clip: Path, quality: str = "1920,1080") -> Path:
    work.mkdir(parents=True, exist_ok=True)
    jp = work / "job.json"
    jp.write_text(json.dumps(job), encoding="utf-8")
    scene = SCENES[job["spec"]["template"]]
    env = dict(os.environ, P2R_TEMPLATE_JOB=str(jp))
    proc = subprocess.run([sys.executable, "-m", "manim", "-r", quality, "--fps", str(FPS), "--disable_caching",
                           "-o", "template.mp4", "--media_dir", str(work / "manim"), str(scene), "TemplateScene"],
                          env=env, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"template render failed: {proc.stderr[-800:]}")
    clip = next((work / "manim").rglob("template.mp4"))
    out_clip.parent.mkdir(parents=True, exist_ok=True)
    out_clip.write_bytes(clip.read_bytes())
    return out_clip


def generate_section(proj: Path, script, index: int) -> Path:
    from .. import align, cfg
    from ..scenes import _section_audio_dur
    proj = Path(proj)
    sec = next(s for s in script.sections if s.index == index)
    sents = (align.load(proj, sec.stem) or {}).get("sentences") or []
    if not sents:
        raise RuntimeError(f"section {sec.stem} has no alignment; run align first")
    dur = _section_audio_dur(proj, sec.stem) or max(1.0, float(sents[-1].get("end", 8.0)))
    job = plan_spec(proj, sec.stem, sents, dur)
    record = proj / "build" / "scenes" / f"scene_{sec.stem}.template.json"
    clip = proj / "sections" / f"{sec.stem}.mp4"
    key = _sha(VERSION, job, SCENES[job["spec"]["template"]].read_text())
    if record.exists() and clip.exists():
        try:
            if json.loads(record.read_text()).get("key") == key:
                cfg.say(f"section {sec.stem}: template clip current, skipping")
                return record
        except ValueError:
            pass
    cfg.say(f"section {sec.stem}: rendering {job['spec']['template']} template "
            f"({len(job['slots'])} beats, {dur:.1f}s, max drift "
            f"{max(s['drift'] for s in job['slots']):.2f}s)")
    render(job, proj / "build" / "templates" / sec.stem, clip)
    from ..scenes import _ir_from_section
    scene_ir = _ir_from_section(sec, sents, "auto", duration=dur, proj=proj).to_dict()
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(json.dumps({"backend": "template", "key": key, "clip": str(clip), "spec": job["spec"],
                                  "slots": job["slots"], "duration": dur, "scene_ir": scene_ir,
                                  "routing": {"renderer": "template", "reasons": ["engine template"]}},
                                 indent=2, sort_keys=True), encoding="utf-8")
    return record
