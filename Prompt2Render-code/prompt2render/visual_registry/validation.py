"""Schema validation and license-policy checks for registered visual assets.

Two separate concerns kept in one small module rather than two: a
malformed ``registry.json`` entry must never crash the registry
(:func:`validate_entry`), and a structurally-valid asset may still be
unusable for a given purpose because of its license
(:func:`check_license`) -- spec section 17's "reject assets whose license
does not satisfy the requested usage."
"""
from __future__ import annotations

from typing import Any

from .models import ASSET_TYPES, VisualAssetSpec

#: License types considered safe for any usage, including commercial,
#: without further review. Anything else (including "" / unknown) is
#: flagged for non-illustrative usage by :func:`check_license`.
_PERMISSIVE_LICENSES = {
    "cc0",
    "public-domain",
    "mit",
    "apache-2.0",
    "cc-by",
    "cc-by-4.0",
    "internal",
    "original",
}

#: Usages that require a permissive license (spec: "reject assets whose
#: license does not satisfy the requested usage").
_RESTRICTED_USAGES = {"commercial", "publication", "redistribution"}


def validate_entry(data: dict[str, Any]) -> list[str]:
    """Return schema errors for one raw ``registry.json`` entry dict.

    Never raises -- a malformed entry is reported and skipped by the
    registry loader, it does not abort loading every other entry.
    """
    errors: list[str] = []

    asset_id = data.get("id")
    if not asset_id or not isinstance(asset_id, str):
        errors.append("missing or non-string 'id'")

    asset_type = data.get("type")
    if asset_type not in ASSET_TYPES:
        errors.append(
            f"'type' must be one of {ASSET_TYPES}, got {asset_type!r}"
        )

    if asset_type in ("manim_object", "procedural"):
        if not data.get("capability"):
            errors.append(
                f"type={asset_type!r} requires a non-empty 'capability' field"
            )
    else:
        if not data.get("path"):
            errors.append(f"type={asset_type!r} requires a non-empty 'path' field")

    for list_field in ("semantic_tags", "subjects", "actions", "domains"):
        value = data.get(list_field, [])
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            errors.append(f"'{list_field}' must be a list of strings")

    duration = data.get("duration")
    if duration is not None and not isinstance(duration, (int, float)):
        errors.append(f"'duration' must be a number or null, got {duration!r}")

    quality = data.get("quality", {})
    if quality and not isinstance(quality, dict):
        errors.append("'quality' must be an object")

    return errors


def validate_spec(spec: VisualAssetSpec) -> list[str]:
    """Post-construction sanity checks on an already-typed spec."""
    errors: list[str] = []
    if spec.type not in ASSET_TYPES:
        errors.append(f"unknown asset type {spec.type!r}")
    if not (0.0 <= spec.quality.visual_quality <= 1.0):
        errors.append(
            f"quality.visual_quality must be in [0, 1], got {spec.quality.visual_quality!r}"
        )
    if not (0.0 <= spec.quality.reliability <= 1.0):
        errors.append(
            f"quality.reliability must be in [0, 1], got {spec.quality.reliability!r}"
        )
    return errors


def check_license(spec: VisualAssetSpec, usage: str = "illustrative") -> list[str]:
    """Policy check: may ``spec`` be used for ``usage``?

    Returns human-readable rejection reasons (empty == allowed). Illustrative
    / internal-preview usage is always allowed regardless of license --
    the gate only bites for the usages listed in ``_RESTRICTED_USAGES``,
    matching the spec's "reject assets whose license does not satisfy the
    requested usage" rather than blocking every use of every asset.
    """
    if usage not in _RESTRICTED_USAGES:
        return []

    reasons: list[str] = []
    license_type = (spec.license.type or "").strip().lower()

    if not license_type:
        reasons.append(
            f"{spec.id}: no license type recorded -- cannot clear it for {usage!r} usage"
        )
    elif license_type not in _PERMISSIVE_LICENSES:
        reasons.append(
            f"{spec.id}: license {spec.license.type!r} is not cleared for {usage!r} usage "
            f"(permissive licenses: {sorted(_PERMISSIVE_LICENSES)})"
        )

    if spec.license.attribution_required and not spec.license.creator:
        reasons.append(
            f"{spec.id}: attribution is required but no creator is recorded"
        )

    return reasons
