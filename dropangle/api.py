"""Measuring one image, or a batch of files and folders."""

from __future__ import annotations

import math
import os
import signal
import sys
import threading
from collections import Counter, deque
from collections.abc import Generator, Iterable, Mapping
from concurrent.futures import ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, replace
from itertools import islice
from multiprocessing import get_context, parent_process
from numbers import Integral
from pathlib import Path

import numpy as np
from numpy.typing import ArrayLike, NDArray

from .baseline import BASELINE_CLEAR, BASELINE_SPAN, HEIGHT_SD, SOFT_EDGE_ROWS, fit_baseline
from .drops import Drop, find_drops
from .fitting import fit_side, shape_gravity
from .geometry import drop_size, scale_from_volume
from .imageio import MIN_SIZE_PX, as_gray, downsample, image_step, read_folder, read_gray
from .overrides import Override, check_baseline, check_roi, match_overrides, read_overrides
from .profile import make_profile
from .scene import Surroundings, View
from .silhouette import find_silhouette
from .types import (
    LIQUIDS,
    METHOD_CHOICES,
    WATER,
    Baseline,
    BaselinePoints,
    Grid,
    Liquid,
    Measurement,
    MeasurementError,
    Method,
    MethodChoice,
    Profile,
    Roi,
    ScaleSource,
    SideResult,
    Silhouette,
)

PathLike = str | os.PathLike[str]

ASYMMETRY_DEG = 10.0
"""Left and right angles further apart than this flag the measurement "asymmetric"."""
NEAR_BORDER = 0.05
"""A contact point closer to the left or right image border than this fraction of the image
width flags "near_border": the substrate edge beside it is short and may bend towards the frame.
With a region of interest, both its borders and width and those of the image count."""
BASELINE_RESIDUAL_PX = 2.0
"""An RMS distance of the substrate edge points from the baseline above this flags
"baseline_residual". The benchmark images lie between 0.2 and 1.6 px."""
BASELINE_SIDE_GAP_PX = 10.0
"""Separate left and right baseline fits further apart than this at the drop centre flag
"baseline_sides_disagree". Half the benchmark images lie below 4 px, a tenth above 10 px."""
GRAVITY_UNCERTAIN_DEG = 2.0
"""Without a pixel scale, a side whose angle spreads by more than this (SD) over the capillary
lengths the outline allows is flagged "gravity_uncertain"."""
UNCERTAIN_DEG = 4.0
"""A side whose uncertainty exceeds this is flagged "uncertain", whatever the method: a doubtful
baseline (Baseline.height_sd_px) or a shape that leaves gravity open can each push it there."""
LARGE_FOOT_FRACTION = 0.24
"""A foot (the flatter fillet the outline makes just above the contact line) taller than this fraction
of the drop height flags "large_foot": the angle is extrapolated from above it and can be far from the
slope of the outline at the contact line, and whether the foot is optical or physical cannot be told
from the image. The 48 benchmark images, whose feet are optical, reach 0.217."""
TALLEST_DROP = 2.2
"""A drop that comes out taller than this many capillary lengths of its liquid (6 mm for water) is flagged
"size_impossible": the scale, the volume or the needle width is wrong. No sessile drop is taller than 2.11,
whatever its volume and contact angle, by the Young-Laplace equation."""
ONE_SIDE = "baseline_one_side"
"""measure flags a measurement "baseline_one_side" when a straight substrate edge was found on one side
of the drop only (Baseline.side_gap_px is nan): the line, and its tilt, are carried across the drop
from there, so the angles, the one on the other side above all, can be off by more than their
uncertainty."""
NEAR_NEIGHBOUR = "near_neighbour"
"""measure_drops flags a drop "near_neighbour" besides "baseline_one_side" (ONE_SIDE) when a neighbour's
foot lies closer to its own than the stretch of substrate its baseline is fitted on, so that the
neighbour is why. With a copy of its own drop pasted beside the drop of a photograph (the 48 benchmark
images and 76 of Haze, circle), 40 px or more of free substrate between the feet leave the angles
within 0.7 degrees of the drop alone, 52 px or more within 0.2; with 16 and 28 px they move by up to
11 degrees, and every side that moves by more than its uncertainty is flagged. A given baseline
(measure's baseline) avoids this. Where no substrate is seen between two drops at all, both fail as
touching."""
SCALE_SPREAD = 0.03
"""One image has one pixel scale. measure_drops takes volume_ul as the volume of each drop, and flags
every drop of the image "scales_disagree" when the scales that follow from it differ by more than this
fraction: the drops do not all have that volume, and sizes, and angles that gravity acts on, are
off. A scale 5 % off moves a rendered 24 uL drop of 110 degrees by 0.8 degrees and a 30 uL drop of 140
degrees by 1.7; 3 % is what volumes 5 % off in opposite directions give."""
ROI_MOVES_BASELINE = "roi_moves_baseline"
"""measure flags a region of interest "roi_moves_baseline" when the drop cannot be measured there by
the substrate line of the whole image, and is measured by one that only the region shows: without
the region the result would differ, or there would be none."""
ONE_LINE_FLAGS = frozenset({"baseline_given", "baseline_from_gap_tips", "baseline_from_mirror_plane"})
"""Notes on a baseline that is not the substrate edge line, so whose side_gap_px is nan whether or
not the substrate was seen on both sides."""
GIVEN_BASELINE_SD = HEIGHT_SD["moved"]
"""A given baseline's height_sd_px is 1, or this fraction of the height above it at which the outline
ends on either side when that is larger. Under a band darker than the iso level (a glow or shadow
above the contact line) the outline stops at the top of the band and the angle is extrapolated
down to the line; the fraction is the one used when the gap tips move the line away from the
substrate edge seen. With their Cellamount baselines, every side of the 80 Paired photographs that
lies more than 5 degrees from SmartDrop's is then flagged "uncertain"."""


GIVEN_POINT_SD_PX = 1.0
"""Each point of a given baseline is taken to lie this far (SD) from the substrate line, so the line is
known best between the points and worse the farther a contact point lies outside them; height_sd_px is
at least its SD at the farther contact point. With points off by 1 px (SD) on 12 of the 48 benchmark
drops, from 12 px apart to 60 px beyond both contact points, 2 % of the circle's angles and 6 % of
auto's move by more than their uncertainty, those without a warning by 1.2 times it at most (44 times
with a height_sd_px of 1)."""
OFF_EDGE_PX = 4.0
OFF_EDGE_SDS = 2.0
"""The image itself is the check on a given baseline, where a baseline can be fitted to it. Up to
max(OFF_EDGE_PX, OFF_EDGE_SDS * height_sd_px) from that one at a contact point, with the larger
height_sd_px of the two lines, the given baseline's height_sd_px of 1 grows by the distance (in
quadrature), less what the fitted one is itself uncertain by beyond 1 px: either line may be the right
one. Farther away it is flagged "baseline_off_edge", and its uncertainty does not account for the
distance. With lines 1 to 6 px above or below the edge, every side of the 48 benchmark images then
lies within its uncertainty of the fitted line's angle or has a warning, and the sides of rendered
caps of 20 to 140 degrees without a warning are off by 1.08 times their uncertainty at most. Of the 80
Paired photographs with their Cellamount baselines, one is flagged."""


MAX_WORKERS = 61 if sys.platform == "win32" else 1000
"""The most processes that Python's process pool takes on Windows, and a number beyond use elsewhere."""
WORKER_LEAD = 2


@dataclass(frozen=True)
class Failure:
    """An image of a batch, or a drop of measure_drops, that could not be measured, and why."""

    source: str
    message: str


@dataclass(frozen=True)
class Options:
    """What measure is asked for, checked by check_options."""

    method: MethodChoice
    scale_px_per_mm: float | None
    volume_ul: float | None
    needle_mm: float | None
    liquid: Liquid


def check_options(method: str, scale_px_per_mm: float | None = None, volume_ul: float | None = None,
                  needle_mm: float | None = None, liquid: Liquid | str = WATER) -> Options:
    """The options, with a liquid given by its name in LIQUIDS looked up. Raises ValueError for an unknown
    method or liquid, a scale, volume or needle width that is not a positive number, more than one of
    them, or the young-laplace method without any of them."""
    if method not in METHOD_CHOICES:
        raise ValueError(f"unknown method {method!r}; choose one of {', '.join(METHOD_CHOICES)}")
    sources = (("the pixel scale", scale_px_per_mm, "px per mm"), ("the drop volume", volume_ul, "uL"),
               ("the needle width", needle_mm, "mm"))
    for name, value, unit in sources:
        if value is not None and not (math.isfinite(value) and value > 0):
            raise ValueError(f"{name} must be a positive number of {unit}, got {value}")
    given = [name for name, value, _ in sources if value is not None]
    if len(given) > 1:
        raise ValueError(f"give only one of the pixel scale, the drop volume and the needle width, "
                         f"not {' and '.join(given)}")
    if method == "young-laplace" and not given:
        raise ValueError("the young-laplace method needs the pixel scale in px per mm, the drop volume in uL or the "
                         "needle width in mm (scale_px_per_mm, volume_ul or needle_mm; --scale, --volume-ul or "
                         "--needle-mm on the command line); method auto works without them")
    if isinstance(liquid, str):
        if liquid not in LIQUIDS:
            raise ValueError(f"unknown liquid {liquid!r}; choose one of {', '.join(sorted(LIQUIDS))}, or give "
                             "Liquid(name, density in kg/m3, surface tension in N/m)")
        liquid = LIQUIDS[liquid]
    elif not isinstance(liquid, Liquid):
        raise ValueError(f"liquid must be a Liquid or a name in LIQUIDS, not {type(liquid).__name__}")
    return Options(method, scale_px_per_mm, volume_ul, needle_mm, liquid)


def measure(image: PathLike | ArrayLike, *, method: MethodChoice = "auto", scale_px_per_mm: float | None = None,
            volume_ul: float | None = None, needle_mm: float | None = None, liquid: Liquid | str = WATER,
            roi: Roi | None = None, baseline: BaselinePoints | None = None) -> Measurement:
    """Contact angles of the sessile drop in one image.

    image            a file path, or a gray or colour array (integer, or float in [0, 1]).
    method           "auto" (default): the young-laplace method. With one of scale_px_per_mm,
                     volume_ul or needle_mm, gravity follows from the scale and the liquid.
                     Without, the capillary length is fitted to the drop's own outline
                     (fitting.shape_gravity); the measurement is flagged "gravity_unknown", no
                     sizes are reported, each side's uncertainty includes how far the outline
                     leaves the angle open, and a side where that is large is flagged
                     "gravity_uncertain" (GRAVITY_UNCERTAIN_DEG).
                     "young-laplace" (needs one of the three), "circle" or "polynomial".
                     With any method, a side whose uncertainty exceeds UNCERTAIN_DEG is flagged
                     "uncertain".
    scale_px_per_mm  the pixel scale; or
    volume_ul        the drop volume in microlitres, from which the scale follows; or
    needle_mm        the outer width of the dispensing needle seen in the image.
                     With any of them the result also has base width, height and volume.
    liquid           density and surface tension for young-laplace: a name in LIQUIDS ("diiodomethane") or a
                     Liquid; water at 20 C by default.
    roi              (x0, y0, x1, y1): measure only this region of the image, in the image's own
                     pixels with x1 and y1 exclusive (overrides.check_roi). The drop must lie inside
                     with the substrate the baseline is fitted on: 80 px beside the drop on each
                     side, 15 % of its width for drops wider than 530 px, and 10 px below the
                     substrate line. The gray levels, the rough substrate line that the baseline
                     starts from and how sharp the substrate edge is come from the whole image
                     (scene.Surroundings), so that how tightly the region is drawn does not
                     move the result. When the drop cannot be measured by that line but by one that
                     only the region shows, the measurement is flagged "roi_moves_baseline"; when
                     the region cuts into the substrate the baseline is fitted on,
                     "roi_cuts_substrate". A region that cuts the drop, or ends at the substrate
                     line, fails. Measurement.roi records the region; contact points stay in the
                     file's pixels.
    baseline         ((xa, ya), (xb, yb)): two points on the substrate line in the image's own
                     pixels (overrides.check_baseline). The line through them replaces the fitted
                     baseline, and the rough substrate line the outline is cut at (see
                     silhouette.find_silhouette for a dark band above it), with a height_sd_px of 1
                     (working) pixel, more where the outline ends above the line (GIVEN_BASELINE_SD),
                     a contact point lies outside the two points (GIVEN_POINT_SD_PX) or the line lies
                     off the substrate edge seen (OFF_EDGE_PX); the measurement is noted
                     "baseline_given", and flagged "baseline_off_edge" when it lies well away from it.

    Measurement.method is the method used. When one side cannot be fitted, that side is None and
    the measurement is flagged "one_side_failed". An image larger than imageio.WORK_MAX_PX on a
    side (or a region larger than that) is measured on blocks of pixels (Measurement.image_step),
    and at full size when that fails. Raises MeasurementError when the image cannot be measured at
    all, also when it shows several drops (measure_drops measures each), the region does not fit
    inside the image or the given baseline does not cross the region measured, and ValueError for
    invalid options.
    """
    options = check_options(method, scale_px_per_mm, volume_ul, needle_mm, liquid)
    roi, baseline = check_roi(roi), check_baseline(baseline)
    gray, source = _read(image)
    return _measure_part(gray, source, options, roi, baseline)


def _measure_part(gray: NDArray[np.float64], source: str, options: Options, roi: Roi | None,
                  baseline: BaselinePoints | None, *, drop: tuple[int, int] | None = None) -> Measurement:
    """measure on the image read. drop: roi is the space between its neighbours of the drop on these
    columns of the file, so nothing but the gray levels is taken from the image beside it, other objects
    in it are dust, and it is not flagged for a baseline of its own."""
    part, views = _views(gray, roi, baseline)
    if drop is not None:
        views = views[-1:]
    error = None
    for own_line, whole in enumerate(views):
        for step in dict.fromkeys((image_step(part.shape), 1)):
            around = None if whole is None else _around(whole, gray, roi, step, drop=drop)
            try:
                m = _measure(View(downsample(part, step), around), step, source, options, roi, baseline)
            except MeasurementError as exc:
                error = error or exc
                continue
            by_frame = roi is not None and drop is None and _near_border(m, (0, 0, gray.shape[1], gray.shape[0]))
            notes = (*(("near_border",) if by_frame else ()), *((ROI_MOVES_BASELINE,) if own_line else ()))
            return replace(m, flags=tuple(dict.fromkeys((*m.flags, *notes)))) if notes else m
    raise error from None


def _read(image: PathLike | ArrayLike) -> tuple[NDArray[np.float64], str]:
    """The gray image, and its source: the file name, or "<array>"."""
    if isinstance(image, (str, os.PathLike)):
        return read_gray(image), Path(image).name
    return as_gray(np.asarray(image)), "<array>"


def measure_drops(image: PathLike | ArrayLike, *, method: MethodChoice = "auto",
                  scale_px_per_mm: float | None = None, volume_ul: float | None = None,
                  needle_mm: float | None = None, liquid: Liquid | str = WATER, roi: Roi | None = None,
                  baseline: BaselinePoints | None = None) -> list[Measurement | Failure]:
    """Contact angles of every drop on the substrate, one result per drop from left to right.

    Takes the image and the options of measure. The drops are found as drops.find_drops finds
    them, in the region of interest when one is given; each whole drop is then measured by
    measure on a region (Measurement.roi) of the rows measured and of the columns from its left
    neighbour's foot to its right neighbour's (drops.Drop.columns), or to the frame, with the
    gray levels of the whole image and the given baseline, if any, shared by all drops, and nothing
    else from outside the region, where the other drops lie. Sources are
    "name#1", "name#2", ... and Measurement.drop_index is 1, 2, ... volume_ul is the volume of each
    drop, not of all together; drops whose scales then differ are flagged (SCALE_SPREAD).

    A drop cut by the frame (by the region of interest when one is given), touching a neighbour
    with no substrate between them, or that measure cannot measure gives a Failure that says why.
    Each side's substrate line is fitted on the stretch of substrate baseline.BASELINE_CLEAR and
    BASELINE_SPAN place beside the contact point, which a neighbour can cut short: see
    NEAR_NEIGHBOUR for what follows, and a region of interest too, which flags the drop
    "roi_cuts_substrate" as in measure. near_border is judged against the frame, not the drop's
    region. With one drop (or none found) the result is that of measure, numbered 1; when measure
    raises, so does this, unless one drop was found, which then gets the Failure. Raises ValueError
    for invalid options.
    """
    options = check_options(method, scale_px_per_mm, volume_ul, needle_mm, liquid)
    roi, baseline = check_roi(roi), check_baseline(baseline)
    gray, name = _read(image)
    region = roi or (0, 0, gray.shape[1], gray.shape[0])
    try:
        drops = _find_drops(gray, roi, baseline)
    except MeasurementError:
        drops = []
    if len(drops) <= 1:
        try:
            return [replace(_measure_part(gray, f"{name}#1", options, roi, baseline), drop_index=1)]
        except MeasurementError as exc:
            if not drops:
                raise
            return [Failure(f"{name}#1", str(exc))]
    results: list[Measurement | Failure] = []
    for k, window in enumerate(_windows(drops, region), start=1):
        source = f"{name}#{k}"
        reason = _not_measured(drops, k, roi is not None, window)
        if reason:
            results.append(Failure(source, reason))
            continue
        free, reach = _free_substrate(drops, k, window)
        close = _close_neighbours(drops, k, free, reach)
        cut = baseline is None and ((k == 1 and region[0] > 0 and free[k - 1] < reach)
                                    or (k == len(drops) and region[2] < gray.shape[1] and free[k + 1] < reach))
        try:
            m = _measure_part(gray, source, options, window, baseline, drop=drops[k - 1].columns)
        except MeasurementError as exc:
            results.append(Failure(source, f"{close}; measuring it failed: {exc}" if close else str(exc)))
            continue
        results.append(replace(m, drop_index=k, flags=_drop_flags(m, region, bool(close), cut)))
    return _compare_scales(results) if volume_ul is not None else results


def _compare_scales(results: list[Measurement | Failure]) -> list[Measurement | Failure]:
    """The drops of one image, flagged when the scales from their volume differ (SCALE_SPREAD)."""
    scales = [r.scale_px_per_mm for r in results if isinstance(r, Measurement)]
    if not scales or max(scales) <= (1.0 + SCALE_SPREAD) * min(scales):
        return results
    return [replace(r, flags=(*r.flags, "scales_disagree")) if isinstance(r, Measurement) else r for r in results]


def _find_drops(gray: NDArray[np.float64], roi: Roi | None, baseline: BaselinePoints | None) -> list[Drop]:
    """drops.find_drops on the region as measure would search it, with Drop.columns and
    Drop.bbox in the image file's pixels: each column of the averaged grid becomes the file columns
    it covers."""
    part, views = _views(gray, roi, baseline)
    step = image_step(part.shape)
    x0, y0 = (roi[0], roi[1]) if roi is not None else (0, 0)
    line = None if baseline is None else _grid_baseline(baseline, Grid(x0, y0, step))
    error = None
    for whole in views:
        around = None if whole is None else _around(whole, gray, roi, step)
        try:
            drops = find_drops(View(downsample(part, step), around), substrate_line=line)
        except MeasurementError as exc:
            error = error or exc
            continue
        break
    else:
        raise error from None
    return [replace(d, columns=(x0 + d.columns[0] * step, x0 + (d.columns[1] + 1) * step - 1),
                    bbox=(x0 + d.bbox[0] * step, y0 + d.bbox[1] * step, x0 + (d.bbox[2] + 1) * step - 1,
                          y0 + (d.bbox[3] + 1) * step - 1))
            for d in drops]


def _windows(drops: list[Drop], region: Roi) -> list[Roi]:
    """Each drop's region: the rows of region, and the columns between its neighbours' feet (or
    the edges of region)."""
    x0, y0, x1, y1 = region
    starts = [x0, *(d.columns[1] + 1 for d in drops[:-1])]
    stops = [*(d.columns[0] for d in drops[1:]), x1]
    return [(start, y0, stop, y1) for start, stop in zip(starts, stops, strict=True)]


def _free_substrate(drops: list[Drop], k: int, window: Roi) -> tuple[dict[int, int], float]:
    """The columns of substrate beside the foot of drop k (from 1) in its window, keyed k - 1 for the
    left and k + 1 for the right side, and how many of them its substrate line is fitted on
    (baseline.BASELINE_CLEAR and BASELINE_SPAN, on the grid the region is measured on)."""
    drop, step = drops[k - 1], image_step((window[3] - window[1], window[2] - window[0]))
    base = (drop.columns[1] - drop.columns[0] + 1) / step
    reach = step * (max(BASELINE_CLEAR[0], BASELINE_CLEAR[1] * base) + max(BASELINE_SPAN[0], BASELINE_SPAN[1] * base))
    return {k - 1: drop.columns[0] - window[0], k + 1: window[2] - 1 - drop.columns[1]}, reach


def _close_neighbours(drops: list[Drop], k: int, free: dict[int, int], reach: float) -> str:
    """Which neighbours of drop k (from 1) leave less free substrate beside its foot than reach, said in
    words; "" for none."""
    close = [f"{free[j]} px from drop {j}" for j in (k - 1, k + 1) if 1 <= j <= len(drops) and free[j] < reach]
    if not close:
        return ""
    return (f"the drop's foot lies {' and '.join(close)}, less than the {reach:.0f} px of substrate its substrate line "
            f"is fitted on (give the baseline to measure drops this close)")


def _drop_flags(m: Measurement, frame: Roi, close: bool, cut: bool) -> tuple[str, ...]:
    """m.flags with near_border judged against the frame instead of the drop's region,
    "roi_cuts_substrate" when the region of interest cuts the substrate the baseline is fitted on, and
    "near_neighbour" (NEAR_NEIGHBOUR) when a close neighbour leaves a line on one side only."""
    return (*(f for f in m.flags if f != "near_border"), *(("near_border",) if _near_border(m, frame) else ()),
            *(("roi_cuts_substrate",) if cut else ()), *((NEAR_NEIGHBOUR,) if close and ONE_SIDE in m.flags else ()))


def _near_border(m: Measurement, frame: Roi) -> bool:
    """Whether a contact point lies within NEAR_BORDER of the left or right border of frame, a region of
    the image file."""
    margin = NEAR_BORDER * (frame[2] - frame[0])
    return any(not frame[0] + margin <= r.contact_xy[0] <= frame[2] - 1 - margin
               for r in (m.left, m.right) if r is not None)


def _not_measured(drops: list[Drop], k: int, in_roi: bool, window: Roi) -> str | None:
    """Why drop k (from 1) of drops is not measured, or None."""
    drop = drops[k - 1]
    if drop.borders:
        frame = "region of interest" if in_roi else "image"
        return (f"the drop is cut by the frame: it touches the {' and '.join(drop.borders)} border of the {frame} "
                f"(or touches a drop that does); only whole drops are measured")
    touching = [j for j in (k - 1, k + 1) if 1 <= j <= len(drops)
                and drops[max(j, k) - 1].columns[0] - drops[min(j, k) - 1].columns[1] <= 1]
    if touching:
        names = " and ".join(f"drop {j} on its {'left' if j < k else 'right'}" for j in touching)
        return (f"the drop touches {names} with no substrate seen between them, so its contact line there is "
                f"hidden; only drops with substrate on both sides are measured")
    if window[2] - window[0] < MIN_SIZE_PX:
        return (f"the drop and the substrate between its neighbours are {window[2] - window[0]} px wide; at least "
                f"{MIN_SIZE_PX} px are needed")
    return None


def _views(gray: NDArray[np.float64], roi: Roi | None,
           baseline: BaselinePoints | None) -> tuple[NDArray[np.float64], list[Surroundings | None]]:
    """The part of the image to measure, and the surroundings to try it with, best first, on the grid
    the whole image would be measured on: None for the whole image; for a region those of the whole
    image, then the same without its substrate line, unless there is none or a baseline is given."""
    height, width = gray.shape
    x0, y0, x1, y1 = roi or (0, 0, width, height)
    if x1 > width or y1 > height:
        raise MeasurementError(f"the region of interest ({x0}, {y0}, {x1}, {y1}) reaches outside the image, which "
                               f"is {width} x {height} px (x1 and y1 are exclusive, so at most {width} and {height})")
    if baseline is not None:
        _check_crossing(baseline, (x0, y0, x1, y1))
    if roi is None:
        return gray, [None]
    whole = View(downsample(gray, image_step(gray.shape))).surroundings()
    views = [whole] if whole.line is None or baseline is not None else [whole, replace(whole, line=None, joined=False)]
    return np.ascontiguousarray(gray[y0:y1, x0:x1]), views


def _around(whole: Surroundings, gray: NDArray[np.float64], roi: Roi, step: int, *,
            drop: tuple[int, int] | None = None) -> Surroundings:
    """whole, the surroundings of the whole image on the grid it would be measured on, as seen from the
    region averaged over step x step blocks. For a drop between others (see _measure_part), without the
    image beside the region."""
    x0, y0, x1, y1 = roi
    side = (x1 - x0) // 2 if drop is None else 0
    left, top = max(x0 % step, x0 - side // step * step), y0 % step
    image = downsample(gray[top:y1 + SOFT_EDGE_ROWS * step, left:x1 + side], step)
    line = whole.line
    if line is not None:
        k = image_step(gray.shape)
        ends = Grid(step=k).to_file(line.to_image(np.array([[0.0, 0.0], [gray.shape[1] / k, 0.0]])))
        line = _grid_baseline(((ends[0][0], ends[0][1]), (ends[1][0], ends[1][1])), Grid(x0, y0, step))
    return replace(whole, line=line, image=image, offset=((x0 - left) // step, (y0 - top) // step),
                   drop=None if drop is None else ((drop[0] - x0) // step, (drop[1] - x0) // step))


def _check_crossing(points: BaselinePoints, region: Roi) -> None:
    """Raise MeasurementError when the line through the points runs above or below the region at
    its middle column."""
    (xa, ya), (xb, yb) = points
    x0, y0, x1, y1 = region
    y = ya + (0.5 * (x0 + x1 - 1) - xa) * (yb - ya) / (xb - xa)
    if not y0 <= y <= y1 - 1:
        raise MeasurementError(f"the given baseline runs at y = {y:.1f} px at the middle of the region measured, "
                               f"outside its rows {y0} to {y1 - 1}; give two points on the substrate line below "
                               f"the drop")


def _grid_baseline(points: BaselinePoints, grid: Grid) -> Baseline:
    """The line through two points of the image file, on the grid, with no residual or side gap and a
    height_sd_px of 1."""
    a, b = sorted(grid.from_file(points), key=lambda p: p[0])
    return Baseline(origin=0.5 * (a + b), direction=(b - a) / np.hypot(*(b - a)), residual_px=float("nan"),
                    side_gap_px=float("nan"), height_sd_px=1.0)


def _given_baseline(view: View, silhouette: Silhouette, profile: Profile, points: BaselinePoints,
                    step: int) -> Baseline:
    """The baseline through the two given points (the profile's), with the height_sd_px it earns and its
    flags: GIVEN_BASELINE_SD, GIVEN_POINT_SD_PX and OFF_EDGE_PX. silhouette is the one found with it."""
    given = profile.baseline
    ends = np.array([profile.left[0], profile.right[0]])
    gap = float(ends[:, 1].max())
    span = math.dist(*points) / step
    of_points = GIVEN_POINT_SD_PX * math.sqrt(0.5 + 2.0 * (float(np.abs(ends[:, 0]).max()) / span) ** 2)
    sd = max(1.0, GIVEN_BASELINE_SD * gap, of_points)
    fitted = _fitted_baseline(view, silhouette)
    if fitted is None:
        return replace(given, height_sd_px=sd, flags=("baseline_given",))
    contacts = given.to_image(np.column_stack([ends[:, 0], np.zeros(2)]))
    distance = float(np.abs(fitted.to_local(contacts)[:, 1]).max())
    if distance > max(OFF_EDGE_PX, OFF_EDGE_SDS * max(sd, fitted.height_sd_px)):
        return replace(given, height_sd_px=sd, flags=("baseline_given", "baseline_off_edge"))
    sd = max(sd, math.hypot(1.0, max(0.0, distance - (fitted.height_sd_px - 1.0))))
    return replace(given, height_sd_px=sd, flags=("baseline_given",))


def _fitted_baseline(view: View, silhouette: Silhouette) -> Baseline | None:
    """The baseline the image itself gives, to check a given one by, or None. silhouette is the one found
    with the given baseline; it serves where none is found without, as for a drop that is high enough
    only above a line drawn too low."""
    try:
        silhouette = find_silhouette(view)
    except MeasurementError:
        pass
    try:
        return fit_baseline(view, silhouette)
    except MeasurementError:
        return None


def _measure(view: View, step: int, source: str, options: Options, roi: Roi | None,
             points: BaselinePoints | None) -> Measurement:
    """measure on the image or region averaged over step x step blocks (as view has it), with the baseline
    through points when they are given."""
    grid = Grid(*(roi[:2] if roi is not None else (0, 0)), step)
    if points is None:
        silhouette = find_silhouette(view)
        profile = make_profile(silhouette, fit_baseline(view, silhouette))
    else:
        given = _grid_baseline(points, grid)
        silhouette = find_silhouette(view, substrate_line=given)
        profile = make_profile(silhouette, given)
        profile = replace(profile, baseline=_given_baseline(view, silhouette, profile, points, step))
    scale, scale_source = _scale(profile, silhouette, options, step)
    used: Method = "young-laplace" if options.method == "auto" else options.method
    capillary_mm = options.liquid.capillary_length_m * 1e3
    gravity = shape_gravity(profile, capillary_mm) if used == "young-laplace" and scale is None else None
    capillary_px = None
    if used == "young-laplace":
        capillary_px = gravity.capillary_px if gravity is not None else capillary_mm * scale
    sides: dict[str, SideResult] = {}
    errors: dict[str, str] = {}
    for side in ("left", "right"):
        try:
            result = fit_side(profile, side, used, capillary_px=capillary_px)
        except MeasurementError as exc:
            errors[side] = str(exc)
            continue
        if gravity is not None:
            result = _with_shape_gravity(result, gravity.angle_sd_deg.get(side, math.inf))
        if result.uncertainty_deg > UNCERTAIN_DEG:
            result = replace(result, flags=(*result.flags, "uncertain"))
        sides[side] = result
    if not sides:
        left_msg, right_msg = errors["left"], errors["right"]
        raise MeasurementError(left_msg if left_msg == right_msg else f"left side: {left_msg}; right side: {right_msg}")
    left, right = sides.get("left"), sides.get("right")
    size = drop_size(profile, scale) if scale is not None else (None, None, None)
    baseline = profile.baseline
    one_side = math.isnan(baseline.side_gap_px) and not ONE_LINE_FLAGS & set(baseline.flags)
    flags = tuple(dict.fromkeys((*(("gravity_unknown",) if gravity is not None else ()), *baseline.flags,
                                 *silhouette.flags, *((ONE_SIDE,) if one_side else ()),
                                 *_flags(left, right, baseline, view.gray.shape[1]),
                                 *(("large_foot",) if _large_foot(profile) else ()),
                                 *(("size_impossible",) if size[1] and size[1] > TALLEST_DROP * capillary_mm else ()))))
    left, right = (None if r is None else replace(r, contact_xy=tuple(grid.to_file(r.contact_xy).tolist()))
                   for r in (left, right))
    return Measurement(source=source, method=used, left=left, right=right, silhouette=silhouette, profile=profile,
                       scale_px_per_mm=scale * step if scale is not None else None, base_width_mm=size[0],
                       height_mm=size[1], volume_ul=size[2], flags=flags, scale_source=scale_source, image_step=step,
                       roi=roi, liquid=options.liquid if used == "young-laplace" else None)


def _scale(profile: Profile, silhouette: Silhouette, options: Options,
           step: int) -> tuple[float | None, ScaleSource | None]:
    """Pixels of the grid per mm from whichever option gives them, and which it is; (None, None) for none."""
    if options.volume_ul is not None:
        return scale_from_volume(profile, options.volume_ul), "volume"
    if options.needle_mm is not None:
        if silhouette.needle_width_px is None:
            raise MeasurementError("no needle found: needle_mm (--needle-mm) needs the dispensing needle visible "
                                   "above the drop; give the pixel scale or the drop volume instead")
        return silhouette.needle_width_px / options.needle_mm, "needle"
    if options.scale_px_per_mm is not None:
        return options.scale_px_per_mm / step, "scale"
    return None, None


def _with_shape_gravity(result: SideResult, angle_sd_deg: float) -> SideResult:
    """The side with its uncertainty widened by how far the outline leaves the angle open."""
    total = math.hypot(result.uncertainty_deg, angle_sd_deg)
    flags = (*result.flags, *(("gravity_uncertain",) if angle_sd_deg > GRAVITY_UNCERTAIN_DEG else ()))
    return replace(result, uncertainty_deg=total, fit={**result.fit, "gravity_sd_deg": angle_sd_deg}, flags=flags)


def _large_foot(profile: Profile) -> bool:
    """Whether the foot (Profile.foot_h) on either side is taller than LARGE_FOOT_FRACTION of the
    drop height."""
    return any(foot is not None and foot > LARGE_FOOT_FRACTION * profile.apex_h for foot in profile.foot_h.values())


def _flags(left: SideResult | None, right: SideResult | None, baseline: Baseline, width: int) -> tuple[str, ...]:
    """The warnings about the sides and the baseline, with the contact points still on the grid of the
    image or region, width columns wide; how the baseline was placed is in Baseline.flags."""
    flags = []
    margin = NEAR_BORDER * width
    if any(r is not None and not margin <= r.contact_xy[0] <= width - 1 - margin for r in (left, right)):
        flags.append("near_border")
    if baseline.residual_px > BASELINE_RESIDUAL_PX:
        flags.append("baseline_residual")
    if baseline.side_gap_px > BASELINE_SIDE_GAP_PX:
        flags.append("baseline_sides_disagree")
    if left is None or right is None:
        flags.append("one_side_failed")
    elif abs(left.angle_deg - right.angle_deg) > ASYMMETRY_DEG:
        flags.append("asymmetric")
    return tuple(flags)


def expand_paths(paths: PathLike | Iterable[PathLike]) -> list[Path]:
    """Files as given; each folder replaced by its image files (supported suffixes, hidden files and
    overlays that dropangle saved skipped, sorted by name, not recursive: imageio.read_folder)."""
    if isinstance(paths, (str, os.PathLike)):
        paths = [paths]
    files: list[Path] = []
    for path in map(Path, paths):
        files += read_folder(path).images if path.is_dir() else [path]
    return files


def measure_many(paths: PathLike | Iterable[PathLike], *, method: MethodChoice = "auto",
                 scale_px_per_mm: float | None = None, volume_ul: float | None = None,
                 needle_mm: float | None = None, liquid: Liquid | str = WATER, roi: Roi | None = None,
                 baseline: BaselinePoints | None = None, overrides: PathLike | Mapping[str, Override] | None = None,
                 all_drops: bool = False, workers: int = 1) -> Generator[Measurement | Failure, None, None]:
    """Measure files and folders lazily, one result per file of expand_paths(paths), in order, with
    the options of measure (a volume, a roi or a baseline applies to every image). Each result's
    source is the file name, or the path as given when another file of the batch has the same name.

    all_drops measures every drop of each image with measure_drops instead: the results of an
    image are its drops' from left to right, with sources "<source>#1", "<source>#2", ..., or one
    Failure with the image's source when the image cannot be measured at all.

    overrides gives a roi and a baseline per image: the path of an overrides CSV
    (overrides.read_overrides) or a mapping from image to overrides.Override. A row's roi or
    baseline, where given, replaces the batch-wide one for its image. A row names its image by file
    name, which must then not match two different files of the batch, or by path; a path row wins
    over a name row. Relative paths in a CSV start from the CSV's folder, those in a mapping from
    the current one. Rows that match no image are ignored; overrides.unmatched_rows lists them.

    workers measures that many images at a time, each in a process of its own; the results and their
    order stay the same. A batch left before its end stops with the images begun. A script that asks for
    more than one worker must keep its own work under if __name__ == "__main__":, because each process
    imports the script anew.

    An image that cannot be measured yields a Failure instead of raising, so one bad file does
    not stop the batch. Invalid options, an overrides file with bad rows and a row that matches
    several images raise ValueError, and an unreadable overrides file OSError, before any image is
    read.
    """
    options = vars(check_options(method, scale_px_per_mm, volume_ul, needle_mm, liquid))
    if not isinstance(workers, Integral) or isinstance(workers, bool) or workers < 1:
        raise ValueError(f"workers must be a whole number of 1 or more, got {workers!r}")
    roi, baseline = check_roi(roi), check_baseline(baseline)
    table = read_overrides(overrides) if isinstance(overrides, (str, os.PathLike)) else overrides
    files = expand_paths(paths)
    rows = [row or Override() for row in match_overrides(table or {}, files)]
    names = Counter(f.name for f in files)
    jobs = [_Job(f, f.name if names[f.name] == 1 else str(f), {**options, "roi": row.roi or roi,
                                                                "baseline": row.baseline or baseline}, all_drops)
            for f, row in zip(files, rows, strict=True)]
    return _run(jobs, min(int(workers), len(jobs), MAX_WORKERS))


@dataclass(frozen=True)
class _Job:
    """One file of a batch. source labels its result: the file name, or the path as given when two files
    of the batch share their name."""

    path: Path
    source: str
    options: dict[str, object]
    all_drops: bool

    def results(self) -> list[Measurement | Failure]:
        if self.all_drops:
            return _drops_or_fail(self.path, self.source, self.options)
        return [_measure_or_fail(self.path, self.source, self.options)]


def _run(jobs: list[_Job], workers: int) -> Generator[Measurement | Failure, None, None]:
    """The results of the jobs in order, from this process, or from workers new ones at once. They are
    spawned on every system, as a fork of a process with threads (matplotlib, OpenBLAS) can hang. Only
    WORKER_LEAD jobs per worker are handed out ahead of the results taken, so that a batch left early, or
    a program that ends, does not measure the rest."""
    if workers <= 1:
        for job in jobs:
            yield from job.results()
        return
    pool = ProcessPoolExecutor(workers, mp_context=get_context("spawn"), initializer=_start_worker)
    coming = iter(jobs)
    try:
        ahead = deque(pool.submit(job.results) for job in islice(coming, WORKER_LEAD * workers))
        while ahead:
            while not wait([ahead[0]], timeout=0.2).done:
                pass  # in short waits, as Ctrl-C does not end a long one on Windows
            results = ahead.popleft().result()
            ahead.extend(pool.submit(job.results) for job in islice(coming, 1))
            yield from results
    except BrokenProcessPool:
        raise BrokenProcessPool('a worker process of measure_many stopped before its image was measured. A script '
                                'that asks for workers must keep its own work under if __name__ == "__main__":, '
                                'because each worker imports the script anew; if it does, the workers may have run '
                                'out of memory: ask for fewer') from None
    finally:
        pool.shutdown(cancel_futures=True)


def _start_worker() -> None:
    """Leave Ctrl-C to the process that measure_many runs in, which then ends the workers, and end with that
    process when it is killed."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)

    def end_with_parent() -> None:
        parent_process().join()
        os._exit(1)

    threading.Thread(target=end_with_parent, daemon=True).start()


def _measure_or_fail(path: Path, source: str, options: dict[str, object]) -> Measurement | Failure:
    """measure with the result labelled source, or the image's Failure."""
    try:
        return replace(measure(path, **options), source=source)
    except Exception as exc:
        return Failure(source, _message(exc))


def _drops_or_fail(path: Path, source: str, options: dict[str, object]) -> list[Measurement | Failure]:
    """measure_drops with the results labelled source#1, source#2, ..., or the image's Failure."""
    try:
        return [replace(r, source=f"{source}#{k}") for k, r in enumerate(measure_drops(path, **options), start=1)]
    except Exception as exc:
        return [Failure(source, _message(exc))]


def _message(exc: Exception) -> str:
    return str(exc) if isinstance(exc, MeasurementError) else f"unexpected {type(exc).__name__}: {exc}"
