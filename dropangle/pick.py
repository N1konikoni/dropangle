"""Picking a region of interest and a baseline per image with the mouse: dropangle pick.

PickSession holds a run over several images: the image shown, its region and baseline points, and
the overrides CSV (dropangle.overrides) the values are written to. Its methods take data
coordinates, which are the image file's own pixel coordinates (x to the right, y down, origin at
the top-left pixel centre, as in dropangle.types), and key names. PickWindow draws a session on a
matplotlib figure and forwards the figure's mouse and key events to it. Both run without a display:
the session from coordinates, the window from events made on an Agg canvas. add_pick_command and
run_pick are the command line.
"""

from __future__ import annotations

import argparse
import math
import os
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import NDArray

from .api import measure
from .imageio import SUPPORTED_SUFFIXES, UNREAD_SUFFIXES, find_images, how_to_convert, read_gray
from .overlay import BASELINE_COLOR, show_text
from .overrides import Override, check_baseline, check_roi, match_overrides, read_overrides, write_override
from .types import BaselinePoints, Measurement, MeasurementError, Roi

if TYPE_CHECKING:
    from matplotlib.backend_bases import Event, KeyEvent, MouseEvent
    from matplotlib.figure import Figure

SAVE_KEYS = ("enter", "n")
SKIP_KEY = "s"
CLEAR_KEY = "r"
MEASURE_KEY = "m"
QUIT_KEY = "q"
KEYS = frozenset({*SAVE_KEYS, SKIP_KEY, CLEAR_KEY, MEASURE_KEY, QUIT_KEY})
"""The keys pick answers to; run_pick takes them out of matplotlib's own key bindings (s saves the
figure, q closes it and r resets the view there) while the window is open."""

HELP = ("drag: region of interest    click two points: baseline    Enter or n: save, next image    s: skip    "
        "r: clear    m: measure    q: quit\n"
        "zoom or pan with the toolbar to place the points closely; switch it off again to pick")

DRAG_MIN_PX = 6.0
"""A press and release further apart than this on the screen (display pixels) is a drag that sets
the region; closer together, a click that places a baseline point."""
BASELINE_DECIMALS = 1
"""Clicked baseline points are kept to 0.1 px, a tenth of the 1 px uncertainty that measure gives a
baseline it is given, so that the CSV stays readable."""
ROI_COLOR = "#ffd23f"
ERROR_COLOR = "#b3261e"
NOT_TEXT_SUFFIXES = frozenset(
    ".xlsx .xls .xlsm .xlsb .xltx .ods .numbers .docx .doc .odt .pages .pdf .pptx .ppt .odp .zip .gz .bz2 .xz .7z .rar "
    ".parquet .feather .h5 .hdf5 .mat .npy .npz .pkl .pickle .db .sqlite .mdb .accdb .sav .opj .opju".split())
"""Spreadsheets, documents, archives and data files that hold no plain text, and so no CSV."""
FIGURE_IN = (12.0, 8.0)
_ALONE = (0.05, 0.14, 0.92, 0.78)
_LEFT = (0.05, 0.14, 0.44, 0.78)
_RIGHT = (0.53, 0.14, 0.44, 0.78)


class PickSession:
    """A picking run over images, one at a time, writing to the overrides CSV at overrides.

    For the image shown, gray is its gray array (imageio.read_gray), name what the messages call it
    (the file name, or the path as given when another image of the run has the same name, as
    measure_many names its results), loaded the override found for it in the file when it was shown
    (None: no row), by_name whether that was a name row, roi the region (x0, y0, x1, y1) with x1 and
    y1 exclusive or None, points the baseline points placed so far (none, one or two), result the
    measurement made with the m key, and note a message for the user (note_is_error when it reports
    a problem). done is set after the last image or the q key. outcomes maps the index of each image
    dealt with to "saved", "skipped", "unchanged" (nothing to write) or "unreadable".

    An image is saved as a path row (overrides.write_override), so images of the same name in
    different folders each keep their own. One that a hand-written name row matches opens with that
    row's values; saving adds its path row, which wins when measuring, and leaves the name row as it
    is. Images that cannot be read are reported on stderr and passed over.
    """

    def __init__(self, images: Sequence[str | os.PathLike[str]],
                 overrides: str | os.PathLike[str] = "overrides.csv") -> None:
        self.images = [Path(p) for p in images]
        if not self.images:
            raise ValueError("no images to pick")
        names = Counter(p.name for p in self.images)
        self._names = [p.name if names[p.name] == 1 else str(p) for p in self.images]
        self.overrides = Path(overrides)
        self.index = -1
        self.outcomes: dict[int, str] = {}
        self.done = False
        self.gray: NDArray[np.float64] = np.zeros((0, 0))
        self.name = ""
        self.loaded: Override | None = None
        self.by_name = False
        self.roi: Roi | None = None
        self.points: list[tuple[float, float]] = []
        self.result: Measurement | None = None
        self.note = ""
        self.note_is_error = False
        self._advance()

    @property
    def baseline(self) -> BaselinePoints | None:
        """The two baseline points, or None while fewer are placed."""
        return (self.points[0], self.points[1]) if len(self.points) == 2 else None

    def drag(self, xa: float, ya: float, xb: float, yb: float) -> None:
        """Set the region to the whole pixels that the rectangle with corners (xa, ya) and (xb, yb)
        covers, in either corner order, clipped to the image.

        Pixel (i, j) spans i - 0.5 to i + 0.5 in x, so x0 = floor(xa + 0.5) and the exclusive
        x1 = ceil(xb + 0.5); likewise in y. A region that check_roi refuses (smaller than
        imageio.MIN_SIZE_PX) leaves the previous one and says why.
        """
        height, width = self.gray.shape
        xa, xb = sorted(min(max(float(v), -0.5), width - 0.5) for v in (xa, xb))
        ya, yb = sorted(min(max(float(v), -0.5), height - 0.5) for v in (ya, yb))
        try:
            roi = check_roi((math.floor(xa + 0.5), math.floor(ya + 0.5), math.ceil(xb + 0.5), math.ceil(yb + 0.5)))
        except ValueError as exc:
            self._say(f"{exc}; drag a larger one", error=True)
            return
        self.roi, self.result = roi, None
        self._say("")

    def click(self, x: float, y: float) -> None:
        """Place a baseline point at (x, y); a click outside the image is ignored.

        The second point completes the line unless check_baseline refuses it (too close to the
        first, or too steep), which says why and keeps the first. A click after two points starts a
        new line.
        """
        height, width = self.gray.shape
        if not (-0.5 <= x <= width - 0.5 and -0.5 <= y <= height - 0.5):
            return
        point = (round(float(x), BASELINE_DECIMALS) + 0.0, round(float(y), BASELINE_DECIMALS) + 0.0)
        points = [*self.points, point] if len(self.points) < 2 else [point]
        if len(points) == 2:
            try:
                check_baseline(points)
            except ValueError as exc:
                self._say(f"second point not taken: {exc}", error=True)
                return
        self.points, self.result = points, None
        self._say("")

    def key(self, name: str | None) -> bool:
        """Act on a key press: Enter or n saves the image's row and shows the next image, s goes on
        without saving, r clears the region and the baseline, m measures with them, q stops.
        Returns whether the key was one of these (others are left to the window)."""
        if self.done or name not in KEYS:
            return False
        if name in SAVE_KEYS:
            self._save()
        elif name == SKIP_KEY:
            self._finish("skipped", f"{self.name}: skipped")
        elif name == CLEAR_KEY:
            self.roi, self.points, self.result = None, [], None
            self._say("cleared: Enter saves the row without a region and baseline" if self.loaded else "")
        elif name == MEASURE_KEY:
            self._measure()
        else:
            self.done = True
        return True

    def describe(self) -> str:
        """The region and baseline as they stand, in a line."""
        region = "region: whole image" if self.roi is None else "region {} {} {} {}".format(*self.roi)
        if not self.points:
            baseline = "baseline: fitted"
        elif len(self.points) == 1:
            baseline = "baseline: ({:.1f}, {:.1f}), click the second point".format(*self.points[0])
        else:
            baseline = "baseline ({:.1f}, {:.1f}) to ({:.1f}, {:.1f})".format(*self.points[0], *self.points[1])
        return f"{region}, {baseline}"

    def summary(self) -> str:
        """What the run wrote, in a line."""
        counts = Counter(self.outcomes.values())
        saved = counts["saved"]
        parts = [f"{saved} row{'s' if saved != 1 else ''} written to {self.overrides}" if saved
                 else f"no rows written to {self.overrides}"]
        for outcome, label in (("skipped", "skipped"), ("unchanged", "with nothing picked"),
                               ("unreadable", "unreadable")):
            if counts[outcome]:
                parts.append(f"{counts[outcome]} {label}")
        if left := len(self.images) - len(self.outcomes):
            parts.append(f"{left} not done")
        return ", ".join(parts)

    def _problem(self) -> str | None:
        """Why the current values cannot be saved or measured, or None."""
        if len(self.points) == 1:
            return "click the second baseline point first, or press r to clear"
        if self.roi is not None:
            height, width = self.gray.shape
            x0, y0, x1, y1 = self.roi
            if x1 > width or y1 > height:
                return (f"the region ({x0}, {y0}, {x1}, {y1}) does not fit in this {width} x {height} px image; "
                        f"drag a new one or press r")
        return None

    def _save(self) -> None:
        if problem := self._problem():
            self._say(problem, error=True)
            return
        if self.roi is None and not self.points and self.loaded is None:
            self._finish("unchanged", f"{self.name}: nothing picked, no row written")
            return
        try:
            write_override(self.overrides, self.images[self.index], self.roi, self.baseline)
        except (OSError, ValueError) as exc:
            self._say(f"cannot write {self.overrides}: {exc}", error=True)
            return
        self._finish("saved", f"{self.name}: saved {self.describe()}")

    def _measure(self) -> None:
        if problem := self._problem():
            self._say(problem, error=True)
            return
        try:
            self.result = measure(self.images[self.index], roi=self.roi, baseline=self.baseline)
        except ValueError as exc:
            self.result = None
            self._say(f"measure failed: {exc}", error=True)
            return
        self._say(_angles(self.result))

    def _finish(self, outcome: str, line: str) -> None:
        self.outcomes[self.index] = outcome
        print(line, flush=True)
        self._advance()

    def _advance(self) -> None:
        """Show the next image that can be read, or end the run."""
        self.index += 1
        while self.index < len(self.images):
            try:
                self.gray = read_gray(self.images[self.index])
            except MeasurementError as exc:
                print(f"dropangle: error: {exc}; skipped", file=sys.stderr, flush=True)
                self.outcomes[self.index] = "unreadable"
                self.index += 1
                continue
            self._load()
            return
        self.done = True

    def _load(self) -> None:
        """Take the shown image's row from the overrides file, where it has one."""
        rows: dict[str, Override] = {}
        self.name = self._names[self.index]
        self.result = None
        self._say("")
        if self.overrides.exists():
            try:
                rows = read_overrides(self.overrides)
            except (OSError, ValueError) as exc:
                self._say(f"existing rows not loaded: {exc}", error=True)
        self.loaded = match_overrides(rows, [self.images[self.index]])[0]
        self.roi = self.loaded.roi if self.loaded is not None else None
        self.points = list(self.loaded.baseline) if self.loaded is not None and self.loaded.baseline else []
        row = next((key for key, override in rows.items() if override is self.loaded), None)
        self.by_name = row is not None and Path(row).name == row
        if problem := self._problem():
            self._say(f"row in {self.overrides.name}: {problem}", error=True)
        elif self.by_name:
            self._say(f"values from the row {row} of {self.overrides.name}, which matches any image of that name; "
                      f"Enter saves a row for this image alone")

    def _say(self, note: str, error: bool = False) -> None:
        self.note, self.note_is_error = note, error


def _angles(m: Measurement) -> str:
    sides = [f"{r.side} {r.angle_deg:.2f}° ± {r.uncertainty_deg:.2f}°" for r in (m.left, m.right) if r is not None]
    found = m.warnings
    return (f"measured: {', '.join(sides)}, mean {m.mean_deg:.2f}°; "
            + (f"warnings: {', '.join(found)}" if found else "no warnings"))


class PickWindow:
    """Draws a PickSession on a matplotlib figure and forwards the figure's events to it.

    figure is any Figure with a canvas: one from pyplot on an interactive backend for dropangle
    pick, or one on an Agg canvas whose events are made with matplotlib.backend_bases.MouseEvent and
    KeyEvent and passed to figure.canvas.callbacks.process. The whole image is shown at its full
    resolution (not averaged over blocks as for measuring) with imshow's pixel-centred extent, so
    that data coordinates are the file's pixel coordinates. The region is drawn along the edges of
    the pixels it holds, the baseline through its points across the image. After the m key the
    overlay of the measurement (overlay.plot) stands beside the image until the region or baseline
    changes. While the toolbar's zoom or pan holds the mouse, the window ignores it. When the
    session is done the figure is closed, if pyplot manages it.
    """

    def __init__(self, session: PickSession, figure: Figure) -> None:
        self.session = session
        self.figure = figure
        self.ax = figure.add_axes(_ALONE)
        self.result_ax = figure.add_axes(_RIGHT, visible=False)
        self.title = figure.text(0.5, 0.985, "", ha="center", va="top", fontsize=12)
        self.status = figure.text(0.01, 0.075, "", va="bottom", fontsize=10, wrap=True)
        figure.text(0.01, 0.012, HELP, va="bottom", fontsize=9, color="0.3")
        self._press: tuple[float, float, float, float] | None = None
        self._index: int | None = None
        self._result: Measurement | None = None
        for name, handler in (("button_press_event", self._on_press), ("motion_notify_event", self._on_motion),
                              ("button_release_event", self._on_release), ("key_press_event", self._on_key),
                              ("close_event", self._on_close)):
            # The canvas keeps bound methods only weakly; a closure keeps the window alive with its figure.
            figure.canvas.mpl_connect(name, lambda event, handler=handler: handler(event))
        self.refresh()

    def refresh(self) -> None:
        """Bring the figure up to the session's state."""
        s = self.session
        if s.done:
            if self.figure.canvas.manager is not None:
                from matplotlib import pyplot

                pyplot.close(self.figure)
            return
        if s.index != self._index:
            self._show_image()
        if s.roi is None:
            self._roi.set_visible(False)
        else:
            x0, y0, x1, y1 = s.roi
            self._roi.set_bounds(x0 - 0.5, y0 - 0.5, x1 - x0, y1 - y0)
            self._roi.set_visible(True)
        self._marks.set_data([p[0] for p in s.points], [p[1] for p in s.points])
        if (baseline := s.baseline) is not None:
            (xa, ya), (xb, yb) = baseline
            ends = np.array([-0.5, s.gray.shape[1] - 0.5])
            self._line.set_data(ends, ya + (yb - ya) / (xb - xa) * (ends - xa))
        else:
            self._line.set_data([], [])
        show_text(self.status, f"{s.describe()}\n{s.note}" if s.note else s.describe())
        self.status.set_color(ERROR_COLOR if s.note_is_error else "black")
        self._show_result()
        self.figure.canvas.draw_idle()

    def _show_image(self) -> None:
        from matplotlib.patches import Rectangle

        s = self.session
        height, width = s.gray.shape
        ax = self.ax
        ax.clear()
        ax.imshow(s.gray, cmap="gray", vmin=0.0, vmax=1.0, origin="upper")
        ax.set_autoscale_on(False)
        ax.tick_params(labelsize=8)
        self._roi = ax.add_patch(Rectangle((0, 0), 0, 0, fill=False, ec=ROI_COLOR, lw=1.5, visible=False))
        self._drag = ax.add_patch(Rectangle((0, 0), 0, 0, fill=False, ec=ROI_COLOR, lw=1.0, ls="--", visible=False))
        (self._line,) = ax.plot([], [], color=BASELINE_COLOR, lw=1.2)
        (self._marks,) = ax.plot([], [], "o", ls="none", ms=6, mfc=BASELINE_COLOR, mec="white", mew=1.0)
        loaded = f"    row loaded from {s.overrides.name}" if s.loaded is not None else ""
        loaded += " by file name" if s.by_name else ""
        show_text(self.title, f"{s.name}    image {s.index + 1} of {len(s.images)}, {width} x {height} px{loaded}")
        if (toolbar := self.figure.canvas.toolbar) is not None:
            toolbar.update()
        self._press = None
        self._index = s.index

    def _show_result(self) -> None:
        result = self.session.result
        if result is self._result:
            return
        self._result = result
        self.result_ax.clear()
        self.result_ax.set_visible(result is not None)
        self.ax.set_position(_ALONE if result is None else _LEFT)
        if result is not None:
            from .overlay import plot

            plot(result, self.session.gray, ax=self.result_ax)
            if (legend := self.result_ax.get_legend()) is not None:
                legend.remove()

    def _data(self, event: MouseEvent) -> tuple[float, float]:
        """The event's data coordinates on the image axes; outside them, those of the nearest point
        on their edge."""
        if event.inaxes is self.ax and event.xdata is not None:
            return float(event.xdata), float(event.ydata)
        box = self.ax.bbox
        xy = (min(max(event.x, box.x0), box.x1), min(max(event.y, box.y0), box.y1))
        x, y = self.ax.transData.inverted().transform(xy)
        return float(x), float(y)

    @staticmethod
    def _dragged(press: tuple[float, float, float, float], event: MouseEvent) -> bool:
        return math.hypot(event.x - press[0], event.y - press[1]) >= DRAG_MIN_PX

    def _on_press(self, event: MouseEvent) -> None:
        from matplotlib.backend_bases import MouseButton

        if (self.session.done or event.inaxes is not self.ax or event.button != MouseButton.LEFT
                or self.figure.canvas.widgetlock.locked()):
            return
        self._press = (event.x, event.y, *self._data(event))

    def _on_motion(self, event: MouseEvent) -> None:
        if self._press is None or event.x is None or not self._dragged(self._press, event):
            return
        xa, ya = self._press[2:]
        xb, yb = self._data(event)
        self._drag.set_bounds(min(xa, xb), min(ya, yb), abs(xb - xa), abs(yb - ya))
        self._drag.set_visible(True)
        self.figure.canvas.draw_idle()

    def _on_release(self, event: MouseEvent) -> None:
        if self._press is None or event.x is None:
            return
        press, self._press = self._press, None
        xa, ya = press[2:]
        dragged = self._dragged(press, event)
        self._drag.set_visible(False)
        if dragged:
            self.session.drag(xa, ya, *self._data(event))
        else:
            self.session.click(xa, ya)
        self.refresh()

    def _on_key(self, event: KeyEvent) -> None:
        if event.key == MEASURE_KEY and not self.session.done:
            self.status.set_text("measuring ...")
            self.status.set_color("black")
            self.figure.canvas.draw()
            self.figure.canvas.flush_events()
        if self.session.key(event.key):
            self.refresh()

    def _on_close(self, event: Event) -> None:
        if not self.session.done:
            self.session.key(QUIT_KEY)


def add_pick_command(subparsers: argparse._SubParsersAction) -> argparse.ArgumentParser:
    """Add the pick command to the dropangle command line's subparsers; returns its parser."""
    p = subparsers.add_parser(
        "pick", help="pick a region of interest and a baseline per image with the mouse",
        description="Show each image in a window: drag a rectangle for the region of interest and click two points "
                    "on the substrate line for the baseline (either may be left out), then press Enter or n to "
                    "write the image's row to the overrides file and go on, s to skip the image, r to clear, m to "
                    "measure with the values and see the result, q to stop. Rows name their image by its path "
                    "from the folder of the overrides file. The image's existing row is shown and replaced; other "
                    "rows are kept. Use the file with dropangle measure --overrides.")
    p.add_argument("paths", nargs="+", metavar="IMAGE", help="image file (PNG, JPEG, BMP, TIFF) or folder of images")
    p.add_argument("--overrides", type=Path, default=Path("overrides.csv"), metavar="CSV",
                   help="the overrides file to read and write (default: overrides.csv in the current folder)")
    return p


def check_csv_name(option: str, path: Path) -> None:
    """Raise ValueError when the CSV file that option names has the suffix of an image or of another file
    that holds no text, which the program for that suffix would then refuse to open."""
    suffix = path.suffix.lower()
    if suffix in SUPPORTED_SUFFIXES or suffix in UNREAD_SUFFIXES:
        raise ValueError(f"{option} must name a CSV file, not an image: {path}")
    if suffix in NOT_TEXT_SUFFIXES:
        raise ValueError(f"{option} must name a CSV file, not a {suffix} file: {path}; name it "
                         f"{path.with_suffix('.csv')} (spreadsheet programs open CSV files)")


def run_pick(args: argparse.Namespace) -> int:
    """Run dropangle pick with the arguments of add_pick_command.

    Returns 0, or 1 when an image could not be read; 2, after a one-line message on stderr, for a
    missing file, a file that is not an image, an overrides file that cannot be read, or when
    matplotlib cannot open a window (no display, or a non-interactive backend such as Agg).
    """
    target = Path(args.overrides)
    try:
        found = find_images(args.paths)
        check_csv_name("--overrides", target)
    except ValueError as exc:
        return _error(str(exc))
    images = found.images
    if others := [p for p in images if p.suffix.lower() not in SUPPORTED_SUFFIXES]:
        suffix = others[0].suffix.lower()
        way = f"; {how_to_convert([suffix])}" if suffix in UNREAD_SUFFIXES else ""
        return _error(f"not an image file ({', '.join(SUPPORTED_SUFFIXES)}): {others[0]}{way}")
    if not target.parent.is_dir():
        return _error(f"cannot write {target}: the folder {target.parent} does not exist")
    if target.exists():
        try:
            read_overrides(target)
        except OSError as exc:
            return _error(f"cannot read the overrides file {target}: {exc.strerror or exc}")
        except ValueError as exc:
            return _error(str(exc))

    import matplotlib
    from matplotlib import pyplot

    keymaps = {name: [k for k in keys if k not in KEYS] for name, keys in matplotlib.rcParams.items()
               if name.startswith("keymap.")}
    with matplotlib.rc_context(keymaps):
        try:
            figure = pyplot.figure("dropangle pick", figsize=FIGURE_IN)
        except Exception as exc:  # each GUI toolkit fails in its own way without a display
            return _error(_no_window(f"opening it failed ({exc})"))
        if figure.canvas.required_interactive_framework is None:
            pyplot.close(figure)
            return _error(_no_window(f"matplotlib's backend {matplotlib.get_backend()} cannot open one"))
        if left_out := found.left_out():
            print(f"dropangle: note: {left_out}", file=sys.stderr)
        session = PickSession(images, target)
        if not session.done:
            PickWindow(session, figure)
            pyplot.show()
        pyplot.close(figure)
    print(session.summary())
    return 1 if "unreadable" in session.outcomes.values() else 0


def _no_window(reason: str) -> str:
    return (f"dropangle pick needs a window to show the images, and {reason}; run it in a desktop session (or set "
            f"MPLBACKEND to an interactive backend such as macosx, qtagg or tkagg), or give the values without "
            f"picking: dropangle measure --roi X0 Y0 X1 Y1 --baseline XA YA XB YB, or --overrides FILE with a CSV "
            f"of image,roi_x0,roi_y0,roi_x1,roi_y1,baseline_xa,baseline_ya,baseline_xb,baseline_yb")


def _error(message: str) -> int:
    print(f"dropangle: error: {message}", file=sys.stderr)
    return 2
