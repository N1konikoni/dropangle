"""Contact angle fits on synthetic profiles with known angles."""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pytest

from dropangle.fitting import CIRCLE_WINDOW, fit_side, shape_gravity
from dropangle.types import WATER, Baseline, MeasurementError, Profile
from dropangle.younglaplace import profile as yl_profile

SIDES = ("left", "right")
CAPILLARY_PX = 272.65
"""Water at 100 px/mm."""


def baseline(tilt_deg: float) -> Baseline:
    t = math.radians(tilt_deg)
    return Baseline(np.array([640.0, 700.0]), np.array([math.cos(t), -math.sin(t)]), 0.0, 0.0)


def cap(theta_deg: float, base_radius: float = 200.0, spacing: float = 0.5) -> tuple[np.ndarray, float]:
    """Right flank (s, h) of a spherical cap with its apex over s = 0, and the cap height."""
    theta = math.radians(theta_deg)
    radius = base_radius / math.sin(theta)
    height = radius * (1 - math.cos(theta))
    phi = np.linspace(theta, 0.0, int(radius * theta / spacing) + 2)
    return np.column_stack([radius * np.sin(phi), height - radius * (1 - np.cos(phi))]), height


def young_laplace(beta: float, theta_deg: float, capillary_px: float = CAPILLARY_PX,
                  spacing: float = 0.5) -> tuple[np.ndarray, float]:
    """Right flank of a drop with shape parameter beta and the given capillary length in pixels."""
    b = capillary_px * math.sqrt(beta)
    xz = yl_profile(beta, math.radians(theta_deg), 20000) * b
    arc = np.r_[0.0, np.cumsum(np.hypot(*np.diff(xz, axis=0).T))]
    t = np.r_[np.arange(0.0, arc[-1], spacing), arc[-1]]
    x, z = np.interp(t, arc, xz[:, 0]), np.interp(t, arc, xz[:, 1])
    height = xz[-1, 1]
    return np.column_stack([x, height - z])[::-1], height


def drop(right: np.ndarray, height: float, *, tilt_deg: float = 3.0, noise_px: float = 0.0, seed: int = 0,
         foot: float | None = None) -> Profile:
    rng = np.random.default_rng(seed)
    flanks = []
    for sign in (-1.0, 1.0):
        f = right * [sign, 1.0]
        if noise_px:
            f = f + rng.normal(0.0, noise_px, f.shape)
            f = f[f[:, 1] >= 0]
        flanks.append(f[np.argsort(f[:, 1], kind="stable")])
    return Profile(baseline(tilt_deg), flanks[0], flanks[1], height, {"left": foot, "right": foot})


def inward(side: str) -> float:
    return 1.0 if side == "left" else -1.0


@pytest.mark.parametrize("theta_deg", range(15, 166, 10))
def test_circle_is_exact_on_spherical_caps(theta_deg):
    right, height = cap(theta_deg)
    p = drop(right, height)
    for side in SIDES:
        r = fit_side(p, side)
        assert r.angle_deg == pytest.approx(theta_deg, abs=0.2)
        expected = p.baseline.to_image(np.array([[-inward(side) * 200.0, 0.0]]))[0]
        np.testing.assert_allclose(r.contact_xy, expected, atol=1e-3)
        t = np.array(r.tangent_xy)
        assert np.linalg.norm(t) == pytest.approx(1.0)
        along = inward(side) * p.baseline.direction
        assert math.degrees(math.atan2(t @ p.baseline.normal, t @ along)) == pytest.approx(theta_deg, abs=0.2)


@pytest.mark.parametrize("theta_deg", range(15, 166, 10))
def test_circle_within_one_degree_with_half_pixel_noise(theta_deg):
    right, height = cap(theta_deg)
    for seed in range(3):
        p = drop(right, height, noise_px=0.5, seed=seed)
        for side in SIDES:
            assert fit_side(p, side).angle_deg == pytest.approx(theta_deg, abs=1.0)


@pytest.mark.parametrize("theta_deg", [100, 130, 150, 165])
def test_circle_above_ninety_degrees_meets_the_baseline_under_the_bulge(theta_deg):
    right, height = cap(theta_deg)
    p = drop(right, height)
    r = fit_side(p, "left")
    s_contact = p.baseline.to_local(np.array([r.contact_xy]))[0, 0]
    assert r.fit["centre_h"] > 0
    assert p.left[:, 0].min() < s_contact < p.left[:, 0].max()
    assert r.angle_deg == pytest.approx(theta_deg, abs=0.2)


@pytest.mark.parametrize("theta_deg", [30, 90, 150])
def test_uncertainty_on_an_exact_cap_is_the_baseline_sensitivity(theta_deg):
    right, height = cap(theta_deg, base_radius=200.0)
    r = fit_side(drop(right, height), "right")
    assert r.uncertainty_deg == pytest.approx(math.degrees(1 / 200.0), rel=0.02)


@pytest.mark.parametrize("method", ["circle", "young-laplace"])
@pytest.mark.parametrize("height_sd_px, step_px", [(0.4, 1.0), (1.0, 1.0), (3.0, 3.0)])
def test_uncertainty_moves_the_baseline_by_its_height_sd(method, height_sd_px, step_px):
    right, height = cap(90, base_radius=200.0)
    p = drop(right, height)
    p = replace(p, baseline=replace(p.baseline, height_sd_px=height_sd_px))
    r = fit_side(p, "right", method, capillary_px=math.inf if method == "young-laplace" else None)
    assert r.uncertainty_deg == pytest.approx(math.degrees(step_px / 200.0), rel=0.02)
    assert r.angle_deg == pytest.approx(90.0, abs=0.05)


def test_window_starts_at_the_foot_top_when_it_reaches_higher():
    right, height = cap(60, base_radius=60.0)
    foot_top = 0.4 * height
    below = right[:, 1] < foot_top
    s_top = np.interp(foot_top, right[::-1, 1], right[::-1, 0])
    footed = right.copy()
    footed[below, 0] = s_top + 2.5 * (foot_top - right[below, 1])

    r = fit_side(drop(footed, height, foot=foot_top), "right")
    assert r.fit["h_lo"] == pytest.approx(foot_top)
    assert r.angle_deg == pytest.approx(60.0, abs=0.2)
    assert r.flags == ()

    blind = fit_side(drop(footed, height), "right")
    assert blind.fit["h_lo"] == pytest.approx(CIRCLE_WINDOW[0] * height)
    assert abs(blind.angle_deg - 60.0) > 5.0
    assert "foot_not_found" in blind.flags


def test_window_follows_the_fractions_of_the_drop_height():
    right, height = cap(80)
    r = fit_side(drop(right, height, foot=3.0), "left", window=(0.3, 0.8))
    assert (r.fit["h_lo"], r.fit["h_hi"]) == pytest.approx((0.3 * height, 0.8 * height))
    assert r.n_points == np.count_nonzero((right[:, 1] >= 0.3 * height) & (right[:, 1] <= 0.8 * height))


def test_flags_few_points_poor_fit_and_out_of_range():
    right, height = cap(60, spacing=15.0)
    r = fit_side(drop(right, height, foot=1.0), "left")
    assert 5 <= r.n_points < 15
    assert "few_points" in r.flags

    right, height = cap(90)
    r = fit_side(drop(right, height, noise_px=3.0, foot=1.0), "left")
    assert r.fit["rms_px"] > 1.5
    assert "poor_fit" in r.flags

    for theta_deg, base_radius in ((3, 200.0), (177, 30.0)):
        right, height = cap(theta_deg, base_radius=base_radius)
        r = fit_side(drop(right, height, foot=1.0), "right")
        assert r.angle_deg == pytest.approx(theta_deg, abs=0.2)
        assert r.flags == ("angle_out_of_range",)


@pytest.mark.parametrize("theta_deg", range(15, 106, 15))
def test_polynomial_is_close_on_spherical_caps(theta_deg):
    right, height = cap(theta_deg)
    p = drop(right, height)
    for side in SIDES:
        r = fit_side(p, side, "polynomial")
        assert r.angle_deg == pytest.approx(theta_deg, abs=0.5)
        assert set(r.fit) == {"c0", "c1", "c2", "rms_px", "h_lo", "h_hi"}


@pytest.mark.parametrize("beta", [0.3, 1.0, 2.0])
@pytest.mark.parametrize("theta_deg", [*range(20, 171, 10), 175])
def test_young_laplace_is_exact_on_young_laplace_drops(beta, theta_deg):
    right, height = young_laplace(beta, theta_deg)
    p = drop(right, height)
    for side in SIDES:
        r = fit_side(p, side, "young-laplace", capillary_px=CAPILLARY_PX)
        assert r.angle_deg == pytest.approx(theta_deg, abs=0.5)
        assert r.fit["beta"] == pytest.approx(beta, rel=1e-3)
        assert r.fit["rms_px"] < 0.05
        expected = p.baseline.to_image(np.array([[-inward(side) * right[0, 0], 0.0]]))[0]
        np.testing.assert_allclose(r.contact_xy, expected, atol=0.05)


@pytest.mark.parametrize("beta", [0.3, 1.0])
@pytest.mark.parametrize("theta_deg", [30, 60, 90, 120, 150])
def test_young_laplace_within_half_a_degree_with_half_pixel_noise(beta, theta_deg):
    right, height = young_laplace(beta, theta_deg, 1.5 * CAPILLARY_PX)
    p = drop(right, height, noise_px=0.5, seed=1)
    for side in SIDES:
        r = fit_side(p, side, "young-laplace", capillary_px=1.5 * CAPILLARY_PX)
        assert r.angle_deg == pytest.approx(theta_deg, abs=0.5)


@pytest.mark.parametrize("theta_deg", [30, 90, 150])
def test_young_laplace_without_gravity_is_the_spherical_cap(theta_deg):
    right, height = cap(theta_deg)
    r = fit_side(drop(right, height), "right", "young-laplace", capillary_px=math.inf)
    assert r.fit["beta"] == 0.0
    assert r.angle_deg == pytest.approx(theta_deg, abs=0.05)


def test_young_laplace_on_a_poor_fit_varies_smoothly_with_the_capillary_length():
    """A baseline 10 px too low leaves 40 px of the substrate edge in the outline, which no drop
    shape follows (rms 5 px). Such a fit fixes the apex radius only to a fraction of a pixel, so
    the gap between beta and (b / capillary length)^2 rarely falls below the iteration's
    tolerance: capillary lengths 0.1 % apart used to switch the side between measured and failed."""
    right, height = young_laplace(1.0, 60)
    edge = np.column_stack([right[0, 0] + np.arange(0.5, 40.0, 0.5), np.zeros(79)])
    p = drop(np.vstack([edge, right]) + [0.0, 10.0], height + 10.0)
    angles = [fit_side(p, "right", "young-laplace", capillary_px=CAPILLARY_PX * f).angle_deg
              for f in np.linspace(0.99, 1.01, 21)]
    assert np.all(np.abs(np.diff(angles)) < 0.02)


@pytest.mark.parametrize("beta, theta_deg", [(0.3, 40), (1.0, 90), (1.0, 150), (2.0, 60)])
def test_shape_gravity_finds_the_capillary_length(beta, theta_deg):
    right, height = young_laplace(beta, theta_deg)
    p = drop(right, height)
    gravity = shape_gravity(p, WATER.capillary_length_m * 1e3)
    assert gravity.capillary_px == pytest.approx(CAPILLARY_PX, rel=0.01)
    assert max(gravity.angle_sd_deg.values()) < 0.1
    for side in SIDES:
        r = fit_side(p, side, "young-laplace", capillary_px=gravity.capillary_px)
        assert r.angle_deg == pytest.approx(theta_deg, abs=0.1)


@pytest.mark.parametrize("theta_deg", [30, 90, 150])
def test_shape_gravity_of_a_spherical_cap_is_next_to_none(theta_deg):
    right, height = cap(theta_deg)
    p = drop(right, height)
    gravity = shape_gravity(p, WATER.capillary_length_m * 1e3)
    assert gravity.capillary_px > 50 * height
    assert max(gravity.angle_sd_deg.values()) < 0.1
    assert fit_side(p, "left", "young-laplace", capillary_px=gravity.capillary_px).angle_deg == pytest.approx(
        theta_deg, abs=0.1)


def test_shape_gravity_keeps_the_sides_of_an_asymmetric_drop_apart():
    left, height = cap(70)
    right, _ = cap(110, base_radius=height * math.sin(math.radians(110)) / (1 - math.cos(math.radians(110))))
    p = Profile(baseline(0.0), (left * [-1.0, 1.0])[np.argsort(left[:, 1])], right[np.argsort(right[:, 1])],
                height, {"left": None, "right": None})
    gravity = shape_gravity(p, WATER.capillary_length_m * 1e3)
    angles = [fit_side(p, side, "young-laplace", capillary_px=gravity.capillary_px).angle_deg for side in SIDES]
    assert angles == pytest.approx([70.0, 110.0], abs=0.1)


def test_shape_gravity_without_enough_points_is_undecided():
    right, height = cap(60, spacing=60.0)
    assert len(right) < 8
    gravity = shape_gravity(drop(right, height), WATER.capillary_length_m * 1e3)
    assert gravity.capillary_px == math.inf and gravity.angle_sd_deg == {"left": math.inf, "right": math.inf}


@pytest.mark.parametrize("beta, theta_deg, flagged", [(2.0, 120, True), (1.0, 150, True), (0.5, 90, False),
                                                       (0.01, 120, False), (0.3, 30, False)])
def test_circle_on_a_gravity_flattened_drop_is_flagged(beta, theta_deg, flagged):
    right, height = young_laplace(beta, theta_deg)
    r = fit_side(drop(right, height, foot=1.0), "right")
    assert ("gravity_bias" in r.flags) == flagged
    assert (theta_deg - r.angle_deg > 4.0) == flagged


@pytest.mark.parametrize("theta_deg", [20, 90, 165])
def test_circle_on_a_spherical_cap_is_not_flagged_for_gravity(theta_deg):
    right, height = cap(theta_deg, base_radius=200.0 if theta_deg < 150 else 40.0)
    for noise_px in (0.0, 0.5):
        r = fit_side(drop(right, height, noise_px=noise_px, foot=1.0), "left")
        assert "gravity_bias" not in r.flags


@pytest.mark.parametrize("theta_deg", [20, 45, 70, 90])
def test_circle_is_close_on_nearly_spherical_young_laplace_drops(theta_deg):
    right, height = young_laplace(0.01, theta_deg, 10 * CAPILLARY_PX)
    assert fit_side(drop(right, height), "left").angle_deg == pytest.approx(theta_deg, abs=0.2)


@pytest.mark.parametrize("capillary_px", [None, 0.0, -5.0])
def test_young_laplace_needs_a_capillary_length(capillary_px):
    right, height = young_laplace(0.5, 70)
    with pytest.raises(ValueError, match="capillary_px"):
        fit_side(drop(right, height), "left", "young-laplace", capillary_px=capillary_px)


def test_too_few_points_and_unknown_method_are_errors():
    right, height = cap(60, spacing=60.0)
    with pytest.raises(MeasurementError, match="outline points"):
        fit_side(drop(right, height), "left")
    right, height = cap(60)
    with pytest.raises(ValueError, match="unknown method"):
        fit_side(drop(right, height), "left", "ellipse")


@pytest.mark.parametrize("beta, theta", [(44.0, 15.0), (66.0, 20.0), (150.0, 10.0), (133.0, 20.0)])
def test_gravity_of_very_flat_drops_without_a_scale(beta, theta):
    """10 uL of water at 15 and 10 degrees, 3 and 5 uL of diiodomethane at 20: flatter than the short grid of shapes."""
    right, height = young_laplace(beta, theta, capillary_px=300.0)
    p = drop(right, height)
    gravity = shape_gravity(p, WATER.capillary_length_m * 1e3)
    for side in SIDES:
        r = fit_side(p, side, "young-laplace", capillary_px=gravity.capillary_px)
        assert r.angle_deg == pytest.approx(theta, abs=0.1)


def test_flanks_that_disagree_about_gravity_widen_its_uncertainty():
    """The flanks of a drop measure one gravity. These come from drops of different size at one angle and height."""
    small, height = young_laplace(0.4, 80.0)
    large, other = young_laplace(1.2, 80.0)
    alike = shape_gravity(drop(small, height, noise_px=0.1), WATER.capillary_length_m * 1e3)
    mixed = drop(small, height, noise_px=0.1)
    mixed = replace(mixed, left=drop(large * height / other, height, noise_px=0.1).left)
    apart = shape_gravity(mixed, WATER.capillary_length_m * 1e3)
    for side in SIDES:
        assert alike.angle_sd_deg[side] < 1.0
        assert apart.angle_sd_deg[side] > 2 * alike.angle_sd_deg[side]


@pytest.mark.parametrize("method", ["young-laplace", "circle"])
def test_uncertainty_does_not_shrink_towards_180_degrees(method):
    """A baseline 1 px lower misses a drop near 180 degrees altogether. That belongs to the doubt."""
    stated = []
    for theta in (168.0, 172.0, 175.0):
        right, height = (young_laplace(0.4, theta) if method == "young-laplace"
                         else cap(theta, 150.0 * math.sin(math.radians(theta))))
        stated.append(fit_side(drop(right, height), "left", method, capillary_px=CAPILLARY_PX).uncertainty_deg)
    assert min(stated[1:]) >= stated[0]


@pytest.mark.parametrize("stretch, bends", [(1.0, False), (1.15, True), (0.87, True)])
def test_a_drop_that_is_not_round_seen_from_above_is_a_poor_fit(stretch, bends):
    """Its outline is a round drop's drawn out sideways. The fit misses it by less than 1 px and is 10 to 17 degrees
    off."""
    right, height = young_laplace(0.8, 140.0)
    p = drop(right * [stretch, 1.0], height, noise_px=0.05)
    capillary_px = shape_gravity(p, WATER.capillary_length_m * 1e3).capillary_px
    for side in SIDES:
        r = fit_side(p, side, "young-laplace", capillary_px=capillary_px)
        assert r.fit["rms_px"] < 1.0 and ("poor_fit" in r.flags) == bends


def test_noise_alone_is_no_poor_fit():
    right, height = young_laplace(0.8, 80.0)
    p = drop(right, height, noise_px=0.6)
    for side in SIDES:
        assert "poor_fit" not in fit_side(p, side, "young-laplace", capillary_px=CAPILLARY_PX).flags


def test_a_straight_flank_is_refused():
    """As where a bright patch hides the foot of the drop. The circle through a line has any radius, set by rounding,
    and the same image then gave another angle at every measurement."""
    right, height = cap(60)
    line = np.column_stack([np.full(400, 150.0), np.linspace(0.0, height, 400)])
    line[:, 0] += 1e-6 * np.sin(np.arange(400))
    p = replace(drop(right, height), right=line)
    for method in ("circle", "young-laplace"):
        with pytest.raises(MeasurementError, match="right side finds no drop shape"):
            fit_side(p, "right", method, capillary_px=CAPILLARY_PX)
        assert fit_side(p, "left", method, capillary_px=CAPILLARY_PX).angle_deg == pytest.approx(60, abs=3)


@pytest.mark.parametrize("beta, theta", [(1.0, 20.0), (2.0, 50.0)])
def test_noise_leaves_the_gravity_of_a_flat_drop_finite(beta, theta):
    """The outline of a flat drop fits every flatter shape too. What it leaves open is a range, not everything."""
    right, height = young_laplace(beta, theta, capillary_px=150.0)
    for seed in range(4):
        gravity = shape_gravity(drop(right, height, noise_px=0.4, seed=seed), WATER.capillary_length_m * 1e3)
        assert all(0.05 < gravity.angle_sd_deg[side] < 5.0 for side in SIDES)


@pytest.mark.parametrize("bend_px, noise_px, departs", [(0.1, 0.0, False), (0.8, 0.05, False), (2.0, 0.05, True),
                                                        (2.0, 0.3, False)])
def test_a_bend_counts_only_when_it_stands_out_from_the_noise(bend_px, noise_px, departs):
    """An outline that weaves by a tenth of a pixel is no reason for a warning, however little noise it has."""
    right, height = young_laplace(0.8, 80.0)
    weave = bend_px * np.sin(np.linspace(0.0, 4 * np.pi, len(right)))
    p = drop(right + np.column_stack([weave, np.zeros_like(weave)]), height, noise_px=noise_px)
    assert ("poor_fit" in fit_side(p, "right", "young-laplace", capillary_px=CAPILLARY_PX).flags) == departs


@pytest.mark.parametrize("method", ["young-laplace", "circle"])
def test_only_a_line_below_the_drop_means_180_degrees(method):
    """A line so doubtful that it may lie above the top of a flat drop says nothing about 180 degrees."""
    right, height = young_laplace(0.4, 12.0) if method == "young-laplace" else cap(12.0)
    p = drop(right, height)
    p = replace(p, baseline=replace(p.baseline, height_sd_px=height + 5.0))
    assert fit_side(p, "left", method, capillary_px=CAPILLARY_PX).uncertainty_deg < 30.0
