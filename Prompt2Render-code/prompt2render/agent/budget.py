"""Hard budgets for an agent run.

An agent that can call a model and rewrite artifacts needs a bound that is
enforced by the runtime, not by the prompt. Every number here is a *stop*
condition: when a dimension is spent, the loop must terminate and report
what it did rather than continue on hope.

``max_llm_calls=0`` is a first-class configuration, not a degenerate one --
it means "reason deterministically, spend nothing". That is the default the
CLI uses unless a caller opts in, because the zero-marginal-cost promise is
only real if it holds for the agent too.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field


@dataclass
class Budget:
    """Enforced ceilings for one agent run."""

    #: Model turns (perceive/decide/reflect) -- not tool calls.
    max_steps: int = 12
    #: LLM round trips the agent itself may make. 0 disables model use
    #: entirely and is the zero-cost default.
    max_llm_calls: int = 0
    #: Wall clock, seconds. Backstop for a tool that hangs.
    max_seconds: float = 600.0
    #: Artifact-mutating actions (repairs, re-renders). Separate from
    #: max_steps because one step may attempt a mutation, and a mutation is
    #: the only thing that can make the output worse.
    max_mutations: int = 3

    steps: int = 0
    llm_calls: int = 0
    mutations: int = 0
    started: float = field(default_factory=time.monotonic)
    stop_reason: str | None = None

    # ------------------------------------------------------------------
    # Spending
    # ------------------------------------------------------------------

    def spend_step(self) -> None:
        self.steps += 1

    def spend_llm(self) -> None:
        self.llm_calls += 1

    def spend_mutation(self) -> None:
        self.mutations += 1

    # ------------------------------------------------------------------
    # Asking
    # ------------------------------------------------------------------

    @property
    def elapsed(self) -> float:
        return time.monotonic() - self.started

    def can_step(self) -> bool:
        return self.exhausted() is None

    def can_llm(self) -> bool:
        return self.max_llm_calls > 0 and self.llm_calls < self.max_llm_calls

    def can_mutate(self) -> bool:
        return self.mutations < self.max_mutations

    def exhausted(self) -> str | None:
        """Why the run must stop now, or ``None`` while it may continue.

        Checked cheapest-and-most-certain first so the reported reason is
        the one an operator would act on.
        """
        if self.stop_reason:
            return self.stop_reason
        if self.elapsed > self.max_seconds:
            return (
                f"wall-clock budget exhausted "
                f"({self.elapsed:.0f}s > {self.max_seconds:.0f}s)"
            )
        if self.steps >= self.max_steps:
            return f"step budget exhausted ({self.steps}/{self.max_steps})"
        return None

    def stop(self, reason: str) -> None:
        self.stop_reason = reason

    def to_dict(self) -> dict:
        return {
            "max_steps": self.max_steps,
            "max_llm_calls": self.max_llm_calls,
            "max_seconds": self.max_seconds,
            "max_mutations": self.max_mutations,
            "steps": self.steps,
            "llm_calls": self.llm_calls,
            "mutations": self.mutations,
            "elapsed_s": round(self.elapsed, 3),
            "stop_reason": self.stop_reason,
        }

    def describe(self) -> str:
        return (
            f"steps {self.steps}/{self.max_steps}, "
            f"llm {self.llm_calls}/{self.max_llm_calls}, "
            f"mutations {self.mutations}/{self.max_mutations}, "
            f"{self.elapsed:.1f}s/{self.max_seconds:.0f}s"
        )


__all__ = ["Budget"]
