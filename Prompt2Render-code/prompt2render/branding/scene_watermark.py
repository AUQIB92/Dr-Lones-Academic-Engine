"""The Concepts That Click watermark source -- a futuristic "C" logo mark:
a cyan/violet/magenta gradient C with an embedded neural network, circuit
paths, and a central "click" core, animated end-to-end (~5.8s) then
rendered as a transparent still of its settled final frame.

Rendered once by ``render_assets.py`` (via Manim's ``-s -t`` last-frame,
transparent-background CLI flags) into a 1080x1080 PNG, then downsampled
to the actual baked overlay size for
``prompt2render/assets/brand/watermark.png``.
"""
from __future__ import annotations

import numpy as np
from manim import *

config.pixel_width = 1080
config.pixel_height = 1080
config.frame_rate = 30
config.background_color = "#02030A"


class ConceptsThatClickLogo(Scene):

    def construct(self):

        # --------------------------------------------------------
        # PALETTE
        # --------------------------------------------------------

        CYAN = "#22D3EE"
        BLUE = "#3B82F6"
        VIOLET = "#8B5CF6"
        MAGENTA = "#EC4899"
        WHITE = "#F8FAFC"

        # --------------------------------------------------------
        # BACKGROUND
        # --------------------------------------------------------

        bg = Rectangle(
            width=8,
            height=8,
            fill_color="#02030A",
            fill_opacity=1,
            stroke_width=0,
        )

        # Not added: the watermark is a transparent still, and an opaque backdrop
        # showed as a dark square in the corner of every frame.
        del bg

        # --------------------------------------------------------
        # SUBTLE RADIAL-STYLE HALOS
        # --------------------------------------------------------

        halo_outer = Circle(
            radius=2.65,
            stroke_width=1,
            color=VIOLET,
        ).set_opacity(0.12)

        halo_mid = Circle(
            radius=2.30,
            stroke_width=1,
            color=CYAN,
        ).set_opacity(0.16)

        halo_inner = Circle(
            radius=1.95,
            stroke_width=1,
            color=MAGENTA,
        ).set_opacity(0.10)

        # --------------------------------------------------------
        # MAIN "C" SYMBOL
        # --------------------------------------------------------
        #
        # The C represents:
        #
        #       Concepts
        #
        # The opening represents:
        #
        #       the "Click"
        #
        # --------------------------------------------------------

        outer_c = Arc(
            radius=2.05,
            start_angle=38 * DEGREES,
            angle=284 * DEGREES,
            stroke_width=20,
            color=CYAN,
        )

        # second C layer
        inner_c = Arc(
            radius=1.78,
            start_angle=42 * DEGREES,
            angle=276 * DEGREES,
            stroke_width=3,
            color=VIOLET,
        )

        # --------------------------------------------------------
        # COLOR ACCENT ON C
        # --------------------------------------------------------

        c_accent = Arc(
            radius=2.05,
            start_angle=150 * DEGREES,
            angle=90 * DEGREES,
            stroke_width=20,
            color=MAGENTA,
        )

        # --------------------------------------------------------
        # "CLICK" OPENING
        # --------------------------------------------------------

        click_left = Line(
            [1.55, 0.82, 0],
            [2.08, 1.08, 0],
            stroke_width=5,
            color=CYAN,
        )

        click_right = Line(
            [1.55, -0.82, 0],
            [2.08, -1.08, 0],
            stroke_width=5,
            color=VIOLET,
        )

        # --------------------------------------------------------
        # CENTRAL CONCEPT CORE
        # --------------------------------------------------------

        core_glow_large = Circle(
            radius=0.68,
            fill_color=BLUE,
            fill_opacity=0.035,
            stroke_width=0,
        )

        core_glow = Circle(
            radius=0.43,
            fill_color=CYAN,
            fill_opacity=0.08,
            stroke_width=0,
        )

        core = Circle(
            radius=0.20,
            fill_color="#07111F",
            fill_opacity=1,
            stroke_color=WHITE,
            stroke_width=3,
        )

        # --------------------------------------------------------
        # NEURAL / CONCEPT NETWORK
        # --------------------------------------------------------

        nodes = VGroup()

        node_positions = [
            [-0.82, 0.82, 0],
            [-0.98, 0.20, 0],
            [-0.80, -0.65, 0],
            [-0.25, 1.02, 0],
            [-0.28, -1.00, 0],
        ]

        node_colors = [
            MAGENTA,
            VIOLET,
            CYAN,
            BLUE,
            CYAN,
        ]

        for pos, col in zip(
            node_positions,
            node_colors
        ):

            n = Dot(
                point=pos,
                radius=0.065,
                color=col,
            )

            nodes.add(n)

        # --------------------------------------------------------
        # NETWORK CONNECTIONS
        # --------------------------------------------------------

        connections = VGroup()

        edges = [
            (0, 1),
            (0, 3),
            (1, 2),
            (1, 4),
            (2, 4),
            (3, 4),
        ]

        for a, b in edges:

            line = Line(
                node_positions[a],
                node_positions[b],
                stroke_width=2,
                color=BLUE,
            )

            line.set_opacity(0.60)

            connections.add(line)

        # --------------------------------------------------------
        # CIRCUIT PATHS TO THE "CLICK"
        # --------------------------------------------------------

        circuit_1 = VMobject()
        circuit_1.set_points_as_corners([
            [-0.25, 0.55, 0],
            [0.35, 0.55, 0],
            [0.62, 0.82, 0],
            [0.95, 0.82, 0],
        ])

        circuit_1.set_stroke(
            color=CYAN,
            width=4,
        )

        circuit_2 = VMobject()
        circuit_2.set_points_as_corners([
            [-0.25, -0.55, 0],
            [0.30, -0.55, 0],
            [0.60, -0.82, 0],
            [0.95, -0.82, 0],
        ])

        circuit_2.set_stroke(
            color=VIOLET,
            width=4,
        )

        # --------------------------------------------------------
        # CIRCUIT NODES
        # --------------------------------------------------------

        circuit_nodes = VGroup(
            Dot(
                [0.95, 0.82, 0],
                radius=0.075,
                color=CYAN,
            ),
            Dot(
                [0.95, -0.82, 0],
                radius=0.075,
                color=VIOLET,
            ),
        )

        # --------------------------------------------------------
        # CENTRAL "AHA" SPARK
        # --------------------------------------------------------

        spark = VGroup()

        for angle in np.arange(
            0,
            360,
            45,
        ):

            direction = np.array([
                np.cos(angle * DEGREES),
                np.sin(angle * DEGREES),
                0,
            ])

            ray = Line(
                direction * 0.32,
                direction * 0.55,
                stroke_width=4,
                color=WHITE,
            )

            spark.add(ray)

        # --------------------------------------------------------
        # OUTER TECH MARKERS
        # --------------------------------------------------------

        markers = VGroup()

        for angle in [15, 75, 135, 195, 255, 315]:

            p = 2.52 * np.array([
                np.cos(angle * DEGREES),
                np.sin(angle * DEGREES),
                0,
            ])

            d = Dot(
                point=p,
                radius=0.025,
                color=CYAN if angle % 2 else MAGENTA,
            )

            markers.add(d)

        # --------------------------------------------------------
        # ANIMATION
        # --------------------------------------------------------

        # Ambient halos
        self.play(
            FadeIn(
                halo_outer,
                scale=0.8,
            ),
            FadeIn(
                halo_mid,
                scale=0.85,
            ),
            FadeIn(
                halo_inner,
                scale=0.9,
            ),
            run_time=0.5,
        )

        # C builds itself
        self.play(
            Create(outer_c),
            Create(inner_c),
            run_time=0.9,
            rate_func=smooth,
        )

        # Magenta energy sweeps around C
        self.play(
            Create(c_accent),
            run_time=0.45,
        )

        # Neural network appears
        self.play(
            Create(connections),
            LaggedStart(
                *[
                    FadeIn(n, scale=0.2)
                    for n in nodes
                ],
                lag_ratio=0.10,
            ),
            run_time=0.65,
        )

        # Circuits connect toward click
        self.play(
            Create(circuit_1),
            Create(circuit_2),
            FadeIn(
                circuit_nodes,
                scale=0.3,
            ),
            run_time=0.45,
        )

        # Core activates
        self.play(
            FadeIn(
                core_glow_large,
                scale=0.5,
            ),
            FadeIn(
                core_glow,
                scale=0.5,
            ),
            FadeIn(
                core,
                scale=0.4,
            ),
            run_time=0.4,
        )

        # --------------------------------------------------------
        # THE CLICK MOMENT
        # --------------------------------------------------------

        self.play(
            Flash(
                core,
                color=WHITE,
                flash_radius=0.65,
                line_length=0.22,
                num_lines=16,
            ),
            FadeIn(
                spark,
                scale=0.2,
            ),
            run_time=0.4,
        )

        # Opening of C becomes visually active
        self.play(
            Create(click_left),
            Create(click_right),
            FadeIn(
                markers,
                scale=0.5,
            ),
            run_time=0.4,
        )

        # --------------------------------------------------------
        # FINAL MICRO-MOTION
        # --------------------------------------------------------

        self.play(
            Rotate(
                outer_c,
                8 * DEGREES,
                about_point=ORIGIN,
            ),
            Rotate(
                inner_c,
                -10 * DEGREES,
                about_point=ORIGIN,
            ),
            run_time=0.8,
            rate_func=linear,
        )

        self.wait(1.0)
