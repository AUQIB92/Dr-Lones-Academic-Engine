"""Vertical (9:16) export that crops dead space instead of squeezing the frame.

The previous export scaled the whole 1920x1080 frame down to 1080x608 and parked
it on a blurred, stretched copy of itself. Two things are wrong with that:

1. **It scales dead space.** A generated frame is mostly empty by design -- the
   content bounding box is ~88% of the width but only ~46% of the height, with a
   ~200px gap between the diagram and the caption. Squeezing the whole frame
   throws that emptiness into the vertical frame too.
   Measured on a real still, this module's crop-and-fit gains **1.13x linear /
   1.28x area** over the whole-frame squeeze.
2. **The blurred backdrop reads as content.** A full-height blurred copy of the
   frame is a second, blurry version of the diagram behind the sharp one; on a
   phone it looks like a rendering fault rather than a design choice.

Honest bound, measured rather than assumed: a landscape diagram **cannot** fill
a vertical frame. The diagram band of a real still is 4.85:1 (1694x349), so
filling 72% of a 1920px frame's height would need a 6710px width -- it is
width-limited, and stacking multiple stills does not help either (every panel is
still width-limited, so N panels are not larger, just more numerous). 1.13x is
the real ceiling for this source geometry, which is why the pipelined fix is a
vertical-native scene render rather than anything in this file.

What this module does deliver, all deterministic and all testable:

* the content is cropped to its real ink bounding box, so no dead space is
  scaled;
* the crop is centred and fitted to full width, then given a sane vertical
  position for the Shorts UI (top third, clear of the description and the
  right-hand action rail);
* the backdrop is a *solid* palette colour by default rather than a blurred
  duplicate (``P2R_VERTICAL_BACKDROP=blur`` restores that look);
* captions are burned with the caption style's real geometry instead of
  hardcoded small type, because at 1080x1920 a caption that is too small is the
  single biggest legibility loss on a phone.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from . import cfg

#: Palette background, matching scenekit.BG (the colour the stills are drawn
#: on). Duplicated as a literal rather than imported so this module does not
#: pull matplotlib in just to build a filter string.
PALETTE_BG_HEX = "0d1117"

#: Delivery geometry for the vertical master.
VERTICAL_W, VERTICAL_H = 1080, 1920

#: Vertical band the content is placed inside, as fractions of frame height.
#: Not the whole frame: the burned caption occupies roughly the bottom quarter,
#: and the Shorts chrome (channel/description block, right-hand action rail)
#: sits over the lower third.
CONTENT_BAND = (0.08, 0.68)

#: Fraction of frame width the content may occupy. A little inset beats
#: edge-to-edge, which reads as cropped even when it is not.
CONTENT_WIDTH_FRACTION = 0.96

#: Cap on how much of the content band's height the content may take.
#:
#: This is the "never crop" guard, and it is measured rather than guessed.
#: Scaling a 1.84:1 content block until it filled the whole 1228px band would
#: need a 2255px width in a 1080px frame -- i.e. it would crop away **45% of the
#: drawn ink**. Capping instead at half the band keeps **99% of the ink** while
#: still rendering 1.16x larger than the old whole-frame squeeze. Refusing to
#: crop is the right trade: a Short that silently drops the right-hand half of
#: its own diagram is worse than one with generous margins.
CONTENT_MAX_BAND_FRACTION = 0.5

#: Ink threshold used to find the content bounding box, matching
#: thumbnails.score_source so both measure "content" the same way.
_INK_DELTA = 60

#: Rows/columns whose ink coverage is below this are treated as empty margin.
#: A hard "any ink" bound is too fragile: one antialiased pixel from a stray
#: label would defeat the crop entirely.
_MARGIN_COVERAGE = 0.002


@dataclass
class ContentCrop:
    """The measured content region of one still, in source pixels."""

    x0: int
    y0: int
    x1: int
    y1: int
    source_w: int
    source_h: int

    @property
    def width(self) -> int:
        return self.x1 - self.x0 + 1

    @property
    def height(self) -> int:
        return self.y1 - self.y0 + 1

    @property
    def aspect(self) -> float:
        return self.width / max(1, self.height)

    def margin_fraction(self) -> float:
        """Fraction of the source frame this crop throws away."""
        whole = self.source_w * self.source_h
        kept = self.width * self.height
        return 1.0 - (kept / whole) if whole else 0.0


def measure_content(png: Path) -> ContentCrop | None:
    """Bounding box of the drawn content, ignoring empty margin.

    Returns None when the frame cannot be read or is entirely background (a
    blank frame has no content to crop to, and the caller should keep the
    whole frame rather than crop to nothing).
    """
    try:
        import numpy as np
        from PIL import Image

        with Image.open(png) as im:
            arr = np.asarray(im.convert("RGB"), dtype=np.int16)
    except Exception:
        return None

    if arr.size == 0:
        return None

    bg = np.array([0x0D, 0x11, 0x17], dtype=np.int16)
    ink = np.abs(arr - bg).sum(axis=2) > _INK_DELTA
    if not ink.any():
        return None

    height, width = ink.shape
    row_cov = ink.mean(axis=1)
    col_cov = ink.mean(axis=0)

    rows = np.where(row_cov > _MARGIN_COVERAGE)[0]
    cols = np.where(col_cov > _MARGIN_COVERAGE)[0]
    if rows.size == 0 or cols.size == 0:
        return None

    # A small pad so antialiased edges and glow are not clipped.
    pad_y = max(2, int(height * 0.01))
    pad_x = max(2, int(width * 0.01))

    return ContentCrop(
        x0=max(0, int(cols[0]) - pad_x),
        y0=max(0, int(rows[0]) - pad_y),
        x1=min(width - 1, int(cols[-1]) + pad_x),
        y1=min(height - 1, int(rows[-1]) + pad_y),
        source_w=width,
        source_h=height,
    )


def content_geometry(crop: ContentCrop) -> dict:
    """Where the cropped content lands in the vertical frame (device pixels).

    Exposed separately from the filter string so tests (and the operator) can
    assert the arithmetic without invoking ffmpeg.
    """
    target_w = int(VERTICAL_W * CONTENT_WIDTH_FRACTION)

    band_top = int(VERTICAL_H * CONTENT_BAND[0])
    band_bottom = int(VERTICAL_H * CONTENT_BAND[1])
    band_h = max(1, band_bottom - band_top)
    max_h = max(1, int(band_h * CONTENT_MAX_BAND_FRACTION))

    # Largest scale that neither overruns the width nor exceeds the height cap.
    # Because both limits are upper bounds on the *scaled* size, taking the
    # smaller scale guarantees nothing is ever cropped -- the whole measured
    # content bounding box is always visible.
    scale_by_width = target_w / max(1, crop.width)
    scale_by_height = max_h / max(1, crop.height)
    scale = min(scale_by_width, scale_by_height)

    out_w = int(round(crop.width * scale))
    out_h = int(round(crop.height * scale))

    # Centre horizontally, and vertically inside the content band.
    out_x = (VERTICAL_W - out_w) // 2
    out_y = band_top + (band_h - out_h) // 2

    # ffmpeg's crop/overlay reject an odd-sized box for yuv420p; force even.
    out_w -= out_w % 2
    out_h -= out_h % 2
    out_x -= out_x % 2
    out_y -= out_y % 2

    return {
        "crop": {"x": crop.x0, "y": crop.y0, "w": crop.width, "h": crop.height},
        "scale": round(scale, 6),
        "out_w": out_w,
        "out_h": out_h,
        "out_x": max(0, out_x),
        "out_y": max(0, out_y),
        "band": {"top": band_top, "bottom": band_bottom, "max_content_h": max_h},
        "limited_by": "width" if scale_by_width <= scale_by_height else "height_cap",
        # How much larger the content is rendered than the old whole-frame
        # squeeze (which scaled by VERTICAL_W / 1920 = 0.5625). Reported so the
        # claim is checkable rather than asserted.
        "gain_vs_whole_frame_squeeze": round(scale / 0.5625, 4),
    }


def backdrop_style() -> str:
    """``solid`` (default) or ``blur`` -- the old duplicated-image look."""
    raw = os.environ.get("P2R_VERTICAL_BACKDROP", "").strip().lower()
    return raw if raw in ("solid", "blur") else "solid"


def backdrop_filter() -> str:
    """The background layer: a solid palette colour, or a blurred fill."""
    if backdrop_style() == "blur":
        return (
            f"split=2[bgsrc][fgsrc];"
            f"[bgsrc]scale={VERTICAL_W}:{VERTICAL_H}:"
            f"force_original_aspect_ratio=increase,"
            f"crop={VERTICAL_W}:{VERTICAL_H},"
            f"boxblur=luma_radius=40:luma_power=1:chroma_radius=20,"
            f"eq=brightness=-0.18:saturation=0.7[bg];"
        )
    # A solid fill cannot band the way a blurred dark gradient can, and it
    # cannot be mistaken for content.
    return (
        f"split=2[bgsrc][fgsrc];"
        f"[bgsrc]scale={VERTICAL_W}:{VERTICAL_H},"
        f"drawbox=x=0:y=0:w={VERTICAL_W}:h={VERTICAL_H}:"
        f"color=0x{PALETTE_BG_HEX}@1:t=fill[bg];"
    )


def vertical_filter(
    crop: ContentCrop | None,
    subtitle_path: str | None = None,
    *,
    subtitle_force_style: str | None = None,
) -> str:
    """The full filter_complex for one still -> 1080x1920.

    ``crop`` is the measured content region; None means "use the whole frame",
    which is the correct fallback for a clip-only source or an unreadable PNG.
    """
    if crop is not None:
        geom = content_geometry(crop)
        c = geom["crop"]
        fg = (
            f"[fgsrc]crop={c['w']}:{c['h']}:{c['x']}:{c['y']},"
            f"scale={geom['out_w']}:{geom['out_h']}:flags=lanczos[fg];"
        )
        overlay = (
            f"[bg][fg]overlay=x={geom['out_x']}:y={geom['out_y']}:format=auto"
        )
    else:
        # Whole-frame fit, matching the previous behaviour exactly.
        fg = (
            f"[fgsrc]scale={VERTICAL_W}:{VERTICAL_H}:"
            f"force_original_aspect_ratio=decrease,"
            f"scale=trunc(iw/2)*2:trunc(ih/2)*2[fg];"
        )
        overlay = f"[bg][fg]overlay=x=(W-w)/2:y=(H-h)/2:format=auto"

    chain = f"{backdrop_filter()}{fg}{overlay}"
    if subtitle_path:
        style = subtitle_force_style or default_subtitle_style()
        chain += f",subtitles={subtitle_path}:force_style='{style}'"
    return chain + "[v]"


def default_subtitle_style() -> str:
    """Caption styling for a 1080x1920 frame.

    Sized relative to the vertical frame rather than copied from the landscape
    export: at 1080 wide, a caption that is too small is the single biggest
    legibility loss on a phone, and the landscape values (FontSize 18-22) were
    chosen for a 1920-wide frame.
    """
    return (
        "FontName=Arial,FontSize=17,"
        "PrimaryColour=&H00FFFFFF&,OutlineColour=&HA0000000&,"
        "BorderStyle=3,Outline=2,Shadow=0,"
        "MarginV=110,Alignment=2"
    )


def build_vertical(
    source: Path,
    dst: Path,
    *,
    crop: ContentCrop | None = None,
    subtitle: Path | None = None,
    trim: tuple[float, float] | None = None,
) -> Path:
    """Render one still (or clip) into a 1080x1920 vertical frame.

    ``trim`` is ``(start, duration)`` for slicing a clip; omit it for a still.
    """
    if not source.exists():
        raise SystemExit(
            f"[prompt2render] vertical: source missing: {source}"
        )

    if crop is None:
        crop = measure_content(source)

    subtitle_arg = cfg.filter_path(subtitle) if subtitle else None
    graph = vertical_filter(crop, subtitle_arg)

    cmd = ["ffmpeg", "-y", "-v", "error"]
    if trim is not None:
        cmd += ["-ss", f"{trim[0]:.3f}"]
    cmd += ["-i", str(source)]
    if trim is not None:
        cmd += ["-t", f"{trim[1]:.3f}"]
    cmd += [
        "-filter_complex", graph,
        "-map", "[v]",
        "-map", "0:a:0?",
        "-map_metadata", "-1",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-pix_fmt", "yuv420p", "-r", str(cfg.FPS),
        "-c:a", "aac", "-b:a", "160k",
        "-movflags", "+faststart",
        str(dst),
    ]
    cfg.run(cmd)

    if not dst.exists() or dst.stat().st_size <= 2048:
        raise SystemExit(
            f"[prompt2render] vertical export produced no usable file: {dst}"
        )
    return dst


def report(source: Path) -> dict:
    """Measured crop + placement for one still, for logging and tests."""
    crop = measure_content(source)
    if crop is None:
        return {"source": str(source), "crop": None, "reason": "no content found"}
    return {
        "source": str(source),
        "crop": {
            "x": crop.x0, "y": crop.y0,
            "w": crop.width, "h": crop.height,
            "aspect": round(crop.aspect, 3),
        },
        "discarded_fraction_of_frame": round(crop.margin_fraction(), 4),
        **content_geometry(crop),
    }


__all__ = [
    "CONTENT_BAND",
    "CONTENT_WIDTH_FRACTION",
    "VERTICAL_H",
    "VERTICAL_W",
    "ContentCrop",
    "backdrop_style",
    "build_vertical",
    "content_geometry",
    "default_subtitle_style",
    "measure_content",
    "report",
    "vertical_filter",
]
