"""Adopt an externally-authored Manim scene as a section's accepted source.

Workflow this enables: the pipeline produces the first copy
(``build/manim/scene_<stem>.py``), the producer improves it by hand (or
takes it from an external source), pastes the improved version back, and
the system validates + adopts it -- with the previous copy archived, so
nothing is ever lost.

Adoption runs the SAME gates as generation, so a bad paste can never
silently corrupt the project:

1. static validation (``scenes.validate_manim_source`` -- API rules,
   genuine-3D gate for ``ThreeDScene``, ``build_object`` registry checks),
2. required class name (exactly one Scene subclass, named ``Scene<stem>``),
3. ``construct()`` smoke test (imports + executes without rendering).

A later harness run keeps the adopted file (``"cached, skipping"``) unless
a verifier raises a BLOCKING finding or the section is HITL-rejected --
adoption composes with repair instead of fighting it.
"""
from __future__ import annotations

import datetime as _dt
import sys
from pathlib import Path


def _utcnow() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


def adopt_scene(
    project_dir: Path | str,
    stem: str,
    source: str,
    actor: str = "manual",
) -> Path:
    """Validate ``source`` and install it as the accepted scene for ``stem``.

    Raises ``SystemExit`` with an actionable message when the first copy
    does not exist yet, or when any gate fails (nothing is written then).
    Returns the canonical scene path on success.
    """
    from . import cfg
    from . import scenes as _scenes

    project_dir = Path(project_dir)
    stem = str(stem or "").strip().zfill(2)
    expected_class = f"Scene{stem}"

    canonical = project_dir / "build" / "manim" / f"scene_{stem}.py"
    if not canonical.exists():
        sys.exit(
            f"[prompt2render] no first copy for section {stem} -- "
            f"{canonical} does not exist. Run the harness first so the "
            f"system produces the first copy, then adopt the improved "
            f"version."
        )

    code = _scenes.strip_fences(source or "").strip()
    if not code:
        sys.exit("[prompt2render] adopted source is empty -- nothing to do.")
    code += "\n"

    static_errors = _scenes.validate_manim_source(code)
    if static_errors:
        sys.exit(
            f"[prompt2render] adopted scene for section {stem} REJECTED "
            f"by static validation -- fix these and re-adopt "
            f"(current accepted copy untouched):\n"
            + "\n".join(f"  - {err}" for err in static_errors)
        )

    import ast as _ast

    try:
        tree = _ast.parse(code)
    except SyntaxError as exc:  # validated above; kept for safety
        sys.exit(f"[prompt2render] adopted scene has a syntax error: {exc}")

    scene_classes = [
        node.name
        for node in _ast.walk(tree)
        if isinstance(node, _ast.ClassDef)
        and any(
            (isinstance(base, _ast.Name) and base.id in
             {"Scene", "ThreeDScene", "MovingCameraScene"})
            or (isinstance(base, _ast.Attribute) and base.attr in
                {"Scene", "ThreeDScene", "MovingCameraScene"})
            for base in node.bases
        )
    ]
    if scene_classes != [expected_class]:
        sys.exit(
            f"[prompt2render] adopted scene must define exactly one Scene "
            f"subclass named {expected_class} (found: "
            f"{', '.join(scene_classes) or 'none'}) -- rename the class "
            f"and re-adopt."
        )

    smoke_errors = _scenes._smoke_test_manim_source(
        code, expected_class, str(canonical))
    if smoke_errors:
        sys.exit(
            f"[prompt2render] adopted scene for section {stem} FAILED the "
            f"construct() smoke test (current accepted copy untouched):\n"
            + "\n".join(f"  - {err[:300]}" for err in smoke_errors)
        )

    # Archive the previous copy before overwriting -- adoption never
    # destroys work. Sibling of the harness's own revision_* dirs, with a
    # manual_* prefix so the two histories never collide.
    revisions = project_dir / "build" / "revisions" / stem
    revisions.mkdir(parents=True, exist_ok=True)
    taken = {p.name for p in revisions.iterdir() if p.is_dir()}
    n = 1
    while f"manual_{n:02d}" in taken:
        n += 1
    archive = revisions / f"manual_{n:02d}"
    archive.mkdir(parents=True, exist_ok=True)
    previous = canonical.read_text(encoding="utf-8")
    (archive / f"scene_{stem}.py").write_text(previous, encoding="utf-8")

    canonical.write_text(code, encoding="utf-8")

    # Record in the persisted revision history (never raises by contract).
    try:
        from .harness.revision_history import (
            RevisionEntry,
            load_revision_history,
            record_revision,
        )

        data = load_revision_history(project_dir)
        record = data.get("scenes", {}).get(stem, {})
        parent = int(record.get("accepted", 0) or 0)
        new_rev = int(record.get("current", 0) or 0) + 1
        record_revision(
            project_dir,
            stem,
            RevisionEntry(
                revision=new_rev,
                parent_revision=parent,
                timestamp=_utcnow(),
                reason=f"manual adopt by {actor}: externally improved copy",
                decision="accepted_manual",
                changed_files=[f"scene_{stem}.py:manual"],
            ),
            accepted=True,
        )
    except Exception:
        pass

    # Journal the adoption alongside harness events (best-effort).
    try:
        from .harness.journal import EventJournal

        journal = EventJournal(
            project_dir / "build" / "harness" / "events.jsonl")
        journal.append(
            event_type="scene.adopted",
            project=project_dir.name,
            scene_id=stem,
            status="ok",
            payload={"actor": actor, "archive": archive.name},
        )
    except Exception:
        pass

    cfg.say(
        f"section {stem}: adopted external scene "
        f"(previous copy archived at build/revisions/{stem}/{archive.name}/). "
        f"Next harness run keeps it unless a verifier blocks it."
    )
    return canonical
