"""Computer-science domain: neural networks, graphs, code-flow diagrams.

``NeuralNetwork``/``GraphNet`` use ``networkx`` for layout when available
(a nicer spring/shell layout); the native fallback is a plain deterministic
grid/circle layout -- both produce a valid VGroup either way.
"""
from __future__ import annotations

import math

from ..base import ObjectAdapter, ScientificAccuracy
from ..registry import ParamSpec, register


@register(
    "NeuralNetwork",
    domain="computer_science",
    description="A feed-forward neural network diagram: layers of nodes with connecting edges.",
    params=(
        ParamSpec("layers", "list", [3, 4, 4, 2], "Node count per layer, input to output."),
        ParamSpec("color", "str", "#58a6ff", "Node/edge color (hex)."),
    ),
)
class NeuralNetwork(ObjectAdapter):
    _MAX_NODES = 40

    def validate(self) -> list[str]:
        layers = self.params.get("layers", [3, 4, 4, 2])
        if not isinstance(layers, (list, tuple)) or not layers or any(not isinstance(n, int) or n < 1 for n in layers):
            return ["layers must be a non-empty list of positive integers"]
        if sum(layers) > self._MAX_NODES:
            return [f"layers sum to {sum(layers)} nodes; NeuralNetwork caps at {self._MAX_NODES}"]
        return []

    def get_dependencies(self) -> list[str]:
        return ["networkx"]

    def estimate_complexity(self) -> int:
        layers = self.params.get("layers", [3, 4, 4, 2])
        edges = sum(a * b for a, b in zip(layers, layers[1:]))
        return sum(layers) + edges

    def create(self):
        from manim import Dot, Line, VGroup

        layers = list(self.params.get("layers", [3, 4, 4, 2]))
        color = self.params.get("color", "#58a6ff")
        n_layers = len(layers)
        x_step = 2.0

        positions: list[list[tuple[float, float]]] = []
        for li, n in enumerate(layers):
            x = -x_step * (n_layers - 1) / 2 + li * x_step
            ys = [(-(n - 1) / 2 + i) * 0.7 for i in range(n)]
            positions.append([(x, y) for y in ys])

        group = VGroup()
        for li in range(n_layers - 1):
            for x1, y1 in positions[li]:
                for x2, y2 in positions[li + 1]:
                    group.add(Line([x1, y1, 0], [x2, y2, 0], color=color, stroke_opacity=0.35))
        for layer_positions in positions:
            for x, y in layer_positions:
                group.add(Dot([x, y, 0], radius=0.12, color=color))
        return group


def _random_edges(n: int, count: int) -> list[list[int]]:
    """``count`` unique index pairs, seeded so a scene re-renders identically."""
    import random

    if count <= 0 or n <= 0:
        return []

    rng = random.Random(0)
    seen: set[tuple[int, int]] = set()
    edges: list[list[int]] = []

    def add(i: int, j: int) -> None:
        if i == j:
            return
        key = (min(i, j), max(i, j))
        if key in seen:
            return
        seen.add(key)
        edges.append([key[0], key[1]])

    # Seed with the ring so the graph is always connected, then top up.
    for i in range(min(n, count)):
        add(i, (i + 1) % n)

    guard = 0
    while len(edges) < count and guard < count * 50 + 100:
        guard += 1
        add(rng.randrange(n), rng.randrange(n))

    return edges


def _coerce_edges(raw: object, n: int) -> list[list[int]]:
    """Normalise ``edges`` to a list of ``[i, j]`` index pairs.

    The documented shape is a list of pairs, but callers -- including the
    LLM-authored scene code this adapter is driven by -- routinely pass a plain
    *count*: ``build_object("GraphNet", nodes=6, edges=10)``. ``list(10)`` then
    raised ``TypeError: 'int' object is not iterable`` inside ``create()``,
    which the runtime surfaced as ``P2R_OBJECT_VALIDATION_FAILED`` and which
    killed the entire scene, not just the graph. An int is unambiguous here, so
    it is honoured as a target edge count instead of being an error.
    """
    if raw is None or isinstance(raw, bool):
        return []

    if isinstance(raw, (int, float)):
        return _random_edges(n, max(0, int(raw)))

    try:
        items = list(raw)  # type: ignore[arg-type]
    except TypeError:
        return []

    pairs: list[list[int]] = []
    for item in items:
        # Only real 2-element sequences: unpacking an arbitrary iterable would
        # accept a 2-character string ("xx" -> i="x", j="x") and then blow up
        # on int() below, which is exactly the crash this helper exists to stop.
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            continue
        try:
            i, j = int(item[0]), int(item[1])
        except (TypeError, ValueError):
            continue
        pairs.append([i, j])
    return pairs


@register(
    "GraphNet",
    domain="computer_science",
    description="A generic node/edge graph, laid out with networkx when available.",
    params=(
        ParamSpec("nodes", "int", 8, "Number of nodes."),
        ParamSpec("edges", "list", [], "List of [i, j] index pairs, or an int edge count; ring if empty."),
        ParamSpec("color", "str", "#3fb950", "Node/edge color (hex)."),
    ),
    budget_param="nodes",
)
class GraphNet(ObjectAdapter):
    def get_dependencies(self) -> list[str]:
        return ["networkx"]

    def estimate_complexity(self) -> int:
        n = int(self.params.get("nodes", 8))
        edges = _coerce_edges(self.params.get("edges"), max(1, n))
        return n + max(len(edges), n)

    def create(self):
        from manim import Dot, Line, VGroup

        from ..plugins import get_plugin_registry

        n = max(1, int(self.params.get("nodes", 8)))
        edges = _coerce_edges(self.params.get("edges"), n)
        color = self.params.get("color", "#3fb950")

        if get_plugin_registry().is_available("networkx"):
            positions = _networkx_layout(n, edges)
        else:
            positions = [(2.2 * math.cos(2 * math.pi * i / n), 2.2 * math.sin(2 * math.pi * i / n)) for i in range(n)]

        if not edges:
            edges = [[i, (i + 1) % n] for i in range(n)]

        group = VGroup()
        for i, j in edges:
            if 0 <= i < n and 0 <= j < n:
                group.add(Line([*positions[i], 0], [*positions[j], 0], color=color, stroke_opacity=0.5))
        for x, y in positions:
            group.add(Dot([x, y, 0], radius=0.12, color=color))
        return group


def _networkx_layout(n: int, edges: list) -> list[tuple[float, float]]:
    import networkx as nx

    graph = nx.Graph()
    graph.add_nodes_from(range(n))
    graph.add_edges_from((i, j) for i, j in edges if 0 <= i < n and 0 <= j < n)
    if graph.number_of_edges() == 0:
        graph.add_edges_from((i, (i + 1) % n) for i in range(n))
    layout = nx.spring_layout(graph, seed=0, scale=2.2)
    return [tuple(layout[i]) for i in range(n)]


@register(
    "CodeFlow",
    domain="computer_science",
    description="A vertical flowchart of labeled steps connected by arrows.",
    params=(
        ParamSpec("steps", "list", ["start", "process", "end"], "Ordered step labels."),
        ParamSpec("color", "str", "#e6edf3", "Box/arrow color (hex)."),
    ),
)
class CodeFlow(ObjectAdapter):
    _MAX_STEPS = 12

    def validate(self) -> list[str]:
        steps = self.params.get("steps", [])
        if not isinstance(steps, (list, tuple)) or not steps:
            return ["steps must be a non-empty list of strings"]
        if len(steps) > self._MAX_STEPS:
            return [f"CodeFlow caps at {self._MAX_STEPS} steps, got {len(steps)}"]
        return []

    def estimate_complexity(self) -> int:
        steps = self.params.get("steps", [])
        return max(1, len(steps)) * 2 - 1

    def create(self):
        from manim import DOWN, Arrow, RoundedRectangle, Text, VGroup

        steps = list(self.params.get("steps", ["start", "process", "end"]))
        color = self.params.get("color", "#e6edf3")
        group = VGroup()
        boxes = []
        for i, step in enumerate(steps):
            box = RoundedRectangle(width=3.2, height=0.7, corner_radius=0.12, color=color)
            box.shift([0, -1.0 * i, 0])
            label = Text(str(step), font_size=22, color=color)
            label.move_to(box.get_center())
            boxes.append(box)
            group.add(VGroup(box, label))
        for a, b in zip(boxes, boxes[1:]):
            group.add(Arrow(a.get_bottom(), b.get_top(), color=color, buff=0.05, stroke_width=3))
        return group
