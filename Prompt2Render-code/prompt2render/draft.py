"""Draft narration for a fresh script.md.

``prompt2render new`` intentionally leaves narration unwritten. This module
provides an optional AI-generated starting draft while preserving the rule that
the resulting script remains human-reviewable before a build.

The implementation is deliberately conservative:
* authored narration is never overwritten unless ``force=True``;
* only placeholder sections are drafted by default;
* model output is parsed strictly by section index;
* existing ANIM directives and section structure are preserved;
* the file is written atomically so a failed write cannot corrupt script.md.
"""

from __future__ import annotations

import re
import sys
import textwrap
from pathlib import Path

from . import cfg, lang, llm
from .project import _HOOK, _RECAP, Script, parse_script


_HEAD_LINE = re.compile(
    r"^##\s+(\d+)\s*[-–—.:]?\s*(.*)$"
)

_REPLY_HEAD = re.compile(
    r"^\s*##\s*(\d+)\s*$",
    re.M,
)


def _norm(text: str) -> str:
    """Normalize text only for placeholder comparison."""
    return " ".join(
        str(text).split()
    ).strip().lower()


def _template_text(value) -> str:
    """Safely extract a template string when the project constant is tuple-like."""
    if isinstance(value, str):
        return value

    try:
        return str(value[2])
    except (IndexError, KeyError, TypeError):
        return ""


# Exact placeholder strings emitted by project.render_template().
#
# The hook/recap constants are indexed defensively because they are internal
# project template structures rather than part of draft.py's public API.
_PLACEHOLDER_TEXTS = {
    "narration.",
    _norm(_template_text(_RECAP)),
    _norm(_template_text(_HOOK)),
}

# Empty strings are intentionally handled separately by _is_placeholder().
_PLACEHOLDER_TEXTS.discard("")


def _is_placeholder(narration: str) -> bool:
    """Return True only for genuinely unwritten narration."""
    normalized = _norm(narration)
    return (
        not normalized
        or normalized in _PLACEHOLDER_TEXTS
    )


def _word_target(script: Script, todo: list) -> tuple[int, int]:
    """Calculate a bounded total word target from section count.

    The previous implementation hard-coded 700–1400 words even for a single
    section or a very long multi-section script. A bounded per-section target
    gives the model a useful scale without pretending to know exact narration
    timing before synthesis.
    """
    minimum = max(
        80,
        120 * len(todo),
    )
    maximum = max(
        minimum,
        220 * len(todo),
    )

    # Keep the original project's overall ceiling for large batches.
    return (
        min(minimum, 1400),
        min(maximum, 1800),
    )


_SCRIPT_REPAIR_NOTE = """

STOP -- the previous reply was rejected. It wrote {label} in ROMAN LETTERS or in
plain English, and this voice reads that with English pronunciation, so the
lecture sounds like English. The producer requires Hinglish narration.

Write the SAME narration again, in {script} script, the way an Indian teacher
talks at a whiteboard. Concretely, a section about saving a file should read
like this -- note the script and the way English terms ride along inside it:

    अगर आप file को .docx format में save करते हैं तो Word उसे आसानी से खोल लेता
    है। लेकिन अगर आपने उसे .pdf में save किया है तो layout वैसा ही रहेगा।

Rules for the rewrite:
  * Every Hindi word in {script} script -- not roman letters, not English.
  * Keep only widely-used English technical terms in Latin letters (CPU, file,
    software, save, download, email, online) the way a classroom mixes them.
  * Numbers may stay as digits.
  * Do not translate the English terms into formal Hindi; code-switching is the
    point. "file" stays "file", not "संचिका".
"""


def _romanised_share(by_index) -> float:
    """Fraction of letters that are Latin, across drafted narration.

    Used to catch a reply that ignored the language profile. Latin technical
    terms are expected -- the profile keeps them -- so this only trips on a
    narration that is essentially all Latin, which is what a `hi-IN` voice then
    reads as English.
    """

    joined = " ".join(
        str(value) for value in (by_index or {}).values()
    )

    latin = sum(1 for character in joined if character.isascii()
                and character.isalpha())
    total = sum(1 for character in joined if character.isalpha())

    if total == 0:
        return 0.0

    return latin / total


def _language_note(script: Script) -> str:
    """Narration-language steering block; empty for the English default."""
    info = lang.get(script.meta.get("lang"))
    if info.code == lang.DEFAULT:
        return ""
    return textwrap.dedent(
        f"""
        LANGUAGE — write the narration itself in {info.label} ({info.native},
        {info.script_name} script), not English. Write the way a {info.label}
        teacher actually talks to students at a whiteboard: natural and spoken,
        not a formal textbook register. Keep widely-used English technical
        terms as students really say them in a {info.label} classroom
        (code-switching is expected for words like CPU, software, hardware,
        input, output); everything else, including numbers and units, in
        {info.label} that the voice can read aloud. The ANIM lines above are
        English visual instructions — narrate the idea they describe, never the
        English words themselves. The English word examples in the style rules
        below are illustrative; express the same intent naturally in
        {info.label}.
        """
    ).strip()


def build_prompt(
    script: Script,
    todo: list,
) -> str:
    """Build the single video-level narration drafting prompt."""
    if not todo:
        raise ValueError(
            "build_prompt requires at least one section"
        )

    outline = "\n".join(
        (
            f"  {section.index}. {section.title}\n"
            f"     ANIM: {section.anim}"
        )
        for section in todo
    )

    minimum, maximum = _word_target(
        script,
        todo,
    )

    # Shorts budget: `new --shorts` stamps an explicit total word target
    # (format: shorts, ~140 words for 60s) that overrides the per-section
    # scale -- without this a 2-section short would draft 240+ words, over
    # twice the vertical runtime. Absent or invalid: unchanged behavior.
    try:
        _shorts_words = int(
            float(str(script.meta.get("target_words", "")).strip())
        )
    except (TypeError, ValueError):
        _shorts_words = 0

    if _shorts_words >= 40:
        minimum, maximum = (
            max(40, round(_shorts_words * 0.85)),
            min(1800, round(_shorts_words * 1.15)),
        )

    first_index = todo[0].index

    prompt = textwrap.dedent(
        f"""
        You are drafting the narration script for an educational explainer
        video titled "{script.title}" (topic:
        {script.meta.get("topic", script.title)})
        for an audience of
        {script.meta.get("audience", "undergraduates")}.

        {_language_note(script)}

        Write spoken narration — plain prose meant to be read aloud, not slide
        text — for these sections, in order. Each section's ANIM line describes
        the visual state while the narration plays; write to that visual, but
        never describe the visual directly (avoid phrases such as "as you can
        see here").

        SECTIONS:
        {outline}

        VOICEOVER STYLE — write like you talk, not like a textbook:
          * Talk to one viewer as "you". Use contractions naturally
            (here's, you'll, let's, it's, don't, can't). Sound like a
            friendly teacher explaining at a whiteboard.
          * Simple everyday words first, grade 8 reading level. Prefer
            "side by side" over "contiguous", "build up" over "accumulate",
            "slowdown" over "bottleneck", "use" over "utilize". If you must
            use a technical term, say it once, then immediately explain it
            in plain words in the same sentence.
          * Short sentences. Keep most sentences to 12-20 words, one idea
            each. Never stack two subordinate clauses in one sentence.
            Break a long explanation into 2-3 short steps across sentences.
          * Rhythm for listening. Mix short punchy sentences with slightly
            longer ones. Ask a quick rhetorical question every 1-2 sections
            to hold attention ("So why does that matter?", "What goes wrong?").
          * Concrete before abstract. Lead with a tiny real example or
            everyday analogy, then name the formal idea. Never open a
            section with a bare definition.
          * Plain transitions between ideas ("Here's the catch.",
            "Now watch what happens.", "Let's try it with real numbers.").
          * One main idea per section. Open on the question the viewer
            actually has. Do not use "hello everyone", "welcome back", or
            channel-introduction filler.

        TTS READABILITY — must follow, or the voiceover breaks:
          * This narration will be force-aligned word-for-word to synthesized
            audio, so avoid parentheticals, unusual punctuation, abbreviations,
            symbols, slashes, and constructions that a text-to-speech voice
            may read awkwardly. Spell things the way they sound.
          * No sentences over 25 words. No semicolons, colons, dashes, or
            nested commas. Use periods and question marks only.
          * Say numbers and units in words a voice can speak ("ten to sixty",
            "second step", "fifty percent"). Never emit LaTeX, code, URLs,
            or math symbols in narration.
          * Keep technical terminology exactly when it is necessary for
            correctness, but always pair it with its plain-word gloss.

        ACCURACY:
          * Target approximately 140 spoken words per minute.
          * Aim for approximately {minimum}-{maximum} words across these
            section(s), weighted by the amount of material each section must
            explain.
          * Do not invent numerical results, algorithm steps, examples, or
            claims that are absent from the section's brief or established
            context.
          * When an ANIM line names a concrete running example (specific
            numbers or values), narrate those exact values and their changes
            at each relevant step. Reuse the same values whenever the trace
            continues across sections; never silently switch examples.
          * If a section contains an explicit illegal-rule demonstration,
            explain the rule and the demonstrated violation accurately rather
            than pretending the illegal state is valid.
          * The final section should close naturally toward the question that
            the next video or concept answers. Do not append a generic
            "thanks for watching".
          * Write ONLY narration prose inside each numbered block.
          * Do not include stage directions, ANIM text, markdown bullets, code,
            citations, or extra commentary.

        OUTPUT FORMAT:
        Return exactly one block for every requested section.
        Use a bare "## <number>" heading and nothing else on that heading line.

        ## {first_index}
        <narration for that section>
        """
    ).strip()

    from . import project
    block = project.audience_brief_block(script)
    if block:
        return prompt + "\n\nTARGETING (honour this when drafting):\n" + block

    return prompt


def _strip_code_fence(text: str) -> str:
    """Remove an accidental outer markdown fence from an LLM response."""
    value = text.strip()

    if not value.startswith("```"):
        return value

    lines = value.splitlines()

    if lines:
        lines = lines[1:]

    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]

    return "\n".join(lines).strip()


def _parse_reply(
    text: str,
    expect: list[int],
) -> dict[int, str]:
    """Parse and validate section-numbered model output."""
    cleaned = _strip_code_fence(text)

    heads = list(
        _REPLY_HEAD.finditer(cleaned)
    )

    if not heads:
        sys.exit(
            "[prompt2render] draft: model returned no "
            "numbered sections; refusing to modify script.md"
        )

    expected = set(expect)
    output: dict[int, str] = {}
    duplicates: set[int] = set()
    unexpected: set[int] = set()

    for position, heading in enumerate(heads):
        index = int(
            heading.group(1)
        )

        end = (
            heads[position + 1].start()
            if position + 1 < len(heads)
            else len(cleaned)
        )

        body = cleaned[
            heading.end():end
        ].strip()

        if index in output:
            duplicates.add(index)
            continue

        if index not in expected:
            unexpected.add(index)
            continue

        if not body:
            sys.exit(
                f"[prompt2render] draft: section "
                f"{index} has empty narration"
            )

        output[index] = body

    missing = [
        index
        for index in expect
        if index not in output
    ]

    problems = []

    if missing:
        problems.append(
            f"missing section(s) {missing}"
        )

    if duplicates:
        problems.append(
            f"duplicate section(s) "
            f"{sorted(duplicates)}"
        )

    if unexpected:
        problems.append(
            f"unexpected section(s) "
            f"{sorted(unexpected)}"
        )

    if problems:
        sys.exit(
            "[prompt2render] draft: model reply invalid — "
            + "; ".join(problems)
        )

    return output


def _replace_section_body(
    raw: str,
    index: int,
    narration: str,
) -> str:
    """Replace only the prose body of one section.

    Existing blockquote directives such as ``> ANIM:`` are retained. Other
    markdown content inside the section is intentionally replaced because the
    narration draft owns the prose region between this section heading and the
    next section heading.
    """
    if not narration.strip():
        raise ValueError(
            f"empty narration for section {index}"
        )

    lines = raw.splitlines(
        keepends=True
    )

    start: int | None = None
    end: int | None = None

    for position, line in enumerate(lines):
        match = _HEAD_LINE.match(
            line.rstrip("\r\n")
        )

        if not match:
            continue

        current_index = int(
            match.group(1)
        )

        if current_index == index:
            start = position
            continue

        if (
            start is not None
            and current_index != index
        ):
            end = position
            break

    if start is None:
        raise SystemExit(
            f"[prompt2render] draft: section "
            f"{index} not found in script.md"
        )

    if end is None:
        end = len(lines)

    # Preserve all directive lines. This is deliberately broader than just
    # "> ANIM:" because future script templates may contain other directives.
    directives = [
        line.rstrip("\r\n")
        for line in lines[start + 1:end]
        if line.lstrip().startswith(">")
    ]

    new_body: list[str] = []

    for directive in directives:
        new_body.append(
            directive + "\n"
        )

    if directives:
        new_body.append("\n")

    new_body.append(
        narration.strip() + "\n"
    )

    # Keep one blank line before the next section for stable formatting.
    new_body.append("\n")

    return "".join(
        lines[:start + 1]
        + new_body
        + lines[end:]
    )


def _atomic_write(
    path: Path,
    content: str,
) -> None:
    """Write script.md atomically."""
    temporary = path.with_name(
        path.name + ".draft.tmp"
    )

    try:
        temporary.write_text(
            content,
            encoding="utf-8",
        )
        temporary.replace(path)
    finally:
        temporary.unlink(
            missing_ok=True
        )


def draft(
    proj: Path,
    force: bool = False,
) -> Path:
    """Draft narration for placeholder sections in ``proj/script.md``."""
    path = proj / "script.md"

    if not path.exists():
        sys.exit(
            f"[prompt2render] draft: missing "
            f"{path}"
        )

    script = parse_script(path)

    todo = [
        section
        for section in script.sections
        if (
            force
            or _is_placeholder(
                section.narration
            )
        )
    ]

    if not todo:
        cfg.say(
            "every section already has narration — "
            "nothing to draft "
            "(use --force to overwrite)"
        )
        return path

    indices = [
        section.index
        for section in todo
    ]

    cfg.say(
        "drafting narration for section(s) "
        + ", ".join(
            str(index)
            for index in indices
        )
    )

    prompt = build_prompt(
        script,
        todo,
    )

    model_env, default_model, reasoning_effort = llm.script_model_config()

    try:
        text = llm.complete(
            prompt,
            max_tokens=16000,
            model_env=model_env,
            default_model=default_model,
            reasoning_effort=reasoning_effort,
            label="narration-draft",
        )
    except TypeError:
        # Compatibility with older llm.complete() signatures.
        text = llm.complete(
            prompt,
            max_tokens=16000,
        )

    if not isinstance(text, str) or not text.strip():
        sys.exit(
            "[prompt2render] draft: LLM returned "
            "an empty response; script.md was not changed"
        )

    by_index = _parse_reply(
        text,
        indices,
    )

    # Narration-script guard.
    #
    # The `hi-en` profile is defined as "Devanagari with English terms kept in
    # Latin script", and the drafting prompt asks for it -- but nothing checked.
    # Measured across the delivered course: 33 of 39 lessons had Devanagari
    # narration (32-80% of letters) while SIX were fully romanised (0%):
    #   01, 19, 31, 35, 37, 38
    # A `hi-IN` voice reading romanised Hinglish applies English letter-to-sound
    # rules, so those six sound like English -- the complaint that started this.
    #
    # Two retries with the failure named, then refuse to write. The producer's
    # requirement is Hinglish narration, so a script that would be read as
    # English must not be built at all: failing here is recoverable (the queue
    # records it and the next run retries, or tools/repair_hinglish.py fixes
    # it), whereas shipping it reaches the student's inbox.
    info = lang.get(script.meta.get("lang"))
    if info.code != lang.DEFAULT and _romanised_share(by_index) > 0.95:
        for attempt in (1, 2):
            cfg.say(
                "narration-draft: reply was fully romanised "
                f"({info.script_name} expected); retry {attempt}/2 with the "
                "script named"
            )
            try:
                retry = llm.complete(
                    prompt + _SCRIPT_REPAIR_NOTE.format(label=info.label,
                                                        script=info.script_name),
                    max_tokens=16000,
                    model_env=model_env,
                    default_model=default_model,
                    reasoning_effort=reasoning_effort,
                    label=f"narration-draft (script retry {attempt})",
                )
            except Exception as exc:
                cfg.say(f"narration-draft: script retry {attempt} failed ({exc})")
                continue

            if isinstance(retry, str) and retry.strip():
                retry_by_index = _parse_reply(retry, indices)
                if _romanised_share(retry_by_index) < _romanised_share(by_index):
                    by_index = retry_by_index
                if _romanised_share(by_index) <= 0.95:
                    break

    if info.code != lang.DEFAULT and _romanised_share(by_index) > 0.95:
        sys.exit(
            "[prompt2render] draft: narration came back fully romanised after "
            "two retries -- refusing to write it, because the voice would read "
            f"it as English instead of {info.label}. Re-run, or repair with "
            "tools/repair_hinglish.py."
        )

    raw = path.read_text(
        encoding="utf-8"
    )

    # Construct the entire replacement before touching disk. If any section
    # cannot be found, the original script remains untouched.
    updated = raw

    for section in todo:
        updated = _replace_section_body(
            updated,
            section.index,
            by_index[section.index],
        )

    _atomic_write(
        path,
        updated,
    )

    cfg.say(
        "wrote narration for section(s) "
        + ", ".join(
            str(index)
            for index in indices
        )
        + f" into {path}"
    )

    cfg.warn(
        "AI-drafted narration is a starting point, "
        "not a finished script — read it in your own "
        "voice and verify every technical claim before "
        "you `build`. If you ship it close to as-is, "
        "set the synthetic-content disclosure in "
        "YouTube Studio (see out/upload.md's checklist)."
    )

    return path


__all__ = [
    "build_prompt",
    "draft",
]