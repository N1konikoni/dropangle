"""The command line: argument errors, exit codes, CSV and overlays, end to end on benchmark images."""

from __future__ import annotations

import contextlib
import csv
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import tomllib
from concurrent.futures.process import BrokenProcessPool
from dataclasses import replace

import numpy as np
import pytest
from conftest import IMAGES, REPO
from matplotlib.figure import Figure
from PIL import Image
from test_api import cap_measurement

import dropangle.api as api
import dropangle.cli as cli
from dropangle import LIQUIDS, WATER, Liquid, __version__
from dropangle.cli import main
from dropangle.imageio import is_overlay
from dropangle.overrides import COLUMNS as OVERRIDE_COLUMNS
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
    assert __version__ == "1.1.0"


def test_every_file_gives_the_same_version():
    """PyPI takes it from pyproject.toml, Zenodo from CITATION.cff, and neither lets a release be replaced."""
    project = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    citation = re.search(r'^version: "(.+)"$', (REPO / "CITATION.cff").read_text(encoding="utf-8"), flags=re.M)
    changes = re.search(r"^## (.+)$", (REPO / "CHANGELOG.md").read_text(encoding="utf-8"), flags=re.M)
    assert project["version"] == citation[1] == changes[1] == __version__


def test_the_package_help_names_functions_that_exist():
    import dropangle.sfe

    named = set(re.findall(r"dropangle\.((?:sfe\.)?\w+)", dropangle.__doc__)) - {"sfe"}
    assert {"measure", "measure_drops", "measure_many", "write_csv", "plot", "sfe.surface_energy"} <= named
    for name in named:
        owner = dropangle.sfe if name.startswith("sfe.") else dropangle
        assert hasattr(owner, name.removeprefix("sfe.")), name


def test_python_dash_m_runs_the_command_line():
    done = subprocess.run([sys.executable, "-m", "dropangle", "--version"], cwd=REPO, capture_output=True, text=True)
    assert done.returncode == 0 and done.stdout == "dropangle 1.1.0\n"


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
    assert stub_measure == [{**options, "liquid": stub_measure[0]["liquid"], "roi": None, "baseline": None}]
    liquid = ", for water (name another with --liquid)" if options["method"] == "auto" else ""
    assert capsys.readouterr().out.splitlines()[-1].endswith(f"method {options['method']}{liquid}")


@pytest.mark.parametrize("argv, liquid", [
    ([], WATER),
    (["--liquid", "diiodomethane"], LIQUIDS["diiodomethane"]),
    (["--density-surface-tension", "1261", "63.4"], Liquid("liquid (1261 kg/m3, 63.4 mN/m)", 1261.0, 0.0634)),
])
def test_liquid_options_reach_measure(argv, liquid, images, stub_measure):
    assert main(["measure", str(images / "good.png"), *argv]) == 0
    assert stub_measure[0]["liquid"] == liquid


@pytest.mark.parametrize("argv, message", [
    (["--"], "the following arguments are required: COMMAND"),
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
    (["measure", "{images}", "--out", "{images}/r.XLSX"], "r.XLSX; name it "),
    (["measure", "{images}", "--out", "{images}/r.pdf"], "--out must name a CSV file, not a .pdf file"),
    (["measure", "{images}", "--out", "{images}/r.heic"], "--out must name a CSV file, not an image"),
    (["measure", "{images}", "--out", "{images}/notes.txt/results.csv"], "cannot write "),
    (["measure", "{images}", "--jobs", "0"], "argument --jobs: must be a whole number from 1 to 61, got '0'"),
    (["measure", "{images}", "--jobs", "-2"], "argument --jobs: must be a whole number from 1 to 61, got '-2'"),
    (["measure", "{images}", "--jobs", "62"], "argument --jobs: must be a whole number from 1 to 61, got '62'"),
    (["measure", "{images}", "--jobs", "2.5"], "argument --jobs: must be a whole number from 1 to 61, got '2.5'"),
    (["measure", "{images}", "--jobs", "all"], "argument --jobs: must be a whole number from 1 to 61, got 'all'"),
    (["measure", "{images}/*.tif"], "*.tif; name the folder to measure all its images"),
    (["measure", "{images}", "--out", "{images}"], "cannot write "),
    (["measure", "{images}", "--overlays", "{images}/notes.txt"], "cannot create the overlay folder"),
    (["measure", "{images}", "--roi", "0", "0", "100"], "argument --roi: expected 4 arguments"),
    (["measure", "{images}", "--roi", "0", "0", "100.5", "100"], "argument --roi: invalid int value: '100.5'"),
    (["measure", "{images}", "--roi", "0", "0", "10", "100"], "the region of interest (0, 0, 10, 100) is 10 x 100 px"),
    (["measure", "{images}", "--roi", "-5", "0", "100", "100"], "starts outside the image"),
    (["measure", "{images}", "--baseline", "0", "300", "x", "300"], "argument --baseline: invalid float value: 'x'"),
    (["measure", "{images}", "--baseline", "0", "300", "6", "300"], "are 6.0 px apart"),
    (["measure", "{images}", "--baseline", "0", "300", "100", "200"], "is tilted 45.0 degrees"),
    (["measure", "{images}", "--overrides", "{images}/none.csv"], "cannot read the overrides file "),
    (["measure", "{images}", "--overrides", "{images}/notes.txt"], "notes.txt, line 1: the header must name"),
    (["measure", "{images}", "--overrides", "{images}/bad.csv"], "bad.csv, line 3: roi_x1 must be an integer"),
    (["measure", "{images}", "{other}", "--overrides", "{images}/good.csv"],
     "the override row good.png matches 2 different images"),
])
def test_bad_arguments_exit_2_with_one_line(argv, message, images, capsys, stub_measure):
    (images.parent / "empty").mkdir()
    other = images.parent / "other"
    other.mkdir()
    (other / "good.png").write_bytes(b"")
    header = "image,roi_x0,roi_y0,roi_x1,roi_y1,baseline_xa,baseline_ya,baseline_xb,baseline_yb"
    (images / "bad.csv").write_text(f"{header}\ngood.png,0,0,100,100,,,,\nbad.png,0,0,1e3,100,,,,\n")
    (images / "good.csv").write_text(f"{header}\ngood.png,0,0,100,100,,,,\n")
    argv = [a.format(images=images, empty=images.parent / "empty", other=other) for a in argv]
    assert message.format(images=images) in _run_error(argv, capsys)
    assert (images / "good.png").read_bytes() == b"input good.png"
    assert stub_measure == []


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
    assert lines[0].split() == ["image", "left", "unc", "right", "unc", "mean", "warnings"]
    assert lines[1] == "bad.png   failed: no drop found"
    assert lines[2].split() == ["good.png", "70.00", "0.3", "70.00", "0.3", "70.00"]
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
    captured = capsys.readouterr()
    assert "warning: no overlay for good.png: disk full" in captured.err
    assert "overlays in" not in captured.out


def test_the_summary_counts_the_overlays_when_some_failed(images, tmp_path, capsys, stub_measure, monkeypatch):
    read = cli.read_gray
    (images / "good-2.png").write_bytes(b"")

    def some(path):
        if path.name == "good.png":
            raise OSError("disk full")
        return read(path)

    monkeypatch.setattr(cli, "read_gray", some)
    assert main(["measure", str(images), "--overlays", str(tmp_path / "ov")]) == 0
    assert capsys.readouterr().out.splitlines()[-1].endswith(f"; 1 of 2 overlays in {tmp_path / 'ov'}")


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
    assert head.split() == ["image", "left", "unc", "right", "unc", "mean", "base_mm", "height_mm", "vol_ul",
                            "warnings"]
    assert line.split()[1:] == ["77.15", "0.8", "77.94", "0.6", "77.54", "3.757", "1.319", "8.000"]


@pytest.mark.parametrize("argv, liquid", [
    (["--liquid", "diiodomethane"], ", for diiodomethane (20 C)"),
    (["--liquid", "water"], ", for water (20 C)"),
    (["--density-surface-tension", "1190", "81"], ", for liquid (1190 kg/m3, 81 mN/m)"),
    (["--liquid", "diiodomethane", "--method", "circle"], ""),
])
def test_the_summary_names_the_liquid_the_angles_are_for(argv, liquid, images, capsys, stub_measure):
    assert main(["measure", str(images / "good.png"), *argv]) == 0
    assert capsys.readouterr().out.splitlines()[-1].partition("; angles in degrees, method ")[2].partition(",")[2] == \
        liquid.removeprefix(",")


def test_no_arguments_print_the_help(capsys):
    assert main([]) == 2
    assert capsys.readouterr().out.startswith("usage: dropangle")


def test_a_folder_in_place_of_the_command_is_told_the_command(images, capsys, monkeypatch):
    monkeypatch.chdir(images.parent)
    assert _run_error(["images"], capsys) == \
        "dropangle: error: images is no command; to measure it: dropangle measure images\n"


@pytest.mark.parametrize("content, kept", [
    (b"day,sample\n1,a\n", True), (b"\xef\xbb\xbfday;sample\n", True), (b"", False),
    (b"source,method,left_deg\n", False), (b"\xef\xbb\xbfsource,method,liquid\n", False)])
def test_out_replaces_results_but_no_other_file(content, kept, images, capsys, stub_measure):
    out = images.parent / "notes.csv"
    out.write_bytes(content)
    argv = ["measure", str(images / "good.png"), "--out", str(out)]
    if kept:
        assert _run_error(argv, capsys).endswith("which holds no dropangle results; name another file\n")
        assert out.read_bytes() == content
    else:
        assert main(argv) == 0 and out.read_bytes().startswith(b"source,method,liquid,")


def test_an_overlay_of_an_earlier_run_is_named_when_its_image_fails_now(images, capsys, stub_measure, monkeypatch):
    ov = images.parent / "ov"
    argv = ["measure", str(images / "good.png"), "--overlays", str(ov)]
    assert main(argv) == 0 and capsys.readouterr().err == ""
    monkeypatch.setattr(api, "measure", lambda path, **kw: (_ for _ in ()).throw(MeasurementError("no drop found")))
    assert main(argv) == 1
    assert capsys.readouterr().err == (f"dropangle: note: {ov} still holds overlays of an earlier run for images that "
                                       "failed in this one: good_overlay.png\n")
    assert (ov / "good_overlay.png").exists()


def test_overlays_of_names_that_differ_only_in_case_are_kept_apart(tmp_path, stub_measure):
    """On most disks of macOS and Windows, Drop_overlay.png and drop_overlay.png are one file."""
    for name in ("Drop.png", "drop.jpg"):
        (tmp_path / name).write_bytes(b"")
    ov = tmp_path / "ov"
    assert main(["measure", str(tmp_path / "Drop.png"), str(tmp_path / "drop.jpg"), "--overlays", str(ov)]) == 0
    assert sorted(p.name.casefold() for p in ov.iterdir()) == ["drop_overlay-2.png", "drop_overlay.png"]


def test_a_figure_of_the_users_own_is_never_replaced(images, stub_measure):
    """It has the name of an overlay and matplotlib's entry, as an annotated plot(...) saved by hand has."""
    ov = images.parent / "ov"
    ov.mkdir()
    Figure().savefig(ov / "good_overlay.png")
    before = (ov / "good_overlay.png").read_bytes()
    assert main(["measure", str(images / "good.png"), "--overlays", str(ov)]) == 0
    assert (ov / "good_overlay.png").read_bytes() == before and is_overlay(ov / "good_overlay-2.png")
    assert main(["measure", str(images / "good.png"), "--overlays", str(ov)]) == 0
    assert len(list(ov.iterdir())) == 2, "its own overlay is replaced"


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


def test_roi_baseline_and_overrides_reach_measure(images, tmp_path, capsys, stub_measure, monkeypatch):
    overrides = tmp_path / "overrides.csv"
    overrides.write_text("image,roi_x0,roi_y0,roi_x1,roi_y1,baseline_xa,baseline_ya,baseline_xb,baseline_yb\n"
                         f"{images / 'bad.png'},5,6,105,206,,,,\n", encoding="utf-8")
    argv = ["measure", str(images), "--roi", "1", "2", "301", "402", "--baseline", "0", "300.5", "640", "290",
            "--overrides", str(overrides)]
    assert main(argv) == 0
    line = ((0.0, 300.5), (640.0, 290.0))
    assert [(c["roi"], c["baseline"]) for c in stub_measure] == [((5, 6, 105, 206), line), ((1, 2, 301, 402), line)]
    assert capsys.readouterr().out.splitlines()[-1].startswith("1 of 2 images measured")


@pytest.mark.parametrize("quiet", [[], ["--quiet"]])
def test_rows_that_match_no_image_are_named_in_a_note(quiet, images, tmp_path, capsys, stub_measure):
    overrides = tmp_path / "overrides.csv"
    head = ",".join(OVERRIDE_COLUMNS)
    rows = f"{head}\ngood.png,5,6,105,206,,,,\n"
    overrides.write_text(rows, encoding="utf-8")
    argv = ["measure", str(images / "good.png"), "--overrides", str(overrides), *quiet]
    assert main(argv) == 0 and capsys.readouterr().err == ""
    overrides.write_text(f"{rows}typo.png,,,,,,,,\nold/good.png,,,,,,,,\n", encoding="utf-8")
    assert main(argv) == 0
    assert stub_measure[-1]["roi"] == (5, 6, 105, 206)
    moved = (tmp_path / "old" / "good.png").resolve()
    assert capsys.readouterr().err == (f"dropangle: note: no image of this run matches 2 rows of {overrides}: "
                                       f"typo.png, {moved}\n")


@pytest.mark.skipif(os.name == "nt", reason="Windows ignores letter case in file names")
def test_the_note_says_when_only_the_letter_case_differs(images, tmp_path, capsys, stub_measure):
    overrides = tmp_path / "overrides.csv"
    overrides.write_text(f"{','.join(OVERRIDE_COLUMNS)}\nGood.PNG,5,6,105,206,,,,\n", encoding="utf-8")
    assert main(["measure", str(images), "--overrides", str(overrides)]) == 0
    assert capsys.readouterr().err == (f"dropangle: note: no image of this run matches 1 row of {overrides}: "
                                       f"Good.PNG (only the letter case differs from {images / 'good.png'})\n")


@pytest.mark.parametrize("out", ["overrides.csv", "images/../overrides.csv", "link.csv", "images/notes.txt"])
def test_out_never_overwrites_a_file_the_run_reads(out, images, tmp_path, capsys, stub_measure, monkeypatch):
    monkeypatch.chdir(tmp_path)
    overrides = tmp_path / "overrides.csv"
    overrides.write_text(f"{','.join(OVERRIDE_COLUMNS)}\ngood.png,5,6,105,206,,,,\n", encoding="utf-8")
    if out == "link.csv":
        try:
            (tmp_path / out).symlink_to(overrides)
        except OSError:
            pytest.skip("this user may not make links")
    before = {p: p.read_bytes() for p in (overrides, images / "notes.txt")}
    argv = ["measure", str(images / "good.png"), str(images / "notes.txt"), "--overrides", str(overrides), "--out", out]
    assert "--out would overwrite " in _run_error(argv, capsys)
    assert {p: p.read_bytes() for p in before} == before and stub_measure == []


def test_picked_rows_are_found_from_any_folder(images, tmp_path, capsys, stub_measure, monkeypatch):
    from dropangle.overrides import write_override

    monkeypatch.chdir(tmp_path)
    write_override("overrides.csv", "images/good.png", roi=(5, 6, 105, 206))
    for folder, argv in ((tmp_path, ["images/good.png", "--overrides", "overrides.csv"]),
                         (images, ["good.png", "--overrides", "../overrides.csv"])):
        monkeypatch.chdir(folder)
        assert main(["measure", *argv]) == 0
        assert stub_measure[-1]["roi"] == (5, 6, 105, 206) and capsys.readouterr().err == ""


def test_end_to_end_with_a_region_and_a_given_baseline(tmp_path, capsys):
    from dropangle import measure

    name = "cfrp-8ul-5.png"
    whole = measure(IMAGES / name, method="circle")
    x0, y0, x1, y1 = whole.silhouette.bbox
    roi = [x0 - 80, y0 - 80, x1 + 81, y1 + 81]
    ends = whole.baseline.to_image(np.array([[-250.0, 0.0], [250.0, 0.0]]))
    out, overlays = tmp_path / "r.csv", tmp_path / "ov"
    argv = ["measure", str(IMAGES / name), "--method", "circle", "--roi", *map(str, roi), "--baseline",
            *(f"{v!r}" for v in ends.ravel().tolist()), "--out", str(out), "--overlays", str(overlays)]
    assert main(argv) == 0
    with out.open(encoding="utf-8") as fh:
        (r,) = list(csv.DictReader(fh))
    assert r["error"] == "" and "baseline_given" in r["flags"] and r["baseline_residual_px"] == "nan"
    for side in ("left", "right"):
        x, y = getattr(whole, side).contact_xy
        assert float(r[f"{side}_contact_x"]) == pytest.approx(x, abs=0.1)
        assert float(r[f"{side}_contact_y"]) == pytest.approx(y, abs=0.1)
        assert float(r[f"{side}_deg"]) == pytest.approx(getattr(whole, side).angle_deg, abs=0.05)
    assert "baseline_given" not in capsys.readouterr().out
    with Image.open(overlays / "cfrp-8ul-5_overlay.png") as image:
        assert image.format == "PNG"


def test_all_drops_lists_each_drop(images, tmp_path, capsys, monkeypatch):
    m, gray = cap_measurement()
    calls = []

    def fake_drops(path, **kw):
        calls.append(kw)
        if path.name.startswith("bad"):
            raise MeasurementError("no drop found")
        return [replace(m, source=f"{path.name}#1", drop_index=1), api.Failure(f"{path.name}#2", "touches drop 1")]

    monkeypatch.setattr(api, "measure_drops", fake_drops)
    monkeypatch.setattr(cli, "read_gray", lambda path: gray)
    out, overlays = tmp_path / "r.csv", tmp_path / "ov"
    argv = ["measure", str(images), "--all-drops", "--method", "circle", "--out", str(out), "--overlays", str(overlays)]
    assert main(argv) == 0
    lines = capsys.readouterr().out.splitlines()
    assert [line.split()[0] for line in lines[1:4]] == ["bad.png", "good.png#1", "good.png#2"]
    assert lines[2].split()[1:] == ["70.00", "0.3", "70.00", "0.3", "70.00"]
    assert lines[3].endswith("failed: touches drop 1")
    assert lines[-1].startswith("1 of 3 drops measured in 2 images, 2 failed")
    with open(out, newline="", encoding="utf-8") as fh:
        assert [r["source"] for r in csv.DictReader(fh)] == ["bad.png", "good.png#1", "good.png#2"]
    assert [p.name for p in overlays.iterdir()] == ["good_drop1_overlay.png"]
    assert [c["method"] for c in calls] == ["circle", "circle"]


def test_end_to_end_with_all_drops(tmp_path, capsys):
    from test_drops import caps

    image = tmp_path / "two.png"
    Image.fromarray((caps(130.0, 500.0) * 255).astype(np.uint8)).save(image)
    assert main(["measure", str(image), "--method", "circle"]) == 1
    assert "failed: found 2 drops on the substrate" in capsys.readouterr().out
    out, overlays = tmp_path / "r.csv", tmp_path / "ov"
    assert main(["measure", str(image), "--method", "circle", "--all-drops", "--out", str(out),
                 "--overlays", str(overlays)]) == 0
    printed = capsys.readouterr().out.splitlines()
    assert [line.split()[0] for line in printed[1:3]] == ["two.png#1", "two.png#2"]
    with out.open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert [r["source"] for r in rows] == ["two.png#1", "two.png#2"]
    assert [round(float(r["left_contact_x"])) for r in rows] == [50, 420]
    assert sorted(p.name for p in overlays.iterdir()) == ["two_drop1_overlay.png", "two_drop2_overlay.png"]


def test_sfe_prints_a_table(capsys):
    assert main(["sfe", "water=110", "diiodomethane=78"]) == 0
    out = capsys.readouterr().out
    assert "water" in out and "diiodomethane" in out and "total" in out


def test_sfe_with_a_bad_angle_exits_2_with_one_line(capsys):
    assert main(["sfe", "water=abc", "diiodomethane=78"]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and captured.err.count("\n") == 1 and "error: " in captured.err


def test_pick_help_does_not_load_matplotlib():
    code = ("import sys\nfrom dropangle.cli import main\ntry:\n    main(['pick', '--help'])\n"
            "except SystemExit as exc:\n    assert exc.code == 0\nassert 'matplotlib' not in sys.modules\n")
    done = subprocess.run([sys.executable, "-c", code], cwd=REPO, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert "usage: dropangle pick" in done.stdout and "--overrides" in done.stdout


NOT_ROOT = pytest.mark.skipif(os.name == "nt" or getattr(os, "geteuid", lambda: 1)() == 0,
                              reason="folder permissions do not hold this user back")


def _picture(path, gray):
    Image.fromarray((np.clip(gray, 0.0, 1.0) * 255).astype(np.uint8)).save(path)
    return path


def test_jobs_change_nothing_but_the_time(tmp_path, capsys, monkeypatch):
    photos = tmp_path / "photos"
    photos.mkdir()
    for name in ("cfrp-8ul-4.png", "al-4ul-3.png", "al-8ul-2.png"):
        shutil.copy(IMAGES / name, photos / name)
    _picture(photos / "blank.png", np.full((200, 300), 0.5))
    printed = []
    for jobs in ([], ["--jobs", "3"]):
        folder = tmp_path / f"run{len(jobs)}"
        folder.mkdir()
        monkeypatch.chdir(folder)
        assert main(["measure", "../photos", "--method", "circle", "--out", "r.csv", "--overlays", "ov", *jobs]) == 0
        printed.append(capsys.readouterr())
    assert printed[0] == printed[1] and "3 of 4 images measured, 1 failed" in printed[0].out
    one, three = tmp_path / "run0", tmp_path / "run2"
    assert (one / "r.csv").read_bytes() == (three / "r.csv").read_bytes()
    names = sorted(p.name for p in (one / "ov").iterdir())
    assert names == sorted(p.name for p in (three / "ov").iterdir())
    assert names == ["al-4ul-3_overlay.png", "al-8ul-2_overlay.png", "cfrp-8ul-4_overlay.png"]
    for name in names:
        assert (one / "ov" / name).read_bytes() == (three / "ov" / name).read_bytes()


@pytest.mark.parametrize("argv, workers", [([], 1), (["--jobs", "1"], 1), (["--jobs", "7"], 7)])
def test_jobs_reach_measure_many(argv, workers, images, capsys, monkeypatch, stub_measure):
    asked = []
    measure_many = cli.measure_many
    monkeypatch.setattr(cli, "measure_many", lambda paths, *, workers, **options:
                        asked.append(workers) or measure_many(paths, **options))
    assert main(["measure", str(images), *argv]) == 0
    assert asked == [workers] and capsys.readouterr().out.splitlines()[-1].startswith("1 of 2 images measured")


def test_a_second_run_over_a_folder_leaves_out_its_overlays(images, capsys, stub_measure):
    argv = ["measure", str(images), "--overlays", str(images)]
    assert main(argv) == 0
    first = capsys.readouterr()
    assert first.err == ""
    made = (images / "good_overlay.png").stat().st_mtime_ns
    assert main(argv) == 0
    second = capsys.readouterr()
    assert second.out == first.out
    assert second.err == "dropangle: note: not measured: 1 overlay picture (good_overlay.png)\n"
    assert sorted(p.name for p in images.iterdir()) == ["bad.png", "good.png", "good_overlay.png", "notes.txt"]
    assert (images / "good_overlay.png").stat().st_mtime_ns > made, "the new overlay takes the place of the old one"


def test_further_pages_of_a_tiff_are_named(tmp_path, capsys, stub_measure):
    pages = [Image.new("L", (80, 80), 200)] * 3
    pages[0].save(tmp_path / "stack.tif", save_all=True, append_images=pages[1:])
    pages[0].save(tmp_path / "one.tif")
    main(["measure", str(tmp_path)])
    assert capsys.readouterr().err == ("dropangle: note: only the first page of a TIFF file is measured: stack.tif "
                                       "(3 pages); to measure another page, save it as a file of its own\n")


def test_overlays_named_by_a_wildcard_are_left_out_too(images, capsys, stub_measure):
    assert main(["measure", str(images), "--overlays", str(images)]) == 0
    capsys.readouterr()
    assert main(["measure", *(str(p) for p in sorted(images.glob("*.png")))]) == 0
    captured = capsys.readouterr()
    assert captured.out.splitlines()[-1].startswith("1 of 2 images measured, 1 failed")
    assert captured.err == "dropangle: note: not measured: 1 overlay picture (good_overlay.png)\n"
    message = _run_error(["measure", str(images / "good_overlay.png")], capsys)
    assert message == (f"dropangle: error: no images found in {images / 'good_overlay.png'}; not measured: 1 overlay "
                       f"picture (good_overlay.png)\n")


def test_overlays_never_overwrite_a_file_of_another_kind(images, capsys, stub_measure):
    (images / "good_overlay.png").write_bytes(b"a photo outside this run")
    for _ in range(2):
        assert main(["measure", str(images / "good.png"), "--overlays", str(images)]) == 0
    assert (images / "good_overlay.png").read_bytes() == b"a photo outside this run"
    assert sorted(p.name for p in images.glob("*overlay*")) == ["good_overlay-2.png", "good_overlay.png"]


@pytest.mark.parametrize("quiet", [[], ["--quiet"]])
def test_a_note_counts_what_a_folder_holds_besides_images(quiet, images, capsys, stub_measure):
    for name in ("a.HEIC", "b.heic", "c.webp", "d.nef", "r.csv", ".DS_Store", "Thumbs.db"):
        (images / name).write_bytes(b"")
    (images / "day 2").mkdir()
    (images / "day 2" / "e.jpg").write_bytes(b"")
    assert main(["measure", str(images), *quiet]) == 0
    notes = [line for line in capsys.readouterr().err.splitlines() if "note" in line]
    assert notes == ["dropangle: note: not measured: 4 photos or videos in a format dropangle does not read (a.HEIC, "
                     "b.heic, c.webp, ...): save as JPEG or PNG first (on macOS: sips -s format jpeg photo.heic --out "
                     "photo.jpg); 1 subfolder (day 2): name a folder to measure its images"]


def test_a_folder_of_heic_photos_says_how_to_convert_them(tmp_path, capsys):
    folder = tmp_path / "phone"
    folder.mkdir()
    for k in range(5):
        (folder / f"IMG_{k}.HEIC").write_bytes(b"")
    assert _run_error(["measure", str(folder)], capsys) == (
        f"dropangle: error: no images found in {folder}; not measured: 5 photos or videos in a format dropangle does "
        f"not read (IMG_0.HEIC, IMG_1.HEIC, IMG_2.HEIC, ...): save as JPEG or PNG first (on macOS: sips -s format jpeg "
        f"photo.heic --out photo.jpg)\n")


@NOT_ROOT
def test_folders_without_permission_exit_2_with_one_line(images, tmp_path, capsys, stub_measure):
    images.chmod(0o000)
    try:
        assert _run_error(["measure", str(images)], capsys) == (
            f"dropangle: error: cannot read {images}: Permission denied\n")
        assert str(images / "good.png") in _run_error(["measure", str(images / "good.png")], capsys)
        images.chmod(0o555)
        assert _run_error(["measure", str(images), "--overlays", str(images)], capsys) == (
            f"dropangle: error: cannot write in the overlay folder {images}: Permission denied\n")
        assert stub_measure == []
    finally:
        images.chmod(0o755)


BY_MOUSE = ("--roi and --baseline hold for every image; dropangle pick IMAGE picks them for one with the mouse, and "
            "--overrides overrides.csv then uses them")


def _hints(capsys) -> list[str]:
    return [line for line in capsys.readouterr().out.splitlines() if line.startswith("what can help: ")]


def _shelf(gray):
    """The picture with a dark band across it above the drop, which passes for the substrate."""
    gray = gray.copy()
    gray[150:200] = 0.05
    return gray


@pytest.mark.parametrize("kind, named, way", [
    ("several drops", "for several drops, --all-drops (each of them) or --roi (one)", ["--all-drops"]),
    ("several drops", "for several drops, --all-drops (each of them) or --roi (one)",
     ["--roi", "0", "100", "315", "480"]),
    ("no edge", "for no substrate edge, --baseline (the line under the drop)",
     ["--baseline", "20", "330", "620", "330"]),
    ("no drop", "for no drop found where the photo shows one, --roi around it with substrate on both sides",
     ["--roi", "100", "210", "560", "470"]),
    ("cut drop", "for a drop cut by the frame, a new photo, or --roi around a whole drop beside it",
     ["--roi", "300", "60", "640", "480"]),
])
def test_the_hint_names_an_option_that_helps(kind, named, way, tmp_path, capsys):
    from test_drops import caps
    from test_silhouette import BACKGROUND, beside_a_cut_drop

    gray = {"several drops": lambda: caps(130.0, 500.0), "no drop": lambda: _shelf(caps(320.0)),
            "no edge": lambda: np.where(np.arange(480)[:, None] < 330, caps(320.0), BACKGROUND),
            "cut drop": lambda: beside_a_cut_drop(200.0, 40.0)}[kind]()
    argv = ["measure", str(_picture(tmp_path / "a.png", gray)), "--method", "circle"]
    assert main(argv) == 1
    assert _hints(capsys) == [f"what can help: {named}; {BY_MOUSE}"]
    assert main([*argv, *way]) == 0
    assert _hints(capsys) == []


def test_one_hint_closes_a_batch(images, capsys, monkeypatch):
    def fail(path, **options):
        raise MeasurementError(messages[path.name])

    several = "found 2 drops on the substrate (at x = 1, x = 9)"
    messages = {"a.png": several, "b.png": several, "c.png": "no substrate edge found: the edge columns are too few",
                "bad.png": "no drop found: the image has too little contrast", "good.png": "no needle found"}
    monkeypatch.setattr(api, "measure", fail)
    for name in ("a.png", "b.png", "c.png"):
        (images / name).write_bytes(b"")
    assert main(["measure", str(images)]) == 1
    assert _hints(capsys) == ["what can help: for several drops, --all-drops (each of them) or --roi (one); for no "
                              f"substrate edge, --baseline (the line under the drop); {BY_MOUSE}"]
    assert main(["measure", str(images), "--quiet"]) == 1
    captured = capsys.readouterr()
    assert captured.out == "" and "what can help" not in captured.err
    assert main(["measure", str(images / "bad.png"), str(images / "good.png")]) == 1
    assert _hints(capsys) == [], "no option helps with these"


@pytest.mark.parametrize("option, hint", [
    (["--scale", "13"], "for no drop shape at --scale 13, check that value (pixels per mm) or leave it out"),
    (["--volume-ul", "8000"],
     "for no drop shape at --volume-ul 8000, check that value (microlitres per drop) or leave it out"),
])
def test_a_mistyped_scale_is_named(option, hint, capsys):
    argv = ["measure", str(IMAGES / "al-8ul-2.png")]
    assert main([*argv, *option]) == 1
    assert _hints(capsys) == [f"what can help: {hint}"]


def test_photos_of_another_format_named_one_by_one(tmp_path, capsys):
    for name in ("a.HEIC", "b.heic", "renamed.jpg", "notes.txt"):
        (tmp_path / name).write_bytes(b"\0\0\0\x24ftypheic")
    paths = [str(tmp_path / name) for name in ("a.HEIC", "b.heic", "renamed.jpg", "notes.txt")]
    assert main(["measure", *paths[:3]]) == 1
    assert _hints(capsys) == ["what can help: for photos in another format, which renaming does not change, save as "
                              "JPEG or PNG first (on macOS: sips -s format jpeg photo.heic --out photo.jpg)"]
    assert main(["measure", paths[3]]) == 1
    assert _hints(capsys) == []


@pytest.mark.parametrize("quiet", [False, True])
def test_ctrl_c_keeps_the_rows_and_says_how_far_it_came(quiet, images, tmp_path, capsys, monkeypatch, stub_measure):
    stubbed = api.measure

    def interrupted(path, **options):
        if path.name == "l.png":
            raise KeyboardInterrupt
        return stubbed(path, **options)

    monkeypatch.setattr(api, "measure", interrupted)
    for name in ("l.png", "m.png"):
        (images / name).write_bytes(b"")
    out = tmp_path / "r.csv"
    before = signal.getsignal(signal.SIGINT)
    assert main(["measure", str(images), "--out", str(out), *(["--quiet"] if quiet else [])]) == 130
    assert signal.getsignal(signal.SIGINT) is before
    captured = capsys.readouterr()
    last = (captured.err if quiet else captured.out).splitlines()[-1]
    assert last == (f"stopped by Ctrl-C: 1 of 4 images measured, 1 failed, 2 not reached; angles in degrees, method "
                    f"auto, for water (name another with --liquid); results in {out}")
    assert (captured.out if quiet else captured.err) == ""
    with out.open(encoding="utf-8") as fh:
        assert [r["source"] for r in csv.DictReader(fh)] == ["bad.png", "good.png"]


@pytest.mark.parametrize("drops, summary", [
    ([], "stopped by Ctrl-C: 1 of 3 images measured, 2 not reached; "),
    (["--all-drops"], "stopped by Ctrl-C: 1 of 1 drops measured in 1 of 3 images (the last perhaps in part), 2 not "
                      "reached; "),
])
def test_ctrl_c_while_an_overlay_is_drawn_finishes_that_result(drops, summary, tmp_path, capsys, monkeypatch,
                                                               stub_measure):
    m, gray = cap_measurement()
    for name in ("a.png", "b.png", "c.png"):
        (tmp_path / name).write_bytes(b"")

    def pressed(path):
        signal.raise_signal(signal.SIGINT)
        signal.raise_signal(signal.SIGINT)
        return gray

    monkeypatch.setattr(cli, "read_gray", pressed)
    monkeypatch.setattr(api, "measure_drops", lambda path, **options: [replace(m, drop_index=k) for k in (1, 2)])
    out, overlays = tmp_path / "r.csv", tmp_path / "ov"
    assert main(["measure", str(tmp_path), "--out", str(out), "--overlays", str(overlays), *drops]) == 130
    captured = capsys.readouterr()
    lines = captured.out.splitlines()
    assert captured.err == "" and lines[1].startswith("a.png") and lines[-1].startswith(summary)
    assert lines[-1].endswith(f"; results in {out}; overlays in {overlays}")
    with out.open(encoding="utf-8") as fh:
        assert len(list(csv.DictReader(fh))) == 1 == len(list(overlays.iterdir()))


def test_ctrl_c_outside_measuring_leaves_no_traceback(monkeypatch, capsys):
    def interrupted(args):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "run_pick", interrupted)
    assert main(["pick", "a.png"]) == 130
    assert capsys.readouterr().err == "dropangle: stopped by Ctrl-C\n"


def _end(run: subprocess.Popen) -> None:
    """End a run that does not end by itself, so that the test fails instead of waiting for it. With
    PYTHONFAULTHANDLER set, SIGABRT has it write to stderr where each of its threads is."""
    os.kill(run.pid, signal.SIGABRT)
    time.sleep(1)
    with contextlib.suppress(OSError):
        os.killpg(run.pid, signal.SIGKILL)


@pytest.mark.skipif(os.name == "nt", reason="needs the process groups of POSIX")
@pytest.mark.parametrize("jobs, lines", [(1, 3), (2, 3), (3, 3), (2, 1), (3, 1)])
def test_ctrl_c_in_a_terminal_ends_every_process_in_order(jobs, lines, tmp_path):
    """A terminal sends Ctrl-C to all processes of the command, here after some lines of output, and again and
    again, as an impatient user does. With one line, the header, the worker processes are still starting."""
    out = tmp_path / "r.csv"
    argv = ["measure", str(IMAGES), "--method", "circle", "--out", str(out), "--jobs", str(jobs)]
    err = tmp_path / "err.txt"  # a file, as communicate loses what readline has buffered of one of two pipes
    with err.open("w") as fh, subprocess.Popen([sys.executable, "-m", "dropangle", *argv], cwd=REPO, text=True,
                                               stdout=subprocess.PIPE, stderr=fh, start_new_session=True,
                                               env={**os.environ, "PYTHONFAULTHANDLER": "1"}) as run:
        too_long = threading.Timer(120, _end, [run])
        too_long.daemon = True
        too_long.start()
        seen = [run.stdout.readline() for _ in range(lines)]
        for _ in range(5):
            with contextlib.suppress(OSError):
                os.killpg(run.pid, signal.SIGINT)
            time.sleep(0.15)
        rest = run.stdout.read()
        too_long.cancel()
    assert run.returncode == 130 and err.read_text() == "", err.read_text()
    table = [line for line in [*seen, *rest.splitlines()] if line.startswith(("al-", "cfrp-"))]
    with out.open(encoding="utf-8") as fh:
        measured = len(list(csv.DictReader(fh)))
    assert measured in (len(table), len(table) + 1) and lines - 1 <= measured < 48
    assert rest.splitlines()[-1].startswith(f"stopped by Ctrl-C: {measured} of 48 images measured, "
                                            f"{48 - measured} not reached; ")


@pytest.mark.skipif(os.name == "nt", reason="os.kill sends no Ctrl-C there")
def test_ctrl_c_again_while_the_program_ends_changes_nothing(tmp_path):
    """The second Ctrl-C arrives after the summary, once the run no longer watches for it."""
    script = """
import os, signal, sys, time
from dropangle import cli

def measure_many(paths, **options):
    os.kill(os.getpid(), signal.SIGINT)
    time.sleep(60)
    yield

def leave(self, *args, leave=cli._CtrlC.__exit__):
    leave(self, *args)
    os.kill(os.getpid(), signal.SIGINT)

cli.measure_many = measure_many
cli._CtrlC.__exit__ = leave
sys.exit(cli.main())
"""
    done = subprocess.run([sys.executable, "-c", script, "measure", str(IMAGES)], cwd=REPO, capture_output=True,
                          text=True, timeout=60)
    assert (done.returncode, done.stderr) == (130, "")
    assert done.stdout.splitlines()[-1].startswith("stopped by Ctrl-C: 0 of 48 images measured, 48 not reached; ")


def test_a_worker_process_that_dies_ends_the_run_in_order(images, tmp_path, capsys, monkeypatch):
    m, _ = cap_measurement()

    def results(paths, **options):
        yield replace(m, source="bad.png")
        raise BrokenProcessPool

    monkeypatch.setattr(cli, "measure_many", results)
    assert main(["measure", str(images)]) == 1
    assert capsys.readouterr().out.splitlines()[-1].startswith(
        "stopped because a process of --jobs died, perhaps for lack of memory (try fewer): 1 of 2 images measured, 1 "
        "not reached; ")


def test_out_may_have_any_text_suffix_or_none(images, tmp_path, stub_measure):
    for name in ("r.txt", "r.dat", "r", "r.v2"):
        assert main(["measure", str(images), "--out", str(tmp_path / name)]) == 0
        assert (tmp_path / name).read_text(encoding="utf-8").startswith("source,")


def test_names_that_the_output_cannot_encode_are_escaped(tmp_path):
    shutil.copy(IMAGES / "al-8ul-2.png", tmp_path / "水滴.png")
    argv = [sys.executable, "-m", "dropangle", "measure", str(tmp_path / "水滴.png"), "--method", "circle"]
    done = subprocess.run(argv, cwd=REPO, capture_output=True, env={**os.environ, "PYTHONIOENCODING": "cp1252"})
    assert done.returncode == 0 and done.stderr == b""
    assert rb"\u6c34\u6ef4.png" in done.stdout and b"1 of 1 images measured" in done.stdout


def test_the_csv_marks_its_encoding_for_excel_when_a_name_needs_it(images, tmp_path, stub_measure):
    out = tmp_path / "results.csv"
    assert cli.main(["measure", str(images), "--out", str(out)]) == 0 and out.read_bytes().startswith(b"source,")
    (images / "水滴1.png").write_bytes(b"")
    assert cli.main(["measure", str(images), "--out", str(out)]) == 0
    assert out.read_bytes().startswith(b"\xef\xbb\xbfsource,") and "水滴1.png" in out.read_text(encoding="utf-8-sig")


def test_chinese_names_keep_the_table_in_line(images, capsys, stub_measure):
    (images / "水滴1.png").write_bytes(b"")
    assert main(["measure", str(images)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[1:4] == ["bad.png    failed: no drop found", "good.png     70.00   0.3    70.00   0.3    70.00",
                          "水滴1.png    70.00   0.3    70.00   0.3    70.00"]
