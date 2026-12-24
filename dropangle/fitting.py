"""Contact angle from a profile flank."""

from __future__ import annotations

import math
from collections.abc import Callable
from functools import lru_cache
from typing import NamedTuple

import numpy as np
from numpy.typing import NDArray
from scipy.interpolate import PchipInterpolator
from scipy.optimize import least_squares
from scipy.spatial import cKDTree

from . import younglaplace
from .geometry import volume_px3
from .types import METHODS, MeasurementError, Method, Profile, Side, SideResult

CIRCLE_WINDOW = (0.25, 0.95)
"""Default fit window for the circle method, as fractions of the drop height H. Chosen by
leave-one-condition-out cross-validation on the benchmark; the start is raised above the foot
when the foot reaches higher."""

POLYNOMIAL_SPAN = 0.15
"""Height of the polynomial window above its start (the foot top), as a fraction of H."""

MIN_START_PX = 2.0
"""No fit uses points closer than this to the baseline, where the edge blurs into the substrate."""

WINDOW_STEP = 0.05
"""For the uncertainty, each window end is also moved by this fraction of H up and down."""

BASELINE_STEP_PX = 1.0
"""For the uncertainty, the baseline is also moved up and down by this many pixels, or by its
height_sd_px when that is larger (a baseline placed from weaker evidence than a sharp substrate
edge)."""

FEW_POINTS = 15
POOR_FIT_PX = 1.5
ANGLE_RANGE_DEG = (5.0, 175.0)

GRAVITY_BIAS_WINDOW = (0.05, 0.35)
GRAVITY_BIAS_DEG = 4.0
"""A circle side is flagged "gravity_bias" when a circle through the bottom of the flank
(GRAVITY_BIAS_WINDOW, fractions of H, from the foot top up) reads more than GRAVITY_BIAS_DEG above
the fit: gravity flattens the drop, so the circle through the whole flank meets the substrate too
flat. On the exact-truth sets (SOREC in scope, Alkhalid, 400 rendered Young-Laplace drops) every
circle side more than 10 degrees off because of gravity is above the threshold (the lowest at 6.4)
and none of the 707 sides within 2 degrees of the truth; 40 % of all sides are flagged, those sets
being heavy on large drops and high angles. On the 48 benchmark water drops of 4 to 12 uL it
flags 6 % of the sides, which read about 2 to 3 degrees low."""

SHAPE_START = 0.15
"""shape_gravity uses each flank from SHAPE_START * H (or the foot top, if higher) up to the apex:
the foot top moves by up to 12 px under image noise, and the shape parameter follows it."""

SHAPE_ROOT_BETA = np.r_[np.arange(0.0, 2.0, 0.05), np.arange(2.0, 5.0 + 1e-9, 0.1)]
"""Grid of sqrt(beta) on which shape_gravity fits the fixed Young-Laplace shapes."""

SHAPE_SSR_SCALE = 128.0
"""shape_gravity scales the sum of squared distances by this times the residual variance: the outline
errors of real images are correlated along the outline, so the points count far less than
independent ones."""

SHAPE_VOLUME_PRIOR = (2.5, 1.4)
"""Log-normal prior of shape_gravity on the drop volume: median in uL and SD of its natural log
(1.4: a factor of 4 either way). It keeps the capillary length off the flat parts of the fit."""

_MIN_POINTS = 5
_YL_PHI_END = math.radians(179.9)
_YL_SAMPLES = 2000
_YL_ITERATIONS = 12
_YL_BETA_TOL = 1e-5
_YL_CAPILLARY_TOL = 0.01
"""The Young-Laplace iteration stops when beta and (b / capillary length)^2 agree to _YL_BETA_TOL.
Where the outline fixes b only loosely (a poor fit, a short or flat flank), the minimum is flat
along b and kinked by the sampled shape: b scatters with the start by a fraction of a pixel, the
gap by 5 to 100 times _YL_BETA_TOL, and whether an iteration lands inside it is chance (on the
public sets, 14 sides switched between measured and failed under a 0.2 % change of surface tension
or drop volume, or 1e-6 image noise). After _YL_ITERATIONS the iterate closest to agreement is
kept if the capillary length it implies, b / sqrt(beta), is within this fraction of the given one,
which is not known better: surface tension tables and a scale from a nominal drop volume give it
to a percent or worse."""

_SHAPE_MIN_POINTS = 8
_SHAPE_FIT_POINTS = 150
_SHAPE_MIN_RUN = 3
_SHAPE_FINE_STEP = 0.005
_SHAPE_X_POINTS = 2400
_SHAPE_X_EFOLDS = 7.0

_Contact = tuple[float, float, float]
"""(s, t_s, t_h): contact point on a line of constant h, and the unit tangent there pointing up
along the fitted interface, in baseline coordinates."""


class _Fit(NamedTuple):
    params: dict[str, float]
    rms_px: float
    contact: Callable[[float], _Contact | None]


def fit_side(profile: Profile, side: Side, method: Method = "circle", *,
             window: tuple[float, float] = CIRCLE_WINDOW,
             capillary_px: float | None = None) -> SideResult:
    """Fit one flank and return its contact angle, uncertainty, contact point, tangent and flags.

    circle         circle through the flank between window[0]*H (or the foot top, if higher) and
                   window[1]*H, extrapolated to the baseline.
    polynomial     local polynomial near the contact point (diagnostic).
    young-laplace  axisymmetric Young-Laplace profile from the foot top to the apex; needs
                   capillary_px, the capillary length sqrt(surface tension / (density * g)) in
                   pixels (math.inf: no gravity).
    The uncertainty is half the range of the angle over nearby windows and baseline offsets of
    +-max(BASELINE_STEP_PX, baseline.height_sd_px).
    """
    if method not in METHODS:
        raise ValueError(f"unknown method {method!r}; use one of {', '.join(METHODS)}")
    if method == "young-laplace" and not (capillary_px is not None and capillary_px > 0):
        raise ValueError(f"the young-laplace method needs a positive capillary_px, got {capillary_px}")

    flank = profile.flank(side)
    height = profile.apex_h
    foot = profile.foot_h.get(side)
    inward = 1.0 if side == "left" else -1.0
    lo, hi = _window(method, window, height, foot)
    n = _count(flank, lo, hi)
    if n < _MIN_POINTS:
        raise MeasurementError(f"only {n} outline points on the {side} side between h = {lo:.1f} and "
                               f"{hi:.1f} px; the drop is too small or the window too narrow")
    fit = _fit(method, flank, lo, hi, inward, capillary_px, None)
    if fit is None:
        raise MeasurementError(f"the {method} fit on the {side} side finds no drop shape")
    found = fit.contact(0.0)
    if found is None:
        raise MeasurementError(f"the {method} fit on the {side} side does not reach the baseline")
    s, t_s, t_h = found
    angle = _angle(found, inward)

    step = WINDOW_STEP * height
    variants = [fit]
    for a in {max(lo - step, MIN_START_PX), lo, lo + step}:
        for b in {hi - step, hi, min(hi + step, height)}:
            if (a, b) != (lo, hi) and b > a and _count(flank, a, b) >= _MIN_POINTS:
                variants.append(_fit(method, flank, a, b, inward, capillary_px, fit.params))
    step_px = max(BASELINE_STEP_PX, profile.baseline.height_sd_px)
    levels = (-step_px, 0.0, step_px)
    angles = [_angle(c, inward) for v in variants if v is not None
              for c in map(v.contact, levels) if c is not None]

    flags = []
    if n < FEW_POINTS:
        flags.append("few_points")
    if fit.rms_px > POOR_FIT_PX:
        flags.append("poor_fit")
    if not ANGLE_RANGE_DEG[0] <= angle <= ANGLE_RANGE_DEG[1]:
        flags.append("angle_out_of_range")
    if foot is None:
        flags.append("foot_not_found")
    if method == "circle" and _reads_flat(flank, height, foot, inward, angle):
        flags.append("gravity_bias")

    base = profile.baseline
    contact_xy = base.to_image(np.array([[s, 0.0]]))[0]
    tangent_xy = t_s * base.direction + t_h * base.normal
    return SideResult(
        side=side, method=method, angle_deg=angle,
        uncertainty_deg=0.5 * (max(angles) - min(angles)),
        contact_xy=(float(contact_xy[0]), float(contact_xy[1])),
        tangent_xy=(float(tangent_xy[0]), float(tangent_xy[1])),
        fit={**fit.params, "rms_px": fit.rms_px, "h_lo": lo, "h_hi": hi},
        n_points=n, flags=tuple(flags))


class ShapeGravity(NamedTuple):
    """Gravity fitted to the drop's own outline, for a drop measured without a pixel scale.

    capillary_px  capillary length in pixels of the most probable shape (math.inf: spheres).
    angle_sd_deg  per side, the SD of the side's angle over the plausible capillary lengths:
                  how far the outline leaves the angle undetermined.
    """

    capillary_px: float
    angle_sd_deg: dict[Side, float]


def shape_gravity(profile: Profile, capillary_length_mm: float) -> ShapeGravity:
    """The capillary length that best explains the drop's outline, with no pixel scale.

    Each flank, from SHAPE_START * H (or the foot top) to the apex, is fitted with fixed
    Young-Laplace shapes over SHAPE_ROOT_BETA, each with its own apex and apex radius b. Both flanks
    share x = sqrt(beta) / b = 1 / capillary length in px. The objective over x adds the summed
    squared distances, scaled by SHAPE_SSR_SCALE times their variance, to a log-normal prior on the
    drop volume that x implies for a liquid of the given capillary length (SHAPE_VOLUME_PRIOR).
    Its minimum gives capillary_px; exp(-objective) weighs the plausible x for angle_sd_deg.
    When the outline does not decide (too few points, or Young-Laplace shapes reach the baseline
    only for a sphere, as for small drops near 180 degrees), the drop is taken as a sphere with an
    infinite angle_sd_deg.
    """
    undecided = ShapeGravity(math.inf, {"left": math.inf, "right": math.inf})
    curves = _shape_curves(profile, SHAPE_START) or _shape_curves(profile, 0.0)
    if not curves:
        return undecided
    t_hi = math.log(min(c.x[-1] for c in curves.values()))
    t = np.linspace(t_hi - _SHAPE_X_EFOLDS, t_hi, _SHAPE_X_POINTS)
    x = np.exp(t)
    at_x = {side: c.at(x) for side, c in curves.items()}
    ssr = sum(v[0] for v in at_x.values())
    finite = np.isfinite(ssr)
    if not finite.any():
        return undecided
    count = sum(c.n for c in curves.values())
    ssr_min = float(ssr[finite].min())
    variance = max(ssr_min / max(count - 3 * len(curves) - 1, 1), 1e-12)
    median_ul, log_sd = SHAPE_VOLUME_PRIOR
    log_volume = math.log(volume_px3(profile)) + 3.0 * (t + math.log(capillary_length_mm))
    objective = np.full_like(x, np.inf)
    objective[finite] = (0.5 * (ssr[finite] - ssr_min) / (variance * SHAPE_SSR_SCALE)
                         + 0.5 * ((log_volume[finite] - math.log(median_ul)) / log_sd) ** 2)
    best = int(np.argmin(objective))
    weight = np.exp(objective[best] - objective)
    sd = {}
    for side, (_, angle) in at_x.items():
        ok = np.isfinite(angle) & (weight > 0)
        if not ok.any():
            sd[side] = math.inf
            continue
        w = weight[ok] / weight[ok].sum()
        mean = float(np.sum(w * angle[ok]))
        sd[side] = math.sqrt(float(np.sum(w * (angle[ok] - mean) ** 2)))
    return ShapeGravity(1.0 / float(x[best]), sd)


def _reads_flat(flank: NDArray[np.float64], height: float, foot: float | None, inward: float, angle: float) -> bool:
    """Whether the circle through the bottom of the flank reads more than GRAVITY_BIAS_DEG above angle."""
    lo = max(GRAVITY_BIAS_WINDOW[0] * height, foot or 0.0, MIN_START_PX)
    hi = GRAVITY_BIAS_WINDOW[1] * height
    if hi <= lo or _count(flank, lo, hi) < _MIN_POINTS:
        return False
    low = _fit("circle", flank, lo, hi, inward, None, None)
    found = low.contact(0.0) if low is not None else None
    return found is not None and _angle(found, inward) - angle > GRAVITY_BIAS_DEG


def _window(method: Method, window: tuple[float, float], height: float, foot: float | None) -> tuple[float, float]:
    """(lo, hi) heights of the central fit window in pixels. Every window starts at the foot top or
    MIN_START_PX, whichever is higher; the circle window may start higher still, at window[0]*H,
    and ends at window[1]*H. The polynomial window spans POLYNOMIAL_SPAN*H; the Young-Laplace
    window runs up to the apex."""
    floor = max(foot or 0.0, MIN_START_PX)
    if method == "circle":
        return max(window[0] * height, floor), window[1] * height
    if method == "polynomial":
        return floor, floor + POLYNOMIAL_SPAN * height
    return floor, height


def _count(flank: NDArray[np.float64], lo: float, hi: float) -> int:
    return int(np.count_nonzero((flank[:, 1] >= lo) & (flank[:, 1] <= hi)))


def _angle(contact: _Contact, inward: float) -> float:
    """Angle through the liquid between the baseline and the tangent, in degrees."""
    _, t_s, t_h = contact
    return math.degrees(math.atan2(t_h, inward * t_s))


def _fit(method: Method, flank: NDArray[np.float64], lo: float, hi: float, inward: float,
         capillary_px: float | None, start: dict[str, float] | None) -> _Fit | None:
    pts = flank[(flank[:, 1] >= lo) & (flank[:, 1] <= hi)]
    if method == "circle":
        return _circle(pts)
    if method == "polynomial":
        return _polynomial(pts)
    assert capillary_px is not None
    return _young_laplace(pts, inward, capillary_px, start)


def _circle(pts: NDArray[np.float64]) -> _Fit | None:
    circle = _fit_circle(pts)
    if circle is None:
        return None
    cs, ch, r = circle
    orient = math.copysign(1.0, float(pts[:, 0].mean()) - cs)

    def contact(level: float) -> _Contact | None:
        dh = level - ch
        if abs(dh) >= r:
            return None
        s = cs + orient * math.sqrt(r * r - dh * dh)
        return s, -orient * dh / r, orient * (s - cs) / r

    rms = float(np.sqrt(np.mean((np.hypot(pts[:, 0] - cs, pts[:, 1] - ch) - r) ** 2)))
    return _Fit({"centre_s": cs, "centre_h": ch, "radius": r}, rms, contact)


def _fit_circle(pts: NDArray[np.float64]) -> tuple[float, float, float] | None:
    """Circle (centre s, centre h, radius): algebraic fit refined by orthogonal distances."""
    centre = pts.mean(axis=0)
    scale = float(np.sqrt(np.mean(np.sum((pts - centre) ** 2, axis=1)))) or 1.0
    x, y = ((pts - centre) / scale).T
    design = np.column_stack([2 * x, 2 * y, np.ones_like(x)])
    (a, b, c), *_ = np.linalg.lstsq(design, x * x + y * y, rcond=None)
    r2 = c + a * a + b * b
    if not (np.isfinite(r2) and r2 > 0):
        return None

    def residuals(p: NDArray[np.float64]) -> NDArray[np.float64]:
        return np.hypot(x - p[0], y - p[1]) - p[2]

    def jacobian(p: NDArray[np.float64]) -> NDArray[np.float64]:
        d = np.maximum(np.hypot(x - p[0], y - p[1]), 1e-12)
        return np.column_stack([(p[0] - x) / d, (p[1] - y) / d, -np.ones_like(x)])

    sol = least_squares(residuals, [a, b, math.sqrt(r2)], jac=jacobian, method="lm")
    a, b, r = sol.x
    if not np.all(np.isfinite(sol.x)):
        return None
    return float(centre[0] + scale * a), float(centre[1] + scale * b), float(scale * abs(r))


def _polynomial(pts: NDArray[np.float64]) -> _Fit:
    s, h = pts.T
    coef = np.polynomial.polynomial.polyfit(h, s, 2)
    slope = np.polynomial.polynomial.polyval(h, np.polynomial.polynomial.polyder(coef))
    off = s - np.polynomial.polynomial.polyval(h, coef)
    rms = float(np.sqrt(np.mean(off**2 / (1.0 + slope**2))))

    def contact(level: float) -> _Contact:
        c = coef[1] + 2.0 * coef[2] * level
        norm = math.hypot(c, 1.0)
        return float(np.polynomial.polynomial.polyval(level, coef)), c / norm, 1.0 / norm

    return _Fit({"c0": float(coef[0]), "c1": float(coef[1]), "c2": float(coef[2])}, rms, contact)


class _Shape(NamedTuple):
    """Young-Laplace profile for one beta in units of the apex radius b: points from the apex
    (x = z = 0) along the right half, z downwards, and per segment its outward unit normal,
    mid-height and tangent angle."""

    xz: NDArray[np.float64]
    tree: cKDTree
    normal: NDArray[np.float64]
    z_mid: NDArray[np.float64]
    phi_mid: NDArray[np.float64]


@lru_cache(maxsize=256)
def _shape(beta: float) -> _Shape:
    xz = younglaplace.profile(beta, _YL_PHI_END, _YL_SAMPLES)
    d = np.diff(xz, axis=0)
    phi = np.arctan2(d[:, 1], d[:, 0])
    normal = np.column_stack([np.sin(phi), -np.cos(phi)])
    return _Shape(xz, cKDTree(xz), normal, 0.5 * (xz[1:, 1] + xz[:-1, 1]), phi)


def _fit_shape(pts: NDArray[np.float64], shape: _Shape, p0: NDArray[np.float64]) -> tuple[NDArray[np.float64], float]:
    """Apex (s, h) and apex radius b that place the fixed shape closest to the points, in the
    least-squares sense of normal distances; returns the parameters and the RMS distance."""
    s, h = pts.T
    last = len(shape.xz) - 2
    memo: dict[tuple[float, ...], tuple[NDArray[np.float64], NDArray[np.float64]]] = {}

    def evaluate(p: NDArray[np.float64]) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        key = tuple(p)
        if key not in memo:
            s0, h0, b = p
            sign = np.sign(s - s0)
            q = np.column_stack([np.abs(s - s0) / b, (h0 - h) / b])
            _, k = shape.tree.query(q)
            i = _nearest_segment(q, shape.xz, np.clip(k - 1, 0, last), np.clip(k, 0, last))
            n = shape.normal[i]
            r = np.sum((q - shape.xz[i]) * n, axis=1)
            jac = np.column_stack([-sign * n[:, 0], n[:, 1], r - np.sum(n * q, axis=1)])
            memo.clear()
            memo[key] = (b * r, jac)
        return memo[key]

    sol = least_squares(lambda p: evaluate(p)[0], p0, jac=lambda p: evaluate(p)[1], method="lm", x_scale="jac")
    return sol.x, float(np.sqrt(np.mean(sol.fun**2)))


def _nearest_segment(q: NDArray[np.float64], xz: NDArray[np.float64], i: NDArray[np.intp],
                     j: NDArray[np.intp]) -> NDArray[np.intp]:
    """Per point, whichever of the segments i and j is closer."""
    def dist2(k: NDArray[np.intp]) -> NDArray[np.float64]:
        a, t = xz[k], xz[k + 1] - xz[k]
        u = np.clip(np.sum((q - a) * t, axis=1) / np.sum(t * t, axis=1), 0.0, 1.0)
        return np.sum((q - a - u[:, None] * t) ** 2, axis=1)

    return np.where(dist2(i) <= dist2(j), i, j)


def _young_laplace(pts: NDArray[np.float64], inward: float, capillary_px: float,
                   start: dict[str, float] | None) -> _Fit | None:
    """Young-Laplace profile through one flank. The apex (s, h) and apex radius b are fitted for
    a fixed shape parameter beta, and beta is then updated to (b / capillary length)^2 until the
    two agree (secant iteration), or as far as _YL_CAPILLARY_TOL allows. Given a start (a fit of a
    nearby window), beta stays at the start's value and only the apex and b are refitted."""
    if start is None:
        circle = _fit_circle(pts)
        if circle is None:
            return None
        cs, ch, r = circle
        p = np.array([cs, ch + r, r])
        beta = (r / capillary_px) ** 2
        prev: tuple[float, float] | None = None
        closest: tuple[float, float, NDArray[np.float64], float] | None = None
        for _ in range(_YL_ITERATIONS):
            p, rms = _fit_shape(pts, _shape(beta), p)
            gap = (p[2] / capillary_px) ** 2 - beta
            if abs(gap) <= _YL_BETA_TOL * max(beta, 1e-3):
                break
            if closest is None or abs(gap) < abs(closest[1]):
                closest = (beta, gap, p, rms)
            step = gap
            if prev is not None and gap != prev[1]:
                step = -gap * (beta - prev[0]) / (gap - prev[1])
            prev = (beta, gap)
            beta = max(beta + step, 0.0)
        else:
            beta, gap, p, rms = closest
            if abs(gap) > 2.0 * _YL_CAPILLARY_TOL * max(beta, 1e-3):
                return None
    else:
        beta = start["beta"]
        p0 = np.array([start["apex_s"], start["apex_h"], start["apex_radius"]])
        p, rms = _fit_shape(pts, _shape(beta), p0)
    s0, h0, b = (float(v) for v in p)
    if not (b > 0 and np.all(np.isfinite(p))):
        return None
    shape = _shape(beta)
    x, z = shape.xz.T
    outward = -inward

    def contact(level: float) -> _Contact | None:
        zc = (h0 - level) / b
        if not 0.0 < zc <= z[-1]:
            return None
        phi = float(np.interp(zc, shape.z_mid, shape.phi_mid))
        return s0 + outward * b * float(np.interp(zc, z, x)), inward * math.cos(phi), math.sin(phi)

    return _Fit({"apex_s": s0, "apex_h": h0, "apex_radius": b, "beta": beta}, rms, contact)


class _ShapeCurve(NamedTuple):
    """One flank's fit over the shape grid: x = sqrt(beta) / b on a fine grid (non-decreasing),
    with the sum of squared distances and the angle at the baseline there."""

    x: NDArray[np.float64]
    ssr: NDArray[np.float64]
    angle: NDArray[np.float64]
    n: int

    def at(self, x: NDArray[np.float64]) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        """(ssr, angle) at x, nan outside the curve."""
        rising = np.r_[True, np.diff(self.x) > 0]
        return tuple(np.interp(x, self.x[rising], v[rising], left=np.nan, right=np.nan)
                     for v in (self.ssr, self.angle))


def _shape_curves(profile: Profile, start: float) -> dict[Side, _ShapeCurve]:
    curves = {}
    for side in ("left", "right"):
        flank = profile.flank(side)
        lo = max(profile.foot_h.get(side) or 0.0, MIN_START_PX, start * profile.apex_h)
        pts = flank[(flank[:, 1] >= lo) & (flank[:, 1] <= profile.apex_h)]
        curve = _shape_curve(pts) if len(pts) >= _SHAPE_MIN_POINTS else None
        if curve is not None:
            curves[side] = curve
    return curves


def _shape_curve(pts: NDArray[np.float64]) -> _ShapeCurve | None:
    """Fits over SHAPE_ROOT_BETA, each starting from the previous one; the longest run of grid
    points where the fit and its angle at the baseline exist, refined with PCHIP. The fits use
    at most about _SHAPE_FIT_POINTS evenly spaced points; their mean squared distance stands for
    all the points."""
    n = len(pts)
    pts = pts[::max(1, -(-n // _SHAPE_FIT_POINTS))]
    circle = _fit_circle(pts)
    if circle is None:
        return None
    cs, ch, r = circle
    p = np.array([cs, ch + r, r])
    rows = np.full((len(SHAPE_ROOT_BETA), 3), np.nan)
    for k, root_beta in enumerate(SHAPE_ROOT_BETA):
        shape = _shape(float(root_beta * root_beta))
        q, rms = _fit_shape(pts, shape, p)
        if not (np.all(np.isfinite(q)) and q[2] > 0):
            continue
        p = q
        zc = q[1] / q[2]
        angle = (math.degrees(float(np.interp(zc, shape.z_mid, shape.phi_mid)))
                 if 0.0 < zc <= shape.xz[-1, 1] else math.nan)
        rows[k] = rms * rms * n, q[2], angle
    valid = np.flatnonzero(np.isfinite(rows).all(axis=1))
    if len(valid) < _SHAPE_MIN_RUN:
        return None
    run = max(np.split(valid, np.flatnonzero(np.diff(valid) > 1) + 1), key=len)
    if len(run) < _SHAPE_MIN_RUN:
        return None
    u = SHAPE_ROOT_BETA[run]
    fine = np.linspace(u[0], u[-1], int(round((u[-1] - u[0]) / _SHAPE_FINE_STEP)) + 1)
    ssr, b, angle = (PchipInterpolator(u, rows[run, k])(fine) for k in range(3))
    return _ShapeCurve(np.maximum.accumulate(fine / b), ssr, angle, n)
