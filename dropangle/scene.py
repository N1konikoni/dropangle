"""What an image, or a region of one, shows: the bright background and the edge of the dark below it."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage as ndi
from skimage.filters import threshold_otsu

from .types import Baseline, MeasurementError

SMOOTHING_PX = 1.0
"""Gaussian smoothing before the iso-contour; results are insensitive between 0.5 and 2 px."""
MIN_CONTRAST = 0.1
"""Smallest accepted difference between the background and the drop gray levels."""
CUT_PX = 6.0
"""Anything dark that rises more than this above the rough substrate line is an object on the
substrate (the drop, dust, a frame corner); below it is substrate edge noise."""
TOE_PX = 2.5
"""The toe of a flank is its outermost point within this height of the rough substrate line."""
BACKGROUND_PART = 0.01
"""A bright region reaching the top border is background when it covers this fraction of the image."""
MAX_TILT_DEG = 15.0
MERGED_MIN_STEP = 0.15
MERGED_GAP_PX = 4.0
"""A bright reflection or mirror substrate below the edge joins the background at the iso-level,
and the column edges then lie where the reflection fades, or nowhere. The real edge is then the
largest downward step inside the background, at least MERGED_MIN_STEP of the contrast between
the background and the iso-level. Columns whose step lies more than MERGED_GAP_PX above the
iso-level crossing, or whose background reaches the image bottom, are merged. When the rough line
through the merged columns' steps runs more than MERGED_GAP_PX above the rough line through the
iso-level crossings, with at least half its support, or the iso-level crossings give no line at
all, the steps are the column edges."""
EDGE_BANDS = ((-10, -4), (3, 10))
"""Rows above and below an edge, relative to it, whose median grays are "just above" and "just below"."""
STEP_TIE = 1e-9
"""Steps closer than this fraction of the contrast count as equal (see _step_within_background)."""


@dataclass(frozen=True, eq=False)
class Surroundings:
    """What the whole image says about a region of it (View.surroundings), to measure the region by, so that
    where the region is drawn does not move the result.

    level, dark  the iso level, halfway between the median gray of the background and that of the
                 darker pixels (the drop and the substrate), and the latter. Both medians depend on
                 how much of each an image shows: regions 80 px around the 48 benchmark drops read up
                 to 0.44 degrees off the whole image with their own levels, and up to 0.04 degrees with
                 the whole image's.
    bright       median gray of the background above that level.
    line         the rough substrate line of the whole image, None when it shows none. The edge
                 windows and the choice between a substrate edge and its reflection start from it, and
                 the fewer columns of a region can favour another line: with lines of their own, regions
                 80 px around 182 public photographs move 13 of them by 1 to 19 degrees.
    joined       whether the line runs through the steps inside the background, because a reflection
                 joins the background below the edge (see MERGED_GAP_PX).
    image        the image around the region, on the region's grid: the rows above it, SOFT_EDGE_ROWS
                 below it and half its width on each side of it, as far as the image goes.
    offset       the column and the row of image where the region starts.
    drop         first and last column (Drop.columns) in the region of the drop to measure there, when
                 find_drops has told it from what else the region shows; None to look for one drop.
    """

    level: float
    dark: float
    bright: float
    line: Baseline | None
    joined: bool
    image: NDArray[np.float64]
    offset: tuple[int, int] = (0, 0)
    drop: tuple[int, int] | None = None

    @cached_property
    def smooth(self) -> NDArray[np.float64]:
        """image, smoothed."""
        return ndi.gaussian_filter(self.image, SMOOTHING_PX)

    def above(self, width: int) -> NDArray[np.bool_]:
        """The dark pixels of the rows above a region of this width."""
        x0, y0 = self.offset
        return self.smooth[:y0, x0:x0 + width] < self.level

    def goes_on(self, shape: tuple[int, int]) -> set[str]:
        """The borders ("left", "right", "top", "bottom") of a region of this shape beyond which image
        has pixels: those that the region puts, not the image."""
        (x0, y0), (rows, cols) = self.offset, self.image.shape
        beyond = {"left": x0, "top": y0, "right": cols - x0 - shape[1], "bottom": rows - y0 - shape[0]}
        return {name for name, pixels in beyond.items() if pixels > 0}


@dataclass(frozen=True, eq=False)
class Scene:
    """The image as find_drops, find_silhouette and fit_baseline see it.

    smooth      Gaussian-smoothed image.
    level       iso-contour level.
    background  the bright background, see _background.
    edge_y      per column, subpixel y where the background ends going down (the top of the
                drop or substrate), nan where the column has no such crossing.
    merged_y    per column, the substrate edge where a reflection has joined the background
                below it (see MERGED_GAP_PX), nan elsewhere.
    line        rough substrate line as (slope, intercept) of y = slope * x + intercept.
    joined      whether edge_y holds the steps inside the background (see MERGED_GAP_PX).
    """

    smooth: NDArray[np.float64]
    level: float
    background: NDArray[np.bool_]
    edge_y: NDArray[np.float64]
    merged_y: NDArray[np.float64]
    line: tuple[float, float]
    joined: bool = False

    @property
    def substrate_y(self) -> NDArray[np.float64]:
        """Per column, the substrate edge where the column shows one: merged_y, else edge_y."""
        return np.where(np.isfinite(self.merged_y), self.merged_y, self.edge_y)

    def line_y(self, x: NDArray[np.float64]) -> NDArray[np.float64]:
        return self.line[0] * np.asarray(x, dtype=float) + self.line[1]

    def height(self, xy: NDArray[np.float64]) -> NDArray[np.float64]:
        """Height of image points above the rough substrate line, in pixels (vertical)."""
        return self.line_y(xy[:, 0]) - xy[:, 1]


class View:
    """The gray image that is measured, or a region of one with what the whole image says about it
    (around), and what the stages read from it, each worked out once."""

    def __init__(self, gray: NDArray[np.float64], around: Surroundings | None = None) -> None:
        self.gray = np.asarray(gray, dtype=float)
        self.around = around

    @cached_property
    def smooth(self) -> NDArray[np.float64]:
        return ndi.gaussian_filter(self.gray, SMOOTHING_PX)

    @cached_property
    def levels(self) -> tuple[float, float]:
        """The gray of the iso-contour and that of the dark: those of the whole image for a region."""
        return _iso_level(self.smooth) if self.around is None else (self.around.level, self.around.dark)

    @cached_property
    def scene(self) -> Scene:
        """The scene on the rough substrate line of the whole image, or on the one fitted to the column
        edges. Raises MeasurementError when there is none."""
        if self.around is not None and self.around.line is not None:
            return self._scene(_slope_intercept(self.around.line), self.around.joined)
        edge_y, merged_y = self._columns.edge_y, self._columns.merged_y
        line, merged_line = _try_rough_line(edge_y), _try_rough_line(merged_y)
        if line is None and merged_line is None:
            _rough_line(edge_y)
        joined = _reflection_joins_background(line, merged_line, len(edge_y))
        return self._scene((merged_line if joined else line)[:2], joined)

    def scene_on(self, line: Baseline) -> Scene:
        """The scene on a substrate line known beforehand."""
        return self._scene(_slope_intercept(line), False)

    def _scene(self, line: tuple[float, float], joined: bool) -> Scene:
        c = self._columns
        edge_y = np.where(np.isfinite(c.step_y), c.step_y, c.edge_y) if joined else c.edge_y
        return Scene(smooth=self.smooth, level=self.levels[0], background=c.background, edge_y=edge_y,
                     merged_y=c.merged_y, line=line, joined=joined)

    @cached_property
    def _columns(self) -> _Columns:
        smooth, level = self.smooth, self.levels[0]
        rows_total, width = smooth.shape
        background = _background(smooth >= level)
        rows = np.where(background, np.arange(rows_total)[:, None], -1).max(axis=0)
        edge_y = np.full(width, np.nan)
        ok = (rows >= 0) & (rows < rows_total - 1)
        cols = np.flatnonzero(ok)
        above = smooth[rows[ok], cols]
        below = smooth[rows[ok] + 1, cols]
        edge_y[ok] = rows[ok] + (above - level) / np.maximum(above - below, 1e-12)
        bright = float(np.median(smooth[background])) if self.around is None else self.around.bright
        step_y = _step_within_background(smooth, background, level, bright)
        merged = np.isfinite(step_y) & ((rows == rows_total - 1) | (edge_y - step_y > MERGED_GAP_PX))
        return _Columns(background, edge_y, step_y, np.where(merged, step_y, np.nan), bright)

    def surroundings(self) -> Surroundings:
        """What this image, taken as a whole one, says about its regions. Raises MeasurementError for a
        blank image or too little contrast."""
        level, dark = self.levels
        try:
            slope, intercept = self.scene.line
            line = Baseline(origin=np.array([0.0, intercept]), direction=np.array([1.0, slope]) / np.hypot(1.0, slope),
                            residual_px=float("nan"), side_gap_px=float("nan"))
            joined = self.scene.joined
        except MeasurementError:
            line, joined = None, False
        return Surroundings(level=level, dark=dark, bright=self._columns.bright, line=line, joined=joined,
                            image=self.gray)


@dataclass(frozen=True, eq=False)
class _Columns:
    """Per column, the row of the lower end of the background (edge_y) and of the largest step inside it
    (step_y; merged_y where it is the substrate edge), nan where there is none; background is their mask
    and bright its median gray."""

    background: NDArray[np.bool_]
    edge_y: NDArray[np.float64]
    step_y: NDArray[np.float64]
    merged_y: NDArray[np.float64]
    bright: float


def _iso_level(smooth: NDArray[np.float64]) -> tuple[float, float]:
    """(iso level, dark level): halfway between the background and the dark (drop and substrate) gray."""
    try:
        threshold = threshold_otsu(smooth)
    except ValueError:
        raise MeasurementError("no drop found: the image is blank") from None
    background = _largest_region(smooth >= threshold)
    bright = float(np.median(smooth[background]))
    dark_pixels = smooth[smooth < threshold]
    dark = float(np.median(dark_pixels)) if dark_pixels.size else bright
    if bright - dark < MIN_CONTRAST:
        raise MeasurementError(f"no drop found: the image has too little contrast (background {bright:.2f}, "
                               f"dark {dark:.2f} on a 0-1 scale); a backlit dark drop on a bright background is needed")
    return 0.5 * (bright + dark), dark


def _background(bright: NDArray[np.bool_]) -> NDArray[np.bool_]:
    """The largest bright region, joined by every other large bright region that reaches the top
    border (a needle down to the drop splits the background in two)."""
    labels, n = ndi.label(bright)
    if n == 0:
        return bright
    sizes = np.bincount(labels.ravel())
    sizes[0] = 0
    keep = {int(np.argmax(sizes))} | {k for k in np.unique(labels[0]) if sizes[k] >= BACKGROUND_PART * bright.size}
    return np.isin(labels, list(keep))


def _largest_region(mask: NDArray[np.bool_]) -> NDArray[np.bool_]:
    labels, n = ndi.label(mask)
    if n == 0:
        return mask
    sizes = np.bincount(labels.ravel())
    sizes[0] = 0
    return labels == int(np.argmax(sizes))


def _slope_intercept(baseline: Baseline) -> tuple[float, float]:
    """The baseline as (slope, intercept) of y = slope * x + intercept."""
    slope = float(baseline.direction[1] / baseline.direction[0])
    return slope, float(baseline.origin[1] - slope * baseline.origin[0])


def _reflection_joins_background(line: tuple[float, float, int] | None, merged_line: tuple[float, float, int] | None,
                                 width: int) -> bool:
    """Whether the merged columns' steps, not the iso-level crossings, trace the substrate edge."""
    if line is None:
        return True
    if merged_line is None or merged_line[2] < 0.5 * line[2]:
        return False
    ends = np.array([0.0, width - 1.0])
    return bool(np.max(np.polyval(line[:2], ends) - np.polyval(merged_line[:2], ends)) > MERGED_GAP_PX)


def _try_rough_line(edge_y: NDArray[np.float64]) -> tuple[float, float, int] | None:
    try:
        return _rough_line(edge_y)
    except MeasurementError:
        return None


def _rough_line(edge_y: NDArray[np.float64]) -> tuple[float, float, int]:
    """Substrate line from the column edges: (slope, intercept, number of edges on it), the line
    with most edges on it and few below it."""
    width = len(edge_y)
    x = np.flatnonzero(np.isfinite(edge_y) & (np.arange(width) >= 2) & (np.arange(width) <= width - 3)).astype(float)
    y = edge_y[x.astype(int)]
    if len(x) < max(20, 0.1 * width):
        raise MeasurementError("no substrate edge found: expected a dark substrate below the drop, "
                               "visible across the lower part of the image")
    rng = np.random.default_rng(0)
    i, j = rng.integers(0, len(x), size=(2, 600))
    keep = np.abs(x[j] - x[i]) >= width / 8
    i, j = i[keep], j[keep]
    slope = (y[j] - y[i]) / (x[j] - x[i])
    keep = np.abs(slope) <= np.tan(np.radians(MAX_TILT_DEG))
    i, j, slope = i[keep], j[keep], slope[keep]
    if len(slope) == 0:
        raise MeasurementError("no substrate edge found: the edge columns are too few or too close together")
    intercept = y[i] - slope * x[i]
    up = (slope[:, None] * x + intercept[:, None]) - y
    score = (np.abs(up) <= 2.0).sum(axis=1) - 0.5 * (up < -2.0).sum(axis=1)
    best = int(np.argmax(score))
    slope_best, intercept_best = slope[best], intercept[best]
    for _ in range(2):
        on = np.abs(slope_best * x + intercept_best - y) <= 2.0
        slope_best, intercept_best = np.polyfit(x[on], y[on], 1)
    if on.sum() < max(20, 0.1 * width):
        raise MeasurementError("no substrate edge found: expected a straight dark substrate edge below the drop")
    return float(slope_best), float(intercept_best), int(on.sum())


def _step_within_background(smooth: NDArray[np.float64], background: NDArray[np.bool_],
                            level: float, bright: float) -> NDArray[np.float64]:
    """Per column, the subpixel row of the largest downward step whose both sides are background,
    or nan where no step exceeds MERGED_MIN_STEP of the bright-to-level contrast. Of steps
    equal within STEP_TIE of the contrast, the lowest (nearest the substrate) is taken, so that
    rounding differences between machines do not pick another one."""
    step = np.full(smooth.shape, -np.inf)
    step[2:-2] = np.where(background[:-4] & background[4:], smooth[:-4] - smooth[4:], -np.inf)
    near_top = step >= step.max(axis=0) - STEP_TIE * (bright - level)
    rows = smooth.shape[0] - 1 - np.argmax(near_top[::-1], axis=0)
    cols = np.arange(smooth.shape[1])
    strong = step[rows, cols] >= MERGED_MIN_STEP * (bright - level)
    rows = np.clip(rows, 1, smooth.shape[0] - 3)
    descent = smooth[rows - 1, cols] - smooth[rows + 1, cols]
    before = smooth[rows - 2, cols] - smooth[rows, cols]
    after = smooth[rows, cols] - smooth[rows + 2, cols]
    curvature = before - 2.0 * descent + after
    offset = np.where(curvature < 0, 0.5 * (before - after) / np.where(curvature < 0, curvature, -1.0), 0.0)
    return np.where(strong, rows + np.clip(offset, -0.5, 0.5), np.nan)


def run_containing(mask: NDArray[np.bool_], index: int) -> NDArray[np.bool_]:
    """The contiguous run of True in mask that contains index."""
    labels, _ = ndi.label(mask)
    return labels == labels[index]
