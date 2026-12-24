"""Results as flat CSV rows, one per image."""

from __future__ import annotations

import csv
import os
from collections.abc import Iterable
from typing import TextIO

from .api import Failure
from .types import Measurement, SideResult

COLUMNS = ("source", "method", "scale_px_per_mm", "scale_source", "left_deg", "right_deg", "mean_deg", "left_unc_deg",
           "right_unc_deg", "tilt_deg", "baseline_residual_px", "left_contact_x", "left_contact_y", "right_contact_x",
           "right_contact_y", "base_width_mm", "height_mm", "volume_ul", "flags", "error")
TEXT_COLUMNS = frozenset({"source", "method", "scale_source", "flags", "error"})
"""Every other column holds a number, written with 6 decimals, or "nan" when it is missing."""


INFORMATIONAL_FLAGS = frozenset({"gravity_unknown", "foot_not_found", "baseline_from_gap_tips",
                                 "baseline_from_mirror_plane", "soft_substrate_edge", "baseline_given"})
"""Flags that say how a result was made rather than cast doubt on it: gravity_unknown on every
measurement made without a pixel scale, foot_not_found on most drops whose outline meets the
substrate without a visible fillet, the three baseline notes from the silhouette stage, whose
doubt enters each side's uncertainty through Baseline.height_sd_px (and so the "uncertain" flag
where it matters for the angle), and baseline_given on every measurement whose baseline the caller
gave (measure's baseline), whose height_sd_px grows where the outline ends above that line. Every
other flag is a warning."""


def all_flags(measurement: Measurement) -> tuple[str, ...]:
    """The measurement's flags, then each side's flags prefixed with the side ("left:near_border")."""
    side_flags = (f"{r.side}:{flag}" for r in (measurement.left, measurement.right) if r is not None
                  for flag in r.flags)
    return (*measurement.flags, *side_flags)


def warnings(measurement: Measurement) -> tuple[str, ...]:
    """all_flags without the INFORMATIONAL_FLAGS: the reasons to doubt the measurement."""
    return tuple(f for f in all_flags(measurement) if f.split(":")[-1] not in INFORMATIONAL_FLAGS)


def row(result: Measurement | Failure) -> dict[str, str]:
    """The CSV row of one result, keyed by COLUMNS."""
    if isinstance(result, Failure):
        cells: dict[str, object] = {"source": result.source, "error": result.message}
    else:
        m = result
        cells = {"source": m.source, "method": m.method, "scale_px_per_mm": m.scale_px_per_mm,
                 "scale_source": m.scale_source, "mean_deg": m.mean_deg, "tilt_deg": m.baseline.tilt_deg,
                 "baseline_residual_px": m.baseline.residual_px, "base_width_mm": m.base_width_mm,
                 "height_mm": m.height_mm, "volume_ul": m.volume_ul, "flags": ";".join(all_flags(m)),
                 **_side_cells(m, m.left, "left"), **_side_cells(m, m.right, "right")}
    return {c: _cell(c, cells.get(c)) for c in COLUMNS}


def _side_cells(m: Measurement, r: SideResult | None, side: str) -> dict[str, float]:
    """The side's columns; the contact point in the image file's own pixels."""
    if r is None:
        return {}
    x, y = m.to_image(r.contact_xy)
    return {f"{side}_deg": r.angle_deg, f"{side}_unc_deg": r.uncertainty_deg, f"{side}_contact_x": x,
            f"{side}_contact_y": y}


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
    """Write one row per result to a UTF-8 CSV file, consuming the iterable as it goes."""
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = writer(fh)
        for result in results:
            w.writerow(row(result))
            fh.flush()
