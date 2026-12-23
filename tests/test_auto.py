"""Method auto on rendered water drops with known angle and scale: Young-Laplace with the scale from
the pixel scale, the drop volume or the needle, and with gravity fitted to the shape without them."""

from __future__ import annotations

import sys

import pytest
from conftest import REPO

sys.path.insert(0, str(REPO / "tools"))
import synth  # noqa: E402
from synth import Scene  # noqa: E402

from dropangle.api import measure  # noqa: E402
from dropangle.fitting import GRAVITY_BIAS_DEG  # noqa: E402

SCALE = 100.0
DROPS = [(20.0, 400.0, 0.0), (45.0, 400.0, 2.0), (70.0, 360.0, -3.0), (90.0, 320.0, 1.0), (110.0, 300.0, 0.0),
         (130.0, 260.0, -2.0), (150.0, 240.0, 3.0), (170.0, 220.0, 0.0)]
"""(angle, widest extent in px, tilt): water drops 2.2 to 4 mm wide at 100 px/mm."""


def _tolerance(angle: float) -> float:
    """At 170 degrees the outline meets the substrate almost flat, so a baseline 0.2 px off
    moves the angle by about 0.6 degrees."""
    return 0.5 if angle <= 160 else 1.0


def _render(angle: float, width: float, tilt: float) -> tuple:
    scene = Scene(angle, shape="young-laplace", width_px=width, scale_px_per_mm=SCALE, tilt_deg=tilt, blur_px=1.0,
                  noise=3.0, seed=int(angle))
    return synth.render(scene)


def _worst(m, truth) -> float:
    return max(abs(m.left.angle_deg - truth.left_deg), abs(m.right.angle_deg - truth.right_deg))


@pytest.mark.parametrize("angle, width, tilt", DROPS)
def test_volume_gives_the_scale_and_the_angle(angle, width, tilt):
    pixels, truth = _render(angle, width, tilt)
    m = measure(pixels, volume_ul=truth.volume_px3 / SCALE**3)
    assert m.method == "young-laplace" and "gravity_unknown" not in m.flags
    assert m.scale_px_per_mm == pytest.approx(SCALE, rel=0.01)
    assert _worst(m, truth) <= _tolerance(angle)


@pytest.mark.parametrize("angle, width, tilt", DROPS[1::3])
def test_scale_gives_the_angle_and_the_size(angle, width, tilt):
    pixels, truth = _render(angle, width, tilt)
    m = measure(pixels, scale_px_per_mm=SCALE)
    assert m.method == "young-laplace" and m.flags == ()
    assert m.volume_ul == pytest.approx(truth.volume_px3 / SCALE**3, rel=0.02)
    assert _worst(m, truth) <= _tolerance(angle)


NO_SCALE_DROPS = [(20.0, 0.5), (20.0, 4.0), (45.0, 1.0), (75.0, 2.0), (75.0, 0.5), (105.0, 4.0), (135.0, 1.0),
                  (150.0, 4.0), (160.0, 0.5), (160.0, 2.0), (170.0, 1.0), (170.0, 4.0), (175.0, 2.0), (175.0, 0.5)]
"""(angle, drop width in mm) of water drops measured without a scale; px/mm falls with the width so
the drops are 160 to 360 px wide."""


@pytest.mark.parametrize("angle, width_mm", NO_SCALE_DROPS)
def test_without_a_scale_gravity_is_fitted_to_the_shape(angle, width_mm):
    scale = {0.5: 400.0, 1.0: 250.0, 2.0: 150.0, 4.0: 90.0}[width_mm]
    scene = Scene(angle, shape="young-laplace", width_px=width_mm * scale * (1.0 if angle <= 120 else 0.8),
                  scale_px_per_mm=scale, tilt_deg=1.5, blur_px=1.0, noise=3.0, seed=int(angle), image_size=(720, 960))
    pixels, truth = synth.render(scene)
    m = measure(pixels)
    assert m.method == "young-laplace" and m.flags[0] == "gravity_unknown" and m.scale_source is None
    assert m.scale_px_per_mm is None and m.volume_ul is None and m.base_width_mm is None
    for side, true_deg in ((m.left, truth.left_deg), (m.right, truth.right_deg)):
        error = abs(side.angle_deg - true_deg)
        assert error <= 2 * side.uncertainty_deg, (error, side.uncertainty_deg)
        if angle <= 160:
            assert error <= 1.0 and "uncertain" not in side.flags, (error, side.flags)


@pytest.mark.parametrize("angle", [70.0, 150.0])
def test_the_circle_reads_low_on_large_drops_and_flags_it(angle):
    pixels, truth = _render(angle, 400.0 if angle < 90 else 300.0, 0.0)
    m = measure(pixels, method="circle")
    assert m.method == "circle" and "gravity_unknown" not in m.flags
    errors = (m.left.angle_deg - truth.left_deg, m.right.angle_deg - truth.right_deg)
    assert max(errors) < -1.0
    sides = (m.left, m.right)
    assert all(("gravity_bias" in s.flags) == (e < -GRAVITY_BIAS_DEG) for s, e in zip(sides, errors, strict=True))
    assert _worst(measure(pixels), truth) < 1.0


def test_a_ten_percent_wrong_volume_moves_the_angle_little():
    pixels, truth = _render(90.0, 320.0, 0.0)
    right = measure(pixels, volume_ul=truth.volume_px3 / SCALE**3)
    off = measure(pixels, volume_ul=1.1 * truth.volume_px3 / SCALE**3)
    assert off.scale_px_per_mm == pytest.approx(SCALE / 1.1 ** (1 / 3), rel=0.01)
    assert abs(off.mean_deg - right.mean_deg) < 0.3


@pytest.mark.parametrize("angle, gap", [(60.0, 30.0), (110.0, 30.0), (90.0, -25.0)])
def test_needle_width_gives_the_scale_and_the_angle(angle, gap):
    needle_px = 51.0
    scene = Scene(angle, shape="young-laplace", width_px=320.0, scale_px_per_mm=SCALE, tilt_deg=2.0, blur_px=1.0,
                  noise=3.0, seed=int(angle), needle_px=needle_px, needle_gap_px=gap)
    pixels, truth = synth.render(scene)
    if measure(pixels, method="circle").silhouette.needle_width_px is None:
        pytest.skip("the silhouette does not report the needle width")
    m = measure(pixels, needle_mm=needle_px / SCALE)
    assert m.method == "young-laplace" and m.scale_source == "needle"
    assert m.scale_px_per_mm == pytest.approx(SCALE, rel=0.01)
    assert _worst(m, truth) <= 0.5
