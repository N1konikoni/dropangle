"""measure, measure_many and the CSV rows, on hand-made measurements and stubbed pipeline stages."""

from __future__ import annotations

import csv
import math
from dataclasses import replace

import numpy as np
import pytest
from conftest import IMAGES, reference

import dropangle.api as api
from dropangle.api import Failure, expand_paths, measure, measure_many
from dropangle.fitting import ShapeGravity
from dropangle.results import COLUMNS, INFORMATIONAL_FLAGS, TEXT_COLUMNS, all_flags, row, warnings, write_csv
from dropangle.types import WATER, Baseline, Liquid, Measurement, MeasurementError, Profile, SideResult, Silhouette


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


def test_row_has_every_column_in_order_with_fixed_decimals():
    m, _ = cap_measurement(side_flags=("few_points",), flags=("asymmetric",))
    m = replace(m, scale_px_per_mm=100.0, base_width_mm=2.8191, height_mm=0.9870, volume_ul=4.25,
                scale_source="volume")
    r = row(m)
    assert tuple(r) == COLUMNS
    assert COLUMNS[:4] == ("source", "method", "scale_px_per_mm", "scale_source")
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


@pytest.fixture
def stub_pipeline(monkeypatch):
    """Replace the image stages with the cap. Each side's angle, or the message it fails with,
    and the baseline quality come from the returned dict."""
    m, gray = cap_measurement()
    setup = {"left": 70.0, "right": 72.0, "residual_px": 0.2, "side_gap_px": 0.3, "sizes": [], "fits": [],
             "silhouette": m.silhouette, "gravity": ShapeGravity(777.0, {"left": 1.0, "right": 3.0}), "shapes": []}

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
    monkeypatch.setattr(api, "read_gray", lambda path: gray)
    monkeypatch.setattr(api, "as_gray", lambda image: gray)
    monkeypatch.setattr(api, "find_silhouette", lambda g: setup["silhouette"])
    monkeypatch.setattr(api, "fit_baseline", lambda g, s: Baseline(baseline.origin, baseline.direction,
                                                                   setup["residual_px"], setup["side_gap_px"]))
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


def test_silhouette_flags_and_a_baseline_from_the_gap_tips(stub_pipeline):
    stub_pipeline["silhouette"] = replace(stub_pipeline["silhouette"], flags=("outline_gap",))
    assert measure("drop.png", method="circle").flags == ("outline_gap",)
    stub_pipeline.update(residual_px=float("nan"), side_gap_px=float("nan"))
    assert measure("drop.png", method="circle").flags == ("outline_gap", "baseline_from_gap_tips")
    stub_pipeline["silhouette"] = replace(stub_pipeline["silhouette"], flags=("baseline_from_gap_tips",))
    assert measure("drop.png").flags == ("gravity_unknown", "baseline_from_gap_tips")


def test_warnings_leave_out_the_informational_flags():
    m, _ = cap_measurement(side_flags=("foot_not_found", "gravity_bias"), flags=("gravity_unknown", "near_border"))
    assert INFORMATIONAL_FLAGS == {"gravity_unknown", "foot_not_found", "baseline_from_gap_tips",
                                   "baseline_from_mirror_plane", "soft_substrate_edge"}
    assert warnings(m) == ("near_border", "left:gravity_bias", "right:gravity_bias")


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
    ({"side_gap_px": float("nan"), "residual_px": 1.9}, ()),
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
    assert all_flags(m) == ("asymmetric", "right:near_border")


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
    x, y = big.to_image(big.left.contact_xy)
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

    def reduced_fails(gray, step, *args):
        calls.append(step)
        if step > 1:
            raise MeasurementError("reduced grid failed")
        return real(gray, step, *args)

    monkeypatch.setattr(api, "_measure", reduced_fails)
    from conftest import IMAGES

    from dropangle.imageio import read_gray

    big = np.kron(read_gray(IMAGES / "al-8ul-2.png"), np.ones((2, 2)))
    assert measure(big, method="circle").image_step == 1 and calls == [2, 1]
    monkeypatch.setattr(api, "_measure", lambda gray, step, *args: (_ for _ in ()).throw(MeasurementError(f"s{step}")))
    with pytest.raises(MeasurementError, match="^s2$"):
        measure(big)
