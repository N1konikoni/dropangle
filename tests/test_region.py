"""A region of interest measures the drop as the whole image does, says so, or fails with the reason."""

from __future__ import annotations

import numpy as np
import pytest
from conftest import IMAGES
from test_silhouette import BACKGROUND, Cap, render_cap

from dropangle.api import Failure, measure, measure_drops
from dropangle.imageio import read_gray
from dropangle.types import Measurement, MeasurementError

LEFT, TOP, RIGHT, BOTTOM = 300, 60, 701, 420
"""A region 80 px or more around the caps drawn at x = 500 with half bases up to 120 px."""


def _cap(angle: float, half_base: float, **scene) -> Cap:
    """A cap in the middle of a frame wide enough to hold regions that leave most of it out."""
    return render_cap(angle, half_base=half_base, shape=(480, 1000), contact=(500.0, 330.0), supersample=2, **scene)


def _same(part: Measurement, whole: Measurement) -> None:
    assert part.flags == whole.flags
    assert part.baseline.height_sd_px == pytest.approx(whole.baseline.height_sd_px, abs=0.01)
    for a, b in ((part.left, whole.left), (part.right, whole.right)):
        assert a.angle_deg == pytest.approx(b.angle_deg, abs=0.05)
        assert a.uncertainty_deg == pytest.approx(b.uncertainty_deg, abs=0.05)
        assert a.contact_xy == pytest.approx(b.contact_xy, abs=0.2)


def test_the_gap_tips_are_found_at_the_gray_levels_of_the_whole_image():
    """The region leaves out the lighter substrate far from the drop, which sets the dark level: with a
    level of its own it missed the tips of the gaps and read 12 degrees less."""
    image = _cap(150, 60.0, glow=(30.0, 0.4)).image.copy()
    image[333:, :250] = image[333:, 751:] = image[440:] = 0.3
    whole = measure(image, method="circle")
    assert "baseline_from_gap_tips" in whole.flags
    _same(measure(image, method="circle", roi=(LEFT, TOP, RIGHT, BOTTOM)), whole)


def test_the_baseline_starts_from_the_substrate_line_of_the_whole_image():
    """The substrate is chipped 7 px deep right of the drop, over most of the substrate in the region:
    its own rough line ran through the chip, and moved the baseline there."""
    cap = _cap(60, 120.0)
    image = cap.image.copy()
    image[330:337, 640:760] = BACKGROUND
    whole = measure(image, method="circle")
    assert whole.left.angle_deg == pytest.approx(60.0, abs=0.5)
    _same(measure(image, method="circle", roi=(320, TOP, 750, BOTTOM)), whole)


def test_a_region_does_not_hide_a_substrate_edge_that_fades_beyond_it():
    """The substrate edge is sharp up to 55 px beside the drop and fades beyond: the whole image is
    uncertain about its height, and so is the region that shows the sharp part only."""
    image, faded = _cap(60, 150.0).image.copy(), _cap(60, 150.0, glow=(30.0, 0.6)).image
    far = np.abs(np.arange(1000) - 500) > 205
    image[:, far] = faded[:, far]
    whole = measure(image, method="circle")
    assert whole.warnings == ("left:uncertain", "right:uncertain")
    _same(measure(image, method="circle", roi=(295, 100, 706, BOTTOM)), whole)


@pytest.mark.parametrize("angle, half_base", [(75, 110.0), (90, 100.0), (120, 85.0)])
@pytest.mark.parametrize("cut", [0.1, 0.35, 0.45, 0.6, 0.8])
def test_a_region_that_cuts_the_top_off_fails(angle, half_base, cut):
    """At about 0.4 of its height a cut drop widens slowly enough to be followed as a needle, and near
    its equator it does not widen at all: only the rows above the region show that it is none."""
    cap = _cap(angle, half_base)
    top = round(330.0 - (1.0 - cut) * cap.height_px)
    with pytest.raises(MeasurementError, match="the region of interest cuts .* at its top border"):
        measure(cap.image, method="circle", roi=(0, top, 1000, 480))
    with pytest.raises(MeasurementError, match="touches the top image border|no drop found"):
        measure(cap.image[top:], method="circle")


def test_a_cut_drop_with_a_given_baseline_is_not_taken_for_a_light_one():
    for roi in ((0, 485, 1280, 960), (500, 0, 700, 960)):
        with pytest.raises(MeasurementError, match="the region of interest cuts"):
            measure(IMAGES / "al-4ul-6.png", method="circle", roi=roi, baseline=((200, 646), (1100, 643)))


def test_a_photograph_cut_through_the_drop_is_no_needle():
    path = IMAGES / "al-4ul-6.png"
    for options in ({}, {"needle_mm": 0.5}):
        with pytest.raises(MeasurementError, match="the region of interest cuts .* at its top border"):
            measure(path, method="circle", roi=(0, 528, 1280, 960), **options)


@pytest.mark.parametrize("tilt", [0.0, 4.0])
@pytest.mark.parametrize("top", [100, 200])
def test_a_needle_through_the_top_of_a_region_is_left_out(top, tilt):
    cap = _cap(90, 100.0, needle=(16.0, 12.0, tilt))
    whole = measure(cap.image, method="circle", needle_mm=0.5)
    part = measure(cap.image, method="circle", needle_mm=0.5, roi=(LEFT, top, RIGHT, BOTTOM))
    assert whole.silhouette.needle_width_px == pytest.approx(16.0, abs=0.1)
    assert part.silhouette.needle_width_px == pytest.approx(whole.silhouette.needle_width_px, abs=0.1)
    _same(part, whole)


def test_a_needle_that_widens_into_its_holder_above_the_region_is_left_out():
    image = _cap(90, 100.0, needle=(16.0, 12.0, 0.0)).image.copy()
    image[:80, 350:650] = 0.08
    part = measure(image, method="circle", roi=(LEFT, 150, RIGHT, BOTTOM))
    assert part.silhouette.needle_width_px == pytest.approx(16.0, abs=0.1)
    assert part.left.angle_deg == pytest.approx(90.0, abs=0.5)


@pytest.mark.parametrize("bottom, message", [(334, "ends [0-9]+ px below the substrate line"),
                                             (326, "ends [0-9]+ px above the substrate line")])
def test_a_region_that_ends_at_the_substrate_line_fails(bottom, message):
    with pytest.raises(MeasurementError, match=message):
        measure(_cap(60, 120.0).image, method="circle", roi=(LEFT, TOP, RIGHT, bottom))


def test_a_region_too_narrow_for_the_baseline_is_flagged():
    path = IMAGES / "al-12ul-5.png"
    whole = measure(path, method="circle")
    x0, x1 = int(whole.left.contact_xy[0]), int(whole.right.contact_xy[0])
    narrow = measure(path, method="circle", roi=(x0 - 40, 300, x1 + 41, 800))
    assert "roi_cuts_substrate" in narrow.warnings
    wide = measure(path, method="circle", roi=(x0 - 80, 300, x1 + 81, 800))
    assert wide.warnings == whole.warnings


def test_a_substrate_line_that_only_the_region_shows_is_flagged():
    """The drop sits on a stage; most of the frame shows the edge of the table 70 px below it."""
    image = _cap(60, 100.0).image.copy()
    image[330:400, :300] = image[330:400, 700:] = BACKGROUND
    m = measure(image, method="circle", roi=(320, 150, 680, 370))
    assert m.left.angle_deg == pytest.approx(60.0, abs=0.5) and m.right.angle_deg == pytest.approx(60.0, abs=0.5)
    assert "roi_moves_baseline" in m.warnings


def test_a_drop_near_the_image_border_stays_flagged_in_a_region():
    cap = render_cap(60, half_base=100.0, shape=(480, 1000), contact=(145.0, 330.0), supersample=2)
    assert "near_border" in measure(cap.image, method="circle").flags
    assert measure(cap.image, method="circle", roi=(0, TOP, 400, BOTTOM)).flags.count("near_border") == 1


def test_the_regions_of_several_drops_are_not_flagged():
    """measure_drops measures each drop between its neighbours, by the substrate it stands on."""
    pair = np.hstack([read_gray(IMAGES / name)[:, 150:1130] for name in ("cfrp-8ul-2.png", "cfrp-8ul-3.png")])
    results = measure_drops(pair, method="circle")
    assert len(results) == 2 and not any(isinstance(r, Failure) for r in results)
    assert not any(flag.startswith("roi_") for r in results for flag in r.flags)


@pytest.mark.parametrize("roi", [(400, 0, 1000, 480), (300, 200, 1000, 480), (400, 200, 1000, 480)])
def test_a_region_that_cuts_a_drop_beside_a_small_one_fails(roi):
    """Cut at its side, its top or both, the large drop must not leave its small neighbour as the result."""
    image = np.minimum(render_cap(80, half_base=200.0, shape=(480, 1000), contact=(400.0, 330.0)).image,
                       render_cap(60, half_base=40.0, shape=(480, 1000), contact=(800.0, 330.0)).image)
    with pytest.raises(MeasurementError, match="the region of interest cuts the dark object"):
        measure(image, method="circle", roi=roi)


def test_the_dark_frame_in_a_region_is_no_cut_drop():
    """The region's right and top borders run through the dark band down the image's right side."""
    image = _cap(60, 50.0).image.copy()
    image[:, 700:] = 0.08
    m = measure(image, method="circle", roi=(300, 60, 900, 460))
    assert m.left.angle_deg == pytest.approx(60.0, abs=0.6) and m.warnings == ()


def test_a_baseline_from_one_side_only_is_flagged():
    """The substrate ends right of the drop, so its line, and its tilt, come from the left side."""
    image = _cap(60, 100.0).image.copy()
    image[:, 605:] = BACKGROUND
    m = measure(image, method="circle")
    assert np.isnan(m.baseline.side_gap_px) and "baseline_one_side" in m.warnings
    given = measure(image, method="circle", baseline=((300.0, 330.0), (600.0, 330.0)))
    assert "baseline_one_side" not in given.flags


@pytest.mark.parametrize("off", [-4.0, -3.0, -2.0, -1.0, 1.0, 2.0, 3.0, 4.0, 6.0])
@pytest.mark.parametrize("angle, half_base", [(30, 75.0), (60, 50.0), (100, 50.0), (130, 75.0)])
def test_a_given_baseline_off_the_edge_is_covered_or_flagged(angle, half_base, off):
    """A line drawn a few px too high or too low (off > 0): the true angle lies within the uncertainty
    (10 % more on flat drops), or the measurement says that the line is off the edge."""
    m = measure(_cap(angle, half_base).image, method="circle", baseline=((350.0, 330.0 + off), (650.0, 330.0 + off)))
    for side in (m.left, m.right):
        assert "baseline_off_edge" in m.flags or abs(side.angle_deg - angle) <= max(1.0, 1.1 * side.uncertainty_deg)


def test_a_drop_in_a_groove_is_measured_in_a_region_on_a_given_baseline():
    """The substrate line of the whole image runs along the walls, above the drop, so no edge checks the line."""
    image = _cap(60, 60.0).image.copy()
    image[200:, :330] = image[200:, 700:] = 0.1
    m = measure(image, method="circle", roi=(335, 100, 695, 470), baseline=((400, 330), (600, 330)))
    assert m.left.angle_deg == pytest.approx(60.0, abs=0.6) and m.right.angle_deg == pytest.approx(60.0, abs=0.6)
