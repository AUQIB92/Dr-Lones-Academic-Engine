"""Measure a generated Manim scene's real geometry before it is rendered.

Why this exists
---------------
Layout defects are currently found *after* a render, by the visual critic, as
prose about a frame ("the text ... is rendered at a scale that is illegibly
small compared to the scene title"). That finding then blocks the section and
sends it to the repair loop, which regenerates a whole scene per attempt. On a
real run that loop went 19 cycles with **0 accepted repairs**, because each
attempt fixed one blocking defect and introduced another.

The prompt already forbids the obvious mistakes -- `renderer_manim`'s layout
contract mandates ``to_edge``/``next_to``/``arrange`` and bans absolute
``move_to`` guesses -- and scenes still collide. A prompt cannot guarantee
geometry. So this module guarantees it mechanically: it builds the scene,
steps it to each ``play()`` boundary, and measures the mobjects it actually
produced. No pixels, no model call, no API quota.

What it measures
----------------
Text-vs-text overlap and text-vs-geometry straddling, using the same
``_P2RGeometrySafeMixin`` thresholds the render-time guard uses, so the gate
and the guard cannot disagree about what "overlapping" means.

Deliberately advisory on failure
--------------------------------
A scene that will not import or will not construct is *not* reported here: the
renderer and the execution verifier already own that failure, with better
messages and a real traceback. This module reports geometry only, and returns
an empty list whenever it cannot measure -- never an exception. A measurement
gate that can crash a build is worse than no measurement gate.
"""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import os
import re
import sys
import tempfile
from pathlib import Path

__all__ = ["measure_layout", "measure_layout_cached", "scene_class_name"]

#: Bump when ``_measure_layout``/``_judge`` semantics change (a new threshold,
#: a new overlap rule). The probe's output is a pure function of the scene
#: source plus this version and the project's asset manifests, so an unchanged
#: scene must never be rebuilt to re-derive an identical answer.
PROBE_CACHE_VERSION = 1

#: Namespace under ``build/harness/verifier_cache``. The probe and the VLM
#: review share the cache directory but never each other's keys.
_PROBE_CACHE_NAMESPACE = "layout_probe"

#: Manifests that change the mobjects a scene builds (icon/photo ids resolve
#: to files here). Hashing their contents means a refreshed asset invalidates
#: the probe's verdict; a scene with no asset references simply hashes two
#: absences.
_ASSET_MANIFESTS = (
    Path("build") / "assets" / "free" / "manifest.json",
    Path("build") / "assets" / "blender" / "manifest.json",
)

#: Environment switches that change the guarded scene the probe measures.
#: A cached verdict is only valid for the same guard configuration.
_GUARD_ENV = (
    "P2R_FIX_OVERLAP",
    "P2R_REPLACEMENT_GHOST_GUARD",
    "P2R_VGROUP_FALLBACK",
    "P2R_SCENE_CAPTIONS",
)


#: Bases a generated scene may use. Matches the render-time guard's own list
#: (``motion_compiler._P2R_SCENE_BASES``) so the two cannot disagree about what
#: counts as a scene. Anything else -- a helper class, a dataclass -- must never
#: be instantiated by this probe.
_SCENE_BASES = frozenset({
    "Scene",
    "ThreeDScene",
    "MovingCameraScene",
    "VectorScene",
})


def scene_class_name(source: str) -> str | None:
    """First ``class Xxx(<a scene base>)`` in *source*, or None.

    Restricted to a known Scene base so an unrelated helper class is never
    instantiated.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None

    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue

        for base in node.bases:
            name = (
                base.id if isinstance(base, ast.Name)
                else base.attr if isinstance(base, ast.Attribute)
                else ""
            )
            if name in _SCENE_BASES:
                return node.name

    return None


def _load_scene_class(source: str, module_name: str):
    """Import *source* as a module and return its Scene subclass.

    Written to a temp file rather than exec'd so that Manim's own import
    machinery sees a real module.
    """
    tmpdir = Path(tempfile.mkdtemp(prefix="p2r_layout_"))
    path = tmpdir / f"{module_name}.py"
    path.write_text(source, encoding="utf-8")

    spec = importlib.util.spec_from_file_location(module_name, path)

    if spec is None or spec.loader is None:
        return None

    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)

    name = scene_class_name(source)

    if name is None:
        return None

    return getattr(module, name, None)


class _MeasurementScene:
    """Mixin factory: step a scene and measure after every ``play()``.

    Built lazily so that a machine without Manim simply gets no findings
    instead of an ImportError at module import.
    """

    @staticmethod
    def build():
        from manim import Scene

        class _Scene(Scene):
            #: Every measurement, in play order.
            P2R_MEASUREMENTS: list[dict] = []

            def play(self, *args, **kwargs):  # type: ignore[override]
                # Deliberately NOT calling super().play(). Rendering is the
                # expensive part and is not needed to know where the mobjects
                # are: the animation's end state is defined by the mobjects it
                # introduces. Calling the real play() rasterised frames and
                # wrote them to media/videos (measured), which is both slow and
                # a side effect a *pre-write* check must never have.
                #
                # What is skipped: interpolated motion *during* a beat. A
                # collision that exists only mid-transition and is resolved by
                # the end of the beat is therefore not reported -- which matches
                # the layout contract, where a passing overlap during a
                # Transform is explicitly acceptable.
                for animation in args:
                    self._p2r_apply(animation)

                self._p2r_record()

            def wait(self, *args, **kwargs):  # type: ignore[override]
                # Nothing moves during a wait, so there is nothing to measure.
                return None

            def _p2r_remove(self, mob):
                try:
                    while mob in self.mobjects:
                        self.remove(mob)
                except Exception:
                    pass

            def _p2r_apply(self, animation):
                """Bring a beat's end state onto the scene, without rendering.

                The end state, not just the additions. Modelling only additions
                (the first implementation) kept every faded-out mobject on
                screen forever, so a label that was correctly removed before a
                new one appeared was still measured against it -- a false
                overlap that would reject a clean scene. FadeOut-family and
                ReplacementTransform swap the scene the same way Manim does.
                """
                try:
                    # A LaggedStart/AnimationGroup/Succession holds the real
                    # animations; the wrapper carries no mobject of its own.
                    for child in getattr(animation, "animations", []) or []:
                        self._p2r_apply(child)
                except Exception:
                    pass

                try:
                    name = type(animation).__name__.lower()
                    mobjects = list(getattr(animation, "mobjects", []) or [])
                    mobject = getattr(animation, "mobject", None)

                    if mobject is not None and mobject not in mobjects:
                        mobjects.append(mobject)

                    target = getattr(animation, "target_mobject", None)

                    if "replacementtransform" in name and target is not None:
                        for part in mobjects:
                            self._p2r_remove(part)
                        if target not in self.mobjects:
                            self.add(target)
                        return

                    if any(
                        token in name
                        for token in (
                            "fadeout",
                            "uncreate",
                            "unwrite",
                            "shrinktocenter",
                        )
                    ):
                        for part in mobjects:
                            self._p2r_remove(part)
                        return

                    # Manim adds an animated mobject only when it is not
                    # already part of the scene's family; promoting a sub-
                    # object (Indicate(code_line), a highlight living inside
                    # a Code panel) to top level measured it twice and
                    # invented collisions with its own parent.
                    try:
                        family = {id(m) for m in self.get_mobject_family_members()}
                    except Exception:
                        family = {id(m) for m in self.mobjects}
                    for part in mobjects:
                        if id(part) not in family:
                            self.add(part)

                    # A beat that moves what is already there (Transform,
                    # mob.animate, Rotate) changes geometry only when it runs.
                    # Run it to its end state, as play() would, or the probe
                    # measures where the mobject was rather than where it
                    # ends up. Introducers already hold their end state, and
                    # removers leave nothing behind.
                    if not (
                        animation.is_introducer() or animation.is_remover()
                    ):
                        try:
                            animation.begin()
                            animation.finish()
                        except Exception:
                            pass
                except Exception:
                    pass

            def _p2r_record(self):
                try:
                    self.P2R_MEASUREMENTS.append(
                        {"entries": _entries(list(self.mobjects))})
                except Exception:
                    # Measurement is best-effort; never fail the scene.
                    pass

        return _Scene


def _draws_anything(mob) -> bool:
    """Whether *mob* would put pixels on screen.

    A mobject faded to nothing but not removed still sits in the scene graph,
    and measuring it invents collisions no viewer can see. This is the same
    invisible-object trap the render guard hit from ``FadeOut`` leaving group
    members behind, and it is why a worklist full of 100%/78%/73% overlaps
    would be ignored: a report that cries wolf is worse than no report.

    ``get_opacity()`` is not usable here -- it raises on a plain ``Square`` in
    this Manim version -- so a leaf's fill and stroke opacity are read
    directly. A group is judged by its members and never by its own value: a
    ``VGroup`` reports ``fill_opacity`` 1 of its own even when every member has
    been faded to nothing, which is exactly the case that must not be measured.
    Anything with no readable opacity counts as visible, because silently
    dropping a real object is worse than keeping a doubtful one.
    """

    try:
        children = list(mob.submobjects)
    except Exception:
        children = []

    if children:
        return any(_draws_anything(child) for child in children)

    values = []
    for attribute in ("fill_opacity", "stroke_opacity"):
        try:
            value = getattr(mob, attribute)
        except Exception:
            continue
        if isinstance(value, (int, float)):
            values.append(float(value))

    if values:
        return max(values) > 1e-3

    return True


def _measure(mob):
    """(x0, x1, y0, y1) for *mob*, or None.

    Pure geometry -- ``Text`` in the pinned Manim version has no usable
    ``get_bounding_box()``, which is the bug that once made the render-time
    guard blind to every text collision.
    """
    try:
        width = float(mob.width)
        height = float(mob.height)
        centre = mob.get_center()
    except Exception:
        return None

    if width <= 0 or height <= 0:
        return None

    cx, cy = float(centre[0]), float(centre[1])

    return (cx - width / 2, cx + width / 2, cy - height / 2, cy + height / 2)


#: Leaf classes measured as strokes (their bounding box is mostly empty, so a
#: box test both misses a line through a label and invents collisions with
#: anything inside a diagonal's box).
_LINE_TOKENS = ("line", "arrow", "vector", "elbow")

#: Whole-listing mobjects treated as one text block, not hundreds of glyphs.
_BLOCK_TEXT = frozenset({"code", "table", "mathtable", "integertable",
                         "decimaltable", "mobjecttable"})


def _kind(mob) -> str:
    name = type(mob).__name__.lower()
    if name in _TEXT_TYPES or name in _BLOCK_TEXT:
        return "text"
    if any(token in name for token in _LINE_TOKENS) and "underline" not in name:
        return "line"
    return "shape"


def _label(mob) -> str:
    for attribute in ("original_text", "text", "tex_string"):
        try:
            value = getattr(mob, attribute)
        except Exception:
            continue
        if isinstance(value, str) and value.strip():
            value = " ".join(value.split())
            return value if len(value) <= 40 else value[:37] + "..."
    return type(mob).__name__


def _fill(mob) -> float:
    try:
        value = getattr(mob, "fill_opacity")
        if isinstance(value, (int, float)):
            return float(value)
    except Exception:
        pass
    try:
        return float(mob.get_fill_opacity())
    except Exception:
        return 1.0


def _line_points(mob, samples: int = 24) -> list[tuple[float, float]]:
    pts = []
    try:
        for k in range(samples + 1):
            p = mob.point_from_proportion(k / samples)
            pts.append((float(p[0]), float(p[1])))
    except Exception:
        try:
            pts = [(float(p[0]), float(p[1])) for p in mob.points]
        except Exception:
            pts = []
    return pts


def _entries(mobjects) -> list[dict]:
    """Leaf-level geometry of what is on screen, in draw order.

    Top-level mobjects alone hid every collision between labels that live
    inside groups (two VGroups each holding a Text at the same spot measured
    as nothing) and could not say which of two objects was drawn on top.
    Each entry keeps the leaf's identity, so a pair can be followed from beat
    to beat and judged on how long it stays on screen.
    """
    out: list[dict] = []
    order = 0

    def visit(mob, top):
        nonlocal order
        if not _draws_anything(mob):
            return
        kind = _kind(mob)
        children = list(getattr(mob, "submobjects", []) or [])
        if kind == "shape" and children:
            # a group: its own points (if any) are drawn first, then children
            for child in children:
                visit(child, top)
            return
        box = _measure(mob)
        entry = {
            "id": id(mob), "name": type(mob).__name__, "kind": kind,
            "label": _label(mob) if kind == "text" else type(mob).__name__,
            "box": box, "order": order, "top": top, "fill": _fill(mob),
        }
        order += 1
        if kind == "line":
            entry["points"] = _line_points(mob)
            if not entry["points"]:
                return
        elif box is None:
            return
        out.append(entry)

    for top in mobjects:
        visit(top, id(top))
    return out


def _segment_hits_box(p, q, box) -> bool:
    """Liang-Barsky: does segment p-q pass through *box* (x0, x1, y0, y1)?"""
    x0, x1, y0, y1 = box
    dx, dy = q[0] - p[0], q[1] - p[1]
    t0, t1 = 0.0, 1.0
    for edge_p, edge_q in ((-dx, p[0] - x0), (dx, x1 - p[0]),
                           (-dy, p[1] - y0), (dy, y1 - p[1])):
        if abs(edge_p) < 1e-12:
            if edge_q < 0:
                return False
            continue
        t = edge_q / edge_p
        if edge_p < 0:
            t0 = max(t0, t)
        else:
            t1 = min(t1, t)
        if t0 > t1:
            return False
    return True


def _shrink(box, frac: float):
    w, h = box[1] - box[0], box[3] - box[2]
    return (box[0] + w * frac, box[1] - w * frac, box[2] + h * frac, box[3] - h * frac)


def _inflate(box, d: float):
    return (box[0] - d, box[1] + d, box[2] - d, box[3] + d)


def _overlap(box_a, box_b) -> tuple[float, float]:
    """(overlap area, ratio against the smaller box) for two boxes."""
    width = min(box_a[1], box_b[1]) - max(box_a[0], box_b[0])
    height = min(box_a[3], box_b[3]) - max(box_a[2], box_b[2])

    if width <= 0 or height <= 0:
        return 0.0, 0.0

    area = width * height
    smaller = min(
        (box_a[1] - box_a[0]) * (box_a[3] - box_a[2]),
        (box_b[1] - box_b[0]) * (box_b[3] - box_b[2]),
    )

    if smaller <= 1e-9:
        return area, 0.0

    return area, area / smaller


#: Mobject class names (lower-cased) that count as text for the probe. Mirrors
#: the runtime guard's own sets so the gate and the guard agree.
_TEXT_TYPES = frozenset({
    "text",
    "markuptext",
    "tex",
    "mathtex",
    "paragraph",
    "bulletedlist",
})

#: A mobject whose overlap covers this fraction of the smaller box is treated
#: as an intentional label-in-panel, not a collision -- the same exemption the
#: render-time guard makes.
_CONTAINMENT_RATIO = 0.85

#: Falling back to the render-time guard's constants if the zone module cannot
#: be imported, so the probe still runs standalone.
_SAFE_X_FALLBACK = 6.66
_SAFE_Y_FALLBACK = 3.65
_TITLE_BOTTOM_FALLBACK = 2.75
_CAPTION_TOP_FALLBACK = -2.55


def _zone_limits() -> tuple[float, float, float, float]:
    """(safe_x, safe_y, title_bottom, caption_top) from the one zone source."""
    try:
        from ...layout_zones import (
            MANIM_SAFE_MARGIN_X,
            MANIM_SAFE_MARGIN_Y,
            manim_zones,
        )

        zones = manim_zones()
        safe_x = 14.222 / 2 - MANIM_SAFE_MARGIN_X
        safe_y = 8.0 / 2 - MANIM_SAFE_MARGIN_Y
        return (safe_x, safe_y, zones["title"][0], zones["caption"][1])
    except Exception:
        return (
            _SAFE_X_FALLBACK,
            _SAFE_Y_FALLBACK,
            _TITLE_BOTTOM_FALLBACK,
            _CAPTION_TOP_FALLBACK,
        )


def _captions_hidden() -> bool:
    """Whether the guard will keep this scene's own bottom captions off-screen.

    The probe builds a bare ``Scene`` (the guard mixin is not in play), so the
    caption the generator draws in the bottom band is measured as if it were
    visible. It is not, whenever suppression is on -- and counting it would
    manufacture overlaps and safe-area hits against every scene. Mirror the
    guard's own switch and position rule here.
    """
    try:
        from .motion_compiler import hide_narration_captions

        return bool(hide_narration_captions())
    except Exception:
        return False


def _contained(inner, outer) -> bool:
    """Whether box *inner* is (mostly) inside box *outer*."""
    area, ratio = _overlap(inner, outer)
    if area <= 0:
        return False
    return ratio >= _CONTAINMENT_RATIO


def measure_layout(
    source: str,
    *,
    min_ratio: float = 0.10,
    max_findings: int = 6,
    project_dir: str | Path | None = None,
) -> list[tuple[str, bool]]:
    """Measure *source*, with the project's asset manifest in scope.

    ``build_object("Icon", ...)`` finds its manifest through
    ``P2R_PROJECT_DIR`` -- which the renderer sets when it spawns Manim. Without
    it, every icon in the scene raises, the placeholder is measured instead of
    the real icon, and the geometry reported for any icon-bearing scene is
    simply wrong. Passing ``project_dir`` sets that variable for the duration of
    the measurement and restores whatever was there before, so a probe of one
    lesson cannot leak into the next.
    """
    previous = os.environ.get("P2R_PROJECT_DIR")

    if project_dir:
        os.environ["P2R_PROJECT_DIR"] = str(project_dir)

    try:
        return _measure_layout(
            source, min_ratio=min_ratio, max_findings=max_findings
        )
    finally:
        if project_dir:
            if previous is None:
                os.environ.pop("P2R_PROJECT_DIR", None)
            else:
                os.environ["P2R_PROJECT_DIR"] = previous


def measure_layout_cached(
    source: str,
    *,
    min_ratio: float = 0.10,
    max_findings: int = 6,
    project_dir: str | Path | None = None,
) -> list[tuple[str, bool]]:
    """``measure_layout`` with an exact-input disk cache.

    Building a scene costs 3–10 s on a real lesson (a few hundred over a
    programme); the harness asks for the same measurement once per stage and
    once per repair attempt, and only a handful of scenes change between
    those calls. The verdict is a pure function of the (guarded) source, the
    probe's rules and the project's asset manifests, so the key hashes all
    three and every hit returns the identical ``(issue, blocking)`` pairs.

    Disable with ``P2R_VERIFIER_CACHE=0``. A miss -- including a cache write
    failure, a read-only project or a corrupted entry -- silently falls back
    to a real measurement, so this can only save work, never change a verdict.
    """

    if project_dir is None:
        return measure_layout(
            source,
            min_ratio=min_ratio,
            max_findings=max_findings,
            project_dir=project_dir,
        )

    from ...verifier_cache import load, make_key, store

    key = make_key(
        "layout_probe",
        PROBE_CACHE_VERSION,
        round(float(min_ratio), 6),
        int(max_findings),
        hashlib.sha256(source.encode("utf-8")).hexdigest(),
        _asset_fingerprint(project_dir),
        tuple(os.environ.get(name, "") for name in _GUARD_ENV),
    )

    cached = load(project_dir, _PROBE_CACHE_NAMESPACE, key)

    if isinstance(cached, dict) and isinstance(cached.get("findings"), list):
        try:
            return [
                (str(issue), bool(blocking))
                for issue, blocking in cached["findings"]
            ]
        except Exception:
            # A malformed payload is a miss, not a failure.
            pass

    findings = measure_layout(
        source,
        min_ratio=min_ratio,
        max_findings=max_findings,
        project_dir=project_dir,
    )

    # Never cache "Manim was not importable" -- that is an environment fault
    # (the probe returns [] for it), not a verdict about this scene.
    try:
        can_measure = importlib.util.find_spec("manim") is not None
    except Exception:
        can_measure = False

    if can_measure:
        store(
            project_dir,
            _PROBE_CACHE_NAMESPACE,
            key,
            {
                "findings": [
                    [issue, bool(blocking)]
                    for issue, blocking in findings
                ]
            },
        )

    return findings


def _asset_fingerprint(project_dir: str | Path) -> str:
    """Digest of the asset manifests the probe's scene build can consult.

    A missing or unreadable manifest contributes a marker rather than an
    error: the probe never fails because of the cache key, and an asset
    refresh still changes the digest when the file does exist.
    """

    digest = hashlib.sha256()

    for relative in _ASSET_MANIFESTS:
        try:
            digest.update((Path(project_dir) / relative).read_bytes())
        except OSError:
            digest.update(b"\x00missing\x00")

    return digest.hexdigest()


def _measure_layout(
    source: str,
    *,
    min_ratio: float = 0.10,
    max_findings: int = 6,
) -> list[tuple[str, bool]]:
    """Measure *source*'s real geometry, returning ``(issue, blocking)`` pairs.

    Empty when the scene cannot be built at all. ``min_ratio`` defaults to the
    render-time guard's own ``P2R_TEXT_OVERLAP_RATIO``, so a collision that
    would be blocked at render time is blocked here too.

    A scene that raises partway through ``construct`` is measured up to the
    play() boundary it reached rather than discarded. The old probe returned
    ``[]`` on any exception -- and generated scenes call ``build_object`` with
    icons that are not always cached, so a raise in sentence 3 threw away every
    overlap already measured in sentences 1 and 2. That is how a scene with a
    full-height diagram crossing the title was approved with no finding.
    """
    try:
        import manim  # noqa: F401
    except Exception:
        return []

    # Measure the scene the renderer will actually run: with today's guard,
    # whose relief clears most collisions for free. Probing the bare scene
    # reported overlaps the render never shows, and each blocking one cost a
    # whole regeneration in the generator's post-write check.
    try:
        from .motion_compiler import (
            _inject_geometry_guard,
            _refresh_baked_guard,
        )

        source = _inject_geometry_guard(_refresh_baked_guard(source)[0])
    except Exception:
        pass

    try:
        scene_cls = _load_scene_class(source, "p2r_layout_probe")
    except Exception:
        return []

    if scene_cls is None:
        return []

    base = _MeasurementScene.build()
    relief = bool(getattr(scene_cls, "P2R_FIX_OVERLAP", False)) and hasattr(
        scene_cls, "_p2r_prelayout"
    )
    measurements: list[dict] = []

    try:
        from manim.animation.animation import prepare_animation
    except Exception:
        prepare_animation = None

    def play(self, *animations, **kwargs):
        # Same order as the guard's own play(): lay out newcomers, run the
        # beat to its end state, relieve, then measure.
        if prepare_animation is not None:
            # `mob.animate...` arrives as a builder; reading attributes off
            # one records method calls on the mobject instead of answering.
            try:
                animations = tuple(prepare_animation(a) for a in animations)
            except Exception:
                pass

        if relief:
            self._p2r_prelayout(animations)

        for animation in animations:
            self._p2r_apply(animation)

        if relief:
            self._p2r_relieve_overlap()

        self._p2r_record()

    # Subclass the generated scene itself, so the helper methods it defines
    # exist on the probe. Binding only construct() onto a bare Scene made
    # every `self.make_panel(...)` raise and measurement stop right there.
    namespace = {
        name: base.__dict__[name]
        for name in ("wait", "_p2r_remove", "_p2r_apply", "_p2r_record")
    }
    namespace["play"] = play
    namespace["P2R_MEASUREMENTS"] = measurements

    try:
        probe_cls = type("P2RLayoutProbe", (scene_cls,), namespace)
        probe = probe_cls()
        try:
            probe.construct()
        except Exception:
            # A construction failure belongs to the execution verifier, which
            # reports a real traceback. Keep whatever was measured before it.
            pass
        try:
            probe._p2r_record()
        except Exception:
            pass
    except Exception:
        return []

    if not measurements:
        return []

    return _judge(measurements, min_ratio=min_ratio, max_findings=max_findings)


#: Two labels closer than this (scene units) read as touching on screen even
#: when their boxes do not intersect -- "min_idx != i", "i = 0" and
#: "Unsorted Area" 0.01-0.03 apart passed every gate as clean.
_TEXT_GAP = 0.04

#: Beats a defect must stay on screen to block. One beat is a transition the
#: next beat resolves (1663 such pairs measured across 213 scenes); two
#: consecutive beats is seconds of a broken frame, which is what viewers saw.
_PERSIST_STEPS = 2

#: A shape at or below this fill opacity is see-through: a highlight band over
#: a code line, a tinted region behind values. Text under it stays readable.
_SEE_THROUGH = 0.45

#: Whole-listing text kinds a highlight band legitimately crosses.
_BLOCK_NAMES = frozenset({"Paragraph", "Code", "BulletedList", "Table",
                          "MathTable", "IntegerTable", "DecimalTable",
                          "MobjectTable"})


def _judge(
    measurements: list[dict],
    *,
    min_ratio: float = 0.10,
    max_findings: int = 6,
) -> list[tuple[str, bool]]:
    """Turn per-beat leaf geometry into ``(issue, blocking)`` findings.

    Blocking now means *seen by the viewer*: a defect present in the final beat
    or for ``_PERSIST_STEPS`` consecutive beats. Before, only the final beat
    counted, so a scene could show two labels drawn over each other for ten
    seconds and pass as long as its last frame was clean -- and every retry
    learned only to clean its last frame.
    """
    if not measurements:
        return []

    safe_x, safe_y, title_bottom, caption_top = _zone_limits()
    captions_hidden = _captions_hidden()
    epsilon = 1e-3
    try:
        block_ratio = float(os.environ.get("P2R_BLOCK_OVERLAP_RATIO", "0.35"))
    except ValueError:
        block_ratio = 0.35

    zone: list[tuple[str, bool]] = []
    seen_zone: set = set()
    pairs: dict[tuple, dict] = {}

    def is_caption(e) -> bool:
        b = e["box"]
        return (captions_hidden and e["kind"] == "text" and b is not None
                and (b[2] + b[3]) / 2 < caption_top + 0.15)

    def where(box) -> str:
        return f"({(box[0] + box[1]) / 2:.1f}, {(box[2] + box[3]) / 2:.1f})"

    def note(a, b, step, kind, ratio, desc):
        key = (a["id"], b["id"]) if a["id"] < b["id"] else (b["id"], a["id"])
        rec = pairs.setdefault(key, {"steps": [], "worst": -1.0, "kind": kind,
                                     "desc": desc})
        rec["steps"].append(step)
        if ratio >= rec["worst"]:
            rec["worst"], rec["kind"], rec["desc"] = ratio, kind, desc

    final = len(measurements) - 1

    for step, snapshot in enumerate(measurements):
        entries = [e for e in snapshot.get("entries", []) if not is_caption(e)]

        # Zone checks: text leaves against the safe area, whole non-text
        # top-level objects against the title and caption bands.
        tops: dict = {}
        for e in entries:
            b = e["box"]
            if b is None:
                continue
            t = tops.setdefault(e["top"], {"text": True, "box": list(b)})
            t["box"] = [min(t["box"][0], b[0]), max(t["box"][1], b[1]),
                        min(t["box"][2], b[2]), max(t["box"][3], b[3])]
            if e["kind"] != "text":
                t["text"] = False
            if e["kind"] == "text" and (
                    b[0] < -safe_x - epsilon or b[1] > safe_x + epsilon
                    or b[2] < -safe_y - epsilon or b[3] > safe_y + epsilon):
                k = ("safe", e["label"])
                if k not in seen_zone:
                    seen_zone.add(k)
                    zone.append((f"measured {e['name']} \"{e['label']}\" leaves "
                                 f"the safe area at step {step}", True))
        for top, info in tops.items():
            b = info["box"]
            if info["text"] or b[3] - b[2] >= 6.5:
                continue  # near-full-frame backgrounds legitimately span bands
            if b[2] < caption_top - 0.05 and ("caption", top) not in seen_zone:
                seen_zone.add(("caption", top))
                zone.append(("measured VGroup intrudes into the caption band "
                             f"at step {step}", True))
            if b[3] > title_bottom + 0.05 and ("title", top) not in seen_zone:
                seen_zone.add(("title", top))
                zone.append(("measured VGroup intrudes into the title band "
                             f"at step {step}", True))

        texts = [e for e in entries if e["kind"] == "text"]
        others = [e for e in entries if e["kind"] != "text"]
        # A value inside its own cell/panel: its neighbour is the cell's
        # border, not the label outside it, so "touching" does not apply.
        boxed = {
            t["id"] for t in texts
            if any(g["kind"] == "shape" and g["order"] < t["order"]
                   and _contained(t["box"], g["box"]) for g in others)
        }

        # text vs text: a real overlap, or two separate objects touching
        for i in range(len(texts)):
            a = texts[i]
            for j in range(i + 1, len(texts)):
                b = texts[j]
                area, ratio = _overlap(a["box"], b["box"])
                if area > 0.02 and ratio >= min_ratio:
                    note(a, b, step, "overlap", ratio,
                         f"Text \"{a['label']}\" and Text \"{b['label']}\" "
                         f"overlap {ratio:.0%} near {where(a['box'])}")
                elif (a["top"] != b["top"] and a["id"] not in boxed
                      and b["id"] not in boxed):
                    g_area, _g = _overlap(_inflate(a["box"], _TEXT_GAP / 2),
                                          _inflate(b["box"], _TEXT_GAP / 2))
                    if g_area > 0:
                        note(a, b, step, "touch", 0.0,
                             f"Text \"{a['label']}\" and Text \"{b['label']}\" "
                             f"touch (gap under {_TEXT_GAP}) near "
                             f"{where(a['box'])}")

        # text vs geometry
        for t in texts:
            for g in others:
                if g["kind"] == "line":
                    inner = _shrink(t["box"], 0.15)
                    pts = g["points"]
                    if any(_segment_hits_box(pts[k], pts[k + 1], inner)
                           for k in range(len(pts) - 1)):
                        note(t, g, step, "line", 1.0,
                             f"{g['name']} is drawn through Text "
                             f"\"{t['label']}\" near {where(t['box'])}")
                    continue
                area, ratio = _overlap(t["box"], g["box"])
                if area <= 0.02 or ratio < min_ratio:
                    continue
                if _contained(t["box"], g["box"]):
                    # Label-in-panel is fine when the panel is underneath the
                    # label or see-through; an opaque shape drawn after the
                    # label covers it.
                    if g["order"] < t["order"] or g["fill"] <= _SEE_THROUGH:
                        continue
                    note(t, g, step, "covered", 1.0,
                         f"{g['name']} is drawn on top of Text "
                         f"\"{t['label']}\" near {where(t['box'])}")
                    continue
                if g["fill"] <= _SEE_THROUGH and (
                        _contained(g["box"], t["box"])
                        or t["name"] in _BLOCK_NAMES):
                    continue  # a highlight band across a label or listing
                note(t, g, step, "straddle", ratio,
                     f"Text \"{t['label']}\" straddles the edge of "
                     f"{g['name']} ({ratio:.0%}) near {where(t['box'])}")

    def longest_run(steps: list[int]) -> int:
        best = cur = 1
        for x, y in zip(steps, steps[1:]):
            cur = cur + 1 if y == x + 1 else 1
            best = max(best, cur)
        return best

    judged: list[tuple[str, bool, int]] = []
    for rec in pairs.values():
        steps = sorted(set(rec["steps"]))
        span = longest_run(steps)
        at_end = steps[-1] == final
        persistent = span >= _PERSIST_STEPS or at_end
        kind = rec["kind"]
        if kind == "touch":
            blocking = span > _PERSIST_STEPS or (at_end and span >= _PERSIST_STEPS)
        elif kind in ("line", "covered"):
            blocking = persistent
        else:  # overlap / straddle
            blocking = persistent and rec["worst"] >= block_ratio
        label = ("measured overlap" if kind in ("overlap", "covered", "straddle")
                 else "measured collision")
        judged.append((
            f"{label}: {rec['desc']}, on screen for {span} beat(s) "
            f"(steps {steps[0]}-{steps[-1]})",
            blocking, span,
        ))

    judged.sort(key=lambda f: (not f[1], -f[2]))
    findings = zone + [(issue, blocking) for issue, blocking, _span in judged]
    findings.sort(key=lambda f: not f[1])
    return findings[:max_findings]
