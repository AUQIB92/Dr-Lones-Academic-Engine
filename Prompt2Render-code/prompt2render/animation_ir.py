"""Temporal animation IR: shots, events, and narration anchors.

Upgrades the animation representation from a flat list of motion strings
into a timed structure where every visual event carries its wall-clock
span, its target, its operation, and the narration sentence it illustrates::

    Shot(start=0, end=7, purpose="introduce beam",
         events=[reveal("beam"), apply_force("load"), deform("beam")])

One timeline is shared by narration and visuals: each event's
``narration_anchor`` is the index of the sentence it illustrates, so a
verifier can point at uncovered narration ("38 seconds have no
corresponding semantic visual event") and the repair loop can add beats.

Deterministic and dependency-free: shot division balances sentence spans
into 4-8 beats for long sections without an LLM call.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

#: Allowed animation operations (spec section 9). Decorative motion outside
#: this vocabulary is a verification finding, not an event.
OPERATIONS: tuple[str, ...] = (
    "reveal", "draw", "fade_in", "fade_out", "move", "translate", "rotate",
    "scale", "morph", "transform", "deform", "highlight", "pulse",
    "follow_path", "draw_path", "particle_flow", "spawn", "dissolve",
    "state_change", "camera_push", "camera_pull", "camera_orbit",
    "camera_dolly", "camera_arc", "focus", "look_at", "morph_geometry",
    "reveal_equation", "transform_equation", "emphasize",
)

#: Camera-only operations (subset of OPERATIONS).
CAMERA_OPERATIONS: frozenset[str] = frozenset({
    "camera_push", "camera_pull", "camera_orbit", "camera_dolly",
    "camera_arc", "focus", "look_at",
})

#: Target shot length in seconds; a 45-60s scene yields 4-8 beats.
TARGET_SHOT_S = 8.0
MAX_SHOTS = 8


@dataclass
class AnimationEvent:
    """One semantic visual event on the shared timeline."""

    start: float
    duration: float
    target: str
    operation: str
    purpose: str = ""
    narration_anchor: int = 0

    @property
    def end(self) -> float:
        return self.start + self.duration

    def to_dict(self) -> dict[str, Any]:
        return {
            "start": round(self.start, 3),
            "duration": round(self.duration, 3),
            "target": self.target,
            "operation": self.operation,
            "purpose": self.purpose,
            "narration_anchor": self.narration_anchor,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AnimationEvent":
        return cls(
            start=float(data.get("start", 0.0)),
            duration=float(data.get("duration", 0.0)),
            target=str(data.get("target", "")),
            operation=str(data.get("operation", "emphasize")),
            purpose=str(data.get("purpose", "")),
            narration_anchor=int(data.get("narration_anchor", 0)),
        )


@dataclass
class Shot:
    """One visual beat: a contiguous span with a purpose and its events."""

    index: int
    start: float
    end: float
    purpose: str = ""
    events: list[AnimationEvent] = field(default_factory=list)

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "start": round(self.start, 3),
            "end": round(self.end, 3),
            "purpose": self.purpose,
            "events": [e.to_dict() for e in self.events],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Shot":
        return cls(
            index=int(data.get("index", 0)),
            start=float(data.get("start", 0.0)),
            end=float(data.get("end", 0.0)),
            purpose=str(data.get("purpose", "")),
            events=[AnimationEvent.from_dict(e)
                    for e in data.get("events", [])],
        )


# ---------------------------------------------------------------------------
# Operation inference (deterministic cue-verb scan)
# ---------------------------------------------------------------------------

_VERB_OPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("reveal_equation", ("equation", "formula", "derive", "derivation",
                         "prove", "theorem", "calculate")),
    ("transform_equation", ("simplif", "substitut", "transform", "becomes",
                            "reduces to")),
    ("deform", ("deform", "bend", "compress", "stretch", "strain", "stress",
                "warp", "morph")),
    ("rotate", ("rotat", "spin", "orbit", "revolv")),
    ("particle_flow", ("flow", "stream", "photon", "particle", "pulse",
                       "propagat", "trajector")),
    ("draw_path", ("path", "trajectory", "curve", "trace")),
    ("move", ("move", "travel", "approach", "enter", "follow", "shift")),
    ("highlight", ("highlight", "emphas", "note", "notice", "observe",
                   "watch", "key point")),
    ("state_change", ("switch", "toggle", "accept", "reject", "collapse",
                      "measure", "transition")),
    ("fade_in", ("appear", "emerge", "reveal", "show", "introduce",
                 "present")),
    ("fade_out", ("disappear", "remove", "clear", "fade")),
    ("pulse", ("pulse", "flash", "blink", "throb")),
    ("scale", ("grow", "shrink", "zoom", "expand", "enlarge")),
)


def infer_operation(sentence_text: str) -> str:
    """Map narration cue verbs to the closest animation operation."""
    text = str(sentence_text or "").lower()
    for operation, verbs in _VERB_OPS:
        if any(verb in text for verb in verbs):
            return operation
    return "emphasize"


def _event_target(sentence_text: str, index: int) -> str:
    """A short human-readable event target derived from the sentence."""
    words = str(sentence_text or "").split()
    capsule = " ".join(words[:6]).strip(" ,;:.") or f"s{index}"
    return f"s{index}: {capsule}"


# ---------------------------------------------------------------------------
# Shot division
# ---------------------------------------------------------------------------

def _spans(sentences: list[dict[str, Any]]) -> list[tuple[float, float, str]]:
    """(start, end, text) per sentence, tolerating both align formats."""
    out: list[tuple[float, float, str]] = []
    for i, s in enumerate(sentences):
        if not isinstance(s, dict):
            continue
        try:
            start = float(s.get("start", 0.0))
        except (TypeError, ValueError):
            continue
        end_raw = s.get("end")
        if end_raw is None:
            try:
                end_raw = start + float(s.get("dur", 0.0))
            except (TypeError, ValueError):
                end_raw = start
        try:
            end = max(start, float(end_raw))
        except (TypeError, ValueError):
            end = start
        out.append((start, end, str(s.get("text", ""))))
    return out


def shots_from_sentences(sentences: list[dict[str, Any]],
                         max_shots: int = MAX_SHOTS) -> list[Shot]:
    """Divide narration into timed shots with anchored animation events.

    Every sentence yields exactly one event anchored to its own index, so
    narration coverage is complete by construction; shots group contiguous
    sentences into ~TARGET_SHOT_S beats (at most `max_shots`).
    """
    spans = _spans(sentences)
    if not spans:
        return []
    total = spans[-1][1]
    n_shots = min(max_shots, max(1, round(total / TARGET_SHOT_S) or 1))
    n_shots = min(n_shots, len(spans))

    # Greedy time-balanced partition over contiguous sentences.
    groups: list[list[int]] = [[] for _ in range(n_shots)]
    boundaries = [total * (k + 1) / n_shots for k in range(n_shots)]
    for i, (start, _end, _text) in enumerate(spans):
        slot = next((k for k, edge in enumerate(boundaries)
                     if start < edge or k == n_shots - 1), n_shots - 1)
        groups[slot].append(i)
    # Guarantee contiguity/non-emptiness: pull stray indices back in order.
    ordered = sorted({i for g in groups for i in g})
    groups = [[] for _ in range(n_shots)]
    per, extra = divmod(len(ordered), n_shots)
    cursor = 0
    for k in range(n_shots):
        take = per + (1 if k < extra else 0)
        groups[k] = ordered[cursor:cursor + take]
        cursor += take

    shots: list[Shot] = []
    for k, members in enumerate(groups):
        if not members:
            continue
        start = spans[members[0]][0]
        end = spans[members[-1]][1]
        events = [
            AnimationEvent(
                start=spans[i][0],
                duration=max(0.01, spans[i][1] - spans[i][0]),
                target=_event_target(spans[i][2], i),
                operation=infer_operation(spans[i][2]),
                purpose=f"illustrate sentence {i}",
                narration_anchor=i,
            )
            for i in members
        ]
        shots.append(Shot(index=k, start=start, end=end,
                          purpose=f"beat {k + 1}: " +
                          _event_target(spans[members[0]][2],
                                        members[0])[len(f"s{members[0]}: "):],
                          events=events))
    return shots


# ---------------------------------------------------------------------------
# Coverage
# ---------------------------------------------------------------------------

def coverage(shots: list[Shot], duration: float) -> float:
    """Fraction of [0, duration] covered by at least one event."""
    if duration <= 0:
        return 0.0
    intervals = sorted((e.start, e.end) for s in shots for e in s.events
                       if e.end > e.start)
    covered, cursor = 0.0, 0.0
    for start, end in intervals:
        if end <= cursor:
            continue
        covered += max(0.0, end - max(cursor, start))
        cursor = max(cursor, end)
    return round(min(1.0, covered / duration), 3)


def uncovered_gaps(shots: list[Shot], duration: float,
                   minimum: float = 1.0) -> list[tuple[float, float]]:
    """Gaps >= `minimum` seconds with no animation event (actionable)."""
    intervals = sorted((e.start, e.end) for s in shots for e in s.events
                       if e.end > e.start)
    gaps: list[tuple[float, float]] = []
    cursor = 0.0
    for start, end in intervals:
        if start - cursor >= minimum:
            gaps.append((round(cursor, 2), round(start, 2)))
        cursor = max(cursor, end)
    if duration - cursor >= minimum:
        gaps.append((round(cursor, 2), round(duration, 2)))
    return gaps


def describe_shots(shots: list[Shot]) -> str:
    """One-line-per-shot human summary for logs and repair feedback."""
    lines = []
    for shot in shots:
        ops = ",".join(e.operation for e in shot.events)
        lines.append(f"shot {shot.index} [{shot.start:.1f}-{shot.end:.1f}s] "
                     f"{shot.purpose} ({len(shot.events)} events: {ops})")
    return "\n".join(lines)


__all__ = [
    "AnimationEvent",
    "CAMERA_OPERATIONS",
    "MAX_SHOTS",
    "OPERATIONS",
    "Shot",
    "TARGET_SHOT_S",
    "coverage",
    "describe_shots",
    "infer_operation",
    "shots_from_sentences",
    "uncovered_gaps",
]
