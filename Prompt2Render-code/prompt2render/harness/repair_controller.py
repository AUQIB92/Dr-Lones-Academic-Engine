"""The authoritative repair controller.

There is exactly one owner of the repair lifecycle, and this is it. The
runner invokes it; it never self-triggers. Before this existed the harness
ran two competing loops -- an inner repair/re-verify loop inside
``HarnessRunner._run_one`` and an outer heuristic rewind inside
``HarnessRunner.run`` -- which coordinated only through mutations to
``SceneContext``, held three uncoordinated budgets, and could each miss
repairs the other had already consumed budget for.

The acceptance rule
-------------------

A repair candidate is accepted **iff all three hold**:

1. It introduces no new blocking finding type for the scene, and its total
   blocking count is no higher than the accepted scene's.
2. The finding that triggered the repair is gone.
3. The deterministic quality comparison says the candidate is BETTER or
   EQUAL (see :mod:`prompt2render.harness.scene_quality`).

Otherwise the candidate is discarded, the accepted scene is restored
verbatim, and the decision is recorded with the reason.

Rule 1 is what stops a repair trading one defect for another -- fixing a
layout collision by breaking animation continuity leaves the blocking
*count* unchanged while making the scene worse. Rule 3 is what stops a net
downgrade even when no rule-1 violation occurred. Together they encode the
actual goal, which is not "make every verifier green at any cost" but
"remove the detected defect while preserving or improving what was already
accepted".

Crucially, the whole scene is re-verified -- every scene-scoped verifier in
the pipeline, not merely the one that complained. "The verifier that
failed now passes" is not evidence that nothing else broke, and accepting
on that basis is precisely how an LLM repair silently downgrades a scene.

When the budget runs out
-------------------------

``max_repairs_per_scene`` (default 3) bounds how many real repair attempts
one scene gets. Exhausting it does not accept the candidate -- the
accepted state is restored, same as any other rejection -- but for the
plugins in ``BUDGET_EXHAUSTION_DOWNGRADE_PLUGINS`` (LLM-judged, inherently
fuzzy correctness checks: ``verifier_semantic``, and the VLM half of
``verifier_layout``) the lingering BLOCKING finding is then downgraded to
WARNING, via :func:`_downgrade_exhausted_findings`. This is deliberate:
without it, a critique the model genuinely cannot resolve in N tries
leaves a BLOCKING finding in place forever, and ``HarnessRunner._run_one``
(which now actually spends the full budget before giving up -- see its own
comment) raises ``GateFailure`` on every subsequent build attempt, with no
path to ever completing. A deterministic check is never eligible: "still
broken after N tries" for ``verifier_execution``, or for the deterministic
geometry half of ``verifier_layout``, means it actually is still broken,
and must keep blocking -- see that function's own docstring for how the
split within ``verifier_layout`` is enforced per finding, not per plugin.
The finding itself is never hidden -- ``status`` stays ``"fail"`` and a
``budget_exhausted`` marker is added, so a quality report or human
reviewer can still see exactly which scenes were accepted on this basis.
"""

from __future__ import annotations

import copy
import json
import time
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

from . import evidence, lineage, visual_state, workspace
from .context import SceneContext
from .convergence import CandidateSignature, ConvergenceTracker, StopReason
from .journal import EventJournal
from .lifecycle import InvalidTransition, SceneState
from .lifecycle import transition as lifecycle_transition
from .plugin import Plugin
from .revision_history import RevisionEntry, record_revision
from .scene_quality import (
    SceneQuality,
    Verdict,
    classify,
    compare,
    diff_findings,
    new_blocking_types,
)

#: Verifiers that report per scene and are therefore re-run after a repair.
#: Order matters: observation feeds the verifiers that read its output.
SCENE_OBSERVERS = ("observer_visual",)

SCENE_VERIFIERS = (
    "verifier_execution",
    "verifier_semantic",
    "verifier_spatial",
    "verifier_layout",
    "verifier_motion",
    "verifier_lifecycle",
    "verifier_temporal",
)

#: Whole-video verifiers are deliberately excluded: they emit findings with
#: no stem, so there is no single scene to regenerate for them.
WHOLE_VIDEO_VERIFIERS = (
    "verifier_audio",
    "verifier_pedagogy",
)

#: Plugins that turn an accepted scene source into a render. ``renderer_stills``
#: was removed with the SceneKit renderer; Manim is the only one left.
SCENE_RENDERERS = ("renderer_manim",)

DEFAULT_MAX_REPAIRS_PER_SCENE = 2
DEFAULT_MAX_TOTAL_REPAIRS = 6

#: Plugins whose repair-budget exhaustion is eligible for the severity
#: downgrade in :func:`_downgrade_exhausted_findings`: fuzzy, LLM-judged
#: correctness checks where "the model never converged after N real
#: attempts" is a reasonable signal to accept-with-caveat rather than a
#: build the harness must halt on indefinitely. A purely deterministic
#: verifier (verifier_execution, ...) reporting "still broken after N
#: tries" means it actually is still broken, and must keep blocking.
#:
#: verifier_layout is a hybrid -- a deterministic SceneKit geometry audit
#: plus a VLM critique of the rendered frame (see its module docstring,
#: "Deterministic + VLM layout verifier") -- and only the VLM half belongs
#: here: it can fail to converge for the same reason verifier_semantic can,
#: while a real geometric overlap does not become less true by running out
#: of attempts. _downgrade_exhausted_findings enforces that split per
#: finding via the "origin" field verifier_layout stamps
#: ("deterministic" vs "vlm"); verifier_semantic has no such field and is
#: downgraded unconditionally, as before.
BUDGET_EXHAUSTION_DOWNGRADE_PLUGINS = frozenset({
    "verifier_semantic",
    "verifier_layout",
})

#: Plugins in BUDGET_EXHAUSTION_DOWNGRADE_PLUGINS that mix eligible and
#: ineligible findings under one name, and so need the per-finding
#: "origin" check rather than blanket eligibility. Every plugin NOT listed
#: here is downgraded unconditionally (verifier_semantic's original,
#: unchanged behavior) -- deliberately opt-in, so a finding with no
#: "origin" tag defaults to "still blocking" for a mixed plugin rather than
#: silently defaulting to "eligible" the moment someone adds a new mixed
#: verifier and forgets to tag it.
_MIXED_ORIGIN_PLUGINS = frozenset({"verifier_layout"})

#: Within a plugin in ``_MIXED_ORIGIN_PLUGINS``, only a finding whose
#: "origin" is in this set is downgrade-eligible.
_DOWNGRADE_ELIGIBLE_ORIGINS = frozenset({"vlm"})


def _downgrade_exhausted_findings(
    context: SceneContext,
    stem: str,
    source_plugin: str,
) -> int:
    """Stop a scene's exhausted-budget BLOCKING finding from hard-failing
    the build forever, for the narrow set of plugins where that is a
    reasonable policy (see ``BUDGET_EXHAUSTION_DOWNGRADE_PLUGINS``).

    Real production symptom this fixes: ``HarnessRunner._run_one`` only
    ever spent 1 of a scene's configured N repair attempts before this fix
    (see ``runner.py``'s ``_max_repair_attempts``) -- now that the full
    budget is actually spent, a scene whose semantic critique the LLM
    genuinely cannot resolve in N tries would otherwise raise
    ``GateFailure`` and halt the entire build every single run, with no
    path to ever completing.

    ``scene_quality.classify()`` already recognizes ``status="fail"`` +
    ``severity="WARNING"`` as a documented downgrade (an advisory verifier
    reporting a real problem without claiming it should block) -- this
    reuses exactly that convention rather than inventing a new one, so
    ``HarnessRunner._failures()``'s gate check stops counting the finding
    with no change needed there.

    The finding is never deleted or hidden: ``status`` stays ``"fail"``,
    the message is untouched, and a ``budget_exhausted`` marker is added so
    a quality report or human reviewer can see this scene was accepted
    after exhausting its repair budget -- not because it was judged
    correct. Only ``status == "fail"`` entries for this stem are touched;
    an already-downgraded finding, or one with a different status, is left
    alone.

    ``verifier_layout`` mixes a deterministic geometry audit with a VLM
    critique under one plugin name (see its module docstring). Blanket
    eligibility at the plugin level would soften a real, reproducible
    overlap just because the repair budget ran out -- exactly the outcome
    the deterministic-verifier exclusion exists to prevent. For plugins in
    ``_MIXED_ORIGIN_PLUGINS``, each finding is tagged ``origin`` at
    creation (``verifier_layout/__init__.py``'s ``_finding_for`` /
    ``_make_vlm_layout_finding``) and only ``origin in
    _DOWNGRADE_ELIGIBLE_ORIGINS`` is downgraded -- an untagged finding for
    one of these plugins defaults to still-blocking, not eligible. Every
    other plugin in ``BUDGET_EXHAUSTION_DOWNGRADE_PLUGINS``
    (``verifier_semantic`` -- it has no deterministic half to protect) is
    downgraded unconditionally, preserving its original behavior exactly.

    Returns the number of findings downgraded.
    """
    if source_plugin not in BUDGET_EXHAUSTION_DOWNGRADE_PLUGINS:
        return 0

    results = context.check_results.get(source_plugin)

    if not isinstance(results, list):
        return 0

    downgraded = 0

    for finding in results:
        if not isinstance(finding, dict):
            continue

        # A real Finding.as_check_result() dict carries both "scene_id"
        # (the typed field) and "stem" (the alias every verifier/runner
        # actually reads) with the same value; some hand-written check
        # results only ever set "stem". Accept either.
        finding_stem = finding.get("scene_id") or finding.get("stem") or ""
        if str(finding_stem) != str(stem):
            continue

        if str(finding.get("status", "")).strip().lower() != "fail":
            continue

        if str(finding.get("severity", "")).strip().upper() == "WARNING":
            continue  # already downgraded

        if source_plugin in _MIXED_ORIGIN_PLUGINS:
            origin = str(finding.get("origin", ""))
            if origin not in _DOWNGRADE_ELIGIBLE_ORIGINS:
                continue  # e.g. verifier_layout's deterministic geometry audit

        finding["severity"] = "WARNING"
        finding["budget_exhausted"] = True
        downgraded += 1

    return downgraded


def _downgrade_unroutable_verification_unavailable(
    context: SceneContext,
    stem: str,
    source_plugin: str,
) -> int:
    """Stop a permanently unroutable VERIFICATION_UNAVAILABLE from
    hard-failing the build forever.

    Real production symptom this fixes: ``VERIFICATION_UNAVAILABLE`` (see
    ``finding.py::verification_unavailable`` -- the canonical representation
    for "a critic call failed, timed out, or a required preview/artifact was
    missing") has no entry in ``repair_router``'s routing table, on
    purpose -- there is no code-level action that fixes "the critic could
    not respond." ``repair_scene()`` correctly reports this as
    ``Decision.NOT_ROUTABLE`` before ``budget_remaining()`` is even
    consulted, which means it can NEVER reach the budget-exhaustion
    downgrade in :func:`_downgrade_exhausted_findings`: no attempt is ever
    made, so budget is never spent, so it is never "exhausted" -- the scene
    is stuck the instant this finding appears, and stays stuck identically
    on every subsequent build of the same project, since nothing about the
    scene ever changes without a repair attempt.

    "No possible route exists" is a *stronger* signal that repair-based
    recovery cannot help than "the budget ran out trying" -- so this is
    unconditional, not scoped to a curated plugin/origin allowlist the way
    :func:`_downgrade_exhausted_findings` is: a VLM/LLM critic being
    unavailable is architecturally an infrastructure gap regardless of
    which verifier raised it, never itself evidence the scene is wrong.
    Only the ``"verification_unavailable"`` finding_type is eligible --
    this must never become a general "unroutable means fine" escape hatch
    for a genuine content defect that some future finding_type accidentally
    ships without a route.

    Marked ``unroutable_verification`` (not ``budget_exhausted``) so a
    quality report can tell "gave up after real attempts" apart from
    "never had a possible attempt to make" -- distinct causes worth
    distinguishing in an audit. Returns the number of findings downgraded.
    """

    results = context.check_results.get(source_plugin)

    if not isinstance(results, list):
        return 0

    downgraded = 0

    for finding in results:
        if not isinstance(finding, dict):
            continue

        if str(finding.get("finding_type", "")) != "verification_unavailable":
            continue

        finding_stem = finding.get("scene_id") or finding.get("stem") or ""
        if str(finding_stem) != str(stem):
            continue

        if str(finding.get("status", "")).strip().lower() != "fail":
            continue

        if str(finding.get("severity", "")).strip().upper() == "WARNING":
            continue  # already downgraded

        finding["severity"] = "WARNING"
        finding["unroutable_verification"] = True
        downgraded += 1

    return downgraded

#: Quality dimensions guarded as hard invariants during acceptance (Phase 9).
#: A candidate may improve one dimension, but it must not regress a
#: dimension that was already clean in the accepted revision by more than
#: ``DIMENSION_REGRESSION_TOLERANCE`` -- no aggregate score overrides this.
DIMENSION_SCORE_KEYS = (
    "structural_score",
    "layout_score",
    "semantic_score",
    "pedagogical_score",
    "temporal_score",
)

#: Points of per-dimension drop tolerated for a previously-clean dimension
#: (100 -> 98 accepts; 100 -> 70 rejects, per the acceptance policy).
DIMENSION_REGRESSION_TOLERANCE = 5.0


class Decision(str, Enum):
    """Outcome of one complete repair cycle."""

    ACCEPTED = "accepted"
    REGRESSION_REJECTED = "regression_rejected"
    VERIFIER_FAILED = "verifier_failed"
    TARGET_DEFECT_UNRESOLVED = "target_defect_unresolved"
    REPAIR_BUDGET_EXHAUSTED = "repair_budget_exhausted"
    NOT_ROUTABLE = "not_routable"
    REPAIR_ERRORED = "repair_errored"

    #: Convergence tracker (P0-4): the immediately preceding cycle for this
    #: scene left the exact same blocking finding-type signature in place.
    NO_PROGRESS = "no_progress"

    #: Convergence tracker: this cycle's finding-type signature reproduces
    #: one already seen at least one cycle earlier (A -> B -> A).
    REPAIR_OSCILLATION = "repair_oscillation"


@dataclass
class RepairDecisionRecord:
    """A complete, auditable account of one repair cycle.

    This is the research artifact: every field needed to reconstruct why a
    candidate was kept or thrown away, without re-running anything.
    """

    cycle_id: int
    stem: str
    trigger_finding_type: str
    source_plugin: str
    routed_to: list[str] = field(default_factory=list)
    previous_revision: int = 0
    candidate_revision: int = 0
    restored_revision: int | None = None
    triggering_findings: list[dict[str, Any]] = field(default_factory=list)
    verifier_results: dict[str, list[dict[str, Any]]] = field(
        default_factory=dict
    )
    previous_quality: dict[str, Any] = field(default_factory=dict)
    candidate_quality: dict[str, Any] = field(default_factory=dict)
    comparison: dict[str, Any] = field(default_factory=dict)

    #: resolved/introduced/unchanged blocking finding types (P0-3) -- what
    #: actually changed between the accepted baseline and this candidate,
    #: not merely whether the net verdict was better/worse/equal.
    finding_diff: dict[str, list[str]] = field(default_factory=dict)

    #: The repair goal/invariants this cycle operated under (P1-1) --
    #: {category, subtype, allowed_changes, protected_properties,
    #: repair_instruction}, read from the router's already-existing
    #: ``RepairPlan`` (``repair_router/__init__.py``'s ``_contract_for``).
    #: That mechanism already implements the target architecture's "repair
    #: goal + invariants + category-constrained allowed_changes" -- this
    #: field just makes it visible in the decision log instead of only
    #: living inside the prompt text sent to the LLM.
    repair_contract: dict[str, Any] = field(default_factory=dict)

    decision: str = Decision.VERIFIER_FAILED.value
    rejection_reason: str = ""
    repairs_used_for_scene: int = 0
    errors: list[str] = field(default_factory=list)
    timestamp: str = ""
    # Research-grade timing / cost evidence (sections 15-16)
    render_time_s: float = 0.0
    verification_time_s: float = 0.0
    inference_cost: float | None = None
    # Machine-readable changed files for this cycle
    changed_files: list[str] = field(default_factory=list)

    #: P1-4/Phase 18: true when this cycle ran under a dry-run request --
    #: ``decision`` still reflects what WOULD have happened (including
    #: ``"accepted"``), but the candidate was always discarded and no
    #: lifecycle/revision-history side effect was applied. See
    #: ``RepairController.repair_scene``'s ``dry_run`` parameter.
    dry_run: bool = False

    @property
    def accepted(self) -> bool:
        # A dry run never actually commits, regardless of what decision it
        # would have reached -- callers (runner._repair's
        # lineage.invalidate_scene trigger, in particular) must never treat
        # a dry-run preview as a real acceptance.
        return self.decision == Decision.ACCEPTED.value and not self.dry_run

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _blocking_findings(
    results: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    return [
        finding
        for finding in results or []
        if isinstance(finding, dict) and classify(finding) == "blocking"
    ]


def _trigger_sig(findings: list[dict[str, Any]]) -> tuple:
    """Stable identity of a repair trigger: sorted finding-type tuple."""
    return tuple(
        sorted(
            str(f.get("finding_type") or "?")
            for f in findings
            if isinstance(f, dict)
        )
    )


def _stem_has_blocking(context: Any, stem: str) -> bool:
    """Whether any BLOCKING finding remains for one scene stem."""
    try:
        results = context.check_results or {}
    except AttributeError:
        return True
    for entries in results.values():
        for finding in entries or []:
            if not isinstance(finding, dict):
                continue
            if classify(finding) != "blocking":
                continue
            if str(finding.get("stem") or finding.get("scene_id") or "") == stem:
                return True
    return False


class RepairController:
    """Owns detect -> snapshot -> repair -> re-verify -> compare -> decide."""

    def __init__(
        self,
        *,
        router: Any,
        plugins_by_name: dict[str, Plugin],
        logger: Any = None,
        log_path: Path | None = None,
        max_repairs_per_scene: int = DEFAULT_MAX_REPAIRS_PER_SCENE,
        max_total_repairs: int = DEFAULT_MAX_TOTAL_REPAIRS,
        journal: EventJournal | None = None,
        convergence: ConvergenceTracker | None = None,
    ) -> None:
        self.router = router
        self.plugins_by_name = dict(plugins_by_name or {})
        self.logger = logger
        self.log_path = Path(log_path) if log_path else None

        #: Durable event journal (P0-1). Optional so every existing caller
        #: (tests, tools/harness_run.py before it is updated) keeps working.
        self.journal = journal

        #: Cross-cycle no-progress/oscillation detector (P0-4). One tracker
        #: per controller instance, matching how ``repairs_per_scene``
        #: already accumulates across cycles for the life of one harness
        #: run.
        self.convergence = convergence or ConvergenceTracker()

        self.max_repairs_per_scene = max(0, int(max_repairs_per_scene))
        self.max_total_repairs = max(0, int(max_total_repairs))

        #: ``{stem: attempts}`` -- a rejected regression counts as an
        #: attempt, so a scene cannot be retried forever by producing
        #: successively different bad candidates.
        self.repairs_per_scene: dict[str, int] = {}
        self.total_repairs = 0

        #: Trigger-signature short-circuit: ``{stem: signature}`` where
        #: signature is the sorted finding-type tuple of the most recent
        #: NON-accepted cycle for that scene. A repeat call with the exact
        #: same trigger set regenerates an identical-shape candidate through
        #: an LLM call + full render + full re-verify, only to be rejected
        #: as no_progress again -- live runs showed the same signature
        #: burning all 3 per-scene budgets (LLM + Manim + VLM each) with
        #: zero information gain. Matching calls return NO_PROGRESS
        #: immediately, still consuming one budget unit so the existing
        #: budget-exhaustion downgrade/drop semantics are preserved.
        self._last_trigger_sig: dict[str, tuple] = {}

        self.decisions: list[RepairDecisionRecord] = []
        self._cycle_id = 0

    # ------------------------------------------------------------------
    # Budget
    # ------------------------------------------------------------------

    def budget_remaining(self, stem: str) -> bool:
        """Whether another repair may be attempted for this scene."""

        if self.total_repairs >= self.max_total_repairs:
            return False

        return (
            self.repairs_per_scene.get(str(stem), 0)
            < self.max_repairs_per_scene
        )

    # ------------------------------------------------------------------
    # Entry point
    # ------------------------------------------------------------------

    def repair_scene(
        self,
        context: SceneContext,
        stem: str,
        findings: list[dict[str, Any]],
        source_plugin: str,
        *,
        dry_run: bool = False,
    ) -> RepairDecisionRecord:
        """Run one complete, regression-safe repair cycle for one scene.

        ``dry_run`` (Phase 18): generate, render and verify a candidate,
        and judge it exactly as normal -- but never promote it and never
        apply any lifecycle/revision-history side effect, regardless of
        the verdict. ``record.decision`` still reports what WOULD have
        happened; ``record.accepted`` is always ``False`` for a dry run.
        Does not consume repair budget -- a preview must not cost a scene
        one of its limited real attempts.
        """

        self._cycle_id += 1

        trigger = findings[0] if findings else {}
        plan = self.router.plan(trigger, source_plugin)

        record = RepairDecisionRecord(
            cycle_id=self._cycle_id,
            dry_run=dry_run,
            stem=str(stem),
            trigger_finding_type=plan.finding_type,
            source_plugin=source_plugin,
            routed_to=list(plan.targets),
            previous_revision=lineage.current_revision(context, stem),
            repair_contract=self._extract_repair_contract(plan),
            triggering_findings=[
                copy.deepcopy(f) for f in findings if isinstance(f, dict)
            ],
            repairs_used_for_scene=self.repairs_per_scene.get(str(stem), 0),
            timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        )

        # A section the human explicitly accepted in hitl_feedback.json is
        # locked: never regenerate it behind their back.
        try:
            from . import hitl as _hitl
            _, _locked = _hitl.status_sets(context.project_dir)
        except Exception:
            _locked = set()
        if str(stem) in _locked:
            return self._finish(
                record,
                Decision.NOT_ROUTABLE,
                "section is human-accepted (hitl_feedback.json); not repaired",
                context=context,
            )

        if not lineage.is_scene_stem(stem):
            return self._finish(
                record,
                Decision.NOT_ROUTABLE,
                "whole-video finding has no single scene to repair",
                context=context,
            )

        if not plan.routable:
            reason = f"no repair route for finding_type {plan.finding_type!r}"

            if plan.finding_type == "verification_unavailable":
                # There is no code-level fix for "the critic could not
                # respond" -- unlike every other NOT_ROUTABLE case, waiting
                # for more repair budget can never help here, because no
                # attempt is ever made to spend it. Without this, the scene
                # is stuck the instant this finding appears and stays stuck
                # identically on every subsequent build of the project.
                downgraded = (
                    0
                    if dry_run
                    else _downgrade_unroutable_verification_unavailable(
                        context, stem, source_plugin,
                    )
                )

                if downgraded:
                    reason += (
                        f" -- downgraded {downgraded} unroutable "
                        "VERIFICATION_UNAVAILABLE finding(s) from BLOCKING "
                        "to WARNING so the build can proceed with this "
                        "scene accepted-with-caveat instead of halting "
                        "identically on every rerun"
                    )

            return self._finish(
                record,
                Decision.NOT_ROUTABLE,
                reason,
                context=context,
            )

        if not self.budget_remaining(stem):
            # A dry run must leave zero trace (see this method's docstring)
            # -- never downgrade a real finding just because a preview
            # happened to run out of (shared, non-consumed) budget headroom.
            downgraded = (
                0
                if dry_run
                else _downgrade_exhausted_findings(context, stem, source_plugin)
            )

            reason = (
                f"scene {stem} has used "
                f"{self.repairs_per_scene.get(str(stem), 0)}/"
                f"{self.max_repairs_per_scene} repairs "
                f"(total {self.total_repairs}/{self.max_total_repairs}); "
                "preserving the last accepted state"
            )

            if downgraded:
                reason += (
                    f" -- downgraded {downgraded} lingering {source_plugin} "
                    "finding(s) from BLOCKING to WARNING so the build can "
                    "proceed with this scene accepted-with-caveat instead "
                    "of halting indefinitely"
                )

            return self._finish(
                record,
                Decision.REPAIR_BUDGET_EXHAUSTED,
                reason,
                context=context,
            )

        # Repeat-trigger short-circuit: this exact defect set already went
        # through a full generate -> render -> re-verify cycle and was
        # rejected. Regenerating now reproduces that expense with no new
        # information (the findings, code, audio, and alignment are all
        # unchanged since). Skip straight to NO_PROGRESS. Still consumes
        # one budget unit (real runs only) so repair-budget exhaustion --
        # and its downgrade/drop recovery -- triggers exactly as if the
        # redundant attempts had run.
        sig = _trigger_sig(findings if isinstance(findings, list) else [])
        if sig and self._last_trigger_sig.get(str(stem)) == sig:
            if not dry_run:
                self.repairs_per_scene[str(stem)] = (
                    self.repairs_per_scene.get(str(stem), 0) + 1
                )
                self.total_repairs += 1
                record.repairs_used_for_scene = self.repairs_per_scene[str(stem)]
            return self._finish(
                record,
                Decision.NO_PROGRESS,
                f"no progress: identical trigger signature {list(sig)} as "
                "the previous rejected cycle for this scene -- skipping "
                "regeneration (code, audio, and alignment unchanged since)",
                context=context,
            )

        # A rejected candidate still consumes budget -- otherwise a scene
        # could be retried indefinitely by producing different bad results.
        # A dry run does not: it is a preview, not a real attempt.
        if not dry_run:
            self.repairs_per_scene[str(stem)] = (
                self.repairs_per_scene.get(str(stem), 0) + 1
            )
            self.total_repairs += 1
            record.repairs_used_for_scene = self.repairs_per_scene[str(stem)]

        return self._run_cycle(context, stem, plan, record)

    # ------------------------------------------------------------------
    # The cycle
    # ------------------------------------------------------------------

    def _run_cycle(
        self,
        context: SceneContext,
        stem: str,
        plan: Any,
        record: RepairDecisionRecord,
    ) -> RepairDecisionRecord:

        accepted_quality = SceneQuality.collect(context, stem)
        record.previous_quality = accepted_quality.to_dict()

        # Preserve the accepted scene's findings so a rejection can restore
        # the full evidential state, not just the files.
        accepted_results = self._snapshot_scene_results(context, stem)

        # Evidence bundle + change contract BEFORE any mutation: the parent
        # revision's report is the actionable memory for this regeneration.
        try:
            accepted_bundle = evidence.build_evidence_bundle(context, stem)
            contract = evidence.build_change_contract(
                stem=stem,
                parent_revision=record.previous_revision,
                findings=list(record.triggering_findings),
                bundle=accepted_bundle,
            )
            record.repair_contract = {**record.repair_contract, **contract}
            context.repair_change_contract[str(stem)] = contract
            evidence.write_evidence_bundle(
                context.project_dir,
                stem,
                record.previous_revision,
                accepted_bundle,
            )

            # A SCENE-scoped repair means the generator will rewrite the
            # whole file -- incidental changes (variable names, comments,
            # spacing) touch every animation regardless of which one was
            # actually broken, so the persistent Manim render cache from
            # any prior LOCAL/REGIONAL attempt is dead weight rather than
            # a useful hit source. Harmless no-op if nothing is cached yet
            # (workspace.clear_render_cache never raises).
            if contract.get("repair_scope") == evidence.SCOPE_SCENE:
                workspace.clear_render_cache(context.project_dir, stem)
        except Exception:
            # Contract building is observational enrichment -- a failure
            # here must never block the repair cycle itself.
            pass

        canonical_code = self._canonical_code_path(context, stem)

        # Visual memory (Phase 12): the accepted revision's structured
        # visual state is captured BEFORE the candidate renders, while the
        # accepted artifacts are still the only ones in place.
        try:
            parent_visual = visual_state.collect_visual_state(context, stem)
            visual_state.write_visual_state(
                context.project_dir,
                stem,
                record.previous_revision,
                parent_visual,
            )
        except Exception:
            parent_visual = None

        setattr(record, "_parent_visual_state", parent_visual)
        setattr(record, "_candidate_visual_state", None)

        scope = workspace.open_candidate(
            context,
            stem,
            canonical_code=canonical_code,
            trigger_finding_type=plan.finding_type,
        )
        record.candidate_revision = scope.revision

        self._safe_transition(
            context, stem, SceneState.REPAIRING,
            reason=f"repair:{plan.finding_type}",
        )

        self.router.emit(
            "repair.started",
            scene_id=stem,
            finding_type=plan.finding_type,
            cycle=record.cycle_id,
            routed_to=plan.targets,
        )
        self._journal(
            context, "scene.repair.started", stem, record.candidate_revision,
            payload={
                "finding_type": plan.finding_type,
                "routed_to": list(plan.targets),
                "repair_contract": record.repair_contract,
            },
        )

        try:
            # The contract is the generator's instruction set for this
            # cycle: appended to repair_context so every generator's
            # feedback path (SceneKit and Manim alike) receives the same
            # explicit problems/targets/preserve/forbidden terms.
            try:
                contract_text = evidence.contract_prompt_text(
                    record.repair_contract
                )

                if contract_text:
                    history = context.repair_context.setdefault(str(stem), [])

                    if contract_text not in history:
                        history.append(contract_text)
            except Exception:
                pass

            execution = self.router.execute(plan, context)
            record.routed_to = list(execution.targets_run)
            record.errors.extend(execution.errors)

            if not execution.ok:
                self._restore(context, scope, accepted_results)

                return self._finish(
                    record,
                    Decision.REPAIR_ERRORED,
                    "; ".join(execution.errors)
                    or "repair execution failed",
                    context=context,
                    restored_revision=scope.base_revision,
                )

            self._journal(
                context, "scene.repair.candidate", stem, scope.revision,
                payload={"code_path": str(scope.code_path)},
            )
            self._safe_transition(context, stem, SceneState.RENDERING)

            self._render_candidate(context, stem, record)

            try:
                candidate_visual = visual_state.collect_visual_state(
                    context, stem
                )
                visual_state.write_visual_state(
                    context.project_dir,
                    stem,
                    scope.revision,
                    candidate_visual,
                )
            except Exception:
                candidate_visual = None

            setattr(record, "_candidate_visual_state", candidate_visual)

            self._journal(context, "scene.repair.rendered", stem, scope.revision)
            self._safe_transition(context, stem, SceneState.RENDERED)

            self._verify_candidate(context, stem, record)
            self._journal(context, "scene.repair.verified", stem, scope.revision)
            self._safe_transition(context, stem, SceneState.VERIFYING)

            # Write canonical per-scene report for the candidate revision.
            # This is the evidence the next generation must consume. Written
            # with explicit revision so the accepted latest report is not
            # overwritten until promotion.
            try:
                from .scene_report import write_scene_report, archive_revision
                write_scene_report(context, stem, revision=scope.revision)
                archive_revision(context, stem, revision=scope.revision)
                evidence.write_evidence_bundle(
                    context.project_dir,
                    stem,
                    scope.revision,
                    evidence.build_evidence_bundle(
                        context, stem, revision=scope.revision
                    ),
                )
                evidence.write_change_contract(
                    context.project_dir,
                    stem,
                    scope.revision,
                    record.repair_contract,
                )
                meta = evidence.build_generation_meta(
                    context,
                    stem,
                    revision=scope.revision,
                    parent_revision=scope.base_revision,
                    trigger_finding_type=plan.finding_type,
                )
                gen_meta = getattr(context, "generation_meta", None)

                if isinstance(gen_meta, dict):
                    stem_meta = gen_meta.get(str(stem))

                    if isinstance(stem_meta, dict):
                        meta["model_env"] = str(stem_meta.get("model_env", "") or "")
                        meta["model_primary"] = str(stem_meta.get("model_primary", "") or "")
                        meta["fallbacks"] = list(stem_meta.get("fallbacks", []) or [])

                evidence.write_generation_meta(
                    context.project_dir,
                    stem,
                    scope.revision,
                    meta,
                )
            except Exception:
                pass

            candidate_quality = SceneQuality.collect(context, stem)
            record.candidate_quality = candidate_quality.to_dict()
            record.finding_diff = diff_findings(
                accepted_quality, candidate_quality,
            ).to_dict()

            verdict = self._judge(
                plan,
                accepted_quality,
                candidate_quality,
                context,
                stem,
                record,
            )

            # Convergence check (P0-4): consulted after the candidate has
            # been fully verified, so the stop reason is recorded with
            # complete evidence, and only on the path that would otherwise
            # reject -- an accepted candidate is, by the acceptance rule
            # itself, genuine progress and does not need second-guessing.
            stop_reason = self.convergence.record(
                stem,
                CandidateSignature.of(
                    self._read_candidate_source(scope),
                    candidate_quality.blocking_types.keys(),
                ),
            )

            if verdict is not None:
                decision, reason = verdict

                if stop_reason is StopReason.NO_PROGRESS:
                    decision, reason = (
                        Decision.NO_PROGRESS,
                        f"no progress: identical blocking finding-type "
                        f"signature as the immediately preceding repair "
                        f"cycle ({reason})",
                    )
                elif stop_reason is StopReason.REPAIR_OSCILLATION:
                    decision, reason = (
                        Decision.REPAIR_OSCILLATION,
                        f"oscillation: this blocking finding-type "
                        f"signature already occurred earlier in this "
                        f"scene's repair history ({reason})",
                    )

                self._restore(context, scope, accepted_results)

                return self._finish(
                    record,
                    decision,
                    reason,
                    context=context,
                    restored_revision=scope.base_revision,
                )

            if record.dry_run:
                # Would accept -- but a dry run never commits. Restore the
                # accepted scene exactly as any other non-commit path does,
                # and report the WOULD-BE decision (ACCEPTED) so a caller
                # can see the preview's verdict; record.accepted correctly
                # reads False regardless, since it checks dry_run too.
                self._restore(context, scope, accepted_results)

                return self._finish(
                    record,
                    Decision.ACCEPTED,
                    "[dry-run] would accept -- no changes committed",
                    context=context,
                    restored_revision=scope.base_revision,
                )

            self.convergence.reset(stem)

            revision = workspace.promote(
                context,
                scope,
                canonical_code=canonical_code,
                canonical_render_dir=self._canonical_render_dir(context, stem),
            )
            record.candidate_revision = revision

            # The candidate was judged on a draft-quality render; give the
            # accepted scene its delivery-quality clip now (two-tier render).
            for name in SCENE_RENDERERS:
                renderer = self.plugins_by_name.get(name)
                if renderer is not None and hasattr(renderer, "render_final"):
                    try:
                        renderer.render_final(context, stem)
                    except Exception as exc:  # the draft clip is still a valid clip
                        record.errors.append(f"{name} final-quality render failed: {exc}")
                    break

            # Promoted: update the canonical latest report to this newly
            # accepted revision and archive all four artifacts.
            try:
                from .scene_report import write_scene_report, archive_revision
                write_scene_report(context, stem)
                archive_revision(context, stem, revision=revision)
                evidence.write_evidence_bundle(
                    context.project_dir,
                    stem,
                    revision,
                    evidence.build_evidence_bundle(
                        context, stem, revision=revision
                    ),
                )
                evidence.sync_accepted_dir(context, stem)
            except Exception:
                pass

            # The scene genuinely changed: everything downstream of it,
            # including out/final.mp4, is stale by revision comparison.
            context.repair_context.pop(str(stem), None)

            return self._finish(
                record,
                Decision.ACCEPTED,
                "",
                context=context,
            )

        except (Exception, SystemExit) as exc:
            # A crash mid-cycle must never leave the accepted scene lost or
            # a candidate half-promoted.
            record.errors.append(f"{type(exc).__name__}: {exc}")

            if context.candidate is not None:
                self._restore(context, scope, accepted_results)

            finished = self._finish(
                record,
                Decision.REPAIR_ERRORED,
                f"repair cycle raised: {type(exc).__name__}: {exc}",
                context=context,
                restored_revision=scope.base_revision,
            )

            # Restored and recorded; now stop. Every remaining repair would
            # call the same spent provider and fail in the same way.
            from .. import llm

            if llm.is_provider_outage(exc):
                raise

            return finished

    # ------------------------------------------------------------------
    # Judgement -- the acceptance rule
    # ------------------------------------------------------------------

    def _has_verification_unavailable(
        self,
        quality: SceneQuality,
        context: SceneContext,
        stem: str,
    ) -> list[str]:
        """Scene stems that have a VERIFICATION_UNAVAILABLE BLOCKING finding."""
        found: list[str] = []
        target = str(stem)
        for plugin_name, results in (context.check_results or {}).items():
            if not isinstance(results, list):
                continue
            for finding in results:
                if not isinstance(finding, dict):
                    continue
                owner = str(finding.get("stem") or finding.get("scene_id") or "")
                if owner != target:
                    continue
                ft = str(finding.get("finding_type", "")).strip()
                vs = str(finding.get("verifier_state", "")).strip()
                is_unavailable = ft == "verification_unavailable" or vs == "VERIFICATION_UNAVAILABLE"
                # Legacy narrow check: any BLOCKING verification_unavailable
                if is_unavailable and finding.get("severity") == "BLOCKING":
                    found.append(f"{plugin_name}:{ft}")
                # Also treat render/execution hard failures as unavailable for
                # acceptance purposes (they are not layout/semantic but still
                # make the candidate not certifiable).
                if ft in {"manim_crash", "execution_failure", "stills_render_failure", "render_failure"}:
                    sev = str(finding.get("severity", "")).strip().upper()
                    status = str(finding.get("status", "")).strip().lower()
                    if sev == "BLOCKING" or status == "fail":
                        found.append(f"{plugin_name}:{ft}")
        return found

    def _judge(
        self,
        plan: Any,
        accepted: SceneQuality,
        candidate: SceneQuality,
        context: SceneContext,
        stem: str,
        record: RepairDecisionRecord,
    ) -> tuple[Decision, str] | None:
        """Return ``None`` to accept, or ``(decision, reason)`` to reject."""

        # Rule B -- VERIFICATION_UNAVAILABLE for a required verifier => REJECT
        # This precedes the generic blocking checks so the reason is explicit:
        # "verification unavailable" rather than merely "new blocking finding".
        unavailable = self._has_verification_unavailable(candidate, context, stem)
        if unavailable:
            return (
                Decision.VERIFIER_FAILED,
                f"candidate has VERIFICATION_UNAVAILABLE for required verifier: {', '.join(sorted(set(unavailable)))}",
            )

        # Rule C -- render/execution failure => REJECT (also covered above,
        # but keep explicit message for execution_status dimension).
        # Check for empty render artifact or missing clip after render step.
        rend = context.render_artifacts.get(str(stem))
        if rend is not None:
            manifest = getattr(rend, "manifest", None) or []
            clip = rend.clip_path() if hasattr(rend, "clip_path") else getattr(rend, "clip", None)
            has_output = bool(manifest) or (clip is not None and Path(clip).exists() if isinstance(clip, (str, Path)) else False)
            # If the candidate's render produced no output at all, it's a
            # failed execution even if no explicit finding was emitted yet.
            # The accepted scene had output (otherwise it wouldn't have been
            # accepted), so this is a regression.
            if not has_output:
                # Only flag if the accepted had output
                accepted_rend = record.previous_quality.get("stem")  # fallback
                # Use the accepted quality's has_evidence as proxy; simpler:
                # if candidate has no manifest/clip but accepted did, reject.
                # Check the snapshot's previous_quality blocking etc. is not
                # needed -- just check that candidate render is empty while
                # we have a previous revision.
                if record.previous_revision > 0:
                    return (
                        Decision.VERIFIER_FAILED,
                        "candidate render/execution produced no output (missing manifest and clip)",
                    )

        # Rule 1a -- no newly-introduced blocking finding types.
        introduced = new_blocking_types(accepted, candidate)

        if introduced:
            summary = ", ".join(
                f"{name} x{count}" for name, count in sorted(introduced.items())
            )

            return (
                Decision.REGRESSION_REJECTED,
                f"repair introduced new blocking finding(s): {summary}",
            )

        # Rule 1b -- blocking count must not increase.
        if candidate.blocking > accepted.blocking:
            return (
                Decision.REGRESSION_REJECTED,
                f"blocking findings rose {accepted.blocking} -> "
                f"{candidate.blocking}",
            )

        # Rule 2 -- the defect that triggered this repair must be gone.
        if plan.finding_type in candidate.blocking_types:
            return (
                Decision.TARGET_DEFECT_UNRESOLVED,
                f"the triggering defect {plan.finding_type!r} is still "
                "present after repair",
            )

        # Rule 3 -- the candidate must not be a net downgrade.
        comparison = compare(accepted, candidate)
        record.comparison = comparison.to_dict()

        if comparison.verdict in (Verdict.WORSE,):
            return (
                Decision.REGRESSION_REJECTED,
                f"quality regressed: {comparison.reason}",
            )

        if comparison.verdict is Verdict.INSUFFICIENT_EVIDENCE:
            return (
                Decision.VERIFIER_FAILED,
                f"cannot establish the candidate is at least as good: "
                f"{comparison.reason}",
            )

        # Rule 4 -- per-dimension hard invariants (Phase 9/10). Compare
        # counts cannot see WHERE quality moved between dimensions: a
        # candidate that trades two passing-layout checks for two semantic
        # warnings keeps every total identical while silently degrading a
        # dimension the accepted revision had clean. A dimension that
        # passed in the accepted revision is a hard constraint, tolerant
        # only of noise-level movement.
        accepted_total = sum(
            int(record.previous_quality.get(key, 0) or 0)
            for key in ("blocking", "warnings", "passes", "skips")
        )

        if accepted_total > 0:
            candidate_quality = record.candidate_quality or candidate.to_dict()

            for dimension in DIMENSION_SCORE_KEYS:
                previous = float(
                    record.previous_quality.get(dimension, 100) or 0
                )
                current = float(candidate_quality.get(dimension, 100) or 0)

                if (
                    previous >= 95.0
                    and (previous - current) > DIMENSION_REGRESSION_TOLERANCE
                ):
                    name = dimension.replace("_score", "")

                    return (
                        Decision.REGRESSION_REJECTED,
                        f"hard dimension regression: {name} "
                        f"{previous:.0f} -> {current:.0f} (tolerance "
                        f"{DIMENSION_REGRESSION_TOLERANCE:.0f}); a higher "
                        "score elsewhere does not override it",
                    )

        # Rule 5 -- visual-diff guard (Phase 13). A LOCAL or REGIONAL
        # repair that churns the visual inventory (states vanish, frames
        # drop, audit warnings multiply) fixed something else than what it
        # was asked to fix. SCENE-scoped repairs are allowed to restructure.
        parent_visual = getattr(record, "_parent_visual_state", None)
        candidate_visual = getattr(record, "_candidate_visual_state", None)

        if parent_visual and candidate_visual:
            repair_scope = str(
                record.repair_contract.get("repair_scope", "") or ""
            )

            if repair_scope in (evidence.SCOPE_LOCAL, evidence.SCOPE_REGIONAL):
                diff = visual_state.visual_diff(parent_visual, candidate_visual)

                if diff.get("regression_suspected"):
                    return (
                        Decision.REGRESSION_REJECTED,
                        "visual regression in a "
                        f"{repair_scope.lower()} repair: "
                        + "; ".join(diff.get("flags", [])),
                    )

        return None

    # ------------------------------------------------------------------
    # Candidate production and verification
    # ------------------------------------------------------------------

    def _render_candidate(
        self,
        context: SceneContext,
        stem: str,
        record: RepairDecisionRecord,
    ) -> None:
        """Render the candidate using whichever renderer is active."""

        for name in SCENE_RENDERERS:
            renderer = self.plugins_by_name.get(name)

            if renderer is None:
                continue

            try:
                if hasattr(renderer, "regenerate_one"):
                    renderer.regenerate_one(context, stem)
                else:
                    renderer.run(context)
            except (Exception, SystemExit) as exc:
                record.errors.append(
                    f"{name} candidate render failed: "
                    f"{type(exc).__name__}: {exc}"
                )

            return

    def _verify_candidate(
        self,
        context: SceneContext,
        stem: str,
        record: RepairDecisionRecord,
    ) -> None:
        """Re-run EVERY scene-scoped verifier against the candidate.

        Not just the one that failed. Accepting on the strength of the
        original complaint alone is exactly how a repair that fixes layout
        by breaking continuity gets through.
        """

        self._clear_scene_results(context, stem)

        for name in SCENE_OBSERVERS + SCENE_VERIFIERS:
            plugin = self.plugins_by_name.get(name)

            if plugin is None or not plugin.enabled():
                continue

            # Dependency-aware orchestration: if the renderer already
            # failed to produce output for this stem, visual observers and
            # verifiers that require a rendered artifact cannot meaningfully
            # run. Mark them as VERIFICATION_UNAVAILABLE rather than letting
            # them crash with FileNotFoundError or silently pass.
            if name in SCENE_OBSERVERS + ("verifier_spatial", "verifier_layout", "verifier_motion", "verifier_temporal"):
                rend = context.render_artifacts.get(str(stem))
                # observer_visual and downstream spatial/layout/motion/temporal
                # all need a clip/manifest. If none exists, record
                # unavailable and skip the actual run to avoid cascading
                # misleading errors.
                if rend is None or (not getattr(rend, "manifest", None) and rend.clip_path() is None):
                    from .finding import verification_unavailable, Category

                    # Map plugin to category for the unavailable finding
                    cat_map = {
                        "observer_visual": Category.TECHNICAL,
                        "verifier_spatial": Category.SPATIAL,
                        "verifier_layout": Category.LAYOUT,
                        "verifier_motion": Category.SPATIAL,
                        "verifier_temporal": Category.TEMPORAL,
                    }
                    cat = cat_map.get(name, Category.TECHNICAL)
                    # For observer, we don't emit a finding (it never does);
                    # for verifiers, emit an explicit unavailable so
                    # final_pass and _judge can see it.
                    if name != "observer_visual":
                        context.check_results.setdefault(name, []).append(
                            verification_unavailable(
                                verifier=name,
                                stem=stem,
                                reason=f"required render artifact missing -- {name} cannot run without a rendered clip",
                                category=cat,
                            )
                        )
                        # Record for the decision log
                        record.verifier_results.setdefault(name, []).append(
                            verification_unavailable(
                                verifier=name,
                                stem=stem,
                                reason="required render artifact missing",
                                category=cat,
                            )
                        )
                    record.errors.append(f"{name} skipped: render artifact missing for {stem}")
                    continue

            try:
                result = plugin.run(context)

                if isinstance(result, SceneContext):
                    context = result

            except (Exception, SystemExit) as exc:
                # A verifier crash must never be silent PASS -- record it as
                # VERIFICATION_UNAVAILABLE so the candidate is rejected and
                # final_pass cannot be True.
                from .finding import verification_unavailable, Category

                record.errors.append(
                    f"{name} re-verification failed: "
                    f"{type(exc).__name__}: {exc}"
                )
                try:
                    # Best-effort mapping for category
                    cat = Category.TECHNICAL
                    if "layout" in name:
                        cat = Category.LAYOUT
                    elif "spatial" in name:
                        cat = Category.SPATIAL
                    elif "semantic" in name:
                        cat = Category.SEMANTIC
                    elif "temporal" in name:
                        cat = Category.TEMPORAL
                    elif "execution" in name:
                        cat = Category.STRUCTURAL
                    context.check_results.setdefault(name, []).append(
                        verification_unavailable(
                            verifier=name,
                            stem=stem,
                            reason=f"{name} crashed: {type(exc).__name__}: {exc}",
                            category=cat,
                        )
                    )
                except Exception:
                    pass
                continue

            produced = context.check_results.get(name)

            if isinstance(produced, list):
                scene_scoped = [
                    finding
                    for finding in produced
                    if isinstance(finding, dict)
                    and str(
                        finding.get("stem") or finding.get("scene_id") or ""
                    ) == str(stem)
                ]

                if scene_scoped:
                    record.verifier_results[name] = [
                        copy.deepcopy(f) for f in scene_scoped
                    ]
                elif name in SCENE_VERIFIERS:
                    passed = {
                        "status": "pass",
                        "stem": str(stem),
                        "scene_id": str(stem),
                        "finding_type": "ok",
                        "category": {
                            "verifier_execution": "TECHNICAL",
                            "verifier_semantic": "SEMANTIC",
                            "verifier_spatial": "SPATIAL",
                            "verifier_layout": "LAYOUT",
                            "verifier_motion": "SPATIAL",
                            "verifier_lifecycle": "TECHNICAL",
                            "verifier_temporal": "TEMPORAL",
                        }.get(name, "TECHNICAL"),
                    }
                    context.check_results.setdefault(name, []).append(passed)
                    record.verifier_results[name] = [copy.deepcopy(passed)]

    # ------------------------------------------------------------------
    # Scene-scoped check-result bookkeeping
    # ------------------------------------------------------------------

    @staticmethod
    def _snapshot_scene_results(
        context: SceneContext,
        stem: str,
    ) -> dict[str, list[dict[str, Any]]]:
        """Deep-copy every finding recorded against one scene."""

        target = str(stem)
        snapshot: dict[str, list[dict[str, Any]]] = {}

        for plugin_name, results in context.check_results.items():
            if not isinstance(results, list):
                continue

            mine = [
                copy.deepcopy(finding)
                for finding in results
                if isinstance(finding, dict)
                and str(
                    finding.get("stem") or finding.get("scene_id") or ""
                ) == target
            ]

            if mine:
                snapshot[plugin_name] = mine

        return snapshot

    @staticmethod
    def _clear_scene_results(
        context: SceneContext,
        stem: str,
    ) -> None:
        """Drop one scene's findings, leaving every other scene's intact."""

        target = str(stem)

        for plugin_name in list(context.check_results):
            results = context.check_results.get(plugin_name)

            if not isinstance(results, list):
                continue

            kept = [
                finding
                for finding in results
                if not (
                    isinstance(finding, dict)
                    and str(
                        finding.get("stem") or finding.get("scene_id") or ""
                    ) == target
                )
            ]

            if len(kept) != len(results):
                context.check_results[plugin_name] = kept

    def _restore(
        self,
        context: SceneContext,
        scope: Any,
        accepted_results: dict[str, list[dict[str, Any]]],
    ) -> None:
        """Put the accepted scene back, files and evidence alike."""

        stem = scope.stem

        workspace.discard(context, scope)

        self._clear_scene_results(context, stem)

        for plugin_name, results in accepted_results.items():
            context.check_results.setdefault(plugin_name, []).extend(
                copy.deepcopy(results)
            )

    # ------------------------------------------------------------------
    # Path resolution
    # ------------------------------------------------------------------

    def _canonical_code_path(
        self,
        context: SceneContext,
        stem: str,
    ) -> Path:
        """Where this scene's accepted source lives.

        Manim is the only code generator now: the SceneKit alternative was
        ``build/scenes/scene_<stem>.py``, produced by the retired
        ``generator_code`` plugin, and this used to fall back to
        ``stills.scene_path`` when ``generator_manim`` was absent. That fallback
        is gone with ``stills.py``, so an unrecognised plugin set now resolves
        to the Manim path rather than raising ``ModuleNotFoundError`` -- which
        is what it did for every minimal ``plugins_by_name`` (36 tests' worth).
        """
        return (
            Path(context.project_dir)
            / "build"
            / "manim"
            / f"scene_{stem}.py"
        )

    def _canonical_render_dir(
        self,
        context: SceneContext,
        stem: str,
    ) -> Path | None:
        """Where this scene's accepted render lives, if it has a directory.

        Always None: only the retired stills renderer kept a per-scene render
        *directory* (``build/scenes/<stem>/``). The Manim renderer writes a
        single clip into ``sections/``, which ``promote()`` handles through the
        candidate's own render dir contents.
        """
        return None

    # ------------------------------------------------------------------
    # Recording
    # ------------------------------------------------------------------

    def _finish(
        self,
        record: RepairDecisionRecord,
        decision: Decision,
        reason: str,
        *,
        context: SceneContext | None = None,
        restored_revision: int | None = None,
    ) -> RepairDecisionRecord:
        record.decision = decision.value
        record.rejection_reason = reason
        record.restored_revision = restored_revision

        # Maintain the repeat-trigger short-circuit map (see __init__).
        # Dry runs preview without side effects, so they neither read
        # (handled at the repair_scene entry check) nor write here.
        try:
            if not getattr(record, "dry_run", False) and record.stem:
                if decision == Decision.ACCEPTED:
                    self._last_trigger_sig.pop(str(record.stem), None)
                elif record.triggering_findings:
                    self._last_trigger_sig[str(record.stem)] = _trigger_sig(
                        record.triggering_findings
                    )
        except Exception:
            pass

        # Resolved-episode cleanup: renderer_manim_finish treats ANY
        # repair_context entry as "regenerated code not yet re-verified"
        # and refuses the clip. Once a scene has no BLOCKING findings
        # left -- accepted, downgraded to WARNING at budget exhaustion,
        # or dropped -- its accepted clip is current and a leftover entry
        # is stale metadata that wrongly blocks the whole assembly
        # ("pending repair diagnostics still exist" for a repair episode
        # that already concluded; observed live on scene 03 after its
        # layout finding downgraded BLOCKING -> WARNING). A scene that
        # still blocks keeps its entry, preserving the generator's
        # contract history for the next cycle. Dry runs leave zero trace
        # and never touch this.
        try:
            if (
                context is not None
                and not getattr(record, "dry_run", False)
                and record.stem
                and not _stem_has_blocking(context, str(record.stem))
            ):
                context.repair_context.pop(str(record.stem), None)
        except Exception:
            pass

        self.decisions.append(record)
        self._write(record)

        self.router.emit(
            "repair.finished",
            scene_id=record.stem,
            finding_type=record.trigger_finding_type,
            cycle=record.cycle_id,
            outcome=record.decision,
        )

        if self.logger is not None:
            try:
                self.logger.info(
                    f"repair {record.stem} rev{record.previous_revision}"
                    f"->{record.candidate_revision}: {record.decision}"
                    + (f" -- {reason}" if reason else "")
                )
            except Exception:
                pass

        # context is optional so this stays callable from anywhere _finish
        # was already called from without one -- every real call site does
        # pass it, this is only a safety net for future/test callers.
        if context is not None:
            self._journal_repair_outcome(context, record, decision)

            # A dry run (Phase 18) is a preview: it must leave zero trace
            # in the scene's lifecycle state or its persisted revision
            # history, regardless of what decision it would have reached.
            # The journal event above still records it -- observability
            # without commitment is exactly the point of a dry run.
            if not record.dry_run:
                self._transition_after_repair(context, record.stem, decision)
                self._record_revision_history(context, record, decision)

        return record

    # ------------------------------------------------------------------
    # Durable journal + lifecycle -- both fail-safe, never derail a cycle
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_repair_contract(plan: Any) -> dict[str, Any]:
        """Read the router's repair goal/invariants off a ``RepairPlan``.

        Defensive against simplified test doubles (``test_layout_semantic
        .py``'s ``_Plan``, and this module's own test fixtures) which only
        implement ``finding_type``/``targets``/``routable`` -- an absent
        attribute yields an empty/default value rather than an
        ``AttributeError`` breaking a repair cycle over pure observability.
        """

        return {
            "category": getattr(plan, "category", "") or "",
            "subtype": getattr(plan, "subtype", None),
            "allowed_changes": list(getattr(plan, "allowed_changes", None) or []),
            "protected_properties": list(
                getattr(plan, "protected_properties", None) or []
            ),
            "repair_instruction": getattr(plan, "repair_instruction", "") or "",
        }

    @staticmethod
    def _project_name(context: SceneContext) -> str:
        project_dir = getattr(context, "project_dir", None)

        if project_dir is None:
            return ""

        return getattr(project_dir, "name", str(project_dir))

    def _journal(
        self,
        context: SceneContext,
        event_type: str,
        stem: str,
        revision: int,
        *,
        status: str = "ok",
        payload: dict[str, Any] | None = None,
    ) -> None:
        if self.journal is None:
            return

        self.journal.append(
            event_type=event_type,
            project=self._project_name(context),
            scene_id=stem,
            revision=revision,
            status=status,
            payload=payload or {},
        )

    def _journal_repair_outcome(
        self,
        context: SceneContext,
        record: RepairDecisionRecord,
        decision: Decision,
    ) -> None:
        if record.dry_run:
            # A dry run never commits, so it is never a genuine
            # scene.accepted -- always report it as a rollback (the
            # candidate WAS opened and rendered, then always discarded)
            # regardless of what decision it would have reached. The
            # would-be decision is still in the payload.
            event_type, status = "scene.rollback", "ok"
        elif decision is Decision.ACCEPTED:
            event_type, status = "scene.accepted", "ok"
        elif record.restored_revision is not None:
            # A candidate was opened and then discarded -- a genuine
            # rollback, not merely "never got to try".
            event_type, status = "scene.rollback", "fail"
        else:
            # NOT_ROUTABLE / REPAIR_BUDGET_EXHAUSTED -- no candidate was
            # ever opened for this cycle.
            event_type, status = "scene.rejected", "fail"

        self._journal(
            context,
            event_type,
            record.stem,
            record.candidate_revision,
            status=status,
            payload={
                "decision": decision.value,
                "reason": record.rejection_reason,
                "finding_diff": record.finding_diff,
                "dry_run": record.dry_run,
                # Phase 14 failure attribution: CAUSE / DETECTED_BY /
                # TARGET / REPAIR / RESULT for later failure-class analysis.
                "attribution": {
                    "cause": record.trigger_finding_type,
                    "detected_by": record.source_plugin,
                    "target": list(record.routed_to),
                    "repair": {
                        "scope": str(record.repair_contract.get("repair_scope", "")),
                        "category": str(record.repair_contract.get("category", "")),
                    },
                    "result": decision.value,
                },
            },
        )

    def _safe_transition(
        self,
        context: SceneContext,
        stem: str,
        to_state: SceneState,
        *,
        reason: str = "",
    ) -> None:
        """Attempt a lifecycle transition; never let a mismatch break a cycle.

        Lifecycle tracking is observational (matching the fail-safe posture
        already established by ``journal``/``quality_report``) -- an
        ``InvalidTransition`` here means the state machine's model of this
        scene's history and the repair controller's own bookkeeping have
        drifted, which is worth recording, not worth crashing a real build
        over.
        """

        try:
            lifecycle_transition(context, stem, to_state, journal=self.journal, reason=reason)
        except InvalidTransition as exc:
            self._journal(
                context, "harness.selfcheck", stem,
                context.scene_versions.get(str(stem), 0),
                status="skip",
                payload={"note": f"lifecycle transition skipped: {exc}"},
            )

    def _transition_after_repair(
        self,
        context: SceneContext,
        stem: str,
        decision: Decision,
    ) -> None:
        if decision is Decision.ACCEPTED:
            self._safe_transition(context, stem, SceneState.ACCEPTED, reason="repair accepted")
            self.convergence.reset(stem)
            return

        if decision in (Decision.NOT_ROUTABLE, Decision.REPAIR_BUDGET_EXHAUSTED):
            # Nothing was attempted -- no candidate was ever opened, so the
            # scene's state is exactly what it already was.
            return

        # Every other decision discarded a candidate. Try REJECTED first
        # (valid from VERIFYING, the common case where a candidate was
        # fully evaluated) then ROLLED_BACK (valid from REJECTED, and also
        # directly from REPAIRING for an early-exit failure that never
        # reached VERIFYING) -- _safe_transition silently skips whichever
        # hop does not apply to the actual current state rather than
        # requiring the caller to know which path this cycle took.
        self._safe_transition(context, stem, SceneState.REJECTED, reason=decision.value)
        self._safe_transition(context, stem, SceneState.ROLLED_BACK, reason=decision.value)

    def _record_revision_history(
        self,
        context: SceneContext,
        record: RepairDecisionRecord,
        decision: Decision,
    ) -> None:
        """Persist this cycle's outcome to ``revisions.json`` (P1-2).

        Only real, individually-repairable scenes are tracked -- whole-
        video findings (``lineage.GLOBAL_STEM``) have no per-scene
        revision to record against. Every decision is recorded, not just
        acceptances: a rejected attempt's reasoning is otherwise lost the
        moment ``workspace.discard`` removes its sidecar files.
        """

        if not lineage.is_scene_stem(record.stem):
            return

        # Build rich manifest fields for the research ledger
        try:
            changed_files = []
            # Candidate source and render are the two files that may have
            # changed in this cycle. We record them even when the candidate
            # was discarded, so the manifest answers "what was attempted".
            if record.candidate_revision:
                changed_files.append(f"scene_{record.stem}.py:rev{record.candidate_revision}")
            verifier_statuses: dict[str, str] = {}
            all_findings: list[dict[str, Any]] = []
            for vname, vresults in (record.verifier_results or {}).items():
                if isinstance(vresults, list) and vresults:
                    # Summarise verifier status by its most severe finding
                    has_blocking = any(
                        isinstance(f, dict) and str(f.get("severity", "")).upper() == "BLOCKING" for f in vresults
                    )
                    has_fail = any(isinstance(f, dict) and str(f.get("status", "")).lower() == "fail" for f in vresults)
                    if has_blocking or has_fail:
                        verifier_statuses[vname] = "fail"
                    elif any(isinstance(f, dict) and str(f.get("status", "")).lower() in {"warn"} for f in vresults):
                        verifier_statuses[vname] = "warn"
                    elif any(isinstance(f, dict) and str(f.get("status", "")).lower() == "pass" for f in vresults):
                        verifier_statuses[vname] = "pass"
                    else:
                        verifier_statuses[vname] = "skip"
                    all_findings.extend([dict(f) for f in vresults if isinstance(f, dict)])
                else:
                    verifier_statuses[vname] = "unknown"
            # Also include triggering findings
            for tf in record.triggering_findings or []:
                if isinstance(tf, dict):
                    all_findings.append(dict(tf))
            # Render status
            rend = context.render_artifacts.get(record.stem) if context else None
            if rend is None:
                render_status = "missing"
            elif getattr(rend, "manifest", None) or getattr(rend, "clip", None):
                render_status = "rendered"
            else:
                render_status = "failed"
        except Exception:
            changed_files = []
            render_status = ""
            verifier_statuses = {}
            all_findings = list(record.triggering_findings or [])
        # Hash of the source on disk at the moment this entry is written --
        # the newly-promoted source for an accepted decision, the restored
        # (unchanged) prior source for a rejected one. See
        # revision_history.last_pass_for_verifier for why this matters.
        source_sha256 = ""
        try:
            code = (context.code_artifacts or {}).get(str(record.stem))
            if code is not None and getattr(code, "path", None) is not None:
                source_sha256 = evidence.sha256_file(Path(code.path)) or ""
        except Exception:
            source_sha256 = ""

        entry = RevisionEntry(
            revision=record.candidate_revision,
            parent_revision=record.previous_revision,
            timestamp=record.timestamp,
            reason=f"repair:{record.trigger_finding_type}",
            decision=decision.value,
            repair_contract=record.repair_contract,
            finding_diff=record.finding_diff,
            quality=record.candidate_quality,
            triggering_finding=dict(record.triggering_findings[0]) if record.triggering_findings else {},
            changed_files=changed_files,
            render_status=render_status,
            verifier_statuses=verifier_statuses,
            findings=all_findings,
            quality_before=dict(record.previous_quality or {}),
            quality_after=dict(record.candidate_quality or {}),
            rejection_reason=record.rejection_reason if decision.value != "accepted" else "",
            source_sha256=source_sha256,
        )

        record_revision(
            getattr(context, "project_dir", None),
            record.stem,
            entry,
            accepted=(decision is Decision.ACCEPTED),
        )

    @staticmethod
    def _read_candidate_source(scope: Any) -> str:
        """Best-effort read of a candidate's source text, for hashing.

        Never raises -- a candidate that failed before writing any source
        (e.g. the repair target crashed) still needs a signature so the
        convergence tracker has something deterministic to compare.
        """

        try:
            path = getattr(scope, "code_path", None)

            if path is not None and Path(path).exists():
                return Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            pass

        return ""

    def _write(
        self,
        record: RepairDecisionRecord,
    ) -> None:
        """Append one decision to the repair log. Never raises."""

        if self.log_path is None:
            return

        try:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)

            with self.log_path.open("a", encoding="utf-8") as handle:
                handle.write(
                    json.dumps(record.to_dict(), ensure_ascii=False) + "\n"
                )
        except Exception:
            return

    # ------------------------------------------------------------------
    # Summary
    # ------------------------------------------------------------------

    def summary(self) -> dict[str, int]:
        """Counts per decision, for the self-correction report."""

        counts: dict[str, int] = {}

        for record in self.decisions:
            counts[record.decision] = counts.get(record.decision, 0) + 1

        return counts


__all__ = [
    "BUDGET_EXHAUSTION_DOWNGRADE_PLUGINS",
    "DEFAULT_MAX_REPAIRS_PER_SCENE",
    "DEFAULT_MAX_TOTAL_REPAIRS",
    "Decision",
    "RepairController",
    "RepairDecisionRecord",
    "SCENE_RENDERERS",
    "SCENE_VERIFIERS",
    "WHOLE_VIDEO_VERIFIERS",
]
