"""Sidecar candidate workspace for regression-safe repair.

The problem this solves: every repair path in the harness used to overwrite
the accepted scene in place. ``generator_code._remove_scene_artifacts`` and
``generator_manim._remove_generated_scene`` both do
``path.unlink(missing_ok=True)`` before regenerating, and ``stills.render``
deletes ``manifest.json``/``audit.json`` up front. So the moment a repair
started, the previously-accepted artifact was **gone** -- and if the LLM
came back with something worse, there was nothing left to fall back to. A
failed regeneration was a net loss.

A candidate is therefore written to a sidecar path and only *promoted* onto
the canonical path once it has been verified and judged at least as good:

    build/harness/candidates/<stem>/rev<N>/
        scene_<stem>.py          <- candidate source
        render/                  <- candidate stills dir / Manim output

    accepted (canonical, untouched while the candidate is evaluated):
        build/scenes/scene_<stem>.py       (stills path)
        build/scenes/<stem>/                (stills output)
        build/manim/scene_<stem>.py         (Manim path)

The accepted files are never modified during evaluation. Promotion is a
move onto the canonical path; discard is a delete of the sidecar tree. Only
promotion advances ``scene_versions[stem]`` -- a rejected candidate leaves
the scene at exactly the revision it was already at, so nothing derived
from it becomes spuriously stale.

Path threading is narrower than it looks because most verifiers already
follow ``CodeArtifact.path`` / ``RenderArtifact.manifest`` rather than
recomputing canonical locations. ``resolve_code_path`` /
``resolve_render_dir`` below are the two seams the generators and renderers
consult; when no candidate is open they return the canonical paths, so
ordinary non-repair builds behave exactly as before.
"""

from __future__ import annotations

import ast
import copy
import shutil
from pathlib import Path

from . import lineage
from .context import CandidateScope, CodeArtifact, SceneContext

#: Root for all candidate trees, under the project's build directory.
CANDIDATE_ROOT = ("build", "harness", "candidates")

#: Root for the persistent, per-stem Manim render cache -- deliberately a
#: sibling of CANDIDATE_ROOT, not inside it: every candidate tree is
#: rmtree'd on both promote() and discard() (see those functions below),
#: which would otherwise delete Manim's own per-animation cache
#: (partial_movie_files/, keyed by content hash -- see visuals.py::
#: manim_scene's media_dir parameter) on every single repair attempt, even
#: though the underlying cache is enabled and would otherwise persist.
RENDER_CACHE_ROOT = ("build", "harness", "render_cache")


def render_cache_dir(
    project_dir: Path,
    stem: str,
) -> Path:
    """``build/harness/render_cache/<stem>/manim/`` -- survives every
    candidate's promote()/discard() by construction, since neither
    function touches anything outside ``candidate_root()``.

    Revision-independent on purpose: the whole point is for Manim's cache
    to see the SAME directory across successive repair attempts for one
    scene, so an animation whose source didn't change between attempts (a
    targeted repair leaves everything but its own region byte-for-byte
    identical -- see renderer_manim/motion_compiler.py's locate_region/
    _splice_region) is recognized as already-rendered and skipped, instead
    of every attempt starting from a topologically fresh directory with
    nothing to reuse.
    """

    root = Path(project_dir)

    for part in RENDER_CACHE_ROOT:
        root = root / part

    return root / str(stem) / "manim"


def clear_render_cache(
    project_dir: Path,
    stem: str,
) -> None:
    """Discard one scene's persistent render cache. Never raises.

    Called when a repair cycle is known to have fully regenerated the
    scene (a SCENE-scoped repair -- see evidence.py's
    classify_repair_scope/_SCENE_FINDING_TYPES): a whole-file rewrite
    changes incidental things (variable names, comments, spacing) in every
    animation regardless of which one was actually broken, so the entire
    old cache is dead weight rather than a useful hit source, and left
    alone would just accumulate on disk indefinitely across a long
    project's lifetime.
    """

    try:
        shutil.rmtree(render_cache_dir(project_dir, stem), ignore_errors=True)
    except Exception:
        return


def candidate_root(
    project_dir: Path,
    stem: str,
    revision: int,
) -> Path:
    """``build/harness/candidates/<stem>/rev<N>/``."""

    root = Path(project_dir)

    for part in CANDIDATE_ROOT:
        root = root / part

    return root / str(stem) / f"rev{int(revision)}"


def is_candidate_open(
    context: SceneContext,
    stem: str | None = None,
) -> bool:
    """Whether a candidate is currently under evaluation.

    With ``stem``, narrows the question to that specific scene -- which is
    what generators and renderers need, since a candidate for scene 03 must
    not redirect scene 07's paths.
    """

    scope = context.candidate

    if scope is None:
        return False

    if stem is None:
        return True

    return str(scope.stem) == str(stem)


def resolve_code_path(
    context: SceneContext,
    stem: str,
    canonical: Path,
) -> Path:
    """Where this scene's source should be written/read right now.

    The candidate path while a candidate for this scene is open, otherwise
    the canonical path unchanged.
    """

    if is_candidate_open(context, stem):
        return context.candidate.code_path

    return canonical


def resolve_render_dir(
    context: SceneContext,
    stem: str,
    canonical: Path,
) -> Path:
    """Where this scene's render output should go right now."""

    if is_candidate_open(context, stem):
        return context.candidate.render_dir

    return canonical


def open_candidate(
    context: SceneContext,
    stem: str,
    *,
    canonical_code: Path,
    trigger_finding_type: str = "",
) -> CandidateScope:
    """Begin evaluating a repair candidate for one scene.

    Snapshots the accepted artifact records (deep copies, so a later
    in-place mutation by a generator cannot corrupt the restore point) and
    allocates a clean sidecar tree. Does **not** touch the accepted files on
    disk in any way.

    Raises ``ValueError`` for a non-scene stem -- whole-video findings carry
    the ``"__all__"`` pseudo-stem and have no single scene to repair.
    """

    if not lineage.is_scene_stem(stem):
        raise ValueError(
            f"cannot open a repair candidate for non-scene stem {stem!r}"
        )

    if context.candidate is not None:
        raise RuntimeError(
            f"a candidate for {context.candidate.stem!r} is already open; "
            "candidates are evaluated one at a time"
        )

    base = lineage.current_revision(context, stem)
    revision = base + 1

    root = candidate_root(context.project_dir, stem, revision)

    # A leftover tree from an interrupted earlier attempt must never be
    # mistaken for this attempt's output.
    if root.exists():
        shutil.rmtree(root, ignore_errors=True)

    render_dir = root / "render"
    root.mkdir(parents=True, exist_ok=True)
    render_dir.mkdir(parents=True, exist_ok=True)

    scope = CandidateScope(
        stem=str(stem),
        base_revision=base,
        revision=revision,
        root=root,
        code_path=root / Path(canonical_code).name,
        render_dir=render_dir,
        accepted_code=copy.deepcopy(
            context.code_artifacts.get(str(stem))
        ),
        accepted_render=copy.deepcopy(
            context.render_artifacts.get(str(stem))
        ),
        trigger_finding_type=str(trigger_finding_type or ""),
    )

    context.candidate = scope

    return scope


def _replace(source: Path, destination: Path) -> None:
    """Move ``source`` onto ``destination``, replacing what is there.

    Directories are replaced wholesale. ``Path.replace`` is atomic within a
    filesystem; the copy fallback covers the cross-device case, matching how
    ``encode.py`` already handles its own transactional installs on Windows.
    """

    destination.parent.mkdir(parents=True, exist_ok=True)

    if source.is_dir():
        if destination.exists():
            shutil.rmtree(destination, ignore_errors=True)

        try:
            source.replace(destination)
        except OSError:
            shutil.copytree(source, destination)
            shutil.rmtree(source, ignore_errors=True)

        return

    try:
        source.replace(destination)
    except OSError:
        shutil.copyfile(source, destination)
        source.unlink(missing_ok=True)


def promote(
    context: SceneContext,
    scope: CandidateScope,
    *,
    canonical_code: Path,
    canonical_render_dir: Path | None = None,
) -> int:
    """Accept a candidate: move it onto the canonical paths.

    This is the *only* place ``scene_versions`` advances. Returns the new
    revision.

    Everything derived from this scene is now stale by revision comparison,
    which is what makes ``out/final.mp4`` rebuild automatically rather than
    a stale file being mistaken for current.
    """

    stem = scope.stem

    if scope.code_path.exists():
        _replace(scope.code_path, Path(canonical_code))

    render = context.render_artifacts.get(stem)

    if (
        canonical_render_dir is not None
        and scope.render_dir.exists()
        and any(scope.render_dir.iterdir())
    ):
        # Per-scene render directory (stills path): swap the whole tree.
        _replace(scope.render_dir, Path(canonical_render_dir))
    elif (
        render is not None
        and render.clip is not None
        and render.clip.exists()
        and scope.render_dir in render.clip.parents
    ):
        # Manim path: _canonical_render_dir() returns None here because
        # there is no per-scene render directory to swap -- every section's
        # clip lives together in one shared `sections/` directory. Only the
        # single rendered file needs to survive scope.root's cleanup below.
        # Before this, the candidate's mp4 was silently deleted by that
        # cleanup while RenderArtifact.clip/manifest kept pointing at the
        # now-gone candidate path -- so a scene that passed judging here
        # still crashed downstream in the finish stage with "no rendered
        # clip for section N", even though the fix had genuinely worked.
        #
        # The `scope.render_dir in render.clip.parents` guard matters: if
        # this repair cycle never re-rendered (code-only fix), `render.clip`
        # still points at the OLD accepted clip in `sections/`, not at
        # anything under this candidate -- moving it "onto itself" would be
        # a no-op at best, but must not be attempted as if it were new work.
        dest = Path(context.project_dir) / "sections" / render.clip.name
        _replace(render.clip, dest)
        render.clip = dest

        for entry in render.manifest:
            if entry.get("mp4"):
                entry["mp4"] = str(dest)

    shutil.rmtree(scope.root, ignore_errors=True)

    revision = lineage.bump(context, stem)

    # Repoint the in-memory artifacts at the now-canonical files and stamp
    # them with the revision they represent.
    code = context.code_artifacts.get(stem)

    if code is not None:
        code.path = Path(canonical_code)
        code.revision = revision

    if render is not None:
        render.source_revision = revision

        if canonical_render_dir is not None:
            render.outdir = Path(canonical_render_dir)
        elif render.clip is not None:
            render.outdir = render.clip.parent

    context.candidate = None

    return revision


def discard(
    context: SceneContext,
    scope: CandidateScope,
) -> int:
    """Reject a candidate: delete the sidecar and restore accepted records.

    The canonical files on disk were never touched, so restoring is purely a
    matter of putting back the artifact objects (which a generator may have
    repointed at the candidate path) and dropping the findings the candidate
    produced. Returns the revision the scene remains at.

    Deliberately does **not** bump ``scene_versions``: the accepted scene did
    not change, so nothing derived from it became stale.
    """

    stem = scope.stem

    shutil.rmtree(scope.root, ignore_errors=True)

    if scope.accepted_code is not None:
        context.code_artifacts[stem] = copy.deepcopy(scope.accepted_code)
    else:
        context.code_artifacts.pop(stem, None)

    if scope.accepted_render is not None:
        context.render_artifacts[stem] = copy.deepcopy(scope.accepted_render)
    else:
        context.render_artifacts.pop(stem, None)

    context.candidate = None

    return lineage.current_revision(context, stem)


def _canonical_source_exists(project_dir: Path, stem: str) -> bool:
    """Whether a scene's accepted source is present on the canonical path."""

    for code_dir in ("build/scenes", "build/manim"):
        if (Path(project_dir) / code_dir / f"scene_{stem}.py").exists():
            return True

    return False


def cleanup_candidates(
    project_dir: Path | None,
    stem: str | None = None,
) -> None:
    """Remove leftover candidate trees (crash recovery / housekeeping).

    Never raises -- a failure to tidy scratch space must not affect a build.

    One exception: a candidate tree whose scene has *no* canonical source on
    disk is preserved, not deleted. That is an orphaned-but-valid repair (a
    generation interrupted before promotion); wiping it would destroy the only
    surviving copy, whereas :func:`recover_accepted_source` can promote it back
    onto the canonical path on the next run.
    """

    if project_dir is None:
        return

    root = Path(project_dir)

    for part in CANDIDATE_ROOT:
        root = root / part

    if stem is not None:
        target = root / str(stem)
        if target.exists() and not _canonical_source_exists(project_dir, str(stem)):
            return  # orphaned candidate: keep it for recovery
        try:
            if target.exists():
                shutil.rmtree(target, ignore_errors=True)
        except OSError:
            return
        return

    if not root.exists():
        return

    for stem_dir in sorted(root.iterdir()):
        if not stem_dir.is_dir():
            continue

        if not _canonical_source_exists(project_dir, stem_dir.name):
            continue  # orphaned candidate: preserve for recovery

        try:
            shutil.rmtree(stem_dir, ignore_errors=True)
        except OSError:
            continue


def _resolve_canonical_code_target(
    project_dir: Path,
    stem: str,
    is_manim: bool,
) -> Path:
    """Where a recovered scene source should be promoted to.

    Mirrors the generator backends: the Manim generator always writes to
    ``build/manim/scene_<stem>.py`` (``MANIM_BUILD_DIR``), the stills generator
    to ``build/scenes/scene_<stem>.py``. Sniffing the recovered source text is
    fragile (``import manim as mn`` slips through), so prefer the project's
    actual backend -- whatever canonical location its other scenes already use.
    A Manim project therefore keeps every repaired scene in the main Manim
    folder, which is what downstream rendering/assembly expects.
    """

    manim_dir = Path(project_dir) / "build" / "manim"
    scenes_dir = Path(project_dir) / "build" / "scenes"

    if any(manim_dir.glob("scene_*.py")):
        return manim_dir / f"scene_{stem}.py"

    if any(scenes_dir.glob("scene_*.py")):
        return scenes_dir / f"scene_{stem}.py"

    # No existing scenes to infer from: fall back to the source hint.
    return (
        manim_dir / f"scene_{stem}.py"
        if is_manim
        else scenes_dir / f"scene_{stem}.py"
    )


def _source_is_valid(text: str, is_manim: bool) -> bool:
    """Whether a candidate source is fit to be promoted to the accepted path.

    Mirrors the execution pre-flight: the source must parse, and for Manim it
    must also survive :func:`validate_manim_source`. A candidate that fails
    this is exactly what would "haunt" the build as a broken accepted module,
    so it is rejected before it ever reaches the canonical folder.
    """

    try:
        ast.parse(text)
    except SyntaxError:
        return False

    if is_manim:
        try:
            from prompt2render.scenes import validate_manim_source
        except Exception:
            return True

        try:
            if validate_manim_source(text):
                return False
        except Exception:
            return True

    return True


def candidate_source_for(
    project_dir: Path,
    stem: str,
) -> Path | None:
    """Return the most recent candidate source for ``stem``, if any.

    Candidates live under ``build/harness/candidates/<stem>/rev<N>/``; the
    highest ``N`` whose ``scene_<stem>.py`` exists wins.
    """

    root = Path(project_dir)

    for part in CANDIDATE_ROOT:
        root = root / part

    stem_dir = root / str(stem)

    if not stem_dir.exists():
        return None

    best: tuple[int, Path] | None = None

    for rev_dir in sorted(stem_dir.glob("rev*")):
        if not rev_dir.is_dir():
            continue

        cand = rev_dir / f"scene_{stem}.py"

        if not cand.exists():
            continue

        try:
            n = int(rev_dir.name[3:] or "0")
        except ValueError:
            n = 0

        if best is None or n > best[0]:
            best = (n, cand)

    return best[1] if best is not None else None


def recover_accepted_source(
    context: SceneContext,
    project_dir: Path,
    stem: str,
) -> bool:
    """Restore a missing accepted scene source from its candidate sidecar.

    A repair that was generated and rendered but never promoted (a run
    interrupted before promotion, or a candidate the harness elected not to
    keep) can leave ``scene_versions[stem]`` advanced while the canonical
    source is gone -- and the self-check / execution verifier then fail with
    "accepted source is missing on disk" even though a perfectly good candidate
    exists. This promotes the orphaned candidate onto the canonical path so the
    build can continue instead of dead-ending on a stale revision marker.

    Returns True when the artifact is usable (already present, now recovered,
    or repointed at an in-flight candidate); False when there is genuinely
    nothing to recover.
    """

    artifact = context.code_artifacts.get(str(stem))

    if (
        artifact is not None
        and artifact.path is not None
        and Path(artifact.path).exists()
    ):
        # An existing canonical source is only "recovered" if it actually
        # parses. A broken accepted file (e.g. a candidate that slipped past
        # promotion) must not be treated as good -- let the verifier reject it
        # and the repair loop regenerate a fresh candidate over it.
        try:
            existing = Path(artifact.path).read_text(encoding="utf-8")
        except OSError:
            existing = ""
        is_manim_existing = (
            "from manim import" in existing.lower()
            or "import manim" in existing.lower()
        )
        if _source_is_valid(existing, is_manim_existing):
            return True
        # Broken on disk: fall through to candidate recovery instead of
        # falsely reporting success.

    # A candidate is mid-evaluation for exactly this scene: point at it
    # directly rather than copying a tree we may still discard -- but only if
    # it actually parses, otherwise it would cement a broken module.
    if (
        is_candidate_open(context, stem)
        and context.candidate is not None
        and context.candidate.code_path.exists()
    ):
        try:
            cand_text = context.candidate.code_path.read_text(
                encoding="utf-8"
            )
        except OSError:
            cand_text = ""
        cand_is_manim = (
            "from manim import" in cand_text.lower()
            or "import manim" in cand_text.lower()
        )
        if _source_is_valid(cand_text, cand_is_manim):
            if artifact is None:
                context.code_artifacts[str(stem)] = CodeArtifact(
                    stem=str(stem),
                    path=context.candidate.code_path,
                    generated=True,
                    accepted=False,
                    revision=context.candidate.revision,
                )
            else:
                artifact.path = context.candidate.code_path
            return True
        return False

    cand = candidate_source_for(project_dir, str(stem))

    if cand is None:
        return False

    try:
        text = cand.read_text(encoding="utf-8")
    except OSError:
        return False

    is_manim = (
        "from manim import" in text.lower()
        or "import manim" in text.lower()
    )

    # Never promote a candidate that fails the same pre-flight the generator is
    # gated on: a broken module (syntax error or Manim API incompatibility)
    # would just become a broken accepted source and "haunt" every later run.
    # Discard it so the repair loop generates a clean candidate instead.
    if not _source_is_valid(text, is_manim):
        try:
            if cand.parent.exists():
                shutil.rmtree(cand.parent, ignore_errors=True)
        except OSError:
            pass
        return False

    canonical_code = _resolve_canonical_code_target(
        project_dir, str(stem), is_manim
    )
    canonical_code.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(cand, canonical_code)

    if artifact is None:
        context.code_artifacts[str(stem)] = CodeArtifact(
            stem=str(stem),
            path=canonical_code,
            generated=True,
            accepted=True,
            revision=int(lineage.current_revision(context, str(stem)) or 1),
        )
    else:
        artifact.path = canonical_code

    _recover_render_from_candidate(
        context, project_dir, str(stem), cand.parent, is_manim
    )

    return True


def _recover_render_from_candidate(
    context: SceneContext,
    project_dir: Path,
    stem: str,
    candidate_root_dir: Path,
    is_manim: bool,
) -> None:
    """Best-effort promotion of a candidate's rendered output.

    Kept defensive: any failure is swallowed so a recoverable source never
    regresses into a hard failure over a missing clip. When the copy is not
    possible the scene is simply re-rendered downstream.
    """

    render_dir = candidate_root_dir / "render"

    if not render_dir.exists() or not any(render_dir.iterdir()):
        return

    render = context.render_artifacts.get(str(stem))

    try:
        if is_manim:
            clips = list(render_dir.glob("*.mp4"))

            if not clips:
                return

            dest_dir = Path(project_dir) / "sections"
            dest_dir.mkdir(parents=True, exist_ok=True)
            dest = dest_dir / f"{stem}.mp4"
            shutil.copyfile(clips[0], dest)

            if render is not None:
                render.clip = dest
                render.outdir = dest.parent
                for entry in (render.manifest or []):
                    if isinstance(entry, dict) and entry.get("mp4"):
                        entry["mp4"] = str(dest)
        else:
            dest_dir = Path(project_dir) / "build" / "scenes" / str(stem)
            dest_dir.mkdir(parents=True, exist_ok=True)
            for item in render_dir.iterdir():
                target = dest_dir / item.name
                if item.is_dir():
                    shutil.copytree(item, target, dirs_exist_ok=True)
                else:
                    shutil.copyfile(item, target)

            if render is not None:
                render.outdir = dest_dir
    except OSError:
        return


__all__ = [
    "CANDIDATE_ROOT",
    "RENDER_CACHE_ROOT",
    "candidate_root",
    "cleanup_candidates",
    "clear_render_cache",
    "discard",
    "is_candidate_open",
    "open_candidate",
    "promote",
    "render_cache_dir",
    "resolve_code_path",
    "resolve_render_dir",
]
