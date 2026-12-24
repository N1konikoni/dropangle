"""The overlay figure, on hand-made measurements."""

from __future__ import annotations

import subprocess
import sys
import unicodedata
from dataclasses import replace

import numpy as np
import pytest
from conftest import REPO
from matplotlib import font_manager
from matplotlib.figure import Figure
from PIL import Image
from test_api import cap_measurement

import dropangle.overlay as overlay
from dropangle.imageio import is_overlay
from dropangle.overlay import CJK_FONTS, plot, save, show_text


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
                         for part in ("fit", "extrapolation", "tangent", "arc", "contact", "label")} | {"warnings"}
    texts = {t.get_gid(): t.get_text() for t in ax.texts}
    assert texts["left-label"] == "left 110.00° ± 0.30°"
    assert texts["warnings"] == "warnings: asymmetric"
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


def _boxes(ax):
    """The extent of every text on the picture, by gid, and of the axes' image and the legend, in pixels."""
    renderer = ax.figure.canvas.get_renderer()
    ax.figure.draw(renderer)
    boxes = {t.get_gid(): t.get_window_extent(renderer) for t in ax.texts}
    return boxes, ax.get_window_extent(renderer), ax.get_legend().get_window_extent(renderer), ax.title


def test_many_flags_keep_to_lines_within_the_picture():
    """A photograph with every warning a real one had: the flags ran off the picture and squeezed it."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    side = ("poor_fit", "foot_not_found", "gravity_uncertain", "uncertain")
    m, gray = cap_measurement(110.0, side_flags=side, flags=("gravity_unknown", "soft_substrate_edge",
                                                             "baseline_one_side", "asymmetric"))
    ax = plot(replace(m, source="photos of the first day/" * 8 + "case_074/original.png"), gray)
    FigureCanvasAgg(ax.figure)
    boxes, shown, _, title = _boxes(ax)
    assert shown.width > 0.9 * ax.figure.bbox.width
    for name in ("warnings", "notes"):
        assert shown.x0 <= boxes[name].x0 and boxes[name].x1 <= shown.x1
    assert boxes["notes"].y1 < boxes["warnings"].y0
    texts = {t.get_gid(): t.get_text().replace("\n", " ") for t in ax.texts}
    assert texts["warnings"] == ("warnings: baseline_one_side, asymmetric, left:poor_fit, left:gravity_uncertain, "
                                 "left:uncertain, right:poor_fit, right:gravity_uncertain, right:uncertain")
    assert texts["notes"] == "notes: gravity_unknown, soft_substrate_edge, left:foot_not_found, right:foot_not_found"
    assert title.get_window_extent().width <= ax.figure.bbox.width
    assert title.get_text().startswith("...")
    assert title.get_text().endswith("case_074/original.png  |  circle  |  mean 110.00°")


def test_labels_stay_clear_of_the_legend_when_the_drop_stands_near_the_bottom():
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    m, gray = cap_measurement(shape=(310, 600))
    ax = plot(m, gray)
    FigureCanvasAgg(ax.figure)
    boxes, _, legend, _ = _boxes(ax)
    assert all(boxes[f"{side}-label"].y0 > legend.y1 for side in ("left", "right"))


def test_the_title_names_the_liquid_the_fit_used():
    from dropangle.types import LIQUIDS

    m, gray = cap_measurement(method="young-laplace")
    ax = plot(replace(m, liquid=LIQUIDS["diiodomethane"]), gray)
    assert ax.get_title() == "cap.png  |  young-laplace, diiodomethane (20 C)  |  mean 70.00°"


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


def test_overlay_of_a_region_shows_that_region_in_the_pixels_of_the_whole_image():
    m, gray = cap_measurement()
    big = np.full((600, 900), 0.9)
    big[50:450, 200:800] = gray
    roi = (200, 50, 800, 450)
    moved = [replace(r, contact_xy=(r.contact_xy[0] + 200, r.contact_xy[1] + 50)) for r in (m.left, m.right)]
    alone, ax = plot(m, gray), plot(replace(m, roi=roi, left=moved[0], right=moved[1]), big)
    shown = np.asarray(ax.images[0].get_array())
    assert shown.shape == gray.shape and np.array_equal(shown, gray)
    assert list(ax.images[0].get_extent()) == [199.5, 799.5, 449.5, 49.5]
    np.testing.assert_allclose(_line(ax, "left-contact"), [moved[0].contact_xy], atol=1e-9)
    assert len(ax.lines) == len(alone.lines) == 12
    for there, here in zip(ax.lines, alone.lines, strict=True):
        np.testing.assert_allclose(np.column_stack(there.get_data()), np.column_stack(here.get_data()) + (200, 50),
                                   atol=1e-9)
    np.testing.assert_allclose([*ax.get_xlim(), *ax.get_ylim()],
                               np.array([*alone.get_xlim(), *alone.get_ylim()]) + (200, 200, 50, 50), atol=1e-9)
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
    ax = plot(m, big)
    shown = np.asarray(ax.images[0].get_array())
    region = dropangle.imageio.downsample(big[roi[1]:roi[3], roi[0]:roi[2]], 2)
    assert np.array_equal(shown, region)
    x0, y0 = roi[:2]
    height, width = region.shape
    assert list(ax.images[0].get_extent()) == [x0 - 0.5, x0 + 2 * width - 0.5, y0 + 2 * height - 0.5, y0 - 0.5]
    np.testing.assert_allclose(_line(ax, "left-contact"), [m.left.contact_xy], atol=1e-9)
    drawn = np.column_stack(next(line for line in ax.lines if line.get_label() == "outline").get_data())
    enlarged = 3.0 * whole.silhouette.outline + 1.0
    distances = [np.hypot(*(enlarged - xy).T).min() for xy in drawn[::20]]
    assert np.median(distances) < 1.0, "a third of a pixel of the image before it was enlarged"
    outline = np.round(m.silhouette.outline).astype(int)
    level = m.silhouette.level
    inside = shown[outline[:, 1], outline[:, 0]]
    assert np.median(np.abs(inside - level)) < 0.25


def test_a_saved_overlay_is_known_as_one(tmp_path):
    m, gray = cap_measurement()
    save(m, gray, tmp_path / "any name.png")
    assert is_overlay(tmp_path / "any name.png")
    plot(m, gray).figure.savefig(tmp_path / "plain.png")
    with Image.open(tmp_path / "any name.png") as saved, Image.open(tmp_path / "plain.png") as plain:
        assert np.array_equal(np.asarray(saved), np.asarray(plain))


def test_an_overlay_that_fails_leaves_no_file(tmp_path, monkeypatch):
    m, gray = cap_measurement()

    def stopped(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(overlay, "_draw_side", stopped)
    with pytest.raises(KeyboardInterrupt):
        save(m, gray, tmp_path / "a.png")
    assert list(tmp_path.iterdir()) == []


CJK = {"Chinese": "水滴_接触角.png", "Japanese": "水滴の写真.png", "Korean": "물방울.png"}


def _has(family: str, text: str) -> bool:
    font = font_manager.get_font(font_manager.findfont(font_manager.FontProperties(family=[family])))
    return all(font.get_char_index(ord(c)) for c in text)


@pytest.mark.parametrize("name", CJK.values(), ids=CJK)
def test_east_asian_file_names_are_drawn_in_installed_fonts(name, tmp_path, recwarn):
    installed = {f.name for f in font_manager.fontManager.ttflist} & set(CJK_FONTS)
    if not any(_has(family, name) for family in installed):
        pytest.skip("no font for this script here")
    m, gray = cap_measurement()
    ax = plot(replace(m, source=unicodedata.normalize("NFD", name)), gray)
    assert ax.get_title().startswith(f"{name}  |  circle")
    families = ax.title.get_fontfamily()
    assert len(families) > 1 and set(families[1:]) <= installed
    assert all(any(_has(family, c) for family in families) for c in name)
    ax.figure.savefig(tmp_path / "a.png")
    assert [str(w.message) for w in recwarn] == []


def test_names_without_any_font_are_drawn_without_a_warning(tmp_path, monkeypatch, recwarn, caplog):
    monkeypatch.setattr(overlay, "CJK_FONTS", ("No Such Font", "DejaVu Serif"))
    m, gray = cap_measurement()
    ax = plot(replace(m, source="水滴 µ.png"), gray)
    assert ax.get_title().startswith("?? µ.png  |  circle")
    ax.figure.savefig(tmp_path / "a.png")
    assert [str(w.message) for w in recwarn] == [] and caplog.records == []


def test_dollar_signs_in_a_file_name_are_no_formula():
    m, gray = cap_measurement()
    ax = plot(replace(m, source="5$ and 6$ \\x.png"), gray)
    ax.figure.canvas.draw()
    assert ax.get_title().startswith("5$ and 6$ \\x.png") and not ax.title.get_parse_math()


def test_plain_names_keep_the_font():
    text = Figure().text(0, 0, "")
    before = text.get_fontfamily()
    show_text(text, "drop 1 µL.png\nmean 70°")
    assert text.get_fontfamily() == before and text.get_text() == "drop 1 µL.png\nmean 70°"
