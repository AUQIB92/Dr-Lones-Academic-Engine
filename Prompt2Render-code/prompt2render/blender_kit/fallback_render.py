"""PIL fallback renderer: stylized placeholder PNGs at the Blender output paths.

Used when Blender is unavailable (CI, fresh checkout). Same filenames,
same framing intent (1280x720, column centered), obviously non-photoreal.
Every file carries a small "PREVIEW" tag so placeholders are never
mistaken for final Blender renders. Real Blender output overwrites 1:1.
"""
from __future__ import annotations

import math
import os

W, H = 1280, 720

# Muted steel-blue palette on near-black, transparent outside vignette.
BG = (14, 16, 20, 255)
STEEL = (148, 163, 184, 255)
STEEL_DK = (51, 65, 85, 255)
ACCENT = (56, 189, 248, 255)


def _canvas():
    from PIL import Image
    return Image.new("RGBA", (W, H), (0, 0, 0, 0))


def _finish(img, path):
    from PIL import Image, ImageDraw
    bg = Image.new("RGBA", (W, H), BG)
    bg.alpha_composite(img)
    d = ImageDraw.Draw(bg)
    d.text((18, H - 34), "PREVIEW placeholder - render with Blender for final",
           fill=(ACCENT[0], ACCENT[1], ACCENT[2], 200))
    bg.save(path)
    print(f"[fallback] wrote {path}", flush=True)


def _column(draw_img, cx, top, bottom, width, bow=0.0, mode=1):
    from PIL import ImageDraw
    d = ImageDraw.Draw(draw_img)
    n = 120
    xs = []
    for i in range(n + 1):
        t = i / n
        y = top + t * (bottom - top)
        x = cx + bow * math.sin(mode * math.pi * t)
        xs.append((x, y))
    # shaft as a thick polyline with highlight
    d.line(xs, fill=STEEL_DK, width=width + 10, joint="curve")
    d.line(xs, fill=STEEL, width=width, joint="curve")
    off = [(x - width // 4, y) for x, y in xs]
    d.line(off, fill=(226, 232, 240, 255), width=max(3, width // 5), joint="curve")
    # platens
    for y in (top - 14, bottom + 2):
        d.rectangle([cx - 130, y, cx + 130, y + 14], fill=STEEL_DK,
                    outline=STEEL, width=2)
    return xs


def render_all_fallback(outdir: str) -> None:
    from PIL import Image, ImageDraw
    os.makedirs(outdir, exist_ok=True)
    cx, top, bottom = W // 2, 90, 630

    img = _canvas()
    _column(img, cx, top, bottom, 34)
    _finish(img, os.path.join(outdir, "column_steel_straight.png"))

    img = _canvas()
    _column(img, cx, top, bottom, 34, bow=120)
    _finish(img, os.path.join(outdir, "column_steel_buckled.png"))

    img = _canvas()
    _column(img, cx, top, bottom, 34, bow=34)
    d = ImageDraw.Draw(img)
    d.ellipse([cx - 130, bottom + 16, cx + 130, bottom + 60], fill=(0, 0, 0, 0),
              outline=ACCENT, width=4)  # eccentric loader hint
    _finish(img, os.path.join(outdir, "column_imperfect.png"))

    for name in ("support_pin.png", "support_fixed.png", "platen.png"):
        img = _canvas()
        d = ImageDraw.Draw(img)
        _column(img, cx, 200, 560, 30)
        if name == "support_pin.png":
            d.ellipse([cx - 26, 560, cx + 26, 612], outline=ACCENT, width=5)
            d.polygon([(cx - 70, 640), (cx + 70, 640), (cx + 26, 612), (cx - 26, 612)],
                      outline=STEEL, width=3)
        elif name == "support_fixed.png":
            d.rectangle([cx - 70, 470, cx - 34, 600], fill=STEEL_DK, outline=STEEL, width=2)
            d.rectangle([cx + 34, 470, cx + 70, 600], fill=STEEL_DK, outline=STEEL, width=2)
        else:
            d.rectangle([cx - 110, 150, cx + 110, 172], fill=STEEL_DK, outline=STEEL, width=2)
        _finish(img, os.path.join(outdir, name))

    img = _canvas()
    d = ImageDraw.Draw(img)
    for i in range(9):
        t = i / 8
        y = 200 + t * 320
        amp = 60 * math.sin(math.pi * t)
        d.arc([cx - 220 - amp, y - 40, cx + 220 + amp, y + 40], 180, 360, fill=STEEL, width=6)
    _finish(img, os.path.join(outdir, "plate_buckled.png"))

    img = _canvas()
    d = ImageDraw.Draw(img)
    for i in range(12):
        t = i / 11
        y = 180 + t * 360
        w = 200 + 40 * math.cos(8 * math.pi * t) * math.sin(math.pi * t)
        d.ellipse([cx - w, y - 14, cx + w, y + 14], outline=STEEL, width=5)
    _finish(img, os.path.join(outdir, "shell_buckled.png"))


if __name__ == "__main__":
    import sys
    render_all_fallback(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.getcwd(), "assets"))
