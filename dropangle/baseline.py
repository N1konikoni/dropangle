"""The substrate line: fitted to the edge of the substrate beside the drop, or found from the gaps under it."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage as ndi
from skimage import measure

from .profile import split_at_apex
from .scene import CUT_PX, EDGE_BANDS, TOE_PX, Scene, View, run_containing
from .types import Baseline, MeasurementError, Silhouette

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
"""The flags of fit_baseline (Baseline.flags) and, the last one, of find_silhouette (Silhouette.flags), with
what they mean."""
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
BASELINE_CLEAR = (10.0, 0.02)
BASELINE_SPAN = (40.0, 0.08)
"""Each side's substrate edge window starts max(px, fraction * base width) outside the toe and is
max(px, fraction * base width) long. When it holds no straight edge (under an overhanging drop
whose reflection fills the gap below it), the window starts outside the drop's widest point."""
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
MIRROR_MIN_CORNER_DEG = 6.0
"""Near 90 degrees the flanks lean less than that, and the corner is weak. It still tells a reflection from an
equator, whose outline has no part that grows in proportion to the distance from it (_corner_deg). Of 1,442 images
without such a reflection, public ones and rendered drops down to 22 px wide, the sharpest reads 3.2 degrees. Near
90 degrees a drop and its reflection have the outline of a larger, overhanging drop, and nothing in it tells the
two apart. How near depends on the blur, which takes from the corner: from 84 to 96 degrees in a sharp image, from
about 78 to 98 with a blur of 1.5 px."""
MIRROR_MIN_CORNER_PX = 10.0
"""A weak corner less than this above the lowest point of the flank does not count: far out of focus, the narrow gap
under an overhanging drop closes in one too (a drop of 163 degrees, blurred over 26 px, read 154)."""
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
FRONT_EDGE_STEP = 0.02
FRONT_EDGE_MIN_PX = 5
FRONT_EDGE_MAX_PX = 200
"""The front of the drop's base shows below the baseline (front_edge_below) as a step in gray of at least
FRONT_EDGE_STEP of the contrast, more than FRONT_EDGE_MIN_PX below the line, searched to FRONT_EDGE_MAX_PX.
Set on 900 rendered images and then counted on 1,979 others: of 107 images off by more than 5 degrees without
a warning it finds 28, and none of 1,115 that are right within 2 degrees. It finds the ten SOREC renders of a
camera above the substrate that read more than 6 degrees low, and none of the 48 benchmark photographs."""
ROWS_BELOW = FRONT_EDGE_MAX_PX + 10
"""Rows below a region of the image that front_edge_below and soft_edge_excess (SOFT_EDGE_ROWS) read."""
MIRRORED = 0.95
MIRROR_STRENGTH = 0.17
"""A picture that correlates this well with its mirror image about the baseline, with at least this share of the
contrast below the line, shows a reflection that meets the drop there, so the line lies at the contact line. A line
that cuts a drop near its widest point is a mirror line too, but what lies below it is not a reflection and has less
contrast: up to 0.145 on rendered images of a camera that looks down and on those of SOREC, against 0.20 and more for
reflections of 10 to 60 % of the light. With both conditions, none of 197 rendered drops on such substrates gives a
false alarm, and 48 of 50 camera images are caught where an edge shows below the line."""


def fit_baseline(view: View, silhouette: Silhouette) -> Baseline:
    """The substrate line, fitted robustly on short stretches of the substrate edge just outside
    each contact region (not across the full width, since the edge may rise towards the frame
    border), first per side, then combined with both sides weighted equally. height_sd_px follows
    from the evidence (HEIGHT_SD), and flags say how the line was found (FLAGS). In a region, how soft
    the substrate edge is, is read as far out as the whole image shows it."""
    baseline, flags, shift = _place_baseline(view, silhouette)
    drop_height = float(baseline.to_local(silhouette.outline)[:, 1].max())
    if shift is None:
        height_sd = HEIGHT_SD["gap_tips_only"] * drop_height
    elif shift:
        height_sd = HEIGHT_SD["moved"] * abs(shift)
    else:
        smooth, offset = (view.smooth, (0, 0)) if view.around is None else (view.around.smooth, view.around.offset)
        excess = _soft_edge_excess(smooth, silhouette.outline + offset,
                                   replace(baseline, origin=baseline.origin + offset))
        height_sd = HEIGHT_SD["soft_edge"] * max(0.0, np.nan_to_num(excess) - HEIGHT_SD["soft_edge_free_px"])
        if height_sd > 0.0:
            flags += ("soft_substrate_edge",)
    if _cuts_windows(view, silhouette.outline):
        flags += ("roi_cuts_substrate",)
    return replace(baseline, height_sd_px=max(1.0, float(height_sd)), flags=flags)


def _place_baseline(view: View, silhouette: Silhouette) -> tuple[Baseline, tuple[str, ...], float | None]:
    """The baseline, its flags, and how far (px, along the normal) the gap tips or the mirror plane
    moved it from the substrate edge line: 0.0 when they did not, None when no edge line exists."""
    scene = view.scene
    toe_left, toe_right = _toes(silhouette.outline, scene)
    outer_left, outer_right = _widest(silhouette.outline, scene, toe_left, toe_right)
    clear, span = _window_reach(toe_right - toe_left)
    width = view.gray.shape[1]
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
        tips = _wedge_tips(view, silhouette.outline) if overhangs else None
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
    mirror = [_mirror_point(flank) for flank in split_at_apex(silhouette.outline, baseline).values()]
    if all(m is not None for m in mirror):
        anchors, flags = baseline.to_image(np.array(mirror)), ("baseline_from_mirror_plane",)
    else:
        tips = _wedge_tips(view, silhouette.outline) if overhangs else None
        if tips is None or np.min(baseline.to_local(tips)[:, 1]) > -WEDGE_MIN_DROP_PX:
            return baseline, (), 0.0
        anchors, flags = tips, ("baseline_from_gap_tips",)
    direction = (anchors[1] - anchors[0]) / np.hypot(*(anchors[1] - anchors[0]))
    origin = anchors.mean(axis=0)
    distance = (edge - origin) @ np.array([direction[1], -direction[0]])
    moved = Baseline(origin=origin, direction=direction, residual_px=float(np.sqrt(np.mean(distance ** 2))),
                     side_gap_px=float("nan"))
    return moved, flags, float(baseline.to_local(origin[None])[0, 1])


def _toes(outline: NDArray[np.float64], scene: Scene) -> tuple[float, float]:
    """x of the outermost outline points near the substrate on each side of the apex: where the
    flank (or the foot below it) meets the substrate edge."""
    h = scene.height(outline)
    top = int(np.argmax(h))
    left = np.flatnonzero(h[:top] <= TOE_PX)
    right = np.flatnonzero(h[top:] <= TOE_PX)
    x_left = outline[left[-1], 0] if len(left) else outline[0, 0]
    x_right = outline[top + right[0], 0] if len(right) else outline[-1, 0]
    return float(x_left), float(x_right)


def _widest(outline: NDArray[np.float64], scene: Scene, toe_left: float, toe_right: float) -> tuple[float, float]:
    """x of the leftmost and rightmost outline points of the drop: its toes, or farther out where it
    overhangs them."""
    height = scene.height(outline)
    raised = run_containing(height > TOE_PX, int(np.argmax(height)))
    return min(toe_left, float(outline[raised, 0].min())), max(toe_right, float(outline[raised, 0].max()))


def _window_reach(drop_width: float) -> tuple[float, float]:
    """How far outside the toe a substrate edge window starts, and how long it is (px)."""
    return max(BASELINE_CLEAR[0], BASELINE_CLEAR[1] * drop_width), max(BASELINE_SPAN[0], BASELINE_SPAN[1] * drop_width)


def _cuts_windows(view: View, outline: NDArray[np.float64]) -> bool:
    """Whether the region ends inside a window beside the drop (BASELINE_SPAN), counted from its widest
    point, although the image goes on there. Of the regions 40, 50, 60 and 80 px around the 48 benchmark
    drops and 181 public photographs, 39 moved an angle by more than 1 degree, up to 40, and all but
    one of them cut a window (that one moved by 0.3 of its uncertainty and has other warnings)."""
    if view.around is None:
        return False
    toe_left, toe_right = _toes(outline, view.scene)
    outer_left, outer_right = _widest(outline, view.scene, toe_left, toe_right)
    room = {"left": outer_left, "right": view.gray.shape[1] - 1 - outer_right}
    reach = sum(_window_reach(toe_right - toe_left))
    return any(room[side] < reach for side in room.keys() & view.around.goes_on(view.gray.shape))


def _substrate_edge(scene: Scene, outline: NDArray[np.float64], columns: NDArray[np.bool_]) -> NDArray[np.float64]:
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


def _wedge_tips(view: View, outline: NDArray[np.float64]) -> NDArray[np.float64] | None:
    """Image points (left, right) where the dim gap under an overhanging drop closes, or None.

    Under an overhang the background is often a dim glow that the iso-level counts as dark. The
    background is grown into connected pixels at least WEDGE_LOW of the contrast above the dark
    level, and the gap under each overhang is followed along that boundary to its innermost
    point, where the drop meets the substrate.
    """
    scene, (level, dark) = view.scene, view.levels
    bright = 2.0 * level - dark
    low = dark + WEDGE_LOW * (bright - dark)
    rows_total, width = scene.smooth.shape
    h = scene.height(outline)
    top = int(np.argmax(h))
    x0, x1 = int(outline[:, 0].min()), int(np.ceil(outline[:, 0].max()))
    r0 = max(int(outline[:, 1].min()) - 3, 0)
    r1 = min(int(np.ceil(scene.line_y(np.array([x0, x1])).max())) + WEDGE_DEPTH_PX, rows_total - 1)
    if r1 <= r0:  # the rough line runs above the drop, as beside one in a groove
        return None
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
        if spread < 1.0 or asymmetry >= MIRROR_TOLERANCE * spread or (best and asymmetry / spread >= best[0]):
            continue
        slope = abs(np.interp(plane + 2.0, h, s) - at) / 2.0
        if (slope >= np.tan(np.radians(MIRROR_MIN_KINK_DEG))
                or _corner_deg(d, 0.5 * (above + below) - at) >= MIRROR_MIN_CORNER_DEG):
            best = (asymmetry / spread, float(at), float(plane))
    return None if best is None else best[1:]


def _corner_deg(d: NDArray[np.float64], away: NDArray[np.float64]) -> float:
    """The lean from the vertical with which an outline leaves its mirror plane, from how far it has moved at the
    distances d: the part in proportion to d, beside the even powers that a smooth outline has."""
    if len(d) == 0 or d[-1] < MIRROR_MIN_CORNER_PX:
        return 0.0
    clear = d >= 2.0  # of the blur that rounds the corner off
    x = d[clear] / d[-1]
    return float(np.degrees(np.arctan(abs(np.linalg.lstsq(np.column_stack([x, x**2, x**4]), away[clear],
                                                          rcond=None)[0][0]) / d[-1])))


def front_edge_below(view: View, baseline: Baseline, left: float, right: float, drop_height: float) -> float | None:
    """How far below the baseline (px) the front of the drop's base shows, or None when it does not.

    A camera that looks down on the substrate sees the far edge of the substrate behind the drop, above the
    contact line. The line fitted to that edge cuts the drop, and what is left is still the shape of a drop,
    so nothing in the outline tells. The base of the drop, however, then ends below the line, where drop and
    substrate differ a little in gray, and nothing changes under the drop at the line itself. An edge that goes
    on beside the drop belongs to the substrate. left and right are s of the contact points."""
    smooth, offset = (view.smooth, (0, 0)) if view.around is None else (view.around.smooth, view.around.offset)
    base = replace(baseline, origin=baseline.origin + offset)
    level, dark = view.levels
    contrast = 2.0 * (level - dark)
    ends = base.to_image(np.array([[left, 0.0], [right, 0.0]]))
    room = int(min(smooth.shape[0] - 2 - ends[:, 1].max(), FRONT_EDGE_MAX_PX))
    if room <= 20:
        return None
    reach = np.arange(-room, int(0.45 * drop_height) + 1)
    half = 0.5 * (right - left)

    def steps(s: NDArray[np.float64]) -> NDArray[np.float64]:
        column = np.median(_columns_at(smooth, base, s, reach), axis=0)
        step = np.zeros(len(reach))
        step[3:-3] = np.abs(column[6:] - column[:-6])
        return step

    look = (reach > reach[0] + 3) & (reach < 0.2 * drop_height)
    found = []
    for contact, inward in ((left, 1.0), (right, -1.0)):
        under = steps(contact + inward * half * np.linspace(0.2, 0.9, 20))
        beside = steps(contact - inward * half * np.linspace(0.8, 1.3, 26))
        edge = int(np.flatnonzero(look)[np.argmax(under[look])])
        found.append((-reach[edge], under[edge], under[np.abs(reach) <= FRONT_EDGE_MIN_PX].max(),
                      beside[np.abs(reach - reach[edge]) <= FRONT_EDGE_MIN_PX].max()))
    depth, below, at_line, beside = np.array(found).T
    if (depth.min() <= FRONT_EDGE_MIN_PX or np.ptp(depth) > 5 or below.min() < FRONT_EDGE_STEP * contrast
            or at_line.max() > 0.4 * below.min() or beside.max() > 0.5 * below.min()):
        return None
    if max(_mirror_match(smooth, base, left, -1.0, contrast), _mirror_match(smooth, base, right, 1.0, contrast)
           ) >= MIRRORED:
        return None
    return float(depth.mean())


def _columns_at(smooth: NDArray[np.float64], baseline: Baseline, s: NDArray[np.float64],
                h: NDArray[np.float64]) -> NDArray[np.float64]:
    """The gray at every (s, h), as an array of s by h."""
    xy = baseline.to_image(np.column_stack([np.repeat(s, len(h)), np.tile(h, len(s))]))
    return ndi.map_coordinates(smooth, xy[:, ::-1].T, order=1, mode="nearest").reshape(len(s), len(h))


def _mirror_match(smooth: NDArray[np.float64], baseline: Baseline, contact: float, outward: float,
                  contrast: float) -> float:
    """How well the picture around a contact point matches its mirror image about the baseline, or about a line
    within 3 px of it: the correlation, over 50 px inside to 110 px outside the point and 2 to 24 px from the
    line, of what changes along the line; -1 where nothing does, or too little below the line (MIRROR_STRENGTH)."""
    h = np.arange(-27, 28)
    picture = _columns_at(smooth, baseline, contact + outward * np.arange(-50.0, 111.0, 4.0), h)
    picture = picture - picture.mean(axis=0)
    best, away = -1.0, np.arange(2, 25)
    for plane in range(24, 31):
        above, below = picture[:, plane + away], picture[:, plane - away]
        spread = above.std(), below.std()
        if spread[0] >= 0.02 * contrast and spread[1] >= MIRROR_STRENGTH * spread[0]:
            best = max(best, float((above * below).mean() / (spread[0] * spread[1])))
    return best
