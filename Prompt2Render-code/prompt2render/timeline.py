"""Work out when each still is on screen, and for exactly how many frames.

The old planner (tools/build_video.py cmd_plan) had a latent bug worth naming,
because it explains the shape of this one: it bumped starts forward to keep
them increasing, then clamped them backward to fit the section, and never
reconciled the two. On a dense section that yields a start past the one after
it, `frames` goes to zero or negative, and `-frames:v 0` writes a zero-byte
clip that breaks the concat much later, somewhere else entirely.

So the fitting pass here is explicit: push forward, pull back, and if the two
still disagree, *drop a reveal sub-step* and try again. Reveals are the
compressible thing; states are not. Nothing is ever silently merged.

Two smaller decisions that matter:

* Stills cue on the word, not the sentence, when the state names an anchor.
* Every start is pulled `lead_ms` earlier. A cut that lands just before the
  word reads as tight; one that lands after it reads as sloppy. 120 ms is
  free and it is the difference between "edited" and "generated".
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from . import align, cfg, textseg, voice
from .project import Script

MIN_STATE_FRAMES = 45          # 1.5 s — below this a cut reads as a twitch
MIN_REVEAL_FRAMES = 33         # 1.1 s
LONG_STILL_S = 12.0            # above this the picture has died on screen
SHORT_STILL_S = 1.5


def _word_starts(sents: list[dict]) -> list[tuple[float, str]]:
    out = []
    for s in sents:
        for w in s.get("words") or []:
            out.append((w["s"], w["w"]))
    return out


def _find_anchor(phrase: str, sents: list[dict], after: float) -> float | None:
    """Time of the first word of `phrase`, searching at or after `after`."""
    want = textseg.norm_tokens(phrase)
    if not want:
        return None
    words = [(w["s"], textseg.normalise_token(w["w"]))
             for s in sents for w in (s.get("words") or [])]
    flat = []
    for t, norm in words:
        for piece in (norm.split() or [""]):
            if piece:
                flat.append((t, piece))
    n = len(want)
    for i in range(len(flat) - n + 1):
        if flat[i][0] < after - 0.001:
            continue
        if [p for _, p in flat[i:i + n]] == want:
            return flat[i][0]
    return None


def _state_starts(manifest: list[dict], sents: list[dict],
                  dur: float) -> list[float]:
    """One start time per *state* (ignoring reveal sub-steps).

    Internal cue convention is zero-based (0..N-1). We strictly validate
    rather than silently clamping — a clamp would hide the exact
    ``cue 7 is outside 0..6`` class of bug that ``verifier_storyboard``
    hard-gates upstream. Clamping is therefore a bug, not a defense.
    """
    heads = [m for m in manifest if m["step"] == 0]
    starts: list[float] = []
    for m in heads:
        raw_cue = m.get("cue", 0)
        try:
            cue = int(raw_cue)
        except (TypeError, ValueError):
            raise SystemExit(
                f"[timeline] state {m.get('name','?')} has non-integer cue {raw_cue!r}"
            )
        if sents:
            if not (0 <= cue < len(sents)):
                raise SystemExit(
                    f"[timeline] state {m.get('name','?')} references cue {cue}, "
                    f"but section has {len(sents)} sentences (valid zero-based range: 0..{len(sents)-1})"
                )
            base = sents[cue]["start"]
        else:
            base = 0.0
        if m.get("anchor"):
            hit = _find_anchor(m["anchor"], sents, base)
            if hit is not None:
                base = hit
            else:
                cfg.warn(f"anchor {m['anchor']!r} not found in the narration — "
                         f"falling back to the sentence start")
        starts.append(min(max(base, 0.0), dur))
    return starts


def _expand(manifest: list[dict], state_starts: list[float], sents: list[dict],
            dur: float, drop: set[int]) -> list[dict]:
    """Flatten states and their reveal sub-steps into one timed still list."""
    heads = [m for m in manifest if m["step"] == 0]
    by_state: dict[int, list[dict]] = {}
    for m in manifest:
        by_state.setdefault(m["cue"], []).append(m)

    words = _word_starts(sents)
    out: list[dict] = []
    for si, head in enumerate(heads):
        group = sorted(by_state[head["cue"]], key=lambda m: m["step"])
        group = [g for g in group if g["step"] == 0 or g["i"] not in drop]
        begin = state_starts[si]
        end = state_starts[si + 1] if si + 1 < len(state_starts) else dur
        span = max(end - begin, 0.5)

        for gi, m in enumerate(group):
            if gi == 0:
                t = begin
            else:
                ideal = begin + span * gi / len(group)
                # Snap the reveal onto a real word start; an element that
                # appears mid-word looks like a glitch.
                cands = [w for w, _ in words if w > out[-1]["t"] + 0.4]
                t = min(cands, key=lambda w: abs(w - ideal)) if cands else ideal
            out.append({**m, "t": min(max(t, 0.0), dur)})
    return out


def _fit(items: list[dict], total_frames: int) -> list[int] | None:
    """Fit still boundaries to cues while enforcing hard minimum durations.

    The old implementation pushed boundaries forward and then pulled them
    backward independently.  Those two passes could cross: a later boundary
    pulled behind an earlier boundary made one shot zero/negative frames.

    This version treats the problem as constrained boundary placement.  Each
    boundary is clamped to the interval that leaves the minimum duration on
    both sides, then adjusted monotonically.  The final boundary is always
    `total_frames`, so the returned frame counts are exact.
    """
    n = len(items)
    if n == 0 or total_frames < 1:
        return None

    minf = [
        MIN_STATE_FRAMES if it["kind"] == "state" else MIN_REVEAL_FRAMES
        for it in items
    ]
    required = sum(minf)
    if required > total_frames:
        return None

    # Boundary i is the start of item i.  The first boundary is fixed at zero.
    # For each interior boundary i:
    #   lower = minimum duration consumed by items before i
    #   upper = total duration minus minimum duration of items i onward
    # The original cue is the preferred location inside that feasible interval.
    raw = [round(it["t"] * cfg.FPS) for it in items]
    starts = [0] * n
    for i in range(1, n):
        lower = sum(minf[:i])
        upper = total_frames - sum(minf[i:])
        starts[i] = min(max(raw[i], lower), upper)

    # Enforce monotonicity without ever violating a minimum duration.
    for i in range(1, n):
        starts[i] = max(starts[i], starts[i - 1] + minf[i - 1])

    # The forward pass can consume slack near the end. Pull only within the
    # mathematically valid interval, from right to left.
    for i in range(n - 1, 0, -1):
        upper = total_frames - sum(minf[i:])
        starts[i] = min(starts[i], upper)
        starts[i] = max(starts[i], starts[i - 1] + minf[i - 1])

    if starts[0] != 0:
        return None
    if any(starts[i] < starts[i - 1] + minf[i - 1]
           for i in range(1, n)):
        return None

    frames = [
        starts[i + 1] - starts[i]
        for i in range(n - 1)
    ]
    frames.append(total_frames - starts[-1])

    if any(f < minf[i] for i, f in enumerate(frames)):
        return None
    if sum(frames) != total_frames:
        return None
    return frames


def _threejs_passthrough(proj: Path, sec, dur: float) -> list[dict] | None:
    """One timeline row for a pre-rendered Three.js/Hybrid section clip.

    Returns None when this stem is an ordinary stills section. A stem
    qualifies only when the router wrote its deterministic
    ``scene_<stem>.threejs.json`` record AND a real ``sections/<stem>.mp4``
    exists -- and the record is newer than any stale stills manifest, so a
    re-routed section never plays its old diagrams. Motion/dissolve do not
    apply: the clip already carries its own camera movement (hard cut).
    """
    record = proj / "build" / "scenes" / f"scene_{sec.stem}.threejs.json"
    clip = proj / "sections" / f"{sec.stem}.mp4"
    if not record.exists() or not clip.exists():
        return None
    try:
        if clip.stat().st_size <= 2048:
            return None
    except OSError:
        return None
    manifest_path = proj / "build" / "scenes" / sec.stem / "manifest.json"
    try:
        if manifest_path.exists() and manifest_path.stat().st_mtime > record.stat().st_mtime:
            return None
    except OSError:
        return None
    total_frames = max(1, round(dur * cfg.FPS))
    return [{
        "section": sec.stem, "i": 0, "name": "clip", "kind": "clip",
        "step": 0, "png": "", "prev_png": "",
        "frames": total_frames, "seconds": round(total_frames / cfg.FPS, 3),
        "cue": {"sentence": 0, "t": 0.0},
        "clip": f"build/clips/{sec.stem}_000.mp4",
        "src": f"sections/{sec.stem}.mp4",
    }]


def _kenburns_passthrough(proj: Path, sec, dur: float) -> list[dict] | None:
    """One timeline row for a Ken Burns / stock-footage section clip.

    Returns None when this stem is an ordinary stills section. A stem
    qualifies only when it opts in (ANIM brief trigger, ``stock:``/``photo:``
    key, or a ``prompt2render kb`` pin) AND a usable source exists: an
    explicit stock-video key (``stock: <video:...>`` in the brief, played
    verbatim) or a cached photo (animated with slow zoom/pan). Motion clips
    hard-cut like Three.js ones: the footage already moves, so no dissolve
    is baked in. Any failure degrades to None -- the stills path below
    renders the section exactly as before this renderer existed.
    """
    try:
        from .renderers import kenburns as _kb
    except Exception:
        return None
    brief = str(getattr(sec, "anim", "") or "")
    title = str(getattr(sec, "title", "") or "")
    record = _kb.read_record(proj, sec.stem)
    pinned_motion = str((record or {}).get("motion", "") or "auto")

    # Explicit stock footage: `stock: <video:...>` (space optional)
    # plays the fetched file.
    import re as _re
    _m = _re.search(r"stock:\s*(\S+)", brief, flags=_re.IGNORECASE)
    stock_key = (_m.group(1).strip().rstrip(",;") or None) if _m else None
    src: Path | None = None
    if stock_key:
        try:
            from . import freefetch as _ff
            entry = _ff.load_manifest(proj)["assets"].get(stock_key, {})
        except Exception:
            entry = {}
        if entry.get("kind") == "video":
            candidate = Path(str(entry.get("file", "")))
            if candidate.is_file():
                try:
                    src = _kb.conform_clip(proj, sec.stem, candidate, dur)
                except Exception:
                    return None  # conform failed: stills, not silence
                cfg.say(f"section {sec.stem}: stock footage {stock_key} "
                        f"over {dur:.1f}s")
        if src is None:
            return None  # pinned footage missing: stills, not silence
    else:
        if record is None and not _kb.wants_kenburns(brief, title):
            return None
        photo_key = _kb.best_photo_for(
            proj, sec.stem, title=title, brief=brief)
        if photo_key is None:
            return None
        photo = _kb.manifest_photo(proj, photo_key)
        if photo is None:
            return None
        try:
            src = _kb.ensure_clip(proj, sec.stem, photo, dur,
                                  motion=pinned_motion)
        except Exception:
            return None
        cfg.say(f"section {sec.stem}: ken burns {photo_key} "
                f"over {dur:.1f}s")

    total_frames = max(1, round(dur * cfg.FPS))
    assert src is not None
    try:
        rel = src.relative_to(proj)
    except ValueError:
        rel = src
    return [{
        "section": sec.stem, "i": 0, "name": "clip", "kind": "clip",
        "step": 0, "png": "", "prev_png": "",
        "frames": total_frames, "seconds": round(total_frames / cfg.FPS, 3),
        "cue": {"sentence": 0, "t": 0.0},
        "clip": f"build/clips/{sec.stem}_000.mp4",
        "src": str(rel).replace("\\", "/"),
    }]


def _plan_section(proj: Path, sec, dur: float, motion: str,
                  lead: float) -> tuple[list[dict], list[str]]:
    passthrough = _threejs_passthrough(proj, sec, dur)
    if passthrough is not None:
        cfg.say(f"section {sec.stem}: 1 pre-rendered clip over {dur:.1f}s")
        return passthrough, []
    kb = _kenburns_passthrough(proj, sec, dur)
    if kb is not None:
        cfg.say(f"section {sec.stem}: 1 motion clip over {dur:.1f}s")
        return kb, []
    # The per-frame stills plan is retired with the SceneKit renderer: a
    # section used to be N static PNGs held against narration and encoded as
    # one clip each. Manim now renders one complete clip per section, so
    # `renderer_manim_finish` concatenates those directly and never consults a
    # per-still timeline. `prompt2render encode`/`plan` are the only callers of
    # this branch and both are retired CLI commands.
    raise RuntimeError(
        f"section {sec.stem}: the per-still timeline plan is retired with the "
        "SceneKit renderer; Manim renders one clip per section"
    )
    man = stills.manifest(proj, sec.stem)
    data = align.load(proj, sec.stem)
    sents = data["sentences"]
    total_frames = round(dur * cfg.FPS)

    if motion != "dissolve+reveal":
        man = [m for m in man if m["step"] == 0]

    state_starts = [max(0.0, t - lead) for t in _state_starts(man, sents, dur)]
    for i in range(1, len(state_starts)):       # keep them ordered before fitting
        state_starts[i] = max(state_starts[i], state_starts[i - 1])

    drop: set[int] = set()
    while True:
        items = _expand(man, state_starts, sents, dur, drop)
        frames = _fit(items, total_frames)
        if frames is not None:
            break
        reveals = [it["i"] for it in items if it["kind"] == "reveal"]
        if reveals:
            # Reveals are the compressible thing. Drop the last one and retry.
            drop.add(reveals[-1])
            continue
        # The requirement that actually failed: states need MIN_STATE_FRAMES
        # and reveals need MIN_REVEAL_FRAMES. Summing the *state* minimum over
        # every item (as this message did) ignored reveals and counted them at
        # the wrong size, overstating the constraint in the one message a
        # producer reads to decide "regenerate with fewer states".
        need_frames = sum(
            MIN_REVEAL_FRAMES if it["kind"] == "reveal" else MIN_STATE_FRAMES
            for it in items
        )
        n_states = sum(1 for it in items if it["kind"] == "state")
        n_reveals = len(items) - n_states
        sys.exit(
            f"[prompt2render] section {sec.stem}: {n_states} states"
            + (f" + {n_reveals} reveal step(s)" if n_reveals else "")
            + f" need at least {need_frames / cfg.FPS:.1f}s but the "
            f"narration is only {dur:.1f}s — the scene has too many states "
            f"for what is said. Regenerate it with fewer.")

    if drop:
        cfg.say(f"  dropped {len(drop)} reveal step(s) to fit the narration")

    out, notes = [], []
    for idx, (it, f) in enumerate(zip(items, frames)):
        secs = f / cfg.FPS
        if secs > LONG_STILL_S:
            notes.append(f"state {it['name']} holds {secs:.1f}s — add reveal steps")
        if secs < SHORT_STILL_S:
            notes.append(f"state {it['name']} flashes by in {secs:.1f}s")
        out.append({
            "section": sec.stem, "i": it["i"], "name": it["name"],
            "kind": it["kind"], "step": it["step"],
            # Relative to the project dir: the old plan.json still holds
            # absolute paths from a different host, which made it useless
            # anywhere but where it was written.
            "png": f"build/scenes/{sec.stem}/{it['png']}",
            "prev_png": (f"build/scenes/{sec.stem}/{items[idx-1]['png']}"
                         if idx > 0 else ""),
            "frames": f, "seconds": round(secs, 3),
            "cue": {"sentence": it["cue"], "t": round(it["t"], 3)},
            "clip": f"build/clips/{sec.stem}_{it['i']:03d}.mp4",
        })
    return out, notes


def build(proj: Path, script: Script, motion: str | None = None,
          lead_ms: int | None = None) -> Path:
    import os
    motion = motion or os.environ.get("P2R_MOTION", "dissolve+reveal")
    lead = (lead_ms if lead_ms is not None
            else cfg.env_int("P2R_VISUAL_LEAD_MS", cfg.VISUAL_LEAD_MS)) / 1000

    amap = voice.audio_map(proj)
    plan, notes, shots = [], [], []
    for sec in script.sections:
        dur = amap["sections"][sec.stem]["dur"]
        rows, n = _plan_section(proj, sec, dur, motion, lead)
        # The first still of a section dissolves from the last still of the
        # previous one, so a chapter change is a transition rather than a cut.
        # Pre-rendered clip rows keep kind="clip" (hard cut by design: the
        # clip already carries its own camera movement, and encode routes
        # on kind -- clobbering it sends png="" down the stills path and
        # crashes with "still is not a regular file").
        if plan and rows:
            rows[0]["prev_png"] = plan[-1]["png"]
            if rows[0].get("kind") != "clip":
                rows[0]["kind"] = "section"
        plan.extend(rows)
        notes.extend(n)
        shots.extend(r["seconds"] for r in rows)
        cfg.say(f"section {sec.stem}: {len(rows)} stills over {dur:.1f}s "
                f"({sum(r['frames'] for r in rows)} frames)")

    shots.sort()
    mean = sum(shots) / len(shots) if shots else 0
    if shots:
        p95_index = min(len(shots) - 1, max(0, int(len(shots) * 0.95) - 1))
        p95 = shots[p95_index]
    else:
        p95 = 0
    dst = proj / "build" / "plan.json"
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps({
        "fps": cfg.FPS, "motion": motion, "lead_ms": round(lead * 1000),
        "pacing": {"mean_shot_s": round(mean, 2), "p95_shot_s": round(p95, 2),
                   "notes": notes},
        "clips": plan,
    }, indent=2), encoding="utf-8")

    total = sum(r["frames"] for r in plan)
    cfg.say(f"plan: {len(plan)} clips, {total} frames, {total/cfg.FPS/60:.2f} min"
            f"  (mean shot {mean:.1f}s)")
    for n in notes[:6]:
        cfg.warn(n)
    return dst


def load(proj: Path) -> dict:
    p = proj / "build" / "plan.json"
    if not p.exists():
        sys.exit("[prompt2render] no build/plan.json — run `prompt2render plan`")
    return json.loads(p.read_text(encoding="utf-8"))