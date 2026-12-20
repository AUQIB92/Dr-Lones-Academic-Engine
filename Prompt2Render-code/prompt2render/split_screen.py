"""Side-by-side lecture layout for generated Manim scenes: code LEFT, animation RIGHT.

A brief that says "show the C code on the left and the animation on the right,
always" was handed to the scene generator as prose, and most scenes still came
back without a code panel, with a three-line excerpt, or with the panel
overlapping the animation. Layout cannot be left to prompt compliance, so this
module owns it: a scene asks for the panel and gets one, placed, sized and
highlighted the same way in every section.

    from prompt2render.split_screen import CodePanel, fit_right, RIGHT_CENTER

    panel = CodePanel(CODE, title="selection_sort.c")
    self.play(FadeIn(panel))
    self.play(panel.highlight(5, 6))      # lines 5-6 light up
    arr = VGroup(...)                      # build the animation
    fit_right(arr)                         # placed in the right half
    self.play(panel.highlight(9), ...)     # next statement executes

Geometry (Manim units, 16:9 frame 14.22 x 8): the title band (y >= 2.75) and
the bottom band (y <= -2.55) stay free; the left pane is x in [-6.6, -0.3],
the right pane x in [0.3, 6.6].
"""

from __future__ import annotations

from manim import (
    DOWN,
    LEFT,
    UP,
    UR,
    Code,
    Rectangle,
    Text,
    Transform,
    VGroup,
    np,
)

PANE_TOP = 2.6
PANE_BOTTOM = -2.4
LEFT_PANE = (-6.6, -0.3)
RIGHT_PANE = (0.3, 6.6)
RIGHT_CENTER = np.array([(RIGHT_PANE[0] + RIGHT_PANE[1]) / 2, (PANE_TOP + PANE_BOTTOM) / 2, 0.0])
RIGHT_WIDTH = RIGHT_PANE[1] - RIGHT_PANE[0]
PANE_HEIGHT = PANE_TOP - PANE_BOTTOM

HIGHLIGHT = "#ffd54a"

#: Highlight slots: one per contiguous run of lines. Fixed so each change of
#: line is a Transform between equal-sized groups.
_SLOTS = 4


class CodePanel(VGroup):
    """A line-numbered code listing that always sits in the left pane.

    ``highlight(*lines)`` returns the animation that moves the highlight to
    those 1-based lines; ``line(n)`` is line *n*'s mobject (to point at).
    The highlight lives inside the panel and under the text, so it can never
    collide with anything.
    """

    def __init__(self, code: str, *, language: str = "c", title: str | None = None,
                 font_size: int = 20, **kwargs):
        super().__init__(**kwargs)
        self.code = Code(
            code_string=code.strip("\n"),
            language=language,
            add_line_numbers=True,
            background="rectangle",
            paragraph_config={"font_size": font_size},
        )
        self.lines = list(self.code.code_lines)
        self.header = None
        if title:
            self.header = Text(title, font_size=18, color="#8b98b8")
        # highlight bars go beneath the code text: background, bars, text
        background = self.code.submobjects[0] if self.code.submobjects else None
        self.bars = VGroup(*[self._bar_for(None) for _ in range(_SLOTS)])
        if background is not None:
            rest = [m for m in self.code.submobjects if m is not background]
            self.code.submobjects = [background, self.bars, *rest]
        else:
            self.code.add_to_back(self.bars)
        self.add(self.code)
        if self.header is not None:
            self.header.next_to(self.code, UP, buff=0.12).align_to(self.code, LEFT)
            self.add(self.header)
        self._place()
        self._park()

    # -- geometry ---------------------------------------------------------
    def _place(self) -> None:
        max_w = LEFT_PANE[1] - LEFT_PANE[0]
        # Fill the pane: shrink a long listing, grow a short one (capped so a
        # five-line snippet does not turn into poster type).
        factor = min(max_w / self.width, PANE_HEIGHT / self.height, 1.35)
        self.scale(factor)
        self.move_to([0, (PANE_TOP + PANE_BOTTOM) / 2, 0])
        self.align_to(np.array([LEFT_PANE[0], 0, 0]), LEFT)
        if self.get_top()[1] > PANE_TOP:
            self.shift(DOWN * (self.get_top()[1] - PANE_TOP))

    def _bar_for(self, run):
        bar = Rectangle(width=0.01, height=0.01, stroke_width=0,
                        fill_color=HIGHLIGHT, fill_opacity=0.0)
        if run is not None:
            first, last = run
            top = self.lines[first - 1].get_top()[1] + 0.06
            bottom = self.lines[last - 1].get_bottom()[1] - 0.06
            width = self.code.submobjects[0].width - 0.12 \
                if self.code.submobjects else self.code.width
            bar.stretch_to_fit_width(width).stretch_to_fit_height(top - bottom)
            bar.move_to([self.code.get_center()[0], (top + bottom) / 2, 0])
            bar.set_fill(HIGHLIGHT, opacity=0.2)
        return bar

    def _park(self) -> None:
        corner = self.code.get_corner(UR)
        for bar in self.bars:
            bar.move_to(corner)

    def _runs(self, lines) -> list[tuple[int, int]]:
        nums = sorted({int(n) for n in lines if 1 <= int(n) <= len(self.lines)})
        runs: list[tuple[int, int]] = []
        for n in nums:
            if runs and n == runs[-1][1] + 1:
                runs[-1] = (runs[-1][0], n)
            else:
                runs.append((n, n))
        return runs[:_SLOTS]

    # -- public API -------------------------------------------------------
    def line(self, n: int):
        """Line *n* (1-based) of the listing."""
        return self.lines[max(1, min(n, len(self.lines))) - 1]

    def _target(self, lines) -> VGroup:
        runs = self._runs(lines)
        target = VGroup(*[self._bar_for(runs[k] if k < len(runs) else None)
                          for k in range(_SLOTS)])
        corner = self.code.get_corner(UR)
        for k in range(len(runs), _SLOTS):
            target[k].move_to(corner)
        return target

    def highlight(self, *lines):
        """Animation: light up these 1-based lines (none = clear)."""
        return Transform(self.bars, self._target(lines))

    def set_highlight(self, *lines) -> "CodePanel":
        """Same as highlight(), applied instantly (for scene setup)."""
        for bar, new in zip(self.bars, self._target(lines)):
            bar.become(new)
        return self


def fit_right(mob, *, width: float | None = None, height: float | None = None,
              center=None):
    """Scale *mob* down (never up) to fit the right pane and centre it there."""
    max_w = width or (RIGHT_WIDTH - 0.2)
    max_h = height or (PANE_HEIGHT - 0.2)
    if mob.width > max_w:
        mob.scale_to_fit_width(max_w)
    if mob.height > max_h:
        mob.scale_to_fit_height(max_h)
    mob.move_to(RIGHT_CENTER if center is None else center)
    return mob


PROMPT_BLOCK = '''SPLIT-SCREEN KIT (MANDATORY for this lesson -- the layout is not yours to invent):
    from prompt2render.split_screen import CodePanel, fit_right, RIGHT_CENTER, RIGHT_WIDTH
* Build the code panel FIRST and keep it on screen for the whole scene:
      panel = CodePanel(CODE, title="selection_sort.c")   # CODE = the brief's code, verbatim
      self.play(FadeIn(panel))
  It places itself in the LEFT half (x < -0.3), below the title. Never move,
  scale or recolour it, never draw anything over it, never FadeOut it.
* Every time the narration reaches a statement, light it up in the SAME play()
  as the animation it causes:  self.play(panel.highlight(5, 6), <animation>)
  `panel.line(n)` is line n's mobject if you must point at it.
* Everything else lives in the RIGHT half only (x from 0.3 to 6.6, y from -2.4
  to 2.6): build the visual, then `fit_right(group)` (or position relative to
  RIGHT_CENTER). Keep labels inside that pane; nothing may cross x = 0.
'''
