"""Reading image files and caller arrays into gray float images."""

from __future__ import annotations

import numpy as np
import pytest
from PIL import Image

from dropangle.imageio import MIN_SIZE_PX, as_gray, downsample, image_step, read_gray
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


@pytest.mark.parametrize("dtype, top", [(np.uint8, 255), (np.uint16, 65535), (np.int32, 2**31 - 1)])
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


def test_exif_orientation_is_applied(tmp_path):
    image = np.zeros((80, 100), np.uint8)
    image[:10, :] = 255
    exif = Image.Exif()
    exif[0x0112] = 6
    path = tmp_path / "phone.jpg"
    Image.fromarray(image).save(path, exif=exif, quality=95)
    gray = read_gray(path)
    assert gray.shape == (100, 80)
    assert gray[:, -10:].mean() > 0.9 and gray[:, :60].mean() < 0.1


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
