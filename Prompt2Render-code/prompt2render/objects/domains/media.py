"""Media domain: real-world imagery fetched from free APIs.

``Icon`` (Iconify vector icons) and ``WorldPhoto`` (Wikimedia Commons,
Pexels, Pixabay photos) render files from the project's fetch cache
(``build/assets/free/`` + ``manifest.json``) via Manim's native
``SVGMobject``/``ImageMobject`` -- everything else in the scene stays
hand-authored Manim, which is the whole point: real images where they
matter, precise programmatic animation everywhere else.

``KenBurnsPhoto`` is the same cached photo with a declared slow
zoom/pan intent: inside Manim it renders as a fitted ``ImageMobject``
(the motion reads from the declaration), while the stills tail can
promote the whole section to a ``renderers/kenburns.py`` motion clip.
``StockVideo`` (fetched Commons/Pexels/Pixabay footage) is
timeline-passthrough only -- it plays full-frame under narration and is
never a Manim mobject.
``StockVideoMotion`` composes a short video IN a Manim scene with motion:
it renders the cached poster frame as an ``ImageMobject`` (offline-safe;
Manim 0.21 has no VideoMobject) carrying the clip intent
(motion/zoom/start/dur), which the scene animates with FadeIn + .animate.
``BlenderPhoto`` is a photorealistic studio still rendered by the local
Blender kit (``visual_registry/assets/blender/``) -- hand-built or
commissioned on demand -- referenced by registry asset id, no fetch
needed since the file ships with the repo.
``AIBroll`` is a reserved interface stub for generated B-roll (Phase 2
ships the contract, not a backend).

Fetch first (``prompt2render fetch-assets SLUG ...``), reference by the
manifest ``key``. A key with no cached file fails loudly (placeholder +
error diagnostic, which ``build_object`` escalates) instead of rendering
a silent ``!`` -- the repair loop then fixes the reference.

Manim is imported lazily inside ``create()`` (never at module scope) so
this module stays importable without Manim installed.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from ..base import ObjectAdapter, ScientificAccuracy
from ..registry import ParamSpec, register


def locate_manifest() -> Path | None:
    """Find the fetch manifest for the current render.

    ``P2R_PROJECT_DIR`` (set by the renderer when spawning Manim) wins;
    otherwise walk up from the cwd looking for
    ``build/assets/free/manifest.json``. ``None`` when nothing is found
    (e.g. static validation far from any project).
    """
    override = os.environ.get("P2R_PROJECT_DIR", "").strip()
    if override:
        candidate = Path(override) / "build" / "assets" / "free" / "manifest.json"
        if candidate.is_file():
            return candidate
    current = Path.cwd().resolve()
    for base in (current, *current.parents):
        candidate = base / "build" / "assets" / "free" / "manifest.json"
        if candidate.is_file():
            return candidate
    return None


def read_manifest() -> dict[str, Any]:
    """Parsed manifest assets map, or ``{}`` when undiscoverable/unparsable."""
    import json

    path = locate_manifest()
    if path is None:
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    assets = data.get("assets") if isinstance(data, dict) else None
    return assets if isinstance(assets, dict) else {}


def manifest_entry(key: str) -> dict[str, Any]:
    """The manifest entry for *key*, tolerating a missing size suffix.

    Fetching stores keys in their canonical form with the pixel height --
    ``icon:akar-icons:grid@256`` -- but generated scenes frequently ask for the
    bare ``icon:akar-icons:grid``. The lookup was exact, so those scenes raised
    P2R_UNKNOWN_OBJECT and the renderer substituted a placeholder: the frame
    shipped with a grey box where the icon belonged. Measured across the
    course's render logs, 15 lessons logged substitutions of this shape.

    Tried in order: the exact key, the ``@<height>`` form, then any entry whose
    key starts with ``<key>@``. Nothing else is guessed -- a genuinely absent
    asset still fails, which is what keeps a silent placeholder from hiding a
    real gap.
    """
    manifest = read_manifest()
    if not manifest or not key:
        return {}

    # Generated scenes name an icon three ways for the same fetched asset:
    # the canonical "icon:<prefix>:<name>@256", the bare "<prefix>:<name>@256",
    # and "<prefix>:<name>". Measured on lesson 29, whose scenes ask for
    # 'iconmind:luggage-tag-duotone-bold@256' while the manifest holds
    # 'icon:iconmind:luggage-tag-duotone-bold@256' -- so the icon became a
    # placeholder even though it had been fetched.
    candidates = [key]
    if not key.startswith("icon:"):
        candidates.append(f"icon:{key}")

    for candidate in candidates:
        entry = manifest.get(candidate)
        if isinstance(entry, dict):
            return entry

        for height in (256, 512, 128, 1024):
            entry = manifest.get(f"{candidate}@{height}")
            if isinstance(entry, dict):
                return entry

        prefix = f"{candidate}@"
        for candidate_key, candidate_entry in manifest.items():
            if candidate_key.startswith(prefix) and isinstance(candidate_entry, dict):
                return candidate_entry

    return {}


def _fit_to_size(mob, size: float):
    """Scale so the largest dimension equals ``size`` scene units."""
    try:
        extent = max(float(mob.width), float(mob.height))
    except Exception:
        return mob
    if extent > 0:
        mob.scale(float(size) / extent)
    return mob


@register(
    "Icon",
    domain="media",
    description="A real vector icon from the project's fetched cache (Iconify, open-source). Use for real-world objects (server, GPU, solar panel, plug, factory) instead of drawing crude shapes. Requires fetch-assets first; reference by manifest key.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("key", "str", "", "Manifest key, e.g. 'icon:mdi:server@256'."),
        ParamSpec("size", "float", 1.2, "Largest dimension in scene units."),
        ParamSpec("color", "str", "", "Optional hex recolor applied to the vector paths (recommended on dark backgrounds, e.g. '#e6edf3', since icons default to black)."),
    ),
)
class Icon(ObjectAdapter):
    def validate(self) -> list[str]:
        errors = []
        key = str(self.params.get("key", "") or "")
        if not key:
            errors.append("key must be a manifest key, e.g. 'icon:mdi:server@256'")
        try:
            if float(self.params.get("size", 1.2)) <= 0:
                errors.append("size must be positive")
        except Exception:
            errors.append("size must be numeric")
        manifest = read_manifest()
        if manifest and key and not manifest_entry(key):
            known = sorted(manifest)[:8]
            errors.append(
                f"key {key!r} is not in the fetched manifest; "
                f"known keys include: {known or '(none)'}")
        return errors

    def estimate_complexity(self) -> int:
        return 2

    def create(self):
        from manim import SVGMobject

        key = str(self.params.get("key", "") or "")
        entry = manifest_entry(key)
        path = entry.get("file", "")
        if not path or not Path(path).is_file():
            raise RuntimeError(
                f"P2R_UNKNOWN_OBJECT: Icon key={key!r} has no cached file. "
                f"Run `prompt2render fetch-assets` first, then reference "
                f"a fetched key.")
        mob = SVGMobject(path)
        color = str(self.params.get("color", "") or "").strip()
        if color:
            try:
                mob.set_fill(color, opacity=1.0)
            except Exception:
                pass
        return _fit_to_size(mob, float(self.params.get("size", 1.2)))


@register(
    "WorldPhoto",
    domain="media",
    description="A real photograph from the project's fetched cache (Wikimedia Commons, Pexels, Pixabay). Use for real places/things (data-center hall, power lines, solar farm) that hand-drawn shapes cannot convey. Requires fetch-assets first; reference by manifest key.",
    scientific_accuracy=ScientificAccuracy.PHYSICALLY_BASED.value,
    params=(
        ParamSpec("key", "str", "", "Manifest key, e.g. 'photo:File:...@1280', 'pexels-photo:123@1280', 'pixabay-photo:456@1280'."),
        ParamSpec("size", "float", 4.0, "Largest dimension in scene units."),
    ),
)
class WorldPhoto(ObjectAdapter):
    def validate(self) -> list[str]:
        errors = []
        key = str(self.params.get("key", "") or "")
        if not key:
            errors.append("key must be a manifest key from fetch-assets")
        try:
            if float(self.params.get("size", 4.0)) <= 0:
                errors.append("size must be positive")
        except Exception:
            errors.append("size must be numeric")
        manifest = read_manifest()
        if manifest and key and not manifest_entry(key):
            known = sorted(manifest)[:8]
            errors.append(
                f"key {key!r} is not in the fetched manifest; "
                f"known keys include: {known or '(none)'}")
        return errors

    def estimate_complexity(self) -> int:
        return 1

    def create(self):
        from manim import ImageMobject

        key = str(self.params.get("key", "") or "")
        entry = manifest_entry(key)
        path = entry.get("file", "")
        if not path or not Path(path).is_file():
            raise RuntimeError(
                f"P2R_UNKNOWN_OBJECT: WorldPhoto key={key!r} has no cached "
                f"file. Run `prompt2render fetch-assets` first, then "
                f"reference a fetched key.")
        return _fit_to_size(
            ImageMobject(path), float(self.params.get("size", 4.0)))


@register(
    "KenBurnsPhoto",
    domain="media",
    description="A real photograph with declared slow zoom/pan motion (Ken Burns). Same fetch cache as WorldPhoto; reference by manifest key. Inside Manim renders as a fitted photo; the stills tail may promote the section to a full-motion clip. Prefer over WorldPhoto whenever the narration dwells on one image for several seconds.",
    scientific_accuracy=ScientificAccuracy.PHYSICALLY_BASED.value,
    params=(
        ParamSpec("key", "str", "", "Manifest key, e.g. 'photo:File:...@1280'."),
        ParamSpec("size", "float", 6.0, "Largest dimension in scene units (photos want to fill the frame)."),
        ParamSpec("motion", "str", "auto",
                  "One of auto, zoom_in, zoom_out, pan_left, pan_right, pan_up, pan_down. 'auto' picks deterministically from the key."),
    ),
)
class KenBurnsPhoto(ObjectAdapter):
    _MOTIONS = ("auto", "zoom_in", "zoom_out", "pan_left", "pan_right",
                "pan_up", "pan_down")

    def validate(self) -> list[str]:
        errors = []
        key = str(self.params.get("key", "") or "")
        if not key:
            errors.append("key must be a manifest key from fetch-assets")
        try:
            if float(self.params.get("size", 6.0)) <= 0:
                errors.append("size must be positive")
        except Exception:
            errors.append("size must be numeric")
        if str(self.params.get("motion", "auto") or "auto") not in self._MOTIONS:
            errors.append(f"motion must be one of {list(self._MOTIONS)}")
        manifest = read_manifest()
        if manifest and key and not manifest_entry(key):
            known = sorted(manifest)[:8]
            errors.append(
                f"key {key!r} is not in the fetched manifest; "
                f"known keys include: {known or '(none)'}")
        return errors

    def estimate_complexity(self) -> int:
        return 1

    def create(self):
        from manim import ImageMobject

        key = str(self.params.get("key", "") or "")
        entry = manifest_entry(key)
        path = entry.get("file", "")
        if not path or not Path(path).is_file():
            raise RuntimeError(
                f"P2R_UNKNOWN_OBJECT: KenBurnsPhoto key={key!r} has no "
                f"cached file. Run `prompt2render fetch-assets` first, "
                f"then reference a fetched key.")
        # The motion itself is applied by the timeline (stills tail) or by
        # .animate choreography (Manim tail); the object is the photo.
        return _fit_to_size(
            ImageMobject(path), float(self.params.get("size", 6.0)))


@register(
    "StockVideo",
    domain="media",
    description="Real fetched stock footage (Wikimedia Commons, Pexels, Pixabay video). TIMELINE-PASSTHROUGH ONLY: never construct this inside a Manim scene -- write `stock: <key>` in the section ANIM brief and the timeline plays the footage full-frame under narration, or use StockVideoMotion to compose it in-scene. Requires fetch-assets --video first; reference by manifest key.",
    scientific_accuracy=ScientificAccuracy.PHYSICALLY_BASED.value,
    params=(
        ParamSpec("key", "str", "", "Manifest key, e.g. 'video:File:...'."),
    ),
)
class StockVideo(ObjectAdapter):
    def validate(self) -> list[str]:
        errors = []
        key = str(self.params.get("key", "") or "")
        if not key:
            errors.append("key must be a manifest key from fetch-assets --video")
        manifest = read_manifest()
        if manifest and key:
            if not manifest_entry(key):
                known = sorted(manifest)[:8]
                errors.append(
                    f"key {key!r} is not in the fetched manifest; "
                    f"known keys include: {known or '(none)'}")
            elif manifest[key].get("kind") != "video":
                errors.append(
                    f"key {key!r} is kind={manifest[key].get('kind')!r}, "
                    f"not video")
        return errors

    def estimate_complexity(self) -> int:
        return 1

    def create(self):
        raise RuntimeError(
            "P2R_VIDEO_PASSTHROUGH: StockVideo is not a Manim mobject. "
            "Write `stock: <key>` in the section ANIM brief and the "
            "timeline plays the footage full-frame under narration, or use "
            "build_object('StockVideoMotion', key=...) to compose it "
            "in-scene with motion.")


@register(
    "StockVideoMotion",
    domain="media",
    description="A short stock video composed INSIDE a Manim scene with motion (Pexels/Pixabay footage). Renders the cached poster frame as a Manim photo (offline-safe) carrying the clip intent; animate it with FadeIn + .animate (zoom/pan) like KenBurnsPhoto. For full-frame playback instead, write `stock: <key>` in the ANIM brief. Requires fetch-assets --video first; reference by manifest video key.",
    scientific_accuracy=ScientificAccuracy.PHYSICALLY_BASED.value,
    params=(
        ParamSpec("key", "str", "", "Manifest video key, e.g. 'pexels-video:123', 'pixabay-video:456', 'video:File:...'."),
        ParamSpec("size", "float", 6.0, "Largest dimension in scene units (footage wants to fill the frame)."),
        ParamSpec("motion", "str", "zoom_in",
                  "One of zoom_in, zoom_out, pan_left, pan_right, still. Applied via .animate choreography in the scene."),
        ParamSpec("zoom", "float", 1.12, "Motion amplitude: end-scale for zoom, pan span factor otherwise."),
        ParamSpec("start_s", "float", 0.0, "Clip start offset in seconds (intent for the timeline passthrough)."),
        ParamSpec("dur_s", "float", 0.0, "Clip duration in seconds (0 = play whole section; intent for the timeline)."),
    ),
)
class StockVideoMotion(ObjectAdapter):
    _MOTIONS = ("zoom_in", "zoom_out", "pan_left", "pan_right", "still")

    def validate(self) -> list[str]:
        errors = []
        key = str(self.params.get("key", "") or "")
        if not key:
            errors.append("key must be a manifest video key from fetch-assets --video")
        try:
            if float(self.params.get("size", 6.0)) <= 0:
                errors.append("size must be positive")
        except Exception:
            errors.append("size must be numeric")
        if str(self.params.get("motion", "zoom_in") or "zoom_in") not in self._MOTIONS:
            errors.append(f"motion must be one of {list(self._MOTIONS)}")
        try:
            zoom = float(self.params.get("zoom", 1.12))
            if not 1.0 <= zoom <= 2.0:
                errors.append("zoom must be between 1.0 and 2.0")
        except Exception:
            errors.append("zoom must be numeric")
        for field in ("start_s", "dur_s"):
            try:
                if float(self.params.get(field, 0.0)) < 0:
                    errors.append(f"{field} must be >= 0")
            except Exception:
                errors.append(f"{field} must be numeric")
        manifest = read_manifest()
        if manifest and key:
            if not manifest_entry(key):
                known = sorted(manifest)[:8]
                errors.append(
                    f"key {key!r} is not in the fetched manifest; "
                    f"known keys include: {known or '(none)'}")
            elif manifest[key].get("kind") != "video":
                errors.append(
                    f"key {key!r} is kind={manifest[key].get('kind')!r}, "
                    f"not video")
            # No poster check here: create() extracts one on demand with
            # the local ffmpeg (free, keyless), so Commons videos and
            # direct links validate fine with zero API keys.
        return errors

    def estimate_complexity(self) -> int:
        return 2

    def create(self):
        from manim import ImageMobject

        key = str(self.params.get("key", "") or "")
        entry = manifest_entry(key)
        poster = entry.get("poster_file", "") or ""
        if not poster or not Path(poster).is_file():
            # Keyless on-demand poster: works for any cached video
            # (Commons/direct) with a local ffmpeg; Pexels/Pixabay videos
            # already carry one from fetch time.
            try:
                from prompt2render.freefetch import ensure_poster

                manifest_path = locate_manifest()
                # manifest lives at <project>/build/assets/free/manifest.json
                project_dir = (manifest_path.parents[3] if manifest_path
                               else None)
                if project_dir is not None:
                    poster = ensure_poster(project_dir, key) or ""
                    entry = manifest_entry(key)
            except Exception:
                pass
        if not poster or not Path(poster).is_file():
            raise RuntimeError(
                f"P2R_UNKNOWN_OBJECT: StockVideoMotion key={key!r} has no "
                f"poster frame and ffmpeg extraction failed. Re-run "
                f"fetch-assets --video, or use StockVideo passthrough "
                f"(`stock: {key}`) instead.")
        mob = _fit_to_size(
            ImageMobject(poster), float(self.params.get("size", 6.0)))
        # Carry clip intent for downstream stages (harmless attributes on
        # the mobject; the scene's .animate choreography reads motion).
        try:
            mob.p2r_stock_key = key
            mob.p2r_motion = str(self.params.get("motion", "zoom_in"))
            mob.p2r_zoom = float(self.params.get("zoom", 1.12))
            mob.p2r_start_s = float(self.params.get("start_s", 0.0))
            mob.p2r_dur_s = float(self.params.get("dur_s", 0.0))
        except Exception:
            pass
        return mob


def blender_asset_path(key: str) -> Path | None:
    """Absolute PNG path for a Blender-kit asset id or filename.

    Resolves against the repo-global ``visual_registry/assets/blender/``
    (ships with the repo -- no per-project fetch needed), accepting
    either the registry ``id`` (``column_steel_straight``) or the file
    name (``column_steel_straight.png``). ``None`` when unresolvable.
    """
    cleaned = (key or "").strip()
    if not cleaned:
        return None
    try:
        from prompt2render.visual_registry.registry import AssetRegistry

        for spec in AssetRegistry().load().list():
            path = str(getattr(spec, "path", "") or "").replace("\\", "/")
            if "assets/blender/" not in path:
                continue
            png = path.split("assets/blender/")[-1]
            asset_id = str(getattr(spec, "id", "") or "")
            if cleaned in (asset_id, png):
                base = Path(__file__).resolve().parents[2]
                resolved = base / "visual_registry" / "assets" / "blender" / png
                if resolved.is_file():
                    return resolved
    except Exception:
        pass
    # Fallback: direct filename under the blender assets dir.
    try:
        base = Path(__file__).resolve().parents[2]
        name = cleaned if cleaned.endswith(".png") else cleaned + ".png"
        resolved = base / "visual_registry" / "assets" / "blender" / name
        if resolved.is_file():
            return resolved
    except Exception:
        pass
    return None


@register(
    "BlenderPhoto",
    domain="media",
    description="A photorealistic studio still from the local Blender kit (hand-built or commissioned on demand). Use for real physical objects (steel column, supports, platens) instead of drawing crude shapes. Reference by registry asset id, e.g. 'column_steel_straight'. No fetch needed.",
    scientific_accuracy=ScientificAccuracy.PHYSICALLY_BASED.value,
    params=(
        ParamSpec("key", "str", "", "Blender asset id, e.g. 'column_steel_straight'."),
        ParamSpec("size", "float", 4.0, "Largest dimension in scene units."),
    ),
)
class BlenderPhoto(ObjectAdapter):
    def validate(self) -> list[str]:
        errors = []
        key = str(self.params.get("key", "") or "")
        if not key:
            errors.append("key must be a Blender asset id, e.g. 'column_steel_straight'")
        try:
            if float(self.params.get("size", 4.0)) <= 0:
                errors.append("size must be positive")
        except Exception:
            errors.append("size must be numeric")
        if key and blender_asset_path(key) is None:
            errors.append(
                f"key {key!r} is not a known Blender asset; "
                "run the --blender stage or commission a builder first")
        return errors

    def estimate_complexity(self) -> int:
        return 2

    def create(self):
        from manim import ImageMobject

        key = str(self.params.get("key", "") or "")
        path = blender_asset_path(key)
        if path is None:
            raise RuntimeError(
                f"P2R_UNKNOWN_OBJECT: BlenderPhoto key={key!r} has no "
                f"rendered PNG. Run the --blender stage first.")
        return _fit_to_size(
            ImageMobject(str(path)), float(self.params.get("size", 4.0)))


def read_blender_manifest() -> dict[str, Any]:
    """Parsed rendered-object manifest (build/assets/blender/manifest.json).

    Lives here (not imported at module scope) so Manim render subprocesses
    resolve assets lazily and tests can monkeypatch a fixed manifest.
    """
    try:
        from ... import blender_assets as _ba
    except Exception:
        return {}
    try:
        return _ba.read_manifest()
    except Exception:
        return {}


@register(
    "BlenderObject",
    domain="media",
    description="A photorealistic object still rendered by the local Blender asset stage (gear, chip, refrigerator, molecule...) into the project cache (build/assets/blender/manifest.json). Use for real physical hardware the lesson is about; reference by manifest key, e.g. 'blender:drive_gear:1'. Requires the asset/blender stage first; Manim animates this image.",
    scientific_accuracy=ScientificAccuracy.PHYSICALLY_BASED.value,
    params=(
        ParamSpec("key", "str", "", "Rendered-object manifest key, e.g. 'blender:drive_gear:1'."),
        ParamSpec("size", "float", 4.0, "Largest dimension in scene units."),
    ),
)
class BlenderObject(ObjectAdapter):
    def validate(self) -> list[str]:
        errors = []
        key = str(self.params.get("key", "") or "")
        if not key:
            errors.append("key must be a rendered-object manifest key, "
                          "e.g. 'blender:drive_gear:1'")
        try:
            if float(self.params.get("size", 4.0)) <= 0:
                errors.append("size must be positive")
        except Exception:
            errors.append("size must be numeric")
        manifest = read_blender_manifest()
        if manifest and key and key not in manifest:
            known = sorted(manifest)[:8]
            errors.append(
                f"key {key!r} is not in the rendered-object manifest; "
                f"known keys include: {known or '(none)'}")
        return errors

    def estimate_complexity(self) -> int:
        return 2

    def create(self):
        from manim import ImageMobject

        key = str(self.params.get("key", "") or "")
        entry = read_blender_manifest().get(key, {})
        path = entry.get("file", "") if isinstance(entry, dict) else ""
        if not path or not Path(path).is_file():
            raise RuntimeError(
                f"P2R_UNKNOWN_OBJECT: BlenderObject key={key!r} has no "
                f"rendered PNG. Run the asset/blender stage first, then "
                f"reference a manifest key.")
        return _fit_to_size(
            ImageMobject(str(path)), float(self.params.get("size", 4.0)))


@register(
    "AIBroll",
    domain="media",
    description="RESERVED INTERFACE STUB for AI-generated B-roll (no backend in Phase 2). Do not reference in generated scenes yet; the validator rejects every key so misuse is caught before render.",
    scientific_accuracy=ScientificAccuracy.ILLUSTRATIVE.value,
    params=(
        ParamSpec("key", "str", "", "Reserved: future generated-clip key."),
        ParamSpec("prompt", "str", "", "Reserved: generation prompt."),
    ),
)
class AIBroll(ObjectAdapter):
    def validate(self) -> list[str]:
        return ["AIBroll has no generation backend yet (interface stub); "
                "use KenBurnsPhoto or StockVideo instead"]

    def estimate_complexity(self) -> int:
        return 0

    def create(self):
        raise RuntimeError(
            "P2R_NOT_IMPLEMENTED: AIBroll has no generation backend yet.")
