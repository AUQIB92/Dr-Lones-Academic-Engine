#!/usr/bin/env python3
"""render-course-videos.py — attach video explainers to their lecture rail items.

`syllabi/<CODE>.videos.yaml` is the single source of truth for which lecture has
which video. This script renders each confirmed video into that lecture's
`.rail-item` in `docs/courses/<code>/index.html`, immediately under the lecture
title, so the explainer sits with the lecture material instead of in a separate
video section.

Only entries carrying a youtube_id are rendered. An entry with no id is skipped
rather than rendered as a dead link — the registry's no-fabrication rule is
enforced here too.

USAGE
  python3 scripts/render-course-videos.py --course CS502
  python3 scripts/render-course-videos.py --course CS502 --check   # exit 1 if stale
"""

import argparse
import html
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

LECTURE_RE = re.compile(r'^(?P<i>[ ]*)"(?P<n>\d\d)":\s*$')
LECTURE_TITLE_RE = re.compile(r'^(?P<i>[ ]*)title:\s*"(?P<t>[^"]*)"\s*$')
VIDEO_TITLE_RE = re.compile(r'^(?P<i>[ ]*)- title:\s*"(?P<t>[^"]*)"\s*$')
VIDEO_ID_RE = re.compile(r'^\s*youtube_id:\s*"(?P<id>[^"]*)"\s*$')
VIDEO_URL_RE = re.compile(r'^\s*url:\s*"(?P<u>[^"]*)"\s*$')
LANG_RE = re.compile(r'^\s*lang:\s*"(?P<l>[^"]*)"\s*$')

RAIL_VIDEO_RE = re.compile(r'\n\s*<p class="rail-video".*?</p>', re.S)


def parse_registry(path: Path):
    """Return {lecture_number: {"title": str, "videos": [...]}} for block-style entries."""
    lectures, current, video = {}, None, None
    for raw in path.read_text().splitlines():
        m = LECTURE_RE.match(raw)
        if m:
            current = m.group("n")
            lectures[current] = {"title": "", "videos": []}
            video = None
            continue
        if current is None:
            continue
        m = LECTURE_TITLE_RE.match(raw)
        if m and not video:
            lectures[current]["title"] = m.group("t")
            continue
        m = VIDEO_TITLE_RE.match(raw)
        if m:
            video = {"title": m.group("t"), "youtube_id": "", "url": "", "lang": ""}
            lectures[current]["videos"].append(video)
            continue
        if video is None:
            continue
        m = VIDEO_ID_RE.match(raw)
        if m:
            video["youtube_id"] = m.group("id")
            continue
        m = VIDEO_URL_RE.match(raw)
        if m:
            video["url"] = m.group("u")
            continue
        m = LANG_RE.match(raw)
        if m:
            video["lang"] = m.group("l")
            continue
    return lectures


def rail_video(video: dict) -> str:
    url = video["url"] or f"https://youtu.be/{video['youtube_id']}"
    title = html.escape(video["title"])
    return (
        f'<p class="rail-video"><span class="badge badge-accent">Video</span> '
        f'<a href="{url}" target="_blank" rel="noopener">{title} &rarr;</a></p>'
    )


def rail_block(text: str, lecture: str):
    """Return (start, end) for the lecture's rail-item block, or None."""
    marker = f'id="lecture-{lecture}"'
    if marker not in text:
        return None
    start = text.index(marker)
    start = text.rindex('<div class="rail-item', 0, start)
    end = text.find('<div class="rail-item', start + 10)
    if end == -1:
        end = text.find('<!-- publish-course-hub:rail:end -->', start)
    return start, end


def update_page(text: str, lectures: dict) -> str:
    for n, entry in sorted(lectures.items()):
        if not entry["videos"] or not entry["videos"][0]["youtube_id"]:
            continue
        bounds = rail_block(text, n)
        if bounds is None:
            print(f"warning: lecture {n} rail item not found — skipped", file=sys.stderr)
            continue
        start, end = bounds
        block = RAIL_VIDEO_RE.sub("", text[start:end])
        line = rail_video(entry["videos"][0])
        if "</h3>" not in block:
            print(f"warning: lecture {n} has no rail title — skipped", file=sys.stderr)
            continue
        block = block.replace("</h3>", f"</h3>\n            {line}", 1)
        text = text[:start] + block + text[end:]
    return text


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--course", required=True)
    ap.add_argument("--check", action="store_true", help="exit 1 if the page is stale")
    args = ap.parse_args()

    registry = REPO / "syllabi" / f"{args.course}.videos.yaml"
    page = REPO / "docs" / "courses" / args.course.lower() / "index.html"
    for path in (registry, page):
        if not path.exists():
            print(f"error: not found: {path}", file=sys.stderr)
            return 2

    lectures = parse_registry(registry)
    text = page.read_text()
    updated = update_page(text, lectures)
    n = len([1 for v in lectures.values() if v["videos"] and v["videos"][0]["youtube_id"]])

    if args.check:
        if updated != text:
            print(f"{page} is stale — run without --check to regenerate")
            return 1
        print(f"{page} is current ({n} rail video link(s))")
        return 0

    if updated != text:
        page.write_text(updated)
        print(f"updated {page.relative_to(REPO)} — {n} rail video link(s)")
    else:
        print(f"no change — {n} rail video link(s) already current")
    return 0


if __name__ == "__main__":
    sys.exit(main())
