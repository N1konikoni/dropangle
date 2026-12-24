"""Finding the drops on the substrate, and a needle above them."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage as ndi

from .scene import CUT_PX, TOE_PX, Scene, Surroundings, View
from .types import Baseline, MeasurementError

MIN_DROP_HEIGHT_PX = 10.0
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
NEEDLE_MAX_FRACTION = 0.25
NEEDLE_MIN_ROWS = 10
"""A needle is seen against the background over at least this many rows."""
NEEDLE_EDGE_ROWS = 5
"""Rows next to the drop (or the needle tip) left out of the width."""
NEEDLE_SPREAD_PX = 2.0
"""A dark run from the top row down into the drop that is this much wider halfway down than on the top
row is the drop itself, its top cut off, not a needle: a needle's sides are parallel, or approach
each other towards its tip (none of the 97 needles on the public photographs and renders widens)."""


class CutByRegion(MeasurementError):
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
class Needle:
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
class DarkObject:
    """A dark object resting on the substrate: pixel area above the cut, bounding box (x0, y0, x1,
    y1), its topmost pixel, the image borders it touches and its label among the pixels above the
    cut (see _objects)."""

    area: int
    bbox: tuple[int, int, int, int]
    top_xy: tuple[int, int]
    borders: tuple[str, ...]
    label: int


def find_drops(view: View, *, substrate_line: Baseline | None = None) -> list[Drop]:
    """Every drop on the substrate, whole or cut by the frame, from left to right.

    The scene is the one find_silhouette works on, with the same substrate_line: a drop
    is a dark object resting on the rough substrate line, at least MIN_DROP_HEIGHT_PX high, that has
    SECOND_DROP_AREA of the area of the largest whole one or, whole itself, is SMALL_DROP_PX wide
    (anything smaller is dust and is left out). An object whose top dips between two peaks is two
    drops seen one in front of the other (JOINED_DIP), which touch. A needle from the top border is
    not part of any drop, nor is the frame (_is_frame: a dark band down a side of the image, as in
    most of the benchmark photographs).

    Raises MeasurementError when there is no substrate edge, too little contrast or no drop.
    """
    scene, around = view.scene if substrate_line is None else view.scene_on(substrate_line), view.around
    needle = find_needle(scene, around)
    labels, objects = _objects(scene, needle)
    parts = [part for o in objects for part in _parts(scene, labels, o) if not _is_frame(part, scene, around)]
    whole = [p.area for p in parts if not p.borders]
    largest = max(whole or [p.area for p in parts], default=0)
    parts = sorted((p for p in parts if p.area >= SECOND_DROP_AREA * largest
                    or not p.borders and p.bbox[2] - p.bbox[0] + 1 >= SMALL_DROP_PX), key=lambda p: p.bbox[0])
    if not parts:
        raise MeasurementError("no drop found: nothing dark rises above the substrate edge")
    rows_total, width = scene.smooth.shape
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


def _parts(scene: Scene, labels: NDArray[np.int32], obj: DarkObject) -> list[DarkObject]:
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
        parts.append(DarkObject(area=int(part.sum()), bbox=(x0 + a, y0 + int(rows[0]), x0 + b, y0 + int(rows[-1])),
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


def find_drop(scene: Scene, needle: Needle | None, around: Surroundings | None) -> tuple[DarkObject, DarkObject | None]:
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
            raise CutByRegion(f"no complete drop found: the region of interest cuts the dark object on the "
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
        raise MeasurementError(f"found {1 + len(others)} drops on the substrate (at {where}); measure each of them "
                               f"with --all-drops (measure_drops in Python), or only one in a region of interest")
    return drop, beside


def _is_frame(obj: DarkObject, scene: Scene, around: Surroundings | None) -> bool:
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


def _objects(scene: Scene, needle: Needle | None) -> tuple[NDArray[np.int32], list[DarkObject]]:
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
        objects.append(DarkObject(area=int(areas[k]), bbox=(sl[1].start, sl[0].start, sl[1].stop - 1, sl[0].stop - 1),
                               top_xy=(x_top, y_top), borders=borders, label=k))
    return labels, objects


def find_needle(scene: Scene, around: Surroundings | None) -> Needle | None:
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
    return Needle(mask=mask, width_px=_needle_width(scene.smooth, np.array(left), np.array(right)), in_drop=in_drop)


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
