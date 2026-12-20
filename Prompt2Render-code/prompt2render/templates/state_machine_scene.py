"""Hand-written, tested Manim scene for the state_machine template (see memory_layout_scene)."""
import json
import math
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from manim import (ArcBetweenPoints, Arrow, Create, FadeIn, FadeOut, Indicate,  # noqa: E402
                   RoundedRectangle, Scene, Text, UP, VGroup)

from prompt2render.templates.layout import Box, edge_geometry  # noqa: E402

BG, INK, EDGE, HOT = "#0F141A", "#DDE3EA", "#9AA4B2", "#F2C14E"
PALETTE = ["#4F9DDE", "#5FBF77", "#E0884F", "#B07FE0", "#E06C75", "#56B6C2", "#D19A66", "#98C379"]


def _arc(p, q, mid):
    """An arc p->q bowing through ``mid`` (picks the side that matches)."""
    L = math.dist(p, q) or 1.0
    s = math.dist(mid, ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2))
    if s < 1e-3:
        return Arrow([*p, 0], [*q, 0], buff=0, color=EDGE, stroke_width=4, max_tip_length_to_length_ratio=0.12)
    ang = 4 * math.atan(2 * s / L)
    best = None
    for a in (ang, -ang):
        arc = ArcBetweenPoints([*p, 0], [*q, 0], angle=a, color=EDGE, stroke_width=4)
        m = arc.point_from_proportion(0.5)
        d = math.dist((m[0], m[1]), mid)
        if best is None or d < best[0]:
            best = (d, arc)
    arc = best[1]
    arc.add_tip(tip_length=0.2)
    return arc


def _curve(p, q, mid):
    """The same quadratic the layout audited (layout._bezier), with a tip."""
    from manim import VMobject
    import numpy as np
    if math.dist(mid, ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)) < 1e-3:
        return Arrow([*p, 0], [*q, 0], buff=0, color=EDGE, stroke_width=4, max_tip_length_to_length_ratio=0.12)
    c = (2 * mid[0] - (p[0] + q[0]) / 2, 2 * mid[1] - (p[1] + q[1]) / 2)
    pts = [np.array([(1 - t) ** 2 * p[0] + 2 * (1 - t) * t * c[0] + t * t * q[0],
                     (1 - t) ** 2 * p[1] + 2 * (1 - t) * t * c[1] + t * t * q[1], 0]) for t in np.linspace(0, 1, 32)]
    v = VMobject(color=EDGE, stroke_width=4).set_points_smoothly(pts)
    tip = Arrow(pts[-4], pts[-1], buff=0, color=EDGE, stroke_width=4, tip_length=0.2,
                max_tip_length_to_length_ratio=1.0, max_stroke_width_to_length_ratio=100)
    return VGroup(v, tip)


class TemplateScene(Scene):
    def construct(self):
        job = json.loads(open(os.environ["P2R_TEMPLATE_JOB"], encoding="utf-8").read())
        spec, boxes, slots, dur = job["spec"], job["layout"]["boxes"], job["slots"], job["duration"]
        scale = job["layout"]["scale"]
        self.camera.background_color = BG
        if spec.get("title"):
            self.add(Text(spec["title"], font_size=30, color=INK).to_edge(UP, buff=0.25))
        B = {k: Box(*v) for k, v in boxes.items()}
        mobs = {}
        for n, st in enumerate(spec["states"]):
            b, col = B[st["id"]], PALETTE[n % len(PALETTE)]
            rect = RoundedRectangle(width=b.w, height=b.h, corner_radius=min(0.3, b.h / 2.2), stroke_color=col,
                                    stroke_width=4, fill_color=col, fill_opacity=0.16).move_to([b.cx, b.cy, 0])
            mobs[st["id"]] = VGroup(rect, Text(st["label"], font_size=26 * scale, color=INK).move_to([b.cx, b.cy, 0]))
        order = [s["id"] for s in spec["states"]]
        bends = job["layout"]["bends"]
        for t in spec["transitions"]:
            a, b = B[t["src"]], B[t["dst"]]
            if bends.get(t["id"]) is None:
                p, q = (a.cx - a.w / 4, a.t + 0.04), (a.cx + a.w / 4, a.t + 0.04)
                edge = _arc(p, q, (a.cx, a.t + 0.45))
            else:
                p, q, mid, _ = edge_geometry(a, b, bends[t["id"]])
                edge = _curve(p, q, mid)
            g = VGroup(edge)
            if t.get("label") and f"elbl:{t['id']}" in B:
                lb = B[f"elbl:{t['id']}"]
                g.add(Text(t["label"], font_size=22 * scale, color=HOT).move_to([lb.cx, lb.cy, 0]))
            mobs[t["id"]] = g
        on = set()
        for slot in sorted(slots, key=lambda s: s["start"]):
            beat = spec["beats"][slot["beat"]]
            wait = slot["start"] - self.renderer.time
            if wait > 1 / 60:
                self.wait(wait)
            anims = []
            for x in beat.get("show", []):
                if x in mobs and x not in on:
                    on.add(x)
                    m = mobs[x]
                    anims.append(Create(m) if x not in order else FadeIn(m, scale=0.9))
            for x in beat.get("highlight", []):
                if x in mobs:
                    anims.append(Indicate(mobs[x], color=HOT, scale_factor=1.08))
            for x in beat.get("hide", []):
                if x in on:
                    on.discard(x)
                    anims.append(FadeOut(mobs[x]))
            if anims:
                self.play(*anims, run_time=slot["dur"])
        rest = dur - self.renderer.time
        if rest > 1 / 60:
            self.wait(rest)
