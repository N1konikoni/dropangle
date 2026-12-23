"""Measuring one image, or a batch of files and folders."""

from __future__ import annotations

import math
import os
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
from numpy.typing import ArrayLike, NDArray

from .fitting import fit_side, shape_gravity
from .geometry import drop_size, scale_from_volume
from .imageio import SUPPORTED_SUFFIXES, as_gray, downsample, image_step, read_gray
from .silhouette import find_silhouette, fit_baseline, make_profile
from .types import (
    METHOD_CHOICES,
    WATER,
    Baseline,
    Liquid,
    Measurement,
    MeasurementError,
    Method,
    MethodChoice,
    Profile,
    ScaleSource,
    SideResult,
    Silhouette,
)

PathLike = str | os.PathLike[str]

API_METHODS = METHOD_CHOICES
"""Alias of METHOD_CHOICES for benchmark/public/run.py."""

ASYMMETRY_DEG = 10.0
"""Left and right angles further apart than this flag the measurement "asymmetric"."""
NEAR_BORDER = 0.05
"""A contact point closer to the left or right image border than this fraction of the image
width flags "near_border": the substrate edge beside it is short and may bend towards the frame."""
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


@dataclass(frozen=True)
class Failure:
    """An image of a batch that could not be measured, and why."""

    source: str
    message: str


def validate_options(method: str, scale_px_per_mm: float | None = None, volume_ul: float | None = None,
                     needle_mm: float | None = None) -> None:
    """Raise ValueError for an unknown method, a scale, volume or needle width that is not a
    positive number, more than one of them, or the young-laplace method without any of them."""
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


def measure(image: PathLike | ArrayLike, *, method: MethodChoice = "auto", scale_px_per_mm: float | None = None,
            volume_ul: float | None = None, needle_mm: float | None = None, liquid: Liquid = WATER) -> Measurement:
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
    liquid           density and surface tension for young-laplace; water at 20 C by default.

    Measurement.method is the method used. When one side cannot be fitted, that side is None and
    the measurement is flagged "one_side_failed". An image larger than imageio.WORK_MAX_PX on a
    side is measured on blocks of pixels (Measurement.image_step), and at full size when that
    fails. Raises MeasurementError when the image cannot be measured at all and ValueError for
    invalid options.
    """
    validate_options(method, scale_px_per_mm, volume_ul, needle_mm)
    if isinstance(image, (str, os.PathLike)):
        gray, source = read_gray(image), Path(image).name
    else:
        gray, source = as_gray(np.asarray(image)), "<array>"
    step = image_step(gray.shape)
    options = (method, scale_px_per_mm, volume_ul, needle_mm, liquid)
    try:
        return _measure(downsample(gray, step), step, source, *options)
    except MeasurementError as exc:
        if step == 1:
            raise
        reduced_error = exc
    try:
        return _measure(gray, 1, source, *options)
    except MeasurementError:
        raise reduced_error from None


def _measure(gray: NDArray[np.float64], step: int, source: str, method: MethodChoice, scale_px_per_mm: float | None,
             volume_ul: float | None, needle_mm: float | None, liquid: Liquid) -> Measurement:
    """measure on the image averaged over step x step blocks (already done to gray)."""
    silhouette = find_silhouette(gray)
    profile = make_profile(silhouette, fit_baseline(gray, silhouette))
    given_scale = scale_px_per_mm / step if scale_px_per_mm is not None else None
    scale, scale_source = _scale(profile, silhouette, given_scale, volume_ul, needle_mm)
    used: Method = "young-laplace" if method == "auto" else method
    capillary_mm = liquid.capillary_length_m * 1e3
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
    notes = ("gravity_unknown",) if gravity is not None else ()
    flags = tuple(dict.fromkeys((*notes, *silhouette.flags, *_flags(left, right, profile.baseline, gray.shape[1]),
                                 *(("large_foot",) if _large_foot(profile) else ()))))
    return Measurement(source=source, method=used, left=left, right=right, silhouette=silhouette, profile=profile,
                       scale_px_per_mm=scale * step if scale is not None else None, base_width_mm=size[0],
                       height_mm=size[1], volume_ul=size[2], flags=flags, scale_source=scale_source, image_step=step)


def _scale(profile: Profile, silhouette: Silhouette, scale_px_per_mm: float | None, volume_ul: float | None,
           needle_mm: float | None) -> tuple[float | None, ScaleSource | None]:
    """px/mm from whichever of the three was given, and which it was; (None, None) for none."""
    if volume_ul is not None:
        return scale_from_volume(profile, volume_ul), "volume"
    if needle_mm is not None:
        if silhouette.needle_width_px is None:
            raise MeasurementError("no needle found: needle_mm (--needle-mm) needs the dispensing needle visible "
                                   "above the drop; give the pixel scale or the drop volume instead")
        return silhouette.needle_width_px / needle_mm, "needle"
    if scale_px_per_mm is not None:
        return scale_px_per_mm, "scale"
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
    flags = []
    if math.isnan(baseline.residual_px):
        flags.append("baseline_from_gap_tips")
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
    """Files as given; each folder replaced by its image files (supported suffixes, hidden files
    skipped, sorted by name, not recursive)."""
    if isinstance(paths, (str, os.PathLike)):
        paths = [paths]
    files: list[Path] = []
    for path in map(Path, paths):
        if path.is_dir():
            files += sorted(f for f in path.iterdir()
                            if f.is_file() and f.suffix.lower() in SUPPORTED_SUFFIXES and not f.name.startswith("."))
        else:
            files.append(path)
    return files


def measure_many(paths: PathLike | Iterable[PathLike], *, method: MethodChoice = "auto",
                 scale_px_per_mm: float | None = None, volume_ul: float | None = None,
                 needle_mm: float | None = None, liquid: Liquid = WATER) -> Iterator[Measurement | Failure]:
    """Measure files and folders lazily, one result per file of expand_paths(paths), in order, with
    the options of measure (a volume applies to every image). Each result's source is the file
    name, or the path as given when another file of the batch has the same name.

    An image that cannot be measured yields a Failure instead of raising, so one bad file does
    not stop the batch. Invalid options raise ValueError before any image is read.
    """
    validate_options(method, scale_px_per_mm, volume_ul, needle_mm)
    options = {"method": method, "scale_px_per_mm": scale_px_per_mm, "volume_ul": volume_ul, "needle_mm": needle_mm,
               "liquid": liquid}
    files = expand_paths(paths)
    names = Counter(f.name for f in files)
    return (_measure_or_fail(f, f.name if names[f.name] == 1 else str(f), options) for f in files)


def _measure_or_fail(path: Path, source: str, options: dict[str, object]) -> Measurement | Failure:
    """The result labelled source: the file name, or the path as given when two files of the batch
    share their name."""
    try:
        return replace(measure(path, **options), source=source)
    except Exception as exc:
        message = str(exc) if isinstance(exc, MeasurementError) else f"unexpected {type(exc).__name__}: {exc}"
        return Failure(source, message)
