"""An overlay figure that shows what was measured on an image."""

from __future__ import annotations

import io
import os
import textwrap
import unicodedata
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import ArrayLike, NDArray

from . import younglaplace
from .imageio import OVERLAY_ENTRY, as_gray, downsample, read_gray
from .types import Measurement, Profile, SideResult

if TYPE_CHECKING:
    from matplotlib.axes import Axes
    from matplotlib.text import Text

OUTLINE_COLOR = "#338ced"
FIT_COLOR = "#e76624"
BASELINE_COLOR = "#00a888"
WARNING_COLOR = "#b3261e"
NOTE_COLOR = "#5f6368"
FLAG_CHARACTERS_PER_IN = 12.5
TITLE_CHARACTERS_PER_IN = 10.0
"""How many characters of a line of flags, or of the title, fit in an inch of width at its font size."""
LABEL_DOWN = 0.07
LABEL_HEIGHT = 0.06
"""How far below its contact point an angle's label starts, and the room it needs from there, as
fractions of the width shown."""
MAX_FIGURE_IN = (10.0, 7.5)
DPI = 100
CJK_FONTS = ("Hiragino Sans GB", "Heiti TC", "Hiragino Sans", "Apple SD Gothic Neo", "Arial Unicode MS",
             "Microsoft YaHei", "SimHei", "SimSun", "Yu Gothic", "Meiryo", "MS Gothic", "Malgun Gothic",
             "Noto Sans CJK SC", "Noto Sans CJK JP", "Noto Sans SC", "Noto Sans JP", "Noto Sans KR",
             "Source Han Sans SC", "WenQuanYi Micro Hei", "WenQuanYi Zen Hei", "Droid Sans Fallback", "IPAexGothic",
             "IPAGothic", "NanumGothic")
"""Fonts with Chinese, Japanese or Korean characters that macOS, Windows and Linux systems come with or
commonly have. show_text takes those that are installed, in this order, for the characters that
matplotlib's own font lacks."""


def plot(measurement: Measurement, image: str | os.PathLike[str] | ArrayLike, ax: Axes | None = None) -> Axes:
    """Draw the image cropped around the drop, with the outline, baseline, contact points, the
    fitted curve and tangent on each side, the angles with their uncertainty, the warnings (red) and
    the notes (gray).

    image is the measured image: its file path, or the gray or colour array; the whole image also
    when a region of it was measured (Measurement.roi), which is cut out here the same way. The data
    coordinates of the axes are the image file's pixels, as in SideResult.contact_xy, also for a
    region and for an image measured on blocks of pixels.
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
    fit = m.method if m.liquid is None else f"{m.method}, {m.liquid.name}"
    title = f"  |  {fit}  |  mean {m.mean_deg:.2f}°"
    if m.volume_ul is not None:
        title += f"\nbase {m.base_width_mm:.3f} mm, height {m.height_mm:.3f} mm, volume {m.volume_ul:.2f} µL"
    grid = m.grid
    (left, top), (right, bottom) = grid.to_file([[-0.5, -0.5], [gray.shape[1] - 0.5, gray.shape[0] - 0.5]])
    extent = (left, right, bottom, top)
    x_lim, y_lim = _crop(grid.to_file(np.reshape(m.silhouette.bbox, (2, 2))), extent)
    lowest = max(r.contact_xy[1] for r in (m.left, m.right) if r is not None)
    y_lim = (max(y_lim[0], lowest + (LABEL_DOWN + LABEL_HEIGHT) * (x_lim[1] - x_lim[0])), y_lim[1])
    if ax is None:
        width, height = x_lim[1] - x_lim[0], y_lim[0] - y_lim[1]
        k = min(MAX_FIGURE_IN[0] / width, MAX_FIGURE_IN[1] / height)
        extra_in = 0.3 * (title.count("\n") + 1) + 0.6
        ax = Figure(figsize=(width * k, height * k + extra_in), dpi=DPI, layout="constrained").add_subplot()
    halo = [patheffects.withStroke(linewidth=3.5, foreground="black")]
    size = x_lim[1] - x_lim[0]
    profile = m.profile

    def in_file(sh: NDArray[np.float64]) -> NDArray[np.float64]:
        """Points in baseline coordinates (s, h) in the file's pixels."""
        return grid.to_file(profile.baseline.to_image(sh))

    ax.imshow(gray, cmap="gray", vmin=0.0, vmax=1.0, extent=extent)
    ax.plot(*grid.to_file(m.silhouette.outline).T, color=OUTLINE_COLOR, lw=1.2, zorder=4, label="outline")
    s = np.concatenate([profile.left[:, 0], profile.right[:, 0]])
    pad = 0.15 * (s.max() - s.min())
    ends = in_file(np.array([[s.min() - pad, 0.0], [s.max() + pad, 0.0]]))
    ax.plot(*ends.T, color=BASELINE_COLOR, lw=1.5, path_effects=halo,
            label=f"baseline, tilt {round(profile.baseline.tilt_deg, 2) + 0.0:.2f}°")
    for i, r in enumerate(r for r in (m.left, m.right) if r is not None):
        _draw_side(ax, r, profile, in_file, size, halo, in_legend=i == 0)

    ax.set_xlim(*x_lim)
    ax.set_ylim(*y_lim)
    ax.set_axis_off()
    room = max(20, int(_width_in(ax) * TITLE_CHARACTERS_PER_IN) - len(title.partition("\n")[0]))
    source = m.source if len(m.source) <= room else f"...{m.source[3 - room:]}"
    show_text(ax.set_title("", fontsize=12), source + title)
    _show_flags(ax, m)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, 0.0), ncols=3, fontsize=9, frameon=False)
    return ax


def save(measurement: Measurement, image: str | os.PathLike[str] | ArrayLike, path: str | os.PathLike[str]) -> None:
    """Save plot(measurement, image) as the PNG file at path, with the entry that imageio.is_overlay knows
    it by. The file is written once the picture is complete, so an error or Ctrl-C while it is drawn
    leaves none behind."""
    png = io.BytesIO()
    plot(measurement, image).figure.savefig(png, format="png", metadata=dict([OVERLAY_ENTRY]))
    Path(path).write_bytes(png.getvalue())


def show_text(artist: Text, text: str) -> None:
    """Show text that holds a file name on artist: as it stands (no mathtext), with characters that the
    artist's font lacks from the installed CJK_FONTS, or as "?" where those lack them too, so that
    matplotlib has no missing font or character to warn about."""
    from matplotlib import font_manager

    def lacking(family: str, characters: set[str]) -> set[str]:
        font = font_manager.get_font(font_manager.findfont(font_manager.FontProperties(family=[family])))
        return {c for c in characters if not font.get_char_index(ord(c))}

    text = unicodedata.normalize("NFC", text)
    families = list(artist.get_fontfamily())
    missing = set(text) - {"\n"}
    for family in families:
        missing = lacking(family, missing)
    if missing:
        installed = {font.name for font in font_manager.fontManager.ttflist}
        for family in (f for f in CJK_FONTS if f in installed):
            still = lacking(family, missing)
            if still < missing:
                families.append(family)
                missing = still
    artist.set_parse_math(False)
    artist.set_fontfamily(families)
    artist.set_text(text.translate({ord(c): "?" for c in missing}))


def _width_in(ax: Axes) -> float:
    return ax.get_position().width * ax.figure.get_figwidth()


def _show_flags(ax: Axes, m: Measurement) -> None:
    """The warnings, and below them the notes, in the top left corner, on lines that fit the axes."""
    down = 6.0
    for name, flags, color in (("warnings", m.warnings, WARNING_COLOR),
                               ("notes", [f for f in m.all_flags if f not in m.warnings], NOTE_COLOR)):
        if not flags:
            continue
        lines = textwrap.wrap(f"{name}: {', '.join(flags)}", max(20, int(_width_in(ax) * FLAG_CHARACTERS_PER_IN)),
                              break_long_words=False, break_on_hyphens=False)
        text = ax.annotate("\n".join(lines), (0.0, 1.0), (7.0, -down), xycoords="axes fraction",
                           textcoords="offset points", ha="left", va="top", fontsize=9, color="white", gid=name,
                           bbox=dict(boxstyle="round,pad=0.35", fc=color, ec="none", alpha=0.85))
        text.set_in_layout(False)
        down += 11.5 * len(lines) + 10.0


def _crop(bbox: NDArray[np.float64],
          extent: tuple[float, float, float, float]) -> tuple[tuple[float, float], tuple[float, float]]:
    """x and y limits around the drop with the corners bbox, at least 0.45 times as high as wide (y
    reversed for image display), clipped to the image's extent (left, right, bottom, top)."""
    (x0, y0), (x1, y1) = bbox
    pad = 0.3 * max(x1 - x0, y1 - y0)
    left, right, top, bottom = x0 - pad, x1 + pad, y0 - 0.6 * pad, y1 + 0.6 * pad
    grow = max(0.0, 0.45 * (right - left) - (bottom - top)) / 2
    return ((max(left, extent[0]), min(right, extent[1])), (min(bottom + grow, extent[2]), max(top - grow, extent[3])))


def _draw_side(ax: Axes, r: SideResult, profile: Profile, in_file: Callable[[NDArray[np.float64]], NDArray[np.float64]],
               size: float, halo: list, in_legend: bool) -> None:
    """One side in the image file's pixels, to which in_file brings baseline coordinates."""
    contact = np.array(r.contact_xy)
    tangent = np.array(r.tangent_xy)
    length = 0.18 * size
    inward = 1.0 if r.side == "left" else -1.0

    curve = _fit_curve(r, profile.apex_h)
    if curve is not None:
        h = curve[:, 1]
        fitted = (h >= r.fit.get("h_lo", -np.inf)) & (h <= r.fit.get("h_hi", np.inf))
        ax.plot(*in_file(curve).T, color=FIT_COLOR, lw=1.5, ls=(0, (1, 1.5)),
                gid=f"{r.side}-extrapolation", label="fit, extrapolated" if in_legend else None)
        ax.plot(*in_file(curve[fitted]).T, color=FIT_COLOR, lw=5.0, alpha=0.7, solid_capstyle="butt",
                gid=f"{r.side}-fit", label=f"{r.method} fit, fitted part" if in_legend else None)
    line = np.array([contact - 0.25 * length * tangent, contact + length * tangent])
    ax.plot(*line.T, color=FIT_COLOR, lw=1.5, ls=(0, (5, 3)), path_effects=halo, gid=f"{r.side}-tangent",
            label="tangent" if in_legend else None)

    phi = np.radians(np.linspace(0.0, r.angle_deg, 60))
    along, up = profile.baseline.direction, profile.baseline.normal
    arc = contact + 0.4 * length * (np.outer(inward * np.cos(phi), along) + np.outer(np.sin(phi), up))
    ax.plot(*arc.T, color="white", lw=1.2, gid=f"{r.side}-arc")
    ax.plot(*contact, "o", ms=7, mfc=FIT_COLOR, mec="white", mew=1.2, zorder=5, gid=f"{r.side}-contact",
            label="contact point" if in_legend else None)

    ax.text(contact[0], contact[1] + LABEL_DOWN * size, f"{r.side} {r.angle_deg:.2f}° ± {r.uncertainty_deg:.2f}°",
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
