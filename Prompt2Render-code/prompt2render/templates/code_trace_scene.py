"""Hand-written, tested Manim scene for the code_trace template (see memory_layout_scene)."""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from manim import (FadeIn, Indicate, Rectangle, RoundedRectangle, Scene, Text,  # noqa: E402
                   ReplacementTransform, UP, VGroup)

from prompt2render.templates.layout import CODE_FONT, Box, code_text  # noqa: E402

BG, INK, MUTED, HOT, PANEL = "#0F141A", "#DDE3EA", "#7F8A99", "#F2C14E", "#161E27"


class TemplateScene(Scene):
    def construct(self):
        job = json.loads(open(os.environ["P2R_TEMPLATE_JOB"], encoding="utf-8").read())
        spec, boxes, slots, dur = job["spec"], job["layout"]["boxes"], job["slots"], job["duration"]
        scale, step_h = job["layout"]["scale"], job["layout"]["line_h"]
        self.camera.background_color = BG
        if spec.get("title"):
            self.add(Text(spec["title"], font_size=30, color=INK).to_edge(UP, buff=0.25))
        B = {k: Box(*v) for k, v in boxes.items()}
        c = B["code"]
        panel = RoundedRectangle(width=c.w, height=c.h, corner_radius=0.12, stroke_color=MUTED,
                                 stroke_width=2, fill_color=PANEL, fill_opacity=1).move_to([c.cx, c.cy, 0])
        lines = VGroup(*[Text(code_text(ln), font=CODE_FONT, font_size=24 * scale, color=INK)
                         .move_to([B[f"line:{k}"].cx, B[f"line:{k}"].cy, 0]) for k, ln in enumerate(spec["lines"])])
        bar = Rectangle(width=c.w - 0.12, height=step_h, stroke_width=0, fill_color=HOT, fill_opacity=0.18)
        bar.move_to([c.cx, lines[0].get_y(), 0]).set_opacity(0)
        cells, vals = VGroup(), {}
        for v in spec["vars"]:
            k, vb = B[f"var:{v['id']}"], B[f"val:{v['id']}"]
            cells.add(Rectangle(width=k.w, height=k.h, stroke_color=MUTED, stroke_width=2).move_to([k.cx, k.cy, 0]),
                      Text(v["label"], font_size=22 * scale, color=MUTED).move_to([k.cx, k.cy, 0]),
                      Rectangle(width=vb.w, height=vb.h, stroke_color=MUTED, stroke_width=2).move_to([vb.cx, vb.cy, 0]))
            vals[v["id"]] = Text("?", font_size=22 * scale, color=MUTED).move_to([vb.cx, vb.cy, 0])
        self.play(FadeIn(panel), FadeIn(lines), FadeIn(cells), *[FadeIn(t) for t in vals.values()],
                  run_time=min(0.6, max(0.2, (slots[0]["start"] if slots else 0.6))))
        self.add(bar)
        steps, state, cur, shown = spec["steps"], {}, -1, {}
        for slot in sorted(slots, key=lambda s: s["start"]):
            beat = spec["beats"][slot["beat"]]
            wait = slot["start"] - self.renderer.time
            if wait > 1 / 60:
                self.wait(wait)
            anims = []
            k = beat.get("step")
            if k is not None and k != cur:
                # apply every step up to k so a skipped step never leaves a stale value
                state = {}
                for st in steps[:k + 1]:
                    state.update(st["values"])
                cur = k
                # centre the bar on the drawn glyphs, not the layout row (ascenders vary)
                anims.append(bar.animate.set_opacity(0.18).move_to([c.cx, lines[steps[k]["line"]].get_y(), 0]))
                for vid, val in state.items():
                    if vid in vals and shown.get(vid) != str(val):
                        vb = B[f"val:{vid}"]
                        new = Text(str(val), font_size=22 * scale, color=HOT if vid in steps[k]["values"] else INK)
                        new.move_to([vb.cx, vb.cy, 0])
                        # replace, never re-morph: chained Transforms on one Text leave glyph debris
                        anims.append(ReplacementTransform(vals[vid], new))
                        vals[vid], shown[vid] = new, str(val)
            marks = [Indicate(vals[x], color=HOT) for x in beat.get("highlight", []) if x in vals]
            # a value change and a highlight on the same mobject must not share a play:
            # Manim lets the last one win, which reverts the change
            if anims and marks:
                self.play(*anims, run_time=slot["dur"] * 0.55)
                self.play(*marks, run_time=slot["dur"] * 0.45)
            elif anims or marks:
                self.play(*(anims or marks), run_time=slot["dur"])
        rest = dur - self.renderer.time
        if rest > 1 / 60:
            self.wait(rest)
