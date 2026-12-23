"""Shared test helpers: paths to the benchmark data and the reference table."""

from __future__ import annotations

import csv
import os
from pathlib import Path

os.environ.setdefault("MPLBACKEND", "Agg")

REPO = Path(__file__).resolve().parent.parent
BENCHMARK = REPO / "benchmark"
IMAGES = BENCHMARK / "images"


def reference() -> dict[str, dict[str, float]]:
    """image name -> {'left': ..., 'right': ..., 'mean': ...} for the 42 labelled images."""
    with open(BENCHMARK / "imagej_reference.csv", newline="") as fh:
        return {r["image"]: {"left": float(r["left_deg"]), "right": float(r["right_deg"]), "mean": float(r["mean_deg"])}
                for r in csv.DictReader(fh)}
