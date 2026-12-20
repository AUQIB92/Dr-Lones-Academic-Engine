"""Confidence-gated self-critique.

Borrowed from the VideoAgent line of work (state -> action -> observation,
with a *reflection* step): instead of a binary pass/fail, the critic scores
its own confidence 1-3 and, when it is not confident, **names the missing
evidence** rather than guessing. The loop then either fetches that evidence
or repairs the defect -- never "try again and hope".

Why this shape and not a boolean
--------------------------------
A boolean forces the caller to treat "I checked and it is wrong" and "I
could not check" as the same verdict, which is precisely the failure mode
this repository's own docs flag: a verifier that cannot run must become
``VERIFICATION_UNAVAILABLE``, never PASS. Confidence carries that third
state cheaply, and ``missing`` makes it actionable.

Parsing is deliberately forgiving: a model that returns prose, a fenced
block, or a JSON object with a stray trailing comma must not break a run.
Anything unparseable degrades to a low-confidence critique that says so --
which pushes the loop toward gathering evidence in code, not toward acting
on a guess.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

#: What the critic may conclude.
VERDICTS = ("accept", "repair", "investigate")

#: Confidence at or above which the critique is treated as settled.
CONFIDENT = 3

_JSON_BLOCK = re.compile(r"\{.*\}", re.DOTALL)


@dataclass
class Critique:
    """One reflection's conclusion."""

    verdict: str = "investigate"
    confidence: int = 1
    missing: list[str] = field(default_factory=list)
    rationale: str = ""

    def __post_init__(self) -> None:
        self.verdict = (
            self.verdict if self.verdict in VERDICTS else "investigate"
        )
        try:
            self.confidence = int(self.confidence)
        except (TypeError, ValueError):
            self.confidence = 1
        self.confidence = max(1, min(CONFIDENT, self.confidence))
        self.missing = [str(item).strip() for item in (self.missing or []) if str(item).strip()]
        self.rationale = str(self.rationale or "").strip()

    @property
    def settled(self) -> bool:
        """Whether the critic is confident enough to stop."""
        return self.confidence >= CONFIDENT

    @property
    def needs_evidence(self) -> bool:
        """Whether the critic asked for evidence it does not have."""
        return bool(self.missing)

    def to_dict(self) -> dict:
        return {
            "verdict": self.verdict,
            "confidence": self.confidence,
            "missing": list(self.missing),
            "rationale": self.rationale,
        }

    def describe(self) -> str:
        return (
            f"{self.verdict} (confidence {self.confidence}/3)"
            + (f"; missing: {', '.join(self.missing)}" if self.missing else "")
        )


def parse_critique(raw: str | None) -> Critique:
    """Parse a critic's reply. Never raises; never returns ``None``.

    Falls back to a 1/3 ``investigate`` critique that records *why* the
    reply could not be used, so a malformed model response is visible in
    the transcript instead of being silently treated as agreement.
    """
    if not raw or not str(raw).strip():
        return Critique(
            verdict="investigate",
            confidence=1,
            missing=["a critic response"],
            rationale="empty critic response",
        )

    text = str(raw).strip()

    candidate = text
    match = _JSON_BLOCK.search(text)
    if match:
        candidate = match.group(0)

    for attempt in (candidate, candidate.rstrip(",")):
        try:
            data = json.loads(attempt)
        except (ValueError, TypeError):
            continue

        if not isinstance(data, dict):
            continue

        missing = data.get("missing") or data.get("missing_evidence") or []
        if isinstance(missing, str):
            missing = [missing]
        if not isinstance(missing, list):
            missing = []

        return Critique(
            verdict=str(data.get("verdict") or "investigate"),
            confidence=data.get("confidence", 1),
            missing=missing,
            rationale=str(
                data.get("rationale")
                or data.get("reason")
                or data.get("reasoning")
                or ""
            ),
        )

    return Critique(
        verdict="investigate",
        confidence=1,
        missing=["a machine-readable critic response"],
        rationale=f"unparseable critic response: {text[:200]}",
    )


#: Instruction prefix handed to the model for a reflection turn. The schema
#: is stated in the prompt *and* enforced by :func:`parse_critique`.
CRITIQUE_INSTRUCTIONS = """You are auditing one scene of an educational video \
build. Answer with a single JSON object and nothing else:

{"verdict": "accept" | "repair" | "investigate",
 "confidence": 1 | 2 | 3,
 "missing": ["<evidence you would need to be sure>", ...],
 "rationale": "<one or two sentences>"}

Rules:
- confidence 3 means the evidence in front of you settles it.
- confidence 1 or 2 REQUIRES at least one entry in "missing" naming the
  specific evidence that would settle it. Do not guess.
- "accept" with confidence below 3 is treated as "investigate".
"""


def build_critique_prompt(observation: str, question: str = "") -> str:
    """Assemble a reflection prompt from an observation summary."""
    parts = [CRITIQUE_INSTRUCTIONS]
    if question:
        parts.append(f"\nQUESTION\n{question}\n")
    parts.append(f"\nOBSERVATION\n{observation}\n")
    return "\n".join(parts)


__all__ = [
    "CONFIDENT",
    "CRITIQUE_INSTRUCTIONS",
    "VERDICTS",
    "Critique",
    "build_critique_prompt",
    "parse_critique",
]
