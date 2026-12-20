"""BEAT engine: full-frame Manim sections written against :mod:`beat_kit`.

The default drawer for every section the planner leaves to Manim. Per section:

    timeline  sentence start/end times from the alignment -> build/beat/timeline/
    write     the model writes one ``Scene<stem>(Beat)`` module: ``self.at(k)``
              per narration sentence, every animation through ``self.go``
    measure   a dry run on a virtual clock (no frames): crashes, skipped or late
              sentences, mobjects off the frame, text on text, text across a box
              edge or a line, text too small, too many words, static stretches
    facts     what each sentence leaves on screen is checked against the
              narration (wrong numbers stop a scene, never reach the render)
    review    a draft render's fullest frames go to a vision model as one
              contact sheet; real defects come back as feedback
    render    1080p, locked to the narration length -> sections/<stem>.mp4

Every finding goes back to the writer with the exact message (at most
``ATTEMPTS`` versions). A scene that still has findings is kept only if it
runs and reaches every sentence, and is listed in build/beat/review_needed.json;
one that never runs raises, and the caller falls back to free-form Manim.

A hand-edited scene is kept when ``build/beat/scene_<stem>.hand`` exists
(touch it): it is measured and rendered, never rewritten.

The fact check and the vision review are advisory: when the model does not
answer within ``P2R_BEAT_CHECK_TIMEOUT`` seconds (240) the check is skipped
with a warning (the deterministic measure pass has still run).

Switches: ``P2R_BEAT=off`` (or front matter ``beat: off``) restores free-form
Manim; ``P2R_BEAT_REVIEW=0`` skips the vision pass; ``P2R_BEAT_JOBS`` (3)
sections at a time; ``P2R_BEAT_MODEL`` / ``P2R_BEAT_REVIEW_MODEL`` name env
vars' models (else ``P2R_SCENE_MODEL``).
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

VERSION = "beat-2"
ATTEMPTS = 5          # scene versions per section
REVIEW_ROUNDS = 2     # of which this many may be sent back by the vision pass
SHEET_FRAMES = 9
_OFF = ("0", "off", "false", "no")
_LOCK = threading.Lock()
_FAILED: dict[tuple[str, int], str] = {}   # prepare()'s failures, so they are not retried


class BeatError(RuntimeError):
    pass


def enabled(script=None) -> bool:
    if os.environ.get("P2R_BEAT", "on").strip().lower() in _OFF:
        return False
    meta = getattr(script, "meta", None) or {}
    return str(meta.get("beat", "on")).strip().lower() not in _OFF


def _sha(*parts) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(json.dumps(p, sort_keys=True, default=str).encode())
        h.update(b"\0")
    return h.hexdigest()[:16]


def _work(proj: Path) -> Path:
    w = Path(proj) / "build" / "beat"
    w.mkdir(parents=True, exist_ok=True)
    return w


def _say(msg: str) -> None:
    from . import cfg
    cfg.say(f"[beat] {msg}")


def _warn(msg: str) -> None:
    from . import cfg
    cfg.warn(f"[beat] {msg}")


def _llm(prompt: str, max_tokens: int, *, label: str, json_object: bool = False,
         image: str | None = None, review: bool = False) -> str:
    from . import llm
    env = "P2R_SCENE_MODEL"
    for name in (("P2R_BEAT_REVIEW_MODEL",) if review else ()) + ("P2R_BEAT_MODEL",):
        if os.environ.get(name):
            env = name
            break
    return llm.complete(prompt, max_tokens=max_tokens, model_env=env, label=label,
                        json_object=json_object, image_base64=image)


def _advisory(prompt: str, max_tokens: int, **kw) -> str:
    """An LLM call for a check that may be skipped: give up after
    P2R_BEAT_CHECK_TIMEOUT seconds (240) instead of walking every rate-limited
    key while a finished scene waits."""
    try:
        limit = float(os.environ.get("P2R_BEAT_CHECK_TIMEOUT", "240"))
    except ValueError:
        limit = 240.0
    box: dict = {}

    def run():
        try:
            box["out"] = _llm(prompt, max_tokens, **kw)
        except BaseException as exc:  # reported by the caller
            box["err"] = exc

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(limit)
    if "out" in box:
        return box["out"]
    if "err" in box:
        raise RuntimeError(str(box["err"])[:200])
    raise TimeoutError(f"no answer in {limit:.0f}s")


def _json(raw: str) -> dict:
    return json.loads(raw[raw.find("{"): raw.rfind("}") + 1])


# --------------------------------------------------------------- timeline --

def write_timeline(proj: Path, stem: str, sents: list[dict], dur: float) -> Path:
    starts, ends, prev = [], [], 0.0
    for s in sents:
        a = max(prev, float(s.get("start", prev)))
        e = max(a, float(s.get("end", a)))
        starts.append(round(a, 3))
        ends.append(round(e, 3))
        prev = a
    data = {"stem": stem, "dur": round(float(dur), 3), "starts": starts, "ends": ends}
    p = _work(proj) / "timeline" / f"{stem}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=1)
    if not p.exists() or p.read_text(encoding="utf-8") != text:
        p.write_text(text, encoding="utf-8")
    return p


# ----------------------------------------------------------------- prompt --

PROMPT = """You are the animator of an educational video. Write the animation for ONE
section as a Manim Community module, using this kit:
{api}

Two complete, verified scenes in the required style (from another video; copy
the craft, not the content):
```python
{example}
```
```python
{example2}
```

How to design the section (this is what separates a good scene from a bad one):
- Show the thing itself, not text about it. Quantities are bar lengths, counts
  of cells, plotted curves, counters (ValueTracker + always_redraw); change is
  motion (fill, move, grow, recolour, count up); a formula is built term by
  term. A box with an explanation typed inside it is NOT a drawing: bullet
  lists, paragraphs and "title + sentence" cards are a failure. A card names a
  thing in 2-5 words.
- Fill the frame. The finished picture spans most of the width (9-12.5 units)
  and uses the height from y = 2.6 down to about -3.2. Draw big: cells 0.7-1.2,
  bars 7-11 wide, plots 8 x 4.5. No large empty panels, nothing parked in a
  corner.
- What a diagram shows and the number beside it must agree: a block drawn with
  18 of 20 cells valid is u = 0.9, not 0.95.
- One idea on screen at a time. Build it step by step, each step at the
  sentence that says it; when the narration moves on, self.clear() and start
  the next picture. A 60 s section is usually 3-5 pictures.
- Every sentence changes something on screen. A long sentence (over 6 s) gets
  2-3 steps placed with self.until(self.t(k) + seconds).
- Big and few: headlines 36-46, labels 26-32, nothing under 24. A label is at
  most 8 words. Never put the narration sentence on screen.
- Place by relation (next_to, arrange, move_to on another mobject) and leave
  air: at least 0.25 between neighbours. Labels sit beside lines and arrows,
  never on them; text is fully inside its box (fit) or fully outside.
- One read at a time: bring in one new thing per step, lead the eye to it
  (Indicate, a colour change, an arrow) and let it stand. Text stays up at
  least letters / 15 + 1.5 seconds; never clear a picture less than 1 s after
  its last step. Motions are quick (0.5-1 s), meanings are held.
- When a new line replaces an old one in the same spot, FadeOut the old one in
  the same go().
- Colour carries meaning and stays fixed through the section.
- Animations inside one sentence must fit in it: the sum of their rt is at most
  the sentence's length. Typical rt: 0.5-1.0; a slow reveal 2-6.
- Numbers, names and values on screen come from the narration. Anything you
  derive (a ratio, a total, a formula result) must be arithmetically right and
  must agree with what the narration says at that moment. Do not add facts.
- No images, SVG files, photos or external assets. No code listing unless the
  narration reads code.

Video: {video}
{brief}Section {pos} of {total}: {title}
{neighbours}Animation idea from the script: {anim}

Narration sentences with their times in seconds (call self.at(k) for every k,
in order, and animate what that sentence says):
{sents}
Section length: {dur:.1f} s.

Requirements:
- One module: `from prompt2render.beat_kit import *`, one class
  `Scene{stem}(Beat)` with STEM = "{stem}" and a TITLE of at most 5 words,
  whose construct() ends with self.finish().
- Only self.go(...) plays animations; never self.play, self.wait or self.add
  of new content without an animation.
Return only the Python code.
"""


def build_prompt(script, sec, sents: list[dict], dur: float) -> str:
    from . import beat_kit
    secs = list(script.sections)
    pos = next((i for i, s in enumerate(secs) if s.stem == sec.stem), 0)
    nb = ""
    if pos > 0:
        nb += f"Previous section: {secs[pos - 1].title}\n"
    if pos + 1 < len(secs):
        nb += f"Next section: {secs[pos + 1].title}\n"
    meta = getattr(script, "meta", None) or {}
    brief = "".join(f"{k}: {str(meta[m]).strip()}\n" for k, m in
                    (("Audience", "audience"), ("Producer brief", "brief"))
                    if str(meta.get(m, "") or "").strip())
    rows = []
    for k, s in enumerate(sents):
        a, e = float(s.get("start", 0)), float(s.get("end", 0))
        nxt = float(sents[k + 1].get("start", e)) if k + 1 < len(sents) else dur
        rows.append(f"{k}. [{a:.1f}-{e:.1f}, next at {nxt:.1f}: {max(nxt - a, 0):.1f} s] "
                    f"{str(s.get('text', '')).strip()}")
    return PROMPT.format(
        api=beat_kit.KIT_API.strip(), example=beat_kit.EXAMPLE_SCENE.strip(),
        example2=beat_kit.EXAMPLE_SCENE_2.strip(),
        video=getattr(script, "title", "") or sec.title, brief=brief[:2500],
        pos=pos + 1, total=len(secs), title=sec.title, neighbours=nb,
        anim=(str(getattr(sec, "anim", "") or "").strip() or "(none)")[:1500],
        sents="\n".join(rows), dur=dur, stem=sec.stem)


# ----------------------------------------------------------------- checks --

_TYPO = str.maketrans({"—": "-", "–": "-", "‘": "'", "’": "'", "“": '"', "”": '"'})
_BANNED = (
    (r"self\.(play|wait)\(", "uses self.play/self.wait; use self.go(...), self.at(k) "
                             "and self.until(t) only"),
    (r"\b(ImageMobject|SVGMobject)\(", "uses an image/SVG file; draw with Manim shapes only"),
    (r"\b(subprocess|os\.system|open\(|requests|urllib|shutil)\b",
     "does file/network/process work; a scene only draws"),
)


def clean_source(raw: str) -> str:
    from .scenes import strip_fences
    src = strip_fences(raw)
    m = re.search(r"```(?:python)?\s*\n(.*?)\n```", src, re.S)
    if m and "class Scene" in m.group(1):
        src = m.group(1)
    try:
        compile(src, "<scene>", "exec")
    except SyntaxError:
        src = src.translate(_TYPO)
    return src.strip() + "\n"


def check_source(src: str, stem: str) -> str:
    try:
        compile(src, f"scene_{stem}.py", "exec")
    except SyntaxError as e:
        return f"SyntaxError: {e}"
    if "prompt2render.beat_kit" not in src:
        return "missing `from prompt2render.beat_kit import *`"
    if not re.search(rf"class Scene{re.escape(stem)}\(Beat\)", src):
        return f"missing `class Scene{stem}(Beat)`"
    for pat, why in _BANNED:
        if re.search(pat, src):
            return why
    if "self.finish()" not in src:
        return "missing self.finish() at the end of construct()"
    return ""


def _env(proj: Path, **extra: str) -> dict:
    from . import cfg
    env = cfg.tex_enriched_env()
    env["P2R_PROJECT_DIR"] = str(proj)
    env["P2R_BEAT_TIMELINE"] = str(_work(proj) / "timeline")
    env.pop("P2R_BEAT_MEASURE", None)
    env.update(extra)
    return env


_BOX = set("│─┌┐└┘╭╮╰╯|+- ")


def _err_tail(text: str, limit: int = 2200) -> str:
    keep = [ln.strip(" │|") for ln in text.splitlines()
            if ln.strip() and not set(ln.strip()) <= _BOX]
    return "\n".join(keep)[-limit:]


def measure_scene(proj: Path, scene: Path, stem: str) -> dict:
    """Run a scene on the virtual clock, no frames. Returns the kit's report
    (seen / trace / sheet / issues) or {"error": traceback tail}."""
    w = _work(proj) / "measure"
    w.mkdir(parents=True, exist_ok=True)
    js = w / f"{stem}.json"
    js.unlink(missing_ok=True)
    cmd = [sys.executable, "-m", "manim", "-ql", "--dry_run", "--disable_caching",
           "--progress_bar", "none", "--media_dir", str(w / stem), str(scene), f"Scene{stem}"]
    try:
        r = subprocess.run(cmd, cwd=str(proj), capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=_env(proj, P2R_BEAT_MEASURE=str(js)), timeout=600)
    except subprocess.TimeoutExpired:
        return {"error": "the scene did not finish a dry run in 600 s (an endless loop?)"}
    if r.returncode or not js.exists():
        return {"error": _err_tail((r.stdout or "") + "\n" + (r.stderr or ""))
                or f"exit {r.returncode}"}
    return json.loads(js.read_text(encoding="utf-8"))


FACTS = """You are fact-checking the on-screen text of one section of an educational video.
Video: {video}
Section: {title}

For each narration sentence: the text visible once its animation has played.
{steps}

Report ONLY real errors:
- a number, unit, name or value that contradicts the narration at that moment
  or earlier on-screen text;
- arithmetic that is wrong (a ratio, sum, percentage or formula result);
- a statement that is factually false about the subject.
Ignore wording, style, abbreviations, layout, rounding the narration itself
uses, and things the scene simply has not shown yet.
Return JSON only: {{"ok": true|false, "problems": ["sentence k: what is wrong and what it should be", ...]}}
"""


def check_facts(proj: Path, script, sec, sents: list[dict], trace: dict) -> list[str]:
    """Cached by what the scene shows. An unreadable verdict passes."""
    if os.environ.get("P2R_BEAT_FACTS", "1").strip().lower() in _OFF:
        return []
    steps = "\n".join(
        f"{k}. {str(s.get('text', '')).strip()}\n   -> {json.dumps((trace.get(str(k)) or {}).get('text', []), ensure_ascii=False)}"
        for k, s in enumerate(sents))
    path = _work(proj) / "verify" / f"{sec.stem}.json"
    key = _sha(VERSION, steps)
    try:
        old = json.loads(path.read_text(encoding="utf-8"))
        if old.get("key") == key:
            return old["facts"]
    except (OSError, ValueError, KeyError):
        pass
    try:
        r = _json(_advisory(FACTS.format(video=getattr(script, "title", ""), title=sec.title,
                                    steps=steps), 6000, label="beat-facts", json_object=True))
    except Exception as exc:
        _warn(f"section {sec.stem}: fact check skipped ({str(exc)[:120]})")
        return []
    facts = [] if r.get("ok") else [str(p) for p in (r.get("problems") or [])][:8]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"key": key, "facts": facts}, indent=1, ensure_ascii=False),
                    encoding="utf-8")
    return facts


# ----------------------------------------------------------------- review --

def _sheet_times(m: dict, starts: list[float], dur: float) -> list[float]:
    """The fullest frames: just before each clear() and at the end, topped up
    with sentence ends."""
    want = sorted({round(max(0.0, min(t, dur) - 0.2), 2) for t in (m.get("sheet") or [dur])})
    extra = [round(max(0.0, t - 0.2), 2) for t in starts[1:]]
    i = 0
    while len(want) < min(6, len(starts)) and i < len(extra):
        step = max(1, len(extra) // 6)
        t = extra[min(i * step, len(extra) - 1)]
        if all(abs(t - x) > 1.5 for x in want):
            want.append(t)
        i += 1
    want = sorted(want)
    if len(want) > SHEET_FRAMES:
        idx = [round(j * (len(want) - 1) / (SHEET_FRAMES - 1)) for j in range(SHEET_FRAMES)]
        want = [want[j] for j in sorted(set(idx))]
    return want


def draft_sheet(proj: Path, scene: Path, stem: str, times: list[float]) -> bytes:
    """Draft-render the scene and tile the frames at ``times`` into one JPEG."""
    from PIL import Image, ImageDraw
    w = _work(proj) / "draft" / stem
    w.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "-m", "manim", "-ql", "-r", "960,540", "--fps", "10",
           "--disable_caching", "--progress_bar", "none", "--media_dir", str(w),
           "-o", "draft.mp4", str(scene), f"Scene{stem}"]
    r = subprocess.run(cmd, cwd=str(proj), capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=_env(proj), timeout=1200)
    clips = [p for p in w.rglob("draft.mp4") if "partial_movie_files" not in p.parts]
    if r.returncode or not clips:
        raise BeatError("draft render failed:\n" + _err_tail((r.stdout or "") + (r.stderr or "")))
    clip = max(clips, key=lambda p: p.stat().st_mtime_ns)
    tiles = []
    for i, t in enumerate(times):
        png = w / f"f{i:02d}.png"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", str(clip),
                        "-frames:v", "1", str(png)], check=False)
        if not png.exists():
            continue
        im = Image.open(png).convert("RGB").resize((640, 360))
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, 46, 30], fill=(255, 200, 87))
        d.text((8, 8), f"{i + 1}", fill=(0, 0, 0))
        tiles.append(im)
    if not tiles:
        raise BeatError("no frames could be read from the draft render")
    cols = 3
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (640 * cols, 360 * rows), (11, 16, 32))
    for i, im in enumerate(tiles):
        sheet.paste(im, (640 * (i % cols), 360 * (i // cols)))
    sheet.save(w / "sheet.jpg", "JPEG", quality=85)
    buf = io.BytesIO()
    sheet.save(buf, "JPEG", quality=85)
    return buf.getvalue()


REVIEW = """This contact sheet shows {n} frames of one animated section of an educational
video, numbered 1..{n} in their yellow corner tags, left to right, top to bottom.
Section: {title}
What the narrator is saying at each frame:
{frames}

You are the last reviewer before publishing. Reject only defects a viewer would
notice:
- text overlapping other text, or text running across a shape edge, line or curve;
- anything cut off by the frame edge or colliding with the title row at the top;
- text too small to read on a phone, or a frame crowded with text;
- two pictures drawn on top of each other (an old step not cleared);
- a frame that is empty or nearly empty apart from the title, a drawing that is
  small in a mostly empty frame, or large empty panels;
- a frame that is only sentences typed into boxes where the narration describes
  something that could be drawn (say what to draw);
- a diagram that plainly contradicts what the narrator is saying.
Do not ask for more decoration, different colours or wording. If the frames are
clean, say ok.
Return JSON only: {{"ok": true|false, "problems": ["frame N: the defect and how to fix it", ...]}}
"""


def review(proj: Path, sec, sents: list[dict], scene: Path, m: dict, starts: list[float],
           dur: float) -> list[str]:
    """Vision pass over a draft render. Never blocks: failures return []."""
    if os.environ.get("P2R_BEAT_REVIEW", "1").strip().lower() in _OFF:
        return []
    times = _sheet_times(m, starts, dur)
    try:
        sheet = draft_sheet(proj, scene, sec.stem, times)
    except BeatError:
        raise
    except Exception as exc:
        _warn(f"section {sec.stem}: review skipped ({str(exc)[:120]})")
        return []

    def said(t):
        k = max([i for i, a in enumerate(starts) if a <= t + 0.25], default=0)
        return str(sents[k].get("text", "")).strip()[:160]

    frames = "\n".join(f"{i + 1}. ({t:.0f}s) {said(t)}" for i, t in enumerate(times))
    try:
        r = _json(_advisory(REVIEW.format(n=len(times), title=sec.title, frames=frames), 2500,
                       label="beat-review", json_object=True,
                       image=base64.b64encode(sheet).decode(), review=True))
    except Exception as exc:
        _warn(f"section {sec.stem}: review skipped ({str(exc)[:120]})")
        return []
    return [] if r.get("ok", True) else [str(p) for p in (r.get("problems") or [])][:8]


# ------------------------------------------------------------------ write --

def _flag(proj: Path, stem: str, problem: str) -> None:
    """Worklist of kept-but-flawed scenes; an entry clears when its scene passes."""
    with _LOCK:
        path = _work(proj) / "review_needed.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        if problem:
            data[stem] = {"status": "needs_review", "reason": problem}
        elif stem in data:
            data.pop(stem)
        else:
            return
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _judge(proj: Path, script, sec, sents, scene: Path, src: str, n: int,
           starts: list[float], dur: float, vision: bool) -> tuple[tuple, str, bool]:
    """(rank, problem, looked) for one version on disk. rank[0] > 0: unusable."""
    problem = check_source(src, sec.stem)
    if problem:
        return (2, 0, 0, 0), problem, False
    m = measure_scene(proj, scene, sec.stem)
    if "error" in m:
        return (2, 0, 0, 0), "the scene crashed:\n" + m["error"], False
    missing = sorted(set(range(n)) - set(m.get("seen") or []))
    if missing:
        return (1, len(missing), 0, 0), (f"self.at(k) was never reached for sentences {missing}; "
                                         "call it for every sentence, in order"), False
    issues = list(m.get("issues") or [])
    facts = check_facts(proj, script, sec, sents, m.get("trace") or {})
    if facts:
        return ((0, len(facts), len(issues), 0),
                "wrong content on screen:\n- " + "\n- ".join(facts), False)
    if issues:
        return ((0, 0, len(issues), 0),
                "layout / timing problems found by running it:\n- " + "\n- ".join(issues[:14]),
                False)
    if not vision:
        return (0, 0, 0, 0), "", False
    try:
        seen = review(proj, sec, sents, scene, m, starts, dur)
    except BeatError as exc:
        return (2, 0, 0, 0), str(exc), False
    if seen:
        return ((0, 0, 0, len(seen)),
                "a reviewer looking at the rendered frames found:\n- " + "\n- ".join(seen), True)
    return (0, 0, 0, 0), "", True


def write_scene(proj: Path, script, sec, sents: list[dict], dur: float) -> tuple[Path, str]:
    """The scene file for a section and its outstanding problem ('' = clean)."""
    proj = Path(proj)
    stem = sec.stem
    scene = _work(proj) / f"scene_{stem}.py"
    stamp = scene.with_suffix(".key")
    tl = write_timeline(proj, stem, sents, dur)
    starts = json.loads(tl.read_text(encoding="utf-8"))["starts"]
    n = len(sents)

    if scene.exists() and scene.with_suffix(".hand").exists():
        src = scene.read_text(encoding="utf-8")
        rank, problem, _ = _judge(proj, script, sec, sents, scene, src, n, starts, dur, False)
        if rank[0]:
            raise BeatError(f"hand-written scene {scene} does not run: {problem[:600]}")
        if problem:
            _warn(f"section {stem}: hand-written scene has findings: {problem[:400]}")
        _flag(proj, stem, problem)
        return scene, problem

    from . import beat_kit
    prompt = build_prompt(script, sec, sents, dur)
    key = _sha(VERSION, prompt, tl.read_text(encoding="utf-8"),
               Path(beat_kit.__file__).read_text(encoding="utf-8"))
    if scene.exists() and stamp.exists():
        try:
            old = json.loads(stamp.read_text(encoding="utf-8"))
            if old.get("key") == key:
                return scene, str(old.get("problem", ""))
        except ValueError:
            pass

    feedback, best, rounds = "", None, REVIEW_ROUNDS
    for attempt in range(1, ATTEMPTS + 1):
        try:
            src = clean_source(_llm(prompt + feedback, 16000, label="beat-scene"))
        except Exception as exc:
            if best is None and attempt == ATTEMPTS:
                raise BeatError(f"scene writer failed: {str(exc)[:200]}") from exc
            _warn(f"section {stem} attempt {attempt}: writer call failed ({str(exc)[:120]})")
            continue
        scene.write_text(src, encoding="utf-8")
        rank, problem, looked = _judge(proj, script, sec, sents, scene, src, n, starts, dur,
                                       vision=rounds > 0)
        if looked and problem:
            rounds -= 1
        if not problem:
            stamp.write_text(json.dumps({"key": key, "problem": "", "attempts": attempt}),
                             encoding="utf-8")
            _flag(proj, stem, "")
            _say(f"section {stem}: scene ok (version {attempt}"
                 f"{', reviewed' if looked else ''})")
            return scene, ""
        _warn(f"section {stem} version {attempt}: {problem[:260]}")
        if rank[0] == 0 and (best is None or rank < best[0]):
            best = (rank, src, problem)
        feedback = (f"\n\nYour previous version:\n```python\n{src}\n```\nwas rejected. {problem}\n"
                    "Fix exactly these findings and keep what already works. "
                    "Return the corrected full module.")
    if best is None:
        scene.unlink(missing_ok=True)
        raise BeatError(f"section {stem}: no runnable scene after {ATTEMPTS} versions")
    scene.write_text(best[1], encoding="utf-8")
    stamp.write_text(json.dumps({"key": key, "problem": best[2], "attempts": ATTEMPTS}),
                     encoding="utf-8")
    _flag(proj, stem, best[2])
    _warn(f"section {stem}: kept with findings; listed in build/beat/review_needed.json")
    return scene, best[2]


# ----------------------------------------------------------------- engine --

def _inputs(proj: Path, script, index: int):
    from . import align
    from .scenes import _section_audio_dur
    sec = next(s for s in script.sections if s.index == index)
    data = align.load(proj, sec.stem) or {}
    sents = data.get("sentences") or []
    if not sents:
        raise BeatError(f"section {sec.stem} has no alignment; run align first")
    dur = (_section_audio_dur(proj, sec.stem) or float(data.get("audio_dur") or 0)
           or max(1.0, float(sents[-1].get("end", 8.0))))
    return sec, sents, float(dur)


def generate_section(proj: Path, script, index: int) -> Path:
    """Write, check and render one section. Returns the record path."""
    from . import beat_kit, visuals
    proj = Path(proj)
    if (str(proj), index) in _FAILED:
        raise BeatError(_FAILED[(str(proj), index)])
    sec, sents, dur = _inputs(proj, script, index)
    record = proj / "build" / "scenes" / f"scene_{sec.stem}.threejs.json"
    clip = proj / "sections" / f"{sec.stem}.mp4"
    scene, problem = write_scene(proj, script, sec, sents, dur)
    quality = os.environ.get("P2R_MANIM_QUALITY", "h").lower()
    key = _sha(VERSION, scene.read_text(encoding="utf-8"), round(dur, 3),
               (_work(proj) / "timeline" / f"{sec.stem}.json").read_text(encoding="utf-8"),
               Path(beat_kit.__file__).read_text(encoding="utf-8"), quality)
    if record.exists() and clip.exists():
        try:
            if json.loads(record.read_text(encoding="utf-8")).get("key") == key:
                _say(f"section {sec.stem}: clip current, skipping")
                return record
        except ValueError:
            pass
    _say(f"section {sec.stem}: rendering ({len(sents)} sentences, {dur:.1f}s)")
    visuals.manim_scene(proj, script, scene, f"Scene{sec.stem}", index, quality=quality,
                        media_dir=_work(proj) / "media" / sec.stem)
    from .scenes import _ir_from_section
    scene_ir = _ir_from_section(sec, sents, "auto", duration=dur, proj=proj).to_dict()
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(json.dumps({
        "backend": "beat", "key": key, "clip": str(clip), "source": str(scene),
        "duration": dur, "findings": problem, "scene_ir": scene_ir,
        "routing": {"renderer": "beat", "reasons": ["engine beat"]}},
        indent=2, sort_keys=True), encoding="utf-8")
    return record


def prepare(proj: Path, script, indices: list[int], jobs: int | None = None) -> None:
    """Generate several sections at once so the per-section calls that follow
    are cache hits. Failures are left for those calls to report."""
    if len(indices) < 2:
        return
    try:
        jobs = jobs or int(os.environ.get("P2R_BEAT_JOBS", "3"))
    except ValueError:
        jobs = 3
    if jobs < 2:
        return
    _say(f"generating {len(indices)} sections, {min(jobs, len(indices))} at a time")

    def one(i):
        try:
            generate_section(proj, script, i)
        except (Exception, SystemExit) as exc:
            _FAILED[(str(proj), i)] = str(exc)[:400]

    with ThreadPoolExecutor(max_workers=min(jobs, len(indices))) as pool:
        list(pool.map(one, indices))
