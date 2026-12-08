#!/usr/bin/env python3
"""render-course-videos.py — rebuild a course hub's video region from the registry.

`syllabi/<CODE>.videos.yaml` is the single source of truth for which lecture has
which video. This script renders that registry into the marked region of
`docs/courses/<code>/index.html`, so adding a lecture video is a YAML edit plus
one command — never hand-written HTML that can drift from the registry.

Regions are delimited by:
    <!-- publish-course-hub:videos:start -->  ...  <!-- publish-course-hub:videos:end -->

USAGE
  python3 scripts/render-course-videos.py --course CS502
  python3 scripts/render-course-videos.py --course CS502 --check   # exit 1 if stale

Only entries carrying a youtube_id are rendered. An entry with no id is skipped
rather than rendered as a dead link — the registry's no-fabrication rule is
enforced here too.
"""

import argparse
import html
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
START = "<!-- publish-course-hub:videos:start -->"
END = "<!-- publish-course-hub:videos:end -->"

LECTURE_RE = re.compile(r'^(?P<i>[ ]*)"(?P<n>\d\d)":\s*$')
LECTURE_TITLE_RE = re.compile(r'^(?P<i>[ ]*)title:\s*"(?P<t>[^"]*)"\s*$')
VIDEO_TITLE_RE = re.compile(r'^(?P<i>[ ]*)- title:\s*"(?P<t>[^"]*)"\s*$')
VIDEO_ID_RE = re.compile(r'^\s*youtube_id:\s*"(?P<id>[^"]*)"\s*$')
VIDEO_URL_RE = re.compile(r'^\s*url:\s*"(?P<u>[^"]*)"\s*$')
LANG_RE = re.compile(r'^\s*lang:\s*"(?P<l>[^"]*)"\s*$')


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


def card(lecture: str, lecture_title: str, video: dict) -> str:
    vid = video["youtube_id"]
    url = video["url"] or f"https://youtu.be/{vid}"
    vtitle = html.escape(video["title"])
    ltitle = html.escape(lecture_title)
    alt = html.escape(f"Video thumbnail: {video['title']}")
    label = html.escape(f"Lecture {lecture} — {lecture_title} (opens on YouTube)")
    return f"""        <article class="card">
          <a class="video-thumb" href="{url}" target="_blank" rel="noopener" aria-label="{label}">
            <img src="https://i.ytimg.com/vi/{vid}/hqdefault.jpg" alt="{alt}" loading="lazy" width="480" height="360">
            <span class="video-play" aria-hidden="true">&#9654;</span>
          </a>
          <p class="badge badge-accent">Lecture {lecture}</p>
          <h3>{vtitle}</h3>
          <p class="text-muted">Syllabus topic: {ltitle}</p>
          <a class="btn-sm" href="{url}" target="_blank" rel="noopener">Watch on YouTube &rarr;</a>
        </article>"""


def render(lectures) -> str:
    rendered = [(n, v) for n, v in sorted(lectures.items()) if v["videos"] and v["videos"][0]["youtube_id"]]
    if not rendered:
        return ""
    cards = "\n".join(
        card(n, v["title"], v["videos"][0]) for n, v in rendered
    )
    return f'      <div class="cards">\n{cards}\n      </div>'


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
    block = render(lectures)
    if not block:
        print("error: no lecture entry has a youtube_id — nothing to render", file=sys.stderr)
        return 2

    text = page.read_text()
    if START not in text or END not in text:
        print(f"error: video region markers missing in {page}", file=sys.stderr)
        return 2

    head, rest = text.split(START, 1)
    _, tail = rest.split(END, 1)
    updated = f"{head}{START}\n{block}\n{END}{tail}"

    n = len([1 for v in lectures.values() if v["videos"] and v["videos"][0]["youtube_id"]])
    if args.check:
        if updated != text:
            print(f"{page} is stale — run without --check to regenerate")
            return 1
        print(f"{page} is current ({n} video card(s))")
        return 0

    if updated != text:
        page.write_text(updated)
        print(f"updated {page.relative_to(REPO)} — {n} video card(s)")
    else:
        print(f"no change — {n} video card(s) already current")
    return 0


if __name__ == "__main__":
    sys.exit(main())
