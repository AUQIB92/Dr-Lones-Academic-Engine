"""Physics domain: waves and fields.

These are illustrative visualizations, not numerical simulations (see
``ScientificAccuracy.ILLUSTRATIVE``) -- ``ElectricField``/``MagneticField``
draw textbook-shape field patterns (radial from a point charge, circular
around a wire), not a solved Maxwell's-equations field. ``scipy`` is an
optional dependency some adapters lean on for a smoother envelope; every one
has a plain-numpy/native fallback.
"""
from __future__ import annotations

import math

from ..base import ObjectAdapter, ScientificAccuracy
from ..registry import ParamSpec, register


@register(
    "Wave",
    domain="physics",
    description="A sinusoidal wave curve with configurable amplitude/wavelength.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("amplitude", "float", 1.0, "Peak displacement in scene units."),
        ParamSpec("wavelength", "float", 2.0, "Distance between crests in scene units."),
        ParamSpec("length", "float", 10.0, "Total horizontal span in scene units."),
        ParamSpec("color", "str", "#58a6ff", "Curve color (hex)."),
        ParamSpec("envelope", "bool", False, "Damp the amplitude toward the ends (needs scipy)."),
    ),
)
class Wave(ObjectAdapter):
    def validate(self) -> list[str]:
        errors = []
        if float(self.params.get("wavelength", 2.0)) <= 0:
            errors.append("wavelength must be positive")
        if float(self.params.get("length", 10.0)) <= 0:
            errors.append("length must be positive")
        return errors

    def get_dependencies(self) -> list[str]:
        return ["scipy"] if self.params.get("envelope") else []

    def estimate_complexity(self) -> int:
        return 1

    def create(self):
        from manim import ParametricFunction

        amplitude = float(self.params.get("amplitude", 1.0))
        wavelength = float(self.params.get("wavelength", 2.0))
        length = float(self.params.get("length", 10.0))
        color = self.params.get("color", "#58a6ff")
        envelope = bool(self.params.get("envelope", False))

        n_samples = 200
        window = _envelope_window(n_samples) if envelope else [1.0] * n_samples

        def point(t: float):
            x = -length / 2 + t * length
            idx = min(n_samples - 1, max(0, int(t * (n_samples - 1))))
            y = amplitude * window[idx] * math.sin(2 * math.pi * x / wavelength)
            return [x, y, 0]

        return ParametricFunction(point, t_range=[0, 1, 0.01], color=color)


def _envelope_window(n_samples: int) -> list[float]:
    """A Gaussian taper toward both ends of the wave.

    Uses ``scipy.signal.windows.gaussian`` when available; otherwise the
    same closed-form Gaussian computed by hand -- an identical shape, just
    without the scipy call.
    """
    from ..plugins import get_plugin_registry

    if get_plugin_registry().is_available("scipy"):
        from scipy.signal.windows import gaussian

        return list(gaussian(n_samples, std=n_samples * 0.18))
    sigma = 0.18
    return [math.exp(-(((i / (n_samples - 1)) - 0.5) ** 2) / (2 * sigma**2)) for i in range(n_samples)]


@register(
    "ElectricField",
    domain="physics",
    description="Radial field-line arrows around one or more point charges.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("charges", "list", [{"pos": (0.0, 0.0), "sign": 1}], "List of {pos:(x,y), sign:+-1}."),
        ParamSpec("count", "int", 24, "Total field-line arrows sampled around the charge(s)."),
        ParamSpec("color", "str", "#f85149", "Arrow color for positive field lines (hex)."),
    ),
    budget_param="count",
)
class ElectricField(ObjectAdapter):
    # manim_physics is declared as a preferred plugin (see docs/EXTENSIBILITY.md's
    # plugin-adapter section) so `doctor`/`plugins list` can point users at it for
    # a physically-simulated field; today this adapter's own implementation below
    # is always the textbook-shape native one, so declaring it never changes what
    # actually renders -- only the "missing_dependency_fallback" diagnostic shown.
    def get_dependencies(self) -> list[str]:
        return ["manim_physics"]

    def estimate_complexity(self) -> int:
        return int(self.params.get("count", 24))

    def create(self):
        from manim import BLUE, VGroup, Vector

        charges = self.params.get("charges") or [{"pos": (0.0, 0.0), "sign": 1}]
        count = max(1, int(self.params.get("count", 24)))
        pos_color = self.params.get("color", "#f85149")
        per_charge = max(1, count // max(1, len(charges)))

        group = VGroup()
        for charge in charges:
            cx, cy = charge.get("pos", (0.0, 0.0))
            sign = 1 if charge.get("sign", 1) >= 0 else -1
            for i in range(per_charge):
                angle = 2 * math.pi * i / per_charge
                direction = [math.cos(angle) * sign, math.sin(angle) * sign]
                arrow = Vector(direction, color=pos_color if sign > 0 else BLUE)
                arrow.shift([cx + direction[0] * 0.4, cy + direction[1] * 0.4, 0])
                group.add(arrow)
        return group


@register(
    "MagneticField",
    domain="physics",
    description="Concentric circular field lines around a current-carrying wire (viewed end-on).",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("rings", "int", 3, "Concentric field-line circles."),
        ParamSpec("color", "str", "#a371f7", "Field-line color (hex)."),
    ),
    budget_param="rings",
)
class MagneticField(ObjectAdapter):
    def get_dependencies(self) -> list[str]:
        return ["manim_physics"]

    def estimate_complexity(self) -> int:
        return int(self.params.get("rings", 3))

    def create(self):
        from manim import Circle, Dot, VGroup

        rings = max(1, int(self.params.get("rings", 3)))
        color = self.params.get("color", "#a371f7")
        group = VGroup(Dot(radius=0.06, color=color))
        for i in range(1, rings + 1):
            group.add(Circle(radius=0.4 * i, color=color, stroke_opacity=max(0.3, 1 - i * 0.15)))
        return group


@register(
    "ParticleField3D",
    domain="physics",
    description="A three-dimensional scatter of Dot3D particles with short Line3D velocity ticks. Use for particles, streamlines, or flow tracers moving through depth in a ThreeDScene.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("count", "int", 40, "Number of particles."),
        ParamSpec("span", "float", 6.0, "Field width/height in scene units."),
        ParamSpec("depth", "float", 3.0, "Field depth in scene units."),
        ParamSpec("seed", "int", 0, "Deterministic layout seed."),
        ParamSpec("ticks", "bool", True, "Draw a short Line3D velocity tick per particle."),
        ParamSpec("color", "str", "#3fb950", "Particle color (hex)."),
    ),
    budget_param="count",
)
class ParticleField3D(ObjectAdapter):
    def get_supported_renderers(self) -> list[str]:
        # Dot3D/Line3D are 3D-native mobjects; they belong in a ThreeDScene.
        return ["manim3d"]

    def estimate_complexity(self) -> int:
        count = int(self.params.get("count", 40))
        return count * (2 if self.params.get("ticks", True) else 1)

    def create(self):
        import random

        from manim import Dot3D, Line3D, VGroup

        count = max(0, int(self.params.get("count", 40)))
        span = float(self.params.get("span", 6.0))
        depth = float(self.params.get("depth", 3.0))
        seed = self.params.get("seed", 0)
        ticks = bool(self.params.get("ticks", True))
        color = self.params.get("color", "#3fb950")

        rng = random.Random(seed)
        group = VGroup()
        for _ in range(count):
            x = rng.uniform(-span / 2, span / 2)
            y = rng.uniform(-span / 2, span / 2)
            z = rng.uniform(-depth / 2, depth / 2)
            group.add(Dot3D(point=[x, y, z], radius=0.05, color=color))
            if ticks:
                # Swirl-like pseudo-velocity so ticks vary through the volume.
                vx, vy, vz = -y * 0.15, x * 0.15, 0.2
                group.add(
                    Line3D(
                        start=[x, y, z],
                        end=[x + vx, y + vy, z + vz],
                        color=color,
                    )
                )
        return group


@register(
    "VortexTube",
    domain="physics",
    description="A 3D vortex tube along the z-axis: a translucent Cylinder shell with Arrow3D swirl rings and a Line3D core. Use for vortices, turbulence filaments, or concentrating vortex structures in a ThreeDScene.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("radius", "float", 1.2, "Tube radius in scene units."),
        ParamSpec("height", "float", 4.0, "Tube extent along the z-axis."),
        ParamSpec("rings", "int", 3, "Swirl-arrow rings stacked along the axis."),
        ParamSpec("arrows_per_ring", "int", 4, "Swirl arrows per ring."),
        ParamSpec("color", "str", "#58a6ff", "Shell/swirl color (hex)."),
        ParamSpec("core_color", "str", "#f85149", "Vortex core color (hex)."),
    ),
    budget_param="rings",
)
class VortexTube(ObjectAdapter):
    def validate(self) -> list[str]:
        errors = []
        try:
            if float(self.params.get("radius", 1.2)) <= 0:
                errors.append("radius must be positive")
            if float(self.params.get("height", 4.0)) <= 0:
                errors.append("height must be positive")
        except Exception:
            errors.append("radius and height must be numeric")
        return errors

    def get_supported_renderers(self) -> list[str]:
        # Cylinder/Arrow3D/Line3D are 3D-native mobjects; they belong in a ThreeDScene.
        return ["manim3d"]

    def estimate_complexity(self) -> int:
        return 2 + int(self.params.get("rings", 3)) * int(self.params.get("arrows_per_ring", 4))

    def create(self):
        from manim import Arrow3D, Cylinder, Dot3D, Line3D, VGroup

        radius = float(self.params.get("radius", 1.2))
        height = float(self.params.get("height", 4.0))
        rings = max(1, int(self.params.get("rings", 3)))
        per_ring = max(1, int(self.params.get("arrows_per_ring", 4)))
        color = self.params.get("color", "#58a6ff")
        core_color = self.params.get("core_color", "#f85149")

        group = VGroup()
        shell = Cylinder(radius=radius, height=height)
        shell.set_fill(color, opacity=0.22)
        shell.set_stroke(color, width=2, opacity=0.55)
        group.add(shell)

        core = Line3D(
            start=[0, 0, -height / 2],
            end=[0, 0, height / 2],
            color=core_color,
            thickness=0.035,
        )
        group.add(core)
        group.add(Dot3D(point=[0, 0, height / 2], radius=0.08, color=core_color))

        for r in range(rings):
            z = -height / 2 + height * (r + 0.5) / rings
            for i in range(per_ring):
                angle = 2 * math.pi * i / per_ring
                sx = radius * 0.72 * math.cos(angle)
                sy = radius * 0.72 * math.sin(angle)
                # Tangent swirl with a slight upward component.
                tx = -math.sin(angle) * 0.55
                ty = math.cos(angle) * 0.55
                group.add(
                    Arrow3D(
                        start=[sx, sy, z],
                        end=[sx + tx, sy + ty, z + 0.18],
                        color=color,
                    )
                )
        return group


@register(
    "ParticleField",
    domain="physics",
    description="A scatter of small particles with short velocity-direction ticks.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("count", "int", 60, "Number of particles."),
        ParamSpec("span", "float", 6.0, "Field width/height in scene units."),
        ParamSpec("seed", "int", 0, "Deterministic layout seed."),
        ParamSpec("color", "str", "#3fb950", "Particle color (hex)."),
    ),
    budget_param="count",
)
class ParticleField(ObjectAdapter):
    def estimate_complexity(self) -> int:
        return int(self.params.get("count", 60))

    def create(self):
        from manim import VGroup

        from ..cinematic import starfield_points

        count = max(0, int(self.params.get("count", 60)))
        span = float(self.params.get("span", 6.0))
        seed = self.params.get("seed", 0)
        color = self.params.get("color", "#3fb950")

        group = VGroup()
        for x, y, size in starfield_points(count, span, span, seed=seed):
            from manim import Dot

            group.add(Dot([x, y, 0], radius=max(0.02, size), color=color))
        return group
