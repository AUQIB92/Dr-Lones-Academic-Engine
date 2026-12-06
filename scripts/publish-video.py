#!/usr/bin/env python3
"""publish-video.py — turn one rendered lecture video into a registry entry.

The video itself never enters git. The existing library is 19 files / 3.67 GB,
GitHub Pages has a ~1 GB soft limit, and the repo only needs the *metadata*:
a poster frame, a duration, and a link. This script produces exactly that.

WHY THIS EXISTS
---------------
`/render-lecture-video` produces a silent GIF. The Manim pipeline that produces
the real lectures lives outside this repo (~/Prompt2Render) and its output is
invisible to students because `syllabi/<CODE>.videos.yaml` is empty — by design,
since that file refuses fabricated links. This script closes the mechanical gap
without weakening the honesty rule: an entry with no confirmed URL is written
with an empty `url` and `status: unpublished`, never a guessed link.

USAGE
-----
  python3 scripts/publish-video.py \
      --course CS502 --lecture 08 \
      --title "CPU Scheduling Basics" \
      --source ~/Prompt2Render/projects/CS502/08\ CPU\ Scheduling\ Basics/out/final.mp4

  # add the real link once it is uploaded
  python3 scripts/publish-video.py --course CS502 --lecture 08 \
      --title "CPU Scheduling Basics" --source <same> \
      --youtube-id dQw4w9WgXcQ --apply

  # inspect without writing anything
  python3 scripts/publish-video.py ... --dry-run

MODES
-----
  default   probe + poster + print the registry entry (writes the poster only)
  --apply   also rewrite syllabi/<CODE>.videos.yaml (empty `videos: []` only)
  --dry-run nothing is written, not even the poster

Exit codes: 0 success, 1 input/tooling error, 2 refused (would fabricate or clobber).
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
POSTER_DIR = REPO / "docs" / "videos" / "posters"

# A file this big should be transcoded before it is streamed to students.
WARN_BYTES = 250 * 1024 * 1024


def die(msg: str, code: int = 1) -> "None":
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(code)


def which(tool: str) -> str:
    path = shutil.which(tool)
    if not path:
        die(f"`{tool}` not found on PATH — install ffmpeg first")
    return path


def probe(source: Path) -> dict:
    ffprobe = which("ffprobe")
    cmd = [
        ffprobe, "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=width,height,r_frame_rate",
        "-show_entries", "format=duration,size,bit_rate",
        "-of", "json", str(source),
    ]
    out = subprocess.run(cmd, capture_output=True, text=True)
    if out.returncode != 0:
        die(f"ffprobe failed on {source}:\n{out.stderr.strip()}")
    data = json.loads(out.stdout)
    stream = (data.get("streams") or [{}])[0]
    fmt = data.get("format") or {}
    duration = float(fmt.get("duration") or 0.0)
    size = int(fmt.get("size") or 0)
    return {
        "duration_seconds": round(duration, 1),
        "duration_hms": hms(duration),
        "width": stream.get("width"),
        "height": stream.get("height"),
        "fps": stream.get("r_frame_rate"),
        "bytes": size,
        "mib": round(size / 1024 / 1024, 1),
        "bitrate_kbps": round(int(fmt.get("bit_rate") or 0) / 1000),
    }


def hms(seconds: float) -> str:
    total = int(round(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def poster(source: Path, slug: str, duration: float, write: bool) -> str:
    """Grab a frame a little way in — 10% or 3 s, whichever is shorter."""
    target = POSTER_DIR / f"{slug}.jpg"
    rel = target.relative_to(REPO).as_posix()
    if not write:
        return rel
    POSTER_DIR.mkdir(parents=True, exist_ok=True)
    at = min(3.0, max(0.0, duration * 0.1))
    ffmpeg = which("ffmpeg")
    cmd = [ffmpeg, "-y", "-loglevel", "error", "-ss", f"{at:.2f}", "-i", str(source),
           "-frames:v", "1", "-q:v", "3", str(target)]
    out = subprocess.run(cmd, capture_output=True, text=True)
    if out.returncode != 0 or not target.exists():
        die(f"poster extraction failed:\n{out.stderr.strip()}")
    return rel


def yaml_entry(title: str, url: str, duration_hms: str, rel_poster: str, status: str, indent: str) -> str:
    pad = indent + "  "
    lines = [
        f'{pad}- title: "{title}"',
        f'{pad}  url: "{url}"',
        f'{pad}  duration: "{duration_hms}"',
        f'{pad}  poster: "{rel_poster}"',
        f'{pad}  status: "{status}"',
    ]
    if status == "unpublished":
        lines.append(f'{pad}  note: "Rendered; awaiting upload. No link is fabricated."')
    return "\n".join(lines)


def apply_to_registry(registry: Path, lecture: str, entry: str) -> None:
    """Rewrite one lecture's `videos: []` into block style. Empty lists only.

    The lecture's own syllabus title is preserved verbatim — the video title
    belongs inside the video entry, never in place of the lecture title.
    """
    text = registry.read_text()
    pattern = re.compile(
        r'^(?P<indent>[ ]*)"(?P<lec>\d+)"\s*:\s*\{ title: "(?P<title>[^"]*)", videos: \[(?P<existing>[^\]]*)\] \}\s*$',
        re.M,
    )
    matches = [m for m in pattern.finditer(text) if m.group("lec") == lecture]
    if not matches:
        if re.search(rf'^[ ]*"{re.escape(lecture)}":\s*$', text, re.M):
            die(
                f'lecture "{lecture}" is already in block style — it was written by this script '
                f"(or by hand). Refusing to touch it; edit `url` and `status` directly.",
                2,
            )
        die(
            f'lecture "{lecture}" is not a one-line `{{ title: ..., videos: [...] }}` entry in '
            f"{registry}. Edit it by hand, or extend this tool.",
            2,
        )
    if len(matches) > 1:
        die(f'lecture "{lecture}" appears {len(matches)} times — refusing to guess', 2)
    m = matches[0]
    if m.group("existing").strip():
        die(
            f'lecture "{lecture}" already has videos — refusing to append automatically '
            f"(would risk clobbering a hand-written entry).",
            2,
        )
    indent = m.group("indent")
    block = (
        f'{indent}"{lecture}":\n'
        f'{indent}  title: "{m.group("title")}"\n'
        f'{indent}  videos:\n'
        f"{entry}\n"
    )
    registry.write_text(text[: m.start()] + block + text[m.end() + 1:])
    print(f"registry: updated {registry.name} → lecture {lecture}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Probe a rendered lecture video and write its registry entry.")
    ap.add_argument("--course", required=True, help="course code, e.g. CS502")
    ap.add_argument("--lecture", required=True, help='lecture number as keyed in the registry, e.g. "08"')
    ap.add_argument("--title", required=True, help="title shown in the course hub")
    ap.add_argument("--source", required=True, help="path to the rendered .mp4")
    ap.add_argument("--youtube-id", default="", help="11-char YouTube id, once uploaded")
    ap.add_argument("--apply", action="store_true", help="write the entry into syllabi/<CODE>.videos.yaml")
    ap.add_argument("--dry-run", action="store_true", help="write nothing, not even the poster")
    args = ap.parse_args()

    source = Path(os.path.expanduser(args.source)).resolve()
    if not source.exists():
        die(f"source not found: {source}")

    registry = REPO / "syllabi" / f"{args.course}.videos.yaml"
    if not registry.exists():
        die(f"registry not found: {registry}")

    info = probe(source)
    lecture = str(args.lecture).zfill(2)
    slug = f"{args.course.lower()}-{lecture}"
    rel_poster = poster(source, slug, info["duration_seconds"], write=not args.dry_run)

    url = f"https://youtu.be/{args.youtube_id}" if args.youtube_id else ""
    status = "published" if args.youtube_id else "unpublished"
    entry = yaml_entry(args.title, url, info["duration_hms"], rel_poster, status, indent=" " * 10)

    print(json.dumps({
        "course": args.course,
        "lecture": lecture,
        "title": args.title,
        "source": str(source),
        "poster": rel_poster,
        "status": status,
        **info,
    }, indent=2))

    if info["bytes"] > WARN_BYTES:
        print(
            f"warning: {info['mib']} MiB — transcode before streaming "
            f"(ffmpeg -vf scale=-2:1080 -crf 24). Not committed either way.",
            file=sys.stderr,
        )

    print("\n# registry entry for syllabi/%s.videos.yaml\n%s" % (args.course, entry))

    if args.apply and not args.dry_run:
        apply_to_registry(registry, lecture, entry)
        print(f"\nnext: upload the mp4, then re-run with --youtube-id <id> --apply "
              f"(or edit `url` + `status` by hand).")


if __name__ == "__main__":
    main()
