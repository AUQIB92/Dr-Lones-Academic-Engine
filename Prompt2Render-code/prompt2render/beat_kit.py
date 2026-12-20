"""Manim kit for full-frame, beat-synced explainer scenes (the ``beat`` engine).

A scene subclasses :class:`Beat`, and animates each narration sentence at the
moment it is spoken: ``self.at(k)`` waits until sentence k starts, ``self.go``
plays. Sentence times come from ``build/beat/timeline/<stem>.json`` (written
by :mod:`prompt2render.beat` from the alignment), so the clip length always
equals the section's narration.

With ``P2R_BEAT_MEASURE`` set nothing is timed or rendered: the scene runs on
a virtual clock and records what a reviewer would catch on a contact sheet --
mobjects off the frame, text on text, text across a box edge or a line, text
too small, too many words, beats that start late, long static stretches --
plus the text each sentence leaves on screen (for the fact check). The engine
feeds those findings back to the scene writer.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np
from manim import *  # noqa: F401,F403 -- scenes do `from prompt2render.beat_kit import *`
from manim import (BOLD, DOWN, LEFT, NORMAL, ORIGIN, RIGHT, UP, Circle, Cross, Ellipse,
                   FadeOut, Line, MathTex, Mobject, Rectangle, RoundedRectangle, Scene,
                   SurroundingRectangle, Text, Transform, VGroup, VMobject, config)

MEASURE = os.environ.get("P2R_BEAT_MEASURE")

BG = "#0b1020"
INK = "#e8ecf4"
DIM = "#8b95ab"
BLUE = "#4cc9f0"
GREEN = "#6ee7a0"
RED = "#ff6b6b"
AMBER = "#ffc857"
ORANGE = "#ff9f43"
VIOLET = "#b69cff"
PINK = "#f472b6"
PANEL = "#141b33"
MUTED = "#5b6478"   # stale / inactive / greyed-out
EMPTY = "#232b45"   # empty slot

config.background_color = BG


def _pick_font(names):
    try:
        import manimpango
        have = set(manimpango.list_fonts())
    except Exception:
        return names[-1]
    return next((n for n in names if n in have), names[-1])


FONT = os.environ.get("P2R_BEAT_FONT") or _pick_font(
    ["Helvetica Neue", "Inter", "Segoe UI", "Arial", "DejaVu Sans", "Sans"])
MONO = os.environ.get("P2R_BEAT_MONO") or _pick_font(
    ["JetBrains Mono", "Menlo", "Consolas", "DejaVu Sans Mono", "Monospace"])

# Frame is 14.22 x 8. Content stays inside the safe area; the header row is the
# kit's (section title), so content tops out below it.
SAFE_X = 6.75
SAFE_BOTTOM = -3.8
SAFE_TOP = 3.8
HEADER_Y = 2.8      # content top when the scene has a title
MIN_TEXT = 22       # font size below which text is unreadable at 1080p
MIN_MATH = 28
MAX_WORDS = 60      # visible at once
MAX_TEXT_WORDS = 12  # in one Text


def T(s, size=30, color=INK, weight=NORMAL, **kw):
    """Text in the kit font."""
    kw.setdefault("font", FONT)
    return Text(str(s), font_size=size, color=color, weight=weight, **kw)


def B(s, size=30, color=INK, **kw):
    """Bold text."""
    return T(s, size, color, weight=BOLD, **kw)


def M(s, size=28, color=INK, **kw):
    """Monospace text (code, identifiers, bit strings)."""
    return T(s, size, color, font=MONO, **kw)


def fit(m, w=12.6, h=None):
    """Shrink a mobject to at most w wide (and h tall). Returns it."""
    if m.width > w:
        m.scale_to_fit_width(w)
    if h is not None and m.height > h:
        m.scale_to_fit_height(h)
    return m


def lines(*rows, size=28, color=INK, gap=0.18, align=ORIGIN):
    """Rows stacked top to bottom. Strings become T(row, size, color)."""
    g = VGroup(*[r if isinstance(r, Mobject) else T(r, size, color) for r in rows])
    g.arrange(DOWN, buff=gap, aligned_edge=align)
    return g


def box(w, h, color=BLUE, fill=None, op=0.16, r=0.14, sw=3):
    """Rounded panel: coloured stroke, faint fill of the same colour."""
    return RoundedRectangle(width=w, height=h, corner_radius=min(r, w / 2.01, h / 2.01),
                            stroke_color=color, stroke_width=sw,
                            fill_color=fill or color, fill_opacity=op)


def card(w, h, color, head, *body, head_size=30, body_size=24, gap=0.2):
    """Panel with a bold heading and body rows, shrunk to fit inside.
    card[0] is the panel, card[1] the text group."""
    b = box(w, h, color)
    rows = [B(head, head_size, color)] + [T(x, body_size, INK) if isinstance(x, str) else x
                                          for x in body]
    txt = VGroup(*rows).arrange(DOWN, buff=gap)
    fit(txt, w - 0.4, h - 0.3)
    txt.move_to(b)
    return VGroup(b, txt)


def chip(text, color=AMBER, size=26):
    """A small pill label. chip[0] is the pill, chip[1] the text."""
    t = B(text, size, color)
    b = box(t.width + 0.5, t.height + 0.32, color, op=0.14, r=0.2, sw=2.5)
    return VGroup(b, t.move_to(b))


def cell(w=0.8, h=0.8, color=BLUE, label=None, size=24, op=0.85, tcolor=None):
    """One filled cell, optional centred label. cell[0] rect, cell[1] label."""
    r = Rectangle(width=w, height=h, stroke_color=BG, stroke_width=2,
                  fill_color=color, fill_opacity=op)
    g = VGroup(r)
    if label is not None:
        dark = str(color).lower() in (EMPTY, PANEL, MUTED, BG)
        g.add(fit(B(label, size, tcolor or (INK if dark else BG)), w - 0.12, h - 0.08).move_to(r))
    return g


class Cells(VGroup):
    """A row / column / grid of cells in a frame.

    Cells(8, rows=1) is a row of 8; Cells(8, cols=1) a column; Cells(12, cols=4)
    a 3x4 grid. ``.cells[i]`` is cell i (row-major), ``.frame`` the outline.
    ``.paint(i, color, label=None)`` returns the animations that recolour cell i.
    """

    def __init__(self, n, cols=None, rows=None, w=0.8, h=0.8, colors=None, labels=None,
                 gap=0.06, frame=DIM, size=22):
        super().__init__()
        if cols is None:
            cols = n if rows in (None, 1) else int(np.ceil(n / rows))
        colors = colors or [BLUE] * n
        self.size = size
        self.cells = VGroup(*[cell(w, h, colors[i], labels[i] if labels else None, size)
                              for i in range(n)])
        self.cells.arrange_in_grid(rows=int(np.ceil(n / cols)), cols=cols, buff=gap)
        self.frame = SurroundingRectangle(self.cells, color=frame, buff=0.1, stroke_width=3,
                                          corner_radius=0.08)
        self.add(self.frame, self.cells)

    def paint(self, i, color, label=None):
        c = self.cells[i]
        anims = [c[0].animate.set_fill(color, opacity=0.85)]
        if label is not None:
            dark = str(color).lower() in (EMPTY, PANEL, MUTED, BG)
            new = fit(B(label, self.size, INK if dark else BG),
                      c[0].width - 0.12, c[0].height - 0.08).move_to(c[0])
            if len(c) > 1:
                anims.append(Transform(c[1], new))
            else:
                c.add(new.set_opacity(0))
                anims.append(c[1].animate.set_opacity(1))
        return anims


def hbar(w, h, parts, sw=3):
    """Horizontal stacked bar. parts = [(fraction, color), ...] (fractions sum
    to <= 1). hbar[i] is segment i; hbar[-1] is the outline."""
    g = VGroup()
    x = -w / 2
    for frac, col in parts:
        seg = Rectangle(width=max(w * frac, 1e-3), height=h, stroke_width=0,
                        fill_color=col, fill_opacity=0.9)
        seg.move_to([x + w * frac / 2, 0, 0])
        x += w * frac
        g.add(seg)
    g.add(Rectangle(width=w, height=h, stroke_color=INK, stroke_width=sw))
    return g


def strike(mob, color=RED, sw=6):
    """A line through a mobject (deleted / wrong)."""
    ln = Line(mob.get_left(), mob.get_right(), color=color, stroke_width=sw)
    ln._p2r_over = True
    return ln


def cross(mob, color=RED, sw=8, scale=1.0):
    """A big X over a mobject (rejected / impossible)."""
    c = Cross(mob, stroke_color=color, stroke_width=sw).scale(scale)
    for m in c.get_family():
        m._p2r_over = True
    return c


# --------------------------------------------------------------- audit -----

def _shown(t) -> str:
    """What a text mobject reads now (a Transform keeps the source object)."""
    s = getattr(t, "_p2r_text", None)
    if s is not None:
        return s
    return (getattr(t, "original_text", None) or getattr(t, "text", None)
            or getattr(t, "tex_string", "") or "")


def _is_text(m) -> bool:
    return isinstance(m, (Text, MathTex))


def _visible(m) -> bool:
    if not isinstance(m, VMobject):
        return True
    try:
        return m.get_fill_opacity() > 0.05 or (m.get_stroke_opacity() > 0.05
                                               and m.get_stroke_width() > 0.01)
    except Exception:
        return True


def _bbox(m):
    return (m.get_left()[0], m.get_right()[0], m.get_bottom()[1], m.get_top()[1])


def _area(b) -> float:
    return max(0.0, b[1] - b[0]) * max(0.0, b[3] - b[2])


def _inter(a, b) -> float:
    w = min(a[1], b[1]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[2], b[2])
    return w * h if w > 0 and h > 0 else 0.0


def _text_size(m) -> float:
    try:
        return float(m.font_size)
    except Exception:
        return 99.0


class Beat(Scene):
    """One section, timed by its narration sentences.

    Set ``STEM`` (section stem) and optionally ``TITLE`` (header row).
    """

    STEM = "01"
    TITLE = ""

    # ------------------------------------------------------------ setup --
    def setup(self):
        self.camera.background_color = BG
        d = json.loads(self._timeline_path().read_text(encoding="utf-8"))
        self.starts = [float(x) for x in d["starts"]]
        self.ends = [float(x) for x in d["ends"]]
        self.dur = float(d["dur"])
        self.b = -1
        self._vt = 0.0            # virtual clock (measure mode)
        self._last_change = 0.0
        self.seen: list[int] = []
        self.issues: dict[str, int] = {}
        self.trace: dict[str, dict] = {}
        self.sheet: list[float] = []   # moments worth a look: the fullest frames
        self._acc: list[str] = []
        self.comp: list[list[float]] = []
        self._pic_t0 = 0.0
        self.head = None
        if self.TITLE:
            t = fit(B(self.TITLE, 40, INK), 12.0, 0.78).to_edge(UP, buff=0.42)
            rule = Line(LEFT * 1.2, RIGHT * 1.2, color=BLUE, stroke_width=4)
            rule.next_to(t, DOWN, buff=0.16)
            self.head = VGroup(t, rule)
            self.add(self.head)

    def _timeline_path(self) -> Path:
        p = os.environ.get("P2R_BEAT_TIMELINE")
        if p:
            p = Path(p)
            return p / f"{self.STEM}.json" if p.is_dir() else p
        proj = Path(os.environ.get("P2R_PROJECT_DIR", "."))
        return proj / "build" / "beat" / "timeline" / f"{self.STEM}.json"

    # ------------------------------------------------------------ clock --
    @property
    def now(self) -> float:
        return self._vt if MEASURE else float(self.renderer.time)

    def t(self, k) -> float:
        """Start time of sentence k."""
        return self.starts[k]

    def left(self) -> float:
        """Seconds until the next sentence starts (or the section ends)."""
        nxt = self.starts[self.b + 1] if 0 <= self.b + 1 < len(self.starts) else self.dur
        return max(0.0, nxt - self.now)

    def until(self, t):
        """Hold until section time t (seconds)."""
        t = min(float(t), self.dur)
        if MEASURE:
            self._vt = max(self._vt, t)
            return
        gap = t - self.now
        if gap > 1 / 60:
            self.wait(gap)

    def hold(self, seconds):
        self.until(self.now + seconds)

    def at(self, k, lead=0.0):
        """Wait until narration sentence k starts (lead: this much earlier)."""
        t = max(0.0, self.starts[k] - lead)
        if MEASURE:
            if self.seen:
                self.trace[str(self.seen[-1])] = self._snap()
            if self.seen and k < self.seen[-1]:
                self._issue(f"self.at({k}) called after self.at({self.seen[-1]}): "
                            "call at(k) once per sentence, in order", k)
            late = self._vt - self.starts[k]
            if late > 0.6:
                self._issue(f"sentence {k} is animated {late:.1f}s late: the animations of "
                            f"sentence {self.b} run {late:.1f}s past its end; shorten their rt "
                            "or drop a step", k)
            still = t - self._last_change
            if still > 7.5 and self.seen:
                self._issue(f"nothing changes on screen for {still:.0f}s before sentence {k}: "
                            f"add a step during sentence {self.b} (use "
                            f"self.until(self.t({self.b}) + x) to place it mid-sentence)", k)
            if not self.seen or k != self.seen[-1]:
                self.seen.append(k)
        self.b = k
        self.until(t)

    # ------------------------------------------------------------- play --
    def go(self, *anims, rt=0.8, **kw):
        """Play animations for rt seconds. Never call self.play directly."""
        if not anims:
            return
        if MEASURE:
            notes = self._text_targets(anims)
            self.play(*anims, run_time=1 / 30, **kw)
            self._note_text(notes)
            self._vt += rt
            self._last_change = self._vt
            self._audit()
            self._collect()
            return
        room = self.dur - self.now
        if room <= 1 / 30:
            rt = 1 / 30
        self.play(*anims, run_time=max(1 / 30, min(rt, max(room, 1 / 30))), **kw)

    def _compose(self):
        """At a fullest frame (before a clear, at the end): is the picture big
        enough, centred, and using the frame's height?"""
        head_ids = {id(x) for x in self.head.get_family()} if self.head is not None else set()
        bs = [_bbox(m) for m in self.mobjects
              if id(m) not in head_ids and _visible_any(m) and (m.width > 1e-3 or m.height > 1e-3)]
        if not bs:
            return
        l, r = min(b[0] for b in bs), max(b[1] for b in bs)
        bot, top = min(b[2] for b in bs), max(b[3] for b in bs)
        w, h, cx = r - l, top - bot, (l + r) / 2
        self.comp.append([round(self._vt, 2), round(w, 2), round(h, 2), round(cx, 2), round(bot, 2)])
        shown, self._pic_t0 = self._vt - self._pic_t0, self._vt
        if shown < 10.0:   # a short opener or a one-line bridge may be small
            return
        if w < 7.0 and h < 3.0:
            self._issue(f"the finished picture is small ({w:.1f} x {h:.1f} of a 13 x 6.3 "
                        "frame): scale the drawing up so it fills the frame")
        elif abs(cx) > 1.3 and w < 9.0:
            self._issue(f"the finished picture sits off to one side (centre x = {cx:.1f}): "
                        "centre it or balance it with something on the other side")
        elif bot > -1.2:
            self._issue(f"the lower half of the frame is empty (nothing below y = {bot:.1f}): "
                        "enlarge the drawing or move it down so it uses y -3.4..2.6")

    def clear(self, *keep, rt=0.5):
        """Fade out everything except the header and ``keep``."""
        if MEASURE:
            held = self._vt - self._last_change
            if self._last_change > 0 and held < 0.9 and len(self.mobjects) > 1:
                self._issue(f"the picture is cleared {held:.1f}s after its last step: hold "
                            "it at least 1 s (clear later, or make the last step earlier)")
            self.sheet.append(round(self._vt, 2))
            self._compose()
        kept = {id(m) for m in keep}
        if self.head is not None:
            kept.add(id(self.head))
        gone = [m for m in self.mobjects if id(m) not in kept]
        for m in gone:
            m.clear_updaters()
        if gone:
            self.go(*[FadeOut(m) for m in gone], rt=rt)

    def finish(self):
        """Hold to the end of the section. Call last in construct()."""
        if not MEASURE:
            self.until(self.dur)
            return
        if self.seen:
            self.trace[str(self.seen[-1])] = self._snap()
        over = self._vt - self.dur
        if over > 0.5:
            self._issue(f"the scene runs {over:.1f}s past the end of the narration: "
                        "shorten the last animations", self.b)
        still = self.dur - self._last_change
        if still > 9.0:
            self._issue(f"nothing changes on screen for the last {still:.0f}s: add a "
                        "closing step in the final sentence", self.b)
        self.sheet.append(round(min(self._vt, self.dur), 2))
        self._compose()
        Path(MEASURE).write_text(json.dumps({
            "seen": self.seen, "trace": self.trace, "sheet": self.sheet, "comp": self.comp,
            "end": round(self._vt, 2), "dur": self.dur,
            "issues": [f"{msg} (sentence {b})" for msg, b in self.issues.items()],
        }), encoding="utf-8")

    # ------------------------------------------------------------ audit --
    def _issue(self, msg: str, b=None):
        self.issues.setdefault(msg, self.b if b is None else b)

    @staticmethod
    def _text_targets(anims):
        out = []
        for a in anims:
            if not isinstance(a, Transform) or getattr(a, "target_mobject", None) is None:
                continue
            if getattr(a, "replace_mobject_with_target_in_scene", False):
                continue
            src = [x for x in a.mobject.get_family() if _is_text(x)]
            dst = [x for x in a.target_mobject.get_family() if _is_text(x)]
            if len(src) == len(dst):
                out.append([(s, _shown(d)) for s, d in zip(src, dst)])
        return out

    @staticmethod
    def _note_text(notes):
        for pairs in notes:
            for s, new in pairs:
                s._p2r_text = new

    def _leaves(self):
        """(texts, boxes, strokes) currently visible."""
        texts, boxes, strokes, seen = [], [], [], set()

        def walk(m):
            if id(m) in seen:
                return
            seen.add(id(m))
            if _is_text(m):
                if _shown(m).strip() and _visible_text(m):
                    texts.append(m)
                return
            if isinstance(m, VMobject) and len(m.points) and _visible(m):
                if isinstance(m, (Rectangle, Circle, Ellipse)):
                    if m.width > 0.25 and m.height > 0.25:
                        boxes.append(m)
                elif (m.get_fill_opacity() < 0.05 and not getattr(m, "_p2r_over", False)
                      and type(m).__name__ not in ("ArrowTriangleFilledTip", "ArrowTip")):
                    strokes.append(m)
            for sub in m.submobjects:
                walk(sub)

        for m in self.mobjects:
            walk(m)
        return texts, boxes, strokes

    def _collect(self):
        """Add what is visible now to the current sentence's text list."""
        texts, _, _ = self._leaves()
        for x in texts:
            s = " ".join(_shown(x).split())
            if s and s not in self._acc:
                self._acc.append(s)

    def _snap(self) -> dict:
        """Everything the sentence showed (also text it cleared again), then
        start the next sentence's list from what is still on screen."""
        self._collect()
        out, self._acc = self._acc[:30], []
        self._collect()
        return {"text": out}

    def _audit(self):
        k = self.b
        top = HEADER_Y if self.head is not None else SAFE_TOP
        head_ids = {id(x) for x in self.head.get_family()} if self.head is not None else set()
        for m in self.mobjects:
            if id(m) in head_ids or not _visible_any(m):
                continue
            if m.width < 1e-3 and m.height < 1e-3:
                continue
            l, r, b, t = _bbox(m)
            if l < -SAFE_X or r > SAFE_X or b < SAFE_BOTTOM or t > top:
                self._issue(f"{_describe(m)} is outside the frame: x {l:.2f}..{r:.2f}, "
                            f"y {b:.2f}..{t:.2f} (allowed x -{SAFE_X}..{SAFE_X}, "
                            f"y {SAFE_BOTTOM}..{top})", k)
        texts, boxes, strokes = self._leaves()
        texts = [x for x in texts if id(x) not in head_ids]
        words = 0
        for x in texts:
            s = _shown(x)
            n = len(s.split()) if isinstance(x, Text) else 1
            words += n
            if isinstance(x, Text) and n > MAX_TEXT_WORDS:
                self._issue(f'a full sentence is on screen ("{s[:40]}...", {n} words): '
                            "use a short label of at most 8 words", k)
            size, floor = _text_size(x), (MIN_TEXT if isinstance(x, Text) else MIN_MATH)
            if size < floor - 0.5:
                self._issue(f'text "{s[:30]}" is too small to read (size {size:.0f}, '
                            f"minimum {floor}): make it bigger or show fewer things", k)
        if words > MAX_WORDS:
            self._issue(f"too much text on screen at once ({words} words): keep keywords "
                        "only and self.clear() earlier steps", k)
        tb = [(x, _bbox(x)) for x in texts]
        for i, (p, pb) in enumerate(tb):
            for q, qb in tb[i + 1:]:
                small = min(_area(pb), _area(qb)) or 1.0
                if _inter(pb, qb) / small > 0.2:
                    self._issue(f'text "{_shown(p)[:30]}" overlaps text "{_shown(q)[:30]}"', k)
        bb = [(m, _bbox(m)) for m in boxes[:400]]
        for x, xb in tb:
            a = _area(xb) or 1.0
            for m, mb in bb:
                frac = _inter(xb, mb) / a
                if 0.15 < frac < 0.85:
                    self._issue(f'text "{_shown(x)[:30]}" crosses the edge of a '
                                f"{type(m).__name__} ({mb[1] - mb[0]:.1f} wide): move it fully "
                                "inside or fully outside, or fit() it to the box", k)
                    break
        if strokes and tb:
            pts = []
            for m in strokes[:200]:
                try:
                    n = 8 if isinstance(m, Line) else 40
                    pts.append(np.array([m.point_from_proportion(a)
                                         for a in np.linspace(0, 1, n)])[:, :2])
                except Exception:
                    continue
            if pts:
                pts = np.concatenate(pts)
                for x, (l, r, b, t) in tb:
                    dx, dy = (r - l) * 0.12, (t - b) * 0.2
                    hit = ((pts[:, 0] > l + dx) & (pts[:, 0] < r - dx)
                           & (pts[:, 1] > b + dy) & (pts[:, 1] < t - dy))
                    if hit.any():
                        self._issue(f'a line or curve runs through text "{_shown(x)[:30]}": '
                                    "move the label clear of it", k)


def _visible_text(m) -> bool:
    """Glyphs carry the opacity; a MathTex parent has no points of its own."""
    try:
        fam = m.family_members_with_points()
        return any(x.get_fill_opacity() > 0.05 for x in fam[:12]) if fam else False
    except Exception:
        return True


def _visible_any(m) -> bool:
    fam = m.family_members_with_points() if hasattr(m, "family_members_with_points") else [m]
    return any(_visible(x) for x in fam[:50]) if fam else False


def _describe(m) -> str:
    for x in m.get_family():
        if _is_text(x) and _shown(x).strip():
            return f'{type(m).__name__} with text "{_shown(x)[:30]}"'
    return type(m).__name__


#: The contract the scene writer is given. Keep in step with the code above.
KIT_API = '''
from prompt2render.beat_kit import *   # brings in manim too

Frame: 14.2 wide x 8 tall, origin at the centre. The header row (TITLE) is drawn
for you. Content must stay inside x -6.5..6.5, y -3.6..2.7. Rows that work:
y = 2.2 sub-heading, y = -3.2 one-line takeaway.

Colours (colour = meaning, keep it consistent through the scene):
INK text, DIM secondary text/axes, BLUE neutral/data, GREEN good/fast/valid,
RED bad/slow/error, AMBER the key term or attention, ORANGE, VIOLET, PINK,
MUTED stale/inactive, EMPTY empty slot, PANEL, BG.

T(text, size=30, color=INK) -> Text;  B(...) bold;  M(...) monospace (code, bits)
fit(mobj, w, h=None) shrinks a mobject to at most w wide; use it for any label
    that must sit inside a box.
lines(*rows, size=28, gap=0.18) rows stacked top to bottom (strings or mobjects)
box(w, h, color, op=0.16) rounded panel
card(w, h, color, head, *body, head_size=30, body_size=24) panel + heading + rows
chip(text, color) small pill label
cell(w, h, color, label=None, size=24) one filled cell
Cells(n, cols=None, rows=None, w=0.8, h=0.8, colors=None, labels=None, frame=DIM)
    a row (default), column (cols=1) or grid of cells; .cells[i], .frame,
    .paint(i, color, label=None) -> list of animations
hbar(w, h, [(fraction, color), ...]) stacked horizontal bar; [i] segment, [-1] outline
strike(mob) line through a mobject;  cross(mob) big X over it
Plain Manim is available too: MathTex, Axes (+ ax.plot, ax.c2p), Arrow,
CurvedArrow, Line, Brace, Dot, ValueTracker, always_redraw, VGroup, Indicate,
FadeIn, FadeOut, Create, Write, GrowArrow, Transform, ReplacementTransform ...

class Scene03(Beat):        # class name is Scene + section stem
    STEM = "03"
    TITLE = "Short Section Title"
    def construct(self):
        self.at(0)                      # sentence 0 starts: animate what it says
        self.go(FadeIn(x), rt=0.8)      # ALWAYS go(); never self.play / self.wait
        self.at(1)                      # call at(k) for EVERY sentence, in order
        self.go(Create(arrow), FadeIn(label), rt=1.0)
        self.until(self.t(1) + 3.0)     # a second step 3 s into sentence 1
        self.go(Indicate(x), rt=0.8)
        self.at(4, lead=0.4)            # start 0.4 s before sentence 4
        self.clear()                    # fade out everything but the header
        ...
        self.finish()                   # last line
self.t(k) start of sentence k; self.left() seconds until the next sentence;
self.until(t) hold until section time t; self.clear(*keep) fade the rest out.
'''


#: A verified scene in this style (from "Why your SSD slows down when it is
#: almost full"; sentence 0..11, 71 s).
EXAMPLE_SCENE = '''
from prompt2render.beat_kit import *


class Scene10(Beat):
    STEM = "10"
    TITLE = "Every Extra Write Costs Lifetime"

    def construct(self):
        self.at(0)
        a = B("write amplification costs more than speed", 36, INK).move_to(UP * 0.8)
        self.go(FadeIn(a, shift=UP * 0.2), rt=0.8)
        self.at(1)
        b = B("it costs lifetime", 46, RED).next_to(a, DOWN, buff=0.5)
        self.go(FadeIn(b, scale=1.2), rt=0.7)

        # --- one block wearing out: a counter and a bar that fill together ---
        self.at(2, lead=0.4)
        self.clear(rt=0.4)
        blk = Cells(8, cols=1, w=3.0, h=0.36, frame=AMBER).move_to(LEFT * 4.2 + DOWN * 0.3)
        blk_t = B("one block", 30, AMBER).next_to(blk, UP, buff=0.18)
        n = ValueTracker(0)
        cnt_t = T("program / erase cycles", 28, DIM).move_to(RIGHT * 2.4 + UP * 1.8)
        cnt = always_redraw(lambda: B(f"{int(n.get_value()):,}", 54, INK).move_to(RIGHT * 2.4 + UP * 0.9))
        LW = 7.0
        lim = Rectangle(width=LW, height=0.55, stroke_color=INK, stroke_width=3).move_to(RIGHT * 2.4 + DOWN * 0.3)
        wear = always_redraw(lambda: Rectangle(
            width=max(LW * n.get_value() / 3000, 1e-3), height=0.55, stroke_width=0,
            fill_color=interpolate_color(ManimColor(GREEN), ManimColor(RED), n.get_value() / 3000),
            fill_opacity=0.9).align_to(lim, LEFT).align_to(lim, DOWN))
        lim_t = T("limit: a few thousand cycles for 3-bit cells", 26, DIM).next_to(lim, DOWN, buff=0.2)
        self.go(FadeIn(blk), FadeIn(blk_t), FadeIn(cnt_t), FadeIn(cnt), FadeIn(lim), FadeIn(wear), rt=0.8)
        self.go(*[c[0].animate.set_fill(RED, 0.6) for c in blk.cells], n.animate.set_value(1), rt=0.5)
        self.go(*[c[0].animate.set_fill(BLUE, 0.85) for c in blk.cells], rt=0.5)
        self.at(3)
        self.go(FadeIn(lim_t), rt=0.5)
        self.go(n.animate.set_value(3000), *[c[0].animate.set_fill(MUTED, 0.85) for c in blk.cells],
                rt=6.0, rate_func=linear)
        worn = B("can no longer hold data reliably", 30, RED).next_to(lim_t, DOWN, buff=0.35)
        self.go(FadeIn(worn), rt=0.6)

        # --- wear = host writes x WA: an equation built one term per sentence ---
        self.at(4, lead=0.4)
        self.clear(rt=0.4)
        host = card(4.0, 1.8, BLUE, "what you write", "host writes", head_size=30, body_size=26).move_to(LEFT * 4.4 + UP * 1.2)
        times = B("×  WA  =", 40, AMBER).move_to(UP * 1.2)
        drv = card(4.0, 1.8, RED, "what the drive writes", "flash wear", head_size=28, body_size=26).move_to(RIGHT * 4.4 + UP * 1.2)
        self.go(FadeIn(host), rt=0.7)
        self.at(5)
        self.go(FadeIn(drv), rt=0.7)
        self.at(6)
        self.go(FadeIn(times), rt=0.7)

        self.at(7)
        BW = 8.0

        def life(label, color, y):
            t = B(label, 30, color)
            o = Rectangle(width=BW, height=0.6, stroke_color=INK, stroke_width=3)
            f = Rectangle(width=BW, height=0.6, stroke_width=0, fill_color=color, fill_opacity=0.9).move_to(o)
            g = VGroup(t, VGroup(f, o)).arrange(RIGHT, buff=0.4).move_to(DOWN * y)
            return g, f

        g1, f1 = life("WA = 1.33", GREEN, 1.0)
        g2, f2 = life("WA = 4", RED, 2.1)
        g2[1].align_to(g1[1], LEFT)
        g2[0].align_to(g1[0], LEFT)
        lt = T("flash lifetime left, same daily work", 26, DIM).next_to(g1, UP, buff=0.25)
        self.go(FadeIn(g1), FadeIn(g2), FadeIn(lt), rt=0.8)
        self.go(f1.animate.stretch_to_fit_width(BW * 0.75, about_edge=LEFT),
                f2.animate.stretch_to_fit_width(BW * 0.25, about_edge=LEFT), rt=4.0, rate_func=linear)
        x3 = B("used up 3× faster", 32, RED).next_to(g2, DOWN, buff=0.3)
        self.go(FadeIn(x3), rt=0.6)

        # --- wear levelling: uneven bars become even ---
        self.at(8, lead=0.4)
        self.clear(rt=0.4)
        vals = [2800, 400, 2900, 600, 3100, 500, 2700, 800]
        even, H = 1750, 3.2
        bars, nums = VGroup(), VGroup()
        for i, v in enumerate(vals):
            r = Rectangle(width=0.9, height=H * v / 3200, stroke_width=0, fill_color=RED if v > 2000 else GREEN,
                          fill_opacity=0.9).move_to([-5.25 + i * 1.5, -2.4, 0], aligned_edge=DOWN)
            bars.add(r)
            nums.add(B(f"{v}", 24, INK).next_to(r, UP, buff=0.1))
        base = Line([-6.2, -2.4, 0], [6.2, -2.4, 0], color=DIM, stroke_width=3)
        cap = T("erase count of each block", 28, DIM).move_to(DOWN * 3.0)
        self.go(FadeIn(base), FadeIn(bars, lag_ratio=0.1), FadeIn(nums), FadeIn(cap), rt=1.0)
        self.at(9)
        self.until(self.t(9) + 4.6)
        arrows = VGroup(*[Arrow([bars[i].get_x(), 2.2, 0], [bars[i].get_x(), nums[i].get_top()[1] + 0.1, 0],
                                color=BLUE, stroke_width=6, buff=0) for i in (1, 3, 5, 7)])
        steer = B("new writes go to the freshest blocks", 30, BLUE).move_to(UP * 2.5)
        self.go(FadeIn(steer), LaggedStart(*[GrowArrow(a) for a in arrows], lag_ratio=0.2), rt=1.4)
        self.at(10)
        an = []
        for i in range(8):
            nb = Rectangle(width=0.9, height=H * even / 3200, stroke_width=0, fill_color=AMBER,
                           fill_opacity=0.9).move_to([bars[i].get_x(), -2.4, 0], aligned_edge=DOWN)
            an += [Transform(bars[i], nb), Transform(nums[i], B(f"{even}", 24, INK).next_to(nb, UP, buff=0.1))]
        wl = B("wear levelling", 40, AMBER).move_to(UP * 1.9)
        self.go(*an, FadeOut(arrows), FadeOut(steer), FadeIn(wl), rt=1.6)
        self.at(11)
        cost = T("evens out the wear, at the cost of a few extra copies", 28, INK).next_to(wl, DOWN, buff=0.25)
        self.go(FadeIn(cost), rt=0.7)
        self.finish()
'''


#: A second verified scene: diagrams, a plot and a timeline (sentences 0..14, 67 s).
EXAMPLE_SCENE_2 = '''
from prompt2render.beat_kit import *

V, S, E = BLUE, MUTED, EMPTY   # valid, stale, erased


def drive(spec, name, color):
    """spec: one string of 20 chars (v/s/e) per block; a block is 2 x 10 pages."""
    m = {"v": V, "s": S, "e": E}
    blocks = VGroup(*[Cells(20, cols=2, w=0.42, h=0.27, colors=[m[c] for c in b], gap=0.04)
                      for b in spec]).arrange(RIGHT, buff=0.16)
    fr = SurroundingRectangle(blocks, color=color, buff=0.22, stroke_width=3, corner_radius=0.12)
    g = VGroup(blocks, fr, B(name, 32, color).next_to(fr, UP, buff=0.18))
    g.blocks = blocks
    return g


class Scene07(Beat):
    STEM = "07"
    TITLE = "Why Almost Full Means Slow"

    def construct(self):
        self.at(0)
        f = MathTex(r"WA=\\frac{1}{1-u}", color=AMBER, font_size=64).move_to(UP * 1.2)
        self.go(Write(f), rt=1.2)
        self.at(1)
        q = B("what decides u ?", 38, INK).next_to(f, DOWN, buff=0.6)
        self.go(FadeIn(q), Indicate(f, color=INK, scale_factor=1.08), rt=0.8)
        self.at(2)
        a = B("mostly: how full your drive is", 36, GREEN).next_to(q, DOWN, buff=0.5)
        self.go(FadeIn(a), rt=0.8)

        # --- two drives side by side: the picture carries the numbers ---
        self.at(3, lead=0.5)
        self.clear(rt=0.5)
        legend = VGroup(*[VGroup(Square(0.3, stroke_color=DIM, stroke_width=1, fill_color=c, fill_opacity=0.9),
                                 T(n, 24, DIM)).arrange(RIGHT, buff=0.15)
                          for c, n in ((V, "valid"), (S, "stale"), (E, "erased"))])
        legend.arrange(RIGHT, buff=0.6).move_to(DOWN * 3.45)
        half = drive(["vssssvsssvssvssssvss", "svvsvssvsvvssvsvsvsv", "eeeeeeeeeeeeeeeeeeee"], "50% full", GREEN)
        half.move_to(LEFT * 3.4 + UP * 0.45)
        self.go(FadeIn(half), FadeIn(legend), rt=0.9)
        self.at(4)
        self.go(half.blocks[0].frame.animate.set_stroke(AMBER, 6), rt=0.6)
        v1 = T("best victim: 5 of 20 valid", 26, AMBER).next_to(half, DOWN, buff=0.25)
        self.go(FadeIn(v1), rt=0.5)
        self.at(5)
        r1 = MathTex(r"u=0.25\\quad\\Rightarrow\\quad WA=1.33", color=GREEN, font_size=44).next_to(v1, DOWN, buff=0.3)
        self.go(Write(r1), rt=1.0)

        self.at(6)
        full = drive(["vvvvvvvvvvvvvvvvvvvv", "vvvvvsvvvvvvvvsvvvvv", "vvvvvvvvvvvvvvvvvvee"], "95% full", RED)
        full.move_to(RIGHT * 3.4 + UP * 0.45)
        self.go(FadeIn(full), rt=0.9)
        self.at(7)
        v2 = T("best victim: 18 of 20 valid", 26, AMBER).next_to(full, DOWN, buff=0.25)
        self.go(full.blocks[1].frame.animate.set_stroke(AMBER, 6), FadeIn(v2), rt=0.7)
        self.at(8)
        r2 = MathTex(r"u=0.9\\quad\\Rightarrow\\quad WA=10", color=RED, font_size=44).next_to(v2, DOWN, buff=0.3)
        self.go(Write(r2), rt=1.0)

        # --- the curve, drawn while the narrator names it ---
        self.until(self.t(8) + 2.2)
        self.clear(rt=0.5)
        ax = Axes(x_range=[0, 1, 0.25], y_range=[0, 12, 2], x_length=8.2, y_length=4.4, tips=False,
                  axis_config={"color": DIM, "stroke_width": 3, "include_ticks": True})
        ax.move_to(LEFT * 1.0 + DOWN * 0.7)
        xl = MathTex("u", color=INK, font_size=44).next_to(ax.x_axis, RIGHT, buff=0.2)
        yl = MathTex("WA", color=INK, font_size=44).next_to(ax.y_axis, UP, buff=0.15)
        xt = VGroup(*[T(s, 22, DIM).next_to(ax.c2p(x, 0), DOWN, buff=0.18)
                      for x, s in ((0, "0"), (0.25, "0.25"), (0.5, "0.5"), (0.75, "0.75"), (1, "1"))])
        curve = ax.plot(lambda u: 1 / (1 - u), x_range=[0, 0.915, 0.005], color=AMBER, stroke_width=6)
        self.go(FadeIn(ax), FadeIn(xl), FadeIn(yl), FadeIn(xt), rt=0.6)
        self.go(Create(curve), rt=1.8, rate_func=linear)
        pts = VGroup()
        for u, lab, col in ((0.25, "1.33", GREEN), (0.5, "2", GREEN), (0.75, "4", ORANGE), (0.9, "10", RED)):
            d = Dot(ax.c2p(u, 1 / (1 - u)), radius=0.1, color=col)
            pts.add(VGroup(d, B(lab, 26, col).next_to(d, UL, buff=0.08)))
        self.go(FadeIn(pts, lag_ratio=0.3), rt=0.8)

        # --- second cost: a timeline whose segments grow in real time ---
        self.at(9)
        self.clear(rt=0.4)
        sec = B("second cost: waiting", 38, AMBER).move_to(UP * 2.2)
        self.go(FadeIn(sec), rt=0.6)

        def seg(w, col, label):
            r = Rectangle(width=w, height=0.75, stroke_color=BG, stroke_width=3, fill_color=col, fill_opacity=0.9)
            return VGroup(r, B(label, 24, BG).move_to(r))

        self.at(10)
        idle_t = B("spare blocks around", 30, GREEN)
        idle = VGroup(seg(2.2, GREEN, "your write"), seg(5.6, "#3a4563", "")).arrange(RIGHT, buff=0)
        idle[1].add(T("drive cleans up later, while idle", 24, INK).move_to(idle[1][0]))
        row1 = VGroup(idle_t, idle).arrange(DOWN, buff=0.2, aligned_edge=LEFT).move_to(UP * 0.7)
        self.go(FadeIn(row1), rt=0.8)
        self.at(11)
        busy_t = B("no spare blocks: foreground garbage collection", 30, RED)
        busy = VGroup(seg(4.2, BLUE, "copy valid pages"), seg(2.6, RED, "erase ≈ 3 ms"), seg(2.2, GREEN, "your write")).arrange(RIGHT, buff=0)
        row2 = VGroup(busy_t, busy).arrange(DOWN, buff=0.2, aligned_edge=LEFT)
        row2.next_to(row1, DOWN, buff=0.7, aligned_edge=LEFT)
        VGroup(row1, row2).set_x(0)
        self.go(FadeIn(busy_t), rt=0.5)
        self.go(GrowFromEdge(busy[0], LEFT), rt=2.4, rate_func=linear)
        self.go(GrowFromEdge(busy[1], LEFT), rt=1.6, rate_func=linear)
        self.go(FadeIn(busy[2]), rt=0.5)
        self.at(12)
        ten = B("1 write  →  10 writes + a wait", 38, RED).next_to(row2, DOWN, buff=0.55)
        self.go(FadeIn(ten, shift=UP * 0.2), rt=0.8)

        self.at(13)
        self.clear(rt=0.5)
        n1 = T("exact numbers depend on the workload and the controller", 30, DIM).move_to(UP * 1.9)
        ax2 = Axes(x_range=[0, 1, 0.25], y_range=[0, 12, 2], x_length=8.0, y_length=3.6, tips=False,
                   axis_config={"color": DIM, "stroke_width": 3, "include_ticks": False}).move_to(DOWN * 0.7)
        c2 = ax2.plot(lambda u: 1 / (1 - u), x_range=[0, 0.915, 0.005], color=AMBER, stroke_width=6)
        self.go(FadeIn(n1), FadeIn(ax2), rt=0.7)
        self.at(14)
        n2 = B("the shape is always the same", 36, AMBER).next_to(ax2, DOWN, buff=0.3)
        self.go(Create(c2), FadeIn(n2), rt=1.4)
        self.finish()
'''
