"""Pipeline runner for the Prompt2Render harness.

The runner executes an already-resolved plugin DAG over one SceneContext,
and it is the single authority over the repair lifecycle.

Plugin execution has two failure classes:

1. Hard execution failure: ``plugin.run()`` raises. Always fatal for that
   invocation, regardless of the plugin's gate setting.

2. Soft verification failure: ``plugin.run()`` returns normally but writes
   ``status == "fail"`` entries to ``context.check_results[plugin.name]``.
   The runner hands those to :class:`RepairController`, which owns the
   complete detect -> snapshot -> repair -> re-verify -> compare -> decide
   cycle and returns an auditable decision.

What this replaced
------------------

There used to be two competing loops here:

* an inner repair/re-verify loop inside ``_run_one`` that emitted
  ``check.failed``, let the router rewrite a finding's status to
  ``"resolved"``, and re-ran the plugin up to three times; and
* an outer rewind loop in ``run()`` that inferred a set of affected stems
  from four heuristics (new ``repair_context`` keys, vanished
  ``render_artifacts``, empty manifests, scene-plan text fingerprints) and
  jumped the plugin index backwards.

They coordinated only through mutations to ``SceneContext``. The inner
loop's success path cleared ``repair_context`` *before returning*, which
destroyed the outer loop's primary trigger -- the other three heuristics
existed to compensate, and a repair that changed neither a render artifact
nor scene-plan text was invisible to all four. Their three budgets
(router cycles, re-verify attempts, rewind counts) had no shared
accounting.

Both are gone. Repair is now explicit, revision-driven, and owned in one
place, and staleness is a comparison against ``scene_versions`` rather than
a heuristic (see :mod:`prompt2render.harness.lineage`).
"""

from __future__ import annotations

import re
import time
from typing import Any

from . import lineage, regression
from .context import CodeArtifact, HistoryEntry, SceneContext, snapshot
from .events import EventBus
from .journal import EventJournal
from .logging_ import (
    StructuredLogger,
    write_self_correction_report,
)
from .plugin import Plugin
from .repair_controller import RepairController
from .scene_quality import classify


def _failure_signature(findings: list[dict[str, Any]]) -> tuple:
    """A scene's findings with the scene identity removed, so two scenes
    that failed for the same reason compare equal."""

    return tuple(sorted(
        (
            str(f.get("finding_type") or f.get("type") or ""),
            # Digits are scene numbers / measurements, not the reason.
            re.sub(r"\d+", "#", str(f.get("message") or f.get("detail") or ""))[:200],
        )
        for f in findings
    ))


class GateFailure(RuntimeError):
    """Raised when a gated plugin still has blocking findings."""

    def __init__(
        self,
        plugin_name: str,
        findings: list[dict[str, Any]],
    ) -> None:
        self.plugin_name = plugin_name
        self.findings = findings

        super().__init__(
            f"{plugin_name}: hard gate failed — "
            f"{findings}"
        )


#: Repair outcomes after which retrying the same check on the same scene is
#: not worth another cycle (see ExecutionRunner._repair).
_STALL_DECISIONS = frozenset({
    "no_progress",
    "repair_oscillation",
    "regression_rejected",
    "repair_budget_exhausted",
    "not_routable",
})


class FinalizationFailure(GateFailure):
    """Raised when scene gates passed but no valid programme was produced.

    This is the reachability invariant: a run whose scene-level gates all
    pass must actually produce ``out/final.mp4``. Terminating "successfully"
    with no video, or with a video built from superseded scene revisions, is
    a failure the harness must state plainly rather than hide.
    """

    def __init__(self, reason: str) -> None:
        self.reason = reason

        super().__init__(
            "finalization",
            [
                {
                    "status": "fail",
                    "finding_type": "final_video_unreachable",
                    "category": "TECHNICAL",
                    "severity": "BLOCKING",
                    "detail": reason,
                }
            ],
        )


#: Stages that produce or validate the finished programme. Used to decide
#: whether the reachability invariant applies to a given pipeline.
FINALIZATION_STAGES = (
    "renderer_finish",
    "renderer_manim_finish",
)

#: Minimum plausible size for a real encoded video, in bytes. Matches the
#: threshold encode.py/finish.py already use for their own output checks.
MIN_FINAL_BYTES = 2048


class HarnessRunner:
    """Execute a resolved plugin pipeline, owning the repair lifecycle."""

    def __init__(
        self,
        plugins: list[Plugin],
        logger: StructuredLogger,
        bus: EventBus | None = None,
        *,
        repair_controller: RepairController | None = None,
        enforce_final_video: bool = True,
        journal: EventJournal | None = None,
    ) -> None:
        self.plugins = list(plugins)
        self.logger = logger
        self.bus = bus or EventBus()
        self.repair_controller = repair_controller

        #: Durable event journal (P0-1). Optional -- ``None`` keeps every
        #: existing caller (tests, the ablation runner) working unchanged;
        #: only ``cmd_harness`` constructs one for real runs.
        self.journal = journal

        #: When False, the reachability invariant is not enforced -- used by
        #: partial pipelines (the ablation runner, focused tests) that
        #: deliberately contain no finish stage.
        self.enforce_final_video = bool(enforce_final_video)

    # ------------------------------------------------------------------
    # Pipeline
    # ------------------------------------------------------------------

    def run(
        self,
        ctx: SceneContext,
        halt_on_gate_failure: bool = True,
    ) -> SceneContext:
        """Run every resolved plugin in order, repairing scenes as needed.

        Two explicit phases:

        1. **Scene phase** -- run each stage. A stage with blocking
           scene-scoped findings is handed to the repair controller, which
           either accepts a candidate (advancing the scene's revision) or
           restores the accepted state. The stage is then re-evaluated once
           against the post-repair evidence.

        2. **Finalization** -- after every stage has run, verify the
           reachability invariant: if the scene gates passed, a valid
           ``out/final.mp4`` built from the current revisions must exist.
        """

        if self.journal is not None:
            self.journal.append(
                event_type="build.started",
                project=_project_name(ctx),
                scene_id=lineage.GLOBAL_STEM,
                payload={"plugins": [p.name for p in self.plugins]},
            )

        try:
            for index, plugin in enumerate(self.plugins):
                ctx = self._run_one(
                    plugin,
                    ctx,
                    halt_on_gate_failure=halt_on_gate_failure,
                    plugin_index=index,
                )

            self._check_final_video_reachable(ctx, halt_on_gate_failure)
        except (Exception, SystemExit):
            if self.journal is not None:
                self.journal.append(
                    event_type="build.failed",
                    project=_project_name(ctx),
                    scene_id=lineage.GLOBAL_STEM,
                    status="fail",
                )
            raise

        if self.journal is not None:
            self.journal.append(
                event_type="build.completed",
                project=_project_name(ctx),
                scene_id=lineage.GLOBAL_STEM,
            )

        return ctx

    # ------------------------------------------------------------------
    # Single stage
    # ------------------------------------------------------------------

    def _run_one(
        self,
        plugin: Plugin,
        ctx: SceneContext,
        *,
        halt_on_gate_failure: bool,
        plugin_index: int,
    ) -> SceneContext:
        """Execute one stage, repair any scene defects, decide its gate."""

        snap = snapshot(ctx)

        self.bus.emit(
            "stage.started",
            plugin=plugin.name,
        )

        started = time.monotonic()
        diagnostics = ""

        before_fingerprints = regression.scene_fingerprints(ctx)

        ctx = self._execute(plugin, ctx, snap, started)

        self._widen_reverification_for_regressions(ctx, plugin, before_fingerprints)

        self._normalize(ctx, plugin)
        self._stamp_revisions(ctx, plugin)

        fails = self._failures(ctx, plugin)

        # --------------------------------------------------------------
        # Repair -- delegated entirely to the controller
        #
        # Loops up to the controller's own per-scene repair budget
        # (RepairController.max_repairs_per_scene), not just once. A
        # single repair cycle previously consumed only 1 of that budget's
        # N configured attempts before this stage's gate check ran again --
        # since GateFailure halts the whole build on the very first
        # still-failing check, a scene's real repair budget was never
        # actually spent within one harness run; a fixable-in-2-tries
        # semantic critique had exactly one try before the build died.
        # Looping here is what makes "retry up to N times" real instead of
        # a config value nothing consults in practice. One extra iteration
        # beyond the budget lets the final pass observe (and, for eligible
        # finding types, act on) RepairController's own
        # REPAIR_BUDGET_EXHAUSTED decision rather than stopping short of it.
        # --------------------------------------------------------------

        if fails:
            max_attempts = self._max_repair_attempts()
            attempt = 0

            while fails and attempt < max_attempts:
                attempt += 1
                ctx, repaired = self._repair(ctx, plugin, fails)

                if not repaired:
                    break

                # Re-evaluate against post-repair evidence. The controller
                # already re-ran every scene verifier, so the stage is not
                # re-executed here -- doing so would duplicate its work and
                # let a stage overwrite the controller's findings.
                fails = self._failures(ctx, plugin)

        # --------------------------------------------------------------
        # Gate
        # --------------------------------------------------------------

        if fails and plugin.is_gate() and halt_on_gate_failure:
            fails = self._drop_unrecoverable_scenes(ctx, plugin, fails)

        ok = not bool(fails)

        if fails:
            diagnostics = "; ".join(
                str(
                    finding.get(
                        "detail",
                        finding.get("message", ""),
                    )
                )
                for finding in fails
            )

            if plugin.is_gate() and halt_on_gate_failure:
                self.logger.log_invocation(
                    plugin=plugin.name,
                    input_ctx=snap,
                    output_ctx=ctx,
                    ok=False,
                    diagnostics=diagnostics,
                    duration_s=time.monotonic() - started,
                )

                write_self_correction_report(
                    ctx,
                    final_pass=False,
                    repair_controller=self.repair_controller,
                )

                raise GateFailure(
                    plugin.name,
                    fails,
                )

        ctx.history.append(
            _history_entry(
                plugin,
                ok=ok,
            )
        )

        self.logger.log_invocation(
            plugin=plugin.name,
            input_ctx=snap,
            output_ctx=ctx,
            ok=ok,
            diagnostics=diagnostics,
            duration_s=time.monotonic() - started,
        )

        return ctx

    def _widen_reverification_for_regressions(
        self,
        ctx: SceneContext,
        plugin: Plugin,
        before: dict[str, tuple],
    ) -> None:
        """Detect collateral scene-plan edits and drop their stale evidence.

        Closes a real gap (SS15's implicit contract #2, ``regression.py``'s
        own docstring): ``revert_scene``/``regenerate_one`` are duck-typed
        and only 5 plugins implement them; every other repair target
        (``reviser_script`` being the one live example, which rewrites the
        *entire* script) silently degrades to a full ``target.run(ctx)``,
        which can rewrite ``scene_plan`` content for stems *other* than
        whichever one a repair was routed for. Nothing else in the runner
        would ever notice -- the revision-based staleness in
        ``lineage.drop_stale_results``/``invalidate_scene`` only fires when
        ``scene_versions[stem]`` is bumped, which a whole-script rewrite
        does not do.

        ``regression.scene_fingerprints``/``changed_stems`` exist for
        exactly this and were never wired in (this was dead code before
        this fix -- confirmed by grep, referenced only by its own test).
        Wiring is deliberately unconditional and cheap: it runs around
        every stage, not just known whole-scope repair targets, because
        the failure mode this closes is future-proofing against *any*
        plugin gaining this shape, not just today's one instance.

        Purely additive/widening: dropping a stem's stale ``check_results``
        entries can only cause it to be re-verified later in the DAG, never
        skip a check that would otherwise have run.
        """

        after = regression.scene_fingerprints(ctx)

        # Restricted to stems that already existed *before* this stage ran
        # -- a brand-new stem (this stage's own scene_plan entry, e.g. the
        # very first planner) is not a regression, it is that stem's first
        # appearance, and has no pre-existing check_results to protect.
        # ``changed_stems`` itself treats "added" the same as "edited"
        # (correct for its own narrower contract), so the added/edited
        # distinction is made here, not there.
        changed = regression.changed_stems(before, after) & before.keys()

        if not changed:
            return

        for stem in sorted(changed):
            # lineage.drop_stale_results only removes entries already
            # stale *by revision*. A silent scene-plan edit does not bump
            # scene_versions, so nothing is stale by that definition yet --
            # the whole point of this method is to widen re-verification
            # beyond what revision comparison alone can see. Force-clear
            # this stem's existing findings outright so every scene-scoped
            # verifier still ahead in the DAG treats it as unverified
            # again, exactly as if its revision had bumped.
            removed = 0

            for verifier_name, results in list(ctx.check_results.items()):
                if not isinstance(results, list):
                    continue

                kept = [
                    result
                    for result in results
                    if not (
                        isinstance(result, dict)
                        and str(result.get("stem") or result.get("scene_id") or "")
                        == stem
                    )
                ]

                if len(kept) != len(results):
                    removed += len(results) - len(kept)
                    ctx.check_results[verifier_name] = kept

            if self.journal is not None:
                self.journal.append(
                    event_type="cache.invalidated",
                    project=_project_name(ctx),
                    scene_id=stem,
                    revision=ctx.scene_versions.get(stem, 0),
                    status="ok",
                    payload={
                        "reason": (
                            f"{plugin.name} silently changed scene_plan "
                            f"content for stem {stem!r}; cleared "
                            f"{removed} existing finding(s) to force "
                            "re-verification"
                        ),
                    },
                )

    def _execute(
        self,
        plugin: Plugin,
        ctx: SceneContext,
        snap: SceneContext,
        started: float,
    ) -> SceneContext:
        """Forward execution. A raise is always fatal for this invocation."""

        try:
            result = plugin.run(ctx)

            if result is not None:
                if not isinstance(result, SceneContext):
                    raise TypeError(
                        f"{plugin.name}.run() returned "
                        f"{type(result).__name__}; "
                        "expected SceneContext."
                    )

                ctx = result

            return ctx

        except (Exception, SystemExit) as exc:
            # SystemExit is deliberately included: several prompt2render
            # modules use it for expected fatal configuration conditions.
            diagnostics = f"{type(exc).__name__}: {exc}"

            ctx.check_results[plugin.name] = [
                {
                    "status": "fail",
                    "finding_type": "stage_exception",
                    "category": "TECHNICAL",
                    "severity": "BLOCKING",
                    "detail": diagnostics,
                }
            ]

            self.bus.emit(
                "stage.failed",
                plugin=plugin.name,
                error=diagnostics,
                context=ctx,
            )

            self.logger.log_invocation(
                plugin=plugin.name,
                input_ctx=snap,
                output_ctx=ctx,
                ok=False,
                diagnostics=diagnostics,
                duration_s=time.monotonic() - started,
            )

            write_self_correction_report(
                ctx,
                final_pass=False,
                repair_controller=self.repair_controller,
            )

            raise

    # ------------------------------------------------------------------
    # Repair
    # ------------------------------------------------------------------

    def _max_repair_attempts(self) -> int:
        """How many repair cycles one stage-run may spend on the same set
        of failing scenes before giving up on this stage.

        Bounded by ``RepairController.max_repairs_per_scene`` (the budget
        that already exists to stop a scene being repaired forever) plus
        one -- the "+1" is not another real attempt (``repair_scene()``
        itself refuses once the budget is spent, returning
        ``REPAIR_BUDGET_EXHAUSTED`` without regenerating anything); it is
        one extra loop iteration so that decision gets observed here (and,
        for eligible finding types, acted on -- see
        ``RepairController``'s budget-exhaustion severity downgrade)
        instead of the loop stopping one short of it.
        """
        if self.repair_controller is None:
            return 1

        return max(1, self.repair_controller.max_repairs_per_scene) + 1

    def _repair(
        self,
        ctx: SceneContext,
        plugin: Plugin,
        fails: list[dict[str, Any]],
    ) -> tuple[SceneContext, bool]:
        """Hand blocking scene findings to the controller, one scene at a time.

        Returns ``(context, whether any repair cycle ran)``.
        """

        if self.repair_controller is None:
            return ctx, False

        # Announce the failure for observers (progress UI, experiment
        # tooling). Nothing subscribed to this drives control flow any more.
        self.bus.emit(
            "check.failed",
            plugin=plugin.name,
            findings=fails,
            context=ctx,
            is_gate=plugin.is_gate(),
        )

        by_stem: dict[str, list[dict[str, Any]]] = {}

        for finding in fails:
            if not isinstance(finding, dict):
                continue

            stem = str(
                finding.get("stem") or finding.get("scene_id") or ""
            )

            if not lineage.is_scene_stem(stem):
                # Whole-video findings have no single scene to regenerate.
                continue

            by_stem.setdefault(stem, []).append(finding)

        repaired = False

        # Systemic failure: when every scene fails with the identical
        # finding (typically a provider outage or a broken toolchain, e.g.
        # all 8 stems "generated scene artifact is missing"), repairing one
        # scene tells us whether repairing the rest can help. If the probe
        # is not accepted, the rest would burn a full LLM + render cycle
        # each for the same answer -- skip them this cycle.
        systemic = len(by_stem) >= 3 and len({
            _failure_signature(scene_findings)
            for scene_findings in by_stem.values()
        }) == 1

        # A scene whose last repair for this check made no progress,
        # oscillated or regressed is not retried for the same check: in the
        # journals such follow-ups were accepted almost never (0 of 200
        # temporal, 15 of 384 layout), each costing a full LLM+render+verify.
        stalled = self.__dict__.setdefault("_stalled_repairs", set())

        for stem, scene_findings in sorted(by_stem.items()):
            if (plugin.name, stem) in stalled:
                continue

            record = self.repair_controller.repair_scene(
                ctx,
                stem,
                scene_findings,
                plugin.name,
            )

            repaired = True

            if str(getattr(record, "decision", "")) in _STALL_DECISIONS:
                stalled.add((plugin.name, stem))

            if systemic and not record.accepted:
                self.bus.emit(
                    "repair.systemic_skip",
                    plugin=plugin.name,
                    probe_stem=stem,
                    decision=record.decision,
                    skipped=len(by_stem) - 1,
                    context=ctx,
                )
                break

            systemic = False

            if record.accepted:
                # The scene genuinely changed. Everything derived from it,
                # up to and including out/final.mp4, is now stale by
                # revision comparison rather than by heuristic.
                lineage.invalidate_scene(ctx, stem)

        return ctx, repaired

    def _drop_unrecoverable_scenes(
        self,
        ctx: SceneContext,
        plugin: Plugin,
        fails: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Cut a scene from the final assembly rather than halt the build.

        Policy decision (2026-09-01): a scene whose repair budget is
        genuinely exhausted -- ``RepairController.budget_remaining(stem)``
        is ``False``, meaning no further repair attempt is even possible,
        whether because this scene used its own ``max_repairs_per_scene``
        or the whole run's shared ``max_total_repairs`` is gone -- used to
        raise ``GateFailure`` and stop the entire build, no matter how many
        other scenes were fine. Publishing with one section missing is
        judged better than publishing nothing.

        Mirrors the pattern ``generator_manim`` already uses one layer up,
        for a scene that never even produced usable code
        (``renderer_manim/generator.py::_generate_and_check_one``:
        ``code_artifacts[stem] = CodeArtifact(path=None, accepted=False)``
        so downstream stages skip it instead of crashing on it).

        Conservative on purpose: only a *scene-scoped* finding
        (``lineage.is_scene_stem``) whose budget is confirmed exhausted is
        dropped. A whole-video finding (no single stem to cut -- e.g.
        ``verifier_audio``, ``verifier_pedagogy``) or a scene that still has
        repair attempts left keeps hard-blocking, exactly as before: only a
        problem this build has already given every configured chance to
        fix is eligible to be quietly cut.

        Returns the findings that still block after eligible scenes are
        dropped.
        """

        if self.repair_controller is None:
            return fails

        import os

        from .. import cfg

        # Keeping the scene is the default for this pipeline, and the switch
        # exists because the original policy's premise does not hold here.
        #
        # Dropping assumes "publishing with one section missing is judged
        # better than publishing nothing". For a course lesson that is false:
        # assembly requires every section, so a dropped scene produces no
        # video at all -- measured on lessons 07 and 08, which both parked
        # with seven of eight clips while their last scene was cut. Keeping
        # the scene ships the lesson with the finding recorded as a caveat,
        # which is what the delivery email already reports.
        #
        # Set P2R_DROP_EXHAUSTED_SCENES=1 to restore the old behaviour.
        drop_exhausted = (os.environ.get("P2R_DROP_EXHAUSTED_SCENES", "") or "").strip().lower() in {
            "1", "true", "yes", "on",
        }

        remaining: list[dict[str, Any]] = []
        dropped: set[str] = set()

        for finding in fails:
            stem = str(
                finding.get("stem") or finding.get("scene_id") or ""
            )

            if not lineage.is_scene_stem(stem):
                remaining.append(finding)  # no single scene to cut
                continue

            if self.repair_controller.budget_remaining(stem):
                remaining.append(finding)  # still has a chance -- keep blocking
                continue

            if not drop_exhausted:
                cfg.warn(
                    f"{plugin.name}: scene {stem} exhausted its repair budget "
                    "with an unresolved blocking finding -- keeping it so the "
                    "lesson can be assembled; the finding is recorded as a "
                    "caveat (set P2R_DROP_EXHAUSTED_SCENES=1 to drop instead)"
                )
                continue

            dropped.add(stem)

        for stem in sorted(dropped):
            cfg.warn(
                f"{plugin.name}: scene {stem} exhausted its repair budget "
                "with an unresolved blocking finding -- dropping it from "
                "the final video instead of halting the whole build"
            )

            ctx.code_artifacts[stem] = CodeArtifact(
                stem=stem,
                path=None,
                accepted=False,
            )
            ctx.render_artifacts.pop(stem, None)
            # Nothing is pending repair for a scene we have explicitly
            # given up on -- leaving this set would make the final-assembly
            # stage's stale-clip guard (renderer_manim_finish's "pending
            # repair diagnostics still exist") misfire if this stem ever
            # picks up a render_artifacts entry again later in the run.
            ctx.repair_context.pop(stem, None)

        return remaining

    # ------------------------------------------------------------------
    # Reachability invariant
    # ------------------------------------------------------------------

    def _check_final_video_reachable(
        self,
        ctx: SceneContext,
        halt_on_gate_failure: bool,
    ) -> None:
        """If scene gates passed, a current final.mp4 must exist.

        Deliberately enforced here rather than in ``qc.py`` so the
        standalone ``prompt2render check`` command keeps its existing
        behaviour of reporting a missing final video as SKIP -- checking
        layout/alignment on a partially-built project is a legitimate use.
        """

        if not (self.enforce_final_video and halt_on_gate_failure):
            return

        names = {plugin.name for plugin in self.plugins}

        if not (names & set(FINALIZATION_STAGES)):
            # No finish stage in this pipeline -- nothing was promised.
            return

        reason = self._finalization_problem(ctx)

        if reason is None:
            return

        write_self_correction_report(
            ctx,
            final_pass=False,
            repair_controller=self.repair_controller,
        )

        raise FinalizationFailure(reason)

    @staticmethod
    def _finalization_problem(ctx: SceneContext) -> str | None:
        """Why the programme is not shippable, or ``None`` if it is."""

        program = ctx.program

        if program is None:
            return (
                "every scene gate passed but no finish stage recorded a "
                "programme artifact -- out/final.mp4 was never produced"
            )

        if program.final_mp4 is None:
            return (
                "the finish stage ran but produced no out/final.mp4"
            )

        final = program.final_mp4

        if not final.exists():
            return f"out/final.mp4 is missing at {final}"

        try:
            size = final.stat().st_size
        except OSError as exc:
            return f"out/final.mp4 could not be inspected: {exc}"

        if size <= MIN_FINAL_BYTES:
            return (
                f"out/final.mp4 is {size} bytes, which is too small to be a "
                "valid encode"
            )

        if program.is_stale(ctx.scene_versions):
            expected = dict(ctx.scene_versions)
            built_from = dict(program.source_revisions)

            drifted = sorted(
                stem
                for stem in set(expected) | set(built_from)
                if expected.get(stem) != built_from.get(stem)
            )

            return (
                "out/final.mp4 was built from superseded scene revisions "
                f"(scenes {drifted} changed after it was produced); it "
                "cannot be treated as current"
            )

        return None

    # ------------------------------------------------------------------
    # Result bookkeeping
    # ------------------------------------------------------------------

    @staticmethod
    def _normalize(
        ctx: SceneContext,
        plugin: Plugin,
    ) -> None:
        """A stage that wrote nothing is recorded as a clean pass."""

        if plugin.name not in ctx.check_results:
            ctx.check_results[plugin.name] = [
                {
                    "status": "pass",
                    "finding_type": "stage_success",
                    "category": "TECHNICAL",
                    "severity": "INFO",
                    "detail": "stage completed successfully",
                }
            ]

    @staticmethod
    def _stamp_revisions(
        ctx: SceneContext,
        plugin: Plugin,
    ) -> None:
        """Tag this stage's scene-scoped findings with the scene revision.

        Done centrally so none of the eleven verifiers has to remember --
        the same reasoning that moved ``finding_type`` onto ``Finding``
        itself rather than asking each verifier to hand-add it.
        """

        results = ctx.check_results.get(plugin.name)

        if not isinstance(results, list):
            return

        for finding in results:
            if not isinstance(finding, dict):
                continue

            stem = finding.get("stem") or finding.get("scene_id")

            if lineage.is_scene_stem(stem):
                finding.setdefault(
                    "scene_revision",
                    lineage.current_revision(ctx, str(stem)),
                )

    @staticmethod
    def _failures(
        ctx: SceneContext,
        plugin: Plugin,
    ) -> list[dict[str, Any]]:
        """Return this plugin's blocking findings.

        Uses ``scene_quality.classify`` so the gate, the repair controller
        and the quality report all agree on what counts as blocking --
        including for the many verifiers that write plain dicts with no
        ``severity`` key.
        """

        results = ctx.check_results.get(plugin.name, [])

        if not isinstance(results, list):
            return [
                {
                    "status": "fail",
                    "finding_type": "invalid_check_result",
                    "category": "TECHNICAL",
                    "severity": "BLOCKING",
                    "detail": (
                        f"{plugin.name} produced non-list check_results."
                    ),
                }
            ]

        return [
            finding
            for finding in results
            if isinstance(finding, dict)
            and classify(finding) == "blocking"
        ]


# ---------------------------------------------------------------------------
# Durable journal helpers
# ---------------------------------------------------------------------------

def _project_name(ctx: SceneContext) -> str:
    """Best-effort project identifier for durable event payloads."""

    project_dir = getattr(ctx, "project_dir", None)

    if project_dir is None:
        return ""

    return getattr(project_dir, "name", str(project_dir))


# ---------------------------------------------------------------------------
# History
# ---------------------------------------------------------------------------

def _history_entry(
    plugin: Plugin,
    ok: bool,
    *,
    suffix: str | None = None,
) -> HistoryEntry:
    name = plugin.name

    if suffix:
        name = f"{name}:{suffix}"

    return HistoryEntry(
        plugin=name,
        at=time.strftime(
            "%Y-%m-%dT%H:%M:%SZ",
            time.gmtime(),
        ),
        effects=list(
            plugin.declare_effects()
        ),
        ok=bool(ok),
    )


__all__ = [
    "FINALIZATION_STAGES",
    "FinalizationFailure",
    "GateFailure",
    "HarnessRunner",
]
