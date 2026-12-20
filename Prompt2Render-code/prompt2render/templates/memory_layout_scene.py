"""Hand-written, tested Manim scene for the memory_layout template.

Run by templates.render() as ``manim ... memory_layout_scene.py TemplateScene``
with P2R_TEMPLATE_JOB pointing at a job JSON {spec, layout, slots, duration}.
Every position comes from the solved layout; every start time from the
solved schedule. This file is the only Manim code on the TEMPLATE path.
"""
import json
import os

from manim import (DOWN, UP, Arrow, Circumscribe, Create, FadeIn, FadeOut,
                   RoundedRectangle, Scene, Text, VGroup)

KIND_COLOR = {"stack": "#4F9DDE", "heap": "#E0884F", "data": "#5FBF77",
              "text": "#B07FE0", "other": "#9AA4B2"}
SHARED_COLOR = "#F2C14E"
BG = "#0F141A"


class TemplateScene(Scene):
    def construct(self):
        job = json.loads(open(os.environ["P2R_TEMPLATE_JOB"], encoding="utf-8").read())
        spec, boxes, slots, dur = job["spec"], job["layout"]["boxes"], job["slots"], job["duration"]
        scale = job["layout"]["scale"]
        self.camera.background_color = BG
        mobs: dict[str, VGroup] = {}

        def place(m, key):
            cx, cy, _, _ = boxes[key]
            return m.move_to([cx, cy, 0])

        for sp in spec["spaces"]:
            mobs[sp["id"]] = place(Text(sp["label"], font_size=28 * scale, weight="BOLD"), f"hdr:{sp['id']}")
        for r in spec["regions"]:
            cx, cy, w, h = boxes[r["id"]]
            shared = isinstance(r["space"], list) and len(r["space"]) > 1
            col = SHARED_COLOR if shared else KIND_COLOR[r["kind"]]
            rect = RoundedRectangle(width=w, height=h, corner_radius=0.08, stroke_color=col,
                                    stroke_width=4 if shared else 3, fill_color=col, fill_opacity=0.12)
            rect.move_to([cx, cy, 0])
            label = place(Text(r["label"], font_size=26 * scale, color=col), f"lbl:{r['id']}")
            mobs[r["id"]] = VGroup(rect, label)
        for it in spec["items"]:
            cx, cy, w, h = boxes[it["id"]]
            chip = RoundedRectangle(width=w, height=h, corner_radius=0.06, stroke_color="#DDE3EA",
                                    stroke_width=2, fill_color="#1E2732", fill_opacity=1).move_to([cx, cy, 0])
            mobs[it["id"]] = VGroup(chip, Text(it["label"], font_size=22 * scale).move_to([cx, cy, 0]))
        arrows = {}
        for n, rel in enumerate(spec.get("relations", [])):
            a, b = mobs[rel["src"]], mobs[rel["dst"]]
            start = a.get_bottom() if a.get_y() > b.get_y() else a.get_top()
            end = b.get_top() if a.get_y() > b.get_y() else b.get_bottom()
            arrows[n] = (rel, Arrow(start, end, buff=0.06, color=SHARED_COLOR, stroke_width=4))

        region_space = {r["id"]: (r["space"] if isinstance(r["space"], list) else [r["space"]])
                        for r in spec["regions"]}
        on: set[str] = set()
        if spec.get("title"):
            self.add(Text(spec["title"], font_size=30, color="#DDE3EA").to_edge(UP, buff=0.25))

        def expand(ids):
            """Showing a space shows its own regions too."""
            out = []
            for x in ids:
                out.append(x)
                out += [r for r, sps in region_space.items() if x in sps and len(sps) == 1]
            return list(dict.fromkeys(out))

        for slot in sorted(slots, key=lambda s: s["start"]):
            beat = spec["beats"][slot["beat"]]
            t = self.renderer.time
            if slot["start"] - t > 1 / 60:
                self.wait(slot["start"] - t)
            anims = []
            for x in expand(beat.get("show", [])):
                if x not in on and x in mobs:
                    on.add(x)
                    anims.append(Create(mobs[x][0]) if x in region_space else FadeIn(mobs[x], shift=0.1 * DOWN))
                    if x in region_space:
                        anims.append(FadeIn(mobs[x][1]))
            for n, (rel, arr) in arrows.items():
                if f"arrow{n}" not in on and rel["src"] in on and rel["dst"] in on:
                    on.add(f"arrow{n}")
                    anims.append(Create(arr))
            for x in beat.get("highlight", []):
                if x in mobs:
                    anims.append(Circumscribe(mobs[x], color=SHARED_COLOR, buff=0.06))
            for x in beat.get("hide", []):
                if x in on and x in mobs:
                    on.discard(x)
                    anims.append(FadeOut(mobs[x]))
            if anims:
                self.play(*anims, run_time=slot["dur"])
        rest = dur - self.renderer.time
        if rest > 1 / 60:
            self.wait(rest)
