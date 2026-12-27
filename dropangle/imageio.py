"""Finding image files, and reading them into gray float arrays."""

from __future__ import annotations

import hashlib
import io
import math
import os
import re
import tempfile
import warnings
from collections.abc import Iterable
from itertools import chain
from pathlib import Path
from typing import BinaryIO, NamedTuple

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageOps, UnidentifiedImageError

from .types import MeasurementError

SUPPORTED_SUFFIXES = (".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff")
HEIF_SUFFIXES = frozenset({".heic", ".heif", ".hif"})
UNREAD_SUFFIXES = HEIF_SUFFIXES | frozenset(
    ".avif .webp .gif .jfif .jpe .jp2 .jxl .dib .pgm .ppm .pnm .tga .psd "
    ".dng .cr2 .cr3 .crw .nef .nrw .arw .sr2 .raf .orf .rw2 .pef .srw .x3f .raw "
    ".mov .mp4 .m4v .avi .wmv .mkv .mpg .mpeg".split())
"""Photos, camera raw files and videos that read_gray does not read, so that a folder's drops may be
in them. Any other file in a folder of photos (a table, a text) is left out without a word."""
OVERLAY_ENTRY = ("dropangle", "overlay")
"""The PNG text entry (keyword, text) of the overlays that overlay.save writes."""
NAMED = 3
"""Found.left_out names this many files or folders of each kind and counts the rest."""
MIN_SIZE_PX = 64
WORK_MAX_PX = 1600
"""Images with a side longer than this are averaged over square pixel blocks before measuring, so
that the drop's size in pixels stays in the range the pixel tolerances were set on (images of 480
to 1280 px). Benchmark images upscaled to 2560 to 5120 px then read within 0.1 degrees of the
originals. Crop around the drop to keep its detail in a very large image."""

COPY_IN_MEMORY = 2**26
"""read_photo copies a file of up to this many bytes (64 MB) into memory and a larger one, such as a TIFF stack
of which it reads the first page, into a temporary file."""
ROUND_OFF = 1e-6
"""Float images may leave [0, 1] by this much: rotating or resizing one leaves values like 1 + 2e-16."""
_LUMA = np.array([0.299, 0.587, 0.114])


class Found(NamedTuple):
    """The images to measure among some files and folders, and what was left out: overlays that dropangle
    saved (is_overlay), photos and videos it does not read (UNREAD_SUFFIXES), and subfolders that hold
    pictures."""

    images: list[Path]
    overlays: list[Path]
    unread: list[Path]
    folders: list[Path]

    def left_out(self) -> str:
        """What was not measured, counted, with a few names of each kind and what to do; "" for nothing."""
        parts = []
        if self.unread:
            suffixes = {p.suffix.lower() for p in self.unread}
            parts.append(f"{_count(self.unread, 'photo or video', 'photos or videos')} in a format dropangle does not "
                         f"read {_names(self.unread)}: {how_to_convert(suffixes)}")
        if self.overlays:
            parts.append(f"{_count(self.overlays, 'overlay picture')} {_names(self.overlays)}")
        if self.folders:
            parts.append(f"{_count(self.folders, 'subfolder')} {_names(self.folders)}: name a folder to measure its "
                         f"images")
        return f"not measured: {'; '.join(parts)}" if parts else ""


def _count(items: list[Path], one: str, more: str | None = None) -> str:
    return f"1 {one}" if len(items) == 1 else f"{len(items)} {more or one + 's'}"


def _names(items: list[Path]) -> str:
    return f"({', '.join(p.name for p in items[:NAMED])}{', ...' if len(items) > NAMED else ''})"


def how_to_convert(suffixes: Iterable[str]) -> str:
    """What to do with photos of these file types, which read_gray does not read."""
    macos = " (on macOS: sips -s format jpeg photo.heic --out photo.jpg)" if HEIF_SUFFIXES & set(suffixes) else ""
    return f"save as JPEG or PNG first{macos}"


def read_folder(folder: str | os.PathLike[str]) -> Found:
    """What a folder holds, sorted by name. Hidden files are left out, and so are a photo or video beside
    an image of the same name (a HEIC and the JPEG made from it, a camera's raw file and JPEG), and
    subfolders without pictures, such as a folder of overlays. Raises OSError for a folder that
    cannot be read."""
    images, overlays, unread, folders = [], [], [], []
    for path in sorted(Path(folder).iterdir()):
        suffix = path.suffix.lower()
        if path.name.startswith("."):
            continue
        if path.is_dir():
            if _holds_pictures(path):
                folders.append(path)
        elif suffix in SUPPORTED_SUFFIXES and path.is_file():
            (overlays if is_overlay(path) else images).append(path)
        elif suffix in UNREAD_SUFFIXES:
            unread.append(path)
    read = {p.stem.casefold() for p in images}
    return Found(images, overlays, [p for p in unread if p.stem.casefold() not in read], folders)


def _holds_pictures(folder: Path) -> bool:
    """Whether a folder holds a picture that is not an overlay, or a further folder, or cannot be read."""
    try:
        return any(p.is_dir() or p.suffix.lower() in UNREAD_SUFFIXES
                   or p.suffix.lower() in SUPPORTED_SUFFIXES and not is_overlay(p)
                   for p in folder.iterdir() if not p.name.startswith("."))
    except OSError:
        return True


def find_images(paths: Iterable[str | os.PathLike[str]]) -> Found:
    """The images among the paths of a command, in order: files as given, except overlays that dropangle
    saved, which a wildcard (photos/*.png) names too, and for each folder those of read_folder.

    Raises ValueError, saying what to do where possible, for a path that does not exist, a folder that
    cannot be read, and when no image is left.
    """
    paths = [Path(p) for p in paths]
    parts = []
    for path in paths:
        try:
            if path.is_dir():
                parts.append(read_folder(path))
            elif path.exists():
                parts.append(Found([], [path], [], []) if is_overlay(path) else Found([path], [], [], []))
            else:
                wildcard = "; name the folder to measure all its images" if set("*?") & set(str(path)) else ""
                raise ValueError(f"no such file or folder: {path}{wildcard}")
        except OSError as exc:
            raise ValueError(f"cannot read {path}: {exc.strerror or exc}") from None
    found = Found(*(list(chain(*kind)) for kind in zip(*parts, strict=True)))
    named = {path.resolve() for path in paths}
    found = found._replace(folders=[folder for folder in found.folders if folder.resolve() not in named])
    if not found.images:
        what = "; ".join(filter(None, (f"no images found in {', '.join(map(str, paths))}", found.left_out())))
        raise ValueError(what)
    return found


def is_overlay(path: Path) -> bool:
    """Whether a file is an overlay and not a photo to measure: it has OVERLAY_ENTRY, or both the name that
    dropangle gives (NAME_overlay.png, NAME_overlay-2.png) and matplotlib's own entry, as the overlays of
    dropangle 0.2 and those saved with plot(...).figure.savefig have. No camera writes that entry, so a
    photo that happens to have such a name is none."""
    entries = _png_entries(path)
    named = re.fullmatch(r".+_overlay(-\d+)?", path.stem) is not None
    return _has_entry(entries) or named and str(entries.get("Software", "")).startswith("Matplotlib")


def has_overlay_entry(path: Path) -> bool:
    """Whether overlay.save wrote the file, so that an overlay may replace it."""
    return _has_entry(_png_entries(path))


def _has_entry(entries: dict) -> bool:
    keyword, text = OVERLAY_ENTRY
    return entries.get(keyword) == text


def _png_entries(path: Path) -> dict:
    """The entries of a PNG file, from its head alone; none for any other file."""
    if path.suffix.lower() != ".png":
        return {}
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            with Image.open(path, formats=["PNG"]) as im:
                return im.info
    except Exception:
        return {}


def read_gray(path: str | os.PathLike[str]) -> NDArray[np.float64]:
    """Read an image file as a 2-D float array in [0, 1].

    PNG, JPEG, BMP and TIFF, 8 or 16 bit, gray or colour (converted with ITU-R 601 luma weights),
    an alpha channel is ignored. A camera's EXIF orientation is applied. 16-bit files holding
    10, 12 or 14-bit data are scaled by that depth's maximum. Raises MeasurementError naming the
    file for a missing, unreadable or unsupported file, or an image smaller than MIN_SIZE_PX on
    either side.
    """
    return read_photo(path)[0]


def read_photo(path: str | os.PathLike[str]) -> tuple[NDArray[np.float64], str]:
    """read_gray, with the SHA-256 of the bytes that the pixels were decoded from.

    The file is read once, into a copy of its own, and both come from that copy. A file that is replaced or
    rewritten in the meantime therefore never gives the pixels of one photo with the digest of another.
    """
    path = Path(path)
    if not path.is_file():
        raise MeasurementError(f"{path}: file not found")
    if path.suffix.lower() not in SUPPORTED_SUFFIXES:
        raise MeasurementError(f"{path}: unsupported file type {path.suffix or '(none)'!r}; "
                               f"use one of {', '.join(SUPPORTED_SUFFIXES)}")
    try:
        copy, digest = _copy(path)
        with copy, Image.open(copy) as im:
            im.seek(0)
            if im.format == "TIFF":  # loading turns it upright, and Pillow before 10.1 would then turn it once more
                im.load()
            else:
                im = ImageOps.exif_transpose(im)
            array = _pil_to_array(im)
    except UnidentifiedImageError:  # its message names the copy
        raise MeasurementError(f"{path}: cannot read the image (cannot identify image file {str(path)!r})") from None
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
        raise MeasurementError(f"{path}: cannot read the image ({exc})") from None
    try:
        return as_gray(array), digest
    except MeasurementError as exc:
        raise MeasurementError(f"{path}: {exc}") from None


def _copy(path: Path) -> tuple[BinaryIO, str]:
    """A copy of the file as it is read now, from its start, and the SHA-256 of that copy."""
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        copy = io.BytesIO() if os.fstat(fh.fileno()).st_size <= COPY_IN_MEMORY else tempfile.TemporaryFile()
        while chunk := fh.read(2**20):
            digest.update(chunk)
            copy.write(chunk)
    copy.seek(0)
    return copy, digest.hexdigest()


def page_count(path: Path) -> int:
    """How many pages a TIFF file has, of which read_gray reads the first; 1 for any other file."""
    if path.suffix.lower() not in (".tif", ".tiff"):
        return 1
    try:
        with Image.open(path) as im:
            return getattr(im, "n_frames", 1)
    except Exception:
        return 1


def as_gray(image: NDArray) -> NDArray[np.float64]:
    """Bring a caller's array to the same form as read_gray: 2-D float in [0, 1].

    Accepts 2-D gray or 3-D (H, W, 3|4) colour arrays of any integer or float dtype; integer
    images are divided by their dtype's maximum (for 16-bit data whose values stay below 1024,
    4096 or 16384, by that 10, 12 or 14-bit maximum; data of a signed or wider type that fits in 8 to 16 bits,
    as computing with an image gives, by the maximum of so many bits), float images must already lie in [0, 1], up to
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
        if a.dtype.itemsize > 1:
            peak = int(a.max()) if a.size else 0
            depths = (1023, 4095, 16383) if a.dtype == np.uint16 else (255, 1023, 4095, 16383, 65535)
            top = min(next((m for m in depths if peak <= m), info.max), info.max)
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
