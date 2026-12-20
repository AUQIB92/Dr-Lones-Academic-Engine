"""Quantum domain: Bloch sphere and quantum-circuit diagrams.

Purely illustrative -- ``BlochSphere`` draws the standard axes/state-vector
convention, ``QuantumCircuit`` draws the textbook wire-and-gate-box notation.
Neither runs an actual state-vector simulation.
"""
from __future__ import annotations

import math

from ..base import ObjectAdapter, ScientificAccuracy
from ..registry import ParamSpec, register


@register(
    "BlochSphere",
    domain="quantum",
    description="A Bloch sphere wireframe with a state vector at the given angles.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("theta", "float", math.pi / 3, "Polar angle from |0> in radians."),
        ParamSpec("phi", "float", math.pi / 4, "Azimuthal angle in radians."),
        ParamSpec("radius", "float", 1.5, "Sphere radius in scene units."),
        ParamSpec("color", "str", "#a371f7", "Wireframe/vector color (hex)."),
    ),
)
class BlochSphere(ObjectAdapter):
    def estimate_complexity(self) -> int:
        return 6

    def create(self):
        from manim import DOWN, LEFT, RIGHT, UP, Arrow, Circle, Dot, MathTex, Text, VGroup

        radius = float(self.params.get("radius", 1.5))
        theta = float(self.params.get("theta", math.pi / 3))
        phi = float(self.params.get("phi", math.pi / 4))
        color = self.params.get("color", "#a371f7")

        equator = Circle(radius=radius, color=color, stroke_opacity=0.5)
        meridian = Circle(radius=radius, color=color, stroke_opacity=0.5)
        meridian.stretch(0.35, dim=0)

        # Projected (x, y) of the state vector, using the standard
        # theta/phi -> Cartesian mapping flattened onto the drawing plane.
        x = radius * math.sin(theta) * math.cos(phi)
        y = radius * math.cos(theta)
        vector = Arrow(start=[0, 0, 0], end=[x, y, 0], color="#f0f6fc", buff=0)

        labels = VGroup(
            _tex_or_text("|0\\rangle", "|0>").next_to([0, radius, 0], UP, buff=0.1),
            _tex_or_text("|1\\rangle", "|1>").next_to([0, -radius, 0], DOWN, buff=0.1),
        )

        return VGroup(equator, meridian, Dot([0, 0, 0], radius=0.03, color=color), vector, labels)


def _tex_or_text(tex: str, fallback: str):
    try:
        from manim import MathTex

        return MathTex(tex, font_size=28)
    except Exception:  # noqa: BLE001 - LaTeX may be unavailable
        from manim import Text

        return Text(fallback, font_size=22)


@register(
    "QuantumCircuit",
    domain="quantum",
    description="A textbook quantum-circuit diagram: wires with labeled gate boxes.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("qubits", "int", 2, "Number of wires."),
        ParamSpec("gates", "list", [["H", 0], ["X", 1]], "List of [gate_label, wire_index]."),
        ParamSpec("color", "str", "#e6edf3", "Wire/gate color (hex)."),
    ),
)
class QuantumCircuit(ObjectAdapter):
    _MAX_QUBITS = 6
    _MAX_GATES = 20

    def validate(self) -> list[str]:
        errors = []
        qubits = int(self.params.get("qubits", 2))
        if not (1 <= qubits <= self._MAX_QUBITS):
            errors.append(f"qubits must be between 1 and {self._MAX_QUBITS}, got {qubits}")
        gates = self.params.get("gates", [])
        if len(gates) > self._MAX_GATES:
            errors.append(f"QuantumCircuit caps at {self._MAX_GATES} gates, got {len(gates)}")
        return errors

    def estimate_complexity(self) -> int:
        return int(self.params.get("qubits", 2)) + len(self.params.get("gates", []))

    def create(self):
        from manim import Line, Square, Text, VGroup

        qubits = max(1, int(self.params.get("qubits", 2)))
        gates = list(self.params.get("gates", []))
        color = self.params.get("color", "#e6edf3")
        wire_length = max(3.0, 1.2 * (len(gates) + 1))

        group = VGroup()
        for q in range(qubits):
            y = (qubits - 1) / 2 * 0.9 - q * 0.9
            group.add(Line([-wire_length / 2, y, 0], [wire_length / 2, y, 0], color=color))

        x_step = wire_length / (len(gates) + 1)
        for gi, (label, wire) in enumerate(gates):
            if not (0 <= wire < qubits):
                continue
            x = -wire_length / 2 + (gi + 1) * x_step
            y = (qubits - 1) / 2 * 0.9 - wire * 0.9
            box = Square(side_length=0.55, color=color, fill_color="#161b22", fill_opacity=1.0)
            box.move_to([x, y, 0])
            text = Text(str(label), font_size=22, color=color)
            text.move_to(box.get_center())
            group.add(VGroup(box, text))
        return group
