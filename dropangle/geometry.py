"""Physical size of a drop from its profile and a pixel scale, and the scale from a known volume."""

from __future__ import annotations

import math

import numpy as np
from numpy.typing import NDArray
from scipy.integrate import trapezoid

from .types import Profile


def drop_size(profile: Profile, scale_px_per_mm: float) -> tuple[float, float, float]:
    """(base width mm, apex height mm, volume uL)."""
    if not scale_px_per_mm > 0:
        raise ValueError(f"scale_px_per_mm must be positive, got {scale_px_per_mm}")
    base_px = _base_s(profile.right) - _base_s(profile.left)
    return (base_px / scale_px_per_mm, profile.apex_h / scale_px_per_mm,
            volume_px3(profile) / scale_px_per_mm**3)


def volume_px3(profile: Profile) -> float:
    """Volume of the drop in px^3: each flank revolved about the vertical through the apex, the
    two halves averaged."""
    left, right = profile.left, profile.right
    axis = 0.5 * (left[-1, 0] + right[-1, 0])
    return 0.5 * (_revolve(left, axis) + _revolve(right, axis))


def scale_from_volume(profile: Profile, volume_ul: float) -> float:
    """The pixel scale (px/mm) at which the drop's outline holds volume_ul microlitres."""
    if not volume_ul > 0:
        raise ValueError(f"volume_ul must be positive, got {volume_ul}")
    return (volume_px3(profile) / volume_ul) ** (1.0 / 3.0)


def _base_s(flank: NDArray[np.float64]) -> float:
    """s of the flank on the baseline (its lowest point when it stops just above)."""
    return float(np.interp(0.0, flank[:, 1], flank[:, 0]))


def _revolve(flank: NDArray[np.float64], axis: float) -> float:
    """Volume of the solid swept by the flank about the vertical s = axis, in px^3."""
    r2 = (flank[:, 0] - axis) ** 2
    h = flank[:, 1]
    return math.pi * (float(trapezoid(r2, h)) + float(r2[0]) * max(float(h[0]), 0.0))
