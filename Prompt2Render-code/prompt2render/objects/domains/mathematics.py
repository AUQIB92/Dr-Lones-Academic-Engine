"""Mathematics domain: function plots, vector fields, trees, number lines.

``FunctionPlot`` prefers ``sympy`` (if installed) only to typeset a nicer
MathTex label for the chosen preset; the plotted curve itself is always
native numpy/Manim so the object never depends on sympy to render correctly.
"""
from __future__ import annotations

import math

from ..base import ObjectAdapter, ScientificAccuracy
from ..registry import ParamSpec, register

_PRESETS = {
    "linear": (lambda x: x, "y = x"),
    "quadratic": (lambda x: x**2, "y = x^2"),
    "cubic": (lambda x: x**3, "y = x^3"),
    "sine": (lambda x: math.sin(x), "y = \\sin(x)"),
    "cosine": (lambda x: math.cos(x), "y = \\cos(x)"),
    "exp": (lambda x: math.exp(min(x, 5)), "y = e^x"),
    "sqrt": (lambda x: math.sqrt(abs(x)), "y = \\sqrt{|x|}"),
}


@register(
    "FunctionPlot",
    domain="mathematics",
    description="A labeled 2D axes with one of a set of named preset functions plotted.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("kind", "str", "sine", f"One of: {', '.join(sorted(_PRESETS))}."),
        ParamSpec("x_range", "tuple", (-4.0, 4.0), "(x_min, x_max)."),
        ParamSpec("color", "str", "#58a6ff", "Curve color (hex)."),
        ParamSpec("label", "bool", True, "Show a MathTex label for the function."),
    ),
)
class FunctionPlot(ObjectAdapter):
    def validate(self) -> list[str]:
        kind = self.params.get("kind", "sine")
        if kind not in _PRESETS:
            return [f"kind must be one of {sorted(_PRESETS)}, got {kind!r}"]
        return []

    def get_dependencies(self) -> list[str]:
        return ["sympy"] if self.params.get("label", True) else []

    def estimate_complexity(self) -> int:
        return 2

    def create(self):
        from manim import UP, Axes, VGroup

        kind = self.params.get("kind", "sine")
        func, tex = _PRESETS[kind]
        x_lo, x_hi = self.params.get("x_range", (-4.0, 4.0))
        y_vals = [func(x) for x in _sample(x_lo, x_hi, 40)]
        y_lo, y_hi = min(y_vals + [-1.0]), max(y_vals + [1.0])
        axes = Axes(
            x_range=[x_lo, x_hi, max((x_hi - x_lo) / 8, 0.5)],
            y_range=[y_lo, y_hi, max((y_hi - y_lo) / 6, 0.5)],
            x_length=7,
            y_length=4,
            tips=False,
        )
        curve = axes.plot(func, x_range=[x_lo, x_hi], color=self.params.get("color", "#58a6ff"))
        group = VGroup(axes, curve)

        if self.params.get("label", True):
            label = _tex_or_text(tex, kind)
            label.next_to(axes, UP, buff=0.25)
            group.add(label)
        return group


def _sample(lo: float, hi: float, n: int) -> list[float]:
    if n <= 1:
        return [lo]
    step = (hi - lo) / (n - 1)
    return [lo + i * step for i in range(n)]


def _tex_or_text(tex: str, fallback_word: str):
    try:
        from manim import MathTex

        return MathTex(tex, font_size=32)
    except Exception:  # noqa: BLE001 - LaTeX may be unavailable; degrade gracefully
        from manim import Text

        return Text(fallback_word, font_size=28)


@register(
    "VectorField",
    domain="mathematics",
    description="A grid of arrows sampling a named preset vector field.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("kind", "str", "radial", "One of: radial, circular, saddle, uniform."),
        ParamSpec("count", "int", 49, "Total arrows (a roughly square grid)."),
        ParamSpec("span", "float", 5.0, "Field width/height in scene units."),
        ParamSpec("color", "str", "#a371f7", "Arrow color (hex)."),
    ),
    budget_param="count",
)
class VectorField(ObjectAdapter):
    _KINDS = {
        "radial": lambda x, y: (x, y),
        "circular": lambda x, y: (-y, x),
        "saddle": lambda x, y: (x, -y),
        "uniform": lambda x, y: (1.0, 0.4),
    }

    def validate(self) -> list[str]:
        kind = self.params.get("kind", "radial")
        if kind not in self._KINDS:
            return [f"kind must be one of {sorted(self._KINDS)}, got {kind!r}"]
        return []

    def estimate_complexity(self) -> int:
        return int(self.params.get("count", 49))

    def create(self):
        from manim import ORIGIN, VGroup, Vector

        kind = self.params.get("kind", "radial")
        count = max(1, int(self.params.get("count", 49)))
        span = float(self.params.get("span", 5.0))
        color = self.params.get("color", "#a371f7")
        func = self._KINDS[kind]

        grid_n = max(1, round(count**0.5))
        group = VGroup()
        if grid_n == 1:
            coords = [0.0]
        else:
            coords = [-span / 2 + i * (span / (grid_n - 1)) for i in range(grid_n)]
        for x in coords:
            for y in coords:
                if len(group) >= count:
                    break
                vx, vy = func(x, y)
                norm = max((vx**2 + vy**2) ** 0.5, 1e-6)
                scale = 0.4 / norm
                arrow = Vector([vx * scale, vy * scale], color=color)
                arrow.shift([x, y, 0])
                group.add(arrow)
        if len(group) == 0:
            group.add(Vector(ORIGIN, color=color))
        return group


@register(
    "VectorField3D",
    domain="mathematics",
    description="A three-dimensional grid of Arrow3D vectors sampling a named 3D flow preset. Use for volumetric fluid flow, turbulence, vortex cores, or any spatial vector field in a ThreeDScene.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("kind", "str", "vortex", "One of: radial, circular, saddle, uniform, vortex (swirl with vertical lift near the core)."),
        ParamSpec("count", "int", 36, "Total arrows (a roughly cubic grid)."),
        ParamSpec("span", "float", 5.0, "Field width/height in scene units."),
        ParamSpec("depth", "float", 3.0, "Field depth in scene units."),
        ParamSpec("color", "str", "#a371f7", "Arrow color (hex)."),
    ),
    budget_param="count",
)
class VectorField3D(ObjectAdapter):
    _KINDS = ("radial", "circular", "saddle", "uniform", "vortex")

    def validate(self) -> list[str]:
        kind = self.params.get("kind", "vortex")
        if kind not in self._KINDS:
            return [f"kind must be one of {sorted(self._KINDS)}, got {kind!r}"]
        return []

    def get_supported_renderers(self) -> list[str]:
        # Arrow3D is a 3D-native mobject; it belongs in a ThreeDScene.
        return ["manim3d"]

    def estimate_complexity(self) -> int:
        return int(self.params.get("count", 36))

    def create(self):
        from manim import Arrow3D, VGroup

        kind = self.params.get("kind", "vortex")
        count = max(1, int(self.params.get("count", 36)))
        span = float(self.params.get("span", 5.0))
        depth = float(self.params.get("depth", 3.0))
        color = self.params.get("color", "#a371f7")

        grid_n = max(1, round(count ** (1.0 / 3.0)))
        group = VGroup()

        def _lin(lo: float, hi: float, n: int) -> list[float]:
            if n <= 1:
                return [(lo + hi) / 2.0]
            return [lo + i * (hi - lo) / (n - 1) for i in range(n)]

        for x in _lin(-span / 2, span / 2, grid_n):
            for y in _lin(-span / 2, span / 2, grid_n):
                for z in _lin(-depth / 2, depth / 2, max(1, grid_n - 1)):
                    if len(group) >= count:
                        break
                    if kind == "radial":
                        vx, vy, vz = x, y, 0.3 * z
                    elif kind == "circular":
                        vx, vy, vz = -y, x, 0.0
                    elif kind == "saddle":
                        vx, vy, vz = x, -y, 0.0
                    elif kind == "uniform":
                        vx, vy, vz = 1.0, 0.4, 0.2
                    else:  # vortex: planar swirl plus lift that peaks at the core
                        lift = 1.5 * math.exp(-(x * x + y * y) / 2.0)
                        vx, vy, vz = -y, x, lift
                    norm = max((vx * vx + vy * vy + vz * vz) ** 0.5, 1e-6)
                    scale = 0.4 / norm
                    arrow = Arrow3D(
                        start=[x, y, z],
                        end=[x + vx * scale, y + vy * scale, z + vz * scale],
                        color=color,
                    )
                    group.add(arrow)
        if len(group) == 0:
            group.add(Arrow3D(start=[0, 0, 0], end=[0.4, 0.4, 0.4], color=color))
        return group


@register(
    "Tree",
    domain="mathematics",
    description="A binary tree drawn from a nested (value, left, right) structure.",
    params=(
        ParamSpec(
            "root",
            "nested-list",
            [1, [2, None, None], [3, None, None]],
            "Nested [value, left, right] (left/right are null or another such triple).",
        ),
        ParamSpec("color", "str", "#8b949e", "Edge/node border color (hex)."),
    ),
)
class Tree(ObjectAdapter):
    _MAX_NODES = 63

    def validate(self) -> list[str]:
        count = _count_tree_nodes(self.params.get("root"))
        if count > self._MAX_NODES:
            return [f"tree has {count} nodes; the mathematics.Tree adapter caps at {self._MAX_NODES}"]
        return []

    def estimate_complexity(self) -> int:
        return max(1, _count_tree_nodes(self.params.get("root")) * 2)

    def create(self):
        from manim import DOWN, Circle, Line, Text, VGroup

        color = self.params.get("color", "#8b949e")
        group = VGroup()

        def draw(node, x: float, y: float, dx: float):
            if node is None:
                return
            value = node[0] if isinstance(node, (list, tuple)) else node
            left = node[1] if isinstance(node, (list, tuple)) and len(node) > 1 else None
            right = node[2] if isinstance(node, (list, tuple)) and len(node) > 2 else None
            if left is not None:
                lx, ly = x - dx, y - 1.2
                group.add(Line([x, y - 0.35, 0], [lx, ly + 0.35, 0], color=color))
                draw(left, lx, ly, dx / 2)
            if right is not None:
                rx, ry = x + dx, y - 1.2
                group.add(Line([x, y - 0.35, 0], [rx, ry + 0.35, 0], color=color))
                draw(right, rx, ry, dx / 2)
            circle = Circle(radius=0.35, color=color)
            circle.move_to([x, y, 0])
            label = Text(str(value), font_size=24, color=color)
            label.move_to(circle.get_center())
            group.add(VGroup(circle, label))

        draw(self.params.get("root"), 0.0, 2.0, 2.5)
        return group


def _count_tree_nodes(node) -> int:
    if node is None:
        return 0
    if not isinstance(node, (list, tuple)):
        return 1
    left = node[1] if len(node) > 1 else None
    right = node[2] if len(node) > 2 else None
    return 1 + _count_tree_nodes(left) + _count_tree_nodes(right)


@register(
    "NumberLineWidget",
    domain="mathematics",
    description="A horizontal number line with optional labeled marks.",
    params=(
        ParamSpec("x_range", "tuple", (-5.0, 5.0), "(min, max)."),
        ParamSpec("marks", "dict", {}, "Map of value -> label text."),
        ParamSpec("color", "str", "#8b949e", "Line/tick color (hex)."),
    ),
    budget_param=None,
)
class NumberLineWidget(ObjectAdapter):
    def estimate_complexity(self) -> int:
        return 1 + len(self.params.get("marks", {}) or {})

    def create(self):
        from manim import UP, Dot, NumberLine, Text, VGroup

        x_lo, x_hi = self.params.get("x_range", (-5.0, 5.0))
        color = self.params.get("color", "#8b949e")
        line = NumberLine(x_range=[x_lo, x_hi, 1], length=10, color=color, include_numbers=True)
        group = VGroup(line)
        for value, text in (self.params.get("marks") or {}).items():
            try:
                point = line.number_to_point(float(value))
            except Exception:  # noqa: BLE001 - a bad mark value should not break the whole widget
                continue
            dot = Dot(point, color="#d29922")
            label = Text(str(text), font_size=22, color="#d29922")
            label.next_to(dot, UP, buff=0.2)
            group.add(dot, label)
        return group
