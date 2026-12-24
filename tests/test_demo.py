"""D1, D3 and D6: the Python side of the demo page gives what the command gives, and the page has a text in both
languages for everything that can come out of it. tools/check_demo.py tests the page itself, in Chrome."""

from __future__ import annotations

import base64
import csv
import io
import json
import re
import sys
import zipfile
from collections import Counter

import numpy as np
import pytest
from conftest import IMAGES, REPO
from PIL import Image, ImageDraw

import dropangle
from dropangle import overlay
from dropangle.cli import main
from dropangle.types import INFORMATIONAL_FLAGS

sys.path.insert(0, str(REPO / "demo"))

import app  # noqa: E402
import build  # noqa: E402

PHOTO = IMAGES / "cfrp-4ul-3.png"
TWO_DROPS = REPO / "docs" / "examples" / "two-drops.png"
SCRIPT = (REPO / "demo" / "page.js").read_text(encoding="utf-8")
LANGUAGES = {"en": SCRIPT[SCRIPT.index("\n  en: {"):SCRIPT.index("\n  zh: {")],
             "zh": SCRIPT[SCRIPT.index("\n  zh: {"):SCRIPT.index("\nconst $ =")]}


def _texts(language: str, group: str) -> dict[str, str]:
    """The texts of a group in page.js, such as reasons: { several: "...", ... }."""
    body = re.search(rf"\b{group}: \{{(.*?)\n? *\}},\n", LANGUAGES[language], flags=re.S)[1]
    return {key: text for key, text in re.findall(r'"?([\w-]+)"?: "((?:[^"\\]|\\.)*)"', body)}


@pytest.mark.parametrize("photo, options", [
    (IMAGES / "al-8ul-2.png", ["--volume-ul", "8"]),
    (PHOTO, ["--scale", "170", "--density-surface-tension", "1100", "60"]),
    (TWO_DROPS, ["--all-drops"]),
    (TWO_DROPS, []),
], ids=lambda v: v.stem if hasattr(v, "stem") else " ".join(v) or "no options")
def test_the_page_gives_what_the_command_gives(photo, options, tmp_path, monkeypatch, capsys):
    result = app.run(photo, options)
    monkeypatch.chdir(photo.parent)
    measured = main(["measure", photo.name, *options]) == 0
    assert capsys.readouterr().out == result["printed"]
    main(["measure", photo.name, *options, "--out", str(tmp_path / "out.csv")])
    with open(tmp_path / "out.csv", newline="", encoding="utf-8") as fh:
        assert fh.read() == result["csv"]

    assert bool(result["drops"]) == measured
    rows = [row for row in csv.DictReader(io.StringIO(result["csv"])) if not row["error"]]
    for drop, row in zip(result["drops"], rows, strict=True):
        assert {*drop["warnings"], *drop["notes"]} == set(filter(None, row["flags"].split(";")))
        assert drop["mean"] == f"{float(row['mean_deg']):.2f}"
        for side in ("left", "right"):
            assert drop[side]["angle"] == f"{float(row[f'{side}_deg']):.2f}"
            assert drop[side]["uncertainty"] == f"{float(row[f'{side}_unc_deg']):.1f}"
            assert drop[side]["contact"] == pytest.approx([float(row[f"{side}_contact_{xy}"]) for xy in "xy"], abs=0.01)
        assert (drop["sizes"] is None) == (row["scale_px_per_mm"] == "nan")
    json.dumps(result, allow_nan=False)


def test_what_the_page_draws_is_what_the_overlay_draws():
    photo, options = IMAGES / "al-8ul-2.png", ["--volume-ul", "8"]
    drop, m = app.run(photo, options)["drops"][0], dropangle.measure(photo, volume_ul=8)
    ax = overlay.plot(m, photo)
    lines = {line.get_gid() or line.get_label().split(",")[0]: line.get_xydata() for line in ax.lines}
    assert np.allclose(drop["outline"], lines["outline"], atol=0.01)
    assert np.allclose(drop["baseline"], lines["baseline"], atol=0.01)
    for side in ("left", "right"):
        assert np.allclose(drop[side]["curve"], lines[f"{side}-extrapolation"][::8], atol=0.01)
        assert np.allclose(drop[side]["fitted"], lines[f"{side}-fit"][::8], atol=0.01)
        assert np.allclose(drop[side]["contact"], lines[f"{side}-contact"][0], atol=0.01)
        assert np.allclose(drop[side]["tangent"], getattr(m, side).tangent_xy)
    (x0, y0), (x1, y1) = drop["crop"]
    assert (x0, x1) == pytest.approx(ax.get_xlim(), abs=0.01) and (y1, y0) == pytest.approx(ax.get_ylim(), abs=0.01)


def test_examples_show_what_their_texts_say():
    found = {name: app.run(IMAGES / photo, [*options])["drops"][0] for name, photo, options in build.SAMPLES}
    assert found["clean"]["warnings"] == found["clean"]["notes"] == [] and found["clean"]["sizes"]
    assert found["edge"]["warnings"] == ["baseline_sides_disagree"]
    assert found["gravity"]["warnings"] == ["left:gravity_uncertain"] and found["gravity"]["sizes"] is None
    photo = next(photo for name, photo, _ in build.SAMPLES if name == "gravity")
    assert app.run(IMAGES / photo, ["--volume-ul", "4"])["drops"][0]["warnings"] == []
    for language in LANGUAGES:
        assert set(_texts(language, "readings")) == set(found)
        assert re.findall(r" 4 | 4，", _texts(language, "readings")["gravity"])


def _photos_that_fail(folder) -> dict[str, tuple[str, list[str]]]:
    """Files that cannot be measured, by the kind of reason the page gives, with the options."""
    photo = Image.open(PHOTO)
    dropangle.overlay.save(dropangle.measure(PHOTO), PHOTO, folder / "saved.png")
    (folder / "text.png").write_text("no picture")
    (folder / "phone.HEIC").write_bytes(b"\0\0\0\x18ftypheic")
    photo.crop((0, 300, 700, 960)).save(folder / "cut.png")
    photo.crop((0, 0, 1280, 300)).save(folder / "empty.png")
    floating = Image.new("L", (400, 300), 230)
    ImageDraw.Draw(floating).ellipse((140, 90, 260, 210), 20)
    floating.save(folder / "floating.png")
    photo.resize((60, 45)).save(folder / "small.png")
    Image.new("L", (300, 200), 200).save(folder / "blank.png")
    Image.fromarray(255 - np.asarray(photo)).save(folder / "light.png")
    Image.open(TWO_DROPS).save(folder / "two.png")
    Image.open(PHOTO).save(folder / "whole.png")
    return {"text.png": ("file", []), "phone.HEIC": ("file", []), "cut.png": ("cut", []), "empty.png": ("nothing", []),
            "floating.png": ("edge", []), "small.png": ("small", []), "blank.png": ("light", []),
            "light.png": ("light", []), "two.png": ("several", []), "saved.png": ("overlay", []),
            "whole.png": ("needle", ["--needle-mm", "0.7"])}


def test_failures_say_why(tmp_path):
    for name, (reason, options) in _photos_that_fail(tmp_path).items():
        result = app.run(tmp_path / name, options)
        assert not result["drops"] and [f["reason"] for f in result["failures"]] == [reason], (name, result["failures"])
        assert result["failures"][0]["message"] and "Traceback" not in result["failures"][0]["message"]
    assert app.run(PHOTO, ["--scale", "2"])["failures"][0]["reason"] == "shape"
    wrong = app.run(PHOTO, ["--volume-ul", "0"])["failures"][0]
    assert wrong["reason"] == "other" and "volume" in wrong["message"]


def test_a_photo_too_large_for_the_memory(monkeypatch):
    def no_memory(*_, **__):
        raise MemoryError("Unable to allocate 3.8 GiB")

    monkeypatch.setattr(dropangle.api, "measure", no_memory)
    assert app.run(PHOTO, [])["failures"][0]["reason"] == "crashed"


def test_every_kind_of_failure_is_a_message_of_the_package():
    source = "".join(path.read_text(encoding="utf-8") for path in sorted((REPO / "dropangle").glob("*.py")))
    source = re.sub(r'"\s*\n\s*f?"', "", source)
    for kind, part in app.REASONS:
        assert part in source, kind


@pytest.mark.parametrize("name, factor", [("水滴.tif", 257), ("twelve bits.png", 16)])
def test_what_browsers_cannot_show_comes_with_a_picture(name, factor, tmp_path):
    gray = np.asarray(Image.open(PHOTO)).astype(np.uint16)
    Image.fromarray(gray * factor).save(tmp_path / name)
    result = app.run(tmp_path / name, [])
    assert result["drops"][0]["source"] == name and result["csv"].startswith("\ufeffsource") != name.isascii()
    assert result["size"] == (1280, 960)
    png = Image.open(io.BytesIO(base64.b64decode(result["preview"].partition(",")[2])))
    assert png.format == "PNG" and np.abs(np.asarray(png).astype(int) - gray).max() <= 1


def test_the_size_is_that_of_the_upright_photo(tmp_path):
    turned = Image.open(PHOTO).transpose(Image.Transpose.ROTATE_90)
    exif = turned.getexif()
    exif[app.ORIENTATION] = 6
    turned.save(tmp_path / "turned.jpg", exif=exif)
    result = app.run(tmp_path / "turned.jpg", [])
    assert result["size"] == (1280, 960) and result["preview"] is None
    (tmp_path / "broken.tif").write_text("no picture")
    broken = app.run(tmp_path / "broken.tif", [])
    assert broken["size"] is broken["preview"] is None


def test_built_site_is_complete(tmp_path):
    build.build(tmp_path)
    page = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert all((tmp_path / name).exists() for name in re.findall(r'(?:src|href)="([\w.]+)"', page))
    with zipfile.ZipFile(tmp_path / "dropangle.zip") as z:
        assert set(z.namelist()) == {"app.py", *(f"dropangle/{p.name}" for p in (REPO / "dropangle").glob("*.py"))}
    data = json.loads((tmp_path / "data.json").read_text(encoding="utf-8"))
    assert data["version"] == dropangle.__version__ and data["liquids"] == list(dropangle.LIQUIDS)
    assert all((tmp_path / "photos" / s["name"]).exists() and s["result"]["drops"] for s in data["samples"])


def test_the_page_explains_everything_in_both_languages():
    keys = [set(re.findall(r'(?:^ {4}|, )(\w+): ["({]', part, flags=re.M)) for part in LANGUAGES.values()]
    used = set(re.findall(r'data-(?:t|label-key)="(\w+)"', (REPO / "demo" / "index.html").read_text(encoding="utf-8")))
    assert keys[1] - keys[0] == {"flags"} and keys[0] <= keys[1] and used <= keys[0]  # data.json has the English flags
    for language in LANGUAGES:
        assert set(_texts(language, "reasons")) == {kind for kind, _ in app.REASONS} | {"other"}
        assert set(_texts(language, "liquids")) == set(dropangle.LIQUIDS)


def test_every_flag_is_explained_in_both_languages():
    english, chinese = build.flag_texts(), _texts("zh", "flags")
    assert english.keys() == chinese.keys() >= INFORMATIONAL_FLAGS
    for flag, text in english.items():
        assert Counter(re.findall(r"\d+(?:\.\d+)?", text)) == Counter(re.findall(r"\d+(?:\.\d+)?", chinese[flag])), flag
