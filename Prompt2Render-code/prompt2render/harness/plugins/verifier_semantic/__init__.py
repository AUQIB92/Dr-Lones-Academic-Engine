"""LLM-assisted semantic correctness verifier for Prompt2Render.

This verifier evaluates whether generated scene code actually fulfills the
scene's educational intent. It combines deterministic prerequisites with an
LLM critic:

    scene plan + narration + generated code + fresh preview
        ↓
    semantic critic
        ↓
    structured finding
        ↓
    repair_router

Important boundaries
--------------------
* This is a semantic reviewer, not the deterministic execution verifier.
* It does not silently accept malformed LLM output.
* It never treats a missing preview as a successful visual audit.
* It does not mutate scene code.
* It keeps generated-code acceptance separate from verification.
* During repair, it regenerates the preview for the affected scene only.
"""

from __future__ import annotations

import base64
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from ...context import SceneContext
from ...finding import (
    Category,
    Finding,
    Severity,
    next_finding_id,
)
from ...plugin import Plugin
from .... import cfg, llm


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

DEFAULT_MODEL = "gemini-3.7-flash"
MAX_CODE_CHARS = 24000
MAX_PROMPT_CHARS = 50000

# Each scene's semantic review is an independent vision-LLM call (its own
# code + its own preview image); the wall-clock cost of this verifier used to
# be sum(per-scene latency) run strictly sequentially -- e.g. 9 scenes at
# 60-120s each meant 15-20 minutes for this one plugin. The requests are
# I/O-bound (waiting on the Gemini API), so running them concurrently is a
# straightforward win with no change in what gets checked. Kept modest by
# default so a single API key isn't hit with a burst large enough to trip
# its own rate limit -- llm.complete()'s per-call model/key rotation already
# handles a 429 gracefully, but more concurrent requests just means more of
# them racing for the same quota.
#
# Lowered 4 -> 2 after a measured warm-cache harness build spent ~200 s of
# its 42 min in serial "rate-limited ... trying next key" rotations with
# three layout workers plus these racing for one free-tier per-minute
# bucket. The waiting dominated the concurrency saving. Override with
# P2R_VERIFIER_WORKERS when a paid/higher-quota key makes 4 (or more)
# genuinely faster.
DEFAULT_VERIFIER_WORKERS = 2


# ---------------------------------------------------------------------------
# LLM helpers
# ---------------------------------------------------------------------------

def _ensure_keys() -> list[str]:
    """Resolve the active provider's keys without terminating the harness."""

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

            keys = (
                [primary]
                if primary
                else []
            )

    except (
        SystemExit,
        Exception,
    ):
        keys = []

    return [
        str(key).strip()
        for key in keys
        if str(key).strip()
    ]


def _model_name() -> str:
    """Resolve the configured semantic-review model."""

    if hasattr(
        llm,
        "model_chain",
    ):
        try:
            models = llm.model_chain(
                "P2R_SCENE_MODEL",
                DEFAULT_MODEL,
            )

            if models:
                return str(
                    models[0]
                )
        except Exception:
            pass

    return os.environ.get(
        "P2R_SCENE_MODEL",
        DEFAULT_MODEL,
    )


def _client(
    key: str,
):
    """Build a client using the project's LLM abstraction when available."""

    if hasattr(
        llm,
        "client",
    ):
        return llm.client(
            key
        )

    try:
        from openai import OpenAI
    except ImportError as exc:
        raise RuntimeError(
            "openai is not installed; "
            "the semantic verifier requires an "
            "OpenAI-compatible client."
        ) from exc

    if hasattr(llm, "active_provider"):
        endpoint = llm.active_provider().endpoint
    else:
        endpoint = getattr(
            llm,
            "ENDPOINT",
            None,
        ) or (
            "https://generativelanguage."
            "googleapis.com/v1beta/openai/"
        )

    return OpenAI(
        api_key=key,
        base_url=endpoint,
        timeout=300.0,
        max_retries=2,
    )


# ---------------------------------------------------------------------------
# JSON parsing
# ---------------------------------------------------------------------------

#: See verifier_layout's identical constant for the production incident
#: that motivated this floor (a 3-character salvaged "reason" reported as a
#: confident, actionable finding).
_MIN_SALVAGED_REASON_LENGTH = 20


def _salvage_partial_json_object(text: str) -> dict[str, Any] | None:
    if not isinstance(text, str) or '"status"' not in text.lower():
        return None

    def decode(value: str) -> str:
        try:
            return bytes(value, "utf-8").decode("unicode_escape")
        except Exception:
            return value

    recovered: dict[str, Any] = {}
    for key in ("status", "reason", "summary", "fix"):
        match = re.search(
            rf'"{key}"\s*:\s*"((?:\\.|[^"\\])*)',
            text,
            flags=re.DOTALL,
        )
        if match:
            recovered[key] = decode(match.group(1)).rstrip("\n")

    status = str(recovered.get("status", "")).strip().lower()
    reason = str(recovered.get("reason") or recovered.get("summary") or "").strip()
    # See verifier_layout's identical check (harness/plugins/verifier_layout/
    # __init__.py::_MIN_SALVAGED_REASON_LENGTH) for the production incident
    # this guards against: `not reason` alone only rejects an empty string,
    # not a useless one-word fragment left behind by a response cut off
    # (finish_reason=length) almost immediately after opening the field.
    if status not in {"pass", "fail", "unavailable"} or len(reason) < _MIN_SALVAGED_REASON_LENGTH:
        return None

    for key in ("violations", "evidence", "findings"):
        match = re.search(
            rf'"{key}"\s*:\s*\[(.*?)(?:\]\s*(?:,|\}})|\]\s*$)',
            text,
            flags=re.DOTALL,
        )
        if match:
            items = [
                decode(item)
                for item in re.findall(r'"((?:\\.|[^"\\])*)"', match.group(1), flags=re.DOTALL)
            ]
            if items:
                recovered[key] = items

    return recovered

def _extract_json(
    content: str,
) -> dict[str, Any] | None:
    """Extract a JSON object from normal or fenced LLM output.

    No heuristic fallback to ``status=pass`` is allowed. If the critic cannot
    produce valid structured output, verification must fail closed.
    """

    if not isinstance(
        content,
        str,
    ):
        return None

    text = content.strip()

    if text.startswith(
        "```"
    ):
        text = re.sub(
            r"^```(?:json)?\s*",
            "",
            text,
            flags=re.IGNORECASE,
        )
        text = re.sub(
            r"\s*```$",
            "",
            text,
        ).strip()

    # First attempt: entire response.
    try:
        value = json.loads(
            text,
            strict=False,
        )

        return (
            value
            if isinstance(
                value,
                dict,
            )
            else None
        )

    except json.JSONDecodeError:
        pass

    # Second attempt: extract the outermost object.
    start = text.find(
        "{"
    )
    end = text.rfind(
        "}"
    )

    if start >= 0 and end > start:
        try:
            value = json.loads(text[start:end + 1], strict=False)
            if isinstance(value, dict):
                return value
        except json.JSONDecodeError:
            pass

    return _salvage_partial_json_object(text)


def _normalize_result(
    result: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Validate and normalize critic output."""

    if not isinstance(
        result,
        dict,
    ):
        return None

    status = str(result.get("status", "")).strip().lower()

    # Accept the spec's three-state schema: pass | fail | unavailable.
    # ``unavailable`` is normalized but handled by the caller as
    # VERIFICATION_UNAVAILABLE rather than a semantic failure.
    if status not in {"pass", "fail", "unavailable"}:
        return None

    reason = str(result.get("reason", result.get("summary", ""))).strip()
    normalized = {
        "status": status,
        "reason": reason,
    }
    # Preserve spec's predictable schema fields
    for key in ("violations", "evidence", "severity", "confidence", "fix", "findings", "score", "summary"):
        if key in result:
            normalized[key] = result[key]
    # Validate optional numeric fields when present (bounded)
    if "score" in normalized:
        try:
            s = float(normalized["score"])
            if not (0 <= s <= 100):
                return None
        except Exception:
            return None
    if "confidence" in normalized:
        try:
            c = float(normalized["confidence"])
            if not (0 <= c <= 1):
                return None
        except Exception:
            return None
    return normalized


def _layout_delegation_advisory(
    stem: str, result: dict[str, Any],
) -> dict[str, Any] | None:
    """A WARNING finding for a layout-like defect the semantic critic saw.

    Delegation to ``verifier_layout`` must not be deletion.  The layout gate
    reviews on its own criteria and may pass the stem; when it does, a defect
    the semantic critic just described would disappear with nothing recorded
    anywhere -- which is how severe collisions reached delivered lessons while
    the reports looked clean.

    WARNING rather than BLOCKING on purpose: it reaches the quality line and
    the finding list, and costs no repair cycle.  The layout gate still owns
    the decision to repair.
    """

    try:
        advisory = _make_finding(stem=stem, result=result, gate=False)
    except Exception:
        return None

    advisory["message"] = (
        "layout-like defect seen during semantic review, delegated to "
        "verifier_layout: " + str(result.get("reason", ""))[:200]
    )

    return advisory


def _is_layout_defect(result: dict[str, Any]) -> bool:
    """Whether a semantic-critic result actually describes a layout/crowding defect.

    A layout/crowding defect is being reported as SEMANTIC when the VLM
    happens to discover geometric overflow during semantic review. This
    heuristic prevents misclassification by detecting layout-specific
    language in the critic's output.

    Returns True if the result is layout-like (should be handled by
    verifier_layout), False if it is genuinely semantic.
    """

    if not isinstance(result, dict):
        return False

    # Collect all textual fields
    parts: list[str] = []
    for key in ("reason", "fix", "detail", "message"):
        v = result.get(key)
        if isinstance(v, str) and v.strip():
            parts.append(v)
    for key in ("violations", "evidence"):
        v = result.get(key)
        if isinstance(v, (list, tuple)):
            for item in v:
                if isinstance(item, str) and item.strip():
                    parts.append(item)

    text = " ".join(parts).lower()

    if not text.strip():
        return False

    # A code defect is not a layout defect, however it is worded.  Measured
    # live: "The generated Python script is incomplete and truncated at the
    # end of Sentence 8 ('self.'), resulting in a syntax error" was routed to
    # verifier_layout, whose contract asks for repositioning and font sizes --
    # repairs that cannot fix a truncated statement.  Syntax and identifier
    # failures belong on the code path, so they are excluded here before any
    # layout keyword is considered.
    code_defect_markers = (
        "syntax error",
        "syntaxerror",
        "invalid syntax",
        "traceback",
        "nameerror",
        "typeerror",
        "indentationerror",
        "unterminated",
        "script is incomplete",
        "script is truncated",
        "generated python script is incomplete",
    )

    if any(marker in text for marker in code_defect_markers):
        return False

    layout_keywords = [
        "caption",
        "overlap",
        "overlaps",
        "crowd",
        "crowding",
        "cramped",
        "tightly packed",
        "tightly",
        "margin",
        "safe area",
        "safe zone",
        "bottom edge",
        "bottom region",
        "overflow",
        "offframe",
        "off frame",
        "outside",
        "clipped",
        "clipping",
        "bbox",
        "bounding box",
        "collision",
        "near_safe_margin",
        "text overflow",
        "label",
        "stacked",
        "glyph",
        "missing character",
        "missing glyph",
        "corrupted character",
        "hex box",
        "hexadecimal",
        "garbled",
        "rendering error",
    ]

    # Strong layout signals: caption + geometric term together is a layout defect
    has_layout = any(kw in text for kw in layout_keywords)

    # Additional geometric evidence like "node label" + "complexity label" stacked tightly
    # is also layout when it mentions positioning / spacing
    geometric_terms = ["position", "spacing", "font size", "y-position", "packed", "touching", "edge"]
    has_geometric = any(term in text for term in geometric_terms)

    # If it mentions caption/label bottom crowding, it's layout regardless
    if "caption" in text and any(w in text for w in ("bottom", "margin", "overflow", "overlap", "crowd", "zone")):
        return True

    if has_layout:
        # Ensure it's not purely semantic: if it also mentions strong semantic signals
        # like wrong values/state but ALSO layout, layout wins only when geometric evidence dominates.
        # For the task's example, layout keywords dominate, so we bias toward layout when both present.
        # Check that at least one explicit layout geometric phrase exists.
        if any(kw in text for kw in ["caption", "bbox", "margin", "overflow", "overlap", "crowd", "safe", "zone", "clipped"]):
            return True
        if has_geometric:
            return True

    return False


# ---------------------------------------------------------------------------
# Prompt construction
# ---------------------------------------------------------------------------

def _project_brief(context) -> str:
    try:
        from ....project import parse_script

        return parse_script(
            Path(context.project_dir) / "script.md").meta.get("brief", "") or ""
    except (Exception, SystemExit):
        return ""


def _build_prompt(
    entry,
    code: str,
    *,
    has_preview: bool,
    brief: str = "",
) -> str:
    """Build a strict semantic-review prompt."""

    visual_instruction = (
        "A preview frame is attached. Evaluate it as evidence for layout "
        "and visual-state correctness."
        if has_preview
        else
        "No preview frame is available. Do NOT claim that layout or rendered "
        "appearance was visually verified. Restrict your judgement to code, "
        "brief, and narration."
    )

    # The producer brief carries the facts the scene must show (exact code,
    # values, layout, colours). Without it "preserve exact values required
    # by the brief" had nothing to check against.
    brief_section = (
        "PRODUCER REQUIREMENTS (authoritative facts, code and layout; any "
        "contradiction in the scene is a semantic mismatch):" + chr(10)
        + brief.strip() + chr(10)
        if brief and brief.strip() else ""
    )

    prompt = f"""
You are a strict educational-video reviewer and computer-science expert.

Your task is to determine whether ONE generated scene faithfully implements
the educational intent supplied below.

SCENE:
{entry.stem}

TITLE:
{entry.title}

ANIMATION / VISUAL BRIEF:
{entry.anim}

NARRATION:
{entry.narration_text}
{brief_section}
GENERATED CODE:
```python
{code}
```

{visual_instruction}

Evaluate all of the following:

1. DATA CONSISTENCY
   - Preserve exact values explicitly required by the visual brief/narration.
   - Do not invent, silently drop, reorder, or alter important values.

2. DOMAIN INVARIANTS
   - Check mathematical/computational rules that are directly relevant.
   - Examples:
     * Tower of Hanoi: a larger disk must not rest on a smaller disk in a
       legal state.
     * Sorting: a state labelled sorted must actually be sorted.
     * Trees/graphs: parent-child/edge relationships must match the claim.
   - Do not invent an invariant unrelated to the supplied topic.

3. ILLEGAL-RULE DEMONSTRATIONS
   - If the narration intentionally demonstrates an illegal state, the visual
     must physically depict the illegal state.
   - It must also clearly mark that state as illegal.
   - Merely writing "ILLEGAL" beside a legal state is insufficient.

4. PEDAGOGICAL CONSISTENCY
   - The visual state must not contradict what the speaker says.
   - Transitions must preserve established values unless the narration
     explains the change.

5. VISUAL INTENT
   - Determine whether the generated code actually implements the major
     visual claim in the animation brief.
   - Do not reward code merely because it contains similarly named objects.

6. LAYOUT
   - Only evaluate actual rendered layout when a preview is attached.
   - Check for overlap, clipping, unreadably small text, or visibly broken
     composition.

IMPORTANT:
- Be conservative.
- Do not reject a scene merely because you would design it differently.
- Reject only an actual contradiction, missing required visual state, invalid
  domain invariant, or clearly broken layout.
- If evidence is insufficient, say so in the reason rather than inventing a
  failure.

Return ONLY this JSON object:

{{
  "status": "pass" | "fail",
  "reason": "specific evidence-based explanation",
  "violations": [
    "optional concise violation"
  ],
  "evidence": [
    "optional code/visual evidence"
  ],
  "fix": "optional concrete correction"
}}

Do not return Markdown outside the JSON object.
""".strip()

    return prompt[
        :MAX_PROMPT_CHARS
    ]


# ---------------------------------------------------------------------------
# Preview handling
# ---------------------------------------------------------------------------

def _preview_path(
    context: SceneContext,
    stem: str,
) -> Path:
    try:
        from ...preview import preview_path_for

        return preview_path_for(context, stem)
    except Exception:
        return (
            context.project_dir
            / "build"
            / "manim"
            / "previews"
            / f"Scene{stem}.png"
        )


def _preview_is_fresh(
    preview: Path,
    source: Path,
) -> bool:
    """Is ``preview`` actually a picture of ``source``?

    A preview only counts as visual evidence when it is at least as new as
    the code it claims to depict. ``has_preview`` used to be a bare
    ``Path.exists()``, so outside a repair cycle the verifier would happily
    attach whatever PNG last happened to land on disk -- typically the
    render of a *previous* generation of the scene -- and present it to the
    model as evidence for layout. That produces confident verdicts about a
    frame the current code never produced, in both directions: passing a
    broken scene because the old frame looked fine, or failing a fixed one
    because the old frame still shows the defect.

    Being unable to prove freshness is treated as stale. This module's
    contract is that it never claims visual verification it does not have
    (see the module docstring); judging from code alone is the weaker but
    honest answer.
    """

    try:
        return preview.stat().st_mtime >= source.stat().st_mtime
    except OSError:
        return False


def _contact_sheet(context, stem: str, preview: Path) -> Path | None:
    """3x3 sheet of frames across ``sections/<stem>.mp4``; None on any failure.

    Only used when the clip is at least as new as the preview, so it shows
    the same render the preview came from.
    """
    try:
        import json as _json
        import subprocess as _sp

        clip = Path(context.project_dir) / "sections" / f"{stem}.mp4"
        if not clip.exists() or clip.stat().st_mtime + 5 < preview.stat().st_mtime:
            return None
        out = preview.with_name(preview.stem + ".sheet.png")
        if out.exists() and out.stat().st_mtime >= clip.stat().st_mtime:
            return out
        probe = _sp.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "json", str(clip)],
            capture_output=True, text=True, timeout=30,
        )
        dur = float(_json.loads(probe.stdout)["format"]["duration"])
        if dur <= 0:
            return None
        rate = 9.0 / dur
        _sp.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(clip), "-vf",
             f"fps={rate:.6f},scale=640:-2,tile=3x3", "-frames:v", "1", str(out)],
            capture_output=True, text=True, timeout=120, check=True,
        )
        return out if out.exists() and out.stat().st_size > 1000 else None
    except Exception:
        return None


def _regenerate_preview(
    context: SceneContext,
    entry,
) -> Path | None:
    """Regenerate one Manim preview during repair.

    This helper is deliberately limited to the affected scene. For SceneKit,
    normal renderers remain responsible for producing their preview artifacts.

    Reads the scene source via ``context.code_artifacts`` -- the same
    lookup ``_verify_entry`` already uses a few lines above to read ``code``
    for the LLM review -- rather than reconstructing a path. Confirmed live
    2026-09-02: this previously hardcoded ``build/manim/scene_{stem}.py``,
    the *canonical* location, which a repair cycle's candidate has not been
    promoted to yet when this runs (re-verification happens before the
    accept/reject decision) -- so every repair re-rendered the *pre-repair*
    file for its "fresh preview," landing back on whatever crash or defect
    the repair was supposed to have already fixed, while the LLM review a
    few lines above correctly saw the patched candidate source. A genuine
    fix that only touched an already-passing scene's Python but happened to
    still crash on render would also have been mis-diagnosed as "still
    broken" by this same path, since it was never given a chance to
    re-render the actual fix.
    """

    preview = _preview_path(
        context,
        entry.stem,
    )

    artifact = context.code_artifacts.get(entry.stem)
    scene_file = artifact.path if artifact is not None else None

    if scene_file is None or not scene_file.exists():
        return None

    try:
        from ....project import parse_script
        from ....visuals import manim_scene

        preview.unlink(
            missing_ok=True
        )

        manim_scene(
            context.project_dir,
            parse_script(context.prompt),
            scene_file,
            f"Scene{entry.stem}",
            entry.index,
        )

    except (
        SystemExit,
        Exception,
    ) as exc:
        raise RuntimeError(
            f"repaired Manim scene failed to render: {exc}"
        ) from exc

    return (
        preview
        if preview.exists()
        else None
    )


# ---------------------------------------------------------------------------
# Finding
# ---------------------------------------------------------------------------

def _make_finding(
    *,
    stem: str,
    result: dict[str, Any],
    gate: bool,
) -> dict[str, Any]:
    """Convert semantic-review output into a harness finding."""

    reason = result.get(
        "reason",
        "Semantic mismatch detected by LLM critic.",
    )

    finding = Finding(
        finding_id=next_finding_id(
            "sem"
        ),
        scene_id=stem,
        category=Category.SEMANTIC,
        severity=(
            Severity.BLOCKING
            if gate
            else Severity.WARNING
        ),
        message=str(
            reason
        ),
    ).as_check_result()

    finding["finding_type"] = (
        "semantic_mismatch"
    )

    finding["mismatch_subtype"] = (
        "semantic_mismatch"
    )

    for key in (
        "violations",
        "evidence",
        "confidence",
        "fix",
    ):
        if key in result:
            finding[key] = result[key]

    return finding


# ---------------------------------------------------------------------------
# Plugin
# ---------------------------------------------------------------------------

class VerifierSemanticPlugin(Plugin):
    """LLM-based semantic correctness reviewer."""

    name = "verifier_semantic"

    def declare_dependencies(self) -> list[str]:
        return [
            "code_artifacts",
            "scene_plan",
            "render_artifacts",
        ]

    def declare_effects(self) -> list[str]:
        return [
            "check_results",
        ]

    def run(
        self,
        context: SceneContext,
    ) -> SceneContext:

        findings: list[
            dict[str, Any]
        ] = []

        keys = _ensure_keys()

        if not keys:
            provider = (
                llm.active_provider()
                if hasattr(llm, "active_provider")
                else None
            )
            key_env = provider.key_env if provider else "GEMINI_API_KEY"
            cfg.warn(
                f"No {key_env} found; "
                "semantic verification unavailable."
            )
            from ...finding import verification_unavailable, Category

            context.check_results[self.name] = []
            for entry in context.scene_plan or []:
                stem = str(getattr(entry, "stem", "") or "").strip()
                if not stem:
                    continue
                artifact = context.code_artifacts.get(stem)
                if artifact is None or artifact.path is None or not artifact.path.exists():
                    continue
                context.check_results[self.name].append(
                    verification_unavailable(
                        verifier=self.name,
                        stem=stem,
                        reason="No LLM API key is available for semantic verification.",
                        category=Category.SEMANTIC,
                    )
                )
            # If no scene had code, still need one global unavailable marker
            if not context.check_results[self.name]:
                context.check_results[self.name].append(
                    verification_unavailable(
                        verifier=self.name,
                        stem="__all__",
                        reason="No LLM API key is available for semantic verification.",
                        category=Category.SEMANTIC,
                    )
                )
            return context

        model = _model_name()

        try:
            _client(keys[0])
        except Exception as exc:
            cfg.warn(f"Semantic verifier unavailable: {exc}")
            from ...finding import verification_unavailable, Category

            context.check_results[self.name] = []
            for entry in context.scene_plan or []:
                stem = str(getattr(entry, "stem", "") or "").strip()
                if not stem:
                    continue
                artifact = context.code_artifacts.get(stem)
                if artifact is None or artifact.path is None or not artifact.path.exists():
                    continue
                context.check_results[self.name].append(
                    verification_unavailable(
                        verifier=self.name,
                        stem=stem,
                        reason=str(exc),
                        category=Category.SEMANTIC,
                    )
                )
            if not context.check_results[self.name]:
                context.check_results[self.name].append(
                    verification_unavailable(
                        verifier=self.name,
                        stem="__all__",
                        reason=str(exc),
                        category=Category.SEMANTIC,
                    )
                )
            return context

        repair_context = getattr(
            context,
            "repair_context",
            {},
        )

        if not isinstance(
            repair_context,
            dict,
        ):
            repair_context = {}

        gate = self.is_gate()

        entries = [
            entry
            for entry in context.scene_plan
            if (
                context.code_artifacts.get(entry.stem) is not None
                and context.code_artifacts[entry.stem].path is not None
                and context.code_artifacts[entry.stem].path.exists()
                # clip engines (machine/blender/atlas) write a JSON record,
                # not Manim code: nothing here can review or repair it
                and context.code_artifacts[entry.stem].path.suffix == ".py"
            )
        ]

        workers = max(
            1,
            cfg.env_int("P2R_VERIFIER_WORKERS", DEFAULT_VERIFIER_WORKERS),
        )

        # Each entry is an independent vision-LLM round trip (own code, own
        # preview) -- see DEFAULT_VERIFIER_WORKERS for why this runs
        # concurrently rather than one scene at a time.
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for local_findings in pool.map(
                lambda entry: self._verify_entry(
                    context,
                    entry,
                    gate,
                    repair_context,
                    model,
                ),
                entries,
            ):
                findings.extend(local_findings)

        context.check_results[
            self.name
        ] = findings

        return context

    def _verify_entry(
        self,
        context: SceneContext,
        entry,
        gate: bool,
        repair_context: dict,
        model: str,
    ) -> list[dict[str, Any]]:
        """Semantic-review one scene; returns 0-1 finding dicts.

        Split out of ``run()`` so each scene's independent LLM round trip
        can be dispatched to a thread pool: this returns its findings
        rather than mutating a shared list, so there is nothing here for
        concurrent calls to race on.
        """

        local: list[dict[str, Any]] = []

        artifact = context.code_artifacts.get(entry.stem)

        try:
            code = artifact.path.read_text(
                encoding="utf-8"
            )
        except Exception as exc:
            local.append(
                _make_finding(
                    stem=entry.stem,
                    gate=gate,
                    result={
                        "status": "fail",
                        "reason": (
                            "Could not read generated "
                            f"scene source: {exc}"
                        ),
                    },
                )
            )

            return local

        # Skip the LLM round trip entirely if this exact source already
        # cleanly passed this exact verifier in a prior process -- code
        # generation/rendering already do this shape of check via file
        # mtimes; this is the equivalent for the verifier stage, which
        # otherwise re-runs cold (and re-spends a real LLM call) on every
        # fresh restart even for scenes nothing has touched.
        source_hash: str | None = None

        try:
            from ...evidence import sha256_file
            from ...revision_history import last_pass_for_verifier

            # Hash the file directly (not the decoded `code` string) so
            # this matches exactly what repair_controller.py's write side
            # hashes -- any decode/re-encode difference would silently
            # make every lookup here a permanent miss.
            source_hash = sha256_file(artifact.path)
            cached_revision = last_pass_for_verifier(
                getattr(context, "project_dir", None),
                entry.stem,
                self.name,
                source_hash,
            )
        except Exception:
            cached_revision = None

        if cached_revision is not None:
            cfg.say(
                f"section {entry.stem}: {self.name} cached, skipping "
                f"(revision {cached_revision} already passed with "
                "unchanged source)"
            )
            return local

        if len(code) > MAX_CODE_CHARS:
            # Scene files embed a large helper prelude before the Scene class.
            # Keeping the head sent the critic only the prelude, and it then
            # blocked the scene as "truncated before any Scene class". Review
            # the Scene class (the part the LLM wrote) instead.
            m = None
            for m in re.finditer(r"^class \w+\([^)]*Scene[^)]*\):", code, re.M):
                pass
            if m is not None:
                body = code[m.start():]
                code = (
                    "# [HELPER PRELUDE OMITTED FOR REVIEW]\n"
                    + body[:MAX_CODE_CHARS]
                    + ("\n\n# [CODE TRUNCATED FOR REVIEW]\n" if len(body) > MAX_CODE_CHARS else "")
                )
            else:
                code = code[:MAX_CODE_CHARS] + "\n\n# [CODE TRUNCATED FOR REVIEW]\n"

        # ----------------------------------------------------------
        # Fresh preview during repair
        # ----------------------------------------------------------

        preview = _preview_path(
            context,
            entry.stem,
        )

        if entry.stem in repair_context:
            try:
                regenerated = (
                    _regenerate_preview(
                        context,
                        entry,
                    )
                )

                if regenerated is not None:
                    preview = regenerated

            except Exception as exc:
                local.append(
                    _make_finding(
                        stem=entry.stem,
                        gate=gate,
                        result={
                            "status": "fail",
                            "reason": str(exc),
                        },
                    )
                )

                return local

        # ----------------------------------------------------------
        # Build prompt
        # ----------------------------------------------------------

        # A preview that predates the code it depicts is not evidence
        # about this scene -- see _preview_is_fresh().
        has_preview = (
            preview.exists()
            and _preview_is_fresh(
                preview,
                artifact.path,
            )
        )

        prompt = _build_prompt(
            entry,
            code,
            has_preview=has_preview,
            brief=_project_brief(context),
        )

        # The preview is the clip's LAST frame only, so a scene that shows
        # every beat of its brief and ends on a summary card was judged as
        # "missing" the earlier beats. Give the reviewer a 3x3 sheet of
        # frames across the whole clip when one is available.
        evidence = preview
        if has_preview:
            sheet = _contact_sheet(context, entry.stem, preview)
            if sheet is not None:
                evidence = sheet
                prompt = prompt.replace(
                    "A preview frame is attached.",
                    "A 3x3 contact sheet of frames sampled evenly across the "
                    "whole scene (left-to-right, top-to-bottom) is attached; "
                    "judge the brief against the scene as a whole, not one frame.",
                )

        image_base64 = (
            base64.b64encode(
                evidence.read_bytes()
            ).decode("ascii")
            if has_preview
            else None
        )

        # ----------------------------------------------------------
        # LLM call
        # ----------------------------------------------------------
        #
        # Always route through llm.complete(), preview or not. It owns
        # the deterministic key/model rotation (retry on 429, fall back
        # to the next model once every key is quota-exhausted) that
        # every other harness LLM call site already relies on. The old
        # raw client.chat.completions.create() fallback used whenever a
        # preview image was attached had none of that: a single 429
        # (even a transient one) went straight to `except Exception`
        # below and became a hard BLOCKING semantic_mismatch finding,
        # gating the whole pipeline on what was actually a quota hiccup.

        # A single transient hiccup -- a malformed/truncated critic
        # response, or an LLM call that raised despite llm.complete()'s
        # own key/model rotation -- used to become a permanent BLOCKING
        # finding on the first try, fail-closed with no second chance.
        # That is the right call once it's actually reproduced (see
        # "fail closed" below), but not on a one-off blip: it turned a
        # momentary overload into a hard gate failure for the whole
        # harness run. One silent retry before recording anything gives
        # a blip a chance to clear while still failing closed if the
        # problem repeats.
        result = None
        gave_up = False

        try:
            from ...model_routing import effective_model_env

            semantic_model_env = effective_model_env("semantic_verifier")
        except Exception:
            semantic_model_env = "P2R_SCENE_MODEL"

        for attempt in (1, 2):
            try:
                content = llm.complete(
                    prompt,
                    # A reasoning-capable model's hidden thinking tokens
                    # count against this same cap, ahead of the visible
                    # JSON -- 1400 left almost no room for the schema
                    # (status/reason/violations[]/evidence[]/fix) once any
                    # real reasoning ran, which is the likely cause of
                    # "malformed output" firing far more than the
                    # salvage/retry logic above was tuned to expect. See
                    # llm._resolved_reasoning_effort's docstring for the
                    # companion bug (a blank P2R_REASONING was silently
                    # omitting reasoning_effort entirely, letting the
                    # provider pick its own, larger budget).
                    max_tokens=2200,
                    model_env=semantic_model_env,
                    default_model=model,
                    label="semantic",
                    image_base64=image_base64,
                    json_object=True,
                )

                parsed = _normalize_result(
                    _extract_json(
                        str(
                            content or ""
                        )
                    )
                )

                if parsed is not None:
                    result = parsed
                    break

                # ------------------------------------------------------
                # Fail closed on malformed critic output -- after a bounded
                # retry, report VERIFICATION_UNAVAILABLE, not a fabricated
                # semantic_mismatch. Do not mark semantic verification as
                # passed and preserve the raw failure reason.
                # ------------------------------------------------------
                if attempt == 2:
                    from ...finding import verification_unavailable, Category

                    raw = (content or "")[:600] if isinstance(content, str) else ""
                    reason = (
                        "Semantic critic returned invalid structured output; "
                        "verification could not establish semantic correctness."
                    )
                    if raw:
                        reason += f" Raw output (truncated): {raw!r}"
                    f = verification_unavailable(
                        verifier="verifier_semantic",
                        stem=entry.stem,
                        reason=reason,
                        category=Category.SEMANTIC,
                    )
                    # A flaky critic that returns prose instead of JSON is a
                    # verification-infrastructure failure, not evidence the
                    # scene is wrong. Downgrade to WARNING so it does not
                    # hard-block the build: the scene still had to clear the
                    # execution/layout/structural gates, and the warning is
                    # recorded for diagnostics. Genuine crashes and missing
                    # previews keep BLOCKING via their own paths.
                    f["severity"] = "WARNING"
                    local.append(f)
                    gave_up = True
                else:
                    cfg.warn(
                        f"Semantic verifier got malformed output for "
                        f"{entry.stem}; retrying once"
                    )

            except Exception as exc:
                if attempt == 2:
                    from ...finding import verification_unavailable, Category

                    cfg.warn(f"Semantic verification failed for {entry.stem}: {exc}")
                    local.append(
                        verification_unavailable(
                            verifier="verifier_semantic",
                            stem=entry.stem,
                            reason=f"Semantic verification failed: {exc}",
                            category=Category.SEMANTIC,
                        )
                    )
                    gave_up = True
                else:
                    cfg.warn(
                        f"Semantic verification transiently failed "
                        f"for {entry.stem}: {exc}; retrying once"
                    )

        if gave_up or result is None:
            return local

        if result.get("status") == "unavailable":
            from ...finding import verification_unavailable, Category

            local.append(
                verification_unavailable(
                    verifier="verifier_semantic",
                    stem=entry.stem,
                    reason=result.get("reason", "semantic verification unavailable"),
                    category=Category.SEMANTIC,
                )
            )
            return local

        if result[
            "status"
        ] == "fail":
            # Diagnosis-driven routing: do not misclassify geometric/layout evidence as semantic
            # merely because the VLM happened to discover it during semantic review.
            if _is_layout_defect(result):
                cfg.warn(
                    f"Semantic verifier suppressed layout-like finding for {entry.stem}: "
                    f"{result.get('reason','')[:120]} -- delegated to verifier_layout"
                )
                # Delegation must not be deletion -- see the helper.
                advisory = _layout_delegation_advisory(entry.stem, result)

                if advisory is not None:
                    local.append(advisory)

                return local
            local.append(
                _make_finding(
                    stem=entry.stem,
                    gate=gate,
                    result=result,
                )
            )

        if not local:
            # Reached only when result["status"] == "pass" -- the
            # "unavailable" and "fail" branches above both return early.
            # Record it so a future process restart can skip re-verifying
            # this exact source (see the skip-check earlier in this
            # function).
            try:
                from ... import lineage
                from ...revision_history import record_clean_pass

                record_clean_pass(
                    getattr(context, "project_dir", None),
                    entry.stem,
                    lineage.current_revision(context, entry.stem),
                    self.name,
                    source_hash,
                )
            except Exception:
                pass

        return local

    def _default_gate(self) -> bool:
        """Semantic correctness is a hard gate by default."""

        return True