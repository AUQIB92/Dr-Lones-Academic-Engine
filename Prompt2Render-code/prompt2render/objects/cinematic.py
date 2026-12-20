"""Cinematic-mode helpers: procedural star fields, restrained glow, camera moves.

Shared by multiple astronomy/physics adapters so a "cinematic" scene looks
consistent without every adapter re-deriving these from scratch. Deliberately
procedural (a handful of objects, seeded randomness, opacity ramps instead of
a blur shader) rather than photorealistic through massive object counts --
see docs/EXTENSIBILITY.md's Cinematic Mode section for the rationale.
"""
from __future__ import annotations

import random
from typing import Any


def seeded_random(seed: int | None) -> random.Random:
    """A private RNG so one adapter's randomness never perturbs another's."""
    return random.Random(seed if seed is not None else 0)


def starfield_points(
    count: int, width: float, height: float, seed: int | None = None
) -> list[tuple[float, float, float]]:
    """Deterministic ``(x, y, size)`` triples scattered across a field.

    ``count`` is assumed to already be budget-clamped by the caller (the
    resolver does this for any adapter that declares a ``budget_param``).
    """
    rng = seeded_random(seed)
    points = []
    for _ in range(max(0, int(count))):
        x = rng.uniform(-width / 2, width / 2)
        y = rng.uniform(-height / 2, height / 2)
        size = rng.uniform(0.01, 0.045)
        points.append((x, y, size))
    return points


def glow_opacity_ramp(steps: int = 3, base: float = 0.5) -> list[float]:
    """A short, cheap opacity ramp approximating a soft glow.

    Layering a handful of same-shape, decreasing-opacity copies is far
    cheaper (and far more render-reliable) than any actual blur, and reads
    as "glow" at video resolution.
    """
    if steps <= 0:
        return []
    return [base * (0.55**i) for i in range(steps)]


def camera_frame(scene: Any) -> Any | None:
    """The animatable camera frame for *scene*, whichever renderer it uses.

    ``MovingCameraScene`` exposes ``camera.frame`` -- a ``Mobject`` that can be
    scaled and shifted, which is what makes 2.5D parallax and dolly moves
    possible. A plain ``Scene``'s cairo ``Camera`` has no ``.frame``, but it does
    expose the scalar ``frame_width`` / ``frame_height`` / ``frame_center``.

    Returns None only when the camera exposes none of them, so callers can skip.
    """
    camera = getattr(scene, "camera", None)

    if camera is None:
        return None

    frame = getattr(camera, "frame", None)

    if frame is not None:
        return frame

    if hasattr(camera, "frame_width"):
        return camera

    return None


def _camera_zoom_animation(scene: Any, factor: float, run_time: float):
    """A zoom that works on any camera, including a plain ``Scene``'s.

    ``MovingCamera.frame`` is a Mobject, so scaling it is the natural move. A
    plain ``Camera`` is NOT a Mobject, and every obvious alternative is rejected
    by Manim -- established by trying them:

    * ``camera.animate`` -- Camera has no ``.animate`` (it is not a Mobject);
    * ``ApplyMethod(setattr, camera, ...)`` -- raises "you accidentally invoked
      the method you want to animate";
    * an ``Animation`` subclass holding the Camera -- raises "Animation only
      works on Mobjects".

    So the interpolation rides on a harmless invisible Mobject via
    ``UpdateFromAlphaFunc``, which is the documented way to animate a property
    that is not itself a Mobject. It adds nothing visible to the scene.
    """
    camera = getattr(scene, "camera", None)

    if camera is None:
        return None

    frame = getattr(camera, "frame", None)

    if frame is not None:
        from manim import ApplyMethod

        return ApplyMethod(frame.scale, factor, run_time=run_time)

    if not hasattr(camera, "frame_width"):
        return None

    from manim import UpdateFromAlphaFunc, VMobject

    start_width = float(camera.frame_width)
    target_width = start_width * float(factor)

    def _update(_carrier, alpha: float, camera_=camera,
                start_=start_width, target_=target_width):
        camera_.frame_width = start_ + (target_ - start_) * alpha

    # A zero-area, fully transparent carrier: present for the animation's
    # lifetime, invisible on screen.
    carrier = VMobject().set_opacity(0).set_points_as_corners(
        [[0, 0, 0], [0, 0, 0], [0, 0, 0]]
    )

    return UpdateFromAlphaFunc(carrier, _update, run_time=run_time)


def apply_camera_zoom(scene: Any, factor: float, run_time: float = 1.5) -> Any | None:
    """Best-effort camera zoom. Returns the animation, or None to skip.

    Works on the DEFAULT renderer, not only OpenGL. The earlier version returned
    ``None`` unless ``scene.camera.frame`` existed, and its docstring asserted
    that only ``MovingCameraScene``/OpenGL exposes one. That was wrong in two
    ways, and both cost the pipeline its most cinematic technique for nothing:

    * ``MovingCameraScene`` establishes ``camera.frame`` on the default cairo
      renderer too (verified on Manim Community 0.21.0), so the scale/shift dolly
      was available all along; and
    * a plain ``Scene`` camera still exposes an animatable ``frame_width``, so
      even the fallback was unreachable rather than impossible.

    ``factor < 1`` zooms IN (the frame shrinks); ``factor > 1`` zooms out.
    """
    return _camera_zoom_animation(scene, factor, run_time)


def parallax_layers(scene: Any, layers: list[Any], drift: float = 0.6,
                    run_time: float = 1.5, zoom: float = 0.75) -> Any | None:
    """Dolly the camera while moving each layer at a different rate.

    The cheap, deterministic 2.5D read: a camera zoom plus per-layer shifts that
    grow toward the viewer. ``layers`` must be ordered FAR to NEAR -- the nearest
    layer drifts most, which is what sells the depth.

    Returns one ``AnimationGroup``, or None when the scene has no animatable
    frame (callers should then skip the move rather than error).
    """
    if not layers:
        return None

    zoom_animation = _camera_zoom_animation(scene, zoom, run_time)

    if zoom_animation is None:
        return None

    from manim import AnimationGroup, ApplyMethod

    animations: list[Any] = [zoom_animation]
    count = len(layers)

    for index, layer in enumerate(layers):
        # Nearest (last) layer drifts most; farthest barely moves.
        rate = drift * (index + 1) / count
        animations.append(
            ApplyMethod(layer.shift, [rate, rate * 0.35, 0], run_time=run_time)
        )

    return AnimationGroup(*animations)
