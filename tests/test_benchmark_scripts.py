"""The scripts of benchmark/ that the numbers in docs/accuracy.md come from."""

from __future__ import annotations

import csv
import re
import sys

import numpy as np
import pytest
from conftest import BENCHMARK

import dropangle

sys.path[:0] = [str(BENCHMARK), str(BENCHMARK / "public")]
import calibration  # noqa: E402
import compare_programs  # noqa: E402
import gravity_study  # noqa: E402
import stress  # noqa: E402


def test_the_stress_images_have_their_angles(capsys) -> None:
    """The drop shapes and the renderer of stress.py against identities and against tools/synth.py."""
    assert stress.check(), capsys.readouterr().out


def test_the_same_name_gives_the_same_stress_images() -> None:
    first, again, other = (stress.make_cases(name, 1, ["clean"])[4] for name in ("a", "a", "b"))
    image, *_ = stress.realise(first)
    assert (image == stress.realise(again)[0]).all() and (image != stress.realise(other)[0]).any()


def test_haze_does_not_run_away_with_the_gravity_of_a_flat_drop() -> None:
    """Flatter shapes fit the hazy outline of this drop of 9.9 degrees better, up to one of 94 uL that reads 15.4."""
    case = next(c for c in stress.make_cases("review", 1, ["haze_foot"]) if c.name == "haze_foot/1/10/0")
    image, stage, *_ = stress.realise(case)
    m = dropangle.measure(image)
    assert abs(m.left.angle_deg - stage.left_deg) < min(2.0, 2 * m.left.uncertainty_deg)


def test_a_circle_reads_low_on_drops_flattened_by_gravity() -> None:
    """2.3 degrees at 72 degrees and 8 uL, more on larger drops, and nothing on tiny ones."""
    errors = [gravity_study.circle_error(volume, 72.0) for volume in (0.02, 4.0, 8.0, 12.0)]
    assert errors[0] < 0.1 and errors == sorted(errors)
    assert errors[2] == pytest.approx(2.27, abs=0.02)


def test_the_control_uses_the_nominal_volume_and_one_angle() -> None:
    errors = gravity_study.control_errors(["al-12ul-3", "cfrp-4ul-1", "al-4ul-8"])
    assert errors.tolist() == [gravity_study.circle_error(volume, 72.0) for volume in (12.0, 4.0, 4.0)]


def test_no_measured_angle_or_volume_enters_the_control(monkeypatch, capsys) -> None:
    """The study is given angles that lie above the manual ones by exactly the control's error, with absurd volumes.
    Then the control leaves nothing, and the prediction from the measured values leaves a lot."""
    manual = {name: angles["mean"] for name, angles in gravity_study.read_reference().items()}

    class Serial:
        def __init__(self, workers: int) -> None: ...
        def __enter__(self): return self
        def __exit__(self, *error) -> None: ...
        map = staticmethod(map)

    def measured(job):
        name = job[0].stem
        angle = manual.get(name, 70.0) + gravity_study.circle_error(gravity_study.nominal_volume(name), 72.0)
        return name, angle, 30.0

    monkeypatch.setattr(gravity_study, "ProcessPoolExecutor", Serial)
    monkeypatch.setattr(gravity_study, "with_scale", measured)
    monkeypatch.setattr(gravity_study, "study", lambda path: {
        "name": path.stem, "scale": 136.0, "volume": gravity_study.nominal_volume(path.stem), "circle": 70.0,
        "free": 70.0, "gravity": [(1.0, 1.0)]})
    monkeypatch.setattr(gravity_study, "outline_scale", lambda rows, logs: 120.0)
    assert gravity_study.main() == 0
    out = capsys.readouterr().out
    control, predicted = (float(re.search(rf"manual \+ {name} error +42 +\S+ +(\S+)", out)[1])
                          for name in ("control", "predicted"))
    assert control == 0 and predicted < -2
    slopes = re.findall(r"; (\S+) per uL", out)
    assert np.array(slopes, float) == pytest.approx([0.183, 0.183, 0.0], abs=0.02)


def result(program: str, image: str, left: float | str, right: float | str, dataset: str = "sorec") -> dict:
    """One row for compare_programs.py: a drop of 60 degrees, failed when both sides are empty."""
    return dict(zip(compare_programs.INPUT, (
        dataset, image, program, "auto, no scale" if program == "dropangle" else "circle", "given", "",
        "ok" if left or right else "failed", str(left), str(right), "60"), strict=True))


def test_programs_are_compared_on_the_images_that_both_measured() -> None:
    """Each program measures five of six images, and is far off on the one that the other one missed."""
    other = {"a": (100, 100), "b": (61, 59), "c": (62, 62), "d": (63, 57), "e": (60, 72), "f": ("", "")}
    own = {"a": ("", ""), "b": (60, 61), "c": (60, 60), "d": (60, 60), "e": (61, ""), "f": (10, 10)}
    rows = [result(name, image, *sides) for name, table in (("other", other), ("dropangle", own))
            for image, sides in table.items()]
    (paired,) = compare_programs.pair(rows)
    counts = ("images", "measured", "dropangle_measured", "measured_by_both", "values")
    assert [paired[k] for k in counts] == [6, 5, 5, 4, 7]  # of image e only the left side
    assert paired["mae_deg"] == pytest.approx((1 + 1 + 2 + 2 + 3 + 3 + 0) / 7)
    assert paired["dropangle_mae_deg"] == pytest.approx((0 + 1 + 0 + 0 + 0 + 0 + 1) / 7)
    assert (paired["images_over_10_deg"], paired["dropangle_images_over_10_deg"]) == (0, 0)

    def everything(table: dict) -> float:
        return float(np.mean([abs(v - 60) for sides in table.values() for v in sides if v != ""]))

    assert everything(other) > 10 and everything(own) > 10  # the averages that must not be set side by side


def test_a_photograph_counts_once_and_over_the_same_sides() -> None:
    """The reference is one angle per drop. The right side, which dropangle has not, is left out for both."""
    sides = {"other": (62, 90), "dropangle": (61, "")}
    rows = [result(name, image, *sides[name], dataset="haze") for name in sides for image in "abc"]
    (paired,) = compare_programs.pair(rows)
    assert (paired["values"], paired["mae_deg"], paired["dropangle_mae_deg"]) == (3, 2, 1)


def test_the_comparison_in_the_documentation_is_the_paired_one() -> None:
    """Every table comes from comparison_paired.csv, whose counts are those of comparison.csv."""
    def read(name: str) -> list[dict]:
        with open(BENCHMARK / name, newline="", encoding="utf-8") as fh:
            return list(csv.DictReader(fh))

    paired = read("comparison_paired.csv")
    text = (BENCHMARK.parent / "docs" / "accuracy.md").read_text(encoding="utf-8")
    for name, table in compare_programs.tables(paired).items():
        assert table in text, name
    everything = {tuple(r[k] for k in compare_programs.KEY): r for r in read("comparison.csv")}
    for r in paired:
        assert int(r["measured_by_both"]) <= min(int(r["measured"]), int(r["dropangle_measured"])) <= int(r["images"])
        if full := everything.get(tuple(r[k] for k in compare_programs.KEY)):
            assert (r["images"], r["measured"]) == (full["images"], full["measured"])


def test_calibration_counts(tmp_path, capsys) -> None:
    """Two images, four sides: errors 1, -1, 3 and -3 with uncertainties 1, 1, 1 and 2."""
    row = {"category": "", "scope": "in", "status": "ok", "base_px": "300", "fit_rms_px": "0.1"}
    rows = [row | {"image": "a", "left_deg": "61", "right_deg": "59", "left_uncertainty_deg": "1",
                   "right_uncertainty_deg": "1", "exact_left_deg": "60", "exact_right_deg": "60",
                   "flags": "gravity_unknown"},
            row | {"image": "b", "left_deg": "63", "right_deg": "57", "left_uncertainty_deg": "1",
                   "right_uncertainty_deg": "2", "exact_left_deg": "60", "exact_right_deg": "60",
                   "flags": "gravity_unknown;asymmetric"}]
    with open(tmp_path / "sorec-auto.csv", "w", newline="") as fh:
        writer = csv.DictWriter(fh, list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    assert calibration.main(["--results", str(tmp_path)]) == 0
    cells = [c.strip() for c in capsys.readouterr().out.splitlines()[4].split("|")]
    assert cells[1:4] == ["sorec", "4", "0"] and cells[4].startswith("2.00") and cells[5].startswith("+0.00")
    assert cells[6] == "2.24" and cells[10].startswith("50 ") and cells[11].startswith("75 ")
    assert cells[12:15] == ["50", "1.00", "3.00"]
