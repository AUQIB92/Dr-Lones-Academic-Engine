"""Manim label + belt-flow layer for the machine engine, drawn on black and
pixel-aligned to the station-line frames (1920x1080). Config comes from the
JSON file in $P2R_MACHINE_LABELS (written by machine.render)."""
import json
import os

from manim import (BLACK, BOLD, DOWN, LEFT, WHITE, Circle, Create, Dot, FadeIn, FadeOut,
                   GrowFromCenter, GrowFromPoint, Indicate, LaggedStart, Line,
                   RoundedRectangle, Scene, Text, ValueTracker, VGroup, always_redraw, config)
import numpy as np

CFG = json.loads(open(os.environ["P2R_MACHINE_LABELS"], encoding="utf-8").read())
FONT = "Menlo"
CHAR_PX = 20.5   # measured chip width per character at font 16 (1080p)
ROWS = (66, 166)


def P(x, y):
    return np.array([(x - 960) * config.frame_width / 1920, (540 - y) * config.frame_height / 1080, 0])


def layout(anchors, names, subs):
    """Two staggered rows of chips; no chip overlaps another in its row."""
    widths = [max(len(n), len(s)) * CHAR_PX + 40 for n, s in zip(names, subs)]
    targets = []
    for r in range(2):
        idx = [i for i in range(len(anchors)) if i % 2 == r]
        xs = []
        for i in idx:
            x = min(max(anchors[i][0], widths[i] / 2 + 20), 1900 - widths[i] / 2)
            if xs:
                j = idx[len(xs) - 1]
                x = max(x, xs[-1] + widths[j] / 2 + widths[i] / 2 + 24)
            xs.append(x)
        # pull the row back inside the frame if the sweep pushed it out
        over = (xs[-1] + widths[idx[-1]] / 2) - 1900 if xs else 0
        if over > 0:
            xs = [x - over for x in xs]
        for i, x in zip(idx, xs):
            targets.append((i, (x, ROWS[r])))
    return [t for _, t in sorted(targets)]


class Labels(Scene):
    def hold_until(self, t):
        dt = t - self.renderer.time
        if dt > 0.02:
            self.wait(dt)

    def construct(self):
        self.camera.background_color = BLACK
        anchors, acts, cols = CFG["anchors"], CFG["acts"], CFG["colors"]
        names, subs, dur = CFG["names"], CFG["subs"], CFG["dur"]
        if CFG.get("layout") == "stack":
            # one chip beside each shelf, at that shelf's height
            right = max(a[0] for a in anchors) + 330
            targets = [(min(right, 1700), min(max(a[1] - 150, 60), 900)) for a in anchors]
        else:
            targets = layout(anchors, names, subs)
        legs = [[P(*q) for q in leg] for leg in CFG["legs"]]

        def point(leg, u):
            seg = [(a, b, float(np.linalg.norm(b - a))) for a, b in zip(leg, leg[1:])]
            d = u * (sum(l for _, _, l in seg) or 1.0)
            for a, b, l in seg:
                if d <= l:
                    return a + (b - a) * (d / l if l else 0)
                d -= l
            return leg[-1]

        clock = ValueTracker(0)
        clock.add_updater(lambda m, dt: m.increment_value(dt))
        self.add(clock)
        reach = ValueTracker(0)

        def flow():
            g = VGroup()
            r = reach.get_value()
            for seg in range(len(legs)):
                if seg >= r:
                    break
                frac = min(1.0, r - seg)
                for k in range(5):
                    u = (clock.get_value() * 0.45 + k / 5) % 1.0
                    if u > frac:
                        continue
                    p = point(legs[seg], u)
                    g.add(Dot(p, radius=0.05, color=cols[seg]).set_opacity(0.95))
                    g.add(Dot(p, radius=0.13, color=cols[seg]).set_opacity(0.18))
            return g

        self.add(always_redraw(flow))
        chips = []
        for s, t0 in enumerate(acts):
            self.hold_until(t0)
            col = cols[s]
            anchor = P(*anchors[s])
            name = Text(names[s], font=FONT, font_size=16, color=WHITE, weight=BOLD)
            body = VGroup(name)
            if subs[s]:
                body.add(Text(subs[s], font=FONT, font_size=15, color=col))
            body.arrange(DOWN, aligned_edge=LEFT, buff=0.1)
            box = RoundedRectangle(corner_radius=0.12, width=body.width + 0.4, height=body.height + 0.3,
                                   stroke_color=col, stroke_width=2.5, fill_color=col, fill_opacity=0.16)
            chip = VGroup(box, body).move_to(P(*targets[s]))
            body.move_to(box)
            end = chip.get_bottom()
            leader = Line(end, anchor, color=col, stroke_width=2.5)
            dot = Dot(anchor, radius=0.07, color=col)
            ring = Circle(radius=0.07, color=col, stroke_width=4).move_to(anchor)
            glow = VGroup(*[Circle(radius=r, stroke_width=0, fill_color=col, fill_opacity=0.10).move_to(anchor)
                            for r in (0.35, 0.6, 0.9)])
            gap = (acts[s + 1] if s + 1 < len(acts) else dur) - t0
            k = min(1.0, max(0.35, gap / 3.5))  # squeeze the intro on short beats
            self.play(*[c.animate.set_opacity(0.45) for c in chips], reach.animate.set_value(s + 1),
                      FadeIn(glow, scale=0.4), GrowFromCenter(dot), run_time=1.0 * k)
            self.play(Create(leader), ring.animate.scale(6).set_stroke(opacity=0), run_time=0.7 * k)
            self.remove(ring)
            self.play(GrowFromPoint(chip, end), run_time=0.6 * k)
            self.play(Indicate(body[-1], color=WHITE, scale_factor=1.12), FadeOut(glow), run_time=0.9 * k)
            chips.append(VGroup(chip, leader, dot))
        if dur - self.renderer.time > 2.4:
            self.hold_until(dur - 2.0)
            self.play(*[c.animate.set_opacity(1) for c in chips], run_time=0.4)
            self.play(LaggedStart(*[Indicate(c[0], color=cols[i], scale_factor=1.06) for i, c in enumerate(chips)],
                                  lag_ratio=0.12), run_time=1.2)
        self.hold_until(dur)
