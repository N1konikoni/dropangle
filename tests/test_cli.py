"""The command line: argument errors, exit codes, CSV and overlays, end to end on benchmark images."""

from __future__ import annotations

import csv
import os
import shutil
import subprocess
import sys
from dataclasses import replace

import numpy as np
import pytest
from conftest import IMAGES, REPO
from PIL import Image
from test_api import cap_measurement

import dropangle.api as api
import dropangle.cli as cli
from dropangle import LIQUIDS, WATER, Liquid, __version__
from dropangle.cli import main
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
    assert __version__ == "0.2.0"


def test_python_dash_m_runs_the_command_line():
    done = subprocess.run([sys.executable, "-m", "dropangle", "--version"], cwd=REPO, capture_output=True, text=True)
    assert done.returncode == 0 and done.stdout == "dropangle 0.2.0\n"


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
    assert message in _run_error(argv, capsys)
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
        x, y = whole.to_image(getattr(whole, side).contact_xy)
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
    assert lines[2].split()[1:] == ["70.00", "70.00", "70.00"] and lines[3].endswith("failed: touches drop 1")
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
