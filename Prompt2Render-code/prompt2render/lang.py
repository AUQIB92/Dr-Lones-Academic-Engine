"""Narration language registry.

One code (``en``/``hi``/``ur``) drives every language-sensitive stage of a
build: the script drafter (which language the narration is written in), kokoro
TTS (the espeak-ng language used for phonemisation) and whisper alignment (the
transcription language and, for non-English, a multilingual model).

English is the default and every lookup here is a no-op for ``en`` -- existing
English projects keep the exact behaviour and cache keys they had before this
module existed.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass

DEFAULT = "en"


@dataclass(frozen=True)
class Lang:
    code: str
    label: str          # English exonym, for logs
    native: str         # endonym in its own script
    script_name: str    # writing system, for the drafting prompt
    espeak: str         # espeak-ng voice/language code for kokoro
    whisper: str        # whisper.cpp ``language=`` value
    asr_model: str      # multilingual GGML name for non-English alignment


LANGS: dict[str, Lang] = {
    "en": Lang("en", "English", "English", "Latin", "en-us", "en", "base.en"),
    "hi": Lang("hi", "Hindi", "हिन्दी", "Devanagari", "hi", "hi", "base"),
    # Hinglish: spoken Hindi with English technical terms kept in Latin script
    # the way Indian teachers actually talk (CPU, software, smartphone...).
    # Phonemised/aligned as Hindi; only the drafter's script_name differs so the
    # narration deliberately mixes Devanagari grammar with Latin English nouns.
    "hi-en": Lang("hi-en", "Hinglish", "हिन्दी + English",
                  "Devanagari with English terms kept in Latin script",
                  "hi", "hi", "base"),
    "ur": Lang("ur", "Urdu", "اُردُو", "Nastaliq", "ur", "ur", "base"),
}


def normalize(code: str | None) -> str:
    """Fold a user-supplied code to a supported one.

    ``en``, ``en-us`` and ``en-gb`` all mean English (kokoro wants ``en-us``,
    handled by :attr:`Lang.espeak`). Anything unknown is a hard error rather
    than a silent English fallback, so a typo cannot ship the wrong language.
    """
    c = (code or DEFAULT).strip().lower().replace("_", "-")
    if not c:
        return DEFAULT
    if c.startswith("en"):
        return "en"
    if c in LANGS:
        return c
    sys.exit(f"[prompt2render] unsupported language {code!r} — choose from: "
             + ", ".join(sorted(LANGS)))


def get(code: str | None) -> Lang:
    return LANGS[normalize(code)]


def is_default(code: str | None) -> bool:
    return normalize(code) == DEFAULT


def choices() -> list[str]:
    return sorted(LANGS)
