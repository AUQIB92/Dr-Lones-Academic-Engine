"""Core domain: small chrome objects useful in almost any explainer.

Manim is imported lazily inside each ``create()``/``animate()`` (never at
module scope) so ``prompt2render.objects`` stays importable -- and
``objects list``/``objects inspect``/``doctor`` stay usable -- even in an
environment without Manim installed.
"""
from __future__ import annotations

from ..base import ObjectAdapter, ScientificAccuracy
from ..registry import ParamSpec, register


@register(
    "Callout",
    domain="core",
    description="A speech-bubble-style label pointing at a point, for annotating another object.",
    params=(
        ParamSpec("text", "str", "note", "Text shown inside the callout."),
        ParamSpec("point", "tuple", (0.0, 0.0, 0.0), "(x, y, z) the callout points at."),
        ParamSpec("color", "str", "#e6edf3", "Text/border color (hex)."),
    ),
)
class Callout(ObjectAdapter):
    def validate(self) -> list[str]:
        errors = []
        point = self.params.get("point", (0.0, 0.0, 0.0))
        if not isinstance(point, (tuple, list)) or len(point) != 3:
            errors.append("point must be a 3-tuple (x, y, z)")
        return errors

    def estimate_complexity(self) -> int:
        return 2

    def create(self):
        from manim import DOWN, Dot, Text, VGroup

        point = tuple(self.params.get("point", (0.0, 0.0, 0.0)))
        text = str(self.params.get("text", "note"))
        color = self.params.get("color", "#e6edf3")
        label = Text(text, font_size=28, color=color)
        label.move_to((point[0], point[1] + 0.6, point[2]))
        anchor = Dot(point=point, radius=0.05, color=color)
        label.next_to(anchor, DOWN * 0 + 0, buff=0.35)
        return VGroup(anchor, label)


@register(
    "Panel",
    domain="core",
    description="A rounded rectangle frame with an optional title, for grouping content.",
    params=(
        ParamSpec("width", "float", 5.0, "Panel width in scene units."),
        ParamSpec("height", "float", 3.0, "Panel height in scene units."),
        ParamSpec("title", "str", "", "Optional title text drawn at the top edge."),
        ParamSpec("color", "str", "#30363d", "Border color (hex)."),
    ),
)
class Panel(ObjectAdapter):
    def validate(self) -> list[str]:
        errors = []
        for key in ("width", "height"):
            value = self.params.get(key, 1.0)
            if not isinstance(value, (int, float)) or value <= 0:
                errors.append(f"{key} must be a positive number, got {value!r}")
        return errors

    def estimate_complexity(self) -> int:
        return 2 if self.params.get("title") else 1

    def create(self):
        from manim import UP, RoundedRectangle, Text, VGroup

        width = float(self.params.get("width", 5.0))
        height = float(self.params.get("height", 3.0))
        color = self.params.get("color", "#30363d")
        frame = RoundedRectangle(width=width, height=height, corner_radius=0.15, color=color)
        title = self.params.get("title", "")
        if title:
            label = Text(str(title), font_size=24, color=color)
            label.next_to(frame, UP, buff=0.15)
            return VGroup(frame, label)
        return VGroup(frame)


@register(
    "Timer",
    domain="core",
    description="A simple numeric readout, for showing an elapsed/countdown value.",
    params=(
        ParamSpec("value", "str", "00:00", "Text shown, typically a formatted time."),
        ParamSpec("color", "str", "#d29922", "Text color (hex)."),
    ),
)
class Timer(ObjectAdapter):
    def estimate_complexity(self) -> int:
        return 1

    def create(self):
        from manim import Text

        return Text(str(self.params.get("value", "00:00")), font_size=40, color=self.params.get("color", "#d29922"))


@register(
    "IconBadge",
    domain="core",
    description="A small circular badge with a short label, for tagging a status/category.",
    params=(
        ParamSpec("label", "str", "OK", "Short text (1-4 chars reads best)."),
        ParamSpec("color", "str", "#3fb950", "Badge color (hex)."),
        ParamSpec("radius", "float", 0.35, "Badge radius in scene units."),
    ),
)
class IconBadge(ObjectAdapter):
    def validate(self) -> list[str]:
        radius = self.params.get("radius", 0.35)
        if not isinstance(radius, (int, float)) or radius <= 0:
            return [f"radius must be a positive number, got {radius!r}"]
        return []

    def estimate_complexity(self) -> int:
        return 2

    def create(self):
        from manim import BLACK, Circle, Text, VGroup

        color = self.params.get("color", "#3fb950")
        radius = float(self.params.get("radius", 0.35))
        circle = Circle(radius=radius, color=color, fill_color=color, fill_opacity=0.85)
        label = Text(str(self.params.get("label", "OK")), font_size=int(20 * radius / 0.35), color=BLACK)

        # Real production bug this fixes: the docstring says "1-4 chars
        # reads best" but nothing enforced it, so a longer label (seen live:
        # "Perception", "Error Fired") silently overflowed the circle and
        # clipped, tripping verifier_layout and burning the whole repair
        # budget on a defect no repair attempt could fix -- the label was
        # never going to fit at this font size no matter what the generated
        # scene code around it looked like. Shrinking to fit the circle's
        # inscribed square is defensive: it protects every future caller
        # too, not just whichever generator produced this label.
        inscribed = radius * 1.4142135623730951  # side of the inscribed square (r*sqrt(2))
        margin = 0.85
        if label.width > inscribed * margin:
            label.scale_to_fit_width(inscribed * margin)
        if label.height > inscribed * margin:
            label.scale_to_fit_height(inscribed * margin)

        label.move_to(circle.get_center())
        return VGroup(circle, label)
