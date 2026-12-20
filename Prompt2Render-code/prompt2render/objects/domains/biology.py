"""Biology domain: cell/DNA diagrams, and a liver disease-progression system.

The liver system (``Liver`` plus five supporting cell/tissue primitives) is
the first organ built on this domain. Its shared geometry helpers
(``_smooth_closed_curve``, the seeded-jitter-with-fixed-topology pattern in
``_liver_silhouette_points``) are deliberately written to be reusable by a
future organ (heart, kidney, brain, ...) added the same way: a seeded point
generator feeding the one shared closed-curve builder. See
``docs/EXTENSIBILITY.md`` section 12 for the full worked-example writeup.
"""
from __future__ import annotations

import math

from ..base import ObjectAdapter, ScientificAccuracy
from ..registry import ParamSpec, register


@register(
    "Cell",
    domain="biology",
    description="A schematic animal-cell diagram: membrane, nucleus, and a few organelles.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("radius", "float", 2.0, "Cell membrane radius in scene units."),
        ParamSpec("organelles", "int", 5, "Number of small organelle dots (budget-capped)."),
        ParamSpec("seed", "int", 0, "Deterministic organelle placement seed."),
    ),
    budget_param="organelles",
)
class Cell(ObjectAdapter):
    def estimate_complexity(self) -> int:
        return 2 + int(self.params.get("organelles", 5))

    def create(self):
        from manim import Circle, VGroup

        from ..cinematic import seeded_random

        radius = float(self.params.get("radius", 2.0))
        organelles = max(0, int(self.params.get("organelles", 5)))
        seed = self.params.get("seed", 0)

        membrane = Circle(radius=radius, color="#3fb950", fill_color="#0d1117", fill_opacity=1.0)
        nucleus = Circle(radius=radius * 0.32, color="#a371f7", fill_color="#a371f7", fill_opacity=0.5)
        group = VGroup(membrane, nucleus)

        rng = seeded_random(seed)
        for _ in range(organelles):
            angle = rng.uniform(0, 2 * math.pi)
            r = rng.uniform(radius * 0.45, radius * 0.85)
            organelle = Circle(radius=radius * 0.09, color="#d29922", fill_color="#d29922", fill_opacity=0.7)
            organelle.move_to([r * math.cos(angle), r * math.sin(angle), 0])
            group.add(organelle)
        return group


@register(
    "DNAHelix",
    domain="biology",
    description="A schematic double-helix ladder diagram.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("rungs", "int", 10, "Number of base-pair rungs (budget-capped)."),
        ParamSpec("height", "float", 6.0, "Total helix height in scene units."),
        ParamSpec("color_a", "str", "#58a6ff", "First strand color (hex)."),
        ParamSpec("color_b", "str", "#f85149", "Second strand color (hex)."),
    ),
    budget_param="rungs",
)
class DNAHelix(ObjectAdapter):
    def estimate_complexity(self) -> int:
        return int(self.params.get("rungs", 10)) * 3

    def create(self):
        from manim import Dot, Line, VGroup

        rungs = max(2, int(self.params.get("rungs", 10)))
        height = float(self.params.get("height", 6.0))
        color_a = self.params.get("color_a", "#58a6ff")
        color_b = self.params.get("color_b", "#f85149")
        width = 1.0
        turns = 2.0

        group = VGroup()
        prev_a = prev_b = None
        for i in range(rungs):
            t = i / (rungs - 1)
            y = -height / 2 + t * height
            angle = t * turns * 2 * math.pi
            xa = width * math.cos(angle)
            xb = width * math.cos(angle + math.pi)
            a = Dot([xa, y, 0], radius=0.06, color=color_a)
            b = Dot([xb, y, 0], radius=0.06, color=color_b)
            group.add(a, b, Line([xa, y, 0], [xb, y, 0], color="#8b949e", stroke_opacity=0.4))
            if prev_a is not None:
                group.add(Line(prev_a, [xa, y, 0], color=color_a))
                group.add(Line(prev_b, [xb, y, 0], color=color_b))
            prev_a, prev_b = [xa, y, 0], [xb, y, 0]
        return group


# --------------------------------------------------------- liver system ----
#
# Shared, seeded, side-effect-free geometry helpers. None of these touch
# manim at module scope (imported lazily inside each function, per the
# ObjectAdapter convention) so `prompt2render.objects` stays importable
# without manim installed. Kept private (leading underscore) since only
# `Liver` and the five primitive adapters below call them directly -- never
# through a recursive `build_object()`, which would double-clamp budgets and
# spam diagnostics for what are internal sub-elements of one object.


def _angular_distance(a: float, b: float) -> float:
    """Shortest distance between two angles (radians), wrapped to [0, pi]."""
    d = abs(a - b) % (2 * math.pi)
    return min(d, 2 * math.pi - d)


_LIVER_SILHOUETTE_POINTS = 28


def _liver_base_jitter(seed: int, n: int = _LIVER_SILHOUETTE_POINTS) -> list[float]:
    """``n`` deterministic raw offsets in [-1, 1], a function of ``seed`` only.

    Kept separate from ``_liver_silhouette_points``'s ``roughness`` scaling on
    purpose: point *i*'s raw draw never changes across disease stages for the
    same seed, only how far it's allowed to move. That is what keeps a
    Transform between two stages a smooth morph instead of a jump.
    """
    from ..cinematic import seeded_random

    rng = seeded_random(seed)
    return [rng.uniform(-1.0, 1.0) for _ in range(n)]


def _liver_silhouette_points(
    seed: int, roughness: float, n: int = _LIVER_SILHOUETTE_POINTS
) -> list[tuple[float, float]]:
    """A liver-shaped (not blob-shaped) closed outline: an asymmetric taper
    (a larger right lobe, tapering left lobe) plus one fixed anatomical notch
    (porta hepatis), plus per-point radius jitter scaled by ``roughness``
    (0 = a smooth healthy capsule, 1 = a nodular/irregular cirrhotic capsule
    -- disease severity is legible in the outline itself, not just its fill
    color). Same point count and topology for every stage/seed -- see
    ``_liver_base_jitter``.
    """
    jitters = _liver_base_jitter(seed, n)
    rx, ry = 2.6, 1.65
    notch_angle = math.radians(205)
    notch_depth = 0.22
    points: list[tuple[float, float]] = []
    for i, raw in enumerate(jitters):
        theta = 2 * math.pi * i / n
        taper = 1.0 + 0.32 * math.cos(theta - math.radians(20))
        jitter_amount = 0.02 + 0.20 * max(0.0, min(1.0, roughness))
        r_mult = taper * (1.0 + raw * jitter_amount)
        notch = notch_depth * math.exp(-(_angular_distance(theta, notch_angle) ** 2) / (2 * 0.3**2))
        r_mult *= 1.0 - notch
        points.append((rx * r_mult * math.cos(theta), ry * r_mult * math.sin(theta)))
    return points


def _smooth_closed_curve(points_2d, *, color, fill_color=None, fill_opacity=0.0, stroke_width=2.0):
    """A closed, smoothly-interpolated VMobject through 2D points.

    Not liver-specific: any future organ silhouette should build its outline
    the same way -- a seeded point-generator function (like
    ``_liver_silhouette_points``) feeding this one shared curve-builder.
    """
    from manim import VMobject

    pts3d = [(x, y, 0.0) for x, y in points_2d]
    pts3d.append(pts3d[0])
    shape = VMobject(color=color, fill_color=fill_color or color, fill_opacity=fill_opacity, stroke_width=stroke_width)
    shape.set_points_smoothly(pts3d)
    return shape


def _lipid_droplet(center: tuple[float, float], radius: float, color: str = "#f2cc60"):
    """A single pale lipid (fat) vacuole glyph."""
    from manim import Circle

    return Circle(radius=radius, color=color, fill_color=color, fill_opacity=0.55, stroke_width=0.5).move_to(
        (center[0], center[1], 0.0)
    )


def _collagen_strand(start, end, jaggedness: float, seed: int, n_segments: int = 5, color: str = "#8a7050"):
    """A jagged, sharp-cornered path -- collagen/scar tissue reads as stiff
    and angular, deliberately contrasting with ``_smooth_closed_curve``'s
    smooth outline."""
    from manim import VMobject

    from ..cinematic import seeded_random

    rng = seeded_random(seed)
    pts = []
    for i in range(n_segments + 1):
        t = i / n_segments
        x = start[0] + (end[0] - start[0]) * t
        y = start[1] + (end[1] - start[1]) * t
        if 0 < i < n_segments:
            x += rng.uniform(-jaggedness, jaggedness)
            y += rng.uniform(-jaggedness, jaggedness)
        pts.append((x, y, 0.0))
    path = VMobject(color=color, stroke_width=2.5)
    path.set_points_as_corners(pts)
    return path


def _nodule_cluster(center: tuple[float, float], radius: float, count: int, seed: int, color: str = "#6b4a3a"):
    """A scatter of small irregular circles -- regenerative nodules."""
    from manim import Circle, VGroup

    from ..cinematic import seeded_random

    rng = seeded_random(seed)
    group = VGroup()
    for _ in range(max(0, count)):
        angle = rng.uniform(0, 2 * math.pi)
        r = rng.uniform(0, radius * 0.6)
        nr = rng.uniform(radius * 0.15, radius * 0.35)
        x, y = center[0] + r * math.cos(angle), center[1] + r * math.sin(angle)
        group.add(Circle(radius=nr, color=color, fill_color=color, fill_opacity=0.5, stroke_width=1).move_to((x, y, 0.0)))
    return group


def _vessel_path(start, end, jaggedness: float, seed: int, interrupted: bool = False, color: str = "#c23b3b"):
    """A blood-vessel path: a straight ``Line`` when ``jaggedness`` is ~0
    (healthy), a jagged path when distorted (fibrotic+), split into two
    disjoint segments with a visible gap when ``interrupted=True`` (disrupted
    flow -- cirrhosis and beyond)."""
    from manim import Line, VGroup, VMobject

    from ..cinematic import seeded_random

    s3 = (start[0], start[1], 0.0)
    e3 = (end[0], end[1], 0.0)

    if jaggedness <= 1e-6 and not interrupted:
        return Line(s3, e3, color=color, stroke_width=2.5)

    rng = seeded_random(seed)
    n = 6
    pts = []
    for i in range(n + 1):
        t = i / n
        x = start[0] + (end[0] - start[0]) * t + (rng.uniform(-jaggedness, jaggedness) if 0 < i < n else 0.0)
        y = start[1] + (end[1] - start[1]) * t + (rng.uniform(-jaggedness, jaggedness) if 0 < i < n else 0.0)
        pts.append((x, y, 0.0))

    if not interrupted:
        path = VMobject(color=color, stroke_width=2.5)
        path.set_points_as_corners(pts)
        return path

    mid = n // 2
    seg_a = VMobject(color=color, stroke_width=2.5)
    seg_a.set_points_as_corners(pts[: mid])
    seg_b = VMobject(color=color, stroke_width=2.5)
    seg_b.set_points_as_corners(pts[mid + 1 :])
    return VGroup(seg_a, seg_b)


def _feature_positions(count: int, seed: int, spread: float) -> list[tuple[float, float]]:
    """``count`` deterministic (x, y) points scattered inside an ellipse of
    half-width ``spread`` (sqrt-radius sampling for a uniform-area scatter,
    not a center-biased one)."""
    from ..cinematic import seeded_random

    rng = seeded_random(seed)
    positions = []
    for _ in range(max(0, count)):
        angle = rng.uniform(0, 2 * math.pi)
        r = math.sqrt(rng.uniform(0.0, 1.0))
        positions.append((spread * r * math.cos(angle), spread * 0.55 * r * math.sin(angle)))
    return positions


def _strand_endpoints(count: int, seed: int, width: float) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """``count`` short (start, end) segment pairs scattered inside the liver
    silhouette, at random position and orientation -- collagen-strand
    placement."""
    from ..cinematic import seeded_random

    rng = seeded_random(seed)
    scale = width / 5.2
    spread = width * 0.32
    endpoints = []
    for _ in range(max(0, count)):
        cx = rng.uniform(-spread, spread)
        cy = rng.uniform(-spread * 0.55, spread * 0.55)
        angle = rng.uniform(0, math.pi)
        length = rng.uniform(0.25, 0.55) * scale
        dx, dy = length * math.cos(angle), length * math.sin(angle)
        endpoints.append(((cx - dx, cy - dy), (cx + dx, cy + dy)))
    return endpoints


def _vessel_endpoints(count: int, seed: int, width: float) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """``count`` (start, end) pairs radiating outward from near the porta
    hepatis toward the capsule, evenly spread in angle plus jitter."""
    from ..cinematic import seeded_random

    rng = seeded_random(seed)
    scale = width / 5.2
    endpoints = []
    for i in range(max(0, count)):
        angle = (2 * math.pi * i / max(1, count)) + rng.uniform(-0.3, 0.3)
        inner_r = 0.15 * scale
        outer_r = rng.uniform(1.6, 2.1) * scale
        start = (inner_r * math.cos(angle), inner_r * 0.6 * math.sin(angle))
        end = (outer_r * math.cos(angle), outer_r * 0.6 * math.sin(angle))
        endpoints.append((start, end))
    return endpoints


#: Single source of truth for every disease-stage's defaults. Extend this
#: table to add another liver disease state -- no other code needs to change,
#: since `Liver.validate()` and `Liver.create()` both read it directly.
_LIVER_STAGES: dict[str, dict] = {
    "healthy": dict(
        color="#a8503a", damage_level=0.0, droplet_multiplier=0.0,
        fibrosis_density=0.0, inflammation_intensity=0.0,
        nodules_active=False, vessel_density=3,
    ),
    "fatty": dict(
        color="#b8763f", damage_level=0.2, droplet_multiplier=1.3,
        fibrosis_density=0.0, inflammation_intensity=0.05,
        nodules_active=False, vessel_density=3,
    ),
    "inflamed": dict(
        color="#a8562f", damage_level=0.4, droplet_multiplier=1.0,
        fibrosis_density=0.15, inflammation_intensity=0.65,
        nodules_active=False, vessel_density=3,
    ),
    "fibrotic": dict(
        color="#8a5a3f", damage_level=0.6, droplet_multiplier=0.65,
        fibrosis_density=0.55, inflammation_intensity=0.45,
        nodules_active=False, vessel_density=4,
    ),
    "cirrhotic": dict(
        color="#6b4a3a", damage_level=0.8, droplet_multiplier=0.35,
        fibrosis_density=0.85, inflammation_intensity=0.25,
        nodules_active=True, vessel_density=5,
    ),
    "decompensated": dict(
        color="#584038", damage_level=1.0, droplet_multiplier=0.2,
        fibrosis_density=1.0, inflammation_intensity=0.15,
        nodules_active=True, vessel_density=6,
    ),
}


@register(
    "Liver",
    domain="biology",
    description=(
        "A procedural liver silhouette across named disease-progression stages "
        "(healthy, fatty, inflamed, fibrotic, cirrhotic, decompensated). "
        "Illustrative only, not a diagnostic tool -- real progression is not "
        "inevitable and has multiple causes and rates."
    ),
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("stage", "str", "healthy", f"One of: {', '.join(sorted(_LIVER_STAGES))}. Sets every layer's defaults."),
        ParamSpec("damage_level", "float", -1.0, "0..1 overall severity / silhouette irregularity; -1 derives from stage."),
        ParamSpec("fibrosis_density", "float", -1.0, "0..1 collagen-strand density; -1 derives from stage."),
        ParamSpec("inflammation_intensity", "float", -1.0, "0..1 inflammatory-flare density; -1 derives from stage."),
        ParamSpec("vessel_density", "int", -1, "0..6 visible blood-vessel paths; -1 derives from stage."),
        ParamSpec("droplet_count", "int", 12, "Base lipid-droplet count (budget-capped); scaled by the stage's fat-accumulation activity."),
        ParamSpec("tissue_color", "str", "", "Optional hex override for the base tissue color; empty uses the stage preset's color."),
        ParamSpec("width", "float", 5.2, "Overall liver silhouette width in scene units."),
        ParamSpec("seed", "int", 0, "Deterministic seed for silhouette jitter and every sub-feature's placement."),
    ),
    budget_param="droplet_count",
)
class Liver(ObjectAdapter):
    def validate(self) -> list[str]:
        errors: list[str] = []
        stage = self.params.get("stage", "healthy")
        if stage not in _LIVER_STAGES:
            errors.append(f"stage must be one of {sorted(_LIVER_STAGES)}, got {stage!r}")

        for key in ("damage_level", "fibrosis_density", "inflammation_intensity"):
            raw = self.params.get(key, -1.0)
            try:
                value = float(raw)
            except (TypeError, ValueError):
                errors.append(f"{key} must be a number, got {raw!r}")
                continue
            if value != -1.0 and not (0.0 <= value <= 1.0):
                errors.append(f"{key} must be in [0, 1] (or -1 to derive from stage), got {value!r}")

        raw_vessels = self.params.get("vessel_density", -1)
        try:
            vessel_density = int(raw_vessels)
        except (TypeError, ValueError):
            errors.append(f"vessel_density must be an integer, got {raw_vessels!r}")
        else:
            if vessel_density != -1 and not (0 <= vessel_density <= 6):
                errors.append(f"vessel_density must be in [0, 6] (or -1 to derive from stage), got {vessel_density!r}")

        raw_droplets = self.params.get("droplet_count", 12)
        try:
            if int(raw_droplets) < 0:
                errors.append(f"droplet_count must be non-negative, got {raw_droplets!r}")
        except (TypeError, ValueError):
            errors.append(f"droplet_count must be an integer, got {raw_droplets!r}")

        return errors

    def _resolved(self) -> dict:
        stage = self.params.get("stage", "healthy")
        preset = _LIVER_STAGES.get(stage, _LIVER_STAGES["healthy"])

        def _derive(key: str) -> float:
            raw = self.params.get(key, -1.0)
            try:
                value = float(raw)
            except (TypeError, ValueError):
                value = -1.0
            return preset[key] if value < 0 else value

        damage = _derive("damage_level")
        fibrosis = _derive("fibrosis_density")
        inflammation = _derive("inflammation_intensity")

        raw_vessels = self.params.get("vessel_density", -1)
        try:
            vessel_raw = int(raw_vessels)
        except (TypeError, ValueError):
            vessel_raw = -1
        vessels = preset["vessel_density"] if vessel_raw < 0 else vessel_raw

        return dict(preset=preset, damage=damage, fibrosis=fibrosis, inflammation=inflammation, vessels=vessels)

    def estimate_complexity(self) -> int:
        r = self._resolved()
        preset = r["preset"]
        droplet_count = round(max(0, int(self.params.get("droplet_count", 12))) * preset["droplet_multiplier"])
        n_strands = round(2 + 18 * r["fibrosis"]) if r["fibrosis"] > 0 else 0
        n_nodules = round(30 * r["damage"]) if preset["nodules_active"] else 0
        return 1 + droplet_count + round(12 * r["inflammation"]) + n_strands + n_nodules + r["vessels"]

    def create(self):
        from manim import VGroup

        r = self._resolved()
        preset = r["preset"]
        damage, fibrosis, inflammation, vessels = r["damage"], r["fibrosis"], r["inflammation"], r["vessels"]
        seed = int(self.params.get("seed", 0))
        color = self.params.get("tissue_color") or preset["color"]
        width = float(self.params.get("width", 5.2))
        scale = width / 5.2

        silhouette_pts = [(x * scale, y * scale) for x, y in _liver_silhouette_points(seed, damage)]
        silhouette = _smooth_closed_curve(silhouette_pts, color=color, fill_opacity=0.92, stroke_width=2.0)
        group = VGroup(silhouette)

        droplet_count = round(max(0, int(self.params.get("droplet_count", 12))) * preset["droplet_multiplier"])
        droplets = VGroup(
            *[_lipid_droplet(pt, 0.08 * scale) for pt in _feature_positions(droplet_count, seed + 1, width * 0.32)]
        )
        group.add(droplets)

        n_flares = round(12 * inflammation)
        flares = VGroup(
            *[
                _lipid_droplet(pt, 0.05 * scale, color="#d9723a")
                for pt in _feature_positions(n_flares, seed + 2, width * 0.28)
            ]
        )
        group.add(flares)

        n_strands = round(2 + 18 * fibrosis) if fibrosis > 0 else 0
        strands = VGroup(
            *[
                _collagen_strand(a, b, 0.12 + 0.1 * fibrosis, seed + 3 + i)
                for i, (a, b) in enumerate(_strand_endpoints(n_strands, seed + 3, width))
            ]
        )
        group.add(strands)

        nodule_count = round(30 * damage) if preset["nodules_active"] else 0
        nodules = _nodule_cluster((0.0, 0.0), width * 0.3, nodule_count, seed + 4)
        group.add(nodules)

        jag = damage * 0.35
        interrupted = damage >= 0.8
        vessel_group = VGroup(
            *[
                _vessel_path(a, b, jag, seed + 5 + i, interrupted=interrupted)
                for i, (a, b) in enumerate(_vessel_endpoints(vessels, seed + 5, width))
            ]
        )
        group.add(vessel_group)

        return group


@register(
    "Hepatocyte",
    domain="biology",
    description="A single hepatocyte glyph (hexagonal cell body, optional nucleus) -- the liver's main functional cell type.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("radius", "float", 0.4, "Cell body radius in scene units."),
        ParamSpec("color", "str", "#a8503a", "Cell body color (hex)."),
        ParamSpec("nucleus", "bool", True, "Whether to draw a small nucleus."),
    ),
)
class Hepatocyte(ObjectAdapter):
    def validate(self) -> list[str]:
        radius = self.params.get("radius", 0.4)
        try:
            if float(radius) <= 0:
                return [f"radius must be positive, got {radius!r}"]
        except (TypeError, ValueError):
            return [f"radius must be a number, got {radius!r}"]
        return []

    def create(self):
        from manim import Circle, RegularPolygon, VGroup

        radius = float(self.params.get("radius", 0.4))
        color = self.params.get("color", "#a8503a")
        body = RegularPolygon(n=6, radius=radius, color=color, fill_color=color, fill_opacity=0.85, stroke_width=1.5)
        group = VGroup(body)
        if self.params.get("nucleus", True):
            nucleus = Circle(radius=radius * 0.32, color="#3a2a20", fill_color="#3a2a20", fill_opacity=0.8, stroke_width=0)
            group.add(nucleus)
        return group


@register(
    "LipidDroplet",
    domain="biology",
    description="A single lipid (fat) vacuole glyph, as accumulates inside hepatocytes during steatosis.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("radius", "float", 0.15, "Droplet radius in scene units."),
        ParamSpec("color", "str", "#f2cc60", "Droplet color (hex)."),
    ),
)
class LipidDroplet(ObjectAdapter):
    def validate(self) -> list[str]:
        radius = self.params.get("radius", 0.15)
        try:
            if float(radius) <= 0:
                return [f"radius must be positive, got {radius!r}"]
        except (TypeError, ValueError):
            return [f"radius must be a number, got {radius!r}"]
        return []

    def create(self):
        radius = float(self.params.get("radius", 0.15))
        color = self.params.get("color", "#f2cc60")
        return _lipid_droplet((0.0, 0.0), radius, color)


@register(
    "StellateCell",
    domain="biology",
    description=(
        "A hepatic stellate cell -- quiescent (fat-storing) by default, or "
        "'activated' (myofibroblast-like, collagen-producing) when driving fibrosis."
    ),
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("radius", "float", 0.25, "Cell body radius in scene units."),
        ParamSpec("activated", "bool", False, "Quiescent (False) vs. activated/myofibroblast-like (True)."),
        ParamSpec("color", "str", "", "Optional hex color override."),
    ),
)
class StellateCell(ObjectAdapter):
    def validate(self) -> list[str]:
        radius = self.params.get("radius", 0.25)
        try:
            if float(radius) <= 0:
                return [f"radius must be positive, got {radius!r}"]
        except (TypeError, ValueError):
            return [f"radius must be a number, got {radius!r}"]
        return []

    def create(self):
        from manim import Ellipse, VMobject

        radius = float(self.params.get("radius", 0.25))
        activated = bool(self.params.get("activated", False))

        if activated:
            color = self.params.get("color") or "#c96a3f"
            n_spikes = 7
            pts = []
            for i in range(n_spikes * 2):
                angle = math.pi * i / n_spikes
                r = radius * (1.0 if i % 2 == 0 else 0.45)
                pts.append((r * math.cos(angle), r * math.sin(angle), 0.0))
            pts.append(pts[0])
            shape = VMobject(color=color, fill_color=color, fill_opacity=0.7, stroke_width=1.0)
            shape.set_points_as_corners(pts)
            return shape

        color = self.params.get("color") or "#c9a86a"
        return Ellipse(width=radius * 2.2, height=radius * 1.3, color=color, fill_color=color, fill_opacity=0.55, stroke_width=1.0)


@register(
    "CollagenStrand",
    domain="biology",
    description="A single jagged collagen/scar-tissue strand between two points, as deposited during fibrosis.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("start", "tuple", (-1.0, 0.0), "Strand start point (x, y)."),
        ParamSpec("end", "tuple", (1.0, 0.0), "Strand end point (x, y)."),
        ParamSpec("jaggedness", "float", 0.15, "Random perpendicular displacement of interior points."),
        ParamSpec("seed", "int", 0, "Deterministic placement seed."),
    ),
)
class CollagenStrand(ObjectAdapter):
    def validate(self) -> list[str]:
        jaggedness = self.params.get("jaggedness", 0.15)
        try:
            if float(jaggedness) < 0:
                return [f"jaggedness must be non-negative, got {jaggedness!r}"]
        except (TypeError, ValueError):
            return [f"jaggedness must be a number, got {jaggedness!r}"]
        return []

    def create(self):
        start = tuple(self.params.get("start", (-1.0, 0.0)))
        end = tuple(self.params.get("end", (1.0, 0.0)))
        jaggedness = float(self.params.get("jaggedness", 0.15))
        seed = self.params.get("seed", 0)
        return _collagen_strand(start, end, jaggedness, seed)


@register(
    "BloodVessel",
    domain="biology",
    description=(
        "A single blood-vessel path between two points -- straight when healthy, "
        "jagged and optionally interrupted when disease has disrupted flow."
    ),
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("start", "tuple", (-2.0, 0.0), "Vessel start point (x, y)."),
        ParamSpec("end", "tuple", (2.0, 0.0), "Vessel end point (x, y)."),
        ParamSpec("jaggedness", "float", 0.0, "Path distortion; 0 = a straight healthy vessel."),
        ParamSpec("interrupted", "bool", False, "Whether the path is split into two disjoint segments (disrupted flow)."),
        ParamSpec("seed", "int", 0, "Deterministic placement seed."),
    ),
)
class BloodVessel(ObjectAdapter):
    def validate(self) -> list[str]:
        jaggedness = self.params.get("jaggedness", 0.0)
        try:
            if float(jaggedness) < 0:
                return [f"jaggedness must be non-negative, got {jaggedness!r}"]
        except (TypeError, ValueError):
            return [f"jaggedness must be a number, got {jaggedness!r}"]
        return []

    def create(self):
        start = tuple(self.params.get("start", (-2.0, 0.0)))
        end = tuple(self.params.get("end", (2.0, 0.0)))
        jaggedness = float(self.params.get("jaggedness", 0.0))
        interrupted = bool(self.params.get("interrupted", False))
        seed = self.params.get("seed", 0)
        return _vessel_path(start, end, jaggedness, seed, interrupted=interrupted)
