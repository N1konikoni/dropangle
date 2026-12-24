"""The outline in baseline coordinates: two flanks, and the foot at the bottom of each."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from .scene import run_containing
from .silhouette import OUTLINE_STEP_PX
from .types import Baseline, MeasurementError, Profile, Silhouette

PROFILE_END_PX = 0.5
"""Walking down from the apex, a flank ends at the first point this close to the baseline, or
earlier, within FLAT_END_PX of it, where the outline stops descending and runs along the substrate."""
FLAT_END_PX = 3.0
TAIL_POINTS = 10
"""Outline points at each end that show where the substrate tail lies."""
FOOT_MIN_PX = 8.0
FOOT_MAX_PX = 45.0
FOOT_MAX_FRACTION = 0.4
"""The foot top lies between FOOT_MIN_PX and the smaller of FOOT_MAX_PX and this fraction of H."""
FOOT_MIN_STEP_DEG = 10.0
"""The lower half of the foot must be at least this much flatter than the outline at its top."""
FOOT_KNEE_DEG = 3.0
"""The foot top is the lowest point whose tangent comes this close to the steepest one above it,
so that a long, nearly straight stretch above the foot does not move the top up."""


def make_profile(silhouette: Silhouette, baseline: Baseline) -> Profile:
    """Split the outline at the apex into left and right flanks in baseline coordinates, drop
    points below the baseline, and find the top of the "foot" (the flatter fillet just above the
    contact line) on each side."""
    flanks = split_at_apex(silhouette.outline, baseline)
    for side, flank in flanks.items():
        if len(flank) < 2:
            raise MeasurementError(f"the drop outline does not rise above the substrate line on the {side} side")
    apex_h = float(max(flank[:, 1].max() for flank in flanks.values()))
    foot_h = {side: _foot_top(flank, side, apex_h) for side, flank in flanks.items()}
    left, right = (flank[np.argsort(flank[:, 1], kind="stable")] for flank in flanks.values())
    return Profile(baseline=baseline, left=left, right=right, apex_h=apex_h, foot_h=foot_h)


def split_at_apex(outline: NDArray[np.float64], baseline: Baseline) -> dict[str, NDArray[np.float64]]:
    """Left and right flank in baseline coordinates, each in outline order from its lowest point
    to the apex (or to the gap a needle leaves)."""
    sh = baseline.to_local(outline)
    h = sh[:, 1]
    gaps = np.flatnonzero(np.hypot(*np.diff(outline, axis=0).T) > 2.0 * OUTLINE_STEP_PX)
    if len(gaps):
        apex = int(gaps[np.argmax(h[gaps])])
        flanks = {"left": sh[: apex + 1], "right": sh[apex + 1:][::-1]}
    else:
        top = int(np.argmax(h))
        apex = int(np.flatnonzero(run_containing(h >= h[top] - 0.5, top)).mean().round())
        flanks = {"left": sh[: apex + 1], "right": sh[apex:][::-1]}
    floor = float(np.median(np.concatenate([h[:TAIL_POINTS], h[-TAIL_POINTS:]])))
    floor = floor if floor > FLAT_END_PX else 0.0
    return {side: flank[_flank_start(flank[:, 1] - floor):] for side, flank in flanks.items()}


def _flank_start(h: NDArray[np.float64]) -> int:
    """Index of the lowest flank point in h (ordered from the contact region to the apex)."""
    window = int(round(FLAT_END_PX / OUTLINE_STEP_PX))
    for i in range(len(h) - 1, 0, -1):
        if h[i] <= PROFILE_END_PX:
            return i + 1
        if h[i] < FLAT_END_PX and h[max(i - window, 0):i].min() >= h[i] - 0.1:
            return i
    return 0


def _foot_top(flank: NDArray[np.float64], side: str, apex_h: float) -> float | None:
    """Height of the top of a flatter fillet at the bottom of the flank, or None.

    The tangent angle along the flank rises through the foot and then falls slowly towards the
    apex; the foot top is where it first comes within FOOT_KNEE_DEG of its low maximum.
    """
    half = max(2, int(round(max(2.0, 0.02 * apex_h) / OUTLINE_STEP_PX)))
    if len(flank) <= 2 * half + 2:
        return None
    chord = flank[2 * half:] - flank[: -2 * half]
    ds = chord[:, 0] if side == "left" else -chord[:, 0]
    angle = np.degrees(np.arctan2(chord[:, 1], ds))
    h = flank[half: len(flank) - half, 1]
    search = np.flatnonzero((h >= 0.5 * FOOT_MIN_PX) & (h <= min(FOOT_MAX_PX, FOOT_MAX_FRACTION * apex_h)))
    if len(search) == 0:
        return None
    steepest = search[int(np.argmax(angle[search]))]
    top = int(np.flatnonzero(angle[: steepest + 1] >= angle[steepest] - FOOT_KNEE_DEG)[0])
    lower = h <= 0.5 * h[top]
    if h[top] < FOOT_MIN_PX or not lower.any() or angle[top] - np.median(angle[lower]) < FOOT_MIN_STEP_DEG:
        return None
    return float(h[top])
