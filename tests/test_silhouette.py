"""Outline, baseline and profile on synthetic caps with known geometry and on the benchmark images."""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass, replace

import numpy as np
import pytest
from conftest import IMAGES, REPO
from scipy import ndimage as ndi

from dropangle.api import measure
from dropangle.baseline import FLAGS, fit_baseline
from dropangle.imageio import read_gray
from dropangle.profile import make_profile
from dropangle.scene import View
from dropangle.silhouette import find_silhouette
from dropangle.types import Baseline, MeasurementError, Profile, Silhouette

sys.path.insert(0, str(REPO / "tools"))
import synth  # noqa: E402

BACKGROUND, SUBSTRATE, DROP, SPOT = 0.9, 0.15, 0.08, 0.95
HALF_BASE = {15: 250.0, 20: 200.0, 60: 150.0, 90: 120.0, 120: 100.0, 150: 60.0}


@dataclass(frozen=True)
class Cap:
    """A rendered spherical cap: the image, its contact points (image x, y) and the substrate tilt."""

    image: np.ndarray
    contacts: np.ndarray
    tilt_deg: float
    height_px: float
    line: Baseline


def render_cap(angle_deg: float, *, tilt_deg: float = 0.0, half_base: float | None = None,
               shape: tuple[int, int] = (480, 640), contact: tuple[float, float] = (320.0, 330.0),
               spot: bool = False, needle: tuple[float, float, float] | None = None, mirror_gap: float | None = None,
               glow: tuple[float, float] | None = None, supersample: int = 4) -> Cap:
    """A dark cap on a dark substrate below a bright background, area-averaged over supersample^2
    samples per pixel. needle = (width, depth into the drop, tilt in degrees) adds a dark rod from the
    top border through the apex; mirror_gap adds a mirror image of the drop as dark as the drop, with
    the substrate that far below the contact line. glow = (height, floor) dims the background
    towards the substrate: it falls linearly to floor times its brightness over that height."""
    theta, tilt = math.radians(angle_deg), math.radians(tilt_deg)
    half = HALF_BASE[angle_deg] if half_base is None else half_base
    radius = half / math.sin(theta)
    centre_h = -radius * math.cos(theta)
    line = Baseline(origin=np.array(contact), direction=np.array([math.cos(tilt), -math.sin(tilt)]),
                    residual_px=0.0, side_gap_px=0.0)
    rows, cols = shape
    y, x = np.mgrid[0:rows * supersample, 0:cols * supersample]
    x = (x + 0.5) / supersample - 0.5
    y = (y + 0.5) / supersample - 0.5
    local = line.to_local(np.column_stack([x.ravel(), y.ravel()]))
    s, h = local[:, 0].reshape(x.shape), local[:, 1].reshape(x.shape)
    inside = s ** 2 + (h - centre_h) ** 2 <= radius ** 2
    image = np.full(x.shape, BACKGROUND)
    if glow is not None:
        image = BACKGROUND * (glow[1] + (1.0 - glow[1]) * np.clip(h / glow[0], 0.0, 1.0))
    if mirror_gap is None:
        image[h < 0] = SUBSTRATE
    else:
        image[h < -mirror_gap] = SUBSTRATE
        image[(h < 0) & (s ** 2 + (-h - centre_h) ** 2 <= radius ** 2)] = DROP
    image[(h >= 0) & inside] = DROP
    height = radius + centre_h
    if spot:
        image[(h >= 0) & ((s / (0.3 * half)) ** 2 + ((h - 0.4 * height) / (0.15 * height)) ** 2 <= 1)] = SPOT
    if needle is not None:
        width, depth, needle_tilt = needle
        lean = math.radians(needle_tilt)
        apex = line.to_image(np.array([[0.0, height]]))[0]
        across = (x - apex[0]) * math.cos(lean) - (y - apex[1]) * math.sin(lean)
        image[(np.abs(across) <= width / 2) & (y <= apex[1] + depth)] = DROP
    image = image.reshape(rows, supersample, cols, supersample).mean(axis=(1, 3))
    contacts = line.to_image(np.array([[-half, 0.0], [half, 0.0]]))
    return Cap(image=image, contacts=contacts, tilt_deg=tilt_deg, height_px=height, line=line)


def measure_stage(image: np.ndarray) -> Profile:
    silhouette = find_silhouette(View(image))
    return make_profile(silhouette, fit_baseline(View(image), silhouette))


def contact_point(profile: Profile, side: str) -> np.ndarray:
    """Image point where a quadratic s(h) through the flank between 2 and 12 px meets the baseline."""
    flank = profile.flank(side)
    near = (flank[:, 1] >= 2.0) & (flank[:, 1] <= 12.0)
    s0 = np.polyval(np.polyfit(flank[near, 1], flank[near, 0], 2), 0.0)
    return profile.baseline.to_image(np.array([[s0, 0.0]]))[0]


@pytest.mark.parametrize("tilt", [0.0, 3.0])
@pytest.mark.parametrize("angle", [20, 60, 90, 120, 150])
def test_synthetic_cap(angle, tilt):
    cap = render_cap(angle, tilt_deg=tilt)
    profile = measure_stage(cap.image)
    assert profile.baseline.tilt_deg == pytest.approx(tilt, abs=0.2)
    assert profile.apex_h == pytest.approx(cap.height_px, abs=1.0)
    for side, truth in zip(("left", "right"), cap.contacts, strict=True):
        assert np.hypot(*(contact_point(profile, side) - truth)) <= 1.5, side
        flank = profile.flank(side)
        assert np.all(np.diff(flank[:, 1]) >= 0) and flank[0, 1] > 0
        assert flank[-1, 1] == pytest.approx(profile.apex_h, abs=1.0)
        assert profile.foot_h[side] is None
    assert profile.left[:, 0].max() <= profile.right[:, 0].min() + 1.0


def test_overhanging_flank_is_not_a_function_of_s():
    profile = measure_stage(render_cap(150).image)
    s = -profile.right[:, 0]
    widest = int(np.argmax(-s))
    assert 5 < profile.right[widest, 1] < profile.apex_h - 5
    assert s[0] > s[widest] + 10 and s[-1] > s[widest] + 10


def test_flat_drop_inside_the_frame():
    cap = render_cap(15, shape=(400, 700), contact=(350.0, 300.0))
    profile = measure_stage(cap.image)
    for side, truth in zip(("left", "right"), cap.contacts, strict=True):
        assert np.hypot(*(contact_point(profile, side) - truth)) <= 1.5


def test_bright_spot_inside_the_drop_is_not_outline():
    plain, spotted = (measure_stage(render_cap(60, spot=spot).image) for spot in (False, True))
    assert spotted.apex_h == pytest.approx(plain.apex_h, abs=0.05)
    for side in ("left", "right"):
        assert np.allclose(spotted.flank(side), plain.flank(side), atol=0.05)


@pytest.mark.parametrize("reflection", [0.0, 0.4, 0.6])
@pytest.mark.parametrize("blur", [0.0, 1.5])
@pytest.mark.parametrize("angle", [30.0, 90.0, 150.0])
def test_baseline_with_and_without_mirror_reflection(angle, blur, reflection):
    pixels, truth = synth.render(synth.Scene(angle, width_px=360.0 if angle < 140 else 260.0, tilt_deg=2.0,
                                             reflection=reflection, blur_px=blur))
    image = pixels / 255.0
    view = View(image)
    silhouette = find_silhouette(view)
    baseline = fit_baseline(view, silhouette)
    heights = baseline.to_local(np.array([truth.left_xy, truth.right_xy]))[:, 1]
    assert np.abs(heights).max() <= 0.3
    assert baseline.tilt_deg == pytest.approx(truth.tilt_deg, abs=0.1)


@pytest.mark.parametrize("angle", [60, 120])
def test_reflection_as_dark_as_the_drop_is_cut_at_the_mirror_plane(angle):
    cap = render_cap(angle, mirror_gap=8.0)
    profile = measure_stage(cap.image)
    heights = profile.baseline.to_local(cap.contacts)[:, 1]
    assert np.abs(heights).max() <= 1.0
    assert profile.apex_h == pytest.approx(cap.height_px, abs=1.5)


@pytest.mark.parametrize("angle, tilt", [(150, 0.0), (120, 2.0), (150, -3.0)])
def test_overhanging_drop_in_a_dim_glow_meets_the_substrate_at_the_gap_tips(angle, tilt):
    cap = render_cap(angle, tilt_deg=tilt, glow=(30.0, 0.4))
    view = View(cap.image)
    silhouette = find_silhouette(view)
    baseline = fit_baseline(view, silhouette)
    assert np.abs(baseline.to_local(cap.contacts)[:, 1]).max() <= 1.5
    assert baseline.tilt_deg == pytest.approx(tilt, abs=0.2)


@pytest.mark.parametrize("scene, flags", [
    ({}, ()),
    ({"glow": (30.0, 0.4)}, ("soft_substrate_edge",)),
    ({"angle": 150, "glow": (30.0, 0.4)}, ("baseline_from_gap_tips",)),
    ({"angle": 120, "mirror_gap": 8.0}, ("baseline_from_mirror_plane",)),
])
def test_the_baseline_notes_how_it_was_found(scene, flags):
    scene = dict(scene)
    image = render_cap(scene.pop("angle", 60), **scene).image
    silhouette = find_silhouette(View(image))
    assert silhouette.flags == () and fit_baseline(View(image), silhouette).flags == flags
    assert all(flag in FLAGS for flag in flags)


@pytest.mark.parametrize("angle", [75, 80, 100, 105])
@pytest.mark.parametrize("depth", [20.0, 40.0])
def test_a_dark_reflection_near_90_degrees_is_cut_at_the_mirror_plane(angle, depth):
    """The drop and its reflection then join in a weak corner. Taken for one drop they read 8 to 36 degrees too high."""
    m = measure(render_cap(angle, mirror_gap=depth, half_base=120.0).image)
    assert "baseline_from_mirror_plane" in m.flags and m.mean_deg == pytest.approx(angle, abs=0.5)


@pytest.mark.parametrize("angle, half_base", [(120, 60.0), (150, 15.0), (165, 20.0), (170, 8.0)])
def test_the_equator_of_a_drop_is_no_mirror_plane(angle, half_base):
    """It is mirror-symmetric too, and sharply curved on a small drop, but has no corner."""
    m = measure(render_cap(angle, half_base=half_base).image)
    assert "baseline_from_mirror_plane" not in m.flags
    assert abs(m.left.angle_deg - angle) <= m.left.uncertainty_deg


def seen_from_above(angle: float, by_px: float, *, thick_px: float | None = None) -> Cap:
    """A cap whose substrate goes on behind it: its far edge shows by_px above the contact line, 0 for a level
    camera. thick_px ends the substrate that far below the contact line, on a brighter stage."""
    cap = render_cap(angle, contact=(320.0, 300.0))
    x, y = np.meshgrid(np.arange(cap.image.shape[1]), np.arange(cap.image.shape[0]))
    height = cap.line.to_local(np.column_stack([x.ravel(), y.ravel()]))[:, 1].reshape(x.shape)
    image = np.where((height > -1) & (height < by_px) & (cap.image > SUBSTRATE), SUBSTRATE, cap.image)
    if thick_px is not None:
        image = np.where(height < -thick_px, 0.5, image)
    return replace(cap, image=ndi.gaussian_filter(image, 1.0))


@pytest.mark.parametrize("angle", [60, 90, 120])
def test_a_camera_that_looks_down_is_noticed(angle):
    """The substrate line is then the far edge of the substrate, the drop is cut, and what is left is still a drop."""
    cap = seen_from_above(angle, 25.0)
    m = measure(cap.image)
    assert m.mean_deg < angle - 5 and "edge_below_baseline" in m.warnings
    ends = [(20.0, 300.0), (620.0, 300.0)]
    given = measure(cap.image, baseline=ends)
    assert given.mean_deg == pytest.approx(angle, abs=2.0) and "edge_below_baseline" not in given.warnings


@pytest.mark.parametrize("scene", [seen_from_above(90, 0.0), seen_from_above(60, 0.0, thick_px=60.0),
                                   seen_from_above(120, 0.0, thick_px=120.0), render_cap(60, mirror_gap=20.0),
                                   render_cap(120, mirror_gap=30.0)],
                         ids=["level", "thin substrate", "thin substrate, 120", "mirror", "mirror, 120"])
def test_edges_below_a_right_line_are_no_reason_to_doubt_it(scene):
    assert "edge_below_baseline" not in measure(scene.image).flags


def test_clean_image_keeps_one_pixel_of_baseline_height_uncertainty():
    cap = render_cap(90, tilt_deg=3.0)
    assert fit_baseline(View(cap.image), find_silhouette(View(cap.image))).height_sd_px == 1.0


@pytest.mark.parametrize("angle, floor", [(60, 0.25), (90, 0.25), (60, 0.4)])
def test_baseline_height_uncertainty_covers_the_line_under_a_glow(angle, floor):
    cap = render_cap(angle, glow=(30.0, floor))
    baseline = fit_baseline(View(cap.image), find_silhouette(View(cap.image)))
    assert np.abs(baseline.to_local(cap.contacts)[:, 1]).max() <= 2.0 * baseline.height_sd_px


def test_needle_into_the_drop_is_left_out():
    plain = measure_stage(render_cap(90).image)
    image = render_cap(90, needle=(16.0, 12.0, 0.0)).image
    silhouette = find_silhouette(View(image))
    steps = np.hypot(*np.diff(silhouette.outline, axis=0).T)
    assert steps.max() >= 16.0
    profile = make_profile(silhouette, fit_baseline(View(image), silhouette))
    assert profile.baseline.tilt_deg == pytest.approx(plain.baseline.tilt_deg, abs=0.05)
    for side in ("left", "right"):
        assert np.hypot(*(contact_point(profile, side) - contact_point(plain, side))) <= 0.2
        low = profile.flank(side)[profile.flank(side)[:, 1] < 0.8 * profile.apex_h]
        reference = plain.flank(side)
        assert np.abs(np.interp(low[:, 1], reference[:, 1], reference[:, 0]) - low[:, 0]).max() <= 0.3


def test_needle_above_the_drop_is_ignored():
    cap = render_cap(90, needle=(16.0, -20.0, 0.0))
    profile = measure_stage(cap.image)
    assert profile.apex_h == pytest.approx(cap.height_px, abs=1.0)


@pytest.mark.parametrize("blur", [0.0, 1.5])
@pytest.mark.parametrize("depth", [-25.0, 12.0])
@pytest.mark.parametrize("width", [20.7, 47.25, 90.5])
def test_needle_width_is_subpixel(width, depth, blur):
    image = render_cap(90, needle=(width, depth, 0.0), supersample=8).image
    if blur:
        image = ndi.gaussian_filter(image, blur)
    assert find_silhouette(View(image)).needle_width_px == pytest.approx(width, abs=0.3)


@pytest.mark.parametrize("tilt", [-8.0, 5.0])
def test_tilted_needle_width_is_measured_across_it(tilt):
    image = render_cap(90, needle=(30.0, 10.0, tilt), supersample=8).image
    assert find_silhouette(View(image)).needle_width_px == pytest.approx(30.0, abs=0.3)


def test_no_needle_width_without_a_needle():
    assert find_silhouette(View(render_cap(60).image)).needle_width_px is None


def test_light_drop_on_dark_background_is_refused():
    with pytest.raises(MeasurementError, match="light on a dark background"):
        find_silhouette(View(1.0 - render_cap(60).image))


@pytest.mark.parametrize("edit, message", [
    ("no drop", "no drop found"),
    ("left", "touches the left"),
    ("right", "touches the right"),
    ("top", "touches the top"),
    ("two drops", "found 2 drops"),
    ("blank", "too little contrast"),
])
def test_clear_errors(edit, message):
    image = render_cap(60).image
    if edit == "no drop":
        image = render_cap(60, half_base=0.5).image
    elif edit == "left":
        image = render_cap(60, contact=(60.0, 330.0)).image
    elif edit == "right":
        image = render_cap(60, contact=(580.0, 330.0)).image
    elif edit == "top":
        image = render_cap(150, half_base=200.0, shape=(480, 900), contact=(450.0, 400.0)).image
    elif edit == "two drops":
        image = np.minimum(render_cap(60, half_base=80.0, contact=(160.0, 330.0)).image,
                           render_cap(60, half_base=80.0, contact=(480.0, 330.0)).image)
    elif edit == "blank":
        image = np.full((200, 300), 0.5)
    with pytest.raises(MeasurementError, match=message):
        find_silhouette(View(image))


def beside_a_cut_drop(cut: float, whole: float) -> np.ndarray:
    """A 70 degree cap with half base `cut` that the left border cuts in the middle, and a whole one with
    half base `whole`, on one substrate."""
    return np.minimum(render_cap(70, half_base=cut, contact=(0.0, 330.0)).image,
                      render_cap(70, half_base=whole, contact=(450.0, 330.0)).image)


def test_a_small_object_beside_a_cut_drop_is_not_taken_for_the_drop():
    with pytest.raises(MeasurementError, match="no complete drop found: .* touches the left image border"):
        find_silhouette(View(beside_a_cut_drop(200.0, 40.0)))


def test_a_whole_drop_beside_a_larger_cut_one_says_so():
    assert "larger_drop_cut" in find_silhouette(View(beside_a_cut_drop(200.0, 90.0))).flags
    assert find_silhouette(View(beside_a_cut_drop(100.0, 90.0))).flags == ()


def test_the_dark_frame_beside_a_drop_is_no_cut_drop():
    image = render_cap(70, half_base=40.0, contact=(250.0, 330.0)).image.copy()
    image[:, 560:] = 0.08
    assert find_silhouette(View(image)).flags == ()


BENCHMARK = sorted(IMAGES.glob("*.png"))


@pytest.fixture(scope="module")
def benchmark_profiles() -> dict[str, tuple[Silhouette, Profile]]:
    measured = {}
    for path in BENCHMARK:
        image = read_gray(path)
        silhouette = find_silhouette(View(image))
        measured[path.name] = silhouette, make_profile(silhouette, fit_baseline(View(image), silhouette))
    return measured


def test_benchmark_has_48_images():
    assert len(BENCHMARK) == 48


@pytest.mark.parametrize("name", [path.name for path in BENCHMARK])
def test_benchmark_image(benchmark_profiles, name):
    silhouette, profile = benchmark_profiles[name]
    assert silhouette.needle_width_px is None
    assert silhouette.flags == ()
    baseline = profile.baseline
    assert baseline.height_sd_px == 1.0
    assert abs(baseline.tilt_deg) < 1.5
    assert baseline.residual_px < 2.0
    assert baseline.side_gap_px < 20.0
    assert 100.0 < profile.apex_h < 260.0
    for side in ("left", "right"):
        flank = profile.flank(side)
        assert len(flank) > 300 and flank[0, 1] > 0 and np.all(np.diff(flank[:, 1]) >= 0)
        assert profile.foot_h[side] is not None and 8.0 <= profile.foot_h[side] <= 35.0


@pytest.mark.parametrize("foot, flagged", [(None, False), (20.0, False), (30.0, True)])
def test_large_foot_rule(foot, flagged):
    from dropangle.api import _large_foot
    baseline = Baseline(origin=np.zeros(2), direction=np.array([1.0, 0.0]), residual_px=0.0, side_gap_px=0.0)
    profile = Profile(baseline=baseline, left=np.zeros((2, 2)), right=np.zeros((2, 2)), apex_h=100.0,
                      foot_h={"left": foot, "right": None})
    assert _large_foot(profile) is flagged


def test_given_levels_place_the_outline():
    cap = render_cap(60)
    own = find_silhouette(View(cap.image))
    whole = View(cap.image).surroundings()
    assert own.level == whole.level
    assert find_silhouette(View(cap.image, whole)).outline.tolist() == own.outline.tolist()
    lower = find_silhouette(View(cap.image, replace(whole, level=whole.level - 0.2)))
    assert lower.level == whole.level - 0.2
    inward = lower.outline[:, 1].min() - own.outline[:, 1].min()
    assert 0.1 < inward < 2.0, "a darker level puts the apex lower, inside the drop"


def test_a_given_substrate_line_replaces_the_rough_one():
    cap = render_cap(20, half_base=300.0)
    with pytest.raises(MeasurementError, match="no substrate edge found"):
        find_silhouette(View(cap.image))
    silhouette = find_silhouette(View(cap.image), substrate_line=cap.line)
    assert silhouette.flags == ()
    sh = cap.line.to_local(silhouette.outline)
    assert sh[:, 1].max() == pytest.approx(cap.height_px, abs=1.0)
    assert sh[:, 0].min() < -295.0 and sh[:, 0].max() > 295.0


def test_under_a_dark_band_the_outline_ends_at_its_top():
    cap = render_cap(120, glow=(30.0, 0.25))
    silhouette = find_silhouette(View(cap.image), substrate_line=cap.line)
    assert silhouette.flags == ()
    profile = make_profile(silhouette, cap.line)
    for side in ("left", "right"):
        assert 5.0 < profile.flank(side)[:, 1].min() < 20.0


def on_a_satin_substrate(angle: float, half_base: float) -> np.ndarray:
    """A level camera, and a substrate that reflects 40 % of the light, blurred by its surface."""
    image = render_cap(angle, half_base=half_base, contact=(320.0, 299.5)).image.copy()
    reflection = ndi.gaussian_filter(image[:300][::-1][:180], 5.0, mode="nearest")
    image[300:] = 0.12 + 0.4 * (reflection - 0.12)
    return ndi.gaussian_filter(image, 1.2)


@pytest.mark.parametrize("angle, half_base", [(40, 140.0), (60, 130.0), (80, 110.0)])
def test_a_blurred_reflection_below_a_right_line_is_no_reason_to_doubt_it(angle, half_base):
    m = measure(on_a_satin_substrate(angle, half_base))
    assert m.mean_deg == pytest.approx(angle, abs=1.0) and "edge_below_baseline" not in m.flags


def test_an_edge_at_the_line_or_on_one_side_only_is_not_the_front_of_the_drop():
    """A step under the drop counts only when the gray does not change at the line, and when both halves show it."""
    cap = seen_from_above(90, 0.0)
    x, y = np.meshgrid(np.arange(cap.image.shape[1]), np.arange(cap.image.shape[0]))
    under, left = (x > 200) & (x < 440) & (y > 301), x < 320
    for patch, gray in ((under & (y < 330), 0.04),  # another gray from the line down
                        (under & left & (y < 330), DROP),  # the gray of the drop, under one half
                        (under & (y < np.where(left, 330, 350)), DROP)):  # and to two depths
        image = np.where(patch, gray, cap.image)
        assert "edge_below_baseline" not in measure(ndi.gaussian_filter(image, 1.0)).flags


def test_a_line_through_the_widest_part_of_a_drop_is_no_mirror_line():
    """The far edge of the substrate shows there. The outline is mirror-symmetric about it, but nothing is reflected."""
    m = measure(seen_from_above(120, 57.0).image)
    assert m.mean_deg < 100 and "edge_below_baseline" in m.warnings


def test_a_tight_region_sees_the_front_of_the_drop_too():
    """The edge lies 70 px below the line, outside the region."""
    image = seen_from_above(90, 70.0).image
    whole, part = measure(image), measure(image, roi=(100, 10, 540, 250))
    assert "edge_below_baseline" in whole.flags and "edge_below_baseline" in part.flags
    assert part.mean_deg == pytest.approx(whole.mean_deg, abs=0.1)


def test_a_line_drawn_by_the_user_is_not_doubted_for_an_edge_below_it():
    """From above, the front of the base lies below the contact points as well."""
    cap = seen_from_above(90, 25.0)
    assert "edge_below_baseline" in measure(cap.image).flags
    assert "edge_below_baseline" not in measure(cap.image, baseline=((20.0, 275.5), (620.0, 275.5))).flags
