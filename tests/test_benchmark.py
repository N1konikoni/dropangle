"""The labelled benchmark (acceptance criterion B1) and robustness to rotation and noise (B4)."""

from __future__ import annotations

import csv
import sys

import numpy as np
import pytest
from conftest import BENCHMARK, IMAGES
from skimage.transform import rotate

sys.path.insert(0, str(BENCHMARK))
import run_benchmark  # noqa: E402

from dropangle.api import measure  # noqa: E402
from dropangle.imageio import read_gray  # noqa: E402

ROBUSTNESS_IMAGES = ("cfrp-4ul-2", "cfrp-8ul-5", "cfrp-12ul-7", "al-4ul-6", "al-8ul-3", "al-12ul-4")


@pytest.fixture(scope="module")
def rows() -> list[run_benchmark.Row]:
    return run_benchmark.run(IMAGES)


def test_no_image_fails(rows: list[run_benchmark.Row]) -> None:
    assert len(rows) == 48
    assert not run_benchmark.failures(rows), [(r.image, r.error) for r in run_benchmark.failures(rows)]


def test_agreement_with_imagej(rows: list[run_benchmark.Row]) -> None:
    overall = run_benchmark.summarize(rows)["overall"]
    assert overall["mean"]["n"] == 42
    assert overall["mean"]["mae"] <= 1.0, overall["mean"]
    assert overall["left"]["mae"] <= 1.1, overall["left"]
    assert overall["right"]["mae"] <= 1.1, overall["right"]


def test_no_photograph_changes(rows: list[run_benchmark.Row]) -> None:
    """The angles of all 48 photographs, by circle and by auto with the volume, are those of benchmark/results.csv.
    When they change for a good reason, run benchmark/run_benchmark.py and say so in the changelog."""
    with open(BENCHMARK / "results.csv", newline="") as fh:
        recorded = {r["image"]: r for r in csv.DictReader(fh)}
    volume_rows = run_benchmark.run(IMAGES, method="auto", nominal_volumes=True)
    moved = [(r.image, column, r.measured[q], recorded[r.image][column])
             for prefix, results in (("", rows), ("yl_", volume_rows)) for r in results for q in ("left", "right")
             if abs(r.measured[q] - float(recorded[r.image][column := f"{prefix}{q}_deg"])) > 0.02]
    assert len(recorded) == 48 and not moved, moved


@pytest.fixture(scope="module")
def originals() -> dict[str, tuple[np.ndarray, object]]:
    out = {}
    for name in ROBUSTNESS_IMAGES:
        gray = read_gray(IMAGES / f"{name}.png")
        out[name] = (gray, measure(gray))
    return out


def _change(before, after) -> tuple[float, float]:
    return after.left.angle_deg - before.left.angle_deg, after.right.angle_deg - before.right.angle_deg


@pytest.mark.parametrize("degrees", [-2.0, 2.0])
@pytest.mark.parametrize("name", ROBUSTNESS_IMAGES)
def test_rotation_changes_angles_little(originals, name: str, degrees: float) -> None:
    gray, before = originals[name]
    after = measure(np.clip(rotate(gray, degrees, order=3, mode="edge"), 0.0, 1.0))
    assert after.baseline.tilt_deg - before.baseline.tilt_deg == pytest.approx(degrees, abs=0.1)
    left, right = _change(before, after)
    assert abs(left) <= 0.2 and abs(right) <= 0.2, (left, right)


@pytest.mark.parametrize("name", ROBUSTNESS_IMAGES)
def test_noise_changes_angles_little(originals, name: str) -> None:
    gray, before = originals[name]
    noisy = gray + np.random.default_rng(7).normal(0.0, 10 / 255, gray.shape)
    after = measure(np.clip(np.rint(noisy * 255), 0, 255).astype(np.uint8))
    left, right = _change(before, after)
    assert abs(left) <= 0.5 and abs(right) <= 0.5, (left, right)
