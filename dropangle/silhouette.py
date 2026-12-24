"""The outline of the drop."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage as ndi
from skimage import measure

from .drops import CutByRegion, DarkObject, Needle, find_drop, find_needle
from .scene import CUT_PX, EDGE_BANDS, Scene, View, run_containing
from .types import Baseline, MeasurementError, Silhouette

OUTLINE_STEP_PX = 0.5
"""Arc-length spacing of the outline points."""
NEEDLE_MARGIN_PX = 2
"""Outline points this close to a needle are left out."""


def find_silhouette(view: View, *, substrate_line: Baseline | None = None) -> Silhouette:
    """The dark drop's outer outline against the bright background, subpixel.

    The background is the largest bright connected region, with any other large bright region
    reaching the top border; the iso-contour level is halfway between the background and the
    drop/substrate intensity. Bright spots inside the drop and reflections below the substrate
    edge are not part of the outline. A needle entering the drop from the top border is left
    out, so the outline then has a gap where the needle covers the apex.

    In a region of an image, the rows above it (View.around) tell a needle from the top of a drop that
    the region cuts.

    substrate_line is a baseline known beforehand: it replaces the rough substrate line fitted to the
    column edges, which then need not be found. When the drop cannot be found above it, because a band
    darker than the iso level lies over it and joins the drop to the image borders (a glow or shadow
    band above the contact line), the rough line fitted to the column edges, the top of that band, is
    used instead, and the outline ends there.

    Raises MeasurementError when no drop is found, the drop touches the left, right or top
    image border, more than one drop-like object is present, the only whole object is smaller than
    SECOND_DROP_AREA of one that a border cuts, or the drop is light on a dark background.
    """
    try:
        return _silhouette(view, substrate_line)
    except MeasurementError as exc:
        if substrate_line is not None:
            try:
                return _silhouette(view, None)
            except MeasurementError:
                pass
        if isinstance(exc, CutByRegion):
            raise
        try:
            _silhouette(View(1.0 - view.gray), substrate_line)
        except MeasurementError:
            raise exc from None
        raise MeasurementError("the drop looks light on a dark background; dropangle needs a backlit image, "
                               "a dark drop in front of a bright background") from None


def _silhouette(view: View, substrate_line: Baseline | None) -> Silhouette:
    scene = view.scene if substrate_line is None else view.scene_on(substrate_line)
    needle = find_needle(scene, view.around)
    drop, cut = find_drop(scene, needle, view.around)
    if substrate_line is None:
        _check_room_below(view, drop)
    outline = _drop_outline(scene, drop, view.levels[1], needle)
    height, width = view.gray.shape
    x0, y0, x1, _ = drop.bbox
    y1 = int(np.ceil(scene.line_y(np.array([x0, x1])).max()))
    return Silhouette(outline=outline, level=scene.level, bbox=(x0, y0, x1, min(y1, height - 1)),
                      image_shape=(height, width), needle_width_px=None if needle is None else needle.width_px,
                      flags=("larger_drop_cut",) if cut is not None and cut.area > drop.area else ())


def _check_room_below(view: View, drop: DarkObject) -> None:
    """Raise MeasurementError when a region ends so close below the substrate line, or above it, that the
    rows its edge is found by (EDGE_BANDS) are missing under the drop, although the image has them."""
    if view.around is None or "bottom" not in view.around.goes_on(view.gray.shape):
        return
    room = view.gray.shape[0] - 1 - float(view.scene.line_y(np.array([drop.bbox[0], drop.bbox[2]])).max())
    if room < EDGE_BANDS[1][1]:
        raise CutByRegion(f"the region of interest ends {abs(room):.0f} px {'above' if room < 0 else 'below'} the "
                          f"substrate line; draw it at least {EDGE_BANDS[1][1]} px further down than the line")


def _drop_outline(scene: Scene, drop: DarkObject, dark: float, needle: Needle | None) -> NDArray[np.float64]:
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
    run = run_containing(raised, start)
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


def _resample(points: NDArray[np.float64], step: float) -> NDArray[np.float64]:
    arc = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(points, axis=0).T))])
    t = np.linspace(0.0, arc[-1], max(int(round(arc[-1] / step)) + 1, 2))
    return np.column_stack([np.interp(t, arc, points[:, 0]), np.interp(t, arc, points[:, 1])])
