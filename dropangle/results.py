"""Results as flat CSV rows, one per image."""

from __future__ import annotations

import codecs
import csv
import math
import os
from collections.abc import Iterable
from typing import TextIO

from .api import Failure
from .types import LIQUIDS, Liquid, Measurement, SideResult

COLUMNS = ("source", "method", "liquid", "scale_px_per_mm", "scale_source", "left_deg", "right_deg", "mean_deg",
           "left_unc_deg", "right_unc_deg", "tilt_deg", "baseline_residual_px", "left_contact_x", "left_contact_y",
           "right_contact_x", "right_contact_y", "base_width_mm", "height_mm", "volume_ul", "flags", "error",
           "warnings", "left_rms_px", "right_rms_px", "density_kg_m3", "surface_tension_mn_m", "roi",
           "baseline_points", "image_width", "image_height", "image_sha256", "dropangle_version")
TEXT_COLUMNS = frozenset({"source", "method", "liquid", "scale_source", "flags", "error", "warnings", "roi",
                          "baseline_points", "image_sha256", "dropangle_version"})
"""Every other column holds a number, written with 6 decimals, or "nan" when it is missing."""


def row(result: Measurement | Failure) -> dict[str, str]:
    """The CSV row of one result, keyed by COLUMNS."""
    from . import __version__

    cells: dict[str, object] = {"source": result.source, "dropangle_version": __version__}
    if isinstance(result, Failure):
        cells["error"] = result.message
    else:
        m = result
        cells |= {"method": m.method, "liquid": _liquid_name(m.liquid),
                  "scale_px_per_mm": m.scale_px_per_mm, "scale_source": m.scale_source, "mean_deg": m.mean_deg,
                  "tilt_deg": m.baseline.tilt_deg, "baseline_residual_px": m.baseline.residual_px,
                  "base_width_mm": m.base_width_mm, "height_mm": m.height_mm, "volume_ul": m.volume_ul,
                  "flags": ";".join(m.all_flags), "warnings": ";".join(m.warnings), "roi": _numbers(m.roi),
                  "baseline_points": _numbers([v for point in m.baseline_points or () for v in point]),
                  "image_sha256": m.image_sha256,
                  **_side_cells(m.left, "left", m.image_step), **_side_cells(m.right, "right", m.image_step)}
        if m.liquid is not None:
            cells |= {"density_kg_m3": m.liquid.density_kg_m3,
                      "surface_tension_mn_m": 1e3 * m.liquid.surface_tension_n_m}
        if m.image_size is not None:
            cells |= {"image_width": m.image_size[0], "image_height": m.image_size[1]}
    return {c: _cell(c, cells.get(c)) for c in COLUMNS}


def _liquid_name(liquid: Liquid | None) -> str:
    """The liquid's name in LIQUIDS ("water"), its own name for any other, "" for a method that uses none."""
    if liquid is None:
        return ""
    return next((name for name, known in LIQUIDS.items() if known == liquid), liquid.name)


def _numbers(values: Iterable[float] | None) -> str:
    """Numbers as they are typed after --roi or --baseline."""
    return " ".join(f"{v:.10g}" for v in values or ())


def _side_cells(r: SideResult | None, side: str, step: int) -> dict[str, float]:
    """The side's columns; the contact point and the misfit of the fit in the image file's own pixels, of which
    the image was measured on blocks of step x step."""
    if r is None:
        return {}
    x, y = r.contact_xy
    return {f"{side}_deg": r.angle_deg, f"{side}_unc_deg": r.uncertainty_deg, f"{side}_contact_x": x,
            f"{side}_contact_y": y, f"{side}_rms_px": r.fit.get("rms_px", math.nan) * step}


def _cell(column: str, value: object) -> str:
    if column in TEXT_COLUMNS:
        return "" if value is None else str(value)
    return "nan" if value is None else f"{float(value):.6f}"


def writer(file: TextIO) -> csv.DictWriter:
    """A CSV writer over COLUMNS that has written the header; pass it row(result)."""
    w = csv.DictWriter(file, COLUMNS)
    w.writeheader()
    return w


def write_csv(results: Iterable[Measurement | Failure], path: str | os.PathLike[str]) -> None:
    """Write one row per result to a UTF-8 CSV file, consuming the iterable as it goes. A file with text beyond
    ASCII, such as a Chinese file name, gets a byte order mark at the end (mark_for_excel)."""
    fh = open(path, "w", newline="", encoding="utf-8")
    try:
        with fh:
            w = writer(fh)
            for result in results:
                w.writerow(row(result))
                fh.flush()
    finally:
        mark_for_excel(path)


def mark_for_excel(path: str | os.PathLike[str]) -> None:
    """Put a byte order mark before a finished UTF-8 file that is not plain ASCII: Excel takes the file for
    another encoding without it."""
    if not os.path.isfile(path):  # such as /dev/stdout
        return
    with open(path, "r+b") as fh:
        content = fh.read()
        if not content.isascii():
            fh.seek(0)
            fh.write(codecs.BOM_UTF8 + content)
