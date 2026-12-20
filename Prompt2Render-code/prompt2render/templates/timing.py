"""Deterministic timing: beats start at their narration cue, not at a guess.

Each beat names a cue (a phrase of the narration, or a sentence index). The
cue resolves to the first word's timestamp in the word-level alignment
(build/align/<stem>.json). Durations are solved, not prompted:

  1. a beat plays for pref_s, clipped to the gap before the next cue;
  2. if the gap is shorter than min_s the beat compresses to min_s and the
     next beat starts late -- that lateness is drift;
  3. any beat whose drift exceeds TOLERANCE fails the timing gate (the fix is
     an audio pause or a different cue, never silent frozen padding).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

TOLERANCE = 0.150   # seconds; per-beat start drift allowed by the gate
GAP = 0.08          # breathing room before the next beat
_NUM = {"0": "zero", "1": "one", "2": "two", "3": "three", "4": "four", "5": "five",
        "6": "six", "7": "seven", "8": "eight", "9": "nine"}


def _norm(w: str) -> str:
    w = re.sub(r"[^a-z0-9]", "", w.lower())
    return _NUM.get(w, w)


class CueError(ValueError):
    def __init__(self, errors: list[dict]):
        self.errors = errors
        super().__init__("; ".join(f"{e['path']}: {e['rule']} ({e['value']})" for e in errors))


@dataclass
class Slot:
    beat: int
    cue_t: float      # where the narration says it should start
    start: float      # where it actually starts
    dur: float

    @property
    def drift(self) -> float:
        return self.start - self.cue_t


def words(sentences: list[dict]) -> list[tuple[str, float, int]]:
    out = []
    for s in sentences:
        ws = s.get("words") or [{"w": t, "s": s.get("start", 0.0)} for t in str(s.get("text", "")).split()]
        out += [(_norm(w["w"]), float(w["s"]), int(s.get("i", 0))) for w in ws if _norm(w["w"])]
    return out


def resolve_cues(beats, sentences: list[dict]) -> list[float]:
    """Cue -> start time. Phrases match in narration order (a later beat
    searches after the previous beat's cue), so repeated words resolve to the
    right occurrence. Raises CueError listing every unresolved cue."""
    ws = words(sentences)
    toks = [w for w, _, _ in ws]
    times, errs, pos = [], [], 0
    for n, b in enumerate(beats):
        cue = b.cue
        if isinstance(cue, int):
            if 0 <= cue < len(sentences):
                t = float(sentences[cue]["start"])
                times.append(t)
                pos = next((k for k, (_, s, _) in enumerate(ws) if s >= t), pos)
                continue
            errs.append({"path": f"beats.{n}.cue", "rule": "sentence_out_of_range", "value": str(cue)})
            times.append(0.0)
            continue
        phrase = [_norm(w) for w in str(cue).split() if _norm(w)]
        hit = _find(toks, phrase, pos)
        if hit is None:
            hit = _find(toks, phrase, 0)   # tolerate an out-of-order cue; drift gate will judge it
        if hit is None:
            errs.append({"path": f"beats.{n}.cue", "rule": "cue_not_in_narration", "value": str(cue)})
            times.append(0.0)
            continue
        times.append(ws[hit][1])
        pos = hit + 1
    if errs:
        raise CueError(errs)
    return times


def _find(toks, phrase, start):
    if not phrase:
        return None
    for k in range(start, len(toks) - len(phrase) + 1):
        if toks[k:k + len(phrase)] == phrase:
            return k
    return None


def solve(beats, cue_times: list[float], duration: float) -> list[Slot]:
    order = sorted(range(len(beats)), key=lambda k: cue_times[k])
    slots: list[Slot] = []
    free = 0.0   # earliest time the next beat may start
    for j, k in enumerate(order):
        b = beats[k]
        cue = cue_times[k]
        start = max(cue, free)
        nxt = cue_times[order[j + 1]] if j + 1 < len(order) else duration
        room = nxt - start - GAP
        dur = max(b.min_s, min(b.pref_s, room))
        slots.append(Slot(beat=k, cue_t=cue, start=round(start, 3), dur=round(dur, 3)))
        free = start + dur
    return slots


def gate(slots: list[Slot], duration: float) -> list[dict]:
    """Typed timing violations; empty means the section passes."""
    errs = []
    for s in slots:
        if s.drift > TOLERANCE:
            errs.append({"path": f"beats.{s.beat}", "rule": "start_drift",
                         "value": f"{s.drift:.2f}s late (cue {s.cue_t:.2f}s)"})
    if slots and slots[-1].start + slots[-1].dur > duration + TOLERANCE:
        errs.append({"path": f"beats.{slots[-1].beat}", "rule": "overruns_audio",
                     "value": f"ends {slots[-1].start + slots[-1].dur:.2f}s > {duration:.2f}s"})
    return errs
