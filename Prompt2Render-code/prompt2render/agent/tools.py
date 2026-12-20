"""Typed tool registry for the agent loop.

The registry is the agent's whole surface area. Two properties matter more
than the plumbing:

1. **A bad call is rejected, not guessed at.** Arguments are validated
   against a small JSON-schema subset before the handler runs (required
   keys, types, unknown keys). An agent that misspells ``stem`` gets an
   error it can read, not a silently-defaulted action on the wrong scene.
   This is the analogue of the harness's "a verifier that cannot run must
   report VERIFICATION_UNAVAILABLE" rule: a tool that cannot run must say
   so.

2. **Handlers cannot crash the loop.** ``call()`` converts any exception --
   including ``SystemExit``, which this codebase uses for expected fatal
   conditions -- into a failed :class:`ToolResult`. The loop decides what
   to do about a failure; the tool does not get to end the run.

Tools declare ``mutates`` so the loop can enforce its mutation budget, and
``costs_llm`` so it can enforce the model budget. Neither is inferred: a
tool that spends money says so.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable

#: JSON-schema types this registry validates. Deliberately a subset.
_TYPES: dict[str, tuple[type, ...]] = {
    "string": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
    "array": (list, tuple),
    "object": (dict,),
}


@dataclass(frozen=True)
class Tool:
    """One callable capability exposed to the agent."""

    name: str
    description: str
    handler: Callable[[dict[str, Any]], Any]
    #: JSON-schema-shaped parameter description:
    #: ``{"type": "object", "properties": {...}, "required": [...]}``.
    parameters: dict[str, Any] = field(
        default_factory=lambda: {"type": "object", "properties": {}}
    )
    #: Whether calling this can change an artifact on disk.
    mutates: bool = False
    #: Whether calling this spends a model request.
    costs_llm: bool = False

    def spec(self) -> dict[str, Any]:
        """The tool's description, in the shape a planner consumes."""
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
            "mutates": self.mutates,
            "costs_llm": self.costs_llm,
        }


@dataclass
class ToolResult:
    """The outcome of one tool call."""

    tool: str
    ok: bool
    value: Any = None
    error: str = ""
    duration_s: float = 0.0
    #: True when argument validation passed and the handler actually ran.
    #: A rejected call was never dispatched, so it must not be charged
    #: against a mutation budget.
    dispatched: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool": self.tool,
            "ok": self.ok,
            "error": self.error,
            "duration_s": round(self.duration_s, 3),
            "dispatched": self.dispatched,
            "value": self.value,
        }

    def summary(self, limit: int = 160) -> str:
        if not self.ok:
            return f"{self.tool}: FAILED — {self.error[:limit]}"
        text = self.value if isinstance(self.value, str) else repr(self.value)
        return f"{self.tool}: {text[:limit]}"


def validate_args(tool: Tool, args: dict[str, Any]) -> list[str]:
    """Return a list of human-readable argument problems (empty = valid)."""
    schema = tool.parameters or {}
    properties = schema.get("properties") or {}
    required = schema.get("required") or []

    problems: list[str] = []

    if not isinstance(args, dict):
        return [f"arguments must be an object, got {type(args).__name__}"]

    for key in required:
        if key not in args:
            problems.append(f"missing required argument {key!r}")

    for key, value in args.items():
        spec = properties.get(key)

        if spec is None:
            known = ", ".join(sorted(properties)) or "(none)"
            problems.append(
                f"unknown argument {key!r}; known arguments: {known}"
            )
            continue

        declared = spec.get("type")
        expected = _TYPES.get(str(declared))

        if expected is None:
            continue

        if isinstance(value, bool) and declared != "boolean":
            problems.append(
                f"{key!r} must be {declared}, got boolean"
            )
            continue

        if not isinstance(value, expected):
            problems.append(
                f"{key!r} must be {declared}, got {type(value).__name__}"
            )
            continue

        allowed = spec.get("enum")
        if allowed is not None and value not in allowed:
            problems.append(
                f"{key!r} must be one of {allowed}, got {value!r}"
            )

    return problems


class ToolRegistry:
    """An ordered, validated set of tools."""

    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    # ------------------------------------------------------------------

    def register(self, tool: Tool) -> Tool:
        if not tool.name or not tool.name.strip():
            raise ValueError("tool name cannot be empty")
        if tool.name in self._tools:
            raise ValueError(f"tool {tool.name!r} is already registered")
        self._tools[tool.name] = tool
        return tool

    def add(self, **kwargs: Any) -> Tool:
        """Convenience: build and register in one call."""
        return self.register(Tool(**kwargs))

    # ------------------------------------------------------------------

    @property
    def tools(self) -> dict[str, Tool]:
        return dict(self._tools)

    def names(self) -> list[str]:
        return sorted(self._tools)

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def specs(self) -> list[dict[str, Any]]:
        return [self._tools[name].spec() for name in self.names()]

    # ------------------------------------------------------------------

    def call(self, name: str, args: dict[str, Any] | None = None) -> ToolResult:
        """Validate and run one tool. Never raises."""
        started = time.monotonic()
        args = dict(args or {})

        tool = self._tools.get(name)
        if tool is None:
            return ToolResult(
                tool=name,
                ok=False,
                error=(
                    f"unknown tool {name!r}; available: "
                    f"{', '.join(self.names())}"
                ),
                duration_s=time.monotonic() - started,
            )

        problems = validate_args(tool, args)
        if problems:
            return ToolResult(
                tool=name,
                ok=False,
                error="invalid arguments: " + "; ".join(problems),
                duration_s=time.monotonic() - started,
            )

        try:
            value = tool.handler(args)
            return ToolResult(
                tool=name,
                ok=True,
                value=value,
                duration_s=time.monotonic() - started,
                dispatched=True,
            )
        except (Exception, SystemExit) as exc:  # noqa: BLE001
            # SystemExit included on purpose: several prompt2render modules
            # use it for expected fatal conditions, and a tool must be able
            # to report one without ending the agent run.
            return ToolResult(
                tool=name,
                ok=False,
                error=f"{type(exc).__name__}: {exc}",
                duration_s=time.monotonic() - started,
                dispatched=True,
            )


__all__ = [
    "Tool",
    "ToolRegistry",
    "ToolResult",
    "validate_args",
]
