"""Deterministic layout verifier for Prompt2Render.

This plugin is the authoritative geometric/layout gate. It surfaces
findings already recorded on ``RenderArtifact.audit`` but reclassifies
them as LAYOUT with precise sub-types, so that a caption that crowds the
bottom margin is never misattributed to semantics.

Hierarchy:
    STRUCTURAL -> render/missing assets
    LAYOUT     -> out_of_bounds, overlap, crowding, caption_collision etc
    SEMANTIC   -> wrong_object/wrong_value mismatches
    PEDAGOGICAL, TEMPORAL ...

The verifier complements (does not replace) ``verifier_spatial``: that
plugin remains advisory and reports SPATIAL for historical consumers,
while this plugin is the hard gate for layout (BLOCKING for
out_of_bounds / severe_overlap / caption_collision, WARNING for
near_safe_margin).

Severity mapping:
    fail + offframe/caption_collision/overlap/text_overflow/crowding
        -> BLOCKING  (unless explicitly near margin)
    warn + near_safe_margin / crowded
        -> WARNING

Deterministic checks already ran in scenekit.audit (or
observer_visual for Manim). This verifier does not recompute geometry;
it interprets the recorded warnings with layout-aware severity and
routing.

For Manim scenes, audit is produced by observer_visual similarly but
with frame sampling; the same textual kinds flow through.
"""

from __future__ import annotations

import base64
import io
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from .... import cfg, llm
from ...context import SceneContext
from ...finding import (
    Category,
    Finding,
    LayoutSubtype,
    Severity,
    next_finding_id,
)
from ...plugin import Plugin

_RECORDED = re.compile(
    r"^(?P<level>WARN|FAIL)\s+\[(?P<kind>[^\]]+)\]\s+(?P<message>.*)$",
    re.DOTALL,
)

LAYOUT_BLOCKING_KINDS = frozenset(
    {"offframe", "title_collision", "overlap", "crowding", "text_overflow", "caption_collision", "blank"}
)

LAYOUT_WARNING_KINDS = frozenset(
    {"crowded", "near_safe_margin", "tiny"}
)

KIND_TO_SUBTYPE = {
    "offframe": LayoutSubtype.OUT_OF_BOUNDS.value,
    "caption_collision": LayoutSubtype.CAPTION_COLLISION.value,
    "title_collision": LayoutSubtype.TITLE_COLLISION.value,
    "overlap": LayoutSubtype.OVERLAP.value,
    "crowding": LayoutSubtype.CROWDING.value,
    "near_safe_margin": LayoutSubtype.NEAR_SAFE_MARGIN.value,
    "text_overflow": LayoutSubtype.TEXT_OVERFLOW.value,
    "blank": LayoutSubtype.OUT_OF_BOUNDS.value,
    "tiny": LayoutSubtype.TEXT_OVERFLOW.value,
    "crowded": LayoutSubtype.CROWDING.value,
    "unsafe_margin": LayoutSubtype.UNSAFE_MARGIN.value,
}


def _kind_to_subtype(kind: str) -> str:
    return KIND_TO_SUBTYPE.get(str(kind).strip(), str(kind).strip() or "unknown")


def _parse_recorded(recorded: Any) -> tuple[str, str, str]:
    text = str(recorded).strip()
    m = _RECORDED.match(text)
    if m:
        return m.group("level"), m.group("kind").strip(), m.group("message").strip()
    return "WARN", "unknown", text or "SceneKit layout audit reported an unspecified issue."


def _finding_for(
    stem: str,
    recorded: Any,
    *,
    gate: bool,
) -> dict[str, Any]:
    level, kind, message = _parse_recorded(recorded)
    subtype = _kind_to_subtype(kind)

    if level == "FAIL" and kind in LAYOUT_BLOCKING_KINDS:
        severity = Severity.BLOCKING
    elif level == "FAIL" and kind in LAYOUT_WARNING_KINDS:
        severity = Severity.WARNING
    elif level == "FAIL" and gate:
        severity = Severity.BLOCKING
    elif level == "FAIL":
        severity = Severity.BLOCKING
    else:
        severity = Severity.WARNING

    # Near margin should never be BLOCKING even if audit says FAIL (defensive)
    if kind == "near_safe_margin":
        severity = Severity.WARNING

    finding = Finding(
        finding_id=next_finding_id("layout"),
        scene_id=stem,
        category=Category.LAYOUT,
        severity=severity,
        message=message,
    )
    result = finding.as_check_result()
    result["finding_type"] = "layout_violation" if severity == Severity.BLOCKING else "layout_warning"
    # Deterministic SceneKit geometry audit -- not a fuzzy LLM judgment.
    # repair_controller._downgrade_exhausted_findings reads this to decide
    # whether an exhausted-budget finding may be softened to WARNING: a
    # geometric fact ("this caption overlaps that one") stays BLOCKING no
    # matter how many repair attempts fail to clear it. Only the VLM half
    # of this plugin (_make_vlm_layout_finding) is eligible.
    result["origin"] = "deterministic"
    # Keep both keys for compatibility; mismatch_subtype is the typed subtype
    result["mismatch_subtype"] = subtype
    result["layout_subtype"] = subtype
    result["audit_level"] = level
    result["recorded_kind"] = kind
    result["recorded_problem"] = str(recorded).strip()
    # Extract bbox/safe_zone etc if present in message for repair targeting
    # Preserve original message detail for routing
    return result


def _audit_warnings(record: dict[str, Any]) -> list[Any]:
    warnings = record.get("warnings", [])
    if warnings is None:
        return []
    if isinstance(warnings, (list, tuple)):
        return list(warnings)
    return [warnings]


DEFAULT_LAYOUT_MODEL = "gemini-3.7-flash"
MAX_CODE_CHARS = 24000

#: Bump when the *contract* of a replayed verdict changes (e.g. a finding's
#: meaning, not its wording -- the prompt text is already part of the key).
VLM_CACHE_VERSION = 1

# See verifier_semantic's DEFAULT_VERIFIER_WORKERS for the rationale: each
# scene's VLM layout review is an independent round trip, previously run
# strictly sequentially across every scene in the programme. Kept at 2 for
# the same measured reason -- three layout workers racing the semantic
# verifier's workers turned a shared per-minute free-tier bucket into ~200 s
# of rate-limit rotations per build.
DEFAULT_VERIFIER_WORKERS = 2


def _ensure_keys() -> list[str]:
    try:
        if hasattr(llm, "keys"):
            keys = llm.keys()
        else:
            provider = (
                llm.active_provider()
                if hasattr(llm, "active_provider")
                else None
            )
            key_env = provider.key_env if provider else "GEMINI_API_KEY"
            primary = os.environ.get(key_env, "").strip()
            keys = [primary] if primary else []
    except (SystemExit, Exception):
        keys = []
    return [str(k).strip() for k in keys if str(k).strip()]


def _model_name() -> str:
    if hasattr(llm, "model_chain"):
        try:
            models = llm.model_chain("P2R_SCENE_MODEL", DEFAULT_LAYOUT_MODEL)
            if models:
                return str(models[0])
        except Exception:
            pass
    return os.environ.get("P2R_SCENE_MODEL", DEFAULT_LAYOUT_MODEL)


#: How many frames the visual overlap audit samples across a section clip.
#: Env-tunable; 1 restores the single-preview behaviour.
def _audit_frame_count() -> int:
    try:
        raw = int(os.environ.get("P2R_LAYOUT_AUDIT_FRAMES", "4") or 4)
    except (TypeError, ValueError):
        return 4
    return max(1, min(raw, 8))


def _changed_pixels(first: Path, second: Path) -> int | None:
    """Pixels that differ meaningfully between two frames, or None."""

    try:
        from PIL import Image, ImageChops
    except Exception:
        return None

    try:
        a = Image.open(first).convert("L")
        b = Image.open(second).convert("L")
        if a.size != b.size:
            return None
        diff = ImageChops.difference(a, b)
        return sum(1 for value in diff.getdata() if value > 24)
    except Exception:
        return None


def _settled_time(clip: Path, when: float, tmp: Path) -> float | None:
    """The first still moment at or after ``when``, or None if none is still.

    The comparison counts changed pixels rather than averaging over the frame:
    an average hides the exact case that matters here -- a small label being
    ``Write``-n changes a few hundred pixels, so the mean stays tiny and a
    mid-draw label is judged still. That flaw in the standalone audit tool is
    what put a half-drawn "Ctrl + K" into lesson 23's strip, and the same
    sampling feeds the layout critic.

    Returning None rather than the requested moment matters: a frame that is
    still moving is the one thing the critic must not judge, because a
    half-drawn label looks exactly like a collision and a collision buys a
    repair. When the walk finds nothing still, the caller drops that frame --
    the caller's own preview frame is the scene's last moment, which is still
    by construction, so a verdict is never lost.
    """

    import subprocess

    a, b = tmp / "_settle0.png", tmp / "_settle1.png"

    offset = 0.0
    while offset <= 4.2:
        candidate = when + offset
        captured = True

        for dest, at in ((a, candidate), (b, candidate + 1.0)):
            subprocess.run(
                ["ffmpeg", "-v", "error", "-y", "-ss", f"{at:.2f}",
                 "-i", str(clip), "-frames:v", "1", "-vf", "scale=160:-1",
                 str(dest)],
                capture_output=True,
            )
            if not dest.is_file():
                captured = False
                break

        if captured:
            changed = _changed_pixels(a, b)
            # A static frame differs only by codec noise.
            if changed is not None and changed <= 8:
                return candidate

        offset += 0.6

    return None


def _audit_strip_b64(clip: Path, count: int) -> str | None:
    """One image holding `count` frames sampled across the rendered clip.

    A single preview frame is the *last* moment of a scene, which is the least
    likely place for a collision: an overlap usually exists while two labels
    are both on screen, mid-beat. Measured on lesson 06, a four-frame strip
    caught "MOTHERBOARD PCB" printed straight over "SYSTEM BUS TRACES" and a
    second collision in another section -- both of which the single-frame
    review had passed, and one of which had cost fourteen repair cycles.

    Returns base64 PNG, or None when the strip cannot be built (no clip, no
    ffmpeg, no Pillow) so the caller can fall back to the preview frame.
    """

    try:
        import subprocess
        import tempfile

        from PIL import Image, ImageDraw
    except Exception:
        return None

    try:
        if not clip or not Path(clip).is_file():
            return None

        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", str(clip)],
            capture_output=True, text=True,
        )
        duration = float((probe.stdout or "0").strip() or 0)
    except Exception:
        return None

    if duration <= 0:
        return None

    frames: list[Any] = []

    try:
        with tempfile.TemporaryDirectory(prefix="p2r-audit-") as tmp:
            for index in range(count):
                # Spread across the beat, avoiding the first and last frames
                # where a scene is typically still fading.
                fraction = (index + 1) / (count + 1)
                when = duration * fraction
                # Then walk forward to a moment that is actually still. A
                # half-drawn label looks exactly like a collision, and the
                # critic cannot tell the difference -- it reports one, the
                # repair loop spends a regeneration on it, and the "defect"
                # is gone by the next frame. Three false positives were found
                # this way by hand (a text still being Written, a badge
                # mid-move), and lesson 23's audit strip carried a half-drawn
                # "Ctrl + K". Verifying a settled frame costs one extra
                # extraction and saves the whole cycle.
                when = _settled_time(clip, when, Path(tmp))
                if when is None:
                    # Nothing still in this stretch: drop the frame rather
                    # than judge a moving picture. The caller falls back to
                    # the preview frame -- the scene's last moment, still by
                    # construction -- so a verdict is still reached.
                    continue
                png = Path(tmp) / f"f{index}.png"
                subprocess.run(
                    ["ffmpeg", "-v", "error", "-y", "-ss",
                     f"{when:.2f}", "-i", str(clip),
                     "-frames:v", "1", "-vf", "scale=640:-1", str(png)],
                    capture_output=True,
                )
                if png.is_file():
                    frames.append(Image.open(png).convert("RGB").copy())
    except Exception:
        return None

    if not frames:
        return None

    try:
        width = max(frame.width for frame in frames)
        height = max(frame.height for frame in frames)
        strip = Image.new("RGB", (width * len(frames), height + 22), (10, 10, 10))
        draw = ImageDraw.Draw(strip)

        for index, frame in enumerate(frames):
            x = index * width
            strip.paste(frame, (x, 22))
            draw.text((x + 6, 6), f"frame {index + 1}/{len(frames)}", fill=(255, 220, 120))

        buffer = io.BytesIO()
        strip.save(buffer, format="PNG")
        return base64.b64encode(buffer.getvalue()).decode("ascii")
    except Exception:
        return None


def _audit_image_b64(context: SceneContext, stem: str, preview: Path) -> str | None:
    """The audit image for one stem: a sampled strip, else the preview frame."""

    count = _audit_frame_count()

    if count > 1:
        clip = None

        try:
            artifact = context.render_artifacts.get(stem)
            clip = getattr(artifact, "clip", None)
        except Exception:
            clip = None

        strip = _audit_strip_b64(clip, count)

        if strip:
            return strip

    try:
        return base64.b64encode(Path(preview).read_bytes()).decode("ascii")
    except OSError:
        return None


def _preview_path(context: SceneContext, stem: str) -> Path:
    try:
        from ...preview import preview_path_for

        return preview_path_for(context, stem)
    except Exception:
        return context.project_dir / "build" / "manim" / "previews" / f"Scene{stem}.png"


def _preview_is_fresh(preview: Path, source: Path) -> bool:
    try:
        return preview.stat().st_mtime >= source.stat().st_mtime
    except OSError:
        return False


def _check_preview_exists(preview: Path) -> tuple[bool, str]:
    """Robust preview existence/size check per preview helper contract."""
    if not preview.exists():
        return False, f"required preview artifact missing at {preview}"
    try:
        size = preview.stat().st_size
        from ...preview import PREVIEW_MIN_BYTES

        if size < PREVIEW_MIN_BYTES:
            return False, f"preview file too small ({size} bytes) at {preview}"
    except OSError as exc:
        return False, f"preview not readable at {preview}: {exc}"
    return True, ""


#: Below this many characters, a salvaged "reason" is treated as an
#: unusable fragment rather than a real explanation -- see the comment at
#: its use site in _salvage_partial_json_object for the production incident
#: that motivated this floor.
_MIN_SALVAGED_REASON_LENGTH = 20


def _salvage_partial_json_object(text: str) -> dict[str, Any] | None:
    """Recover structured fail/pass results from truncated LLM JSON.

    Some model responses are almost-valid JSON but end mid-string, usually in the
    final ``fix`` field. Those payloads still contain enough information to
    classify the scene as a real layout fail rather than a spurious
    ``VERIFICATION_UNAVAILABLE`` result.
    """
    if not isinstance(text, str):
        return None
    lowered = text.lower()
    if '"status"' not in lowered:
        return None

    def _decode(value: str) -> str:
        try:
            return bytes(value, "utf-8").decode("unicode_escape")
        except Exception:
            return value

    obj: dict[str, Any] = {}
    for key in ("status", "reason", "fix"):
        match = re.search(rf'"{key}"\s*:\s*"((?:\\.|[^"\\])*)', text, flags=re.DOTALL)
        if match:
            obj[key] = _decode(match.group(1)).rstrip("\n")
    for key in ("violations", "evidence"):
        match = re.search(rf'"{key}"\s*:\s*\[(.*?)(?:\]\s*(?:,|\}})|\]\s*$)', text, flags=re.DOTALL)
        if match:
            items: list[str] = []
            for item in re.findall(r'"((?:\\.|[^"\\])*)"', match.group(1), flags=re.DOTALL):
                items.append(_decode(item))
            if items:
                obj[key] = items

    status = str(obj.get("status", "")).strip().lower()
    reason = str(obj.get("reason", "")).strip()
    # A response can be cut off (finish_reason=length under model/quota
    # pressure) almost immediately after opening the "reason" string --
    # confirmed in production: a real run salvaged reason="The" (3 chars)
    # from a truncated response and reported it as a genuine, actionable
    # BLOCKING layout_violation finding. `not reason` only rejects an
    # *empty* string, not a useless one-word fragment; require enough
    # length to plausibly be a real explanation, matching this module's own
    # "recover a real fail, don't fabricate a confident one from garbage"
    # docstring above -- both existing regression-test fixtures (real
    # truncated-but-substantive payloads) are 70+ characters, well clear of
    # this floor.
    if status not in {"pass", "fail"} or len(reason) < _MIN_SALVAGED_REASON_LENGTH:
        return None
    normalized = {"status": status, "reason": reason}
    for key in ("violations", "evidence", "fix"):
        if key in obj:
            normalized[key] = obj[key]
    return normalized


def _extract_json(content: str) -> dict[str, Any] | None:
    if not isinstance(content, str):
        return None
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text).strip()
    try:
        v = json.loads(text, strict=False)
        return v if isinstance(v, dict) else None
    except json.JSONDecodeError:
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        pass
    else:
        try:
            v = json.loads(text[start:end+1], strict=False)
            return v if isinstance(v, dict) else None
        except json.JSONDecodeError:
            pass
    return _salvage_partial_json_object(text)


def _normalize_result(result: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(result, dict):
        return None
    status = str(result.get("status", "")).strip().lower()
    if status not in {"pass", "fail"}:
        return None
    reason = str(result.get("reason", "")).strip()
    normalized = {"status": status, "reason": reason}
    for k in ("violations", "evidence", "severity", "confidence", "fix"):
        if k in result:
            normalized[k] = result[k]
    return normalized


def _zone_rules() -> str:
    """The layout contract in the scene's own Manim coordinates.

    This prompt used to quote the retired SceneKit 16x9 grid ("caption y
    0.4-1.3, safe x 0.4-15.6") beside Manim code that places things at
    +-7 / +-4, so the reviewer judged positions against the wrong frame.
    """
    from ...layout_zones import MANIM_SAFE_MARGIN_X, manim_zones

    z = manim_zones()
    sx = 14.222 / 2 - MANIM_SAFE_MARGIN_X
    return "\n".join([
        f"- Everything stays inside the safe area: x {-sx:.2f}..{sx:.2f}, y {z['safe'][0]:.2f}..{z['safe'][1]:.2f}",
        f"- Title band y {z['title'][0]:.2f}..{z['title'][1]:.2f}: only the title lives there",
        f"- Content band y {z['content'][0]:.2f}..{z['content'][1]:.2f}: diagrams, labels, code",
        f"- Bottom band y {z['caption'][0]:.2f}..{z['caption'][1]:.2f} is reserved for captions: no content may intrude",
        "- No text overlapping other text, and no arrow/line crossing a label",
        "- No text overflowing or crossing the border of its box/panel",
        "- Text legible: enough contrast with the background, not tiny",
    ])


def _build_layout_prompt(entry, code: str, *, has_preview: bool,
                         frames: int = 1) -> str:
    if not has_preview:
        visual_instruction = (
            "No preview frame is available. Restrict judgement to code and layout zones."
        )
    elif frames > 1:
        visual_instruction = (
            f"{frames} frames sampled across this section are attached side by "
            "side, in time order, each labelled. Evaluate them for layout only: "
            "overlap, clipping, caption crowding, text overflow, safe-margin "
            "violations. An overlap that exists in ANY frame is a defect even "
            "if the later frames are clean -- that is the whole reason more than "
            "one frame is sent. For every collision, name the EXACT on-screen "
            "text strings that collide, and quote them."
        )
    else:
        visual_instruction = (
            "A preview frame is attached. Evaluate it for layout only: "
            "overlap, clipping, caption crowding, text overflow, safe-margin violations."
        )
    return f"""
You are a strict layout reviewer for educational videos.

SCENE: {entry.stem}
TITLE: {entry.title}
ANIM BRIEF: {entry.anim}
NARRATION: {entry.narration_text}
CODE:
```python
{code}
```
{visual_instruction}

Evaluate ONLY layout. Coordinates are Manim units (origin at centre):
{_zone_rules()}

Return ONLY JSON:
{{
  "status": "pass" | "fail",
  "lines": [<REQUIRED when status is fail: 1-based line numbers in CODE that place or size the objects named in the violation>],
  "reason": "evidence-based explanation",
  "violations": ["concise violation"],
  "evidence": ["code/visual evidence"],
  "fix": "concrete correction (move caption, increase gap, reduce font)"
}}

"lines" is not optional when you report a failure. Name at most the two lines
that position or size the offending objects -- the `Text(...)`/
`.move_to(...)`/`.scale...` call for the labels that collide, not the whole
block and not the class header. Measured on real scenes, this field is not
filled in unless it is asked for first and marked required. These lines patch
exactly that region instead of regenerating the scene, so a wrong line is
worse than an empty list: if you truly cannot point at a line, return [].
""".strip()[:50000]


def _layout_subtype_from_result(result: dict[str, Any]) -> str:
    text = " ".join([
        str(result.get("reason", "")),
        " ".join(str(v) for v in result.get("violations", []) if isinstance(v, str)),
        str(result.get("fix", "")),
    ]).lower()
    if "caption" in text and ("overlap" in text or "collision" in text):
        return LayoutSubtype.CAPTION_COLLISION.value
    if "caption" in text and ("zone" in text or "outside" in text):
        return LayoutSubtype.CAPTION_COLLISION.value
    if "overflow" in text or "multiline" in text:
        return LayoutSubtype.TEXT_OVERFLOW.value
    if "crowd" in text:
        return LayoutSubtype.CROWDING.value
    if "overlap" in text:
        return LayoutSubtype.OVERLAP.value
    if "offframe" in text or "off frame" in text or "outside" in text:
        return LayoutSubtype.OUT_OF_BOUNDS.value
    if "margin" in text:
        return LayoutSubtype.NEAR_SAFE_MARGIN.value
    return LayoutSubtype.CROWDING.value


#: Words that describe *any* part of a frame, so a violation containing one
#: says nothing about which object is at fault. A literal matching only on
#: these must not be treated as identified.
_GENERIC_LAYOUT_WORDS = frozenset({
    "panel", "title", "label", "caption", "text", "box", "group", "line",
    "arrow", "shape", "frame", "screen", "bottom", "top", "left", "right",
    "overlap", "overlaps", "collision", "crowding", "margin", "zone",
    "severe", "inside", "outside", "annotation",
})


def _quoted_names(prose: str) -> list[str]:
    """Phrases the violation puts in quotes -- the strongest naming signal.

    A live layout finding read: "The curved arrow ... collides directly with
    the 'CPU CORE CONTROL ROOM' text label".  A critic that quotes a name has
    told us exactly which object it means, and that is worth more than any
    word overlap: the first version of this resolver matched the *caption*
    "Inside the Chip: A Central Control Room" on the shared words "control
    room" and pointed the patcher at a one-line region that could not possibly
    fix the collision.
    """

    return [q.strip().lower() for q in re.findall(
        r"""['"`\u2018\u2019\u201c\u201d]([^'"`\u2018\u2019\u201c\u201d]{3,})['"`\u2018\u2019\u201c\u201d]""",
        prose)]


def _line_from_named_objects(result: dict[str, Any], code: str) -> int | None:
    """Find the source line that draws an object the violation names.

    The model is asked which lines are at fault, but on real scenes it
    reported e.g. "Text-on-text overlap inside the Control Unit (CU) panel"
    and returned no lines at all -- so the location cannot depend on its
    compliance.

    Resolution is deterministic and ordered by confidence: a quoted name
    first, then the strongest word-run overlap rather than the earliest one.
    Both matter -- taking the first overlap is what pointed a real repair at a
    caption instead of the label the critic actually named.

    A violation that names nothing recognisable yields None, which falls back
    to the full regeneration that happens today.
    """

    def words(text: str) -> list[str]:
        return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) >= 2]

    prose = " ".join(
        str(result.get(key) or "") if not isinstance(result.get(key), list)
        else " ".join(str(v) for v in result.get(key) or [])
        for key in ("reason", "violations", "evidence", "fix")
    ).lower()
    if not prose.strip() or not code:
        return None

    literals = [(number, literal)
                for number, line in enumerate(code.splitlines(), 1)
                for literal in re.findall(r"""Text\(\s*["']([^"']{4,})["']""", line)]
    if not literals:
        return None

    # 1. A quoted name is an explicit identification.
    quoted = _quoted_names(prose)
    for name in quoted:
        for number, literal in literals:
            if literal.strip().lower() == name:
                return number
    for name in quoted:
        if len(name) < 5:
            continue
        for number, literal in literals:
            if name in literal.strip().lower():
                return number

    # 2. Otherwise the strongest overlap wins -- not the earliest, which is
    #    how "control room" in a caption beat the label that shared it.
    prose_words = set(words(prose))
    prose_runs = {" ".join(words(prose)[i:i + size])
                  for size in (2, 3, 4)
                  for i in range(len(words(prose)) - size + 1)}

    best: tuple[tuple[int, int], int] | None = None
    for number, literal in literals:
        lowered = literal.strip().lower()
        if lowered in prose:
            best = ((99, len(lowered)), number)
            break
        literal_words = words(literal)
        score = (0, 0)
        for size in (4, 3, 2):
            for i in range(len(literal_words) - size + 1):
                run = literal_words[i:i + size]
                if not any(len(w) >= 4 for w in run):
                    continue
                if " ".join(run) in prose_runs and all(w in prose_words for w in run):
                    score = max(score, (size, len("".join(run))))
        if score[0] > 0 and (best is None or score > best[0]):
            best = (score, number)
    if best is not None:
        return best[1]

    # 3. Last resort: one distinctive word, never frame vocabulary.
    for number, literal in literals:
        literal_words = words(literal)
        if len(literal_words) > 3:
            continue
        for word in literal_words:
            if (len(word) >= 5 and word in prose_words
                    and word not in _GENERIC_LAYOUT_WORDS):
                return number
    return None


def _offending_line(result: dict[str, Any], code: str) -> int | None:
    """The most plausible source line for a violation, or None.

    Prefers the model's own answer when it gave a usable one, then falls back
    to resolving the objects the violation names.  Anything outside the module,
    or not a positive integer, is discarded rather than passed to a region
    patch that would then edit the wrong place.  Returning None is the safe
    answer -- the repair falls back to regenerating the scene, which is what
    happens today.
    """

    raw = result.get("lines")
    total = len(code.splitlines()) if code else 0
    if isinstance(raw, (list, tuple)):
        if not total:
            return None
        for value in raw:
            try:
                line = int(str(value).strip())
            except (TypeError, ValueError):
                continue
            if 1 <= line <= total:
                return line
    return _line_from_named_objects(result, code)


def _make_vlm_layout_finding(*, stem: str, result: dict[str, Any], gate: bool,
                             code: str = "") -> dict[str, Any]:
    reason = result.get("reason", "Layout violation detected by VLM.")
    subtype = _layout_subtype_from_result(result)
    severity = Severity.BLOCKING if gate else Severity.WARNING
    # near margin should be warning even via VLM
    if subtype == LayoutSubtype.NEAR_SAFE_MARGIN.value:
        severity = Severity.WARNING
    finding = Finding(
        finding_id=next_finding_id("layout"),
        scene_id=stem,
        category=Category.LAYOUT,
        severity=severity,
        message=str(reason),
    ).as_check_result()
    finding["finding_type"] = "layout_violation"
    # A VLM judgment, not a geometric fact -- eligible for the same
    # exhausted-budget downgrade verifier_semantic already gets. See the
    # matching comment in _finding_for (the deterministic path, which is
    # deliberately NOT eligible).
    finding["origin"] = "vlm"
    finding["mismatch_subtype"] = subtype
    finding["layout_subtype"] = subtype
    for k in ("violations", "evidence", "fix"):
        if k in result:
            finding[k] = result[k]

    # A located violation can be patched in place; an unlocated one forces a
    # full regeneration of a scene that is otherwise correct.  That difference
    # is the whole reason the layout loop spends its budget failing: measured
    # on two consecutive lessons here, most repairs were rejected as
    # regressions or made no progress, and each rejection cost a full codegen.
    line = _offending_line(result, code)
    if line is not None:
        finding["location"] = {"file": f"scene_{stem}.py", "line": line}

    return finding



#: Sentinel: the VLM layout review did not run for this scene (no preview).
_NOT_REVIEWED: dict = {"_not_reviewed": True}

class VerifierLayoutPlugin(Plugin):
    """Deterministic + VLM layout verifier."""

    name = "verifier_layout"

    def declare_dependencies(self) -> list[str]:
        return ["render_artifacts", "code_artifacts", "scene_plan"]

    def declare_effects(self) -> list[str]:
        return ["check_results"]

    def run(self, context: SceneContext) -> SceneContext:
        findings: list[dict[str, Any]] = []
        gate = self.is_gate()
        stems_with_blocking: set[str] = set()

        # Phase 1: deterministic audit from render artifacts
        for stem, artifact in context.render_artifacts.items():
            record = getattr(artifact, "audit", None)
            if record is None:
                from ...finding import verification_unavailable

                findings.append(
                    verification_unavailable(
                        verifier=self.name,
                        stem=stem,
                        reason="required preview artifact missing -- no layout audit recorded for this scene",
                        category=Category.LAYOUT,
                    )
                )
                stems_with_blocking.add(stem)
                continue
            if not isinstance(record, dict):
                findings.append({
                    "status": "fail",
                    "stem": stem,
                    "finding_type": "layout_audit_invalid",
                    "category": Category.LAYOUT.value,
                    "detail": "RenderArtifact.audit is not a dictionary.",
                    "verifier": self.name,
                    "verifier_state": "VERIFICATION_UNAVAILABLE",
                })
                stems_with_blocking.add(stem)
                continue

            status_raw = str(record.get("status") or "").strip().lower()
            warnings = _audit_warnings(record)
            if status_raw == "fail" and not warnings:
                warnings = [record.get("detail", "Layout audit reported FAIL.")]
            stem_had_warnings = bool(warnings)
            blocking_here = 0

            if warnings:
                for warning in warnings:
                    text = str(warning)
                    level, kind, msg = _parse_recorded(text)
                    # Filter: only layout kinds; skip non-layout audit kinds that are not layout (but most are layout)
                    layout_kinds = {"tiny", "caption_collision", "unsafe_margin", "text_overflow", "title_collision", "near_safe_margin", "overlap", "blank", "offframe", "crowding", "crowded"}
                    if kind not in layout_kinds and kind != "unknown":
                        continue
                    if kind == "unknown":
                        low = text.lower()
                        if not any(kw in low for kw in ("caption", "overlap", "offframe", "crowd", "margin", "overflow", "zone", "bbox", "safe")):
                            continue
                    finding = _finding_for(stem, warning, gate=gate)
                    findings.append(finding)
                    if finding.get("severity") == Severity.BLOCKING.value or finding.get("status") == "fail":
                        blocking_here += 1
                if blocking_here > 0:
                    stems_with_blocking.add(stem)
                # If warnings existed but none were blocking, we still don't emit extra pass
                if stem_had_warnings and blocking_here == 0:
                    # warnings were all warnings -> continue without adding pass
                    continue
                if stem_had_warnings and blocking_here > 0:
                    continue
                # If warnings existed and were blocking, we already added
            # No warnings path
            if status_raw == "warn" and not stem_had_warnings:
                findings.append({
                    "status": "warn",
                    "stem": stem,
                    "finding_type": "layout_audit_warning",
                    "category": Category.LAYOUT.value,
                    "detail": "Layout audit returned WARN without structured warning list.",
                })
                continue
            if status_raw == "fail" and not stem_had_warnings:
                findings.append({
                    "status": "fail",
                    "stem": stem,
                    "finding_type": "layout_violation",
                    "category": Category.LAYOUT.value,
                    "detail": "Layout audit reported FAIL.",
                })
                stems_with_blocking.add(stem)
                continue
            if stem_had_warnings:
                continue
            # Clean
            still_count = record.get("stills", 0)
            unit = record.get("unit", "stills")
            findings.append({
                "status": "pass",
                "stem": stem,
                "finding_type": "layout_audit",
                "category": Category.LAYOUT.value,
                "detail": f"{still_count} {unit} clean (layout)",
            })

        # Phase 1b: measured geometry. The generator keeps a scene whose
        # overlaps survive its retries ("keeping the scene as-is"), and the
        # VLM review below only runs with a fresh preview and a working
        # provider -- so a persistent, viewer-visible collision used to reach
        # the final video with no finding the repair loop could act on. The
        # probe is deterministic, needs no quota, and names what collides.
        if bool(self.config.get("probe_geometry", True)):
            findings.extend(self._probe_findings(context, gate, stems_with_blocking))

        # Phase 2: VLM layout review for scenes without deterministic blocking (only if preview available and keys exist)
        # This catches semantic-review-discovered crowding that audit might have missed in Manim path
        keys = _ensure_keys()
        # Early exit if no keys: no VLM available
        if keys:
            try:
                from .... import llm as _llm
                _llm.client(keys[0])
            except Exception:
                keys = []

        if keys:
            from ...evidence import sha256_file
            from ...revision_history import last_pass_for_verifier

            candidates = []
            source_hashes: dict[str, str | None] = {}

            for entry in getattr(context, "scene_plan", []) or []:
                stem = str(getattr(entry, "stem", "") or "").strip()
                if not stem or stem in stems_with_blocking:
                    continue
                artifact = context.code_artifacts.get(stem)
                if artifact is None or artifact.path is None or not artifact.path.exists():
                    continue

                # Skip the VLM round trip -- the expensive half of this
                # plugin -- if this exact source already cleanly passed it
                # in a prior process. The deterministic geometry audit
                # above stays unconditional: it's cheap (no LLM call) and
                # its own findings already gate `stems_with_blocking`.
                source_hash = None
                try:
                    source_hash = sha256_file(artifact.path)
                    cached_revision = last_pass_for_verifier(
                        getattr(context, "project_dir", None),
                        stem,
                        self.name,
                        source_hash,
                    )
                except Exception:
                    cached_revision = None

                source_hashes[stem] = source_hash

                if cached_revision is not None:
                    cfg.say(
                        f"section {stem}: {self.name} VLM review cached, "
                        f"skipping (revision {cached_revision} already "
                        "passed with unchanged source)"
                    )
                    continue

                candidates.append((stem, entry, artifact))

            workers = max(
                1,
                cfg.env_int("P2R_VERIFIER_WORKERS", DEFAULT_VERIFIER_WORKERS),
            )

            # Each candidate's VLM review is an independent round trip (own
            # code, own preview); dispatch concurrently rather than one
            # scene at a time, then apply the resulting findings to the
            # shared list back on this thread so nothing here races.
            with ThreadPoolExecutor(max_workers=workers) as pool:
                vlm_results = list(
                    pool.map(
                        lambda c: self._vlm_review_one(
                            context, c[0], c[1], c[2], gate
                        ),
                        candidates,
                    )
                )

            for stem, vlm_finding in vlm_results:
                if vlm_finding is _NOT_REVIEWED:
                    continue
                if vlm_finding is None:
                    # A clean VLM pass -- record it so a future process
                    # restart can skip this scene's VLM round trip too.
                    try:
                        from ... import lineage
                        from ...revision_history import record_clean_pass

                        record_clean_pass(
                            getattr(context, "project_dir", None),
                            stem,
                            lineage.current_revision(context, stem),
                            self.name,
                            source_hashes.get(stem),
                        )
                    except Exception:
                        pass
                    continue
                # Remove any prior pass for this stem (deterministic clean) to avoid duplicate pass
                findings = [f for f in findings if not (str(f.get("stem") or "") == stem and str(f.get("finding_type")) == "layout_audit" and str(f.get("status")) == "pass")]
                findings.append(vlm_finding)

        context.check_results[self.name] = findings
        return context

    def _probe_findings(
        self,
        context: SceneContext,
        gate: bool,
        stems_with_blocking: set[str],
    ) -> list[dict[str, Any]]:
        try:
            from ..renderer_manim.layout_probe import measure_layout_cached as measure_layout
        except Exception:
            return []
        out: list[dict[str, Any]] = []
        for stem in list(context.render_artifacts):
            code = context.code_artifacts.get(stem)
            path = getattr(code, "path", None)
            if path is None or not Path(path).exists() or not str(path).endswith(".py"):
                continue
            try:
                measured = measure_layout(
                    Path(path).read_text(encoding="utf-8"),
                    project_dir=getattr(context, "project_dir", None),
                )
            except Exception:
                continue
            for issue, blocking in measured:
                if not blocking:
                    continue
                out.append({
                    "status": "fail" if gate else "warn",
                    "severity": (Severity.BLOCKING if gate else Severity.WARNING).value,
                    "stem": stem,
                    "finding_type": "layout_violation",
                    "category": Category.LAYOUT.value,
                    "detail": f"MEASURED LAYOUT: {issue}",
                    "verifier": self.name,
                })
                stems_with_blocking.add(stem)
        return out

    def _vlm_review_one(
        self,
        context: SceneContext,
        stem: str,
        entry,
        artifact,
        gate: bool,
    ) -> tuple[str, dict[str, Any] | None]:
        """One scene's VLM layout review; returns (stem, finding-or-None).

        Split out of ``run()`` so independent scenes' LLM round trips can be
        dispatched to a thread pool without any of them mutating shared
        state directly.

        Preview handling is robust and candidate-aware via
        :mod:`prompt2render.harness.preview`. A missing or truncated preview
        after a bounded regeneration attempt becomes
        ``VERIFICATION_UNAVAILABLE`` (BLOCKING) rather than a crash or a
        silent PASS -- the bug that produced
        ``FileNotFoundError: .../previews/Scene01.png`` during re-verification.
        """
        # Candidate-aware preview resolution
        preview = _preview_path(context, stem)
        has_preview = False
        try:
            ok, _ = _check_preview_exists(preview)
            has_preview = ok and _preview_is_fresh(preview, artifact.path)
        except Exception:
            has_preview = False

        repair_context = getattr(context, "repair_context", {}) or {}
        in_repair = stem in repair_context if isinstance(repair_context, dict) else False

        # If no preview and we're not in a repair cycle, there is no VLM to
        # run -- this verifier is supplementary for Manim and the deterministic
        # audit already decided. Do not fabricate a blocking finding here;
        # the deterministic audit's own VERIFICATION_UNAVAILABLE (when its
        # RenderArtifact.audit is missing) is the correct signal for a
        # renderer that never produced any audit at all.
        if not has_preview and not in_repair:
            # Not reviewed is not passed: returning None here used to be
            # recorded (and cached by source hash) as a clean VLM pass, so a
            # scene nobody looked at skipped review on every later run.
            return stem, _NOT_REVIEWED

        # Attempt to ensure a preview exists (candidate-aware). Use the
        # central helper which extracts from the rendered clip if needed.
        if not has_preview:
            try:
                from ...preview import ensure_preview

                ensured, diag = ensure_preview(context, stem)
                if ensured is not None and ensured.exists():
                    preview = ensured
                    has_preview = _preview_is_fresh(preview, artifact.path) if artifact.path else True
                    # Still verify size
                    ok, _ = _check_preview_exists(preview)
                    has_preview = ok and has_preview
                else:
                    # Preview could not be ensured -- this is a verification
                    # infrastructure failure, not a layout defect.
                    from ...finding import verification_unavailable, Category

                    if gate:
                        return stem, verification_unavailable(
                            verifier=self.name,
                            stem=stem,
                            reason=f"required preview artifact missing -- could not ensure preview for layout verification: {diag}",
                            category=Category.LAYOUT,
                        )
                    return stem, None
            except Exception as exc:
                from ...finding import verification_unavailable, Category

                if gate:
                    return stem, verification_unavailable(
                        verifier=self.name,
                        stem=stem,
                        reason=f"required preview artifact missing -- {exc}",
                        category=Category.LAYOUT,
                    )
                return stem, None

        try:
            code = artifact.path.read_text(encoding="utf-8")
        except Exception as exc:
            from ...finding import verification_unavailable, Category

            return stem, verification_unavailable(
                verifier=self.name,
                stem=stem,
                reason=f"could not read scene source for layout verification: {exc}",
                category=Category.LAYOUT,
            )

        if len(code) > MAX_CODE_CHARS:
            code = code[:MAX_CODE_CHARS] + "\n\n# [CODE TRUNCATED FOR REVIEW]\n"

        # Deterministic preview filename, size-verified, race-safe
        image_b64 = None
        if has_preview:
            try:
                # Re-check existence/size immediately before read to avoid
                # TOCTOU race that previously produced FileNotFoundError
                ok, diag = _check_preview_exists(preview)
                if not ok:
                    from ...finding import verification_unavailable, Category

                    if gate:
                        return stem, verification_unavailable(
                            verifier=self.name,
                            stem=stem,
                            reason=f"required preview artifact missing: {diag}",
                            category=Category.LAYOUT,
                        )
                    return stem, None
                # Sampled strip when a clip is available: the critic needs the
                # moments where two labels are both on screen, not only the
                # scene's final frame.
                image_b64 = _audit_image_b64(context, stem, preview)
            except (OSError, FileNotFoundError) as exc:
                from ...finding import verification_unavailable, Category

                if gate:
                    return stem, verification_unavailable(
                        verifier=self.name,
                        stem=stem,
                        reason=f"required preview artifact missing: {exc}",
                        category=Category.LAYOUT,
                    )
                return stem, None

        prompt = _build_layout_prompt(
            entry, code, has_preview=has_preview,
            frames=_audit_frame_count() if image_b64 and has_preview else 1,
        )
        model = _model_name()
        try:
            from ...model_routing import effective_model_env

            layout_model_env = effective_model_env("verifier")
        except Exception:
            layout_model_env = "P2R_SCENE_MODEL"

        # Exact-input cache. A build revisits this verifier at every stage,
        # and a scene that was not regenerated in between has the same code,
        # the same sampled frames and the same model -- a re-review can only
        # reproduce the same verdict, after paying the same quota wait.
        # Everything that shapes the answer is in the key: rubric text
        # (prompt), pixels (image), model/provider, gate severity and code
        # (source_hash, also inside the prompt). Only definitive pass/fail
        # verdicts are stored; infrastructure failures stay uncached so the
        # retry path is unchanged.
        from ... import verifier_cache
        from ...evidence import sha256_file as _sha256_file

        try:
            source_hash = _sha256_file(artifact.path)
        except Exception:
            source_hash = None

        try:
            preview_hash = _sha256_file(preview) if has_preview else None
        except Exception:
            preview_hash = None

        cache_key = verifier_cache.make_key(
            "verifier_layout",
            VLM_CACHE_VERSION,
            bool(gate),
            model,
            layout_model_env,
            source_hash or "",
            preview_hash or "",
            verifier_cache.make_key(prompt),
            verifier_cache.make_key(image_b64 or ""),
            _audit_frame_count(),
        )

        cached = verifier_cache.load(
            getattr(context, "project_dir", None),
            "verifier_layout_vlm",
            cache_key,
        )

        if isinstance(cached, dict) and isinstance(cached.get("result"), dict):
            cached_result = cached["result"]
            cached_status = str(cached_result.get("status") or "")
            if cached_status == "fail":
                return stem, _make_vlm_layout_finding(
                    stem=stem, result=cached_result, gate=gate, code=code
                )
            if cached_status == "pass":
                return stem, None

        # A single malformed/truncated response used to become a hard
        # BLOCKING VERIFICATION_UNAVAILABLE on the very first try -- no
        # retry at all, unlike verifier_semantic's identical critic call
        # (see its "one silent retry" comment). That asymmetry is the
        # likely cause of verifier_layout repair cycles burning budget on
        # a one-off API hiccup: every blip immediately became a repair
        # trigger instead of getting the same second chance verifier_semantic
        # already gives its own critic. Mirror that pattern here.
        for attempt in (1, 2):
            try:
                content = llm.complete(
                    prompt,
                    # See verifier_semantic's identical comment: hidden
                    # reasoning tokens count against this cap ahead of the
                    # visible JSON, and 800 left almost nothing for it.
                    max_tokens=1600,
                    model_env=layout_model_env,
                    default_model=model,
                    label="layout",
                    image_base64=image_b64,
                    json_object=True,
                )
                # Robust structured-output handling: strict JSON, bounded repair
                parsed = _extract_json(str(content or ""))
                # Attempt a single normalization/repair pass for truncated JSON
                result = _normalize_result(parsed)
                if result is None and parsed is not None:
                    # Try to repair common truncations (missing closing brace)
                    try:
                        # Bounded repair: if the raw content looked like a
                        # JSON prefix, try adding missing braces (at most
                        # once)
                        raw = str(content or "").strip()
                        if raw.count("{") > raw.count("}"):
                            repaired = raw + "}" * (raw.count("{") - raw.count("}"))
                            result = _normalize_result(_extract_json(repaired))
                    except Exception:
                        result = None

                if result is not None:
                    break

                if attempt == 2:
                    from ...finding import verification_unavailable, Category

                    raw = (str(content)[:400] if content else "")
                    f = verification_unavailable(
                        verifier=self.name,
                        stem=stem,
                        reason=(
                            "Layout critic returned invalid structured "
                            f"output twice; verification unavailable. "
                            f"Raw (truncated): {raw!r}"
                        ),
                        category=Category.LAYOUT,
                    )
                    # Same rationale as verifier_semantic: a critic that
                    # cannot produce parseable JSON twice in a row is an
                    # infrastructure failure, not evidence the scene's
                    # layout is actually broken -- do not hard-block on it.
                    f["severity"] = "WARNING"
                    return stem, f

                cfg.warn(
                    f"Layout critic got malformed output for {stem}; "
                    "retrying once"
                )
                continue

            except Exception as exc:
                if attempt == 2:
                    from ...finding import verification_unavailable, Category

                    cfg.warn(f"Layout VLM verification failed for {stem}: {exc}")
                    f = verification_unavailable(
                        verifier=self.name,
                        stem=stem,
                        reason=f"Layout VLM verification failed: {exc}",
                        category=Category.LAYOUT,
                    )
                    f["severity"] = "WARNING"
                    return stem, f

                cfg.warn(
                    f"Layout VLM verification transiently failed for "
                    f"{stem}: {exc}; retrying once"
                )
                continue

        if result.get("status") == "unavailable":
            from ...finding import verification_unavailable, Category

            return stem, verification_unavailable(
                verifier=self.name,
                stem=stem,
                reason=result.get("reason", "layout verification unavailable"),
                category=Category.LAYOUT,
            )

        if result["status"] == "fail":
            finding = _make_vlm_layout_finding(
                stem=stem, result=result, gate=gate, code=code
            )
            verifier_cache.store(
                getattr(context, "project_dir", None),
                "verifier_layout_vlm",
                cache_key,
                {"result": result},
            )
            return stem, finding

        verifier_cache.store(
            getattr(context, "project_dir", None),
            "verifier_layout_vlm",
            cache_key,
            {"result": result},
        )
        return stem, None

    def _default_gate(self) -> bool:
        return True
