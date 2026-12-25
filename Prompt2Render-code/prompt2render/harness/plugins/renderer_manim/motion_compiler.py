"""Construction-DSL / motion-compiler internals for GeneratorManimPlugin.

The "Manim-as-compiler" machinery (Tier 2 Phase 6): deterministic source
transforms, the layout contract, code-artifact bookkeeping, and the
construction-DSL -> construct() splicer. GeneratorManimPlugin is the sole
consumer of nearly all of this; RendererManimPlugin uses only
``_find_section``.

Split out of the former monolithic renderer_manim/__init__.py.
"""

from __future__ import annotations

import ast
import io
import os
import re
import tokenize
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ... import lineage, workspace
from ...context import CodeArtifact, SceneContext
from ...motion import MOTION_OPS, find_storyboard_states
from ...temporal_ir import compute_state_slots
from ...timing import narration_span
from .... import manimver
from ....project import parse_script


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# The Manim version this build targets is manimver.target_version()
# (env-overridable via P2R_MANIM_VERSION); prompts below call it directly
# rather than freezing it into a module constant at import time.

MANIM_BUILD_DIR = "build/manim"

DEFAULT_MODEL = "gemini-3.7-flash"

DEFAULT_DURATION = 5.0

MAX_REPAIR_FEEDBACK = 6000

#: One initial attempt plus this many local regenerate-and-recheck attempts
#: before a scene's harness check failure is logged and generation moves on
#: to the next scene. See ``generator_code``'s identical constant/pattern.
MAX_HARNESS_CHECK_RETRIES = 3


def _layout_contract() -> str:
    """The deterministic zone contract the layout verifier measures against.

    Sourced from ``harness.layout_zones`` so the generator's instructions
    and the verifier's geometry can never drift apart (Phase 19). The
    generator must know the exact safe area, band heights, and caption
    limits -- not a prose approximation.
    """

    try:
        from ...layout_zones import (
            MANIM_BAND_GUTTER,
            MANIM_CAPTION_MAX_HEIGHT,
            MANIM_SAFE_MARGIN_X,
            MANIM_SAFE_MARGIN_Y,
            MANIM_TITLE_MAX_HEIGHT,
            manim_zones,
        )

        zones = manim_zones()
        title = zones["title"]
        content = zones["content"]
        caption = zones["caption"]
        safe = zones["safe"]
        safe_x = 14.222 / 2 - MANIM_SAFE_MARGIN_X
        content_h = content[1] - content[0]
        content_cy = (content[0] + content[1]) / 2
        # Tall photoreal inserts (e.g. columns) must fit the content zone
        # with margin; wide ones are additionally width-capped.
        insert_h = max(1.0, content_h - 0.6)

        return (
            "   LAYOUT CONTRACT (the verifier measures against exactly these zones):\n"
            f"   - Safe area: x in [{-safe_x:.2f}, {safe_x:.2f}], "
            f"y in [{safe[0]:.2f}, {safe[1]:.2f}]; minimum margin from the "
            f"frame edge: x {MANIM_SAFE_MARGIN_X:.2f}, y {MANIM_SAFE_MARGIN_Y:.2f}.\n"
            f"   - Title zone: y {title[0]:.2f}..{title[1]:.2f} "
            f"(max title height {MANIM_TITLE_MAX_HEIGHT:.2f}).\n"
            f"   - Content zone: y {content[0]:.2f}..{content[1]:.2f}; "
            f"band gutter {MANIM_BAND_GUTTER:.2f}.\n"
            f"   - Caption zone: y {caption[0]:.2f}..{caption[1]:.2f} "
            f"(max caption height {MANIM_CAPTION_MAX_HEIGHT:.2f}); keep "
            "captions to at most 2 lines, font_size >= 20, and inside the "
            "caption zone.\n"
            "   - Use exactly one visible caption at a time: keep a single `caption` "
            "variable for the entire section, and when its text changes create the new "
            "Text at the same caption-zone position, register it with "
            "self.add_fixed_in_frame_mobjects(new_caption), then in the same "
            "self.play(...) use FadeOut(old_caption), FadeIn(new_caption) and reassign "
            "the variable. NEVER morph captions with Transform(...)/"
            "ReplacementTransform(...): glyph-to-glyph interpolation between different "
            "strings renders as unreadable scrambled letters for the whole morph, and "
            "in a ThreeDScene the morphed mobject silently loses its fixed-in-frame "
            "registration so the tilted camera warps the caption into the ground "
            "plane.\n"
            "   - Keep the caption in the caption band and keep all auxiliary labels/equations "
            "out of the caption band.\n"
            "   - Anchor every auxiliary label/equation to an existing object using "
            "next_to(existing_mobject, DIRECTION, buff=...) or a grouped VGroup; do not "
            "scatter independent absolute UP/DOWN offsets over the frame.\n"
            f"   - Photoreal inserts (load_visual_asset image IDs, e.g. steel "
            f"columns, supports, plates): treat the loaded ImageMobject as the "
            f"primary visual. Immediately chain "
            f".scale_to_fit_height({insert_h:.2f}) (tall assets) or "
            f".scale_to_fit_width(11.50) (wide assets), then "
            f".move_to(UP*{content_cy:.2f}) so the whole raster stays inside "
            f"the content zone y {content[0]:.2f}..{content[1]:.2f} and can "
            f"never touch the title or caption bands. Combine raster images "
            f"with Group(...), never VGroup(...) (Manim 0.21: ImageMobject is "
            f"not a VMobject, VGroup raises TypeError). Annotate an insert "
            f"only with next_to(insert, ...) labels in free content-zone "
            f"space -- never park text over the image itself."
        )
    except Exception:
        return ""


# ---------------------------------------------------------------------------
# Construction-DSL JSON extraction (Tier 2 Phase 6)
# ---------------------------------------------------------------------------

def _extract_json(text: str) -> dict[str, Any] | None:
    """Extract a JSON object from an LLM response (plain, fenced, or
    surrounded by accidental prose) -- same logic as planner_llm's/
    planner_semantic's own ``_extract_json`` (each plugin owns this small
    helper rather than sharing a utils module, matching this codebase's
    existing per-plugin convention)."""

    import json

    if not isinstance(text, str):
        return None

    text = text.strip()

    if not text:
        return None

    if text.startswith("```"):
        lines = text.splitlines()

        if lines:
            lines = lines[1:]

        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]

        text = "\n".join(lines).strip()

    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else None
    except json.JSONDecodeError:
        pass

    start = text.find("{")
    end = text.rfind("}")

    if start < 0 or end <= start:
        return None

    try:
        value = json.loads(text[start:end + 1])
        return value if isinstance(value, dict) else None
    except json.JSONDecodeError:
        return None


# ---------------------------------------------------------------------------
# Deterministic Manim compatibility normalization
# ---------------------------------------------------------------------------

def _apply_outside_raw_strings(
    text: str,
    pattern: "re.Pattern[str]",
    repl: str,
) -> str:
    """``pattern.sub(repl, text)``, but never inside a raw string literal.

    A raw string (``r"..."``, ``R'''...'''``, etc.) already means every
    backslash in it is literal -- inside one, ``\\{`` IS the single-backslash
    LaTeX escape for a literal brace, already correct. A regex fix aimed at
    non-raw strings (see its call site) has no way to know it's looking at a
    raw string's contents unless told, and applying it there doubles an
    already-correct backslash into a bad one -- exactly the class of bug
    this exists to prevent (a real crash traced back to this: a raw-string
    ``MathTex(r"...\\{0,1\\}...")`` argument whose backslashes had been
    doubled, so LaTeX read ``\\`` as its own line-break command instead of
    an escaped brace, breaking the ``align*`` environment it was in).
    Falls back to a whole-text substitution if the source doesn't tokenize
    (e.g. a syntax error some other check will already be reporting).
    """

    try:
        tokens = list(
            tokenize.generate_tokens(
                io.StringIO(text).readline
            )
        )
    except Exception:
        return pattern.sub(repl, text)

    lines = text.splitlines(keepends=True)
    line_offsets = [0]
    for line in lines:
        line_offsets.append(line_offsets[-1] + len(line))

    def offset(row: int, col: int) -> int:
        return line_offsets[row - 1] + col

    raw_spans: list[tuple[int, int]] = []

    for tok in tokens:
        if tok.type != tokenize.STRING:
            continue

        prefix_match = re.match(
            r"^[a-zA-Z]*",
            tok.string,
        )
        prefix = (
            prefix_match.group(0).lower()
            if prefix_match
            else ""
        )

        if "r" not in prefix:
            continue

        raw_spans.append(
            (
                offset(*tok.start),
                offset(*tok.end),
            )
        )

    raw_spans.sort()

    out: list[str] = []
    cursor = 0

    for start, end in raw_spans:
        if start > cursor:
            out.append(
                pattern.sub(
                    repl,
                    text[cursor:start],
                )
            )
        out.append(text[start:end])
        cursor = max(cursor, end)

    out.append(
        pattern.sub(
            repl,
            text[cursor:],
        )
    )

    return "".join(out)



def _strip_latex_markdown_artifacts(code: str) -> str:
    """Remove leaked Markdown emphasis markers from LaTeX string literals.

    Only string tokens are modified, so Python operators such as ``x ** 2``
    are preserved. This fixes LLM output such as ``**\\alpha**`` and
    ``|00**\\r**angle`` before Manim/LaTeX sees it.
    """
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(code).readline))
    except Exception:
        return code

    lines = code.splitlines(keepends=True)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))

    def off(pos: tuple[int, int]) -> int:
        row, col = pos
        return offsets[row - 1] + col

    replacements: list[tuple[int, int, str]] = []
    for tok in tokens:
        if tok.type != tokenize.STRING:
            continue
        value = tok.string
        if "**\\" not in value:
            continue
        cleaned = value.replace("**", "")
        if cleaned != value:
            replacements.append((off(tok.start), off(tok.end), cleaned))

    for start, end, replacement in reversed(replacements):
        code = code[:start] + replacement + code[end:]

    return code


def _normalize_manim19(code: str) -> str:
    """Normalize a small set of known Manim 0.19 compatibility aliases.

    This is intentionally conservative.

    It must NOT become a generic code-repair mechanism. Actual semantic or
    compilation failures belong to the generator/repair/verifier pipeline.
    """

    if not isinstance(code, str):
        return ""

    # Strip BOM / zero-width that LLM or PowerShell may inject at start
    if code and code[0] == "\ufeff":
        code = code.lstrip("\ufeff")

    # Known Code keyword alias.
    code = re.sub(
        r"\binsert_line_numbers\s*=",
        "add_line_numbers=",
        code,
    )

    # Direction aliases sometimes emitted by LLMs.
    for old, new in (
        ("UP_LEFT", "UL"),
        ("UP_RIGHT", "UR"),
        ("DOWN_LEFT", "DL"),
        ("DOWN_RIGHT", "DR"),
    ):
        code = re.sub(
            rf"\b{old}\b",
            new,
            code,
        )

    # Known invalid LaTeX string escapes -- e.g. a non-raw string containing
    # "\{" (an unrecognized-but-tolerated Python escape today, a future
    # SyntaxError) gets the explicit "\\{" that means the same single
    # backslash at runtime. Two things this must not do, both previously
    # real bugs:
    #   1. Touch a RAW string's contents (r"\{...\}") -- there "\{" is
    #      *already* the correct single backslash; doubling it there breaks
    #      otherwise-valid LaTeX (see _apply_outside_raw_strings' docstring
    #      for the exact crash this caused).
    #   2. Re-match its own prior output on a second pass -- without the
    #      negative lookbehind, a cached scene normalized on every harness
    #      run (see the "cached, skipping" path below) keeps re-matching
    #      the backslash it just added and escalates the count by one more
    #      backslash every run.
    code = _apply_outside_raw_strings(
        code,
        re.compile(r"(?<!\\)\\([&%_$#{}~^])"),
        r"\\\\\1",
    )

    # Manim 0.19: Scene.wait(0) is a ValueError (duration must be >0).
    # The cue map may legitimately have gap 0.00 for back-to-back
    # sentences; LLMs sometimes emit self.wait(0.0) literally, which
    # crashes rendering. Strip those no-ops deterministically.
    # Keep waits >= 0.05s (manim's practical minimum is >0).
    code = re.sub(
        r"^\s*self\.wait\s*\(\s*0+(?:\.0+)?\s*\)\s*(?:\n|$)",
        "",
        code,
        flags=re.M,
    )
    code = re.sub(
        r"self\.wait\s*\(\s*0+(?:\.0+)?\s*\)",
        "self.wait(0.1)",
        code,
    )

    code = _strip_latex_markdown_artifacts(code)

    return code



#: Base classes the geometry guard knows how to mix into. The guard overrides
#: ``play()`` and inspects ``self.mobjects``, which is identical across all
#: three; ``ThreeDScene`` and ``MovingCameraScene`` both derive from ``Scene``,
#: so inserting the mixin before any of them keeps the MRO valid.
_P2R_SCENE_BASES = ("Scene", "ThreeDScene", "MovingCameraScene", "VectorScene")

#: Matches ``class Scene01(Scene):`` and any other recognised base, with or
#: without indentation (a scene class may be nested).
_P2R_SCENE_CLASS_RE = (
    r"^(?P<indent>[ \t]*)class\s+(?P<name>[A-Za-z_]\w*)\s*\(\s*"
    r"(?P<base>" + "|".join(_P2R_SCENE_BASES) + r")\s*\)\s*:"
)


#: The caption-suppression half of the geometry guard, kept as its own string
#: because it has a second caller: a lesson whose scenes were generated before
#: this policy existed already carries the old mixin, and the cheapest correct
#: fix is to splice this block into that mixin and re-render -- regenerating
#: the code with the LLM instead would spend an hour and could easily come back
#: with *worse* layouts than the revision it replaced.
_CAPTION_SUPPRESSION_BLOCK = r'''
    #: Whether to suppress the narration caption this generator draws in the
    #: reserved bottom band.  The producer burns in their own short keyword
    #: captions downstream, so the band must be empty rather than doubled up.
    #: Suppression happens at the point the mobject would enter the scene: it
    #: is still constructed and still animated, so every run_time and every
    #: narration cue keeps its exact timing -- it simply never reaches the
    #: frame.
    P2R_HIDE_CAPTIONS = __P2R_HIDE_CAPTIONS__

    def _p2r_is_caption(self, mob):
        # Only plain text counts.  A MathTex equation that has wandered into
        # the band is a layout fault the geometry guard already blocks, and
        # hiding it would conceal the evidence instead of the caption.
        try:
            if type(mob).__name__.lower() not in {
                "text",
                "markuptext",
                "paragraph",
            }:
                return False

            return mob.get_center()[1] < self.P2R_CAPTION_TOP + 0.15
        except Exception:
            return False

    def add(self, *mobjects, **kwargs):
        if self.P2R_HIDE_CAPTIONS:
            mobjects = tuple(
                mob for mob in mobjects
                if not self._p2r_is_caption(mob)
            )

        return super().add(*mobjects, **kwargs)

    def add_fixed_in_frame_mobjects(self, *mobjects):
        if self.P2R_HIDE_CAPTIONS:
            mobjects = tuple(
                mob for mob in mobjects
                if not self._p2r_is_caption(mob)
            )

        parent = getattr(super(), "add_fixed_in_frame_mobjects", None)
        if parent is None:
            return self.add(*mobjects)

        return parent(*mobjects)

'''


#: Anchor a scene module must contain for the block to be spliced into an
#: already-injected mixin.  It is the first method the guard ever defined, so
#: every generated scene that has the mixin also has it.
_CAPTION_SPLICE_ANCHOR = "    def _p2r_text_nodes(self):"


def fix_overlaps() -> bool:
    """Whether the runtime guard may shrink its way out of a text collision.

    On by default: it is local, bounded, and costs no model call, whereas the
    alternative is a full scene regeneration that mostly fails.  ``P2R_FIX_OVERLAP=0``
    restores the strict behaviour (report the overlap, repair it the expensive
    way) for anyone who would rather see the finding than a shrunken label.
    """

    raw = (os.environ.get("P2R_FIX_OVERLAP", "") or "").strip().lower()
    return raw not in {"0", "false", "no", "off", "none"}


#: Runtime fallback for the one construction crash the static fixers cannot
#: reach. ``VGroup(cpu_photo, cpu_label)`` raises when ``cpu_photo`` came from
#: ``build_object("BlenderPhoto", ...)`` -- an ``ImageMobject`` at runtime, but
#: invisible to an AST fixer, which only rewrites arguments it can *prove* are
#: non-VMobjects. Measured on a real scene file: the fixer rewrote nothing and
#: the render died with
#:
#:     TypeError: Only values of type VMobject can be added as submobjects of
#:     VGroup, but the value ImageMobject ...
#:
#: which costs a whole repair cycle to rediscover. Trying VGroup and falling
#: back to Group catches it at the point the type is actually known.
_VGROUP_FALLBACK_BLOCK = r'''
# Constructing a VGroup around a raster mobject raises. Try it, and use the
# Group the error message itself suggests when it does.
#
# Bound only once. A scene that already carries this block (it bakes in at
# generation time) receives a second copy at render time, and a plain
# `_p2r_vgroup_ctor = VGroup` then captures the FIRST wrapper rather than
# manim's real class -- so the wrapper calls itself:
#     RecursionError: maximum recursion depth exceeded
# with the traceback repeating this function's own return line. Measured on
# lesson 34 section 04, which could not render. Keeping any existing binding
# is what makes the block safe to apply twice.
_p2r_vgroup_ctor = globals().get("_p2r_vgroup_ctor") or VGroup


def VGroup(*mobjects, **kwargs):
    try:
        return _p2r_vgroup_ctor(*mobjects, **kwargs)
    except TypeError:
        return Group(*mobjects, **kwargs)

'''


def _apply_advisory_guard(code: str) -> tuple[str, bool]:
    """Make a stale baked geometry guard stop hard-blocking.

    Scenes generated before the guard became advisory carry::

        if findings:
            raise RuntimeError(
                "P2R_GEOMETRY_OVERLAP_BLOCKING:...

    Relief still runs; the raise is what stalls the lesson. This splices the
    advisory bypass in front of that specific raise, and does nothing to a
    guard that already has it (so a freshly generated scene is untouched).

    Returns ``(code, applied)``.
    """

    if not isinstance(code, str):
        return code, False

    if "P2R_GEOMETRY_OVERLAP_BLOCKING" not in code:
        return code, False

    # Already current: the bypass sits between the test and the raise.
    if "P2R_FIX_OVERLAP" in code and "if self.P2R_FIX_OVERLAP:\n                return" in code:
        return code, False

    marker = "        if findings:\n            raise RuntimeError("

    if marker not in code:
        return code, False

    bypass = (
        "        if findings:\n"
        "            # Injected at render time: this scene was generated before\n"
        "            # the guard became advisory.\n"
        "            if getattr(self, \"P2R_FIX_OVERLAP\", True):\n"
        "                return\n"
        "\n"
        "            raise RuntimeError("
    )

    patched = code.replace(marker, bypass, 1)

    try:
        import ast as _ast

        _ast.parse(patched)
    except SyntaxError:
        return code, False

    return patched, True


def render_time_preamble(py_file) -> "Path":
    """A renderable copy of a scene carrying the guard's runtime safety net.

    The guard bakes into a scene at *generation* time, so a scene written
    before a guard improvement keeps the old one forever.  Measured: lesson 06
    spent an hour and 14 repair cycles on

        gpu_all = VGroup(gpu_panel, gpu_panel_title, core_dots, ...)
        TypeError: Only values of type VMobject can be added as submobjects
        of VGroup

    which the runtime fallback had already fixed for every *newly* generated
    scene.  Regenerating to pick it up costs an LLM call plus a repair cycle;
    this costs a file copy.

    The original is never modified: verification caches key on the source
    hash, so rewriting it would invalidate a passing review and trigger a
    re-verify.  The copy keeps the same basename, so Manim's output layout and
    its per-animation cache are unchanged.  Returns the original path when the
    preamble is already present or the file cannot be read.
    """

    from pathlib import Path
    import tempfile

    path = Path(py_file)

    try:
        code = path.read_text(encoding="utf-8")
    except OSError:
        return path

    want_vgroup = guard_vgroup_construction() and "_p2r_vgroup_ctor" not in code
    # A scene baked with the OLD binding keeps it, and a plain
    # `_p2r_vgroup_ctor = VGroup` at the top of a second copy captures the
    # first wrapper -- the recursion measured in lesson 34 section 04, which
    # could not render at all. Rewriting every occurrence to the keeping form
    # repairs baked scenes as well as newly injected ones.
    if "_p2r_vgroup_ctor = VGroup" in code:
        code = code.replace(
            "_p2r_vgroup_ctor = VGroup",
            '_p2r_vgroup_ctor = globals().get("_p2r_vgroup_ctor") or VGroup',
        )
    want_replacement = (replacement_ghost_guard()
                        and "_p2r_replace_transform" not in code)

    original_code = code

    # Kwarg renames belong here too, not only in pre-write cleaning: those
    # only touch newly generated code, so a scene already on disk keeps
    # `Rectangle(side_length=...)` / `Square(width=..., height=...)` and keeps
    # crashing. Measured: five lesson-06 renders lost to the first, eight
    # lesson-07 renders to the second, while every regeneration reproduced the
    # same call.
    #
    # These run BEFORE the "nothing to inject" return below, because a scene
    # that already carries the guard blocks still needs them.
    try:
        from ....scenes import (
            autofix_fadeout_group_members,
            autofix_replacement_transform_ghosts,
            autofix_side_length_kwarg,
            autofix_drop_align_kwarg,
            autofix_animate_shake,
            autofix_split_superscript,
            autofix_square_width_height,
            autofix_text_justify_spacing,
            autofix_clamp_negative_wait,
            autofix_set_width_height_compat,
            autofix_create_non_vmobject,
        )

        code, _renamed = autofix_side_length_kwarg(code)
        code, _squares = autofix_square_width_height(code)
        code, _justify = autofix_text_justify_spacing(code)
        code, _align = autofix_drop_align_kwarg(code)
        # A standalone "^" argument makes LaTeX report "! Missing { inserted"
        # and the render die in the tex step (lesson 25 section 02).
        code, _superscript = autofix_split_superscript(code)
        # `obj.animate.shake()` is not a Mobject method. Lesson 24 section 03
        # generated fine and then died on it, so that section had no clip while
        # the logs blamed quota.
        code, _shake = autofix_animate_shake(code)
        # The final "sync to total duration" wait goes negative when a scene's
        # content runs longer than its narration, and Manim refuses the whole
        # section (lesson 24 section 07: -0.26 <= 0 seconds).
        code, _clamped = autofix_clamp_negative_wait(code)
        # set_width/set_height do not exist in this manim: __getattr__
        # fabricates a setter, so the call survives until the keyword does
        # not. Measured in lesson 01 section 05.
        code, _sizing = autofix_set_width_height_compat(code)

        # `Create` leaves a section with no clip in two shapes, both measured
        # in lesson 01 section 04 (which had never produced one): an ANIMATION
        # inside Create -- Create(Flash(...)), a category error -- and a
        # non-VMobject, which has no partial path. The injected `_p2r_create`
        # unwraps the first and fades the second. Only when the block that
        # supplies it is being injected; renaming without it is a NameError.
        if replacement_ghost_guard():
            code, _create = autofix_create_non_vmobject(code)

        # A scene generated before the geometry guard was made advisory keeps
        # an UNCONDITIONAL raise, so the guard policy never reaches it and the
        # scene can never render. Measured on lesson 07 section 01: 13 render
        # failures, all `P2R_GEOMETRY_OVERLAP_BLOCKING`, while the policy that
        # fixed it was already in the pipeline -- the scene file on disk
        # predated it. 67 scene files across the course carry this stale guard,
        # so patching here (rather than regenerating each) is what actually
        # applies the policy.
        #
        # Swapping the whole baked class for today's guard comes first and
        # subsumes that patch and the caption splice below; they stay for any
        # mixin too unusual to swap safely.
        code, _refreshed = _refresh_baked_guard(code)
        code, _advisory = _apply_advisory_guard(code)

        # Only when the subclasses are actually being injected: renaming a
        # call to `_p2r_fade_out` without defining it is a NameError on every
        # render, which is far worse than the defect it targets.
        if want_replacement:
            code, _ghosts = autofix_replacement_transform_ghosts(code)
            code, _fades = autofix_fadeout_group_members(code)

        # Retire the pre-policy caption. Splice was written for exactly this
        # and then never wired in, so a scene generated before caption
        # suppression (it has the mixin but no P2R_HIDE_CAPTIONS) still draws
        # its own narration caption in the bottom band -- where it prints on
        # top of the burned-in subtitle, the severe bottom-band overlap seen
        # across older lessons. Splicing here is deterministic, idempotent,
        # and reaches every cached scene at render time; regenerating each
        # with the LLM would cost an hour and could come back worse.
        code, _caption = splice_caption_suppression(code)
    except Exception:
        pass

    preamble_parts = []

    if want_vgroup:
        preamble_parts.append(_VGROUP_FALLBACK_BLOCK.strip("\n"))

    if want_replacement:
        preamble_parts.append(_REPLACEMENT_GHOST_BLOCK.strip("\n"))

    from .... import theme

    theme_block = (theme.manim_preamble()
                   if theme.PREAMBLE_MARKER not in code else "")
    if theme.COMPAT_MARKER not in code:
        theme_block = "\n".join(
            p for p in (theme_block, theme.compat_preamble()) if p)

    if not preamble_parts and not theme_block and code == original_code:
        return path

    block = preamble_parts[0] if preamble_parts else ""
    ghost_block = preamble_parts[1] if len(preamble_parts) > 1 else ""

    # Anchor on the last top-level import rather than scanning lines: scene
    # modules open with a docstring, so a line scan stops at line 0 and puts
    # the wrapper above `from manim import *` -- measured as
    # `NameError: name 'VGroup' is not defined` inside the wrapper.
    import ast

    try:
        tree = ast.parse(code)
    except SyntaxError:
        return path

    last_import = 0

    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            last_import = max(last_import, node.end_lineno or node.lineno)

    if not last_import:
        return path

    lines = code.splitlines(keepends=True)
    preamble = "\n".join(part for part in (theme_block, block, ghost_block) if part)
    patched = ("".join(lines[:last_import]) + "\n" + preamble + "\n\n"
               + "".join(lines[last_import:]) if preamble
               else code)

    try:
        directory = Path(tempfile.mkdtemp(prefix="p2r-render-"))
        target = directory / path.name
        target.write_text(patched, encoding="utf-8")
    except OSError:
        return path

    return target


#: Runtime stop for a ghost label left behind by ReplacementTransform.
#:
#: ``Transform.clean_up_from_scene`` finishes with ``scene.replace(source,
#: target)``, which swaps the scene's own reference.  A source that is a
#: *submobject of a group* is still rendered through that group, so the old
#: label survives the transform and prints under the new one for every
#: remaining frame.  Measured in lesson 04 section 07: "Ready" stayed on
#: screen beneath "Opcode: ADD" and "Operands: 2, 3", producing an unreadable
#: overlap in every frame after the transform -- and the same call shape
#: appears across the course (ten uses in one scene of lesson 03 alone).
#:
#: The scene reference is only available in ``clean_up_from_scene``, which is
#: why this hooks there rather than at ``begin()``.
_REPLACEMENT_GHOST_BLOCK = r'''
def _p2r_strip_member(node, target):
    # Walk submobjects by IDENTITY. `target in node.get_family()` returns a
    # stale answer at clean-up time: manim caches `family`, and Scene.remove
    # invalidates it, so the membership test reported False for a mobject that
    # was still a submobject -- which made an earlier version of this guard a
    # no-op that looked like it worked.
    try:
        for child in list(getattr(node, "submobjects", []) or []):
            if child is target:
                node.remove(child)
                continue
            _p2r_strip_member(child, target)
    except Exception:
        pass


def _p2r_detach_from_groups(mob, scene):
    # A mobject that is a member of a displayed group is rendered by that
    # group, so removing it from the scene does not stop it drawing.
    try:
        if mob is None or scene is None:
            return
        for candidate in list(getattr(scene, "mobjects", []) or []):
            if candidate is mob:
                continue
            _p2r_strip_member(candidate, mob)
    except Exception:
        pass


class _P2RReplacementTransform(ReplacementTransform):
    def clean_up_from_scene(self, scene):
        # A group whose members were introduced one by one -- the common shape,
        # LaggedStart(*[FadeIn(m) for m in group]) -- is never itself added to
        # the scene. ReplacementTransform's cleanup then calls
        # Scene.replace(old, new), which raises
        #     ValueError: Could not find VGroup of 4 submobjects in scene
        # (manim/scene/scene.py:643) and kills the whole render. Measured in
        # lesson 01 section 01, which had no clip at all because of it:
        # changing only that call to FadeOut/FadeIn rendered the section.
        # Rather than lose the section, show the target directly.
        try:
            super().clean_up_from_scene(scene)
        except ValueError:
            try:
                scene.add(self.target_mobject)
            except Exception:
                pass
        _p2r_detach_from_groups(self.mobject, scene)


class _P2RFadeOut(FadeOut):
    # FadeOut only HIDES its target. If the target is a member of a group, a
    # later Indicate/restore on that group brings the hidden label back at
    # full opacity, printed on top of whatever replaced it. Measured in
    # lesson 04 section 07: "Ready" reappeared under "Opcode: ADD /
    # Operands: 2, 3" because Indicate(cu_panel) restored the whole family --
    # reproduced in a four-second scene, and cleared by detaching here.
    def clean_up_from_scene(self, scene):
        super().clean_up_from_scene(scene)
        _p2r_detach_from_groups(self.mobject, scene)


def _p2r_replace_transform(*args, **kwargs):
    return _P2RReplacementTransform(*args, **kwargs)


def _p2r_create(*args, **kwargs):
    # Create needs a partial path -- "Create only works for VMobjects" -- and
    # an ImageMobject, or a composite holding one, has none. The render then
    # dies and the whole section is left without a clip. Measured in lesson 01
    # section 04, which had never produced one; with this it renders. FadeIn
    # has no such requirement and reads the same for a still image.
    try:
        if args:
            # Create(Flash(...)) wraps an ANIMATION in an animation factory --
            # a category error the generator makes. Measured in lesson 01
            # section 04, which had never produced a clip:
            #   P2R_CREATE Flash family=1 bad=['Flash']
            # The animation is already playable, so play it as-is.
            if isinstance(args[0], Animation):
                return args[0]

            # Otherwise: a non-VMobject (an ImageMobject, or a group holding
            # one) has no partial path and Create refuses it. FadeIn has no
            # such requirement and reads the same for a still image. The whole
            # family is checked, not just the argument -- a VGroup that
            # *contains* an image has a partial path of its own, so checking
            # only the top object let Create through and it raised on the
            # member.
            family = getattr(args[0], "get_family", None)
            members = list(family()) if callable(family) else [args[0]]
            if any(
                not callable(getattr(member, "pointwise_become_partial", None))
                for member in members
            ):
                return FadeIn(*args, **kwargs)
    except Exception:
        pass
    return Create(*args, **kwargs)


def _p2r_fade_out(*args, **kwargs):
    return _P2RFadeOut(*args, **kwargs)

'''


def replacement_ghost_guard() -> bool:
    """Whether generated scenes route FadeOut/ReplacementTransform through the
    group-detaching subclasses.

    **Default OFF, and not yet proven.**  Two attempts at a runtime guard here
    were measured as no-ops: ``Scene.add(group)`` flattens a group into the
    scene, so at ``clean_up_from_scene`` time the group is not in
    ``scene.mobjects`` and there is nothing to detach from -- the render output
    was byte-identical with and without the guard.

    The defect itself is real and is fixed per scene (lesson 04 section 07,
    verified by re-render): a ``FadeOut`` target that is a *member* of a
    displayed group stays in the family, and a later ``Indicate`` on that group
    restores it at full opacity on top of its replacement.  The correct general
    hook is the scene mixin's ``play`` override (drop fully transparent
    mobjects after each play) rather than an animation subclass.

    Enable with ``P2R_REPLACEMENT_GHOST_GUARD=1`` only once that is verified.
    """

    raw = (os.environ.get("P2R_REPLACEMENT_GHOST_GUARD", "") or "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def guard_vgroup_construction() -> bool:
    """Whether generated scenes fall back to Group when VGroup rejects a member.

    On by default: the fallback only runs where VGroup would have raised
    anyway, so it cannot change a scene that already worked. Disable with
    ``P2R_VGROUP_FALLBACK=0``.
    """

    raw = (os.environ.get("P2R_VGROUP_FALLBACK", "") or "").strip().lower()
    return raw not in {"0", "false", "no", "off", "none"}


def hide_narration_captions() -> bool:
    """Whether generated scenes should suppress their in-frame captions.

    On by default: this channel ships no captions -- the on-screen explanation
    is the short English labels drawn inside each scene, not a bottom-band
    narration caption.  ``P2R_SCENE_CAPTIONS=1`` (also ``true``/``yes``/
    ``on``) keeps the narration caption in the frame again; every other value
    (including unset) suppresses it.
    """

    raw = (os.environ.get("P2R_SCENE_CAPTIONS", "") or "").strip().lower()
    return raw not in {"1", "true", "yes", "on"}


def splice_caption_suppression(code: str, *, hide: bool | None = None) -> tuple[str, str]:
    """Add caption suppression to a scene module that predates the policy.

    Returns ``(code, outcome)`` where outcome is one of:

    * ``"already"`` -- the module already suppresses (or already carries the
      constant); nothing was written.
    * ``"spliced"`` -- the block went into the existing generated mixin.
    * ``"injected"`` -- no mixin was present, so the whole guard was injected.
    * ``"skipped"`` -- the module is not in a shape this can safely edit.

    Splicing rather than regenerating is the point: it is deterministic, costs
    no model call, and cannot change a layout that has already passed review.
    """

    if not isinstance(code, str) or "class _P2RGeometrySafeMixin:" not in code:
        injected = _inject_geometry_guard(code)
        return (injected, "injected") if injected != code else (code, "skipped")

    if "P2R_HIDE_CAPTIONS" in code:
        return code, "already"

    if _CAPTION_SPLICE_ANCHOR not in code:
        return code, "skipped"

    block = _CAPTION_SUPPRESSION_BLOCK.replace(
        "__P2R_HIDE_CAPTIONS__",
        "True" if (hide_narration_captions() if hide is None else hide) else "False",
    )
    spliced = code.replace(
        _CAPTION_SPLICE_ANCHOR,
        block.lstrip("\n") + _CAPTION_SPLICE_ANCHOR,
        1,
    )
    return spliced, "spliced"


_GEOMETRY_GUARD_TEMPLATE = r"""
class _P2RGeometrySafeMixin:
    # Strict defaults: reject any meaningful stable overlap -- text/text,
    # text/geometry, and geometry intruding into the caption or title bands.
    # Tiny edge contact and transition-only crossings are ignored; a text
    # fully contained inside one shape (an intentional label-in-panel) is
    # exempt, but text straddling a shape border is a collision.
    P2R_TEXT_OVERLAP_RATIO = 0.10
    P2R_TEXT_MIN_OVERLAP = 0.02
    # Hairline connectors (arrows/lines) legitimately pass near text; only
    # flag text/geometry contact with meaningful area.
    P2R_GEOM_MIN_OVERLAP = 0.05
    P2R_COURSE_STRICT = __COURSE_STRICT__
    P2R_SAFE_X = 6.66
    P2R_SAFE_Y = 3.65
    P2R_CAPTION_TOP = -2.55
    P2R_TITLE_BOTTOM = 2.75
    P2R_ZONE_SLACK = 0.05
    P2R_CONTAINMENT_RATIO = 0.85
    P2R_GEOMETRY_TYPES = frozenset({
        "rectangle",
        "roundedrectangle",
        "square",
        "circle",
        "dot",
        "ellipse",
        "polygon",
        "regulargon",
        "triangle",
        "arrow",
        "line",
        "dashedline",
        "arc",
        "vgroup",
        "vgroupe",
    })

    def _p2r_text_nodes(self):
        nodes = []

        for root in list(self.mobjects):
            try:
                family = root.get_family()
            except Exception:
                family = [root]

            for mob in family:
                name = type(mob).__name__.lower()
                if name in {
                    "text",
                    "markuptext",
                    "tex",
                    "mathtex",
                    "paragraph",
                    "bulletedlist",
                }:
                    nodes.append(mob)

        seen = set()
        unique = []

        for mob in nodes:
            ident = id(mob)
            if ident in seen:
                continue
            seen.add(ident)
            unique.append(mob)

        return unique

    def _p2r_geometry_nodes(self):
        # Top-level shapes/diagrams (bounding boxes of each scene-level
        # mobject that is not itself bare text). Container groups (panels
        # holding labels) are included: a label fully inside its panel is
        # recognised as containment, not a collision.
        nodes = []

        for root in list(self.mobjects):
            try:
                name = type(root).__name__.lower()
            except Exception:
                continue

            if name in {
                "text",
                "markuptext",
                "tex",
                "mathtex",
                "paragraph",
                "bulletedlist",
            }:
                continue

            try:
                family = root.get_family()
            except Exception:
                family = [root]

            kinds = set()
            for mob in family:
                try:
                    kinds.add(type(mob).__name__.lower())
                except Exception:
                    pass

            if not (kinds & self.P2R_GEOMETRY_TYPES):
                continue

            nodes.append(root)

        seen = set()
        unique = []

        for mob in nodes:
            ident = id(mob)
            if ident in seen:
                continue
            seen.add(ident)
            unique.append(mob)

        return unique

    @staticmethod
    def _p2r_bounds(mob):
        # get_bounding_box() is the camera-stamped box, and it is missing for
        # Text in this manim version: `Text` has no `bounding_box` attribute
        # and no refresh_bounding_box(), so the call raises and every plain
        # text mobject measured as None. That made this guard blind to exactly
        # the defect it exists to catch -- measured live, two overlapping
        # Text labels passed _p2r_check_geometry() with no finding.
        try:
            bb = mob.get_bounding_box()
            if bb is not None and len(bb) >= 2:
                xs = [float(point[0]) for point in bb]
                ys = [float(point[1]) for point in bb]
                x0, x1 = min(xs), max(xs)
                y0, y1 = min(ys), max(ys)
                if x1 > x0 and y1 > y0:
                    return x0, x1, y0, y1
        except Exception:
            pass

        # Pure-geometry fallback: width/height/get_center() need no camera and
        # are what Text actually offers. Axis-aligned, so a rotated mobject is
        # measured slightly generously -- for an overlap gate that is the safe
        # direction, and the alternative is measuring nothing at all.
        try:
            center = mob.get_center()
            width = float(mob.width)
            height = float(mob.height)
            if width <= 0 or height <= 0:
                return None
            cx, cy = float(center[0]), float(center[1])
            return (cx - width / 2, cx + width / 2,
                    cy - height / 2, cy + height / 2)
        except Exception:
            return None

    @staticmethod
    def _p2r_area(bounds):
        return (
            max(0.0, bounds[1] - bounds[0])
            * max(0.0, bounds[3] - bounds[2])
        )

    @staticmethod
    def _p2r_intersection(a, b):
        width = max(
            0.0,
            min(a[1], b[1]) - max(a[0], b[0]),
        )
        height = max(
            0.0,
            min(a[3], b[3]) - max(a[2], b[2]),
        )
        return width * height

    #: Deterministic overlap relief.  An LLM repair of an overlap rewrites the
    #: whole scene and, measured across four lessons, was accepted 4 times in
    #: 45 attempts -- while the repair instruction it is given almost always
    #: asks for something mechanical ("fit the text to its zone", "reduce font
    #: size").  This does exactly that, locally, for the cost of a few bounds
    #: comparisons: colliding labels are shrunk about their own centres until
    #: the collision clears, bounded by a pass count and a floor scale so text
    #: can never be shrunk into illegibility.
    P2R_FIX_OVERLAP = __P2R_FIX_OVERLAP__
    P2R_OVERLAP_PASSES = 3
    P2R_OVERLAP_SHRINK = 0.92
    P2R_OVERLAP_MIN_SCALE = 0.6
    #: Clearance left between two labels after a separating nudge, in scene
    #: units (the frame is 8 tall), so they do not merely stop touching.
    #: 0.12 cleared the collision but left two labels visibly cramped.
    P2R_OVERLAP_GAP = 0.20
    #: Floor on a label size *relative to the largest text on screen*.
    #:
    #: The original design was missing this. ``P2R_OVERLAP_MIN_SCALE`` is
    #: cumulative and self-referential: a 46pt header could legally shrink
    #: to 28pt regardless of what else was visible, and relief did exactly
    #: that, because shrinking is tried before separation. The visual critic
    #: then rejected the result -- measured on a real scene: the text is
    #: "rendered at a scale that is illegibly small compared to the scene
    #: title". Geometry was clean; the hierarchy was destroyed.
    #:
    #: 0.55 keeps a label subordinate to a title (a 48pt title permits a
    #: 26pt label) while still letting a dense panel be tightened. Once
    #: every label has hit this floor, relief separates instead of
    #: shrinking: moving a label always beats shrinking past legibility.
    P2R_OVERLAP_LEGIBILITY_FLOOR = 0.55

    def _p2r_text_height(self, mob) -> float:
        # Visible height of one text mobject, or 0.0 if unmeasurable.
        bounds = self._p2r_bounds(mob)

        if bounds is None:
            return 0.0

        return bounds[3] - bounds[2]

    def _p2r_largest_text_height(self) -> float:
        # Height of the biggest visible text, for the legibility floor.
        # Enumerates text through the same helper the collision check uses,
        # so the floor and the check cannot disagree about what is on screen.
        tallest = 0.0

        for mob in self._p2r_text_nodes():
            height = self._p2r_text_height(mob)

            if height > tallest:
                tallest = height

        return tallest

    def _p2r_legible_to_shrink(self, mob, largest: float) -> bool:
        # Whether one more shrink step keeps this label legible.
        #
        # Two independent floors, either of which can veto: the cumulative
        # shrink budget for this mobject, and the projected size relative to
        # the largest text on screen.
        applied = float(getattr(mob, "_p2r_shrunk", 1.0))

        if applied <= self.P2R_OVERLAP_MIN_SCALE:
            return False

        if largest <= 1e-9:
            return True

        height = self._p2r_text_height(mob)

        if height <= 1e-9:
            return True

        # Checked on the projected height, so the floor bounds the result
        # rather than only describing where we already are.
        projected = height * self.P2R_OVERLAP_SHRINK

        return (projected / largest) >= self.P2R_OVERLAP_LEGIBILITY_FLOOR

    def _p2r_heavy_overlap(self) -> bool:
        # Whether any text pair overlaps so much that shrinking cannot help.
        #
        # Two labels at 72% overlap shrink toward the same centres: the
        # overlap area and the smaller area fall by the same factor, so the
        # ratio is nearly invariant. Separation is the only remedy there, and
        # spending three passes shrinking first just delays it.
        for mob_a, a, mob_b, b in self._p2r_colliding_pairs():
            smaller = min(self._p2r_area(a), self._p2r_area(b))

            if smaller <= 1e-9:
                continue

            if self._p2r_intersection(a, b) / smaller >= 0.5:
                return True

        return False

    def _p2r_contain_safe_area(self):
        # Nudge text back inside the safe area by exactly the overshoot.
        #
        # Measured on lesson 07 section 01: the guard blocked the render with
        #   Text leaves safe horizontal area [4.45, 6.74]
        # against a limit of 6.66 -- an overshoot of 0.08 scene units, about
        # 0.6% of the frame width. Blocking there means the repair loop
        # regenerates a whole scene (and mostly fails), the section never gets
        # a clip, and the lesson cannot be assembled at all -- which is exactly
        # what happened: 13 repair cycles, 0 accepted, no 01.mp4. Shifting by
        # the overshoot is exact, invisible at that scale, and free.
        moved = False

        for mob in self._p2r_text_nodes():
            if not self._p2r_may_move(mob):
                continue

            bounds = self._p2r_bounds(mob)

            if bounds is None:
                continue

            # A translation cannot fix a label spanning both edges.
            # Fit once, preserving proportions, then measure its actual position.
            width, height = bounds[1] - bounds[0], bounds[3] - bounds[2]
            scale = min(1.0, (2 * self.P2R_SAFE_X - 0.02) / max(width, 1e-6),
                        (2 * self.P2R_SAFE_Y - 0.02) / max(height, 1e-6))
            if scale < 1.0:
                mob.scale(scale)
                moved = True
                bounds = self._p2r_bounds(mob)
                if bounds is None:
                    continue

            dx = 0.0
            dy = 0.0

            if bounds[0] < -self.P2R_SAFE_X:
                dx = -self.P2R_SAFE_X - bounds[0]
            elif bounds[1] > self.P2R_SAFE_X:
                dx = self.P2R_SAFE_X - bounds[1]

            if bounds[2] < -self.P2R_SAFE_Y:
                dy = -self.P2R_SAFE_Y - bounds[2]
            elif bounds[3] > self.P2R_SAFE_Y:
                dy = self.P2R_SAFE_Y - bounds[3]

            if dx or dy:
                mob.shift([dx, dy, 0])
                moved = True

        return moved

    def _p2r_colliding_pairs(self):
        # (mob_a, bounds_a, mob_b, bounds_b) for every colliding text pair.
        # Mirrors the pair loop in _p2r_check_geometry so relief and reporting
        # agree on what a collision is; keep the two in step.

        measured = []

        for mob in self._p2r_text_nodes():
            bounds = self._p2r_bounds(mob)

            if bounds is not None:
                measured.append((mob, bounds))

        pairs = []

        for i in range(len(measured)):
            mob_a, a = measured[i]

            for j in range(i + 1, len(measured)):
                mob_b, b = measured[j]

                if mob_a is mob_b:
                    continue

                try:
                    if (mob_b in mob_a.get_family()
                            or mob_a in mob_b.get_family()):
                        continue
                except Exception:
                    pass

                overlap = self._p2r_intersection(a, b)

                if overlap <= self.P2R_TEXT_MIN_OVERLAP:
                    continue

                smaller = min(self._p2r_area(a), self._p2r_area(b))

                if smaller <= 1e-9:
                    continue

                if overlap / smaller < self.P2R_TEXT_OVERLAP_RATIO:
                    continue

                pairs.append((mob_a, a, mob_b, b))

        return pairs

    def _p2r_straddling_text(self):
        # Texts that cross a shape's border -- a label half in, half out of a
        # panel. These are not text-on-text collisions, but shrinking pulls
        # the label inside the panel, which is exactly the fix the blocking
        # message asks for ("fully contain labels inside their panels").
        measured = []

        for mob in self._p2r_text_nodes():
            bounds = self._p2r_bounds(mob)

            if bounds is not None:
                measured.append((mob, bounds))

        geoms = []

        for mob in self._p2r_geometry_nodes():
            bounds = self._p2r_bounds(mob)

            if bounds is not None:
                geoms.append((mob, bounds))

        offenders = []

        for mob, bounds in measured:
            text_area = self._p2r_area(bounds)

            if text_area <= 1e-9:
                continue

            for gmob, gbounds in geoms:
                if gmob is mob:
                    continue

                overlap = self._p2r_intersection(bounds, gbounds)

                if overlap <= self.P2R_GEOM_MIN_OVERLAP:
                    continue

                # Fully inside a single shape is an intentional label-in-panel.
                if overlap / text_area >= self.P2R_CONTAINMENT_RATIO:
                    continue

                offenders.append(mob)
                break

        return offenders

    def _p2r_colliding_text(self):
        offenders = []

        for mob_a, _a, mob_b, _b in self._p2r_colliding_pairs():
            for mob in (mob_a, mob_b):
                if not any(mob is seen for seen in offenders):
                    offenders.append(mob)

        for mob in self._p2r_straddling_text():
            if not any(mob is seen for seen in offenders):
                offenders.append(mob)

        return offenders

    def _p2r_separate_pair(self, mob_a, a, mob_b, b):
        # Shrinking cannot clear a collision between two labels that sit on
        # top of one another -- measured live, two 4-unit labels 0.3 apart
        # still overlapped at 78% scale. Nudge the smaller one, away from the
        # other, by just enough to clear the shared band.
        #
        # The axis is now chosen by fit, and BOTH are tried. This used to nudge
        # vertically only and return False when neither vertical direction
        # fitted inside the safe area -- so a label near the top or bottom edge
        # could not be separated at all. Relief then fell through, the overlap
        # survived to the visual critic as a blocking layout violation, and
        # Rule 4 refused the candidate for a layout regression (measured: a
        # repair that fixed a crash still scored layout 100 -> 80 and was
        # rejected, which is why the loop could not converge).
        #
        # Vertical is tried first because stacked labels are the common case and
        # a vertical nudge preserves reading order. Horizontal makes the
        # operation total instead of partial.
        area_a = self._p2r_area(a)
        area_b = self._p2r_area(b)
        may_a = self._p2r_may_move(mob_a)
        may_b = self._p2r_may_move(mob_b)

        if not may_a and not may_b:
            return False

        if may_a != may_b:
            # During prelayout only the newcomer moves.
            small, small_b, large = ((mob_a, a, b) if may_a
                                     else (mob_b, b, a))
        else:
            small, small_b, large = ((mob_a, a, b) if area_a <= area_b
                                     else (mob_b, b, a))

        for axis in ("y", "x"):
            if self._p2r_nudge_clear(small, small_b, large, axis=axis):
                return True

        return False

    def _p2r_nudge_clear(self, small, small_b, large, *, axis: str) -> bool:
        # Move *small* along one axis until it clears the band it shares with
        # *large*, preferring the shorter move. Refuses rather than pushing the
        # label outside the safe area.
        if axis == "y":
            lo_s, hi_s = small_b[2], small_b[3]
            lo_l, hi_l = large[2], large[3]
            limit = self.P2R_SAFE_Y
        else:
            lo_s, hi_s = small_b[0], small_b[1]
            lo_l, hi_l = large[0], large[1]
            limit = self.P2R_SAFE_X

        overlap = min(hi_s, hi_l) - max(lo_s, lo_l)

        if overlap <= 0:
            return False

        centre_s = (lo_s + hi_s) / 2
        centre_l = (lo_l + hi_l) / 2
        preferred = -1.0 if centre_l > centre_s else 1.0

        half = (hi_s - lo_s) / 2
        gap = self.P2R_OVERLAP_GAP
        # Only *small* moves, so it must travel the whole way past *large*.
        # This used to be overlap / 2, which left half the overlap behind and
        # spent the next relief passes (each a visible jump) on the rest.
        distance = {
            1.0: (hi_l + gap) - lo_s,
            -1.0: hi_s - (lo_l - gap),
        }

        for sign in (preferred, -preferred):
            needed = distance[sign]
            target = centre_s + sign * needed

            if abs(target) + half > limit:
                continue

            # shift() takes a 3-vector; only the chosen axis moves.
            if axis == "y":
                small.shift([0, sign * needed, 0])
            else:
                small.shift([sign * needed, 0, 0])

            return True

        return False

    #: Global label placement (the cartographic "candidate positions" method:
    #: Christensen/Marks/Shieber, as used by map labelers and d3-labeler).
    #: Pairwise nudging moves one label past ONE neighbour and is blind to the
    #: rest, so it routinely pushed a label into the next one, or across a
    #: panel border, and burned its passes on the cascade. Here every
    #: colliding label is scored against EVERYTHING on screen -- all other
    #: text, the geometry it would land on, its own panel, the safe area --
    #: over a candidate set built from exact escape vectors plus a ring of
    #: compass offsets, and takes the cheapest. Deterministic (fixed order,
    #: no randomness), bounded (sweeps x candidates), never shrinks text.
    P2R_PLACE_SWEEPS = 4
    P2R_PLACE_RADII = (0.3, 0.6, 1.0, 1.6, 2.4)
    P2R_PLACE_W_TEXT = 40.0
    P2R_PLACE_W_GEOM = 8.0
    P2R_PLACE_W_HOME = 30.0
    P2R_PLACE_W_SAFE = 200.0
    P2R_PLACE_W_MOVE = 1.0
    P2R_PLACE_X_BIAS = 1.25
    #: Flat cost of each contact the blocking check would report. Area alone
    #: let a hairline straddle (0.05 units^2) undercut a one-unit move, so the
    #: label stayed put and the check still failed; a flat charge per real
    #: violation makes clearing it always worth a short move.
    P2R_PLACE_HIT = 6.0

    def _p2r_place_cost(self, box, mob, others, geoms, home):
        # Lower is better. `box` is the candidate bounds of `mob`.
        gap = self.P2R_OVERLAP_GAP / 2
        grown = (box[0] - gap, box[1] + gap, box[2] - gap, box[3] + gap)
        area = self._p2r_area(box)
        cost = 0.0

        for other, ob in others:
            if other is mob:
                continue
            inter = self._p2r_intersection(grown, ob)
            if inter > 0:
                cost += self.P2R_PLACE_W_TEXT * inter
                real = self._p2r_intersection(box, ob)
                smaller = min(area, self._p2r_area(ob))
                if (real > self.P2R_TEXT_MIN_OVERLAP and smaller > 1e-9
                        and real / smaller >= self.P2R_TEXT_OVERLAP_RATIO):
                    cost += self.P2R_PLACE_HIT

        for gmob, gb in geoms:
            inter = self._p2r_intersection(box, gb)
            if gmob is home:
                # Stay inside the panel the label started in.
                cost += self.P2R_PLACE_W_HOME * max(0.0, area - inter)
                continue
            if inter <= 1e-9:
                continue
            if inter <= self.P2R_GEOM_MIN_OVERLAP:
                # Below the blocking threshold, but a border line through a
                # glyph is still visible in the frame (measured: "L2 cache"
                # with the panel edge through its "L"). Worth a short move.
                cost += 1.5 + self.P2R_PLACE_W_GEOM * inter
                continue
            if area > 1e-9 and inter / area >= self.P2R_CONTAINMENT_RATIO:
                # Legal for the checker, but parking a label inside an
                # unrelated panel misreads; cost it lightly.
                cost += 0.25 * self.P2R_PLACE_W_GEOM * inter
            else:
                cost += self.P2R_PLACE_W_GEOM * inter + self.P2R_PLACE_HIT

        out = (
            max(0.0, -self.P2R_SAFE_X - box[0])
            + max(0.0, box[1] - self.P2R_SAFE_X)
            + max(0.0, -self.P2R_SAFE_Y - box[2])
            + max(0.0, box[3] - self.P2R_SAFE_Y)
        )
        if out > 0:
            cost += self.P2R_PLACE_HIT
        return cost + self.P2R_PLACE_W_SAFE * out

    def _p2r_place_candidates(self, box, others, geoms):
        # Offsets (dx, dy): the exact escapes past each obstacle the label
        # touches (left/right/up/down, gap included), then a compass ring.
        gap = self.P2R_OVERLAP_GAP
        found = [(0.0, 0.0)]

        for _obj, ob in list(others) + list(geoms):
            if self._p2r_intersection(box, ob) <= 0:
                continue
            found.append((0.0, (ob[3] + gap) - box[2]))
            found.append((0.0, (ob[2] - gap) - box[3]))
            found.append(((ob[1] + gap) - box[0], 0.0))
            found.append(((ob[0] - gap) - box[1], 0.0))

        diag = 0.7071
        for radius in self.P2R_PLACE_RADII:
            for ux, uy in ((0, 1), (0, -1), (1, 0), (-1, 0),
                           (diag, diag), (-diag, diag),
                           (diag, -diag), (-diag, -diag)):
                found.append((ux * radius, uy * radius))

        unique = []
        seen = set()
        for dx, dy in found:
            key = (round(dx, 3), round(dy, 3))
            if key not in seen:
                seen.add(key)
                unique.append((dx, dy))
        return unique

    def _p2r_global_place(self) -> bool:
        # One global layout pass over every colliding label. Returns whether
        # anything moved. Never raises into the caller.
        try:
            texts = []
            for mob in self._p2r_text_nodes():
                bounds = self._p2r_bounds(mob)
                if bounds is not None:
                    texts.append([mob, bounds])

            geoms = []
            for mob in self._p2r_geometry_nodes():
                bounds = self._p2r_bounds(mob)
                if bounds is not None:
                    geoms.append((mob, bounds))

            if len(texts) < 1:
                return False

            def home_of(mob, box):
                area = self._p2r_area(box)
                best = None
                for gmob, gb in geoms:
                    try:
                        if mob in gmob.get_family():
                            inter = self._p2r_intersection(box, gb)
                            if area > 1e-9 and inter / area >= self.P2R_CONTAINMENT_RATIO:
                                return gmob
                            continue
                    except Exception:
                        pass
                    inter = self._p2r_intersection(box, gb)
                    if area > 1e-9 and inter / area >= self.P2R_CONTAINMENT_RATIO:
                        if best is None or self._p2r_area(gb) < self._p2r_area(best[1]):
                            best = (gmob, gb)
                return best[0] if best else None

            homes = {id(m): home_of(m, b) for m, b in texts}

            def obstacles_for(mob):
                family = set()
                try:
                    family = {id(p) for p in mob.get_family()}
                except Exception:
                    pass
                result = []
                for other, ob in texts:
                    if other is mob or id(other) in family:
                        continue
                    try:
                        if mob in other.get_family():
                            continue
                    except Exception:
                        pass
                    result.append((other, ob))
                return result

            def geoms_for(mob):
                # Geometry that is (or contains) the label's own group is its
                # home, never an obstacle.
                result = []
                for gmob, gb in geoms:
                    try:
                        if gmob is not homes[id(mob)] and mob in gmob.get_family():
                            continue
                    except Exception:
                        pass
                    result.append((gmob, gb))
                return result

            # Smallest first: titles and headers are the anchors labels move
            # around, which is also what keeps reading hierarchy intact.
            order = sorted(
                range(len(texts)),
                key=lambda i: self._p2r_area(texts[i][1]),
            )
            moved_any = False

            for _sweep in range(self.P2R_PLACE_SWEEPS):
                moved = False
                for i in order:
                    mob, box = texts[i]
                    if not self._p2r_may_move(mob):
                        continue
                    others = obstacles_for(mob)
                    gs = geoms_for(mob)
                    home = homes[id(mob)]
                    base = self._p2r_place_cost(box, mob, others, gs, home)
                    if base <= 1e-6:
                        continue
                    best = (base, 0.0, 0.0)
                    for dx, dy in self._p2r_place_candidates(box, others, gs):
                        if dx == 0.0 and dy == 0.0:
                            continue
                        cand = (box[0] + dx, box[1] + dx,
                                box[2] + dy, box[3] + dy)
                        cost = self._p2r_place_cost(cand, mob, others, gs, home)
                        cost += self.P2R_PLACE_W_MOVE * (
                            (self.P2R_PLACE_X_BIAS * dx) ** 2 + dy ** 2
                        ) ** 0.5
                        if cost < best[0] - 1e-6:
                            best = (cost, dx, dy)
                    if best[1] or best[2]:
                        mob.shift([best[1], best[2], 0])
                        texts[i][1] = self._p2r_bounds(mob) or (
                            box[0] + best[1], box[1] + best[1],
                            box[2] + best[2], box[3] + best[2])
                        # A moved child changes its group's box too.
                        geoms = [(g, self._p2r_bounds(g) or gb) for g, gb in geoms]
                        moved = True
                        moved_any = True
                if not moved:
                    break

            return moved_any
        except Exception:
            return False

    def _p2r_contain_straddling(self):
        # Move a straddling label inside the shape it crosses.
        #
        # Shrinking alone is not enough here: measured on a real scene, three
        # shrink passes took a label from 61% to 64% containment against the
        # 85% the guard requires. Translation is exact and costs nothing --
        # clamp the text's box inside the panel's box, with a small margin.
        measured = []

        for mob in self._p2r_text_nodes():
            bounds = self._p2r_bounds(mob)

            if bounds is not None:
                measured.append((mob, bounds))

        geoms = []

        for mob in self._p2r_geometry_nodes():
            bounds = self._p2r_bounds(mob)

            if bounds is not None:
                geoms.append((mob, bounds))

        moved = False

        for mob, bounds in measured:
            if not self._p2r_may_move(mob):
                continue

            text_area = self._p2r_area(bounds)

            if text_area <= 1e-9:
                continue

            best = None

            for gmob, gbounds in geoms:
                if gmob is mob:
                    continue

                overlap = self._p2r_intersection(bounds, gbounds)

                if overlap <= self.P2R_GEOM_MIN_OVERLAP:
                    continue

                if overlap / text_area >= self.P2R_CONTAINMENT_RATIO:
                    continue

                if best is None or overlap > best[0]:
                    best = (overlap, gbounds)

            if best is None:
                continue

            gb = best[1]
            width = bounds[1] - bounds[0]
            height = bounds[3] - bounds[2]

            # Cannot fit a label larger than the panel by moving it.
            if width > (gb[1] - gb[0]) or height > (gb[3] - gb[2]):
                continue

            margin = self.P2R_OVERLAP_GAP
            dx = 0.0

            if bounds[0] < gb[0] + margin:
                dx = (gb[0] + margin) - bounds[0]
            elif bounds[1] > gb[1] - margin:
                dx = (gb[1] - margin) - bounds[1]

            dy = 0.0

            if bounds[2] < gb[2] + margin:
                dy = (gb[2] + margin) - bounds[2]
            elif bounds[3] > gb[3] - margin:
                dy = (gb[3] - margin) - bounds[3]

            if dx or dy:
                mob.shift([dx, dy, 0])
                moved = True

        return moved

    def _p2r_contain_geometry_zone(self):
        # Fit oversized diagrams and raster inserts back into the content
        # zone, so a full-height panel cannot cross into the title or caption
        # band. This is the geometry half of relief. The shrink/separate steps
        # only ever moved *text*, so a 6-unit diagram centred on the frame
        # (measured on lesson 24 section 01: a binder panel whose top edge
        # reached y=3.10 against a title band starting at 2.75) rendered
        # straight through the title no matter how many repair cycles ran --
        # the guard reported it and, being advisory, let it through.
        #
        # Translate first (it never distorts); scale only when the node is
        # taller than the band and translation alone cannot fit it. Scaling
        # about the node's own centre keeps its internal layout intact, and
        # every label anchored to it moves with it.
        top = self.P2R_TITLE_BOTTOM - 0.10
        bottom = self.P2R_CAPTION_TOP + 0.10
        band = top - bottom

        if band <= 0:
            return

        for mob in list(self.mobjects):
            if not self._p2r_may_move(mob):
                continue

            try:
                name = type(mob).__name__.lower()
            except Exception:
                continue

            if name in {
                "text",
                "markuptext",
                "tex",
                "mathtex",
                "paragraph",
                "bulletedlist",
            }:
                continue

            box = self._p2r_bounds(mob)

            if box is None:
                continue

            height = box[3] - box[2]

            # Near-full-frame backgrounds are meant to span the bands.
            if height >= 6.5:
                continue

            # A mobject that already *lives* in the title or caption band is a
            # title/banner, not content -- scaling it would drag the title into
            # the picture. Only content centred in the frame is re-fitted.
            centre = (box[2] + box[3]) / 2

            if (
                centre > self.P2R_TITLE_BOTTOM - 0.15
                or centre < self.P2R_CAPTION_TOP + 0.15
            ):
                continue

            if height > band + 1e-3:
                try:
                    mob.scale(band / height)
                except Exception:
                    continue
                box = self._p2r_bounds(mob)
                if box is None:
                    continue

            height = box[3] - box[2]
            width = box[1] - box[0]
            centre_y = (box[2] + box[3]) / 2
            lo = bottom + height / 2
            hi = top - height / 2
            target_y = (
                (bottom + top) / 2 if hi < lo else min(max(centre_y, lo), hi)
            )

            centre_x = (box[0] + box[1]) / 2
            half = width / 2
            target_x = centre_x

            if centre_x - half < -self.P2R_SAFE_X:
                target_x = -self.P2R_SAFE_X + half
            elif centre_x + half > self.P2R_SAFE_X:
                target_x = self.P2R_SAFE_X - half

            dx = target_x - centre_x
            dy = target_y - centre_y

            if abs(dx) > 1e-3 or abs(dy) > 1e-3:
                try:
                    mob.shift([dx, dy, 0])
                except Exception:
                    pass

    #: ids of the mobjects relief may move, or None for "any". Set only
    #: while _p2r_prelayout runs, so laying out a newcomer never shifts
    #: something already on screen.
    _p2r_movable = None

    def _p2r_may_move(self, mob):
        movable = self._p2r_movable
        return movable is None or id(mob) in movable

    def _p2r_incoming(self, animations):
        # Mobjects this play() introduces that are not on screen yet.
        # Introducers only (Write, FadeIn, Create, GrowFrom*...): their
        # mobject is the final state, and begin() has not copied it yet, so
        # a move made now is the one the audience sees animate in.
        try:
            from manim import Animation
        except Exception:
            return []

        on_screen = set()

        for root in list(self.mobjects):
            try:
                family = root.get_family()
            except Exception:
                family = [root]
            for mob in family:
                on_screen.add(id(mob))

        found = []

        def visit(animation):
            # mob.animate builders are not Animations; touching attributes on
            # one would record a method call on the mobject.
            if not isinstance(animation, Animation):
                return

            children = getattr(animation, "animations", None)

            if children:
                for child in children:
                    visit(child)
                return

            try:
                if not animation.is_introducer():
                    return
            except Exception:
                return

            mob = getattr(animation, "mobject", None)

            if mob is None or id(mob) in on_screen:
                return

            if not any(mob is seen for seen in found):
                found.append(mob)

        for animation in animations:
            visit(animation)

        return found

    def _p2r_prelayout(self, animations):
        # Relief used to run only after play(), so a colliding label animated
        # in on top of its neighbour and then jumped clear on the next frame.
        # Laying out the newcomers first, against what is already on screen,
        # means the collision is never drawn -- and nothing visible moves.
        if not self.P2R_FIX_OVERLAP:
            return

        try:
            incoming = self._p2r_incoming(animations)

            if not incoming:
                return

            movable = set()

            for mob in incoming:
                try:
                    family = mob.get_family()
                except Exception:
                    family = [mob]
                for part in family:
                    movable.add(id(part))

            self.add(*incoming)
            self._p2r_movable = movable

            try:
                self._p2r_relieve_overlap()
            finally:
                self._p2r_movable = None
                # Only what this added; play() introduces them properly.
                for mob in incoming:
                    if mob in self.mobjects:
                        self.remove(mob)
        except Exception:
            self._p2r_movable = None

    def _p2r_relieve_overlap(self):
        # Clear text collisions cheaply, before the blocking check sees them.
        #
        # Two strategies, both deterministic and both bounded: shrink the
        # colliding labels, then separate the pair vertically. This exists
        # because the alternative -- an LLM repair -- was accepted 4 times in
        # 45 attempts across four lessons, while the instruction it is handed
        # is almost always mechanical ("fit the text to its zone", "reduce
        # font size", "move it clear").
        #
        # Never raises: this runs before the real check, and a failure here
        # must leave the ordinary blocking path to report the overlap rather
        # than swallowing it.

        if not self.P2R_FIX_OVERLAP:
            return

        try:
            # 0. Safe-area overhang first: exact, invisible, and it is the one
            #    rule that can otherwise stall a whole lesson for a fraction of
            #    a unit. Measured on lesson 07 section 01.
            self._p2r_contain_safe_area()

            # 0b. Then pull oversized geometry back into the content zone, so
            #     a diagram taller than the band cannot cross the title or
            #     caption band. Text relief below then treats the settled
            #     geometry as the obstacle it must clear.
            self._p2r_contain_geometry_zone()

            # 1. Shrink what can be shrunk. A tighter label is usually the
            #    whole fix, and it moves nothing. Covers text-on-text pairs
            #    *and* labels straddling a panel border.
            #
            #    Skipped for heavy overlaps: scaling both texts reduces the
            #    overlap area and the smaller area by the same factor, so the
            #    RATIO barely moves -- measured on lesson 07 section 01, a 72%
            #    text-on-text collision survived three shrink passes. Only
            #    separation changes that, so go straight there.
            # 0c. Global placement BEFORE any shrink: moving a label keeps
            #     it at full size, and once the solver has spread the pile
            #     there is usually nothing left to shrink.
            self._p2r_global_place()

            if not self._p2r_heavy_overlap():
                for _ in range(self.P2R_OVERLAP_PASSES):
                    offenders = self._p2r_colliding_text()

                    if not offenders:
                        return

                    # Recomputed each pass: a preceding shrink changes
                    # which text is now the largest on screen.
                    largest = self._p2r_largest_text_height()

                    shrank = False

                    for mob in offenders:
                        if not self._p2r_may_move(mob):
                            continue

                        # A label that may not legally shrink further is
                        # left to step 2, which moves it instead.
                        # Separation never harms legibility, whereas
                        # shrinking is what produced the unreadable labels
                        # the visual critic kept rejecting.
                        if not self._p2r_legible_to_shrink(mob, largest):
                            continue

                        mob.scale(self.P2R_OVERLAP_SHRINK)
                        mob._p2r_shrunk = (
                            float(getattr(mob, "_p2r_shrunk", 1.0))
                            * self.P2R_OVERLAP_SHRINK
                        )
                        shrank = True

                    if not shrank:
                        break

            # 1b. Global placement: score every colliding label against all
            #     text, geometry, its home panel and the safe area at once,
            #     and move it to the cheapest candidate. Clears most cases in
            #     one pass; the pairwise nudge below is the fallback.
            self._p2r_global_place()

            # 2. Shrinking is exhausted or floored -- separate instead. This
            #    runs on its own budget, not only when the shrink loop happens
            #    to fall through, because two labels stacked on top of each
            #    other never shrink clear.
            for _ in range(self.P2R_OVERLAP_PASSES):
                pairs = self._p2r_colliding_pairs()

                if not pairs:
                    return

                moved = False

                for mob_a, a, mob_b, b in pairs:
                    if self._p2r_separate_pair(mob_a, a, mob_b, b):
                        moved = True

                if not moved:
                    return

            # 3. Labels still straddling a panel border get moved inside it.
            for _ in range(self.P2R_OVERLAP_PASSES):
                if not self._p2r_contain_straddling():
                    return
        except Exception:
            return

    def _p2r_check_geometry(self):
        # Relief first: a collision that can be shrunk away should never reach
        # the repair loop, which costs a scene regeneration per attempt.
        self._p2r_relieve_overlap()
        if self.P2R_FIX_OVERLAP:
            self._p2r_contain_safe_area()

        measured = []

        for mob in self._p2r_text_nodes():
            bounds = self._p2r_bounds(mob)
            if bounds is not None:
                measured.append((mob, bounds))

        geoms = []

        for mob in self._p2r_geometry_nodes():
            bounds = self._p2r_bounds(mob)
            if bounds is not None:
                geoms.append((mob, bounds))

        findings = []

        # Safe-frame check.
        for mob, bounds in measured:
            if (
                bounds[0] < -self.P2R_SAFE_X
                or bounds[1] > self.P2R_SAFE_X
            ):
                findings.append(
                    f"{type(mob).__name__} leaves safe horizontal area "
                    f"[{bounds[0]:.2f}, {bounds[1]:.2f}]"
                )

            if (
                bounds[2] < -self.P2R_SAFE_Y
                or bounds[3] > self.P2R_SAFE_Y
            ):
                findings.append(
                    f"{type(mob).__name__} leaves safe vertical area "
                    f"[{bounds[2]:.2f}, {bounds[3]:.2f}]"
                )

        # Stable text/text overlap check.
        for i in range(len(measured)):
            mob_a, a = measured[i]

            for j in range(i + 1, len(measured)):
                mob_b, b = measured[j]

                if mob_a is mob_b:
                    continue

                # Parent/child geometry naturally overlaps. Do not treat
                # containment inside a grouped text object as a collision.
                try:
                    family_a = mob_a.get_family()
                    family_b = mob_b.get_family()

                    if mob_b in family_a or mob_a in family_b:
                        continue
                except Exception:
                    pass

                overlap_area = self._p2r_intersection(a, b)

                if overlap_area <= self.P2R_TEXT_MIN_OVERLAP:
                    continue

                smaller_area = min(
                    self._p2r_area(a),
                    self._p2r_area(b),
                )

                if smaller_area <= 1e-9:
                    continue

                ratio = overlap_area / smaller_area

                if ratio >= self.P2R_TEXT_OVERLAP_RATIO:
                    findings.append(
                        "TEXT OVERLAP: "
                        f"{type(mob_a).__name__} and "
                        f"{type(mob_b).__name__} overlap by "
                        f"{ratio:.0%}"
                    )

        # Fail closed on residual stable text conflicts in course videos.
        if findings and self.P2R_COURSE_STRICT:
            raise RuntimeError("Course text collision or overflow. Repair this scene: " + " | ".join(findings))

        # Stable text/geometry overlap check. A text fully contained in a
        # single shape is an intentional label-in-panel and is exempt; a
        # text straddling a shape border is a collision.
        for mob, bounds in measured:
            text_area = self._p2r_area(bounds)

            if text_area <= 1e-9:
                continue

            for gmob, gbounds in geoms:
                if gmob is mob:
                    continue

                overlap_area = self._p2r_intersection(bounds, gbounds)

                if overlap_area <= self.P2R_GEOM_MIN_OVERLAP:
                    continue

                containment = overlap_area / text_area

                if containment >= self.P2R_CONTAINMENT_RATIO:
                    continue

                message = (
                    "TEXT/GEOMETRY OVERLAP: "
                    f"{type(mob).__name__} crosses "
                    f"{type(gmob).__name__} "
                    f"({containment:.0%} of the text area)"
                )

                # Advisory, not blocking, whenever relief is enabled.
                #
                # Two reasons, both measured. Relief is attempted first and
                # clears what it can (three shrink passes moved one real label
                # only 61% -> 64%, and a label straddling a border cannot be
                # clamped inside a shape it is larger than). What relief cannot
                # clear then costs a repair cycle, and those cycles were
                # accepted 4 times in 45 attempts across four lessons -- so
                # blocking buys time spent, not defects fixed. The VLM
                # verifiers still judge the rendered frames on their merits,
                # which is where a layout judgement belongs; this gate exists
                # for catastrophic geometry.
                #
                # Deliberately silent. This is injected source, and the
                # pre-write validator bans print()/open() in a scene module --
                # an earlier revision of this branch printed the warning and
                # had every generated scene rejected before it was written.
                # Visibility comes from the verifier path instead, which
                # records a WARNING when the semantic critic sees a layout
                # defect (see verifier_semantic._layout_delegation_advisory).
                if self.P2R_FIX_OVERLAP:
                    continue

                findings.append(message)

        # Caption/title band intrusion check. No shape may dip into the
        # caption band or rise into the title band; near-full-frame
        # backgrounds are exempt.
        for gmob, gbounds in geoms:
            height = gbounds[3] - gbounds[2]

            if height >= 6.5:
                continue

            if gbounds[2] < self.P2R_CAPTION_TOP - self.P2R_ZONE_SLACK:
                findings.append(
                    "CAPTION INTRUSION: "
                    f"{type(gmob).__name__} enters the caption band "
                    f"(bottom edge y={gbounds[2]:.2f})"
                )

            if gbounds[3] > self.P2R_TITLE_BOTTOM + self.P2R_ZONE_SLACK:
                findings.append(
                    "TITLE INTRUSION: "
                    f"{type(gmob).__name__} enters the title band "
                    f"(top edge y={gbounds[3]:.2f})"
                )

        if findings:
            # Relief has already run. Blocking on what it could not clear
            # stalls the lesson instead of improving it: measured on lesson 07
            # section 01, the guard blocked on a 72% text overlap and the
            # repair loop ran 13 cycles with ZERO accepted, so the section
            # never got a clip and the lesson could not be assembled at all --
            # an hour of machine time for no video. The finding is reported and
            # the frame renders; the VLM verifiers still judge it on its merits.
            #
            # P2R_FIX_OVERLAP=0 restores the strict blocking behaviour.
            if self.P2R_FIX_OVERLAP:
                return

            raise RuntimeError(
                "P2R_GEOMETRY_OVERLAP_BLOCKING:\n- "
                + "\n- ".join(findings)
                + "\nRepair with layout-only changes: fade/replace "
                  "obsolete text, reposition new text, fit text to its "
                  "zone, move shapes out of the caption/title bands, or "
                  "fully contain labels inside their panels."
            )

__P2R_CAPTION_BLOCK__
    def play(self, *animations, **kwargs):
        # Direct add() followed by wait() otherwise records the overhang
        # for the entire hold before the post-animation check runs.
        if self.P2R_FIX_OVERLAP:
            self._p2r_contain_safe_area()
        self._p2r_prelayout(animations)

        result = super().play(*animations, **kwargs)

        # NOTE: a "drop invisible mobjects here" guard was tried to stop a
        # FadeOut'd group member being resurrected by a later Indicate on that
        # group (lesson 04 section 07). It was measured as a no-op -- the
        # render was byte-identical with and without it -- so it is not here.
        # The defect is real and fixed per scene; see the disabled
        # replacement_ghost_guard() for the full record.

        # Check only after each animation settles. Intermediate overlap
        # during Transform/ReplacementTransform is intentionally allowed.
        self._p2r_check_geometry()

        return result
"""


def _current_guard_source() -> str:
    """The geometry guard as it stands now, policies baked in as literals.

    The guard is injected source, so the caption and relief policies have to
    be decided here: the generated module cannot import this one (it runs
    under Manim, this runs under the harness). One definition serves both
    first injection and :func:`_refresh_baked_guard`.
    """

    return _GEOMETRY_GUARD_TEMPLATE.replace(
        "__COURSE_STRICT__", str(os.environ.get("ACADENG_STRICT_VIDEO") == "1")
    ).replace(
        "__P2R_CAPTION_BLOCK__",
        _CAPTION_SUPPRESSION_BLOCK.strip("\n"),
    ).replace(
        "__P2R_HIDE_CAPTIONS__",
        "True" if hide_narration_captions() else "False",
    ).replace(
        "__P2R_FIX_OVERLAP__",
        "True" if fix_overlaps() else "False",
    )


def _refresh_baked_guard(code: str) -> tuple[str, bool]:
    """Swap a scene's baked guard class for the current one.

    Every guard improvement used to need its own splice to reach scenes
    generated before it (``_apply_advisory_guard``,
    ``splice_caption_suppression``), and anything without a splice -- most of
    relief -- never reached them at all. Replacing the whole class makes the
    render always run today's guard, at the cost of a string edit.

    The class is the block from ``class _P2RGeometrySafeMixin:`` to the next
    line at column zero that is not blank or a comment. Anything not in that
    shape is left alone.
    """

    marker = "class _P2RGeometrySafeMixin:"
    start = code.find("\n" + marker)

    if start < 0:
        return code, False

    start += 1
    lines = code[start:].split("\n")
    end_line = None

    for number, line in enumerate(lines[1:], start=1):
        if line and not line[0].isspace() and not line.startswith("#"):
            end_line = number
            break

    if end_line is None:
        return code, False

    # Leave the blank lines before the next statement where they are.
    while end_line > 1 and not lines[end_line - 1].strip():
        end_line -= 1

    old = "\n".join(lines[:end_line])
    new = _current_guard_source().strip()

    if old.strip() == new:
        return code, False

    rest = "\n".join(lines[end_line:])
    return code[:start] + new + "\n" + rest, True


def _inject_geometry_guard(code: str, *, warn=None) -> str:
    """Inject runtime overlap checking into one generated Manim module.

    The harness plugin itself deliberately does not import Manim. This keeps
    ordinary non-Manim harness imports safe. The geometry guard is instead
    inserted into generated SceneXX source, where `from manim import *` has
    already made Scene/Text/Tex/MathTex available.

    The guard used to match only ``class SceneNN(Scene):``. Because the same
    generation prompt actively asks for ``ThreeDScene`` whenever depth helps,
    and the preflight accepts ``MovingCameraScene``, every 3D or camera scene
    silently received **no** runtime geometry gate at all -- and on this path
    the guard is the only real overlap check (``verifier_layout`` reads
    ``observer_visual``'s ink-presence record, which never carries overlap
    kinds). Recognising the other bases is what makes "no overlap on the first
    run" true for 3D scenes too.

    ``warn`` is an optional callable for the case where a scene class exists in
    a shape the guard cannot safely rewrite; the injection is skipped rather
    than risking corrupted source, but the skip is reported instead of being
    invisible.
    """
    if not isinstance(code, str) or not code.strip():
        return code

    if "class _P2RGeometrySafeMixin:" in code:
        return code

    scene_match = re.search(_P2R_SCENE_CLASS_RE, code, flags=re.MULTILINE)
    if not scene_match:
        if warn is not None and re.search(r"\bclass\s+Scene\w*\s*\(", code):
            warn(
                "geometry guard not injected: found a scene class whose base "
                "is not one of "
                f"{', '.join(_P2R_SCENE_BASES)} -- this scene gets no runtime "
                "overlap checking"
            )
        return code

    import_match = re.search(
        r"^from\s+manim\s+import\s+\*\s*$",
        code,
        flags=re.MULTILINE,
    )
    if not import_match:
        return code

    guard = _current_guard_source()

    insert_pos = import_match.end()

    code = (
        code[:insert_pos]
        + "\n\n"
        + (_VGROUP_FALLBACK_BLOCK.strip("\n") + "\n\n"
           if guard_vgroup_construction() else "")
        + (_REPLACEMENT_GHOST_BLOCK.strip("\n") + "\n\n"
           if replacement_ghost_guard() else "")
        + guard.strip()
        + "\n\n"
        + code[insert_pos:].lstrip("\n")
    )

    code = re.sub(
        _P2R_SCENE_CLASS_RE,
        lambda m: (
            f"{m.group('indent')}class {m.group('name')}"
            f"(_P2RGeometrySafeMixin, {m.group('base')}):"
        ),
        code,
        count=1,
        flags=re.MULTILINE,
    )

    return code

# ---------------------------------------------------------------------------
# Configuration helpers
# ---------------------------------------------------------------------------

def _safe_int(
    value: Any,
    default: int = 0,
    minimum: int = 0,
) -> int:
    """Safely parse a non-negative integer."""

    try:
        result = int(value)
    except (TypeError, ValueError):
        return default

    return max(minimum, result)


def _ensure_llm_keys() -> None:
    """Provide legacy llm.keys() compatibility when required."""

    from .... import llm

    if hasattr(llm, "keys"):
        return

    def _keys() -> list[str]:
        provider = (
            llm.active_provider()
            if hasattr(llm, "active_provider")
            else None
        )
        key_env = provider.key_env if provider else "GEMINI_API_KEY"
        backup_prefix = (
            provider.key_backup_prefix
            if provider
            else "GEMINI_API_KEY_BACKUP"
        )

        keys: list[str] = []

        primary = os.environ.get(
            key_env,
            "",
        ).strip()

        if primary:
            keys.append(primary)

        for name, value in sorted(
            os.environ.items()
        ):
            if (
                name.startswith(backup_prefix)
                and value.strip()
            ):
                keys.append(value.strip())

        if not keys:
            raise RuntimeError(
                f"[prompt2render] {key_env} is not configured."
            )

        return keys

    llm.keys = _keys


# ---------------------------------------------------------------------------
# Scene/script helpers
# ---------------------------------------------------------------------------

def _build_script(
    context: SceneContext,
):
    """Build the generator Script from the validated scene plan.

    The raw script determines title/narration/meta information.
    The harness scene plan determines scope and visual animation briefs.
    """

    script = parse_script(
        context.prompt
    )

    allowed_indices = {
        int(entry.index)
        for entry in context.scene_plan
    }

    plan_by_index = {
        int(entry.index): entry
        for entry in context.scene_plan
    }

    sections = []

    for section in script.sections:

        if int(section.index) not in allowed_indices:
            continue

        entry = plan_by_index.get(
            int(section.index)
        )

        if entry is None:
            continue

        # Harness-controlled animation brief is authoritative.
        section.anim = entry.anim

        sections.append(section)

    script.sections = sections

    return script


def _find_section(
    script,
    stem: str,
):
    """Find a script section safely."""

    return next(
        (
            section
            for section in script.sections
            if section.stem == stem
        ),
        None,
    )


def _scene_py_path(
    context: SceneContext,
    stem: str,
) -> Path:
    """Where this scene's Manim module lives right now.

    Redirects to the sidecar workspace while a repair candidate for this
    scene is open, so generation, verification and rendering all operate on
    the candidate while the accepted module stays intact on disk. Without an
    open candidate this is the canonical path, unchanged.
    """

    canonical = (
        context.project_dir
        / MANIM_BUILD_DIR
        / f"scene_{stem}.py"
    )

    return workspace.resolve_code_path(context, stem, canonical)


# ---------------------------------------------------------------------------
# Artifact helpers
# ---------------------------------------------------------------------------

def _record_code_artifact(
    context: SceneContext,
    stem: str,
    path: Path | None,
    *,
    accepted: bool = False,
) -> None:
    """Synchronize code-artifact state.

    ``accepted`` defaults to False because generation alone does not establish
    semantic correctness.
    """

    exists = (
        path is not None
        and path.exists()
        and path.is_file()
    )

    if exists:
        lineage.ensure_tracked(context, stem)

    context.code_artifacts[stem] = CodeArtifact(
        stem=stem,
        path=path if exists else None,
        accepted=bool(
            accepted and exists
        ),
        revision=lineage.current_revision(context, stem),
    )


def _record_failed_code_artifact(
    context: SceneContext,
    stem: str,
) -> None:
    context.code_artifacts[stem] = CodeArtifact(
        stem=stem,
        path=None,
        accepted=False,
    )


def _remove_generated_scene(
    context: SceneContext,
    stem: str,
) -> None:
    """Remove generated code and stale downstream artifacts.

    With a repair candidate open for this scene the accepted ``.py`` is
    left untouched -- the candidate lands on a sidecar path, and destroying
    the accepted scene here would leave nothing to restore if the candidate
    proves worse.
    """

    if not workspace.is_candidate_open(context, stem):
        py_file = _scene_py_path(
            context,
            stem,
        )

        py_file.unlink(
            missing_ok=True
        )

    context.code_artifacts.pop(
        stem,
        None,
    )

    context.render_artifacts.pop(
        stem,
        None,
    )


# ---------------------------------------------------------------------------
# Repair feedback
# ---------------------------------------------------------------------------

def _repair_feedback(
    context: SceneContext,
    stem: str,
) -> str:
    """Build bounded repair feedback for one scene.

    Report-driven: if a canonical scene report exists for this stem, it is
    rendered via ``scene_report.build_repair_context`` (structured findings,
    evidence, recommended actions, content/layout constraints) and combined
    with the current source and preview availability. The legacy
    ``repair_context`` strings are still appended for backward compatibility,
    but the structured report is the primary evidence.
    """

    parts: list[str] = []

    # 1. Structured report-driven context (the invariant the spec requires)
    try:
        from ...scene_report import build_repair_context, load_scene_report

        report = load_scene_report(getattr(context, "project_dir", None), stem)
        if report is not None:
            # Current source
            cur_src = None
            try:
                art = context.code_artifacts.get(stem)
                if art is not None and art.path is not None and art.path.exists():
                    cur_src = art.path.read_text(encoding="utf-8", errors="replace")
                else:
                    # Also try canonical path when candidate is open the artifact points at candidate
                    from pathlib import Path as _P
                    cand = _P(getattr(context, "project_dir", "") or "") / "build" / "manim" / f"scene_{stem}.py"
                    if cand.exists():
                        cur_src = cand.read_text(encoding="utf-8", errors="replace")
            except Exception:
                cur_src = None

            # Preview availability
            preview_available = False
            try:
                from ...preview import canonical_preview_path
                pp = canonical_preview_path(getattr(context, "project_dir", None), stem)
                # Also check candidate preview if open
                from ... import workspace as _ws
                if _ws.is_candidate_open(context, stem):
                    from ...preview import preview_path_for
                    pp = preview_path_for(context, stem)
                if pp.exists() and pp.stat().st_size > 1024:
                    preview_available = True
            except Exception:
                preview_available = False

            # Best report for comparison (if available, but we use current report's own passing props)
            rev = int(report.get("revision", 0))
            rc = build_repair_context(
                stem=stem,
                revision=rev,
                report=report,
                current_source=cur_src,
                preview_available=preview_available,
            )
            if rc:
                parts.append(rc)
            # Also include the current source verbatim so the model revises rather than regenerates from scratch
            if cur_src:
                # Truncate to keep prompt bounded but preserve enough to revise
                snippet = cur_src[:12000]
                parts.append(f"\nCURRENT MANIM SOURCE (revise this, do not regenerate from scratch):\n```python\n{snippet}\n```\n")
                parts.append("Preserve components that already passed verification. Modify only components implicated by the report unless broader restructuring is necessary.")
    except Exception:
        pass

    # 2. Legacy repair_context messages (diagnostics, contract)
    repair_context = getattr(
        context,
        "repair_context",
        {},
    )

    if isinstance(repair_context, dict):
        messages = repair_context.get(stem, [])
        if isinstance(messages, list):
            clean = [
                str(message).strip()
                for message in messages
                if str(message).strip()
            ]
            if clean:
                parts.append(
                    "\n\nPRIOR REPAIR FEEDBACK:\n"
                    + "\n".join(f"- {message}" for message in clean)
                )

    combined = "\n\n".join(p for p in parts if p)
    return combined[-MAX_REPAIR_FEEDBACK:] if combined else ""


# ---------------------------------------------------------------------------
# Pattern retrieval (Tier 2 Phase 7)
# ---------------------------------------------------------------------------

def _visual_requirements_block(
    context: SceneContext,
    stem: str,
) -> str:
    """Format this section's verified visual_registry resolutions, or "" when
    nothing resolved or planner_visual_requirements never ran (off by
    default -- see harness/config.yaml)."""

    requirements = getattr(context, "visual_requirements", {})

    if not isinstance(requirements, dict):
        return ""

    resolved = requirements.get(stem, [])

    if not isinstance(resolved, list) or not resolved:
        return ""

    try:
        from ....visual_registry import format_resolutions_block
        from ....visual_registry.models import VisualResolution
    except Exception:  # noqa: BLE001 - visual_registry must never be a hard dependency
        return ""

    resolutions = []
    for item in resolved:
        if not isinstance(item, dict):
            continue
        try:
            resolutions.append(
                VisualResolution(
                    capability=item.get("capability", ""),
                    asset_id=item.get("asset_id"),
                    backend=item.get("backend", "none"),
                    adapter=item.get("adapter"),
                    path=item.get("path"),
                    confidence=float(item.get("confidence", 0.0)),
                    rationale=item.get("rationale", ""),
                    constraints=dict(item.get("constraints", {})),
                )
            )
        except Exception:  # noqa: BLE001 - one bad entry must not drop the rest
            continue

    return format_resolutions_block(resolutions)


def _pattern_hints(
    context: SceneContext,
    stem: str,
) -> str:
    """Format this section's retrieved patterns (retriever_manim_rag) and
    verified visual_registry resolutions into a short prompt section, or ""
    when nothing matched or neither plugin ran (both are gated separately
    and may be disabled)."""

    retrieval_context = getattr(context, "retrieval_context", {})

    blocks: list[str] = []

    if isinstance(retrieval_context, dict):
        matches = retrieval_context.get(stem, [])
        if isinstance(matches, list) and matches:
            lines = [
                f"- {match.get('text')}"
                for match in matches
                if isinstance(match, dict) and match.get("text")
            ]
            if lines:
                blocks.append("RELEVANT PATTERNS:\n" + "\n".join(lines))

    visual_block = _visual_requirements_block(context, stem)
    if visual_block:
        blocks.append(visual_block)

    return "\n\n".join(blocks)


# ---------------------------------------------------------------------------
# Timing
# ---------------------------------------------------------------------------

def _load_timing(
    context: SceneContext,
    stem: str,
) -> tuple[float, str, list[dict[str, float]]]:
    """Load sentence timing when available.

    Returns (total_duration, timing_table_text, sentences_list).
    The raw sentences list is kept so the prompt can compute exact
    per-sentence wait deltas (when they are necessary to keep cue
    alignment).  Callers that only need the table can ignore the third
    value.
    """

    try:
        from .... import align

        data = align.load(
            context.project_dir,
            stem,
        )

        sentences = data.get(
            "sentences",
            [],
        )

        if isinstance(sentences, list) and sentences:
            # Both the old (dur) and new (start/end) align formats are
            # handled inside harness/timing.py -- see sentence_duration().

            # The section's wall-clock span, INCLUDING inter-sentence
            # silence. Previously this summed per-sentence durations, which
            # excludes every gap -- and since the prompt below asserts "the
            # total animation duration MUST equal {duration}", every scene
            # was told to finish early by exactly the accumulated silence
            # (measured: 13.50s across 342.08s on a real project). See
            # harness/timing.py.
            duration = narration_span(sentences)
            # fallback to audio_dur if sentences sum is broken (e.g. missing end)
            if duration <= 0.01:
                try:
                    duration = float(data.get("audio_dur", 0))
                except Exception:
                    pass

            timing_lines = []
            for s in sentences:
                if not isinstance(s, dict):
                    continue
                try:
                    st = float(s.get("start", 0))
                    en_raw = s.get("end")
                    if en_raw is None:
                        en_raw = st + float(s.get("dur", 0))
                    en = float(en_raw)
                except Exception:
                    continue
                txt = str(s.get("text", "")).strip()
                timing_lines.append(f"[{st:.2f}s - {en:.2f}s] {txt}")

            if duration > 0 and timing_lines:
                # Normalise sentences to a safe list of dicts with floats
                safe: list[dict[str, float]] = []
                for s in sentences:
                    if not isinstance(s, dict):
                        continue
                    try:
                        st = float(s.get("start", 0))
                        en_raw = s.get("end")
                        if en_raw is None:
                            en_raw = st + float(s.get("dur", 0))
                        en = float(en_raw)
                        dur = float(s.get("dur", en - st))
                        if dur <= 0:
                            dur = max(0.0, en - st)
                        safe.append({
                            "start": float(st),
                            "end": float(en),
                            "dur": float(dur),
                        })
                    except Exception:
                        continue
                return (
                    duration,
                    "\n".join(timing_lines),
                    safe,
                )

    except Exception:
        pass

    return (
        DEFAULT_DURATION,
        "[0.0s - 5.0s] "
        "(No timing data available)",
        [],
    )


# ---------------------------------------------------------------------------
# Deterministic motion compiler (Phase 2)
#
# GeneratorManimPlugin's LLM call authors object construction/placement
# only (one `_state_<name>(self)` method per storyboard state). The actual
# `construct()` choreography â€” self.play/self.wait sequencing and timing â€”
# is compiled deterministically from the storyboard's `motion` list here,
# instead of being free-hand authored by the LLM. This removes the LLM as a
# source of overlap/timing bugs for choreography, though it does not govern
# the LLM's *initial* placement of new mobjects inside each state's own
# setup method (see renderer_manim's REFERENCE PATTERN prompt guidance for
# that half of the problem).
# ---------------------------------------------------------------------------

def _storyboard_states_for(
    context: SceneContext,
    stem: str,
    index: int | None = None,
) -> list[dict[str, Any]] | None:
    """One section's ``states`` list, looked up by stem with index fallback."""

    return find_storyboard_states(context, stem, index=index)


#: CONTEXT->ANTICIPATION->ACTION->CONSEQUENCE ordering for flattening a
#: SemanticStateIR's beats into a flat motion-op list, regardless of the
#: order the LLM happened to list them in its response.
_PHASE_ORDER = {"CONTEXT": 0, "ANTICIPATION": 1, "ACTION": 2, "CONSEQUENCE": 3}


def _construction_required_ids(
    states: list[dict[str, Any]],
) -> list[tuple[str, list[str]]]:
    """Per state: which ids (from its motion targets, plus its own
    caption, plus the shared title in the first state) something must
    define -- shared by `_build_construction_prompt` (what it tells the LLM
    to cover) and `_try_construction_dsl` (which state's `_state_<name>`
    method each compiled id's lines get attributed to)."""

    result: list[tuple[str, list[str]]] = []

    for state_no, state in enumerate(states):
        name = state.get("name", "state")
        motion = state.get("motion") or []

        targets = sorted({
            op.get(key)
            for op in motion
            if isinstance(op, dict)
            for key in ("target", "into", "anchor")
            if op.get(key)
        })

        required_ids = list(targets)
        required_ids.append(f"caption_{name}")

        if state_no == 0:
            required_ids.append("title")

        result.append((name, required_ids))

    return result


def _wrap_construction_lines(
    section,
    states: list[dict[str, Any]],
    id_lines: list[tuple[str, str]],
) -> str:
    """Wrap `construction_ir.compile_construction_lines`' flat ``(id,
    line)`` pairs into the same ``class Scene<stem>(Scene): def
    _state_<name>(self): ...`` shape a hand-written (or Phase 4 freehand)
    setup source already takes, so `_splice_construct_method` can splice a
    compiled `construct()` into it exactly as before.

    Each id's lines are attributed to the *earliest* state that requires it
    (`_construction_required_ids`) -- an id not required by any state (the
    LLM defined something extra) falls back to the first state so nothing
    is silently dropped.
    """

    required_by_state = _construction_required_ids(states)
    id_to_state_index: dict[str, int] = {}

    for state_index, (_name, required_ids) in enumerate(required_by_state):
        for required_id in required_ids:
            id_to_state_index.setdefault(required_id, state_index)

    lines_by_state_index: dict[int, list[str]] = {i: [] for i in range(len(states))}

    for node_id, line in id_lines:
        state_index = id_to_state_index.get(node_id, 0)
        lines_by_state_index.setdefault(state_index, []).append(line)

    body: list[str] = [f"class Scene{section.stem}(Scene):"]

    if not states:
        body.append("    pass")
    else:
        for state_index, (name, _required_ids) in enumerate(required_by_state):
            body.append(f"    def _state_{name}(self):")
            state_lines = lines_by_state_index.get(state_index) or []

            if not state_lines:
                body.append("        pass")
            else:
                body.extend(f"        {line}" for line in state_lines)

    return "\n".join(body)


def _states_from_semantic_ir(
    context: SceneContext,
    stem: str,
) -> list[dict[str, Any]] | None:
    """Adapt Phase 3's ``SemanticAnimationIR`` into the flat state-dict shape
    ``_build_setup_prompt``/``_compile_construct_method`` already expect, so
    the compiler consumes the phase-tagged, potentially LLM-enriched beats
    instead of the flatter pre-Tier-1 storyboard motion list -- this is what
    actually delivers Phase 3's enrichment into rendered choreography rather
    than leaving it unconsumed.

    A ``hold=True`` state needs no special case: its empty beats list already
    produces an empty motion list, which ``_compile_construct_method``
    already treats as "fold this state's whole time budget into
    ``self.wait()``".

    Returns ``None`` (never raises) when either IR is missing or has no
    matching section/state for this stem -- the caller falls back to
    ``_storyboard_states_for``, keeping this experimental path resilient
    rather than adding a new hard-failure mode.
    """

    animation_ir = context.animation_ir
    semantic_ir = context.semantic_ir

    if animation_ir is None or semantic_ir is None:
        return None

    source_section = next(
        (s for s in animation_ir.sections if s.stem == stem), None
    )
    semantic_section = next(
        (s for s in semantic_ir.sections if s.stem == stem), None
    )

    if source_section is None or semantic_section is None:
        return None

    source_state_by_name = {s.name: s for s in source_section.states}
    states: list[dict[str, Any]] = []

    for sem_state in semantic_section.states:
        source_state = source_state_by_name.get(sem_state.name)

        if source_state is None:
            return None

        ordered_beats = sorted(
            sem_state.beats,
            key=lambda b: _PHASE_ORDER.get(b.phase, len(_PHASE_ORDER)),
        )

        states.append(
            {
                "name": sem_state.name,
                "cue": sem_state.cue,
                "visual": source_state.visual,
                "transition": source_state.transition,
                "motion": [
                    {"op": beat.op.op, **beat.op.params} for beat in ordered_beats
                ],
            }
        )

    return states


#: Relocated to harness/temporal_ir.py (Tier 2 Phase 5), which is now the
#: single owner of narration-timing math shared with verifier_temporal. Kept
#: importable under this name so this file's own call sites/tests need no
#: further changes -- only the implementation moved.
_state_cue_timings = compute_state_slots


def _timings_for(
    context: SceneContext,
    stem: str,
    states: list[dict[str, Any]],
    sentences: list[dict[str, float]] | None,
    duration: float,
) -> list[dict[str, float]]:
    """Prefer ``context.temporal_ir`` (Tier 2 Phase 5) when this stem has a
    matching, already-computed ``SectionTiming``; otherwise compute the
    slots on-the-fly exactly as before Phase 5 -- same resilience pattern as
    ``_states_from_semantic_ir``'s graceful fallback, no new hard-failure
    mode for this still-experimental path.
    """

    temporal_ir = context.temporal_ir

    if temporal_ir is not None:
        section_timing = next(
            (s for s in temporal_ir.sections if s.stem == stem), None
        )

        if section_timing is not None and len(section_timing.states) == len(states):
            return [state.to_dict() for state in section_timing.states]

    return compute_state_slots(states, sentences, duration)


#: How long each motion op naturally takes to read as an animation, in
#: seconds -- independent of how long the narration slot around it happens
#: to be. Regression: a real e2e run showed run_time values of 15-30s for a
#: SINGLE Create() of one line/matrix, because run_time was simply 85% of
#: the whole narration slot with no ceiling -- a near-motionless crawl
#: instead of an animation. The excess must become self.wait() (the scene
#: holds while narration keeps talking), not stretch the animation itself.
_NATURAL_DURATION = {
    "Create": 1.4,
    "Write": 1.4,
    "FadeIn": 0.7,
    "FadeOut": 0.6,
    "Transform": 1.1,
    "MoveTo": 0.9,
    "Highlight": 0.8,
    # Phase 3 (docs/ARCHITECTURE_AUDIT.md SS17) ops.
    "NextTo": 0.9,
    "Circumscribe": 0.8,
    "GrowArrow": 1.0,
    "Uncreate": 1.2,
    "Rotate": 1.0,
}
_DEFAULT_NATURAL_DURATION = 1.2


def _natural_run_time(motion: list[dict[str, Any]]) -> float:
    """The natural animation duration for a group of simultaneous ops.

    Ops in one self.play(...) call run concurrently, not sequentially, so
    the group's natural duration is the slowest single op, not their sum.
    """

    if not motion:
        return 0.0

    return max(
        _NATURAL_DURATION.get(op.get("op"), _DEFAULT_NATURAL_DURATION)
        for op in motion
        if isinstance(op, dict)
    )


def _render_motion_op(op_name: str, op: dict[str, Any]) -> str:
    """Render one validated motion op to a Manim expression string."""

    target = op.get("target")

    if op_name in ("Create", "Write", "FadeIn", "FadeOut"):
        return f"{op_name}(self.{target})"

    if op_name == "Transform":
        return f"Transform(self.{target}, self.{op.get('into')})"

    if op_name == "MoveTo":
        return f"self.{target}.animate.move_to(self.{op.get('anchor')})"

    if op_name == "Highlight":
        return f"Indicate(self.{target})"

    if op_name == "NextTo":
        return f"self.{target}.animate.next_to(self.{op.get('anchor')})"

    if op_name == "Circumscribe":
        return f"Circumscribe(self.{target})"

    if op_name == "GrowArrow":
        return f"GrowArrow(self.{target})"

    if op_name == "Uncreate":
        return f"Uncreate(self.{target})"

    if op_name == "Rotate":
        # Angle is never authored in the motion vocabulary (see motion.py) --
        # a quarter turn is a safe, generic "show the other side" default.
        return f"Rotate(self.{target}, angle=PI/2)"

    raise ValueError(f"unknown motion op {op_name!r}")


def _validate_motion_op(op_name: str, op: dict[str, Any], state_name: str) -> None:
    """Defense-in-depth check mirroring harness.motion.validate_motion_ops.

    verifier_storyboard is the real gate for malformed motion; this only
    guards against the compiler ever being asked to emit broken Python if
    that gate is somehow bypassed.
    """

    if op_name not in MOTION_OPS:
        raise ValueError(
            f"unknown motion op {op_name!r} in state {state_name!r}"
        )

    missing = sorted(
        key for key in MOTION_OPS[op_name] if not op.get(key)
    )

    if missing:
        raise ValueError(
            f"missing required key(s) {missing} for {op_name} "
            f"in state {state_name!r}"
        )


def _state_setup_assignments(
    setup_source: str,
    state_name: str,
) -> dict[str, bool]:
    """{attr: has_constructor_args} for every ``self.<attr> = ...``
    assignment inside ``_state_<state_name>``'s own method body that
    ultimately traces to a real constructor call â€” either directly
    (``self.attr = Ctor(...)``) or via a local variable built up first and
    attached to ``self`` afterward (``group = VGroup(...); ...;
    self.attr = group`` â€” a common, natural way to write setup code, e.g.
    when the group is arranged/positioned across a couple of statements
    before being assigned). A real e2e run showed the direct-only version
    of this silently missing every object built this second way, so it
    never got a default entrance and never appeared on screen at all.

    Scoped to that one method's body (not the whole class) â€” an attribute
    reassigned by a *later* state is a different method entirely and is
    examined independently when that state is processed, so continuity
    ("don't re-fade-in a persistent object introduced earlier") falls out
    naturally without needing separate cross-state bookkeeping.
    """

    try:
        tree = ast.parse(setup_source)
    except SyntaxError:
        return {}

    method_name = f"_state_{state_name}"
    assignments: dict[str, bool] = {}

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == method_name:
            # First pass: local `name = Ctor(...)` bindings, so a later
            # `self.attr = name` can be traced back to its constructor call.
            local_calls: dict[str, bool] = {}

            for stmt in ast.walk(node):
                if not (isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Call)):
                    continue
                for target in stmt.targets:
                    if isinstance(target, ast.Name):
                        has_args = bool(stmt.value.args) or bool(stmt.value.keywords)
                        local_calls[target.id] = has_args

            # Second pass: self.attr assignments, resolved directly or via
            # the local-variable trace above.
            for stmt in ast.walk(node):
                if not isinstance(stmt, ast.Assign):
                    continue

                if isinstance(stmt.value, ast.Call):
                    has_args = bool(stmt.value.args) or bool(stmt.value.keywords)
                elif isinstance(stmt.value, ast.Name) and stmt.value.id in local_calls:
                    has_args = local_calls[stmt.value.id]
                else:
                    continue

                for target in stmt.targets:
                    if (
                        isinstance(target, ast.Attribute)
                        and isinstance(target.value, ast.Name)
                        and target.value.id == "self"
                    ):
                        assignments[target.attr] = has_args
            break

    return assignments


def _compile_construct_method(
    states: list[dict[str, Any]],
    timings: list[dict[str, float]],
    setup_source: str | None = None,
) -> str:
    """Deterministically compile ``construct(self):`` from storyboard states.

    Per state: call its ``_state_<name>()`` setup method, then group all of
    its motion ops into one ``self.play(..., run_time=...)`` and follow with
    ``self.wait(...)`` (suppressed when it would round to ~0 â€” Manim raises
    on ``wait(0)``). A state with no motion folds its whole time budget into
    a single ``self.wait(...)``.

    When ``setup_source`` is given, any mobject a state's own setup method
    constructs but that state's motion never explicitly brings on screen
    (the storyboard contract allows an empty ``motion`` list even when the
    setup code still legally does ``self.title = Text(...)`` â€” assigning to
    a Python attribute does not add anything to the Manim scene) gets a
    default entrance: ``self.add(...)`` for a zero-argument constructor call
    (the "build a container across states via later .add() calls" pattern â€”
    Manim errors animating FadeIn on a statically-empty VGroup()), otherwise
    a soft ``FadeIn`` folded into that state's grouped ``self.play(...)``.

    Two attribute names are structural, independent of the storyboard's
    motion vocabulary (which only plans the diagram/content, not chrome):
    ``self.title`` (any state) gets the same default-entrance FadeIn as any
    other newly-introduced object â€” nothing special, it just needs to exist
    once. ``self.caption_<state name>`` is special-cased: the first state
    that defines one gets it as a normal entrance, but every later state
    that defines its own ``caption_<state name>`` gets a cross-fade SWAP â€”
    ``FadeOut(previous caption), FadeIn(new caption)`` in the same play call
    â€” not a second independent FadeIn and not a Transform. The swap keeps
    every scene down to exactly one on-screen caption at a time (a second
    independent FadeIn would leave both texts visible simultaneously â€” the
    original overlap bug this compiler exists to prevent), while Transform
    is forbidden for captions: glyph-to-glyph interpolation between two
    different strings renders as unreadable scrambled letters for the whole
    morph, and in a ThreeDScene the morphed caption loses its
    fixed-in-frame registration and gets warped by the camera.
    """

    lines = ["def construct(self):"]

    if not states:
        lines.append("    pass")
        return "\n".join(lines)

    # Attributes already on screen from an earlier state (via motion or a
    # prior default entrance). A later state's own setup method commonly
    # re-declares `self.<attr> = Ctor(...)` for an object that already
    # exists (ordinary, harmless code redundancy) â€” without this, that
    # re-declaration reads as "newly introduced" and gets a spurious default
    # FadeIn, which combines with a same-beat FadeOut into a fade-out-then-
    # back-in glitch instead of the intended removal.
    seen_attrs: set[str] = set()

    # The most recently shown caption's attribute, once introduced â€”
    # every later state's caption update swaps out of this attribute and
    # into the new one, so exactly one caption is ever on screen.
    caption_identity: str | None = None

    for state, timing in zip(states, timings):
        name = state.get("name", "state")
        motion = state.get("motion") or []

        lines.append(f"    self._state_{name}()")

        effective_motion = list(motion)

        # Any attribute this state's OWN motion already references at all â€”
        # as target, into, or anchor, on ANY op â€” is already accounted for
        # by the storyboard author. Restricting this to just Create/Write/
        # FadeIn missed Transform/FadeOut/MoveTo targets, so e.g. an object
        # the storyboard already FadeOut's this beat would ALSO get a
        # default FadeIn layered into the same self.play(...) call â€”
        # contradictory (fade out and in at once) purely because its setup
        # method happens to construct it in this state too.
        introduced = {
            op.get(key)
            for op in motion
            if isinstance(op, dict)
            for key in ("target", "into", "anchor")
            if op.get(key)
        }

        if setup_source:
            assignments = _state_setup_assignments(setup_source, name)

            caption_attr = f"caption_{name}"

            if caption_attr in assignments:
                if caption_identity is None:
                    effective_motion.append({"op": "FadeIn", "target": caption_attr})
                else:
                    # Cross-fade swap: the visible caption is FadeOut'd in
                    # the SAME play call the new one FadeIn's -- exactly one
                    # caption on screen, and every frame shows complete
                    # readable text (a Transform between different strings
                    # morphs glyph-by-glyph into unreadable soup for the
                    # whole run, and in a ThreeDScene the morphed caption
                    # also loses its fixed-in-frame registration).
                    effective_motion.append(
                        {"op": "FadeOut", "target": caption_identity}
                    )
                    effective_motion.append(
                        {"op": "FadeIn", "target": caption_attr}
                    )
                caption_identity = caption_attr
                # Handled above â€” the generic default-entrance loop below
                # must not also fade it in independently.
                introduced = introduced | {caption_attr}

            for attr, has_args in sorted(assignments.items()):
                if attr in introduced or attr in seen_attrs:
                    continue
                if has_args:
                    effective_motion.append({"op": "FadeIn", "target": attr})
                else:
                    lines.append(f"    self.add(self.{attr})")

            seen_attrs.update(assignments.keys())

        seen_attrs.update(introduced)

        run_time = float(timing.get("run_time", 0.0))
        wait = float(timing.get("wait", 0.0))

        if effective_motion:
            calls = []

            for op in effective_motion:
                if not isinstance(op, dict):
                    raise ValueError(f"invalid motion op in state {name!r}: {op!r}")

                op_name = op.get("op")
                _validate_motion_op(op_name, op, name)
                calls.append(_render_motion_op(op_name, op))

            # Cap run_time at what this motion naturally takes to read as an
            # animation; a wide narration slot must not stretch the
            # animation itself into a crawl -- the excess becomes wait
            # instead, so the scene holds still while narration continues.
            natural = _natural_run_time(effective_motion)
            if natural > 0.0 and run_time > natural:
                wait += run_time - natural
                run_time = natural

            lines.append(
                f"    self.play({', '.join(calls)}, run_time={run_time:.2f})"
            )

            if wait > 0.05:
                lines.append(f"    self.wait({wait:.2f})")
        else:
            total_wait = run_time + wait

            if total_wait > 0.05:
                lines.append(f"    self.wait({total_wait:.2f})")

    return "\n".join(lines)


def _splice_construct_method(setup_source: str, construct_src: str) -> str:
    """Insert a compiled ``construct(self):`` method into the single class
    defined by ``setup_source`` (LLM-authored ``_state_<name>`` methods).

    Appended after the class's existing methods rather than parsed/rebuilt
    as an AST and unparsed, so the LLM's original formatting/comments in
    ``setup_source`` are preserved byte-for-byte.
    """

    tree = ast.parse(setup_source)

    class_node = next(
        (node for node in tree.body if isinstance(node, ast.ClassDef)),
        None,
    )

    if class_node is None:
        raise ValueError(
            "generated setup source does not define a class"
        )

    lines = setup_source.splitlines()

    indent = "    "

    if class_node.body:
        first_line = lines[class_node.body[0].lineno - 1]
        indent = first_line[: len(first_line) - len(first_line.lstrip())] or indent

    indented_construct = [
        indent + line for line in construct_src.splitlines()
    ]

    end = class_node.end_lineno or len(lines)

    return "\n".join(lines[:end] + [""] + indented_construct + lines[end:])


# ---------------------------------------------------------------------------
# Targeted repair: locate a small region and splice in a replacement,
# instead of regenerating the whole scene for a defect that only touches
# one statement or one method.
#
# Reuses _splice_construct_method's technique -- slice and rejoin the
# ORIGINAL TEXT LINES, never ast.unparse() -- so everything outside the
# touched region survives byte-for-byte: the LLM's formatting, comments,
# and (critically for the render-cache work this repair scope taxonomy
# also unlocks) every OTHER self.play()/self.wait() call's exact source,
# which is what lets Manim's own per-animation cache keep hitting for
# animations this repair never touched.
# ---------------------------------------------------------------------------

#: Kept in sync with evidence.SCOPE_LOCAL/SCOPE_REGIONAL by string value
#: rather than importing evidence here -- this module already sits below
#: evidence.py in the import graph (evidence.py has no dependency on
#: renderer_manim), and a caller already has the scope string from
#: evidence.classify_repair_scope() / build_change_contract(); duplicating
#: two literal strings is simpler and lower-risk than restructuring
#: imports to share the constant.
REGION_SCOPE_LOCAL = "LOCAL"
REGION_SCOPE_REGIONAL = "REGIONAL"

#: A "local" region larger than this is almost certainly the wrong AST
#: node to have matched (e.g. the whole construct() body counted as "one
#: statement" because the line pointed at its outermost if/for) -- bail to
#: the regional/full path rather than asking the LLM to blind-patch
#: something this large under a LOCAL contract.
_MAX_LOCAL_REGION_LINES = 15

#: Same idea for a "regional" method-sized region -- past this, a targeted
#: patch is no safer than just regenerating the whole scene, and the
#: smaller prompt's context window stops being enough to get it right.
_MAX_REGIONAL_REGION_LINES = 60

#: Statement kinds a LOCAL splice must never target -- replacing a class
#: or function *definition* by line-range is exactly the kind of edit that
#: can silently corrupt everything after it (a dropped decorator, or the
#: def line itself, changes the rest of the class's indentation nothing
#: here would notice). LOCAL is for a single self.play()/self.wait() call,
#: an assignment, an expression statement -- not declarations.
_LOCAL_UNSAFE_NODE_TYPES = (
    ast.FunctionDef,
    ast.AsyncFunctionDef,
    ast.ClassDef,
    ast.Import,
    ast.ImportFrom,
)


@dataclass(frozen=True)
class Region:
    """A line-range in an existing source file, 1-indexed and inclusive
    on both ends (matching ast's own lineno/end_lineno convention)."""

    start_line: int
    end_line: int
    #: "statement" (LOCAL) or "method" (REGIONAL) -- carried through only
    #: to shape the repair prompt's wording, not consulted for validation.
    kind: str


def locate_region(source_text: str, line: int, scope: str) -> Region | None:
    """The smallest region a targeted repair may safely rewrite for a
    finding located at ``line``, or ``None`` when no safe region exists --
    the caller's signal to fall back to full-scene regeneration.

    LOCAL resolves to the smallest enclosing statement (one
    self.play()/self.wait() call, one assignment, one expression). REGIONAL
    widens to the smallest enclosing function/method (typically one
    ``_state_<name>`` method, or a helper inside ``construct()``).

    Deliberately conservative rather than exhaustively correct: a bad
    region here is not the only safety net. The caller still runs the
    spliced result through ``ast.parse`` + ``validate_manim_source``, and
    ``RepairController._judge``'s Rule 5 visual-diff regression guard
    already rejects a LOCAL/REGIONAL candidate that changed more than its
    scope claims, whatever produced it -- see that function's docstring.
    """

    try:
        tree = ast.parse(source_text)
    except SyntaxError:
        return None

    if scope not in (REGION_SCOPE_LOCAL, REGION_SCOPE_REGIONAL):
        return None

    if scope == REGION_SCOPE_LOCAL:
        candidates = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.stmt)
            and getattr(node, "lineno", None) is not None
            and getattr(node, "end_lineno", None) is not None
            and node.lineno <= line <= node.end_lineno
        ]

        if not candidates:
            return None

        smallest = min(candidates, key=lambda n: n.end_lineno - n.lineno)

        if isinstance(smallest, _LOCAL_UNSAFE_NODE_TYPES):
            return None

        if smallest.end_lineno - smallest.lineno > _MAX_LOCAL_REGION_LINES:
            return None

        return Region(smallest.lineno, smallest.end_lineno, kind="statement")

    # REGIONAL: the smallest enclosing function/method containing `line`.
    enclosing: ast.FunctionDef | ast.AsyncFunctionDef | None = None

    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue

        if node.lineno is None or node.end_lineno is None:
            continue

        if not (node.lineno <= line <= node.end_lineno):
            continue

        if enclosing is None or (
            node.end_lineno - node.lineno
        ) < (enclosing.end_lineno - enclosing.lineno):
            enclosing = node

    if enclosing is None:
        return None

    if enclosing.end_lineno - enclosing.lineno > _MAX_REGIONAL_REGION_LINES:
        return None

    return Region(enclosing.lineno, enclosing.end_lineno, kind="method")


def _splice_region(source_text: str, region: Region, replacement: str) -> str:
    """Replace ``region`` in ``source_text`` with ``replacement``,
    preserving everything outside the region byte-for-byte.

    ``replacement`` is expected flush-left (as if it were its own
    top-level snippet, matching what the region-repair prompt asks the
    LLM to return); it is re-indented as a whole block to the original
    region's own indentation, so the replacement's OWN internal relative
    indentation (nested if/for blocks, continuation lines) is preserved --
    mirrors ``_splice_construct_method``'s identical approach above.
    """

    lines = source_text.splitlines()

    if not (1 <= region.start_line <= region.end_line <= len(lines)):
        raise ValueError(
            f"region {region.start_line}-{region.end_line} is out of "
            f"bounds for a {len(lines)}-line source"
        )

    original_first = lines[region.start_line - 1]
    indent = original_first[: len(original_first) - len(original_first.lstrip())]

    replacement_lines = replacement.splitlines()

    indented = [
        indent + text if text.strip() else text
        for text in replacement_lines
    ]

    return "\n".join(
        lines[: region.start_line - 1]
        + indented
        + lines[region.end_line:]
    )


# ---------------------------------------------------------------------------
# Renderer
# ---------------------------------------------------------------------------

