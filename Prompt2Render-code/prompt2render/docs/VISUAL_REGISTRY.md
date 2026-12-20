# Visual Asset & Animation Registry

This document describes `prompt2render/visual_registry/`: a subsystem that
lets a scene reuse a verified visual capability -- an SVG, an image, a
reusable Manim object, or a procedural (NumPy/SciPy/Astropy-backed)
generator -- instead of relying on the LLM to hand-author every visual from
scratch. Companion docs: `EXTENSIBILITY.md` (the pre-existing Semantic
Object Registry this subsystem wraps rather than duplicates),
`HARNESS_ARCHITECTURE.md` (the pipeline this plugs into).

---

## 1. Why this exists

Prompt2Render's generator prompts already ask an LLM to write Manim code
from scratch for every visual in every scene. That works, but it means a
"gravitational lensing" visual is reinvented -- with a real chance of
hallucinated Manim API calls -- every single time a script mentions it,
even though a correct, tested implementation may already exist (either in
`prompt2render/objects/`'s Semantic Object Registry, or as a file-backed
asset).

The registry's job is narrow and deliberate: given a short description of
what a scene needs ("gravitational lensing", "telescope", "galaxy field"),
decide whether a verified implementation already exists and, if so, tell
the generator prompt *exactly* which call to make -- never a file path or
import statement the LLM would have to invent. If nothing matches, the
scene falls through to the existing freehand-generation path unchanged.

This is **not** an asset downloader or a vector-search asset browser. It is
a small, deterministic resolver over a curated catalog.

---

## 2. Architecture

```text
                     PROMPT2RENDER (unchanged skeleton)
                                │
                       scene_plan / storyboard
                                │
                planner_visual_requirements          (new, off by default)
             (deterministic tag extraction over
              entry.anim + narration_text)
                                │
                    visual_registry.resolver
        1. prompt2render.objects/  (resolve_object)   <- existing, reused as-is
        2. visual_registry asset catalog               <- new (SVG/image real,
           (SVG/image/Lottie/Rive/3D)                     Lottie/Rive/3D stubs)
        3. procedural capability                        <- new (astropy/scipy-backed
           (adapters/procedural.py)                        capabilities not in objects/)
        4. nothing resolved -> "none"                   <- falls through, unchanged
                                │
              VERIFIED VISUAL ASSETS prompt block
        (same injection point as objects/'s catalog
         and retriever_manim_rag's pattern hints)
                                │
                       generator_manim
                (unchanged generation, richer prompt)
                                │
                  verifier_visual_registry
        (advisory static scan for load_visual_asset(...)
         calls -- mirrors verifier_object_registry)
                                │
             verifier_execution / repair / render
                        (all unchanged)
```

Every new piece is off by default. The master flag is
`planner_visual_requirements.enabled` in `harness/config.yaml` -- disabled,
`context.visual_requirements` stays empty, the generator prompt is
byte-identical to before this subsystem existed, and nothing else in this
pipeline changes.

### Why `prompt2render/objects/` is reused, not duplicated

`prompt2render/objects/` already implements most of what a "reusable Manim
object" or "procedural generator" capability needs: a domain-organized
registry (`objects/registry.py`), a never-crash resolver with
complexity-budget clamping (`objects/resolver.py`), and an
optional-dependency availability tracker
(`objects/plugins.py`, already tracking scipy/sympy/networkx/astropy/
manim_physics). `visual_registry.resolver.resolve()` treats it as tier 1
and ranks it alongside this package's own file-backed assets and
procedural capabilities -- see §5. This subsystem only adds what did not
already exist: file-backed assets (SVG/image/Lottie/Rive/3D) and a
unified, ranked resolution across all of it.

---

## 3. Asset schema

Every entry in `visual_registry/registry.json` is a `models.VisualAssetSpec`:

```json
{
  "id": "telescope_svg_001",
  "type": "svg",
  "path": "assets/telescope.svg",
  "semantic_tags": ["telescope", "astronomy", "observatory", "optics"],
  "subjects": ["telescope"],
  "actions": ["observe", "point", "zoom"],
  "style": "flat",
  "duration": null,
  "loop": false,
  "supports": {
    "transparent_background": true,
    "scaling": true,
    "rotation": true,
    "color_override": true,
    "animation": false,
    "position": true
  },
  "domains": ["astronomy"],
  "adapter": "svg",
  "quality": {"visual_quality": 0.7, "reliability": 0.95},
  "license": {
    "type": "original",
    "source": "prompt2render",
    "creator": "prompt2render",
    "attribution_required": false
  }
}
```

A relative `path` is resolved against `registry.json`'s own directory at
load time (`registry.py:load()`), never against the process's current
working directory -- a generated Manim scene renders in a subprocess whose
cwd is the project directory, not the repo root, so this anchoring is what
keeps `load_visual_asset(...)` finding the file regardless of where the
render actually runs from.

`type` is one of `svg`, `image`, `video`, `lottie`, `rive`, `three_d`,
`manim_object`, `procedural`. For the last two, `capability` names an entry
in `prompt2render.objects`'s registry or this package's
`adapters/procedural.py` registry instead of a file `path` -- this is how a
single capability (e.g. `gravitational_lensing`) can have multiple
registered implementations, exactly as the architecture calls for (see the
astronomy domain in `registry.json`: `gravitational_lens_manim_001`, an
illustrative `objects/` adapter, alongside
`gravitational_lensing_deflection_procedural_001`, a physically-derived
Astropy-backed procedural generator).

Validation (`validation.py:validate_entry`) is defensive by design: a
malformed entry is logged and skipped at load time, never crashes the
registry or the harness.

---

## 4. Capability abstraction

The registry does not think only in files. A **capability** (e.g.
`"gravitational_lensing"`, `"telescope"`, `"redshift_distance"`) can be
satisfied by:

* a `prompt2render.objects/` semantic object (tier 1),
* a `registry.json` file-backed asset (tier 2),
* a registered procedural function (tier 3, `adapters/procedural.py`).

`resolver.resolve()` gathers *every* matching candidate across all three
tiers and ranks them together in one pass (see §5) -- it does **not** use
a rigid tier-priority waterfall. A capability that objects/ already
implements illustratively can still lose to a better-matching,
physically-derived procedural implementation, or to a file asset whose
`style`/`duration` metadata fits the request better. This matches the
spec's own guidance: "choose based on ranking rather than rigid priority."

---

## 5. Retrieval and ranking

`ranking.py:rank()` scores every candidate deterministically -- no
embeddings, no LLM call -- as a weighted sum of: semantic word-overlap
match, capability/animation/style/duration match against the caller's
`requirements`, the asset's own `quality.reliability`/`quality.visual_quality`,
and backend availability (an unavailable adapter, e.g. Lottie today, scores
0 on that factor and is filtered out entirely before a result is ever
returned).

Word matching (`_text.py:tokenize`) splits on CamelCase boundaries as well
as whitespace/punctuation, so a free-text query like `"gravitational
lensing"` matches both a `registry.json` tag `"gravitational_lensing"` and
an `objects/` registry name `"GravitationalLens"`.

A hard floor (`resolver._MIN_SEMANTIC_MATCH`) rejects a candidate whose
semantic overlap is too weak, even if it would otherwise win on the other,
mostly request-independent factors -- without this, a single incidental
shared word could let an unrelated asset "win" a completely unrelated
query, which the architecture must never do.

---

## 6. Adapters

Each `type` is backed by a `VisualAdapter` (`adapters/base.py`) that
reports its own capabilities explicitly (`AdapterCapabilities`) rather than
pretending to support every operation:

| Adapter | Status | Notes |
|---|---|---|
| `svg.py` | **Real** | `manim.SVGMobject`, ships with manim, zero new deps. Guards against malformed SVG, missing files, and excessive path complexity. |
| `image.py` | **Real** | `manim.ImageMobject`, zero new deps. No color-override (raster). |
| `lottie.py` | **Documented stub** | No reliable direct Lottie-in-Manim path exists. See the module's docstring for the JSON -> frame-sequence -> Mobject bridge design, deliberately not implemented this pass -- adding it only to claim support would be exactly the fragile-dependency problem the spec warns against. Reports `available=False` unless `P2R_VISUAL_REGISTRY_ENABLE_LOTTIE=1` and the (not-installed) `lottie` package are both present. |
| `rive.py` | **Documented stub** | Rive has no mature first-party Python runtime (its supported runtimes are C++/Web/Flutter/iOS/Android) -- confirmed by investigation, not invented. Always `available=False`. |
| `three_d.py` | **Documented stub** | No 3D-asset dependency installed; out of scope this pass. |
| `procedural.py` | **Real** | `@register_capability(name, tags=..., dependencies=...)` registers a plain callable. Availability is gated by `objects/plugins.py`'s existing optional-dependency tracker. |

`resolver.py` never selects an adapter whose `capabilities().available` is
`False` -- a Lottie/Rive/3D `registry.json` entry can still be *listed*
(`assets list`) for future population without ever being resolved to a
broken adapter today.

---

## 7. Astropy-backed capabilities

`visual_registry/capabilities/astronomy.py` registers three procedural
capabilities that compute a real number with `astropy` *first*, then build
the Mobject around it -- the "DATA -> visual generator -> Manim" pipeline,
not Astropy as decoration:

* `redshift_distance(z)` -- `astropy.cosmology.Planck18.luminosity_distance`.
* `angular_separation(ra1, dec1, ra2, dec2)` -- `astropy.coordinates.SkyCoord.separation`.
* `gravitational_lensing_deflection(lens_mass_msun, z_lens, z_source)` --
  a real Einstein-radius formula (`θ_E² = (4GM/c²)(D_LS/D_L D_S)`) using
  `Planck18`'s angular-diameter distances, distinct from
  `objects/domains/astronomy.py`'s `GravitationalLens`, which is explicitly
  `ScientificAccuracy.ILLUSTRATIVE` (a fixed arc count/radius, no physics
  behind it).

Each capability re-checks astropy's availability itself
(`_require_astropy()`) as defense-in-depth, on top of the
resolver-level gate via `objects/plugins.py`.

---

## 8. Caching

`cache.py` is a content-hash (`sha256`) cache directory, deliberately
separate from `registry.json` (source metadata) -- per the "keep
downloaded/generated assets separate from source metadata" principle.
SVG/image adapters read a local file directly and do not need it today; it
exists as the interface a future Lottie frame-sequence bridge or an actual
asset-download step plugs into without inventing a new caching scheme at
that point. Overridable via `P2R_VISUAL_CACHE_DIR`; the default location
(`visual_registry/.cache/`) is gitignored.

---

## 9. Licensing and provenance

Every `VisualAssetSpec.license` (`models.py:LicenseInfo`) tracks `type`,
`source`, `creator`, `attribution_required`, `download_timestamp`, and
`asset_hash`. `validation.py:check_license(spec, usage)` is a policy gate:
illustrative/internal usage is always allowed regardless of license, but
`commercial`/`publication`/`redistribution` usage requires a permissive
license type and, if attribution is required, a recorded creator. This
project never scrapes third-party assets automatically -- every entry in
`registry.json` is hand-curated.

---

## 10. Harness integration

* `planner_visual_requirements` (new plugin, off by default): deterministic
  tag extraction over each scene's `anim`/`narration_text` against a small,
  bounded vocabulary (every `registry.json` `subjects` phrase + every
  `objects/` registry name, decamelized) -- never an open-ended NLP guess.
  Calls `resolve()` for each match, stores confident resolutions on
  `context.visual_requirements`.
* `renderer_manim/generator.py`'s `_pattern_hints` (extended, not
  replaced) injects a "VERIFIED VISUAL ASSETS" block into the generation
  prompt listing the exact `load_visual_asset("id")` /
  `build_object("Name")` call for each resolved requirement -- satisfying
  "the LLM receives verified asset/capability information, not
  hallucinated ones."
* `scenes.py`'s preflight import allowlist (`_is_p2r_visual_registry_module`,
  mirroring the existing `_is_p2r_objects_module` carve-out) permits
  `from prompt2render.visual_registry import load_visual_asset` in
  generated code -- nothing else under `prompt2render.*` beyond `objects`
  and `visual_registry`.
* `verifier_visual_registry` (new plugin, advisory/non-blocking): a
  structural mirror of `verifier_object_registry` -- statically scans
  generated code for literal `load_visual_asset("id", ...)` calls,
  validates the id against the registry/`objects/`/procedural capabilities,
  and populates `context.visual_asset_table`.

A bad external asset never silently breaks the render: `resolver.resolve()`
never raises, an adapter's `load()` failure is caught by the caller and
degrades rather than propagates, and `verifier_visual_registry` catches a
bad reference *before* rendering, exactly like `verifier_object_registry`
does for the Semantic Object Registry.

---

## 11. Fallback strategy

```text
1. Verified reusable capability (prompt2render.objects/)
2. Verified external asset (this package's registry.json)
3. Verified procedural generator (adapters/procedural.py)
4. Native Manim object (existing hand-authored generation)
5. LLM-generated Manim implementation (the existing default path)
```

Tiers 1-3 are chosen by ranking, not rigid order (§4-5); tiers 4-5 are
simply "nothing resolved" -- `resolver.resolve()` returns a
`confidence=0.0` result and the existing freehand generation path runs
completely unchanged, which is also exactly what happens with the whole
subsystem disabled.

---

## 12. How to add a new visual capability

No core planner or harness code needs to change for either path below.

**A new file-backed asset** (SVG/image today): add an entry to
`visual_registry/registry.json` with a real `path`, and drop the file
under `visual_registry/assets/`. Validate it with
`python prompt2render.py assets validate`.

**A new procedural capability**: register a function in
`visual_registry/capabilities/<domain>.py` (create the module if the
domain is new):

```python
from ..adapters.procedural import register_capability

@register_capability(
    "my_new_capability",
    tags=("some", "keywords"),
    domain="physics",
    dependencies=("scipy",),  # optional; checked via objects/plugins.py
)
def my_new_capability(**params):
    from manim import VGroup
    ...
    return VGroup(...)
```

Then import that module from `adapters/procedural.py:_ensure_domains_loaded()`
(one line) so its `@register_capability` decorator actually runs. Optionally
add a `type="procedural"` `registry.json` entry pointing its `capability`
field at the new name, for richer metadata (tags/style/duration/quality) in
`assets list`/`assets search`.

Try it: `python prompt2render.py assets resolve "your capability phrase"`.
