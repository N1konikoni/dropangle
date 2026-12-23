"""Synthetic backlit sessile-drop images with exactly known contact angles.

A scene is a bright, slightly vignetted background, a dark substrate below a straight edge (tilted
by `tilt_deg`, optionally rising towards the frame borders) and a dark drop whose outline is a
spherical cap or an axisymmetric Young-Laplace profile. Options add a bright spot inside the drop,
a mirror reflection below the edge, a small fillet ("foot") at the contact line, a dispensing
needle from the top border, Gaussian blur and Gaussian noise. Edges are anti-aliased by averaging
an n x n grid of samples in every pixel that a boundary crosses, so a pixel's grey value is the
area fraction of each region.

The Young-Laplace integrator here is deliberately separate from dropangle.younglaplace so that
measuring these images is an independent check.

Coordinates as in dropangle: x right, y down, origin at the centre of the top-left pixel.

    python tools/synth.py OUT_DIR      writes a sample set of PNGs and truth.csv
"""

from __future__ import annotations

import argparse
import csv
import math
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage, optimize
from scipy.integrate import solve_ivp

WATER_DENSITY_KG_M3 = 998.2
WATER_SURFACE_TENSION_N_M = 0.0728
GRAVITY_M_S2 = 9.81
WATER_CAPILLARY_LENGTH_MM = 1e3 * math.sqrt(WATER_SURFACE_TENSION_N_M / (WATER_DENSITY_KG_M3 * GRAVITY_M_S2))

Shape = Literal["cap", "young-laplace"]
_BG, _SUB, _DROP, _SUB_BG_REFL = 0, 1, 2, 3
_TABLE_POINTS = 20001


@dataclass(frozen=True)
class Scene:
    """Everything that defines one synthetic image.

    angle_deg        contact angle of the drop (left side when angle_right_deg is given).
    angle_right_deg  cap only: a different right angle; both halves then share the apex height,
                     so the outline stays smooth at the apex.
    width_px         widest horizontal extent of the drop: the base up to 90 degrees, the
                     equator above.
    scale_px_per_mm, capillary_length_mm
                     Young-Laplace only: they fix the Bond number for the given width.
    contact_y_frac   height of the point where the drop axis meets the substrate edge, as a
                     fraction of the image height; axis_x_offset_px shifts the axis from the
                     image centre.
    edge_rise_px     how far the substrate edge bends up at the left and right image borders;
                     it stays straight within 0.3 drop widths of each contact point.
    foot_px          height of the fillet at the contact line (0: none); it widens the base by
                     0.6 * foot_px on each side and blends into the outline with zero slope.
    spot             a bright blob inside the drop, clear of the outline.
    needle_px        width of a vertical needle, as dark as the drop, from the top border down over the
                     apex (0: none); needle_gap_px is the gap between its tip and the apex, negative
                     when it dips into the drop.
    reflection       reflectivity of the substrate just below the edge (0: none); the mirrored
                     background fades over one drop height below the edge.
    blur_px, noise   Gaussian point spread (sigma, px) and Gaussian noise (sigma, grey levels).
    """

    angle_deg: float = 90.0
    shape: Shape = "cap"
    angle_right_deg: float | None = None
    width_px: float = 320.0
    scale_px_per_mm: float = 100.0
    capillary_length_mm: float = WATER_CAPILLARY_LENGTH_MM
    tilt_deg: float = 0.0
    image_size: tuple[int, int] = (600, 800)
    contact_y_frac: float = 0.62
    axis_x_offset_px: float = 0.3
    edge_rise_px: float = 0.0
    foot_px: float = 0.0
    spot: bool = False
    needle_px: float = 0.0
    needle_gap_px: float = 30.0
    reflection: float = 0.0
    blur_px: float = 0.0
    noise: float = 0.0
    seed: int = 0
    background: float = 0.93
    vignetting: float = 0.15
    substrate: float = 0.12
    drop: float = 0.05
    supersample: int = 8


@dataclass(frozen=True)
class Truth:
    """The exact geometry of a rendered scene, image coordinates in pixels.

    left_deg, right_deg  contact angles of the outline without the foot, the angle a fit above
                         the foot should recover.
    left_xy, right_xy    contact points of that outline on the substrate line.
    apex_xy              top of the drop; height_px is its distance from the substrate line.
    tilt_deg             angle of the substrate line; positive when it rises to the right.
    volume_px3           volume of the drop by revolving each half about the axis, averaged.
    beta, apex_radius_px Young-Laplace shape parameter and apex radius of curvature b (None for
                         caps); beta = (b / capillary length)^2.
    """

    shape: Shape
    left_deg: float
    right_deg: float
    left_xy: tuple[float, float]
    right_xy: tuple[float, float]
    apex_xy: tuple[float, float]
    tilt_deg: float
    base_width_px: float
    height_px: float
    volume_px3: float
    scale_px_per_mm: float
    beta: float | None
    apex_radius_px: float | None


@dataclass(frozen=True)
class YoungLaplaceProfile:
    """Dimensionless profile in units of the apex radius b, z downwards from the apex.

    x, z            points sampled uniformly in arc length, the last one exactly at the contact line.
    x_contact, z_contact  contact radius and depth.
    max_half_width  largest x (the equator above 90 degrees).
    volume          volume of the drop.
    """

    x: NDArray[np.float64]
    z: NDArray[np.float64]
    x_contact: float
    z_contact: float
    max_half_width: float
    volume: float


@dataclass(frozen=True)
class _Flank:
    h: NDArray[np.float64]
    x2: NDArray[np.float64]


@dataclass(frozen=True)
class _Drop:
    left: _Flank
    right: _Flank
    height: float
    half_base_left: float
    half_base_right: float
    max_half_width: float
    volume: float
    beta: float | None
    apex_radius: float | None


def young_laplace(beta: float, angle_deg: float, n: int = _TABLE_POINTS) -> YoungLaplaceProfile:
    """Sessile-drop profile for shape parameter beta and the given contact angle.

    Integrates dx/ds = cos(phi), dz/ds = sin(phi), dphi/ds = 2 + beta*z - sin(phi)/x and
    dV/ds = pi x^2 sin(phi) from the apex until phi equals the contact angle; n points.
    """
    theta = math.radians(angle_deg)
    if not 0 < theta < math.pi:
        raise ValueError("angle_deg must lie strictly between 0 and 180")
    s0 = 1e-6

    def rhs(_s: float, y: NDArray[np.float64]) -> list[float]:
        x, z, phi, _v = y
        return [math.cos(phi), math.sin(phi), 2.0 + beta * z - math.sin(phi) / x, math.pi * x * x * math.sin(phi)]

    def reached(_s: float, y: NDArray[np.float64]) -> float:
        return y[2] - theta

    def equator(_s: float, y: NDArray[np.float64]) -> float:
        return y[2] - math.pi / 2

    reached.terminal = True
    reached.direction = 1
    sol = solve_ivp(rhs, (s0, 50.0), [s0, s0 * s0 / 2, s0, 0.0], method="DOP853", rtol=1e-11, atol=1e-13,
                    events=(reached, equator), dense_output=True)
    if sol.status != 1:
        raise ValueError(f"profile did not reach {angle_deg} deg (beta={beta})")
    s_end = float(sol.t_events[0][0])
    xc, zc, _, volume = sol.y_events[0][0]
    max_half_width = float(sol.y_events[1][0][0]) if angle_deg > 90 else float(xc)
    s = np.linspace(s0, s_end, n)
    x, z = sol.sol(s)[:2]
    x[0], z[0] = 0.0, 0.0
    x[-1], z[-1] = xc, zc
    return YoungLaplaceProfile(x, z, float(xc), float(zc), max_half_width, float(volume))


def _cap_flank(angle_deg: float, height: float) -> tuple[_Flank, float, float, float]:
    """Spherical cap of the given height: flank table, half-base, largest half-width, volume."""
    theta = math.radians(angle_deg)
    radius = height / (1.0 - math.cos(theta))
    centre_h = height - radius
    h = np.linspace(0.0, height, _TABLE_POINTS)
    x2 = np.clip(radius**2 - (h - centre_h) ** 2, 0.0, None)
    x2[-1] = 0.0
    max_half = radius if angle_deg >= 90 else radius * math.sin(theta)
    volume = math.pi * height**2 * (3 * radius - height) / 3
    return _Flank(h, x2), radius * math.sin(theta), max_half, volume


def _cap(scene: Scene) -> _Drop:
    right_deg = scene.angle_deg if scene.angle_right_deg is None else scene.angle_right_deg
    unit_left = _cap_flank(scene.angle_deg, 1.0)
    unit_right = _cap_flank(right_deg, 1.0)
    height = scene.width_px / (unit_left[2] + unit_right[2])
    (left, a_left, w_left, v_left), (right, a_right, w_right, v_right) = (
        _cap_flank(scene.angle_deg, height), _cap_flank(right_deg, height))
    return _Drop(left, right, height, a_left, a_right, max(w_left, w_right), (v_left + v_right) / 2, None, None)


def _young_laplace_drop(scene: Scene) -> _Drop:
    if scene.angle_right_deg is not None:
        raise ValueError("asymmetric drops are only available for shape='cap'")
    capillary_px = scene.capillary_length_mm * scene.scale_px_per_mm
    half_width = scene.width_px / 2

    def width_error(log_b: float) -> float:
        b = math.exp(log_b)
        return b * young_laplace((b / capillary_px) ** 2, scene.angle_deg, n=2).max_half_width - half_width

    low = math.log(half_width) - 6
    high = math.log(half_width / min(1.0, math.sin(math.radians(scene.angle_deg))))
    while width_error(high) < 0:
        high += 0.5
    b = math.exp(optimize.brentq(width_error, low, high, xtol=1e-13))
    beta = (b / capillary_px) ** 2
    p = young_laplace(beta, scene.angle_deg)
    height = b * p.z_contact
    h = (height - b * p.z)[::-1]
    x2 = ((b * p.x) ** 2)[::-1]
    h[0], h[-1] = 0.0, height
    flank = _Flank(h, x2)
    a = b * p.x_contact
    return _Drop(flank, flank, height, a, a, b * p.max_half_width, p.volume * b**3, beta, b)


def _half_width(flank: _Flank, h: NDArray[np.float64], foot_px: float) -> NDArray[np.float64]:
    w = np.sqrt(np.interp(h, flank.h, flank.x2, left=0.0, right=0.0))
    if foot_px > 0:
        w = w + 0.6 * foot_px * np.clip(1.0 - h / foot_px, 0.0, None) ** 2
    return w


class _Geometry:
    def __init__(self, scene: Scene, drop: _Drop):
        rows, cols = scene.image_size
        t = math.radians(scene.tilt_deg)
        self.scene, self.drop = scene, drop
        self.origin = np.array([(cols - 1) / 2 + scene.axis_x_offset_px, scene.contact_y_frac * (rows - 1)])
        self.u = np.array([math.cos(t), -math.sin(t)])
        self.n = np.array([-math.sin(t), -math.cos(t)])
        self.straight_from = max(drop.half_base_left, drop.half_base_right) + 0.3 * scene.width_px
        self.apex = self.image(0.0, drop.height)

    def local(self, x: NDArray[np.float64], y: NDArray[np.float64]) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        dx, dy = x - self.origin[0], y - self.origin[1]
        return dx * self.u[0] + dy * self.u[1], dx * self.n[0] + dy * self.n[1]

    def image(self, s: float, h: float) -> tuple[float, float]:
        p = self.origin + s * self.u + h * self.n
        return float(p[0]), float(p[1])

    def in_drop(self, s: NDArray[np.float64], h: NDArray[np.float64]) -> NDArray[np.bool_]:
        d, foot = self.drop, self.scene.foot_px
        w = np.where(s < 0, _half_width(d.left, h, foot), _half_width(d.right, h, foot))
        return (h >= 0) & (h <= d.height) & (np.abs(s) <= w)

    def edge(self, s: NDArray[np.float64]) -> NDArray[np.float64]:
        if self.scene.edge_rise_px == 0:
            return np.zeros_like(s)
        span = self.scene.image_size[1] / 2 - self.straight_from
        return self.scene.edge_rise_px * (np.clip(np.abs(s) - self.straight_from, 0.0, None) / span) ** 2

    def labels(self, x: NDArray[np.float64], y: NDArray[np.float64]) -> NDArray[np.int8]:
        s, h = self.local(x, y)
        out = np.full(s.shape, _BG, dtype=np.int8)
        below = h < self.edge(s)
        if self.scene.reflection > 0:
            out[below] = np.where(self.in_drop(s[below], -h[below]), _SUB, _SUB_BG_REFL)
        else:
            out[below] = _SUB
        out[self.in_drop(s, h)] = _DROP
        if self.scene.needle_px > 0:
            tip_y = self.apex[1] - self.scene.needle_gap_px
            out[(np.abs(x - self.apex[0]) <= self.scene.needle_px / 2) & (y <= tip_y)] = _DROP
        return out


def _region_values(scene: Scene, geo: _Geometry) -> NDArray[np.float64]:
    """Grey value of each region at every pixel centre: (4, rows, cols)."""
    rows, cols = scene.image_size
    y, x = np.mgrid[0:rows, 0:cols].astype(float)
    r2 = ((x - (cols - 1) / 2) ** 2 + (y - (rows - 1) / 2) ** 2) / (((cols - 1) / 2) ** 2 + ((rows - 1) / 2) ** 2)
    background = scene.background * (1.0 - scene.vignetting * r2)
    s, h = geo.local(x, y)
    drop = np.full_like(x, scene.drop)
    if scene.spot:
        d = geo.drop
        rho2 = (s / (0.3 * d.max_half_width)) ** 2 + ((h - 0.35 * d.height) / (0.2 * d.height)) ** 2
        drop += (0.75 - scene.drop) * np.clip(1.0 - rho2, 0.0, None) ** 2
    reflected = scene.substrate + scene.reflection * np.exp(np.minimum(h, 0.0) / max(geo.drop.height, 20.0)) * (
        background - scene.substrate)
    return np.stack([background, np.full_like(x, scene.substrate), drop, reflected])


def _coverage(scene: Scene, geo: _Geometry) -> NDArray[np.float64]:
    """Area fraction of each region in every pixel: (4, rows, cols)."""
    rows, cols = scene.image_size
    cy, cx = np.mgrid[0:rows + 1, 0:cols + 1].astype(float) - 0.5
    corners = geo.labels(cx, cy)
    mixed = ((corners[:-1, :-1] != corners[1:, :-1]) | (corners[:-1, :-1] != corners[:-1, 1:])
             | (corners[:-1, :-1] != corners[1:, 1:]))
    mixed = ndimage.binary_dilation(mixed, structure=np.ones((3, 3), bool))
    py, px = np.mgrid[0:rows, 0:cols].astype(float)
    centre = geo.labels(px, py)
    frac = np.stack([(centre == k) for k in range(4)]).astype(float)
    iy, ix = np.nonzero(mixed)
    n = scene.supersample
    offsets = (np.arange(n) + 0.5) / n - 0.5
    oy, ox = np.meshgrid(offsets, offsets, indexing="ij")
    sub = geo.labels(ix[:, None] + ox.ravel()[None, :], iy[:, None] + oy.ravel()[None, :])
    for k in range(4):
        frac[k, iy, ix] = (sub == k).mean(axis=1)
    return frac


def render(scene: Scene) -> tuple[NDArray[np.uint8], Truth]:
    """The 8-bit image of a scene and its exact geometry."""
    drop = _cap(scene) if scene.shape == "cap" else _young_laplace_drop(scene)
    geo = _Geometry(scene, drop)
    rows, cols = scene.image_size
    left_xy = geo.image(-drop.half_base_left, 0.0)
    right_xy = geo.image(drop.half_base_right, 0.0)
    apex_xy = geo.image(0.0, drop.height)
    corners = [geo.image(sgn * drop.max_half_width, h) for sgn in (-1, 1) for h in (0.0, drop.height)]
    xs, ys = [c[0] for c in corners], [c[1] for c in corners]
    if min(xs) < 5 or max(xs) > cols - 6 or min(ys) < 5:
        raise ValueError("the drop does not fit in the image; reduce width_px or enlarge image_size")

    image = np.sum(_coverage(scene, geo) * _region_values(scene, geo), axis=0)
    if scene.blur_px > 0:
        image = ndimage.gaussian_filter(image, scene.blur_px, mode="nearest")
    image = image * 255.0
    if scene.noise > 0:
        image = image + np.random.default_rng(scene.seed).normal(0.0, scene.noise, image.shape)
    pixels = np.clip(np.rint(image), 0, 255).astype(np.uint8)

    right_deg = scene.angle_deg if scene.angle_right_deg is None else scene.angle_right_deg
    truth = Truth(shape=scene.shape, left_deg=scene.angle_deg, right_deg=right_deg, left_xy=left_xy,
                  right_xy=right_xy, apex_xy=apex_xy, tilt_deg=scene.tilt_deg,
                  base_width_px=drop.half_base_left + drop.half_base_right, height_px=drop.height,
                  volume_px3=drop.volume, scale_px_per_mm=scene.scale_px_per_mm, beta=drop.beta,
                  apex_radius_px=drop.apex_radius)
    return pixels, truth


SAMPLES: dict[str, Scene] = {
    "cap-030": Scene(30.0, blur_px=1.0),
    "cap-060-tilt3-spot": Scene(60.0, tilt_deg=3.0, spot=True, blur_px=1.0, noise=4.0),
    "cap-090-reflection": Scene(90.0, reflection=0.4, blur_px=1.2, noise=4.0, seed=1),
    "cap-120-foot": Scene(120.0, width_px=280.0, foot_px=8.0, blur_px=1.0, noise=4.0, seed=2),
    "cap-150-tilt-5": Scene(150.0, width_px=240.0, tilt_deg=-5.0, blur_px=1.0, noise=4.0, seed=3),
    "cap-070-110-asymmetric": Scene(70.0, angle_right_deg=110.0, width_px=300.0, blur_px=1.0),
    "yl-045": Scene(45.0, shape="young-laplace", width_px=440.0, edge_rise_px=20.0, spot=True, blur_px=1.2,
                    noise=4.0, seed=4),
    "yl-075-noisy": Scene(75.0, shape="young-laplace", width_px=400.0, blur_px=1.5, noise=10.0, seed=5),
    "yl-100-reflection-foot": Scene(100.0, shape="young-laplace", width_px=360.0, reflection=0.4, foot_px=10.0,
                                    blur_px=1.2, noise=4.0, seed=6),
    "yl-140": Scene(140.0, shape="young-laplace", width_px=300.0, tilt_deg=2.0, blur_px=1.0, noise=4.0, seed=7),
}

TRUTH_FIELDS = ["image", "shape", "left_deg", "right_deg", "left_x", "left_y", "right_x", "right_y", "apex_x",
                "apex_y", "tilt_deg", "base_width_px", "height_px", "volume_px3", "scale_px_per_mm", "beta",
                "apex_radius_px"]


def truth_row(name: str, truth: Truth) -> dict[str, object]:
    t = asdict(truth)
    row: dict[str, object] = {"image": name}
    for key in TRUTH_FIELDS[1:]:
        if key in t:
            row[key] = t[key]
    for prefix, xy in (("left", truth.left_xy), ("right", truth.right_xy), ("apex", truth.apex_xy)):
        row[f"{prefix}_x"], row[f"{prefix}_y"] = xy
    return row


def write_samples(out_dir: Path) -> list[Path]:
    from PIL import Image

    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    with open(out_dir / "truth.csv", "w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=TRUTH_FIELDS)
        writer.writeheader()
        for name, scene in SAMPLES.items():
            pixels, truth = render(scene)
            path = out_dir / f"{name}.png"
            Image.fromarray(pixels).save(path)
            writer.writerow(truth_row(name, truth))
            paths.append(path)
    return paths


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write synthetic sessile-drop images with known contact angles "
                                                 "and their ground truth (truth.csv).")
    parser.add_argument("out_dir", type=Path)
    args = parser.parse_args(argv)
    for path in write_samples(args.out_dir):
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
