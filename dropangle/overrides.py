"""Per-image region of interest and baseline, and the overrides CSV that holds them.

measure takes roi=(x0, y0, x1, y1) and baseline=((xa, ya), (xb, yb)) in the image file's own
pixels; check_roi and check_baseline say whether such values can be used at all, before any image
is read. The overrides CSV gives them per image, one row each:

    image, roi_x0, roi_y0, roi_x1, roi_y1, baseline_xa, baseline_ya, baseline_xb, baseline_yb

An empty group of cells leaves that option to the batch-wide value. The image cell is either a file
name (no folder part) or a path. A name row matches any image of a batch with that name, but must not
match two different ones unless each has a path row. A path row matches the one image with that path,
taken from the folder of the CSV (of the file itself where the CSV is a link), so that it means the
same whichever folder the command is run in; it wins over a name row. Spaces around a cell do not
count. Letter case does, except on Windows, as in its file names.
"""

from __future__ import annotations

import contextlib
import csv
import math
import numbers
import os
import shutil
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from .imageio import MIN_SIZE_PX
from .scene import MAX_TILT_DEG
from .types import BaselinePoints, Roi

COLUMNS = ("image", "roi_x0", "roi_y0", "roi_x1", "roi_y1", "baseline_xa", "baseline_ya", "baseline_xb",
           "baseline_yb")
ROI_COLUMNS = COLUMNS[1:5]
BASELINE_COLUMNS = COLUMNS[5:]

MIN_BASELINE_SPAN_PX = 10.0
"""The two points of a given baseline lie at least this far apart, so that a click a pixel off
tilts the line by a few degrees at most."""


def check_roi(roi: object) -> Roi | None:
    """roi as a tuple of four ints (x0, y0, x1, y1), or None for None.

    Raises ValueError unless it holds four integers with x0 and y0 at least 0 and at least
    imageio.MIN_SIZE_PX between x0 and x1 and between y0 and y1 (x1 and y1 are exclusive).
    Whether it fits inside an image is checked when that image is read.
    """
    if roi is None:
        return None
    try:
        values = tuple(roi)
    except TypeError:
        values = ()
    if len(values) != 4 or not all(isinstance(v, numbers.Integral) and not isinstance(v, bool) for v in values):
        raise ValueError(f"the region of interest must be four integers x0 y0 x1 y1 in pixels, got {roi!r}")
    x0, y0, x1, y1 = (int(v) for v in values)
    if x0 < 0 or y0 < 0:
        raise ValueError(f"the region of interest ({x0}, {y0}, {x1}, {y1}) starts outside the image: x0 and y0 "
                         f"must be 0 or more")
    if x1 - x0 < MIN_SIZE_PX or y1 - y0 < MIN_SIZE_PX:
        raise ValueError(f"the region of interest ({x0}, {y0}, {x1}, {y1}) is {x1 - x0} x {y1 - y0} px; it must be "
                         f"at least {MIN_SIZE_PX} px wide and high (x1 and y1 are exclusive)")
    return x0, y0, x1, y1


def check_baseline(baseline: object) -> BaselinePoints | None:
    """baseline as ((xa, ya), (xb, yb)) of floats, or None for None.

    Raises ValueError unless it holds two points of finite numbers at least MIN_BASELINE_SPAN_PX
    apart on a line tilted at most scene.MAX_TILT_DEG.
    """
    if baseline is None:
        return None
    try:
        (xa, ya), (xb, yb) = baseline
        xa, ya, xb, yb = (float(v) for v in (xa, ya, xb, yb))
    except (TypeError, ValueError):
        raise ValueError(f"the baseline must be two points (xa, ya), (xb, yb) in pixels, got {baseline!r}") from None
    if not all(math.isfinite(v) for v in (xa, ya, xb, yb)):
        raise ValueError(f"the baseline points must be finite numbers, got ({xa:g}, {ya:g}) and ({xb:g}, {yb:g})")
    span = math.hypot(xb - xa, yb - ya)
    if span < MIN_BASELINE_SPAN_PX:
        raise ValueError(f"the baseline points ({xa:g}, {ya:g}) and ({xb:g}, {yb:g}) are {span:.1f} px apart; give two "
                         f"points at least {MIN_BASELINE_SPAN_PX:g} px apart on the substrate line")
    tilt = math.degrees(math.atan2(abs(yb - ya), abs(xb - xa)))
    if tilt > MAX_TILT_DEG:
        raise ValueError(f"the baseline through ({xa:g}, {ya:g}) and ({xb:g}, {yb:g}) is tilted {tilt:.1f} degrees; "
                         f"at most {MAX_TILT_DEG:g} degrees are accepted")
    return (xa, ya), (xb, yb)


@dataclass(frozen=True)
class Override:
    """One image's region of interest and baseline (None: not given), checked on creation with
    check_roi and check_baseline."""

    roi: Roi | None = None
    baseline: BaselinePoints | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "roi", check_roi(self.roi))
        object.__setattr__(self, "baseline", check_baseline(self.baseline))


def read_overrides(path: str | os.PathLike[str]) -> dict[str, Override]:
    """The rows of an overrides CSV in file order: a name row under its file name, a path row under
    the absolute path of its image (links resolved), so that the result means the same in any folder.

    The header must name exactly COLUMNS, in any order; missing cells at the end of a row count as
    empty, and blank lines are skipped. Raises OSError when the file cannot be read and ValueError,
    naming the file (and line), for a file that is not UTF-8 text or not CSV, a wrong header, an
    empty image cell, two rows for one name or one path, a group of cells only partly filled, a
    value that is not a number (an integer for the region of interest), or values that check_roi or
    check_baseline reject.
    """
    return {str(key): override for key, (_, override) in _read_rows(path).items()}


def _read_rows(path: str | os.PathLike[str]) -> dict[Path, tuple[str, Override]]:
    """The image cell and the override of each row of read_overrides, by _row_key."""
    folder = Path(path).resolve().parent
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.reader(fh)
        try:
            table = [(reader.line_num, cells) for cells in reader]
        except UnicodeDecodeError:
            raise ValueError(f"{path}: the overrides file is not UTF-8 text; save it as CSV UTF-8 (a file type of its "
                             f"own under Save As in Excel)") from None
        except csv.Error as exc:
            raise ValueError(f"{path}, line {reader.line_num}: cannot read this as CSV ({exc}); look for a quotation "
                             f"mark that is not closed") from None
    if not table:
        raise ValueError(f"{path}: the overrides file is empty; its first line must be {','.join(COLUMNS)}")
    names = [h.strip() for h in table[0][1]]
    missing = [c for c in COLUMNS if c not in names]
    unknown = [h for h in names if h not in COLUMNS]
    if missing or unknown or len(names) != len(COLUMNS):
        problem = "its cells are separated by semicolons, save it with commas" if any(";" in h for h in names) else (
            "; ".join(filter(None, (missing and f"missing {', '.join(missing)}",
                                    unknown and f"unknown {', '.join(unknown)}"))))
        raise ValueError(f"{path}, line 1: the header must name the columns {','.join(COLUMNS)}"
                         f"{f' ({problem})' if problem else ' once each'}")
    rows: dict[Path, tuple[str, Override]] = {}
    lines: dict[Path, int] = {}
    for line, cells in table[1:]:
        if not any(c.strip() for c in cells):
            continue
        if len(cells) > len(names):
            raise ValueError(f"{path}, line {line}: {len(cells)} cells, but the header names {len(names)} columns")
        row = {name: cell.strip() for name, cell in zip(names, [*cells, *[""] * (len(names) - len(cells))],
                                                         strict=True)}
        image = row["image"]
        if not image:
            raise ValueError(f"{path}, line {line}: the image cell is empty")
        try:
            key = _row_key(image, folder)
            if key in lines:
                raise ValueError(f"image {image} already has a row, on line {lines[key]}")
            roi = _group(row, ROI_COLUMNS, int, "an integer")
            points = _group(row, BASELINE_COLUMNS, float, "a number")
            rows[key] = image, Override(roi=roi, baseline=None if points is None else (points[:2], points[2:]))
        except ValueError as exc:
            raise ValueError(f"{path}, line {line}: {exc}") from None
        lines[key] = line
    return rows


def _group(row: dict[str, str], columns: tuple[str, ...], kind: type, what: str) -> tuple | None:
    """The values of a group of cells, or None when all are empty."""
    filled = [c for c in columns if row[c]]
    if not filled:
        return None
    if len(filled) < len(columns):
        empty = [c for c in columns if not row[c]]
        raise ValueError(f"{', '.join(empty)} empty while {', '.join(filled)} given; fill all of "
                         f"{', '.join(columns)} or none")
    values = []
    for c in columns:
        try:
            values.append(kind(row[c]))
        except ValueError:
            raise ValueError(f"{c} must be {what}, got {row[c]!r}") from None
    return tuple(values)


def write_override(path: str | os.PathLike[str], image: str | os.PathLike[str], roi: object = None,
                   baseline: object = None) -> None:
    """Set the path row of the image file image (a path from the current folder) in the overrides
    CSV at path: replace it where it exists, append it otherwise, keep every other row (a name row
    that matches the image too), and create the file when there is none.

    roi and baseline are checked as for measure (ValueError); None leaves the cells empty. An
    existing file that read_overrides rejects raises ValueError, and one that is read-only OSError;
    both are left as they are. The file is replaced in one step, so an interrupted write leaves the
    previous version; where path is a link, the file it leads to is replaced and the link stays.
    """
    name = Path(image).name
    if not name or name != name.rstrip():
        raise ValueError(f"not the path of an image file: {str(image)!r}")
    row = Override(roi=roi, baseline=baseline)
    target = Path(path).resolve()
    exists = target.exists()
    rows = _read_rows(path) if exists else {}
    rows[Path(image).resolve()] = _path_cell(image, target.parent), row
    if exists:
        with open(target, "r+b"):  # os.replace asks only for the folder's permission
            pass
    temporary = target.with_name(target.name + ".tmp")
    with open(temporary, "w", newline="", encoding=csv_encoding(cell for cell, _ in rows.values())) as fh:
        writer = csv.writer(fh)
        writer.writerow(COLUMNS)
        for cell, override in rows.values():
            writer.writerow([cell, *_cells(override)])
    if exists:
        shutil.copymode(target, temporary)
    os.replace(temporary, target)


def csv_encoding(names: Iterable[str]) -> str:
    """The encoding to write a CSV with these file names in: UTF-8, with a byte order mark when a name is not
    plain ASCII, as Excel takes the file for another encoding without it."""
    return "utf-8" if all(name.isascii() for name in names) else "utf-8-sig"


def _path_cell(image: str | os.PathLike[str], folder: Path) -> str:
    """The image cell of a path row in a CSV in folder: the path from there with forward slashes, or
    the absolute path where there is none (another drive).

    It starts with ./ where it would otherwise read back as a name row, for an image beside the
    CSV, or lose the space it starts with.
    """
    name, parent = Path(image).name, Path(image).parent.resolve()
    with contextlib.suppress(ValueError):
        parent = Path(os.path.relpath(parent, folder))
    cell = (parent / name).as_posix()
    return f"./{cell}" if cell == name or cell != cell.lstrip() else cell


def _cells(override: Override) -> list[str]:
    """The coordinate cells of a row; floats in their shortest form that reads back exactly."""
    roi = [str(v) for v in override.roi] if override.roi is not None else [""] * 4
    points = override.baseline
    baseline = [repr(v) for point in points for v in point] if points is not None else [""] * 4
    return roi + baseline


def _row_key(image: str, folder: Path = Path()) -> Path:
    """What an image cell or a mapping's key stands for: the file name, or the absolute path of the
    image, from folder, with links resolved. Rows for the same image have equal keys."""
    path = Path(image)
    return Path(image.strip()) if path.name == image else (folder / path).resolve()


def _file_keys(file: Path) -> tuple[Path, Path]:
    """The _row_key of a path row and of a name row for this file."""
    return file.resolve(), Path(file.name.strip())


def match_overrides(overrides: Mapping[str, Override], files: Sequence[Path]) -> list[Override | None]:
    """Each file's override, or None, by the rule in the module docstring. Relative paths among the
    keys of overrides are taken from the current folder (read_overrides gives absolute ones).

    Raises ValueError when a value is not an Override or a file-name key matches two different
    files of the batch that do not each have a path row (which one it was meant for cannot be told).
    """
    rows: dict[Path, Override] = {}
    for image, override in overrides.items():
        if not isinstance(override, Override):
            raise ValueError(f"the override for {image} must be a dropangle.overrides.Override, "
                             f"got {type(override).__name__}")
        rows[_row_key(image)] = override
    keys = [_file_keys(f) for f in files]
    same_name: dict[Path, set[Path]] = {}
    for path, name in keys:
        same_name.setdefault(name, set()).add(path)
    for name, paths in same_name.items():
        if name in rows and len(paths) > 1 and not paths <= rows.keys():
            listed = ", ".join(str(f) for f, key in zip(files, keys, strict=True) if key[1] == name)
            raise ValueError(f"the override row {name} matches {len(paths)} different images ({listed}); "
                             f"name each by its path instead")
    return [rows.get(path, rows.get(name)) for path, name in keys]


def unmatched_rows(overrides: Mapping[str, Override], files: Sequence[Path]) -> dict[str, Path | None]:
    """The keys of overrides that match none of files (the batch, as api.expand_paths lists it), such
    as a mistyped name or a folder that has moved, each with the file it differs from only in letter
    case, or None.

    measure_many leaves such rows unused and does not warn, since one table may serve several
    batches; the command line names them.
    """
    keys = {key: f for f in files for key in _file_keys(f)}
    any_case = {str(key).casefold(): f for key, f in keys.items()}
    return {image: any_case.get(str(key).casefold()) for image in overrides if (key := _row_key(image)) not in keys}
