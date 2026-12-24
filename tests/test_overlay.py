"""The overlay figure, on hand-made measurements."""

from __future__ import annotations

import subprocess
import sys
from dataclasses import replace

import numpy as np
import pytest
from conftest import REPO
from matplotlib.figure import Figure
from PIL import Image
from test_api import cap_measurement

from dropangle.overlay import plot


def _gids(ax):
    return {a.get_gid() for a in [*ax.lines, *ax.texts] if a.get_gid()}


def _line(ax, gid):
    return np.column_stack(next(line for line in ax.lines if line.get_gid() == gid).get_data())


def test_the_fitted_part_spans_the_fit_window():
    m, gray = cap_measurement(70.0)
    m = replace(m, right=replace(m.right, fit={**m.right.fit, "h_lo": 20.0, "h_hi": 80.0}))
    h = 300.0 - _line(plot(m, gray), "right-fit")[:, 1]
    assert h.min() == pytest.approx(20.0, abs=0.5) and h.max() == pytest.approx(80.0, abs=0.5), "within one sample"


def test_polynomial_and_young_laplace_curves():
    m, gray = cap_measurement(70.0, method="polynomial")
    poly = {"c0": -140.0, "c1": 0.4, "c2": 0.002, "h_lo": 5.0, "h_hi": 40.0}
    m = replace(m, left=replace(m.left, fit=poly), right=None)
    xy = _line(plot(m, gray), "left-extrapolation")
    s, h = xy[:, 0] - 300.0, 300.0 - xy[:, 1]
    assert np.allclose(s, -140.0 + 0.4 * h + 0.002 * h * h) and h.max() == pytest.approx(40.0)

    m, gray = cap_measurement(110.0, method="young-laplace")
    apex_h = m.profile.apex_h
    sphere = {"apex_s": 0.0, "apex_h": apex_h, "apex_radius": 150.0, "beta": 0.0}
    m = replace(m, left=replace(m.left, fit=sphere), right=replace(m.right, fit=sphere))
    ax = plot(m, gray)
    for side in ("left", "right"):
        xy = _line(ax, f"{side}-extrapolation")
        assert np.allclose(np.hypot(xy[:, 0] - 300.0, 300.0 - xy[:, 1] - (apex_h - 150.0)), 150.0, atol=1e-3)
        assert (xy[:, 0] <= 300.0).all() if side == "left" else (xy[:, 0] >= 300.0).all()
        assert 300.0 - xy[:, 1].max() == pytest.approx(0.0, abs=1.0)


def test_overlay_draws_every_part_and_saves_a_png(tmp_path):
    m, gray = cap_measurement(110.0, flags=("asymmetric",))
    ax = plot(m, gray)
    assert len(ax.images) == 1
    assert _gids(ax) == {f"{side}-{part}" for side in ("left", "right")
                         for part in ("fit", "extrapolation", "tangent", "arc", "contact", "label")} | {"flags"}
    texts = {t.get_gid(): t.get_text() for t in ax.texts}
    assert texts["left-label"] == "left 110.00° ± 0.30°"
    assert texts["flags"] == "flags: asymmetric"
    assert ax.get_title() == "cap.png  |  circle  |  mean 110.00°"
    labels = [t.get_text() for t in ax.get_legend().get_texts()]
    assert labels == ["outline", "baseline, tilt 0.00°", "fit, extrapolated", "circle fit, fitted part", "tangent",
                      "contact point"]

    xy = _line(ax, "left-extrapolation")
    assert np.allclose(np.hypot(xy[:, 0] - 300.0, 300.0 - xy[:, 1] - m.left.fit["centre_h"]), 150.0)
    assert xy[:, 0].max() <= 300.0 and xy[:, 1].max() <= 300.0

    path = tmp_path / "overlay.png"
    ax.figure.savefig(path)
    with Image.open(path) as image:
        assert image.format == "PNG"
        assert max(image.size) >= 900


def test_overlay_with_one_side_and_physical_size():
    m, gray = cap_measurement()
    m = replace(m, left=None, flags=("one_side_failed",), scale_px_per_mm=100.0, base_width_mm=2.82,
                height_mm=0.99, volume_ul=4.2)
    ax = plot(m, gray)
    assert {g for g in _gids(ax) if g.startswith("left")} == set()
    assert "right-fit" in _gids(ax)
    assert ax.get_title().endswith("mean 70.00°\nbase 2.820 mm, height 0.990 mm, volume 4.20 µL")


def test_overlay_into_a_given_axes_crops_to_the_drop():
    m, gray = cap_measurement(radius=100.0)
    fig = Figure()
    ax = fig.add_subplot()
    assert plot(m, gray, ax) is ax
    x0, x1 = ax.get_xlim()
    bottom, top = ax.get_ylim()
    assert x0 < m.left.contact_xy[0] and x1 > m.right.contact_xy[0] and x1 - x0 < gray.shape[1]
    assert bottom > 300.0 > top


def test_overlay_does_not_import_pyplot():
    code = (f"import sys; sys.path[:0] = [{str(REPO)!r}, {str(REPO / 'tests')!r}]; "
            "from test_api import cap_measurement; from dropangle.overlay import plot; "
            "m, g = cap_measurement(); plot(m, g); assert 'matplotlib.pyplot' not in sys.modules")
    subprocess.run([sys.executable, "-c", code], check=True)


def test_plot_takes_the_image_path_or_the_array():
    from conftest import IMAGES

    import dropangle

    path = IMAGES / "al-8ul-2.png"
    m = dropangle.measure(path, method="circle")
    by_path = dropangle.plot(m, path)
    by_array = dropangle.plot(m, dropangle.imageio.read_gray(path))
    assert by_path.get_xlim() == by_array.get_xlim() and by_path.get_ylim() == by_array.get_ylim()
    assert len(by_path.lines) == len(by_array.lines) > 0


def test_overlay_of_a_region_shows_that_region_of_the_whole_image():
    m, gray = cap_measurement()
    big = np.full((600, 900), 0.9)
    big[50:450, 200:800] = gray
    roi = (200, 50, 800, 450)
    ax = plot(replace(m, roi=roi), big)
    shown = np.asarray(ax.images[0].get_array())
    assert shown.shape == gray.shape and np.array_equal(shown, gray)
    assert np.array_equal(_line(ax, "left-contact"), [m.left.contact_xy])
    with pytest.raises(ValueError, match=r"made on the region \(200, 50, 800, 450\), which does not fit in this "
                                         r"600 x 400 px image; pass the whole measured image"):
        plot(replace(m, roi=roi), gray)


def test_overlay_of_a_region_on_blocks_lines_up_with_the_outline():
    from conftest import IMAGES

    import dropangle

    gray = dropangle.imageio.read_gray(IMAGES / "al-8ul-2.png")
    big = np.kron(gray, np.ones((3, 3)))
    whole = dropangle.measure(gray, method="circle")
    x0, y0, x1, y1 = whole.silhouette.bbox
    roi = (3 * (x0 - 90), 3 * (y0 - 90), 3 * (x1 + 91), 3 * (y1 + 91))
    m = dropangle.measure(big, method="circle", roi=roi)
    assert m.image_step == 2
    shown = np.asarray(plot(m, big).images[0].get_array())
    region = dropangle.imageio.downsample(big[roi[1]:roi[3], roi[0]:roi[2]], 2)
    assert np.array_equal(shown, region)
    outline = np.round(m.silhouette.outline).astype(int)
    level = m.silhouette.level
    inside = shown[outline[:, 1], outline[:, 0]]
    assert np.median(np.abs(inside - level)) < 0.25
