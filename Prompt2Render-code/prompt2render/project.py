"""Create a project folder and parse its script.md.

script.md is the single source of truth: narration, section titles, and the
animation brief handed to ``prompt2render scenes`` for storyboarding.

Everything downstream (audio, sync, captions, chapters) is derived from it.

The module deliberately keeps the script contract strict. AI-generated outlines,
human-edited scripts, and pedagogy revisions all pass through the same parser
and section structure.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from . import cfg


# ---------------------------------------------------------------------------
# Default deterministic outline
# ---------------------------------------------------------------------------

#: Fixed hook and recap beats. Every video opens on a question and closes
#: toward the next question, regardless of length.
_HOOK = (
    "The hook",
    "title card, then the one image that frames the whole problem",
    'Open with the question the viewer actually has. No "hello everyone, welcome\n'
    'back to the channel". Thirty seconds to earn the next eight minutes.',
)

_RECAP = (
    "Recap and the next question",
    "recap card with the 3 things to remember",
    "Narration. End on the question your next video answers.",
)


#: Body beats in priority order. These are only deterministic starting points.
#: ``new --ai`` uses outline.py instead and therefore does not depend on these
#: generic archetypes.
_BODY_ARCHETYPES = [
    (
        "The naive approach and why it breaks",
        "walk the obvious method, then show it failing on a concrete case",
    ),
    (
        "The key idea",
        "the central visual - this is the frame people screenshot",
    ),
    (
        "Worked example",
        "step through one full concrete example, values visible on screen",
    ),
    (
        "Where this shows up in practice",
        "real system diagram or benchmark",
    ),
    (
        "Trade-offs and where it breaks down",
        "the case where this approach fails, side by side with one where it works",
    ),
    (
        "How it compares to the alternative",
        "put this approach next to the other common one, same input",
    ),
    (
        "Complexity and cost",
        "the growth curve, plotted, not just claimed",
    ),
]

_MIN_SECTIONS = 2
_MAX_SECTIONS = 40


def _body_sections(n: int) -> list[tuple[str, str]]:
    """Return ``n`` deterministic body beats."""
    if n <= 0:
        return []

    if n <= len(_BODY_ARCHETYPES):
        return _BODY_ARCHETYPES[:n]

    extra = [
        (f"Body beat {i}", "one visual for this idea")
        for i in range(len(_BODY_ARCHETYPES) + 1, n + 1)
    ]

    return _BODY_ARCHETYPES + extra


def _resolve_outline(
    minutes: float | None,
    sections: int | None,
) -> tuple[int, float]:
    """Return ``(section_count, nominal_minutes)``.

    ``--sections`` takes precedence over the section count derived from
    ``--minutes``.
    """
    if sections is not None:
        try:
            requested = int(sections)
        except (TypeError, ValueError):
            raise SystemExit(
                "[prompt2render] sections must be an integer"
            ) from None

        n = max(_MIN_SECTIONS, min(_MAX_SECTIONS, requested))

        if minutes is None:
            minutes = max(3.0, 2 * (n - 2) + 1)

        return n, float(minutes)

    minutes = 10.0 if minutes is None else float(minutes)

    if minutes <= 0:
        raise SystemExit(
            "[prompt2render] minutes must be greater than zero"
        )

    body = max(0, round(minutes / 2) - 1)
    n = max(
        _MIN_SECTIONS,
        min(_MAX_SECTIONS, body + 2),
    )

    return n, minutes


# ---------------------------------------------------------------------------
# Script rendering
# ---------------------------------------------------------------------------

def _front_matter(
    title: str,
    minutes: float,
    n: int,
    *,
    ai: bool = False,
    topic: str | None = None,
) -> str:
    """Render the canonical script front matter."""
    title = str(title).strip()
    topic = str(topic or title).strip()

    words = round(minutes * 140)

    note = (
        "This outline was AI-suggested"
        if ai
        else
        "This is a starting outline"
    )

    return f"""---
title: {title}
topic: {topic}
audience: undergraduate computer science
---

<!-- HOW THIS FILE WORKS
     Each "## N - Title" block is one section.
     The "> ANIM:" line is the brief `prompt2render scenes` storyboards against scenekit.
     Everything else is what YOU say. Write it in your own voice.

     Aim ~140 spoken words per minute; ~{minutes:g} min total = ~{words} words
     across {n} section(s). {note} -- add, remove or rename sections freely,
     and every section still needs real narration before you build.
-->
"""


def render_template(
    title: str,
    minutes: float | None = None,
    sections: int | None = None,
) -> str:
    """Render the deterministic starter script."""
    n, minutes = _resolve_outline(minutes, sections)

    title = str(title).strip()

    if not title:
        raise SystemExit("[prompt2render] project title cannot be empty")

    parts = [
        _front_matter(
            title,
            minutes,
            n,
            ai=False,
            topic=title,
        )
    ]

    def block(
        index: int,
        section_title: str,
        anim: str,
        narration: str,
    ) -> None:
        parts.append(
            f"\n## {index} - {section_title}\n"
            f"> ANIM: {anim}\n\n"
            f"{narration}\n"
        )

    block(1, *_HOOK)

    for index, (section_title, anim) in enumerate(
        _body_sections(n - 2),
        start=2,
    ):
        block(
            index,
            section_title,
            anim,
            "Narration.",
        )

    block(n, *_RECAP)

    return "".join(parts)


def _validate_outline_sections(
    sections: list[dict],
) -> list[dict]:
    """Validate and normalize an AI-generated section list.

    The outline is rejected before it reaches disk if it contains malformed,
    duplicate, empty, or structurally unsafe entries.
    """
    if not isinstance(sections, list):
        raise SystemExit(
            "[prompt2render] outline: sections must be a list"
        )

    if not sections:
        raise SystemExit(
            "[prompt2render] outline: sections list is empty"
        )

    if len(sections) < _MIN_SECTIONS:
        raise SystemExit(
            f"[prompt2render] outline: at least {_MIN_SECTIONS} "
            "sections are required"
        )

    if len(sections) > _MAX_SECTIONS:
        raise SystemExit(
            f"[prompt2render] outline: maximum {_MAX_SECTIONS} "
            "sections allowed"
        )

    normalized: list[dict] = []

    for position, section in enumerate(sections, start=1):
        if not isinstance(section, dict):
            raise SystemExit(
                f"[prompt2render] outline: section {position} "
                "is not an object"
            )

        title = str(section.get("title", "")).strip()
        anim = str(section.get("anim", "")).strip()

        if not title:
            raise SystemExit(
                f"[prompt2render] outline: section {position} "
                "has no title"
            )

        if not anim:
            raise SystemExit(
                f"[prompt2render] outline: section {position} "
                "has no ANIM brief"
            )

        if len(title) > 120:
            raise SystemExit(
                f"[prompt2render] outline: section {position} "
                "title is excessively long"
            )

        normalized.append(
            {
                "title": title,
                "anim": anim,
            }
        )

    return normalized


def render_from_sections(
    title: str,
    sections: list[dict],
    minutes: float | None = None,
    topic: str | None = None,
) -> str:
    """Render script.md from an explicit ``[{"title", "anim"}, ...]`` list.

    Used by ``new --ai``. The AI decides the section structure and optionally
    the topic summary; narration remains a placeholder and is filled by
    ``prompt2render draft`` or manually.
    """
    title = str(title).strip()

    if not title:
        raise SystemExit(
            "[prompt2render] project title cannot be empty"
        )

    sections = _validate_outline_sections(sections)

    n = len(sections)

    if minutes is None:
        minutes = (
            max(3.0, 2 * (n - 2) + 1)
            if n > 2
            else 3.0
        )
    else:
        minutes = float(minutes)
        if minutes <= 0:
            raise SystemExit(
                "[prompt2render] minutes must be greater than zero"
            )

    parts = [
        _front_matter(
            title,
            minutes,
            n,
            ai=True,
            topic=topic or title,
        )
    ]

    for index, section in enumerate(sections, start=1):
        parts.append(
            f"\n## {index} - {section['title']}\n"
            f"> ANIM: {section['anim']}\n\n"
            "Narration.\n"
        )

    return "".join(parts)


# ---------------------------------------------------------------------------
# Parsed script model
# ---------------------------------------------------------------------------

@dataclass
class Section:
    index: int
    title: str
    anim: str = ""
    narration: str = ""
    # Optional visual engine for this section ("> ENGINE: machine").
    # Empty means: let the brief tag / planner / router decide.
    renderer: str = ""

    audio: Path | None = None
    video: Path | None = None

    start: float = 0.0
    dur: float = 0.0

    @property
    def stem(self) -> str:
        return f"{self.index:02d}"


@dataclass
class Script:
    meta: dict = field(default_factory=dict)
    sections: list[Section] = field(default_factory=list)

    @property
    def title(self) -> str:
        return self.meta.get("title", "Untitled")

    @property
    def word_count(self) -> int:
        return sum(
            len(section.narration.split())
            for section in self.sections
        )


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

_FRONT = re.compile(
    r"^---\s*\n(.*?)\n---\s*\n",
    re.S,
)

_HEAD = re.compile(
    r"^##\s+(\d+)\s*[-–—.:]?\s*(.*?)\s*$",
    re.M,
)


_FRONT_KEY = re.compile(r"^[a-z_][a-z0-9_]*$")


def _parse_front_matter(raw: str) -> tuple[dict, str]:
    """Parse the intentionally small YAML-like front matter.

    This is not intended to be a general YAML parser. The script contract uses
    simple scalar ``key: value`` fields.
    """
    meta: dict[str, str] = {}

    match = _FRONT.match(raw)

    if not match:
        return meta, raw

    last_key: str | None = None
    cont: dict[str, list[str]] = {}

    for raw_line in match.group(1).splitlines():
        line = raw_line.strip()

        if not line or line.startswith("#"):
            if last_key and line and raw_line.startswith("  "):
                cont[last_key].append(raw_line.rstrip())
            continue

        key, _, value = line.partition(":")
        key = key.strip()

        # A multi-line value (a producer brief with code in it) continues on
        # the following lines. Keys are lower-case identifiers, so anything
        # else -- "THE CODE (use exactly this):", "Narration: ...", a C
        # statement -- is a continuation, not a new key. Before this the
        # brief was cut to its first line and every later "x: y" line became
        # a junk key, so no stage after `new` saw the code or layout rules.
        if last_key and (
            not _FRONT_KEY.match(key) or not _ or raw_line.startswith("  ")
        ):
            cont[last_key].append(raw_line.rstrip())
            continue

        if not _ or not _FRONT_KEY.match(key):
            continue

        value = value.strip()
        last_key = key
        cont[key] = []

        # Remove matching surrounding quotes while preserving internal content.
        if (
            len(value) >= 2
            and value[0] == value[-1]
            and value[0] in {'"', "'"}
        ):
            value = value[1:-1]

        meta[key] = value

    # set_front_matter_key indents every continuation line by two spaces;
    # strip that indent only when the whole block carries it, so code written
    # into the front matter by hand keeps its own indentation.
    for key, lines in cont.items():
        if not lines:
            continue
        if all(ln.startswith("  ") for ln in lines):
            lines = [ln[2:] for ln in lines]
        meta[key] += "\n" + "\n".join(lines)

    return meta, raw[match.end():]


def _clean_narration(lines: list[str]) -> str:
    """Normalize narration whitespace without altering its wording."""
    text = "\n".join(lines)

    text = re.sub(
        r"\n{2,}",
        "\n\n",
        text,
    )

    return text.strip()


def _validate_sections(sections: list[Section]) -> None:
    """Validate the canonical parsed script structure."""
    if not sections:
        raise SystemExit(
            "[prompt2render] script.md has no sections"
        )

    seen: set[int] = set()

    for section in sections:
        if section.index in seen:
            raise SystemExit(
                f"[prompt2render] script.md has duplicate section "
                f"number {section.index}"
            )

        seen.add(section.index)

        if section.index <= 0:
            raise SystemExit(
                f"[prompt2render] script.md has invalid section "
                f"number {section.index}"
            )

        if not section.title.strip():
            raise SystemExit(
                f"[prompt2render] section {section.index} has no title"
            )

        if not section.anim.strip():
            raise SystemExit(
                f"[prompt2render] section {section.index} has no ANIM brief"
            )

    expected = set(range(1, len(sections) + 1))

    if seen != expected:
        missing = sorted(expected - seen)
        extra = sorted(seen - expected)

        detail = []

        if missing:
            detail.append(
                "missing " + ", ".join(map(str, missing))
            )

        if extra:
            detail.append(
                "unexpected " + ", ".join(map(str, extra))
            )

        raise SystemExit(
            "[prompt2render] script.md section numbering must be "
            f"contiguous starting at 1 ({'; '.join(detail)})"
        )


def parse_script(path: Path) -> Script:
    """Parse ``script.md`` into the canonical Script representation."""
    if not path.exists():
        raise SystemExit(
            f"[prompt2render] missing script: {path}"
        )

    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SystemExit(
            f"[prompt2render] cannot read {path}: {exc}"
        ) from exc

    meta, raw = _parse_front_matter(raw)

    # Remove instructional comments before parsing sections.
    raw = re.sub(
        r"<!--.*?-->",
        "",
        raw,
        flags=re.S,
    )

    heads = list(_HEAD.finditer(raw))

    if not heads:
        raise SystemExit(
            "[prompt2render] script.md has no "
            "'## 1 - Title' section headers"
        )

    sections: list[Section] = []

    for i, head in enumerate(heads):
        end = (
            heads[i + 1].start()
            if i + 1 < len(heads)
            else len(raw)
        )

        body = raw[head.end():end]

        anim_lines: list[str] = []
        narration_lines: list[str] = []
        engine = ""

        for line in body.splitlines():
            stripped = line.strip()

            if stripped.upper().startswith("> ANIM:"):
                value = stripped.split(":", 1)[1].strip()

                if value:
                    anim_lines.append(value)

            elif stripped.upper().startswith(("> ENGINE:", "> RENDERER:")):
                engine = stripped.split(":", 1)[1].strip().lower()

            elif stripped.startswith(">"):
                # Other blockquote lines are treated as editorial metadata,
                # not spoken narration.
                continue

            else:
                narration_lines.append(line)

        section = Section(
            index=int(head.group(1)),
            title=head.group(2).strip()
            or f"Section {head.group(1)}",
            anim=" ".join(anim_lines).strip(),
            narration=_clean_narration(narration_lines),
            renderer=engine,
        )

        sections.append(section)

    # The parser deliberately does not reorder the user's script. Ordering is
    # part of the source document and therefore must be correct in the file.
    _validate_sections(sections)

    return Script(
        meta=meta,
        sections=sections,
    )


# ---------------------------------------------------------------------------
# Audience + brief steering
# ---------------------------------------------------------------------------

def apply_audience_brief(
    script: "Script",
    audience: str | None,
    brief: str | None,
) -> None:
    """Inject a resolved audience and a producer brief into ``script.meta``.

    Every generation prompt builder reads ``script.meta``, so this single call
    steers narration (``draft``), storyboarding (``scenes``), the planner and
    the semantic verifier toward the chosen audience and stated requirements.
    """

    if audience:
        label, hint = cfg.resolve_audience(audience)
        script.meta["audience"] = label
        if hint:
            script.meta["audience_hint"] = hint
        else:
            script.meta.pop("audience_hint", None)

    if brief:
        script.meta["brief"] = brief.strip()


def audience_brief_block(script: "Script") -> str:
    """A compact text block describing the audience and producer brief.

    Returns "" when neither is set, so callers can append it unconditionally.
    """

    aud = script.meta.get("audience")
    hint = script.meta.get("audience_hint")
    brief = script.meta.get("brief")

    parts: list[str] = []
    if aud:
        parts.append(f"Audience: {aud}.")
    if hint:
        parts.append(f"Audience guidance: {hint}")
    if brief:
        parts.append(f"Producer requirements: {brief}")
    plan = script.meta.get("visual_plan")
    if plan:
        parts.append(f"Visual plan (write each ANIM brief for it): {plan}")

    return "\n".join(parts)


def set_front_matter_key(path: Path, key: str, value: str) -> None:
    """Set/replace a scalar front-matter key in a ``script.md`` file on disk."""

    if not path.exists():
        return

    raw = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n", raw, re.DOTALL)

    if not m:
        path.write_text(
            f"---\n{key}: {value}\n---\n\n{raw}",
            encoding="utf-8",
        )
        return

    fm = m.group(1)
    # A key's value runs until the next lower-case `key:` line, so replacing
    # it must also drop its continuation lines; multi-line values are written
    # with a two-space indent so none of their lines can read as a key.
    pattern = re.compile(
        rf"^{re.escape(key)}:.*(?:\n(?![a-z_][a-z0-9_]*:).*)*", re.MULTILINE)
    first, *rest = str(value).split("\n")
    line = f"{key}: {first}" + "".join(f"\n  {r}" for r in rest)

    if pattern.search(fm):
        fm = pattern.sub(lambda _m: line, fm, count=1)
    else:
        fm = f"{fm}\n{line}" if fm.strip() else line

    path.write_text(
        f"---\n{fm}\n---\n{raw[m.end():]}",
        encoding="utf-8",
    )


# ---------------------------------------------------------------------------
# Project creation
# ---------------------------------------------------------------------------

def new_course(course: str, title: str | None = None) -> Path:
    """Create just the course folder: ``projects/<course>/`` + ``course.md``."""
    d = cfg.course_dir(course)
    title = title.strip() if title and title.strip() else d.name.replace("-", " ").title()
    course_md = d / "course.md"
    if not course_md.exists():
        course_md.write_text(f"# {title}\n", encoding="utf-8")
    return d


def _scaffold_dirs(
    slug: str,
    course: str | None = None,
    overwrite: bool = False,
) -> Path:
    """Create the standard project directory structure.

    The slug may be a raw title (``auto`` passes the CLI positional
    straight through); it is sanitized to one filesystem-safe component
    via the centralized ``cfg.safe_path_component`` -- the same mapping
    ``cfg.project_dir`` uses for lookups, so creation and lookup agree
    (including ``"course/lecture"`` and ``--course`` forms).
    The human-readable title still lands verbatim in script.md metadata.

    With ``overwrite=True`` an existing project directory (script,
    sections, audio, build, out) is deleted first so a stale build
    cannot contaminate the fresh scaffold; otherwise an existing
    directory is a hard error.
    """
    parsed_course, lecture = cfg.split_course_slug(slug, course)
    if parsed_course:
        d = cfg.course_dir(parsed_course) / lecture
        display = f"{parsed_course}/{lecture}"
    else:
        d = cfg.PROJECTS / lecture
        display = lecture

    if d.exists():
        if not overwrite:
            raise SystemExit(
                f"[prompt2render] project '{display}' already exists at {d} "
                "-- use `new --force` to delete it and start over"
            )

        import shutil

        cfg.say(
            f"deleting existing project '{display}' at {d}"
        )
        shutil.rmtree(d)

    for sub in (
        "sections",
        "audio",
        "build",
        "out",
    ):
        (d / sub).mkdir(
            parents=True,
            exist_ok=False,
        )

    return d


def new_project(
    slug: str,
    title: str | None = None,
    minutes: float | None = None,
    sections: int | None = None,
    course: str | None = None,
    overwrite: bool = False,
) -> Path:
    """Create a deterministic Prompt2Render project."""
    d = _scaffold_dirs(slug, course, overwrite=overwrite)

    title = (
        title.strip()
        if title and title.strip()
        else slug.replace("-", " ").title()
    )

    script = render_template(
        title,
        minutes=minutes,
        sections=sections,
    )

    script_path = d / "script.md"

    script_path.write_text(
        script,
        encoding="utf-8",
    )

    return d


def new_project_from_sections(
    slug: str,
    title: str,
    sections: list[dict],
    minutes: float | None = None,
    topic: str | None = None,
    course: str | None = None,
    overwrite: bool = False,
) -> Path:
    """Create a project whose section structure is already decided.

    Used by ``new --ai`` with ``outline.generate()``.
    """
    d = _scaffold_dirs(slug, course, overwrite=overwrite)

    script = render_from_sections(
        title,
        sections,
        minutes=minutes,
        topic=topic,
    )

    script_path = d / "script.md"

    script_path.write_text(
        script,
        encoding="utf-8",
    )

    return d