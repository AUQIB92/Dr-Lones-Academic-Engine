"""The Concepts That Click channel outro -- a solar-system "concepts click
into place" scene, ~5.8s, 1920x1080, ending on a subscribe card that holds
for YouTube's end-screen window.

Rendered once by ``render_assets.py`` into the bundled
``prompt2render/assets/brand/outro.mp4``, never rendered per-video.

Two additions on top of the original
concept: (1) each planet is shaded with a real clipped shadow (via Manim's
VMobject boolean ``Intersection``) plus a specular highlight, instead of a
flat-color dot, so they read as lit spheres rather than dots; (2) a small
neural-network "brain" motif (same hand-authored-outline technique proven
in projects/youtube-banner/build/manim/channel_banner.py) lights up at the
"AHA!" moment, tying the solar system's "everything aligns" beat back to
the channel's actual subject -- understanding clicking into place.
"""
from __future__ import annotations

import numpy as np
from manim import *

# Celestial / 3B1B-style astronomical palette. Deliberately not
# prompt2render.brand's navy/gold monogram system -- this outro is its own
# visual language by design.
SUN_GOLD = "#FCD34D"
ORBIT_CYAN = "#38BDF8"
PLANET_BLUE = "#60A5FA"
PLANET_ROSE = "#F43F5E"
PLANET_TEAL = "#2DD4BF"
SPACE_WHITE = "#F8FAFC"
MUTED_SLATE = "#94A3B8"
FAINT_TRACK = "#1E293B"
SHADOW_INK = "#020617"

config.background_color = "#000000"
config.pixel_width = 1920
config.pixel_height = 1080
config.frame_rate = 30


def _shiny_planet(radius: float, color: str) -> VGroup:
    """A small lit sphere: base disc, a boolean-clipped night-side shadow
    (so it never pokes outside the disc's own silhouette), and a specular
    highlight -- reads as "shiny" without a real 3D renderer."""
    body = Circle(radius=radius, stroke_width=0, fill_opacity=1, color=color)

    shadow_mask = Circle(radius=radius * 1.05, fill_opacity=1, stroke_width=0)
    shadow_mask.shift(RIGHT * radius * 0.55 + DOWN * radius * 0.5)
    shade = Intersection(
        body, shadow_mask,
        fill_color=SHADOW_INK, fill_opacity=0.45, stroke_width=0,
    )

    highlight = Circle(radius=radius * 0.32, fill_opacity=0.6, stroke_width=0, color=WHITE)
    highlight.move_to(body.get_center() + LEFT * radius * 0.34 + UP * radius * 0.34)

    rim = Circle(radius=radius, stroke_width=1.5, stroke_color=color, stroke_opacity=0.55, fill_opacity=0)

    return VGroup(body, shade, highlight, rim)


def _brain_network(center: np.ndarray, scale: float) -> tuple[VGroup, VGroup, Dot]:
    """A compact neural-network "brain" motif: a hand-authored outline
    (same technique as channel_banner.py's brain, scaled down), a handful
    of connected nodes, and a bright core dot returned separately so the
    caller can pulse it at the "click" moment.

    Returns (static_group, nodes, core) -- static_group holds the outline
    and connection lines (added once, never re-touched); nodes and core
    are animated by the caller.
    """
    outline_points = [
        (-0.95, 0.15), (-0.82, 0.65), (-0.42, 0.93), (0.05, 0.82),
        (0.48, 0.94), (0.88, 0.62), (0.98, 0.12), (0.80, -0.30),
        (0.45, -0.65), (0.00, -0.78), (-0.48, -0.64), (-0.82, -0.38),
        (-0.95, 0.15),
    ]

    outline = VMobject()
    outline.set_points_as_corners([
        np.array([center[0] + x * scale, center[1] + y * scale, 0])
        for x, y in outline_points
    ])
    outline.set_stroke(ORBIT_CYAN, width=1.6, opacity=0.55)
    outline.set_fill(ORBIT_CYAN, opacity=0.06)

    node_positions = [
        (-0.65, 0.45), (-0.25, 0.65), (0.18, 0.50), (0.58, 0.62),
        (-0.72, 0.05), (-0.28, 0.18), (0.15, 0.15), (0.60, 0.18),
        (-0.52, -0.35), (-0.05, -0.38), (0.42, -0.30),
    ]

    nodes = VGroup(*[
        Dot(
            np.array([center[0] + x * scale, center[1] + y * scale, 0]),
            radius=(0.05 if i % 3 else 0.07) * scale,
            color=SUN_GOLD,
        ).set_opacity(0.0)
        for i, (x, y) in enumerate(node_positions)
    ])

    connections = VGroup()
    for i in range(len(node_positions)):
        for j in range(i + 1, len(node_positions)):
            x1, y1 = node_positions[i]
            x2, y2 = node_positions[j]
            if np.hypot(x1 - x2, y1 - y2) < 0.58:
                line = Line(
                    np.array([center[0] + x1 * scale, center[1] + y1 * scale, 0]),
                    np.array([center[0] + x2 * scale, center[1] + y2 * scale, 0]),
                    stroke_width=1, color=ORBIT_CYAN,
                ).set_opacity(0.0)
                connections.add(line)

    core = Dot(center, radius=0.09 * scale, color=WHITE).set_opacity(0)

    return VGroup(outline, connections), nodes, core, connections


class ChannelOutro(Scene):
    def construct(self):
        # ============================================================
        # TIER 1: THE SOLAR SYSTEM (UPPER SCREEN)
        # ============================================================
        solar_center = UP * 1.55

        sun_corona_outer = Dot(point=solar_center, radius=0.52, color=SUN_GOLD).set_opacity(0.08)
        sun_corona = Dot(point=solar_center, radius=0.38, color=SUN_GOLD).set_opacity(0.18)
        sun_mid = Dot(point=solar_center, radius=0.22, color=SUN_GOLD).set_opacity(0.45)
        sun_core = Dot(point=solar_center, radius=0.12, color=WHITE).set_opacity(1.0)
        sun_group = VGroup(sun_corona_outer, sun_corona, sun_mid, sun_core)

        orbit_1 = Ellipse(width=1.6, height=0.75, stroke_color=FAINT_TRACK, stroke_width=1.2).move_to(solar_center)
        orbit_2 = Ellipse(width=2.8, height=1.25, stroke_color=FAINT_TRACK, stroke_width=1.4).move_to(solar_center)
        orbit_3 = Ellipse(width=4.0, height=1.75, stroke_color=FAINT_TRACK, stroke_width=1.2).move_to(solar_center)
        orbits = VGroup(orbit_1, orbit_2, orbit_3)

        p1 = _shiny_planet(0.09, PLANET_TEAL).move_to(orbit_1.point_from_proportion(0.15))
        p2 = _shiny_planet(0.12, PLANET_BLUE).move_to(orbit_2.point_from_proportion(0.55))
        p3 = _shiny_planet(0.10, PLANET_ROSE).move_to(orbit_3.point_from_proportion(0.85))
        planets = VGroup(p1, p2, p3)

        # The brain/neural motif -- tucked beside the sun, roughly where the
        # original zenith beam pointed, small enough to read as a companion
        # icon rather than competing with the solar system for attention.
        brain_center = solar_center + UP * 1.05 + RIGHT * 1.55
        brain_static, brain_nodes, brain_core, brain_connections = _brain_network(brain_center, 0.62)

        aha_label = Text("AHA!", font="Georgia", weight=BOLD, font_size=18, color=SUN_GOLD)
        aha_label.next_to(brain_static, DOWN, buff=0.12)

        solar_system = VGroup(orbits, sun_group, planets)

        # ============================================================
        # TIER 2: EDITORIAL TYPOGRAPHY (CLEAN MID-ZONE)
        # ============================================================
        title = Text("Concepts That Click", font="Georgia", weight=BOLD, font_size=42, color=SPACE_WHITE)
        tagline = Text("COMPLEX IDEAS, MADE CLEAR.", font="Segoe UI", weight=SEMIBOLD, font_size=16, color=ORBIT_CYAN)
        divider = Line(start=LEFT * 2.2, end=RIGHT * 2.2, stroke_color=FAINT_TRACK, stroke_width=1.2)

        text_block = VGroup(title, divider, tagline).arrange(DOWN, buff=0.22)
        text_block.move_to(DOWN * 0.65)

        # ============================================================
        # TIER 3: MINIMALIST SUBSCRIBE DOCK (LOWER EDGE)
        # ============================================================
        dock_w, dock_h = 5.6, 0.58
        dock_frame = RoundedRectangle(
            corner_radius=0.14, width=dock_w, height=dock_h,
            fill_color="#060A12", fill_opacity=0.95,
            stroke_color=FAINT_TRACK, stroke_width=1.2,
        )
        orbit_dot = Dot(point=dock_frame.get_left() + RIGHT * 0.35, radius=0.05, color=ORBIT_CYAN)
        dock_text = Text(
            'Subscribe for your next "Aha!" moment',
            font="Georgia", font_size=15, color=MUTED_SLATE,
        ).move_to(dock_frame.get_center() + RIGHT * 0.12)
        subscribe_dock = VGroup(dock_frame, orbit_dot, dock_text).move_to(DOWN * 2.7)

        # Channel-wide AI-use disclaimer: small, persistent, bottom strip.
        # Static for the whole outro so every video ends with a visible
        # AI disclosure (the upload packet carries the full text).
        ai_note = Text(
            "AI-generated visuals & synthetic voice · made to simplify complex ideas",
            font="Segoe UI",
            font_size=13,
            color=MUTED_SLATE,
        ).move_to(DOWN * 3.5)

        # ============================================================
        # CONTINUOUS ORBITAL UPDATERS
        # ============================================================
        t1 = ValueTracker(0.15)
        t2 = ValueTracker(0.55)
        t3 = ValueTracker(0.85)

        p1.add_updater(lambda m: m.move_to(orbit_1.point_from_proportion(t1.get_value() % 1.0)))
        p2.add_updater(lambda m: m.move_to(orbit_2.point_from_proportion(t2.get_value() % 1.0)))
        p3.add_updater(lambda m: m.move_to(orbit_3.point_from_proportion(t3.get_value() % 1.0)))

        # ============================================================
        # ANIMATION TIMELINE (~5.8s)
        # ============================================================

        # 1. Planetary orbits and Sun emerge quietly (1.0s)
        self.play(
            Create(orbits, lag_ratio=0.1),
            FadeIn(sun_group, scale=0.5),
            FadeIn(planets),
            FadeIn(ai_note),
            t1.animate.set_value(0.35),
            t2.animate.set_value(0.70),
            t3.animate.set_value(0.98),
            run_time=1.0,
            rate_func=linear,
        )

        # 2. Orbital alignment + the brain "clicks on" + title reveals (1.6s
        # total, split into three sub-beats so the brain's nodes can light
        # up in a distinct LaggedStart sequence -- orbital motion keeps
        # advancing across all three so nothing visibly freezes mid-drift.
        light_pulse = Circle(radius=0.2, stroke_color=SUN_GOLD, stroke_width=2.0).move_to(solar_center)
        self.play(
            t1.animate.set_value(0.55),
            t2.animate.set_value(0.85),
            t3.animate.set_value(1.05),
            light_pulse.animate.scale(3.8).set_stroke(opacity=0),
            Create(brain_static, lag_ratio=0.05),
            FadeIn(title, shift=UP * 0.12),
            Create(divider),
            FadeIn(tagline, shift=UP * 0.08),
            run_time=1.0,
            rate_func=linear,
        )
        self.play(
            t1.animate.set_value(0.65),
            t2.animate.set_value(0.95),
            t3.animate.set_value(1.20),
            LaggedStart(
                *[node.animate.set_opacity(0.9) for node in brain_nodes],
                *[line.animate.set_opacity(0.35) for line in brain_connections],
                lag_ratio=0.06,
            ),
            run_time=0.35,
            rate_func=linear,
        )
        self.play(
            t1.animate.set_value(0.72),
            t2.animate.set_value(1.02),
            t3.animate.set_value(1.28),
            brain_core.animate.set_opacity(1).scale(2.2),
            Flash(brain_center, color=SUN_GOLD, line_length=0.18, num_lines=8, flash_radius=0.28),
            FadeIn(aha_label, shift=UP * 0.08),
            run_time=0.25,
            rate_func=linear,
        )

        # 3. Lower dock softly anchors into place (0.6s)
        self.play(
            t1.animate.set_value(0.85),
            t2.animate.set_value(1.10),
            t3.animate.set_value(1.35),
            FadeIn(subscribe_dock, shift=UP * 0.15),
            run_time=0.6,
            rate_func=linear,
        )

        # 4. Seamless orbital drift, held for YouTube's end-screen window (2.6s)
        self.play(
            t1.animate.set_value(1.85),
            t2.animate.set_value(1.70),
            t3.animate.set_value(1.95),
            sun_corona.animate.scale(1.15).set_opacity(0.24),
            run_time=2.6,
            rate_func=linear,
        )
