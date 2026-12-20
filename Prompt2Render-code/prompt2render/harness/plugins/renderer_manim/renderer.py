"""RendererManimPlugin -- renders generated Manim scenes.

Split out of the former monolithic renderer_manim/__init__.py.
"""

from __future__ import annotations

import ast
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ... import hitl, lineage, workspace
from ...context import CodeArtifact, RenderArtifact, SceneContext
from ...plugin import Plugin
from ....project import parse_script
from ....visuals import manim_scene

from .hitl_status import hitl_status_sets
from .motion_compiler import _find_section


def _crash_line_in_scene(message: str, stem: str) -> int | None:
    """The last (deepest, closest to the actual crash) line number this
    scene's own file appears at in a Python traceback embedded in
    ``message`` -- ``visuals.py::manim_scene()`` wraps the Manim
    subprocess's raw stderr/stdout verbatim into its ``SystemExit``, which
    for an in-``construct()`` exception is a standard traceback containing
    ``File ".../scene_<stem>.py", line N`` frames.

    Deepest rather than first: Manim's own call chain sits between the
    traceback's outer frames and the user's code, and if ``construct()``
    calls a helper method defined in the same file, the file can appear
    more than once -- the last occurrence is nearest the actual exception.
    Feeds evidence.py's targeted-repair localization the same way
    verifier_execution's static findings already do.
    """

    pattern = re.compile(
        r'File\s+"[^"]*'
        + re.escape(f"scene_{stem}.py")
        + r'",\s*line\s+(\d+)'
    )

    matches = pattern.findall(message)

    return int(matches[-1]) if matches else None


def _geometry_gate_items(message: str) -> list[str] | None:
    """Extract the itemized diagnostics of a runtime geometry-gate crash.

    Returns the finding lines (without the ``P2R_GEOMETRY_OVERLAP_BLOCKING:``
    marker or the trailing repair-hint trailer), or ``None`` when ``message``
    is not a geometry-gate failure.
    """
    marker = "P2R_GEOMETRY_OVERLAP_BLOCKING:"
    idx = message.find(marker)
    if idx < 0:
        return None

    body = message[idx + len(marker):]
    # The guard appends a "Repair with layout-only changes: ..." trailer;
    # the itemized findings precede it.
    trailer = "Repair with layout-only changes:"
    cut = body.find(trailer)
    if cut >= 0:
        body = body[:cut]

    items = [
        line.lstrip("- ").strip()
        for line in body.strip().splitlines()
        if line.strip().lstrip("- ").strip()
    ]
    return items or ["stable frame rejected by the runtime geometry gate"]


def _render_env_current(project_dir) -> bool:
    """Whether cached section clips were produced by the current toolchain.

    Reads ``build/manim/.p2r_render_env.json`` (written by
    :func:`prompt2render.visuals.manim_scene`). A missing stamp means the clip
    predates stamping -- treated as current, so adding this feature never
    invalidates an existing project. A present-but-different stamp means the
    targeted Manim version or the encoder settings changed, so the clip must
    be re-rendered rather than reused from another toolchain.
    """
    import json

    from .... import manimver

    stamp = project_dir / "build" / "manim" / ".p2r_render_env.json"
    if not stamp.exists():
        return True
    try:
        recorded = json.loads(stamp.read_text(encoding="utf-8"))
    except Exception:
        return True
    return recorded == manimver.render_env_stamp()


_QUALITY_ORDER = "lmhpk"


def _lower_quality(a: str, b: str) -> str:
    """The lower of two Manim quality letters (unknown letters lose)."""
    rank = lambda q: _QUALITY_ORDER.find(q) if q in _QUALITY_ORDER else 99
    return a if rank(a) <= rank(b) else b


class RendererManimPlugin(Plugin):
    """Render Manim scenes.

    This plugin also preserves the manual Manim escape hatch:

        prompt2render manim <slug> <pyfile> <scene> <index>

    Automatic rendering operates only on accepted/generated code artifacts.
    Rendering failure becomes a blocking finding for repair_router.
    """

    name = "renderer_manim"

    def declare_dependencies(self) -> list[str]:
        return [
            "code_artifacts",
            # Without this, renderer_manim and verifier_execution are mere
            # sibling consumers of code_artifacts with no ordering between
            # them, so "verify before render" held only by accident of
            # registry list order. Depending on the field verifier_execution
            # actually publishes makes the topological sort put it first
            # unconditionally, so a scene can never reach the Manim CLI
            # before its generated code has passed (or been repaired past)
            # the pre-flight static check.
            "static_code_verified",
        ]

    def declare_effects(self) -> list[str]:
        return [
            "render_artifacts",
            "check_results",
        ]

    def _record_render_failure(
        self,
        context: SceneContext,
        stem: str,
        error: Exception | str,
    ) -> None:
        from ...finding import (
            Category,
            Finding,
            Severity,
            next_finding_id,
        )

        message = str(error)

        line = _crash_line_in_scene(message, stem)

        gate_items = _geometry_gate_items(message)
        if gate_items is not None:
            # The runtime geometry guard (text/text, text/geometry, and
            # caption/title band intrusion, measured with real Manim
            # bounding boxes after every settled play) rejected a stable
            # frame. This is a deterministic geometric defect, not a code
            # crash: report it as LAYOUT so the repair router applies the
            # layout-only contract (reposition/resize/reflow) instead of
            # the STRUCTURAL crash contract (which protects layout and
            # would forbid the fix). Never budget-downgraded: a real
            # overlap does not become less true by running out of tries.
            detail = "\n- ".join(gate_items)
            where = f" (scene_ line {line})" if line is not None else ""
            finding = Finding(
                finding_id=next_finding_id(
                    "manim"
                ),
                scene_id=stem,
                category=Category.LAYOUT,
                severity=Severity.BLOCKING,
                message=(
                    "Runtime geometry gate rejected a settled frame"
                    f"{where}:\n- {detail}"
                ),
            )

            result = finding.as_check_result()
            result["finding_type"] = "overlap"
            result["layout_subtype"] = "OVERLAP"
            result["origin"] = "deterministic"

            if line is not None:
                result["line"] = line
        else:
            # Graceful 3D -> 2D fallback signal: when the failure is
            # 3D-specific (ThreeDScene/camera/surface), the repair loop may
            # regenerate the SAME explanation as a 2D Scene instead of
            # retrying doomed 3D. The finding stays BLOCKING; the hint only
            # steers the repair contract.
            fallback_hint = ""
            try:
                from ....renderers.manim_mode import is_3d_failure
                if is_3d_failure(message):
                    fallback_hint = (
                        "\n[fallback] This failure looks 3D-specific "
                        "(ThreeDScene/camera/surface). If the next repair "
                        "still fails, regenerate as 2D Scene with the same "
                        "narration beats: keep titles/equations fixed, "
                        "replace volumetric geometry with diagrams, drop "
                        "camera moves."
                    )
            except Exception:
                fallback_hint = ""
            finding = Finding(
                finding_id=next_finding_id(
                    "manim"
                ),
                scene_id=stem,
                category=Category.RENDER,
                severity=Severity.BLOCKING,
                message=(
                    "Manim compilation/render failed:\n"
                    f"{message}"
                    f"{fallback_hint}"
                ),
            )

            result = finding.as_check_result()
            result["finding_type"] = "manim_crash"
            try:
                from ....renderers.manim_mode import is_3d_failure as _is3d
                if _is3d(message):
                    result["suggest_2d_fallback"] = True
            except Exception:
                pass

            if line is not None:
                result["line"] = line

        context.check_results.setdefault(
            self.name,
            [],
        ).append(result)

        context.render_artifacts[stem] = (
            RenderArtifact(
                stem=stem,
                outdir=context.project_dir,
                manifest=[],
            )
        )

    def _hydrate_render_artifact_from_disk(
        self,
        context: SceneContext,
        stem: str,
        artifact: CodeArtifact,
    ) -> RenderArtifact | None:
        """Recover an already-rendered ``sections/<stem>.mp4`` from a prior
        process into this run's (otherwise process-local) render_artifacts,
        so an unchanged scene is not re-rendered every harness invocation.

        Mirrors generator_manim's own on-disk code cache (same file, a few
        hundred lines up): that cache already makes "code unchanged" a
        no-op, but the renderer previously had no matching check, so an
        identical code artifact still triggered a full Manim re-render
        (minutes per scene) on every run. Applies the same staleness rule
        generator_manim uses for align vs. code: if the code is newer than
        the clip, the clip is stale and must not be treated as cached.
        """

        if not context.project_dir:
            return None

        clip = context.project_dir / "sections" / f"{stem}.mp4"

        if not clip.exists():
            return None

        try:
            if artifact.path and artifact.path.exists():
                if artifact.path.stat().st_mtime > clip.stat().st_mtime + 1.0:
                    return None
        except OSError:
            return None

        if not _render_env_current(context.project_dir):
            from .... import cfg as _cfg

            _cfg.say(
                f"section {stem}: cached clip predates the current "
                "Manim/encoder settings; re-rendering"
            )
            return None

        from .... import cfg

        cfg.say(
            f"section {stem}: render cached, skipping"
        )

        return RenderArtifact(
            stem=stem,
            outdir=clip.parent,
            clip=clip,
            manifest=[
                {
                    "png": None,
                    "mp4": str(clip),
                }
            ],
            source_revision=lineage.current_revision(
                context,
                stem,
            ),
        )

    def _hydrate_threejs(
        self,
        context: SceneContext,
        stem: str,
        artifact: CodeArtifact,
        candidate_dir,
    ):
        """Reference a pre-rendered Three.js/Hybrid clip as a render artifact.

        Mirrors the disk-hydrate shape (clip + manifest mp4 entry) so the
        finish assembly and temporal verifier consume it identically.
        Returns a RenderArtifact, or raises RuntimeError when no clip is
        available (an honest render failure, never a Manim crash).
        """
        sidecar_clip = (
            artifact.path.with_suffix(".mp4")
            if artifact.path is not None
            else None
        )

        if candidate_dir is not None:
            dest = Path(candidate_dir) / f"{stem}.mp4"
            if sidecar_clip is not None and sidecar_clip.exists():
                try:
                    if (not dest.exists() or sidecar_clip.stat().st_mtime >
                            dest.stat().st_mtime):
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        import shutil
                        shutil.copy2(sidecar_clip, dest)
                except OSError as exc:
                    raise RuntimeError(
                        f"threejs candidate clip staging failed: {exc}"
                    ) from exc
            if not dest.exists():
                raise RuntimeError(
                    f"threejs candidate clip missing for section {stem}"
                )
        else:
            dest = context.project_dir / "sections" / f"{stem}.mp4"
            if not dest.exists() and sidecar_clip is not None \
                    and sidecar_clip.exists():
                try:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    import shutil
                    shutil.copy2(sidecar_clip, dest)
                except OSError as exc:
                    raise RuntimeError(
                        f"threejs clip staging failed: {exc}"
                    ) from exc
            if not dest.exists():
                raise RuntimeError(
                    f"threejs clip missing for section {stem}: {dest}"
                )

        return RenderArtifact(
            stem=stem,
            outdir=dest.parent,
            clip=dest,
            manifest=[{"png": None, "mp4": str(dest)}],
            source_revision=lineage.current_revision(context, stem),
        )

    def _render_one(
        self,
        context: SceneContext,
        script,
        artifact: CodeArtifact,
        section,
        quality: str,
    ):
        """Render one scene. Pure w.r.t. ``context`` so it is safe inside a
        thread pool — returns ``(stem, artifact_or_None, failure_or_None)``
        and lets the caller apply results sequentially afterwards."""
        stem = artifact.stem

        # With a repair candidate open, render into the sidecar workspace so
        # the accepted sections/NN.mp4 survives an unproven regeneration.
        candidate_dir = (
            context.candidate.render_dir
            if workspace.is_candidate_open(context, stem)
            else None
        )

        # Three.js/Hybrid sections arrive with a pre-rendered clip (captured
        # at generation time): hydrate it like a cached Manim render. Never
        # feed the JSON artifact to the Manim CLI. Failures return the
        # standard (stem, None, failure) tuple -- pool.map must never see
        # an exception escape and take down the whole render stage.
        if artifact.path is not None and str(artifact.path).endswith(
            ".threejs.json"
        ):
            try:
                return stem, self._hydrate_threejs(
                    context, stem, artifact, candidate_dir,
                ), None
            except Exception as exc:
                return stem, None, str(exc)

        # Two-tier rendering: a repair candidate is rendered at draft quality
        # (most are rolled back -- ~90% in the journals), and only an
        # accepted one is re-rendered at full quality (render_final).
        if candidate_dir is not None:
            quality = _lower_quality(quality, self._repair_quality())

        try:
            # A scene's guard bakes in at generation, so a scene written
            # before a guard improvement keeps the old one. Render a copy
            # carrying the current runtime safety net instead of spending a
            # regeneration to pick it up; the source hash -- which the
            # verifier caches key on -- is deliberately left alone.
            from .motion_compiler import render_time_preamble

            out = manim_scene(
                context.project_dir,
                script,
                render_time_preamble(artifact.path),
                f"Scene{stem}",
                section.index,
                out_dir=candidate_dir,
                quality=quality,
                # Stable across every repair attempt for this stem (unlike
                # out_dir, a fresh sidecar directory each time -- see
                # workspace.py's candidate lifecycle) so Manim's own per-
                # animation cache can actually hit for the animations a
                # targeted repair leaves untouched, instead of every
                # attempt re-rendering from the first self.play() call.
                media_dir=workspace.render_cache_dir(context.project_dir, stem),
            )

            return stem, RenderArtifact(
                stem=stem,
                outdir=out.parent,
                # `clip` is what RendererManimFinishPlugin reads to
                # assemble the programme. It used to be left unset here
                # while only the manifest carried the path, so the
                # finish stage always saw an empty clip map and could
                # never produce out/final.mp4. Both are written now.
                clip=out,
                manifest=[
                    {
                        "png": None,
                        "mp4": str(out),
                        "quality": quality,
                    }
                ],
                source_revision=lineage.current_revision(
                    context,
                    stem,
                ),
            ), None

        except SystemExit as exc:
            # visuals.manim_scene historically calls sys.exit().
            return stem, None, str(exc)

        except Exception as exc:
            return stem, None, str(exc)

    def _quality(self) -> str:
        q = self.config.get("quality")
        if not q:
            q = os.environ.get("P2R_MANIM_QUALITY", "h")
        return str(q).lower()

    def _repair_quality(self) -> str:
        q = self.config.get("repair_quality") or os.environ.get("P2R_REPAIR_QUALITY", "m")
        return str(q).lower()

    def render_final(self, context: SceneContext, stem: str) -> bool:
        """Re-render an accepted repair (drafted at ``repair_quality``) at the
        delivery quality, into the canonical ``sections/``. Returns False and
        keeps the draft clip if the full-quality render fails."""
        render = context.render_artifacts.get(stem)
        drafted = render is not None and any(
            isinstance(m, dict) and m.get("quality") not in (None, self._quality())
            for m in (render.manifest or [])
        )
        artifact = context.code_artifacts.get(stem)
        if not drafted or artifact is None or not artifact.path or workspace.is_candidate_open(context, stem):
            return False
        script = parse_script(context.prompt)
        section = _find_section(script, stem)
        if section is None:
            return False
        from .... import cfg as _cfg

        _cfg.say(f"section {stem}: repair accepted -- rendering at {self._quality()}-quality")
        _, out, failure = self._render_one(context, script, artifact, section, self._quality())
        if failure is not None or out is None:
            _cfg.warn(f"section {stem}: full-quality render failed, keeping the draft clip: {failure}")
            return False
        context.render_artifacts[stem] = out
        return True

    def _jobs(self) -> int:
        from .... import cfg

        value = self.config.get("jobs")
        if value in (None, "", 0, "0"):
            value = cfg.env_int("P2R_MANIM_JOBS", 0)
        if value in (None, "", 0, "0"):
            # Matches the shipped config default (4) instead of silently
            # falling back to serial rendering when the key is absent.
            value = max(1, min(4, (os.cpu_count() or 1) // 2))
        try:
            n = int(value)
        except (TypeError, ValueError):
            return 1
        return max(1, n)

    def run(
        self,
        context: SceneContext,
    ) -> SceneContext:

        # ---------------------------------------------------------------
        # Manual escape hatch
        # ---------------------------------------------------------------

        py_file = self.config.get(
            "py_file"
        )

        scene = self.config.get(
            "scene"
        )

        index = self.config.get(
            "index"
        )

        script = parse_script(
            context.prompt
        )

        if (
            py_file
            and scene
            and index is not None
        ):
            try:
                numeric_index = int(index)
            except (
                TypeError,
                ValueError,
            ) as exc:
                raise ValueError(
                    f"Invalid Manim index: {index}"
                ) from exc

            out = manim_scene(
                context.project_dir,
                script,
                Path(py_file),
                str(scene),
                numeric_index,
                quality=self._quality(),
            )

            stem = (
                f"{numeric_index:02d}"
            )

            context.render_artifacts[stem] = (
                RenderArtifact(
                    stem=stem,
                    outdir=out.parent,
                    clip=out,
                    manifest=[
                        {
                            "png": None,
                            "mp4": str(out),
                        }
                    ],
                    source_revision=lineage.current_revision(
                        context,
                        stem,
                    ),
                )
            )

            return context

        # ---------------------------------------------------------------
        # Automatic rendering
        # ---------------------------------------------------------------

        if not context.code_artifacts:
            return context

        # Preserve successful renders unless this scene is explicitly
        # being repaired.  HITL rejects are treated as repairs so the
        # sections listed in hitl_feedback.json are always re-rendered to
        # a fresh clip before any assembly decision.
        repair_context = getattr(
            context,
            "repair_context",
            {},
        )
        hitl_rejects_r, locked_r = hitl_status_sets(context.project_dir)

        tasks = []

        for stem, artifact in list(
            context.code_artifacts.items()
        ):

            if (
                not artifact.path
                or not artifact.path.exists()
            ):
                continue

            if (
                artifact.accepted is False
                and stem not in repair_context
            ):
                # Generated code exists but has not yet passed downstream
                # code/semantic acceptance. It may still be rendered for
                # verification depending on the surrounding pipeline, so
                # we intentionally do not reject it here.
                pass

            existing = context.render_artifacts.get(
                stem
            )

            if existing is None:
                existing = self._hydrate_render_artifact_from_disk(
                    context,
                    stem,
                    artifact,
                )

                if existing is not None:
                    context.render_artifacts[stem] = existing

            # A locked (hitl "accept") stem with an existing render is done —
            # skip unconditionally, even if a stray repair_context/reject
            # entry would otherwise force a re-render. Its code never
            # changes once locked (see the generator's own lock check), so
            # the only thing a forced re-render could do here is burn time
            # reproducing the same clip.
            if existing and existing.manifest and stem in locked_r:
                continue

            if (
                existing
                and existing.manifest
                and stem not in repair_context
                and stem not in hitl_rejects_r
            ):
                continue

            section = _find_section(
                script,
                stem,
            )

            if section is None:
                continue

            tasks.append((artifact, section))

        # Manim rendering is the single most expensive stage: each scene is a
        # separate Manim subprocess. Run several at once (the stage was
        # serially one-at-a-time before, which is where the hour went). The
        # workers are pure w.r.t. ``context``; results are applied here,
        # sequentially, so there is no shared-state race.
        quality = self._quality()
        jobs = self._jobs()

        if tasks:
            if jobs > 1 and len(tasks) > 1:
                n = max(1, min(jobs, len(tasks)))
                from .... import cfg as _cfg

                _cfg.say(
                    f"rendering {len(tasks)} Manim scenes, "
                    f"{n} at a time ({quality}-quality)"
                )
                with ThreadPoolExecutor(max_workers=n) as pool:
                    results = list(
                        pool.map(
                            lambda t: self._render_one(
                                context, script, t[0], t[1], quality
                            ),
                            tasks,
                        )
                    )
            else:
                results = [
                    self._render_one(context, script, t[0], t[1], quality)
                    for t in tasks
                ]

            for stem, artifact, failure in results:
                if failure is not None:
                    from .... import cfg as _cfg

                    _cfg.warn(
                        f"Manim render failed for {stem}: {failure}"
                    )
                    self._record_render_failure(context, stem, failure)
                elif artifact is not None:
                    context.render_artifacts[stem] = artifact

        return context

    def _default_gate(self) -> bool:
        # Rendering is not an upstream quality gate.
        return False


# ---------------------------------------------------------------------------
# Generator
# ---------------------------------------------------------------------------


#: Characters that mean the author was typesetting mathematics. In a Pango
#: ``Text`` they render as literal glyphs in the body font -- upright where
#: they should be italic, with word spacing instead of math spacing -- next
#: to real ``MathTex`` in the same frame. Arrows and the ASCII ``<``/``>``
#: are excluded: they read fine as prose connectors and appear constantly in
#: flow diagrams.
_MATH_GLYPHS_IN_TEXT = "×÷≤≥≈≠√∑∏∫∞∂αβγδεθλμνρσφχψωΓΔΘΛΞΠΣΦΨΩ"

_TEXT_MATH_PATTERNS = (
    (
        re.compile(r"[A-Za-z0-9)\]]\^"),
        "superscript written as a caret",
        'a "^" renders as a literal caret in Text',
    ),
    (
        # $...$ pasted into Text: the dollars (and any backslash command
        # inside) render as literal glyphs instead of typeset math.
        re.compile(r"\$[^$\n]+\$"),
        "LaTeX math delimited by $...$",
        '"$" delimiters render literally in Text -- strip them and put '
        "the math in p2r_tex()/MathTex()",
    ),
    (
        # \(...\) pasted into Text: same failure as $...$.
        re.compile(r"\\\([^\\\n]*?\\\)"),
        r"LaTeX math delimited by \(...\)",
        r'"\(...\)" renders literally in Text -- put the math in '
        "p2r_tex()/MathTex()",
    ),
    (
        # A backslash LaTeX command (\frac, \sigma, \sqrt, ...) inside
        # Text renders as literal backslash + letters. Real newline/tab
        # escapes ("\n", "\t") are actual control characters in the AST
        # value, never a backslash followed by a letter, so they cannot
        # match; prose essentially never contains a backslash either.
        re.compile(
            r"\\(frac|d?frac|tfrac|sqrt|sum|prod|int|oint|lim|log|ln|exp|"
            r"sin|cos|tan|sigma|Sigma|theta|Theta|mu|nu|pi|Pi|alpha|beta|"
            r"gamma|Gamma|delta|Delta|lambda|Lambda|omega|Omega|phi|Phi|"
            r"psi|Psi|chi|varepsilon|rho|tau|zeta|eta|kappa|times|cdot|"
            r"div|pm|mp|geq|leq|neq|approx|equiv|propto|infty|partial|"
            r"nabla|forall|exists|subset|supset|cap|cup|vee|wedge|langle|"
            r"rangle|left|right|overline|underline|hat|bar|dot|ddot|vec|"
            r"mathbf|mathit|mathrm|mathsf|mathtt|mathcal|text|binom)"
            r"(?![A-Za-z])"
        ),
        "LaTeX command",
        r'a "\\command" renders literally in Text -- put the math in '
        "p2r_tex()/MathTex()",
    ),
    (
        # A subscript has a single-character base: d_k, W_1, x_i, d_model.
        # Requiring that boundary keeps snake_case identifiers on screen
        # ("attention_scores", "learning_rate") out of the results -- they
        # are names being displayed, not mathematics.
        re.compile(r"(?<![A-Za-z0-9_])[A-Za-z]_[A-Za-z0-9(]"),
        "subscript written as an underscore",
        'an "_" renders as a literal underscore in Text',
    ),
    (
        re.compile(f"[{_MATH_GLYPHS_IN_TEXT}]"),
        "mathematical symbol",
        "the glyph is drawn in the body font, not the math font",
    ),
)


def _text_typography_lint(code: str) -> list[tuple[str, bool]]:
    """Find text that will not render as the mathematics it is meant to be.

    Returns ``(issue, blocking)`` pairs. Math typeset through ``Text`` is
    blocking -- it is a visible defect on the frame and the fix (move it into
    ``MathTex``) is mechanical. Multi-space padding is advisory: the
    deterministic normalizer already collapses it in prose, and what survives
    is numeric column alignment, which is a layout smell rather than a
    guaranteed defect.
    """

    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []

    issues: list[tuple[str, bool]] = []
    seen: set[str] = set()

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue

        func = node.func
        name = (
            func.id if isinstance(func, ast.Name)
            else func.attr if isinstance(func, ast.Attribute)
            else ""
        )
        if name not in {"Text", "MarkupText", "Paragraph"}:
            continue

        for arg in node.args:
            if not (isinstance(arg, ast.Constant) and isinstance(arg.value, str)):
                continue

            value = arg.value
            excerpt = value if len(value) <= 60 else value[:57] + "..."

            for pattern, label, why in _TEXT_MATH_PATTERNS:
                match = pattern.search(value)
                if not match:
                    continue

                key = f"{label}:{excerpt}"
                if key in seen:
                    continue
                seen.add(key)

                issues.append((
                    f"{label} ({match.group(0)!r}) inside {name}() on line "
                    f"{arg.lineno}: {excerpt!r} -- {why}. Put the "
                    f"mathematics in MathTex(), or use Tex() with the math "
                    f"between $...$, and keep {name}() for prose.",
                    True,
                ))

            if re.search(r"\S  +\S", value):
                key = f"spacing:{excerpt}"
                if key not in seen:
                    seen.add(key)
                    issues.append((
                        f"padded spacing inside {name}() on line "
                        f"{arg.lineno}: {excerpt!r} -- runs of spaces do not "
                        f"align reliably in a proportional font. Align with "
                        f"VGroup(...).arrange(...) or a real table/matrix.",
                        False,
                    ))

    return issues


#: A single on-screen Text/Paragraph literal longer than this is treated as
#: a full narration sentence pasted on screen -- it will overflow its zone
#: or collide. In-frame captions must be short keyword phrases; the full
#: narration belongs in the SRT, not on the frame.
MAX_INLINE_TEXT_CHARS = 120

#: Below this font size on-screen text is unreadable at 1080p.
MIN_TEXT_FONT_SIZE = 18


def _text_layout_lint(code: str) -> list[tuple[str, bool]]:
    """Detect common caption accumulation patterns before expensive rendering.

    Returns ``(issue, blocking)`` pairs, mirroring
    :func:`_text_typography_lint`.
    """
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []

    captions: list[tuple[str, int]] = []
    text_count = 0
    issues: list[tuple[str, bool]] = []
    seen: set[str] = set()

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = (
            func.id if isinstance(func, ast.Name)
            else func.attr if isinstance(func, ast.Attribute)
            else ""
        )
        if name not in {"Text", "Paragraph"}:
            continue

        first = node.args[0] if node.args else None
        literal = (
            first.value
            if isinstance(first, ast.Constant) and isinstance(first.value, str)
            else ""
        )
        # f-strings and concatenations are still measurable when every part
        # is a literal.
        if not literal and isinstance(first, ast.JoinedStr):
            parts = [
                v.value for v in first.values
                if isinstance(v, ast.Constant) and isinstance(v.value, str)
            ]
            literal = "".join(parts)

        lineno = getattr(node, "lineno", "?")

        if len(literal) > MAX_INLINE_TEXT_CHARS:
            excerpt = literal if len(literal) <= 60 else literal[:57] + "..."
            key = f"long:{excerpt}"
            if key not in seen:
                seen.add(key)
                issues.append((
                    f"over-long on-screen text ({len(literal)} chars) in "
                    f"{name}() on line {lineno}: {excerpt!r} -- a full "
                    f"narration sentence pasted on screen overflows its "
                    f"zone or collides. Use a short keyword caption "
                    f"(<= ~60 chars, <= 2 lines); the full narration "
                    f"belongs in the SRT, not on the frame.",
                    True,
                ))

        for kw in node.keywords:
            if kw.arg != "font_size":
                continue
            if isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, (int, float)):
                if kw.value.value < MIN_TEXT_FONT_SIZE:
                    excerpt = literal if len(literal) <= 60 else literal[:57] + "..."
                    key = f"tiny:{excerpt}:{lineno}"
                    if key not in seen:
                        seen.add(key)
                        issues.append((
                            f"tiny font_size={kw.value.value} in {name}() on "
                            f"line {lineno}: {excerpt!r} -- unreadable at "
                            f"1080p. Use font_size >= {MIN_TEXT_FONT_SIZE}, "
                            f"preferably 20-26 for labels.",
                            False,
                        ))

    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Call):
            continue
        func = node.value.func
        name = (
            func.id if isinstance(func, ast.Name)
            else func.attr if isinstance(func, ast.Attribute)
            else ""
        )
        if name not in {"Text", "Paragraph"}:
            continue

        text_count += 1
        for target in node.targets:
            if isinstance(target, ast.Name) and re.fullmatch(r"caption(?:_\d+)?", target.id):
                captions.append((target.id, node.lineno))

    if captions:
        # The recommended caption update is a cross-fade SWAP:
        # self.play(FadeOut(old_caption), FadeIn(new_caption)) with the new
        # name adopted by the persistent `caption` variable. A caption name
        # therefore counts as a second SIMULTANEOUS caption only when it is
        # shown (FadeIn/Write/Create/self.add) by a call that retires
        # (FadeOut or morph source) no OTHER caption name. Morph targets
        # never count as "shown", so legacy Transform updates pass this
        # structural gate (the LAYOUT contract prompt still rejects caption
        # Transforms: glyph-by-glyph morphs render as scrambled text).
        caption_names = {name for name, _ in captions}

        morphs = {
            "Transform",
            "ReplacementTransform",
            "TransformMatchingTex",
            "TransformFromCopy",
            "ClockwiseTransform",
            "CounterclockwiseTransform",
        }

        show_ops = {
            "FadeIn",
            "Write",
            "Create",
            "GrowFromCenter",
            "AddTextWordByWord",
            "ShowIncreasingSubsets",
        }

        def _func_name(call: ast.Call) -> str:
            func = call.func
            return (
                func.id if isinstance(func, ast.Name)
                else func.attr if isinstance(func, ast.Attribute)
                else ""
            )

        def _cap(node) -> str | None:
            if isinstance(node, ast.Name) and node.id in caption_names:
                return node.id
            return None

        flagged: set[str] = set()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            outer = _func_name(node)
            if outer not in {"play", "add"}:
                continue
            shown: set[str] = set()
            retired: set[str] = set()
            if outer == "add":
                for arg in node.args:
                    name = _cap(arg)
                    if name:
                        shown.add(name)
            else:
                for anim in node.args:
                    if not isinstance(anim, ast.Call):
                        continue
                    fname = _func_name(anim)
                    first = _cap(anim.args[0]) if anim.args else None
                    second = (
                        _cap(anim.args[1]) if len(anim.args) > 1 else None
                    )
                    if fname == "FadeOut":
                        if first:
                            retired.add(first)
                    elif fname in morphs:
                        if first:
                            retired.add(first)
                        if fname == "ReplacementTransform" and second:
                            shown.add(second)
                    elif fname in show_ops and first:
                        shown.add(first)
            # Only another caption's retirement legitimizes this call's
            # shows -- and the persistent `caption` name's own birth is
            # never a violation.
            if shown and not (retired - shown):
                flagged |= shown - {"caption"}

        if flagged:
            issues.append((
                "multiple caption objects detected: "
                + ", ".join(sorted(flagged))
                + "; swap captions in one play call with "
                  "self.play(FadeOut(old_caption), FadeIn(new_caption)) and "
                  "reassign the persistent `caption` variable (never "
                  "Transform a caption between different texts)",
                True,
            ))

    if text_count >= 8:
        issues.append((
            f"{text_count} Text/Paragraph objects detected; ensure auxiliary "
            "labels are anchored and explicitly removed when obsolete",
            False,
        ))

    return issues
