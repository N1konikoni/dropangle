"""Reading images into gray float arrays."""

from __future__ import annotations

import math
import os
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageOps, UnidentifiedImageError

from .types import MeasurementError

SUPPORTED_SUFFIXES = (".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff")
MIN_SIZE_PX = 64
WORK_MAX_PX = 1600
"""Images with a side longer than this are averaged over square pixel blocks before measuring, so
that the drop's size in pixels stays in the range the pixel tolerances were set on (images of 480
to 1280 px). Benchmark images upscaled to 2560 to 5120 px then read within 0.1 degrees of the
originals. Crop around the drop to keep its detail in a very large image."""

ROUND_OFF = 1e-6
"""Float images may leave [0, 1] by this much: rotating or resizing one leaves values like 1 + 2e-16."""
_LUMA = np.array([0.299, 0.587, 0.114])


def read_gray(path: str | os.PathLike[str]) -> NDArray[np.float64]:
    """Read an image file as a 2-D float array in [0, 1].

    PNG, JPEG, BMP and TIFF, 8 or 16 bit, gray or colour (converted with ITU-R 601 luma weights),
    an alpha channel is ignored. A camera's EXIF orientation is applied. 16-bit files holding
    10, 12 or 14-bit data are scaled by that depth's maximum. Raises MeasurementError naming the
    file for a missing, unreadable or unsupported file, or an image smaller than MIN_SIZE_PX on
    either side.
    """
    path = Path(path)
    if not path.is_file():
        raise MeasurementError(f"{path}: file not found")
    if path.suffix.lower() not in SUPPORTED_SUFFIXES:
        raise MeasurementError(f"{path}: unsupported file type {path.suffix or '(none)'!r}; "
                               f"use one of {', '.join(SUPPORTED_SUFFIXES)}")
    try:
        with Image.open(path) as im:
            im.seek(0)
            array = _pil_to_array(ImageOps.exif_transpose(im))
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise MeasurementError(f"{path}: cannot read the image ({exc})") from None
    try:
        return as_gray(array)
    except MeasurementError as exc:
        raise MeasurementError(f"{path}: {exc}") from None


def as_gray(image: NDArray) -> NDArray[np.float64]:
    """Bring a caller's array to the same form as read_gray: 2-D float in [0, 1].

    Accepts 2-D gray or 3-D (H, W, 3|4) colour arrays of any integer or float dtype; integer
    images are divided by their dtype's maximum (for 16-bit data whose values stay below 1024,
    4096 or 16384, by that 10, 12 or 14-bit maximum), float images must already lie in [0, 1], up to
    the round-off of an interpolation (ROUND_OFF), which is clipped.
    Raises MeasurementError otherwise.
    """
    a = np.asarray(image)
    if a.ndim == 3 and a.shape[2] in (3, 4):
        a = a[..., :3]
        rgb = True
    elif a.ndim == 2:
        rgb = False
    else:
        raise MeasurementError(f"expected a 2-D gray or (H, W, 3|4) colour image, got shape {a.shape}")
    if a.dtype == np.bool_:
        a = a.astype(np.float64)
    elif np.issubdtype(a.dtype, np.integer):
        info = np.iinfo(a.dtype)
        if info.min < 0 and a.min() < 0:
            raise MeasurementError("integer image has negative values")
        top = info.max
        if a.dtype == np.uint16 and a.size:
            peak = int(a.max())
            top = next(m for m in (1023, 4095, 16383, 65535) if peak <= m)
        a = a.astype(np.float64) / top
    elif np.issubdtype(a.dtype, np.floating):
        a = a.astype(np.float64)
        if not np.isfinite(a).all():
            raise MeasurementError("image contains NaN or infinite values")
        if a.size and (a.min() < -ROUND_OFF or a.max() > 1.0 + ROUND_OFF):
            raise MeasurementError(f"float image values must lie in [0, 1], found {a.min():.6g} to {a.max():.6g}")
        a = np.clip(a, 0.0, 1.0)
    else:
        raise MeasurementError(f"unsupported image dtype {a.dtype}")
    gray = a @ _LUMA if rgb else a
    if min(gray.shape) < MIN_SIZE_PX:
        raise MeasurementError(f"image is {gray.shape[1]} x {gray.shape[0]} px; "
                               f"at least {MIN_SIZE_PX} px on each side are needed")
    return np.ascontiguousarray(gray)


def _pil_to_array(im: Image.Image) -> NDArray:
    """Pixel values of a Pillow image as uint8, uint16 or float array without losing bit depth."""
    mode = im.mode
    if mode in ("L", "RGB"):
        return np.asarray(im)
    if mode in ("LA", "RGBA", "RGBX", "CMYK", "YCbCr", "P", "PA", "1", "LAB", "HSV"):
        return np.asarray(im.convert("RGB"))
    if mode.startswith("I;16"):
        return np.asarray(im).astype(np.uint16)
    if mode == "I":
        a = np.asarray(im)
        if a.size and a.min() >= 0 and a.max() <= np.iinfo(np.uint16).max:
            return a.astype(np.uint16)
        raise ValueError("32-bit integer pixel values outside 0..65535 are not supported")
    if mode == "F":
        a = np.asarray(im, dtype=np.float64)
        if a.size and (a.min() < 0.0 or a.max() > 1.0):
            raise ValueError("32-bit float images must hold values in [0, 1]")
        return a
    return np.asarray(im.convert("RGB"))


def image_step(shape: tuple[int, ...]) -> int:
    """The block size measure averages an image of this shape over: 1 up to WORK_MAX_PX a side."""
    return max(1, math.ceil(max(shape[:2]) / WORK_MAX_PX))


def downsample(gray: NDArray[np.float64], step: int) -> NDArray[np.float64]:
    """The mean of each step x step block (a partial last row or column of blocks is dropped)."""
    if step == 1:
        return gray
    h, w = (gray.shape[0] // step) * step, (gray.shape[1] // step) * step
    return np.ascontiguousarray(gray[:h, :w].reshape(h // step, step, w // step, step).mean(axis=(1, 3)))
