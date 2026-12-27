"""A result names the file it came from by the SHA-256 of the bytes that were measured, also when the file is replaced
or rewritten while it is read or measured."""

from __future__ import annotations

import csv
import hashlib
import os
from pathlib import Path

import numpy as np
import pytest
from conftest import IMAGES, REPO
from PIL import Image

import dropangle
import dropangle.api as api
import dropangle.imageio as imageio
from dropangle.cli import main
from dropangle.results import row

DROPS = REPO / "docs" / "examples" / "two-drops.png"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def by_measure(path: Path) -> list[dict[str, str]]:
    return [row(dropangle.measure(path, method="circle"))]


def by_measure_drops(path: Path) -> list[dict[str, str]]:
    return [row(m) for m in dropangle.measure_drops(path, method="circle")]


def by_measure_many(path: Path) -> list[dict[str, str]]:
    return [row(m) for m in dropangle.measure_many(path, method="circle")]


def by_command(path: Path) -> list[dict[str, str]]:
    out = path.with_name("out.csv")
    assert main(["measure", str(path), "--method", "circle", "--quiet", "--out", str(out)]) == 0
    with open(out, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def by_command_all_drops(path: Path) -> list[dict[str, str]]:
    out = path.with_name("out.csv")
    assert main(["measure", str(path), "--method", "circle", "--all-drops", "--quiet", "--out", str(out)]) == 0
    with open(out, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


ONE_DROP = (by_measure, by_measure_many, by_command)
SEVERAL_DROPS = (by_measure_drops, by_command_all_drops)


@pytest.fixture(scope="module")
def photos(tmp_path_factory) -> dict[str, tuple[Path, Path]]:
    """Two photos with one drop, and two with two drops."""
    mirrored = tmp_path_factory.mktemp("photos") / "mirrored.png"
    Image.open(DROPS).transpose(Image.Transpose.FLIP_LEFT_RIGHT).save(mirrored)
    return {"one": (IMAGES / "al-12ul-1.png", IMAGES / "al-12ul-2.png"), "several": (DROPS, mirrored)}


def replaced(path: Path, content: bytes) -> None:
    """Another file takes the name, as when a program saves a photo anew."""
    new = path.with_name("next")
    new.write_bytes(content)
    os.replace(new, path)


def rewritten(path: Path, content: bytes) -> None:
    """The same file gets other content."""
    with open(path, "r+b") as fh:
        fh.write(content)
        fh.truncate()


def before_decoding(monkeypatch, swap) -> None:
    """Swap when Pillow opens the picture: too late for a digest taken from the path before."""
    opened = Image.open

    def swap_and_open(*args, **kwargs):
        swap()
        return opened(*args, **kwargs)

    monkeypatch.setattr(Image, "open", swap_and_open)


def after_reading(monkeypatch, swap) -> None:
    """Swap once the pixels are read, before they are measured: too early for a digest taken from the path after."""
    read = api._read

    def read_and_swap(image):
        result = read(image)
        swap()
        return result

    monkeypatch.setattr(api, "_read", read_and_swap)


@pytest.mark.parametrize("change", [replaced, rewritten])
@pytest.mark.parametrize("moment", [before_decoding, after_reading])
@pytest.mark.parametrize("route", [*ONE_DROP, *SEVERAL_DROPS])
def test_the_digest_belongs_to_the_angles(route, moment, change, photos, tmp_path, monkeypatch):
    first, second = photos["one" if route in ONE_DROP else "several"]
    path = tmp_path / "sample.png"
    angles = {}
    for photo in (second, first):
        path.write_bytes(photo.read_bytes())
        angles[sha256(photo)] = [(r["left_deg"], r["right_deg"]) for r in route(path)]
    assert len(set(map(tuple, angles.values()))) == 2, "the two photos give other angles"

    swapped = []

    def swap() -> None:
        if not swapped:
            swapped.append(path)
            change(path, second.read_bytes())

    moment(monkeypatch, swap)
    rows = route(path)
    assert swapped and sha256(path) == sha256(second)
    digest, = {r["image_sha256"] for r in rows}
    assert [(r["left_deg"], r["right_deg"]) for r in rows] == angles[digest]


@pytest.mark.parametrize("name", ["photo.png", "photo.jpg", "photo.bmp", "photo.tif"])
def test_the_digest_is_that_of_the_file(name, tmp_path):
    """Of its bytes as they are, not of the pixels, whatever the format and the camera's orientation."""
    exif = Image.Exif()
    exif[0x0112] = 3
    path = tmp_path / name
    Image.open(IMAGES / "al-8ul-2.png").rotate(180).save(path, exif=exif) if name != "photo.bmp" else (
        Image.open(IMAGES / "al-8ul-2.png").save(path))
    m = dropangle.measure(path, method="circle")
    assert m.image_sha256 == sha256(path) and m.image_size == (1280, 960)
    assert m.mean_deg == pytest.approx(dropangle.measure(IMAGES / "al-8ul-2.png", method="circle").mean_deg, abs=0.3)


def test_a_file_too_large_for_memory_is_read_the_same_way(monkeypatch):
    """Its copy goes to a temporary file."""
    photo = IMAGES / "al-12ul-1.png"
    pixels, digest = imageio.read_photo(photo)
    monkeypatch.setattr(imageio, "COPY_IN_MEMORY", 1000)
    monkeypatch.setattr(imageio.io, "BytesIO", None)
    again, digest_again = imageio.read_photo(photo)
    assert (again == pixels).all() and digest == digest_again == sha256(photo)


def test_all_drops_of_a_photo_share_its_digest_and_an_array_has_none():
    drops = dropangle.measure_drops(DROPS)
    assert len(drops) == 2 and {m.image_sha256 for m in drops} == {sha256(DROPS)}
    pixels = np.asarray(Image.open(DROPS))
    assert {m.image_sha256 for m in dropangle.measure_drops(pixels)} == {None}
    assert dropangle.measure(np.asarray(Image.open(IMAGES / "al-8ul-2.png"))).image_sha256 is None
