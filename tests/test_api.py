"""measure, measure_many and the CSV rows, on hand-made measurements and stubbed pipeline stages."""

from __future__ import annotations

import csv
import hashlib
import math
import os
import subprocess
import sys
from dataclasses import replace

import numpy as np
import pytest
from conftest import IMAGES, reference
from PIL import Image

import dropangle
import dropangle.api as api
from dropangle.api import Failure, expand_paths, measure, measure_many
from dropangle.fitting import ShapeGravity
from dropangle.results import COLUMNS, TEXT_COLUMNS, row, write_csv
from dropangle.types import (
    INFORMATIONAL_FLAGS,
    LIQUIDS,
    WATER,
    Baseline,
    Grid,
    Liquid,
    Measurement,
    MeasurementError,
    Profile,
    SideResult,
    Silhouette,
)


def cap_measurement(theta_deg: float = 70.0, radius: float = 150.0, *, shape: tuple[int, int] = (400, 600),
                    centre_x: float = 300.0, baseline_y: float = 300.0, method: str = "circle",
                    side_flags: tuple[str, ...] = (), flags: tuple[str, ...] = ()) -> tuple[Measurement, np.ndarray]:
    """A spherical cap of the given contact angle on a level baseline, and a matching gray image."""
    theta = math.radians(theta_deg)
    centre_h = -radius * math.cos(theta)
    phi = np.linspace(np.pi / 2 + theta, np.pi / 2 - theta, 801)
    sh = np.column_stack([radius * np.cos(phi), centre_h + radius * np.sin(phi)])
    baseline = Baseline(np.array([centre_x, baseline_y]), np.array([1.0, 0.0]), residual_px=0.2, side_gap_px=0.3)
    outline = baseline.to_image(sh)
    apex = int(np.argmax(sh[:, 1]))
    left, right = sh[:apex + 1], sh[apex:][::-1]
    profile = Profile(baseline, left, right, apex_h=float(sh[apex, 1]), foot_h={"left": None, "right": None})
    silhouette = Silhouette(outline, 0.5, (int(outline[:, 0].min()), int(outline[:, 1].min()),
                                           int(outline[:, 0].max()) + 1, int(baseline_y)), shape)
    fit = {"centre_s": 0.0, "centre_h": centre_h, "radius": radius}
    base = radius * math.sin(theta)
    sides = [SideResult(side, method, theta_deg, 0.3, (centre_x + sign * base, baseline_y),
                        (-sign * math.cos(theta), -math.sin(theta)), fit, 200, side_flags)
             for side, sign in (("left", -1.0), ("right", 1.0))]
    m = Measurement("cap.png", method, sides[0], sides[1], silhouette, profile, flags=flags)

    yy, xx = np.mgrid[:shape[0], :shape[1]]
    inside = ((xx - centre_x) ** 2 + (baseline_y - yy - centre_h) ** 2 <= radius ** 2) & (yy <= baseline_y)
    gray = np.where(inside, 0.1, 0.9)
    gray[yy > baseline_y] = 0.15
    return m, gray


def test_a_row_says_what_was_measured_and_how():
    """Enough to repeat a measurement years later: the file, the settings, the version and the quality of the fit."""
    photo = IMAGES / "al-8ul-2.png"
    m = dropangle.measure(photo, liquid=dropangle.Liquid("brine", 1070.0, 0.0755), volume_ul=8,
                          roi=(400, 380, 1080, 760), baseline=((400, 646.1), (1100, 641)))
    r = row(m)
    assert r["image_sha256"] == hashlib.sha256(photo.read_bytes()).hexdigest()
    assert (float(r["image_width"]), float(r["image_height"])) == (1280, 960)
    assert (float(r["density_kg_m3"]), float(r["surface_tension_mn_m"])) == (1070, 75.5)
    assert r["roi"] == "400 380 1080 760" and r["baseline_points"] == "400 646.1 1100 641"
    assert r["dropangle_version"] == dropangle.__version__ == row(Failure("a.png", "why"))["dropangle_version"]
    assert float(r["left_rms_px"]) == pytest.approx(m.left.fit["rms_px"], abs=1e-6)
    assert r["flags"] == "baseline_given" and r["warnings"] == ""
    in_blocks = row(replace(m, image_step=2))
    assert float(in_blocks["left_rms_px"]) == pytest.approx(2 * m.left.fit["rms_px"], abs=1e-6), "in the file's pixels"
    pair = IMAGES.parent.parent / "docs" / "examples" / "two-drops.png"
    of_drops = {row(d)["image_sha256"] for d in dropangle.measure_drops(pair)}
    assert of_drops == {hashlib.sha256(pair.read_bytes()).hexdigest()}
    pixels = dropangle.measure(np.asarray(Image.open(photo)), method="circle")
    assert row(pixels)["image_sha256"] == "" and row(pixels)["density_kg_m3"] == "nan"


def test_row_has_every_column_in_order_with_fixed_decimals():
    m, _ = cap_measurement(side_flags=("few_points",), flags=("asymmetric",))
    m = replace(m, scale_px_per_mm=100.0, base_width_mm=2.8191, height_mm=0.9870, volume_ul=4.25,
                scale_source="volume")
    r = row(m)
    assert tuple(r) == COLUMNS
    assert COLUMNS[:5] == ("source", "method", "liquid", "scale_px_per_mm", "scale_source")
    assert r["source"] == "cap.png" and r["method"] == "circle"
    assert r["scale_px_per_mm"] == "100.000000" and r["scale_source"] == "volume"
    assert r["left_deg"] == r["right_deg"] == r["mean_deg"] == "70.000000"
    assert r["left_unc_deg"] == "0.300000"
    assert float(r["tilt_deg"]) == 0.0 and r["baseline_residual_px"] == "0.200000"
    assert float(r["left_contact_x"]) == pytest.approx(300 - 150 * math.sin(math.radians(70)), abs=1e-6)
    assert r["left_contact_y"] == r["right_contact_y"] == "300.000000"
    assert r["volume_ul"] == "4.250000"
    assert r["flags"] == "asymmetric;left:few_points;right:few_points"
    assert r["error"] == ""


def test_row_writes_nan_for_a_missing_side_and_size():
    m, _ = cap_measurement()
    r = row(replace(m, right=None, flags=("one_side_failed",)))
    assert r["right_deg"] == r["right_unc_deg"] == r["right_contact_x"] == "nan"
    assert r["mean_deg"] == "70.000000"
    assert r["base_width_mm"] == r["volume_ul"] == r["scale_px_per_mm"] == "nan"
    assert r["scale_source"] == ""
    assert r["flags"] == "one_side_failed"


def test_failure_row_has_the_message_and_nan_numbers():
    r = row(Failure("bad.png", "no drop found"))
    assert r["source"] == "bad.png" and r["error"] == "no drop found"
    assert r["method"] == r["scale_source"] == r["flags"] == ""
    assert {r[c] for c in COLUMNS if c not in TEXT_COLUMNS} == {"nan"}


def test_write_csv_reads_back(tmp_path):
    m, _ = cap_measurement()
    path = tmp_path / "results.csv"
    write_csv(iter([m, Failure("bad.png", "drop touches the image border")]), path)
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        rows = list(reader)
    assert tuple(reader.fieldnames) == COLUMNS
    assert [r["source"] for r in rows] == ["cap.png", "bad.png"]
    assert float(rows[0]["mean_deg"]) == 70.0 and math.isnan(float(rows[1]["mean_deg"]))
    assert rows[1]["error"] == "drop touches the image border"


def test_write_csv_marks_a_file_that_excel_would_misread(tmp_path):
    m, _ = cap_measurement()
    write_csv([m], tmp_path / "plain.csv")
    assert (tmp_path / "plain.csv").read_bytes().startswith(b"source,")

    def interrupted():
        yield replace(m, source="水滴.png")
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        write_csv(interrupted(), tmp_path / "chinese.csv")
    assert (tmp_path / "chinese.csv").read_bytes().startswith(b"\xef\xbb\xbfsource,")
    with open(tmp_path / "chinese.csv", newline="", encoding="utf-8-sig") as fh:
        assert [r["source"] for r in csv.DictReader(fh)] == ["水滴.png"]
    with pytest.raises(IsADirectoryError if os.name != "nt" else PermissionError):
        write_csv([m], tmp_path)


def test_the_package_gives_the_surface_energy_module():
    import dropangle

    assert dropangle.sfe.surface_energy({"water": 78.2}, "neumann").total > 0


@pytest.fixture
def stub_pipeline(monkeypatch):
    """Replace the image stages with the cap. Each side's angle, or the message it fails with,
    and the baseline quality come from the returned dict."""
    m, gray = cap_measurement()
    setup = {"left": 70.0, "right": 72.0, "residual_px": 0.2, "side_gap_px": 0.3, "baseline_flags": (),
             "sizes": [], "fits": [], "shapes": [], "silhouette": m.silhouette,
             "gravity": ShapeGravity(777.0, {"left": 1.0, "right": 3.0})}

    def fit_side(profile, side, method="circle", **kw):
        setup["fits"].append((method, kw.get("capillary_px")))
        if isinstance(setup[side], str):
            raise MeasurementError(setup[side])
        r = m.left if side == "left" else m.right
        x = setup.get(f"{side}_x", r.contact_xy[0])
        unc = setup.get(f"{side}_unc", r.uncertainty_deg)
        return replace(r, angle_deg=setup[side], method=method, contact_xy=(x, r.contact_xy[1]),
                       uncertainty_deg=unc)

    def drop_size(profile, scale):
        setup["sizes"].append(scale)
        return 2.0, 0.7, 4.0

    def shape_gravity(profile, capillary_length_mm):
        setup["shapes"].append(capillary_length_mm)
        return setup["gravity"]

    baseline = m.baseline
    monkeypatch.setattr(api, "read_photo", lambda path: (gray, None))
    monkeypatch.setattr(api, "as_gray", lambda image: gray)
    monkeypatch.setattr(api, "find_silhouette", lambda g, **kw: setup["silhouette"])
    monkeypatch.setattr(api, "fit_baseline", lambda g, s, **kw: Baseline(
        baseline.origin, baseline.direction, setup["residual_px"], setup["side_gap_px"],
        flags=setup["baseline_flags"]))
    monkeypatch.setattr(api, "make_profile", lambda s, b: replace(m.profile, baseline=b))
    monkeypatch.setattr(api, "fit_side", fit_side)
    monkeypatch.setattr(api, "drop_size", drop_size)
    monkeypatch.setattr(api, "shape_gravity", shape_gravity)
    return setup


def test_measure_assembles_both_sides(stub_pipeline, tmp_path):
    m = measure(tmp_path / "drop.png", method="circle")
    assert m.source == "drop.png" and m.method == "circle"
    assert (m.left.angle_deg, m.right.angle_deg, m.mean_deg) == (70.0, 72.0, 71.0)
    assert m.flags == () and m.volume_ul is None and stub_pipeline["sizes"] == []
    assert stub_pipeline["fits"] == [("circle", None)] * 2


def test_measure_of_an_array_with_scale(stub_pipeline):
    m = measure(np.zeros((400, 600)), method="circle", scale_px_per_mm=120.0)
    assert m.source == "<array>" and m.method == "circle" and m.scale_source == "scale"
    assert (m.scale_px_per_mm, m.base_width_mm, m.height_mm, m.volume_ul) == (120.0, 2.0, 0.7, 4.0)
    assert stub_pipeline["sizes"] == [120.0]


def test_auto_uses_young_laplace_with_the_scale(stub_pipeline):
    m = measure("drop.png", scale_px_per_mm=120.0)
    assert m.method == "young-laplace" and m.flags == () and m.scale_source == "scale"
    capillary = WATER.capillary_length_m * 1e3 * 120.0
    assert stub_pipeline["fits"] == [("young-laplace", pytest.approx(capillary))] * 2


def test_auto_takes_the_scale_from_the_volume(stub_pipeline):
    radius, theta = 150.0, math.radians(70.0)
    height = radius * (1 - math.cos(theta))
    volume_px3 = math.pi * height**2 * (3 * radius - height) / 3
    m = measure("drop.png", volume_ul=volume_px3 / 80.0**3, liquid=Liquid("oil", 900.0, 0.03))
    assert m.method == "young-laplace" and m.flags == () and m.scale_source == "volume"
    assert m.scale_px_per_mm == pytest.approx(80.0, rel=1e-4)
    assert stub_pipeline["sizes"] == [m.scale_px_per_mm]
    capillary = math.sqrt(0.03 / (900.0 * 9.81)) * 1e3 * m.scale_px_per_mm
    assert stub_pipeline["fits"] == [("young-laplace", pytest.approx(capillary))] * 2


def test_auto_without_a_scale_fits_gravity_to_the_shape(stub_pipeline):
    m = measure("drop.png", liquid=Liquid("oil", 900.0, 0.03))
    assert m.method == "young-laplace" and m.flags == ("gravity_unknown",)
    assert m.scale_px_per_mm is None and m.scale_source is None and m.volume_ul is None and m.base_width_mm is None
    assert stub_pipeline["sizes"] == [] and stub_pipeline["fits"] == [("young-laplace", 777.0)] * 2
    assert stub_pipeline["shapes"] == [pytest.approx(math.sqrt(0.03 / (900.0 * 9.81)) * 1e3)]
    assert m.left.uncertainty_deg == pytest.approx(math.hypot(0.3, 1.0))
    assert m.right.uncertainty_deg == pytest.approx(math.hypot(0.3, 3.0))
    assert m.left.fit["gravity_sd_deg"] == 1.0 and m.right.fit["gravity_sd_deg"] == 3.0
    assert m.left.flags == () and m.right.flags == ("gravity_uncertain",)
    stub_pipeline["right"] = "too few points"
    assert measure("drop.png").flags == ("gravity_unknown", "one_side_failed")
    assert measure("drop.png", method="circle").flags == ("one_side_failed",)
    assert stub_pipeline["shapes"] == [pytest.approx(math.sqrt(0.03 / (900.0 * 9.81)) * 1e3),
                                       pytest.approx(WATER.capillary_length_m * 1e3)]


@pytest.mark.parametrize("method", ["circle", "polynomial", "young-laplace"])
def test_a_large_uncertainty_is_flagged_with_any_method(stub_pipeline, method):
    stub_pipeline["left_unc"], stub_pipeline["right_unc"] = 4.01, 3.99
    m = measure("drop.png", method=method, scale_px_per_mm=80.0)
    assert m.left.flags == ("uncertain",) and m.right.flags == ()
    assert stub_pipeline["shapes"] == []


@pytest.mark.parametrize("sd, flags", [
    (1.9, ()),
    (2.1, ("gravity_uncertain",)),
    (3.9, ("gravity_uncertain",)),
    (3.99, ("gravity_uncertain", "uncertain")),
    (math.inf, ("gravity_uncertain", "uncertain")),
])
def test_flags_from_the_spread_over_gravity(stub_pipeline, sd, flags):
    stub_pipeline["gravity"] = ShapeGravity(777.0, {"left": sd})
    m = measure("drop.png")
    assert m.left.flags == flags
    assert m.right.flags == ("gravity_uncertain", "uncertain") and m.right.uncertainty_deg == math.inf


def test_scale_or_explicit_method_fits_no_gravity_to_the_shape(stub_pipeline):
    measure("drop.png", volume_ul=4.0)
    measure("drop.png", method="circle")
    with pytest.raises(ValueError, match="young-laplace method needs the pixel scale"):
        measure("drop.png", method="young-laplace")
    assert stub_pipeline["shapes"] == []


def test_the_flags_of_the_baseline_and_the_silhouette_are_passed_on(stub_pipeline):
    stub_pipeline["silhouette"] = replace(stub_pipeline["silhouette"], flags=("outline_gap",))
    assert measure("drop.png", method="circle").flags == ("outline_gap",)
    stub_pipeline.update(residual_px=float("nan"), side_gap_px=float("nan"))
    assert measure("drop.png", method="circle").flags == ("outline_gap", "baseline_one_side")
    stub_pipeline["baseline_flags"] = ("baseline_from_gap_tips",)
    assert measure("drop.png").flags == ("gravity_unknown", "baseline_from_gap_tips", "outline_gap")
    stub_pipeline["silhouette"] = replace(stub_pipeline["silhouette"], flags=())
    given = measure("drop.png", baseline=((100, 300), (500, 300)))
    assert given.flags == ("gravity_unknown", "baseline_given")
    assert math.isnan(given.baseline.residual_px) and math.isnan(given.baseline.side_gap_px)


def test_warnings_leave_out_the_informational_flags():
    m, _ = cap_measurement(side_flags=("foot_not_found", "gravity_bias"),
                           flags=("gravity_unknown", "baseline_given", "near_border"))
    assert INFORMATIONAL_FLAGS == {"gravity_unknown", "foot_not_found", "baseline_from_gap_tips",
                                   "baseline_from_mirror_plane", "soft_substrate_edge", "baseline_given"}
    assert m.warnings == ("near_border", "left:gravity_bias", "right:gravity_bias")


def test_a_liquid_is_given_by_name_or_as_a_record(stub_pipeline):
    for liquid in ("diiodomethane", LIQUIDS["diiodomethane"]):
        m = measure("drop.png", liquid=liquid)
        assert m.liquid == LIQUIDS["diiodomethane"] and row(m)["liquid"] == "diiodomethane"
    assert stub_pipeline["shapes"][-1] == pytest.approx(LIQUIDS["diiodomethane"].capillary_length_m * 1e3)
    assert row(measure("drop.png", liquid=Liquid("brine", 1190.0, 0.081)))["liquid"] == "brine"
    circle = measure("drop.png", method="circle", liquid="diiodomethane")
    assert circle.liquid is None and row(circle)["liquid"] == "", "the circle takes no liquid properties"


@pytest.mark.parametrize("liquid, message", [("mercury", "unknown liquid 'mercury'; choose one of 1-bromo"),
                                             (0.0728, "must be a Liquid or a name in LIQUIDS, not float")])
def test_a_bad_liquid_is_refused_before_any_image_is_read(liquid, message):
    with pytest.raises(ValueError, match=message):
        measure("nowhere.png", liquid=liquid)
    with pytest.raises(ValueError, match=message):
        measure_many("nowhere.png", liquid=liquid)


def test_a_grid_and_its_file_agree():
    grid = Grid(100, 40, 3)
    assert grid.to_file((0, 0)).tolist() == [101.0, 41.0], "the middle of the first block"
    points = np.array([[2.0, 5.5], [10.25, 0.0]])
    np.testing.assert_allclose(grid.from_file(grid.to_file(points)), points, atol=1e-12)


def test_records_that_hold_arrays_compare_by_identity():
    m, _ = cap_measurement()
    assert m == m and m != replace(m) and len({m, m.silhouette, m.profile, m.baseline}) == 4


def test_workers_give_the_same_results_in_the_same_order(tmp_path):
    files = [IMAGES / "al-8ul-2.png", tmp_path / "broken.png", IMAGES / "cfrp-8ul-5.png"]
    files[1].write_bytes(b"not an image")
    one, two = ([row(r) for r in measure_many(files, method="circle", workers=n)] for n in (1, 2))
    assert one == two and [r["source"] for r in two] == [f.name for f in files] and two[1]["error"]


def test_a_batch_with_workers_can_be_left_early():
    results = measure_many([IMAGES / "al-8ul-2.png"] * 4, method="circle", workers=2)
    assert isinstance(next(results), Measurement)
    results.close()


def test_workers_measure_only_a_few_images_ahead(tmp_path, monkeypatch):
    """A batch left early, or a program that ends while it holds one, measures no more than it began: here the
    images handed out are counted while only the first result is taken."""
    handed_out = []
    submit = api.ProcessPoolExecutor.submit
    monkeypatch.setattr(api.ProcessPoolExecutor, "submit",
                        lambda pool, job: handed_out.append(job) or submit(pool, job))
    results = measure_many([tmp_path / f"{i}.png" for i in range(40)], workers=2)
    assert isinstance(next(results), Failure) and len(handed_out) <= 2 * api.WORKER_LEAD + 1
    assert len(list(results)) == 39 and len(handed_out) == 40


@pytest.mark.skipif(os.name == "nt", reason="needs SIGKILL")
def test_workers_end_with_a_killed_program():
    """They kept their memory and the program's output open for good."""
    script = (f"import dropangle, sys\nif __name__ == '__main__':\n"
              f"    results = dropangle.measure_many([{str(IMAGES / 'al-8ul-2.png')!r}] * 50, workers=2)\n"
              f"    print(next(results).source, flush=True)\n    sys.stdin.read()\n")
    run = subprocess.Popen([sys.executable, "-c", script], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                           cwd=IMAGES.parent.parent)
    assert run.stdout.readline().endswith("al-8ul-2.png\n")
    run.kill()
    run.communicate(timeout=30)  # returns only once every process that holds the output has ended


def test_workers_in_an_unprotected_script_end_with_what_to_do(tmp_path):
    script = tmp_path / "script.py"
    image = str(IMAGES / "al-8ul-2.png")
    script.write_text(f"import dropangle\nlist(dropangle.measure_many([{image!r}] * 2, workers=2))\n")
    done = subprocess.run([sys.executable, script], capture_output=True, text=True, timeout=120,
                          env={**os.environ, "PYTHONPATH": str(IMAGES.parent.parent)})
    message = [line for line in done.stderr.splitlines() if "BrokenProcessPool: a worker process" in line]
    assert done.returncode == 1 and len(message) == 1 and 'if __name__ == "__main__":' in message[0]


@pytest.mark.parametrize("workers", [0, -1, 1.5, None])
def test_bad_workers_are_refused(workers):
    with pytest.raises(ValueError, match="workers must be a whole number of 1 or more"):
        measure_many(IMAGES / "al-8ul-2.png", workers=workers)


@pytest.mark.parametrize("options, impossible", [
    ({"scale_px_per_mm": 133.0}, False), ({"scale_px_per_mm": 13.0}, True),
    ({"volume_ul": 8.0}, False), ({"volume_ul": 8000.0}, True), ({}, False)])
def test_a_drop_taller_than_any_drop_can_stand_is_flagged(options, impossible):
    m = measure(IMAGES / "al-8ul-2.png", method="circle", **options)
    assert ("size_impossible" in m.warnings) is impossible


def test_the_tallest_sessile_drop():
    """No shape factor and angle give a drop taller than 2.11 capillary lengths."""
    from dropangle.younglaplace import profile as shape

    heights = [shape(beta, math.pi - 1e-4, 2000)[:, 1].max() * math.sqrt(beta) for beta in np.geomspace(1e-2, 1e8, 41)]
    assert 2.10 < max(heights) < 2.11 < api.TALLEST_DROP


def test_needle_width_gives_the_scale(stub_pipeline):
    with pytest.raises(MeasurementError, match="^no needle found"):
        measure("drop.png", needle_mm=0.5)
    stub_pipeline["silhouette"] = replace(stub_pipeline["silhouette"], needle_width_px=36.0)
    m = measure("drop.png", needle_mm=0.45)
    assert m.method == "young-laplace" and m.scale_px_per_mm == pytest.approx(80.0) and m.flags == ()
    assert m.scale_source == "needle"


@pytest.mark.parametrize("change, flags", [
    ({"right": 85.0}, ("asymmetric",)),
    ({"right": 80.0}, ()),
    ({"right": "too few points"}, ("one_side_failed",)),
    ({"left": "too few points", "residual_px": 2.5}, ("baseline_residual", "one_side_failed")),
    ({"side_gap_px": 12.0}, ("baseline_sides_disagree",)),
    ({"side_gap_px": float("nan"), "residual_px": 1.9}, ("baseline_one_side",)),
    ({"left_x": 25.0}, ("near_border",)),
    ({"left_x": 31.0, "right_x": 568.0}, ()),
    ({"right_x": 575.0, "left": "too few points"}, ("near_border", "one_side_failed")),
])
def test_measurement_flags(stub_pipeline, change, flags):
    stub_pipeline.update(change)
    m = measure("drop.png", method="circle")
    assert m.flags == flags
    for side in ("left", "right"):
        assert (getattr(m, side) is None) == isinstance(stub_pipeline[side], str)


def test_measure_raises_when_both_sides_fail(stub_pipeline):
    stub_pipeline.update(left="too few points", right="too few points")
    with pytest.raises(MeasurementError, match="^too few points$"):
        measure("drop.png")
    stub_pipeline.update(right="no contact point")
    with pytest.raises(MeasurementError, match="^left side: too few points; right side: no contact point$"):
        measure("drop.png", method="circle")


@pytest.mark.parametrize("kw, message", [
    ({"method": "spline"}, "unknown method 'spline'"),
    ({"scale_px_per_mm": -3.0}, "positive number"),
    ({"scale_px_per_mm": float("nan")}, "positive number"),
    ({"volume_ul": 0.0}, "the drop volume must be a positive number of uL"),
    ({"needle_mm": float("inf")}, "the needle width must be a positive number of mm"),
    ({"scale_px_per_mm": 100.0, "volume_ul": 5.0}, "give only one of"),
    ({"volume_ul": 5.0, "needle_mm": 0.5}, "not the drop volume and the needle width"),
    ({"method": "young-laplace"}, "needs the pixel scale in px per mm, the drop volume in uL or the needle width"),
    ({"roi": (0, 0, 100)}, "the region of interest must be four integers"),
    ({"roi": (0, 0, 100.0, 100)}, "the region of interest must be four integers"),
    ({"roi": (10, 10, 50, 300)}, "is 40 x 290 px; it must be at least 64 px wide and high"),
    ({"baseline": ((0, 300), (5, 300))}, "are 5.0 px apart"),
    ({"baseline": ((0, 300), (100, 400))}, "is tilted 45.0 degrees"),
])
def test_invalid_options_raise_before_any_image_is_read(kw, message, monkeypatch):
    monkeypatch.setattr(api, "measure", lambda *a, **k: pytest.fail("an image was read"))
    with pytest.raises(ValueError, match=message):
        measure_many(["missing.png"], **kw)
    with pytest.raises(ValueError, match=message):
        measure("missing.png", **kw)


def test_expand_paths(tmp_path):
    for name in ["b.png", "a.TIF", "c.jpeg", "notes.txt", ".hidden.png", "._a.png"]:
        (tmp_path / name).write_bytes(b"")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "d.png").write_bytes(b"")
    assert [p.name for p in expand_paths(tmp_path)] == ["a.TIF", "b.png", "c.jpeg"]
    assert [p.name for p in expand_paths([str(tmp_path / "notes.txt"), tmp_path / "sub"])] == ["notes.txt", "d.png"]


def test_expand_paths_leaves_out_overlays_in_a_folder_but_not_a_file_named(tmp_path):
    from dropangle.overlay import save

    m, gray = cap_measurement()
    Image.fromarray((gray * 255).astype(np.uint8)).save(tmp_path / "a_overlay.png")
    save(m, gray, tmp_path / "b.png")
    assert [p.name for p in expand_paths(tmp_path)] == ["a_overlay.png"]
    assert expand_paths(tmp_path / "b.png") == [tmp_path / "b.png"]


def test_measure_many_turns_errors_into_failures_and_keeps_going(tmp_path, monkeypatch):
    m, _ = cap_measurement()

    def fake_measure(path, **kw):
        if path.name == "bad.png":
            raise MeasurementError("no drop found")
        if path.name == "bug.png":
            raise RuntimeError("boom")
        assert kw["volume_ul"] == 6.0 and kw["scale_px_per_mm"] is None and kw["needle_mm"] is None
        return replace(m, source=path.name, method=kw["method"])

    for name in ["c.png", "bad.png", "bug.png", "a.png"]:
        (tmp_path / name).write_bytes(b"")
    monkeypatch.setattr(api, "measure", fake_measure)
    results = list(measure_many(tmp_path, method="polynomial", volume_ul=6.0))
    assert [r.source for r in results] == ["a.png", "bad.png", "bug.png", "c.png"]
    assert results[1] == Failure("bad.png", "no drop found")
    assert results[2] == Failure("bug.png", "unexpected RuntimeError: boom")
    assert isinstance(results[3], Measurement) and results[3].method == "polynomial"


def test_all_flags_orders_measurement_flags_first():
    m, _ = cap_measurement(flags=("asymmetric",))
    m = replace(m, right=replace(m.right, flags=("near_border",)))
    assert m.all_flags == ("asymmetric", "right:near_border")


E2E = ["al-4ul-2.png", "cfrp-8ul-5.png", "cfrp-12ul-2.png"]


@pytest.mark.parametrize("name", E2E)
def test_end_to_end_on_benchmark_images(name):
    m = measure(IMAGES / name)
    ref = reference()[name.removesuffix(".png")]
    assert m.source == name and m.left is not None and m.right is not None
    assert m.left.angle_deg == pytest.approx(ref["left"], abs=3.0)
    assert m.right.angle_deg == pytest.approx(ref["right"], abs=3.0)
    assert m.left.contact_xy[0] < m.right.contact_xy[0]
    r = row(m)
    assert r["error"] == "" and float(r["mean_deg"]) == pytest.approx(m.mean_deg, abs=1e-6)


def test_end_to_end_with_scale_and_unmeasurable_files(tmp_path):
    (tmp_path / "blank.png").write_bytes(b"not an image")
    results = list(measure_many([IMAGES / "al-8ul-3.png", tmp_path / "blank.png"], scale_px_per_mm=100.0))
    assert isinstance(results[0], Measurement) and results[0].volume_ul > 0
    assert isinstance(results[1], Failure) and results[1].source == "blank.png" and results[1].message


def test_a_large_image_is_measured_on_blocks_and_reported_in_its_own_pixels():
    from conftest import IMAGES

    from dropangle.imageio import read_gray

    gray = read_gray(IMAGES / "al-8ul-2.png")
    small = measure(gray, volume_ul=8)
    big = measure(np.kron(gray, np.ones((3, 3))), volume_ul=8)
    assert small.image_step == 1 and big.image_step == 3
    assert big.left.angle_deg == pytest.approx(small.left.angle_deg, abs=0.05)
    assert big.right.angle_deg == pytest.approx(small.right.angle_deg, abs=0.05)
    assert big.scale_px_per_mm == pytest.approx(3 * small.scale_px_per_mm, rel=1e-3)
    assert big.volume_ul == pytest.approx(8.0) and big.base_width_mm == pytest.approx(small.base_width_mm, rel=1e-3)
    x, y = big.left.contact_xy
    assert x == pytest.approx(3 * small.left.contact_xy[0] + 1, abs=1.0)
    assert y == pytest.approx(3 * small.left.contact_xy[1] + 1, abs=1.0)
    cells = row(big)
    assert float(cells["left_contact_x"]) == pytest.approx(x)
    given = measure(np.kron(gray, np.ones((3, 3))), scale_px_per_mm=3 * small.scale_px_per_mm)
    assert given.scale_px_per_mm == pytest.approx(3 * small.scale_px_per_mm)
    assert given.left.angle_deg == pytest.approx(small.left.angle_deg, abs=0.05)


@pytest.mark.parametrize("density, tension, message", [(1.0, 0.07, "density 1 kg/m3"),
                                                       (1000.0, 72.0, "surface tension 72 N/m")])
def test_liquid_properties_in_wrong_units_are_refused(density, tension, message):
    with pytest.raises(ValueError, match=message):
        Liquid("x", density, tension)


def test_a_large_image_falls_back_to_full_size(monkeypatch):
    real = api._measure
    calls = []

    def reduced_fails(view, step, *args):
        calls.append(step)
        if step > 1:
            raise MeasurementError("reduced grid failed")
        return real(view, step, *args)

    monkeypatch.setattr(api, "_measure", reduced_fails)
    from conftest import IMAGES

    from dropangle.imageio import read_gray

    big = np.kron(read_gray(IMAGES / "al-8ul-2.png"), np.ones((2, 2)))
    assert measure(big, method="circle").image_step == 1 and calls == [2, 1]
    monkeypatch.setattr(api, "_measure", lambda view, step, *args: (_ for _ in ()).throw(MeasurementError(f"s{step}")))
    with pytest.raises(MeasurementError, match="^s2$"):
        measure(big)


def test_measure_many_merges_overrides_field_by_field(tmp_path, monkeypatch):
    m, _ = cap_measurement()
    calls = {}

    def fake_measure(path, **kw):
        calls[path.name] = (kw["roi"], kw["baseline"])
        return replace(m, source=path.name)

    for folder in ("a", "b"):
        (tmp_path / folder).mkdir()
        for name in ("one.png", "two.png"):
            (tmp_path / folder / name).write_bytes(b"")
    (tmp_path / "a" / "three.png").write_bytes(b"")
    overrides = tmp_path / "overrides.csv"
    overrides.write_text("image,roi_x0,roi_y0,roi_x1,roi_y1,baseline_xa,baseline_ya,baseline_xb,baseline_yb\n"
                         "three.png,1,2,301,402,,,,\n"
                         f"{tmp_path / 'a' / 'one.png'},,,,,0,300,640,310\n", encoding="utf-8")
    monkeypatch.setattr(api, "measure", fake_measure)
    roi, line = (0, 0, 640, 480), ((0.0, 290.0), (640.0, 290.0))
    results = list(measure_many([tmp_path / "a"], roi=roi, baseline=line, overrides=overrides))
    assert [r.source for r in results] == ["one.png", "three.png", "two.png"]
    assert calls == {"one.png": (roi, ((0.0, 300.0), (640.0, 310.0))), "three.png": ((1, 2, 301, 402), line),
                     "two.png": (roi, line)}
    calls.clear()
    from dropangle.overrides import Override

    table = {"one.png": Override(roi=(5, 5, 105, 105))}
    list(measure_many([tmp_path / "a" / "one.png", tmp_path / "a" / "two.png"], overrides=table))
    assert calls == {"one.png": ((5, 5, 105, 105), None), "two.png": (None, None)}
    with pytest.raises(ValueError, match="the override row one.png matches 2 different images"):
        measure_many([tmp_path / "a", tmp_path / "b"], overrides=table)
    overrides.write_text("image,roi_x0\n", encoding="utf-8")
    with pytest.raises(ValueError, match="line 1: the header must name"):
        measure_many([tmp_path / "a"], overrides=overrides)
    with pytest.raises(OSError):
        measure_many([tmp_path / "a"], overrides=tmp_path / "none.csv")


ROI_IMAGES = ["al-4ul-8.png", "cfrp-4ul-7.png", "cfrp-8ul-5.png"]
ROI_MARGIN_PX = 80
"""Room left around the drop's bounding box: it holds the substrate the baseline is fitted on,
which runs up to max(50, a tenth of the base width) px beyond each contact point."""


def _roi_around(m: Measurement, margin: int) -> tuple[int, int, int, int]:
    x0, y0, x1, y1 = m.silhouette.bbox
    height, width = m.silhouette.image_shape
    return max(x0 - margin, 0), max(y0 - margin, 0), min(x1 + 1 + margin, width), min(y1 + 1 + margin, height)


@pytest.mark.parametrize("name", ROI_IMAGES)
def test_a_region_around_the_drop_reads_like_the_whole_image(name):
    whole = measure(IMAGES / name, method="circle")
    roi = _roi_around(whole, ROI_MARGIN_PX)
    part = measure(IMAGES / name, method="circle", roi=roi)
    assert part.roi == roi and whole.roi is None and part.image_step == 1
    for side in ("left", "right"):
        a, b = getattr(whole, side), getattr(part, side)
        assert b.angle_deg == pytest.approx(a.angle_deg, abs=0.05)
        assert np.hypot(*np.subtract(b.contact_xy, a.contact_xy)) <= 0.1
    cells, whole_cells = row(part), row(whole)
    assert float(cells["left_contact_x"]) == pytest.approx(float(whole_cells["left_contact_x"]), abs=0.1)
    assert float(cells["right_contact_y"]) == pytest.approx(float(whole_cells["right_contact_y"]), abs=0.1)


def test_a_region_keeps_sizes_and_the_scale_in_file_pixels():
    from dropangle.imageio import read_gray

    gray = read_gray(IMAGES / "al-8ul-2.png")
    whole = measure(gray, scale_px_per_mm=133.0)
    part = measure(gray, scale_px_per_mm=133.0, roi=_roi_around(whole, ROI_MARGIN_PX))
    assert part.source == "<array>" and part.scale_px_per_mm == 133.0
    assert part.base_width_mm == pytest.approx(whole.base_width_mm, abs=1.5 / 133.0)
    assert part.height_mm == pytest.approx(whole.height_mm, abs=0.2 / 133.0)
    assert part.volume_ul == pytest.approx(whole.volume_ul, rel=5e-3)


def test_a_large_region_is_measured_on_blocks_and_retried_at_full_size(monkeypatch):
    from dropangle.imageio import read_gray

    gray = read_gray(IMAGES / "al-8ul-2.png")
    small = measure(gray, method="circle")
    big = np.kron(gray, np.ones((3, 3)))
    x0, y0, x1, y1 = small.silhouette.bbox
    roi = (3 * (x0 - 90), 3 * (y0 - 90), 3 * (x1 + 91), 3 * (y1 + 91))
    part = measure(big, method="circle", roi=roi)
    assert part.image_step == 2 and part.roi == roi
    for side in ("left", "right"):
        a, b = getattr(small, side), getattr(part, side)
        assert b.angle_deg == pytest.approx(a.angle_deg, abs=0.3)
        assert np.hypot(*np.subtract(b.contact_xy, 3 * np.add(a.contact_xy, 1 / 3))) <= 3.0
    real = api._measure
    steps = []

    def reduced_fails(view, step, *args):
        steps.append((step, view.gray.shape))
        if step > 1:
            raise MeasurementError("reduced grid failed")
        return real(view, step, *args)

    monkeypatch.setattr(api, "_measure", reduced_fails)
    full = measure(big, method="circle", roi=roi)
    assert full.image_step == 1 and full.roi == roi
    assert steps == [(2, ((roi[3] - roi[1]) // 2, (roi[2] - roi[0]) // 2)), (1, (roi[3] - roi[1], roi[2] - roi[0]))]
    assert np.hypot(*np.subtract(full.left.contact_xy, part.left.contact_xy)) <= 10.0


@pytest.mark.parametrize("roi, message", [
    ((0, 0, 1281, 960), "reaches outside the image, which is 1280 x 960 px"),
    ((1200, 900, 1300, 1000), "reaches outside the image"),
])
def test_a_region_outside_the_image_is_refused(roi, message):
    with pytest.raises(MeasurementError, match=message):
        measure(IMAGES / "al-8ul-2.png", roi=roi)
    (result,) = measure_many(IMAGES / "al-8ul-2.png", roi=roi)
    assert isinstance(result, Failure) and message in result.message


def _points(baseline: Baseline, dh: float = 0.0) -> tuple[tuple[float, float], tuple[float, float]]:
    """Two image points 700 px apart, beside the drop, on the baseline moved by dh along its normal
    (positive: up)."""
    ends = baseline.shifted(dh).to_image(np.array([[-350.0, 0.0], [350.0, 0.0]]))
    return (float(ends[0, 0]), float(ends[0, 1])), (float(ends[1, 0]), float(ends[1, 1]))


def _circle_angle(fit: dict[str, float], level: float) -> float:
    """The angle where a fitted circle (baseline coordinates) crosses the line h = level."""
    return math.degrees(math.acos((level - fit["centre_h"]) / fit["radius"]))


GIVEN_IMAGES = ["al-4ul-2.png", "cfrp-8ul-5.png", "cfrp-12ul-2.png"]


@pytest.mark.parametrize("name", GIVEN_IMAGES)
def test_the_fitted_baseline_given_back_reproduces_the_angles(name):
    fitted = measure(IMAGES / name, method="circle")
    given = measure(IMAGES / name, method="circle", baseline=_points(fitted.baseline))
    assert "baseline_given" in given.flags and "baseline_from_gap_tips" not in given.flags
    assert given.baseline.height_sd_px == 1.0
    for side in ("left", "right"):
        assert getattr(given, side).angle_deg == pytest.approx(getattr(fitted, side).angle_deg, abs=0.05)
    cells = row(given)
    assert cells["baseline_residual_px"] == "nan" and "baseline_given" in cells["flags"]
    assert "baseline_given" not in given.warnings


@pytest.mark.parametrize("name", GIVEN_IMAGES)
@pytest.mark.parametrize("dh", [-2.0, 1.0])
def test_a_moved_baseline_changes_the_angle_as_the_uncertainty_model_predicts(name, dh):
    """The uncertainty model (fitting.fit_side) reads the fitted curve where it crosses the baseline
    moved by +-1 px or more; for the circle that is the fitted circle cut at h = dh. Measuring with
    the line really moved also refits the window, which on the benchmark images keeps the change
    within 0.7 to 1.3 times the prediction."""
    fitted = measure(IMAGES / name, method="circle")
    moved = measure(IMAGES / name, method="circle", baseline=_points(fitted.baseline, dh))
    for side in ("left", "right"):
        r = getattr(fitted, side)
        predicted = _circle_angle(r.fit, dh) - r.angle_deg
        change = getattr(moved, side).angle_deg - r.angle_deg
        assert math.copysign(1.0, change) == -math.copysign(1.0, dh)
        assert 0.6 <= change / predicted <= 1.5


@pytest.mark.parametrize("points, height_sd", [
    ((-500.0, 500.0), 1.0),
    ((-160.0, 160.0), 1.0),
    ((-75.0, 75.0), 1.58),
    ((-6.0, 6.0), 17.7),
    ((-300.0, -288.0), 52.3),
])
def test_points_close_together_or_beside_the_drop_widen_the_baseline_height(points, height_sd):
    """The points are good to 1 px each: at a contact point 150 px from the middle of the drop, the
    line through them is good to 1 px times the lever arm."""
    from test_silhouette import render_cap

    cap = render_cap(90, half_base=150.0, shape=(480, 1000), contact=(500.0, 330.0), supersample=2)
    m = measure(cap.image, method="circle", baseline=tuple((500.0 + x, 330.0) for x in points))
    assert m.baseline.height_sd_px == pytest.approx(height_sd, rel=0.05)
    assert ("left:uncertain" in m.warnings) == (height_sd > 10.0)
    assert m.left.angle_deg == pytest.approx(90.0, abs=0.5)


def test_a_baseline_from_two_points_12_px_apart_covers_a_click_1_px_off():
    path = IMAGES / "al-4ul-5.png"
    fitted = measure(path, method="circle")
    given = measure(path, method="circle", baseline=((255, 646.2), (267, 645.2)))
    for a, b in ((given.left, fitted.left), (given.right, fitted.right)):
        assert a.uncertainty_deg > abs(a.angle_deg - b.angle_deg) > 2.0
    assert {"left:uncertain", "right:uncertain"} <= set(given.warnings)


@pytest.mark.parametrize("name", GIVEN_IMAGES)
@pytest.mark.parametrize("dh, flagged", [(-3.0, False), (0.0, False), (3.0, False), (6.0, True), (10.0, True)])
def test_a_baseline_well_above_the_substrate_edge_is_flagged(name, dh, flagged):
    """Below the edge the outline ends above the line, which the uncertainty accounts for."""
    fitted = measure(IMAGES / name, method="circle")
    given = measure(IMAGES / name, method="circle", baseline=_points(fitted.baseline, dh))
    assert ("baseline_off_edge" in given.warnings) is flagged


def test_a_baseline_is_not_off_an_edge_that_cannot_be_found():
    from test_silhouette import render_cap

    cap = render_cap(20, half_base=300.0)
    assert "baseline_off_edge" not in measure(cap.image, method="circle", baseline=((0, 324), (639, 324))).flags


def test_a_given_baseline_measures_a_drop_without_a_substrate_edge_of_its_own():
    from test_silhouette import render_cap

    cap = render_cap(20, half_base=300.0)
    with pytest.raises(MeasurementError, match="no substrate edge found"):
        measure(cap.image, method="circle")
    m = measure(cap.image, method="circle", baseline=((0, 330), (639, 330)))
    assert m.flags == ("baseline_given", "near_border") and m.baseline.height_sd_px == 1.0
    assert m.left.angle_deg == pytest.approx(20.0, abs=0.5) and m.right.angle_deg == pytest.approx(20.0, abs=0.5)
    for side, contact in zip(("left", "right"), cap.contacts, strict=True):
        assert np.hypot(*np.subtract(getattr(m, side).contact_xy, contact)) <= 1.0


@pytest.mark.parametrize("angle", [90, 120])
def test_a_given_baseline_under_a_dark_band_widens_the_uncertainty(angle):
    """The background dims towards the substrate below the iso level, so the band above the given
    line joins the drop to the image borders: the outline ends at the band's top and the angle is
    extrapolated down to the line, which the uncertainty and the "uncertain" flag show."""
    from test_silhouette import render_cap

    cap = render_cap(angle, glow=(30.0, 0.25))
    m = measure(cap.image, method="circle", baseline=((0, 330), (639, 330)))
    gap = min(float(f[:, 1].min()) for f in (m.profile.left, m.profile.right))
    assert gap > 5.0 and m.baseline.height_sd_px > 3.0
    for side in ("left", "right"):
        r = getattr(m, side)
        assert r.angle_deg == pytest.approx(angle, abs=1.0)
        assert "uncertain" in r.flags


def test_a_baseline_that_misses_the_region_is_refused():
    with pytest.raises(MeasurementError, match="runs at y = 900.0 px at the middle of the region measured, outside "
                                               "its rows 300 to 799"):
        measure(IMAGES / "al-8ul-2.png", roi=(300, 300, 1000, 800), baseline=((0, 900), (1279, 900)))
    with pytest.raises(MeasurementError, match="outside its rows 0 to 959"):
        measure(IMAGES / "al-8ul-2.png", baseline=((0, -20), (1279, -20)))


def test_a_given_baseline_in_a_region_is_mapped_into_it():
    fitted = measure(IMAGES / "cfrp-8ul-5.png", method="circle")
    roi = _roi_around(fitted, ROI_MARGIN_PX)
    m = measure(IMAGES / "cfrp-8ul-5.png", method="circle", roi=roi, baseline=_points(fitted.baseline))
    assert m.roi == roi and "baseline_given" in m.flags
    assert m.baseline.tilt_deg == pytest.approx(fitted.baseline.tilt_deg, abs=1e-9)
    origin = m.grid.to_file(m.baseline.origin)
    assert fitted.baseline.to_local(np.array([origin]))[0, 1] == pytest.approx(0.0, abs=1e-9)
    for side in ("left", "right"):
        assert getattr(m, side).angle_deg == pytest.approx(getattr(fitted, side).angle_deg, abs=0.05)
