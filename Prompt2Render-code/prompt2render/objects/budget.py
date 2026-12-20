"""Complexity budgets: the render-safety net for semantic objects.

A ``GalaxyField(count=50000)`` must never actually create fifty thousand
Manim Mobjects -- that is how a render silently takes an hour or blows up
memory. Every registered object that has a "how many of these" parameter
declares it as ``ObjectSpec.budget_param``; the resolver clamps that
parameter to the active budget's cap *before* the adapter is constructed.
"""
from __future__ import annotations

from enum import Enum


class ComplexityBudget(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CINEMATIC = "CINEMATIC"


#: Element-count ceilings per budget. Conservative on purpose: chosen so a
#: `manim -ql`/`-qh` subprocess render of a single scene stays reliable on
#: modest hardware. Tune via code review, not at runtime -- these are a
#: safety contract, not a knob a prompt should be able to talk its way past.
BUDGET_CAPS: dict[ComplexityBudget, int] = {
    ComplexityBudget.LOW: 80,
    ComplexityBudget.MEDIUM: 300,
    ComplexityBudget.HIGH: 800,
    ComplexityBudget.CINEMATIC: 2000,
}

DEFAULT_BUDGET = ComplexityBudget.MEDIUM


def budget_cap(budget: str | ComplexityBudget) -> int:
    """Element-count ceiling for ``budget``. Raises ValueError on a bad name."""
    key = budget if isinstance(budget, ComplexityBudget) else ComplexityBudget(str(budget).upper())
    return BUDGET_CAPS[key]


def downgrade_count(requested: int, budget: str | ComplexityBudget = DEFAULT_BUDGET) -> tuple[int, bool]:
    """Clamp ``requested`` to ``budget``'s cap.

    Returns ``(final_count, was_downgraded)``. Never raises for a bad
    ``requested`` value -- non-numeric or negative input is treated as 0.
    """
    try:
        requested = int(requested)
    except (TypeError, ValueError):
        requested = 0
    if requested < 0:
        requested = 0
    cap = budget_cap(budget)
    if requested > cap:
        return cap, True
    return requested, False
