"""Late voice-over retiming for accepted Manim scenes (no LLM).

The standard pipeline bakes absolute ``run_time=`` / ``self.wait()`` values
into each scene's code at generation time, from whatever narration alignment
is active then. If you record the human voice-over *after* the visuals are
already rendered, swapping the audio alone leaves every internal cue
drifting (the renderer only pads the tail to the narration length).

``retime`` closes that gap deterministically: per section it snapshots the
current (old) alignment, ingests your recordings (``voice`` backend
``own``), re-aligns, then rescales the baked durations in the accepted
scene code — per narration sentence when the code carries the customary
``# SENTENCE k`` markers, uniformly otherwise — and re-renders via the
deterministic replay path. Cue boundaries land exactly, so sync quality
matches a voice-first build.

Typical workflow::

    # 1. render everything first (any voice)
    python prompt2render.py build "course/lecture" --harness --manim
    # 2. later: record and place audio/01.wav ... audio/12.wav
    python prompt2render.py retime "course/lecture"
    # 3. reassemble
    python prompt2render.py assemble "course/lecture"   # or finish path

Only ``build/manim/scene_<stem>.py`` sources are supported; SceneKit
stills sections are refused with a clear message (their timing lives in
the stills timeline, not in baked literals).
"""

from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path
from typing import Any


class RetimeError(Exception):
    """A section cannot be retimed (bad input, not a render failure)."""


#: `# SENTENCE 2`, `# sentence 2 (8.84s - 18.68s)` — always 1-based in
#: generated code (see renderer_manim's prompt: "one comment block per
#: narration sentence (e.g. `# SENTENCE 2`)").
SENTENCE_RE = re.compile(r"#\s*SENTENCE\s+(\d+)\b", re.IGNORECASE)

#: Absolute baked durations. The negative lookbehind keeps this from
#: matching a longer identifier that merely ends in run_time.
RUNTIME_RE = re.compile(r"(?<![A-Za-z0-9_])run_time\s*=\s*(\d+(?:\.\d+)?)")

#: Explicit holds. Bare ``self.wait()`` (1 s default) does not occur in
#: generated code; if it ever does it is left untouched and reported.
WAIT_RE = re.compile(r"self\.wait\(\s*(\d+(?:\.\d+)?)\s*\)")

#: The old absolute times some scenes embed in their own marker comments,
#: e.g. ``# SENTENCE 2 (8.84s - 18.68s)`` — refreshed from the new timing
#: so the code stays honest for the next reviewer.
MARKER_TIME_RE = re.compile(r"\(\s*(\d+(?:\.\d+)?)s\s*-\s*(\d+(?:\.\d+)?)s\s*\)")

#: Ratios outside this band are applied anyway (exact sync is the point)
#: but reported loudly — they usually mean a wrong or partial recording.
RATIO_WARN_LOW = 0.5
RATIO_WARN_HIGH = 2.0

#: Manim rejects non-positive run_time; waits may legitimately hit zero.
RUNTIME_FLOOR = 0.05


def _regions(line: str) -> list[tuple[int, int, str]]:
    """Split a line into (start, end, kind) spans.

    Kinds are ``"code"``, ``"string"`` (single/double quoted, backslash
    aware), and ``"comment"`` (``#`` outside strings through end of line).
    Lets matchers accept ``# SENTENCE`` markers (comments) while refusing
    durations hidden inside string literals.
    """

    spans: list[tuple[int, int, str]] = []
    n = len(line)
    i = 0
    seg_start = 0
    in_single = in_double = False
    while i < n:
        ch = line[i]
        if ch == "\\" and (in_single or in_double):
            i += 2
            continue
        if ch == "'" and not in_double:
            if not in_single:
                if seg_start < i:
                    spans.append((seg_start, i, "code"))
                seg_start = i
            in_single = not in_single
            if not in_single:
                spans.append((seg_start, i + 1, "string"))
                seg_start = i + 1
        elif ch == '"' and not in_single:
            if not in_double:
                if seg_start < i:
                    spans.append((seg_start, i, "code"))
                seg_start = i
            in_double = not in_double
            if not in_double:
                spans.append((seg_start, i + 1, "string"))
                seg_start = i + 1
        elif ch == "#" and not in_single and not in_double:
            if seg_start < i:
                spans.append((seg_start, i, "code"))
            spans.append((i, n, "comment"))
            return spans
        i += 1
    tail_kind = "string" if (in_single or in_double) else "code"
    if seg_start < n:
        spans.append((seg_start, n, tail_kind))
    return spans


def _kind_at(spans: list[tuple[int, int, str]], pos: int) -> str:
    for start, end, kind in spans:
        if start <= pos < end:
            return kind
    return "code"


def _code_part(line: str) -> str:
    """The concatenable code regions (kept for callers/tests)."""
    return "".join(line[s:e] for s, e, k in _regions(line) if k == "code")


def _scale_match(value: float, ratio: float, floor: float) -> float:
    return round(max(floor, value * ratio), 2)


def scale_line(line: str, ratio: float) -> tuple[str, int, int, list[str]]:
    """Scale baked durations on one line; return (line, n_rt, n_wait, notes).

    Comment-aware: matches inside string literals are left alone (only
    code-region matches are scaled). Non-numeric durations (variables,
    expressions) cannot be scaled and are reported instead of guessed at.
    """

    spans = _regions(line)
    code = "".join(line[s:e] for s, e, k in spans if k == "code")
    if "run_time" not in code and "self.wait(" not in code:
        return line, 0, 0, []

    n_rt = n_wait = 0
    notes: list[str] = []
    # Collect kept matches from both patterns, then apply in position
    # order (the patterns are disjoint, so spans never overlap).
    edits: list[tuple[int, int, str, str]] = []  # start, end, kind, text
    for m in RUNTIME_RE.finditer(line):
        if _kind_at(spans, m.start()) != "code":
            continue
        edits.append((m.start(), m.end(), "rt",
                      f"run_time={_scale_match(float(m.group(1)), ratio, RUNTIME_FLOOR):g}"))
    for m in WAIT_RE.finditer(line):
        if _kind_at(spans, m.start()) != "code":
            continue
        edits.append((m.start(), m.end(), "wt",
                      f"self.wait({_scale_match(float(m.group(1)), ratio, 0.0):g})"))
    edits.sort()
    out_parts: list[str] = []
    pos = 0
    for start, end, kind, text in edits:
        if start < pos:
            continue
        out_parts.append(line[pos:start])
        out_parts.append(text)
        pos = end
        if kind == "rt":
            n_rt += 1
        else:
            n_wait += 1
    out_parts.append(line[pos:])
    new_line = "".join(out_parts)

    # Anything duration-shaped in code regions that we deliberately
    # did not touch (variables, expressions).
    code_spans = [(s, e) for s, e, k in spans if k == "code"]
    code_text = "".join(line[s:e] for s, e in code_spans)
    if re.search(r"(?<![A-Za-z0-9_])run_time\s*=\s*(?![0-9])", code_text):
        notes.append(f"unscaled non-literal run_time: {line.strip()[:100]}")
    if re.search(r"self\.wait\(\s*(?![0-9])", code_text):
        notes.append(f"unscaled non-literal wait: {line.strip()[:100]}")

    return new_line, n_rt, n_wait, notes


def split_blocks(lines: list[str]) -> tuple[int, list[tuple[int, int, int]]]:
    """Split code lines into per-sentence blocks.

    Returns (preamble_end, blocks) where blocks are (marker_num_1based,
    start_line, end_line_exclusive). The preamble (everything before the
    first marker — titles, opening visuals) belongs to sentence 1's span.
    """

    marks: list[tuple[int, int]] = []
    for i, line in enumerate(lines):
        # Markers live in comments (# SENTENCE k); anything inside a
        # string literal is content, not structure.
        for m in SENTENCE_RE.finditer(line):
            if _kind_at(_regions(line), m.start()) != "string":
                marks.append((int(m.group(1)), i))
                break
    if not marks:
        return len(lines), []
    blocks = [
        (num, start, marks[j + 1][1] if j + 1 < len(marks) else len(lines))
        for j, (num, start) in enumerate(marks)
    ]
    return marks[0][1], blocks


def _line_baked_total(line: str) -> float:
    """Sum of numeric run_time + wait literals in code regions of a line."""
    total = 0.0
    spans = _regions(line)
    for m in RUNTIME_RE.finditer(line):
        if _kind_at(spans, m.start()) == "code":
            total += float(m.group(1))
    for m in WAIT_RE.finditer(line):
        if _kind_at(spans, m.start()) == "code":
            total += float(m.group(1))
    return total


def block_baked_totals(
    lines: list[str],
) -> tuple[float, list[tuple[int, float]], float]:
    """Baked animation seconds per code block.

    Returns (preamble_total, [(marker_num_1based, block_total)], file_total).
    The preamble (titles, opening visuals) plays first, i.e. under
    sentence 1; each ``# SENTENCE k`` block plays under sentence k. This
    is what the code *currently* times out to, so it doubles as the old
    timing when no prior alignment exists (e.g. rendered before any voice
    was ever recorded).
    """

    preamble_end, blocks = split_blocks(lines)
    preamble = sum(_line_baked_total(ln) for ln in lines[:preamble_end])
    per_block = [(num, sum(_line_baked_total(ln) for ln in lines[s:e]))
                 for num, s, e in blocks]
    return preamble, per_block, preamble + sum(t for _, t in per_block)


def pseudo_old_sentences(
    new_sentences: list[dict[str, Any]],
    preamble_total: float,
    per_block: list[tuple[int, float]],
) -> tuple[list[dict[str, Any]], list[str]]:
    """Old timing derived from the code itself, shaped like align output.

    Sentence k's old duration = baked total of its block (plus the
    preamble for sentence 1). Blocks with no baked durations inherit the
    new duration (ratio 1.0, no-op) with a warning instead of dividing
    by zero.
    """

    n = len(new_sentences)
    totals = [0.0] * n
    totals[0] = preamble_total
    warnings: list[str] = []
    for num, total in per_block:
        # Range-checked by retime_text already; guard anyway.
        if 1 <= num <= n:
            totals[num - 1] += total
    new_spans = sentence_spans(new_sentences)
    pseudo: list[dict[str, Any]] = []
    t = 0.0
    for j in range(n):
        dur = totals[j]
        if dur <= 0:
            dur = new_spans[j][2]
            warnings.append(
                f"sentence {j + 1} has no baked durations in code — "
                "left unscaled")
        pseudo.append({"i": j,
                       "text": str(new_sentences[j].get("text", "")),
                       "start": round(t, 3), "end": round(t + dur, 3),
                       "words": []})
        t += dur
    return pseudo, warnings


def sentence_spans(sentences: list[dict[str, Any]]) -> list[tuple[float, float, float]]:
    """(start, end, dur) per sentence from align-format dicts."""

    spans = []
    for s in sentences:
        st = float(s.get("start", 0))
        en_raw = s.get("end")
        en = float(en_raw) if en_raw is not None else st + float(s.get("dur", 0))
        dur = float(s.get("dur", en - st))
        if dur <= 0:
            dur = max(0.0, en - st)
        spans.append((st, en, dur))
    return spans


def _check_timings(old: list, new: list) -> None:
    if not old or not new:
        raise RetimeError("empty sentence timing on one side; "
                          "run voice+align first")
    if len(old) != len(new):
        raise RetimeError(
            f"sentence count changed {len(old)} -> {len(new)}; retime needs "
            "the same script segmentation — re-record to the current "
            "script.md or redraft, then retry")


def retime_text(
    text: str,
    old_sentences: list[dict[str, Any]],
    new_sentences: list[dict[str, Any]],
) -> tuple[str, dict[str, Any]]:
    """Pure core: rescale baked durations; return (new_text, report).

    Raises RetimeError for count mismatch, empty timings, or marker
    numbers outside the script's sentence range.
    """

    _check_timings(old_sentences, new_sentences)
    old_spans = sentence_spans(old_sentences)
    new_spans = sentence_spans(new_sentences)
    n = len(old_spans)

    for spans, side in ((old_spans, "old"), (new_spans, "new")):
        if any(d <= 0 for _, _, d in spans):
            raise RetimeError(
                f"{side} timing has a zero-length sentence; refusing to "
                "divide by it")

    ratios = [nd / od for (_, _, od), (_, _, nd) in zip(old_spans, new_spans)]
    old_total = old_spans[-1][1] - old_spans[0][0]
    new_total = new_spans[-1][1] - new_spans[0][0]
    uniform = (new_total / old_total) if old_total > 0 else 1.0

    lines = text.splitlines(keepends=True)
    raw = [ln.rstrip("\n") for ln in lines]
    preamble_end, blocks = split_blocks(raw)

    report: dict[str, Any] = {
        "mode": "per-sentence" if blocks else "uniform",
        "n_sentences": n,
        "old_span": round(old_total, 2),
        "new_span": round(new_total, 2),
        "ratios": [round(r, 3) for r in ratios],
        "n_runtime": 0,
        "n_wait": 0,
        "unscaled": [],
        "warnings": [],
    }
    for i, r in enumerate(ratios, start=1):
        if r < RATIO_WARN_LOW or r > RATIO_WARN_HIGH:
            report["warnings"].append(
                f"sentence {i}: ratio {r:.2f} outside "
                f"[{RATIO_WARN_LOW}, {RATIO_WARN_HIGH}] — check the recording")

    out = list(raw)

    if not blocks:
        report["warnings"].append(
            "no # SENTENCE markers — uniform scaling applied to the whole "
            "file; internal cue boundaries may drift")
        for i, ln in enumerate(raw):
            out[i], a, b, notes = scale_line(ln, uniform)
            report["n_runtime"] += a
            report["n_wait"] += b
            report["unscaled"].extend(notes)
        return "".join(l + "\n" for l in out), report

    def _do_range(lo: int, hi: int, ratio: float) -> None:
        # Read from out[] (not the pristine raw[]) so earlier in-place
        # fixes on the same line — e.g. refreshed marker times — survive.
        for i in range(lo, hi):
            out[i], a, b, notes = scale_line(out[i], ratio)
            report["n_runtime"] += a
            report["n_wait"] += b
            report["unscaled"].extend(
                f"line {i + 1}: {n}" for n in notes)

    # Preamble (titles, opening) plays under sentence 1.
    _do_range(0, preamble_end, ratios[0])

    for num, start, end in blocks:
        if num < 1 or num > n:
            raise RetimeError(
                f"# SENTENCE {num} outside 1..{n} — code and script.md are "
                "out of sync; regenerate the scene instead")
        st, en, _d = new_spans[num - 1]
        # Refresh the marker's own embedded old times, if it has them.
        if MARKER_TIME_RE.search(out[start]):
            out[start] = MARKER_TIME_RE.sub(
                f"({st:.2f}s - {en:.2f}s)", out[start], count=1)
        _do_range(start, end, ratios[num - 1])

    if report["n_runtime"] + report["n_wait"] == 0:
        report["warnings"].append("no baked durations found — file unchanged")

    return "".join(l + "\n" for l in out), report


def _is_manim_source(path: Path) -> bool:
    try:
        text = path.read_text(encoding="utf-8", errors="replace").lower()
    except OSError:
        return False
    return ("from manim import" in text or "import manim" in text) and path.suffix == ".py"


def retime_section(
    project_dir: Path,
    stem: str,
    old_sentences: list[dict[str, Any]] | None,
    new_sentences: list[dict[str, Any]],
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Rescale one accepted scene's baked timing (pure file op + audit).

    Finds the canonical scene source, rewrites durations, keeps a
    timestamped backup and a machine-readable audit file next to the
    source. Rendering is deliberately NOT done here — callers follow
    with the deterministic replay path.

    When ``old_sentences`` is None (the default), the old timing is read
    out of the code itself — the baked per-block totals — so retiming
    works even if the scene was rendered before any voice existed. Pass
    explicit old sentences only to override that (``--from-align``),
    e.g. when the code's baked values were hand-tweaked away from any
    sentence mapping.
    """

    from .harness.scene_ops import find_scene_source

    project_dir = Path(project_dir)
    source = find_scene_source(project_dir, str(stem))
    if source is None:
        raise RetimeError(f"no generated scene source for {stem!r}")
    if not _is_manim_source(source):
        raise RetimeError(
            f"{source.name} is not a Manim scene — retime only supports "
            "Manim sources (SceneKit timing lives in the stills timeline)")

    text = source.read_text(encoding="utf-8")
    old_source = "from-align"
    if old_sentences is None:
        lines = text.splitlines()
        preamble, per_block, _total = block_baked_totals(lines)
        old_sentences, derive_notes = pseudo_old_sentences(
            new_sentences, preamble, per_block)
        old_source = "code"
    else:
        derive_notes = []

    new_text, report = retime_text(text, old_sentences, new_sentences)
    report["warnings"] = derive_notes + report["warnings"]
    report.update({"scene_id": str(stem), "source": str(source),
                   "old_source": old_source, "dry_run": bool(dry_run)})

    if dry_run or new_text == text:
        report["changed"] = False
        report["backup"] = None
        report["audit"] = None
        return report

    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    backup = source.with_name(f"{source.stem}.retime-bak-{stamp}{source.suffix}")
    shutil.copyfile(source, backup)
    source.write_text(new_text, encoding="utf-8")

    audit = source.with_name(f"{source.stem[6:]}.retime.json") \
        if source.stem.startswith("scene_") else source.with_suffix(".retime.json")
    audit.write_text(json.dumps(report, indent=2), encoding="utf-8")

    report.update({"changed": True, "backup": str(backup),
                   "audit": str(audit)})
    return report


def voice_options(audio_profile: str = "voice") -> dict:
    """Voice settings for the ingest step: backend ``own`` (your recordings).

    ``audio_profile="voice"`` selects the real-microphone mastering chain
    (denoise/highpass/gentler compression); ``"tts"`` keeps the synthesis
    chain for already-clean studio captures.
    """

    from types import SimpleNamespace

    from . import voice as _voice

    args = SimpleNamespace(
        backend="own",
        manual_voice=True,
        voice=None,
        speed=None,
        lufs=None,
        audio_profile=audio_profile,
        pause_sentence=None,
        pause_paragraph=None,
    )
    return _voice.settings(args)


def run_retime(
    project_dir: Path,
    script: Any,
    stem: str | None = None,
    *,
    voice_opts: dict,
    dry_run: bool = False,
    from_align: Path | None = None,
    force_voice: bool = False,
) -> list[dict[str, Any]]:
    """Full late-voice workflow for one section or the whole project.

    Per section: snapshot old alignment -> ingest own recordings (voice)
    -> re-align -> rescale code -> deterministic re-render (replay).
    Sections without a recording, or without a Manim source, are skipped
    with a note (explicit --section turns either into a hard error).
    With --dry-run, voice+align still run (the new timing must be known)
    but scene code is never modified and nothing re-renders.
    """

    from . import align as _align
    from . import voice as _voice
    from .harness.scene_ops import find_scene_source, replay_scene

    project_dir = Path(project_dir)
    sections = [s for s in script.sections
                if stem is None or s.stem == stem]
    if stem is not None and not sections:
        raise RetimeError(f"no section {stem} in script.md")

    explicit = stem is not None
    results: list[dict[str, Any]] = []

    from_align_sents: list | None = None
    if from_align is not None:
        try:
            raw = json.loads(Path(from_align).read_text(encoding="utf-8"))
            from_align_sents = raw.get("sentences", raw) \
                if isinstance(raw, dict) else raw
        except (OSError, ValueError) as exc:
            raise RetimeError(f"cannot read --from-align {from_align}: {exc}")

    for sec in sections:
        rec = _voice.find_recording(project_dir / "audio", sec)
        if rec is None:
            msg = f"no recording in audio/ for section {sec.stem}"
            if explicit:
                raise RetimeError(msg + " — add audio/"
                                  f"{sec.stem}.wav (or .mp3/.flac/.m4a/.aac/.ogg)")
            results.append({"scene_id": sec.stem, "status": "skipped",
                            "detail": msg})
            continue
        if find_scene_source(project_dir, sec.stem) is None:
            msg = f"no generated scene source for section {sec.stem}"
            if explicit:
                raise RetimeError(msg)
            results.append({"scene_id": sec.stem, "status": "skipped",
                            "detail": msg})
            continue

        # Old timing FIRST: the next two stages overwrite it.
        if from_align_sents is not None:
            old_sents = from_align_sents
        else:
            try:
                old_sents = _align.load(project_dir, sec.stem)["sentences"]
            except (SystemExit, KeyError, OSError, ValueError) as exc:
                raise RetimeError(
                    f"section {sec.stem}: no prior alignment to scale from "
                    f"({exc}); record first, or pass --from-align") from exc

        _voice.build(project_dir, script, voice_opts, only=sec.stem,
                     force=force_voice)
        _align.align(project_dir, script, only=sec.stem)
        new_sents = _align.load(project_dir, sec.stem)["sentences"]

        rep = retime_section(project_dir, sec.stem, old_sents, new_sents,
                             dry_run=dry_run)
        rep["recording"] = rec.name
        if rep.get("changed") and not dry_run:
            rr = replay_scene(project_dir, sec.stem)
            rep["replayed"] = bool(rr.get("replayed"))
            rep["render_error"] = rr.get("render_error", "")
            rep["blocking_count"] = rr.get("blocking_count", 0)
            if not rep["replayed"]:
                rep["status"] = "render-failed"
                results.append(rep)
                continue
        rep["status"] = "dry-run" if dry_run else "ok"
        results.append(rep)

    return results
