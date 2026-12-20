"""Deterministic narration linter.

The repository's own state-of-the-art review measured that **7.4 % of
narration sentences run past 25 words** and noted the deeper problem: the
style rules for written narration exist only as prose in a prompt, so
nothing in the build ever checks whether the script obeys them. A model
that writes an 80-word sentence produces a sentence no narrator can land
in one breath, and every downstream stage faithfully renders it.

This module is the missing check. It is pure code, needs no model, costs
nothing, and is the cheapest quality gate available to this pipeline: the
script is the one artifact every other stage depends on, and it is
currently the least verified.

The rules are deliberately conservative and explainable. Each one names a
concrete, fixable defect and points at the sentence that has it, because a
linter whose output cannot be acted on is noise.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

#: Above this, a sentence is hard to deliver in one breath.
LONG_SENTENCE_WORDS = 25

#: Above this, it is effectively undeliverable as a single spoken unit and
#: should be split regardless of style.
VERY_LONG_SENTENCE_WORDS = 35

#: Openers that add runtime without adding information. Matched
#: case-insensitively at the start of a sentence.
FILLER_OPENERS = (
    "in this video",
    "in this lesson",
    "as we can see",
    "as you can see",
    "it is important to note that",
    "it should be noted that",
    "needless to say",
    "at the end of the day",
    "when it comes to",
)

#: A parenthetical aside longer than this cannot survive being read aloud.
MAX_ASIDE_WORDS = 8

_WHITESPACE = re.compile(r"\s+")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")
_PARENTHETICAL = re.compile(r"\(([^)]*)\)")
#: Unicode-aware: ``\w`` covers Devanagari and Arabic script as well as
#: Latin, so a Hindi or Urdu sentence is counted rather than silently
#: measuring as zero words (this pipeline narrates in en/hi/hi-en/ur).
_WORD = re.compile(r"[^\W_]+(?:['’\-][^\W_]+)*", re.UNICODE)


@dataclass
class LintIssue:
    """One narration defect, tied to the scene it lives in."""

    stem: str
    rule: str
    severity: str          # "WARNING" | "BLOCKING"
    message: str
    sentence: str = ""

    def to_dict(self) -> dict:
        return {
            "stem": self.stem,
            "rule": self.rule,
            "severity": self.severity,
            "message": self.message,
            "sentence": self.sentence,
        }


@dataclass
class NarrationReport:
    """Everything the linter found, plus the numbers behind it."""

    issues: list[LintIssue] = field(default_factory=list)
    sentences: int = 0
    words: int = 0
    longest: int = 0

    @property
    def blocking(self) -> list[LintIssue]:
        return [i for i in self.issues if i.severity == "BLOCKING"]

    @property
    def warnings(self) -> list[LintIssue]:
        return [i for i in self.issues if i.severity == "WARNING"]

    @property
    def mean_words(self) -> float:
        return (self.words / self.sentences) if self.sentences else 0.0

    def to_dict(self) -> dict:
        return {
            "sentences": self.sentences,
            "words": self.words,
            "longest_sentence_words": self.longest,
            "mean_sentence_words": round(self.mean_words, 2),
            "issues": [issue.to_dict() for issue in self.issues],
        }

    def describe(self) -> str:
        return (
            f"{self.sentences} sentences, {self.words} words, "
            f"mean {self.mean_words:.1f}, longest {self.longest}; "
            f"{len(self.blocking)} blocking / {len(self.warnings)} warning"
        )


def split_sentences(text: str) -> list[str]:
    """Split narration into spoken sentences.

    Devanagari danda (``।``) and ``?``/``!`` terminate a sentence alongside
    the Latin period; this repository narrates in hi/hi-en/ur as well as
    English (see ``prompt2render.textseg``), so a period-only splitter would
    silently treat a whole Hindi paragraph as one sentence.
    """
    normalised = _WHITESPACE.sub(" ", str(text or "")).strip()
    if not normalised:
        return []
    normalised = normalised.replace("।", ". ")
    return [s.strip() for s in _SENTENCE_SPLIT.split(normalised) if s.strip()]


def count_words(text: str) -> int:
    return len(_WORD.findall(str(text or "")))


def lint_text(text: str, stem: str = "") -> list[LintIssue]:
    """Lint one block of narration."""
    issues: list[LintIssue] = []
    sentences = split_sentences(text)

    previous_opener = ""
    repeat_run = 0

    for sentence in sentences:
        words = count_words(sentence)
        lowered = sentence.lower()

        if words > VERY_LONG_SENTENCE_WORDS:
            issues.append(LintIssue(
                stem=stem,
                rule="VERY_LONG_SENTENCE",
                severity="BLOCKING",
                message=(
                    f"{words}-word sentence (limit "
                    f"{VERY_LONG_SENTENCE_WORDS}) cannot be delivered as one "
                    "spoken unit — split it"
                ),
                sentence=sentence,
            ))
        elif words > LONG_SENTENCE_WORDS:
            issues.append(LintIssue(
                stem=stem,
                rule="LONG_SENTENCE",
                severity="WARNING",
                message=(
                    f"{words}-word sentence exceeds the "
                    f"{LONG_SENTENCE_WORDS}-word narration guideline"
                ),
                sentence=sentence,
            ))

        for opener in FILLER_OPENERS:
            if lowered.startswith(opener):
                issues.append(LintIssue(
                    stem=stem,
                    rule="FILLER_OPENER",
                    severity="WARNING",
                    message=f"sentence opens with filler: {opener!r}",
                    sentence=sentence,
                ))
                break

        for aside in _PARENTHETICAL.findall(sentence):
            aside_words = count_words(aside)
            if aside_words > MAX_ASIDE_WORDS:
                issues.append(LintIssue(
                    stem=stem,
                    rule="UNSPEAKABLE_ASIDE",
                    severity="WARNING",
                    message=(
                        f"{aside_words}-word parenthetical aside is not "
                        "spoken language — fold it into the sentence"
                    ),
                    sentence=sentence,
                ))

        if not sentence.rstrip().endswith((".", "?", "!", ":", ";")):
            issues.append(LintIssue(
                stem=stem,
                rule="MISSING_TERMINAL_PUNCTUATION",
                severity="WARNING",
                message="sentence does not end with terminal punctuation",
                sentence=sentence,
            ))

        opener = ""
        match = _WORD.match(lowered)
        if match:
            opener = match.group(0)

        if opener and opener == previous_opener:
            repeat_run += 1
            if repeat_run == 2:
                issues.append(LintIssue(
                    stem=stem,
                    rule="REPEATED_OPENER",
                    severity="WARNING",
                    message=(
                        f"three consecutive sentences start with "
                        f"{opener!r} — vary the delivery"
                    ),
                    sentence=sentence,
                ))
        else:
            repeat_run = 0

        previous_opener = opener

    return issues


def lint_script(script) -> NarrationReport:
    """Lint every section of a parsed ``Script``.

    ``script`` is duck-typed (anything with ``.sections``, each having
    ``.stem`` and ``.narration``) so the agent can lint a script it has
    already loaded without this module importing the project layer.
    """
    report = NarrationReport()

    for section in getattr(script, "sections", []) or []:
        stem = str(getattr(section, "stem", "") or "")
        text = str(getattr(section, "narration", "") or "")
        report.issues.extend(lint_text(text, stem))

        sentences = split_sentences(text)
        report.sentences += len(sentences)
        report.words += count_words(text)
        for sentence in sentences:
            report.longest = max(report.longest, count_words(sentence))

    return report


__all__ = [
    "FILLER_OPENERS",
    "LONG_SENTENCE_WORDS",
    "MAX_ASIDE_WORDS",
    "VERY_LONG_SENTENCE_WORDS",
    "LintIssue",
    "NarrationReport",
    "count_words",
    "lint_script",
    "lint_text",
    "split_sentences",
]
