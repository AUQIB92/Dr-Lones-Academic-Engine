# The agent layer

`prompt2render agent <slug>` is a **goal-directed, budgeted, tool-using loop** over a project's
verified defects. It is not a replacement for `prompt2render harness` — it is the component the
harness was missing.

## Why it exists

The harness is a fixed stage list with a repair step welded to each stage. It can **detect** defects
(verifiers), it can **repair one scene safely** (`RepairController`, with snapshot, regression
comparison and rollback), and it can **measure quality** (`scene_quality`). What it had no component
for is *deciding what to do next*, from the project's real state, and *when to stop*.

`agent/` is exactly that component and nothing more. It re-implements no pipeline decision: the
blocking rule is `scene_quality.classify`, repair is `RepairController.repair_scene`, and the
final-video check is the runner's own reachability invariant.

## Usage

```
prompt2render agent <slug> [--goal "…"] [--max-steps N] [--max-mutations N]
                          [--max-llm-calls N] [--minutes M]
                          [--dry-run] [--no-repair] [--json] [--config PATH]
```

| Flag | Default | Meaning |
|---|---|---|
| `--max-steps` | 8 | hard ceiling on loop iterations |
| `--max-mutations` | 3 | hard ceiling on **artifact-mutating** actions (repairs) |
| `--max-llm-calls` | **0** | model round trips the agent itself may make. 0 = fully deterministic, nothing spent |
| `--minutes` | 10 | wall-clock ceiling |
| `--dry-run` | off | generate and judge candidate repairs, never promote them |
| `--no-repair` | off | don't even build a repair controller: observe, lint, report |
| `--json` | off | print the entire run record |

Exit code is `0` only when the critic reaches `accept` **at confidence 3**.

## The loop

```
observe  ->  decide  ->  act  ->  observe  ->  reflect  ->  (stop | repeat)
```

* **observe** — build a structured state from real artifacts: blocking/warning counts, which scenes,
  which finding types, whether `out/final.mp4` exists, and the narration lint. Counts and identities,
  never prose.
* **decide** — a deterministic policy always has an answer: repair the scene with the most blocking
  findings (largest reduction per mutation), then lint the narration, then check the final video,
  then record the run. A model is consulted **only** when `--max-llm-calls` grants budget *and* its
  answer validates against the tool schemas; otherwise the policy's answer stands.
* **act** — one tool call, validated then dispatched.
* **observe** — re-read the same state.
* **reflect** — a `Critique`: verdict, **confidence 1–3**, and the evidence it is *missing*. Confidence
  3 means the evidence settles it; below 3 requires at least one `missing` entry. A malformed model
  reply degrades to a low-confidence `investigate` that says so.

Termination is by evidence or by budget, never by hope: full confidence, a spent budget, or **two
consecutive actions that did not reduce the blocking count**.

## Tools

The registry is the agent's entire surface — if a tool is not registered, the agent cannot do it.

| Tool | Mutates | Model | Purpose |
|---|---|---|---|
| `status` | no | no | current state summary |
| `list_findings` | no | no | findings, filterable by scene or severity |
| `lint_narration` | no | no | deterministic script lint (see below) |
| `read_scene_source` | no | no | first N lines of a scene module, as evidence |
| `check_final_video` | no | no | the runner's reachability invariant |
| `repair_scene` | **yes** | **yes** | one regression-safe repair cycle |
| `write_report` | no | no | persist `build/agent/agent_run.{json,md}`; terminal action |

Arguments are validated against a small JSON-schema subset before dispatch: an unknown argument is
**rejected**, not ignored, so a misspelled `stem` cannot silently act on the wrong scene. A handler
that raises — including `SystemExit`, which this codebase uses for expected fatal conditions —
becomes a failed `ToolResult`, so a tool can never end the run.

## Outputs

```
build/agent/transcript.jsonl   append-only: run.started / observe / decide / act / reflect / run.finished
build/agent/agent_run.json     the full run record
build/agent/agent_run.md       human-readable report
```

The transcript is flushed per line, so an interrupted run still leaves a complete account of what it
did — which is exactly when it matters.

## The narration linter

The script is the one artifact every other stage depends on and nothing checked. Its style rules
existed only as prose in a prompt. `agent/narration.py` is a deterministic, Unicode-aware
(en/hi/hi-en/ur) linter for it:

* `VERY_LONG_SENTENCE` — **blocking** above 35 words
* `LONG_SENTENCE` — warning above 25 words
* `FILLER_OPENER` — "in this video", "as we can see", …
* `UNSPEAKABLE_ASIDE` — a parenthetical over 8 words
* `REPEATED_OPENER` — three consecutive sentences opening with the same word
* `MISSING_TERMINAL_PUNCTUATION`

On a real project it immediately reports defects nothing else was catching.

## Zero cost

`Budget.max_llm_calls` defaults to `0` and the policy is complete without a model, so the default
`agent` run makes **no model calls at all**. Combined with `P2R_LLM_CACHE=1` (identical requests in
the pipeline become free) and `P2R_LLM_OFFLINE=1` (any non-loopback endpoint is refused), the whole
pipeline can be operated at zero marginal cost. See
[`docs/PRODUCTION_GRADE_REVIEW.md`](../../docs/PRODUCTION_GRADE_REVIEW.md) §6.

## Using it as a library

```python
from prompt2render import agent

session = agent.AgentSession(
    project_dir=project,
    context=scene_context,          # optional; falls back to build/reports/scenes/*.json
    script=script,
    repair_controller=controller,   # optional
)

run = agent.AgentLoop(
    session,
    goal="ship a clean cut",
    budget=agent.Budget(max_steps=8, max_llm_calls=0, max_mutations=3),
    transcript_path=project / "build" / "agent" / "transcript.jsonl",
).run()

print(run.summary())
```

## Tests

```
python -m pytest prompt2render/tests/agent/ -q
```

40 tests covering budget enforcement, schema rejection, exception containment, critique parsing
(including malformed replies), the Unicode narration rules, and the loop's accept / repair /
no-progress / dry-run / zero-LLM paths.
