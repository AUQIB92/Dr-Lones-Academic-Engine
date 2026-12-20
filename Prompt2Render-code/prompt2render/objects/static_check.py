"""Static ``build_object(...)`` checks shared by every Manim validation path.

The runtime resolver (``resolver.resolve_object``) deliberately never raises
so a render subprocess cannot crash on a bad name -- but that same kindness
is what made a hallucinated object name render as a silent ``!`` on screen
with no repair ever triggered. These static checks close that gap: every
literal ``build_object("Name", ...)`` call in generated source is verified
against the live registry *before* the module is accepted, so an unknown
name, a renderer-unsupported object, or invalid literal parameters become a
deterministic ``P2R_*`` validation error that the normal repair loop
(pre-write rejection -> model rewrite) can fix.

Only literal calls are checked; a dynamically computed name or keyword value
is skipped, never flagged -- this checker proves problems, it does not guess
at them.
"""
from __future__ import annotations

import ast
from typing import Any


def _iter_calls(tree: ast.AST) -> Any:
    """Yield ``(name, params, dynamic, lineno)`` for each literal build_object call."""
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        is_build_object = (isinstance(func, ast.Name) and func.id == "build_object") or (
            isinstance(func, ast.Attribute) and func.attr == "build_object"
        )
        if not is_build_object:
            continue
        if (
            not node.args
            or not isinstance(node.args[0], ast.Constant)
            or not isinstance(node.args[0].value, str)
        ):
            continue  # dynamically computed name -- cannot statically check
        params: dict[str, Any] = {}
        dynamic = False
        for kw in node.keywords:
            if kw.arg is None or kw.arg.startswith("_"):
                if kw.arg is None:
                    dynamic = True
                continue
            try:
                params[kw.arg] = ast.literal_eval(kw.value)
            except (ValueError, TypeError, MemoryError, RecursionError):
                dynamic = True
        yield (node.args[0].value, params, dynamic, node.lineno)


def _has_genuine_3d(code: str, registry) -> bool:
    """Whether the source already contains genuine 3D content.

    A 2D-only overlay (Tree, NeuralNetwork, Panel, labels) inside a
    ThreeDScene that ALSO carries real volumetric geometry is legitimate
    composition -- not fake 3D. Only scenes with no genuine 3D content at
    all get renderer-support errors.
    """
    import re

    for prim in ("Surface", "ParametricFunction", "ParametricSurface",
                 "Sphere", "Cube", "Cylinder", "Cone", "Torus", "Prism",
                 "Tetrahedron", "Octahedron", "Dodecahedron", "Icosahedron",
                 "Arrow3D", "Dot3D", "Line3D", "ThreeDAxes"):
        if re.search(r"\b" + re.escape(prim) + r"\b", code or ""):
            return True
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return False
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        is_build_object = (isinstance(func, ast.Name) and func.id == "build_object") or (
            isinstance(func, ast.Attribute) and func.attr == "build_object"
        )
        if not is_build_object or not node.args:
            continue
        arg = node.args[0]
        if not (isinstance(arg, ast.Constant) and isinstance(arg.value, str)):
            continue
        try:
            spec = registry.get(arg.value)
            adapter = spec.adapter_cls() if spec else None
            if adapter is not None and "manim3d" in adapter.get_supported_renderers():
                return True
        except Exception:
            continue
    return False


def validate_build_object_calls(code: str, renderer: str = "manim") -> list[str]:
    """Errors for literal ``build_object`` calls that cannot resolve.

    ``renderer`` is the scene's selected renderer (``"manim"`` or
    ``"manim3d"``). Renderer-support is only enforced in the ``manim3d``
    direction (a 2D-only object inside a ``ThreeDScene`` is fake 3D); a
    3D-capable object inside a 2D ``Scene`` is left alone so the existing
    2D pipeline never regresses.
    """
    renderer = (renderer or "manim").strip().lower()
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []  # the syntax error itself is reported elsewhere; don't duplicate

    try:
        from .registry import get_registry

        registry = get_registry()
    except Exception:
        return []

    errors: list[str] = []
    manim3d_needs_support_check = (
        renderer == "manim3d" and not _has_genuine_3d(code, registry)
    )
    for name, params, dynamic, lineno in _iter_calls(tree):
        spec = registry.get(name)
        if spec is None:
            errors.append(
                f"P2R_UNKNOWN_OBJECT: object={name!r} renderer={renderer!r} "
                f"(line {lineno}); {name!r} is not a registered semantic object "
                f"(known domains: {', '.join(registry.domains()) or '(none)'}). "
                "Use a name from the SEMANTIC OBJECT CATALOG or hand-author "
                "Manim primitives instead of build_object()."
            )
            continue

        if manim3d_needs_support_check:
            try:
                supported = spec.adapter_cls().get_supported_renderers()
            except Exception:
                supported = []
            if "manim3d" not in (supported or []):
                errors.append(
                    f"P2R_UNKNOWN_OBJECT: object={name!r} renderer='manim3d' "
                    f"(line {lineno}); this object only supports "
                    f"{sorted(supported) or ['(none declared)']} and the scene "
                    "has no genuine 3D content, so it renders flat "
                    "inside a ThreeDScene (fake 3D). Use a genuine 3D object "
                    "(e.g. VectorField3D, ParticleField3D, VortexTube) or "
                    "hand-authored Arrow3D/Dot3D/Line3D/Surface/ThreeDAxes geometry."
                )

        if dynamic:
            # A dynamically computed value cannot be checked statically --
            # but the literal subset still can (defaults stand in for the
            # dynamic keys; a literal kind="vortex" is wrong no matter what
            # color= evaluates to). Anything dynamic-only fails later at
            # render time via build_object()'s deterministic error.
            pass
        try:
            merged = {**spec.defaults(), **params}
            adapter = spec.adapter_cls(**merged)
            param_errors = adapter.validate()
        except Exception as exc:  # noqa: BLE001 - constructor misuse is a validation error, not a crash
            errors.append(
                f"P2R_OBJECT_VALIDATION_FAILED: object={name!r} "
                f"renderer={renderer!r} (line {lineno}): could not construct "
                f"with params {params!r}: {exc}"
            )
            continue
        if param_errors:
            errors.append(
                f"P2R_OBJECT_VALIDATION_FAILED: object={name!r} "
                f"renderer={renderer!r} (line {lineno}): "
                f"{'; '.join(param_errors)}"
            )
    return errors
