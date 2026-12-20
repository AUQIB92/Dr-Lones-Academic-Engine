"""Machine engine: a section drawn as a coloured isometric station line
(/anatomy iso kit) with Manim labels, synced to the narration.

Pipeline for one section:
  1. spec      build/machine/<stem>.spec.json (hand-written wins) or an LLM
               plan from the aligned sentences: 1..7 stations, each a real
               part kind (cabinet lens chamber sieve vault press tray) with a
               short name, a sub-line taken from the narration, and the
               sentence that activates it.
  2. page      station_line.mjs -> coloured black HTML with a __draw hook
  3. frames    headless Chrome (kit drive.mjs) poses every frame on the
               sentence clock; identical poses are captured once
  4. labels    Manim (labels.py) draws chips + leaders + belt flow on black,
               pixel-aligned to the anchors measured in the page
  5. clip      screen-blend of 3 over 4 -> sections/<stem>.mp4 (silent,
               exactly the section's audio length) + scene_<stem>.threejs.json
               record (backend "machine"), which the harness hydrates.
Everything is cached by a hash of spec + timing + kit version.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
KINDS = ("cabinet", "lens", "chamber", "sieve", "vault", "press", "tray")
COLORS = ["#38bdf8", "#818cf8", "#a78bfa", "#f472b6", "#fb7185", "#fbbf24", "#34d399"]
FPS = 30
TRAVEL = 1.1
DROP = 150  # px: centre the bench vertically (its lower part of the frame is empty)
VERSION = "machine-4"
LAYOUTS = ("line", "loop", "stack", "hub")


def kit_dir() -> Path:
    return Path(os.environ.get("P2R_MACHINE_KIT", Path.home() / ".claude/skills/anatomy"))


def _sha(*parts) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(json.dumps(p, sort_keys=True, default=str).encode())
    return h.hexdigest()[:16]


# ---------------------------------------------------------------- spec ------

PROMPT = """You design an explainer animation: an isometric machine where one
lit token moves through STATIONS, one station per idea the narration below
walks through. First choose the machine's STRUCTURE so it matches the shape
of the idea (do not default to line):
  line  = a one-way sequence of stages (boot sequence, compile pipeline,
          a request passing through steps)
  loop  = a repeating cycle that comes back to the start (fetch-decode-execute,
          round-robin scheduling, an event loop, read-eval-print) - 3-7 stations
  stack = layers from bottom to top (hardware -> kernel -> user programs,
          network layers, memory hierarchy) - 2-5 stations, station 0 = BOTTOM
  hub   = one central component serving several others (the OS managing CPU,
          memory, disk and I/O; a server and its clients) - station 0 = HUB,
          then 2-6 satellites in the order narrated
Each station is a real machine part whose kind matches what it does:
  cabinet = a source / store of items      lens   = inspect, read, analyse
  chamber = test, run, measure (dial)      sieve  = filter, sort, split
  vault   = secure, harden, protect        press  = transform, stamp, fix
  tray    = output, collect, deliver
Narration sentences (index: text):
{sents}

Return JSON: {{"layout": "line" | "loop" | "stack" | "hub",
 "plate": "<one short engraved word or empty>",
 "stations": [{{"kind": "<kind>", "name": "<= 22 chars, UPPERCASE ok>",
   "sub": "<= 28 chars, a fact or number stated in the narration>",
   "sentence": <index of the sentence where this station starts>,
   "engrave": "<optional <=8 char word on the part, or empty>"}}]}}
Rules: 2-7 stations; sentence indices strictly increasing; first station
starts at sentence 0 or later; never invent numbers that are not in the
narration; if the narration is not a step-by-step process, still map its
ideas to 2-4 stations in order."""


def check_spec(spec: dict, n_sents: int) -> dict:
    st = spec.get("stations")
    if not isinstance(st, list) or not 1 <= len(st) <= 7:
        raise ValueError("stations must be a list of 1-7 items")
    last = -1
    for s in st:
        if s.get("kind") not in KINDS:
            raise ValueError(f"unknown kind {s.get('kind')!r}")
        i = int(s.get("sentence", 0))
        if i <= last or i >= max(1, n_sents):
            raise ValueError("sentence indices must increase and exist")
        last = i
        s["sentence"] = i
        s["name"] = str(s.get("name", "")).strip()[:28] or s["kind"].upper()
        s["sub"] = str(s.get("sub", "")).strip()[:34]
        s["engrave"] = str(s.get("engrave", "") or "").strip()[:8]
    spec["plate"] = str(spec.get("plate", "") or "")[:8]
    lay = str(spec.get("layout", "line") or "line").strip().lower()
    if lay not in LAYOUTS:
        raise ValueError(f"layout must be one of {LAYOUTS}")
    if lay == "stack" and len(st) > 5:
        raise ValueError("stack takes at most 5 stations")
    if lay in ("loop", "hub") and len(st) < 3:
        raise ValueError(f"{lay} needs at least 3 stations")
    spec["layout"] = lay
    return spec


def plan_spec(proj: Path, stem: str, sents: list[dict]) -> dict:
    hand = proj / "build" / "machine" / f"{stem}.spec.json"
    if hand.exists():
        return check_spec(json.loads(hand.read_text(encoding="utf-8")), len(sents))
    from .. import llm
    text = "\n".join(f"{i}: {s.get('text', '')}" for i, s in enumerate(sents))
    prompt = PROMPT.format(sents=text)
    cache = proj / "build" / "machine" / f"{stem}.plan.json"
    key = _sha(VERSION, prompt)
    if cache.exists():
        old = json.loads(cache.read_text(encoding="utf-8"))
        if old.get("key") == key:
            return old["spec"]
    err = ""
    for _ in range(3):
        raw = llm.complete(prompt + err, max_tokens=3000, json_object=True, label="machine-plan")
        try:
            spec = check_spec(json.loads(raw[raw.find("{"): raw.rfind("}") + 1]), len(sents))
            break
        except (ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
            err = f"\n\nYour previous answer was rejected: {exc}. Fix it."
    else:
        raise RuntimeError(f"section {stem}: no valid machine spec ({err.strip()})")
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"key": key, "spec": spec}, indent=1), encoding="utf-8")
    return spec


# ------------------------------------------------------------ timeline ------

def _along(leg: list, u: float) -> tuple:
    """Point at fraction u (0..1) of a polyline, by length."""
    seg = [((a, b), sum((b[j] - a[j]) ** 2 for j in range(3)) ** 0.5) for a, b in zip(leg, leg[1:])]
    total = sum(l for _, l in seg) or 1.0
    d = u * total
    for n, ((a, b), l) in enumerate(seg):
        if d <= l or n == len(seg) - 1:
            f = 0.0 if l == 0 else min(1.0, d / l)
            return tuple(round(a[j] + (b[j] - a[j]) * f, 2) for j in range(3))
        d -= l
    return tuple(leg[-1])


def poses(spec: dict, sents: list[dict], dur: float, start, legs: list):
    """Per-frame (x, y, z, station, phase, moving) on the sentence clock."""
    acts = [float(sents[s["sentence"]].get("start", 0.0)) for s in spec["stations"]]
    n = int(round(dur * FPS))
    out = []
    for f in range(n):
        t = f / FPS
        i = max([j for j, a in enumerate(acts) if a <= t], default=-1)
        if i < 0:
            out.append((*map(float, start), 0, 0.0, True))
            continue
        leg = legs[i]
        travel = TRAVEL * (1.0 if len(leg) <= 2 else 1.5)
        u = (t - acts[i]) / travel
        if u < 1:
            e = u * u * (3 - 2 * u)
            out.append((*_along(leg, e), i, 1.0, True))
            continue
        nxt = acts[i + 1] if i + 1 < len(acts) else dur
        dwell = max(0.5, nxt - acts[i] - travel)
        p = min(1.0, (t - acts[i] - travel) / min(dwell, 4.0))
        last = i == len(acts) - 1
        if last and t > dur - 1.0:
            p = 0.85 + 0.15 * min(1.0, (t - (dur - 1.0)) / 0.9)
        out.append((*map(float, leg[-1]), i, round(p, 3), False))
    return out, acts


# -------------------------------------------------------------- render ------

def _node(script: Path, *args, cwd: Path | None = None) -> str:
    env = dict(os.environ, P2R_MACHINE_KIT=str(kit_dir()))
    r = subprocess.run(["node", str(script), *map(str, args)], cwd=cwd, env=env,
                       capture_output=True, text=True, timeout=1800)
    if r.returncode:
        raise RuntimeError(f"node {script.name} failed: {(r.stderr or r.stdout)[-600:]}")
    return r.stdout


def render(spec: dict, sents: list[dict], dur: float, work: Path, out_clip: Path) -> None:
    work.mkdir(parents=True, exist_ok=True)
    (work / "spec.json").write_text(json.dumps(spec, indent=1), encoding="utf-8")
    page = work / "machine.html"
    _node(HERE / "station_line.mjs", work / "spec.json", page)
    drive = kit_dir() / "scripts" / "drive.mjs"

    # measure geometry once
    probe = [["wait", 1200], ["eval",
             "JSON.stringify({legs: window.__LEGS, legidx: window.__LEGIDX, start: window.__START, a: (()=>{const b=document.querySelector('.iso-plate').getBoundingClientRect();"
             "return [...document.querySelectorAll('[data-anchor]')].map(c=>{const r=c.getBoundingClientRect();return [(r.x-b.x)*2,(r.y-b.y)*2]})})(),"
             "w: document.querySelector('.iso-plate').getBoundingClientRect().width*2, h: document.querySelector('.iso-plate').getBoundingClientRect().height*2})"]]
    (work / "probe.json").write_text(json.dumps(probe), encoding="utf-8")
    txt = _node(drive, page, "--actions", work / "probe.json", "--width", 1100, "--height", 700)
    line = next(l for l in txt.splitlines() if l.startswith("eval:") and "legs" in l)
    geo = json.loads(json.loads(line.split("eval:", 1)[1].strip()))
    ox, oy = (geo["w"] - 1920) / 2, (geo["h"] - 1080) / 2
    anchors = [[x - ox, y - oy] for x, y in geo["a"]]

    frames, acts = poses(spec, sents, dur, geo["start"], geo["legs"])
    n_frames = round(dur * FPS)  # what the per-section sync QC gate expects
    uniq: list[list] = []
    for f in frames:
        if uniq and uniq[-1][0] == f:
            uniq[-1][1] += 1
        else:
            uniq.append([f, 1])
    fdir = work / "frames"
    if fdir.exists():
        shutil.rmtree(fdir)
    fdir.mkdir()
    actions = [["wait", 1200]]
    concat = []
    for i, (pose, count) in enumerate(uniq):
        x, y, z, s, p, m = pose
        actions += [["eval", f"__draw({x},{y},{z},{s},{p},{'true' if m else 'false'});1"],
                    ["shot", str(fdir / f"{i:05d}.png"), ".iso-plate", 2]]
        concat.append(f"file '{fdir / f'{i:05d}.png'}'\nduration {count / FPS:.4f}")
    concat.append(f"file '{fdir / f'{len(uniq) - 1:05d}.png'}'")
    (work / "actions.json").write_text(json.dumps(actions), encoding="utf-8")
    (work / "frames.txt").write_text("\n".join(concat) + "\n", encoding="utf-8")
    _node(drive, page, "--actions", work / "actions.json", "--width", 1100, "--height", 700)
    base = work / "machine.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(work / "frames.txt"),
                    "-vf", ("pad=w='max(iw,1920)':h='max(ih,1080)':x=(ow-iw)/2:y=(oh-ih)/2:color=black,"
                           f"crop=1920:1080,fps={FPS},format=yuv420p"),
                    "-c:v", "libx264", "-crf", "16", "-frames:v", str(n_frames), str(base)], check=True)

    # labels (Manim, black) aligned to the anchors
    n = len(spec["stations"])
    cfg = {"dur": dur, "acts": acts, "anchors": anchors[:n], "layout": spec.get("layout", "line"),
           "legs": [[anchors[j] for j in leg] for leg in geo["legidx"]], "names": [f"{i + 1}  {s['name'].upper()}" for i, s in enumerate(spec["stations"])],
           "subs": [s["sub"] for s in spec["stations"]], "colors": [COLORS[i % 7] for i in range(n)]}
    (work / "labels.json").write_text(json.dumps(cfg), encoding="utf-8")
    env = dict(os.environ, P2R_MACHINE_LABELS=str(work / "labels.json"))
    subprocess.run([sys.executable, "-m", "manim", "-r", "1920,1080", "--fps", str(FPS), "--disable_caching",
                    "-o", "labels.mp4", "--media_dir", str(work / "manim"), str(HERE / "labels.py"), "Labels"],
                   check=True, env=env, capture_output=True)
    labels = next((work / "manim").rglob("labels.mp4"))
    out_clip.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(base), "-i", str(labels), "-filter_complex",
                    "[0]format=gbrp[a];[1]format=gbrp[b];[a][b]blend=all_mode=screen,"
                    f"crop=1920:{1080 - DROP}:0:0,pad=1920:1080:0:{DROP}:black,format=yuv420p",
                    "-frames:v", str(n_frames), "-c:v", "libx264", "-crf", "17", "-an", str(out_clip)], check=True)


def generate_section(proj: Path, script, index: int) -> Path:
    from .. import align, cfg
    from ..scenes import _section_audio_dur
    sec = next(s for s in script.sections if s.index == index)
    data = align.load(proj, sec.stem)
    sents = data.get("sentences") or []
    if not sents:
        raise RuntimeError(f"section {sec.stem} has no alignment; run align first")
    dur = _section_audio_dur(proj, sec.stem) or max(1.0, float(sents[-1].get("end", 8.0)))
    record = proj / "build" / "scenes" / f"scene_{sec.stem}.threejs.json"
    clip = proj / "sections" / f"{sec.stem}.mp4"
    from .. import anatomy_auto as aa
    if aa.enabled():
        # context-aware figure designed for this section; any failure falls through to the station line
        title = getattr(sec, "title", "") or getattr(script, "title", "") or sec.stem
        ctx = aa.context_from_sentences(str(title), sents, dur)
        akey = _sha(VERSION, "dyn", ctx, (Path(aa.__file__)).read_text())
        try:
            if not (record.exists() and clip.exists() and json.loads(record.read_text()).get("key") == akey):
                cfg.say(f"section {sec.stem}: designing a context anatomy figure ({dur:.1f}s)")
                mode = aa.plate(ctx, proj / "build" / "machine" / sec.stem / "anatomy", clip)
                _write_record(proj, sec, sents, dur, record, clip, akey, {"anatomy": mode})
            return record
        except Exception as exc:  # never blocks: the station line below still renders
            cfg.say(f"section {sec.stem}: context figure failed ({str(exc)[:120]}); station line")
    spec = plan_spec(proj, sec.stem, sents)
    key = _sha(VERSION, spec, [(s.get("start"), s.get("end")) for s in sents], round(dur, 3),
               (HERE / "station_line.mjs").read_text(), (HERE / "labels.py").read_text())
    if record.exists() and clip.exists():
        try:
            if json.loads(record.read_text()).get("key") == key:
                cfg.say(f"section {sec.stem}: machine clip current, skipping")
                return record
        except ValueError:
            pass
    cfg.say(f"section {sec.stem}: rendering {spec.get('layout', 'line')} machine ({len(spec['stations'])} stations, {dur:.1f}s)")
    render(spec, sents, dur, proj / "build" / "machine" / sec.stem, clip)
    _write_record(proj, sec, sents, dur, record, clip, key, spec)
    return record


def _write_record(proj, sec, sents, dur, record, clip, key, spec) -> None:
    record.parent.mkdir(parents=True, exist_ok=True)
    from ..scenes import _ir_from_section
    # Scene IR v1 has no "machine" renderer; the record's backend says machine.
    scene_ir = _ir_from_section(sec, sents, "auto", duration=dur, proj=proj).to_dict()
    record.write_text(json.dumps({"backend": "machine", "key": key, "clip": str(clip), "spec": spec,
                                  "duration": dur, "scene_ir": scene_ir,
                                  "routing": {"renderer": "machine", "reasons": ["engine machine"]}},
                                 indent=2, sort_keys=True), encoding="utf-8")
