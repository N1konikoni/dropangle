"""Drop size from a profile, against spherical caps and the Young-Laplace force balance."""

from __future__ import annotations

import math

import numpy as np
import pytest
from scipy.integrate import trapezoid

from dropangle.geometry import drop_size, scale_from_volume, volume_px3
from dropangle.types import Baseline, Profile
from dropangle.younglaplace import profile as yl_profile

SCALE = 50.0


def from_right_flank(right: np.ndarray, apex_h: float, apex_s: float = 0.0) -> Profile:
    left = right * [-1.0, 1.0]
    baseline = Baseline(np.array([400.0, 600.0]), np.array([1.0, 0.0]), 0.0, 0.0)
    return Profile(baseline, left + [apex_s, 0.0], right + [apex_s, 0.0], apex_h)


def cap_flank(theta_deg: float, base_radius: float, spacing: float = 0.5) -> tuple[np.ndarray, float, float]:
    """Right flank of a spherical cap, sorted by h, with its radius and height."""
    theta = math.radians(theta_deg)
    radius = base_radius / math.sin(theta)
    height = radius * (1 - math.cos(theta))
    phi = np.linspace(theta, 0.0, int(radius * theta / spacing) + 2)
    return np.column_stack([radius * np.sin(phi), height - radius * (1 - np.cos(phi))]), radius, height


@pytest.mark.parametrize("theta_deg", range(15, 166, 15))
def test_spherical_caps_match_exact_formulas(theta_deg):
    flank, radius, height = cap_flank(theta_deg, 150.0)
    base, apex, volume = drop_size(from_right_flank(flank, height, apex_s=37.0), SCALE)
    assert base == pytest.approx(300.0 / SCALE, rel=1e-9)
    assert apex == pytest.approx(height / SCALE, rel=1e-12)
    exact = math.pi * height**2 * (3 * radius - height) / 3 / SCALE**3
    assert volume == pytest.approx(exact, rel=1e-5)


def test_flank_ending_above_the_baseline_is_closed_by_a_cylinder():
    flank, radius, height = cap_flank(90, 150.0)
    clipped = flank[flank[:, 1] >= 1.0]
    _, _, volume = drop_size(from_right_flank(clipped, height), SCALE)
    exact = math.pi * height**2 * (3 * radius - height) / 3 / SCALE**3
    assert volume == pytest.approx(exact, rel=1e-4)


@pytest.mark.parametrize("beta, theta_deg", [(0.3, 60), (1.0, 90), (3.0, 140)])
def test_young_laplace_volume_matches_force_balance(beta, theta_deg):
    theta = math.radians(theta_deg)
    b = 120.0
    xz = yl_profile(beta, theta, 6000)
    x_c, z_c = xz[-1]
    flank = np.column_stack([b * xz[::-1, 0], b * (z_c - xz[::-1, 1])])
    _, _, volume = drop_size(from_right_flank(flank, b * z_c), 1.0)
    exact = 2 * math.pi / beta * (x_c**2 * (1 + beta * z_c / 2) - x_c * math.sin(theta)) * b**3
    assert volume == pytest.approx(exact, rel=1e-5)


def test_misplaced_apex_cancels_between_the_halves():
    flank, radius, height = cap_flank(70, 150.0)
    p = from_right_flank(flank, height)
    left = p.left.copy()
    left[-1, 0] -= 6.0
    exact = math.pi * height**2 * (3 * radius - height) / 3 / SCALE**3
    one_half = math.pi * trapezoid((p.right[:, 0] + 3.0) ** 2, p.right[:, 1]) / SCALE**3
    _, _, volume = drop_size(Profile(p.baseline, left, p.right, p.apex_h), SCALE)
    assert abs(one_half / exact - 1) > 0.05
    assert volume == pytest.approx(exact, rel=2e-3)


@pytest.mark.parametrize("theta_deg", [30, 90, 150])
@pytest.mark.parametrize("scale", [40.0, 250.0])
def test_scale_from_volume_inverts_the_volume(theta_deg, scale):
    flank, radius, height = cap_flank(theta_deg, 150.0)
    p = from_right_flank(flank, height, apex_s=-12.0)
    exact_px3 = math.pi * height**2 * (3 * radius - height) / 3
    assert volume_px3(p) == pytest.approx(exact_px3, rel=1e-5)
    assert scale_from_volume(p, exact_px3 / scale**3) == pytest.approx(scale, rel=1e-5)
    assert drop_size(p, scale)[2] == pytest.approx(exact_px3 / scale**3, rel=1e-5)


def test_scale_and_volume_must_be_positive():
    flank, _, height = cap_flank(60, 100.0)
    with pytest.raises(ValueError):
        drop_size(from_right_flank(flank, height), 0.0)
    with pytest.raises(ValueError):
        scale_from_volume(from_right_flank(flank, height), 0.0)
