"""Astropy-backed astronomy capabilities.

These are deliberately distinct from the astronomy adapters already in
``prompt2render/objects/domains/astronomy.py`` (``GravitationalLens``,
``CosmicExpansion``, ...), which are explicitly
``ScientificAccuracy.ILLUSTRATIVE`` -- their arc counts/radii are
free-form parameters, not derived from real physics. The capabilities
below instead compute a real number with ``astropy`` first (a distance, an
angular separation, an Einstein radius from an actual lensing-mass
formula) and only then build the Mobject around that number -- the
"DATA -> visual generator -> Manim" pipeline the spec asks for, not
Astropy as decoration.

Every function here degrades cleanly if astropy is not installed: the
resolver only selects a capability once
``adapters.procedural.is_capability_available()`` confirms astropy is
present (via ``objects/plugins.py``'s existing tracker), but each function
also re-checks and raises a clear ``ImportError`` if called directly
without it, rather than crashing on a bare ``ModuleNotFoundError`` deep
inside astropy's own import machinery.
"""
from __future__ import annotations

from typing import Any

# Safe at module level: this module is only ever imported lazily, from
# inside adapters/procedural.py's own _ensure_domains_loaded() -- by the
# time that runs, adapters.procedural is already fully defined in
# sys.modules, so this is a plain (non-circular) import.
from ..adapters.procedural import register_capability


def _require_astropy() -> None:
    import importlib.util

    if importlib.util.find_spec("astropy") is None:
        raise ImportError(
            "astropy is not installed -- this capability requires it "
            "(pip install \"prompt2render[astronomy]\")"
        )


@register_capability(
    "redshift_distance",
    tags=("redshift", "distance", "cosmology", "hubble", "expansion", "luminosity_distance"),
    domain="astronomy",
    description="Luminosity distance for a given redshift (Planck18 cosmology), visualized on a log-scale number line.",
    dependencies=("astropy",),
)
def redshift_distance(z: float = 0.5, **_: Any) -> Any:
    _require_astropy()
    import numpy as np
    from astropy.cosmology import Planck18
    from manim import BLUE, WHITE, Dot, MathTex, NumberLine, VGroup

    z = max(0.001, float(z))
    distance_mpc = float(Planck18.luminosity_distance(z).value)

    line = NumberLine(x_range=[0, 4, 1], length=6, include_numbers=False, color=WHITE)
    # log10(Mpc) mapped onto the line's [0, 4] range -- 1 Mpc..10,000 Mpc.
    position = float(np.clip(np.log10(max(distance_mpc, 1.0)), 0, 4))
    dot = Dot(line.n2p(position), color=BLUE, radius=0.12)
    label = MathTex(
        rf"z={z:.2f}\;\;d_L \approx {distance_mpc:,.0f}\,\text{{Mpc}}", font_size=28
    ).next_to(dot, direction=[0, 1, 0])

    return VGroup(line, dot, label)


@register_capability(
    "angular_separation",
    tags=("angular_separation", "sky_coordinates", "celestial_coordinates", "astrometry", "coordinate_transformation"),
    domain="astronomy",
    description="Angular separation between two ICRS sky coordinates (SkyCoord), drawn as two points and an arc.",
    dependencies=("astropy",),
)
def angular_separation(
    ra1: float = 10.0,
    dec1: float = 41.0,
    ra2: float = 10.5,
    dec2: float = 41.2,
    **_: Any,
) -> Any:
    _require_astropy()
    import astropy.units as u
    from astropy.coordinates import SkyCoord
    from manim import ORANGE, WHITE, Dot, Line, MathTex, VGroup

    c1 = SkyCoord(ra=float(ra1) * u.degree, dec=float(dec1) * u.degree, frame="icrs")
    c2 = SkyCoord(ra=float(ra2) * u.degree, dec=float(dec2) * u.degree, frame="icrs")
    separation_arcsec = float(c1.separation(c2).arcsec)

    p1 = Dot([-1.5, 0, 0], color=WHITE)
    p2 = Dot([1.5, 0.6, 0], color=WHITE)
    connector = Line(p1.get_center(), p2.get_center(), color=ORANGE)
    label = MathTex(
        rf"\Delta\theta \approx {separation_arcsec:,.1f}''", font_size=28
    ).next_to(connector, direction=[0, 1, 0])

    return VGroup(p1, p2, connector, label)


@register_capability(
    "gravitational_lensing_deflection",
    tags=(
        "gravitational_lensing",
        "lensing",
        "dark_matter",
        "einstein_radius",
        "deflection",
        "black_hole",
    ),
    domain="astronomy",
    description=(
        "Einstein radius computed from lens mass and lens/source redshifts "
        "(Planck18 angular-diameter distances), visualized as lensing arcs at "
        "the physically-derived radius -- the physically-based counterpart to "
        "objects/domains/astronomy.py's illustrative GravitationalLens."
    ),
    dependencies=("astropy",),
)
def gravitational_lensing_deflection(
    lens_mass_msun: float = 1e13,
    z_lens: float = 0.3,
    z_source: float = 1.0,
    arcs: int = 6,
    **_: Any,
) -> Any:
    _require_astropy()
    import math

    import numpy as np
    from astropy import constants as const
    from astropy import units as u
    from astropy.cosmology import Planck18
    from manim import BLACK, MathTex, VGroup, Arc, Circle

    z_lens = max(0.001, float(z_lens))
    z_source = max(z_lens + 0.001, float(z_source))

    d_l = Planck18.angular_diameter_distance(z_lens)
    d_s = Planck18.angular_diameter_distance(z_source)
    d_ls = Planck18.angular_diameter_distance(z_lens, z_source)

    mass = max(1.0, float(lens_mass_msun)) * const.M_sun
    theta_e_sq = ((4 * const.G * mass / const.c**2) * (d_ls / (d_l * d_s))).decompose()
    theta_e_rad = math.sqrt(max(0.0, float(theta_e_sq.value)))
    theta_e_arcsec = float((theta_e_rad * u.rad).to(u.arcsec).value)

    # Map the physically-derived Einstein radius onto a render-safe scene
    # radius -- the number itself (theta_e_arcsec) is what gets labeled, the
    # mapping below only keeps the drawing on-screen.
    radius = float(np.clip(theta_e_arcsec / 4.0, 0.6, 3.0))
    arcs = max(1, min(int(arcs), 24))

    group = VGroup(Circle(radius=radius * 0.12, color=BLACK, fill_color=BLACK, fill_opacity=1.0))
    for i in range(arcs):
        start_angle = 2 * math.pi * i / arcs
        group.add(Arc(radius=radius, start_angle=start_angle, angle=math.pi / 6, color="#58a6ff"))

    label = MathTex(
        rf"\theta_E \approx {theta_e_arcsec:,.2f}''\;\;(z_L={z_lens:.2f},\,z_S={z_source:.2f})",
        font_size=24,
    ).next_to(group, direction=[0, -1, 0])
    group.add(label)

    return group
