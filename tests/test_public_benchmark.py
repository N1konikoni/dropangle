"""Accuracy on the public datasets of benchmark/public, run only where fetch.py has put them:

    python benchmark/public/fetch.py
    python -m pytest -s tests/test_public_benchmark.py      (-s prints each target and result)

The targets are what the code achieved when they were last set, rounded up: they catch
regressions and claim nothing more. In scope, no image may be a silent gross error (a side more
than 10 degrees off the exact angle, or a mean angle more than 10 degrees outside the reference
angles, without a warning flag) and none may crash, apart from the KNOWN_SILENT images, each with
its reason. Every flag is a warning except dropangle.types.INFORMATIONAL_FLAGS.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass

import pytest
from conftest import BENCHMARK

sys.path.insert(0, str(BENCHMARK / "public"))
import fetch  # noqa: E402
import run as public  # noqa: E402

CATALOG = fetch.load()
FETCHED = [n for n in CATALOG if fetch.ready(fetch.DATA, CATALOG, n)] if fetch.DATA.is_dir() else []
pytestmark = pytest.mark.skipif(not FETCHED, reason="public datasets not fetched; run benchmark/public/fetch.py")


@dataclass(frozen=True)
class Target:
    """In-scope limits. mae: per side against the exact angle, or, with a reference, of the mean
    angle against it; failed: images that may fail to measure; bias: the size of the mean error."""

    mae: float
    failed: int
    reference: str | None = None
    bias: float | None = None


TARGETS = {
    ("sorec", "auto"): Target(mae=0.65, failed=0, bias=0.1),
    ("alkhalid", "auto"): Target(mae=0.25, failed=1, bias=0.1),
    ("haze", "auto"): Target(mae=5.35, failed=71, reference="ImageJ ellipse"),
    ("paired", "auto"): Target(mae=12.5, failed=11, reference="SmartDrop"),
    ("pompffe", "auto"): Target(mae=5.25, failed=4, reference="goniometer, mean of 12 drops"),
    ("sorec", "circle"): Target(mae=7.35, failed=0),
    ("alkhalid", "circle"): Target(mae=3.05, failed=1),
    ("haze", "circle"): Target(mae=5.55, failed=72, reference="ImageJ ellipse"),
    ("paired", "circle"): Target(mae=18.8, failed=12, reference="SmartDrop"),
    ("pompffe", "circle"): Target(mae=3.95, failed=4, reference="goniometer, mean of 12 drops"),
    ("alkhalid", "young-laplace"): Target(mae=0.25, failed=1),
    ("pompffe", "young-laplace"): Target(mae=5.25, failed=4, reference="goniometer, mean of 12 drops"),
}
"""pompffe auto was 5.2 in 0.1.0, when a side of POM formamida (3) and of POM water (11) failed by chance
of the iteration. Both are now measured, badly (the outline there holds a piece of the substrate edge),
with poor_fit and uncertain. haze may fail one photograph more than in 0.2.0: in quartz_water_3-3.png a
speck was measured beside a larger object that the border cuts."""

KNOWN_SILENT = {
    ("haze", "600K_1000x/112216_600K_1000xplasma/water-2-1.bmp"):
        "the reference does not fit the image: the drop's own width and height give 2 atan(2h/w) = 65 deg, the "
        "sheet's row says 46, and the next four shots of the same drop measure 48 to 45 deg",
    ("paired", "CSA_Image_Data_S3_Cases_041_080/case_073/original.png"):
        "the drop goes on below the baseline into a glow band at about 5 % contrast, which the silhouette stage "
        "does not see; the angle reads about 18 deg low",
    ("pompffe", "PTFE/PTFE 1-bromonaphthalene (2).jpg"):
        "translucent drop whose outline turns inwards near the substrate; the reference is the mean of 12 drops "
        "not linked to the images, and images (1) to (6) all read 78 to 81 deg against it",
}
"""In-scope silent gross errors that are understood, with the reason. A new one fails the test."""


@pytest.fixture(scope="module")
def readings() -> dict[str, public.Reading]:
    return public.read(fetch.DATA, FETCHED)


@pytest.fixture(scope="module", params=sorted({method for _, method in TARGETS}))
def evaluation(request, readings) -> tuple[str, dict[str, list[public.Outcome]], list[dict]]:
    outcomes = public.evaluate(readings, request.param)
    rows = [row for name in FETCHED for row in public.summarize(name, outcomes[name], readings[name][1])]
    return request.param, outcomes, rows


def test_in_scope_targets(evaluation) -> None:
    method, _, rows = evaluation
    misses = []
    for (dataset, target_method), target in TARGETS.items():
        if target_method != method or dataset not in FETCHED:
            continue
        row = next(r for r in rows if r["dataset"] == dataset and r["category"] == "all in scope"
                   and r["table"] in ("accuracy", "agreement") and r.get("reference") == target.reference)
        print(f"{dataset} {method}{f' vs {target.reference}' if target.reference else ''}: "
              f"MAE {row['mae']:.2f} (target {target.mae}), failed {row['failed']} (target {target.failed})")
        if not (row["mae"] <= target.mae and row["failed"] <= target.failed
                and (target.bias is None or abs(row["bias"]) <= target.bias)):
            misses.append((dataset, row["mae"], row["failed"], target))
    assert not misses, misses


def test_no_silent_gross_error_in_scope(evaluation) -> None:
    method, outcomes, _ = evaluation
    silent = [(o.case.dataset, o.case.name, round(o.left, 1), round(o.right, 1), o.flags)
              for results in outcomes.values() for o in results if o.silent and o.case.in_scope]
    known = [s for s in silent if s[:2] in KNOWN_SILENT]
    print(f"{method}: {len(silent)} silent gross errors in scope, {len(known)} of them known")
    for dataset, name, *_ in known:
        print(f"  known: {dataset} {name}: {KNOWN_SILENT[dataset, name]}")
    unknown = [s for s in silent if s[:2] not in KNOWN_SILENT]
    assert not unknown, unknown


def test_the_uncertainty_holds_on_exact_angles(evaluation) -> None:
    """At least 97 % of the sides lie within twice their uncertainty, those without a warning too."""
    method, outcomes, _ = evaluation
    if method == "circle":
        pytest.skip("its uncertainty leaves out the bias by gravity")
    sides = [(abs(angle - truth) <= 2 * uncertainty, bool(o.warnings))
             for results in outcomes.values() for o in results if o.measured and o.case.in_scope and o.case.truth
             for angle, truth, uncertainty in zip((o.left, o.right), o.case.truth, o.uncertainty, strict=True)
             if angle == angle]
    for chosen in ([inside for inside, _ in sides], [inside for inside, warned in sides if not warned]):
        assert sum(chosen) >= 0.97 * len(chosen), f"{sum(chosen)} of {len(chosen)}"


def test_no_crash(evaluation) -> None:
    _, outcomes, _ = evaluation
    crashed = [(o.case.dataset, o.case.name, o.message) for results in outcomes.values() for o in results
               if o.status == "crashed"]
    assert not crashed, crashed[:10]
