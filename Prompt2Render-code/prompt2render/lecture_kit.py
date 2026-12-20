"""Manim kit for the right-hand pane of a side-by-side lecture.

The Remotion ``Lecture`` composition shows the C listing on the left and a
Manim clip on the right. Each clip is rendered full-frame (1920x1080) but only
x >= 940 px is shown and the header covers the top 58 px, so in Manim units
every mobject must stay inside x in [0.35, 6.65], y in [-3.75, 3.2], centred
on ``CX``. Scenes import this module and never place a code panel themselves:
the code is Remotion's job, which is what keeps it on screen in every section.

Timing: a scene waits on narration cues from ``section_NN.json`` (written by
:mod:`prompt2render.lecture_build`). ``self.at(k)`` = sentence k starts.
``self.go`` stretches every fixed run time by ``SLOW`` (teaching pace) and
clamps it so it never runs past its sentence, so the clip length always
equals the section length. With ``P2R_LECTURE_MEASURE`` set, nothing is
timed: the scene records how many seconds each beat's animations ask for, and
the build lengthens beats that would otherwise squeeze their animation.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np
from manim import *  # noqa: F401,F403 -- scenes do `from prompt2render.lecture_kit import *`
from manim import (BOLD, DOWN, LEFT, PI, RIGHT, UP, DashedLine, RoundedRectangle,
                   Scene, Text, Transform, Triangle, VGroup, config)
from manim.animation.animation import prepare_animation
from manim.animation.transform import _MethodAnimation

config.background_color = "#0B1020"
for _cls in (Text, MarkupText):  # noqa: F405
    _cls.set_default(font="Segoe UI")

TIMELINE = Path(os.environ.get("P2R_LECTURE_TIMELINE", "build/timeline"))
SLOW = float(os.environ.get("P2R_LECTURE_SLOW", "1.8"))
MEASURE = os.environ.get("P2R_LECTURE_MEASURE")

CX = 3.5
LEFT_X, RIGHT_X = 0.4, 6.6
PANE_W = RIGHT_X - LEFT_X

BG = "#0B1020"
CELL = "#16213d"
EDGE = "#3b4d7a"
INK = "#e6edf3"
DIM = "#8b98b8"
I_C = "#ffd54a"      # outer index / pass
J_C = "#22d3ee"      # inner index / scan
MIN_C = "#f472b6"    # tracked index (min, key, pivot)
OK_C = "#4ade80"     # sorted / correct
BAD_C = "#f87171"    # wrong / rejected
SWAP_C = "#fb923c"   # writes / swaps
VIOLET = "#c084fc"
MONO = "Consolas"

#: Remotion theme; colour roles here and in ``LEGEND_KEYS`` match the kit's.
THEME = {
    "bg": "#0b1020", "panel": "#111a2e", "panelEdge": "#22304f",
    "codeBg": "#0d1526", "codeEdge": "#22304f", "text": "#e6edf3",
    "dim": "#8b98b8", "lineNo": "#4d5b74", "kw": "#ff7b72", "type": "#7ee787",
    "fn": "#d2a8ff", "num": "#79c0ff", "str": "#a5d6ff", "com": "#8b949e",
    "hlBg": "rgba(255,213,74,0.13)", "hlBar": "#ffd54a", "accent": "#ffd54a",
    "head": "#22d3ee", "iC": "#ffd54a", "jC": "#22d3ee", "minC": "#f472b6",
    "okC": "#4ade80", "swapC": "#fb923c", "badC": "#f87171", "violet": "#c084fc",
}
LEGEND_KEYS = ("iC", "jC", "minC", "okC", "swapC", "badC", "violet")


def T(s, size=28, color=INK, **kw):
    return Text(str(s), font_size=size, color=color, **kw)


def M(s, size=28, color=INK, **kw):
    return Text(str(s), font_size=size, color=color, font=MONO, **kw)


def fit(m, w=PANE_W, h=None):
    if m.width > w:
        m.scale_to_fit_width(w)
    if h is not None and m.height > h:
        m.scale_to_fit_height(h)
    return m


def card(text, color=EDGE, w=PANE_W, h=0.8, size=26, ink=INK):
    box = RoundedRectangle(corner_radius=0.14, width=w, height=h,
                           stroke_color=color, stroke_width=2.5,
                           fill_color=CELL, fill_opacity=1)
    lab = fit(T(text, size, ink), w - 0.4, h - 0.16)
    return VGroup(box, lab.move_to(box))


#: Every Arr built in this process; the measure pass reports their values.
ARRAYS: list = []


def _shown(t) -> str:
    """A Text's current string: Transform keeps the source object but not its .text."""
    return getattr(t, "_p2r_text", t.text)


class Arr:
    """A row of value cells with fixed slots; cells move, slots don't."""

    def __init__(self, vals, y=0.9, w=1.0, gap=0.2, idx=True, size=34,
                 tags=None):
        n = len(vals)
        self.w, self.y = w, y
        span = n * w + (n - 1) * gap
        x0 = CX - span / 2 + w / 2
        self.pos = [np.array([x0 + k * (w + gap), y, 0.0]) for k in range(n)]
        self.cells = []
        ARRAYS.append(self)
        for k, v in enumerate(vals):
            box = RoundedRectangle(corner_radius=0.12, width=w, height=w,
                                   stroke_color=EDGE, stroke_width=3,
                                   fill_color=CELL, fill_opacity=1)
            lab = T(v, size, INK, weight=BOLD)
            g = VGroup(box, lab.move_to(box))
            if tags and tags[k]:
                tag = T(tags[k][0], 18, tags[k][1], weight=BOLD)
                tag.move_to(box.get_corner(DR) + np.array([-0.17, 0.17, 0]))  # noqa: F405
                lab.shift(LEFT * 0.06 + UP * 0.04)
                box.set_stroke(tags[k][1])
                g.add(tag)
            g.move_to(self.pos[k])
            self.cells.append(g)
        self.idx = VGroup(*[T(k, 20, DIM).move_to(p + DOWN * (w / 2 + 0.24))
                            for k, p in enumerate(self.pos)])
        self.idx_y = y - w / 2 - 0.24

    def group(self, with_idx=True):
        g = VGroup(*self.cells)
        if with_idx:
            g.add(self.idx)
        return g

    def box(self, k):
        return self.cells[k][0]

    def value(self, k):
        return _shown(self.cells[k][1])

    def swap(self, a, b):
        """Animations that arc cells a and b past each other (play with go)."""
        ca, cb = self.cells[a], self.cells[b]
        anims = [ca.animate(path_arc=-PI * 0.6).move_to(self.pos[b]),
                 cb.animate(path_arc=-PI * 0.6).move_to(self.pos[a])]
        self.cells[a], self.cells[b] = cb, ca
        return anims

    def set_sorted(self, k):
        return self.box(k).animate.set_fill("#123527").set_stroke(OK_C)

    def wall_x(self, k):
        """x of the boundary just before slot k."""
        if k <= 0:
            return self.pos[0][0] - self.w / 2 - 0.1
        if k >= len(self.pos):
            return self.pos[-1][0] + self.w / 2 + 0.1
        return (self.pos[k - 1][0] + self.pos[k][0]) / 2

    def wall(self, k):
        x = self.wall_x(k)
        return DashedLine([x, self.y + self.w / 2 + 0.3, 0],
                          [x, self.y - self.w / 2 - 0.05, 0],
                          color=OK_C, stroke_width=4, dash_length=0.12)


class Marker(VGroup):
    """A coloured triangle with a name, pointing at a cell from above/below."""

    def __init__(self, name, color, up=True, size=24):
        tri = Triangle(fill_color=color, fill_opacity=1, stroke_width=0)
        tri.scale(0.13)
        if up:
            tri.rotate(PI)
        lab = T(name, size, color, weight=BOLD)
        if up:
            lab.next_to(tri, UP, buff=0.06)
        else:
            lab.next_to(tri, DOWN, buff=0.06)
        super().__init__(tri, lab)
        self.up = up

    def spot(self, arr, k, level=0):
        """Target centre for pointing at slot k (level stacks below)."""
        x = arr.pos[k][0] if k < len(arr.pos) else arr.pos[-1][0] + (arr.w + 0.2)
        if self.up:
            y = arr.y + arr.w / 2 + 0.08 + self.height / 2
        else:
            y = arr.idx_y - 0.22 - self.height / 2 - level * 0.72
        return np.array([x, y, 0.0])


def counters(c=0, s=0, y=-3.3, first="comparisons", second="swaps"):
    cl = T(f"{first}: {c}", 24, J_C)
    sl = T(f"{second}: {s}", 24, SWAP_C)
    return VGroup(cl, sl).arrange(RIGHT, buff=0.9).move_to([CX, y, 0])


def set_counters(g, c, s, first="comparisons", second="swaps"):
    return Transform(g, counters(c, s, g.get_y(), first, second))


def _family_ids(anim) -> set[int]:
    """ids of every mobject an animation moves (groups: their members')."""
    subs = getattr(anim, "animations", None)
    if subs is not None:  # AnimationGroup, LaggedStart, Succession
        return set().union(*(_family_ids(s) for s in subs))
    m = getattr(anim, "mobject", None)
    return {id(x) for x in m.get_family()} if m is not None else set()


def _rebase(anim):
    """A later wave starts from what the earlier ones left. An .animate chain
    copied its mobject when the line ran (before an earlier wave moved it), so
    replay the chain on the mobject as it is now."""
    if isinstance(anim, _MethodAnimation):
        tgt = anim.mobject.copy()
        for item in anim.methods:
            item.method.__func__(tgt, *item.args, **item.kwargs)
        anim.mobject.target = anim.target_mobject = tgt
    for sub in getattr(anim, "animations", None) or []:
        _rebase(sub)
    return anim


class LScene(Scene):
    """Base scene: one section, timed by its narration cues."""

    STEM = "01"

    def setup(self):
        data = json.loads((TIMELINE / f"section_{self.STEM}.json").read_text(encoding="utf-8"))
        cues = data["cues"]
        self.T = [float(cues[f"s{k}"]) for k in range(len(cues))]
        self.D = float(data["duration"])
        self.b = 0
        self.filling = False  # rt already sized from left(): don't stretch
        self.need = [0.0] * len(self.T)
        self.say = None
        self.seen: set[int] = set()
        self.issues: dict[str, int] = {}
        self.trace: dict[str, dict] = {}
        ARRAYS.clear()

    @property
    def now(self):
        return self.renderer.time

    def at(self, k):
        """Wait until narration sentence k starts."""
        self.b = k
        if MEASURE:
            if self.seen:
                self.trace[str(max(self.seen))] = self._snap()
            self.seen.add(k)
            return
        dt = self.T[k] - self.now
        if dt > 1 / 60:
            self.wait(dt)

    def left(self):
        """Seconds left in the current sentence."""
        end = self.T[self.b + 1] if self.b + 1 < len(self.T) else self.D
        if MEASURE:
            return max(0.3, end - self.T[self.b] - self.need[self.b] - 0.06)
        return end - self.now - 0.06

    def go(self, *anims, rt=1.0, **kw):
        """Play animations; never use self.play directly. Animations that
        touch the same mobject play one after another (see _waves)."""
        if not self.filling:
            rt *= SLOW
        for n, wave in enumerate(self._waves(anims)):
            if n:
                wave = [_rebase(a) for a in wave]
            if MEASURE:
                self.need[self.b] += rt
                notes = self._text_targets(wave)
                self.play(*wave, run_time=1 / 30, **kw)
                self._note_text(notes)
                self._audit()
                continue
            self.play(*wave, run_time=max(0.15, min(rt, self.left())), **kw)

    @staticmethod
    def _waves(anims):
        """Split one go() into back-to-back plays so no play animates a
        mobject twice. Manim runs every animation on the shared family and the
        last one wins: arr.swap(0, 4) with arr.box(4).animate in the same
        play left the box in its old slot and hid the moved value under its
        neighbour. A clashing animation plays after the one it clashes with,
        in the order written."""
        waves, placed = [], []
        for a in map(prepare_animation, anims):  # .animate builders -> Animations
            fam = _family_ids(a)
            w = max((i + 1 for f, i in placed if f & fam), default=0)
            if w == len(waves):
                waves.append([])
            waves[w].append(a)
            placed.append((fam, w))
        return waves or [list(anims)]

    def fill(self, on=True):
        """While on, rt values are already sized from left(): don't stretch."""
        self.filling = on

    def finish(self):
        """Hold to the end of the section. Call last in construct()."""
        if MEASURE:
            if self.seen:
                self.trace[str(max(self.seen))] = self._snap()
            Path(MEASURE).write_text(json.dumps({
                "need": [round(x, 3) for x in self.need],
                "seen": sorted(self.seen),
                "trace": self.trace,
                "issues": [f"{msg} (sentence {b})" for msg, b in self.issues.items()],
            }), encoding="utf-8")
            return
        dt = self.D - self.now
        if dt > 1 / 60:
            self.wait(dt)

    @staticmethod
    def _text_targets(anims):
        """Before play: each Transform's (anim, [(source Text, new string)])."""
        out = []
        for a in anims:
            if not isinstance(a, Transform) or getattr(a, "target_mobject", None) is None:
                continue
            src = [t for t in a.mobject.get_family() if isinstance(t, Text)]
            dst = [t for t in a.target_mobject.get_family() if isinstance(t, Text)]
            if len(src) == len(dst):
                out.append((a, [(s, _shown(t)) for s, t in zip(src, dst)]))
        return out

    @staticmethod
    def _landed(a) -> bool:
        """After play: did the Transform end on its target? Another animation
        in the same go() (Indicate, Wiggle, .animate on a parent) restores
        what it started from, and then the new text never shows."""
        if a.rate_func(1.0) < 0.999:  # there_and_back etc. return by design
            return True
        want = getattr(a, "target_copy", None)
        if want is None:
            return True
        got, want = a.mobject.family_members_with_points(), want.family_members_with_points()
        if len(got) != len(want):
            return True  # cannot compare: trust it
        return all(p.points.shape == q.points.shape and np.allclose(p.points, q.points, atol=1e-3)
                   for p, q in zip(got, want))

    def _note_text(self, notes):
        """Remember what each Transformed Text now reads -- only if it landed."""
        for a, pairs in notes:
            if any(_shown(s) != new for s, new in pairs) and not self._landed(a):
                old = " ".join(_shown(s) for s, _ in pairs)[:30]
                new = " ".join(n for _, n in pairs)[:30]
                self.issues.setdefault(
                    f'"{old}" -> "{new}" never shows: another animation in the same go() '
                    "resets it (e.g. Indicate(arr.cells[k]) - indicate arr.box(k) instead)",
                    self.b)
                continue
            for s, new in pairs:
                s._p2r_text = new

    def _snap(self) -> dict:
        """What is on screen now: array values by slot, and visible text."""
        counts: dict[str, int] = {}  # insertion order = first seen
        seen: set[int] = set()

        def walk(m):
            if isinstance(m, Text):
                s = _shown(m).strip()
                if s and m.get_fill_opacity() > 0.05 and id(m) not in seen:
                    seen.add(id(m))
                    counts[s] = counts.get(s, 0) + 1
                return
            for sub in m.submobjects:
                walk(sub)

        on = set()
        for m in self.mobjects:
            on.update(id(x) for x in m.get_family())
            walk(m)
        arrays = [[_shown(c[1]) for c in a.cells] for a in ARRAYS
                  if any(id(c) in on for c in a.cells)]
        # Repeats matter to the fact check (two nodes holding 60 mid-delete).
        texts = [s if n == 1 else f"{s} (x{n})" for s, n in counts.items()]
        return {"arrays": arrays, "text": texts[:16]}

    def _audit(self):
        """Measure mode only: note mobjects off the pane and text on text."""
        texts = []

        def walk(m):
            if isinstance(m, Text):
                texts.append(m)
                return
            for sub in m.submobjects:
                walk(sub)

        for m in self.mobjects:
            if (isinstance(m, VMobject) and m.get_fill_opacity() == 0  # noqa: F405
                    and m.get_stroke_opacity() == 0):
                continue
            if m.width < 1e-3 and m.height < 1e-3:
                continue
            l, r = m.get_left()[0], m.get_right()[0]
            b, t = m.get_bottom()[1], m.get_top()[1]
            if l < 0.3 or r > 6.7 or b < -3.8 or t > 3.25:
                name = type(m).__name__
                cx, cy = (l + r) / 2, (b + t) / 2
                hint = (" - it sits at the origin: an empty Text (\"\" or \" \") has no "
                        "position, so .move_to(empty_text) lands at (0, 0); move to "
                        "arr.pos[k] or a coordinate instead"
                        if abs(cx) < 0.6 and abs(cy) < 0.6 else "")
                self.issues.setdefault(
                    f"{name} outside the visible pane: x {l:.2f}..{r:.2f}, "
                    f"y {b:.2f}..{t:.2f}{hint}", self.b)
            walk(m)
        texts = [x for x in texts if _shown(x).strip() and x.get_fill_opacity() > 0.05]
        for i, p in enumerate(texts):
            for q in texts[i + 1:]:
                w = min(p.get_right()[0], q.get_right()[0]) - max(p.get_left()[0], q.get_left()[0])
                h = min(p.get_top()[1], q.get_top()[1]) - max(p.get_bottom()[1], q.get_bottom()[1])
                if w <= 0 or h <= 0:
                    continue
                small = min(p.width * p.height, q.width * q.height) or 1
                if w * h / small > 0.25:
                    self.issues.setdefault(
                        f'text "{_shown(p)[:30]}" overlaps text "{_shown(q)[:30]}"', self.b)

    def headline(self, text, color=DIM, size=26):
        return fit(T(text, size, color, weight=BOLD), h=0.95).move_to([CX, 2.85, 0])

    def tell(self, text, color=INK, rt=0.6, y=-2.35):
        """One short status line under the animation, replaced in place."""
        new = fit(T(text, 28, color, weight=BOLD), h=0.85).move_to([CX, y, 0])
        if self.say is None:
            self.say = new
            self.go(FadeIn(new), rt=rt)  # noqa: F405
        else:
            self.go(Transform(self.say, new), rt=rt)


#: The contract the scene generator is given. Keep in step with the code above.
KIT_API = '''
from prompt2render.lecture_kit import *   # brings in manim too

Pane: only x in [0.35, 6.65], y in [-3.75, 3.2] is visible; centre x is CX = 3.5.
y = 2.85 is the headline row; y = -2.35 is the status line; y = -3.3 counters.
Never draw code: the C listing is already on screen on the left.

Colours: INK (text), DIM, I_C (outer index, yellow), J_C (inner index, cyan),
MIN_C (tracked index: min/key/pivot, pink), OK_C (sorted, green),
BAD_C (wrong, red), SWAP_C (swap/write, orange), VIOLET, CELL, EDGE.

T(text, size=28, color=INK, weight=BOLD?)  -> Text;  M(text, size) -> monospace Text
fit(mobj, w=PANE_W) shrinks to the pane width.   card(text, color) -> boxed label
Arr(vals, y=0.9, w=1.0, gap=0.2, tags=None)  row of value cells, fixed slots
    .cells[k] (VGroup box+label), .idx (index labels), .group(), .box(k), .value(k)
    .swap(a, b) -> list of arc animations (cells list is updated for you)
    A go() never animates one cell twice at once: if two of its animations
    touch the same cell (swap + .box(k).animate, Transform + Indicate), they
    play one after another in the order written.
    .set_sorted(k) -> animation; .wall(k) -> DashedLine before slot k; .pos[k]
    At most 7 cells with w=1.0; use w=0.75 for 8-10 cells.
Marker(name, color, up=True)  triangle+label; .spot(arr, k, level=0) -> point
    up=True points down from above the cell; up=False points up from below.
counters(c, s, first="comparisons", second="swaps") / set_counters(g, c, s) -> anim

class S03(LScene):          # class name is S + section stem; STEM matches
    STEM = "03"
    def construct(self):
        ...build mobjects...
        self.at(0)          # sentence 0 starts: animate what it says
        self.go(FadeIn(x), rt=1.0)        # ALWAYS go(), never self.play()
        self.at(1)          # call at(k) for EVERY sentence k, in order
        self.tell("min_idx = 4", MIN_C)   # status line
        ...
        self.finish()       # last line
self.left() = seconds left in this sentence. For a loop of n steps inside one
sentence: self.fill(); per = max(0.8, self.left() / n); ...go(..., rt=per)...;
self.fill(False).
'''


#: A verified scene (Selection Sort, findMin line by line) shown to the generator.
EXAMPLE_SCENE = '''
from prompt2render.lecture_kit import *


class S02(LScene):
    STEM = "02"

    def construct(self):
        a = Arr([64, 25, 12, 22, 11], y=1.1)
        head = fit(M("findMin(arr, 0, 5)", 28, INK)).move_to([CX, 2.85, 0])
        mvar = T("min_idx = ?", 28, MIN_C, weight=BOLD).move_to([CX - 1.55, -2.35, 0])
        cmpn = T("comparisons: 0", 24, J_C).move_to([CX + 1.55, -2.35, 0])
        VY = np.array([CX, -1.35, 0])
        verdict = T(" ", 30).move_to(VY)
        jm = Marker("j", J_C, up=False)
        mm = Marker("min", MIN_C, up=True)

        self.at(0)
        self.go(LaggedStart(*[FadeIn(c, shift=UP * 0.3) for c in a.cells],
                            lag_ratio=0.12), FadeIn(a.idx), FadeIn(head), rt=1.8)
        self.at(1)
        self.go(FadeIn(mvar, shift=UP * 0.2), rt=0.8)
        self.at(2)
        mm.move_to(mm.spot(a, 0))
        self.go(FadeIn(mm, shift=DOWN * 0.2), a.box(0).animate.set_stroke(MIN_C),
                Transform(mvar, T("min_idx = 0", 28, MIN_C, weight=BOLD).move_to(mvar)),
                rt=0.9)
        self.at(3)
        jm.move_to(jm.spot(a, 1))
        self.go(FadeIn(jm, shift=UP * 0.2), FadeIn(cmpn), rt=0.8)

        steps = [(1, "25 < 64", True), (2, "12 < 25", True),
                 (3, "22 < 12", False), (4, "11 < 12", True)]
        cur = 0
        for n, (j, txt, ok) in enumerate(steps):
            self.at(4 + n)
            if j != 1:
                self.go(jm.animate.move_to(jm.spot(a, j)), rt=0.5)
            v = T(f"{txt}  {'✓' if ok else '✗'}", 34, OK_C if ok else BAD_C,
                  weight=BOLD).move_to(VY)
            self.go(Transform(verdict, v), Indicate(a.cells[j], color=J_C, scale_factor=1.08),
                    Transform(cmpn, T(f"comparisons: {n + 1}", 24, J_C).move_to(cmpn)),
                    rt=0.8)
            if ok:
                self.go(mm.animate.move_to(mm.spot(a, j)),
                        a.box(cur).animate.set_stroke(EDGE),
                        a.box(j).animate.set_stroke(MIN_C),
                        Transform(mvar, T(f"min_idx = {j}", 28, MIN_C, weight=BOLD).move_to(mvar)),
                        rt=0.8)
                cur = j
        self.at(8)
        self.go(jm.animate.move_to(jm.spot(a, 5)).set_opacity(0.4),
                Transform(verdict, T("j = 5 = n  →  stop", 30, DIM, weight=BOLD).move_to(VY)),
                rt=0.8)
        self.go(Transform(verdict, T("return 4", 34, MIN_C, weight=BOLD).move_to(VY)),
                Flash(a.cells[4], color=MIN_C), rt=0.9)
        self.at(9)
        self.go(FadeOut(jm), Transform(verdict, T("every element checked once", 30, INK).move_to(VY)),
                rt=0.8)
        total = T("4 comparisons = n − 1", 30, J_C, weight=BOLD).move_to([CX, -3.25, 0])
        box = SurroundingRectangle(total, color=J_C, buff=0.14, corner_radius=0.1)
        self.go(FadeIn(total, shift=UP * 0.2), rt=0.7)
        self.go(Create(box), rt=0.6)
        self.finish()
'''
