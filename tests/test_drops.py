"""Several drops in one image: find_drops, measure_drops and measure_many(all_drops=True), on rendered
caps and on benchmark drops set side by side (acceptance criterion C3)."""

from __future__ import annotations

import math

import numpy as np
import pytest
from conftest import IMAGES
from test_silhouette import render_cap

from dropangle.api import Failure, measure, measure_drops, measure_many
from dropangle.imageio import read_gray
from dropangle.results import warnings
from dropangle.silhouette import find_drops
from dropangle.types import Measurement, MeasurementError


def caps(*contacts: float, shape: tuple[int, int] = (480, 640)) -> np.ndarray:
    """Rendered 60 degree caps 160 px wide, centred at each x, on one substrate at y = 330."""
    return np.minimum.reduce([render_cap(60, half_base=80.0, contact=(x, 330.0), shape=shape).image for x in contacts])


def side_by_side(names: list[str], gaps: list[int], outer: int = 150) -> tuple[np.ndarray, list[Measurement]]:
    """Benchmark drops cut out of their images and set side by side, gaps[i] px between the contact
    points of drop i and drop i + 1 and outer px beyond the outermost ones, each moved by whole rows
    so that the substrate runs on at the seams; and each drop measured alone (circle method)."""
    pieces, alone, level = [], [], None
    margins = [outer, *(g // 2 for g in gaps)], [*(g - g // 2 for g in gaps), outer]
    for name, before, after in zip(names, *margins, strict=True):
        gray = read_gray(IMAGES / name)
        m = measure(gray, method="circle")
        x0 = int(math.floor(m.left.contact_xy[0])) - before
        x1 = int(math.ceil(m.right.contact_xy[0])) + after
        b = m.baseline
        y = [b.origin[1] + (x - b.origin[0]) * b.direction[1] / b.direction[0] for x in (x0, x1 - 1)]
        dy = 0 if level is None else int(round(level - y[0]))
        rows = np.clip(np.arange(gray.shape[0]) - dy, 0, gray.shape[0] - 1)
        pieces.append(gray[rows, x0:x1])
        alone.append(m)
        level = y[1] + dy
    return np.hstack(pieces), alone


def test_find_drops_lists_whole_and_cut_drops_left_to_right():
    drops = find_drops(caps(480.0, 230.0, 15.0))
    assert [d.borders for d in drops] == [("left",), (), ()]
    assert [d.columns[0] < d.bbox[0] <= d.bbox[2] < d.columns[1] for d in drops[1:]] == [True, True]
    assert drops[1].columns[0] - drops[0].columns[1] > 40 and drops[2].columns[0] - drops[1].columns[1] > 75
    for drop, x in zip(drops[1:], (230.0, 480.0), strict=True):
        assert x - 85 <= drop.columns[0] <= x - 78 and x + 78 <= drop.columns[1] <= x + 85


def test_find_drops_tells_touching_drops_apart():
    joined = find_drops(caps(260.0, 380.0))
    assert len(joined) == 2 and joined[0].columns[1] + 1 == joined[1].columns[0]
    assert 310 <= joined[0].columns[1] <= 330, "parted where the tops meet"
    feet = find_drops(caps(242.0, 398.0))
    assert len(feet) == 2 and feet[0].columns[1] + 1 == feet[1].columns[0], "contact lines 4 px into each other"
    apart = find_drops(caps(238.0, 402.0))
    assert apart[1].columns[0] - apart[0].columns[1] > 3, "4 px of substrate between the contact lines"


@pytest.mark.parametrize("image", [render_cap(60).image, render_cap(90, needle=(20.0, 15.0, 0.0)).image,
                                   render_cap(150).image, render_cap(120, glow=(30.0, 0.25)).image])
def test_one_drop_is_one_drop(image):
    assert len(find_drops(image)) == 1


def test_one_drop_measures_as_measure_does():
    gray = read_gray(IMAGES / "cfrp-8ul-5.png")
    alone = measure(gray)
    (m,) = measure_drops(gray)
    assert (m.source, m.drop_index, m.roi) == ("<array>#1", 1, None)
    assert (m.left, m.right, m.flags) == (alone.left, alone.right, alone.flags)
    (named,) = measure_drops(IMAGES / "cfrp-8ul-5.png", method="circle")
    assert named.source == "cfrp-8ul-5.png#1"


def test_each_drop_is_measured_on_the_substrate_between_its_neighbours():
    image = caps(130.0, 500.0)
    drops = find_drops(image)
    assert 208 <= drops[0].columns[1] <= 212 and 418 <= drops[1].columns[0] <= 422
    results = measure_drops(image, method="circle")
    assert [r.source for r in results] == ["<array>#1", "<array>#2"]
    assert [r.drop_index for r in results] == [1, 2]
    first, second = results
    assert first.roi == (0, 0, drops[1].columns[0], 480) and second.roi == (drops[0].columns[1] + 1, 0, 640, 480)
    for m, x in zip(results, (130.0, 500.0), strict=True):
        assert m.left.angle_deg == pytest.approx(60.0, abs=0.5) and m.right.angle_deg == pytest.approx(60.0, abs=0.5)
        assert m.to_image(m.left.contact_xy)[0] == pytest.approx(x - 80.0, abs=1.0)
        assert "near_neighbour" not in m.flags


def test_drops_cut_by_the_frame_or_touching_fail_with_the_reason():
    results = measure_drops(caps(25.0, 230.0, 340.0, 600.0, shape=(480, 800)), method="circle")
    assert [type(r) for r in results] == [Failure, Failure, Failure, Measurement]
    assert [r.source for r in results] == ["<array>#1", "<array>#2", "<array>#3", "<array>#4"]
    assert "cut by the frame: it touches the left border of the image" in results[0].message
    assert "touches drop 3 on its right" in results[1].message and "touches drop 2 on its left" in results[2].message
    assert results[3].left.angle_deg == pytest.approx(60.0, abs=0.5)


def test_a_neighbour_closer_than_the_baseline_needs_is_flagged():
    """16 px between the contact points leave too little substrate for a line on that side; the
    rendered substrate is flat, so the line from the other side happens to be right."""
    results = measure_drops(caps(170.0, 346.0), method="circle")
    assert all(isinstance(r, Measurement) for r in results)
    for m in results:
        assert {"near_neighbour", "baseline_one_side"} <= set(warnings(m)) and math.isnan(m.baseline.side_gap_px)
    roomy = measure_drops(caps(130.0, 500.0), method="circle")
    assert all("near_neighbour" not in m.flags and np.isfinite(m.baseline.side_gap_px) for m in roomy)
    given = measure_drops(caps(170.0, 346.0), method="circle", baseline=((0.0, 330.0), (639.0, 330.0)))
    for m in given:
        assert "baseline_given" in m.flags and "near_neighbour" not in m.flags
        assert m.left.angle_deg == pytest.approx(60.0, abs=0.5) and m.right.angle_deg == pytest.approx(60.0, abs=0.5)


def test_one_volume_for_drops_of_different_size_is_flagged():
    """One image has one scale: the volume of one drop given to the other makes its scale, sizes and
    gravity wrong. Drops of the same size agree, and so do any drops with the scale itself."""
    unequal = np.minimum(render_cap(110, half_base=50.0, contact=(150.0, 330.0)).image,
                         render_cap(110, half_base=90.0, contact=(450.0, 330.0)).image)
    results = measure_drops(unequal, volume_ul=8.0)
    assert len(results) == 2 and all("scales_disagree" in warnings(m) for m in results)
    assert results[0].scale_px_per_mm < 0.7 * results[1].scale_px_per_mm
    assert not any("scales_disagree" in m.flags for m in measure_drops(unequal, scale_px_per_mm=40.0))
    assert not any("scales_disagree" in m.flags for m in measure_drops(caps(130.0, 500.0), volume_ul=8.0))


def test_a_small_drop_beside_a_large_one_is_measured_and_dust_is_not():
    """The small drop has 5 % of the large one's area. The upright hair is 20 px wide, and larger than it."""
    image = np.minimum(render_cap(90, half_base=150.0, contact=(220.0, 330.0), shape=(480, 1000)).image,
                       render_cap(60, half_base=55.0, contact=(560.0, 330.0), shape=(480, 1000)).image)
    image[200:332, 800:820] = 0.08
    results = measure_drops(image, method="circle")
    assert len(results) == 2
    for m, angle in zip(results, (90.0, 60.0), strict=True):
        assert m.left.angle_deg == pytest.approx(angle, abs=0.6) and m.right.angle_deg == pytest.approx(angle, abs=0.6)
        assert warnings(m) == ()


def test_a_region_that_cuts_the_substrate_beside_several_drops_is_flagged():
    image = caps(200.0, 600.0, shape=(480, 800))
    tight = measure_drops(image, method="circle", roi=(90, 0, 710, 480))
    assert ["roi_cuts_substrate" in warnings(m) for m in tight] == [True, True]
    one = measure_drops(image, method="circle", roi=(90, 0, 800, 480))
    assert ["roi_cuts_substrate" in warnings(m) for m in one] == [True, False]
    given = measure_drops(image, method="circle", roi=(90, 0, 710, 480), baseline=((0.0, 330.0), (799.0, 330.0)))
    assert not any("roi_cuts_substrate" in m.flags for m in given), "no substrate edge is needed"


def test_a_region_of_interest_limits_the_drops():
    image = caps(130.0, 500.0, 1000.0, shape=(480, 1200))
    results = measure_drops(image, method="circle", roi=(300, 0, 1200, 480))
    assert isinstance(results[0], Measurement) and len(results) == 2 and results[0].roi[0] == 300
    assert results[0].to_image(results[0].left.contact_xy)[0] == pytest.approx(420.0, abs=1.0)
    cut = measure_drops(image, method="circle", roi=(100, 0, 1200, 480))
    assert "touches the left border of the region of interest" in cut[0].message


def test_an_image_without_a_drop_raises_as_measure_does():
    with pytest.raises(MeasurementError, match="no drop found"):
        measure_drops(np.full((200, 300), 0.5))


@pytest.mark.parametrize("names, gaps", [
    (["al-8ul-2.png", "cfrp-4ul-3.png"], [300]),
    (["cfrp-12ul-6.png", "al-4ul-8.png", "cfrp-8ul-1.png"], [200, 300]),
])
def test_benchmark_drops_side_by_side_read_as_each_alone(names, gaps):
    """C3; with 140 px or more between neighbouring contact points, the 48 benchmark drops in pairs
    and triples stay within 0.09 degrees of their own image (api.NEAR_NEIGHBOUR)."""
    image, alone = side_by_side(names, gaps)
    results = measure_drops(image, method="circle")
    assert len(results) == len(names)
    for m, single in zip(results, alone, strict=True):
        assert m.left.angle_deg == pytest.approx(single.left.angle_deg, abs=0.1)
        assert m.right.angle_deg == pytest.approx(single.right.angle_deg, abs=0.1)
        assert "near_neighbour" not in m.flags


def test_benchmark_drops_touching_fail():
    image, _ = side_by_side(["al-4ul-1.png", "al-4ul-2.png"], [0])
    results = measure_drops(image, method="circle")
    assert [type(r) for r in results] == [Failure, Failure]
    assert all("with no substrate seen between them" in r.message for r in results)


def test_measure_many_lists_the_drops_of_each_image(tmp_path):
    from PIL import Image

    Image.fromarray((caps(130.0, 500.0) * 255).astype(np.uint8)).save(tmp_path / "two.png")
    (tmp_path / "bad.png").write_bytes(b"not an image")
    results = list(measure_many([tmp_path / "two.png", tmp_path / "bad.png", IMAGES / "al-8ul-2.png"],
                                method="circle", all_drops=True))
    assert [r.source for r in results] == ["two.png#1", "two.png#2", "bad.png", "al-8ul-2.png#1"]
    assert [type(r) for r in results] == [Measurement, Measurement, Failure, Measurement]
    (several,) = measure_many([tmp_path / "two.png"], method="circle")
    assert isinstance(several, Failure) and "found 2 drops" in several.message
    assert "measure_drops (dropangle measure --all-drops)" in several.message


def test_the_several_drops_message_lists_them_left_to_right():
    image = np.minimum(render_cap(60, half_base=60.0, contact=(160.0, 330.0)).image,
                       render_cap(60, half_base=100.0, contact=(460.0, 330.0)).image)
    with pytest.raises(MeasurementError, match=r"found 2 drops on the substrate \(at x = 1[56]\d, x = 4[56]\d\)"):
        measure(image)
