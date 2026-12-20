"""Visual recipes: one decision per video about which engines, layout and
overlay fit its type (proof -> pure Manim, pipeline -> Manim + /anatomy
machine + glass, hardware -> Manim + Blender, code walkthrough -> lecture).

`new` picks a recipe (LLM classifier, keyword fallback, never raises) and
stamps it into script.md front matter:
    recipe:  <name>
    layout:  video | glass | lecture      (only if not set explicitly)
    engines: manim,machine,...            (allow-list the build planner obeys)
    overlay: remotion                     (only for recipes that use it)
    visual_plan: <one line the script writer follows for ANIM briefs>
`build` reads those keys; CLI flags and hand edits still win.
`P2R_RECIPE=<name>` forces a recipe, `P2R_RECIPE=off` disables picking.
"""
from __future__ import annotations

import json
import os
import re

RECIPES: dict[str, dict] = {
    "math-proof": {
        "layout": "video", "engines": ["manim", "template"], "overlay": "off", "caps": {},
        "when": "maths: proofs, derivations, formulas, number theory, calculus, "
                "linear algebra, probability, graphs of functions",
        "plan": "Pure Manim: equations, geometric constructions and graphs; "
                "derive each step on screen.",
    },
    "algorithm-code": {
        "layout": "lecture", "engines": ["manim", "template"], "overlay": "off", "caps": {},
        "when": "a walkthrough of concrete C code / an algorithm implementation "
                "line by line (sorting, linked lists, recursion traces)",
        "plan": "Side-by-side lecture: C code on the left, Manim data-structure "
                "animation on the right, one beat per executed line.",
    },
    "systems-pipeline": {
        "layout": "glass", "engines": ["manim", "template", "machine"], "overlay": "off",
        "caps": {"machine": 0.5},
        "when": "systems with ordered stages: compilers, CPU pipelines, network "
                "stacks, request lifecycles, OS boot, data pipelines, workflows",
        "plan": "Stage-by-stage processes become /anatomy isometric machines "
                "(name each station explicitly in the ANIM brief, 2-7 stations, "
                "tag [machine]); concepts, numbers and code stay Manim.",
    },
    "hardware-3d": {
        "layout": "glass", "engines": ["manim", "template", "blender", "machine"], "overlay": "off",
        "caps": {"blender": 0.34, "machine": 0.34},
        "when": "physical or spatial computing hardware: disks, memory chips, "
                "transistors, CPU dies, cables, data-centre layouts",
        "plan": "One or two establishing shots of the physical object in Blender "
                "(tag [blender], describe the object and camera move); ordered "
                "processes as [machine]; explanations in Manim.",
    },
    "short-explainer": {
        "layout": "video", "engines": ["manim", "template", "machine"], "overlay": "remotion",
        "caps": {"machine": 0.5},
        "when": "a 60-second Short / quick hook-first explainer",
        "plan": "Bold single-idea visuals; a [machine] if the idea is a process; "
                "Remotion captions and emoji ride on top.",
    },
    "concept-explainer": {
        "layout": "glass", "engines": ["manim", "template", "machine"], "overlay": "off",
        "caps": {"machine": 0.34},
        "when": "everything else in CS: definitions, comparisons, data "
                "representation, complexity, history",
        "plan": "Manim diagrams by default; a [machine] only where a section "
                "really walks through named steps.",
    },
}
DEFAULT = "concept-explainer"

_KEYWORDS = [
    ("short-explainer", r"\b(short|shorts|60[- ]second|tiktok|reel)\b"),
    ("algorithm-code", r"\b(code|implementation|in c\b|linked list|bubble sort|insertion sort|selection sort|quick ?sort|merge ?sort|recursion trace|pointer)"),
    ("hardware-3d", r"\b(disk|ssd|hard drive|dram|ram chip|transistor|silicon|die\b|motherboard|cable|data ?cent(er|re)|hardware|circuit board)"),
    ("systems-pipeline", r"\b(pipeline|compil|linker|assembler|fetch|decode|tcp|http|request|packet|boot|lifecycle|workflow|stages?|layers?|dns|kernel)"),
    ("math-proof", r"\b(proof|prove|theorem|irrational|derivative|integral|matrix|eigen|probability|lemma|equation|sqrt|prime)"),
]


def keyword_pick(text: str) -> str:
    t = (text or "").lower()
    for name, pat in _KEYWORDS:
        if re.search(pat, t):
            return name
    return DEFAULT


PROMPT = """Pick the visual recipe for an educational CS/Math video.
Recipes:
{table}
Video:
title: {title}
brief: {brief}
format: {fmt}
Return JSON: {{"recipe": "<name>", "reason": "<one short sentence>"}}"""


def pick(title: str, brief: str = "", *, shorts: bool = False) -> tuple[str, str]:
    """(recipe name, reason). Never raises; '' name when disabled."""
    forced = os.environ.get("P2R_RECIPE", "").strip().lower()
    if forced in ("off", "0", "none", "no"):
        return "", "P2R_RECIPE=off"
    if forced in RECIPES:
        return forced, "P2R_RECIPE"
    if shorts:
        return "short-explainer", "format: shorts"
    table = "\n".join(f"  {k}: {v['when']}" for k, v in RECIPES.items())
    try:
        from . import llm
        raw = llm.complete(PROMPT.format(table=table, title=title, brief=(brief or "")[:2000],
                                         fmt="video"),
                           max_tokens=300, json_object=True, label="recipe")
        data = json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
        name = str(data.get("recipe", "")).strip().lower()
        if name in RECIPES:
            return name, str(data.get("reason", "") or "llm")
    except Exception:
        pass
    name = keyword_pick(f"{title}\n{brief}")
    return name, "keyword fallback"


def front_matter(name: str) -> dict[str, str]:
    """Keys `new` stamps for a recipe."""
    r = RECIPES.get(name)
    if not r:
        return {}
    out = {"recipe": name, "engines": ",".join(r["engines"]), "visual_plan": r["plan"]}
    if r["layout"] != "video":
        out["layout"] = r["layout"]
    if r["overlay"] == "remotion":
        out["overlay"] = "remotion"
    return out


def of_script(script) -> dict:
    """The recipe dict a parsed script uses ({} if none)."""
    meta = getattr(script, "meta", {}) or {}
    return RECIPES.get(str(meta.get("recipe", "")).strip().lower(), {})


def allowed_engines(script) -> list[str]:
    """Engines the build may plan for: front matter `engines:` > recipe > manim+machine."""
    meta = getattr(script, "meta", {}) or {}
    raw = str(meta.get("engines", "") or "").strip().lower()
    if raw:
        return [e.strip() for e in raw.split(",") if e.strip()]
    r = of_script(script)
    return list(r.get("engines") or ["manim", "template", "machine"])


def caps(script, n_sections: int) -> dict[str, int]:
    """Max sections per clip engine (at least 1 when allowed)."""
    r = of_script(script)
    frac = dict(r.get("caps") or {})
    out = {}
    for e in allowed_engines(script):
        if e in ("manim", "template"):  # template is a safer manim, never rationed
            continue
        out[e] = max(1, int(n_sections * float(frac.get(e, 1 / 3))))
    return out
