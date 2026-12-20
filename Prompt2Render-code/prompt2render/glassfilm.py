"""Glass film: a whole lecture as glass panels, cinematic stills and Blender
objects in Remotion (``remotion/src/glass/GlassFilm.tsx``), with no Manim.

    python -m prompt2render.glassfilm "CS502/01 What Is an Operating System"
    python -m prompt2render.glassfilm <slug> --plan-only     # plan + assets, no render
    python -m prompt2render.glassfilm <slug> --preview 60    # first 60 s only

Inputs are what ``prompt2render build`` has already made: script.md, the
per-sentence timings in ``build/voice/NN/sentences.json``, the section offsets
in ``build/audio_map.json`` and the mastered ``build/master.m4a``.

Per section the LLM picks shots from a fixed vocabulary and pins each shot and
each revealed item to a sentence index, so the picture always lands on the
sentence that speaks it. Assets are free or local only: Iconify icons and
Wikimedia Commons stills (keyless, licence recorded) and Blender stills
rendered on this machine. A missing asset degrades the shot, never the build.

Work files: ``build/glass/`` (plans cached by prompt hash). Output:
``out/final.mp4`` (``out/preview.mp4`` with ``--preview``).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import blender_assets, cfg, freefetch, llm, textseg
from .project import parse_script

REPO = Path(__file__).resolve().parents[1]
KINDS = ("title", "cards", "stack", "timeline", "meter", "flow", "term",
         "photo", "object", "terminal")
#: Blender still shapes this machine can draw with real geometry.
OBJECTS = ("cpu", "ram", "laptop", "mainframe", "server rack",
           "supercomputer", "motherboard", "transistor", "gear")
PROMPT_VERSION = "glass-v1"


def _sha(*parts: str) -> str:
    h = hashlib.sha1()
    for p in parts:
        h.update(p.encode("utf-8"))
        h.update(b"\0")
    return h.hexdigest()[:16]


def _json(text: str) -> dict:
    text = text.strip()
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0) if m else text)


def _work(d: Path) -> Path:
    w = d / "build" / "glass"
    w.mkdir(parents=True, exist_ok=True)
    return w


def _public(d: Path) -> tuple[Path, str]:
    rel = f"glass/{re.sub(r'[^A-Za-z0-9]+', '_', d.name).strip('_')[:40]}_{_sha(str(d))[:6]}"
    return REPO / "remotion" / "public" / rel, rel


# ------------------------------------------------------------------ plan --
_PROMPT = """You are the art director of a premium lecture video. The picture is
built ONLY from glass panels (frosted translucent cards over a dark aurora),
cinematic photographs and rendered 3D hero objects. There is no whiteboard and
no Manim. Plan the shots for ONE section.

Course: {course}. Lecture: {title}.
Section {stem}: {sec_title}
Director's note for this section: {anim}

Narration sentences (index. text):
{numbered}

Shot kinds (pick the one that SHOWS the idea, vary them, never repeat a kind
twice in a row):
- title    {{heading, kicker, subtitle}}               opening or chapter card
- term     {{heading, text, kicker}}                    one key term + plain definition
- cards    {{heading, items:[{{title,text,icon}}]}}       2-6 parallel ideas
- stack    {{heading, items:[{{title,text,icon,highlight}}]}} layers listed TOP to BOTTOM (e.g. apps / OS / hardware)
- flow     {{heading, items:[{{title,text,icon}}]}}       2-5 steps in order, arrows between
- timeline {{heading, items:[{{year,title,text}}]}}       2-6 eras in order
- meter    {{heading, items:[{{title,value,text}}]}}      bars, value 0-100 (only numbers the narration states or that follow from it)
- terminal {{heading, items:[{{title,text}}]}}            shell commands (title = command, text = output)
- photo    {{query, heading, text, kicker}}              real photograph from Wikimedia Commons; query = 2-5 plain words of a real thing (e.g. "ENIAC computer", "IBM System/360", "punched card")
- object   {{object, heading, items:[{{title,text}}]}}    rendered 3D hero; object is one of: {objects}

Rules:
- "at" on every shot = sentence index where it appears. The first shot has at 0.
  Shots are in increasing "at" order. Aim for one shot per 2-4 sentences.
- Every item also has "at" = the sentence index that mentions it (>= its shot's at,
  < the next shot's at). Items appear one by one as they are spoken.
- Text is short: headings <= 7 words, item titles <= 4 words, item text <= 12 words.
- Facts must match the narration. Do not invent numbers, dates or names.
- icon = an Iconify id (prefix:name) from mdi, e.g. mdi:cpu-64-bit, mdi:memory,
  mdi:harddisk, mdi:monitor, mdi:keyboard, mdi:folder, mdi:shield-lock,
  mdi:lan, mdi:application, mdi:account, mdi:clock-outline, mdi:printer.
- Use at most one photo and at most one object per section, only where a
  real thing is being talked about.

Return JSON: {{"shots": [{{"at": 0, "kind": "...", ...}}, ...]}}
"""


def _sentences(script, section) -> list[str]:
    return [s.text for s in textseg.sentences(section.narration, script.meta.get("lang"))]


def _check(plan: dict, n: int) -> list[dict]:
    shots = plan.get("shots")
    if not isinstance(shots, list) or not shots:
        raise ValueError("no shots")
    out, last = [], -1
    for s in shots:
        kind = str(s.get("kind", ""))
        if kind not in KINDS:
            raise ValueError(f"unknown kind {kind!r}")
        at = int(s.get("at", -1))
        if not 0 <= at < n or at <= last:
            raise ValueError(f"shot at {at} out of order or range (n={n})")
        last = at
        if kind == "object" and str(s.get("object", "")).lower() not in OBJECTS:
            raise ValueError(f"object {s.get('object')!r} not in {OBJECTS}")
        if kind == "photo" and not str(s.get("query", "")).strip():
            raise ValueError("photo without query")
        out.append({**s, "at": at})
    if out[0]["at"] != 0:
        out[0]["at"] = 0
    for i, s in enumerate(out):
        hi = out[i + 1]["at"] if i + 1 < len(out) else n
        for it in s.get("items") or []:
            it["at"] = min(max(int(it.get("at", s["at"])), s["at"]), hi - 1)
    return out


def plan_section(d: Path, script, section, course: str) -> list[dict]:
    sents = _sentences(script, section)
    prompt = _PROMPT.format(
        course=course, title=script.title, stem=section.stem,
        sec_title=section.title, anim=section.anim or "(none)",
        numbered="\n".join(f"{k}. {t}" for k, t in enumerate(sents)),
        objects=", ".join(OBJECTS))
    cache = _work(d) / "plan" / f"{section.stem}.json"
    key = _sha(PROMPT_VERSION, prompt)
    if cache.exists():
        old = json.loads(cache.read_text(encoding="utf-8"))
        if old.get("key") == key:
            return old["shots"]
    err = ""
    for _ in range(3):
        raw = llm.complete(prompt + err, max_tokens=6000, json_object=True,
                           label="glass-plan")
        try:
            shots = _check(_json(raw), len(sents))
            break
        except (ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
            err = f"\n\nYour previous answer was rejected: {exc}. Fix it."
    else:
        raise RuntimeError(f"section {section.stem}: no valid glass plan ({err.strip()})")
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"key": key, "shots": shots}, indent=1), encoding="utf-8")
    return shots


# ---------------------------------------------------------------- assets --
def _place(src: Path, pub: Path, rel: str, name: str) -> str:
    dst = pub / name
    if not dst.exists() or dst.stat().st_size != src.stat().st_size:
        shutil.copyfile(src, dst)
    return f"{rel}/{name}"


def _icon(d: Path, name: str, pub: Path, rel: str, cache: dict) -> str | None:
    name = str(name or "").strip()
    if not name:
        return None
    if name not in cache:
        try:
            rec = freefetch.fetch_icon(name, d) if ":" in name else None
        except RuntimeError:
            rec = None
        if rec is None:
            rec = freefetch.fallback_icon(name.split(":")[-1].replace("-", " "), d)
        f = Path(rec["file"])
        cache[name] = _place(f, pub, rel, f"icon_{freefetch.safe_key(name)}{f.suffix}")
    return cache[name]


_FREE = re.compile(r"(cc0|cc[- ]by|public domain|pd|gfdl|attribution)", re.I)


def _photo(d: Path, query: str) -> dict | None:
    try:
        titles = freefetch.search_photos(query, limit=8)
    except RuntimeError as exc:
        print(f"[glass] photo search {query!r} failed: {exc}")
        return None
    for t in titles:
        try:
            rec = freefetch.fetch_photo(t, d, width=1920)
        except RuntimeError:
            continue
        if _FREE.search(rec.get("license", "")):
            return rec
    return None


def _object(d: Path, shape: str) -> Path | None:
    try:
        rec = blender_assets.resolve({"name": shape, "shape": shape,
                                      "view": "three_quarter"}, d)
        return Path(rec["file"])
    except Exception as exc:  # a Blender failure degrades one shot only
        print(f"[glass] blender {shape!r} failed: {exc}")
        return None


# -------------------------------------------------------------- manifest --
def build_manifest(d: Path, course: str, captions: bool = True) -> dict:
    script = parse_script(d / "script.md")
    amap = json.loads((d / "build" / "audio_map.json").read_text(encoding="utf-8"))
    pub, rel = _public(d)
    pub.mkdir(parents=True, exist_ok=True)
    icons: dict = {}
    sections, shots, lines = [], [], []
    for sec in script.sections:
        info = amap["sections"][sec.stem]
        t0, dur = float(info["start"]), float(info["dur"])
        timing = json.loads((d / "build" / "voice" / sec.stem / "sentences.json")
                            .read_text(encoding="utf-8"))
        starts = [t0 + float(s["start"]) for s in timing]
        for s in timing:
            lines.append({"text": s["text"], "start": round(t0 + s["start"], 3),
                          "end": round(t0 + s["end"], 3)})
        sections.append({"id": sec.stem, "title": sec.title,
                         "start": t0, "end": t0 + dur})
        plan = plan_section(d, script, sec, course)
        # Plans index the script's sentence split; the voice may split slightly
        # differently, so clamp into the voiced range.
        at = lambda k: starts[min(max(int(k), 0), len(starts) - 1)] if starts else t0
        for i, s in enumerate(plan):
            start = t0 if i == 0 else at(s["at"])
            end = at(plan[i + 1]["at"]) if i + 1 < len(plan) else t0 + dur
            shot = {"id": f"{sec.stem}_{i}", "kind": s["kind"], "section": sec.stem,
                    "start": round(start, 3), "end": round(max(end, start + 1.0), 3)}
            for k in ("kicker", "heading", "subtitle", "text"):
                if s.get(k):
                    shot[k] = str(s[k])
            items = []
            for it in s.get("items") or []:
                item = {"at": round(at(it["at"]), 3)}
                for k in ("title", "text", "year"):
                    if it.get(k) not in (None, ""):
                        item[k] = str(it[k])
                if it.get("value") is not None:
                    try:
                        item["value"] = float(it["value"])
                    except (TypeError, ValueError):
                        pass
                if it.get("highlight"):
                    item["highlight"] = True
                if it.get("icon"):
                    item["icon"] = _icon(d, it["icon"], pub, rel, icons)
                items.append(item)
            shot["items"] = items
            if s["kind"] == "photo":
                rec = _photo(d, s["query"])
                if rec:
                    f = Path(rec["file"])
                    shot["image"] = _place(f, pub, rel, f"photo_{freefetch.safe_key(rec['title'])[:60]}{f.suffix}")
                    shot["credit"] = " · ".join(x for x in (rec.get("artist", "")[:60], rec.get("license", ""), "Wikimedia Commons") if x)
                else:  # no free photo: keep the words, lose the picture
                    shot["kind"] = "term"
                    shot.setdefault("heading", s["query"].title())
            elif s["kind"] == "object":
                f = _object(d, str(s["object"]).lower())
                if f:
                    shot["image"] = _place(f, pub, rel, f"object_{freefetch.safe_key(s['object'])}.png")
                else:
                    shot["kind"] = "cards"
            shots.append(shot)
        print(f"[glass] {sec.stem} {sec.title}: {len(plan)} shots")
    audio = d / "build" / "master.m4a"
    m = {"fps": 30, "width": 1920, "height": 1080,
         "duration": round(float(amap["total"]) + 1.5, 3),
         "title": script.title, "course": course, "captions": captions,
         "sections": sections, "shots": shots, "lines": lines}
    if audio.exists():
        m["audio"] = _place(audio, pub, rel, "programme.m4a")
    return m


def render(d: Path, manifest: dict, out: Path, *, frames: str | None = None,
           concurrency: int | None = None) -> Path:
    props = _work(d) / "props.json"
    props.write_text(json.dumps({"manifest": manifest}), encoding="utf-8")
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["npx", "remotion", "render", "src/index.ts", "GlassFilm", str(out),
           f"--props={props}"]
    if frames:
        cmd.append(f"--frames={frames}")
    if concurrency:
        cmd.append(f"--concurrency={concurrency}")
    print("[glass] render:", " ".join(cmd[:5]), "...")
    r = subprocess.run(cmd, cwd=REPO / "remotion")
    if r.returncode != 0:
        raise SystemExit(f"[glass] Remotion render failed ({r.returncode})")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="glassfilm", description=__doc__.split("\n\n")[0])
    ap.add_argument("slug", help="'course/lecture' or a project directory")
    ap.add_argument("--plan-only", action="store_true")
    ap.add_argument("--preview", type=float, default=0.0,
                    help="render only the first N seconds to out/preview.mp4")
    ap.add_argument("--no-captions", action="store_true")
    ap.add_argument("--concurrency", type=int, default=None)
    a = ap.parse_args(argv)
    cfg.load_env()
    d = Path(a.slug) if Path(a.slug).is_dir() else cfg.project_dir(a.slug)
    course = d.parent.name if d.parent.name != "projects" else ""
    m = build_manifest(d, course, captions=not a.no_captions)
    (_work(d) / "manifest.json").write_text(json.dumps(m, indent=1), encoding="utf-8")
    print(f"[glass] {len(m['shots'])} shots, {m['duration']:.1f} s")
    if a.plan_only:
        return 0
    if a.preview:
        out = render(d, m, d / "out" / "preview.mp4",
                     frames=f"0-{int(a.preview * m['fps']) - 1}", concurrency=a.concurrency)
    else:
        out = render(d, m, d / "out" / "final.mp4", concurrency=a.concurrency)
    print(f"[glass] done: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
