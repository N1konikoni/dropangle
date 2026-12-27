"""Reading image files and caller arrays into gray float images."""

from __future__ import annotations

import numpy as np
import pytest
from PIL import Image

from dropangle.imageio import (
    MIN_SIZE_PX,
    as_gray,
    downsample,
    find_images,
    image_step,
    is_overlay,
    read_folder,
    read_gray,
)
from dropangle.types import MeasurementError

LUMA = np.array([0.299, 0.587, 0.114])


def _gradient(shape: tuple[int, int] = (80, 100)) -> np.ndarray:
    rows, cols = shape
    return np.add.outer(np.linspace(0.0, 0.5, rows), np.linspace(0.0, 0.5, cols))


@pytest.mark.parametrize("suffix", [".png", ".bmp", ".tif", ".tiff", ".jpg", ".jpeg"])
def test_8_bit_gray(tmp_path, suffix):
    expected = np.round(_gradient() * 255) / 255
    path = tmp_path / f"drop{suffix}"
    Image.fromarray((expected * 255).round().astype(np.uint8)).save(path)
    gray = read_gray(path)
    assert gray.dtype == np.float64 and gray.shape == expected.shape
    tolerance = 0.03 if suffix in (".jpg", ".jpeg") else 1e-9
    assert np.abs(gray - expected).max() <= tolerance


@pytest.mark.parametrize("suffix", [".png", ".tif"])
def test_16_bit_gray_keeps_its_depth(tmp_path, suffix):
    values = (_gradient() * 65535).round().astype(np.uint16)
    values[0, 0] = 1000
    path = tmp_path / f"drop{suffix}"
    Image.fromarray(values).save(path)
    gray = read_gray(path)
    assert gray[0, 0] == pytest.approx(1000 / 65535)
    assert np.abs(gray - values / 65535).max() < 1e-12


@pytest.mark.parametrize("mode, suffix", [("RGB", ".png"), ("RGB", ".bmp"), ("RGB", ".tif"), ("RGBA", ".png"),
                                           ("RGBA", ".tif")])
def test_colour_becomes_luma(tmp_path, mode, suffix):
    rng = np.random.default_rng(1)
    rgb = rng.integers(0, 256, size=(70, 90, 3), dtype=np.uint8)
    pixels = rgb if mode == "RGB" else np.dstack([rgb, np.full((70, 90), 37, np.uint8)])
    path = tmp_path / f"drop{suffix}"
    Image.fromarray(pixels, mode).save(path)
    assert np.allclose(read_gray(path), (rgb / 255) @ LUMA)


def test_palette_image(tmp_path):
    path = tmp_path / "drop.png"
    Image.fromarray((_gradient() * 255).astype(np.uint8)).convert("P").save(path)
    gray = read_gray(path)
    assert gray.shape == (80, 100) and 0.0 <= gray.min() and gray.max() <= 1.0


def test_upper_case_suffix(tmp_path):
    path = tmp_path / "DROP.PNG"
    Image.fromarray(np.full((70, 70), 200, np.uint8)).save(path, format="PNG")
    assert read_gray(path)[0, 0] == pytest.approx(200 / 255)


def test_missing_file_is_named(tmp_path):
    path = tmp_path / "nowhere.png"
    with pytest.raises(MeasurementError, match="nowhere.png.*not found"):
        read_gray(path)


def test_unsupported_suffix_is_named(tmp_path):
    path = tmp_path / "drop.gif"
    Image.fromarray(np.zeros((70, 70), np.uint8)).save(path)
    with pytest.raises(MeasurementError, match=r"drop.gif.*unsupported file type '.gif'"):
        read_gray(path)


def test_unreadable_file_is_named(tmp_path):
    path = tmp_path / "broken.png"
    path.write_bytes(b"this is not an image")
    with pytest.raises(MeasurementError, match="broken.png.*cannot read"):
        read_gray(path)


def test_truncated_file_is_named(tmp_path):
    path = tmp_path / "cut.png"
    Image.fromarray((_gradient((300, 300)) * 255).astype(np.uint8)).save(path)
    path.write_bytes(path.read_bytes()[:400])
    with pytest.raises(MeasurementError, match="cut.png.*cannot read"):
        read_gray(path)


def test_too_small_image_is_named(tmp_path):
    path = tmp_path / "tiny.png"
    Image.fromarray(np.zeros((MIN_SIZE_PX - 1, 200), np.uint8)).save(path)
    with pytest.raises(MeasurementError, match=f"tiny.png.*200 x {MIN_SIZE_PX - 1} px"):
        read_gray(path)


@pytest.mark.parametrize("dtype, peak, top", [
    (np.int64, 250, 255), (np.int32, 900, 1023), (np.uint32, 60000, 65535), (np.int32, 2**31 - 1, 2**31 - 1),
    (np.int16, 250, 255), (np.int16, 4000, 4095), (np.int16, 32000, 32767),
    (np.int64, 10**12, 2**63 - 1)])
def test_as_gray_reads_wide_integers_by_the_data_they_hold(dtype, peak, top):
    """8-bit pixels become int64 when one computes with them; they used to come out almost black."""
    image = np.full((70, 70), peak, dtype=dtype)
    assert as_gray(image)[0, 0] == pytest.approx(peak / top)


@pytest.mark.parametrize("dtype, top", [(np.uint8, 255), (np.uint16, 65535)])
def test_as_gray_scales_integers_by_their_maximum(dtype, top):
    image = np.full((70, 70), 100, dtype=dtype)
    image[0, 0] = min(np.iinfo(dtype).max, 60000)
    assert as_gray(image)[1, 1] == pytest.approx(100 / top)


@pytest.mark.parametrize("bits", [10, 12, 14, 16])
def test_16_bit_files_holding_fewer_bits_are_scaled_by_that_depth(tmp_path, bits):
    top = 2**bits - 1
    values = (_gradient() * top).round().astype(np.uint16)
    path = tmp_path / "drop.tif"
    Image.fromarray(values).save(path)
    assert np.abs(read_gray(path) - values / top).max() < 1e-12


@pytest.mark.parametrize("name, how", [("phone.jpg", {"quality": 95}), ("scan.png", {}), ("scan.tif", {}),
                                       ("packed.tif", {"compression": "tiff_lzw"})])
@pytest.mark.parametrize("orientation, stored", [
    (1, lambda upright: upright),
    (2, lambda upright: upright[:, ::-1]),
    (3, lambda upright: upright[::-1, ::-1]),
    (4, lambda upright: upright[::-1]),
    (5, lambda upright: upright.T),
    (6, lambda upright: upright.T[::-1]),
    (7, lambda upright: upright.T[::-1, ::-1]),
    (8, lambda upright: upright.T[:, ::-1]),
])
def test_exif_orientation_is_applied(tmp_path, name, how, orientation, stored):
    """Once, in every format. Pillow turns a TIFF by itself, but before version 10.1 it left the tag in place."""
    upright = np.zeros((80, 100), np.uint8)
    upright[:10], upright[:, :20] = 255, 128  # no two of the eight look the same
    exif = Image.Exif()
    exif[0x0112] = orientation
    Image.fromarray(np.ascontiguousarray(stored(upright))).save(tmp_path / name, exif=exif, **how)
    gray = read_gray(tmp_path / name)
    assert gray.shape == upright.shape
    assert np.abs(gray - upright / 255).mean() < 0.01


def test_downsample_averages_blocks():
    gray = np.arange(7 * 9, dtype=float).reshape(7, 9) / 100
    small = downsample(gray, 3)
    assert small.shape == (2, 3)
    assert small[1, 2] == pytest.approx(gray[3:6, 6:9].mean())
    assert downsample(gray, 1) is gray
    assert image_step((960, 1280)) == 1 and image_step((1600, 900)) == 1
    assert image_step((3024, 4032)) == 3 and image_step((1080, 1920)) == 2


def test_as_gray_floats_and_colour():
    rgb = np.random.default_rng(2).random((70, 80, 3))
    assert np.allclose(as_gray(rgb), rgb @ LUMA)
    rgba = np.dstack([rgb, np.zeros((70, 80))])
    assert np.allclose(as_gray(rgba), rgb @ LUMA)
    assert as_gray(np.ones((70, 70), bool)).max() == 1.0
    gray = np.random.default_rng(3).random((70, 70))
    assert np.array_equal(as_gray(gray), gray)


def test_as_gray_clips_the_round_off_of_an_interpolation():
    gray = np.ones((70, 70))
    gray[0, 0], gray[1, 1] = 1.0 + 4e-16, -4e-16
    assert as_gray(gray).max() == 1.0 and as_gray(gray).min() == 0.0


@pytest.mark.parametrize("image, message", [
    (np.zeros((70, 70, 2)), "shape"),
    (np.zeros(70), "shape"),
    (np.full((70, 70), 1.5), r"\[0, 1\]"),
    (np.full((70, 70), -0.1), r"\[0, 1\]"),
    (np.full((70, 70), np.nan), "NaN"),
    (np.full((70, 70), -3, np.int16), "negative"),
    (np.zeros((70, 70), complex), "dtype"),
    (np.zeros((20, 70)), "at least"),
])
def test_as_gray_rejects(image, message):
    with pytest.raises(MeasurementError, match=message):
        as_gray(image)


def _figure(path, **savefig):
    """A picture that matplotlib saves, as dropangle 0.2 saved its overlays."""
    from matplotlib.figure import Figure

    Figure(figsize=(1.0, 1.0), dpi=100).savefig(path, **savefig)
    return path


def _photo(path):
    Image.fromarray(np.full((70, 90), 200, np.uint8)).save(path)
    return path


def test_only_overlays_of_dropangle_are_known_as_overlays(tmp_path):
    marked = {"metadata": {"dropangle": "overlay"}}
    for name in ("a_overlay.png", "renamed.png", "B.PNG"):
        assert is_overlay(_figure(tmp_path / name, **marked)), name
    for name in ("old_overlay.png", "old_overlay-2.png", "old_drop1_overlay.png"):
        assert is_overlay(_figure(tmp_path / name)), "as dropangle 0.2 wrote them"
        assert not is_overlay(_photo(tmp_path / f"photo_{name}")), "a photo that happens to have such a name"
    assert not is_overlay(_figure(tmp_path / "plot.png")), "another picture from matplotlib"
    (tmp_path / "broken_overlay.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    _photo(tmp_path / "a_overlay.jpg")
    for name in ("broken_overlay.png", "a_overlay.jpg", "missing_overlay.png"):
        assert not is_overlay(tmp_path / name)


def test_read_folder_sorts_out_what_can_be_measured(tmp_path):
    for name in ("b.png", "a.TIF"):
        (tmp_path / name).write_bytes(b"")
    for name in ("c.heic", "d.WEBP", "e.dng", "f.mov"):
        (tmp_path / name).write_bytes(b"")
    for name in (".hidden.heic", "._b.png", ".DS_Store", "Thumbs.db", "r.csv", "notes.txt", "r.xlsx", "none"):
        (tmp_path / name).write_bytes(b"")
    (tmp_path / "B.HEIC").write_bytes(b"")
    _figure(tmp_path / "b_overlay.png")
    folders = {"day1": "x.jpg", "day2": "x.heic", "empty": None, "tables": "r.csv", "hidden": ".x.png"}
    for name, inside in folders.items():
        (tmp_path / name).mkdir()
        if inside:
            (tmp_path / name / inside).write_bytes(b"")
    (tmp_path / "week" / "day3").mkdir(parents=True)
    (tmp_path / "overlays").mkdir()
    _figure(tmp_path / "overlays" / "b_overlay.png")
    found = read_folder(tmp_path)
    assert [[p.name for p in kind] for kind in found] == [
        ["a.TIF", "b.png"], ["b_overlay.png"], ["c.heic", "d.WEBP", "e.dng", "f.mov"], ["day1", "day2", "week"]]


def test_find_images_takes_files_as_named_and_folders_apart(tmp_path):
    (tmp_path / "sub").mkdir()
    photo, marked = _photo(tmp_path / "z.png"), _figure(tmp_path / "m.png", metadata={"dropangle": "overlay"})
    inside, notes = _photo(tmp_path / "sub" / "a.png"), tmp_path / "notes.txt"
    notes.write_text("x")
    found = find_images([str(photo), str(marked), str(tmp_path / "sub"), str(notes)])
    assert found == ([photo, inside, notes], [marked], [], [])
    assert found.left_out() == "not measured: 1 overlay picture (m.png)"
    assert find_images([photo]).left_out() == ""


def test_find_images_says_why_there_are_none(tmp_path):
    (tmp_path / "day").mkdir()
    with pytest.raises(ValueError, match="^no images found in .*day$"):
        find_images([tmp_path / "day"])
    _photo(tmp_path / "day" / "a.png")
    with pytest.raises(ValueError, match=r"; not measured: 1 subfolder \(day\): name a folder to measure its images$"):
        find_images([tmp_path])
    (tmp_path / "a.webp").write_bytes(b"")
    with pytest.raises(ValueError, match=r"1 photo or video in a format dropangle does not read \(a.webp\): save as "
                                         r"JPEG or PNG first; 1 subfolder"):
        find_images([tmp_path])


def test_a_subfolder_that_is_named_too_is_not_reported_as_left_out(tmp_path):
    (tmp_path / "day2").mkdir()
    for name in ("a.png", "day2/b.png"):
        Image.fromarray(np.zeros((80, 80), np.uint8)).save(tmp_path / name)
    assert "1 subfolder (day2)" in find_images([tmp_path]).left_out()
    found = find_images([tmp_path, tmp_path / "day2"])
    assert found.left_out() == "" and [p.name for p in found.images] == ["a.png", "b.png"]


def test_an_image_too_large_to_be_safe_is_refused(tmp_path, monkeypatch):
    """Pillow refuses files that would fill the memory with an error of its own kind."""
    Image.new("L", (300, 300), 200).save(tmp_path / "huge.png")
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 1000)
    with pytest.raises(MeasurementError, match="huge.png"):
        read_gray(tmp_path / "huge.png")
