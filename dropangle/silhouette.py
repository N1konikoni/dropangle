"""Finding the drop outline and the substrate line."""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage as ndi
from skimage import measure
from skimage.filters import threshold_otsu

from .types import Baseline, MeasurementError, Profile, Silhouette

FLAGS = {
    "baseline_from_gap_tips": "the baseline runs through the tips of the dim gaps under an overhanging drop, "
                              "not along the substrate edge beside it (a glow or band near the substrate); "
                              "the contact line is less certain",
    "baseline_from_mirror_plane": "the baseline is the mirror plane between the drop and a reflection as dark as "
                                  "the drop, not the substrate edge beside it",
    "soft_substrate_edge": "the substrate edge beside the drop fades over many more pixels than the drop's outline "
                           "near the substrate (light dimming towards the substrate, or a band); height_sd_px says by "
                           "how much the contact line may be off",
    "roi_cuts_substrate": "the region of interest cuts off part of the stretch of substrate beside the drop that the "
                          "baseline is fitted on, on one side or both, although the image goes on there",
    "larger_drop_cut": "a dark object larger than the drop measured is cut by the frame or the region of interest: "
                       "the angles are those of the smaller whole drop",
}
"""Flags that find_silhouette puts on Silhouette.flags, with what they mean."""

SMOOTHING_PX = 1.0
"""Gaussian smoothing before the iso-contour; results are insensitive between 0.5 and 2 px."""

MIN_CONTRAST = 0.1
"""Smallest accepted difference between the background and the drop gray levels."""
CUT_PX = 6.0
"""Anything dark that rises more than this above the rough substrate line is an object on the
substrate (the drop, dust, a frame corner); below it is substrate edge noise."""
MIN_DROP_HEIGHT_PX = 10.0
BACKGROUND_PART = 0.01
"""A bright region reaching the top border is background when it covers this fraction of the image."""
NEEDLE_MAX_FRACTION = 0.25
NEEDLE_MIN_ROWS = 10
"""A needle is seen against the background over at least this many rows."""
NEEDLE_EDGE_ROWS = 5
"""Rows next to the drop (or the needle tip) left out of the width."""
NEEDLE_SPREAD_PX = 2.0
"""A dark run from the top row down into the drop that is this much wider halfway down than on the top
row is the drop itself, its top cut off, not a needle: a needle's sides are parallel, or approach
each other towards its tip (none of the 97 needles on the public photographs and renders widens)."""
NEEDLE_MARGIN_PX = 2
"""Outline points this close to a needle are left out."""
SECOND_DROP_AREA = 0.1
"""Another object on the substrate with at least this fraction of the drop's area is a second drop. A
whole object with less than this fraction of the area of one that a border cuts is dust beside a cut
drop, not the drop to measure."""
SMALL_DROP_PX = 40
"""find_drops also lists a whole object this wide (more than CUT_PX above the substrate line), however
small it is beside the largest drop: rendered drops from 60 px wide on, alone in their image, read
within 1 degree. The dust on the public photographs is less than 20 px wide."""
JOINED_DIP = (6.0, 0.25)
"""Drops seen one in front of the other join into one dark object. find_drops parts it where its
top dips more than max(px, fraction * height of the lower peak) below the peaks on both sides,
both at least MIN_DROP_HEIGHT_PX high; a single drop's top rises to the apex and falls again."""
MAX_TILT_DEG = 15.0
OUTLINE_STEP_PX = 0.5
"""Arc-length spacing of the outline points."""
FOOT_MIN_PX = 8.0
FOOT_MAX_PX = 45.0
FOOT_MAX_FRACTION = 0.4
"""The foot top lies between FOOT_MIN_PX and the smaller of FOOT_MAX_PX and this fraction of H."""
FOOT_MIN_STEP_DEG = 10.0
"""The lower half of the foot must be at least this much flatter than the outline at its top."""
FOOT_KNEE_DEG = 3.0
"""The foot top is the lowest point whose tangent comes this close to the steepest one above it,
so that a long, nearly straight stretch above the foot does not move the top up."""
BASELINE_CLEAR = (10.0, 0.02)
BASELINE_SPAN = (40.0, 0.08)
"""Each side's substrate edge window starts max(px, fraction * base width) outside the toe and is
max(px, fraction * base width) long. When it holds no straight edge (under an overhanging drop
whose reflection fills the gap below it), the window starts outside the drop's widest point."""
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
REFLECTION_STEP = 0.2
"""The substrate edge gets its own level when the substrate just below it is brighter than the drop
just inside its outline by more than this fraction of the drop's contrast; the benchmark images
lie between 0.06 and 0.12, a mirror reflection of 0.3 or more above 0.3."""
MIRROR_MIN_PX = 2.0
MIRROR_MAX_PX = 60.0
MIRROR_TOLERANCE = 0.2
MIRROR_MIN_KINK_DEG = 15.0
"""A flank is mirrored about a height between MIRROR_MIN_PX and MIRROR_MAX_PX above its lowest
point when the outline below that height differs from the outline above it by less than
MIRROR_TOLERANCE of how far the outline moves away from it, and the outline there leans at least
MIRROR_MIN_KINK_DEG from the vertical, so that it has a corner (the equator of an overhanging
drop is mirror-symmetric too, but smooth)."""
WEDGE_LOW = 0.06
WEDGE_DEPTH_PX = 20
WEDGE_MIN_OVERHANG_PX = 3.0
WEDGE_MIN_DROP_PX = 4.0
"""Under an overhanging drop, a dim gap that the iso-level misses (WEDGE_LOW of the contrast
above the dark level, searched to WEDGE_DEPTH_PX below the rough substrate line) can run down to
the contact line. When both gaps close more than WEDGE_MIN_DROP_PX below the substrate edge line,
the baseline runs through their tips. The threshold lies above the 2 to 3 px by which so low a
level sits inside an ordinary blurred edge, so clean images keep the substrate edge line."""
WEDGE_ARM = (4.0, 15.0)
TAIL_POINTS = 10
"""Outline points at each end that show where the substrate tail lies."""
HEIGHT_SD = {"soft_edge": 2.0, "soft_edge_free_px": 4.0, "moved": 0.75, "gap_tips_only": 0.3}
"""Baseline.height_sd_px, at least 1 px: 0.3 of the drop height when the gap tips alone place the
line; 0.75 of the distance by which the gap tips or the mirror plane moved the line from the
substrate edge; otherwise 2 px per px by which the substrate edge fades more slowly than the drop's
outline (soft_edge_excess), beyond the first 4 px. Calibrated so that the true contact line lies
within 2 height_sd_px of the baseline in 95 % of 157 images with known lines: SOREC challenge
renders, paired photographs (the Cellamount baseline), and synthetic glow, mirror and reflection
renders. The 48 benchmark images keep 1 px."""
SOFT_EDGE_ROWS = 40
"""Rows around the baseline that hold what soft_edge_excess is read from: 30 px above and below it, and
the smoothing."""
TOE_PX = 2.5
"""The toe of a flank is its outermost point within this height of the rough substrate line."""
PROFILE_END_PX = 0.5
"""Walking down from the apex, a flank ends at the first point this close to the baseline, or
earlier, within FLAT_END_PX of it, where the outline stops descending and runs along the substrate."""
FLAT_END_PX = 3.0
STEP_TIE = 1e-9
"""Steps closer than this fraction of the contrast count as equal (see _step_within_background)."""


class _CutByRegion(MeasurementError):
    """A region of interest cuts a dark drop: not a sign of a light one (see find_silhouette)."""


@dataclass(frozen=True)
class Drop:
    """One drop on the substrate as find_drops sees it, in the pixels of the image searched.

    columns  first and last column of the drop: its part that rises more than CUT_PX above the
             rough substrate line, widened by its foot, the columns beside it where it still lies
             more than TOE_PX above that line. Two drops touch when no column lies between their
             columns: no substrate is seen between them.
    bbox     (x0, y0, x1, y1) of the part that rises more than CUT_PX.
    borders  the image borders that part touches ("left", "right", "top"): a drop cut by the frame,
             or joined to something that is. Empty for a whole drop.
    """

    columns: tuple[int, int]
    bbox: tuple[int, int, int, int]
    borders: tuple[str, ...] = ()


@dataclass(frozen=True)
class Surroundings:
    """What the whole image says about a region of it (surroundings), for find_silhouette, find_drops and
    fit_baseline to measure the region by, so that where the region is drawn does not move the result.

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

    def above(self, width: int) -> NDArray[np.bool_]:
        """The dark pixels of the rows above a region of this width."""
        x0, y0 = self.offset
        return _smooth(self.image, SMOOTHING_PX)[:y0, x0:x0 + width] < self.level

    def goes_on(self, shape: tuple[int, int]) -> set[str]:
        """The borders ("left", "right", "top", "bottom") of a region of this shape beyond which image
        has pixels: those that the region puts, not the image."""
        (x0, y0), (rows, cols) = self.offset, self.image.shape
        beyond = {"left": x0, "top": y0, "right": cols - x0 - shape[1], "bottom": rows - y0 - shape[0]}
        return {name for name, pixels in beyond.items() if pixels > 0}


@dataclass(frozen=True)
class _Scene:
    """What find_silhouette and fit_baseline both derive from the image.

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


def find_silhouette(gray: NDArray[np.float64], *, smoothing_px: float = SMOOTHING_PX,
                    around: Surroundings | None = None, substrate_line: Baseline | None = None) -> Silhouette:
    """The dark drop's outer outline against the bright background, subpixel.

    The background is the largest bright connected region, with any other large bright region
    reaching the top border; the iso-contour level is halfway between the background and the
    drop/substrate intensity. Bright spots inside the drop and reflections below the substrate
    edge are not part of the outline. A needle entering the drop from the top border is left
    out, so the outline then has a gap where the needle covers the apex.

    around          what the whole image says when gray is a region of it: its gray levels and its rough
                    substrate line replace gray's own, and the rows above gray tell a needle from the
                    top of a drop that the region cuts.
    substrate_line  a baseline known beforehand: it replaces the rough substrate line fitted to the
                    column edges, which then need not be found, and Silhouette.flags says nothing
                    about a baseline (none is fitted). When the drop cannot be found above it, because a band
                    darker than the iso level lies over it and joins the drop to the image borders
                    (a glow or shadow band above the contact line), the rough line fitted to the
                    column edges, the top of that band, is used instead, and the outline ends there.

    Raises MeasurementError when no drop is found, the drop touches the left, right or top
    image border, more than one drop-like object is present, the only whole object is smaller than
    SECOND_DROP_AREA of one that a border cuts, or the drop is light on a dark background.
    """
    try:
        return _silhouette(gray, smoothing_px, around, substrate_line)
    except MeasurementError as exc:
        if substrate_line is not None:
            try:
                found = _silhouette(gray, smoothing_px, around, None)
                return replace(found, flags=tuple(f for f in found.flags if f == "larger_drop_cut"))
            except MeasurementError:
                pass
        if isinstance(exc, _CutByRegion):
            raise
        try:
            _silhouette(1.0 - np.asarray(gray, dtype=float), smoothing_px, None, substrate_line)
        except MeasurementError:
            raise exc from None
        raise MeasurementError("the drop looks light on a dark background; dropangle needs a backlit image, "
                               "a dark drop in front of a bright background") from None


def surroundings(gray: NDArray[np.float64], *, smoothing_px: float = SMOOTHING_PX) -> Surroundings:
    """The gray levels and the rough substrate line that find_silhouette takes from an image, as the
    Surroundings of the image itself. Raises MeasurementError for a blank image or too little contrast."""
    smooth = _smooth(gray, smoothing_px)
    level, dark = _iso_level(smooth)
    try:
        scene = _scene(smooth, level)
        slope, intercept = scene.line
        line = Baseline(origin=np.array([0.0, intercept]), direction=np.array([1.0, slope]) / np.hypot(1.0, slope),
                        residual_px=float("nan"), side_gap_px=float("nan"))
        joined = scene.joined
    except MeasurementError:
        line, joined = None, False
    return Surroundings(level=level, dark=dark, bright=float(np.median(smooth[_background(smooth >= level)])),
                        line=line, joined=joined, image=gray)


def find_drops(gray: NDArray[np.float64], *, smoothing_px: float = SMOOTHING_PX,
               around: Surroundings | None = None, substrate_line: Baseline | None = None) -> list[Drop]:
    """Every drop on the substrate, whole or cut by the frame, from left to right.

    The scene is the one find_silhouette works on, with the same around and substrate_line: a drop
    is a dark object resting on the rough substrate line, at least MIN_DROP_HEIGHT_PX high, that has
    SECOND_DROP_AREA of the area of the largest whole one or, whole itself, is SMALL_DROP_PX wide
    (anything smaller is dust and is left out). An object whose top dips between two peaks is two
    drops seen one in front of the other (JOINED_DIP), which touch. A needle from the top border is
    not part of any drop, nor is the frame (_is_frame: a dark band down a side of the image, as in
    most of the benchmark photographs).

    Raises MeasurementError when there is no substrate edge, too little contrast or no drop.
    """
    smooth = _smooth(gray, smoothing_px)
    level = _iso_level(smooth)[0] if around is None else around.level
    scene = _scene(smooth, level, substrate_line, around)
    needle = _find_needle(scene, around)
    labels, objects = _objects(scene, needle)
    parts = [part for o in objects for part in _parts(scene, labels, o) if not _is_frame(part, scene, around)]
    whole = [p.area for p in parts if not p.borders]
    largest = max(whole or [p.area for p in parts], default=0)
    parts = sorted((p for p in parts if p.area >= SECOND_DROP_AREA * largest
                    or not p.borders and p.bbox[2] - p.bbox[0] + 1 >= SMALL_DROP_PX), key=lambda p: p.bbox[0])
    if not parts:
        raise MeasurementError("no drop found: nothing dark rises above the substrate edge")
    rows_total, width = smooth.shape
    line_y = scene.line_y(np.arange(width))
    footing = ~scene.background & (np.arange(rows_total)[:, None] < line_y - TOE_PX)
    if needle is not None:
        footing &= ~needle.mask
    feet, _ = ndi.label(footing, structure=np.ones((3, 3), dtype=bool))
    ours = np.isin(feet, np.unique(feet[np.isin(labels, [p.label for p in parts])]))
    present = ours.any(axis=0)
    top = line_y - np.argmax(ours, axis=0)
    ends = [[p.bbox[0], p.bbox[2]] for p in parts]
    outside = np.flatnonzero(~present)
    ends[0][0] = int(outside[outside < ends[0][0]].max(initial=-1)) + 1
    ends[-1][1] = int(outside[outside > ends[-1][1]].min(initial=width)) - 1
    for left, right in zip(ends, ends[1:], strict=False):
        free = outside[(outside > left[1]) & (outside < right[0])]
        if len(free):
            left[1], right[0] = int(free[0]) - 1, int(free[-1]) + 1
        elif right[0] > left[1] + 1:
            left[1] = left[1] + 1 + int(np.argmin(top[left[1] + 1:right[0]]))
            right[0] = left[1] + 1
    return [Drop(columns=(start, end), bbox=p.bbox, borders=p.borders) for p, (start, end) in zip(parts, ends,
                                                                                                    strict=True)]


def _parts(scene: _Scene, labels: NDArray[np.int32], obj: _Object) -> list[_Object]:
    """The object, or the drops it holds when its top dips between peaks (JOINED_DIP)."""
    x0, y0, x1, y1 = obj.bbox
    mine = labels[y0:y1 + 1, x0:x1 + 1] == obj.label
    height = scene.line_y(np.arange(x0, x1 + 1)) - (y0 + np.argmax(mine, axis=0))
    spans = _peak_spans(height)
    if len(spans) == 1:
        return [obj]
    width = labels.shape[1]
    parts = []
    for a, b in spans:
        part = mine[:, a:b + 1]
        rows = np.flatnonzero(part.any(axis=1))
        top_cols = np.flatnonzero(part[rows[0]])
        borders = tuple(name for name, touched in (("left", x0 + a == 0), ("right", x0 + b == width - 1),
                                                   ("top", y0 + rows[0] == 0)) if touched)
        parts.append(_Object(area=int(part.sum()), bbox=(x0 + a, y0 + int(rows[0]), x0 + b, y0 + int(rows[-1])),
                             top_xy=(x0 + a + int(top_cols.mean()), y0 + int(rows[0])), borders=borders,
                             label=obj.label))
    return parts


def _peak_spans(height: NDArray[np.float64]) -> list[tuple[int, int]]:
    """(first, last) index of each peak of a top profile, parted at the dips JOINED_DIP names."""
    lower = np.minimum(np.maximum.accumulate(height), np.maximum.accumulate(height[::-1])[::-1])
    deep = (lower - height > np.maximum(JOINED_DIP[0], JOINED_DIP[1] * lower)) & (lower >= MIN_DROP_HEIGHT_PX)
    if not deep.any():
        return [(0, len(height) - 1)]
    cut = int(np.flatnonzero(deep)[np.argmin(height[deep])])
    return [*_peak_spans(height[:cut + 1]), *((a + cut + 1, b + cut + 1) for a, b in _peak_spans(height[cut + 1:]))]


def _silhouette(gray: NDArray[np.float64], smoothing_px: float, around: Surroundings | None,
                substrate_line: Baseline | None) -> Silhouette:
    smooth = _smooth(gray, smoothing_px)
    level, dark = _iso_level(smooth) if around is None else (around.level, around.dark)
    scene = _scene(smooth, level, substrate_line, around)
    needle = _find_needle(scene, around)
    drop, cut = _find_drop(scene, needle, around)
    if around is not None and substrate_line is None:
        _check_room_below(scene, drop, around)
    outline = _drop_outline(scene, drop, dark, needle)
    height, width = gray.shape
    x0, y0, x1, _ = drop.bbox
    y1 = int(np.ceil(scene.line_y(np.array([x0, x1])).max()))
    silhouette = Silhouette(outline=outline, level=level, bbox=(x0, y0, x1, min(y1, height - 1)),
                            image_shape=(height, width), needle_width_px=None if needle is None else needle.width_px,
                            flags=("larger_drop_cut",) if cut is not None and cut.area > drop.area else ())
    if substrate_line is not None:
        return silhouette
    flags = silhouette.flags
    if around is not None and _cuts_windows(scene, outline, around):
        flags = ("roi_cuts_substrate", *flags)
    try:
        flags = _fit_baseline(gray, silhouette, around)[1] + flags
    except MeasurementError:
        pass
    return replace(silhouette, flags=flags)


def _check_room_below(scene: _Scene, drop: _Object, around: Surroundings) -> None:
    """Raise MeasurementError when a region ends so close below the substrate line, or above it, that the
    rows its edge is found by (EDGE_BANDS) are missing under the drop, although the image has them."""
    rows_total = scene.smooth.shape[0]
    room = rows_total - 1 - float(scene.line_y(np.array([drop.bbox[0], drop.bbox[2]])).max())
    if room < EDGE_BANDS[1][1] and "bottom" in around.goes_on(scene.smooth.shape):
        raise _CutByRegion(f"the region of interest ends {abs(room):.0f} px {'above' if room < 0 else 'below'} the "
                           f"substrate line; draw it at least {EDGE_BANDS[1][1]} px further down than the line")


def fit_baseline(gray: NDArray[np.float64], silhouette: Silhouette, *,
                 around: Surroundings | None = None) -> Baseline:
    """The substrate line, fitted robustly on short stretches of the substrate edge just outside
    each contact region (not across the full width, since the edge may rise towards the frame
    border), first per side, then combined with both sides weighted equally. around is what
    find_silhouette was given."""
    return _fit_baseline(gray, silhouette, around)[0]


def _fit_baseline(gray: NDArray[np.float64], silhouette: Silhouette,
                  around: Surroundings | None) -> tuple[Baseline, tuple[str, ...]]:
    """The baseline, with height_sd_px from the evidence (see HEIGHT_SD), and the flags (see FLAGS).
    The substrate edge is compared with the drop's outline as far out as the whole image shows it."""
    baseline, flags, shift = _place_baseline(gray, silhouette, around)
    drop_height = float(baseline.to_local(silhouette.outline)[:, 1].max())
    if shift is None:
        height_sd = HEIGHT_SD["gap_tips_only"] * drop_height
    elif shift:
        height_sd = HEIGHT_SD["moved"] * abs(shift)
    else:
        image, offset = (gray, (0, 0)) if around is None else (around.image, around.offset)
        excess = _soft_edge_excess(_smooth(image, SMOOTHING_PX), silhouette.outline + offset,
                                   replace(baseline, origin=baseline.origin + offset))
        height_sd = HEIGHT_SD["soft_edge"] * max(0.0, np.nan_to_num(excess) - HEIGHT_SD["soft_edge_free_px"])
        if height_sd > 0.0:
            flags += ("soft_substrate_edge",)
    return replace(baseline, height_sd_px=max(1.0, float(height_sd))), flags


def _cuts_windows(scene: _Scene, outline: NDArray[np.float64], around: Surroundings) -> bool:
    """Whether the region ends inside a window beside the drop (BASELINE_SPAN), counted from its widest
    point, although the image goes on there. Of the regions 40, 50, 60 and 80 px around the 48 benchmark
    drops and 181 public photographs, 39 moved an angle by more than 1 degree, up to 40, and all but
    one of them cut a window (that one moved by 0.3 of its uncertainty and has other warnings)."""
    toe_left, toe_right = _toes(outline, scene)
    outer_left, outer_right = _widest(outline, scene, toe_left, toe_right)
    room = {"left": outer_left, "right": scene.smooth.shape[1] - 1 - outer_right}
    reach = sum(_window_reach(toe_right - toe_left))
    return any(room[side] < reach for side in room.keys() & around.goes_on(scene.smooth.shape))


def _window_reach(drop_width: float) -> tuple[float, float]:
    """How far outside the toe a substrate edge window starts, and how long it is (px)."""
    return max(BASELINE_CLEAR[0], BASELINE_CLEAR[1] * drop_width), max(BASELINE_SPAN[0], BASELINE_SPAN[1] * drop_width)


def _place_baseline(gray: NDArray[np.float64], silhouette: Silhouette,
                    around: Surroundings | None) -> tuple[Baseline, tuple[str, ...], float | None]:
    """The baseline, its flags, and how far (px, along the normal) the gap tips or the mirror plane
    moved it from the substrate edge line: 0.0 when they did not, None when no edge line exists."""
    scene = _scene(_smooth(gray, SMOOTHING_PX), silhouette.level, around=around)
    toe_left, toe_right = _toes(silhouette.outline, scene)
    outer_left, outer_right = _widest(silhouette.outline, scene, toe_left, toe_right)
    clear, span = _window_reach(toe_right - toe_left)
    width = gray.shape[1]
    columns = np.arange(width, dtype=float)
    usable = (np.isfinite(scene.substrate_y) & (columns >= 3) & (columns <= width - 4)
              & (np.abs(scene.substrate_y - scene.line_y(columns)) <= 4.0))
    other = np.flatnonzero(scene.line_y(columns) - np.nan_to_num(scene.edge_y, nan=-np.inf) > CUT_PX)
    left_end = other[other < outer_left - 2.0].max(initial=-1)
    right_end = other[other > outer_right + 2.0].min(initial=width)

    def window(lo: float, hi: float) -> NDArray[np.bool_]:
        return usable & (columns >= max(lo, left_end + 1)) & (columns <= min(hi, right_end - 1))

    near = [window(toe_left - clear - span, toe_left - clear), window(toe_right + clear, toe_right + clear + span)]
    far = [window(outer_left - clear - span, outer_left - clear),
           window(outer_right + clear, outer_right + clear + span)]
    edge_y = _substrate_edge(scene, silhouette.outline, np.logical_or.reduce(near + far))
    valid = np.isfinite(edge_y)
    sides = []
    for toe, *picks in zip((toe_left, toe_right), near, far, strict=True):
        lines = (_robust_line(columns[pick & valid], edge_y[pick & valid]) for pick in picks)
        line = next((found for found in lines if found is not None), None)
        sides.append(None if line is None else (toe, *line))
    found = [s for s in sides if s is not None]
    overhangs = min(toe_left - outer_left, outer_right - toe_right) >= WEDGE_MIN_OVERHANG_PX
    if not found:
        tips = _wedge_tips(scene, silhouette.outline, around) if overhangs else None
        if tips is None:
            raise MeasurementError("no straight substrate edge found beside the drop; the substrate must be visible "
                                   "on at least one side of the drop")
        direction = (tips[1] - tips[0]) / np.hypot(*(tips[1] - tips[0]))
        return Baseline(origin=tips.mean(axis=0), direction=direction, residual_px=float("nan"),
                        side_gap_px=float("nan")), ("baseline_from_gap_tips",), None
    x_centre = 0.5 * (toe_left + toe_right)
    if len(found) == 2:
        anchors = np.array([[toe, np.polyval(fit, toe)] for toe, _, _, fit in found])
        direction = anchors[1] - anchors[0]
        side_gap = abs(np.polyval(found[0][3], x_centre) - np.polyval(found[1][3], x_centre))
    else:
        _, _, _, fit = found[0]
        anchors = np.array([[x_centre, np.polyval(fit, x_centre)]])
        direction = np.array([1.0, fit[0]])
        side_gap = float("nan")
    direction = direction / np.hypot(*direction)
    edge = np.column_stack([np.concatenate([s[1] for s in found]), np.concatenate([s[2] for s in found])])
    origin = anchors.mean(axis=0)
    distance = (edge - origin) @ np.array([direction[1], -direction[0]])
    baseline = Baseline(origin=origin, direction=direction, residual_px=float(np.sqrt(np.mean(distance ** 2))),
                        side_gap_px=float(side_gap * abs(direction[0])))
    mirror = [_mirror_point(flank) for flank in _flanks(silhouette.outline, baseline).values()]
    if all(m is not None for m in mirror):
        anchors, flags = baseline.to_image(np.array(mirror)), ("baseline_from_mirror_plane",)
    else:
        tips = _wedge_tips(scene, silhouette.outline, around) if overhangs else None
        if tips is None or np.min(baseline.to_local(tips)[:, 1]) > -WEDGE_MIN_DROP_PX:
            return baseline, (), 0.0
        anchors, flags = tips, ("baseline_from_gap_tips",)
    direction = (anchors[1] - anchors[0]) / np.hypot(*(anchors[1] - anchors[0]))
    origin = anchors.mean(axis=0)
    distance = (edge - origin) @ np.array([direction[1], -direction[0]])
    moved = Baseline(origin=origin, direction=direction, residual_px=float(np.sqrt(np.mean(distance ** 2))),
                     side_gap_px=float("nan"))
    return moved, flags, float(baseline.to_local(origin[None])[0, 1])


def make_profile(silhouette: Silhouette, baseline: Baseline) -> Profile:
    """Split the outline at the apex into left and right flanks in baseline coordinates, drop
    points below the baseline, and find the top of the "foot" (the flatter fillet just above the
    contact line) on each side."""
    flanks = _flanks(silhouette.outline, baseline)
    for side, flank in flanks.items():
        if len(flank) < 2:
            raise MeasurementError(f"the drop outline does not rise above the substrate line on the {side} side")
    apex_h = float(max(flank[:, 1].max() for flank in flanks.values()))
    foot_h = {side: _foot_top(flank, side, apex_h) for side, flank in flanks.items()}
    left, right = (flank[np.argsort(flank[:, 1], kind="stable")] for flank in flanks.values())
    return Profile(baseline=baseline, left=left, right=right, apex_h=apex_h, foot_h=foot_h)


def _flanks(outline: NDArray[np.float64], baseline: Baseline) -> dict[str, NDArray[np.float64]]:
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
        apex = int(np.flatnonzero(_apex_run(h >= h[top] - 0.5, top)).mean().round())
        flanks = {"left": sh[: apex + 1], "right": sh[apex:][::-1]}
    floor = float(np.median(np.concatenate([h[:TAIL_POINTS], h[-TAIL_POINTS:]])))
    floor = floor if floor > FLAT_END_PX else 0.0
    return {side: flank[_flank_start(flank[:, 1] - floor):] for side, flank in flanks.items()}


def _soft_edge_excess(smooth: NDArray[np.float64], outline: NDArray[np.float64], baseline: Baseline) -> float:
    """How many more pixels the substrate edge beside the drop takes to fade from the background to
    the dark below it than the drop's own outline takes near the substrate (nan when either cannot
    be measured). Light dimming towards the substrate makes the first wide while the drop's outline
    stays sharp."""
    rows_total, width = smooth.shape
    local = baseline.to_local(outline)
    height = local[:, 1].max()
    tangent = np.gradient(outline, axis=0)
    normal = np.column_stack([tangent[:, 1], -tangent[:, 0]]) / np.maximum(np.hypot(*tangent.T), 1e-9)[:, None]
    low = np.flatnonzero((local[:, 1] >= max(6.0, 0.1 * height)) & (local[:, 1] <= 0.3 * height))[::4]
    steps = np.arange(-30, 31)
    inside = ndi.map_coordinates(smooth, (outline[low] + 3 * normal[low])[:, ::-1].T, order=1, mode="nearest")
    outside = ndi.map_coordinates(smooth, (outline[low] - 3 * normal[low])[:, ::-1].T, order=1, mode="nearest")
    normal[low] *= np.where(inside < outside, 1.0, -1.0)[:, None]
    drop = [ndi.map_coordinates(smooth, (outline[i] + np.outer(steps, normal[i]))[:, ::-1].T, order=1, mode="nearest")
            for i in low]
    s0, s1 = local[:, 0].min(), local[:, 0].max()
    span = s1 - s0
    beside = np.concatenate([np.arange(s0 - 0.5 * span, s0 - 15, 4), np.arange(s1 + 15, s1 + 0.5 * span, 4)])
    points = baseline.to_image(np.column_stack([beside, np.zeros_like(beside)]))
    points = points[(points[:, 0] >= 3) & (points[:, 0] <= width - 4)]
    substrate = [ndi.map_coordinates(smooth, np.vstack([p[1] + steps, np.full(len(steps), p[0])]), order=1,
                                     mode="nearest") for p in points]
    return _transition_width(substrate) - _transition_width(drop)


def _transition_width(profiles: list[NDArray[np.float64]]) -> float:
    """Median distance over which bright-to-dark profiles fall from 80 % to 20 % of their step; nan
    when none has a step."""
    widths = []
    for profile in profiles:
        top, bottom = profile[:8].max(), profile[-8:].min()
        if top - bottom < 0.05:
            continue
        upper = np.flatnonzero(profile < bottom + 0.8 * (top - bottom))
        lower = np.flatnonzero(profile < bottom + 0.2 * (top - bottom))
        if len(upper) and len(lower):
            widths.append(lower[0] - upper[0])
    return float(np.median(widths)) if widths else float("nan")


def _wedge_tips(scene: _Scene, outline: NDArray[np.float64],
                around: Surroundings | None) -> NDArray[np.float64] | None:
    """Image points (left, right) where the dim gap under an overhanging drop closes, or None.

    Under an overhang the background is often a dim glow that the iso-level counts as dark. The
    background is grown into connected pixels at least WEDGE_LOW of the contrast above the dark
    level, and the gap under each overhang is followed along that boundary to its innermost
    point, where the drop meets the substrate.
    """
    level, dark = _iso_level(scene.smooth) if around is None else (around.level, around.dark)
    bright = 2.0 * level - dark
    low = dark + WEDGE_LOW * (bright - dark)
    rows_total, width = scene.smooth.shape
    h = scene.height(outline)
    top = int(np.argmax(h))
    x0, x1 = int(outline[:, 0].min()), int(np.ceil(outline[:, 0].max()))
    r0 = max(int(outline[:, 1].min()) - 3, 0)
    r1 = min(int(np.ceil(scene.line_y(np.array([x0, x1])).max())) + WEDGE_DEPTH_PX, rows_total - 1)
    crop = scene.smooth[r0:r1 + 1, x0:x1 + 1]
    grown = ndi.binary_propagation(scene.background[r0:r1 + 1, x0:x1 + 1], mask=crop >= low)
    contours = [c[:, ::-1] + (x0, r0) for c in measure.find_contours(np.where(grown | (crop < low), crop, dark), low)]
    target = outline[top]
    if not contours:
        return None
    contour = min(contours, key=lambda c: np.min(np.hypot(*(c - target).T)))
    if contour[0, 0] > contour[-1, 0]:
        contour = contour[::-1]
    start = int(np.argmin(np.hypot(*(contour - target).T)))
    raised = scene.height(contour) > CUT_PX
    along = contour @ (np.array([1.0, scene.line[0]]) / np.hypot(1.0, scene.line[0]))
    tips = []
    for order, outward in ((np.arange(start, -1, -1), -1.0), (np.arange(start, len(contour)), 1.0)):
        equator = int(np.argmax(np.where(raised[order], outward * along[order], -np.inf)))
        below = order[equator:]
        inward = outward * (along[order[equator]] - along[below])
        if len(below) < 5 or inward.max() < WEDGE_MIN_OVERHANG_PX:
            return None
        tip = int(below[int(np.argmax(inward))])
        tips.append(_corner(contour, tip, -int(outward)))
    return np.array(tips)


def _corner(contour: NDArray[np.float64], tip: int, towards_drop: int) -> NDArray[np.float64]:
    """The corner a blurred gap rounds off at contour[tip]: where a line through the contour on the
    drop side of the tip meets a line through it on the substrate side (both between WEDGE_ARM
    px of arc length from the tip); the tip itself when they are nearly parallel."""
    arc = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(contour, axis=0).T))])
    distance = arc - arc[tip]
    arms = []
    for sign in (towards_drop, -towards_drop):
        pick = (sign * distance >= WEDGE_ARM[0]) & (sign * distance <= WEDGE_ARM[1])
        if pick.sum() < 4:
            return contour[tip]
        points = contour[pick]
        centre = points.mean(axis=0)
        arms.append((centre, np.linalg.svd(points - centre, full_matrices=False)[2][0]))
    (p, u), (q, v) = arms
    cross = u[0] * v[1] - u[1] * v[0]
    if abs(cross) < np.sin(np.radians(10.0)):
        return contour[tip]
    t = ((q - p)[0] * v[1] - (q - p)[1] * v[0]) / cross
    corner = p + t * u
    return corner if np.hypot(*(corner - contour[tip])) <= WEDGE_ARM[1] else contour[tip]


def _mirror_point(flank: NDArray[np.float64]) -> tuple[float, float] | None:
    """(s, h) where the bottom of the flank is mirrored: a reflection as dark as the drop joins it
    below the contact line, and the outline below that point retraces the outline above it."""
    if len(flank) < 10:
        return None
    h, s = flank[:, 1], flank[:, 0]
    order = np.argsort(h, kind="stable")
    h, s = h[order], s[order]
    best = None
    for plane in np.arange(h[0] + MIRROR_MIN_PX, min(h[0] + MIRROR_MAX_PX, h[-1] / 2), 0.25):
        d = np.arange(0.5, plane - h[0], 0.5)
        at = np.interp(plane, h, s)
        above, below = np.interp(plane + d, h, s), np.interp(plane - d, h, s)
        spread = np.sqrt(np.mean((above - at) ** 2))
        asymmetry = np.sqrt(np.mean((above - below) ** 2))
        slope = abs(np.interp(plane + 2.0, h, s) - at) / 2.0
        kinked = slope >= np.tan(np.radians(MIRROR_MIN_KINK_DEG))
        symmetric = spread >= 1.0 and asymmetry < MIRROR_TOLERANCE * spread
        if kinked and symmetric and (best is None or asymmetry / spread < best[0]):
            best = (asymmetry / spread, float(at), float(plane))
    return None if best is None else best[1:]


@dataclass(frozen=True)
class _Needle:
    """A dark rod entering from the top border.

    mask      pixels of the rod (widened by 1 px) where it is seen against the background, down
              to the row where the drop widens it or to its tip.
    width_px  subpixel width across the needle axis.
    in_drop   whether it reaches into the drop.
    """

    mask: NDArray[np.bool_]
    width_px: float
    in_drop: bool


@dataclass(frozen=True)
class _Object:
    """A dark object resting on the substrate: pixel area above the cut, bounding box (x0, y0, x1,
    y1), its topmost pixel, the image borders it touches and its label among the pixels above the
    cut (see _objects)."""

    area: int
    bbox: tuple[int, int, int, int]
    top_xy: tuple[int, int]
    borders: tuple[str, ...]
    label: int


def _smooth(gray: NDArray[np.float64], sigma: float) -> NDArray[np.float64]:
    gray = np.asarray(gray, dtype=float)
    return ndi.gaussian_filter(gray, sigma) if sigma > 0 else gray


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


def _scene(smooth: NDArray[np.float64], level: float, substrate_line: Baseline | None = None,
           around: Surroundings | None = None) -> _Scene:
    """The scene at this iso level. substrate_line, or else the line of around, is the rough substrate
    line where given, and no line is fitted."""
    rows_total, width = smooth.shape
    background = _background(smooth >= level)
    rows = np.where(background, np.arange(rows_total)[:, None], -1).max(axis=0)
    edge_y = np.full(width, np.nan)
    ok = (rows >= 0) & (rows < rows_total - 1)
    cols = np.flatnonzero(ok)
    above = smooth[rows[ok], cols]
    below = smooth[rows[ok] + 1, cols]
    edge_y[ok] = rows[ok] + (above - level) / np.maximum(above - below, 1e-12)
    bright = float(np.median(smooth[background])) if around is None else around.bright
    step_y = _step_within_background(smooth, background, level, bright)
    merged = np.isfinite(step_y) & ((rows == rows_total - 1) | (edge_y - step_y > MERGED_GAP_PX))
    if substrate_line is not None:
        line, joined = _slope_intercept(substrate_line), False
    elif around is not None and around.line is not None:
        line, joined = _slope_intercept(around.line), around.joined
    else:
        line, merged_line = _try_rough_line(edge_y), _try_rough_line(np.where(merged, step_y, np.nan))
        if line is None and merged_line is None:
            _rough_line(edge_y)
        joined = _reflection_joins_background(line, merged_line, width)
        line = (merged_line if joined else line)[:2]
    if joined:
        edge_y = np.where(np.isfinite(step_y), step_y, edge_y)
    return _Scene(smooth=smooth, level=level, background=background, edge_y=edge_y,
                  merged_y=np.where(merged, step_y, np.nan), line=line, joined=joined)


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


def _is_frame(obj: _Object, scene: _Scene, around: Surroundings | None) -> bool:
    """Whether the object is the dark frame down a side of the image, not a drop: it reaches both the
    top border and a side border. In a region, borders that only the region puts do not tell; there the
    column at the side border must stay dark up to the top of the image."""
    sides = [column for name, column in (("left", 0), ("right", -1)) if name in obj.borders]
    if "top" not in obj.borders or not sides:
        return False
    if around is None or "top" not in around.goes_on(scene.smooth.shape):
        return True
    above = around.above(scene.smooth.shape[1])
    return any(bool(above[:, column].all()) for column in sides)


def _find_drop(scene: _Scene, needle: _Needle | None, around: Surroundings | None) -> tuple[_Object, _Object | None]:
    """The one whole drop, and the largest object other than the frame (_is_frame) that a border cuts,
    or the drop that around names, and None.
    A whole object that is dust beside the cut one (SECOND_DROP_AREA) is no drop. The error for a cut
    drop says whether the image or the region cuts it (a dark object at the left, right and top borders
    at once is the dark background of a light drop)."""
    objects = _objects(scene, needle)[1]
    inner = sorted((o for o in objects if not o.borders), key=lambda o: o.area, reverse=True)
    if around is not None and around.drop is not None:
        named = [o for o in inner if o.bbox[0] <= around.drop[1] and o.bbox[2] >= around.drop[0]]
        if named:
            return named[0], None
    beside = max((o for o in objects if o.borders and not _is_frame(o, scene, around)), key=lambda o: o.area,
                 default=None)
    if not inner or beside is not None and inner[0].area < SECOND_DROP_AREA * beside.area:
        cut = beside if inner else max((o for o in objects if o.borders), key=lambda o: o.area, default=None)
        if cut is None:
            raise MeasurementError("no drop found: nothing dark rises above the substrate edge")
        borders = " and ".join(cut.borders)
        if around is not None and around.goes_on(scene.smooth.shape) & set(cut.borders) and len(cut.borders) < 3:
            raise _CutByRegion(f"no complete drop found: the region of interest cuts the dark object on the "
                               f"substrate at its {borders} border; draw it around one whole drop and some "
                               f"substrate on both sides")
        raise MeasurementError(f"no complete drop found: the dark object on the substrate touches the "
                               f"{borders} image border (the drop is cut by the frame, or it "
                               f"touches another drop that is); frame the image so that one whole drop and some "
                               f"substrate on both sides are visible")
    drop = inner[0]
    others = [o for o in inner[1:] if o.area >= SECOND_DROP_AREA * drop.area]
    if others:
        where = ", ".join(f"x = {o.top_xy[0]}" for o in sorted([drop, *others], key=lambda o: o.bbox[0]))
        raise MeasurementError(f"found {1 + len(others)} drops on the substrate (at {where}); dropangle measures "
                               f"one drop per image: measure_drops (dropangle measure --all-drops) measures each "
                               f"of them, or crop the image to one drop")
    return drop, beside


def _objects(scene: _Scene, needle: _Needle | None) -> tuple[NDArray[np.int32], list[_Object]]:
    """The labels of the dark pixels more than CUT_PX above the rough substrate line (a needle left
    out), and the objects among them that rest on the line and rise at least MIN_DROP_HEIGHT_PX."""
    rows_total, width = scene.smooth.shape
    yy = np.arange(rows_total)[:, None]
    line_y = scene.line_y(np.arange(width))[None, :]
    raised = ~scene.background & (yy < line_y - CUT_PX)
    if needle is not None:
        raised &= ~needle.mask
    labels, n = ndi.label(raised, structure=np.ones((3, 3), dtype=bool))
    if n == 0:
        raise MeasurementError("no drop found: nothing dark rises above the substrate edge")
    on_substrate = set(np.unique(labels[raised & (yy >= line_y - CUT_PX - 1.0)]).tolist()) - {0}
    areas = np.bincount(labels.ravel())
    left, right, top = set(labels[:, 0].tolist()), set(labels[:, -1].tolist()), set(labels[0, :].tolist())
    objects = []
    for k, sl in enumerate(ndi.find_objects(labels), start=1):
        if k not in on_substrate:
            continue
        y_top = sl[0].start
        x_top = sl[1].start + int(np.flatnonzero(labels[y_top, sl[1]] == k).mean())
        if scene.line_y(np.array([x_top]))[0] - y_top < MIN_DROP_HEIGHT_PX:
            continue
        borders = tuple(name for name, touched in (("left", left), ("right", right), ("top", top)) if k in touched)
        objects.append(_Object(area=int(areas[k]), bbox=(sl[1].start, sl[0].start, sl[1].stop - 1, sl[0].stop - 1),
                               top_xy=(x_top, y_top), borders=borders, label=k))
    return labels, objects


def _drop_outline(scene: _Scene, drop: _Object, dark: float, needle: _Needle | None) -> NDArray[np.float64]:
    """Iso-contour around the drop with a short stretch of substrate edge beyond each contact region.
    Where a needle enters the drop, the outline has a gap."""
    rows_total, width = scene.smooth.shape
    x0, y0, x1, _ = drop.bbox
    tail = int(max(30.0, 0.15 * (x1 - x0)))
    c0, c1 = max(x0 - tail, 0), min(x1 + tail, width - 1)
    r0 = max(y0 - 3, 0)
    r1 = min(int(np.ceil(scene.line_y(np.array([c0, c1])).max())) + 4, rows_total - 1)
    crop = scene.smooth[r0:r1 + 1, c0:c1 + 1]
    keep = scene.background[r0:r1 + 1, c0:c1 + 1] | (crop < scene.level)
    crop = np.where(keep, crop, dark)
    if needle is not None:
        crop = np.where(needle.mask[r0:r1 + 1, c0:c1 + 1], 1.0, crop)
    contours = [c[:, ::-1] + (c0, r0) for c in measure.find_contours(crop, scene.level)]
    target = np.array(drop.top_xy, dtype=float)
    contour = min(contours, key=lambda c: np.min(np.hypot(*(c - target).T)))
    if contour[0, 0] > contour[-1, 0]:
        contour = contour[::-1]
    raised = scene.height(contour) > CUT_PX
    start = int(np.argmin(np.hypot(*(contour - target).T)))
    run = _apex_run(raised, start)
    first, last = np.flatnonzero(run)[[0, -1]]
    while first > 0 and not raised[first - 1]:
        first -= 1
    while last < len(contour) - 1 and not raised[last + 1]:
        last += 1
    contour = contour[first:last + 1]
    if needle is None:
        return _resample(contour, OUTLINE_STEP_PX)
    near = ndi.binary_dilation(needle.mask, iterations=NEEDLE_MARGIN_PX)
    rows = np.clip(np.round(contour[:, 1]).astype(int), 0, rows_total - 1)
    cols = np.clip(np.round(contour[:, 0]).astype(int), 0, width - 1)
    labels, n = ndi.label(~near[rows, cols])
    pieces = [contour[labels == k] for k in range(1, n + 1) if (labels == k).sum() >= 2]
    return np.vstack([_resample(piece, OUTLINE_STEP_PX) for piece in pieces])


def _find_needle(scene: _Scene, around: Surroundings | None) -> _Needle | None:
    """The widest dark run on the top row that does not touch the left or right border, followed
    down while its width stays the same; None when there is none, or when the run is a drop cut by
    the top border: it widens from there down (NEEDLE_SPREAD_PX), or the rows above a region
    (around) show it narrowing."""
    rows_total, width = scene.smooth.shape
    dark = ~scene.background
    labels, n = ndi.label(dark[0])
    runs = [np.flatnonzero(labels == k) for k in range(1, n + 1)]
    runs = [r for r in runs if r[0] > 0 and r[-1] < width - 1 and len(r) <= NEEDLE_MAX_FRACTION * width]
    if not runs:
        return None
    left, right = [], []
    lo, hi = max(runs, key=len)[[0, -1]]
    in_drop = False
    for y in range(rows_total):
        run = _dark_run(dark[y], lo, hi)
        if run is None:
            break
        a, b = run
        reference = np.median(np.subtract(right, left)) + 1 if left else hi - lo + 1
        widened = len(left) >= NEEDLE_MIN_ROWS // 2 and b - a + 1 > reference + max(4.0, 0.05 * reference)
        if widened or y >= scene.line_y(np.array([0.5 * (a + b)]))[0] - CUT_PX:
            in_drop = True
            break
        left.append(a)
        right.append(b)
        lo, hi = a, b
    if len(left) < NEEDLE_MIN_ROWS:
        return None
    if in_drop and (np.median(np.subtract(right, left)) - (right[0] - left[0]) > NEEDLE_SPREAD_PX
                    or around is not None and _narrows_upwards(around.above(width), left[0], right[0])):
        return None
    mask = np.zeros_like(dark)
    for y, (a, b) in enumerate(zip(left, right, strict=True)):
        mask[y, max(a - 1, 0):min(b + 2, width)] = True
    return _Needle(mask=mask, width_px=_needle_width(scene.smooth, np.array(left), np.array(right)), in_drop=in_drop)


def _narrows_upwards(above: NDArray[np.bool_], left: int, right: int) -> bool:
    """Whether the dark run left..right on the first row of a region narrows, or ends, in the rows
    above it: a drop does so towards its apex, while a needle runs on up to the image border."""
    narrowest = right - left + 1 - max(4.0, 0.05 * (right - left + 1))
    for dark in above[::-1]:
        run = _dark_run(dark, left, right)
        if run is None or run[1] - run[0] + 1 < narrowest:
            return True
        left, right = run
    return False


def _dark_run(dark: NDArray[np.bool_], left: int, right: int) -> tuple[int, int] | None:
    """First and last dark column of the run on this row that continues left..right of the next one,
    up to 2 px aside; bright gaps inside it are part of it. None when there is none."""
    start = max(left - 2, 0)
    cols = np.flatnonzero(dark[start:right + 3]) + start
    if len(cols) == 0:
        return None
    a, b = int(cols[0]), int(cols[-1])
    while b + 1 < len(dark) and dark[b + 1]:
        b += 1
    while a > 0 and dark[a - 1]:
        a -= 1
    return a, b


def _needle_width(smooth: NDArray[np.float64], left: NDArray[np.int64], right: NDArray[np.int64]) -> float:
    """Subpixel width of a needle across its axis, from rows left[y]..right[y] of dark pixels.

    Each edge is placed where the row crosses the level halfway between the background just
    outside the needle and the needle's core, measured in that row, so uneven light does not
    bias it. The lower half of the needle is used, without the rows next to the drop, and a line
    through each edge removes the effect of a tilted needle.
    """
    rows_total, width = smooth.shape
    rows = np.arange(len(left) // 2, max(len(left) - NEEDLE_EDGE_ROWS, len(left) // 2 + 2))
    rows = rows[(left[rows] >= 6) & (right[rows] <= width - 7)]
    if len(rows) < 2:
        return float(np.median(right - left + 1))
    edges = []
    for y in rows:
        a, b = left[y], right[y]
        outside = np.median(np.concatenate([smooth[y, a - 6:a - 2], smooth[y, b + 3:b + 7]]))
        core = np.median(smooth[y, a + (b - a) // 4:b - (b - a) // 4 + 1])
        level = 0.5 * (outside + core)
        edges.append((_crossing(smooth[y], a - 3, a + 2, level, falling=True),
                      _crossing(smooth[y], b - 2, b + 3, level, falling=False)))
    x_left, x_right = np.array(edges).T
    ok = np.isfinite(x_left) & np.isfinite(x_right)
    if ok.sum() < 2:
        return float(np.median(right - left + 1))
    slope = 0.5 * (np.polyfit(rows[ok], x_left[ok], 1)[0] + np.polyfit(rows[ok], x_right[ok], 1)[0])
    return float(np.mean(x_right[ok] - x_left[ok]) / np.hypot(1.0, slope))


def _crossing(profile: NDArray[np.float64], start: int, stop: int, level: float, *, falling: bool) -> float:
    """Subpixel position in profile[start..stop] where it first falls below (or rises to) level, or nan."""
    start, stop = max(start, 0), min(stop, len(profile) - 1)
    segment = profile[start:stop + 1] if falling else -profile[start:stop + 1]
    level = level if falling else -level
    found = np.flatnonzero((segment[:-1] >= level) & (segment[1:] < level))
    if len(found) == 0:
        return float("nan")
    k = found[0]
    return start + k + (segment[k] - level) / (segment[k] - segment[k + 1])


def _apex_run(mask: NDArray[np.bool_], index: int) -> NDArray[np.bool_]:
    """The contiguous run of True in mask that contains index."""
    labels, _ = ndi.label(mask)
    return labels == labels[index]


def _resample(points: NDArray[np.float64], step: float) -> NDArray[np.float64]:
    arc = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(points, axis=0).T))])
    t = np.linspace(0.0, arc[-1], max(int(round(arc[-1] / step)) + 1, 2))
    return np.column_stack([np.interp(t, arc, points[:, 0]), np.interp(t, arc, points[:, 1])])


def _toes(outline: NDArray[np.float64], scene: _Scene) -> tuple[float, float]:
    """x of the outermost outline points near the substrate on each side of the apex: where the
    flank (or the foot below it) meets the substrate edge."""
    h = scene.height(outline)
    top = int(np.argmax(h))
    left = np.flatnonzero(h[:top] <= TOE_PX)
    right = np.flatnonzero(h[top:] <= TOE_PX)
    x_left = outline[left[-1], 0] if len(left) else outline[0, 0]
    x_right = outline[top + right[0], 0] if len(right) else outline[-1, 0]
    return float(x_left), float(x_right)


def _widest(outline: NDArray[np.float64], scene: _Scene, toe_left: float, toe_right: float) -> tuple[float, float]:
    """x of the leftmost and rightmost outline points of the drop: its toes, or farther out where it
    overhangs them."""
    height = scene.height(outline)
    raised = _apex_run(height > TOE_PX, int(np.argmax(height)))
    return min(toe_left, float(outline[raised, 0].min())), max(toe_right, float(outline[raised, 0].max()))


def _substrate_edge(scene: _Scene, outline: NDArray[np.float64], columns: NDArray[np.bool_]) -> NDArray[np.float64]:
    """Subpixel substrate edge per column (nan outside `columns`).

    Where the substrate just below its edge is about as dark as the drop just inside its
    outline, the edge is the same iso-contour as the outline, so both boundaries are found
    alike. Where it is clearly brighter (a mirror reflection, a light substrate), that iso-level
    lies low inside the step, and the edge is the steepest descent from the background to the
    substrate instead.
    """
    x = np.flatnonzero(columns)
    edge_y = np.full_like(scene.edge_y, np.nan)
    edge_y[x] = scene.substrate_y[x]
    h = scene.height(outline)
    tangent = np.gradient(outline, axis=0)
    flat_top = (h > 0.5 * h.max()) & (np.abs(tangent[:, 1]) < np.tan(np.radians(30.0)) * np.abs(tangent[:, 0]))
    if len(x) == 0 or flat_top.sum() < 10:
        return edge_y
    top_x = np.round(outline[flat_top, 0]).astype(int)
    above = _band_gray(scene.smooth, x, edge_y[x], EDGE_BANDS[0])
    below = _band_gray(scene.smooth, x, edge_y[x], EDGE_BANDS[1])
    drop_below = _band_gray(scene.smooth, top_x, outline[flat_top, 1], EDGE_BANDS[1])
    if below - drop_below > REFLECTION_STEP * (above - drop_below):
        edge_y[x] = _steepest_descent(scene.smooth, x, edge_y[x])
    return edge_y


def _band_gray(smooth: NDArray[np.float64], x: NDArray[np.int64], y: NDArray[np.float64],
               band: tuple[int, int]) -> float:
    """Median gray of the pixels band[0]..band[1] rows below y (above for negative values) in columns x."""
    rows = np.floor(y).astype(int)[:, None] + np.arange(band[0], band[1] + 1)
    return float(np.median(smooth[np.clip(rows, 0, smooth.shape[0] - 1), x[:, None]]))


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


def _steepest_descent(smooth: NDArray[np.float64], x: NDArray[np.int64],
                      y: NDArray[np.float64]) -> NDArray[np.float64]:
    """Per column, the subpixel row of the steepest bright-to-dark descent within 5 px above and
    3 px below y."""
    rows = np.clip(np.floor(y).astype(int)[:, None] + np.arange(-5, 4), 0, smooth.shape[0] - 2)
    descent = smooth[rows, x[:, None]] - smooth[rows + 1, x[:, None]]
    k = np.clip(np.argmax(descent, axis=1), 1, rows.shape[1] - 2)
    i = np.arange(len(x))
    before, peak, after = descent[i, k - 1], descent[i, k], descent[i, k + 1]
    curvature = before - 2.0 * peak + after
    offset = np.where(curvature < 0, 0.5 * (before - after) / np.where(curvature < 0, curvature, -1.0), 0.0)
    return rows[i, k] + 0.5 + np.clip(offset, -0.5, 0.5)


def _robust_line(x: NDArray[np.float64], y: NDArray[np.float64], tolerance: float = 1.0,
                 min_points: int = 15) -> tuple[NDArray[np.float64], ...] | None:
    """(x, y, polynomial) of the inliers of the line through most of (x, y), or None when fewer than
    min_points fit."""
    n = len(x)
    if n < min_points:
        return None
    i = np.arange(n - n // 2)
    j = i + n // 2
    slope = (y[j] - y[i]) / np.where(x[j] == x[i], np.nan, x[j] - x[i])
    intercept = y[i] - slope * x[i]
    counts = np.nan_to_num(np.abs(slope[:, None] * x + intercept[:, None] - y) <= tolerance).sum(axis=1)
    best = int(np.argmax(counts))
    on = np.abs(slope[best] * x + intercept[best] - y) <= tolerance
    for _ in range(3):
        if on.sum() < min_points:
            return None
        fit = np.polyfit(x[on], y[on], 1)
        on = np.abs(np.polyval(fit, x) - y) <= tolerance
    return (x[on], y[on], fit) if on.sum() >= min_points else None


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
