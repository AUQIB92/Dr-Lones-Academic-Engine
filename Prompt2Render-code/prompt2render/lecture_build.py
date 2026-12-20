"""Side-by-side lecture build: script.md -> C code left, Manim right.

``build`` routes here when script.md sets ``layout: lecture``. The harness
path asks the model for a full-screen scene and hopes it draws a readable code
panel; this path makes the layout structural instead:

    harness  the harness's script stages (planner_script -> chunker_scene ->
             planner_pedagogy -> reviser_script -> verifier_pedagogy): a
             script that fails the pedagogy gate stops the build
    plan     per section, the model tags every narration sentence (one beat)
             with the C lines it executes; those tags drive the Remotion
             highlight on the left
    scenes   per section, the model writes only the right-hand animation
             against :mod:`prompt2render.lecture_kit`, one ``self.at(k)`` per
             sentence; a measure pass checks it runs, reaches every sentence,
             stays on the pane and keeps text off text, and failures go back
             to the model with the exact finding; an LLM then fact-checks
             what each sentence leaves on screen against the C code
    facts    every build re-checks every scene (hand edits too, cached by
             source); wrong values on screen stop the build before voicing
    pace     teaching pace: fixed animations are stretched by the kit's SLOW,
             then each beat is lengthened until its animation fits plus HOLD
             seconds to explain it
    clips    render each scene at 1080p (cached by scene + timing)
    render   the Remotion ``Lecture`` composition via :mod:`lecture_stage`,
             plus ``voiceover_cues.md``: every sentence with its video time,
             for recording a voice-over against the finished video

Everything lands under ``build/lecture/`` except the clips and manifest,
which Remotion needs inside its ``public/`` folder.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import cfg, llm, textseg
from .lecture_kit import EXAMPLE_SCENE, KIT_API, LEGEND_KEYS, THEME

FPS = 30
HEAD = 0.45   # silence before a section's first sentence
GAP = 0.6     # between sentences
TAIL = 0.9    # after the last sentence (covers the cross-fade)
WPS = 2.2     # speaking rate for timing without a voice track
HOLD = 1.2    # still time after a beat's animation, to explain what it showed
SCENE_ATTEMPTS = 3
CODE_FILES = ("code.c", "code.cpp", "code.h", "code.txt")


class LectureBuildError(RuntimeError):
    pass


def is_lecture(script) -> bool:
    return str(script.meta.get("layout", "")).strip().lower() == "lecture"


def _sha(*parts: str) -> str:
    h = hashlib.sha1()
    for p in parts:
        h.update(p.encode("utf-8"))
        h.update(b"\0")
    return h.hexdigest()[:16]


def _work(d: Path) -> Path:
    w = d / "build" / "lecture"
    w.mkdir(parents=True, exist_ok=True)
    return w


def _public_dir(d: Path) -> tuple[Path, str]:
    """Remotion serves public/; each lecture gets its own folder there."""
    from .lecture_stage import remotion_dir
    rel = f"p2r_lectures/{re.sub(r'[^A-Za-z0-9]+', '_', d.name).strip('_')[:40]}_{_sha(str(d))[:6]}"
    return remotion_dir() / "public" / rel, rel


def _sentences(script, section) -> list[str]:
    lang = script.meta.get("lang")
    return [s.text for s in textseg.sentences(section.narration, lang)]


def _code_file(d: Path) -> str:
    for name in CODE_FILES:
        p = d / name
        if p.exists():
            return p.read_text(encoding="utf-8").rstrip()
    return ""


def _env(**extra: str) -> dict:
    """Subprocess env: scenes import prompt2render from the repo root."""
    env = {**os.environ, **extra}
    root = str(Path(__file__).resolve().parents[1])
    env["PYTHONPATH"] = os.pathsep.join(p for p in (root, env.get("PYTHONPATH", "")) if p)
    return env


_BOX = set("│─┌┐└┘╭╮╰╯|+- ")  # Rich draws ASCII boxes when piped


def _err_tail(text: str, limit: int = 2500) -> str:
    """Manim's Rich traceback without the box drawing: frames + the exception."""
    keep = [ln.strip(" │|") for ln in text.splitlines()
            if ln.strip() and not set(ln.strip()) <= _BOX]
    return "\n".join(keep)[-limit:]


def _json(text: str) -> dict:
    text = text.strip()
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0) if m else text)


# ------------------------------------------------------------------- plan --
_PLAN_PROMPT = """You are planning one section of a side-by-side programming lecture.
The LEFT half of the screen shows a C listing; the line(s) being discussed are
highlighted while each narration sentence is spoken. The RIGHT half shows an
animation (written later).

Lecture brief:
{brief}

{code_block}

Section {stem}: {title}
Animation idea: {anim}

Narration, one sentence per beat ({n} beats):
{numbered}

Return JSON only:
{{
  "label": "short file-like name for the listing, e.g. selection_sort",
  "code": ["exact C lines shown on the left for this whole section", ...],
  "beats": [{{"lines": [1-based line numbers in "code" this sentence is about, or []],
             "note": "2-6 word on-screen keyword for this beat"}}, ...],
  "legend": [["i (pass)", "iC"], ...]
}}
Rules:
- "beats" has exactly {n} entries, in sentence order.
- "code" is real, compilable C, at most 30 lines; reuse the canonical listing
  (or the part of it this section is about) rather than inventing a new one.
  Keep the same listing across sections unless the section is about other code.
- Highlight only lines the sentence actually talks about or executes.
- "legend" maps the animation's colour roles to labels, 2-5 entries, using only
  these keys: {keys} (iC yellow outer index, jC cyan inner index, minC pink
  tracked index, okC green sorted/done, swapC orange swap/write, badC red,
  violet). Same legend for every section of a lecture.
"""


def plan_section(d: Path, script, section, code: str) -> dict:
    sents = _sentences(script, section)
    if not sents:
        raise LectureBuildError(f"section {section.stem} has no narration")
    brief = str(script.meta.get("brief", "")).strip()
    code_block = (f"Canonical C listing for the lecture:\n{code}" if code
                  else "No separate listing: take the C code from the brief.")
    prompt = _PLAN_PROMPT.format(
        brief=brief or script.title, code_block=code_block, stem=section.stem,
        title=section.title, anim=section.anim or "(none)", n=len(sents),
        numbered="\n".join(f"{k}. {t}" for k, t in enumerate(sents)),
        keys=", ".join(LEGEND_KEYS))
    cache = _work(d) / "plan" / f"{section.stem}.json"
    key = _sha(prompt)
    if cache.exists():
        old = json.loads(cache.read_text(encoding="utf-8"))
        if old.get("key") == key:
            return old
    err = ""
    for attempt in range(3):
        raw = llm.complete(prompt + err, max_tokens=4000, json_object=True,
                           label="lecture-plan")
        try:
            p = _json(raw)
            lines = [str(x).rstrip() for x in p["code"]]
            beats = p["beats"]
            if not lines or len(lines) > 40:
                raise ValueError(f"code has {len(lines)} lines; need 1..30")
            if len(beats) != len(sents):
                raise ValueError(f"beats has {len(beats)} entries; need exactly {len(sents)}")
            out_beats = []
            for b in beats:
                ln = sorted({int(x) for x in (b.get("lines") or [])})
                bad = [x for x in ln if not 1 <= x <= len(lines)]
                if bad:
                    raise ValueError(f"line numbers {bad} are outside 1..{len(lines)}")
                out_beats.append({"lines": ln, "note": str(b.get("note", ""))[:60]})
            legend = [[str(a), str(k)] for a, k in (p.get("legend") or [])
                      if str(k) in LEGEND_KEYS][:5]
            res = {"key": key, "stem": section.stem, "title": section.title,
                   "label": re.sub(r"\W+", "_", str(p.get("label") or "code"))[:32],
                   "code": lines, "legend": legend,
                   "beats": [{"text": t, **b} for t, b in zip(sents, out_beats)]}
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
            return res
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as e:
            cfg.warn(f"[lecture] plan {section.stem} attempt {attempt + 1}: {e}")
            err = f"\n\nYour previous answer was rejected: {e}. Fix that and return JSON only."
    raise LectureBuildError(f"could not plan section {section.stem}")


# ----------------------------------------------------------------- scenes --
_SCENE_PROMPT = """Write the RIGHT-hand animation for one section of a side-by-side
programming lecture, as a Manim Community module using this kit:
{api}

Here is a complete, verified scene in this style (another lecture):
```python
{example}
```

Lecture brief (follow its visual rules and colours):
{brief}

The LEFT half is already showing this C listing; highlighted lines per sentence
are given below. Animate what each highlighted line DOES, at the moment it runs.
{code}

Section {stem}: {title}
Animation idea: {anim}

Sentences (call self.at(k) for every k, in order, then animate that sentence):
{beats}

Requirements:
- One module, `from prompt2render.lecture_kit import *`, one class
  `S{stem}(LScene)` with STEM = "{stem}", ending with self.finish().
- Every animation goes through self.go(...); never self.play or self.wait.
- Keep everything inside the pane; at most one status line (self.tell) at a time;
  no paragraphs on screen - keywords and numbers only.
- Values and counts shown must be correct for the data being sorted/processed.
Return only the Python code.
"""


def _scene_prompt(script, section, plan: dict) -> str:
    code = "\n".join(f"{k:>2}  {ln}" for k, ln in enumerate(plan["code"], 1))
    beats = "\n".join(
        f"{k}. [lines {', '.join(map(str, b['lines'])) or '-'}] ({b['note']}) {b['text']}"
        for k, b in enumerate(plan["beats"]))
    return _SCENE_PROMPT.format(
        api=KIT_API.strip(), example=EXAMPLE_SCENE.strip(),
        brief=str(script.meta.get("brief", "")).strip() or script.title,
        code=code, stem=section.stem, title=section.title,
        anim=section.anim or "(none)", beats=beats)


_TYPO = str.maketrans({"—": "-", "–": "-", "‘": "'", "’": "'", "“": '"', "”": '"'})


def _fix_typography(src: str) -> str:
    """Models paste typographic dashes/quotes into code; Python rejects them
    outside strings. Only applied when the source does not compile as is."""
    try:
        compile(src, "<scene>", "exec")
        return src
    except SyntaxError:
        return src.translate(_TYPO)


def _check_source(src: str, stem: str) -> str:
    try:
        compile(src, f"S{stem}.py", "exec")
    except SyntaxError as e:
        return f"SyntaxError: {e}"
    if f"class S{stem}(" not in src:
        return f"missing `class S{stem}(LScene)`"
    if re.search(r"self\.(play|wait)\(", src):
        return "uses self.play/self.wait; use self.go(...) and self.at(k) only"
    if "self.finish()" not in src:
        return "missing self.finish() at the end of construct()"
    return ""


def measure_scene(d: Path, scene: Path, stem: str, timeline: Path) -> dict:
    """Run a scene without rendering frames; returns need/seen/issues or error."""
    w = _work(d) / "measure"
    w.mkdir(parents=True, exist_ok=True)
    js = w / f"{stem}.json"
    js.unlink(missing_ok=True)
    env = _env(P2R_LECTURE_MEASURE=str(js), P2R_LECTURE_TIMELINE=str(timeline))
    cmd = [sys.executable, "-m", "manim", "-ql", "--dry_run", "--disable_caching",
           "--progress_bar", "none", "--media_dir", str(w / stem), str(scene), f"S{stem}"]
    r = subprocess.run(cmd, cwd=str(d), capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=env, timeout=600)
    if r.returncode or not js.exists():
        tail = _err_tail((r.stdout or "") + "\n" + (r.stderr or ""))
        return {"error": tail or f"exit {r.returncode}"}
    return json.loads(js.read_text(encoding="utf-8"))


_VERIFY_PROMPT = """You are checking the facts shown in one section of a programming lecture.
C listing on screen (left half):
{code}

For each narration sentence, what the animation (right half) shows once that
sentence's animation has played: "arrays" = cell values left to right,
"text" = visible labels.
{steps}
{prev}
Check ONLY correctness: array values must be what the C code / algorithm
produces at that point; counts, comparisons, indices and verdicts must be right;
what is shown must not contradict the sentence. Ignore style, wording, layout,
and things the sentence simply does not show yet.
Return JSON only: {{"ok": true|false, "problems": ["sentence k: what is wrong and what it should be", ...]}}
"""


def verify_trace(plan: dict, trace: dict, prev_end: dict | None) -> list[str] | None:
    """Text-only fact check of what the scene actually puts on screen.
    None when the verdict is unreadable (passes, but is not cached)."""
    code = "\n".join(f"{k:>2}  {ln}" for k, ln in enumerate(plan["code"], 1))
    steps = "\n".join(
        f"{k}. {b['text']}\n   -> {json.dumps(trace.get(str(k), {}), ensure_ascii=False)}"
        for k, b in enumerate(plan["beats"]))
    prev = (f"\nThe previous section ended showing: {json.dumps(prev_end, ensure_ascii=False)}\n"
            "Continuing data must start from that state unless a sentence introduces new data.\n"
            if prev_end else "")
    raw = llm.complete(_VERIFY_PROMPT.format(code=code, steps=steps, prev=prev),
                       max_tokens=8000, json_object=True, label="lecture-verify")
    try:
        r = _json(raw)
    except (ValueError, json.JSONDecodeError):
        cfg.warn("[lecture] fact check returned no readable verdict")
        return None  # an unreadable verdict must not block the build
    return [] if r.get("ok") else [str(p) for p in (r.get("problems") or [])][:8]


def check_facts(d: Path, stem: str, src: str, plan: dict, trace: dict,
                prev_end: dict | None) -> list[str]:
    """verify_trace, cached by scene source + plan + what it showed."""
    path = _work(d) / "verify" / f"{stem}.json"
    key = _sha(src, json.dumps(plan["beats"], sort_keys=True),
               json.dumps(trace, sort_keys=True), json.dumps(prev_end, sort_keys=True))
    if path.exists():
        old = json.loads(path.read_text(encoding="utf-8"))
        if old.get("key") == key:
            return old["facts"]
    facts = verify_trace(plan, trace, prev_end)
    if facts is None:
        return []
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"key": key, "facts": facts}, indent=1, ensure_ascii=False),
                    encoding="utf-8")
    return facts


#: The harness's front stages, run as a partial pipeline before planning.
HARNESS_STAGES = ("planner_script", "chunker_scene", "planner_pedagogy",
                  "reviser_script", "verifier_pedagogy")


def pedagogy_gate(d: Path, script):
    """Run the harness's script stages over the lecture: the same pedagogy
    review, revision (rewrites script.md) and hard gate as a harness build,
    with its cache and logs in build/harness/. Returns the script as it is on
    disk afterwards. P2R_LECTURE_SKIP_PEDAGOGY=1 skips it."""
    if os.environ.get("P2R_LECTURE_SKIP_PEDAGOGY", "").strip() in ("1", "true", "yes"):
        cfg.warn("[lecture] pedagogy gate skipped (P2R_LECTURE_SKIP_PEDAGOGY)")
        return script
    from .harness.context import SceneContext
    from .harness.events import EventBus
    from .harness.loader import build_plugins
    from .harness.logging_ import StructuredLogger
    from .harness.runner import GateFailure, HarnessRunner
    from .project import parse_script

    plugins = [p for p in build_plugins() if p.name in HARNESS_STAGES]
    if missing := set(HARNESS_STAGES) - {p.name for p in plugins}:
        cfg.warn(f"[lecture] harness stages disabled in config.yaml: {sorted(missing)}")
    log = d / "build" / "harness" / "log.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    runner = HarnessRunner(plugins, StructuredLogger(log), EventBus(),
                           enforce_final_video=False)
    cfg.say("[lecture] harness: " + " -> ".join(p.name for p in plugins))
    try:
        ctx = runner.run(SceneContext(prompt=d / "script.md", project_dir=d))
    except GateFailure as e:
        raise LectureBuildError(
            f"harness gate failed: {e}\nfix script.md (or P2R_LECTURE_SKIP_PEDAGOGY=1); "
            f"log: {log}") from e
    for f in ctx.check_results.get("verifier_pedagogy", []):
        cfg.say(f"[lecture] pedagogy {f.get('status')} (score {f.get('score')}, "
                f"{f.get('issue_count', 0)} issue(s))")
    return parse_script(d / "script.md")


def _end_state(d: Path, stem: str) -> dict | None:
    js = _work(d) / "measure" / f"{stem}.json"
    if not js.exists():
        return None
    trace = json.loads(js.read_text(encoding="utf-8")).get("trace") or {}
    return trace[max(trace, key=int)] if trace else None


def _flag_review(d: Path, stem: str, problem: str) -> None:
    """Worklist of kept-but-flawed scenes; an entry clears when its scene passes."""
    path = _work(d) / "review_needed.json"
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if problem:
        data[stem] = {"status": "needs_review", "reason": problem}
    else:
        data.pop(stem, None)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def write_scene(d: Path, script, section, plan: dict, timeline: Path,
                prev_end: dict | None = None) -> Path:
    scene = _work(d) / "scenes" / f"s{section.stem}.py"
    scene.parent.mkdir(parents=True, exist_ok=True)
    prompt = _scene_prompt(script, section, plan)
    if prev_end:
        prompt += ("\nThe previous section ENDED with this on screen; if this section "
                   "continues the same data, start from exactly this state:\n"
                   f"{json.dumps(prev_end, ensure_ascii=False)}\n")
    key = _sha(prompt)
    stamp = scene.with_suffix(".key")
    # Hand-edited scene: `touch s<stem>.hand` keeps it even when the prompt
    # changed (e.g. an edit upstream moved this section's start state).
    # The measure and fact gates still check it on every build.
    if scene.exists() and scene.with_suffix(".hand").exists():
        cfg.say(f"[lecture] scene {section.stem}: hand-edited, kept")
        return scene
    if scene.exists() and stamp.exists() and stamp.read_text().strip() == key:
        return scene
    n = len(plan["beats"])
    feedback = ""
    # Best runnable attempt so far: (rank, src, problem); fewer wrong facts
    # beat fewer layout findings.
    best: tuple[tuple[int, int], str, str] | None = None
    for attempt in range(SCENE_ATTEMPTS):
        from .scenes import strip_fences
        src = _fix_typography(strip_fences(llm.complete(
            prompt + feedback, max_tokens=16000, label="lecture-scene")))
        problem = _check_source(src, section.stem)
        if not problem:
            scene.write_text(src, encoding="utf-8")
            m = measure_scene(d, scene, section.stem, timeline)
            if "error" in m:
                problem = "the scene crashed:\n" + m["error"]
            else:
                missing = sorted(set(range(n)) - set(m["seen"]))
                issues = m["issues"]
                if missing:
                    problem = f"self.at(k) was never reached for sentences {missing}"
                elif facts := check_facts(d, section.stem, src, plan,
                                          m.get("trace") or {}, prev_end):
                    problem = "wrong values on screen:\n- " + "\n- ".join(facts)
                    rank = (len(facts), len(issues))
                elif issues:
                    problem = "layout problems:\n- " + "\n- ".join(issues[:12])
                    rank = (0, len(issues))
                else:
                    stamp.write_text(key)
                    _flag_review(d, section.stem, "")
                    cfg.say(f"[lecture] scene {section.stem}: ok (attempt {attempt + 1})")
                    return scene
                if not missing and (best is None or rank < best[0]):
                    best = (rank, src, problem)
        cfg.warn(f"[lecture] scene {section.stem} attempt {attempt + 1}: {problem[:300]}")
        feedback = (f"\n\nYour previous code:\n```python\n{src}\n```\nwas rejected: {problem}\n"
                    "Return the corrected full module.")
    if best is not None:  # runs and reaches every sentence, but has findings
        scene.write_text(best[1], encoding="utf-8")
        stamp.write_text(key)
        _flag_review(d, section.stem, best[2])
        cfg.warn(f"[lecture] scene {section.stem}: kept with findings; listed in "
                 "build/lecture/review_needed.json")
        return scene
    raise LectureBuildError(f"scene {section.stem} failed {SCENE_ATTEMPTS} attempts")


# ------------------------------------------------------------------- pace --
def build_timeline(plans: list[dict], need: dict | None, timeline: Path,
                   rel: str, script, spoken: dict | None = None) -> dict:
    """``spoken``: per-stem sentence seconds when the lecture is voiced; a
    beat then lasts at least its sentence instead of the reading estimate."""
    sections, cursor = [], 0.0
    for n, p in enumerate(plans, 1):
        stem = f"{n:02d}"
        t, beats = HEAD, []
        for k, b in enumerate(p["beats"]):
            if spoken and stem in spoken:
                dur = max(1.2, spoken[stem][k])
            else:
                dur = max(1.2, len(b["text"].split()) / WPS)
            if need and stem in need:
                dur = max(dur, need[stem][k] + HOLD - GAP)
            beats.append({"cue": f"s{k}", "t": round(t, 3), "abs": round(cursor + t, 3),
                          "lines": b["lines"], "window": None, "note": b["note"]})
            t += dur + GAP
        dur = round(round((t - GAP + TAIL) * FPS) / FPS, 3)
        sections.append({
            "stem": stem, "index": n, "title": p["title"], "label": p["label"],
            "start": round(cursor, 3), "end": round(cursor + dur, 3), "duration": dur,
            "clip": f"{rel}/clips/{stem}.mp4", "code": p["code"], "beats": beats})
        cursor += dur
    legend = next((p["legend"] for p in plans if p["legend"]), [])
    manifest = {
        "version": 1, "title": script.title,
        "course": script.meta.get("course", ""), "lang": script.meta.get("lang", "en"),
        "fps": FPS, "width": 1920, "height": 1080,
        "durationInSeconds": round(cursor, 3), "audio": None,
        "pane": {"codeW": 940, "animX": 940, "animW": 980}, "theme": THEME,
        "sections": sections, "tag": script.title.upper()[:60],
        "legend": legend, "codeFontSize": 30,
    }
    timeline.mkdir(parents=True, exist_ok=True)
    for sec in sections:
        (timeline / f"section_{sec['stem']}.json").write_text(json.dumps({
            "stem": sec["stem"], "duration": sec["duration"],
            "cues": {b["cue"]: b["t"] for b in sec["beats"]}}, indent=2), encoding="utf-8")
    return manifest


def cue_sheet(d: Path, manifest: dict, plans: list[dict]) -> Path:
    def ts(x: float) -> str:
        return f"{int(x // 60)}:{x % 60:04.1f}"

    out = [f"# {manifest['title']} - voice-over cue sheet", "",
           f"Total {ts(manifest['durationInSeconds'])}. Start each sentence at its time; "
           "its animation plays right after. Times are video time.", ""]
    for sec, p in zip(manifest["sections"], plans):
        out += [f"## {sec['stem']} - {sec['title']}  ({ts(sec['start'])} - {ts(sec['end'])})", ""]
        beats = sec["beats"]
        for k, (b, pb) in enumerate(zip(beats, p["beats"])):
            end = beats[k + 1]["abs"] if k + 1 < len(beats) else sec["end"]
            hl = f"  [C lines {', '.join(map(str, b['lines']))}]" if b["lines"] else ""
            out.append(f"- **{ts(b['abs'])}** ({end - b['abs']:.1f}s){hl} - {pb['text']}")
        out.append("")
    path = d / "voiceover_cues.md"
    path.write_text("\n".join(out), encoding="utf-8")
    return path


# ------------------------------------------------------------------ clips --
def render_clip(d: Path, stem: str, scene: Path, timeline: Path, public: Path,
                quality: str) -> str:
    sec_json = (timeline / f"section_{stem}.json").read_text(encoding="utf-8")
    fp = _sha(scene.read_text(encoding="utf-8"), sec_json, quality)
    dst = public / "clips" / f"{stem}.mp4"
    stamp = _work(d) / "clips" / f"{stem}.fp"
    if dst.exists() and stamp.exists() and stamp.read_text().strip() == fp:
        return f"{stem}: cached"
    media = _work(d) / "manim" / stem  # one per scene: parallel renders race on the Tex cache
    env = _env(P2R_LECTURE_TIMELINE=str(timeline))
    env.pop("P2R_LECTURE_MEASURE", None)
    cmd = [sys.executable, "-m", "manim", f"-q{quality}", "--fps", str(FPS),
           "--media_dir", str(media), "--disable_caching", "--progress_bar", "none",
           "-o", f"S{stem}.mp4", str(scene), f"S{stem}"]
    r = subprocess.run(cmd, cwd=str(d), capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=env)
    if r.returncode:
        raise LectureBuildError(f"clip {stem} failed:\n{_err_tail(r.stdout + r.stderr)}")
    res = {"l": "480p30", "m": "720p30", "h": "1080p30"}[quality]
    src = media / "videos" / scene.stem / res / f"S{stem}.mp4"
    dst.parent.mkdir(parents=True, exist_ok=True)
    if quality == "h":
        shutil.copy2(src, dst)
    else:  # drafts still go through Remotion at 1920x1080
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vf",
                        "scale=1920:1080:flags=lanczos", "-c:v", "libx264", "-crf", "18",
                        "-pix_fmt", "yuv420p", str(dst)], check=True)
    stamp.parent.mkdir(parents=True, exist_ok=True)
    stamp.write_text(fp)
    return f"{stem}: rendered"


# ------------------------------------------------------------------ build --
def build(d: Path, script, *, quality: str = "h", jobs: int = 2,
          concurrency: int | None = 2, only: list[str] | None = None,
          render: bool = True, args=None) -> Path:
    """Run the whole lecture path. Every stage is cached.

    Voiced when the backend (``--backend`` > ``tts_backend:`` >
    ``P2R_TTS_BACKEND``) is a real TTS: see :mod:`prompt2render.lecture_voice`.
    """
    os.environ["P2R_PROJECT_DIR"] = str(d)  # token accounting lands in the project
    code = _code_file(d)
    work = _work(d)
    timeline = work / "timeline"
    public, rel = _public_dir(d)
    script = pedagogy_gate(d, script)
    sections = script.sections

    cfg.say(f"[lecture] planning {len(sections)} section(s)")
    plans = [plan_section(d, script, s, code) for s in sections]

    # Scenes are written against a draft timeline at reading pace; the measure
    # pass then reports what each beat's animation actually needs.
    build_timeline(plans, None, timeline, rel, script)
    # In order: each section starts from the state the previous one ended in.
    scenes, prev_end = {}, None
    for s in sections:
        if not only or s.stem in only:
            scenes[s.stem] = write_scene(d, script, s, plans[s.index - 1], timeline, prev_end)
        else:
            scenes[s.stem] = work / "scenes" / f"s{s.stem}.py"
        prev_end = _end_state(d, s.stem)

    cfg.say("[lecture] measuring animation time per sentence")
    need, measured = {}, {}
    for stem, scene in scenes.items():
        m = measure_scene(d, scene, stem, timeline)
        if "error" in m:
            raise LectureBuildError(f"scene {stem} no longer runs:\n{m['error']}")
        need[stem], measured[stem] = m["need"], m

    # The fact gate, on every build: hand-edited and "kept with findings"
    # scenes get checked too, and wrong values never reach the render.
    cfg.say("[lecture] fact-checking what each sentence shows")
    wrong, prev_end = {}, None
    for s in sections:
        m = measured[s.stem]
        trace = m.get("trace") or {}
        facts = check_facts(d, s.stem, scenes[s.stem].read_text(encoding="utf-8"),
                            plans[s.index - 1], trace, prev_end)
        problems = ((["wrong values on screen:"] + facts) if facts else []) + m["issues"]
        _flag_review(d, s.stem, "\n- ".join(problems))
        if facts:
            wrong[s.stem] = facts
        prev_end = trace[max(trace, key=int)] if trace else None
    if wrong:
        report = "\n".join(f"- scene {st}: {f}" for st, fs in wrong.items() for f in fs)
        if os.environ.get("P2R_LECTURE_ALLOW_WRONG", "").strip() in ("1", "true", "yes"):
            cfg.warn(f"[lecture] wrong values on screen (allowed by P2R_LECTURE_ALLOW_WRONG):\n{report}")
        else:
            raise LectureBuildError(
                "fact gate: scenes show wrong values (build/lecture/review_needed.json); "
                f"fix build/lecture/scenes/s<stem>.py and rebuild:\n{report}")
    from . import lecture_voice
    vopts = lecture_voice.settings(script, args)
    spoken = None
    if vopts:
        spoken = {}
        for s in sections:
            durs = lecture_voice.section_durations(d, script, s, vopts)
            if len(durs) != len(plans[s.index - 1]["beats"]):
                raise LectureBuildError(
                    f"section {s.stem}: {len(durs)} voiced sentences but "
                    f"{len(plans[s.index - 1]['beats'])} planned beats")
            spoken[s.stem] = durs
    else:
        cfg.say("[lecture] silent build (backend estimate); record against "
                "voiceover_cues.md")
    manifest = build_timeline(plans, need, timeline, rel, script, spoken)
    public.mkdir(parents=True, exist_ok=True)
    if vopts:
        manifest["audio"] = lecture_voice.mixdown(d, manifest, public, rel, vopts)
    mpath = public / "manifest.json"
    mpath.write_text(json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")
    cues = cue_sheet(d, manifest, plans)
    cfg.say(f"[lecture] timeline {manifest['durationInSeconds'] / 60:.1f} min; cue sheet {cues}")

    with ThreadPoolExecutor(jobs) as ex:
        for msg in ex.map(lambda st: render_clip(d, st, scenes[st], timeline, public, quality),
                          sorted(scenes)):
            cfg.say(f"[lecture] clip {msg}")

    if not render:
        return mpath
    from . import lecture_stage
    return lecture_stage.render_lecture(
        d, manifest_path=mpath, concurrency=concurrency,
        want_audio=bool(manifest.get("audio")),
        write_timeline_files=False, stage=False)
