"""Single source of truth for abbreviation -> spoken-form expansion.

Two call sites need this and previously kept their own, disagreeing tables:
`mathspeech.speech_text()` (what the synthesizer actually says) and
`textseg.normalise_token()` (the ASR-alignment/caption-drift comparison form).
When the two tables differ on an entry (e.g. one spells out "JSON" and the
other doesn't), the synthesized audio and what alignment/caption-drift QC
expects it to say silently diverge. Both call sites now derive from the table
below so they can't drift apart again.

Three layers are merged here, later wins, and every layer feeds *both* call
sites so synthesis and alignment can never drift:

1. :data:`ABBREVIATIONS` -- the shared English table.
2. :data:`LANGUAGE_ABBREVIATIONS` -- spoken forms that only make sense for a
   narration language other than English (see ``hi``/``hi-en`` below).
3. per-project rules -- ``<project>/pronounce.txt`` plus an optional scalar
   ``pronounce:`` key in script front matter, so a script can fix a word the
   engine gets wrong without a code change (see :func:`use_project`).

The voice cache fingerprints the *spoken* text, so editing a rule rebuilds
exactly the sections whose pronunciation changed -- and nothing else.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

#: (match_form, spoken_form). match_form is matched case-insensitively with a
#: word boundary before it, and after it too unless match_form already ends in
#: punctuation (a trailing period already terminates the match).
ABBREVIATIONS: list[tuple[str, str]] = [
    # Latin / discourse.
    ("i.e.", "that is"),
    ("e.g.", "for example"),
    ("etc.", "etcetera"),
    ("vs.", "versus"),
    ("vs", "versus"),
    ("cf.", "compare"),
    ("et al.", "and others"),
    ("approx.", "approximately"),
    ("fig.", "figure"),
    ("eq.", "equation"),
    ("no.", "number"),
    # Titles.
    ("Dr.", "Doctor"),
    ("Mr.", "Mister"),
    ("Mrs.", "Missus"),
    ("Ms.", "Miss"),
    ("Prof.", "Professor"),
    ("St.", "Saint"),
    ("Jr.", "Junior"),
    ("Sr.", "Senior"),
    # Units.
    ("km", "kilometers"),
    ("kg", "kilograms"),
    ("cm", "centimeters"),
    ("mm", "millimeters"),
    ("kHz", "kilohertz"),
    ("MHz", "megahertz"),
    ("GHz", "gigahertz"),
    ("Hz", "hertz"),
    ("GB", "gigabytes"),
    ("MB", "megabytes"),
    ("KB", "kilobytes"),
    ("TB", "terabytes"),
    # Tech acronyms that should NOT be letter-spelled by the generic fallback
    # below (RAM is pronounced as a word, not "R A M").
    ("RAM", "ram"),
    # ASCII is a word ("ask-ee"), never five separate letters. The generic
    # fallback below would spell it "A S C I I".
    ("ASCII", "ask-ee"),
    # Hyphenated so an explicit entry must run before the hyphenated-acronym
    # split; without it the split leaves "16" for the text normalizer, which
    # expects a bare token and never sees the hyphenated form at all.
    ("UTF-16", "U T F 16"),
    # STEM acronyms spoken as words.
    ("NASA", "nasa"),
    ("JSON", "jason"),
    ("SQL", "sequel"),
    ("GUI", "gooey"),
    ("JPEG", "jay peg"),
    ("BIOS", "by oss"),
    ("FIFO", "fye foh"),
    ("LIFO", "lye foh"),
    ("CAPTCHA", "captcha"),
    ("LASER", "laser"),
    ("RADAR", "radar"),
    ("SONAR", "sonar"),
    # Letter-spelled acronyms common enough to warrant explicit entries
    # (ensures consistent spacing even when adjacent to punctuation/hyphens).
    ("API", "A P I"),
    ("CPU", "C P U"),
    ("GPU", "G P U"),
    ("AI", "A I"),
    ("ML", "M L"),
    ("DL", "D L"),
    ("HTTP", "H T T P"),
    ("HTTPS", "H T T P S"),
    ("HTML", "H T M L"),
    ("CSS", "C S S"),
    ("DNS", "D N S"),
    ("TCP", "T C P"),
    ("IP", "I P"),
    ("UDP", "U D P"),
    ("SSH", "S S H"),
    ("SSL", "S S L"),
    ("TLS", "T L S"),
    ("URL", "U R L"),
    ("URI", "U R I"),
    ("OS", "O S"),
    ("VM", "V M"),
    ("DB", "D B"),
    ("SSD", "S S D"),
    ("HDD", "H D D"),
    ("USB", "U S B"),
    ("IoT", "I o T"),
    ("NLP", "N L P"),
    ("CV", "C V"),
    ("RL", "R L"),
    ("GAN", "G A N"),
    ("CNN", "C N N"),
    ("RNN", "R N N"),
    ("BERT", "B E R T"),
    ("GPT", "G P T"),
    ("LLM", "L L M"),
    ("AGI", "A G I"),
    ("ANN", "A N N"),
    ("FFT", "F F T"),
    ("DFT", "D F T"),
    ("PID", "P I D"),
    ("PCB", "P C B"),
    ("IC", "I C"),
    ("FPGA", "F P G A"),
    ("ASIC", "A S I C"),
    ("SDK", "S D K"),
    ("IDE", "I D E"),
    ("CLI", "C L I"),
    ("VCS", "V C S"),
    ("CI", "C I"),
    ("CD", "C D"),
    ("OOP", "O O P"),
    ("FP", "F P"),
    ("DSA", "D S A"),
    ("ORM", "O R M"),
    ("CSV", "C S V"),
    ("YAML", "Y A M L"),
    ("XML", "X M L"),
    ("DOM", "D O M"),
    ("CRUD", "C R U D"),
    ("REST", "R E S T"),
    # Acronyms the generic initialism fallback used to letter-spell, because
    # they are not in the table and it cannot tell a word from a spelling.
    # Nobody says "R O M"; these are spoken as words, with a letter prefix
    # where the family has one ("ess-ram", "dee-ram"). "RAM" is already above.
    ("ROM", "rom"), ("PROM", "prom"),
    ("EPROM", "ee prom"), ("EEPROM", "ee ee prom"),
    ("SRAM", "ess ram"), ("DRAM", "dee ram"), ("SDRAM", "ess dee ram"),
]

# --------------------------------------------------------------- languages --

#: Spoken forms used only when the narration language is not English. Every
#: entry here replaces (or adds to) the shared table above for that language;
#: `textseg.normalise_token()` picks up exactly the same set, so alignment and
#: caption-drift QC keep agreeing with what the voice was told to say.
_HINGLISH_TERMS: list[tuple[str, str]] = [
    # Memory units. A script that *defines* "KB" must not have the narrator
    # say "kilobytes" -- the abbreviation is the exam term, and the English
    # table's plural also reads ungrammatically after a numeral ("1
    # kilobytes"). Letter spellings are how these units are spoken in Hinglish
    # anyway ("K B", "G B"), and a Devanagari voice renders them cleanly.
    ("KB", "K B"), ("MB", "M B"), ("GB", "G B"), ("TB", "T B"),
    ("PB", "P B"), ("EB", "E B"), ("ZB", "Z B"),
    # IEC binary units. Mixed case, so the generic initialism fallback below
    # never matched them and the voice simply guessed ("KiB" -> "keevee").
    ("KiB", "K i B"), ("MiB", "M i B"), ("GiB", "G i B"),
    ("TiB", "T i B"), ("PiB", "P i B"),
    # "ram" is read as the name Ram by Hindi/Urdu voices; the English table's
    # word form is right for English and wrong here.
    #
    # ...but letter-spelling it is also wrong, and that is what the producer
    # heard: "RAM" came out "R A M".  These are *acronyms pronounced as
    # words*, not initialisms -- nobody says "R A M" or "R O M" in a computer
    # class -- so they get a Devanagari phonetic instead.  Devanagari is the
    # reliable lever for a Devanagari voice: "रैम" is the English word /ræm/,
    # while Latin "ram" is the Hindi name and "R A M" is three letters.
    #
    # The memory *units* above stay letter-spelled on purpose -- "K B", "M B"
    # is how they are said in Hinglish, and the producer has not asked for
    # those to change.
    ("RAM", "रैम"),
    ("ROM", "रॉम"),
    # The same rule applied to the family these two are taught with: each is
    # a word with a letter prefix ("ess-ram", "dee-ram"), which is neither a
    # letter spelling nor the plain word.
    ("PROM", "प्रॉम"), ("EPROM", "ई-प्रॉम"), ("EEPROM", "ई-ई-प्रॉम"),
    ("SRAM", "एस-रैम"), ("DRAM", "डी-रैम"), ("SDRAM", "एस-डी-रैम"),
    # ---------------------------------------------------------- extensions --
    #
    # File extensions, which a Devanagari voice has no rules for at all. Left
    # alone it guesses, and the producer heard exactly what guessing sounds
    # like: ".docx" came out "d o c x". These are the forms a teacher actually
    # says, and Devanagari is the reliable lever -- the same reason RAM and ROM
    # are spelled phonetically above.
    #
    # Two kinds, deliberately:
    #   * spoken as a WORD -- docx ("docs"), zip, rar, gif, bat, wav, txt
    #     ("text"), jpeg ("jay-peg"), exe
    #   * spoken as LETTERS -- pdf, xlsx, pptx, jpg, png, mp4, mp3, html, csv
    # "M P four" for mp4 is the mixed case: the last part is a word.
    #
    # The leading dot is punctuation and is preserved, matching how the rule for
    # HTML already behaved.
    ("docx", "डॉक्स"),
    ("doc", "डॉक"),
    ("docm", "डॉक एम"),
    ("dot", "डॉट"),
    ("dotx", "डॉट एक्स"),
    ("txt", "टेक्स्ट"),
    ("rtf", "आर टी एफ"),
    ("odt", "ओ डी टी"),
    ("pdf", "पी डी एफ"),
    ("ps", "पी एस"),
    ("eps", "ई पी एस"),
    ("xlsx", "एक्स एल एस एक्स"),
    ("xlsm", "एक्स एल एस एम"),
    ("xls", "एक्स एल एस"),
    ("csv", "सी एस वी"),
    ("pptx", "पी पी टी एक्स"),
    ("ppt", "पी पी टी"),
    ("ppsx", "पी पी एस एक्स"),
    ("png", "पी एन जी"),
    ("jpg", "जे पी जी"),
    ("jpeg", "जेपेग"),
    ("bmp", "बी एम पी"),
    ("tiff", "टिफ"),
    ("svg", "एस वी जी"),
    ("gif", "गिफ"),
    ("zip", "ज़िप"),
    ("rar", "रार"),
    ("7z", "सेवन ज़ेड"),
    ("tar", "टार"),
    ("gz", "जी ज़ेड"),
    ("exe", "ई एक्स ई"),
    ("msi", "एम एस आई"),
    ("bat", "बैट"),
    ("cmd", "सी एम डी"),
    ("iso", "आई एस ओ"),
    ("mp3", "एम पी थ्री"),
    ("mp4", "एम पी फ़ोर"),
    ("wav", "वेव"),
    ("avi", "ए ए वी आई"),
    ("mkv", "एम के वी"),
    ("mov", "मूव"),
    ("html", "एच टी एम एल"),
    ("htm", "एच टी एम"),
    ("xml", "एक्स एम एल"),
    ("json", "जेसन"),
    ("css", "सी एस एस"),
    ("js", "जे एस"),
    ("php", "पी एच पी"),
    ("sql", "एस क्यू एल"),
    ("apk", "ए पी के"),
    ("dll", "डी एल एल"),
    ("ini", "आई एन आई"),
    ("log", "लॉग"),
    # ------------------------------------------------- other abbreviation --
    #
    # Same failure mode, met in the same lessons: an abbreviation the shared
    # table does not carry is guessed, and the guess is often a letter-by-letter
    # reading of something that is said as a word (or the reverse).
    ("bit", "बिट"),
    ("byte", "बाइट"),
    ("WiFi", "वाई-फ़ाई"),
    ("BIOS", "बायोस"),
    ("CMOS", "सी मॉस"),
    ("GUI", "जी यू आई"),
    ("API", "ए पी आई"),
    ("SMS", "एस एम एस"),
    ("MMS", "एम एम एस"),
    ("ATM", "ए टी एम"),
    ("OTP", "ओ टी पी"),
    ("UPI", "यू पी आई"),
    ("QR", "क्यू आर"),
    ("GPS", "जी पी एस"),
    ("VPN", "वी पी एन"),
    ("SSD", "एस एस डी"),
    ("HDD", "एच डी डी"),
    ("DVD", "डी वी डी"),
    ("CD", "सी डी"),
    ("USB", "यू एस बी"),
    ("LCD", "एल सी डी"),
    ("LED", "एल ई डी"),
    ("OLED", "ओ एल ई डी"),
    ("SIM", "सिम"),
    ("ISP", "आई एस पी"),
    ("LAN", "लैन"),
    ("WAN", "वैन"),
    ("MAC", "मैक"),
    ("IPv4", "आई पी वी फ़ोर"),
    ("IPv6", "आई पी वी सिक्स"),
    ("FTP", "एफ टी पी"),
    ("SMTP", "एस एम टी पी"),
    ("POP3", "पॉप थ्री"),
    ("IMAP", "आई मैप"),
    ("WWW", "डब्ल्यू डब्ल्यू डब्ल्यू"),
]

#: Language code -> overrides. Any code absent from here uses the English
#: table alone, so existing English projects are byte-for-byte unchanged.
LANGUAGE_ABBREVIATIONS: dict[str, list[tuple[str, str]]] = {
    "hi": _HINGLISH_TERMS,
    "hi-en": _HINGLISH_TERMS,
    "ur": _HINGLISH_TERMS,
}


def lang_code(lang: str | None) -> str:
    """Fold a narration language to a table key. Unknown codes fall back to
    English rather than failing: a new language should narrate fine before
    anyone has written rules for it."""
    code = (lang or "").strip().lower().replace("_", "-")
    if not code or code.startswith("en"):
        return "en"
    return code


# ------------------------------------------------------------ project rules --

#: Per-project overrides, keyed by the lowercased written form. Installed by
#: :func:`use_project` from ``<project>/pronounce.txt`` and the optional
#: scalar ``pronounce:`` front-matter key.
_PROJECT: dict[str, tuple[str, str]] = {}

#: Bumped whenever the project rules change so the cached tables below
#: cannot be read across two different projects in one process.
_STAMP = 0


def parse_rules(text: str) -> dict[str, tuple[str, str]]:
    """Parse ``written = spoken`` rules from a file body or a front-matter
    value. Both ``\\n`` and ``;`` separate rules; ``->`` also works, and
    anything starting with ``#`` is a comment."""
    rules: dict[str, tuple[str, str]] = {}
    for chunk in re.split(r"[\n;]+", text or ""):
        chunk = chunk.strip()
        if not chunk or chunk.startswith("#"):
            continue
        sep = "=" if "=" in chunk else ("->" if "->" in chunk else None)
        if sep is None:
            continue
        written, spoken = (part.strip() for part in chunk.split(sep, 1))
        if written and spoken:
            rules[written.lower()] = (written, spoken)
    return rules


def set_project_rules(rules: dict[str, tuple[str, str]]) -> None:
    """Install (or with ``{}``, clear) this project's pronunciation overrides."""
    global _PROJECT, _STAMP
    _PROJECT = dict(rules)
    _STAMP += 1
    _rules.cache_clear()
    _compiled.cache_clear()


def clear_project_rules() -> None:
    set_project_rules({})


def stamp() -> int:
    """Monotonic counter of project-rule changes, for cache keys."""
    return _STAMP


def use_project(proj, meta: dict | None = None) -> None:
    """Load a project's pronunciation overrides. Safe to call repeatedly --
    projects with no override file and no ``pronounce:`` key keep exactly the
    engine defaults."""
    rules: dict[str, tuple[str, str]] = {}
    path = Path(proj) / "pronounce.txt" if proj else None
    if path is not None:
        try:
            if path.is_file():
                rules.update(parse_rules(path.read_text(encoding="utf-8")))
        except OSError as exc:
            cfg_warn(f"could not read {path}: {exc}")
    value = (meta or {}).get("pronounce")
    if value:
        rules.update(parse_rules(str(value)))
    set_project_rules(rules)


def cfg_warn(message: str) -> None:
    try:
        from . import cfg
        cfg.warn(message)
    except Exception:  # noqa: BLE001 -- a warning must never break a build
        print(f"[prompt2render] {message}")


# ------------------------------------------------------------------ engine ---

#: Longest-match ordering matters: "vs." before "vs", "KiB" before "KB".
@lru_cache(maxsize=None)
def _rules(lang: str, stamp: int) -> tuple[tuple[tuple[str, str], ...],
                                            tuple[tuple[str, str], ...]]:
    """(hyphenated entries, plain entries) for one language, longest first."""
    merged: dict[str, tuple[str, str]] = {}
    for match, spoken in ABBREVIATIONS:
        merged[match.lower()] = (match, spoken)
    for match, spoken in LANGUAGE_ABBREVIATIONS.get(lang, ()):
        merged[match.lower()] = (match, spoken)
    for match, spoken in _PROJECT.values():
        merged[match.lower()] = (match, spoken)
    ordered = sorted(merged.values(), key=lambda pair: -len(pair[0]))
    # Explicit hyphenated entries ("UTF-16") must be applied *before* the
    # generic hyphenated-acronym split, or the split rewrites them into a
    # shape the table can no longer recognise.
    return (tuple(p for p in ordered if "-" in p[0]),
            tuple(p for p in ordered if "-" not in p[0]))


@lru_cache(maxsize=None)
def _compiled(entries: tuple[tuple[str, str], ...]) -> tuple:
    return tuple(
        (
            re.compile(
                (r"\b" if match[0].isalnum() else "")
                + re.escape(match)
                + (r"\b" if match[-1].isalnum() else ""),
                re.IGNORECASE,
            ),
            spoken,
        )
        for match, spoken in entries
    )


#: Standalone English words that are frequently written in ALL CAPS for
#: emphasis in mixed-script (Hinglish) narration -- "OFF", "ON", "TRUE".
#: The generic fallback below treats *any* uppercase run as an initialism, so
#: without this set it letter-spelled them ("OFF" -> "O F F"), which is the
#: classic complaint when a voice reads a switch state. Matched lowercased.
WORD_EXCEPTIONS: frozenset[str] = frozenset({
    # logic / state
    "on", "off", "yes", "no", "not", "and", "or", "all", "any", "none",
    "true", "false", "null", "void", "open", "close", "start", "stop",
    # direction / position
    "up", "down", "in", "out", "left", "right", "front", "back", "side",
    "top", "low", "high", "inner", "outer", "next", "last", "first",
    # common nouns in this curriculum
    "bit", "bits", "byte", "word", "data", "file", "code", "key", "name",
    "type", "size", "text", "list", "map", "tree", "root", "leaf", "hash",
    "disk", "boot", "loop", "sort", "node", "host", "port", "path", "sign",
    # common verbs
    "run", "set", "get", "add", "end", "read", "write", "save", "load",
    "test", "send", "make", "call", "find", "move", "copy", "edit", "view",
    "push", "pull", "hold", "keep", "show", "hide", "lock", "free", "full",
    # numbers and small words
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight",
    "nine", "ten", "the", "for", "but", "its", "this", "that", "then",
    "else", "when", "with", "from", "into", "over", "each", "both", "same",
    "good", "bad", "fast", "slow", "warm", "cool", "hard", "soft", "real",
    "more", "less", "most", "many", "much", "also", "only", "just", "like",
})


def is_initialism(token: str) -> bool:
    """True when an ALL-CAPS run should be letter-spelled ("CPU" -> "C P U").

    A 2-5 letter uppercase run is an initialism unless it is an ordinary
    English word written in caps for emphasis (see :data:`WORD_EXCEPTIONS`).
    Shared by :func:`expand_for_speech` and ``textseg.normalise_token`` so the
    voice and the ASR-comparison form keep describing the same pronunciation.
    """
    text = str(token or "")
    return (2 <= len(text) <= 5 and text.isalpha() and text.isupper()
            and text.lower() not in WORD_EXCEPTIONS)


#: Fallback for acronyms not in the explicit table above: any standalone
#: run of 2-5 uppercase letters is treated as an initialism and letter-spelled
#: (e.g. "JSON" -> "J S O N", "NASA" -> "N A S A"). Mirrors the equivalent
#: heuristic in textseg.normalise_token() so unlisted acronyms still agree
#: between synthesis and alignment.
_GENERIC_ACRONYM = re.compile(r"\b[A-Z]{2,5}\b")

#: Hyphenated compound where the prefix is a standalone acronym
#: (e.g. "AI-powered", "GPU-accelerated"). Splitting before expansion
#: prevents TTS from garbling "A I-powered" as one run-on token.
_HYPHENATED_ACRONYM = re.compile(
    r"\b([A-Z]{2,5})-(\w+)",
)


def expand_for_speech(text: str, lang: str | None = None) -> str:
    """Expand abbreviations in `text` into a form suitable for TTS.

    `lang` selects the narration language's overrides; it defaults to English.
    """
    hyphenated, plain = _rules(lang_code(lang), _STAMP)
    out = text
    for pattern, spoken in _compiled(hyphenated):
        out = pattern.sub(spoken, out)
    # Split hyphenated acronym compounds so TTS pronounces each part
    # cleanly: "AI-powered" -> "AI powered" before letter-spelling.
    out = _HYPHENATED_ACRONYM.sub(r"\1 \2", out)
    for pattern, spoken in _compiled(plain):
        out = pattern.sub(spoken, out)
    out = _GENERIC_ACRONYM.sub(
        lambda m: " ".join(m.group(0)) if is_initialism(m.group(0))
        else m.group(0), out)
    return out


def alignment_lexicon(lang: str | None = None) -> dict[str, str]:
    """The dict-shaped view `textseg.normalise_token()` looks up by exact,
    lowercased, punctuation-stripped SINGLE token — so multi-word entries
    (e.g. "et al.") are skipped here; they still expand correctly for speech
    via `expand_for_speech()`, which matches over raw text, not per-token."""
    hyphenated, plain = _rules(lang_code(lang), _STAMP)
    lexicon: dict[str, str] = {}
    for match, spoken in (*hyphenated, *plain):
        key = match.rstrip(".").lower()
        if " " in key:
            continue
        lexicon[key] = spoken.lower()
    return lexicon
