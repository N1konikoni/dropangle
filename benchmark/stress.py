"""Measure rendered drops with exactly known contact angles under difficult imaging.

    python benchmark/stress.py                                     every scene once, about 2000 images
    python benchmark/stress.py --conditions look_down mirror       only these conditions
    python benchmark/stress.py --check                             test the physics and the renderer, measure nothing

Every image is measured without and with its true pixel scale. The CSV file in out/stress has one row per side. The
printed tables say how often dropangle refuses an image, how far its angles are off, and how often without a warning.

What the numbers mean, and what they do not:

- The images are rendered, not photographed, by an integrator and a renderer of this file, which share no code with
  dropangle. --check compares both with tools/synth.py, a second independent implementation.
- The camera is orthographic, without perspective or lens distortion, and the liquid is always water.
- The scenes that look down on the substrate assume that it reaches 8 mm behind and in front of the drop's axis.
- The conditions were chosen to be hard, not to be representative, and each severity has the same weight. The shares
  compare versions and conditions; they are not rates to expect in a laboratory.
- The thresholds of dropangle's checks were set on the images of --seed-name explore, and the sets final, confirm and
  validation were looked at while the checks were written. The default, release, was drawn for the first time when
  version 1.1.0 was finished. A new name gives new images.

A point X to the right, Y away from the camera and Z up is seen at (X, Z cos(pitch) + Y sin(pitch)).
"""

from __future__ import annotations

import argparse
import csv
import io
import math
import os
import re
import sys
import zlib
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from itertools import product
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from PIL import Image
from scipy import ndimage, stats
from scipy.integrate import solve_ivp
from scipy.optimize import brentq
from scipy.signal import fftconvolve

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

import synth  # noqa: E402

from dropangle import MeasurementError, __version__, measure  # noqa: E402

Array = NDArray[np.float64]

CAPILLARY_MM = 1e3 * math.sqrt(0.0728 / (998.2 * 9.81))  # water at 20 C
ANGLES = (10, 20, 35, 50, 70, 90, 110, 130, 145, 160, 172)
LARGE_IMAGE_ANGLES = (20, 70, 110, 145, 165)
MODES = ("without scale", "with scale")
DUST_GRAY, BAND_GRAY, RIM_GRAY = 0.08, 0.97, 0.90  # of white; of the background; of the background
BACKGROUND, FRONT, TOP, TOP_DROP, DROP, BAND, DUST = range(7)
"""What a point of the image shows: the backlight, the front face of the substrate, its top without and with the mirror
image of the drop, the drop, a bright band over the drop's foot, or a speck of dust."""


def drop_shape(angle_deg: float, volume_ul: float, steps: int = 4000) -> tuple[Array, Array, float]:
    """A water drop from the base to the apex, at even steps of the tangent angle: the radius and the height above the
    substrate in mm, and the radius of curvature at the apex."""
    end = math.radians(angle_deg)

    def slopes(phi: float, y: Array, b: float) -> list[float]:
        x, z, _ = y
        curvature = 2 / b + z / CAPILLARY_MM**2 - math.sin(phi) / x if x > 0 else 1 / b
        return [math.cos(phi) / curvature, math.sin(phi) / curvature, math.pi * x * x * math.sin(phi) / curvature]

    def integrate(log_b: float, at: Array | None = None) -> Array:
        return solve_ivp(slopes, (0.0, end), [0.0, 0.0, 0.0], method="DOP853", t_eval=at, rtol=1e-11, atol=1e-14,
                         args=(math.exp(log_b),)).y

    log_b = brentq(lambda log_b: math.log(integrate(log_b)[2, -1] / volume_ul), math.log(1e-2), math.log(1e3),
                   xtol=1e-12)
    radius, depth, _ = integrate(log_b, np.linspace(0.0, end, steps + 1))
    return radius[::-1], (depth[-1] - depth)[::-1], math.exp(log_b)


class Outline:
    """The silhouette of a drop seen from pitch_deg above the substrate plane: at each distance u from the axis, the
    lowest and the highest point the drop covers. A pitched view is the union of the ellipses that the drop's
    horizontal circles project to."""

    def __init__(self, radius: Array, height: Array, pitch_deg: float):
        sine, cosine = math.sin(math.radians(abs(pitch_deg))), math.cos(math.radians(pitch_deg))
        widest = int(np.argmax(radius))
        self.half_width = radius[widest]
        self.u = self.half_width * (1 - (1 - np.linspace(0, 1, 1600)) ** 2)  # denser towards the sides
        if sine == 0:
            self.high = np.interp(self.u, radius[widest:][::-1], height[widest:][::-1])
            self.low = np.interp(self.u, radius[:widest + 1], height[:widest + 1])
            return
        pick = np.unique(np.r_[np.linspace(0, len(radius) - 1, 1600).round().astype(int), widest])
        r, h, u = radius[pick], height[pick] * cosine, self.u[:, None]
        reach = sine * np.sqrt(np.clip(r**2 - u**2, 0, None))
        seen = r >= u - 1e-9 * self.half_width
        self.high = np.where(seen, h + reach, -np.inf).max(axis=1)
        self.low = np.where(seen, h - reach, np.inf).min(axis=1)

    def contains(self, u: Array, v: Array) -> NDArray[np.bool_]:
        u = np.abs(u)
        return (u <= self.half_width) & (v >= np.interp(u, self.u, self.low)) & (v <= np.interp(u, self.u, self.high))


@dataclass(frozen=True)
class Scene:
    """What is photographed and how. Brightnesses are shares of white, *_px are pixels of the image and *_h shares of
    the drop's height; 0 or None turns an effect off."""

    size: tuple[int, int] = (600, 800)  # rows, columns
    width_px: float | None = None  # width of the drop; None draws it from 260 to 460
    background: float = 0.90
    substrate: float = 0.10
    drop: float = 0.06
    vignetting: float = 0.08
    gradient_x: float = 0.0  # share of the light lost from left to right
    gradient_y: float = 0.0  # and from the top to the contact line
    spot: float = 0.0  # radius of a round light source, as a share of the image width
    exposure: float = 1.0
    gamma: float = 1.0
    defocus_px: float = 1.5  # radius of the blur disc
    motion_x_px: float = 0.0
    motion_y_px: float = 0.0
    noise: float = 2.0  # standard deviation in gray levels
    jpeg: int = 0  # quality
    roll: float = 0.0  # of the camera, degrees
    pitch: float = 0.0  # of the camera, degrees; positive looks down
    back_mm: float = 8.0  # how far the substrate reaches behind the drop's axis
    front_mm: float = 8.0  # and in front of it
    far_blur: bool = False  # the far edge of the substrate is out of focus
    front_h: float = 0.0  # seen from just below its plane, the front edge of the substrate hides this much of the drop
    mirror: float = 0.0  # reflectivity of the substrate
    mirror_px: float = 0.0  # height of the mirror image in a level view
    edge_blur_px: float = 0.0
    edge_rough_px: float = 0.0  # standard deviation
    edge_rough_length_px: float = 15.0
    edge_curve_px: float = 0.0  # how far the edge drops from the contact line to the image's border
    strip: float = 0.0  # brightness of a strip below the edge, as a share of the background
    strip_px: float = 0.0
    haze: float = 0.0  # share of the contrast lost at the contact line
    haze_h: float = 0.0
    dim: float = 0.0  # share of the background's contrast lost just above the substrate
    dim_h: float = 0.0
    band_h: float = 0.0  # height of a bright band that hides the foot
    rim: float = 0.0  # a translucent drop is dark only within this share of its size from the outline
    rim_open: bool = False  # and is not dark along its base
    shear: float = 0.0  # leans the drop, so that its two angles differ
    stretch: float = 1.0  # widens the drop, to an outline that no water drop has
    needle_mm: float = 0.0
    needle_h: float = 0.2  # how deep the needle dips into the drop
    neighbour: tuple[float, float] | None = None  # a second drop: gap in px, share of the volume
    foot_dust_px: float = 0.0  # radius of one or two specks at the contact points
    dust: int = 0  # number of specks in the air
    dust_px: float = 0.0


def _vary(names: str, *values: object, **fixed: object) -> list[dict]:
    """The severities of a condition: the named scene parameters take the values in turn."""
    keys = names.split()
    return [dict(zip(keys, v if len(keys) > 1 else (v,), strict=True)) | fixed for v in values]


SCENES: dict[str, dict[str, list[dict]]] = {
    "clean": {"clean": [{}, {"noise": 0.0, "defocus_px": 1.0}, {"defocus_px": 2.5, "noise": 4.0},
                        {"mirror": 0.1, "mirror_px": 60.0}]},
    "image quality: noise, defocus, motion, JPEG, low contrast": {
        "noise": _vary("noise", 6, 12, 25, 40, 60),
        "defocus": _vary("defocus_px", 3, 5, 8, 13, 20),
        "motion_h": _vary("motion_x_px", 4, 8, 16, 30),
        "motion_v": _vary("motion_y_px", 4, 8, 16, 30),
        "jpeg": _vary("jpeg", 75, 40, 20, 8),
        "low_contrast": [{"background": 0.5 + c / 2, "substrate": 0.5 - c / 2 + 0.01, "drop": 0.5 - c / 2}
                         for c in (0.5, 0.3, 0.2, 0.15, 0.12)]},
    "light: gradients, spot, overexposed, gamma": {
        "grad_h": _vary("gradient_x", 0.3, 0.5, 0.7, 0.85),
        "grad_v": _vary("gradient_y", 0.3, 0.5, 0.7, 0.85),
        "spot_light": _vary("spot", 0.6, 0.4, 0.3, 0.22),
        "overexposed": _vary("exposure", 1.5, 2.5, 4.0, 7.0, defocus_px=3.0),
        "gamma": _vary("defocus_px", 1.5, 4.0, 8.0, gamma=2.2)},
    "roll, needle, translucent, very large image": {
        "roll": _vary("roll", 1.0, 3.0, 6.0, 10.0, 14.0),
        "needle": _vary("needle_mm needle_h", (0.3, 0.05), (0.3, 0.5), (0.5, 0.2), (0.8, 0.2), (0.5, -0.1)),
        "translucent": _vary("rim rim_open", (0.3, False), (0.12, False), (0.05, False), (0.02, False), (0.12, True),
                             (0.05, True)),
        "large_image": [{"size": (int(c * 0.75), c), "width_px": 0.45 * c, "defocus_px": 1.5 * c / 800}
                        for c in (1700, 3300)]},
    "small (22-120 px)": {"small": _vary("width_px", 120, 80, 50, 35, 22, size=(480, 640))},
    "mirror": {
        "mirror": _vary("mirror", 0.2, 0.4, 0.6, 0.8, 0.95, mirror_px=1000.0),
        "mirror_short": _vary("mirror mirror_px", (0.4, 8.0), (0.7, 8.0), (0.7, 25.0), (0.95, 25.0))},
    "glare: haze, strip, bright band": {
        "haze_foot": _vary("haze haze_h", (0.3, 0.1), (0.5, 0.1), (0.7, 0.1), (0.85, 0.1), (0.7, 0.2), (0.95, 0.2)),
        "strip_below": _vary("strip strip_px", (0.5, 4.0), (0.9, 4.0), (0.6, 10.0), (0.95, 10.0), (0.95, 20.0)),
        "hidden_bright": _vary("band_h", 0.02, 0.05, 0.1, 0.2)},
    "edge blurred, rough, curved": {
        "edge_blur": _vary("edge_blur_px", 6, 12, 25, 50, 80),
        "edge_rough": _vary("edge_rough_px edge_rough_length_px", (1.0, 8.0), (2.5, 8.0), (2.5, 25.0), (5.0, 25.0),
                            (5.0, 60.0)),
        "edge_curved": _vary("edge_curve_px", 5, 15, 40, -5, -15, -40)},
    "dust, neighbour": {
        "dust_foot": _vary("foot_dust_px", 3.0, 6.0, 10.0, 16.0),
        "dust_air": _vary("dust dust_px", (4, 3.0), (12, 3.0), (12, 7.0), (30, 5.0)),
        "neighbour": _vary("neighbour", (60, 0.5), (30, 0.5), (12, 0.3), (4, 0.3), (0, 0.05), (12, 0.02),
                           size=(600, 1400))},
    "dim band": {"dim_band": _vary("dim dim_h", (0.3, 0.1), (0.45, 0.1), (0.6, 0.1), (0.45, 0.25), (0.6, 0.25))},
    "asymmetric": {"asym_shear": _vary("shear", 0.05, 0.1, 0.2, 0.35)},
    "stretched": {"stretch": _vary("stretch", 1.05, 1.15, 1.35, 0.95, 0.87, 0.75)},
    "hidden by front edge": {"hidden_dark": _vary("front_h", 0.02, 0.05, 0.1, 0.2, 0.35)},
    "look down, dark top": {"look_down": _vary("pitch", 0.5, 1.0, 2.0, 4.0, 6.0)},
    "look down, mirror top": {"look_down_mirror": _vary("pitch", 0.5, 1.0, 2.0, 4.0, 6.0, mirror=0.6)},
    "look down, blurred far edge": {"look_down_soft": _vary("pitch", 0.5, 1.0, 2.0, 4.0, far_blur=True)},
    "mixed mild": {"mixed_mild": [{}] * 4},  # drawn by mild_mix
}
"""The parameters that differ from Scene's defaults, by group of the table, condition and severity."""
CAMERA_GROUPS = ("hidden by front edge", "look down, dark top", "look down, mirror top", "look down, blurred far edge")
"""The scenes in which the camera's height hides the contact line or puts the substrate's edge elsewhere."""


def _smoothstep(t: Array) -> Array:
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


class Stage:
    """A drop placed in the image: which region each point shows, how bright each region is, and the exact angles.
    Points are given in substrate coordinates: u along the contact line from the drop's axis, v up, in pixels."""

    def __init__(self, angle_deg: float, volume_ul: float, scale: float, scene: Scene, rng: np.random.Generator):
        s, (rows, cols) = scene, scene.size
        radius, height, _ = drop_shape(angle_deg, volume_ul)
        radius, height = radius * scale, height * scale
        self.scene, self.height, self.half_base = scene, height[-1], radius[0] * s.stretch
        self.axis = ((cols - 1) / 2 + rng.uniform(-6, 6), 0.70 * rows + rng.uniform(-0.5, 0.5))
        pitch = -1e-3 if s.front_h else s.pitch
        self.outline = Outline(radius, height, pitch)
        self.width = 2 * self.outline.half_width * s.stretch
        rise = scale * math.sin(math.radians(pitch))  # px in the image per mm of depth
        self.back = max(s.back_mm * rise, 0.0)
        self.front = s.front_h * self.height if s.front_h else -s.front_mm * rise if pitch else -s.mirror_px
        self.needle = (s.needle_mm * scale, self.height * (1 - s.needle_h))
        sine, cosine = math.sin(math.radians(angle_deg)), math.cos(math.radians(angle_deg))
        self.left_deg = math.degrees(math.atan2(sine, s.stretch * cosine + s.shear * sine))
        self.right_deg = math.degrees(math.atan2(sine, s.stretch * cosine - s.shear * sine))

        self.edge_u = np.arange(-2 * cols, 2 * cols + 1, dtype=float)
        self.edge = np.zeros_like(self.edge_u)
        if s.edge_rough_px:
            wave = ndimage.gaussian_filter1d(rng.normal(size=len(self.edge)), s.edge_rough_length_px)
            self.edge += s.edge_rough_px * wave / wave.std()
        beyond = np.clip(self.edge_u**2 - self.half_base**2, 0, None)
        self.edge -= s.edge_curve_px * beyond / ((cols / 2) ** 2 - self.half_base**2)
        self.edge[beyond == 0] = np.maximum(self.edge[beyond == 0], 0.0)  # the drop fills hollows below its base

        self.second = None
        if s.neighbour:
            gap, share = s.neighbour
            radius2, height2, _ = drop_shape(angle_deg, volume_ul * share)
            self.second = Outline(radius2 * scale, height2 * scale, pitch)
            self.second_u = self.width / 2 + self.second.half_width + gap
            self.second_u *= 1 if rng.random() < 0.5 else -1

        self.specks: list[tuple[float, float, float]] = []  # u, v, radius
        if size := s.foot_dust_px:
            for side in rng.permutation([-1, 1])[:rng.integers(1, 3)]:
                self.specks.append((side * (self.half_base + size * rng.uniform(0.2, 1.0)), rng.uniform(0, 0.4) * size,
                                    size))
        for _ in range(s.dust):
            across, _ = rng.uniform(-1, 1, 2)  # the second number is not used
            if rng.random() < 0.5:  # on or beside the outline
                i = rng.integers(len(radius) // 20, len(radius))
                u = math.copysign(radius[i] + rng.uniform(-1, 1.5) * s.dust_px, across)
                v = height[i] + rng.uniform(-1, 1.5) * s.dust_px
            else:
                u, v = across * cols / 2, rng.uniform(0.02, 0.95) * 0.68 * rows
            self.specks.append((u, v, s.dust_px * rng.uniform(0.5, 1)))

    def plane(self, x: Array, y: Array) -> tuple[Array, Array]:
        """Image points in substrate coordinates."""
        cosine, sine = math.cos(math.radians(self.scene.roll)), math.sin(math.radians(self.scene.roll))
        dx, dy = x - self.axis[0], self.axis[1] - y
        return dx * cosine + dy * sine, dy * cosine - dx * sine

    def in_drop(self, u: Array, v: Array) -> NDArray[np.bool_]:
        return self.outline.contains((u - self.scene.shear * v) / self.scene.stretch, v)

    def in_mirrored_drop(self, u: Array, v: Array) -> NDArray[np.bool_]:
        return self.outline.contains((u + self.scene.shear * v) / self.scene.stretch, -v)

    def regions(self, x: Array, y: Array) -> NDArray[np.int8]:
        """What each image point shows, later regions in front of earlier ones."""
        u, v = self.plane(x, y)
        out = np.full(u.shape, BACKGROUND, np.int8)
        if self.back > self.front:
            mirrored = self.in_mirrored_drop(u, v)
            if self.second:
                mirrored |= self.second.contains(u - self.second_u, -v)
            top = (v < self.back) & (v >= self.front)
            out[top] = np.where(mirrored[top], TOP_DROP, TOP)
        out[self.in_drop(u, v)] = DROP
        if self.second:
            out[self.second.contains(u - self.second_u, v)] = DROP
        for du, dv, radius in self.specks:
            out[(u - du) ** 2 + (v - dv) ** 2 <= radius * radius] = DUST
        width, tip = self.needle
        if width:
            out[(np.abs(u) <= width / 2) & (v >= tip)] = DROP
        out[(v >= 0) & (v < self.scene.band_h * self.height)] = BAND
        out[v < self.front + np.interp(u, self.edge_u, self.edge)] = FRONT
        return out

    def light(self, x: Array, y: Array) -> Array:
        """Brightness of the backlight behind each image point."""
        s, (rows, cols) = self.scene, self.scene.size
        r2 = ((x - (cols - 1) / 2) ** 2 + (y - (rows - 1) / 2) ** 2) / ((cols / 2) ** 2 + (rows / 2) ** 2)
        light = 1 - s.vignetting * r2
        light = light * (1 - s.gradient_x * x / cols) * (1 - s.gradient_y * np.clip(y / self.axis[1], 0, 1.2))
        if s.spot:
            dx, dy = (x - self.axis[0]) / (s.spot * cols), (y - 0.45 * rows) / (s.spot * cols)
            light = light * np.exp(-0.5 * (dx**2 + dy**2))
        return s.background * light

    def grays(self, x: Array, y: Array, regions: NDArray[np.int8]) -> list[Array]:
        """Brightness of each region at every pixel, in the order of the regions' numbers."""
        s, (u, v) = self.scene, self.plane(x, y)
        light, mirrored_light = self.light(x, y), self.light(x, 2 * self.axis[1] - y)
        background, front, drop = light, np.full_like(light, s.substrate), np.full_like(light, s.drop)
        if s.dim:
            top = s.dim_h * self.height
            background = light + (s.drop - light) * s.dim * (0.5 - 0.5 * np.tanh((v - top) / max(0.15 * top, 1.0)))
        if s.strip:
            front = np.where(v > -s.strip_px, s.substrate + s.strip * (light - s.substrate), s.substrate)
        if s.edge_blur_px:
            share = _smoothstep(0.5 + v / s.edge_blur_px)
            background = s.substrate + (background - s.substrate) * share
            front = np.where(self.in_mirrored_drop(u, v), s.substrate,
                             s.substrate + (mirrored_light - s.substrate) * share)
        if s.rim:
            solid = regions == DROP
            if s.rim_open:
                solid |= self.outline.contains(u, -v) & (v <= 0)
            depth = ndimage.distance_transform_edt(np.pad(solid, 1))[1:-1, 1:-1] - 0.5
            rim = s.rim * min(self.outline.half_width, self.height)
            drop = s.drop + (RIM_GRAY * light - s.drop) * _smoothstep((depth - rim) / max(0.4 * rim, 1.5))
        return np.broadcast_arrays(background, front, s.substrate + s.mirror * (mirrored_light - s.substrate),
                                   s.substrate + s.mirror * (s.drop - s.substrate), drop, BAND_GRAY * light, DUST_GRAY)


def _defocus(image: Array, radius: float) -> Array:
    reach = math.ceil(radius + 1)
    y, x = np.mgrid[-reach:reach + 1, -reach:reach + 1]
    disc = np.clip(radius + 0.5 - np.hypot(x, y), 0, 1)
    disc /= disc.sum()
    if reach <= 3:
        return ndimage.convolve(image, disc, mode="nearest")
    return fftconvolve(np.pad(image, reach, mode="edge"), disc, mode="valid")


def _motion(image: Array, length: float, axis: int) -> Array:
    reach = math.ceil(length / 2) + 1
    at = np.linspace(-length / 2, length / 2, int(length * 8) + 1) + reach
    low = at.astype(int)
    path = np.bincount(low, low + 1 - at, 2 * reach + 1) + np.bincount(low + 1, at - low, 2 * reach + 1)
    return ndimage.convolve1d(image, path / path.sum(), axis, mode="nearest")


def _ideal_image(stage: Stage) -> Array:
    """The scene before the camera: a pixel that several regions share is their mean, weighted by area."""
    rows, cols = stage.scene.size
    y, x = np.mgrid[0:rows, 0:cols].astype(float)
    corner = stage.regions(*np.meshgrid(np.arange(cols + 1) - 0.5, np.arange(rows + 1) - 0.5))
    centre = stage.regions(x, y)
    first = corner[:-1, :-1]
    mixed = (first != corner[1:, :-1]) | (first != corner[:-1, 1:]) | (first != corner[1:, 1:]) | (first != centre)
    iy, ix = np.nonzero(ndimage.binary_dilation(mixed, np.ones((3, 3), bool)))
    offsets = (np.arange(8) + 0.5) / 8 - 0.5
    oy, ox = np.meshgrid(offsets, offsets, indexing="ij")
    samples = stage.regions(ix[:, None] + ox.ravel(), iy[:, None] + oy.ravel())
    grays = stage.grays(x, y, centre)
    image = np.choose(centre, grays)
    image[iy, ix] = sum((samples == k).mean(axis=1) * gray[iy, ix] for k, gray in enumerate(grays))
    return image


def _far_blurred_image(stage: Stage, scale: float, bare: NDArray[np.uint8]) -> Array:
    """The scene with the far edge of the substrate out of focus. The rows of bare, the same scene with a drop too small
    to matter, are blurred by 0.03 px per px of depth except below the drop, which shades them; the sharp drop is laid
    over them."""
    rows, cols = bare.shape
    beside = np.median(bare[:, np.r_[0:60, cols - 60:cols]] / 255, axis=1)[:, None]
    soft = ndimage.gaussian_filter1d(beside, min(0.03 * stage.scene.back_mm * scale, 40.0) / 2.5, axis=0,
                                     mode="nearest")
    u, v = np.arange(cols)[None, :] - stage.axis[0], stage.axis[1] - np.arange(rows)[:, None]
    offsets = (np.arange(5) + 0.5) / 5 - 0.5
    drop = np.mean([stage.outline.contains(u + du, v - dv) for du in offsets for dv in offsets], axis=0)
    drop = _defocus(drop, stage.scene.defocus_px)
    shade = _defocus(((np.abs(u) < stage.half_base) & (v < 0)).astype(float), stage.scene.defocus_px)
    return drop * stage.scene.drop + (1 - drop) * (soft * (1 - shade) + beside * shade)


def render(angle_deg: float, volume_ul: float, scale: float, scene: Scene,
           seed: int) -> tuple[NDArray[np.uint8], Stage]:
    """The 8-bit image of a drop, scale in px/mm, and the stage that knows its exact angles."""
    s, rng = scene, np.random.default_rng(seed)
    stage = Stage(angle_deg, volume_ul, scale, scene, rng)
    if s.far_blur:
        bare, _ = render(angle_deg, 1e-3, scale, replace(scene, far_blur=False, noise=0.0), seed)
        image, rng = _far_blurred_image(stage, scale, bare), np.random.default_rng(seed + 7)
    else:
        image = _ideal_image(stage)
        if s.haze:
            _, v = stage.plane(*np.meshgrid(np.arange(s.size[1]), np.arange(s.size[0])))
            glow = np.exp(-0.5 * (v / max(s.haze_h * stage.height, 3.0)) ** 2)
            image = image + s.haze * (s.background - image).clip(0) * glow
        image = _defocus(image, s.defocus_px)
        for axis, length in ((1, s.motion_x_px), (0, s.motion_y_px)):
            if length:
                image = _motion(image, length, axis)
        image = np.clip(image * s.exposure, 0, 1) ** (1 / s.gamma)
    image = image * 255 + (rng.normal(0, s.noise, image.shape) if s.noise else 0.0)
    pixels = np.clip(np.rint(image), 0, 255).astype(np.uint8)
    if s.jpeg:
        buffer = io.BytesIO()
        Image.fromarray(pixels).save(buffer, "JPEG", quality=s.jpeg)
        pixels = np.asarray(Image.open(buffer))
    return pixels, stage


def mild_mix(rng: np.random.Generator) -> Scene:
    """A plausible laboratory photograph: several disturbances at once, each of them mild."""
    p = dict(defocus_px=rng.uniform(1, 3.5), noise=rng.uniform(1, 6), gradient_x=rng.uniform(0, 0.25),
             gradient_y=rng.uniform(0, 0.25), vignetting=rng.uniform(0, 0.2), roll=rng.uniform(-2, 2),
             pitch=abs(rng.normal(0, 0.6)), mirror=rng.uniform(0, 0.5), back_mm=rng.uniform(2, 10),
             front_mm=rng.uniform(4, 10), substrate=rng.uniform(0.05, 0.25), drop=rng.uniform(0.03, 0.12),
             shear=rng.normal(0, 0.02), stretch=math.exp(rng.normal(0, 0.02)), gamma=rng.choice([1.0, 2.2]),
             jpeg=int(rng.choice([0, 90, 75])))
    if rng.random() < 0.4:
        p.update(haze=rng.uniform(0.1, 0.45), haze_h=rng.uniform(0.04, 0.12))
    if rng.random() < 0.4:
        p.update(rim=rng.uniform(0.08, 0.35), rim_open=rng.random() < 0.3)
    if rng.random() < 0.3:
        p.update(edge_rough_px=rng.uniform(0.3, 1.2), edge_rough_length_px=rng.uniform(5, 25))
    if rng.random() < 0.3:
        p.update(dust=int(rng.integers(1, 8)), dust_px=rng.uniform(1, 4))
    return Scene(**p)


@dataclass(frozen=True)
class Case:
    """One image of a set, seeded by the set's name and its own, so that it does not depend on which others are run."""

    seed_name: str
    group: str
    condition: str
    severity: int
    angle: int  # nominal; the drop's angle is drawn within 4 degrees of it
    repeat: int

    @property
    def name(self) -> str:
        return f"{self.condition}/{self.severity}/{self.angle}/{self.repeat}"

    @property
    def seed(self) -> int:
        return zlib.crc32(f"{self.seed_name}/{self.name}".encode())


def make_cases(seed_name: str, reps: int, conditions: list[str] | None = None) -> list[Case]:
    """The images of a set. The clean and the mixed scenes come three times as often, the large images only once."""
    cases = []
    for group, members in SCENES.items():
        for condition in (c for c in members if not conditions or c in conditions):
            angles, repeats = ANGLES, reps * (3 if condition in ("clean", "mixed_mild") else 1)
            if condition == "large_image":
                angles, repeats = LARGE_IMAGE_ANGLES, 1
            cases += [Case(seed_name, group, condition, severity, angle, repeat)
                      for severity in range(len(members[condition])) for angle in angles for repeat in range(repeats)]
    return cases


def realise(case: Case) -> tuple[NDArray[np.uint8], Stage, float, float]:
    """The image of a case, the stage with its exact angles, its scale in px/mm and the drop's volume in uL."""
    rng = np.random.default_rng(case.seed)
    angle = float(np.clip(case.angle + rng.uniform(-4, 4), 8, 176))
    volume = math.exp(rng.uniform(0, math.log(20)))
    scene = Scene(**SCENES[case.group][case.condition][case.severity])
    radius, height, _ = drop_shape(angle, volume, 800)
    if scene.width_px is None:
        scale = min(rng.uniform(260, 460) / (2 * radius.max()), 340 / height[-1])
    else:
        scale = min(scene.width_px / (2 * radius.max()), 0.58 * scene.size[0] / height[-1])
    if case.condition in ("look_down", "look_down_soft") and case.seed_name != "explore":
        scene = replace(scene, substrate=rng.uniform(0.04, 0.2))  # how well the drop's base shows on the top varies
    if case.condition == "mixed_mild":
        scene = mild_mix(rng)
    if case.condition in ("asym_shear", "roll") and rng.random() < 0.5:
        scene = replace(scene, shear=-scene.shear, roll=-scene.roll)
    return *render(angle, volume, scale, scene, case.seed + 1), scale, volume


def measure_case(case: Case) -> list[dict]:
    """The CSV rows of one image: both sides, without and with the scale. The angles of a refused side are None."""
    image, stage, scale, volume = realise(case)
    parameters = " ".join(f"{k}={v}" for k, v in SCENES[case.group][case.condition][case.severity].items())
    rows = []
    for mode in MODES:
        result, failure = None, ""
        try:
            result = measure(image, scale_px_per_mm=scale if mode == "with scale" else None)
        except MeasurementError as exc:
            failure = str(exc)
        except Exception as exc:
            failure = f"crashed: {type(exc).__name__}: {exc}"
        for side, exact in (("left", stage.left_deg), ("right", stage.right_deg)):
            fit = getattr(result, side, None)
            rows.append({
                "seed_name": case.seed_name, "image": case.name, "group": case.group, "condition": case.condition,
                "parameters": parameters, "volume_ul": round(volume, 4), "px_per_mm": round(scale, 4),
                "width_px": round(stage.width, 1), "mode": mode, "side": side, "exact_deg": round(exact, 4),
                "angle_deg": round(fit.angle_deg, 4) if fit else None,
                "error_deg": round(fit.angle_deg - exact, 4) if fit else None,
                "uncertainty_deg": round(fit.uncertainty_deg, 4) if fit else None,
                "warnings": ";".join(result.warnings) if result else "",
                "failure": failure or ("" if fit else "this side could not be measured")})
    return rows


HEADINGS = ("scenes", "images", "refused", "MAE", "bias", "P95", "off by > 3 / 5 / 10", "without a warning",
            "share off by > 5 without a warning (95 % interval)", "false alarms", "within 1x / 2x uncertainty")


def table_line(name: str, rows: list[dict]) -> str:
    """One line of the table, from the rows of one mode. MAE, bias, P95 and the shares within the uncertainty count
    sides; the rest counts images, each as far off as its worse side. Shares of errors are of the measured images, and
    a false alarm is a warning on an image that is right within 2 degrees."""
    images, sides = {r["image"] for r in rows}, [r for r in rows if r["error_deg"] is not None]
    if not sides:
        return f"| {name} | {len(images)} | 100% |" + " |" * (len(HEADINGS) - 3)
    error, stated = np.array([(r["error_deg"], r["uncertainty_deg"]) for r in sides]).T
    size = np.abs(error)
    worst: dict[str, float] = {}
    for r, e in zip(sides, size, strict=True):
        worst[r["image"]] = max(worst.get(r["image"], 0.0), e)
    warned = {r["image"] for r in sides if r["warnings"]}
    right = {i for i, e in worst.items() if e < 2}
    off = [{i for i, e in worst.items() if e > limit} for limit in (3, 5, 10)]
    silent = [len(images_off - warned) for images_off in off]
    low, high = stats.binomtest(silent[1], len(worst)).proportion_ci(method="wilson")
    cells = (name, len(images), f"{1 - len(worst) / len(images):.0%}", f"{size.mean():.1f}", f"{error.mean():+.1f}",
             f"{np.percentile(size, 95):.1f}", " / ".join(str(len(i)) for i in off), " / ".join(map(str, silent)),
             f"{silent[1] / len(worst):.1%} ({low:.1%} to {high:.1%})", f"{len(right & warned)} of {len(right)}",
             f"{np.mean(size <= stated):.0%} / {np.mean(size <= 2 * stated):.0%}")
    return "| " + " | ".join(map(str, cells)) + " |"


def report(rows: list[dict]) -> str:
    """The table of one mode with its totals, then how many images were refused for which reason: the first clause of
    dropangle's message, with N for every number in it."""
    lines = ["| " + " | ".join(HEADINGS) + " |", "|" + "---|" * len(HEADINGS)]
    lines += [table_line(group, part) for group in SCENES if (part := [r for r in rows if r["group"] == group])]
    lines.append(table_line("all", rows))
    level = [r for r in rows if r["group"] not in CAMERA_GROUPS]
    if 0 < len(level) < len(rows):
        lines.append(table_line("all but hidden by front edge and look down", level))
    measured = {r["image"] for r in rows if r["error_deg"] is not None}
    refused = {r["image"]: re.sub(r"\d+(\.\d+)?", "N", re.split(r"; | \(", r["failure"])[0])
               for r in rows if r["image"] not in measured}
    lines.append(f"\nRefused: {len(refused)} of {len({r['image'] for r in rows})} images")
    lines += [f"- {count}: {reason}" for reason, count in Counter(refused.values()).most_common()]
    return "\n".join(lines)


def check() -> bool:
    """Test the drop shapes and the renderer against identities, tools/synth.py and points on the drop's surface."""
    results: list[tuple[str, float, float]] = []  # what, its value, the largest value allowed
    shapes = []
    for angle, volume in product((10, 45, 90, 120, 150, 175), (1, 5, 20)):
        r, h, b = drop_shape(angle, volume)
        pressure = math.pi * r[0] ** 2 * (2 * CAPILLARY_MM**2 / b + h[-1])
        tension = 2 * math.pi * r[0] * math.sin(math.radians(angle)) * CAPILLARY_MM**2
        other = synth.young_laplace((b / CAPILLARY_MM) ** 2, angle)
        shapes.append([(pressure - tension) / volume, other.x_contact * b / r[0], other.z_contact * b / h[-1],
                       other.volume * b**3 / volume])
    for what, value in zip(("force balance", "base radius against tools/synth.py", "height against tools/synth.py",
                            "volume against tools/synth.py"), np.abs(np.array(shapes) - 1).max(axis=0), strict=True):
        results.append((f"drop shape, {what}, relative", value, 1e-8))

    for angle, volume in ((20, 5), (60, 3), (90, 5), (120, 8), (150, 5), (170, 2)):
        scale = 340 / (2 * drop_shape(angle, volume)[0].max())
        image, stage = render(angle, volume, scale, Scene(vignetting=0.0, defocus_px=0.0, noise=0.0), 0)
        rows, cols = image.shape
        other, _ = synth.render(synth.Scene(
            angle, shape="young-laplace", width_px=340.0, scale_px_per_mm=scale, capillary_length_mm=CAPILLARY_MM,
            image_size=image.shape, axis_x_offset_px=stage.axis[0] - (cols - 1) / 2, vignetting=0.0,
            contact_y_frac=stage.axis[1] / (rows - 1), background=0.90, substrate=0.10, drop=0.06))
        a, b = (measure(ndimage.gaussian_filter(i, 1.0), scale_px_per_mm=scale).mean_deg for i in (image, other))
        results += [(f"image of {angle} degrees against tools/synth.py, gray levels",
                     np.abs(image.astype(int) - other).max(), 6),
                    (f"image of {angle} degrees against tools/synth.py, measured angle", abs(a - b), 0.05)]

    turn, around = np.linspace(1e-4, math.pi - 1e-4, 4000), np.linspace(0, 2 * math.pi, 721)
    for pitch in (0.5, 2.0, 6.0):
        ball, tilt = Outline(np.sin(turn), 1 - np.cos(turn), pitch), math.radians(pitch)
        results.append((f"sphere seen {pitch:g} degrees from above, distance from a circle in radii",
                        np.abs(np.hypot(ball.u, ball.high - math.cos(tilt)) - 1).max(), 2e-3))
        for angle in (60, 150):
            r, h, _ = drop_shape(angle, 5, 1000)
            outline = Outline(*drop_shape(angle, 5)[:2], pitch)
            u = np.abs(np.outer(r, np.cos(around)))
            v = h[:, None] * math.cos(tilt) + np.outer(r, np.sin(around)) * math.sin(tilt)
            outside = np.maximum(v - np.interp(u, outline.u, outline.high), np.interp(u, outline.u, outline.low) - v)
            results.append((f"drop of {angle} degrees seen {pitch:g} degrees from above, surface beyond the outline "
                            "in base radii", outside[u < 0.95 * r.max()].max() / r[0], 5e-3))
    for what, value, limit in results:
        print(f"{'ok    ' if value <= limit else 'FAILED'} {what}: {value:.1e} (at most {limit:g})")
    return all(value <= limit for _, value, limit in results)


def main(argv: list[str] | None = None) -> int:
    conditions = [c for members in SCENES.values() for c in members]
    parser = argparse.ArgumentParser(description="Measure rendered drops with known angles under difficult imaging.")
    parser.add_argument("--reps", type=int, default=1, help="images per condition, severity and angle (default 1)")
    parser.add_argument("--jobs", type=int, default=os.cpu_count(), help="worker processes (default: all cores)")
    parser.add_argument("--seed-name", default="release", help="name of the set of images, which seeds them "
                                                               "(default release)")
    parser.add_argument("--conditions", nargs="+", choices=conditions, metavar="NAME",
                        help=f"any of {', '.join(conditions)}; default all")
    parser.add_argument("--out", type=Path, default=ROOT / "out" / "stress", help="folder for the CSV file")
    parser.add_argument("--check", action="store_true", help="test the physics and the renderer, measure nothing")
    args = parser.parse_args(argv)
    if args.reps < 1 or args.jobs < 1:
        parser.error("--reps and --jobs must be 1 or more")
    if args.check:
        return 0 if check() else 1

    cases, rows = make_cases(args.seed_name, args.reps, args.conditions), []
    with ProcessPoolExecutor(args.jobs) as pool:
        for done, part in enumerate(pool.map(measure_case, cases, chunksize=2), start=1):
            rows += part
            if done % 100 == 0:
                print(f"{done} of {len(cases)} images", file=sys.stderr)
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / f"{args.seed_name}.csv"
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"dropangle {__version__} on {len(cases)} rendered images, set {args.seed_name!r}; angles in degrees")
    for mode in MODES:
        print(f"\n### {mode.capitalize()}\n\n" + report([r for r in rows if r["mode"] == mode]))
    print(f"\nwrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
