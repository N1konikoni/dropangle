"""Synthetic drops with known angles (acceptance criteria B3 and B5), and checks of the renderer
itself against geometry measured independently of dropangle."""

from __future__ import annotations

import math
import sys
from dataclasses import replace

import numpy as np
import pytest
from conftest import REPO
from scipy.spatial import cKDTree
from skimage import measure as skmeasure

sys.path.insert(0, str(REPO / "tools"))
import synth  # noqa: E402
from synth import Scene  # noqa: E402

from dropangle import younglaplace  # noqa: E402
from dropangle.api import measure  # noqa: E402
from dropangle.types import Measurement  # noqa: E402

ANGLES = (20.0, 30.0, 45.0, 60.0, 75.0, 90.0, 105.0, 120.0, 135.0, 150.0, 160.0)
TILTS = (0.0, 3.0, 5.0, -3.0, -5.0)
CIRCLE_DROP_MM = 0.4
"""Width of the Young-Laplace water drops measured with the circle method (beta below 0.03), at
angles up to CIRCLE_YL_MAX_DEG (B3). Gravity flattens larger drops enough that no circle matches
them: on 3 mm drops the default window reads about 2.7 degrees low at 90 degrees and 16 degrees
low at 150 degrees; on 0.5 mm drops still 1.4 degrees low at 160 degrees."""
CIRCLE_YL_MAX_DEG = 150.0


def _width(shape: str, angle: float) -> float:
    if shape == "cap":
        return 320.0 if angle <= 135 else 260.0
    return 400.0 if angle <= 90 else 320.0


def _drop(shape: str, angle: float) -> dict[str, object]:
    width = _width(shape, angle)
    return {"shape": shape, "width_px": width, "scale_px_per_mm": width / CIRCLE_DROP_MM}


def _clean_scene(shape: str, i: int, angle: float) -> Scene:
    k = i + (shape != "cap")
    return Scene(angle, **_drop(shape, angle), tilt_deg=TILTS[k % 5],
                 blur_px=1.5 if k % 2 else 0.0, reflection=0.4 if k % 3 == 1 else 0.0, spot=k % 3 == 2,
                 foot_px=6.0 if k % 4 == 3 else 0.0, edge_rise_px=15.0 if k % 4 == 1 else 0.0)


def _noisy_scene(shape: str, i: int, angle: float) -> Scene:
    k = i + (shape != "cap")
    return Scene(angle, **_drop(shape, angle), tilt_deg=TILTS[(k + 2) % 5], blur_px=1.0,
                 noise=10.0, seed=100 + 2 * i + (shape != "cap"), reflection=0.4 if k % 3 == 0 else 0.0,
                 spot=k % 3 == 1)


def _scene_id(scene: Scene) -> str:
    parts = [f"{scene.shape}-{scene.angle_deg:g}", f"tilt{scene.tilt_deg:g}"]
    parts += [name for name, on in (("blur", scene.blur_px), ("noise", scene.noise), ("refl", scene.reflection),
                                    ("spot", scene.spot), ("foot", scene.foot_px), ("rise", scene.edge_rise_px)) if on]
    return "-".join(parts)


def _params(make) -> list:
    scenes = [make(shape, i, a) for shape in ("cap", "young-laplace") for i, a in enumerate(ANGLES)
              if shape == "cap" or a <= CIRCLE_YL_MAX_DEG]
    return [pytest.param(s, id=_scene_id(s)) for s in scenes]


def _side_errors(scene: Scene, **options) -> tuple[float, float, Measurement, synth.Truth]:
    pixels, truth = synth.render(scene)
    m = measure(pixels, **options)
    assert m.left is not None and m.right is not None, m.flags
    return m.left.angle_deg - truth.left_deg, m.right.angle_deg - truth.right_deg, m, truth


@pytest.mark.parametrize("scene", _params(_clean_scene))
def test_circle_clean(scene: Scene) -> None:
    err_left, err_right, m, truth = _side_errors(scene, method="circle")
    assert abs(err_left) <= 1.0 and abs(err_right) <= 1.0, (err_left, err_right)
    assert abs(m.baseline.tilt_deg - truth.tilt_deg) <= 0.2
    for side, xy in ((m.left, truth.left_xy), (m.right, truth.right_xy)):
        assert math.dist(side.contact_xy, xy) <= max(3.0, 0.03 * scene.width_px), (side.side, side.contact_xy, xy)


@pytest.mark.parametrize("scene", _params(_noisy_scene))
def test_circle_noise_sigma_10(scene: Scene) -> None:
    err_left, err_right, _, _ = _side_errors(scene, method="circle")
    assert abs(err_left) <= 2.0 and abs(err_right) <= 2.0, (err_left, err_right)


@pytest.mark.parametrize("left, right", [(60.0, 80.0), (95.0, 125.0)])
def test_circle_asymmetric_drop_keeps_sides_apart(left: float, right: float) -> None:
    err_left, err_right, _, _ = _side_errors(Scene(left, angle_right_deg=right, width_px=300.0, blur_px=1.0),
                                             method="circle")
    assert abs(err_left) <= 1.0 and abs(err_right) <= 1.0, (err_left, err_right)


@pytest.mark.parametrize("angle", [15.0, 165.0])
def test_circle_extreme_angles_are_measured(angle: float) -> None:
    err_left, err_right, _, _ = _side_errors(Scene(angle, width_px=360.0 if angle < 90 else 240.0, blur_px=1.0),
                                             method="circle")
    assert abs(err_left) <= 5.0 and abs(err_right) <= 5.0, (err_left, err_right)


@pytest.mark.parametrize("angle, tilt", [(20.0, 0.0), (45.0, 3.0), (70.0, -5.0), (90.0, 5.0), (110.0, 0.0),
                                         (135.0, -3.0), (160.0, 3.0)])
def test_young_laplace_method_on_young_laplace_drops(angle: float, tilt: float) -> None:
    scene = Scene(angle, shape="young-laplace", width_px=_width("young-laplace", angle), tilt_deg=tilt, blur_px=1.0,
                  scale_px_per_mm=100.0, spot=angle == 90.0)
    err_left, err_right, _, _ = _side_errors(scene, method="young-laplace", scale_px_per_mm=scene.scale_px_per_mm)
    assert abs(err_left) <= 0.5 and abs(err_right) <= 0.5, (err_left, err_right)


@pytest.mark.parametrize("method", ["young-laplace", "auto"])
@pytest.mark.parametrize("angle, width, tilt", [(160.0, 320.0, 3.0), (165.0, 260.0, 0.0), (170.0, 300.0, -2.0),
                                                (175.0, 260.0, 1.0)])
def test_young_laplace_up_to_175_degrees(method: str, angle: float, width: float, tilt: float) -> None:
    """Near 180 degrees the outline meets the substrate almost flat, so the angle follows the
    baseline: the fitted baseline lies about 0.1 px below the true one, which reads about 0.4
    degrees high at 170 and 1 degree at 175; the uncertainty (baseline +-1 px) covers it."""
    scene = Scene(angle, shape="young-laplace", width_px=width, tilt_deg=tilt, blur_px=1.0, noise=3.0,
                  seed=int(angle), scale_px_per_mm=100.0)
    err_left, err_right, m, _ = _side_errors(scene, method=method, scale_px_per_mm=scene.scale_px_per_mm)
    assert m.method == "young-laplace"
    limit = 0.6 if angle <= 170 else 1.2
    assert abs(err_left) <= limit and abs(err_right) <= limit, (err_left, err_right)
    assert abs(err_left) <= m.left.uncertainty_deg and abs(err_right) <= m.right.uncertainty_deg


def test_drop_size_in_millimetres() -> None:
    scene = Scene(80.0, shape="young-laplace", width_px=380.0, tilt_deg=2.0, blur_px=1.0, scale_px_per_mm=120.0)
    pixels, truth = synth.render(scene)
    m = measure(pixels, scale_px_per_mm=scene.scale_px_per_mm)
    scale = scene.scale_px_per_mm
    assert m.base_width_mm == pytest.approx(truth.base_width_px / scale, rel=0.01)
    assert m.height_mm == pytest.approx(truth.height_px / scale, rel=0.01)
    assert m.volume_ul == pytest.approx(truth.volume_px3 / scale**3, rel=0.02)


def _outline(scene: Scene) -> tuple[np.ndarray, synth.Truth]:
    """Iso-contour of a noise-free, unblurred render with a flat background and a substrate as
    dark as the drop, in the truth's baseline frame (s from the left contact point, h up)."""
    flat = replace(scene, vignetting=0.0, substrate=scene.drop, blur_px=0.0, noise=0.0)
    pixels, truth = synth.render(flat)
    level = 255 * (flat.background + flat.drop) / 2
    xy = np.concatenate([c[:, ::-1] for c in skmeasure.find_contours(pixels.astype(float), level)])
    origin, right = np.array(truth.left_xy), np.array(truth.right_xy)
    u = (right - origin) / np.linalg.norm(right - origin)
    rel = xy - origin
    return np.column_stack([rel @ u, rel @ np.array([u[1], -u[0]])]), truth


@pytest.mark.parametrize("angle, tilt", [(20.0, 0.0), (45.0, 4.0), (90.0, -2.5), (135.0, 4.0), (160.0, 0.0)])
def test_rendered_cap_has_its_true_angle(angle: float, tilt: float) -> None:
    sh, truth = _outline(Scene(angle, tilt_deg=tilt, width_px=320.0 if angle < 150 else 240.0))
    assert math.degrees(math.atan2(truth.left_xy[1] - truth.right_xy[1],
                                   truth.right_xy[0] - truth.left_xy[0])) == pytest.approx(tilt, abs=1e-9)
    cap = sh[sh[:, 1] > 2.0]
    a = np.column_stack([cap[:, 0], cap[:, 1], np.ones(len(cap))])
    c = np.linalg.lstsq(a, (cap**2).sum(axis=1), rcond=None)[0]
    centre_s, centre_h = c[0] / 2, c[1] / 2
    radius = math.sqrt(c[2] + centre_s**2 + centre_h**2)
    assert centre_s == pytest.approx(truth.base_width_px / 2, abs=0.05)
    assert math.degrees(math.acos(-centre_h / radius)) == pytest.approx(angle, abs=0.05)
    edge = sh[(np.abs(sh[:, 1]) < 3.0) & ((sh[:, 0] < -30.0) | (sh[:, 0] > truth.base_width_px + 30.0))]
    assert abs(edge[:, 1].mean()) < 0.08


@pytest.mark.parametrize("angle", [20.0, 60.0, 90.0, 120.0, 160.0])
def test_rendered_young_laplace_drop_follows_its_profile(angle: float) -> None:
    sh, truth = _outline(Scene(angle, shape="young-laplace", tilt_deg=3.0, width_px=_width("young-laplace", angle)))
    b = truth.apex_radius_px
    p = synth.young_laplace(truth.beta, angle)
    curve = np.column_stack([np.concatenate([-p.x[::-1], p.x]) * b + truth.base_width_px / 2,
                             truth.height_px - b * np.concatenate([p.z[::-1], p.z])])
    dist, _ = cKDTree(curve).query(sh[sh[:, 1] > 1.5])
    assert dist.max() < 0.2 and dist.mean() < 0.06, (dist.max(), dist.mean())


@pytest.mark.parametrize("angle", [30.0, 90.0, 150.0])
@pytest.mark.parametrize("beta", [0.0, 0.5, 3.0])
def test_young_laplace_integrator(beta: float, angle: float) -> None:
    p = synth.young_laplace(beta, angle)
    theta = math.radians(angle)
    force_up = math.pi * p.x_contact**2 * (2 + beta * p.z_contact) - beta * p.volume
    assert 2 * math.pi * p.x_contact * math.sin(theta) == pytest.approx(force_up, abs=1e-8)
    if beta == 0.0:
        h = 1 - math.cos(theta)
        assert (p.x_contact, p.z_contact, p.volume) == pytest.approx(
            (math.sin(theta), h, math.pi * h * h * (3 - h) / 3), abs=1e-8)


@pytest.mark.parametrize("angle", [30.0, 90.0, 150.0])
@pytest.mark.parametrize("beta", [0.0, 0.5, 3.0])
def test_dropangle_young_laplace_profile_matches_the_independent_one(beta: float, angle: float) -> None:
    theirs = younglaplace.profile(beta, math.radians(angle), n=400)
    ours = synth.young_laplace(beta, angle, n=400)
    assert np.abs(theirs - np.column_stack([ours.x, ours.z])).max() < 1e-5


@pytest.mark.parametrize("angle", [25.0, 120.0])
def test_rendered_area_matches_the_cap(angle: float) -> None:
    scene = Scene(angle, tilt_deg=3.0, vignetting=0.0, substrate=0.93, width_px=300.0)
    pixels, truth = synth.render(scene)
    bright, dark = np.rint(255 * scene.background), np.rint(255 * scene.drop)
    darkness = (bright - pixels.astype(float)) / (bright - dark)
    theta = math.radians(angle)
    radius = truth.base_width_px / 2 / math.sin(theta)
    assert darkness.sum() == pytest.approx(radius**2 * (theta - math.sin(theta) * math.cos(theta)), rel=1e-3)


@pytest.mark.parametrize("needle_px, gap", [(51.0, 30.0), (23.4, -20.0)])
def test_rendered_needle_has_its_width_and_tip(needle_px: float, gap: float) -> None:
    scene = Scene(90.0, tilt_deg=2.0, vignetting=0.0, width_px=300.0, needle_px=needle_px, needle_gap_px=gap)
    pixels, truth = synth.render(scene)
    bright, dark = np.rint(255 * scene.background), np.rint(255 * scene.drop)
    darkness = (bright - pixels.astype(float)) / (bright - dark)
    assert darkness[:20].sum(axis=1) == pytest.approx(np.full(20, needle_px), abs=1 / scene.supersample)
    column = darkness[:, int(round(truth.apex_xy[0]))]
    if gap > 0:
        assert np.argmax(column < 0.5) == pytest.approx(truth.apex_xy[1] - gap, abs=1.0)
    else:
        assert column[: int(truth.apex_xy[1]) + 5].min() > 0.5


def _band(sh: np.ndarray, h0: float, h1: float) -> np.ndarray:
    return sh[(sh[:, 1] > h0) & (sh[:, 1] < h1)]


def test_foot_widens_only_the_bottom_of_the_outline() -> None:
    base, truth = _outline(Scene(70.0))
    footed, truth_foot = _outline(Scene(70.0, foot_px=8.0))
    assert truth_foot == truth
    dist, _ = cKDTree(_band(base, 11.0, truth.height_px)).query(_band(footed, 11.0, truth.height_px))
    assert dist.max() < 1e-9
    widening = 0.6 * 8.0 * (1 - 2.0 / 8.0) ** 2
    near_contact = [_band(sh, 1.5, 2.5) for sh in (base, footed)]
    left = [b[np.abs(b[:, 0]) < 20, 0].mean() for b in near_contact]
    assert left[0] - left[1] == pytest.approx(widening, abs=0.3)
