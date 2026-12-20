"""Prompt2Render dual-renderer scene generator.

MATPLOTLIB backend: existing Scenekit state generation.
MANIM backend: true Scene/construct generation with real self.play() animation.
The public generate() API routes each section to the selected backend.

This is the Coder role from Code2Video, reduced to a small fixed drawing API:
few ways to be wrong, and every mistake surfaces as something we can feed
straight back.

What is new here is the Critic. Upstream Code2Video has one, but it works by
uploading rendered video for a vision model to review — which the AI Studio
endpoint will not accept, which is why layout refinement was off, which is why
the paper's own raters scored element layout 60/100. The insight is that a
vision model was never needed: matplotlib knows exactly where every glyph
landed. `scenekit.audit` turns that into prose the model can act on, at zero
extra API cost, and `stills.render(--check)` raises it as the failure the
retry loop already knew how to handle.
"""
from __future__ import annotations

import ast
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import textwrap
import threading
import traceback
import types
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from . import align, cfg, llm, manimver
from .project import Script

#: Sections are storyboarded concurrently (see default_jobs), but the *render*
#: that judges each answer is matplotlib, and matplotlib shares one FreeType
#: object per font across the process — two threads measuring glyphs at once
#: is a data race, and the symptom would be an audit failure that is not
#: reproducible. Rendering is a couple of seconds against a call of tens, so
#: serialising just this part costs almost nothing and removes the hazard.
_RENDER_LOCK = threading.Lock()

API_DOC = '''
You may call ONLY these functions from the module `k` (already imported).
The canvas is 16 units wide and 9 units tall. x=0 is the left edge, y=0 the
bottom. Colours available: k.FG k.DIM k.ONE k.GOOD k.BAD k.WARN k.ACCENT.

  k.title(ax, text, y=8.1, size=46, color=k.FG)
  k.caption(ax, text, y=0.85, size=30, color=k.DIM)
  k.label(ax, x, y, text, size=28, color=k.FG, ha="center", va="center", mono=False, weight="normal")
  k.bits(ax, "10011011", x, y, size=40, highlight=[0,3], hcolor=k.WARN, labels=None, dim=False)
        -> draws boxed bits, MSB first; returns list of bit centre x values
  k.bit_brace(ax, x_from, x_to, y, text, color=k.DIM, size=22, below=True)
  k.arrow(ax, x1, y1, x2, y2, color=k.ACCENT, lw=3.0)
  k.strike(ax, x1, x2, y, color=k.BAD)
  k.badge(ax, x, y, "OK", k.GOOD, 60)
  k.compare(ax, a, b, x, y, op="<", winner=None, size=40, label_a=None, label_b=None)
        -> two boxed values side by side with a comparator glyph between them.
           winner: None | "left" | "right" -- outlines that side and stamps a
           checkmark on it; the other side stays neutral, never k.BAD (losing
           a comparison is an outcome, not an error). Returns (left_x, right_x).
  k.addition(ax, top, bottom, result, x, y, carry=None, ok=None, size=40)
        -> a column sum; top/bottom/result are bit strings; occupies y-2.2 .. y+2.9
  k.number_line(ax, lo, hi, y, x0=1.4, x1=14.6, ticks=[...], marks={val:(text,colour)})
  k.dial(ax, n_bits, cx, cy, r, pointer=None, highlight_signed=False, size=20, label_mode="signed")
        -> the wrap-around odometer; use n_bits=4, r about 2.6
  k.register(ax, "10011011", x, y, drop_carry=False, note=None)
  k.array(ax, [2,5,8,12,16,23,38], y=5.0, lo=None, hi=None, mid=None,
          found=None, dead=[0,1], target=None, bracket=None, idx=True)
        -> a sorted array with lo/hi arrows below and mid above. `dead` greys
           out eliminated indices. `bracket` labels the live lo..hi span.
           Occupies y-2.2 .. y+2.6. Returns index -> x.
  k.predicate_strip(ax, [0,0,0,1,1,1], y=5.0, labels=("no","yes"), note=None)
        -> the false..false,true..true strip with the boundary marked.
           Occupies y-2.0 .. y+2.0.
  k.code(ax, ["line one", "line two"], y=5.0, highlight=[0], title_text=None)
        -> a monospace block; it shrinks its own font to fit. Keep lines
           under 52 characters. Height is about 0.65 per line.
  k.table(ax, [("1,000","10")], headers=("size","steps"), y=5.0,
          col_w=[5.0,3.0], highlight_row=1, highlight_cells=[(0,1)])
        -> about 0.78 per row plus header. highlight_cells is a list of
           (row, col) pairs for highlighting individual cells (e.g. a DP
           table's current cell and the specific cells it depends on),
           independent of highlight_row.
  k.rectangle(ax, x, y, w, h, facecolor=k.ZERO, edgecolor=k.DIM, lw=2.0)
        -> a raw rectangle for building custom shapes dynamically.
  k.curves(ax, y=4.6, w=9.0, h=4.2, show=("linear","log"))
        -> linear vs logarithmic on shared axes. Needs the whole w x h box.
  k.hanoi(ax, [[3,2,1], [], []], x=8.0, y=5.0, w=9.0, h=4.0)
        -> Tower of Hanoi puzzle state with EXACTLY THREE pegs. The lists are
           bottom-to-top: a legal peg is descending, e.g. [3,2,1]. A larger
           disk on a smaller disk is only allowed in an explicitly labelled
           illegal/invalid demonstration.
  k.tree(ax, (10, (5, 2, 7), (15, None, 20)), x=8.0, y=7.0, dx=3.0, dy=1.5, active_node=5)
        -> Binary tree. Nodes are values or (val, left, right) tuples.
  k.grid(ax, [[1,2],[3,4]], x=8.0, y=5.0, cell_w=1.2, cell_h=1.2, highlight=[(0,1)])
        -> 2D matrix/grid (DP tables, mazes, graphs). highlight is a list of (row, col).
  k.block(ax, "ALU", x, y, w=2.6, h=1.4, active=False, size=24)
        -> a labeled functional-unit box for datapath/block diagrams (cache
           mapping, pipelining, hazards, addressing modes, DMA, fetch-decode-
           execute). active=True outlines it ACCENT -- the unit doing work in
           this step. Returns {"left","right","top","bottom","center"}: edge
           anchor points to hand to k.bus() instead of guessing coordinates.
  k.bus(ax, p1, p2, label=None, active=False)
        -> a right-angle wire between two k.block() anchors (e.g.
           rf["right"], alu["left"]). active=True makes it the signal path
           actually carrying data this step, thicker and ACCENT-colored.

DYNAMIC COMPOSITION FOR COMPLEX TOPICS:
  * For complex, novel topics (like Tower of Hanoi, Neural Networks, or Space-filling curves), DO NOT just look for a single built-in function. 
  * Instead, use standard Python loops, conditionals, and coordinate math to compose complex visuals out of generic primitives (k.block, k.circle, k.arrow, k.label, k.grid).
  * Example: To draw a custom stack of items, use a `for` loop to calculate the `y` coordinate and draw a `k.block` for each item.
  * Example: To draw a graph, calculate `(x, y)` for each node, draw `k.circle` for nodes, and `k.arrow` between them.
  * You are writing a Python script; use the full power of Python to dynamically adapt to the topic's requirements.
  * IMPORTANT COLOR POLICY: Do not hard-code arbitrary RGB/hex colors in generated
    scene code. Prefer the semantic scenekit palette (`k.FG`, `k.DIM`, `k.ONE`,
    `k.GOOD`, `k.BAD`, `k.WARN`, `k.ACCENT`). Use `k.ONE` and `k.ACCENT` for
    neutral distinctions, and reserve `k.GOOD`, `k.BAD`, and `k.WARN` for
    correct/wrong/caution states as specified below. If a custom color is truly
    necessary and no palette color is appropriate, keep it minimal and explain
    the semantic reason in the scene code.

LAYOUT RULES (these matter more than cleverness):
  * EVERY k. CALL OWNS AN EXCLUSIVE REGION OF THE FRAME. Two of them may
    never share space. This is checked against the real drawn geometry --
    the boxes, circles, panels and rules, not just the text -- so a diagram
    laid over another is always caught and always sent back. Arrows, strikes,
    braces and buses are the exception: they are meant to touch what they
    connect.
  * The title occupies y=7.6..8.6. Never draw anything else above y=7.4.
  * k.addition centred at y needs the whole band y-2.2 .. y+2.9 to itself.
  * k.dial with r=2.6 needs a 7.4x7.4 box around (cx, cy). With
    label_mode="signed" it needs a further 1.0 in every direction, which at
    cy=4.3 already reaches the title -- drop cy, or drop the outer labels.
  * k.code, k.table and k.curves are opaque panels: nothing else may be
    drawn inside their footprint, and k.curves fills its whole w x h box.
      * LAYOUT ZONES: You MUST use these strict horizontal zones to keep scenes consistent:
          - y=7.6..8.6: Title Zone (already enforced)
          - y=4.0..7.0: Primary Visualization Zone (Arrays, Trees, Code, Main Data)
          - y=1.5..3.5: Secondary Visualization Zone (Pointers, Variables, Comparisons)
          - y=0.85: Caption Zone (always safe)
      * Never place two elements in the same horizontal band unless they are small and widely separated on the x-axis. If a state feels crowded, split it into two states.
      * When a frame contains more than one major visual, assign one explicit
        zone to each and leave a visible gap. Do not solve an overlap by merely
        changing colors, font sizes, or z-order; move, resize, or split the
        visual.
      * GHOST STATES: To show movement or transitions, you can draw the previous state of an element with `alpha=0.3` and the new state with `alpha=1.0`, connected by an arrow.
      * Nothing may cross the frame edge. Keep every element within x=0.4..15.6
        and y=0.4..8.6. This too is measured on the drawn geometry, so an element
        that is *nearly* inside still fails.

COLOR RULES (measured, not eyeballed — k.GOOD vs k.BAD is a near-collision for
red-green colorblind viewers, about 8% of men, so color alone never carries
the point):
  * k.GOOD/k.BAD/k.WARN mean state (correct/wrong/caution). Never repurpose
    them as arbitrary identity colors for two things that are just different,
    not right-vs-wrong (use k.ONE and k.ACCENT for that instead, e.g. lo vs
    hi pointers).
  * Every time k.GOOD or k.BAD marks something, pair it with a second signal:
    a symbol (checkmark/cross), a text label, or position (e.g. above vs
    below a line) — never color as the only distinguishing cue between a good
    thing and a bad thing sitting in the same frame.
  * k.badge already does this (✓/✗ plus color) — prefer it over hand-rolled
    green/red text for a verdict.
'''

REVEAL_DOC = '''
PROGRESSIVE REVEAL — use this, it is what makes the video look constructed
rather than like a slideshow.

A state may declare `steps`, and its draw function then takes (ax, step) with
step running 0..steps-1. Draw the same frame each time, but include an element
only once the step has reached it:

    def s04(ax, step):
        k.title(ax, "Look at the middle element")
        k.array(ax, arr, y=4.5, lo=0, hi=15,
                mid=7 if step >= 1 else None,
                bracket="target is > 45" if step >= 2 else None)
        if step >= 2:
            k.caption(ax, "so the whole left half is dead")

    return [("s01", 0, s01), ("s04", 12, s04, {"steps": 3, "anchor": "the middle element"})]

  * `anchor` is optional: a short exact phrase from the narration. The frame
    will be cut to land on that word rather than on the sentence start. Copy
    the phrase verbatim from the sentences listed above.
  * Prefer 2-4 steps on any state that would otherwise sit still for more than
    8 seconds. This is cheaper and better than inventing a new diagram.
  * Step 0 must already be a sensible frame on its own.
'''


def build_prompt(script: Script, sec, sents: list[dict],
                 include_reveal: bool = True, previous_context: str = "") -> str:
    # Give the model the clock, not just the words. Without timings it cannot
    # tell that two adjacent cues are 30 seconds apart, and it leaves frames
    # sitting on screen long past the point they stop being interesting.
    numbered = "\n".join(
        f"  [{i}] t={s['start']:6.1f}s  {s['text']}" for i, s in enumerate(sents))
    total = sents[-1]["end"] if sents else 0.0
    prompt = textwrap.dedent(f"""
    You are the Coder agent for an educational video pipeline. Write Python that
    renders the still frames for ONE section of a video about
    "{script.title}" for an audience of {script.meta.get('audience','undergraduates')}.

    SECTION {sec.index}: {sec.title}

    ANIMATION BRIEF (what the visuals must show):
    {sec.anim}
    
    {previous_context}

    The narration is already recorded and measured. It runs {total:.0f} seconds.
    These are its sentences, with the time each is spoken and the index you must
    use to say when a frame appears:

{numbered}

    {API_DOC}
    {REVEAL_DOC if include_reveal else ""}

    Write a module with exactly this shape and nothing else:

        def states():
            \"\"\"Return a list of (name, cue_index, draw_fn[, opts]).\"\"\"
            def s01(ax):
                ...
            return [("s01", 0, s01), ("s02", 3, s02, {{"steps": 2}}), ...]

    Rules:
      * `cue_index` is the index of the sentence the frame appears ON. Indices
        must start at 0 and STRICTLY INCREASE. You may skip sentences, but you may NEVER go backward.
        The maximum valid cue_index for this section is {len(sents) - 1}.
      * PACING IS A HARD REQUIREMENT. Use the timestamps: no frame may sit for
        longer than 12 seconds. Subtract consecutive cue times to check
        yourself. Roughly {max(7, int(total // 9))} states for this section,
        plus reveal steps.
      * Each draw function draws one complete frame from scratch. Nothing is
        carried between frames.
      * Every frame carries a k.title(...) under 52 characters.
      * Use real, correct numbers, consistent frame to frame. A wrong value is
        worse than a plain frame.
      * COLOR DISCIPLINE: use only the documented semantic palette (`k.FG`,
        `k.DIM`, `k.ONE`, `k.GOOD`, `k.BAD`, `k.WARN`, `k.ACCENT`) unless a
        documented primitive requires another value. Never hard-code arbitrary
        hex/RGB colors merely for visual preference; color must communicate
        semantic state, not decoration.
      * INTENTIONAL RULE DEMONSTRATION: If the narration explicitly explains an illegal move or anti-pattern for the topic, you MUST actually draw the physically illegal state to show what NOT to do. You MUST also clearly mark it as illegal (e.g., use `k.title(ax, "ILLEGAL MOVE", color=k.BAD)` or `k.badge(ax, x, y, "X", color=k.BAD)`). Do NOT just draw a legal state and label it illegal.
      * CONTINUITY: If this is not the first section, you MUST maintain the same coordinates (`x`, `y`) for persistent data structures (like the main array or tree) that were used in the previous section. Do not let the main visualization jump up and down between scenes.
      * LAYOUT IS THE THING THAT USUALLY FAILS. Two elements in the same
        horizontal band will overlap and ruin the frame.
      * k.curves fills its whole w x h box. Never draw a k.table, k.array or
        k.code inside that box.
      * Pass `bracket` a plain string, never a tuple.
      * No imports, no file IO, no prints. `k` is already available.
      * PRE-FLIGHT CONTRACT: use only the documented k.* signatures and valid
        literal data. k.hanoi accepts exactly three peg lists; never pass four
        pegs or another variant. k.grid must be rectangular, k.table rows must
        have equal widths, and array/pointer indices must stay inside the data.
        If a topic needs a different structure, compose it from the generic
        primitives instead of inventing an undocumented k.* call.

    Output ONLY the Python code, no prose, no markdown fences.
    """).strip()

    from . import project
    block = project.audience_brief_block(script)
    if block:
        return prompt + "\n\nTARGETING (honour this when coding the frames):\n" + block

    return prompt


def strip_fences(code: str) -> str:
    code = code.strip()
    m = re.match(r"^```(?:python)?\s*\n(.*?)\n```\s*$", code, re.S)
    return m.group(1) if m else code


_LITERAL_MISSING = object()
_ALLOWED_PRIMITIVES = {
    "title", "caption", "label", "bits", "bit_brace", "arrow", "strike",
    "badge", "compare", "addition", "number_line", "dial", "register",
    "array", "predicate_strip", "code", "table", "rectangle", "curves",
    "hanoi", "tree", "grid", "block", "bus", "circle",
}


def _literal(node):
    try:
        return ast.literal_eval(node)
    except (ValueError, TypeError, MemoryError, RecursionError):
        return _LITERAL_MISSING


def _argument(node: ast.Call, position: int, name: str):
    """Get a positional or keyword argument without executing model code."""
    if len(node.args) > position:
        return node.args[position]
    for kw in node.keywords:
        if kw.arg == name:
            return kw.value
    return None


def _source_value(node):
    value = _literal(node)
    if value is not _LITERAL_MISSING:
        return value
    try:
        return ast.unparse(node)
    except Exception:
        return "<dynamic>"


def trace_scene_source(code: str) -> dict:
    """Return a JSON-serializable trace of documented ``k.*`` calls.

    The trace is static by design: generated code is untrusted model output and
    must not be executed merely to inspect it. Literal arguments are preserved as
    values; dynamic expressions are represented by their source text.
    """
    tree = ast.parse(code)
    calls = []
    primitive_counts: dict[str, int] = {}
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name) and node.func.value.id == "k"):
            continue
        primitive = node.func.attr
        primitive_counts[primitive] = primitive_counts.get(primitive, 0) + 1
        fn = _containing_function(tree, node)
        calls.append({
            "line": node.lineno,
            "state": fn.name if fn is not None else "<module>",
            "primitive": primitive,
            "args": [_source_value(arg) for arg in node.args],
            "keywords": {kw.arg: _source_value(kw.value) for kw in node.keywords if kw.arg},
        })
    calls.sort(key=lambda item: item["line"])
    states = [node.name for node in tree.body
              if isinstance(node, ast.FunctionDef) and node.name == "states"]
    return {"states_functions": states, "primitive_counts": primitive_counts, "calls": calls}


def _containing_function(tree: ast.AST, target: ast.AST) -> ast.FunctionDef | None:
    """Return the generated state function containing target, if any."""
    for fn in (n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
        if any(child is target for child in ast.walk(fn)):
            return fn
    return None


def _has_intent_marker(fn: ast.FunctionDef | None) -> bool:
    if fn is None:
        return False
    markers = ("illegal", "invalid", "not allowed", "not valid", "wrong", "anti-pattern", "bad move")
    text = " ".join(str(n.value).lower() for n in ast.walk(fn)
                     if isinstance(n, ast.Constant) and isinstance(n.value, str))
    return any(marker in text for marker in markers)


#: Environments where a bare '&' is a legitimate column/alignment separator
#: rather than a LaTeX special character that needs escaping.
_LATEX_AMPERSAND_ENVIRONMENTS = (
    "align", "align*", "alignat", "alignat*", "eqnarray", "eqnarray*",
    "matrix", "pmatrix", "bmatrix", "vmatrix", "Vmatrix", "array",
    "tabular", "cases", "aligned",
)


def _check_latex_string(text: str, func_name: str, lineno: int) -> list[str]:
    """Flag raw LaTeX special characters that reliably crash the compiler.

    This is deliberately narrow: it only flags '&', '%', and '#' when they
    appear unescaped outside an environment that legitimately uses '&' as a
    separator, plus unbalanced (unescaped) braces. It does not attempt to
    validate LaTeX syntax in general.
    """
    errors: list[str] = []

    raw_math_glyphs = "".join(char for char in text if ord(char) > 127)
    if raw_math_glyphs:
        errors.append(
            f"{func_name}() contains raw Unicode math glyph(s) "
            f"{raw_math_glyphs!r} (line {lineno}); use ASCII LaTeX commands "
            "such as \\rangle and \\langle instead"
        )

    if re.search(r"\\text\{[^{}\n]*\^\\[A-Za-z]+", text):
        errors.append(
            f"{func_name}() uses math superscript syntax inside \\text{{}} "
            f"(line {lineno}); move it outside \\text{{}} or write the "
            "word in text mode"
        )

    has_tabular_env = any(
        f"begin{{{env}}}" in text for env in _LATEX_AMPERSAND_ENVIRONMENTS
    )

    for match in re.finditer(r"(\\*)([&%#])", text):
        backslashes, char = match.groups()
        if len(backslashes) % 2 == 1:
            # An odd number of backslashes means this occurrence is escaped
            # (e.g. r"\&"); an even number (including zero) means the
            # backslashes themselves are literal and the special character
            # that follows is still raw.
            continue
        if char == "&" and has_tabular_env:
            continue
        errors.append(
            f"{func_name}() contains an unescaped '{char}' (line {lineno}); "
            f"use '\\{char}' or LaTeX will fail to compile"
        )

    # Brace balance, ignoring escaped braces (\{ \}), which are literal glyphs.
    unescaped = re.sub(r"\\[{}]", "", text)
    if unescaped.count("{") != unescaped.count("}"):
        errors.append(
            f"{func_name}() has unbalanced braces (line {lineno}); "
            "LaTeX will fail to compile"
        )

    return errors


#: Mobject/VMobject instance methods whose real signature takes no **kwargs,
#: so a keyword-argument mismatch caught via inspect.signature() will match
#: Manim's own runtime TypeError exactly. Methods that accept **kwargs (e.g.
#: scale, arrange, rotate) are deliberately excluded — checking them would
#: never catch anything since **kwargs swallows any name.
_MANIM_NO_KWARGS_METHODS = (
    "next_to",
    "move_to",
    "to_edge",
    "align_to",
    "set_color",
    "become",
    "shift",
    # VMobject-only (not on the Mobject base -- see the VMobject fallback in
    # _check_manim_kwarg_signatures). Both are a real, confirmed production
    # crash trap: the *constructor* kwarg is stroke_width=/fill_color=/
    # fill_opacity=, but the *setter method* drops the stroke_/fill_ prefix
    # (set_stroke(width=...), set_fill(color=..., opacity=...)) -- an LLM
    # reusing the constructor's kwarg name on the method crashes with
    # "got an unexpected keyword argument", exactly as happened with
    # `.animate.set_stroke(stroke_width=...)` in production.
    "set_stroke",
    "set_fill",
)


def _manim_module():
    """Best-effort lazy import of the installed manim package.

    Returns ``None`` when manim is not installed rather than raising, so
    SceneKit-only installs are unaffected.
    """
    try:
        import manim
        return manim
    except Exception:
        return None


def _bound_names(tree: ast.AST) -> set[str]:
    """Collect every name bound anywhere in the module.

    Deliberately flat (whole-module, not scope-aware): the goal is only to
    avoid false positives on legitimately-defined names, not to reproduce
    real Python scoping. Missing a scope violation is fine; flagging a name
    the code actually defines is not.
    """
    bound: set[str] = set()

    def add_target(target: ast.AST) -> None:
        if isinstance(target, ast.Name):
            bound.add(target.id)
        elif isinstance(target, (ast.Tuple, ast.List)):
            for elt in target.elts:
                add_target(elt)
        elif isinstance(target, ast.Starred):
            add_target(target.value)

    def add_args(args: ast.arguments) -> None:
        for arglist in (args.posonlyargs, args.args, args.kwonlyargs):
            for arg in arglist:
                bound.add(arg.arg)
        if args.vararg:
            bound.add(args.vararg.arg)
        if args.kwarg:
            bound.add(args.kwarg.arg)

    for node in ast.walk(tree):
        if isinstance(node, (ast.Import,)):
            for alias in node.names:
                bound.add((alias.asname or alias.name).split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                bound.add(alias.asname or alias.name)
        elif isinstance(node, (ast.Assign, ast.AugAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                add_target(target)
        elif isinstance(node, ast.AnnAssign):
            add_target(node.target)
        elif isinstance(node, getattr(ast, "NamedExpr", ())):
            add_target(node.target)
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            add_target(node.target)
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                if item.optional_vars:
                    add_target(item.optional_vars)
        elif isinstance(node, ast.ExceptHandler):
            if node.name:
                bound.add(node.name)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            bound.add(node.name)
            add_args(node.args)
        elif isinstance(node, ast.Lambda):
            add_args(node.args)
        elif isinstance(node, ast.ClassDef):
            bound.add(node.name)
        elif isinstance(node, ast.comprehension):
            add_target(node.target)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            bound.update(node.names)

    return bound


#: Common web/CSS/matplotlib color names that do not exist in Manim's
#: palette, mapped to real Manim constants that cover the same intent.
#: Manim's own color family only goes as far as RED/BLUE/GREEN/TEAL/PURPLE/
#: PINK/ORANGE/YELLOW/GREY/GOLD/MAROON (each with _A.._E shades) plus a
#: PURE_/DARK_/LIGHT_/LOGO_ prefix set -- a "CSS-standard" name like CYAN or
#: MAGENTA outside that set is a plausible-sounding but real recurring
#: hallucination (seen twice in production on the same project), not a typo
#: worth treating as generic. Every value here was checked against the
#: installed manim's actual `dir()` before being added.
_COMMON_COLOR_MISTAKES: dict[str, tuple[str, ...]] = {
    "CYAN": ("PURE_CYAN", "TEAL"),
    "MAGENTA": ("PURE_MAGENTA", "PINK", "PURPLE"),
    "LIME": ("PURE_GREEN", "GREEN"),
    "NAVY": ("DARK_BLUE", "BLUE_E"),
    "INDIGO": ("PURPLE", "DARK_BLUE"),
    "VIOLET": ("PURPLE", "PURPLE_A"),
    "CRIMSON": ("RED", "RED_E"),
    "SILVER": ("GREY", "GREY_A"),
    "CORAL": ("ORANGE", "RED"),
    "TURQUOISE": ("TEAL", "PURE_CYAN"),
    "AQUA": ("PURE_CYAN", "TEAL"),
    "SALMON": ("PINK", "RED_A"),
    "LAVENDER": ("PURPLE_A", "LIGHT_PINK"),
    "IVORY": ("WHITE", "GREY_A"),
    "OLIVE": ("GREEN", "GOLD"),
}


#: Production-observed hallucinated manim identifiers, mapped to the real
#: API the model almost certainly meant. Verified against the installed
#: manim's actual ``dir()`` before adding: DashedLine and
#: SurroundingRectangle both exist; there is no GlowDot (plain Dot is the
#: closest real class). Kept separate from ``_COMMON_COLOR_MISTAKES``
#: because only a subset is safe for deterministic rewrite (see
#: ``autofix_common_identifier_mistakes``) -- the rest is hint-only.
_COMMON_IDENTIFIER_MISTAKES: dict[str, tuple[str, ...]] = {
    "DashLine": ("DashedLine",),
    "SurroundingSubspace": ("SurroundingRectangle",),
    "GlowDot": ("Dot",),
    # numpy-style origin constant; manim's is ORIGIN. Hint-only because ZERO
    # may also be meant as a scalar.
    "ZERO": ("ORIGIN", "0"),
    # Layout *widget* names the model reaches for because they exist in every
    # other drawing library. Measured live: "section 02: rejected before
    # write -- 'Panel' is not defined (line 457)", which costs a full
    # regeneration to discover. These are hint-only (see the split note
    # below): a panel is usually a Rectangle, but a `Panel(...)` call could
    # carry kwargs a Rectangle rejects, and trading a NameError for a
    # TypeError is not an improvement. The hint still turns a blind retry
    # into a guided one.
    "Panel": ("Rectangle", "RoundedRectangle"),
    "Card": ("RoundedRectangle", "Rectangle"),
    "Box": ("Rectangle", "Square"),
    "Frame": ("Rectangle", "SurroundingRectangle"),
    "Container": ("VGroup", "Group"),
    "Label": ("Text", "MarkupText"),
    "Divider": ("Line", "DashedLine"),
    "Separator": ("Line", "DashedLine"),
    "Bullet": ("Dot", "MathTex"),
    "Callout": ("RoundedRectangle", "SurroundingRectangle"),
}

#: Names in this map are rewritten without an LLM round-trip (same
#: rationale as ``autofix_common_color_mistakes``): the replacement is
#: unambiguous and API-compatible. ``GlowDot`` is deliberately excluded --
#: ``Dot(...)`` accepts different kwargs, so silently swapping it could
#: trade a NameError for a TypeError; it stays hint-only.
_AUTOFIX_IDENTIFIERS: dict[str, str] = {
    "DashLine": "DashedLine",
    "SurroundingSubspace": "SurroundingRectangle",
}


def autofix_common_identifier_mistakes(code: str) -> tuple[str, list[str]]:
    """Deterministically rewrite an unambiguous hallucinated identifier.

    Same contract and accepted tradeoffs as
    ``autofix_common_color_mistakes`` (word-boundary substitution, may in
    principle touch a matching string literal -- vanishingly unlikely for
    these CamelCase class names).
    """
    if not isinstance(code, str) or not code.strip():
        return code, []

    applied: list[str] = []

    for bad_name, replacement in _AUTOFIX_IDENTIFIERS.items():
        pattern = re.compile(rf"\b{bad_name}\b")
        if pattern.search(code):
            code = pattern.sub(replacement, code)
            applied.append(f"{bad_name} -> {replacement}")

    return code, applied


#: A one-letter Manim colour-shade suffix (``RED_A`` .. ``GREY_E``). A shade
#: is exactly one capital letter after the *last* underscore, so a family
#: whose own tail is longer (``PURE_CYAN``, ``DARK_BLUE``, ``LIGHT_PINK``)
#: never matches -- those are whole names, not a family plus a shade.
_COLOR_SHADE_SUFFIX = re.compile(
    r"^(?P<base>[A-Z][A-Z0-9_]*)_(?P<shade>[A-Z])$"
)

#: Identifier-shaped tokens, used to find candidate colour names without
#: guessing at call syntax. Colour constants are identifiers wherever they
#: appear (``color=RED``, ``t2c={"RED": ...}``, ``set_fill(RED)``).
_IDENTIFIER_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


#: Manim really does define ``DARK_BLUE``, ``DARK_BROWN`` and ``DARK_GRAY``,
#: which makes ``DARK_GREEN`` look like a member of a family it is not in --
#: the model generalises the pattern instead of checking. Measured live:
#: `section 08: rejected before write -- 'DARK_GREEN' is not defined`, which
#: costs a full regeneration to discover.
_COLOR_INTENSITY_PREFIX = re.compile(
    r"^(?P<intensity>DARK|DARKER|LIGHT|LIGHTER)_(?P<family>[A-Z][A-Z0-9_]*)$"
)

_COLOR_INTENSITY_SUFFIX = re.compile(
    r"^(?P<family>[A-Z][A-Z0-9]*)_(?P<intensity>DARK|DARKER|LIGHT|LIGHTER)$"
)

#: Which real shade an invented intensity maps to, most extreme first. A
#: family's shades run ``_A`` (lightest) to ``_E`` (darkest); the fallback is
#: the family colour itself, which is always a real constant.
_INTENSITY_SHADES: dict[str, tuple[str, ...]] = {
    "DARK": ("_E", "_D", "_C"),
    "DARKER": ("_E", "_D"),
    "LIGHT": ("_A", "_B", "_C"),
    "LIGHTER": ("_A", "_B"),
}


def _resolve_intensity_name(
    name: str,
    real_colors: frozenset[str],
) -> str | None:
    """Resolve ``DARK_GREEN``-style names to a real constant, else ``None``.

    Prefers the matching shade of the named family (``DARK_GREEN`` ->
    ``GREEN_E``) so the intent survives, falls back to the family itself, and
    then to the curated table for families that are not manim names at all
    (``DARK_CYAN`` -> ``PURE_CYAN``). Returns ``None`` for anything it cannot
    place, because a wrong colour is worse than a retry.
    """

    match = _COLOR_INTENSITY_PREFIX.match(name)
    if match is None:
        # Suffix word order (BLUE_DARK, GREEN_LIGHT) is the same mistake.
        match = _COLOR_INTENSITY_SUFFIX.match(name)
    if match is None:
        return None

    family = match.group("family")

    if real_colors and family in real_colors:
        for suffix in _INTENSITY_SHADES[match.group("intensity")]:
            candidate = f"{family}{suffix}"
            if candidate in real_colors:
                return candidate
        return family

    curated = _COMMON_COLOR_MISTAKES.get(family)
    if curated is not None:
        return curated[0]

    return None


def _manim_color_names() -> frozenset[str]:
    """Every colour constant the installed manim actually defines.

    Read off the module rather than hardcoded: manim exports each palette
    colour as a ``ManimColor`` instance, so ``dir()`` plus an isinstance
    check *is* the palette, and a hand-maintained list would rot the first
    time a shade is added. Returns an empty frozenset when manim cannot be
    imported (the SceneKit-only install case); callers then fall back to the
    curated table alone.
    """
    manim = _manim_module()
    if manim is None:
        return frozenset()

    try:
        from manim.utils.color.core import ManimColor
    except Exception:
        ManimColor = getattr(manim, "ManimColor", None)
        if ManimColor is None:
            return frozenset()

    names: set[str] = set()
    for name in dir(manim):
        try:
            value = getattr(manim, name)
        except Exception:
            continue
        if isinstance(value, ManimColor):
            names.add(name)

    return frozenset(names)


def _resolve_color_name(
    name: str,
    real_colors: frozenset[str],
    local_names: frozenset[str],
) -> str | None:
    """Map one hallucinated colour identifier to a real one, else ``None``.

    Three shapes resolve, all pre-verified against the installed palette:

    * a curated web/CSS name (``CYAN``, ``MAGENTA``, ...) -> its table
      replacement;
    * a curated name with an invented shade (``CYAN_A``, ``CYAN_B``) -> the
      same replacement, with the suffix dropped because the substituted
      family defines no shades (``PURE_CYAN`` has no ``_A``); where the
      replacement *does* have the shade, it is kept;
    * a real family carrying an invented shade (``PINK_A``, ``ORANGE_B``,
      ``RED_M`` -- Manim's shades stop at ``_E``) -> the family itself.

    A name the module binds itself (``local_names``) is never touched, even
    when it is also a curated mistake. Production scenes legitimately define
    their own palette -- ``ORANGE_A = "#FFCC80"`` next to ``ORANGE_B =
    "#FFA726"`` in ``projects/JKSSB Computer Awareness/.../scene_05.py`` --
    and rewriting those definitions would collapse two deliberate colours
    into one, which is exactly the kind of silent corruption this fixer must
    not do. A name that is real in the installed manim is likewise never
    touched, which keeps this a no-op on correct code: ``RED_A``/``BLUE_B``/
    ``GREEN_A`` are all genuine constants.
    """
    if name in real_colors or name in local_names:
        return None

    curated = _COMMON_COLOR_MISTAKES.get(name)
    if curated is not None:
        return curated[0]

    intensity = _resolve_intensity_name(name, real_colors)
    if intensity is not None:
        return intensity

    match = _COLOR_SHADE_SUFFIX.match(name)
    if match is None:
        return None

    base = match.group("base")

    if real_colors and base in real_colors:
        return base

    candidates = _COMMON_COLOR_MISTAKES.get(base)
    if candidates is None:
        return None

    replacement = candidates[0]

    if real_colors and f"{replacement}_{match.group('shade')}" in real_colors:
        return f"{replacement}_{match.group('shade')}"

    return replacement


def autofix_common_color_mistakes(code: str) -> tuple[str, list[str]]:
    """Deterministically rewrite a known-bad color name to a real one.

    ``_COMMON_COLOR_MISTAKES`` already turns this class of hallucination
    into an actionable retry hint (a concrete "use X instead" message fed
    back to the LLM), but a model can still ignore that hint and repeat the
    same guess on the next attempt -- CYAN in particular has been observed
    doing exactly that in production. Since the fix for every name in that
    map is unambiguous and pre-verified against the installed manim, there
    is no reason to spend a full LLM round-trip (and a retry-budget slot)
    catching it after the fact every single time: rewrite it before
    validation ever runs instead.

    The lookup is generalised past the curated table by reading the real
    palette off the installed manim (``_manim_color_names``): a name that is
    not a real constant but resolves through the table -- with or without an
    invented shade suffix (``CYAN_A``/``CYAN_B``) -- is rewritten, and so is
    a real family wearing an invented shade (``PINK_A``, ``RED_M``). That
    suffix case was the production leak the table missed: ``manim:
    auto-fixed hallucinated color name(s): CYAN -> PURE_CYAN`` was logged
    while ``CYAN_A``/``CYAN_B`` still reached the renderer as a NameError.

    Intentionally narrow and mechanical, mirroring
    ``motion_compiler._normalize_manim19``'s own compatibility-alias
    substitutions -- this must not grow into a generic code-repair
    mechanism. A plain identifier substitution (not an AST-scoped one)
    can in principle touch matching text inside a string literal too; this
    is the same accepted tradeoff ``_normalize_manim19`` already makes for
    its ``UP_LEFT``/``UP_RIGHT``/etc. aliases, and one of these color names
    appearing as arbitrary narration/label text is exactly as unlikely here.

    The module's own bindings are the one thing the substitution *is*
    checked against, via ``_bound_names``: a name the scene defines is a
    colour to that scene whatever manim calls it, and is left alone.

    Returns ``(patched_code, fixes_applied)`` so a caller can log what
    changed; ``fixes_applied`` is empty (and ``patched_code == code``) when
    nothing matched.
    """
    if not isinstance(code, str) or not code.strip():
        return code, []

    # A module that does not parse is not repaired here at all: without an
    # AST there is no way to tell a hallucinated colour from a name the scene
    # defines itself, and the pre-write gate rejects it regardless.
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return code, []

    real_colors = _manim_color_names()

    # Names this module binds itself.
    local_names = frozenset(_bound_names(tree))

    applied: list[str] = []
    seen: set[str] = set()

    def rewrite(match: "re.Match[str]") -> str:
        name = match.group(0)
        replacement = _resolve_color_name(name, real_colors, local_names)

        if replacement is None or replacement == name:
            return name

        entry = f"{name} -> {replacement}"
        if entry not in seen:
            seen.add(entry)
            applied.append(entry)

        return replacement

    code = _IDENTIFIER_RE.sub(rewrite, code)

    return code, applied


#: Manim mobject classes that are not VMobjects, so ``VGroup(...)`` refuses
#: them at construction time. Read from the installed manim (every ``Mobject``
#: subclass that is not a ``VMobject`` subclass) so it tracks the real
#: runtime; this frozenset is the fallback for an install where manim cannot
#: be imported.
_NON_VMOBJECT_CLASS_FALLBACK = frozenset({
    "ComplexValueTracker",
    "Group",
    "ImageMobject",
    "ImageMobjectFromCamera",
    "Mobject",
    "Mobject1D",
    "Mobject2D",
    "PGroup",
    "PMobject",
    "Point",
    "PointCloudDot",
    "ValueTracker",
})


def _non_vmobject_class_names() -> frozenset[str]:
    """Names of mobject classes the installed manim does not make VMobjects."""

    manim = _manim_module()
    if manim is None:
        return _NON_VMOBJECT_CLASS_FALLBACK

    try:
        from manim import Mobject, VMobject
    except Exception:
        return _NON_VMOBJECT_CLASS_FALLBACK

    names: set[str] = set()

    for name in dir(manim):
        try:
            value = getattr(manim, name)
        except Exception:
            continue
        if not isinstance(value, type):
            continue
        try:
            if issubclass(value, Mobject) and not issubclass(value, VMobject):
                names.add(name)
        except TypeError:
            continue

    return frozenset(names) or _NON_VMOBJECT_CLASS_FALLBACK


def _call_class_name(func: ast.AST) -> str | None:
    """The bare class name of a ``Name(...)`` / ``module.Name(...)`` call."""

    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def _absolute_offset(
    lines: list[str],
    line_starts: list[int],
    lineno: int,
    col: int,
) -> int:
    """Convert an ast (byte) column into a character offset into the source.

    ``col_offset``/``end_col_offset`` are UTF-8 byte offsets measured from
    the start of the line, while the source is indexed in characters; on a
    line holding a non-ASCII glyph before the token being rewritten the raw
    byte column would slice mid-identifier. Same conversion
    ``manim_compat._string_arg_fixes`` makes for its own string edits.
    """
    idx = lineno - 1
    if not (0 <= idx < len(lines)):
        return col

    prefix = lines[idx].encode("utf-8")[:col]

    return line_starts[idx] + len(prefix.decode("utf-8", "ignore"))


def _vgroup_non_vmobject_args(
    call: ast.Call,
    non_vmobject_names: set[str],
    non_vmobject_classes: frozenset[str],
) -> list[str]:
    """Non-VMobject arguments of one ``VGroup(...)`` call, by description.

    Recurses through nested ``VGroup(...)`` arguments: an outer group holding
    a nested group that holds an image is just as un-constructible as one
    holding the image directly, so both call sites need rewriting. Anything
    the recursion cannot prove (``*args``, a variable holding a list, an
    attribute, an f-string) contributes nothing -- ambiguity means "leave it
    alone".
    """

    offenders: list[str] = []

    for arg in call.args:
        if isinstance(arg, ast.Name) and arg.id in non_vmobject_names:
            offenders.append(arg.id)
            continue

        if not isinstance(arg, ast.Call):
            continue

        class_name = _call_class_name(arg.func)

        if class_name in non_vmobject_classes:
            offenders.append(f"{class_name}()")
        elif class_name == "VGroup":
            offenders.extend(
                _vgroup_non_vmobject_args(
                    arg, non_vmobject_names, non_vmobject_classes
                )
            )

    return offenders


def _rebinds_vgroup_foreignly(tree: ast.AST) -> bool:
    """Whether the module defines its own ``VGroup`` that we did not inject.

    The geometry guard wraps ``VGroup`` so that a scene building one around a
    raster mobject falls back to ``Group`` at runtime, and the guard is
    injected *before* the autofixes below run.  ``_bound_names`` then reported
    ``VGroup`` as rebound, the bail-out treated the module as foreign, and the
    guard silently disabled the static fix it is meant to complement --
    measured as a failing pre-write test with the call site left as ``VGroup``.

    Our forwarder is recognisable by its ``_p2r_vgroup_ctor = VGroup`` alias,
    and it forwards to the real ``VGroup``, so call sites are still manim's.
    """

    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue

        # Two accepted forms of the alias: the original `_p2r_vgroup_ctor =
        # VGroup`, and the idempotent `globals().get("_p2r_vgroup_ctor") or
        # VGroup` that a scene carrying two copies of the guard needs (a plain
        # binding in the second copy captures the first wrapper and recurses).
        # Matching only the first form made this detector miss the second --
        # measured as a failing pre-write test with the call site left as
        # VGroup after the alias changed.
        value = node.value
        is_vgroup_alias = (
            isinstance(value, ast.Name) and value.id == "VGroup"
        ) or (
            isinstance(value, ast.BoolOp)
            and any(
                isinstance(part, ast.Name) and part.id == "VGroup"
                for part in ast.walk(value)
            )
        )

        if not is_vgroup_alias:
            continue

        for target in node.targets:
            if isinstance(target, ast.Name) and target.id == "_p2r_vgroup_ctor":
                return False

    return True


def autofix_vgroup_with_non_vmobjects(code: str) -> tuple[str, list[str]]:
    """Rewrite a ``VGroup(...)`` holding a non-VMobject into ``Group(...)``.

    Production crash (a Blender-still section): ``cpu_photo =
    ImageMobject(png)`` followed by ``cpu_group = VGroup(cpu_photo,
    cpu_label)`` raises ``TypeError: Only values of type VMobject can be
    added as submobjects of VGroup`` mid-render, after minutes of animation.
    The prompt already tells the model to combine raster inserts with
    ``Group(...), never VGroup(...)`` and it still happens, so the rewrite is
    done mechanically here instead of spending a regeneration on it.

    Deliberately conservative -- a wrong ``VGroup`` -> ``Group`` is worse than
    a retry, so only shapes that are provable from the module's own source are
    touched:

    * the offending argument is a plain name bound *only* by
      ``name = <NonVmobject>(...)`` assignments. A name bound by anything else
      anywhere in the module (a ``for`` target, a ``with`` item, a parameter,
      an import, a second assignment whose value is not a known non-VMobject
      constructor) is ambiguous and skipped;
    * or the argument is itself a direct ``<NonVmobject>(...)`` call, or a
      nested ``VGroup(...)`` that recursively contains one;
    * ``VGroup(*items)``, ``VGroup(**kwargs)``, ``self.attr`` arguments and
      every other shape are left alone.

    Returns ``(patched_code, fixes_applied)``; empty/unchanged when nothing
    matched. Idempotent: the rewritten call site is a ``Group`` call, so a
    second pass has no ``VGroup(`` left to consider there.
    """
    if not isinstance(code, str) or not code.strip():
        return code, []

    try:
        tree = ast.parse(code)
    except SyntaxError:
        return code, []

    bound = _bound_names(tree)

    if "VGroup" in bound and _rebinds_vgroup_foreignly(tree):
        # VGroup is rebound by this module, so the call sites are not
        # necessarily manim's VGroup at all -- leave them untouched.
        return code, []

    non_vmobject_classes = _non_vmobject_class_names()

    assignments: dict[str, set[str | None]] = {}
    assigned_names: set[str] = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            targets = node.targets
            value = node.value
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
            value = node.value
        else:
            continue

        ctor = (
            _call_class_name(value.func)
            if isinstance(value, ast.Call)
            else None
        )

        for target in targets:
            if not isinstance(target, ast.Name):
                continue
            assignments.setdefault(target.id, set()).add(ctor)
            assigned_names.add(target.id)

    # Every binding that is not one of the plain assignments above (for/with
    # targets, parameters, imports, walrus, ...) makes a name ambiguous.
    other_bindings = bound - assigned_names

    non_vmobject_names = {
        name
        for name, ctors in assignments.items()
        if name not in other_bindings
        and None not in ctors
        and ctors
        and ctors <= non_vmobject_classes
    }

    lines = code.splitlines(True)
    line_starts = [0]
    for line in lines:
        line_starts.append(line_starts[-1] + len(line))

    edits: list[tuple[int, int, str]] = []
    applied: list[str] = []

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue

        func = node.func
        if not (isinstance(func, ast.Name) and func.id == "VGroup"):
            continue

        offenders = _vgroup_non_vmobject_args(
            node, non_vmobject_names, non_vmobject_classes
        )

        if not offenders:
            continue

        start = _absolute_offset(
            lines, line_starts, func.lineno, func.col_offset
        )
        end = _absolute_offset(
            lines,
            line_starts,
            getattr(func, "end_lineno", func.lineno) or func.lineno,
            getattr(func, "end_col_offset", func.col_offset)
            or func.col_offset,
        )

        edits.append((start, end, "Group"))
        applied.append(
            f"VGroup -> Group on line {func.lineno} (holds "
            + ", ".join(offenders)
            + ")"
        )

    if not edits:
        return code, []

    # Right to left, so the earlier offsets stay valid.
    patched = code
    for start, end, replacement in sorted(edits, reverse=True):
        patched = patched[:start] + replacement + patched[end:]

    return patched, applied


def _check_undefined_manim_names(tree: ast.AST) -> list[str]:
    """Flag identifiers that are neither imported, assigned, nor a builtin.

    Generated Manim code routinely hallucinates plausible-looking but
    nonexistent identifiers (``RED_M``, ``BLUE_L``, ``ease_out_sine``) that
    only surface as a ``NameError`` mid-render, after minutes of animation
    have already played. Catching them statically costs nothing and needs
    no LLM round-trip.
    """
    manim = _manim_module()
    if manim is None:
        return []

    import builtins as _builtins

    known = set(dir(manim)) | set(dir(_builtins)) | {"__name__", "__file__"}
    known |= _bound_names(tree)

    errors: list[str] = []
    seen: set[tuple[str, int]] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            if node.id in known:
                continue
            key = (node.id, node.lineno)
            if key in seen:
                continue
            seen.add(key)
            suggestion = _COMMON_IDENTIFIER_MISTAKES.get(node.id)
            if suggestion is not None:
                hint = (f" Manim has no {node.id} — use "
                        f"{' or '.join(suggestion)} instead.")
            else:
                color_suggestion = _COMMON_COLOR_MISTAKES.get(node.id)
                if color_suggestion is not None:
                    hint = (f" Manim has no {node.id} — use "
                            f"{' or '.join(color_suggestion)} instead.")
                elif node.id in _MANIM_SAFE_IMPORTS:
                    hint = (f" '{node.id}' is an allowed import, not a "
                            f"builtin — add `import {node.id}` at the top "
                            f"of the module.")
                else:
                    hint = ""
            errors.append(
                f"'{node.id}' is not defined (line {node.lineno}); "
                "this looks like a hallucinated manim/numpy identifier — "
                f"use a real one or define it.{hint}"
            )

    return errors


#: Constructor kwargs the generator invents that crash at render time, with
#: the shape it should have used. Measured on lesson 06, five separate renders:
#:
#:     TypeError: Mobject.__init__() got an unexpected keyword argument 'side_length'
#:
#: from ``Rectangle(side_length=0.25, ...)``. Manim's Rectangle takes width and
#: height; ``side_length`` is the Square-style spelling (and a Box primitive in
#: other libraries). A regeneration is the wrong price for a rename, so the
#: autofix below rewrites it and this table covers the cases it cannot.
_KWARG_RENAMES: dict[tuple[str, str], tuple[tuple[str, str], ...]] = {
    ("Rectangle", "side_length"): (("width", "side_length"), ("height", "side_length")),
    ("Square", "side_length"): (("width", "side_length"), ("height", "side_length")),
    ("Rectangle", "size"): (("width", "size"), ("height", "size")),
}


def autofix_fadeout_group_members(code: str) -> tuple[str, list[str]]:
    """Point ``FadeOut`` at the variant that detaches group members.

    ``FadeOut`` only hides its target.  When the target is a *member of a
    displayed group*, a later ``Indicate`` (or any restore of that group)
    brings the hidden label back to full opacity, printed on top of whatever
    replaced it.

    Measured in lesson 04 section 07, in the delivered video: ``cu_text``
    ("Ready") was faded out but stayed a member of ``cu_panel``, and

        Indicate(cu_panel, color=GREEN_A)

    restored the family -- so every later frame showed "Opcode: ADD",
    "Ready" and "Operands: 2, 3" printed through each other.  Detaching on
    the way out fixed it, verified by re-rendering the scene.
    """

    return _rename_call(code, "FadeOut", "_p2r_fade_out")


def _rename_call(code: str, old_name: str, new_name: str) -> tuple[str, list[str]]:
    """Rename top-level calls of `old_name` to `new_name`, offset-exact."""

    if not isinstance(code, str) or f"{old_name}(" not in code:
        return code, []

    try:
        tree = ast.parse(code)
    except SyntaxError:
        return code, []

    lines = code.splitlines(keepends=True)
    fixes: list[str] = []

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue

        func = node.func

        if not (isinstance(func, ast.Name) and func.id == old_name):
            continue

        row = node.lineno - 1
        line = lines[row]
        col = _char_col(line, node.col_offset)

        # A substring check, not startswith: the call is normally nested
        # inside self.play(...), so the columns before it are not whitespace.
        if line[col:col + len(old_name) + 1] != f"{old_name}(":
            continue

        lines[row] = (line[:col] + new_name + "("
                      + line[col + len(old_name) + 1:])
        fixes.append(f"line {node.lineno}")

    if not fixes:
        return code, []

    return "".join(lines), fixes


def autofix_set_width_height_compat(code: str) -> tuple[str, list[str]]:
    """Rewrite ``set_width``/``set_height`` to the real sizing methods.

    This manim has no such method: ``Mobject.__getattr__`` *fabricates* one for
    any attribute starting with ``set_``, and the fabricated setter assigns the
    ``width``/``height`` property. So the call looks fine and ``hasattr``
    confirms it -- the failure is at the keyword::

        pbar_fill.set_width(0.01, stretch=True)
        TypeError: Mobject.__getattr__.<locals>.setter() got an unexpected
        keyword argument 'stretch'

    which killed lesson 01 section 05, a section that had never rendered. The
    real methods are ``stretch_to_fit_width`` (what ``stretch=True`` meant) and
    ``scale_to_fit_width`` (what a plain call meant); same for height.

    The ``stretch=True`` form is matched first, or its argument list would
    swallow the keyword into the scaled form.
    """

    if not isinstance(code, str):
        return code, []

    applied: list[str] = []

    # The receiver is a dotted chain -- `pbar.animate.set_width(...)` -- so
    # capture the whole chain, not just the last identifier.
    for method, axis in (("set_width", "width"), ("set_height", "height")):
        stretched = re.compile(
            rf"([\w.]+)\.{method}\(\s*([^,()]+?)\s*,\s*stretch\s*=\s*True\s*\)"
        )
        code, count = stretched.subn(
            lambda m, a=axis: f"{m.group(1)}.stretch_to_fit_{a}({m.group(2)})", code
        )
        if count:
            applied.append(f"{method}(..., stretch=True) -> stretch_to_fit_{axis} ({count})")

        plain = re.compile(rf"([\w.]+)\.{method}\(\s*([^,()]+?)\s*\)")
        code, count = plain.subn(
            lambda m, a=axis: f"{m.group(1)}.scale_to_fit_{a}({m.group(2)})", code
        )
        if count:
            applied.append(f"{method}(...) -> scale_to_fit_{axis} ({count})")

    return code, applied


def autofix_create_non_vmobject(code: str) -> tuple[str, list[str]]:
    """Point ``Create`` at the variant that degrades to ``FadeIn``.

    ``Create`` requires a partial path::

        TypeError: Create only works for VMobjects.

    An ImageMobject, or a composite of one, has none -- and the render dies
    with the whole section left without a clip. Measured in lesson 01 section
    04, which had never produced a clip: with the fallback it renders.
    ``FadeIn`` has no such requirement and reads the same for a still image.

    A plain rename rather than ``_rename_call``: that helper walks top-level
    call *statements*, and ``Create`` is almost always an argument --
    ``self.play(Create(x), ...)`` -- so it matched nothing here.

    Only the scene body is rewritten. Scenes bake the guard in at generation
    time, and that guard legitimately contains ``return Create(...)``; renaming
    it made the wrapper call itself, measured as
    ``RecursionError: maximum recursion depth exceeded`` in lesson 30 section 02
    with the traceback pointing straight at ``_p2r_create``'s own last line.
    """

    if not isinstance(code, str) or "Create(" not in code:
        return code, []

    # Everything from the scene class onward is generated code; anything before
    # it is the injected guard, which must not be touched.
    scene_at = code.find("class Scene")

    if scene_at < 0:
        return code, []

    head, body = code[:scene_at], code[scene_at:]
    body, count = re.subn(r"(?<![.\w])Create\(", "_p2r_create(", body)

    if not count:
        return code, []

    return head + body, [f"Create -> _p2r_create ({count} call(s))"]


#: Tipped curves that are *not* Arrow subclasses: their .scale() has no
#: ``scale_tips`` keyword, so GrowArrow cannot shrink them to a point.
_CURVED_NON_ARROWS = ("CurvedArrow", "CurvedDoubleArrow", "ArcBetweenPoints",
                      "Arc", "CubicBezier")


def autofix_growarrow_curved(code: str) -> tuple[str, list[str]]:
    """Rewrite ``GrowArrow(curve)`` into ``Create(curve)`` for curved arrows.

    ``CurvedArrow`` subclasses ``ArcBetweenPoints``, not ``Arrow``, so
    GrowArrow's ``start_arrow.scale(0, scale_tips=True)`` raises::

        TypeError: VMobject.scale() got an unexpected keyword argument 'scale_tips'

    mid-render. Measured on Latest Trends ep01 section 06: the scene burnt its
    whole repair budget on layout retries and never produced a clip, because
    every attempt crashed at the same GrowArrow. ``Create`` draws the curve
    from its start, which is what GrowArrow was asked to suggest.

    Only names bound to one of the curved constructors in the scene body, or a
    curved constructor passed inline, are rewritten; straight arrows keep
    GrowArrow.
    """

    if not isinstance(code, str) or "GrowArrow(" not in code:
        return code, []

    scene_at = code.find("class Scene")

    if scene_at < 0:
        return code, []

    head, body = code[:scene_at], code[scene_at:]
    ctor = "|".join(_CURVED_NON_ARROWS)
    curved = set(re.findall(rf"(?<![.\w])(\w+)\s*=\s*(?:{ctor})\(", body))
    fixes: list[str] = []

    def repl(m: re.Match[str]) -> str:
        target = m.group(1)
        if target in curved:
            fixes.append(target)
            return f"Create({target}"
        return m.group(0)

    body = re.sub(r"(?<![.\w])GrowArrow\((\w+)(?=\s*[,)])", repl, body)
    body, inline = re.subn(rf"(?<![.\w])GrowArrow\((?=(?:{ctor})\()", "Create(", body)

    if not fixes and not inline:
        return code, []

    out = [f"GrowArrow({n}) -> Create({n})" for n in fixes]
    if inline:
        out.append(f"GrowArrow(<curve>) -> Create ({inline} inline)")
    return head + body, out


def autofix_replacement_transform_ghosts(code: str) -> tuple[str, list[str]]:
    """Point ``ReplacementTransform`` at the ghost-free subclass.

    ``Transform.clean_up_from_scene`` finishes with ``scene.replace(source,
    target)``, which swaps the scene's own reference.  A source that is a
    *submobject of a group* is still rendered through that group, so the old
    label survives and prints under the new one for every remaining frame.

    Measured in lesson 04 section 07: ``cu_text`` ("Ready") lived inside
    ``cu_panel = VGroup(cu_bg, cu_title, cu_text)``, and after

        ReplacementTransform(cu_text, decoded_text)

    every later frame showed "Opcode: ADD", "Ready" and "Operands: 2, 3"
    printed through each other.  The call shape is common across the course --
    ten uses in a single scene of lesson 03 -- so the rename is done here
    rather than scene by scene.

    The replacement class is injected into the module by the renderer's
    preamble (``_P2RReplacementTransform``); this only redirects the name.
    """

    return _rename_call(code, "ReplacementTransform", "_p2r_replace_transform")


def _char_col(line: str, byte_col: int) -> int:
    """Map an ``ast`` col_offset (UTF-8 BYTES) to a character index.

    Python reports ``col_offset`` in UTF-8 bytes, but string slicing is by
    character. Scene text is full of non-ASCII -- superscripts, arrows, and
    Hindi labels -- so using the byte offset directly lands *inside* a keyword
    name and the substring check fails, silently skipping the rewrite.

    Measured on lesson 07 section 01:

        Text("Speed: ~4.0 GHz\\n10⁹ Ops / Sec", font_size=16, color=YELLOW,
             justify_spacing=1.2)

    where col_offset 81 pointed at ``"stify_spacing"`` -- the ``⁹`` is three
    bytes, so every offset on that line was shifted by two.
    """

    if byte_col <= 0:
        return 0

    encoded = line.encode("utf-8")

    if byte_col >= len(encoded):
        return len(line)

    return len(encoded[:byte_col].decode("utf-8", errors="ignore"))


def autofix_clamp_negative_wait(code: str) -> tuple[str, list[str]]:
    """Clamp a computed ``self.wait(...)`` so it cannot go negative.

    Lesson 24 section 07 died at render with::

        ValueError: Scene07.wait() has a duration of -0.26 <= 0 seconds

    on ``self.wait(61.31 - self.renderer.time)`` -- the scene's content ran
    longer than the narration it was syncing to, so the final adjustment went
    negative and Manim refused the whole section. That section had no clip
    while the queue reported the lesson as merely slow.

    A negative wait is never meaningful, so a computed argument is wrapped in
    ``max(0.01, ...)``. The floor is 10 ms rather than 0 because Manim rejects a
    zero-duration wait too ("has a duration of 0 <= 0 seconds"): after clamping
    to 0 the render still died, which is how that was found. A 10 ms wait is
    visually nothing. Literal waits (``self.wait(0.32)``) are left alone:
    rewriting them would churn every scene for no reason.
    """

    if not isinstance(code, str) or not code.strip():
        return code, []

    applied: list[str] = []

    # Only arguments that contain a subtraction AND no nested call parens --
    # enough for the generated "target - elapsed" sync waits, and it cannot
    # mangle a wait whose argument is some other expression.
    pattern = re.compile(r"self\.wait\(\s*([^()]*-[^()]*?)\s*\)")

    def _replace(match: "re.Match[str]") -> str:
        argument = match.group(1).strip()

        if argument.startswith("max("):
            return match.group(0)

        applied.append(f"self.wait({argument}) -> max(0.01, ...)")
        return f"self.wait(max(0.01, {argument}))"

    code = pattern.sub(_replace, code)

    return code, applied


def autofix_split_superscript(code: str) -> tuple[str, list[str]]:
    """Rejoin a superscript/subscript split off as its own ``MathTex`` argument.

    Manim wraps each argument in ``\\special{dvisvgm:raw ...}`` markers. Passed
    as a separate argument, ``"^"`` takes the following whatsit as its argument
    instead of the exponent, and LaTeX fails with ``! Missing { inserted`` and
    then ``ValueError: latex error converting to dvi``.

    Measured on lesson 25 section 02:

        MathTex("5", "^", "2", "=", "25")     -> latex error converting to dvi
        MathTex("5^2", "=", "25")             -> renders

    Only simple literals are merged (digits, letters, spaces, punctuation with
    no backslashes or quotes), because a merge that mishandled escaping would
    be worse than the failure it replaces; anything else is left for the static
    check to report with a hint.

    One argument means one submobject, so merging *lowers* the count and shifts
    every ``maths[n]`` reference after it. Measured on this very scene: merging
    ``"2", "^", "3"`` took the MathTex from seven submobjects to five, and the
    ``Indicate(formula[5])`` below then raised ``IndexError: range object index
    out of range`` at render. A merge whose variable is subscripted anywhere is
    therefore skipped -- a scene that indexes its maths needs a human to move
    the index with it, and the static check still reports the defect.
    """

    if not isinstance(code, str) or ('"^"' not in code and '"_"' not in code):
        return code, []

    simple = re.compile(r"^[A-Za-z0-9 ().,+\-*=]*$")
    merged_count = 0

    def merge(match: "re.Match[str]") -> str:
        nonlocal merged_count
        base, operator, exponent = match.group(1), match.group(2), match.group(3)
        if not simple.match(base) or not simple.match(exponent):
            return match.group(0)
        merged_count += 1
        return f'"{base}{operator}{exponent}"'

    merged_lines = []

    for line in code.splitlines(keepends=True):
        if '"^"' not in line and '"_"' not in line:
            merged_lines.append(line)
            continue

        assignment = re.match(r"\s*(\w+)\s*=", line)
        name = assignment.group(1) if assignment else None

        if name and re.search(rf"\b{re.escape(name)}\s*\[", code):
            merged_lines.append(line)
            continue

        merged_lines.append(
            re.sub(r'"([^"\\]*)"\s*,\s*"([_^])"\s*,\s*"([^"\\]*)"', merge, line)
        )

    cleaned = "".join(merged_lines)

    if not merged_count:
        return code, []

    try:
        ast.parse(cleaned)
    except SyntaxError:
        return code, []

    return cleaned, [f"rejoined split superscript x{merged_count}"]


def autofix_animate_shake(code: str) -> tuple[str, list[str]]:
    """Rewrite ``obj.animate.shake()`` to Manim's ``Wiggle(obj)``.

    ``shake`` is not a Mobject method, so ``animate.shake()`` raises

        AttributeError: Text object has no attribute 'shake'

    at render time. Measured on lesson 24 section 03: the scene was generated,
    never rendered, and the lesson sat at seven of eight clips while every key
    ran out of quota -- the crash, not the quota, was why that section had no
    clip. Manim spells this animation ``Wiggle``.
    """

    if not isinstance(code, str) or ".shake(" not in code:
        return code, []

    pattern = re.compile(
        r"([A-Za-z_]\w*(?:\.[A-Za-z_]\w*|\[[^\[\]]+\])*)\.animate\.shake\(\s*\)"
    )
    cleaned, count = pattern.subn(r"Wiggle(\1)", code)

    if not count:
        return code, []

    try:
        ast.parse(cleaned)
    except SyntaxError:
        return code, []

    return cleaned, [f"rewrote animate.shake() -> Wiggle() x{count}"]


def autofix_drop_align_kwarg(code: str) -> tuple[str, list[str]]:
    """Drop the invented ``align=`` kwarg from mobject constructors.

    Manim's ``Mobject`` has no ``align``; the model reaches for it as a layout
    hint.  Measured in lesson 08 section 07's repair candidate, from a real
    render:

        TypeError: Mobject.__init__() got an unexpected keyword argument 'align'

    from ``Text("Full Program Code\\n(Entire Application)", font_size=16,
    color=YELLOW, align="center")``.  Text is centred by default, so removing
    it preserves the intent; positioning belongs in ``move_to``/``next_to``.
    """

    if not isinstance(code, str) or "align" not in code:
        return code, []

    try:
        tree = ast.parse(code)
    except SyntaxError:
        return code, []

    lines = code.splitlines(keepends=True)
    spans: list[tuple[int, int, int, int]] = []

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue

        for keyword in node.keywords:
            if keyword.arg != "align":
                continue

            start_line = keyword.lineno - 1
            start_col = _char_col(lines[start_line], keyword.col_offset)
            end_line = (keyword.value.end_lineno or keyword.lineno) - 1
            end_col = _char_col(lines[end_line], keyword.value.end_col_offset)
            spans.append((start_line, start_col, end_line, end_col))

    if not spans:
        return code, []

    for start_line, start_col, end_line, end_col in sorted(spans, reverse=True):
        if start_line == end_line:
            line = lines[start_line]
            lines[start_line] = line[:start_col] + line[end_col:]
        else:
            lines[start_line] = lines[start_line][:start_col] + lines[end_line][end_col:]
            for index in range(start_line + 1, end_line + 1):
                lines[index] = ""

    cleaned = "".join(lines)

    # The keyword is gone but its separator may not be: `f(a=1, )` or `f(a=1, , b=2)`.
    cleaned = re.sub(r",(\s*),", r",\1", cleaned)
    cleaned = re.sub(r",(\s*)\)", r"\1)", cleaned)

    try:
        ast.parse(cleaned)
    except SyntaxError:
        return code, []

    return cleaned, [f"dropped align= x{len(spans)}"]


def autofix_text_justify_spacing(code: str) -> tuple[str, list[str]]:
    """Rename ``Text(justify_spacing=...)`` to ``line_spacing=...``.

    Manim's ``Text`` exposes ``line_spacing``; ``justify_spacing`` is a
    Pango layout property the model invents.  Measured in lesson 07 section 01:

        Text("Speed: ~4.0 GHz\\n10⁹ Ops / Sec", font_size=16, color=YELLOW,
             justify_spacing=1.2)

    crashing with ``Mobject.__init__() got an unexpected keyword argument
    'justify_spacing'``.  The value is a multiplier, which is what
    ``line_spacing`` takes, so the rename is the intended meaning.
    """

    return _rename_kwarg(code, "justify_spacing", "line_spacing")


def _rename_kwarg(code: str, old_kw: str, new_kw: str) -> tuple[str, list[str]]:
    """Rename a keyword argument wherever it is passed, offset-exact."""

    if not isinstance(code, str) or f"{old_kw}=" not in code:
        return code, []

    try:
        tree = ast.parse(code)
    except SyntaxError:
        return code, []

    lines = code.splitlines(keepends=True)
    fixes: list[str] = []

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue

        for keyword in node.keywords:
            if keyword.arg != old_kw:
                continue

            row = keyword.lineno - 1
            line = lines[row]
            col = _char_col(line, keyword.col_offset)

            if line[col:col + len(old_kw)] != old_kw:
                continue

            lines[row] = (line[:col] + new_kw + line[col + len(old_kw):])
            fixes.append(f"line {keyword.lineno} {old_kw} -> {new_kw}")

    if not fixes:
        return code, []

    return "".join(lines), fixes


def autofix_square_width_height(code: str) -> tuple[str, list[str]]:
    """Rewrite ``Square(width=..., height=...)``, which Manim cannot accept.

    ``Square.__init__(self, side_length=2.0, **kwargs)`` forwards its kwargs to
    ``Rectangle.__init__(height=side_length, width=side_length, **kwargs)``.
    Passing ``width``/``height`` therefore duplicates an argument:

        TypeError: Rectangle.__init__() got multiple values for keyword
        argument 'width'

    Measured in lesson 07 sections 01 and 06 (``Square(width=0.5, height=0.5)``
    and ``Square(width=0.25, height=0.25)``), which crashed eight renders and
    burned repair cycles while the regenerations reproduced the same call.

    Two rewrites, both total:
    * equal width and height  -> ``Square(side_length=X)``;
    * unequal                 -> ``Rectangle(width=X, height=Y)``, because the
      call was never a square in the first place.
    """

    if not isinstance(code, str) or "Square(" not in code:
        return code, []

    try:
        tree = ast.parse(code)
    except SyntaxError:
        return code, []

    lines = code.splitlines(keepends=True)
    edits: list[tuple[int, int, int, str, str]] = []
    fixes: list[str] = []

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue

        if not (isinstance(node.func, ast.Name) and node.func.id == "Square"):
            continue

        keywords = {kw.arg: kw for kw in node.keywords if kw.arg}
        width = keywords.get("width")
        height = keywords.get("height")

        if width is None and height is None:
            continue

        row = node.lineno - 1
        col = _char_col(lines[row], node.col_offset)

        if lines[row][col:col + len("Square(")] != "Square(":
            continue

        segments = {}
        for name, kw in (("width", width), ("height", height)):
            if kw is None:
                continue
            try:
                segments[name] = ast.get_source_segment(code, kw.value)
            except Exception:
                segments[name] = None

        both = segments.get("width") and segments.get("height")

        if both and segments["width"] != segments["height"]:
            # Not a square: rename the constructor and keep both dimensions.
            lines[row] = (lines[row][:col] + "Rectangle("
                          + lines[row][col + len("Square("):])
            fixes.append(f"line {node.lineno} Square(w,h) -> Rectangle(w,h)")
            continue

        # A square: drop both kwargs for a single side_length.
        value = segments.get("width") or segments.get("height")
        start = (width or height).lineno - 1
        start_col = _char_col(lines[start], (width or height).col_offset)
        end_kw = height if (both or width is None) else width
        end_line = end_kw.value.end_lineno - 1
        end_col = _char_col(lines[end_line], end_kw.value.end_col_offset)

        rendered = f"side_length={value}"

        if start == end_line:
            line = lines[start]
            lines[start] = line[:start_col] + rendered + line[end_col:]
        else:
            edits.append((start, start_col, end_line, end_col, rendered))
            for index in range(start + 1, end_line + 1):
                lines[index] = ""

        fixes.append(f"line {node.lineno} Square(width/height) -> side_length")

    for start, start_col, end_line, end_col, rendered in sorted(edits, reverse=True):
        first, last = lines[start], lines[end_line]
        lines[start] = first[:start_col] + rendered + last[end_col:]

    if not fixes:
        return code, []

    return "".join(lines), fixes


def autofix_side_length_kwarg(code: str) -> tuple[str, list[str]]:
    """Rewrite ``Rectangle(side_length=x)`` into ``width=x, height=x``.

    Deterministic and total: every Manim primitive that asks for a single
    side length builds a square, so both dimensions take the same value. The
    rewrite is text-level and offset-exact, so formatting elsewhere in the
    file is untouched.
    """

    if not isinstance(code, str) or "side_length" not in code:
        return code, []

    try:
        tree = ast.parse(code)
    except SyntaxError:
        return code, []

    lines = code.splitlines(keepends=True)
    edits: list[tuple[int, int, int, str]] = []
    fixes: list[str] = []

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue

        name = ""

        if isinstance(node.func, ast.Name):
            name = node.func.id

        replacements = _KWARG_RENAMES.get((name, "side_length"))

        if replacements is None:
            continue

        for keyword in node.keywords:
            if keyword.arg != "side_length" or keyword.value is None:
                continue

            try:
                snippet = ast.get_source_segment(code, keyword.value)
            except Exception:
                snippet = None

            if not snippet:
                continue

            start_line = keyword.lineno - 1
            start_col = _char_col(lines[start_line], keyword.col_offset)
            end_line = keyword.value.end_lineno - 1
            end_col = _char_col(lines[end_line], keyword.value.end_col_offset)

            rendered = ", ".join(
                f"{target}={snippet}" for target, _source in replacements
            )
            edits.append((start_line, start_col, end_line, end_col, rendered))
            fixes.append(f"{name}(side_length=...) -> width/height")

    if not edits:
        return code, []

    # Apply bottom-up so earlier offsets stay valid.
    for start_line, start_col, end_line, end_col, rendered in sorted(
        edits, reverse=True,
    ):
        if start_line == end_line:
            line = lines[start_line]
            lines[start_line] = (
                line[:start_col] + rendered + line[end_col:]
            )
        else:
            first = lines[start_line]
            last = lines[end_line]
            lines[start_line] = first[:start_col] + rendered + last[end_col:]
            for index in range(start_line + 1, end_line + 1):
                lines[index] = ""

    return "".join(lines), fixes


#: Hallucinated mobject METHODS, with the fix to suggest. The attribute-side
#: twin of :data:`_COMMON_IDENTIFIER_MISTAKES`, and static for the same
#: reason: the crash otherwise only appears mid-render, after minutes of
#: animation, and the repair loop pays a full regeneration to rediscover it.
#:
#: ``then`` is first because it shipped: lesson 08 section 01 died with
#: ``AttributeError: ImageMobject object has no attribute 'then'``. The model
#: reaches for it as animation sequencing, which Manim spells as
#: ``Succession``/``LaggedStart`` or simply several ``self.play`` calls.
_COMMON_METHOD_MISTAKES: dict[str, str] = {
    "then": (
        "Sequence animations with Succession(...) or LaggedStart(...) inside "
        "one self.play(...), or with separate self.play(...) calls."
    ),
    "shake": "Use the Wiggle(mobject) animation inside self.play(...).",
    "append_to": "Use VGroup(...) membership or .add(...).",
    "set_position": "Use .move_to() / .next_to() / .shift().",
    "set_scale": "Use .scale().",
    "add_text": "Build the Text separately and .add() it, or use Paragraph.",
    "render_text": "Create a Text mobject and self.play(Write(...)).",
}

#: Names bound by `from manim import *` that are MODULES, so `mod.attr()` is
#: legitimate and must not be reported as a hallucinated mobject method.
_MODULE_NAMES: frozenset[str] = frozenset({
    "np", "math", "random", "itertools", "functools", "operator", "re",
    "collections", "dataclasses", "enum", "string", "statistics", "decimal",
    "fractions", "typing",
})

#: Actionable fix hints for recurring hallucinated kwargs (production-observed).
_KWARG_FIX_HINTS: dict[tuple[str, str], str] = {
    ("Text", "alignment"): (
        "Text() has no 'alignment' kwarg in this Manim version; position "
        "the text with .move_to()/.next_to()/.to_edge() instead."
    ),
}


def _check_manim_kwarg_signatures(tree: ast.AST) -> list[str]:
    """Validate keyword arguments against the real installed Manim classes.

    Two shapes are checked, both via ``inspect.signature`` against the
    actual installed manim package so the result matches Manim's own
    ``TypeError`` exactly:

    1. Direct construction, ``ClassName(kw=...)``, when ``ClassName``
       resolves to a manim class whose ``__init__`` has no ``**kwargs``.
    2. A call to one of ``_MANIM_NO_KWARGS_METHODS`` on any object — nearly
       every Mobject subclass inherits these methods unmodified, so checking
       against the base ``Mobject`` implementation is safe without tracking
       the receiver's inferred type. A few of these methods (``set_stroke``,
       ``set_fill``) are defined on ``VMobject`` rather than ``Mobject``
       itself; every 2D shape/Text/VGroup a generated scene actually calls
       them on is a VMobject descendant, so that is checked as a fallback,
       still without needing real type inference.
    """
    manim = _manim_module()
    if manim is None:
        return []

    import inspect

    errors: list[str] = []

    mobject_cls = getattr(manim, "Mobject", None)
    vmobject_cls = getattr(manim, "VMobject", None)

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue

        keywords = [kw.arg for kw in node.keywords if kw.arg is not None]
        if not keywords:
            continue

        target = None
        label = None

        if isinstance(node.func, ast.Name):
            candidate = getattr(manim, node.func.id, None)
            if inspect.isclass(candidate):
                target = candidate
                label = node.func.id
        elif isinstance(node.func, ast.Attribute):
            if node.func.attr in _MANIM_NO_KWARGS_METHODS:
                if mobject_cls is not None and hasattr(mobject_cls, node.func.attr):
                    target = getattr(mobject_cls, node.func.attr, None)
                elif vmobject_cls is not None:
                    target = getattr(vmobject_cls, node.func.attr, None)
                label = node.func.attr

        if target is None:
            continue

        try:
            sig = inspect.signature(target)
        except (TypeError, ValueError):
            continue

        params = sig.parameters
        if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
            continue

        for kw in keywords:
            if kw not in params:
                fix = _KWARG_FIX_HINTS.get((label, kw))
                hint = f" {fix}" if fix else ""
                errors.append(
                    f"{label}() does not accept '{kw}=' — not a valid "
                    f"argument in the installed manim {getattr(manim, '__version__', '')} "
                    f"(line {node.lineno}).{hint}"
                )

    return errors


def _check_play_raw_mobject(tree: ast.AST) -> list[str]:
    """Flag a bare Mobject constructed directly inside ``self.play(...)``.

    ``self.play()`` takes Animations, not Mobjects — ``self.play(Circle())``
    fails with "X cannot be converted to an animation" only once Manim is
    already mid-render. A model that reaches for e.g. ``SurroundingRectangle``
    to highlight something and forgets to wrap it in ``Create(...)``/
    ``Indicate(...)``/etc. produces exactly this, and since the object
    resolves fine syntactically the generic checks above don't catch it.
    Checked against the real installed manim classes so it only fires on an
    actual Mobject (never on legitimate Animation calls like ``FadeIn``).
    """
    manim = _manim_module()
    if manim is None:
        return []

    import inspect

    mobject_cls = getattr(manim, "Mobject", None)
    animation_cls = getattr(manim, "Animation", None)
    if mobject_cls is None or animation_cls is None:
        return []

    errors: list[str] = []

    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "play"
        ):
            continue

        for arg in node.args:
            if not (isinstance(arg, ast.Call) and isinstance(arg.func, ast.Name)):
                continue
            candidate = getattr(manim, arg.func.id, None)
            if not inspect.isclass(candidate):
                continue
            if (
                issubclass(candidate, mobject_cls)
                and not issubclass(candidate, animation_cls)
            ):
                errors.append(
                    f"self.play() was passed {arg.func.id}(...) directly — "
                    f"{arg.func.id} is a Mobject, not an Animation; wrap it "
                    f"(e.g. Create({arg.func.id}(...)), Indicate(...), "
                    f".animate) (line {arg.lineno})"
                )

    return errors


#: Actionable fix hints for the most common hallucinated MathTex methods.
_MATHTEX_METHOD_FIX_HINTS = {
    "get_parts_by_tex": (
        "it is a Tex method, not available on MathTex; select subparts of a "
        "MathTex with get_part_by_tex(...), or build the pieces as separate "
        "MathTex mobjects combined in a VGroup"
    ),
}


def _check_manim_math_tex_method_calls(tree: ast.AST) -> list[str]:
    """Flag calls to methods that do not exist on MathTex objects.

    Calling a missing attribute on a Mobject does not raise
    ``AttributeError`` at runtime: ``Mobject.__getattr__`` converts it into
    a property getter, so ``vec.get_parts_by_tex("0")`` crashes mid-render
    with the cryptic ``getter() takes 1 positional argument but 2 were
    given``. Checking the called name against the installed MathTex class
    catches the hallucination statically.

    Receiver inference is deliberately conservative: only direct
    ``MathTex(...)`` chains and simple ``name = MathTex(...)`` assignments
    are treated as MathTex receivers, which is the shape these
    hallucinations take in generated scenes.
    """

    manim = _manim_module()
    if manim is None:
        return []

    mathtex_cls = getattr(manim, "MathTex", None)
    if mathtex_cls is None:
        return []

    mathtex_names: set[str] = set()

    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Assign)
            and isinstance(node.value, ast.Call)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
        ):
            func = node.value.func
            fname = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)

            if fname == "MathTex":
                mathtex_names.add(node.targets[0].id)

    def receiver_is_mathtex(value: ast.AST) -> bool:
        if isinstance(value, ast.Call):
            func = value.func
            fname = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
            return fname == "MathTex"

        if isinstance(value, ast.Name):
            return value.id in mathtex_names

        return False

    errors: list[str] = []
    seen: set[tuple[str, int]] = set()

    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
        ):
            continue

        method = node.func.attr

        if not receiver_is_mathtex(node.func.value):
            continue

        if hasattr(mathtex_cls, method):
            continue

        key = (method, node.lineno)
        if key in seen:
            continue
        seen.add(key)

        hint = _MATHTEX_METHOD_FIX_HINTS.get(
            method,
            "the method does not exist on MathTex in the installed manim; "
            "use a real MathTex/VMobject API instead",
        )
        errors.append(
            f"MathTex.{method}() does not exist in the installed manim — "
            f"{hint} (line {node.lineno})"
        )

    return errors


# Safe, side-effect-free modules a generated Manim scene may import. Anything
# not in this set is rejected by ``validate_manim_source`` -- a generated scene
# must never reach the filesystem, spawn processes, or touch the network.
_MANIM_SAFE_IMPORTS = frozenset({
    "manim",
    "math", "numpy", "random", "itertools", "functools", "operator",
    "fractions", "decimal", "collections", "typing", "enum", "dataclasses",
    "string", "statistics", "cmath", "numbers", "copy", "re", "abc",
    "bisect", "heapq", "array",
})


def _module_root(name: str) -> str:
    """Top-level package of a (possibly dotted) import name."""
    return name.split(".")[0]


def _is_p2r_objects_module(module: str) -> bool:
    """Is ``module`` the Semantic Object Registry namespace, or a submodule of it?

    Deliberately narrower than ``_module_root(...) in _MANIM_SAFE_IMPORTS``:
    only ``prompt2render.objects`` itself (or ``prompt2render.objects.foo``)
    is permitted, never a bare ``prompt2render`` or any other subpackage.
    """
    return module == "prompt2render.objects" or module.startswith("prompt2render.objects.")


def _is_p2r_visual_registry_module(module: str) -> bool:
    """Is ``module`` the Visual Asset & Animation Registry namespace?

    Same carve-out shape as :func:`_is_p2r_objects_module` (see its
    docstring), scoped to ``prompt2render.visual_registry`` -- the only
    other ``prompt2render.*`` subpackage a generated scene may import from,
    via ``from prompt2render.visual_registry import load_visual_asset``.
    """
    return module == "prompt2render.visual_registry" or module.startswith(
        "prompt2render.visual_registry."
    )


def _import_label(node: "ast.AST") -> str:
    """Human-readable description of an import node for error messages."""
    import ast
    if isinstance(node, ast.ImportFrom):
        mod = node.module or "?"
        names = ", ".join(a.name for a in node.names)
        return f"{names} from {mod}"
    return ", ".join(a.name for a in node.names)


def validate_manim_source(code: str) -> list[str]:
    """Validate generated Manim code before rendering.

    Catches known Manim API incompatibilities (see manimver.py for the
    version this build targets), invalid imports, and structural mistakes
    without running the code.
    """
    errors: list[str] = []
    import ast
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return [f"syntax error at line {exc.lineno}: {exc.msg}"]

    has_scene_class = False
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            has_scene_class = True
            
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            # The harness prepends a system-injected ket-notation prelude
            # (MANIM_KET_PRELUDE) to every Manim scene. Its imports use the
            # reserved ``_p2r_`` alias namespace and are not LLM-authored, so
            # they must be permitted -- otherwise every Manim scene fails the
            # pre-flight at line 1 (``import re as _p2r_re``). Generated code
            # is still forbidden from importing anything else.
            if any(
                (alias.asname or "").startswith("_p2r_")
                for alias in node.names
            ):
                continue
            # Generated scenes may only import manim and a small, side-effect
            # free subset of the standard library (numeric/algorithmic helpers
            # a scene legitimately needs). Anything that can touch the
            # filesystem, spawn processes, or reach the network -- os, sys,
            # subprocess, pathlib, importlib, pickle, socket, time, datetime,
            # etc. -- is rejected on purpose.
            if isinstance(node, ast.ImportFrom):
                if node.module == "manim":
                    continue
                if node.module and _module_root(node.module) in _MANIM_SAFE_IMPORTS:
                    continue
                # The Semantic Object Registry (prompt2render/objects/) is a
                # dedicated, side-effect-free namespace generated scenes may
                # call into via `from prompt2render.objects import
                # build_object` -- see docs/EXTENSIBILITY.md. Nothing else
                # under prompt2render.* is permitted; this carve-out is
                # scoped to that one subpackage on purpose.
                if node.module and _is_p2r_objects_module(node.module):
                    continue
                if node.module and _is_p2r_visual_registry_module(node.module):
                    continue
                # The split-screen layout kit (code LEFT, animation RIGHT).
                if node.module == "prompt2render.split_screen":
                    continue
            elif isinstance(node, ast.Import):
                if all(
                    _module_root(alias.name) in _MANIM_SAFE_IMPORTS
                    for alias in node.names
                ):
                    continue
                if all(_is_p2r_objects_module(alias.name) for alias in node.names):
                    continue
                if all(_is_p2r_visual_registry_module(alias.name) for alias in node.names):
                    continue
            errors.append(
                f"import of {_import_label(node)} is not allowed "
                f"(only manim, prompt2render.objects, prompt2render.visual_registry, prompt2render.split_screen, and a safe standard-library "
                f"subset — math, numpy, random, itertools, functools, operator, "
                f"fractions, decimal, collections, typing, enum, "
                f"dataclasses, string, statistics — may be imported) "
                f"(line {node.lineno})"
            )
            
        if isinstance(node, ast.Call):
            func_name = ""
            if isinstance(node.func, ast.Name):
                func_name = node.func.id
            elif isinstance(node.func, ast.Attribute):
                func_name = node.func.attr

            if func_name in {"print", "open", "exec", "eval"}:
                errors.append(f"{func_name}() is not allowed in a scene module (line {node.lineno})")

            # Scenekit's `k.*` primitives (matplotlib backend) have no
            # meaning against real Manim -- catches a model reverting to
            # the wrong backend's API mid-generation.
            if (
                isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "k"
            ):
                errors.append(f"Scenekit k.{node.func.attr}() found in Manim mode (line {node.lineno})")


            # Known-bad kwargs, independent of the exact installed Manim
            # version (see manimver.py). Worded against "the supported
            # Manim" rather than a bare version literal so this stays
            # accurate whichever release P2R_MANIM_VERSION declares.
            _target = manimver.target_version()
            if func_name in {"get_x_label", "get_y_label"}:
                for kw in node.keywords:
                    if kw.arg in {"font_size", "direction"}:
                        errors.append(f"Axes.{func_name}() does not accept '{kw.arg}' in Manim {_target} (line {node.lineno})")

            if func_name == "move_to":
                for kw in node.keywords:
                    if kw.arg == "corner":
                        errors.append(f"move_to() does not accept 'corner=' in Manim {_target}; use align_to() or next_to() (line {node.lineno})")

            if func_name == "Code":
                for kw in node.keywords:
                    if kw.arg == "theme":
                        errors.append(f"Code() does not accept 'theme=' in Manim {_target} (line {node.lineno})")
                    if kw.arg == "insert_line_numbers":
                        errors.append(f"Code() expects 'add_line_numbers=', not 'insert_line_numbers=' (line {node.lineno})")
                    if kw.arg == "code":
                        errors.append(f"Code() expects 'code_string=', not 'code=', in Manim {_target} (line {node.lineno})")
                    if kw.arg == "style":
                        errors.append(f"Code() expects 'formatter_style=', not 'style=', in Manim {_target} (line {node.lineno})")
                    if kw.arg == "font_size":
                        errors.append(f"Code() no longer accepts 'font_size=' directly in Manim {_target}; pass it inside paragraph_config={{'font_size': ...}} (line {node.lineno})")

            if func_name in {"MobjectTable", "Table", "IntegerTable", "DecimalTable", "MathTable"}:
                for kw in node.keywords:
                    if kw.arg in {"row_height", "col_widths", "include_background"}:
                        errors.append(f"{func_name}() does not accept '{kw.arg}=' in Manim {_target} (line {node.lineno})")

            if func_name == "set_shadow":
                errors.append(f"set_shadow() is deprecated and causes rendering errors (line {node.lineno})")

            if func_name == "Arc":
                for kw in node.keywords:
                    if kw.arg == "delta":
                        errors.append(f"Arc() uses 'delta=' instead of 'angle=' in Manim {_target}; change delta=X to angle=X (line {node.lineno})")

            if func_name == "Sector":
                # Sector.__init__(self, radius=1, **kwargs) forwards to
                # AnnularSector.__init__ as super().__init__(inner_radius=0,
                # outer_radius=radius, **kwargs) — passing either name as a
                # kwarg to Sector() always raises "got multiple values for
                # keyword argument" at render time, a TypeError this
                # checker's generic **kwargs-signature scan cannot catch
                # (Sector.__init__ itself declares **kwargs: Any, so nothing
                # here looks unsupported until the forwarded call collides).
                for kw in node.keywords:
                    if kw.arg in {"inner_radius", "outer_radius"}:
                        errors.append(
                            f"Sector() does not accept '{kw.arg}=' — it takes only 'radius=' "
                            f"(internally forwarded as outer_radius to AnnularSector, which is "
                            f"why passing outer_radius/inner_radius directly crashes with "
                            f"'got multiple values for keyword argument'); use AnnularSector() "
                            f"directly if you need an explicit inner_radius (line {node.lineno})"
                        )

            if func_name in {"SurroundingRectangle", "BackgroundRectangle", "always_redraw"}:
                for arg in node.args:
                    # Catch common coordinate generators like n2p, number_to_point, c2p, coords_to_point, get_center
                    for child in ast.walk(arg):
                        if isinstance(child, ast.Call) and isinstance(child.func, ast.Attribute):
                            if child.func.attr in {"n2p", "number_to_point", "c2p", "coords_to_point", "get_center"}:
                                errors.append(f"{func_name}() requires a Mobject, but was passed coordinates from {child.func.attr}() (line {node.lineno})")
                                break
                
            # Prevent scalar interpolation in put_start_and_end_on / move_to inside lambda/UpdateFromAlphaFunc.
            # Manim requires 3D coordinate arrays, not a single float. Search recursively because
            # the bad expression is often nested inside number_line.number_to_point(alpha * PI).
            if func_name in {"put_start_and_end_on", "move_to"}:
                for arg in node.args:
                    for child in ast.walk(arg):
                        if (isinstance(child, ast.BinOp) and isinstance(child.op, ast.Mult)
                                and isinstance(child.left, ast.Name) and child.left.id == "alpha"
                                and isinstance(child.right, ast.Name) and child.right.id == "PI"):
                            errors.append(f"{func_name}() contains scalar alpha * PI where a 3D coordinate array is required (line {node.lineno})")
                            break
            
            # Catch known invalid kwargs across all Mobject constructors to prevent 
            # generic "unexpected keyword argument" crashes at runtime.
            if func_name in {"Text", "MathTex", "Tex", "VGroup", "Line", "Arrow", "Circle", "Square", "Rectangle", "Dot"}:
                # `side_length` is only wrong for shapes that take width/height:
                # manim's Square is `Square(side_length=2.0, **kwargs)` and
                # forwards to Rectangle, so it is Square that must NOT be given
                # width/height (duplicate argument) and Rectangle that must NOT
                # be given side_length. Getting this backwards made the static
                # check reject the very rewrite that fixes the crash.
                invalid_kwargs = {"include_background", "row_height", "col_widths", "corner", "alignment", "word_wrap_width", "multiline", "stroke_dash_array", "size"}

                if func_name == "Square":
                    invalid_kwargs |= {"width", "height"}
                else:
                    invalid_kwargs |= {"side_length"}

                for kw in node.keywords:
                    if kw.arg in invalid_kwargs:
                        fix = _KWARG_FIX_HINTS.get((func_name, kw.arg))
                        hint = f" {fix}" if fix else ""
                        errors.append(f"{func_name}() does not accept '{kw.arg}=' in Manim {_target} (line {node.lineno}).{hint}")

            if (
                func_name == "set_stroke"
                and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Attribute)
                and node.func.value.attr == "animate"
                and isinstance(node.func.value.value, ast.Name)
                and node.func.value.value.id in {"Circle", "Line", "Arrow", "Square", "Rectangle", "Dot"}
            ):
                errors.append(
                    f"{node.func.value.value.id}.animate is a class property; "
                    f"use an instance name before .animate.set_stroke() (line {node.lineno})"
                )

            # Hallucinated METHODS, the attribute-side twin of the undefined
            # identifier check above. Measured in lesson 08 section 01:
            #
            #   AttributeError: ImageMobject object has no attribute 'then'
            #
            # which only surfaced mid-render, after minutes of animation -- the
            # same cost the static check exists to avoid. Catching it here turns
            # a crashed render into a pre-write rejection the model can act on.
            for _method, _hint in _COMMON_METHOD_MISTAKES.items():
                if (
                    isinstance(node.func, ast.Attribute)
                    and node.func.attr == _method
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id not in _MODULE_NAMES
                ):
                    errors.append(
                        f"mobject .{_method}() does not exist in Manim "
                        f"{_target} (line {node.lineno}). {_hint}"
                    )

            # Text-only kwargs hallucinated onto MathTex/Tex. MathTex/Tex
            # render through LaTeX: weight/slant/font and the t2* maps are
            # properties of the Pango-backed Text mobject only. Passing them
            # crashes deep inside Mobject.__init__ with
            # "unexpected keyword argument 'weight'" -- caught here for free.
            if func_name in {"MathTex", "Tex"}:
                for kw in node.keywords:
                    if kw.arg in {"weight", "slant", "font", "line_spacing",
                                  "disable_ligatures", "t2c", "t2w", "t2s", "t2g"}:
                        errors.append(
                            f"{func_name}() does not accept '{kw.arg}=' — that is a "
                            "Text-only option; remove it (bold/italic emphasis is not "
                            f"available on {func_name}; use color or size instead) "
                            f"(line {node.lineno})"
                        )

            # MathTex/Tex hand the string straight to LaTeX. A raw, unescaped
            # '&', '%', or '#' outside a tabular/align environment is a
            # column separator / comment / macro-parameter character to
            # LaTeX, not a literal glyph, and reliably crashes the compiler
            # (this is exactly what took down section 06's j-invariant label:
            # r"\text{Modular identities & } j\text{-invariant...}"). Catch
            # it statically instead of paying for a failed Manim subprocess.
            if func_name in {"MathTex", "Tex"}:
                for arg in node.args:
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                        errors.extend(
                            _check_latex_string(arg.value, func_name, node.lineno)
                        )

    if not has_scene_class:
        errors.append("module must define a Scene class")
        
    # We want to encourage the LLM to use self.wait() to align animations with cues.
    # We can't statically prove the exact duration sum without a complex interpreter, 
    # but we can at least ensure they didn't completely ignore the wait instruction.
    has_wait = False
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr == "wait":
                has_wait = True
                break
                
    if has_scene_class and not has_wait:
        errors.append("module does not contain any self.wait() calls; you MUST use self.wait() to align animations with narration cues")

    # Exactly one Scene-inheriting class, each implementing construct(self)
    # and driving its animation through self.play() -- stricter than the
    # generic has_scene_class check above (which only requires *some* class
    # to exist), consolidated in from the formerly-separate
    # _validate_manim_source so every Manim generation path is checked by
    # the same rules (previously only verifier_execution used this
    # function; scenes._generate_manim's own retry loop used a private,
    # looser-in-some-ways/stricter-in-others duplicate -- SS15/F15).
    # Scene IR's Manim3D backend emits ThreeDScene (the canonical Manim
    # base for mathematical 3D); MovingCameraScene is accepted for the same
    # reason. Both are genuine Scene subclasses in Manim itself.
    _SCENE_BASES = frozenset({"Scene", "ThreeDScene", "MovingCameraScene"})
    scene_classes = [
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef)
        and any(
            (isinstance(base, ast.Name) and base.id in _SCENE_BASES)
            or (isinstance(base, ast.Attribute) and base.attr in _SCENE_BASES)
            for base in node.bases
        )
    ]

    if not scene_classes:
        errors.append("no class inheriting from Scene was generated")
    elif len(scene_classes) != 1:
        errors.append("generate exactly one main Scene subclass")

    for cls in scene_classes:
        if not any(
            isinstance(member, ast.FunctionDef) and member.name == "construct"
            for member in cls.body
        ):
            errors.append(f"{cls.name} must implement construct(self)")

    if scene_classes and not any(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "play"
        for node in ast.walk(tree)
    ):
        errors.append("scene contains no self.play() calls")

    if re.search(r"^\s*def\s+states\s*\(", code, re.MULTILINE):
        errors.append("states() is forbidden in Manim mode")

    # General, introspection-backed checks against the actually-installed
    # manim package. These catch hallucinated identifiers and invalid
    # keyword arguments that the hand-curated checks above don't enumerate,
    # using the real API surface instead of a fixed blocklist.
    errors.extend(_check_undefined_manim_names(tree))
    errors.extend(_check_manim_kwarg_signatures(tree))
    errors.extend(_check_play_raw_mobject(tree))
    errors.extend(_check_manim_math_tex_method_calls(tree))

    # Unified-pipeline gates, driven by the code's own declared base class:
    # a scene that inherits ThreeDScene MUST be genuinely spatial (real
    # volumetric object + real camera move, never 2D-at-z=0), and every
    # literal build_object() call must resolve against the Semantic Object
    # Registry. Both produce deterministic P2R_* errors the repair loop
    # rewrites, instead of a silent fake-3D render or an on-screen "!".
    # Plain 2D Scenes are unaffected.
    is_3d = bool(re.search(r"class\s+\w+\s*\([^)]*ThreeDScene", code))
    try:
        from .objects.static_check import validate_build_object_calls

        errors.extend(validate_build_object_calls(
            code, renderer="manim3d" if is_3d else "manim"))
    except Exception:  # noqa: BLE001 - object checks must never break validation itself
        pass
    if is_3d:
        try:
            from .renderers.genuineness import check_manim_source

            for finding in check_manim_source(code, expect_3d=True):
                errors.append(
                    "P2R_3D_SEMANTIC_VALIDATION_FAILED "
                    f"[renderer=manim]: {finding}"
                )
        except Exception:  # noqa: BLE001 - the 3D gate must never break validation itself
            pass

    errors.extend(_check_caption_bookkeeping(code))
    errors.extend(_check_caption_advance(code))

    return list(dict.fromkeys(errors))


def _check_caption_bookkeeping(code: str) -> list[str]:
    """Catch a caption variable that is faded out but never advanced.

    The usual shape is::

        cap2 = Text("...").move_to(caption_y)
        self.play(FadeOut(caption), FadeIn(cap2), ...)
        caption = cap2          # <- the line that keeps the last one off screen

    Measured on lesson 27 section 06, which had seven captions and seven
    ``FadeOut(caption)`` calls but *no* reassignment: every caption stayed in
    the scene, all moved to the same ``caption_y``, and the layout probe
    measured 21 overlaps -- several at 100%, i.e. text drawn exactly on text.
    It rendered, verified, and would have shipped; only the probe caught it.

    Reported only when the pattern is unambiguous (at least two captions, at
    least two fades, no reassignment at all), so a scene that manages its
    captions some other way is not rejected.
    """

    if not isinstance(code, str):
        return []

    fades = len(re.findall(r"FadeOut\(\s*caption\s*\)", code))
    defined = re.findall(r"^\s*(cap_?\d+)\s*=\s*Text\(", code, re.MULTILINE)
    advanced = re.findall(r"^\s*caption\s*=\s*(cap_?\w+)", code, re.MULTILINE)

    if fades < 2 or len(defined) < 2 or advanced:
        return []

    return [
        "caption is faded out and redefined but never advanced: add "
        f"`caption = {defined[-1]}` after each play that fades the previous "
        "caption, or every caption stays on screen and they stack at the same "
        "position (measured: 21 overlaps in lesson 27 section 06)"
    ]


def _check_caption_advance(code: str) -> list[str]:
    """Every caption faded in must become ``caption`` before the next one.

    The narrower case that ``_check_caption_bookkeeping`` misses, because the
    scene *does* advance the variable elsewhere. Lesson 23 section 03 faded out
    ``caption`` and faded in ``cap_4`` but never assigned ``caption = cap_4``, so
    ``caption`` still pointed at cap_3: every later ``FadeOut(caption)`` faded an
    object that had already been removed, and cap_4 stayed on screen to the end.
    The layout probe measured it at 80-95% against the seven captions that
    followed, all moved to the same ``caption_y``.

    Checked per beat rather than in aggregate: for each ``FadeIn(capN)`` there
    must be a ``caption = capN`` before the next caption is faded in or out.
    """

    if not isinstance(code, str):
        return []

    events = [
        (match.start(), match.group(1), match.group(2))
        for match in re.finditer(
            r"(FadeIn|FadeOut)\(\s*(cap_?\d+)\s*\)", code
        )
    ]

    assignments = [
        (match.start(), match.group(1))
        for match in re.finditer(
            r"^\s*caption\s*=\s*(cap_?\d+)\s*$", code, re.MULTILINE
        )
    ]

    # Only a caption that shares the caption band can collide with the next one.
    # A scene whose labels each sit beside their own element can leave `caption`
    # stale with no visible consequence -- lessons 17 and 19 both do, and
    # measure zero text-on-text overlaps. Flagging those would reject a scene
    # that renders correctly, and a false rejection costs a regeneration.
    shared_band = {
        match.group(1)
        for match in re.finditer(
            r"^\s*(cap_?\d+)\s*=\s*Text\((?:[^)]*)\)[^\n]*"
            r"\.move_to\(\s*caption_y\s*\)",
            code,
            re.MULTILINE,
        )
    }

    errors: list[str] = []

    for index, (offset, kind, name) in enumerate(events):
        if kind != "FadeIn":
            continue

        if name not in shared_band:
            continue

        # Only a LATER caption matters. The final caption of a scene is meant to
        # stay on screen, so never assigning it to `caption` is correct -- the
        # course-wide scan proved how noisy the opposite assumption is: it
        # flagged 202 "leaks", every one of them a final caption, against a
        # single real one once they were excluded.
        later_caption = any(
            other_kind == "FadeIn"
            for _position, other_kind, _other in events[index + 1:]
        )

        if not later_caption:
            continue

        following = events[index + 1][0]

        advanced = any(
            name == assigned and offset < where < following
            for where, assigned in assignments
        )

        # Fading the caption out by name is just as good as advancing the
        # variable: lessons 17 and 19 do exactly that, and measure zero
        # text-on-text overlaps. Any later FadeOut(name) counts, not just one
        # before the next caption event -- those scenes fade cap1 out after
        # other caption events have already been listed, so a window bounded by
        # the next event missed it.
        removed_by_name = any(
            other_kind == "FadeOut" and other == name and position > offset
            for position, other_kind, other in events
        )

        if not advanced and not removed_by_name:
            errors.append(
                f"{name} is faded in but `caption` is never set to it before "
                f"the next caption: add `caption = {name}` after that play, or "
                "the caption stays on screen and overlaps every later one "
                "(measured: 80-95% in lesson 23 section 03)"
            )

    return errors


def analyse_manim_timing(code: str, expected_seconds: float | None = None) -> dict:
    """Statically total a generated scene's ``run_time``/``self.wait()`` budget.

    The generation prompt states, in bold, that the sum of every ``run_time=``
    and ``self.wait(...)`` must equal the section's narration duration. Nothing
    ever checked it, so a scene could be the right *total* length while its
    beats landed on arbitrary frames -- and real shipped scenes show the model
    filling to length with filler ``self.wait(0.32)`` calls instead of mapping
    beats to sentences.

    This is a pure-AST analysis, so it costs nothing and needs no render. It is
    deliberately conservative:

    * a ``run_time`` that is not a numeric literal makes the total
      unverifiable (``verifiable=False``) rather than guessed at -- variable
      waits are legitimate and common, and a heuristic that rejected them
      would spend repair budget on correct code;
    * ``self.play(...)`` with no ``run_time`` counts Manim's default of 1.0s.

    Returns a dict with ``total_seconds``, ``verifiable``, ``non_literal``
    (count of unreadable timing arguments), ``longest_wait``, ``play_count``,
    ``wait_count`` and ``metered`` (whether any timing argument was found).
    """
    out: dict = {
        "total_seconds": 0.0,
        "verifiable": False,
        "non_literal": 0,
        "longest_wait": 0.0,
        "play_count": 0,
        "wait_count": 0,
        "metered": False,
        "expected_seconds": expected_seconds,
        "delta_seconds": None,
    }
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return out

    #: Manim's own default run_time for a play() with no explicit value.
    DEFAULT_PLAY_RUN_TIME = 1.0

    total = 0.0
    non_literal = 0

    def _kwarg(call: ast.Call, name: str) -> ast.AST | None:
        for kw in call.keywords or []:
            if kw.arg == name:
                return kw.value
        return None

    def _literal(node: ast.AST | None) -> float | None:
        if node is None:
            return None
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        # Unary minus, e.g. run_time=-1
        if (
            isinstance(node, ast.UnaryOp)
            and isinstance(node.op, ast.USub)
            and isinstance(node.operand, ast.Constant)
            and isinstance(node.operand.value, (int, float))
        ):
            return -float(node.operand.value)
        return None

    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        attr = node.func.attr

        if attr == "play":
            out["play_count"] += 1
            rt_node = _kwarg(node, "run_time")
            if rt_node is None:
                total += DEFAULT_PLAY_RUN_TIME
                continue
            value = _literal(rt_node)
            if value is None:
                non_literal += 1
            else:
                total += value

        elif attr == "wait":
            out["wait_count"] += 1
            if not node.args:
                non_literal += 1
                continue
            value = _literal(node.args[0])
            if value is None:
                non_literal += 1
            else:
                total += value
                out["longest_wait"] = max(out["longest_wait"], value)

    out["total_seconds"] = total
    out["non_literal"] = non_literal
    out["metered"] = bool(out["play_count"] or out["wait_count"])
    out["verifiable"] = bool(out["metered"]) and non_literal == 0
    if expected_seconds is not None and out["verifiable"]:
        out["delta_seconds"] = total - float(expected_seconds)
    return out


def validate_scene_source(code: str, max_cue: int | None = None) -> list[str]:
    """Validate generated source before it reaches Matplotlib.

    This is deliberately structural and topic-agnostic. It catches impossible API
    inputs, malformed table/grid data, invalid pointer indices, forbidden imports,
    and unsupported primitive calls. It does not pretend to prove arbitrary domain
    correctness; explicit topic profiles or the semantic reviewer remain responsible
    for claims that cannot be inferred from the drawing API alone.
    """
    errors: list[str] = []
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return [f"syntax error at line {exc.lineno}: {exc.msg}"]

    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            errors.append(f"imports are not allowed (line {node.lineno})")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in {"print", "open", "exec", "eval"}:
            errors.append(f"{node.func.id}() is not allowed in a scene module (line {node.lineno})")
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name) and node.func.value.id == "k"):
            continue

        method = node.func.attr
        if method not in _ALLOWED_PRIMITIVES:
            errors.append(f"unsupported k.{method} primitive (line {node.lineno})")
            continue

        # All checks below only apply when the model supplied literal data. Dynamic
        # expressions are left for the real renderer and its exact audit.
        if method == "hanoi":
            state_node = _argument(node, 1, "state")
            state = _literal(state_node) if state_node is not None else _LITERAL_MISSING
            if state is not _LITERAL_MISSING:
                if not isinstance(state, list) or len(state) != 3:
                    errors.append("k.hanoi supports exactly three pegs: [left, middle, right]")
                elif any(not isinstance(peg, list) for peg in state):
                    errors.append("k.hanoi state must be a list of three peg lists")
                else:
                    disks = [d for peg in state for d in peg]
                    if any(not isinstance(d, (int, float)) or isinstance(d, bool) or d <= 0 for d in disks):
                        errors.append("k.hanoi disk sizes must be positive numbers")
                    elif len(set(disks)) != len(disks):
                        errors.append("k.hanoi cannot draw duplicate disk sizes")
                    elif any(peg[i] < peg[i + 1] for peg in state for i in range(len(peg) - 1)) and not _has_intent_marker(_containing_function(tree, node)):
                        errors.append("k.hanoi shows a larger disk on a smaller disk without an explicit illegal/invalid label")
        elif method == "grid":
            data_node = _argument(node, 1, "data")
            data = _literal(data_node) if data_node is not None else _LITERAL_MISSING
            if data is not _LITERAL_MISSING and isinstance(data, list) and data:
                if any(not isinstance(row, list) for row in data):
                    errors.append("k.grid data must be a list of row lists")
                elif len({len(row) for row in data}) > 1:
                    errors.append("k.grid rows must all have the same number of columns")
        elif method == "table":
            rows_node = _argument(node, 1, "rows")
            rows = _literal(rows_node) if rows_node is not None else _LITERAL_MISSING
            if rows is not _LITERAL_MISSING and isinstance(rows, list) and rows:
                widths = [len(row) for row in rows if isinstance(row, (list, tuple))]
                if len(widths) != len(rows):
                    errors.append("k.table rows must be lists or tuples")
                elif len(set(widths)) > 1:
                    errors.append("k.table rows must all have the same number of columns")
        elif method == "array":
            values_node = _argument(node, 1, "values")
            values = _literal(values_node) if values_node is not None else _LITERAL_MISSING
            if values is not _LITERAL_MISSING and not isinstance(values, (list, tuple)):
                errors.append("k.array values must be a list or tuple")
            for name, pos in (("lo", 5), ("hi", 6), ("mid", 7), ("found", 8)):
                arg_node = _argument(node, pos, name)
                value = _literal(arg_node) if arg_node is not None else _LITERAL_MISSING
                if isinstance(value, int) and not isinstance(value, bool) and isinstance(values, (list, tuple)) and not (-1 <= value < len(values)):
                    errors.append(f"k.array {name} index {value} is outside 0..{len(values)-1}")
        elif method == "predicate_strip":
            flags_node = _argument(node, 1, "flags")
            flags = _literal(flags_node) if flags_node is not None else _LITERAL_MISSING
            if flags is not _LITERAL_MISSING and isinstance(flags, list):
                if any(v not in (0, 1, False, True) for v in flags):
                    errors.append("k.predicate_strip flags must contain only 0/1 or False/True")
        elif method == "block":
            for name, pos in (("w", 4), ("h", 5)):
                if len(node.args) > pos:
                    value = _literal(node.args[pos])
                    if isinstance(value, (int, float)) and value <= 0:
                        errors.append(f"k.block {name} must be positive")

    # Cue validation is kept here so invalid generated code is rejected before a
    # Matplotlib render and before a retry can be polluted by a stale PNG directory.
    states_fn = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "states"), None)
    if states_fn is not None and max_cue is not None:
        return_values = [n for n in ast.walk(states_fn) if isinstance(n, ast.Return)]
        for ret in return_values:
            items = ret.value.elts if isinstance(ret.value, (ast.List, ast.Tuple)) else []
            previous = -1
            for item in items:
                if not isinstance(item, (ast.Tuple, ast.List)) or len(item.elts) < 3:
                    continue
                cue = _literal(item.elts[1])
                if isinstance(cue, int):
                    if cue <= previous:
                        errors.append(f"cue indices must strictly increase; found {cue} after {previous}")
                    if cue < 0 or cue > max_cue:
                        errors.append(f"cue index {cue} is outside valid range 0..{max_cue}")
                    previous = cue
    return list(dict.fromkeys(errors))



# ---------------------------------------------------------------------------
# DUAL RENDERER
# ---------------------------------------------------------------------------

MANIM_API_DOC_TEMPLATE = r"""
REAL MANIM BACKEND — PRODUCTION CONTRACT

Generate REAL Manim Community Edition __MANIM_VERSION__ Python. Do not use
APIs introduced after v__MANIM_VERSION__. This backend does NOT use Scenekit
and does NOT generate def states().

Required:
    from manim import *
    class SceneXX(Scene):
        def construct(self):
            ...

Allowed imports:
    from manim import *
    import math
    import numpy as np

Do not import external packages.

CANVAS:
  * 16:9 landscape, designed for 1920x1080.
  * Keep important content inside x=-7..7 and y=-3.8..3.8.
  * Reserve the top for titles and the bottom for captions.
  * Never allow text or diagrams to clip.

TEXT SIZING:
  * Prefer Text(...).scale_to_fit_width(...) (or a deterministic font_size
    reduction) over a large fixed font_size — never assume a string will fit
    just because it looked fine for a shorter one.
  * Titles and captions must stay inside their reserved band; if a line is
    long, shrink it or wrap it rather than letting it cross the canvas edge.

CODE OBJECT (only if the section is specifically about source code):
  * Code(code_string=..., language="python", formatter_style="monokai",
    add_line_numbers=True, paragraph_config={"font_size": 24}) is the
    correct call shape.
  * Do NOT use code=, style=, insert_line_numbers=, or a bare font_size=
    kwarg — none of those exist on Code() anymore.

ANIMATION:
  * This is a genuine Manim animation timeline.
  * Use self.play(), self.wait(), .animate, Transform, ReplacementTransform,
    FadeIn, FadeOut, Create, Write, Indicate, Circumscribe, AnimationGroup,
    Succession and LaggedStart when appropriate.
  * When swapping one Text/MathTex mobject for another with substantially
    different content (a caption changing to a new, differently-worded
    sentence; a formula changing to an unrelated one) use
    ReplacementTransform, never Transform. Chaining plain Transform calls on
    the same reused variable (e.g. Transform(caption, caption_2), later
    Transform(caption, caption_3)) can crash Manim with
    "ValueError: zip() argument 3 is longer than arguments 1-2" once the
    two texts' glyph/submobject counts diverge enough across the chain —
    ReplacementTransform swaps the mobject outright and has no such failure
    mode. Reserve plain Transform for genuine shape-morphs of visually
    related mobjects (a rectangle resizing, an icon rotating into another
    icon of similar structure).
  * Persistent objects keep identity; do not recreate them to fake continuity.
  * Use VGroup when labels must move with objects.
  * Every important animation has an explicit run_time.
  * Use anticipation -> action -> consequence.
  * Do not teleport an educationally important object.

PHYSICAL MOTION:
  * For movement prefer: highlight -> lift -> travel -> settle -> explain.
  * Tower of Hanoi legal move:
        lift vertically -> horizontal travel -> lower vertically.
  * Labels remain attached to disks.
  * Larger disks cannot be placed on smaller disks except during an explicitly
    labelled illegal demonstration.
  * Illegal demonstrations show the attempted state, INVALID/ILLEGAL marker,
    then restore the valid state.

PEDAGOGY:
  * One major visual idea per moment.
  * Highlight the active object before changing it.
  * Pause after important actions.
  * Color is never the only semantic signal.

TIMING:
  * Narration timestamps are authoritative.
  * Synchronize self.play() and self.wait() with the narration.
  * Do not leave an unexplained static scene for more than about 8 seconds.
  * Finish in the state described by the narration.

COLORS:
  * Manim's real palette is RED, BLUE, GREEN, TEAL, PURPLE, PINK, ORANGE,
    YELLOW, GREY, GOLD, MAROON, WHITE, BLACK — each with _A/_B/_C/_D/_E
    shade suffixes (lightest to darkest, e.g. BLUE_A .. BLUE_E) — plus
    DARK_BLUE, DARK_BROWN, LIGHT_PINK, LIGHT_BROWN, LOGO_BLUE/GREEN/RED/
    BLACK, and PURE_RED/GREEN/BLUE/CYAN/MAGENTA.
  * There is NO bare CYAN, MAGENTA, LIME, NAVY, INDIGO, VIOLET, CRIMSON,
    SILVER, CORAL, TURQUOISE, AQUA, SALMON, LAVENDER, or OLIVE — these are
    CSS/web color names, not Manim ones, and using them crashes the scene
    with a NameError. Use PURE_CYAN/PURE_MAGENTA for those two specifically,
    or the closest name from the real palette above for anything else.

CODE QUALITY:
  * No pseudocode, markdown fences, print/open/exec/eval.
  * No undefined names or hallucinated Manim APIs.
  * Use constants and small geometry helpers.
  * The result must execute directly with Manim.
"""


def _legacy_select_renderer(sec) -> str:
    """Historical two-backend routing, preserved bit-for-bit.

    Used whenever no allowed-renderer set is configured (raw CLI pipeline,
    existing tests, existing projects): manim/matplotlib only, exactly as
    before. Capability-driven routing lives in ``render_router`` and only
    activates when the caller opts in via ``allowed``/``P2R_RENDERERS``.
    """
    explicit = getattr(sec, "renderer", None)
    if isinstance(explicit, str):
        explicit = explicit.strip().lower()
        if explicit in {"manim", "matplotlib"}:
            return explicit

    brief = str(getattr(sec, "anim", "") or "").lower()

    # Explicit tags in the animation brief always win.
    if "[manim]" in brief:
        return "manim"
    if "[matplotlib]" in brief or "[scenekit]" in brief:
        return "matplotlib"

    # Strong continuous-animation signals.
    manim_terms = (
        "animate", "animation", "move", "transform", "morph", "lift",
        "drop", "rotate", "zoom", "camera", "tower of hanoi", "recursion",
        "sorting", "pointer moves", "traverse", "step through", "trajectory",
        "physical motion",
    )
    if any(term in brief for term in manim_terms):
        return "manim"

    # Plot/data-heavy sections remain on the mature Matplotlib backend.
    return "matplotlib"


def select_renderer(sec, allowed=None):
    """Select the renderer, legacy or capability-driven.

    ``allowed=None`` (default) runs the historical manim/matplotlib rule
    unchanged. Pass an allowed set (or set ``P2R_RENDERERS``) to route
    across manim/threejs/hybrid/matplotlib via ``render_router``, which
    classifies the section's visual requirements BEFORE any
    renderer-specific code is generated. MANIM is the single primary
    renderer for 2D and 3D; ``manim3d`` is a deprecated alias for manim
    3D mode and normalizes to ``manim`` here.
    """
    from .render_router import allowed_from_env, normalize_renderer, route_section

    if allowed is None:
        allowed = allowed_from_env()
    if allowed is None:
        return _legacy_select_renderer(sec)

    from .render_router import wants_atlas

    raw_brief = str(getattr(sec, "anim", "") or "")
    title = str(getattr(sec, "title", "") or "")
    lowered = raw_brief.lower()
    requested = "auto"
    explicit = getattr(sec, "renderer", None)
    if isinstance(explicit, str) and explicit.strip().lower() in {
            "manim", "manim3d", "threejs", "hybrid", "matplotlib", "atlas"}:
        requested = normalize_renderer(explicit.strip().lower())
    # Classify the author's brief, not the harness boilerplate: the
    # appended HARNESS ANIMATION CONTRACT is coder instructions ("labels,
    # diagrams, equations, annotations ... spatially ... geometry ..."),
    # and scoring it makes every section look math+spatial (HYBRID).
    brief = _strip_visual_contract(raw_brief)
    if requested == "auto":
        from .render_router import normalize_renderer as _norm
        for tag in ("manim3d", "threejs", "hybrid", "atlas", "manim",
                    "matplotlib"):
            if f"[{tag}]" in lowered:
                requested = _norm(tag)
                break
        else:
            if "[scenekit]" in lowered:
                requested = "matplotlib"
            elif wants_atlas(brief, "", title) and "atlas" in set(allowed or ()):
                requested = "atlas"
    decision = route_section(brief=brief, title=title,
                             requested=requested, available=set(allowed))
    return decision.renderer


def route_section_decision(sec, narration: str = "", allowed=None):
    """Classify + route one section, returning the full RoutingDecision."""
    from .render_router import allowed_from_env, route_section

    if allowed is None:
        allowed = allowed_from_env()
    brief = _strip_visual_contract(str(getattr(sec, "anim", "") or ""))
    title = str(getattr(sec, "title", "") or "")
    if allowed is None:
        # Legacy callers get a decision shaped like the old rule so the
        # observability path stays uniform.
        from .render_router import RendererRouter, classify_requirements
        requirements = classify_requirements(brief, narration, title)
        renderer = _legacy_select_renderer(sec)
        return RendererRouter().select(requirements, requested=renderer,
                                       available={"manim", "matplotlib"})
    return route_section(brief=brief, narration=narration, title=title,
                         requested="auto", available=set(allowed))


def _objects_catalog_block() -> str:
    """The Semantic Object Registry catalog, formatted for the Manim prompt.

    Built from the live registry (``prompt2render.objects.registry``) so it
    can never drift from what ``build_object`` actually supports. Falls back
    to a short static note if the registry cannot be imported for any
    reason -- this must never block scene generation.
    """
    try:
        from .objects.registry import manim_prompt_block

        return manim_prompt_block()
    except Exception:  # noqa: BLE001 - the registry is optional infrastructure
        return ""


def build_manim_prompt(script: Script, sec, sents: list[dict],
                       previous_context: str = "",
                       assets_block: str = "") -> str:
    numbered = "\n".join(
        f"  [{i}] t={s['start']:6.1f}s -> {s['end']:6.1f}s  {s['text']}"
        for i, s in enumerate(sents)
    )
    total = sents[-1]["end"] if sents else 0.0
    class_name = f"Scene{sec.stem}"
    manim_api_doc = MANIM_API_DOC_TEMPLATE.replace(
        "__MANIM_VERSION__", manimver.target_version()
    )
    objects_catalog = _objects_catalog_block()

    return textwrap.dedent(f"""
    You are the senior Manim animation engineer for Prompt2Render.

    Generate ONE production-quality REAL MANIM SCENE for:
        "{script.title}"

    Audience:
        {script.meta.get('audience', 'undergraduates')}

    SECTION:
        {sec.index}: {sec.title}

    ANIMATION BRIEF:
        {sec.anim}

    PREVIOUS SECTION CONTEXT:
        {previous_context}

    NARRATION TIMELINE:
        Total duration: {total:.2f} seconds

    {numbered}

    {objects_catalog}

    {assets_block}

    {manim_api_doc}

    OUTPUT CONTRACT:
      * Output ONLY complete Python source.
      * Start with: from manim import *
      * You may also import only: math, numpy, random, itertools, functools,
        operator, fractions, decimal, collections, typing, enum, dataclasses,
        string, statistics, and prompt2render.objects (for build_object, see
        SEMANTIC OBJECT CATALOG above). No other imports are permitted — the
        pre-flight checker rejects any import of os, sys, subprocess,
        pathlib, importlib, pickle, socket, time, datetime, or anything
        touching the filesystem/processes/network. Rewrite without it if you
        think you need another module.
      * Define exactly one main class named {class_name}.
       * MANIM is the single primary renderer. Your job is to DESCRIBE visual
         requirements clearly in code structure; the compiler/router decides
         Scene (2D) vs ThreeDScene (3D). As the author, follow this rule:
         inherit from Scene for 2D visuals; inherit from native ThreeDScene
         ONLY when depth, volumetric geometry, 3D trajectories, surfaces,
         spatial relationships, or camera movement (orbit, dolly, zoom,
         focus, viewpoint change) materially improve the explanation.
       * When you choose ThreeDScene, it MUST be genuine native Manim 3D:
         real volumetric mobjects -- Sphere, Surface, ParametricFunction,
         Line3D, Dot3D, ThreeDAxes, Cube/Cylinder/Cone/Torus, Arrow3D --
         with real z-variation (never 2D objects parked at z=0), plus native
         camera (self.set_camera_orientation/self.move_camera/
         begin_ambient_camera_rotation for orbit, dolly, zoom, focus).
         A scene may transition between 2D mathematical explanation
         (fixed-in-frame titles/equations via
         self.add_fixed_in_frame_mobjects) and genuine 3D visualization when
         pedagogically useful.
       * Keep 3D lightweight and fast: bounded geometry/particles (surface
         resolution <= 24, few objects), low-cost surfaces, no updaters/
         always_redraw floods, deterministic motion, run_time <= ~3s per
         beat, sensible quality. Every visual beat must communicate
         something; never hold a static diagram.
      * Do NOT define states().
      * Do NOT use Scenekit k.* primitives.
      * Do NOT use Matplotlib.
      * The file must render directly with:
            manim -pqh scene_{sec.stem}.py {class_name}

    TIMING:
      * Map narration to an intentional visual timeline.
      * Use self.wait() for explanatory holds.
      * Use explicit run_time for important animations.
      * Keep visual event order aligned with narration.
      * Do not add unrelated animation just to fill time.

    TEXT & LAYOUT (readability is graded on the rendered frame, not on how
    the code reads):
      * Every text/label Mobject you Write()/FadeIn() into a screen region
        MUST be explicitly FadeOut()'d, Uncreate()'d, or Transform()'d into
        its replacement BEFORE a later step writes new text into that same
        region. Never leave an earlier step's text on screen for a later
        step's text to land on top of — track what is currently visible as
        you author each state, and clear it before replacing it.
      * Two simultaneously-visible text blocks must never share the same
        screen band. If a region is getting crowded, fade the old content
        out first or move the new text to open space — do not shrink font
        size or change color as a substitute for actually clearing room.
      * Prefer font_size 28-40 for primary labels/titles, 20-26 for
        secondary or caption text. Text smaller than ~18 is unreadable at
        1080p; text much larger routinely clips the frame — check both.
      * Keep at least a small visible gap between adjacent text/label
        objects; nothing should touch or run into a neighboring element.

    SELF-CHECK:
      1. Every referenced object is defined.
      2. Every Manim API call is valid.
      3. Nothing important clips the frame.
      4. Labels remain attached to persistent objects.
      5. Important motion is staged rather than teleported.
      6. The final state matches the narration.
      7. The scene runs without manual editing.
      8. No text from an earlier step is still on screen where new text now
         overlaps it — every region's previous label was explicitly faded
         out, removed, or transformed before being replaced.

    Return ONLY Python source.
    """).strip()



def _smoke_test_manim_source(
    code: str,
    class_name: str,
    source_name: str,
) -> list[str]:
    """Execute construct() without rendering.

    Static AST checks cannot catch every runtime failure.  This smoke test
    imports the generated module, instantiates the requested Scene, and runs
    construct() with Scene.play/wait replaced by lightweight validators.

    The real low-quality render performed by _render_manim remains the final
    runtime gate because some failures (notably LaTeX/Cairo/renderer issues)
    only appear while Manim actually renders frames.
    """
    try:
        compiled = compile(code, source_name, "exec")
    except SyntaxError as exc:
        return [
            f"Python compilation failed: {exc.msg} "
            f"(line {exc.lineno}, column {exc.offset})"
        ]

    module_name = (
        "_prompt2render_manim_smoke_"
        + hashlib.sha256(code.encode("utf-8")).hexdigest()[:16]
    )

    module = types.ModuleType(module_name)
    module.__file__ = source_name
    module.__package__ = ""

    try:
        exec(compiled, module.__dict__)
    except Exception as exc:
        return [
            "Generated Manim module failed during import/execution:\n"
            + traceback.format_exc()[-16000:]
        ]

    scene_cls = getattr(module, class_name, None)
    if scene_cls is None:
        return [
            f"generated module does not define required class {class_name}"
        ]

    manim = _manim_module()
    if manim is None:
        return ["Manim is not importable; cannot run construct() smoke test"]

    scene_base = getattr(manim, "Scene", None)
    if scene_base is None:
        return ["installed Manim does not expose Scene"]

    try:
        if not isinstance(scene_cls, type) or not issubclass(scene_cls, scene_base):
            return [f"{class_name} must inherit from manim.Scene"]
    except Exception:
        return [
            f"could not verify {class_name} inheritance:\n"
            + traceback.format_exc()[-8000:]
        ]

    construct = getattr(scene_cls, "construct", None)
    if not callable(construct):
        return [f"{class_name} must implement construct(self)"]

    try:
        scene = scene_cls()
    except Exception:
        return [
            f"{class_name}() failed before construct():\n"
            + traceback.format_exc()[-16000:]
        ]

    original_play = getattr(scene, "play", None)
    original_wait = getattr(scene, "wait", None)

    animation_cls = getattr(manim, "Animation", None)
    play_count = 0

    # `self.play(mobject.animate.method(...))` is the idiomatic, extremely
    # common Manim pattern -- but `.animate.method(...)` does not return an
    # Animation, it returns a private `_AnimationBuilder` (confirmed via the
    # installed manim: `type(Circle().animate.set_stroke(width=4))` is
    # `manim.mobject.mobject._AnimationBuilder`, and it is never an
    # `isinstance(..., Animation)`). The real `Scene.play()` resolves this
    # through `manim.animation.animation.prepare_animation()` before doing
    # anything else with its arguments; checking isinstance(..., Animation)
    # first, as this smoke test used to, rejected every scene using
    # `.animate` directly in `self.play()` with a false "not a Manim
    # Animation" error. Route through the same real resolver Manim itself
    # uses so an _AnimationBuilder is accepted exactly when Manim would
    # accept it, and rejected exactly when Manim would reject it.
    try:
        from manim.animation.animation import prepare_animation
    except Exception:  # noqa: BLE001 - fall back to the raw isinstance check
        prepare_animation = None

    def smoke_play(*animations, **kwargs):
        nonlocal play_count
        play_count += 1

        if not animations:
            raise RuntimeError("self.play() was called with no animations")

        for pos, raw_animation in enumerate(animations):
            if prepare_animation is not None:
                try:
                    animation = prepare_animation(raw_animation)
                except TypeError as exc:
                    raise TypeError(f"self.play() argument {pos}: {exc}") from exc
            else:
                animation = raw_animation
                if animation_cls is not None and not isinstance(
                    animation, animation_cls
                ):
                    raise TypeError(
                        f"self.play() argument {pos} is "
                        f"{type(animation).__name__}, not a Manim Animation"
                    )

            run_time = getattr(animation, "run_time", None)
            if run_time is not None:
                try:
                    value = float(run_time)
                except (TypeError, ValueError):
                    raise TypeError(
                        f"animation {pos} has invalid run_time={run_time!r}"
                    )

                if not math.isfinite(value) or value < 0:
                    raise ValueError(
                        f"animation {pos} has invalid run_time={run_time!r}"
                    )

        # Do not invoke the real Scene.play() here.  The actual low-quality
        # Manim render below is the renderer-level gate.
        return None

    def smoke_wait(*args, **kwargs):
        duration = kwargs.get(
            "duration",
            args[0] if args else 1,
        )

        try:
            value = float(duration)
        except (TypeError, ValueError):
            raise TypeError(
                f"self.wait() duration must be numeric, got {duration!r}"
            )

        if not math.isfinite(value) or value < 0:
            raise ValueError(
                f"self.wait() duration must be finite and non-negative, "
                f"got {duration!r}"
            )

        return None

    try:
        if original_play is not None:
            scene.play = smoke_play
        if original_wait is not None:
            scene.wait = smoke_wait

        # `construct` above was fetched from scene_cls (a class-level lookup,
        # only to check callability before scene_cls() might itself raise);
        # calling that unbound function with no arguments always raised
        # "missing 1 required positional argument: 'self'". Bind it to the
        # instance actually being smoke-tested.
        scene.construct()

    except Exception:
        return [
            "Manim construct() smoke test FAILED:\n"
            + traceback.format_exc()[-16000:]
        ]

    finally:
        try:
            if original_play is not None:
                scene.play = original_play
        except Exception:
            pass

        try:
            if original_wait is not None:
                scene.wait = original_wait
        except Exception:
            pass

    if play_count == 0:
        return ["construct() executed but produced no self.play() calls"]

    return []


def _manim_fast_render(
    proj: Path,
    src: Path,
    section_dir: Path,
    class_name: str,
) -> None:
    """Run a cheap -ql render before the final render.

    This catches failures that construct() cannot catch: LaTeX compilation,
    Cairo/OpenGL failures, interpolation problems, and actual frame rendering
    errors.  The generated scene is not accepted until this succeeds.
    """
    media_dir = section_dir / "_manim_preflight_media"
    shutil.rmtree(media_dir, ignore_errors=True)
    media_dir.mkdir(parents=True, exist_ok=True)

    timeout = cfg.env_int("P2R_MANIM_PREFLIGHT_TIMEOUT", 180)

    cmd = [
        sys.executable,
        "-m",
        "manim",
        "-ql",
        "--disable_caching",
        "--media_dir",
        str(media_dir),
        str(src),
        class_name,
    ]

    try:
        proc = subprocess.run(
            cmd,
            cwd=str(proj),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise SystemExit(
            f"Manim preflight render timed out after {timeout}s"
        )
    except FileNotFoundError:
        raise SystemExit(
            "Manim backend selected but `python -m manim` is unavailable"
        )

    output = (
        (proc.stdout or "")
        + "\n"
        + (proc.stderr or "")
    )

    if proc.returncode != 0:
        raise SystemExit(
            "Manim low-quality preflight render failed:\n"
            + "\n".join(output.splitlines()[-180:])
        )

    videos = sorted(
        media_dir.rglob("*.mp4"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )

    if not videos:
        raise SystemExit(
            "Manim low-quality preflight completed without producing an MP4"
        )


def _render_manim(proj: Path, src: Path, section_dir: Path,
                  class_name: str) -> list[Path]:
    """Render a validated Manim scene at final quality."""
    target, installed, matches = manimver.status()
    if not matches:
        sys.exit(
            f"[prompt2render] Manim version mismatch: installed "
            f"{installed or 'none'}, but this build targets {target}. "
            f"Run: pip install \"manim=={target}\" (or set "
            f"P2R_MANIM_VERSION={installed} to declare that version "
            "intentionally)."
        )

    section_dir.mkdir(parents=True, exist_ok=True)
    media_dir = section_dir / "_manim_media"
    shutil.rmtree(media_dir, ignore_errors=True)
    media_dir.mkdir(parents=True, exist_ok=True)

    quality = os.environ.get("P2R_MANIM_QUALITY", "-qh")
    if quality not in {"-ql", "-qm", "-qh", "-qp"}:
        quality = "-qh"

    timeout = cfg.env_int("P2R_MANIM_TIMEOUT", 600)

    cmd = [
        sys.executable,
        "-m",
        "manim",
        quality,
        "--disable_caching",
        "--media_dir",
        str(media_dir),
        str(src),
        class_name,
    ]

    try:
        proc = subprocess.run(
            cmd,
            cwd=str(proj),
            capture_output=True,
            text=True,
            timeout=timeout,
            env=cfg.tex_enriched_env(),
        )
    except subprocess.TimeoutExpired:
        raise SystemExit(
            f"Manim final render timed out after {timeout}s"
        )
    except FileNotFoundError:
        raise SystemExit(
            "Manim backend selected but `python -m manim` is unavailable"
        )

    output = (
        (proc.stdout or "")
        + "\n"
        + (proc.stderr or "")
    )

    if proc.returncode != 0:
        raise SystemExit(
            "Manim final render failed:\n"
            + "\n".join(output.splitlines()[-180:])
        )

    videos = sorted(
        media_dir.rglob("*.mp4"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )

    if not videos:
        raise SystemExit(
            "Manim completed without producing an MP4"
        )

    target = section_dir / f"{src.stem}.mp4"
    shutil.copy2(videos[0], target)

    return sorted(
        media_dir.rglob("*.png"),
        key=lambda p: p.stat().st_mtime,
    )


def _record_compat_repairs(
    stem: str,
    section_dir: Path,
    repairs: list,
) -> None:
    """Persist deterministic compatibility repairs for a scene revision.

    Implements spec #41 (repair explainability): every automatic repair is
    archived as ``{stem}/compat_repairs.json`` so the self-correction report
    and any reviewer can see exactly what was changed and why, without
    diffing the generated source by hand.
    """

    try:
        path = Path(section_dir) / "compat_repairs.json"
        existing: list = []
        if path.exists():
            try:
                existing = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                existing = []
        if not isinstance(existing, list):
            existing = []
        serialized = [
            r.as_dict() if hasattr(r, "as_dict") else dict(r)
            for r in repairs
        ]
        # De-duplicate by strategy+before so repeated attempts don't balloon.
        seen = {
            (e.get("strategy"), e.get("before_excerpt"))
            for e in existing
        }
        for entry in serialized:
            key = (entry.get("strategy"), entry.get("before_excerpt"))
            if key not in seen:
                existing.append(entry)
                seen.add(key)
        path.write_text(
            json.dumps(existing, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception:
        # Repair archival is best-effort; never block generation on it.
        pass


def _missing_required_assets(
    proj: Path, stem: str, source: str, brief: str = "",
) -> list[str]:
    """Human instructions for REQUIRED fetched shots the source omits.

    Empty when the section has no real-shot cues (the common case), when
    every required key is referenced, or when the requirement file is
    unreadable -- all advisory, never a reason to fail generation. ``brief``
    counts as usage: a video may be consumed by the timeline through a
    ``stock: <key>`` passthrough written into the ANIM brief.
    """
    try:
        from .freefetch import required_for_stem

        required = required_for_stem(proj, stem)
    except Exception:  # noqa: BLE001 -- advisory
        return []
    haystack = f"{source}\n{brief or ''}"
    out: list[str] = []
    for entry in required:
        key = str(entry.get("key") or "")
        if not key or key in haystack:
            continue
        if entry.get("kind") == "video":
            out.append(
                f'build_object("StockVideoMotion", key={key!r}, '
                f'motion="zoom_in") or `stock: {key}`')
        else:
            out.append(f'build_object("WorldPhoto", key={key!r})')
    return out


def _generate_manim(proj: Path, script: Script, index: int,
                    retries: int = 0, extra_feedback: str = "",
                    dst: Path | None = None,
                    model_env: str | None = None) -> Path:
    """Generate one Manim scene using a multi-stage correctness gate.

    Acceptance order:
        LLM -> AST/API validation -> construct() smoke test ->
        low-quality render -> final render -> canonical scene file.

    The canonical scene is never overwritten by a candidate that has not
    passed all gates.
    """
    sec = next(
        (s for s in script.sections if s.index == index),
        None,
    )
    if sec is None:
        sys.exit(f"[prompt2render] no section {index} in script.md")

    data = align.load(proj, sec.stem)
    sents = data["sentences"]

    if not sents:
        sys.exit(
            f"[prompt2render] section {sec.stem} has no alignment — "
            "run `prompt2render align`"
        )

    outdir = proj / "build" / "scenes"
    outdir.mkdir(parents=True, exist_ok=True)

    if dst is None:
        dst = outdir / f"scene_{sec.stem}.py"
    else:
        dst = Path(dst)
        dst.parent.mkdir(parents=True, exist_ok=True)

    section_dir = outdir / sec.stem
    section_dir.mkdir(parents=True, exist_ok=True)

    previous_context = ""
    if index > 1:
        prev_sec = next(
            (s for s in script.sections if s.index == index - 1),
            None,
        )
        if prev_sec:
            prev_dst = outdir / f"scene_{prev_sec.stem}.py"
            if prev_dst.exists():
                previous_context = (
                    "Previous Manim scene for continuity. Preserve important "
                    "coordinates, scale and visual identity:\n"
                    f"```python\n"
                    f"{prev_dst.read_text(encoding='utf-8')[-10000:]}\n"
                    f"```\n"
                )

    try:
        from .freefetch import prompt_block as _assets_block

        fetched_block = _assets_block(proj, sec.stem)
    except Exception:  # noqa: BLE001 - assets are optional infrastructure
        fetched_block = ""

    # Photoreal Blender stills assigned to this section, so the scene uses
    # the rendered object instead of drawing it from primitives.
    try:
        from .blender_kit import prompting as _blender_prompting

        blender_block = _blender_prompting.prompt_block(proj, sec.stem)
    except Exception:  # noqa: BLE001 - blender assets are optional
        blender_block = ""

    if blender_block:
        fetched_block = (
            f"{fetched_block}\n\n{blender_block}"
            if fetched_block
            else blender_block
        )

    prompt = build_manim_prompt(
        script,
        sec,
        sents,
        previous_context,
        assets_block=fetched_block,
    )
    feedback = extra_feedback

    configured_cap = cfg.env_int(
        "P2R_MAX_SCENE_ATTEMPTS",
        0,
    )

    max_attempts = (
        retries + 1
        if retries > 0
        else (
            configured_cap
            if configured_cap > 0
            else 5
        )
    )

    attempt = 1
    seen_digests: set[str] = set()
    asset_nudged = False

    while attempt <= max_attempts:
        try:
            code = llm.complete(
                prompt + feedback,
                max_tokens=20000,
                require_complete=True,
                label=(
                    f"Manim section {sec.stem} "
                    f"(attempt {attempt}/{max_attempts})"
                ),
                **(
                    {"model_env": model_env}
                    if model_env
                    else {}
                ),
            )
        except llm.TruncatedCompletion as exc:
            # A cut-off response is a retryable outcome, not a dead build:
            # the next attempt is told to aim smaller so it fits.
            cfg.say(
                f"Manim section {sec.stem}: {exc}"
            )

            feedback = (
                "\n\n"
                "YOUR PREVIOUS RESPONSE WAS CUT OFF BEFORE IT FINISHED.\n"
                "Return the COMPLETE module this time. Keep the same "
                "educational content but express it more compactly — "
                "fewer intermediate mobjects, shorter comments — so the "
                "whole module fits in one response.\n"
            )

            attempt += 1
            continue

        except Exception as exc:
            sys.exit(
                f"[prompt2render] Manim section {sec.stem}: "
                f"LLM call failed — {exc}"
            )

        raw_code = strip_fences(code or "").strip()

        # ------------------------------------------------------------------
        # Deterministic, non-LLM repair (spec #6 / #36).
        # Known-safe Manim defects (Arc delta=, Markdown-in-LaTeX, bad
        # Code/Text kwargs, unescaped LaTeX special chars, stray fences /
        # prose) are normalised here *before* the static validator decides
        # whether to spend another LLM round-trip.  This keeps the pipeline
        # from regenerating from scratch over a typo it could have fixed in
        # one line, and records every repair for explainability (spec #41).
        # ------------------------------------------------------------------
        try:
            from .manim_compat import normalize_manim_source

            raw_code, _compat_repairs = normalize_manim_source(raw_code)
            if _compat_repairs:
                _record_compat_repairs(
                    sec.stem, section_dir, _compat_repairs,
                )
        except Exception:
            _compat_repairs = []

        if not raw_code:
            feedback = (
                "\n\n"
                "PREVIOUS RESPONSE WAS EMPTY.\n"
                "Return the complete corrected Manim Python module only.\n"
            )
            attempt += 1
            continue

        digest = hashlib.sha256(
            raw_code.encode("utf-8")
        ).hexdigest()

        preflight_errors = validate_manim_source(raw_code)

        if digest in seen_digests:
            preflight_errors.append(
                "model returned identical source after a failed attempt; "
                "change the implementation"
            )

        seen_digests.add(digest)

        # --------------------------------------------------------------
        # GATE 1: static/API validation
        # --------------------------------------------------------------
        if preflight_errors:
            first = preflight_errors[0][:140]
            cfg.say(
                f"Manim section {sec.stem}: static rejection — {first}"
            )

            feedback = (
                "\n\n"
                "YOUR PREVIOUS MANIM MODULE WAS REJECTED BY STATIC "
                "VALIDATION.\n"
                "RETURN THE COMPLETE CORRECTED MODULE.\n"
                "DO NOT RETURN A PATCH.\n"
                "DO NOT RETURN AN EXPLANATION.\n\n"
                "STATIC ERRORS:\n"
                + "\n".join(
                    f"- {err}" for err in preflight_errors
                )
                + "\n\n"
                "Use only real Manim Community Edition APIs for the "
                "installed target version. Preserve the educational intent."
            )

            attempt += 1
            continue

        # --------------------------------------------------------------
        # GATE 2: compile/import + construct()
        # --------------------------------------------------------------
        class_name = f"Scene{sec.stem}"

        smoke_errors = _smoke_test_manim_source(
            raw_code,
            class_name,
            str(outdir / f"scene_{sec.stem}.py"),
        )

        if smoke_errors:
            cfg.say(
                f"Manim section {sec.stem}: construct rejection — "
                f"{smoke_errors[0][:140]}"
            )

            feedback = (
                "\n\n"
                "YOUR PREVIOUS MANIM MODULE PASSED STATIC VALIDATION "
                "BUT FAILED THE construct() RUNTIME SMOKE TEST.\n"
                "RETURN THE COMPLETE CORRECTED MODULE.\n"
                "DO NOT RETURN A PATCH.\n"
                "DO NOT RETURN AN EXPLANATION.\n\n"
                "EXACT CONSTRUCT() FAILURE:\n"
                + "\n".join(smoke_errors)
                + "\n\n"
                "Fix the root cause. Do not suppress the exception. "
                "Preserve the educational content and intended animation."
            )

            attempt += 1
            continue

        # --------------------------------------------------------------
        # GATE 2.5: required fetched real-world shot
        # --------------------------------------------------------------
        required_missing = _missing_required_assets(
            proj, sec.stem, raw_code, getattr(sec, "anim", "") or "")

        # Nudge at most once: the required shot is a strong preference, not a
        # reason to burn every attempt or drop the section. After one clear
        # instruction the scene proceeds even if the model still omits it.
        if required_missing and not asset_nudged:
            asset_nudged = True
            cfg.say(
                f"Manim section {sec.stem}: required fetched shot omitted — "
                f"{required_missing[0][:140]}"
            )

            feedback = (
                "\n\n"
                "THIS SECTION'S ANIM BRIEF REQUIRES A REAL FETCHED SHOT "
                "(already downloaded to this project) THAT YOUR MODULE OMITTED.\n"
                "RETURN THE COMPLETE CORRECTED MODULE.\n"
                "DO NOT RETURN A PATCH.\n"
                "DO NOT RETURN AN EXPLANATION.\n\n"
                "REQUIRED SHOT(S):\n"
                + "\n".join(f"- {item}" for item in required_missing)
                + "\n\nAdd the exact build_object(...) call(s) above (or the "
                "`stock: <key>` passthrough) and keep them animating; leave "
                "the rest of the scene unchanged."
            )

            attempt += 1
            continue

        # --------------------------------------------------------------
        # Candidate only — never overwrite the accepted canonical source.
        # --------------------------------------------------------------
        candidate = (
            section_dir
            / f"candidate_{attempt}.py"
        )

        candidate.write_text(
            raw_code,
            encoding="utf-8",
        )

        # --------------------------------------------------------------
        # GATE 3: cheap real Manim render
        # --------------------------------------------------------------
        try:
            with _RENDER_LOCK:
                _manim_fast_render(
                    proj,
                    candidate,
                    section_dir,
                    class_name,
                )
        except SystemExit as exc:
            err = str(exc)

            cfg.say(
                f"Manim section {sec.stem}: "
                f"low-quality render rejection — {err[:140]}"
            )

            feedback = (
                "\n\n"
                "YOUR PREVIOUS MANIM MODULE PASSED STATIC VALIDATION "
                "AND construct() SMOKE TEST BUT FAILED THE REAL "
                "LOW-QUALITY MANIM PREFLIGHT RENDER.\n"
                "RETURN THE COMPLETE CORRECTED MODULE.\n"
                "DO NOT RETURN A PATCH.\n"
                "DO NOT RETURN AN EXPLANATION.\n\n"
                "EXACT RENDER FAILURE:\n"
                + err
                + "\n\n"
                "Fix the actual rendering problem. Common causes include "
                "LaTeX errors, renderer errors, invalid animation state, "
                "or objects/coordinates that only fail during rendering. "
                "Preserve the educational intent."
            )

            attempt += 1
            continue

        # --------------------------------------------------------------
        # GATE 4: final requested-quality render
        # --------------------------------------------------------------
        try:
            with _RENDER_LOCK:
                frames = _render_manim(
                    proj,
                    candidate,
                    section_dir,
                    class_name,
                )
        except SystemExit as exc:
            err = str(exc)

            cfg.say(
                f"Manim section {sec.stem}: "
                f"final render rejection — {err[:140]}"
            )

            feedback = (
                "\n\n"
                "YOUR PREVIOUS MANIM MODULE PASSED STATIC VALIDATION, "
                "construct() SMOKE TEST, AND LOW-QUALITY PREFLIGHT, "
                "BUT FAILED THE FINAL MANIM RENDER.\n"
                "RETURN THE COMPLETE CORRECTED MODULE.\n"
                "DO NOT RETURN A PATCH.\n"
                "DO NOT RETURN AN EXPLANATION.\n\n"
                "EXACT FINAL RENDER FAILURE:\n"
                + err
                + "\n\n"
                "Fix the root cause while preserving the educational "
                "content and animation."
            )

            attempt += 1
            continue

        # --------------------------------------------------------------
        # ACCEPT: only now replace the canonical scene source.
        # --------------------------------------------------------------
        dst.write_text(
            raw_code,
            encoding="utf-8",
        )

        cfg.say(
            f"Manim section {sec.stem}: accepted — "
            f"{len(frames)} rendered frames after {attempt} attempt(s)"
        )

        # Remove old candidates after acceptance.
        for old in section_dir.glob("candidate_*.py"):
            if old != candidate:
                try:
                    old.unlink()
                except OSError:
                    pass

        return dst

    sys.exit(
        f"[prompt2render] Manim section {sec.stem}: "
        f"failed after {max_attempts} attempts"
    )


#: Kept for backward compatibility: the unified Manim pipeline now decides
#: Scene vs ThreeDScene per scene (see manim_mode.decide_manim_mode), so a
#: separate flavor string is no longer a pipeline. Appended only when an old
#: ``manim3d`` request arrives, as an explicit 3D hint for the same generator.
_MANIM3D_FLAVOR = (
    "THREE-DIMENSIONAL MATHEMATICAL SCENE (unified Manim pipeline, 3D mode): "
    "define exactly one class inheriting from ThreeDScene (not Scene) and "
    "build genuine native 3D -- ThreeDAxes plus Sphere/Surface/"
    "ParametricFunction/Line3D/Dot3D/volumes -- with native camera "
    "(self.set_camera_orientation/self.move_camera for orbit, dolly, zoom, "
    "focus). Keep 3D lightweight: bounded surfaces (resolution<=24), "
    "bounded objects/particles, no updaters, deterministic motion. "
    "Never fake 3D with 2D objects at z=0. "
)

_THREEJS_QUALITY = os.environ.get("P2R_THREEJS_QUALITY", "preview").strip() or "preview"


def _strip_visual_contract(brief: str) -> str:
    """Remove the harness animation-contract boilerplate from a brief.

    The harness injects ``HARNESS ANIMATION CONTRACT vX`` (layout zones,
    continuity rules, coder contract) into ``entry.anim``. It is
    instructions for coders, not scene content: leaving it in pollutes
    IR purpose/metaphor text and -- worse -- the equation fallback below
    once matched a layout bullet (``- Title zone: y = 7.6..8.6``) as a
    "mathematical equation" overlay.
    """
    marker = "HARNESS ANIMATION CONTRACT"
    idx = str(brief).find(marker)
    if idx >= 0:
        return str(brief)[:idx].strip()
    return str(brief).strip()


def _latex_available() -> bool:
    """Whether Manim's LaTeX toolchain exists (MathTex needs it)."""
    import shutil as _sh
    return bool(_sh.which("latex") or _sh.which("pdflatex"))


def _extract_equation_text(brief: str, narration: str) -> str:
    """Most equation-like literal substring, or '' when there is none.

    Only verbatim text from the storyboard/narration is ever used -- the
    overlay must never invent mathematics. Prefers the longest ``$...$``
    match so a lone symbol (``$b$``) does not beat the real equation
    (``$\\alpha = ...$``) that follows it in the same brief.
    """
    best = ""
    for source in (brief, narration):
        for m in re.finditer(r"\$([^$]{1,80})\$", source):
            cand = m.group(1).strip()
            if len(cand) > len(best):
                best = cand
        if best:
            return best
    for source in (brief, narration):
        for line in source.splitlines():
            s = line.strip().lstrip("-*").strip()
            if not s or len(s) > 80 or len(s) < 5:
                continue
            if "=" not in s:
                continue
            # Layout/contract bullets ("Title zone: y = 7.6..8.6") are not
            # equations even though they contain "=".
            if ".." in s:
                continue
            return s
    return ""


#: Deterministic brief-keyword -> typed 3D entity map. The deterministic
#: threejs/hybrid path used to emit an identical skeleton for every
#: section (one generic sphere + one particle field, only the title
#: label differing) so all sections rendered near-identical videos.
#: These rules give each section content-derived typed objects --
#: matched against the stripped visual brief in rule order, first hit
#: per rule, capped -- which build_threejs_project renders as distinct
#: geometry. Keywords stay generic (physics/visual nouns, not topic
#: names) so the map degrades gracefully on unseen scripts.
#: Deterministic brief-keyword -> 3D entity-type map. Each rule is
#: (keywords, entity type); the entity label is the matched keyword
#: itself, so labels stay verbatim to the script. Specific multi-word
#: phrases come first within a rule so "central mass" wins over "mass".
_ENTITY_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("black hole", "central mass", "massive object", "star", "sun",
       "galaxy", "lens", "mass"), "gravity_well"),
    (("bloch sphere", "bloch", "qubit"), "orbiter"),
    (("hadamard", "cnot", "unitary", "matrix", "operator",
       "gate"), "marker"),
    (("circuit", "wire", "connector"), "trajectory"),
    (("measurement", "meter", "gauge", "projection", "collapse",
       "branch"), "observer"),
    (("register", "classical register", "counter", "slot",
       "box"), "chamber"),
    (("state vector", "vector column", "tensor product", "kronecker",
       "hilbert", "bar chart", "flowchart", "pipeline", "chart",
       "block"), "grid"),
    (("photon", "particle", "pulse", "interference",
       "amplitude"), "photon"),
    (("beam", "ray", "trajectory", "geodesic", "light",
       "vector"), "trajectory"),
    (("heart", "cardiac muscle"), "chamber"),
    (("ventricle",), "chamber"),
    (("atrium", "atria"), "chamber"),
    (("elevator", "cabin", "room"), "chamber"),
    (("valve", "mitral", "tricuspid"), "marker"),
    (("blood", "aorta", "artery", "vein", "vena cava",
       "circulation"), "trajectory"),
    (("septum", "myocardium"), "grid"),
    (("grid", "spacetime", "metric", "surface", "fabric",
       "array", "column", "dimension"), "grid"),
    (("observer", "occupant", "telescope", "detector", "screen"),
     "observer"),
    (("earth", "planet", "satellite", "moon", "sphere"), "orbiter"),
    (("hemisphere", "lobe", "cortex", "cerebellum",
       "white matter"), "chamber"),
    (("thalamus", "hippocampus", "amygdala", "corpus callosum",
       "brainstem", "pons", "medulla", "midbrain", "fornix",
       "insula", "hypothalamus"), "marker"),
    (("optic nerve", "optic tract", "cerebral artery", "carotid",
       "neuron", "synapse"), "trajectory"),
    (("angle", "deflection", "impact parameter", "axis"), "marker"),
)

_MAX_ENTITIES = 4


def _section_entities(brief: str, title: str) -> list[tuple[str, str, str]]:
    """Derive (id, type, label) entities from a visual brief.

    Returns content-typed objects in rule order (first hit per rule),
    skipping labels that duplicate the section title (the subject node
    already shows it). Empty when nothing matches -- callers keep the
    generic subject.
    """
    import re as _re

    hay = f"{title}\n{brief}".lower()
    seen: set[str] = set()
    out: list[tuple[str, str, str]] = []
    title_low = title.strip().lower()
    for keywords, typ in _ENTITY_RULES:
        for keyword in keywords:
            if keyword not in hay:
                continue
            if keyword == title_low:
                break
            eid = _re.sub(r"\W+", "_", keyword).strip("_") or typ
            if eid in seen:
                break
            seen.add(eid)
            out.append((eid, typ, keyword))
            break
        if len(out) >= _MAX_ENTITIES:
            break
    return out


def _section_audio_dur(proj: Path, stem: str) -> float | None:
    """Authoritative section length from the mastered narration audio.

    Alignment sentence ends stop short of trailing silence, so IR built
    on them renders clips shorter than the plan/encode/finish stages
    (which all use audio_map) expect -- a hard finish error. Prefer the
    audio clock; None when unavailable (caller falls back to align).
    """
    try:
        from . import voice as _voice
        sections = (_voice.audio_map(proj) or {}).get("sections", {})
        dur = float((sections.get(stem) or {}).get("dur", 0) or 0)
        return dur if dur > 0 else None
    except (SystemExit, OSError, ValueError, TypeError, AttributeError):
        return None


#: Storyboard target-name -> three.js builder type. The LLM storyboard
#: already carries distinct per-section visuals (register boxes, Bloch
#: spheres, Hadamard matrices, circuit wires, meter icons...); the
#: deterministic threejs/hybrid path used to ignore it and emit one
#: generic sphere per section. These rules map storyboard target names
#: to distinct geometry so each section renders a different world.
_STORYBOARD_TYPE_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("photon", "particle", "pulse", "signal"), "photon"),
    (("well", "galaxy", "lens", "hole", "star", "mass"),
     "gravity_well"),
    (("sphere", "bloch", "qubit", "orbiter", "planet", "globe",
       "ball"), "orbiter"),
    (("ring", "halo", "matrix", "gate", "equation", "formula",
       "symbol", "angle", "marker", "radius", "parameter",
       "thalamus", "hippocampus", "amygdala", "putamen", "pallidus",
       "caudate", "fornix", "insula", "colliculus", "geniculate",
       "nucleus", "ganglion"), "marker"),
    (("beam", "ray", "light", "trajectory", "geodesic", "wire",
       "circuit", "line", "connector", "flow", "path", "branch",
       "arc", "artery", "nerve", "tract", "chiasm", "callosum",
       "capsule", "commissure"), "trajectory"),
    (("grid", "spacetime", "surface", "plane", "chart", "diagram",
       "dimension", "scaling", "map", "profile", "view"), "grid"),
    (("register", "box", "chamber", "cabin", "array", "column",
       "counter", "slot", "lobe", "hemisphere", "gyrus", "cortex",
       "cerebellum", "pons", "medulla", "midbrain", "brainstem",
       "stem"), "chamber"),
    (("observer", "meter", "gauge", "detector", "telescope",
       "projection", "collapse", "icon"), "observer"),
)

_STORYBOARD_FALLBACK_TYPES = (
    "orbiter", "chamber", "grid", "trajectory", "observer",
    "marker", "photon",
)


def _storyboard_target_type(name: str) -> str:
    """Map a storyboard motion-target name to a distinct 3D builder type."""
    low = str(name or "").lower()
    for keywords, typ in _STORYBOARD_TYPE_RULES:
        if any(k in low for k in keywords):
            return typ
    import hashlib as _hl
    h = int(_hl.sha256(low.encode()).hexdigest()[:8], 16)
    return _STORYBOARD_FALLBACK_TYPES[h % len(_STORYBOARD_FALLBACK_TYPES)]


def _storyboard_states_for(proj, stem: str) -> list[dict]:
    """Load LLM storyboard states for one section; [] when unavailable."""
    try:
        import json as _json
        base = Path(proj) / "build" / "harness" / "storyboard.json"
        if not base.exists():
            return []
        data = _json.loads(base.read_text(encoding="utf-8"))
        for sec in data.get("sections", []) or []:
            if str(sec.get("stem", "")) == str(stem):
                states = sec.get("states", []) or []
                return [s for s in states if isinstance(s, dict)]
        return []
    except Exception:
        return []


def _looks_like_math(value: str) -> bool:
    """Storyboard values that read as equations/formulas for overlays."""
    s = str(value or "").strip()
    if not s or len(s) > 80 or len(s) < 2:
        return False
    if any(t in s for t in ("=", "|", "^", "/", "sqrt", "alpha", "beta",
                            "psi", "theta", "phi", "%", "+", "->")):
        return True
    return False


def _ir_from_section(sec, sents: list[dict], renderer: str,
                     duration: float | None = None, proj=None):
    """Deterministically build Scene IR v1 from a storyboard section.

    No LLM: objects, flows, camera, and overlays derive from the
    classified visual requirements and verbatim brief/narration text,
    plus the LLM storyboard states when available (distinct per-section
    targets/values -> distinct 3D worlds instead of one generic sphere
    with only the title label differing).
    ``duration`` should be the section audio length so rendered clips
    match the timeline exactly; it falls back to the alignment span.
    """
    from .render_router import classify_requirements
    from .scene_ir.adapter import from_planner_brief

    brief = _strip_visual_contract(str(getattr(sec, "anim", "") or ""))
    title = str(getattr(sec, "title", "") or sec.stem)
    narration = " ".join(str(s.get("text", "")) for s in sents)
    if duration is None:
        duration = float(sents[-1].get("end", 8.0)) if sents else 8.0
    duration = max(1.0, float(duration))
    req = classify_requirements(brief, narration, title)

    scene = from_planner_brief(
        scene_id=f"scene_{sec.stem}",
        title=title,
        anim_brief=brief,
        narration=narration,
        duration=max(1.0, duration),
        section=str(sec.stem),
        complexity=round(0.3 + 0.5 * max(req.spatial_depth, req.cinematic,
                                         req.dynamic_particles), 2),
    )
    scene.renderer = renderer
    # Storyboard motion targets first: they are the most specific depiction
    # of this section (e.g. frontal_lobe, corpus_callosum, optic_chiasm),
    # so they take priority over the generic brief-keyword entities below.
    # Labels stay human-readable: the atlas backend matches them against
    # real mesh names to spotlight each section's own structures.
    _sb_states: list[dict] = _storyboard_states_for(proj, sec.stem) if proj else []
    _sb_targets: list[str] = []
    _sb_ops: list[str] = []
    _sb_values: list[str] = []
    for _st in _sb_states:
        for _m in (_st.get("motion", []) or []):
            if not isinstance(_m, dict):
                continue
            _sb_ops.append(str(_m.get("op", "")))
            for _k in ("target", "into", "anchor"):
                _v = _m.get(_k)
                if isinstance(_v, str) and _v.strip():
                    _sb_targets.append(_v.strip())
        for _v in (_st.get("values", []) or []):
            if isinstance(_v, str) and _v.strip():
                _sb_values.append(_v.strip())
    if _sb_targets:
        from prompt2render.scene_ir.schema import AnimationSpec as _SbAnim
        from prompt2render.scene_ir.schema import ObjectSpec as _SbObj
        _seen = {o.id for o in scene.objects}
        _slot = 0
        for _t in _sb_targets:
            import re as _re2
            _eid = _re2.sub(r"\W+", "_", _t.lower()).strip("_") or "node"
            if _eid in _seen:
                continue
            if len(scene.objects) >= 9:
                break
            _seen.add(_eid)
            _etype = _storyboard_target_type(_t)
            _label = _t.replace("_", " ")[:42]
            scene.objects.append(_SbObj(id=_eid, type=_etype,
                                        role="subject", importance=0.7,
                                        label=_label))
            _s = round((_slot * max(0.5, duration / max(1, len(_sb_targets)))) , 2)
            scene.animations.append(_SbAnim(
                type="reveal", start=min(_s, max(0.0, duration - 0.5)),
                end=min(duration, _s + 2.0), detail={"target": _eid}))
            _slot += 1
    for eid, etype, elabel in _section_entities(brief, title):
        if eid in {o.id for o in scene.objects}:
            continue
        if len(scene.objects) >= 11:
            break
        from prompt2render.scene_ir.schema import AnimationSpec as _Anim
        from prompt2render.scene_ir.schema import ObjectSpec as _Obj
        scene.objects.append(_Obj(id=eid, type=etype, role="subject",
                                  importance=0.7, label=elabel))
        scene.animations.append(_Anim(
            type="reveal", start=0.0, end=min(duration, 2.0),
            detail={"target": eid}))
    if req.dynamic_particles >= 0.4 and renderer != "atlas":
        # The atlas stage renders its own flow particles over real meshes;
        # an extra IR flow object only reads as a placeholder there.
        from prompt2render.scene_ir.schema import AnimationSpec, ObjectSpec
        scene.objects.append(ObjectSpec(id="flow_field", type="particle_field",
                                        role="field", importance=0.7,
                                        label="flow"))
        scene.animations.append(AnimationSpec(
            type="particle_flow", start=0.0, end=duration,
            detail={"from": "subject", "to": "flow_field"}))
    if any(_o in ("Rotate", "orbit_reveal") for _o in _sb_ops):
        scene.camera.type = "slow_orbit"
    elif any(_o in ("MoveTo", "Transform", "push_in") for _o in _sb_ops):
        if scene.camera.type == "static":
            scene.camera.type = "push_in"
    if req.spatial_depth >= 0.6 and req.camera_motion >= 0.4:
        scene.camera.type = "slow_orbit"
    elif req.camera_motion >= 0.4:
        scene.camera.type = "push_in"
    equation = _extract_equation_text(brief, narration)
    equation_verbatim = bool(
        re.search(r"\$([^$]{1,80})\$", brief)
        or re.search(r"\$([^$]{1,80})\$", narration))
    if equation and (equation_verbatim or req.equations_overlay >= 0.3):
        from prompt2render.scene_ir.schema import OverlaySpec
        # Without a LaTeX toolchain MathTex cannot render (see doctor):
        # fall back to a Text label so the overlay stays renderable and
        # still distinct per section.
        _otype = "mathtex" if _latex_available() else "label"
        scene.overlays.append(OverlaySpec(
            type=_otype, content=equation, start=0.0, end=duration,
            target="subject"))
    if not scene.overlays and (req.equations_overlay >= 0.4
                               or renderer == "hybrid"):
        # Hybrid is defined by its Manim explanatory layer: with no
        # overlay there is nothing to explain and HybridRenderer rejects
        # the scene. Fall back to a title label (verbatim, never
        # invented) rather than failing generation.
        from prompt2render.scene_ir.schema import OverlaySpec
        scene.overlays.append(OverlaySpec(
            type="label", content=title[:80], start=0.0,
            end=min(duration, 4.0), target="subject"))
    # Atlas explainer beats: resolve each storyboard state to real mesh
    # ids with its narration sentence window, so the atlas page can zoom
    # the camera to the exact part under discussion and spotlight it.
    if renderer == "atlas" and _sb_states and sents:
        try:
            from prompt2render.renderers.atlas import (
                compute_beats as _compute_beats,
                infer_cast as _infer_cast,
            )
            _beats = _compute_beats(
                _sb_states, sents, duration,
                cast=_infer_cast(scene))
            if _beats:
                scene.composition["beats"] = _beats
        except Exception:
            pass
    # Storyboard math values become timed overlays so the Manim layer
    # differs per section instead of repeating the title everywhere.
    if _sb_values:
        from prompt2render.scene_ir.schema import OverlaySpec as _SbOver
        _seen_v: set[str] = {o.content for o in scene.overlays}
        _maths = [v for v in _sb_values if _looks_like_math(v)]
        _maths = [v for v in _maths if v not in _seen_v][:3]
        if _maths:
            # Replace the generic title fallback when real math exists:
            # keep at most the title plus distinct equations.
            if (len(scene.overlays) == 1 and scene.overlays[0].type == "label"
                    and scene.overlays[0].content == title[:80]):
                scene.overlays = []
                _seen_v = set()
            _win = max(2.0, duration / max(1, len(_maths)))
            for _i, _v in enumerate(_maths):
                _s = round(_i * _win, 2)
                # Rendered as Text (label), not MathTex: this environment
                # has no LaTeX (see doctor), and values like "|00>" are
                # verbatim storyboard text -- distinct per section either
                # way, with no LaTeX dependency.
                scene.overlays.append(_SbOver(
                    type="label", content=_v[:80], start=_s,
                    end=min(duration, _s + _win), target="subject"))
        elif _sb_values and len(scene.overlays) == 1 and scene.overlays[0].type == "label":
            # No equations in this section (e.g. pipeline recap): use the
            # storyboard's own short stage labels instead of repeating the
            # title, so the Manim layer still differs per section.
            _labels = [v for v in dict.fromkeys(_sb_values)
                       if 1 < len(v) <= 42 and v not in _seen_v][:3]
            if _labels:
                scene.overlays = []
                _win = max(2.0, duration / max(1, len(_labels)))
                for _i, _v in enumerate(_labels):
                    _s = round(_i * _win, 2)
                    scene.overlays.append(_SbOver(
                        type="label", content=_v[:80], start=_s,
                        end=min(duration, _s + _win), target="subject"))
    return scene


def _generate_threejs(proj: Path, script: Script, index: int, renderer: str,
                      dst: Path | None = None, decision=None) -> Path:
    """Generate a Three.js/Hybrid section deterministically (no LLM).

    Builds Scene IR from the storyboard, captures the clip immediately so
    downstream stages hydrate it like any other render artifact, and writes
    the IR + routing record as ``scene_<stem>.threejs.json``. Returns the
    JSON path; the clip lands at ``sections/<stem>.mp4`` (or beside a
    repair sidecar ``dst``).
    """
    sec = next((s for s in script.sections if s.index == index), None)
    if sec is None:
        sys.exit(f"[prompt2render] no section {index} in script.md")

    data = align.load(proj, sec.stem)
    sents = data["sentences"]
    if not sents:
        sys.exit(f"[prompt2render] section {sec.stem} has no alignment — "
                 "run `prompt2render align`")
    narration = " ".join(str(s.get("text", "")) for s in sents)
    duration = max(1.0, float(sents[-1].get("end", 8.0)))

    outdir = proj / "build" / "scenes"
    outdir.mkdir(parents=True, exist_ok=True)
    canonical = outdir / f"scene_{sec.stem}.threejs.json"
    sidecar = dst is not None and Path(dst) != outdir / f"scene_{sec.stem}.py"
    json_path = (Path(dst).with_name(Path(dst).stem + ".threejs.json")
                 if sidecar else canonical)
    json_path.parent.mkdir(parents=True, exist_ok=True)

    if not sidecar:
        clip = proj / "sections" / f"{sec.stem}.mp4"
        script_md = proj / "script.md"
        align_path = proj / "build" / "align" / f"{sec.stem}.json"
        storyboard_path = proj / "build" / "harness" / "storyboard.json"
        sources = [p for p in (script_md, align_path, storyboard_path)
                   if p.exists()]
        if (json_path.exists() and clip.exists()
                and all(json_path.stat().st_mtime >= p.stat().st_mtime
                        for p in sources)
                and clip.stat().st_mtime >= json_path.stat().st_mtime):
            cfg.say(f"section {sec.stem}: threejs scene current, skipping")
            return json_path
    else:
        clip = json_path.with_suffix(".mp4")

    from .render_router import describe

    scene = _ir_from_section(sec, sents, renderer,
                             duration=_section_audio_dur(proj, sec.stem),
                             proj=proj)
    if decision is None:
        # Observability only -- the renderer was already chosen by the
        # caller. Full capability routing (not the legacy two-backend
        # rule) so the printed card matches the decision vocabulary.
        from .render_router import route_section
        decision = route_section(
            brief=str(getattr(sec, "anim", "") or ""), narration=narration,
            title=str(getattr(sec, "title", "") or ""),
            requested="auto")
        print(describe(decision, scene_label=f"{sec.stem} {sec.title}"))

    if renderer == "hybrid":
        from .renderers.hybrid import HybridRenderer
        result = HybridRenderer().render(
            scene, clip, quality=_THREEJS_QUALITY,
            workdir=clip.parent / f".p2r_{sec.stem}_hy")
    else:
        from .renderers.threejs import ThreeJSRenderer
        result = ThreeJSRenderer().render(
            scene, clip, quality=_THREEJS_QUALITY,
            workdir=clip.parent / f".p2r_{sec.stem}_tj")
    if not result.ok:
        sys.exit(f"[prompt2render] section {sec.stem}: {renderer} generation "
                 f"failed: {'; '.join(result.errors) or result.fallback_reason}")

    # No extra normalise: the renderer already delivered sections/<stem>.mp4
    # at delivery spec and exact narration duration (ffmpeg cannot safely
    # read and write the same path in place).

    json_path.write_text(json.dumps({
        "backend": renderer,
        "scene_ir": scene.to_dict(),
        "routing": decision.to_dict(),
        "clip": str(clip),
        "quality": _THREEJS_QUALITY,
    }, indent=2, sort_keys=True), encoding="utf-8")
    cfg.say(f"section {sec.stem}: renderer={renderer.upper()} "
            f"clip ready ({duration:.1f}s)")
    return json_path


def _generate_atlas(proj: Path, script: Script, index: int,
                    dst: Path | None = None, decision=None) -> Path:
    """Generate a section from real BodyParts3D meshes (human-atlas).

    Same deterministic record contract as ``_generate_threejs`` (Scene IR
    + routing + clip in ``scene_<stem>.threejs.json``) so timeline
    passthrough, verifier_execution, and the finish tail consume it
    unchanged; only the ``backend`` field reads ``"atlas"``.
    """
    sec = next((s for s in script.sections if s.index == index), None)
    if sec is None:
        sys.exit(f"[prompt2render] no section {index} in script.md")

    data = align.load(proj, sec.stem)
    sents = data["sentences"]
    if not sents:
        sys.exit(f"[prompt2render] section {sec.stem} has no alignment — "
                 "run `prompt2render align`")
    narration = " ".join(str(s.get("text", "")) for s in sents)
    duration = max(1.0, float(sents[-1].get("end", 8.0)))

    outdir = proj / "build" / "scenes"
    outdir.mkdir(parents=True, exist_ok=True)
    canonical = outdir / f"scene_{sec.stem}.threejs.json"
    sidecar = dst is not None and Path(dst) != outdir / f"scene_{sec.stem}.py"
    json_path = (Path(dst).with_name(Path(dst).stem + ".threejs.json")
                 if sidecar else canonical)
    json_path.parent.mkdir(parents=True, exist_ok=True)

    if not sidecar:
        clip = proj / "sections" / f"{sec.stem}.mp4"
        script_md = proj / "script.md"
        align_path = proj / "build" / "align" / f"{sec.stem}.json"
        sources = [p for p in (script_md, align_path) if p.exists()]
        if (json_path.exists() and clip.exists()
                and all(json_path.stat().st_mtime >= p.stat().st_mtime
                        for p in sources)
                and clip.stat().st_mtime >= json_path.stat().st_mtime):
            cfg.say(f"section {sec.stem}: atlas scene current, skipping")
            return json_path
    else:
        clip = json_path.with_suffix(".mp4")

    from .render_router import describe

    scene = _ir_from_section(sec, sents, "atlas",
                             duration=_section_audio_dur(proj, sec.stem),
                             proj=proj)
    if decision is None or getattr(decision, "renderer", "") != "atlas":
        from .render_router import route_section
        decision = route_section(
            brief=str(getattr(sec, "anim", "") or ""), narration=narration,
            title=str(getattr(sec, "title", "") or ""),
            requested="atlas")
        print(describe(decision, scene_label=f"{sec.stem} {sec.title}"))

    from .renderers.atlas import AtlasRenderer
    result = AtlasRenderer().render(
        scene, clip, quality=_THREEJS_QUALITY,
        workdir=clip.parent / f".p2r_{sec.stem}_at")
    if not result.ok:
        sys.exit(f"[prompt2render] section {sec.stem}: atlas generation "
                 f"failed: {'; '.join(result.errors) or result.fallback_reason}")

    json_path.write_text(json.dumps({
        "backend": "atlas",
        "scene_ir": scene.to_dict(),
        "routing": decision.to_dict(),
        "clip": str(clip),
        "quality": _THREEJS_QUALITY,
    }, indent=2, sort_keys=True), encoding="utf-8")
    cfg.say(f"section {sec.stem}: renderer=ATLAS "
            f"clip ready ({duration:.1f}s)")
    return json_path


def _generate_blender(proj: Path, script: Script, index: int,
                      dst: Path | None = None) -> Path:
    """Render a section as a Blender clip (renderers/blender.py).

    Same record contract as atlas/threejs (``scene_<stem>.threejs.json``
    with backend ``"blender"`` + ``sections/<stem>.mp4``), so the harness
    hydrates the clip and finish assembles it unchanged. Quality comes from
    ``P2R_BLENDER_QUALITY`` (draft|preview|production|cinematic, default
    production). Cached by the Scene IR + quality.
    """
    import hashlib
    sec = next((s for s in script.sections if s.index == index), None)
    if sec is None:
        sys.exit(f"[prompt2render] no section {index} in script.md")
    data = align.load(proj, sec.stem)
    sents = data["sentences"]
    if not sents:
        sys.exit(f"[prompt2render] section {sec.stem} has no alignment — "
                 "run `prompt2render align`")
    duration = _section_audio_dur(proj, sec.stem) or max(
        1.0, float(sents[-1].get("end", 8.0)))
    quality = os.environ.get("P2R_BLENDER_QUALITY", "production").strip() or "production"
    record = proj / "build" / "scenes" / f"scene_{sec.stem}.threejs.json"
    clip = proj / "sections" / f"{sec.stem}.mp4"
    record.parent.mkdir(parents=True, exist_ok=True)
    scene = _ir_from_section(sec, sents, "blender", duration=duration, proj=proj)
    key = hashlib.sha256(json.dumps([scene.to_dict(), quality], sort_keys=True,
                                    default=str).encode()).hexdigest()[:16]
    if record.exists() and clip.exists():
        try:
            if json.loads(record.read_text(encoding="utf-8")).get("key") == key:
                cfg.say(f"section {sec.stem}: blender clip current, skipping")
                return record
        except ValueError:
            pass
    from .renderers.blender import BlenderRenderer
    cfg.say(f"section {sec.stem}: rendering BLENDER ({quality}, {duration:.1f}s)")
    result = BlenderRenderer().render(scene, clip, quality=quality,
                                      workdir=clip.parent / f".p2r_{sec.stem}_bl")
    if not result.ok:
        raise RuntimeError(f"section {sec.stem}: blender failed: "
                           f"{'; '.join(result.errors) or result.fallback_reason}")
    record.write_text(json.dumps({
        "backend": "blender", "key": key, "scene_ir": scene.to_dict(),
        "routing": {"renderer": "blender", "reasons": ["engine blender"]},
        "clip": str(clip), "quality": quality,
    }, indent=2, sort_keys=True), encoding="utf-8")
    cfg.say(f"section {sec.stem}: renderer=BLENDER clip ready ({duration:.1f}s)")
    return record


def generate(proj: Path, script: Script, index: int, retries: int = 0,
             extra_feedback: str = "", dst: Path | None = None,
             model_env: str | None = None, allowed=None,
             routing_log: list | None = None) -> Path:
    """Unified renderer entry point. Routing happens BEFORE code generation.

    Selection (MANIM is the single primary renderer for 2D + 3D):
      [MANIM]       -> true Manim Scene/construct(), auto-selecting plain
                       Scene (2D) vs native ThreeDScene (3D) per scene
      [MANIM3D]     -> deprecated alias for MANIM 3D mode (same pipeline,
                       same validator; normalized to MANIM + 3D hint)
      [THREEJS]     -> deterministic Three.js project + captured clip
      [HYBRID]      -> Three.js base + transparent Manim overlay, composited
      [MATPLOTLIB]  -> existing Scenekit/Matplotlib backend
      [AUTO]        -> capability-driven routing (render_router)

    Global override:
      P2R_RENDERER=manim|manim3d|threejs|hybrid|matplotlib|atlas|auto

    ``allowed`` (or ``P2R_RENDERERS`` csv, published by the harness from its
    enabled plugins) constrains capability routing to renderers the active
    pipeline can actually consume. When unset, the historical
    manim/matplotlib rule runs unchanged.

    ``dst`` redirects the generated module to a specific path instead of the
    canonical ``build/scenes/scene_<stem>.py``. The harness uses it to write
    repair candidates into a sidecar workspace so the currently-accepted
    scene is never overwritten by an unproven regeneration. ``None`` (the
    default) preserves the historical behaviour exactly.

    ``routing_log`` optionally collects the RoutingDecision per section for
    the AUTO RENDER PLAN summary.
    """
    from .render_router import allowed_from_env, normalize_renderer, route_section

    sec = next((s for s in script.sections if s.index == index), None)
    if sec is None:
        sys.exit(f"[prompt2render] no section {index} in script.md")

    if allowed is None:
        allowed = allowed_from_env()

    # Section-level engine choice (> ENGINE: line, [machine]/[blender] tag,
    # or the planner's build/engines.json) wins over capability routing.
    from . import engines as _engines
    _eng = _engines.engine_for(sec, proj, warn=cfg.warn)
    if _eng == "beat" and dst is None:
        try:
            return _engines.generate(proj, script, index, _eng)
        except (Exception, SystemExit) as exc:
            cfg.warn(f"section {sec.stem}: beat engine failed ({str(exc)[:200]}); "
                     "falling back to free-form manim")
    if _eng in ("machine", "blender") and dst is None:
        return _engines.generate(proj, script, index, _eng)

    configured = os.environ.get("P2R_RENDERER", "auto").strip().lower()
    if configured in {"manim", "manim3d", "threejs", "hybrid", "matplotlib",
                      "atlas"}:
        requested = normalize_renderer(configured)
    else:
        requested = "auto"

    if requested == "auto":
        from .render_router import wants_atlas as _wants_atlas
        _brief = str(getattr(sec, "anim", "") or "")
        _title = str(getattr(sec, "title", "") or "")
        if "[atlas]" in _brief.lower():
            requested = "atlas"
        elif _wants_atlas(_strip_visual_contract(_brief), "", _title) \
                and "atlas" in set(allowed or ()):
            requested = "atlas"

    decision = None
    if allowed is None and requested == "auto":
        renderer = _legacy_select_renderer(sec)
        cfg.say(f"section {sec.stem}: renderer={renderer.upper()}")
    else:
        brief = _strip_visual_contract(
            str(getattr(sec, "anim", "") or ""))
        decision = route_section(
            brief=brief, title=str(getattr(sec, "title", "") or ""),
            requested=requested, available=set(allowed or ()),
        )
        renderer = decision.renderer
        if decision.fallback:
            cfg.warn(f"section {sec.stem}: renderer fallback: "
                     f"{decision.fallback} "
                     f"(requested={decision.requested} "
                     f"selected={decision.renderer})")
        from .render_router import describe
        print(describe(decision, scene_label=f"{sec.stem} {sec.title}"))
        if routing_log is not None:
            routing_log.append((sec.stem, decision))

    if renderer in ("manim", "manim3d"):
        # Unified pipeline: "manim3d" is a deprecated alias that only adds
        # an explicit 3D hint. The compiler (manim_mode) still decides
        # Scene vs ThreeDScene per scene; the renderer is always MANIM.
        flavor = _MANIM3D_FLAVOR if renderer == "manim3d" else ""
        if renderer == "manim3d":
            cfg.say(f"section {sec.stem}: renderer manim3d is deprecated "
                    f"(unified manim pipeline, 3D mode hint applied)")
        return _generate_manim(
            proj, script, index,
            retries=retries,
            extra_feedback=(flavor + extra_feedback),
            dst=dst,
            model_env=model_env,
        )

    if renderer in ("threejs", "hybrid"):
        return _generate_threejs(
            proj, script, index, renderer,
            dst=dst,
            decision=decision,
        )

    if renderer == "atlas":
        return _generate_atlas(
            proj, script, index,
            dst=dst,
            decision=decision,
        )

    return _generate_matplotlib(
        proj, script, index,
        retries=retries,
        extra_feedback=extra_feedback,
        dst=dst,
        model_env=model_env,
    )


def _generate_matplotlib(proj: Path, script: Script, index: int, retries: int = 0,
            extra_feedback: str = "", dst: Path | None = None,
            model_env: str | None = None) -> Path:
    # The SceneKit/matplotlib path is retired: scenekit.py and stills.py are
    # deleted, Manim is the only renderer, and nothing calls this. It is kept
    # (rather than cut, which would mean unpicking a 300-line body) purely so
    # `git log -p` and the retired-scenekit reference copy stay navigable -- but
    # it must fail loudly rather than half-run if anything ever reaches it.
    raise RuntimeError(
        "the SceneKit/matplotlib generator is retired; Manim is the only "
        "renderer (see prompt2render/harness/config.yaml -> generator_manim)"
    )


def default_jobs(n: int) -> int:
    """How many sections to storyboard at once.

    Almost all of this stage is spent waiting on Gemini, so concurrency here
    is close to free wall-clock: five sections that each take 40 s serially
    finish in about 40 s together. Threads rather than processes — the SDK
    releases the GIL on the socket, and each call needs its own client anyway.

    Capped low on purpose. The free tier meters requests per minute as well as
    per day, and firing a whole script at it at once is the fastest way to
    turn a working run into a wall of 429s.
    """
    want = cfg.env_int("P2R_SCENE_JOBS", 0)
    if want > 0:
        return max(1, min(want, n or 1))
    return max(1, min(3, n or 1))


def scene_attempt_cap(configured_cap: int) -> int | None:
    """Interpret ``P2R_MAX_SCENE_ATTEMPTS``. ``None`` means unbounded.

    ``0`` used to mean "loop until the section validates", which is not a
    bound at all: a section the model cannot get right (or one whose
    validator is wrong) would keep calling the API until the daily quota
    was gone. Treating a mistyped/omitted value as "spend without limit" is
    the wrong default, so an unbounded run now requires a second,
    explicit acknowledgment.
    """
    if configured_cap > 0:
        return max(1, configured_cap)

    if cfg.env_bool("P2R_ALLOW_UNBOUNDED_SCENE_ATTEMPTS", False):
        cfg.warn(
            "P2R_MAX_SCENE_ATTEMPTS=0 with "
            "P2R_ALLOW_UNBOUNDED_SCENE_ATTEMPTS=1: a section that never "
            "validates will call the model indefinitely"
        )
        return None

    cfg.warn(
        "P2R_MAX_SCENE_ATTEMPTS=0 is no longer silently unbounded; "
        "capping at 5 attempts per section. Set "
        "P2R_ALLOW_UNBOUNDED_SCENE_ATTEMPTS=1 to restore the unbounded loop."
    )
    return 5


def continuity_enabled() -> bool:
    """Whether cross-section prompt continuity is on (default: yes)."""
    return os.environ.get("P2R_CONTINUITY", "1").strip().lower() not in {
        "0", "false", "off", "no",
    }


def resolve_scene_jobs(n: int, jobs: int | None = None) -> int:
    """How many sections to generate concurrently — the single source of truth.

    Both call sites (``generate_all`` below and
    ``harness/plugins/generator_code``) used to re-implement this rule, and
    both discarded an explicit ``jobs`` request whenever continuity was on.
    Net effect: ``generator_code.jobs: 6`` in ``harness/config.yaml`` was
    dead configuration and every build storyboarded strictly one section at
    a time — the single largest block of wall clock on a cold build (one
    16k-token LLM round trip per section, plus retries).

    The rule, in priority order:

    1. Continuity off — honour ``jobs`` (or the ``P2R_SCENE_JOBS`` /
       built-in default when it is ``None``).
    2. Continuity on, no explicit request — serial, exactly as before.
       Continuity anchors section *N*'s prompt on section *N-1*'s accepted
       code, so concurrency genuinely races; the safe default stays serial.
    3. Continuity on, explicit request — honour it, and warn. An operator
       who writes ``jobs: 6`` (or passes ``--scene-jobs 6``) has asked for
       concurrency; silently ignoring that is worse than the continuity
       trade-off it was protecting, because nothing in the logs says so.
    """

    requested = max(1, int(jobs)) if jobs else 0
    explicit = requested > 1

    if not continuity_enabled():
        return max(1, min(requested or default_jobs(n), n or 1))

    if explicit:
        cfg.warn(
            f"storyboarding {n} section(s) with {requested} concurrent "
            "workers while P2R_CONTINUITY is on: cross-section prompt "
            "continuity is disabled for this run. Set jobs: 1 (or unset "
            "--scene-jobs) for continuity, or P2R_CONTINUITY=0 to make "
            "this the silent default."
        )
        return max(1, min(requested, n or 1))

    return 1


def generate_all(proj: Path, script: Script, index: int | None = None,
                 retries: int = 0, jobs: int | None = None) -> None:
    """Retired with the SceneKit renderer -- use the harness instead.

    ``prompt2render build`` now routes through the harness
    (``harness/plugins/renderer_manim/generator.py`` ->
    ``GeneratorManimPlugin``), which is the only code generator left. This
    entry point, its ``scenes`` CLI command and ``cmd_build``'s old
    ``_run_pipeline`` call chain all went with ``renderer_stills``.
    """
    raise RuntimeError(
        "scenes.generate_all is retired with the SceneKit renderer; run "
        "`prompt2render build <slug>` (harness + generator_manim) instead"
    )
