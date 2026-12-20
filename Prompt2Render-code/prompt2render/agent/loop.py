"""The agent loop: observe -> decide -> act -> observe -> reflect.

What makes this agentic rather than a pipeline
----------------------------------------------
The harness is a fixed sequence of stages with a repair step welded to each
one. This loop inverts that: it takes a *goal*, looks at the project's real
state, chooses the next operation from a typed tool registry, measures what
that operation actually changed, and decides -- with a confidence score --
whether it is done, needs different evidence, or should stop.

Three properties are enforced by the loop rather than requested in a prompt:

* **Budgets bound everything.** Steps, model calls and artifact mutations
  are counted and stop the run. ``max_llm_calls=0`` is a supported, default
  configuration: the loop then reasons entirely in code and costs nothing.
* **Progress is measured, not asserted.** After every action the loop
  re-observes and compares. Two consecutive actions that do not move the
  blocking count end the run, so an oscillation cannot burn a budget the
  way it did in the pre-controller repair loops.
* **Nothing is unlogged.** Every observation, decision, action result and
  reflection is appended to a JSONL transcript, including the ones that
  failed. A reader can reconstruct the run without running it.

The planner is policy-first: a deterministic policy picks the action, and a
model is consulted only when a caller has granted model budget *and* the
policy cannot distinguish between options. A model failure degrades to the
policy, never to a crash.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .budget import Budget
from .critique import Critique, build_critique_prompt, parse_critique
from .tools import ToolRegistry, ToolResult
from .toolsets import (
    AgentSession,
    blocking_findings,
    build_registry,
    group_by_stem,
    observe,
    observation_summary,
)
from .transcript import Transcript

#: How many consecutive actions without a reduction in blocking findings
#: end the run. One is too eager (a repair may need a second pass); three
#: is budget the loop cannot justify.
MAX_NO_PROGRESS = 2

#: Cap on findings summarised into one decision prompt.
MAX_PROMPT_FINDINGS = 12


@dataclass
class Action:
    """One decided step."""

    tool: str
    args: dict[str, Any] = field(default_factory=dict)
    rationale: str = ""


@dataclass
class AgentRun:
    """The result of one agent run."""

    goal: str
    stop_reason: str
    budget: Budget
    transcript: Transcript
    final_observation: dict[str, Any]
    critique: Critique
    actions: list[dict[str, Any]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.critique.settled and self.critique.verdict == "accept"

    def to_dict(self) -> dict[str, Any]:
        return {
            "goal": self.goal,
            "ok": self.ok,
            "stop_reason": self.stop_reason,
            "critique": self.critique.to_dict(),
            "budget": self.budget.to_dict(),
            "observation": self.final_observation,
            "actions": list(self.actions),
            "transcript": self.transcript.to_dict(),
        }

    def summary(self) -> str:
        return (
            f"{'PASS' if self.ok else 'INCOMPLETE'} — {self.critique.describe()}; "
            f"stopped: {self.stop_reason}; {self.budget.describe()}; "
            f"{len(self.actions)} action(s)"
        )


class AgentLoop:
    """Run one goal-directed, budgeted, tool-using session."""

    def __init__(
        self,
        session: AgentSession,
        *,
        goal: str = "",
        budget: Budget | None = None,
        registry: ToolRegistry | None = None,
        transcript_path: Path | str | None = None,
        dry_run: bool = False,
        on_event: Callable[[str, dict[str, Any]], None] | None = None,
    ) -> None:
        self.session = session
        self.session.goal = goal or session.goal
        self.budget = budget or Budget()
        self.registry = registry or build_registry(session)
        self.transcript = Transcript(transcript_path)
        self.dry_run = bool(dry_run)
        self.on_event = on_event

        self._done: set[str] = set()
        self._no_progress = 0
        self._report_written = False
        self.actions: list[dict[str, Any]] = []

    # ------------------------------------------------------------------
    # Entry point
    # ------------------------------------------------------------------

    def run(self) -> AgentRun:
        self._emit("run.started", {
            "goal": self.session.goal,
            "tools": self.registry.names(),
            "budget": self.budget.to_dict(),
            "dry_run": self.dry_run,
        })
        self.transcript.record(
            "run.started",
            summary=self.session.goal or "(no goal given)",
            tools=self.registry.names(),
            budget=self.budget.to_dict(),
            dry_run=self.dry_run,
        )

        state = observe(self.session)
        critique = self._reflect_initial(state)

        while True:
            reason = self.budget.exhausted()
            if reason:
                self.budget.stop(reason)
                break

            self.transcript.next_step()

            state = self._observe(state)

            action = self._decide(state)
            if action is None:
                self.budget.stop("no further action available")
                break

            if not self._permitted(action):
                self.budget.stop(
                    f"{action.tool} is not permitted under the current budget"
                )
                break

            self.budget.spend_step()

            before = state
            result = self._act(action)
            after = self._observe(before, quiet=True)

            delta = before["blocking_count"] - after["blocking_count"]

            critique = self._reflect(before, after, result, action, delta)

            if delta > 0:
                self._no_progress = 0
            elif action.tool != "write_report":
                self._no_progress += 1

            if critique.settled and self._report_written:
                self.budget.stop("critic reached full confidence")
                break

            # ``write_report`` is the terminal action: once the run has
            # been recorded there is nothing left for the loop to choose,
            # so stop with whatever the last reflection concluded.
            if self._report_written:
                self.budget.stop("run recorded; no further action available")
                break

            if self._no_progress >= MAX_NO_PROGRESS:
                self.budget.stop(
                    f"{self._no_progress} consecutive actions without "
                    "reducing the blocking finding count"
                )
                break

        state = observe(self.session)

        if not critique.settled:
            critique = Critique(
                verdict=critique.verdict,
                confidence=critique.confidence,
                missing=critique.missing
                or ["the run ended before the critic was satisfied"],
                rationale=(
                    f"{critique.rationale} | stopped: "
                    f"{self.budget.stop_reason or 'budget'}"
                ).strip(" |"),
            )

        self.transcript.record(
            "run.finished",
            summary=critique.describe(),
            stop_reason=self.budget.stop_reason,
            ok=(critique.settled and critique.verdict == "accept"),
            blocking=int(state.get("blocking_count", 0)),
        )
        self._emit("run.finished", {
            "critique": critique.to_dict(),
            "stop_reason": self.budget.stop_reason,
        })

        self.session.extra["run"] = self.budget.to_dict()

        return AgentRun(
            goal=self.session.goal,
            stop_reason=self.budget.stop_reason or "budget",
            budget=self.budget,
            transcript=self.transcript,
            final_observation=state,
            critique=critique,
            actions=list(self.actions),
        )

    # ------------------------------------------------------------------
    # Phases
    # ------------------------------------------------------------------

    def _observe(self, state: dict[str, Any], quiet: bool = False) -> dict[str, Any]:
        fresh = observe(self.session)
        if not quiet:
            self.transcript.record(
                "observe", summary=observation_summary(fresh).replace("\n", " | "),
                state=fresh,
            )
            self._emit("observe", fresh)
        return fresh

    def _decide(self, state: dict[str, Any]) -> Action | None:
        """Choose the next action. Policy first, model only if granted."""
        action = self._policy(state)
        source = "policy"

        if action is None:
            return None

        if self.budget.can_llm() and action.tool in {"repair_scene"}:
            chosen = self._model_decide(state, action)
            if chosen is not None:
                action, source = chosen, "model"

        self.transcript.record(
            "decide",
            summary=f"{action.tool}({action.args}) — {action.rationale}",
            tool=action.tool,
            args=action.args,
            rationale=action.rationale,
            source=source,
        )
        self._emit("decide", {"tool": action.tool, "args": action.args,
                              "rationale": action.rationale, "source": source})
        return action

    def _permitted(self, action: Action) -> bool:
        tool = self.registry.get(action.tool)
        if tool is None:
            return False
        if tool.mutates and not self.dry_run and not self.budget.can_mutate():
            return False
        return True

    def _act(self, action: Action) -> ToolResult:
        args = dict(action.args)
        if self.dry_run and self.registry.get(action.tool) is not None:
            tool = self.registry.get(action.tool)
            if tool is not None and tool.mutates:
                args["dry_run"] = True

        result = self.registry.call(action.tool, args)

        tool = self.registry.get(action.tool)
        if (
            tool is not None
            and tool.mutates
            and not self.dry_run
            and result.dispatched
        ):
            self.budget.spend_mutation()

        self.actions.append({
            "tool": action.tool,
            "args": args,
            "rationale": action.rationale,
            "ok": result.ok,
            "error": result.error,
            "value": result.value,
            "duration_s": round(result.duration_s, 3),
        })

        if action.tool == "write_report":
            if result.ok:
                self._report_written = True
        else:
            # Keyed on the *decided* arguments, not the dispatched ones: a
            # dry run rewrites them (adds dry_run) and would otherwise look
            # like a different action and be chosen again.
            self._done.add(self._action_key(action.tool, action.args))

        self.transcript.record(
            "act",
            summary=result.summary(),
            tool=action.tool,
            args=args,
            ok=result.ok,
            error=result.error or None,
            duration_s=round(result.duration_s, 3),
        )
        self._emit("act", {
            "tool": action.tool,
            "ok": result.ok,
            "error": result.error,
            "duration_s": round(result.duration_s, 3),
        })
        return result

    def _reflect(
        self,
        before: dict[str, Any],
        after: dict[str, Any],
        result: ToolResult,
        action: Action,
        delta: int,
    ) -> Critique:
        critique = self._policy_critique(before, after, result, action, delta)

        if not critique.settled and self.budget.can_llm():
            model_critique = self._model_reflect(before, after, result)
            if model_critique is not None:
                critique = model_critique

        self.transcript.record(
            "reflect",
            summary=critique.describe(),
            confidence=critique.confidence,
            verdict=critique.verdict,
            missing=critique.missing,
            rationale=critique.rationale,
            blocking_before=before["blocking_count"],
            blocking_after=after["blocking_count"],
        )
        self._emit("reflect", critique.to_dict())
        return critique

    # ------------------------------------------------------------------
    # Policy (always available, costs nothing)
    # ------------------------------------------------------------------

    def _policy(self, state: dict[str, Any]) -> Action | None:
        """Deterministic action selection."""
        grouped = group_by_stem(blocking_findings(self.session))
        controller = self.session.repair_controller

        # Highest-defect scenes first: the largest reduction in blocking
        # findings per mutation. Skipped entirely when this session has no
        # repair path -- choosing an action that cannot run would consume
        # the mutation budget and report nothing useful.
        if controller is not None:
            for stem in sorted(grouped, key=lambda s: (-len(grouped[s]), s)):
                key = self._action_key("repair_scene", {"stem": stem})
                if key in self._done:
                    continue
                if not controller.budget_remaining(stem):
                    continue

                return Action(
                    tool="repair_scene",
                    args={"stem": stem},
                    rationale=(
                        f"scene {stem} has {len(grouped[stem])} blocking "
                        "finding(s); repairing it is the largest available "
                        "reduction"
                    ),
                )

        if grouped and controller is None:
            # Findings exist but nothing can act on them; record them.
            key = self._action_key("write_report", {})
            if key not in self._done:
                return Action(
                    tool="write_report",
                    args={"summary": self._unrepairable_summary(grouped)},
                    rationale=(
                        "blocking findings exist but no repair controller is "
                        "available in this session; recording them"
                    ),
                )
            return None

        lint_key = self._action_key("lint_narration", {})
        if lint_key not in self._done:
            narration = state.get("narration") or {}
            issues = narration.get("issues") or []
            if issues:
                return Action(
                    tool="lint_narration",
                    args={},
                    rationale=(
                        f"script.md has {len(issues)} narration defect(s) "
                        "that nothing else in the build checks"
                    ),
                )

        final_key = self._action_key("check_final_video", {})
        if final_key not in self._done:
            return Action(
                tool="check_final_video",
                args={},
                rationale="confirm the reachability invariant before finishing",
            )

        report_key = self._action_key("write_report", {})
        if report_key not in self._done:
            return Action(
                tool="write_report",
                args={"summary": self._default_summary(state)},
                rationale="record the run and finish",
            )

        return None

    def _reflect_initial(self, state: dict[str, Any]) -> Critique:
        if not state["blocking_count"]:
            return Critique(
                verdict="accept",
                confidence=3,
                rationale="no blocking findings at the start of the run",
            )
        return Critique(
            verdict="repair",
            confidence=1,
            missing=["a repair attempt with measured effect"],
            rationale=(
                f"{state['blocking_count']} blocking finding(s) present"
            ),
        )

    def _policy_critique(
        self,
        before: dict[str, Any],
        after: dict[str, Any],
        result: ToolResult,
        action: Action,
        delta: int,
    ) -> Critique:
        if after["blocking_count"] == 0:
            # The agent's contract is "the blocking findings are resolved".
            # Assembly reachability is a caveat it reports, not a criterion
            # it accepts on: the agent is legitimately run before the
            # finish stage exists (post-build triage), and the harness
            # runner remains the authority on out/final.mp4.
            caveat = (
                ""
                if after["final_video"]["exists"]
                else "; note: out/final.mp4 is not present yet"
            )
            return Critique(
                verdict="accept",
                confidence=3,
                rationale=f"no blocking findings remain{caveat}",
            )

        if not result.ok:
            return Critique(
                verdict="investigate",
                confidence=1,
                missing=[f"a working {action.tool} path ({result.error[:120]})"],
                rationale=f"{action.tool} failed",
            )

        if action.tool == "write_report":
            # Recording the run is not an attempt to change the project, so
            # "it did not reduce the blocking count" would be a nonsense
            # reason. Report the state the run is ending in.
            remaining = int(after.get("blocking_count", 0))
            if remaining == 0:
                return Critique(
                    verdict="accept",
                    confidence=3,
                    rationale="no blocking findings remain",
                )
            return Critique(
                verdict="investigate",
                confidence=1,
                missing=[
                    f"a repair path for the {remaining} blocking finding(s) "
                    "still outstanding",
                ],
                rationale=(
                    f"run ended with {remaining} blocking finding(s) across "
                    f"{len(after.get('scenes_with_blocking') or [])} scene(s)"
                ),
            )

        if delta > 0:
            return Critique(
                verdict="repair",
                confidence=2,
                rationale=(
                    f"{action.tool} reduced blocking findings by {delta} "
                    f"({before['blocking_count']} -> "
                    f"{after['blocking_count']})"
                ),
            )

        return Critique(
            verdict="investigate",
            confidence=1,
            missing=[
                "why the last action did not change the blocking finding "
                "count",
            ],
            rationale=(
                f"{action.tool} left the blocking count unchanged at "
                f"{after['blocking_count']}"
            ),
        )

    # ------------------------------------------------------------------
    # Model-backed planning (opt-in; requires max_llm_calls > 0)
    # ------------------------------------------------------------------

    def _model_decide(
        self,
        state: dict[str, Any],
        fallback: Action,
    ) -> Action | None:
        from .. import llm

        prompt = self._decision_prompt(state)

        try:
            self.budget.spend_llm()
            raw = llm.complete(
                prompt,
                max_tokens=400,
                label="agent decide",
                json_object=True,
            )
        except (Exception, SystemExit):
            return None

        try:
            data = json.loads(raw[raw.index("{"): raw.rindex("}") + 1])
        except (ValueError, TypeError):
            return None

        if not isinstance(data, dict):
            return None

        tool = str(data.get("tool") or "").strip()
        args = data.get("args") if isinstance(data.get("args"), dict) else {}

        if tool not in self.registry.names():
            return None

        from .tools import validate_args

        entry = self.registry.get(tool)
        if entry is None or validate_args(entry, args):
            return None

        if entry.mutates and not (self.dry_run or self.budget.can_mutate()):
            return None

        return Action(
            tool=tool,
            args=args,
            rationale=str(data.get("rationale") or "model-selected action")[:300],
        )

    def _model_reflect(
        self,
        before: dict[str, Any],
        after: dict[str, Any],
        result: ToolResult,
    ) -> Critique | None:
        from .. import llm

        observation = (
            f"BEFORE\n{observation_summary(before)}\n\n"
            f"ACTION RESULT\n{result.summary(limit=600)}\n\n"
            f"AFTER\n{observation_summary(after)}\n"
        )

        try:
            self.budget.spend_llm()
            raw = llm.complete(
                build_critique_prompt(
                    observation,
                    question="Is this scene blockable-on-screen defect resolved?",
                ),
                max_tokens=400,
                label="agent reflect",
                json_object=True,
            )
        except (Exception, SystemExit):
            return None

        return parse_critique(raw)

    def _decision_prompt(self, state: dict[str, Any]) -> str:
        findings = self._findings_for_prompt()
        specs = self.registry.specs()

        return (
            "You are choosing the next action for an automated video-build "
            "repair agent. Reply with a single JSON object:\n"
            '{"tool": "<name>", "args": {...}, "rationale": "<one line>"}\n\n'
            "TOOLS\n"
            f"{json.dumps(specs, indent=2)}\n\n"
            "CURRENT STATE\n"
            f"{observation_summary(state)}\n\n"
            "BLOCKING FINDINGS\n"
            f"{json.dumps(findings, indent=2)}\n\n"
            "Rules: choose exactly one tool; use only the arguments its "
            "schema declares; prefer the action that removes the most "
            "blocking findings. Do not choose write_report unless there is "
            "nothing left to repair."
        )

    def _findings_for_prompt(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for finding in blocking_findings(self.session)[:MAX_PROMPT_FINDINGS]:
            rows.append({
                "stem": str(finding.get("stem") or finding.get("scene_id") or ""),
                "finding_type": finding.get("finding_type", ""),
                "message": str(
                    finding.get("detail")
                    or finding.get("message")
                    or finding.get("reason")
                    or ""
                )[:300],
            })
        return rows

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _action_key(self, tool: str, args: dict[str, Any]) -> str:
        return f"{tool}:{json.dumps(args, sort_keys=True)}"

    def _unrepairable_summary(self, grouped: dict[str, list[dict[str, Any]]]) -> str:
        lines = [
            f"{sum(len(v) for v in grouped.values())} blocking finding(s) "
            "across "
            f"{len(grouped)} scene(s), and no repair controller was available "
            "in this session:",
        ]
        for stem in sorted(grouped):
            lines.append(f"- scene {stem}: {len(grouped[stem])} finding(s)")
        return "\n".join(lines)

    def _default_summary(self, state: dict[str, Any]) -> str:
        lines = [observation_summary(state)]

        narration = state.get("narration") or {}
        issues = narration.get("issues") or []
        if issues:
            lines.append("")
            lines.append("Narration defects (deterministic lint):")
            for issue in issues[:20]:
                lines.append(
                    f"- [{issue['rule']}] scene {issue['stem']}: "
                    f"{issue['message']}"
                )
            if len(issues) > 20:
                lines.append(f"- (+{len(issues) - 20} more)")

        return "\n".join(lines)

    def _emit(self, kind: str, payload: dict[str, Any]) -> None:
        if self.on_event is None:
            return
        try:
            self.on_event(kind, payload)
        except (Exception, SystemExit):
            pass


__all__ = ["AgentLoop", "AgentRun", "Action", "MAX_NO_PROGRESS"]
