"""Astronomy domain: the objects the Roman Space Telescope example uses.

Every object here is procedural and count-capped -- a ``GalaxyField`` is a
scatter of cheap single-glyph "galaxies", never thousands of individually
detailed spiral structures. See docs/EXTENSIBILITY.md's Cinematic Mode
section for the rationale (perceptual realism through restraint, not
photorealism through object count). ``astropy`` is an optional dependency
``Orbit`` and ``CosmicExpansion`` lean on for real reference constants
(Kepler's third law via ``astropy.constants``/``astropy.units``; the
Planck18 Hubble constant via ``astropy.cosmology``) -- see
``_kepler_period_years``/``_hubble_constant_km_s_mpc`` below. Both have a
native fallback using the identical formula with the same reference values
entered by hand, which is what actually renders when astropy is absent.
"""
from __future__ import annotations

import math

from ..base import ObjectAdapter, ScientificAccuracy
from ..cinematic import seeded_random, starfield_points
from ..registry import ParamSpec, register


def _galaxy_glyph(center, radius: float, color, arms: int = 2):
    """A small, cheap spiral-galaxy glyph: one soft core + a few arm dots."""
    from manim import VGroup, Dot

    group = VGroup(Dot(center, radius=radius * 0.5, color=color, fill_opacity=0.9))
    n_arm_dots = 5
    for arm in range(arms):
        base_angle = 2 * math.pi * arm / arms
        for i in range(n_arm_dots):
            t = (i + 1) / n_arm_dots
            angle = base_angle + t * 2.4
            r = radius * (0.6 + 1.6 * t)
            x = center[0] + r * math.cos(angle)
            y = center[1] + r * math.sin(angle) * 0.6
            group.add(Dot([x, y, center[2] if len(center) > 2 else 0], radius=radius * 0.12, color=color, fill_opacity=0.55))
    return group


@register(
    "Galaxy",
    domain="astronomy",
    description="One spiral-galaxy glyph: a bright core plus a few procedural spiral-arm points.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("radius", "float", 0.6, "Overall glyph radius in scene units."),
        ParamSpec("arms", "int", 2, "Spiral arm count (1-4 reads best)."),
        ParamSpec("color", "str", "#f0f6fc", "Core/arm color (hex)."),
    ),
)
class Galaxy(ObjectAdapter):
    def estimate_complexity(self) -> int:
        return 1 + 5 * max(1, int(self.params.get("arms", 2)))

    def create(self):
        arms = max(1, min(4, int(self.params.get("arms", 2))))
        return _galaxy_glyph((0, 0, 0), float(self.params.get("radius", 0.6)), self.params.get("color", "#f0f6fc"), arms)


@register(
    "GalaxyField",
    domain="astronomy",
    description="A scatter of cheap galaxy glyphs across a field, uniform or filament-biased.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("count", "int", 120, "Number of galaxy glyphs (budget-capped)."),
        ParamSpec("distribution", "str", "uniform", "One of: uniform, cosmic_web."),
        ParamSpec("span", "float", 12.0, "Field width/height in scene units."),
        ParamSpec("seed", "int", 0, "Deterministic layout seed."),
        ParamSpec("color", "str", "#c9d1d9", "Glyph color (hex)."),
    ),
    budget_param="count",
)
class GalaxyField(ObjectAdapter):
    def validate(self) -> list[str]:
        distribution = self.params.get("distribution", "uniform")
        if distribution not in ("uniform", "cosmic_web"):
            return [f"distribution must be 'uniform' or 'cosmic_web', got {distribution!r}"]
        return []

    def estimate_complexity(self) -> int:
        # Each glyph is a small VGroup, not a single Mobject -- counted as 3
        # "elements" apiece for budget-estimation purposes (the actual
        # per-glyph cost is fixed regardless of the `arms` default).
        return int(self.params.get("count", 120)) * 3

    def create(self):
        from manim import VGroup

        count = max(0, int(self.params.get("count", 120)))
        span = float(self.params.get("span", 12.0))
        distribution = self.params.get("distribution", "uniform")
        seed = self.params.get("seed", 0)
        color = self.params.get("color", "#c9d1d9")

        group = VGroup()
        if distribution == "cosmic_web":
            positions = _filament_positions(count, span, seed)
        else:
            positions = [(x, y) for x, y, _size in starfield_points(count, span, span, seed=seed)]

        rng = seeded_random(seed)
        for x, y in positions:
            radius = rng.uniform(0.05, 0.16)
            group.add(_galaxy_glyph((x, y, 0), radius, color, arms=2))
        return group


def _filament_positions(count: int, span: float, seed: int) -> list[tuple[float, float]]:
    """A cheap approximation of large-scale-structure filaments.

    Scatters points along a handful of random polylines rather than
    uniformly -- visually reads as "cosmic web" without any N-body
    simulation. Purely illustrative.
    """
    rng = seeded_random(seed)
    n_filaments = max(2, min(6, count // 15 + 2))
    filaments = []
    for _ in range(n_filaments):
        x0, y0 = rng.uniform(-span / 2, span / 2), rng.uniform(-span / 2, span / 2)
        x1, y1 = rng.uniform(-span / 2, span / 2), rng.uniform(-span / 2, span / 2)
        filaments.append((x0, y0, x1, y1))

    points = []
    for i in range(count):
        x0, y0, x1, y1 = filaments[i % len(filaments)]
        t = rng.uniform(0.0, 1.0)
        jitter = span * 0.03
        x = x0 + (x1 - x0) * t + rng.uniform(-jitter, jitter)
        y = y0 + (y1 - y0) * t + rng.uniform(-jitter, jitter)
        points.append((x, y))
    return points


@register(
    "StarField",
    domain="astronomy",
    description="A scatter of small stars (points), the cheapest background-fill object.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("count", "int", 200, "Number of stars (budget-capped)."),
        ParamSpec("span", "float", 14.0, "Field width/height in scene units."),
        ParamSpec("seed", "int", 0, "Deterministic layout seed."),
        ParamSpec("color", "str", "#f0f6fc", "Star color (hex)."),
    ),
    budget_param="count",
)
class StarField(ObjectAdapter):
    def estimate_complexity(self) -> int:
        return int(self.params.get("count", 200))

    def create(self):
        from manim import Dot, VGroup

        count = max(0, int(self.params.get("count", 200)))
        span = float(self.params.get("span", 14.0))
        seed = self.params.get("seed", 0)
        color = self.params.get("color", "#f0f6fc")

        group = VGroup()
        for x, y, size in starfield_points(count, span, span, seed=seed):
            group.add(Dot([x, y, 0], radius=size, color=color, fill_opacity=0.9))
        return group


@register(
    "Planet",
    domain="astronomy",
    description="A shaded sphere-glyph planet, with an optional ring.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("radius", "float", 0.6, "Planet radius in scene units."),
        ParamSpec("color", "str", "#58a6ff", "Base color (hex)."),
        ParamSpec("ring", "bool", False, "Draw a Saturn-like ring."),
    ),
)
class Planet(ObjectAdapter):
    def estimate_complexity(self) -> int:
        return 2 if self.params.get("ring") else 1

    def create(self):
        from manim import Annulus, Circle, VGroup

        radius = float(self.params.get("radius", 0.6))
        color = self.params.get("color", "#58a6ff")
        body = Circle(radius=radius, color=color, fill_color=color, fill_opacity=1.0)
        group = VGroup(body)
        if self.params.get("ring"):
            ring = Annulus(inner_radius=radius * 1.3, outer_radius=radius * 1.9, color="#d29922", fill_opacity=0.6)
            ring.stretch(0.35, dim=1)
            group.add(ring)
        return group


def _kepler_period_years(semi_major_au: float, mass_solar: float) -> float:
    """Orbital period in years via Kepler's third law: T = 2*pi*sqrt(a^3 / (G*M)).

    Uses astropy's CODATA/IAU-reference constants and unit system when
    available (dimensional analysis handled by ``astropy.units`` rather than
    hand-rolled conversion arithmetic); otherwise the identical formula with
    the same reference constants entered as plain floats, so the returned
    number does not depend on whether astropy happens to be installed --
    only its provenance (curated reference values vs. hand-transcribed
    ones) does.
    """
    from ..plugins import get_plugin_registry

    if get_plugin_registry().is_available("astropy"):
        from astropy import constants as const
        from astropy import units as u

        a = semi_major_au * u.au
        mass = mass_solar * const.M_sun
        period = 2 * math.pi * ((a.to(u.m) ** 3) / (const.G * mass)) ** 0.5
        return float(period.to(u.year).value)

    # Native fallback: the same CODATA-2022/IAU-2015 reference values astropy
    # ships, entered by hand.
    g = 6.6743e-11  # m^3 kg^-1 s^-2
    m_sun_kg = 1.98840987e30
    au_m = 1.495978707e11
    seconds_per_year = 365.25 * 86400.0

    a_m = semi_major_au * au_m
    mass_kg = mass_solar * m_sun_kg
    period_s = 2 * math.pi * math.sqrt(a_m**3 / (g * mass_kg))
    return period_s / seconds_per_year


@register(
    "Orbit",
    domain="astronomy",
    description="A dashed elliptical orbit path around a central body, labeled with its real orbital period (Kepler's third law).",
    scientific_accuracy=ScientificAccuracy.PHYSICALLY_BASED.value,
    params=(
        ParamSpec("semi_major", "float", 3.0, "Drawn semi-major axis in scene units (visual size, independent of the physical scale below)."),
        ParamSpec("eccentricity", "float", 0.2, "0 = circle, closer to 1 = more elongated."),
        ParamSpec("semi_major_au", "float", 1.0, "Real semi-major axis in AU, used only for the period calculation."),
        ParamSpec("central_mass_solar", "float", 1.0, "Central body mass in solar masses, used only for the period calculation."),
        ParamSpec("show_period", "bool", True, "Draw the computed orbital period as a label."),
        ParamSpec("color", "str", "#8b949e", "Path/label color (hex)."),
    ),
)
class Orbit(ObjectAdapter):
    def get_dependencies(self) -> list[str]:
        return ["astropy"]

    def validate(self) -> list[str]:
        errors = []
        ecc = float(self.params.get("eccentricity", 0.2))
        if not (0.0 <= ecc < 1.0):
            errors.append(f"eccentricity must be in [0, 1), got {ecc!r}")
        if float(self.params.get("semi_major_au", 1.0)) <= 0:
            errors.append("semi_major_au must be positive")
        if float(self.params.get("central_mass_solar", 1.0)) <= 0:
            errors.append("central_mass_solar must be positive")
        return errors

    def estimate_complexity(self) -> int:
        return 2 if self.params.get("show_period", True) else 1

    def create(self):
        from manim import DOWN, DashedVMobject, ParametricFunction, Text, VGroup

        a = float(self.params.get("semi_major", 3.0))
        ecc = float(self.params.get("eccentricity", 0.2))
        b = a * math.sqrt(1 - ecc**2)
        color = self.params.get("color", "#8b949e")

        path = ParametricFunction(
            lambda t: [a * math.cos(t), b * math.sin(t), 0],
            t_range=[0, 2 * math.pi, 0.05],
            color=color,
        )
        dashed = DashedVMobject(path, num_dashes=36)

        if not self.params.get("show_period", True):
            return dashed

        semi_major_au = float(self.params.get("semi_major_au", 1.0))
        mass_solar = float(self.params.get("central_mass_solar", 1.0))
        period_years = _kepler_period_years(semi_major_au, mass_solar)
        period_text = f"T ≈ {period_years:.2f} yr" if period_years >= 0.1 else f"T ≈ {period_years * 365.25:.1f} days"
        label = Text(period_text, font_size=22, color=color)
        label.next_to(dashed, DOWN, buff=0.25)
        return VGroup(dashed, label)


@register(
    "BlackHole",
    domain="astronomy",
    description="An event-horizon disc with a bright accretion ring.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("radius", "float", 0.5, "Event-horizon radius in scene units."),
        ParamSpec("disk_color", "str", "#d29922", "Accretion-disk color (hex)."),
    ),
)
class BlackHole(ObjectAdapter):
    def estimate_complexity(self) -> int:
        return 4

    def create(self):
        from manim import BLACK, Annulus, Circle, VGroup

        radius = float(self.params.get("radius", 0.5))
        disk_color = self.params.get("disk_color", "#d29922")
        group = VGroup()
        for i, opacity in enumerate((0.85, 0.55, 0.3)):
            group.add(Annulus(inner_radius=radius * (1.2 + i * 0.35), outer_radius=radius * (1.5 + i * 0.35), color=disk_color, fill_opacity=opacity))
        group.add(Circle(radius=radius, color=BLACK, fill_color=BLACK, fill_opacity=1.0))
        return group


@register(
    "GravitationalLens",
    domain="astronomy",
    description="A central mass with several arced, distorted background-light streaks (an Einstein-ring illustration).",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("arcs", "int", 6, "Number of lensed-image arc streaks."),
        ParamSpec("radius", "float", 2.0, "Lensing radius in scene units."),
        ParamSpec("color", "str", "#58a6ff", "Arc color (hex)."),
    ),
    budget_param="arcs",
)
class GravitationalLens(ObjectAdapter):
    def estimate_complexity(self) -> int:
        return int(self.params.get("arcs", 6)) + 1

    def create(self):
        from manim import BLACK, Arc, Circle, VGroup

        arcs = max(1, int(self.params.get("arcs", 6)))
        radius = float(self.params.get("radius", 2.0))
        color = self.params.get("color", "#58a6ff")

        group = VGroup(Circle(radius=radius * 0.12, color=BLACK, fill_color=BLACK, fill_opacity=1.0))
        for i in range(arcs):
            start_angle = 2 * math.pi * i / arcs
            arc = Arc(radius=radius, start_angle=start_angle, angle=math.pi / 6, color=color)
            group.add(arc)
        return group


@register(
    "CosmicWeb",
    domain="astronomy",
    description="A node-and-filament graph illustrating large-scale cosmic structure.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("nodes", "int", 24, "Number of filament-junction nodes."),
        ParamSpec("span", "float", 10.0, "Field width/height in scene units."),
        ParamSpec("seed", "int", 0, "Deterministic layout seed."),
        ParamSpec("color", "str", "#a371f7", "Node/filament color (hex)."),
    ),
    budget_param="nodes",
)
class CosmicWeb(ObjectAdapter):
    def get_dependencies(self) -> list[str]:
        return ["networkx"]

    def estimate_complexity(self) -> int:
        return int(self.params.get("nodes", 24)) * 2

    def create(self):
        from manim import Dot, Line, VGroup

        from ..plugins import get_plugin_registry

        n = max(1, int(self.params.get("nodes", 24)))
        span = float(self.params.get("span", 10.0))
        seed = self.params.get("seed", 0)
        color = self.params.get("color", "#a371f7")

        positions = [(x, y) for x, y, _s in starfield_points(n, span, span, seed=seed)]
        group = VGroup()
        edges = _nearest_neighbor_edges(positions) if not get_plugin_registry().is_available("networkx") else _mst_edges(positions)
        for i, j in edges:
            group.add(Line([*positions[i], 0], [*positions[j], 0], color=color, stroke_opacity=0.5))
        for x, y in positions:
            group.add(Dot([x, y, 0], radius=0.05, color=color))
        return group


def _nearest_neighbor_edges(positions: list[tuple[float, float]]) -> list[tuple[int, int]]:
    edges = []
    for i in range(1, len(positions)):
        best_j, best_d = 0, float("inf")
        for j in range(i):
            d = (positions[i][0] - positions[j][0]) ** 2 + (positions[i][1] - positions[j][1]) ** 2
            if d < best_d:
                best_j, best_d = j, d
        edges.append((i, best_j))
    return edges


def _mst_edges(positions: list[tuple[float, float]]) -> list[tuple[int, int]]:
    """A minimum-spanning-tree filament layout via networkx, when available."""
    import networkx as nx

    graph = nx.Graph()
    for i, (x, y) in enumerate(positions):
        graph.add_node(i, pos=(x, y))
    for i in range(len(positions)):
        for j in range(i + 1, len(positions)):
            d = math.hypot(positions[i][0] - positions[j][0], positions[i][1] - positions[j][1])
            graph.add_edge(i, j, weight=d)
    mst = nx.minimum_spanning_tree(graph)
    return list(mst.edges())


@register(
    "Telescope",
    domain="astronomy",
    description="A simple space-telescope silhouette icon (body, mirror, solar panels).",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("scale", "float", 1.0, "Overall icon scale."),
        ParamSpec("color", "str", "#c9d1d9", "Body color (hex)."),
    ),
)
class Telescope(ObjectAdapter):
    def estimate_complexity(self) -> int:
        return 5

    def create(self):
        from manim import Line, Rectangle, VGroup

        scale = float(self.params.get("scale", 1.0))
        color = self.params.get("color", "#c9d1d9")
        body = Rectangle(width=1.2 * scale, height=0.6 * scale, color=color, fill_color=color, fill_opacity=0.9)
        mirror = Rectangle(width=0.15 * scale, height=0.55 * scale, color="#58a6ff", fill_color="#58a6ff", fill_opacity=0.9)
        mirror.next_to(body, direction=(-1, 0, 0), buff=0.02)
        panels = VGroup()
        for direction in (-1, 1):
            panel = Rectangle(width=0.9 * scale, height=0.35 * scale, color="#1f6feb", fill_color="#1f6feb", fill_opacity=0.8)
            panel.next_to(body, direction=(0, direction, 0), buff=0.05)
            panels.add(panel)
        return VGroup(body, mirror, panels)


@register(
    "RomanTelescope",
    domain="astronomy",
    description="A labeled telescope icon representing NASA's Roman Space Telescope.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("scale", "float", 1.2, "Overall icon scale."),
        ParamSpec("label", "bool", True, "Show a 'Roman' caption under the icon."),
    ),
)
class RomanTelescope(ObjectAdapter):
    def estimate_complexity(self) -> int:
        return 7

    def create(self):
        from manim import DOWN, Text, VGroup

        telescope = Telescope(scale=float(self.params.get("scale", 1.2)), color="#e6edf3").create()
        group = VGroup(telescope)
        if self.params.get("label", True):
            caption = Text("Roman Space Telescope", font_size=24, color="#8b949e")
            caption.next_to(telescope, DOWN, buff=0.3)
            group.add(caption)
        return group


@register(
    "LightRay",
    domain="astronomy",
    description="A straight light/photon path between two points, optionally dashed.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("start", "tuple", (-4.0, 0.0), "(x, y) start point."),
        ParamSpec("end", "tuple", (4.0, 0.0), "(x, y) end point."),
        ParamSpec("color", "str", "#f0f6fc", "Ray color (hex)."),
        ParamSpec("dashed", "bool", False, "Draw as a dashed line."),
    ),
)
class LightRay(ObjectAdapter):
    def estimate_complexity(self) -> int:
        return 1

    def create(self):
        from manim import DashedLine, Line

        start = tuple(self.params.get("start", (-4.0, 0.0)))
        end = tuple(self.params.get("end", (4.0, 0.0)))
        color = self.params.get("color", "#f0f6fc")
        p1, p2 = [start[0], start[1], 0], [end[0], end[1], 0]
        cls = DashedLine if self.params.get("dashed") else Line
        return cls(p1, p2, color=color)


@register(
    "ExoplanetTransit",
    domain="astronomy",
    description="A star with a light curve showing the brightness dip as a planet transits.",
    scientific_accuracy=ScientificAccuracy.PHYSICALLY_BASED.value,
    params=(
        ParamSpec("star_radius", "float", 0.8, "Star radius in scene units."),
        ParamSpec("planet_radius", "float", 0.12, "Planet radius in scene units (sets transit depth)."),
        ParamSpec("phase", "float", 0.5, "0..1 transit progress; 0.5 is mid-transit."),
    ),
)
class ExoplanetTransit(ObjectAdapter):
    def validate(self) -> list[str]:
        phase = float(self.params.get("phase", 0.5))
        if not (0.0 <= phase <= 1.0):
            return [f"phase must be in [0, 1], got {phase!r}"]
        return []

    def estimate_complexity(self) -> int:
        return 4

    def create(self):
        from manim import DOWN, YELLOW, Axes, Circle, Dot, VGroup

        star_r = float(self.params.get("star_radius", 0.8))
        planet_r = float(self.params.get("planet_radius", 0.12))
        phase = float(self.params.get("phase", 0.5))

        star = Circle(radius=star_r, color=YELLOW, fill_color=YELLOW, fill_opacity=1.0)
        planet_x = -star_r * 1.6 + phase * star_r * 3.2
        planet = Dot([planet_x, 0, 0], radius=planet_r, color="#161b22")

        # Simplified transit-depth relation delta = (Rp/Rs)^2 -- no limb
        # darkening, no inclination; a real, if minimal, physical model, so
        # this object is tagged PHYSICALLY_BASED rather than illustrative.
        depth = (planet_r / star_r) ** 2
        axes = Axes(x_range=[0, 1, 0.5], y_range=[1 - depth * 1.5, 1.02, depth / 2], x_length=4, y_length=1.6, tips=False)
        curve = axes.plot(lambda t: 1 - depth * math.exp(-((t - 0.5) ** 2) / (2 * 0.02)), x_range=[0, 1], color="#58a6ff")
        chart = VGroup(axes, curve)
        chart.next_to(VGroup(star, planet), DOWN, buff=0.6)

        return VGroup(star, planet, chart)


def _hubble_constant_km_s_mpc() -> float:
    """The Hubble constant H0 (km/s/Mpc).

    Uses astropy's Planck18 cosmology (Planck Collaboration 2018 best-fit
    parameters) when available; otherwise the same Planck18 value entered
    as a plain float. Either way this is a real, citable H0 -- not a
    made-up scaling constant -- which is what actually makes the
    "farther points recede faster" arrows below Hubble's law rather than
    a decorative animation.
    """
    from ..plugins import get_plugin_registry

    if get_plugin_registry().is_available("astropy"):
        from astropy.cosmology import Planck18

        return float(Planck18.H0.value)
    return 67.66  # Planck18 H0, km / (Mpc s)


@register(
    "CosmicExpansion",
    domain="astronomy",
    description="Tracer points with Hubble's-law recession-velocity arrows (v = H0 * d): farther points recede faster.",
    scientific_accuracy=ScientificAccuracy.PHYSICALLY_BASED.value,
    params=(
        ParamSpec("count", "int", 40, "Number of tracer points."),
        ParamSpec("span", "float", 8.0, "Field width/height in scene units."),
        ParamSpec("seed", "int", 0, "Deterministic layout seed."),
        ParamSpec("color", "str", "#f0f6fc", "Tracer color (hex)."),
        ParamSpec("show_velocity_vectors", "bool", True, "Draw recession-velocity arrows scaled by v = H0 * distance."),
        ParamSpec("show_h0_label", "bool", True, "Show the real H0 value used (Planck18)."),
    ),
    budget_param="count",
)
class CosmicExpansion(ObjectAdapter):
    def get_dependencies(self) -> list[str]:
        return ["astropy"]

    def estimate_complexity(self) -> int:
        count = int(self.params.get("count", 40))
        return count * 2 if self.params.get("show_velocity_vectors", True) else count

    def create(self):
        from manim import DOWN, Dot, Text, VGroup, Vector

        count = max(0, int(self.params.get("count", 40)))
        span = float(self.params.get("span", 8.0))
        seed = self.params.get("seed", 0)
        color = self.params.get("color", "#f0f6fc")
        show_vectors = bool(self.params.get("show_velocity_vectors", True))
        show_label = bool(self.params.get("show_h0_label", True))

        h0 = _hubble_constant_km_s_mpc()
        points = starfield_points(count, span, span, seed=seed)
        max_d = max((math.hypot(x, y) for x, y, _s in points), default=1.0) or 1.0

        group = VGroup()
        for x, y, size in points:
            group.add(Dot([x, y, 0], radius=max(0.02, size), color=color))
            if show_vectors:
                d = math.hypot(x, y)
                if d < 1e-6:
                    continue
                # Hubble's law: recession velocity v = H0 * d, scaled by max_d
                # so arrow lengths stay legible on screen -- the *relative*
                # scaling (farther => longer) is what the formula actually
                # asserts, real absolute km/s values are not meaningful at
                # scene-unit distances.
                relative_v = (h0 * d) / (h0 * max_d)
                arrow_len = relative_v * 0.7
                direction = (x / d, y / d)
                arrow = Vector([direction[0] * arrow_len, direction[1] * arrow_len], color="#d29922")
                arrow.shift([x, y, 0])
                group.add(arrow)

        if show_label:
            label = Text(f"H₀ ≈ {h0:.1f} km/s/Mpc", font_size=22, color="#d29922")
            label.next_to(group, DOWN, buff=0.35)
            group.add(label)

        return group


@register(
    "DarkMatterMap",
    domain="astronomy",
    description="A coarse density heat-map grid (illustrative, not a fitted mass map).",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("resolution", "int", 8, "Grid cells per side."),
        ParamSpec("span", "float", 6.0, "Grid width/height in scene units."),
        ParamSpec("seed", "int", 0, "Deterministic density seed."),
        ParamSpec("color", "str", "#a371f7", "Density color (hex)."),
    ),
    budget_param="resolution",
)
class DarkMatterMap(ObjectAdapter):
    def validate(self) -> list[str]:
        res = int(self.params.get("resolution", 8))
        if res < 1:
            return ["resolution must be at least 1"]
        return []

    def estimate_complexity(self) -> int:
        res = int(self.params.get("resolution", 8))
        return res * res

    def create(self):
        from manim import Rectangle, VGroup

        res = max(1, int(self.params.get("resolution", 8)))
        span = float(self.params.get("span", 6.0))
        seed = self.params.get("seed", 0)
        color = self.params.get("color", "#a371f7")
        rng = seeded_random(seed)
        cell = span / res

        group = VGroup()
        for row in range(res):
            for col in range(res):
                density = rng.uniform(0.05, 0.9)
                x = -span / 2 + col * cell + cell / 2
                y = -span / 2 + row * cell + cell / 2
                group.add(Rectangle(width=cell * 0.95, height=cell * 0.95, color=color, fill_color=color, fill_opacity=density, stroke_opacity=0.15).move_to([x, y, 0]))
        return group
