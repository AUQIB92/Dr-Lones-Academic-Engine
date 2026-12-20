"""Designed thumbnails, not a frame grab.

``finish._thumbnail`` used to copy whichever still was on screen longest. The
thumbnail is the single largest click-through lever on YouTube, and taking it
from the timeline means it is chosen for *duration*, not for whether it works
as a cover: typically sparse, text-heavy, and composed for a 1920px player
rather than for the ~120px slot it actually appears in.

This module composes deliberately instead:

* the source frame is picked by a **legibility score** (ink coverage, dominant
  text height, and how centred the content is) rather than by duration;
* three composition variants are rendered at exactly 1280x720 -- the one size
  YouTube actually wants -- with the video's own title set large enough to
  still read at 120px;
* every candidate is measured against that 120px target and reported as
  pass/soft, so a thumbnail with unusably small text is visible rather than
  shipped hopefully.

No LLM, no network: the title comes from the script, the artwork from the
project's own renders.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, asdict
from pathlib import Path

from . import cfg

#: What YouTube recommends and displays at.
THUMB_W, THUMB_H = 1280, 720

#: The width a thumbnail is actually seen at in the home feed's dense grid.
#: Text is scored against this, not against 1280.
PREVIEW_W = 120

#: Cap height in *pixels at PREVIEW_W* below which text is not reliably
#: readable. 8px is roughly the smallest cap height that survives the feed's
#: downscale plus any compression.
MIN_PREVIEW_CAP_PX = 8.0

#: Maximum words in a thumbnail title. Every additional word costs size.
MAX_TITLE_WORDS = 5

#: Which font families to prefer, best first. Resolved against what is
#: actually installed (see _available_families).
_FONT_PREFS = ("Segoe UI", "Inter", "Roboto", "Open Sans", "Arial",
               "Helvetica", "DejaVu Sans")


class ThumbnailError(RuntimeError):
    """Raised when no candidate could be composed from the project's stills."""


@dataclass
class ThumbnailCandidate:
    """One composed thumbnail and the measurements that justify it."""

    name: str
    path: str
    source_png: str
    style: str
    title: str
    title_words: int
    title_cap_px_at_1280: float
    title_cap_px_at_120: float
    legible_at_preview: bool
    ink_fraction: float
    score: float

    def to_dict(self) -> dict:
        return asdict(self)


# ------------------------------------------------------------------ fonts ---

def _available_families() -> set[str]:
    """Font families installed on this machine, as PIL would see them.

    Discovered through Pillow's own ``ImageFont.truetype`` against the font
    directories rather than matplotlib's ``font_manager``. matplotlib was only
    ever used here to *find a font file*, and the composer draws with Pillow --
    so the dependency was pulling a 40 MB plotting library in to answer a
    question Pillow can answer itself.
    """
    families: set[str] = set()
    for directory in _font_dirs():
        try:
            entries = list(directory.glob("*.ttf")) + list(directory.glob("*.otf"))
        except OSError:
            continue
        for entry in entries:
            # Strip weight/style suffixes so "segoeuib" -> "segoeui" collapses
            # with its regular face, and keep the raw stem too (some families
            # are stored under their exact name).
            stem = entry.stem.lower()
            families.add(stem)
            for suffix in ("bd", "b", "bi", "i", "z", "l", "sb", "semibold",
                           "bold", "italic", "light", "regular"):
                if stem.endswith(suffix) and len(stem) > len(suffix):
                    families.add(stem[: -len(suffix)])
    return families


def _font_dirs() -> list[Path]:
    """Directories to search for font files on this platform."""
    import os

    dirs: list[Path] = []
    if os.name == "nt":
        windir = os.environ.get("WINDIR", r"C:\Windows")
        dirs.append(Path(windir) / "Fonts")
        local = os.environ.get("LOCALAPPDATA", "")
        if local:
            dirs.append(Path(local) / "Microsoft" / "Windows" / "Fonts")
    else:
        dirs += [
            Path("/usr/share/fonts"),
            Path("/usr/local/share/fonts"),
            Path.home() / ".fonts",
            Path.home() / ".local" / "share" / "fonts",
        ]
    return [d for d in dirs if d.is_dir()]


def _resolve_family(prefs: tuple[str, ...]) -> str:
    """The first preferred family actually installed, else a safe default."""
    available = _available_families()
    for name in prefs:
        # Compare loosely: families are stored as filename stems, so
        # "Segoe UI" matches "segoeui".
        key = name.replace(" ", "").lower()
        if key in available or name.lower() in available:
            return name
    return "DejaVu Sans"


def _font_family() -> str:
    """Preferred regular family, or a safe fallback."""
    return _resolve_family(_FONT_PREFS)


def _bold_family() -> str:
    """Preferred family for titles (they read better in bold)."""
    return _resolve_family(_FONT_PREFS)


# ------------------------------------------------------------------ title ---

#: Words that must never *end* a thumbnail title: leaving one dangling reads
#: as a truncated sentence ("Why Quantum Computers Operating at") and looks
#: like a bug to a viewer, which is worse than being one word shorter.
_DANGLING = frozenset("""
a an the and or but of for to in on at by with from into over under
is are was were be been being that which who whom whose as than then
its their his her our your my this these those it he she they we you
""".split())


def thumbnail_title(title: str, *, max_words: int = MAX_TITLE_WORDS) -> str:
    """Shorten a video title into a thumbnail-sized hook.

    Drops a subtitle after a dash/colon first (that is where the "— Explained
    Visually" padding lives), then trims to ``max_words`` and removes any
    function word left dangling at the end. The result must read as a phrase,
    not as a sentence someone cut off.
    """
    text = " ".join(str(title or "").split())
    if not text:
        return ""

    # Drop a subtitle after a dash/colon when what remains is still substantial.
    for sep in (" — ", " – ", " - ", ": "):
        head = text.split(sep, 1)[0].strip()
        if len(head.split()) >= 2:
            text = head
            break

    words = text.split()
    if len(words) > max_words:
        words = words[:max_words]

    # Never end on a function word; also drop a trailing possessive/apostrophe
    # fragment and any trailing punctuation left by the cut.
    while words and words[-1].strip(".,:;-—–'\"").lower() in _DANGLING:
        words.pop()

    return " ".join(words).strip(" .,:;-—–")


def wrap_title(text: str, *, max_lines: int = 3, max_chars: int = 22) -> list[str]:
    """Greedy-wrap a thumbnail title into at most ``max_lines`` lines."""
    words = text.split()
    if not words:
        return []

    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if current and len(candidate) > max_chars:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)

    if len(lines) <= max_lines:
        return lines

    # Too many lines: keep the first (max_lines - 1) and put the remainder on
    # the last, which is what a reader would do rather than truncating words.
    kept = lines[: max_lines - 1]
    kept.append(" ".join(lines[max_lines - 1:]))
    return kept


# ---------------------------------------------------------------- scoring ---

def score_source(png: Path) -> dict:
    """Measure how well a still works as a cover.

    Deliberately simple and deterministic -- three signals that correlate with
    a usable thumbnail and can be computed from the PNG alone:

    * ``ink_fraction``: non-background coverage. Too little is an empty frame;
      too much is an unreadable wall of diagram.
    * ``largest_text_px``: the tallest run of text-like rows, as a proxy for
      "does this frame have a headline". A frame with no large text is a bad
      cover regardless of how pretty the diagram is.
    * ``centred_ink``: fraction of ink inside the middle 70% box, so a
      composition whose subject is jammed at one edge is penalised.

    Returns a dict with those plus a combined ``score`` in 0..1 (higher is
    better). Never raises: an unreadable PNG scores 0.
    """
    result = {
        "ink_fraction": 0.0,
        "largest_text_px": 0.0,
        "centred_ink": 0.0,
        "caption_band_ink": 0.0,
        "title_band_ink": 0.0,
        "score": 0.0,
    }
    try:
        import numpy as np
        from PIL import Image

        with Image.open(png) as im:
            rgb = im.convert("RGB")
            arr = np.asarray(rgb, dtype=np.int16)
    except Exception:
        return result

    if arr.size == 0:
        return result

    # Background in this pipeline is #0d1117; treat anything clearly brighter
    # or differently hued as ink.
    bg = np.array([0x0D, 0x11, 0x17], dtype=np.int16)
    delta = np.abs(arr - bg).sum(axis=2)
    ink = delta > 60

    ink_fraction = float(ink.mean())
    result["ink_fraction"] = ink_fraction

    height, width = ink.shape
    if height and width:
        y0, y1 = int(height * 0.15), int(height * 0.85)
        x0, x1 = int(width * 0.15), int(width * 0.85)
        inner = ink[y0:y1, x0:x1]
        total = float(ink.sum())
        result["centred_ink"] = float(inner.sum()) / total if total else 0.0

        # Tallest contiguous band of rows whose ink is text-like: present but
        # not a filled panel. 2%-60% coverage per row is the text band range.
        row_cov = ink.mean(axis=1)
        text_rows = (row_cov > 0.02) & (row_cov < 0.60)
        best = run = 0
        for flag in text_rows:
            run = run + 1 if flag else 0
            best = max(best, run)
        result["largest_text_px"] = float(best)

        # Ink in the lower band where the video's own caption sits. A frame
        # whose caption is sparse makes a cleaner cover: the composed title
        # goes in that region, and existing text behind it looks like a bug.
        caption_band = ink[int(height * 0.72):, :]
        if caption_band.size:
            result["caption_band_ink"] = float(caption_band.mean())

        # Ink in the top band where the video's own *title* sits. Matters for
        # the top-band layout, and is a mild signal everywhere else: a frame
        # with its own large headline competes with the composed title.
        top_band = ink[: int(height * 0.20), :]
        if top_band.size:
            result["title_band_ink"] = float(top_band.mean())

    # Combine. A frame with a big headline and moderate ink wins; an empty or
    # saturated frame loses, and busy caption/title bands are penalised.
    ink_score = 1.0 - abs(ink_fraction - 0.16) / 0.16
    ink_score = max(0.0, min(1.0, ink_score))
    text_score = min(1.0, result["largest_text_px"] / max(1.0, height * 0.125))
    centre_score = result["centred_ink"]
    caption_score = max(0.0, 1.0 - result["caption_band_ink"] / 0.05)
    title_score = max(0.0, 1.0 - result["title_band_ink"] / 0.08)
    result["score"] = round(
        0.22 * ink_score + 0.36 * text_score + 0.18 * centre_score
        + 0.13 * caption_score + 0.11 * title_score,
        4
    )
    return result


# ------------------------------------------------------------- composition ---

#: The three layouts. Each is (name, scrim_style, title_align, title_vertical)
#: where title_vertical is 0..1 down the frame.
#:
#: ``0.70`` rather than lower for the text scrims: every source frame carries
#: the video's own caption at roughly 78% down (scenekit's caption zone), and
#: placing the thumbnail title on top of it leaves ghost text bleeding through
#: and reads as a mistake. Sitting above that band keeps the cover clean.
_STYLES = (
    ("lower_scrim", "scrim", "left", 0.70),
    ("centre_plate", "plate", "centre", 0.50),
    ("top_band", "top", "left", 0.16),
)


def _gradient_scrim(top: int, alpha_top: int, alpha_bottom: int) -> "object":
    """A full-canvas vertical alpha ramp, transparent above ``top``.

    Built as a 1-pixel-wide gradient stretched to width, which is far cheaper
    than per-row drawing and gives a smooth ramp. The ramp is *gamma-weighted*
    so it stays light behind the title and goes opaque quickly below it: the
    bottom of every source frame carries the video's own narration caption,
    and only a fully opaque scrim makes that text illegible. A linear ramp left
    it faintly readable, which reads as a rendering fault.

    Returned at exactly (THUMB_W, THUMB_H) because ``Image.alpha_composite``
    requires matching sizes.
    """
    from PIL import Image

    top = max(0, min(THUMB_H, int(top)))
    layer = Image.new("RGBA", (THUMB_W, THUMB_H), (8, 10, 14, 0))
    if top >= THUMB_H:
        return layer

    height = THUMB_H - top
    ramp = Image.new("L", (1, height))
    pixels = ramp.load()
    for y in range(height):
        t = y / max(1, height - 1)
        # gamma > 1 keeps the top of the ramp light and gets to near-opaque
        # well before the bottom edge.
        eased = t ** 1.8
        pixels[0, y] = int(round(alpha_top + (alpha_bottom - alpha_top) * eased))
    ramp = ramp.resize((THUMB_W, height))

    band = Image.new("RGBA", (THUMB_W, height), (8, 10, 14, 255))
    band.putalpha(ramp)
    layer.paste(band, (0, top))
    return layer


def compose_candidate(
    png: Path,
    out: Path,
    title: str,
    style: str,
) -> ThumbnailCandidate:
    """Render one thumbnail variant at exactly 1280x720.

    The source frame is scaled to *cover* the canvas (never letterboxed --
    black bars around a dark frame look like a mistake), then darkened where
    the title sits so the text holds contrast over whatever is underneath.
    """
    from PIL import Image, ImageDraw, ImageFont, ImageFilter
    if style not in {s[0] for s in _STYLES}:
        raise ThumbnailError(f"unknown thumbnail style {style!r}")
    _name, scrim, align, vertical = next(s for s in _STYLES if s[0] == style)
    lines = wrap_title(title)
    if not lines:
        raise ThumbnailError("no title to place on the thumbnail")

    with Image.open(png) as src:
        frame = src.convert("RGB")

    # Cover-fit: scale so both dimensions fill, then centre-crop the excess.
    scale = max(THUMB_W / frame.width, THUMB_H / frame.height)
    new_size = (max(THUMB_W, round(frame.width * scale)),
                max(THUMB_H, round(frame.height * scale)))
    frame = frame.resize(new_size, Image.LANCZOS)
    left = (frame.width - THUMB_W) // 2
    top = (frame.height - THUMB_H) // 2
    frame = frame.crop((left, top, left + THUMB_W, top + THUMB_H))

    canvas = frame.convert("RGBA")

    # --- choose a title size that fits both width and height -----------------
    font_path = _font_path(_bold_family(), bold=True)
    title_px, title_font = _fit_title(
        ImageFont, font_path, lines, max_width=THUMB_W - 120, vertical=vertical
    )

    # --- scrim ---------------------------------------------------------------
    # Build every darkening layer on `overlay`, then composite ONCE. The
    # earlier version composited the ramp into `canvas` and then drew the solid
    # band into an ImageDraw handle taken from the *pre-composite* canvas, so
    # that band painted a stale image and silently did nothing.
    overlay = Image.new("RGBA", (THUMB_W, THUMB_H), (0, 0, 0, 0))
    text_h = _text_block_height(ImageFont, title_font, lines)
    pad = max(28, int(title_px * 0.55))
    text_top = int(THUMB_H * vertical) - text_h // 2
    text_bottom = text_top + text_h

    if scrim == "scrim":
        odraw = ImageDraw.Draw(overlay)
        # A solid band from the bottom edge up to just below the title. This is
        # what makes the source frame's own narration caption (always ~78% down)
        # completely illegible: a translucent scrim left it readable enough to
        # look like a bug rather than a design choice.
        odraw.rectangle(
            [0, min(THUMB_H, text_bottom), THUMB_W, THUMB_H],
            fill=(8, 10, 14, 255),
        )
        # A soft ramp above it, so the band has no hard upper edge and the
        # scrim reads as a graded vignette.
        overlay = Image.alpha_composite(
            overlay, _gradient_scrim(max(0, text_top - 2 * pad), 0, 255)
        )
    elif scrim == "top":
        # A graded darkening over the upper third, plus a solid band behind the
        # words. Every source frame carries its own heading up there, and a
        # solid band alone left that text ghosting through beside the composed
        # title.
        band_bottom = min(THUMB_H, text_bottom + pad)
        solid = Image.new("RGBA", (THUMB_W, THUMB_H), (0, 0, 0, 0))
        ImageDraw.Draw(solid).rectangle(
            [0, 0, THUMB_W, band_bottom], fill=(8, 10, 14, 240)
        )
        # Dark at the top edge, fading downward.
        upper = _gradient_scrim(0, 255, 0)
        overlay = Image.alpha_composite(solid, upper)
    else:
        # Centre plate: a soft dark blob behind the text, blurred so it reads
        # as a deliberate vignette rather than a hard rectangle.
        blob = Image.new("RGBA", (THUMB_W, THUMB_H), (0, 0, 0, 0))
        bdraw = ImageDraw.Draw(blob)
        bdraw.rectangle(
            [0, text_top - pad, THUMB_W, text_bottom + pad],
            fill=(8, 10, 14, 232),
        )
        overlay = blob.filter(ImageFilter.GaussianBlur(radius=18))

    canvas = Image.alpha_composite(canvas, overlay)
    draw = ImageDraw.Draw(canvas)

    # --- draw the title ------------------------------------------------------
    y = int(THUMB_H * vertical) - text_h // 2
    # Stroke width scales with the type so it stays proportional, and is the
    # single most reliable contrast device over an unknown background: a
    # drop-shadow alone lets a light diagram behind the text wash it out.
    stroke = max(3, int(title_px * 0.055))
    for line in lines:
        width = _text_width(ImageFont, title_font, line)
        if align == "centre":
            x = (THUMB_W - width) // 2
        else:
            x = 60
        draw.text(
            (x, y), line, font=title_font,
            fill=(255, 255, 255, 255),
            stroke_width=stroke, stroke_fill=(6, 8, 12, 255),
        )
        y += int(title_px * 1.18)

    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out, "JPEG", quality=92, optimize=True)

    cap_at_1280 = float(title_px) * 0.72          # cap height ~= 72% of em
    cap_at_120 = cap_at_1280 * (PREVIEW_W / THUMB_W)
    source = score_source(png)

    return ThumbnailCandidate(
        name=out.stem,
        path=str(out),
        source_png=str(png),
        style=style,
        title=" ".join(lines),
        title_words=len(" ".join(lines).split()),
        title_cap_px_at_1280=round(cap_at_1280, 1),
        title_cap_px_at_120=round(cap_at_120, 1),
        legible_at_preview=cap_at_120 >= MIN_PREVIEW_CAP_PX,
        ink_fraction=round(source["ink_fraction"], 4),
        score=source["score"],
    )


#: Filename stems that indicate a bold face, tried in order.
_BOLD_SUFFIXES = ("bd", "b", "bold", "semibold", "sb")


def _font_path(family: str, *, bold: bool) -> str | None:
    """Absolute path to a usable font file, or None to let Pillow decide.

    Resolved by scanning the platform font directories for a filename whose
    stem matches the family (and, when ``bold`` is set, carries a bold marker),
    with a fallback to any bold-ish face in the same directory. matplotlib's
    ``findfont`` used to do this; Pillow is already a hard dependency for the
    composer, so this drops matplotlib entirely.
    """
    key = family.replace(" ", "").lower()
    regular: Path | None = None

    for directory in _font_dirs():
        for entry in sorted(directory.glob("*.ttf")) + sorted(
            directory.glob("*.otf")
        ):
            stem = entry.stem.lower()
            matches = stem.startswith(key) or stem == key
            if not matches:
                continue
            if not bold:
                if regular is None:
                    regular = entry
                # Prefer the plainest face: no weight suffix at all.
                if not any(stem.endswith(s) for s in _BOLD_SUFFIXES):
                    return str(entry)
                continue
            if any(stem.endswith(s) for s in _BOLD_SUFFIXES):
                return str(entry)

    if regular is not None:
        return str(regular)

    # Nothing matched the requested family: any bold-ish face beats no font,
    # and Pillow's own default is a bitmap face that cannot scale.
    for directory in _font_dirs():
        for entry in sorted(directory.glob("*.ttf")):
            stem = entry.stem.lower()
            if bold and any(stem.endswith(s) for s in _BOLD_SUFFIXES):
                return str(entry)
            if not bold and not any(
                stem.endswith(s) for s in _BOLD_SUFFIXES
            ):
                return str(entry)
    return None


def _load_font(ImageFont, path: str | None, size: int):
    if path:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            pass
    return ImageFont.load_default()


def _text_width(ImageFont, font, text: str) -> int:
    try:
        return int(font.getlength(text))
    except Exception:
        return int(font.getsize(text)[0])


def _text_block_height(ImageFont, font, lines: list[str]) -> int:
    if not lines:
        return 0
    try:
        ascent, descent = font.getmetrics()
        line_h = ascent + descent
    except Exception:
        line_h = 40
    return int(line_h * 1.18 * len(lines))


def _fit_title(ImageFont, font_path, lines, *, max_width: int, vertical: float):
    """Largest title size whose widest line fits, bounded by frame height.

    Starting from a comfortable size and stepping down is deterministic and
    keeps the type as large as the layout allows -- which is the whole point,
    since thumbnail text has to survive a 10x downscale.
    """
    lo, hi = 28, 140
    best_size, best_font = lo, _load_font(ImageFont, font_path, lo)
    for _ in range(24):  # bisect; converges in <24 steps to 1px
        mid = (lo + hi) // 2
        font = _load_font(ImageFont, font_path, mid)
        widest = max(_text_width(ImageFont, font, line) for line in lines)
        block_h = _text_block_height(ImageFont, font, lines)
        fits = widest <= max_width and block_h <= THUMB_H * 0.55
        if fits:
            best_size, best_font = mid, font
            lo = mid + 1
        else:
            hi = mid - 1
        if lo > hi:
            break
    return best_size, best_font


# ------------------------------------------------------------------- entry ---

def build_pack(
    proj: Path,
    title: str,
    source_pngs: list[Path],
    *,
    out_dir: Path | None = None,
    variants: int = 3,
) -> dict:
    """Compose a thumbnail pack and write ``thumbnails.md`` beside it.

    Returns ``{"dir", "manifest", "candidates": [...], "best": name|None}``.
    Raises :class:`ThumbnailError` when there is nothing usable -- callers
    treat that as advisory and fall back to the legacy single frame.
    """
    usable = [p for p in source_pngs if p.exists()]
    if not usable:
        raise ThumbnailError("no rendered stills to build a thumbnail from")

    short = thumbnail_title(title)
    if not short:
        raise ThumbnailError("project has no title to place on a thumbnail")

    scored = sorted(
        ((score_source(p), p) for p in usable),
        key=lambda pair: pair[0]["score"],
        reverse=True,
    )

    destination = out_dir or (proj / "out" / "thumb")
    destination.mkdir(parents=True, exist_ok=True)

    candidates: list[ThumbnailCandidate] = []
    for index, style in enumerate(s[0] for s in _STYLES):
        if index >= max(1, variants):
            break
        # Pair each layout with a different source frame, so the variants are
        # genuinely different covers rather than one image in three trims.
        source = scored[index % len(scored)][1]
        try:
            candidates.append(
                compose_candidate(
                    source, destination / f"candidate_{index + 1}_{style}.jpg",
                    short, style,
                )
            )
        except Exception:
            continue

    if not candidates:
        raise ThumbnailError("every thumbnail layout failed to compose")

    manifest = destination / "manifest.json"
    legacy = proj / "out" / "thumb_source.png"
    manifest.write_text(
        json.dumps(
            {
                "title": str(title),
                "thumbnail_title": short,
                "canvas": f"{THUMB_W}x{THUMB_H}",
                "preview_width_scored": PREVIEW_W,
                "min_preview_cap_px": MIN_PREVIEW_CAP_PX,
                "candidates": [c.to_dict() for c in candidates],
                "scored_sources": [
                    {"png": str(p.name), **s} for s, p in scored[:10]
                ],
                "legacy_frame": str(legacy) if legacy.exists() else None,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    (destination / "thumbnails.md").write_text(
        _pack_markdown(short, candidates, scored), encoding="utf-8"
    )

    best = next((c for c in candidates if c.legible_at_preview), candidates[0])
    return {
        "dir": str(destination),
        "manifest": str(manifest),
        "candidates": [c.to_dict() for c in candidates],
        "best": best.name,
        "best_path": best.path,
    }


def _pack_markdown(short: str, candidates, scored) -> str:
    lines = [
        f"# Thumbnails — {short}",
        "",
        f"Candidates are {THUMB_W}x{THUMB_H} (what YouTube asks for). Each one is",
        f"scored for legibility at **{PREVIEW_W}px wide**, which is roughly how big",
        f"a thumbnail appears in the home feed. A cap height below",
        f"{MIN_PREVIEW_CAP_PX:g}px there will not read.",
        "",
        "| file | layout | cap @1280 | cap @120 | legible | source score |",
        "|---|---|---|---|---|---|",
    ]
    for c in candidates:
        lines.append(
            f"| `{Path(c.path).name}` | {c.style} | {c.title_cap_px_at_1280:g}px | "
            f"{c.title_cap_px_at_120:g}px | "
            f"{'yes' if c.legible_at_preview else '**no**'} | {c.score:.3f} |"
        )
    lines += [
        "",
        "## Choosing",
        "",
        "- Open each candidate at ~120px wide (or squint). If the words are not",
        "  instantly readable, it will not work in the feed.",
        "- One idea only. If a viewer cannot say what the video is about in one",
        "  second, simplify the title.",
        "- Upload the winner in YouTube Studio; use **Test & Compare** to run two",
        "  of them against each other rather than guessing.",
        "",
        "## Source frames considered",
        "",
        "| png | ink | largest text | centred | score |",
        "|---|---|---|---|---|",
    ]
    for s, p in scored[:10]:
        lines.append(
            f"| `{p.name}` | {s['ink_fraction']:.3f} | "
            f"{s['largest_text_px']:.0f}px | {s['centred_ink']:.2f} | {s['score']:.3f} |"
        )
    lines.append("")
    return "\n".join(lines)


__all__ = [
    "MIN_PREVIEW_CAP_PX",
    "PREVIEW_W",
    "THUMB_H",
    "THUMB_W",
    "ThumbnailCandidate",
    "ThumbnailError",
    "build_pack",
    "compose_candidate",
    "score_source",
    "thumbnail_title",
    "wrap_title",
]
