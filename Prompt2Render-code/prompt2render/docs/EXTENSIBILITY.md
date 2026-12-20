# Semantic Object Registry — Extensibility Layer

This document describes the extensibility layer added under
`prompt2render/objects/`: a domain-organized library of validated,
complexity-budgeted visual objects (`GalaxyField`, `Wave`, `BlochSphere`, ...)
that the Manim code generator can call by name instead of hand-authoring
dozens of low-level Manim primitives, plus a plugin-availability registry for
the optional scientific libraries a few of those objects lean on. Companion
docs: `HARNESS_ARCHITECTURE.md` (the pipeline this plugs into),
`ARCHITECTURE_AUDIT.md`.

---

## 1. Architecture

```
Prompt
  -> Planner LLM
  -> Scene IR / Semantic Scene Specification   (objects/scene_ir.py -- optional, standalone)
  -> Object Registry                            (objects/registry.py)
  -> Plugin/Backend Resolver                     (objects/resolver.py)
  -> Validated Visual Objects                    (objects/base.py: ObjectAdapter)
  -> Manim Scene                                 (generated `build_object(...)` calls)
  -> Harness / Preflight                         (verifier_execution + verifier_object_registry)
  -> Render                                      (renderer_manim / visuals.manim_scene)
  -> Automated Validation                        (existing verifiers, unchanged)
```

The layer is additive on top of the existing harness (see
`HARNESS_ARCHITECTURE.md` §1): no default-enabled plugin's behavior changed.
Two Manim code-generation prompt builders exist in this codebase --
`scenes.build_manim_prompt` (the default, per-section path selected by
`scenes.select_renderer`) and `harness/plugins/renderer_manim/generator.py`'s
`GeneratorManimPlugin` (the alternate, `--manim`-flag-only full backend).
Both advertise the same registry catalog via one shared function,
`objects.registry.manim_prompt_block()`, so the instructions an LLM sees are
identical regardless of which backend produced the request.

Generated scenes call the registry through exactly one whitelisted entry
point:

```python
from prompt2render.objects import build_object

class Scene07(Scene):
    def construct(self):
        self.galaxies = build_object("GalaxyField", count=150, distribution="cosmic_web")
        self.play(FadeIn(self.galaxies))
```

`scenes.py`'s static import whitelist (`_MANIM_SAFE_IMPORTS` /
`_is_p2r_objects_module`) permits `prompt2render.objects` and its
submodules specifically -- nothing else under `prompt2render.*` -- so this
one import is the only surface a generated scene can reach into the rest of
the codebase through.

### Why this design, not a `construction_ir.py` extension

`harness/construction_ir.py` is a separate, existing, schema-validated
JSON-to-Manim-Python compiler with a deliberately closed primitive
vocabulary (`Text`, `Circle`, `Line`, ...) and an explicit "no escape hatch
to raw Python" design commitment. Extending its per-primitive
required/optional-prop schema for every semantic object would either weaken
that closed-vocabulary guarantee or duplicate the parameter validation each
object's own `ObjectAdapter.validate()` already does. Instead, the registry
integrates one level up, at the two prompt builders, where a plain Python
function call is already the generation contract.

---

## 2. Scene IR

`objects/scene_ir.py` defines a renderer-independent, JSON-serializable
description of a scene's content:

```python
from prompt2render.objects.scene_ir import Scene, SceneObjectSpec, compile_scene

scene = Scene(
    duration=16.0,
    narration="...",
    objects=[
        SceneObjectSpec(id="galaxies", kind="GalaxyField", params={"count": 150}),
        SceneObjectSpec(id="lens", kind="GravitationalLens", params={"arcs": 6}, position=(-2.8, 2.0, 0.0)),
    ],
    animations=["zoom_out", "activate_lensing"],
    camera={"style": "cinematic"},
    complexity_budget="MEDIUM",
)

scene.validate()          # -> [] if every object kind is registered, duration is
                           #    positive/finite, budget name is valid, ids are unique
compile_scene(scene)      # -> ["self.galaxies = build_object('GalaxyField', count=150, _budget='MEDIUM')", ...]
```

This is a **standalone, optional** IR: nothing in the existing harness is
required to produce or consume it. It exists so a planner (or a human, or a
test, or an example) can describe a scene declaratively and deterministically
compile it to the `build_object(...)` lines a generated Manim scene uses --
see `examples/objects/*.py` for worked uses, including the Roman Space
Telescope example (requirement 10).

`SceneObjectSpec.position`, if set, is a plain `(x, y, z)` scene-unit offset
compiled to a trailing `.move_to(position)` -- a placement concern kept
separate from object `params` since every registered object supports it
identically.

---

## 3. Object Registry

`objects/registry.py` holds one `ObjectRegistry` instance, populated lazily
(on first `get_registry()` call) by importing every module under
`objects/domains/`. Each domain module registers its adapters via a class
decorator:

```python
from prompt2render.objects.base import ObjectAdapter
from prompt2render.objects.registry import ParamSpec, register

@register(
    "GalaxyField",
    domain="astronomy",
    description="...",
    params=(ParamSpec("count", "int", 120, "..."), ...),
    budget_param="count",   # this param is clamped against the active ComplexityBudget
)
class GalaxyField(ObjectAdapter):
    def create(self):
        ...
```

### 3.1 The `ObjectAdapter` contract (`objects/base.py`)

```python
class ObjectAdapter(ABC):
    def __init__(self, **params): ...
    def validate(self) -> list[str]: ...            # human-readable errors, never raises
    def estimate_complexity(self) -> int: ...         # informational element-count estimate
    def get_dependencies(self) -> list[str]: ...      # optional libs this adapter prefers
    def get_supported_renderers(self) -> list[str]: ...  # ["manim"] today
    def create(self) -> Mobject: ...                  # the real Manim object (abstract)
    def get_bounding_box(self) -> tuple[float, float, float, float]: ...
    def animate(self, kind: str = "reveal") -> Animation: ...
    def cleanup(self) -> None: ...                    # default no-op
```

Every domain currently covers real, working adapters -- there is no stub or
placeholder object in the registry (verify with
`python prompt2render.py objects list`): `core` (Callout, Panel, Timer,
IconBadge), `mathematics` (FunctionPlot, VectorField, Tree,
NumberLineWidget), `physics` (Wave, ElectricField, MagneticField,
ParticleField), `astronomy` (Galaxy, GalaxyField, StarField, Planet, Orbit,
BlackHole, GravitationalLens, CosmicWeb, Telescope, RomanTelescope,
LightRay, ExoplanetTransit, CosmicExpansion, DarkMatterMap),
`computer_science` (NeuralNetwork, GraphNet, CodeFlow), `quantum`
(BlochSphere, QuantumCircuit), `biology` (Cell, DNAHelix), `engineering`
(GearTrain, CircuitDiagram), and an empty `custom` domain reserved for
project-specific additions (§7).

**Adapters must stay cheap and side-effect free.** `create()` runs not only
inside the real `manim` render subprocess but also inside
`scenes._smoke_test_manim_source`'s in-process `construct()` execution on
every generation attempt -- no filesystem/network/subprocess access, and no
slow computation.

---

## 4. Complexity budgets (`objects/budget.py`)

```python
class ComplexityBudget(str, Enum):
    LOW = "LOW"; MEDIUM = "MEDIUM"; HIGH = "HIGH"; CINEMATIC = "CINEMATIC"

BUDGET_CAPS = {LOW: 80, MEDIUM: 300, HIGH: 800, CINEMATIC: 2000}   # element-count ceilings
```

Any object whose `ObjectSpec.budget_param` is set (e.g. `GalaxyField`'s
`count`) has that parameter clamped to the active budget's cap **before** the
adapter is constructed -- `GalaxyField(count=50000)` under the default
MEDIUM budget actually builds 300 galaxy glyphs, never 50,000. `build_object`
defaults to MEDIUM; override per call with `_budget="LOW"` (or `HIGH` /
`CINEMATIC`), or set `Scene.complexity_budget` when compiling from the Scene
IR. The clamp is a fixed safety contract, not something a prompt can talk its
way past.

---

## 5. Object resolution (`objects/resolver.py` / `objects/runtime.py`)

`resolve_object(name, parameters, *, budget="MEDIUM")` is the resolution
order:

1. Look up the name in the registry. Unknown -> an `object_resolution_failure`
   diagnostic + a small visible placeholder Mobject (never an exception).
2. Merge parameters with the object's declared defaults; clamp the budget
   param if any (§4), emitting a `complexity_warning` if it was downgraded.
3. Construct the adapter and call `validate()`. Any error -> another
   `object_resolution_failure` diagnostic + placeholder.
4. Check `adapter.get_dependencies()` against the plugin registry (§6). A
   missing optional dependency -> a `missing_dependency_fallback` diagnostic
   (INFO severity); the adapter's own `create()` is still called and is
   expected to degrade gracefully on its own.
5. Call `create()`. Any exception -> `object_resolution_failure` + placeholder.

`build_object(name, **params)` (`objects/runtime.py`) is the thin wrapper
generated code actually calls: it runs the above and logs every diagnostic
via the standard `logging` module (there is no `SceneContext` inside a render
subprocess), returning the resolved Mobject either way. **It never raises for
a registered or unregistered name** -- a bad parameter or a hallucinated
object name degrades to a visible-but-harmless placeholder, not a crashed
render.

---

## 6. Plugin Registry (`objects/plugins.py`)

Tracks optional third-party libraries a handful of adapters can lean on:
`scipy`, `sympy`, `networkx`, `astropy`, `manim_physics` (plus `numpy`/
`matplotlib`, already hard Prompt2Render dependencies, listed for a complete
picture). Detection uses `importlib.util.find_spec` -- the heavy package is
never actually imported just to check availability -- and never raises, even
if the finder itself errors.

```
$ python prompt2render.py plugins list
[missing  ] astropy -- enhances Orbit, Planet, CosmicExpansion  pip install "prompt2render[astronomy]"
[missing  ] manim_physics -- enhances Wave, ElectricField, MagneticField  pip install "prompt2render[physics]"
[installed] networkx (3.5) -- enhances NeuralNetwork, GraphNet, Tree
[installed] scipy (1.15.3) -- enhances Wave, ElectricField, MagneticField
[installed] sympy (1.14.0) -- enhances FunctionPlot
```

Install groups (`pyproject.toml`, purely additive -- the run-from-source
`python prompt2render.py ...` workflow does not depend on this file):

```
pip install -e ".[physics]"     # manim-physics
pip install -e ".[astronomy]"   # astropy
pip install -e ".[science]"     # scipy, sympy, networkx
pip install -e ".[all]"         # everything above
```

**Every optional library is optional in practice, not just in name**: every
adapter that declares a dependency via `get_dependencies()` has a native
numpy/Manim fallback that is what actually renders when the library is
absent (which it is, for `astropy`/`manim_physics`, in most installs today).
`doctor` (`python prompt2render.py doctor`) reports the same information
under an `object registry` / `plugin: <name>` set of rows, always `WARN` (not
`FAIL`) for a missing optional plugin.

---

## 7. Adding a new semantic object: worked example (`GravitationalLens`)

This is the object as it actually exists in
`objects/domains/astronomy.py` -- reproduced here as the template for adding
your own.

1. **Pick a domain module** (or add to `objects/domains/custom.py` for a
   project-specific object that should not live in a shared domain file).

2. **Write the adapter**, subclassing `ObjectAdapter`:

   ```python
   from ..base import ObjectAdapter, ScientificAccuracy
   from ..registry import ParamSpec, register

   @register(
       "GravitationalLens",
       domain="astronomy",
       description="A central mass with several arced, distorted "
                    "background-light streaks (an Einstein-ring illustration).",
       scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
       params=(
           ParamSpec("arcs", "int", 6, "Number of lensed-image arc streaks."),
           ParamSpec("radius", "float", 2.0, "Lensing radius in scene units."),
           ParamSpec("color", "str", "#58a6ff", "Arc color (hex)."),
       ),
       budget_param="arcs",
   )
   class GravitationalLens(ObjectAdapter):
       def estimate_complexity(self) -> int:
           return int(self.params.get("arcs", 6)) + 1

       def create(self):
           from manim import BLACK, Arc, Circle, VGroup

           arcs = max(1, int(self.params.get("arcs", 6)))
           radius = float(self.params.get("radius", 2.0))
           color = self.params.get("color", "#58a6ff")

           group = VGroup(Circle(radius=radius * 0.12, color=BLACK,
                                  fill_color=BLACK, fill_opacity=1.0))
           for i in range(arcs):
               start_angle = 2 * math.pi * i / arcs
               group.add(Arc(radius=radius, start_angle=start_angle,
                              angle=math.pi / 6, color=color))
           return group
   ```

   Rules of thumb, all enforced by convention rather than by the framework:
   - Import `manim` **inside** `create()`/`animate()`, never at module scope
     -- keeps `prompt2render.objects` importable without Manim installed
     (`objects list`/`inspect`/`doctor` must work either way).
   - `validate()` returns error strings, never raises.
   - If the object has a "how many of these" parameter, declare it as
     `budget_param` so the resolver clamps it automatically (§4) -- don't
     hand-roll your own cap.
   - Default `scientific_accuracy` to `ILLUSTRATIVE`. Only use
     `PHYSICALLY_BASED` when a real (even if simplified) physical relation
     drives the visual (see `ExoplanetTransit`'s transit-depth formula,
     `(Rp/Rs)^2`, for an example), and `SIMULATION` only for a validated
     numerical model -- neither exists yet in this registry beyond that one
     case.

3. **Test it** (`prompt2render/tests/objects/test_smoke_manim_objects.py`
   already parametrizes over every registered object automatically -- a new
   registration is covered with zero extra test code). Add a targeted test
   only for domain-specific validation logic, e.g. a rejected out-of-range
   parameter.

4. **Verify**:
   ```
   python prompt2render.py objects inspect GravitationalLens
   python -m pytest prompt2render/tests/objects -q
   ```

No other file needs to change -- the prompt catalog
(`objects/registry.py::prompt_catalog`), the `objects list`/`inspect` CLI,
`doctor`'s object-registry check, and the harness's
`verifier_object_registry` plugin all read the live registry.

---

## 8. Adding a plugin adapter

To make an adapter lean on a new optional library:

1. Add an entry to `objects/plugins.py::_TRACKED` (name, supported domains,
   the object names it enhances, reliability, install hint).
2. In the adapter, return the library's import name from `get_dependencies()`.
3. Inside `create()`, branch on `get_plugin_registry().is_available("libname")`
   -- see `physics.py::Wave`'s `envelope` parameter (uses
   `scipy.signal.windows.gaussian` when available, an identical closed-form
   Gaussian computed by hand otherwise) for the pattern. **The non-plugin
   branch must produce a fully valid result**, not a degraded stub -- it is
   what actually renders in most installs today.
4. Add the package to `pyproject.toml`'s matching `[project.optional-dependencies]`
   group and to `requirements.txt`'s commented optional-plugins block.

---

## 9. Renderer compatibility

Every adapter's `get_supported_renderers()` currently returns `["manim"]` --
the registry targets the Manim rendering path only
(`scenes._generate_manim` / `harness/plugins/renderer_manim/`), not the
matplotlib/SceneKit path (`stills.py`/`scenekit.py`), which has its own,
separate `k.*` primitive library and is unaffected by this layer.

---

## 10. Fallback behavior summary

| Situation                                   | Result                                                        |
|----------------------------------------------|-----------------------------------------------------------------|
| Unknown object name                          | `object_resolution_failure` + placeholder Mobject, never a crash |
| Invalid parameters                           | `object_resolution_failure` + placeholder Mobject                |
| Requested count over the active budget cap   | Clamped to the cap + `complexity_warning`; object still renders  |
| Declared optional dependency not installed   | `missing_dependency_fallback` (INFO) + the adapter's native path |
| `create()` raises for any other reason       | `object_resolution_failure` + placeholder Mobject                |

Nothing here is silent: every one of these paths produces a logged
diagnostic (at render time, via `logging`) and, when the harness's
`verifier_object_registry` plugin can statically see the call (a literal
object name and literal keyword values), a pre-render `Finding` in
`check_results["verifier_object_registry"]` -- advisory only
(`gate_override: false` in `harness/config.yaml`), so a false positive here
can never halt an existing pipeline run. See
`harness/plugins/verifier_object_registry/__init__.py`.

---

## 11. Testing requirements for new objects

- Every registered object is automatically exercised by
  `test_smoke_manim_objects.py`'s parametrized real-`construct()` execution
  test -- no action needed for a plain new object.
- If an object accepts a parameter that should be rejected (wrong type,
  out-of-range value, unknown enum-like string), add a focused test calling
  `resolve_object(name, bad_params)` and asserting
  `resolved.resolved_via == "placeholder"` (see `test_resolver.py`).
- If an object declares `get_dependencies()`, add a test for the
  dependency-absent path specifically (most CI/dev environments will not
  have `astropy`/`manim_physics` installed -- see
  `test_missing_optional_dependency_still_produces_a_valid_mobject` for the
  pattern, and monkeypatch `importlib.util.find_spec` for a library that
  might be installed locally, per `test_plugins.py`).
- Run the full suite before committing: `python -m pytest prompt2render/tests -q`.

---

## 12. Worked example: a stage-progression organ (`Liver`)

`objects/domains/biology.py` also registers `Liver` -- a procedural liver
silhouette across six named disease-progression stages (`healthy`, `fatty`,
`inflamed`, `fibrotic`, `cirrhotic`, `decompensated`) -- plus five supporting
cell/tissue primitives (`Hepatocyte`, `LipidDroplet`, `StellateCell`,
`CollagenStrand`, `BloodVessel`). It is a worked example of a pattern this
registry didn't have yet: one object whose param set selects among several
named, ordered "stages" of the same underlying shape, meant to be
`Transform`-ed between rather than just constructed once.

**How it's registered.** Same `@register(..., domain="biology")` mechanism as
every other object (§3), nothing special. `stage` is a validated string-enum
param (the `kind not in _PRESETS` pattern from `FunctionPlot`/`VectorField`/
`GalaxyField`, applied here as `stage not in _LIVER_STAGES`); a module-level
`_LIVER_STAGES` dict is the single source of truth both `validate()` and
`create()` read, so adding a stage never requires touching validation logic
separately.

**How the planner discovers it.** Two independent paths, both automatic:
`objects.registry.manim_prompt_block()`'s catalog lists `Liver` by name and
description like any other object (an LLM generating a scene reads it
directly); separately, `harness/plugins/planner_visual_requirements`'s
advisory keyword matcher decamelizes `"Liver"` to `"liver"` automatically,
and three `type: "manim_object"` pointer entries were added to
`visual_registry/registry.json` (`liver_manim_001`, `hepatocyte_manim_001`,
`stellate_cell_manim_001`) so multi-word and pluralized clinical phrasing the
plain decamelization would miss -- "fatty liver", "hepatic stellate cells",
"chronic liver injury" -- is still recognized, via each entry's `subjects`
list.

**How generated scenes access it -- the Transform pattern.** `Liver` is a
single-shot `ObjectAdapter`, not a stateful controller (generated scenes
can only `build_object(...)`, per §1's import whitelist) -- so progression
is expressed by calling `build_object("Liver", stage=X, seed=42)` once per
stage, using the **same seed every time**, and `ReplacementTransform`-ing
between the results:

```python
from prompt2render.objects import build_object

healthy = build_object("Liver", stage="healthy", seed=42)
self.play(FadeIn(healthy))

fatty = build_object("Liver", stage="fatty", seed=42)
self.play(ReplacementTransform(healthy, fatty))
```

The same `seed` matters: `Liver`'s silhouette generator
(`_liver_silhouette_points`) draws the same fixed-count, fixed-order point
set for every stage given one seed -- only how far each point is allowed to
jitter changes (via `damage_level`). That is what makes `ReplacementTransform`
morph the outline smoothly across stages instead of crossfading two
unrelated shapes. See `examples/objects/liver_disease_progression_example.py`
for the complete ~37s demo (hand-authored source, not Scene IR -- `scene_ir.py`
has no "animate A into B" primitive, see its docstring), including a
restrained glow-ring/camera-zoom beat for blood-flow-disruption emphasis and
a final healthy-vs-decompensated side-by-side comparison.

**How to add another organ later.** `domain="biology"` + `objects/domains/*.py`
+ `@register` already *is* the general biology-domain framework -- no wrapper
class is needed. A future organ (heart, kidney, brain, ...) should reuse the
same two building blocks `Liver` introduced: a seeded point-generator
function analogous to `_liver_silhouette_points` (same fixed topology across
every state/seed), feeding the one shared closed-curve builder,
`_smooth_closed_curve` (wraps `VMobject.set_points_smoothly`, not organ-specific).
Register it in a new domain-file section (or a new file under
`objects/domains/`, still `domain="biology"` -- the registry doesn't care
which file registers into a domain) following the same shape as `Liver`.

**How to add another liver disease state.** Add one entry to `_LIVER_STAGES`
(color, `damage_level`, `droplet_multiplier`, `fibrosis_density`,
`inflammation_intensity`, `nodules_active`, `vessel_density`) -- no other code
changes; `validate()` and `create()` both read the dict directly.

**How to customize visual complexity.** `droplet_count` (the registered
`budget_param`, clamped per §4) controls the base lipid-droplet count that
`stage` then scales; `damage_level`/`fibrosis_density`/`inflammation_intensity`
(each 0..1, default `-1` = derive from the stage preset) and `vessel_density`
(0..6, default `-1` = derive from stage) let a caller override any single
layer's intensity independently of the named stage.
