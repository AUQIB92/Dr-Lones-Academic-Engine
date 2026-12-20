"""Typed metadata shapes for the Visual Asset & Animation Registry.

Mirrors ``prompt2render/objects/base.py``'s dataclass-and-``Enum`` style and
``objects/resolver.py``'s ``Diagnostic``/never-raise discipline, but for
file-backed external assets (SVG/image/Lottie/Rive/3D) and the resolver that
picks between those, ``prompt2render.objects`` (reusable Manim
objects/procedural generators), and freehand Manim generation. See
``docs/VISUAL_REGISTRY.md`` for the full architecture.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

#: Every asset ``type`` the registry understands. ``manim_object`` is a
#: special case: its ``capability`` field names an entry in
#: ``prompt2render.objects``'s registry rather than a file, so the resolver
#: can route to the existing Semantic Object Registry instead of an adapter.
ASSET_TYPES = (
    "svg",
    "image",
    "video",
    "lottie",
    "rive",
    "three_d",
    "manim_object",
    "procedural",
)


@dataclass(frozen=True)
class AdapterCapabilities:
    """What operations an adapter/asset actually supports.

    ``available`` is the backend-availability signal (e.g. false for Lottie
    until a reliable bridge exists) -- the resolver never selects an asset
    whose adapter reports ``available=False``, but the asset can still be
    listed in the registry for the future. Every other field defaults to
    ``False`` on purpose: an adapter must explicitly claim an operation, per
    the "do not pretend every backend supports every operation" rule.
    """

    available: bool = False
    scale: bool = False
    position: bool = False
    rotation: bool = False
    opacity: bool = False
    color_override: bool = False
    animation: bool = False
    notes: str = ""


@dataclass(frozen=True)
class LicenseInfo:
    """Provenance/licensing for one registered asset.

    Mandatory-in-spirit metadata (spec section 17): every external asset
    tracks where it came from and whether it may be reused as requested.
    ``type=""`` is treated as "unknown" by :func:`validation.check_license`
    -- unknown license is a policy failure for any non-illustrative usage,
    not a silent pass.
    """

    type: str = ""
    source: str = ""
    creator: str = ""
    attribution_required: bool = False
    download_timestamp: str = ""
    asset_hash: str = ""


@dataclass(frozen=True)
class QualityInfo:
    visual_quality: float = 0.5
    reliability: float = 0.5


@dataclass(frozen=True)
class VisualAssetSpec:
    """Rich, registry-stored metadata for one visual asset.

    Matches the schema from the Visual Asset & Animation Registry brief:
    semantic tags/subjects/actions drive retrieval, ``supports`` drives
    ranking's animation/capability match, ``quality``/``license`` drive
    ranking and the license policy gate respectively.
    """

    id: str
    type: str
    path: str = ""
    capability: str = ""  # used instead of `path` when type == "manim_object"/"procedural"
    semantic_tags: tuple[str, ...] = ()
    subjects: tuple[str, ...] = ()
    actions: tuple[str, ...] = ()
    style: str = ""
    duration: float | None = None
    loop: bool = False
    supports: AdapterCapabilities = field(default_factory=AdapterCapabilities)
    domains: tuple[str, ...] = ()
    adapter: str = ""
    quality: QualityInfo = field(default_factory=QualityInfo)
    license: LicenseInfo = field(default_factory=LicenseInfo)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type,
            "path": self.path,
            "capability": self.capability,
            "semantic_tags": list(self.semantic_tags),
            "subjects": list(self.subjects),
            "actions": list(self.actions),
            "style": self.style,
            "duration": self.duration,
            "loop": self.loop,
            "supports": {
                "transparent_background": self.supports.opacity,
                "scaling": self.supports.scale,
                "rotation": self.supports.rotation,
                "color_override": self.supports.color_override,
                "animation": self.supports.animation,
                "position": self.supports.position,
            },
            "domains": list(self.domains),
            "adapter": self.adapter,
            "quality": {
                "visual_quality": self.quality.visual_quality,
                "reliability": self.quality.reliability,
            },
            "license": {
                "type": self.license.type,
                "source": self.license.source,
                "creator": self.license.creator,
                "attribution_required": self.license.attribution_required,
                "download_timestamp": self.license.download_timestamp,
                "asset_hash": self.license.asset_hash,
            },
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "VisualAssetSpec":
        supports_raw = dict(data.get("supports", {}))
        quality_raw = dict(data.get("quality", {}))
        license_raw = dict(data.get("license", {}))
        return cls(
            id=str(data["id"]),
            type=str(data["type"]),
            path=str(data.get("path", "")),
            capability=str(data.get("capability", "")),
            semantic_tags=tuple(data.get("semantic_tags", ())),
            subjects=tuple(data.get("subjects", ())),
            actions=tuple(data.get("actions", ())),
            style=str(data.get("style", "")),
            duration=data.get("duration"),
            loop=bool(data.get("loop", False)),
            supports=AdapterCapabilities(
                available=True,
                scale=bool(supports_raw.get("scaling", False)),
                position=bool(supports_raw.get("position", True)),
                rotation=bool(supports_raw.get("rotation", False)),
                opacity=bool(supports_raw.get("transparent_background", False)),
                color_override=bool(supports_raw.get("color_override", False)),
                animation=bool(supports_raw.get("animation", False)),
            ),
            domains=tuple(data.get("domains", ())),
            adapter=str(data.get("adapter", "")),
            quality=QualityInfo(
                visual_quality=float(quality_raw.get("visual_quality", 0.5)),
                reliability=float(quality_raw.get("reliability", 0.5)),
            ),
            license=LicenseInfo(
                type=str(license_raw.get("type", "")),
                source=str(license_raw.get("source", "")),
                creator=str(license_raw.get("creator", "")),
                attribution_required=bool(license_raw.get("attribution_required", False)),
                download_timestamp=str(license_raw.get("download_timestamp", "")),
                asset_hash=str(license_raw.get("asset_hash", "")),
            ),
        )


@dataclass(frozen=True)
class Diagnostic:
    """Same shape/discipline as ``objects.resolver.Diagnostic``.

    A resolver/adapter failure degrades to a diagnostic, never an exception
    -- kept as a distinct type (rather than reusing the objects/ one
    directly) so this package has no import-time dependency on
    ``prompt2render.objects`` beyond the one deliberate bridge point in
    ``resolver.py``.
    """

    severity: str  # "info" | "warning" | "error"
    code: str
    message: str
    asset_id: str | None = None


@dataclass
class VisualResolution:
    """What :func:`resolver.resolve` returns for one requested capability.

    The LLM/generator never sees raw file paths or import statements -- it
    is told the exact ``load_visual_asset(asset_id)`` / ``build_object(name)``
    call to make, which is exactly what this shape carries.
    """

    capability: str
    asset_id: str | None
    backend: str  # "objects" | "visual_registry" | "procedural" | "none"
    adapter: str | None
    path: str | None
    confidence: float
    rationale: str
    constraints: dict[str, Any] = field(default_factory=dict)
    diagnostics: list[Diagnostic] = field(default_factory=list)

    @property
    def resolved(self) -> bool:
        return self.backend != "none" and self.confidence > 0.0
