"""Axisymmetric Young-Laplace sessile-drop profiles."""

from __future__ import annotations

import math

import numpy as np
from numpy.typing import NDArray
from scipy.integrate import solve_ivp

_S_START = 1e-6
_S_MAX = 50.0
_RTOL = 1e-10
_ATOL = 1e-12


def profile(beta: float, phi_max: float, n: int = 400) -> NDArray[np.float64]:
    """Dimensionless sessile-drop profile (x, z) for shape parameter beta = rho g b^2 / gamma,
    integrated in the arc-length form from the apex (x = z = 0, curvature 2/b) until the tangent
    angle reaches phi_max (radians). Lengths are in units of the apex radius b; z grows downwards
    from the apex."""
    if beta < 0:
        raise ValueError(f"beta must be >= 0 for a sessile drop, got {beta}")
    if not 0 < phi_max < math.pi:
        raise ValueError(f"phi_max must lie between 0 and pi, got {phi_max}")
    if n < 2:
        raise ValueError(f"n must be at least 2, got {n}")

    def rhs(_s: float, y: NDArray[np.float64]) -> list[float]:
        x, z, phi = y
        return [math.cos(phi), math.sin(phi), 2.0 + beta * z - math.sin(phi) / x]

    def reached(_s: float, y: NDArray[np.float64]) -> float:
        return y[2] - phi_max

    reached.terminal = True
    reached.direction = 1.0

    s0 = min(_S_START, 0.01 * phi_max)
    start = [s0, 0.5 * s0**2, s0]
    sol = solve_ivp(rhs, (s0, _S_MAX), start, method="DOP853", rtol=_RTOL, atol=_ATOL,
                    dense_output=True, events=reached)
    if sol.status != 1:
        raise ValueError(f"the profile does not reach phi_max = {phi_max} within arc length {_S_MAX}")
    s = np.linspace(0.0, sol.t_events[0][0], n)
    out = np.zeros((n, 2))
    out[1:] = sol.sol(s[1:])[:2].T
    return out
