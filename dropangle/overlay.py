"""An overlay figure that shows what was measured on an image."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import ArrayLike, NDArray

from . import younglaplace
from .imageio import as_gray, downsample, read_gray
from .results import all_flags
from .types import Measurement, Profile, SideResult

if TYPE_CHECKING:
    from matplotlib.axes import Axes

OUTLINE_COLOR = "#338ced"
FIT_COLOR = "#e76624"
BASELINE_COLOR = "#00a888"
MAX_FIGURE_IN = (10.0, 7.5)
DPI = 100


def plot(measurement: Measurement, image: str | os.PathLike[str] | ArrayLike, ax: Axes | None = None) -> Axes:
    """Draw the image cropped around the drop, with the outline, baseline, contact points, the
    fitted curve and tangent on each side, the angles with their uncertainty, and the flags.

    image is the measured image: its file path, or the gray or colour array; the whole image also
    when a region of it was measured (Measurement.roi), which is cut out here the same way.
    Without ax, a new matplotlib Figure (not managed by pyplot) is created; save it with
    plot(m, "drop.png").figure.savefig("overlay.png").
    """
    from matplotlib import patheffects
    from matplotlib.figure import Figure

    gray = read_gray(image) if isinstance(image, (str, os.PathLike)) else as_gray(np.asarray(image))
    m = measurement
    if m.roi is not None:
        x0, y0, x1, y1 = m.roi
        if x1 > gray.shape[1] or y1 > gray.shape[0]:
            raise ValueError(f"the measurement was made on the region ({x0}, {y0}, {x1}, {y1}), which does not fit "
                             f"in this {gray.shape[1]} x {gray.shape[0]} px image; pass the whole measured image")
        gray = gray[y0:y1, x0:x1]
    gray = downsample(gray, m.image_step)
    title = f"{m.source}  |  {m.method}  |  mean {m.mean_deg:.2f}°"
    if m.volume_ul is not None:
        title += f"\nbase {m.base_width_mm:.3f} mm, height {m.height_mm:.3f} mm, volume {m.volume_ul:.2f} µL"
    x_lim, y_lim = _crop(m, gray.shape)
    if ax is None:
        width, height = x_lim[1] - x_lim[0], y_lim[0] - y_lim[1]
        k = min(MAX_FIGURE_IN[0] / width, MAX_FIGURE_IN[1] / height)
        extra_in = 0.3 * (title.count("\n") + 1) + 0.6
        ax = Figure(figsize=(width * k, height * k + extra_in), dpi=DPI, layout="constrained").add_subplot()
    halo = [patheffects.withStroke(linewidth=3.5, foreground="black")]
    size = x_lim[1] - x_lim[0]

    ax.imshow(gray, cmap="gray", vmin=0.0, vmax=1.0)
    ax.plot(*m.silhouette.outline.T, color=OUTLINE_COLOR, lw=1.2, zorder=4, label="outline")
    profile = m.profile
    s = np.concatenate([profile.left[:, 0], profile.right[:, 0]])
    pad = 0.15 * (s.max() - s.min())
    ends = profile.baseline.to_image(np.array([[s.min() - pad, 0.0], [s.max() + pad, 0.0]]))
    ax.plot(*ends.T, color=BASELINE_COLOR, lw=1.5, path_effects=halo,
            label=f"baseline, tilt {round(profile.baseline.tilt_deg, 2) + 0.0:.2f}°")
    for i, r in enumerate(r for r in (m.left, m.right) if r is not None):
        _draw_side(ax, r, profile, size, halo, in_legend=i == 0)

    ax.set_xlim(*x_lim)
    ax.set_ylim(*y_lim)
    ax.set_axis_off()
    ax.set_title(title, fontsize=12)
    if flags := all_flags(m):
        ax.text(0.01, 0.98, "flags: " + ", ".join(flags), transform=ax.transAxes, ha="left", va="top",
                fontsize=10, color="white", bbox=dict(boxstyle="round,pad=0.4", fc="#b3261e", ec="none", alpha=0.85),
                gid="flags")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, 0.0), ncols=3, fontsize=9, frameon=False)
    return ax


def _crop(m: Measurement, shape: tuple[int, ...]) -> tuple[tuple[float, float], tuple[float, float]]:
    """x and y limits around the drop, at least 0.45 times as high as wide (y reversed for image
    display), clipped to the image."""
    x0, y0, x1, y1 = m.silhouette.bbox
    pad = 0.3 * max(x1 - x0, y1 - y0)
    left, right, top, bottom = x0 - pad, x1 + pad, y0 - 0.6 * pad, y1 + 0.6 * pad
    grow = max(0.0, 0.45 * (right - left) - (bottom - top)) / 2
    return ((max(left, -0.5), min(right, shape[1] - 0.5)),
            (min(bottom + grow, shape[0] - 0.5), max(top - grow, -0.5)))


def _draw_side(ax: Axes, r: SideResult, profile: Profile, size: float, halo: list, in_legend: bool) -> None:
    baseline = profile.baseline
    contact = np.array(r.contact_xy)
    tangent = np.array(r.tangent_xy)
    length = 0.18 * size
    inward = 1.0 if r.side == "left" else -1.0

    curve = _fit_curve(r, profile.apex_h)
    if curve is not None:
        h = curve[:, 1]
        fitted = (h >= r.fit.get("h_lo", -np.inf)) & (h <= r.fit.get("h_hi", np.inf))
        ax.plot(*baseline.to_image(curve).T, color=FIT_COLOR, lw=1.5, ls=(0, (1, 1.5)),
                gid=f"{r.side}-extrapolation", label="fit, extrapolated" if in_legend else None)
        ax.plot(*baseline.to_image(curve[fitted]).T, color=FIT_COLOR, lw=5.0, alpha=0.7, solid_capstyle="butt",
                gid=f"{r.side}-fit", label=f"{r.method} fit, fitted part" if in_legend else None)
    line = np.array([contact - 0.25 * length * tangent, contact + length * tangent])
    ax.plot(*line.T, color=FIT_COLOR, lw=1.5, ls=(0, (5, 3)), path_effects=halo, gid=f"{r.side}-tangent",
            label="tangent" if in_legend else None)

    phi = np.radians(np.linspace(0.0, r.angle_deg, 60))
    contact_sh = baseline.to_local(contact[None, :])[0]
    arc = contact_sh + 0.4 * length * np.column_stack([inward * np.cos(phi), np.sin(phi)])
    ax.plot(*baseline.to_image(arc).T, color="white", lw=1.2, gid=f"{r.side}-arc")
    ax.plot(*contact, "o", ms=7, mfc=FIT_COLOR, mec="white", mew=1.2, zorder=5, gid=f"{r.side}-contact",
            label="contact point" if in_legend else None)

    ax.text(contact[0], contact[1] + 0.07 * size, f"{r.side} {r.angle_deg:.2f}° ± {r.uncertainty_deg:.2f}°",
            ha="center", va="top", fontsize=11, color="white",
            bbox=dict(boxstyle="round,pad=0.3", fc="black", ec="none", alpha=0.65), gid=f"{r.side}-label")


def _fit_curve(r: SideResult, apex_h: float) -> NDArray[np.float64] | None:
    """The fitted curve of one side in baseline coordinates (s, h), from the baseline up to the
    apex (the polynomial only up to its window), or None when r.fit lacks the parameters."""
    fit = r.fit
    outward = -1.0 if r.side == "left" else 1.0
    if r.method == "circle" and {"centre_s", "centre_h", "radius"} <= fit.keys():
        phi = np.linspace(-np.pi / 2, np.pi / 2, 1000)
        sh = np.column_stack([fit["centre_s"] + outward * fit["radius"] * np.cos(phi),
                              fit["centre_h"] + fit["radius"] * np.sin(phi)])
    elif r.method == "polynomial" and {"c0", "c1", "c2"} <= fit.keys():
        h = np.linspace(0.0, fit.get("h_hi", 0.3 * apex_h), 200)
        sh = np.column_stack([fit["c0"] + fit["c1"] * h + fit["c2"] * h * h, h])
    elif r.method == "young-laplace" and {"apex_s", "apex_h", "apex_radius", "beta"} <= fit.keys():
        xz = younglaplace.profile(fit["beta"], np.radians(min(r.angle_deg + 5.0, 179.0)), 1000)
        sh = np.column_stack([fit["apex_s"] + outward * fit["apex_radius"] * xz[:, 0],
                              fit["apex_h"] - fit["apex_radius"] * xz[:, 1]])
    else:
        return None
    return sh[(sh[:, 1] >= 0) & (sh[:, 1] <= apex_h)]
