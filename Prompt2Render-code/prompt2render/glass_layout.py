"""``layout: glass`` -- wrap a finished programme in the glassmorphic frame.

Runs after the normal build has produced ``out/final.mp4``:
  1. the plain programme is kept as ``out/final_plain.mp4``
  2. chapters are read from it (ffprobe), so intros/outros are covered
  3. Remotion ``GlassLayout`` renders the frame around the programme
  4. generated sound effects (whoosh + chime per chapter, soft pad) are
     side-chain ducked under the programme audio
  5. the result replaces ``out/final.mp4`` (chapters + metadata kept)

Cached in ``build/glass_layout.json`` by the plain file's identity and the
layout source. Like the Remotion overlay it never blocks delivery: any
failure leaves the plain ``final.mp4`` in place and warns.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

from . import cfg

ROOT = Path(__file__).resolve().parent.parent
VERSION = "glass-layout-1"


def remotion_dir() -> Path:
    return Path(os.environ.get("P2R_REMOTION_DIR", ROOT / "remotion"))


def _ident(p: Path) -> list:
    st = p.stat()
    return [st.st_size, int(st.st_mtime)]


def chapters_of(video: Path, title: str) -> tuple[list[dict], float]:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_chapters", "-show_entries", "format=duration",
                        "-of", "json", str(video)], capture_output=True, text=True, check=True)
    data = json.loads(r.stdout or "{}")
    total = float(data.get("format", {}).get("duration", 0) or 0)
    chs = [{"start": float(c["start_time"]), "end": float(c["end_time"]),
            "title": str((c.get("tags") or {}).get("title", f"Part {i + 1}"))}
           for i, c in enumerate(data.get("chapters", []))]
    return chs or [{"start": 0.0, "end": total, "title": title}], total


def _sfx(chapters: list[dict], total: float, dst: Path) -> Path:
    from . import sfx
    cues = []
    for i, c in enumerate(chapters):
        if i:
            cues.append((c["start"], "whoosh", i))
        cues.append((c["start"] + 0.35, "chime", i))
    return sfx.write_wav(dst, sfx.cue_track(total, cues))


def apply(proj: Path, title: str, subtitle: str = "") -> Path | None:
    """Glass-wrap ``out/final.mp4`` in place. Returns the path, or None on failure."""
    proj = Path(proj)
    final = proj / "out" / "final.mp4"
    plain = proj / "out" / "final_plain.mp4"
    state_p = proj / "build" / "glass_layout.json"
    if not final.exists():
        cfg.warn("glass layout: no out/final.mp4 to wrap")
        return None
    try:
        state = json.loads(state_p.read_text(encoding="utf-8")) if state_p.exists() else {}
    except ValueError:
        state = {}
    tsx = remotion_dir() / "src" / "glass" / "GlassLayout.tsx"
    # The encoder rate is part of the output, so it is part of the key: without
    # it, changing the bitrate leaves a stale master on disk that the guard
    # happily reports as "current".
    _bitrate = os.environ.get("P2R_GLASS_CRF", "8")
    src_key = hashlib.sha256(
        (VERSION + (tsx.read_text() if tsx.exists() else "") + title + subtitle + _bitrate).encode()
    ).hexdigest()[:16]

    if state.get("out") == _ident(final) and plain.exists():
        if state.get("plain") == _ident(plain) and state.get("src") == src_key:
            cfg.say("glass layout: current, skipping")
            return final
        source = plain  # final.mp4 is our own glass output; re-wrap from plain
    else:
        shutil.copy2(final, plain)  # a fresh plain programme from the build
        source = plain
    try:
        return _render(proj, source, final, state_p, title, subtitle, src_key)
    except (Exception, SystemExit) as exc:  # never block delivery
        cfg.warn(f"glass layout failed ({str(exc)[:300]}); keeping the plain video")
        if not final.exists() or final.stat().st_size == 0:
            shutil.copy2(plain, final)
        return None


def _render(proj, source, final, state_p, title, subtitle, src_key):
    rem = remotion_dir()
    if not (rem / "node_modules").exists():
        raise RuntimeError(f"remotion not installed in {rem} (cd remotion && npm install)")
    chapters, total = chapters_of(source, title)
    slug = hashlib.sha1(str(proj).encode()).hexdigest()[:10]
    pub = rem / "public" / "p2r_glasslayout" / slug
    pub.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(source), "-an", "-c:v", "copy", str(pub / "plain.mp4")], check=True)
    work = proj / "build" / "glass_layout"
    work.mkdir(parents=True, exist_ok=True)
    props = {"video": f"p2r_glasslayout/{slug}/plain.mp4", "title": title, "subtitle": subtitle,
             "chapters": chapters, "total": total}
    (work / "props.json").write_text(json.dumps(props, indent=1), encoding="utf-8")
    silent = work / "glass_silent.mp4"
    # Absolute: npx runs with cwd=remotion/, so a relative props path is
    # resolved against that directory and Remotion rejects it as invalid JSON.
    # A caller that passes a relative project path (a manual repair, a tool)
    # used to lose the whole wrapper to that mismatch.
    cfg.say(f"glass layout: rendering {total:.0f}s with {len(chapters)} chapters (Remotion)")
    r = subprocess.run(["npx", "remotion", "render", "src/index.ts", "GlassLayout", str(silent),
                        f"--props={(work / 'props.json').resolve()}", "--muted",
                        # Remotion's default encode lands at ~0.75 Mbit/s at
                        # 1080p (0.012 bits/pixel/frame) -- the QC container
                        # gate calls that out by name as banding risk after
                        # YouTube re-encodes. CRF is quality-based, so static
                        # slides stay cheap while gradients keep their steps.
                        # (--video-bitrate crashes this Remotion build, with or
                        # without a unit suffix; crf works.) P2R_GLASS_CRF
                        # overrides.
                        f"--crf={os.environ.get('P2R_GLASS_CRF', '8')}",
                        f"--concurrency={os.environ.get('P2R_GLASS_CONCURRENCY', '6')}"],
                       cwd=rem, capture_output=True, text=True, timeout=int(os.environ.get("P2R_GLASS_TIMEOUT", "5400")))
    if r.returncode or not silent.exists():
        raise RuntimeError(f"remotion render failed: {(r.stderr or r.stdout)[-400:]}")
    sfx_wav = _sfx(chapters, total, work / "sfx.wav")
    tmp = work / "final_glass.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-v", "error", "-i", str(silent), "-i", str(source), "-i", str(sfx_wav),
        "-filter_complex",
        "[1:a]asplit[v1][v2];[2:a]volume=0.5[fx];[fx][v2]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=300[fxd];"
        "[v1][fxd]amix=inputs=2:normalize=0:duration=first[a]",
        "-map", "0:v", "-map", "[a]", "-map_metadata", "1", "-map_chapters", "1",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", f"{total:.3f}", "-movflags", "+faststart", str(tmp)],
        check=True)
    os.replace(tmp, final)
    state_p.write_text(json.dumps({"out": _ident(final), "plain": _ident(source), "src": src_key,
                                   "chapters": len(chapters)}, indent=1), encoding="utf-8")
    cfg.say(f"glass layout: wrote {final}")
    return final
