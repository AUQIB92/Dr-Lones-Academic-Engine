"""Engineering semantic objects for schematic and 3D visualization."""
from __future__ import annotations

import math
import numpy as np

from ..base import ObjectAdapter, ScientificAccuracy
from ..registry import ParamSpec, register


@register(
    "GearTrain",
    domain="engineering",
    description="A row of meshed gears, sized by a simple teeth-count ratio.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("teeth", "list", [12, 24, 12], "Teeth count per gear."),
        ParamSpec("color", "str", "#8b949e", "Gear outline color."),
    ),
)
class GearTrain(ObjectAdapter):
    _MAX_GEARS = 8

    def validate(self) -> list[str]:
        teeth = self.params.get("teeth", [])
        if not isinstance(teeth, (list, tuple)) or not teeth or any(
            not isinstance(t, int) or t < 4 for t in teeth
        ):
            return ["teeth must be a non-empty list of integers >= 4"]
        if len(teeth) > self._MAX_GEARS:
            return [f"GearTrain caps at {self._MAX_GEARS} gears, got {len(teeth)}"]
        return []

    def estimate_complexity(self) -> int:
        teeth = self.params.get("teeth", [12, 24, 12])
        return sum(teeth) // 4 + len(teeth)

    def create(self):
        from manim import Circle, Dot, VGroup
        teeth = list(self.params.get("teeth", [12, 24, 12]))
        color = self.params.get("color", "#8b949e")
        unit = 0.05
        group = VGroup()
        x = 0.0
        prev_radius = None
        for n in teeth:
            radius = n * unit
            if prev_radius is not None:
                x += prev_radius + radius + 0.02
            group.add(Circle(radius=radius, color=color).move_to([x, 0, 0]))
            group.add(Dot([x, 0, 0], radius=0.04, color=color))
            for i in range(n):
                a = 2 * math.pi * i / n
                group.add(Dot(
                    [x + radius * math.cos(a), radius * math.sin(a), 0],
                    radius=0.02, color=color
                ))
            prev_radius = radius
        return group


@register(
    "CircuitDiagram",
    domain="engineering",
    description="A simple series circuit loop: battery, resistor(s), and connecting wire.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("resistors", "int", 2, "Number of resistor symbols."),
        ParamSpec("color", "str", "#e6edf3", "Wire/component color."),
    ),
)
class CircuitDiagram(ObjectAdapter):
    _MAX_RESISTORS = 6

    def validate(self) -> list[str]:
        try:
            n = int(self.params.get("resistors", 2))
        except Exception:
            return ["resistors must be an integer"]
        return [] if 0 <= n <= self._MAX_RESISTORS else [
            f"resistors must be between 0 and {self._MAX_RESISTORS}, got {n}"
        ]

    def estimate_complexity(self) -> int:
        return 4 + int(self.params.get("resistors", 2))

    def create(self):
        from manim import Line, Rectangle, Text, VGroup
        n = max(0, int(self.params.get("resistors", 2)))
        color = self.params.get("color", "#e6edf3")
        width, height = 5.0, 2.5
        group = VGroup(
            Line([-width/2, height/2, 0], [width/2, height/2, 0], color=color),
            Line([width/2, height/2, 0], [width/2, -height/2, 0], color=color),
            Line([width/2, -height/2, 0], [-width/2, -height/2, 0], color=color),
            Line([-width/2, -height/2, 0], [-width/2, height/2, 0], color=color),
            Text("+/-", font_size=20, color=color).move_to([-width/2, 0, 0]),
        )
        if n:
            step = width / (n + 1)
            for i in range(n):
                x = -width/2 + (i + 1) * step
                group.add(Rectangle(width=0.5, height=0.25, color=color).move_to(
                    [x, height/2, 0]
                ))
        return group


@register(
    "Beam3D",
    domain="engineering",
    description="A true rectangular 3D beam for bending and structural mechanics visualization.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("length", "float", 7.0, "Beam length."),
        ParamSpec("width", "float", 1.2, "Beam width."),
        ParamSpec("height", "float", 1.0, "Beam depth."),
        ParamSpec("color", "str", "#8b949e", "Beam color."),
        ParamSpec("opacity", "float", 0.55, "Beam opacity."),
    ),
)
class Beam3D(ObjectAdapter):
    def get_supported_renderers(self) -> list[str]:
        # Prism is a genuine 3D mobject: renders flat in manim and with
        # depth + camera orbit in manim3d.
        return ["manim", "manim3d"]

    def validate(self) -> list[str]:
        errors = []
        for name in ("length", "width", "height"):
            try:
                if float(self.params.get(name, 0)) <= 0:
                    errors.append(f"{name} must be positive")
            except Exception:
                errors.append(f"{name} must be numeric")
        return errors

    def estimate_complexity(self) -> int:
        return 12

    def create(self):
        from manim import Prism
        beam = Prism(dimensions=[
            float(self.params.get("length", 7.0)),
            float(self.params.get("width", 1.2)),
            float(self.params.get("height", 1.0)),
        ])
        color = self.params.get("color", "#8b949e")
        beam.set_fill(color, opacity=float(self.params.get("opacity", 0.55)))
        beam.set_stroke(color, width=1.5)
        return beam


@register(
    "NeutralAxis3D",
    domain="engineering",
    description="A longitudinal 3D neutral axis through the middle of a beam.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("length", "float", 7.0, "Axis length."),
        ParamSpec("color", "str", "#ffffff", "Axis color."),
        ParamSpec("stroke_width", "float", 4.0, "Axis width."),
    ),
)
class NeutralAxis3D(ObjectAdapter):
    def validate(self) -> list[str]:
        try:
            return [] if float(self.params.get("length", 7.0)) > 0 else ["length must be positive"]
        except Exception:
            return ["length must be numeric"]

    def estimate_complexity(self) -> int:
        return 2

    def create(self):
        from manim import Line
        L = float(self.params.get("length", 7.0))
        return Line(
            [-L/2, 0, 0], [L/2, 0, 0],
            color=self.params.get("color", "#ffffff"),
            stroke_width=float(self.params.get("stroke_width", 4.0)),
        )


@register(
    "BeamFibers3D",
    domain="engineering",
    description="Longitudinal 3D fibers across a beam cross-section for compression and tension visualization.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("length", "float", 7.0, "Fiber length."),
        ParamSpec("width", "float", 1.2, "Fiber spread across width."),
        ParamSpec("height", "float", 1.0, "Fiber spread across depth."),
        ParamSpec("rows", "int", 7, "Number of depth rows."),
        ParamSpec("cols", "int", 3, "Number of width columns."),
    ),
)
class BeamFibers3D(ObjectAdapter):
    def validate(self) -> list[str]:
        errors = []
        for name in ("rows", "cols"):
            try:
                if int(self.params.get(name, 1)) < 1:
                    errors.append(f"{name} must be >= 1")
            except Exception:
                errors.append(f"{name} must be an integer")
        return errors

    def estimate_complexity(self) -> int:
        return int(self.params.get("rows", 7)) * int(self.params.get("cols", 3))

    def create(self):
        from manim import Line, VGroup
        L = float(self.params.get("length", 7.0))
        W = float(self.params.get("width", 1.2))
        H = float(self.params.get("height", 1.0))
        rows = max(1, int(self.params.get("rows", 7)))
        cols = max(1, int(self.params.get("cols", 3)))
        group = VGroup()
        for r in range(rows):
            y = -H/2 + (H*r/max(1, rows-1))
            for c in range(cols):
                z = -W/2 + (W*c/max(1, cols-1))
                group.add(Line([-L/2, y, z], [L/2, y, z], stroke_width=2))
        return group


@register(
    "BeamCrossSection3D",
    domain="engineering",
    description="A thin rectangular 3D cross-section plane in the YZ plane.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("width", "float", 1.2, "Section width."),
        ParamSpec("height", "float", 1.0, "Section height."),
        ParamSpec("color", "str", "#e6edf3", "Section color."),
    ),
)
class BeamCrossSection3D(ObjectAdapter):
    def validate(self) -> list[str]:
        return []

    def estimate_complexity(self) -> int:
        return 3

    def create(self):
        from manim import Polygon
        W = float(self.params.get("width", 1.2))
        H = float(self.params.get("height", 1.0))
        return Polygon(
            [0, -H/2, -W/2],
            [0, H/2, -W/2],
            [0, H/2, W/2],
            [0, -H/2, W/2],
            color=self.params.get("color", "#e6edf3"),
            fill_opacity=0.15,
        )


@register(
    "StressDistribution3D",
    domain="engineering",
    description="A volumetric set of 3D stress slices whose magnitude increases away from the neutral axis.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("height", "float", 1.0, "Stress depth."),
        ParamSpec("width", "float", 1.2, "Stress width."),
        ParamSpec("length", "float", 2.0, "Display extrusion length."),
        ParamSpec("slices", "int", 7, "Number of stress layers."),
        ParamSpec("color_compression", "str", "#ff5555", "Compression color."),
        ParamSpec("color_tension", "str", "#5599ff", "Tension color."),
    ),
)
class StressDistribution3D(ObjectAdapter):
    def get_supported_renderers(self) -> list[str]:
        # Stacked prisms carry real depth: flat in manim, spatial in manim3d.
        return ["manim", "manim3d"]

    def validate(self) -> list[str]:
        try:
            if float(self.params.get("height", 1)) <= 0 or float(self.params.get("width", 1)) <= 0:
                return ["height and width must be positive"]
        except Exception:
            return ["height and width must be numeric"]
        return []

    def estimate_complexity(self) -> int:
        return max(1, int(self.params.get("slices", 7))) * 3

    def create(self):
        from manim import Prism, VGroup
        H = float(self.params.get("height", 1.0))
        W = float(self.params.get("width", 1.2))
        L = float(self.params.get("length", 2.0))
        n = max(3, int(self.params.get("slices", 7)))
        group = VGroup()

        # Each thin prism represents a stress layer. Its extrusion/depth
        # grows linearly with |y|, making the stress distribution genuinely 3D.
        for i in range(n):
            y = -H/2 + H*i/(n-1)
            magnitude = abs(2*y/H)
            depth = max(0.035, L * magnitude)
            prism = Prism(dimensions=[depth, W/n, H/n * 0.82])
            prism.move_to([depth/2 if y >= 0 else -depth/2, y, 0])
            color = (
                self.params.get("color_tension", "#5599ff")
                if y < 0
                else self.params.get("color_compression", "#ff5555")
            )
            prism.set_fill(color, opacity=0.62)
            prism.set_stroke(color, width=0.8)
            group.add(prism)
        return group


@register(
    "ForceVector3D",
    domain="engineering",
    description="A 3D arrow representing an applied engineering force.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("start", "list", [0, 2, 0], "Start point."),
        ParamSpec("end", "list", [0, 0.5, 0], "End point."),
        ParamSpec("color", "str", "#ffd43b", "Force color."),
    ),
)
class ForceVector3D(ObjectAdapter):
    def get_supported_renderers(self) -> list[str]:
        # Arrow3D is a 3D-native mobject; it belongs in a ThreeDScene.
        return ["manim3d"]

    def validate(self) -> list[str]:
        return []

    def estimate_complexity(self) -> int:
        return 2

    def create(self):
        from manim import Arrow3D
        return Arrow3D(
            start=np.array(self.params.get("start", [0, 2, 0]), dtype=float),
            end=np.array(self.params.get("end", [0, 0.5, 0]), dtype=float),
            color=self.params.get("color", "#ffd43b"),
        )


@register(
    "MomentVector3D",
    domain="engineering",
    description="A 3D curved arrow representing a bending moment.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("radius", "float", 0.8, "Moment arrow radius."),
        ParamSpec("color", "str", "#ffb000", "Moment color."),
    ),
)
class MomentVector3D(ObjectAdapter):
    def validate(self) -> list[str]:
        return []

    def estimate_complexity(self) -> int:
        return 3

    def create(self):
        from manim import Arc
        return Arc(
            radius=float(self.params.get("radius", 0.8)),
            start_angle=0,
            angle=1.5 * math.pi,
            color=self.params.get("color", "#ffb000"),
        )
