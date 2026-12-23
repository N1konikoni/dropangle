"""The command line: argument errors, exit codes, CSV and overlays, end to end on benchmark images."""

from __future__ import annotations

import csv
import shutil
import subprocess
import sys
from dataclasses import replace

import pytest
from conftest import IMAGES, REPO
from PIL import Image
from test_api import cap_measurement

import dropangle.api as api
import dropangle.cli as cli
from dropangle import LIQUIDS, WATER, Liquid, __version__
from dropangle.cli import main
from dropangle.results import COLUMNS
from dropangle.types import MeasurementError


def _run_error(argv, capsys) -> str:
    with pytest.raises(SystemExit) as exit_info:
        main(argv)
    assert exit_info.value.code == 2
    err = capsys.readouterr().err
    assert err.count("\n") == 1 and "error: " in err
    return err


def test_version(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])
    assert exit_info.value.code == 0
    assert capsys.readouterr().out == f"dropangle {__version__}\n"
    assert __version__ == "0.1.0"


def test_python_dash_m_runs_the_command_line():
    done = subprocess.run([sys.executable, "-m", "dropangle", "--version"], cwd=REPO, capture_output=True, text=True)
    assert done.returncode == 0 and done.stdout == "dropangle 0.1.0\n"


@pytest.fixture
def images(tmp_path):
    """A folder with good.png, bad.png and a text file; measure is stubbed so the bytes do not matter."""
    folder = tmp_path / "images"
    folder.mkdir()
    for name in ["good.png", "bad.png", "notes.txt"]:
        (folder / name).write_bytes(b"input " + name.encode())
    return folder


@pytest.fixture
def stub_measure(monkeypatch):
    m, gray = cap_measurement()
    calls = []

    def fake_measure(path, **kw):
        calls.append(kw)
        if path.name.startswith("bad"):
            raise MeasurementError("no drop found")
        return replace(m, source=path.name, method=kw["method"])

    monkeypatch.setattr(api, "measure", fake_measure)
    monkeypatch.setattr(cli, "read_gray", lambda path: gray)
    return calls


@pytest.mark.parametrize("argv, options", [
    ([], {"method": "auto", "scale_px_per_mm": None, "volume_ul": None, "needle_mm": None}),
    (["--method", "auto", "--volume-ul", "8"], {"method": "auto", "scale_px_per_mm": None, "volume_ul": 8.0,
                                                 "needle_mm": None}),
    (["--needle-mm", "0.51"], {"method": "auto", "scale_px_per_mm": None, "volume_ul": None, "needle_mm": 0.51}),
    (["--method", "circle", "--scale", "140"], {"method": "circle", "scale_px_per_mm": 140.0, "volume_ul": None,
                                                "needle_mm": None}),
])
def test_method_and_scale_options_reach_measure(argv, options, images, capsys, stub_measure):
    assert main(["measure", str(images / "good.png"), *argv]) == 0
    assert stub_measure == [{**options, "liquid": stub_measure[0]["liquid"]}]
    assert capsys.readouterr().out.splitlines()[-1].endswith(f"method {options['method']}")


@pytest.mark.parametrize("argv, liquid", [
    ([], WATER),
    (["--liquid", "diiodomethane"], LIQUIDS["diiodomethane"]),
    (["--density-surface-tension", "1261", "63.4"], Liquid("liquid (1261 kg/m3, 63.4 mN/m)", 1261.0, 0.0634)),
])
def test_liquid_options_reach_measure(argv, liquid, images, stub_measure):
    assert main(["measure", str(images / "good.png"), *argv]) == 0
    assert stub_measure[0]["liquid"] == liquid


@pytest.mark.parametrize("argv, message", [
    ([], "the following arguments are required: COMMAND"),
    (["measure"], "the following arguments are required: PATH"),
    (["count", "x.png"], "invalid choice: 'count'"),
    (["measure", "{images}", "--method", "spline"], "argument --method: invalid choice: 'spline'"),
    (["measure", "{images}", "--scale", "abc"], "argument --scale: invalid float value: 'abc'"),
    (["measure", "{images}", "--scale", "-2"], "the pixel scale must be a positive number"),
    (["measure", "{images}", "--method", "young-laplace"], "young-laplace method needs the pixel scale"),
    (["measure", "{images}", "--volume-ul", "0"], "the drop volume must be a positive number of uL"),
    (["measure", "{images}", "--needle-mm", "-0.5"], "the needle width must be a positive number of mm"),
    (["measure", "{images}", "--scale", "90", "--volume-ul", "8"],
     "argument --volume-ul: not allowed with argument --scale"),
    (["measure", "{images}", "--volume-ul", "8", "--needle-mm", "0.5"],
     "argument --needle-mm: not allowed with argument --volume-ul"),
    (["measure", "{images}", "--liquid", "honey"], "argument --liquid: invalid choice: 'honey'"),
    (["measure", "{images}", "--density-surface-tension", "1000", "0.072"], "surface tension in mN/m (1 to 1000)"),
    (["measure", "{images}", "--density-surface-tension", "1.0", "72"], "density in kg/m3 (100 to 30000)"),
    (["measure", "{images}", "--liquid", "water", "--density-surface-tension", "1000", "72"],
     "argument --density-surface-tension: not allowed with argument --liquid"),
    (["measure", "{images}/missing.png"], "no such file or folder: "),
    (["measure", "{empty}"], "no images found in "),
    (["measure", "{images}", "--out", "{images}/good.png"], "--out must name a CSV file, not an image"),
    (["measure", "{images}", "--out", "{images}/notes.txt/results.csv"], "cannot write "),
    (["measure", "{images}", "--out", "{images}"], "cannot write "),
    (["measure", "{images}", "--overlays", "{images}/notes.txt"], "cannot create the overlay folder"),
])
def test_bad_arguments_exit_2_with_one_line(argv, message, images, capsys, stub_measure):
    (images.parent / "empty").mkdir()
    argv = [a.format(images=images, empty=images.parent / "empty") for a in argv]
    assert message in _run_error(argv, capsys)
    assert (images / "good.png").read_bytes() == b"input good.png"


def test_batch_keeps_going_past_a_bad_image(images, tmp_path, capsys, stub_measure):
    out = tmp_path / "out" / "results.csv"
    assert main(["measure", str(images), "--method", "polynomial", "--out", str(out)]) == 0
    with open(out, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        rows = list(reader)
    assert tuple(reader.fieldnames) == COLUMNS
    assert [(r["source"], r["method"], r["mean_deg"], r["error"]) for r in rows] == [
        ("bad.png", "", "nan", "no drop found"), ("good.png", "polynomial", "70.000000", "")]
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].split() == ["image", "left", "right", "mean", "warnings"]
    assert lines[1] == "bad.png   failed: no drop found"
    assert lines[2].split() == ["good.png", "70.00", "70.00", "70.00"]
    assert lines[3].startswith("1 of 2 images measured, 1 failed; angles in degrees, method polynomial; results in ")


def test_exit_1_when_every_image_fails(images, capsys, stub_measure):
    (images / "bad-2.tif").write_bytes(b"")
    assert main(["measure", str(images / "bad.png"), str(images / "bad-2.tif")]) == 1
    assert capsys.readouterr().out.splitlines()[-1].startswith("0 of 2 images measured, 2 failed")


def test_quiet_prints_only_failures(images, capsys, stub_measure):
    assert main(["measure", str(images), "--quiet"]) == 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "bad.png   failed: no drop found\n"


def test_overlays_never_overwrite_an_input(images, tmp_path, capsys, stub_measure):
    shutil.copy(images / "good.png", images / "good_overlay.png")
    assert main(["measure", str(images / "good.png"), str(images / "good_overlay.png"), "--overlays", str(images)]) == 0
    assert (images / "good_overlay.png").read_bytes() == b"input good.png"
    made = sorted(p.name for p in images.glob("*_overlay*.png") if p.name != "good_overlay.png")
    assert made == ["good_overlay-2.png", "good_overlay_overlay.png"]
    for name in made:
        with Image.open(images / name) as image:
            assert image.format == "PNG"


def test_a_failed_overlay_does_not_stop_the_batch(images, tmp_path, capsys, stub_measure, monkeypatch):
    monkeypatch.setattr(cli, "read_gray", lambda path: (_ for _ in ()).throw(OSError("disk full")))
    assert main(["measure", str(images / "good.png"), "--overlays", str(tmp_path / "ov")]) == 0
    assert "warning: no overlay for good.png: disk full" in capsys.readouterr().err


def test_end_to_end_with_volume_and_needle(tmp_path, capsys):
    out = tmp_path / "results.csv"
    assert main(["measure", str(IMAGES / "cfrp-8ul-4.png"), "--volume-ul", "8", "--out", str(out)]) == 0
    with open(out, newline="", encoding="utf-8") as fh:
        (r,) = list(csv.DictReader(fh))
    assert r["method"] == "young-laplace" and r["error"] == "" and "gravity_unknown" not in r["flags"]
    assert r["scale_source"] == "volume" and 120 < float(r["scale_px_per_mm"]) < 160
    assert float(r["volume_ul"]) == pytest.approx(8.0, rel=1e-6)
    assert 60 < float(r["mean_deg"]) < 100
    assert main(["measure", str(IMAGES / "cfrp-8ul-4.png"), "--needle-mm", "0.5"]) == 1
    assert "failed: no needle found" in capsys.readouterr().out


def test_end_to_end_on_a_folder_of_mixed_formats(tmp_path, capsys):
    folder = tmp_path / "mixed"
    folder.mkdir()
    shutil.copy(IMAGES / "al-4ul-3.png", folder / "a.png")
    with Image.open(IMAGES / "cfrp-8ul-4.png") as image:
        image.save(folder / "b.jpg", quality=95)
        image.save(folder / "c.tif")
    (folder / "d.png").write_bytes(b"not a png")
    out, overlays = tmp_path / "results.csv", tmp_path / "overlays"
    assert main(["measure", str(folder), "--out", str(out), "--overlays", str(overlays)]) == 0
    with open(out, newline="", encoding="utf-8") as fh:
        rows = {r["source"]: r for r in csv.DictReader(fh)}
    assert sorted(rows) == ["a.png", "b.jpg", "c.tif", "d.png"]
    assert rows["d.png"]["error"] and rows["d.png"]["mean_deg"] == "nan"
    for name in ["a.png", "b.jpg", "c.tif"]:
        assert rows[name]["error"] == "" and 20 < float(rows[name]["mean_deg"]) < 120
    assert sorted(p.name for p in overlays.iterdir()) == ["a_overlay.png", "b_overlay.png", "c_overlay.png"]
    assert "3 of 4 images measured, 1 failed" in capsys.readouterr().out


@pytest.mark.parametrize("argv, note", [([], True), (["--volume-ul", "8"], False), (["--method", "circle"], False)])
def test_a_note_says_when_gravity_came_from_the_shape(argv, note, images, capsys, stub_measure):
    assert main(["measure", str(images / "good.png"), *argv]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[-2].startswith("no pixel scale: gravity was fitted") == note


def test_sizes_are_printed_when_a_scale_is_given(capsys):
    assert main(["measure", str(IMAGES / "al-8ul-2.png"), "--volume-ul", "8"]) == 0
    head, line = capsys.readouterr().out.splitlines()[:2]
    assert head.split() == ["image", "left", "right", "mean", "base_mm", "height_mm", "vol_ul", "warnings"]
    assert line.split()[4:7] == ["3.757", "1.319", "8.000"]


def test_files_of_the_same_name_keep_their_folder(tmp_path, capsys):
    for folder in ("a", "b"):
        (tmp_path / folder).mkdir()
        shutil.copy(IMAGES / "al-8ul-2.png", tmp_path / folder / "drop.png")
    out = tmp_path / "r.csv"
    assert main(["measure", str(tmp_path / "a"), str(tmp_path / "b"), "--method", "circle", "--out", str(out)]) == 0
    with out.open(encoding="utf-8") as f:
        sources = [r["source"] for r in csv.DictReader(f)]
    assert sources == [str(tmp_path / "a" / "drop.png"), str(tmp_path / "b" / "drop.png")]
    printed = capsys.readouterr().out
    assert sources[0] in printed and sources[1] in printed
