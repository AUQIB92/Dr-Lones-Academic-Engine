"""Template scene spec: the only thing the LLM writes for a TEMPLATE section.

The spec is *semantic*: ids, labels, relations, facts and narration cues.
It never carries coordinates or Manim code, so it cannot express an overlap
or a hallucinated identifier. Placement belongs to the template (layout.py),
timing to the alignment (timing.py).

Validation is two-level and returns typed errors ``{path, rule, value}`` so a
rejected spec can be repaired field by field instead of regenerated.
"""
from __future__ import annotations

from typing import Literal, Union

from pydantic import BaseModel, Field, ValidationError, field_validator

LABEL_MAX = 28        # characters; longer labels overflow a region at the font floor
TITLE_MAX = 60
REGION_KINDS = ("stack", "heap", "data", "text", "other")
# High addresses at the top: the conventional address-space picture.
REGION_ORDER = {k: i for i, k in enumerate(REGION_KINDS)}


class Space(BaseModel):
    id: str
    label: str = Field(max_length=LABEL_MAX)


class Region(BaseModel):
    id: str
    kind: Literal["stack", "heap", "data", "text", "other"]
    label: str = Field(max_length=LABEL_MAX)
    # one space id, or several when the region is shared between them
    space: Union[str, list[str]]

    @property
    def spaces(self) -> list[str]:
        return [self.space] if isinstance(self.space, str) else list(self.space)


class Item(BaseModel):
    id: str
    region: str
    label: str = Field(max_length=LABEL_MAX)


class Relation(BaseModel):
    kind: Literal["points_to"]
    src: str
    dst: str


class Fact(BaseModel):
    """A claim the narration makes that the picture must show.

    in        item ``a`` sits in region ``b``
    points_to item ``a`` points at item ``b``
    shared    region ``a`` is one region used by every space in ``spaces``
    isolated  region ``a`` belongs to exactly one space
    """
    kind: Literal["in", "points_to", "shared", "isolated"]
    a: str
    b: str | None = None
    spaces: list[str] | None = None


class Beat(BaseModel):
    cue: Union[str, int]        # a phrase from the narration, or a sentence index
    show: list[str] = []
    highlight: list[str] = []
    hide: list[str] = []
    step: int | None = None     # code_trace: which trace step this beat shows
    min_s: float = Field(0.4, ge=0.1, le=5)
    pref_s: float = Field(1.0, ge=0.1, le=8)


class MemoryLayoutSpec(BaseModel):
    template: Literal["memory_layout"]
    title: str = Field("", max_length=TITLE_MAX)
    spaces: list[Space] = Field(min_length=1, max_length=3)
    regions: list[Region] = Field(min_length=1, max_length=15)
    items: list[Item] = Field(default=[], max_length=16)
    relations: list[Relation] = []
    facts: list[Fact] = []
    beats: list[Beat] = Field(min_length=1, max_length=20)

    @field_validator("beats")
    @classmethod
    def _pref_ge_min(cls, beats):
        for b in beats:
            if b.pref_s < b.min_s:
                b.pref_s = b.min_s
        return beats


class State(BaseModel):
    id: str
    label: str = Field(max_length=18)


class Transition(BaseModel):
    id: str
    src: str
    dst: str
    label: str = Field("", max_length=22)


class SMFact(BaseModel):
    """transition: an edge a->b exists; no_transition: it must not."""
    kind: Literal["transition", "no_transition"]
    a: str
    b: str


class StateMachineSpec(BaseModel):
    template: Literal["state_machine"]
    title: str = Field("", max_length=TITLE_MAX)
    states: list[State] = Field(min_length=2, max_length=8)
    transitions: list[Transition] = Field(default=[], max_length=16)
    facts: list[SMFact] = []
    beats: list[Beat] = Field(min_length=1, max_length=20)


class Var(BaseModel):
    id: str
    label: str = Field(max_length=14)


class Step(BaseModel):
    line: int                      # 0-based index into lines
    values: dict[str, str] = {}    # var id -> value AFTER this line runs (changed vars only)


class TraceFact(BaseModel):
    """value: after step ``step``, var ``a`` equals ``value``."""
    kind: Literal["value"]
    a: str
    step: int
    value: str


class CodeTraceSpec(BaseModel):
    template: Literal["code_trace"]
    title: str = Field("", max_length=TITLE_MAX)
    lines: list[str] = Field(min_length=1, max_length=14)
    vars: list[Var] = Field(default=[], max_length=6)
    steps: list[Step] = Field(min_length=1, max_length=30)
    facts: list[TraceFact] = []
    beats: list[Beat] = Field(min_length=1, max_length=30)

    @field_validator("lines")
    @classmethod
    def _line_len(cls, lines):
        for n, ln in enumerate(lines):
            if len(ln) > 48:
                raise ValueError(f"line {n} longer than 48 chars")
        return lines


TEMPLATES = {"memory_layout": MemoryLayoutSpec, "state_machine": StateMachineSpec,
             "code_trace": CodeTraceSpec}


class SpecError(ValueError):
    """Raised with the full list of typed errors."""

    def __init__(self, errors: list[dict]):
        self.errors = errors
        super().__init__("; ".join(f"{e['path']}: {e['rule']} ({e['value']})" for e in errors[:8]))


def _err(path, rule, value) -> dict:
    return {"path": str(path), "rule": rule, "value": str(value)[:80]}


def parse(data: dict) -> MemoryLayoutSpec:
    """Schema + semantic validation. Raises SpecError with typed errors."""
    name = data.get("template") if isinstance(data, dict) else None
    model = TEMPLATES.get(name)
    if model is None:
        raise SpecError([_err("template", "unknown_template", f"{name!r}; one of {sorted(TEMPLATES)}")])
    try:
        spec = model.model_validate(data)
    except ValidationError as exc:
        raise SpecError([_err(".".join(map(str, e["loc"])), e["type"], e.get("input", ""))
                         for e in exc.errors()]) from None
    errors = semantic_errors(spec)
    if errors:
        raise SpecError(errors)
    return spec


def semantic_errors(spec) -> list[dict]:
    if isinstance(spec, StateMachineSpec):
        return _sm_errors(spec)
    if isinstance(spec, CodeTraceSpec):
        return _trace_errors(spec)
    return _memory_errors(spec)


def _beat_refs(spec, known) -> list[dict]:
    errs = []
    for n, b in enumerate(spec.beats):
        for field in ("show", "highlight", "hide"):
            for x in getattr(b, field):
                if x not in known:
                    errs.append(_err(f"beats.{n}.{field}", "unknown_id", x))
    return errs


def _dups(ids) -> list[dict]:
    return [_err("ids", "duplicate_id", d) for d in sorted({x for x in ids if ids.count(x) > 1})]


def _sm_errors(spec: StateMachineSpec) -> list[dict]:
    states = [s.id for s in spec.states]
    trans = [t.id for t in spec.transitions]
    errs = _dups(states + trans)
    edges = set()
    for n, t in enumerate(spec.transitions):
        for end in ("src", "dst"):
            if getattr(t, end) not in states:
                errs.append(_err(f"transitions.{n}.{end}", "unknown_state", getattr(t, end)))
        edges.add((t.src, t.dst))
    for n, f in enumerate(spec.facts):
        if f.a not in states or f.b not in states:
            errs.append(_err(f"facts.{n}", "unknown_state", f"{f.a}->{f.b}"))
        elif f.kind == "transition" and (f.a, f.b) not in edges:
            errs.append(_err(f"facts.{n}", "fact_not_drawn", f"no transition {f.a}->{f.b}"))
        elif f.kind == "no_transition" and (f.a, f.b) in edges:
            errs.append(_err(f"facts.{n}", "fact_contradicts_layout", f"{f.a}->{f.b} is drawn"))
    errs += _beat_refs(spec, set(states + trans))
    shown = {x for b in spec.beats for x in b.show}
    by_id = {t.id: t for t in spec.transitions}
    for n, f in enumerate(spec.facts):
        if f.kind == "transition":
            t = next((t for t in spec.transitions if (t.src, t.dst) == (f.a, f.b)), None)
            if t and t.id not in shown:
                errs.append(_err(f"facts.{n}", "fact_never_shown", t.id))
    for tid in shown & set(by_id):
        t = by_id[tid]
        # an edge can only appear once both of its states have appeared
        first = {x: k for k, b in reversed(list(enumerate(spec.beats))) for x in b.show}
        if first.get(t.src, 99) > first[tid] or first.get(t.dst, 99) > first[tid]:
            errs.append(_err(f"transitions.{tid}", "edge_before_states", f"{t.src}->{t.dst}"))
    return errs


def _trace_errors(spec: CodeTraceSpec) -> list[dict]:
    vars_ = [v.id for v in spec.vars]
    errs = _dups(vars_)
    state: dict[str, str] = {}
    after = []
    for n, st in enumerate(spec.steps):
        if not 0 <= st.line < len(spec.lines):
            errs.append(_err(f"steps.{n}.line", "line_out_of_range", st.line))
        for v in st.values:
            if v not in vars_:
                errs.append(_err(f"steps.{n}.values", "unknown_var", v))
        state = {**state, **st.values}
        after.append(dict(state))
    for n, f in enumerate(spec.facts):
        if not 0 <= f.step < len(after):
            errs.append(_err(f"facts.{n}.step", "step_out_of_range", f.step))
        elif after[f.step].get(f.a) != f.value:
            errs.append(_err(f"facts.{n}", "fact_contradicts_trace",
                             f"{f.a} is {after[f.step].get(f.a)!r} after step {f.step}, not {f.value!r}"))
    errs += _beat_refs(spec, set(vars_))
    for n, b in enumerate(spec.beats):
        if b.step is not None and not 0 <= b.step < len(spec.steps):
            errs.append(_err(f"beats.{n}.step", "step_out_of_range", b.step))
    shown = {b.step for b in spec.beats if b.step is not None}
    for n, f in enumerate(spec.facts):
        if f.step not in shown:
            errs.append(_err(f"facts.{n}", "fact_never_shown", f"step {f.step}"))
    return errs


def _memory_errors(spec: MemoryLayoutSpec) -> list[dict]:
    errs: list[dict] = []
    spaces = {s.id for s in spec.spaces}
    regions = {r.id: r for r in spec.regions}
    items = {i.id: i for i in spec.items}
    ids = [s.id for s in spec.spaces] + list(regions) + list(items)
    for dup in {x for x in ids if ids.count(x) > 1}:
        errs.append(_err("ids", "duplicate_id", dup))
    order = [s.id for s in spec.spaces]

    for n, r in enumerate(spec.regions):
        for s in r.spaces:
            if s not in spaces:
                errs.append(_err(f"regions.{n}.space", "unknown_space", s))
        if len(r.spaces) > 1:
            idx = sorted(order.index(s) for s in r.spaces if s in order)
            if idx and idx != list(range(idx[0], idx[0] + len(idx))):
                errs.append(_err(f"regions.{n}.space", "shared_spaces_not_adjacent", r.space))
    # one region per (space, kind): the picture has one row per kind
    seen: dict[tuple, str] = {}
    for r in spec.regions:
        for s in r.spaces:
            k = (s, r.kind)
            if k in seen and r.kind != "other":
                errs.append(_err(f"regions.{r.id}", "two_regions_same_kind_in_space", f"{s}/{r.kind}: {seen[k]}"))
            seen[k] = r.id
    for n, i in enumerate(spec.items):
        if i.region not in regions:
            errs.append(_err(f"items.{n}.region", "unknown_region", i.region))
    for n, rel in enumerate(spec.relations):
        for end in ("src", "dst"):
            if getattr(rel, end) not in items:
                errs.append(_err(f"relations.{n}.{end}", "unknown_item", getattr(rel, end)))

    pointers = {(r.src, r.dst) for r in spec.relations}
    for n, f in enumerate(spec.facts):
        p = f"facts.{n}"
        if f.kind == "in":
            if f.a not in items or f.b not in regions:
                errs.append(_err(p, "unknown_ref", f"{f.a} in {f.b}"))
            elif items[f.a].region != f.b:
                errs.append(_err(p, "fact_contradicts_layout", f"{f.a} is drawn in {items[f.a].region}, not {f.b}"))
        elif f.kind == "points_to":
            if (f.a, f.b) not in pointers:
                errs.append(_err(p, "fact_not_drawn", f"no points_to relation {f.a}->{f.b}"))
        elif f.kind == "shared":
            r = regions.get(f.a)
            want = set(f.spaces or [])
            if r is None:
                errs.append(_err(p, "unknown_region", f.a))
            elif len(r.spaces) < 2 or (want and not want <= set(r.spaces)):
                errs.append(_err(p, "fact_contradicts_layout", f"{f.a} is not one region shared by {sorted(want) or 'several spaces'}"))
        elif f.kind == "isolated":
            r = regions.get(f.a)
            if r is None:
                errs.append(_err(p, "unknown_region", f.a))
            elif len(r.spaces) != 1:
                errs.append(_err(p, "fact_contradicts_layout", f"{f.a} is shared by {r.spaces}"))

    known = set(ids)
    shown: set[str] = set()
    for n, b in enumerate(spec.beats):
        for field in ("show", "highlight", "hide"):
            for x in getattr(b, field):
                if x not in known:
                    errs.append(_err(f"beats.{n}.{field}", "unknown_id", x))
        shown |= set(b.show)
    # every fact must be visible at some point, or the claim is narration-only
    for n, f in enumerate(spec.facts):
        for x in [f.a] + ([f.b] if f.b else []):
            if x in known and x not in shown and not _shown_via_parent(x, shown, regions, items):
                errs.append(_err(f"facts.{n}", "fact_never_shown", x))
    return errs


def _shown_via_parent(x, shown, regions, items) -> bool:
    """A region counts as shown when its space is; an item never does."""
    r = regions.get(x)
    return bool(r) and any(s in shown for s in r.spaces)


def schema_prompt() -> str:
    """Compact schema text for the planner prompt (few tokens, no edge-case lists)."""
    return _MEM_SCHEMA + "\n\n" + _SM_SCHEMA + "\n\n" + _TRACE_SCHEMA


_SM_SCHEMA = (
    'state_machine spec: {"template":"state_machine","title",\n'
    ' "states":[{"id","label"<=18}] (2-8, in narrative order), "transitions":[{"id","src","dst","label"<=22}],\n'
    ' "facts":[{"kind":"transition"|"no_transition","a":state,"b":state}],\n'
    ' "beats":[{"cue","show":[state/transition ids],"highlight":[ids]}]}  -- show a transition only after both its states.')
_TRACE_SCHEMA = (
    'code_trace spec: {"template":"code_trace","title","lines":[code lines <=48 chars, <=14],\n'
    ' "vars":[{"id","label"<=14}], "steps":[{"line":0-based,"values":{var:value after the line}}],\n'
    ' "facts":[{"kind":"value","a":var,"step":k,"value":str}],\n'
    ' "beats":[{"cue","step":k}]}  -- every value the narration states must be a fact.')
_MEM_SCHEMA = (
        "memory_layout spec (JSON, no coordinates, no code):\n"
        '{"template":"memory_layout","title":str,\n'
        ' "spaces":[{"id","label"}]  (1-3 address spaces / processes, left to right),\n'
        ' "regions":[{"id","kind":"stack|heap|data|text|other","label","space": id | [ids if ONE region is shared]}],\n'
        ' "items":[{"id","region","label"}]  (variables, blocks),\n'
        ' "relations":[{"kind":"points_to","src":item,"dst":item}],\n'
        ' "facts":[{"kind":"in","a":item,"b":region} | {"kind":"points_to","a","b"} |'
        ' {"kind":"shared","a":region,"spaces":[...]} | {"kind":"isolated","a":region}],\n'
        ' "beats":[{"cue":"exact words from the narration","show":[ids],"highlight":[ids],"hide":[ids],"min_s":0.4,"pref_s":1.0}]}\n'
        f"Rules: labels <= {LABEL_MAX} chars; one region per kind per space; every claim the narration makes "
        "about where something lives, what is shared or isolated, or what points where MUST be a fact; "
        "each beat cue must be words that occur in the narration, in order."
)
