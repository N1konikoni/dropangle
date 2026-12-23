"""The Young-Laplace integrator against analytic limits and exact identities."""

from __future__ import annotations

import math

import numpy as np
import pytest
from scipy.integrate import simpson

from dropangle.younglaplace import profile


def first_order(phi: float) -> tuple[float, float]:
    """d(x, z)/d(beta) at beta = 0 for a fixed tangent angle phi, from linearising the
    Bashforth-Adams equations about the unit circle."""
    c = math.cos(phi)
    dx = -(1 - c) ** 2 * (1 + 2 * c) / (6 * math.sin(phi))
    dz = -(1 - c) ** 2 / 2 + (1 - c) * (2 - c) / 6 + math.log((1 + c) / 2) / 3
    return dx, dz


def end_volume(beta: float, phi: float) -> tuple[float, float, float]:
    """(x, z, volume) at the end of a dense profile, volume of revolution in units of b^3."""
    x, z = profile(beta, phi, 20001).T
    return x[-1], z[-1], math.pi * simpson(x**2, x=z)


@pytest.mark.parametrize("phi_deg", [10, 60, 90, 120, 175])
def test_beta_zero_is_the_unit_circle(phi_deg):
    phi = math.radians(phi_deg)
    xz = profile(0.0, phi, 500)
    assert xz.shape == (500, 2)
    np.testing.assert_allclose(xz[0], [0.0, 0.0], atol=1e-15)
    np.testing.assert_allclose(np.hypot(xz[:, 0], 1 - xz[:, 1]), 1.0, atol=1e-8)
    np.testing.assert_allclose(xz[-1], [math.sin(phi), 1 - math.cos(phi)], atol=1e-8)
    steps = np.hypot(*np.diff(xz, axis=0).T)
    np.testing.assert_allclose(steps, steps.mean(), rtol=1e-4)


@pytest.mark.parametrize("phi_deg", [30, 90, 150])
def test_small_beta_matches_first_order_perturbation(phi_deg):
    phi = math.radians(phi_deg)
    dx, dz = first_order(phi)
    remainders = []
    for beta in (1e-3, 5e-4):
        x, z = profile(beta, phi, 50)[-1]
        rx = x - math.sin(phi) - beta * dx
        rz = z - (1 - math.cos(phi)) - beta * dz
        assert abs(rx) < 0.01 * beta * abs(dx) + 1e-9
        assert abs(rz) < 0.01 * beta * abs(dz) + 1e-9
        remainders.append(math.hypot(rx, rz))
    if remainders[1] > 1e-9:
        assert 3.5 < remainders[0] / remainders[1] < 4.5


@pytest.mark.parametrize("beta", [0.1, 1.0, 10.0, 100.0])
@pytest.mark.parametrize("phi_deg", [60, 120])
def test_vertical_force_balance_holds(beta, phi_deg):
    phi = math.radians(phi_deg)
    x, z, volume = end_volume(beta, phi)
    tension = x * math.sin(phi)
    pressure_minus_weight = x**2 * (1 + beta * z / 2) - beta * volume / (2 * math.pi)
    assert tension == pytest.approx(pressure_minus_weight, abs=1e-7)


@pytest.mark.parametrize("phi_deg", [45, 90, 150])
def test_height_and_volume_are_monotonic_in_beta(phi_deg):
    phi = math.radians(phi_deg)
    betas = [0.01, 0.1, 0.3, 1.0, 3.0, 10.0, 30.0, 100.0]
    ends = np.array([end_volume(beta, phi) for beta in betas])
    height_b, volume_b = ends[:, 1], ends[:, 2]
    assert np.all(np.diff(height_b) < 0)
    assert np.all(np.diff(volume_b) < 0)
    root = np.sqrt(betas)
    assert np.all(np.diff(height_b * root) > 0)
    assert np.all(np.diff(volume_b * root**3) > 0)


def test_rejects_arguments_outside_the_sessile_range():
    with pytest.raises(ValueError):
        profile(-0.1, 1.0)
    with pytest.raises(ValueError):
        profile(0.5, math.pi)
    with pytest.raises(ValueError):
        profile(0.5, 1.0, n=1)
