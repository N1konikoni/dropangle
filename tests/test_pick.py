"""dropangle pick: the session driven in pixel coordinates, the window driven with matplotlib events
on an Agg canvas, and the command line."""

from __future__ import annotations

import argparse
import csv
import math
import os
import subprocess
import sys
from pathlib import Path

import matplotlib
import numpy as np
import pytest
from conftest import IMAGES, REPO
from matplotlib.backend_bases import CloseEvent, KeyEvent, MouseButton, MouseEvent
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from PIL import Image

from dropangle.api import measure, measure_many
from dropangle.imageio import MIN_SIZE_PX
from dropangle.overrides import COLUMNS, Override, read_overrides, write_override
from dropangle.pick import KEYS, PickSession, PickWindow, add_pick_command, run_pick
from dropangle.types import Measurement

WIDTH, HEIGHT = 160, 120
DROP = IMAGES / "al-12ul-1.png"


def _image(path: Path, width: int = WIDTH, height: int = HEIGHT) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    gray = np.tile(np.linspace(30, 220, width), (height, 1)).astype(np.uint8)
    Image.fromarray(gray).save(path)
    return path


def _rows(table: Path) -> dict[str, Override]:
    """The rows of an overrides file under their image cells as written."""
    with open(table, newline="", encoding="utf-8") as fh:
        cells = [r[0] for r in csv.reader(fh)][1:]
    return dict(zip(cells, read_overrides(table).values(), strict=True))


@pytest.fixture
def images(tmp_path) -> list[Path]:
    return [_image(tmp_path / "img" / name) for name in ("a.png", "b.png", "c.png")]


@pytest.fixture
def table(tmp_path) -> Path:
    return tmp_path / "overrides.csv"


def _window(session: PickSession) -> PickWindow:
    figure = Figure(figsize=(8.0, 6.0), dpi=100)
    FigureCanvasAgg(figure)
    return PickWindow(session, figure)


def _mouse(ax, kind: str, xy: tuple[float, float], button: MouseButton = MouseButton.LEFT) -> None:
    """Send a mouse event at data point xy of ax, on the nearest whole display pixel (as a screen
    sends them); at the 3.9 display pixels per image pixel of _window that is within 0.13 px."""
    canvas = ax.figure.canvas
    x, y = ax.transData.transform(xy)
    canvas.callbacks.process(kind, MouseEvent(kind, canvas, round(x), round(y), button))


def _drag(ax, start: tuple[float, float], end: tuple[float, float]) -> None:
    _mouse(ax, "button_press_event", start)
    _mouse(ax, "motion_notify_event", ((start[0] + end[0]) / 2, (start[1] + end[1]) / 2))
    _mouse(ax, "button_release_event", end)


def _click(ax, xy: tuple[float, float], button: MouseButton = MouseButton.LEFT) -> None:
    _mouse(ax, "button_press_event", xy, button)
    _mouse(ax, "button_release_event", xy, button)


def _key(figure, key: str) -> None:
    figure.canvas.callbacks.process("key_press_event", KeyEvent("key_press_event", figure.canvas, key))


def _keymaps() -> dict[str, list[str]]:
    return {name: list(keys) for name, keys in matplotlib.rcParams.items() if name.startswith("keymap.")}


def _args(*argv) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="dropangle")
    add_pick_command(parser.add_subparsers(dest="command"))
    return parser.parse_args(["pick", *map(str, argv)])


def test_drag_two_clicks_and_enter_write_the_row(images, table, capsys):
    s = PickSession(images, table)
    assert (s.name, s.roi, s.points, s.loaded) == ("a.png", None, [], None)
    s.drag(10.2, 20.7, 150.4, 100.1)
    s.click(15, 90.04)
    s.click(145.26, 88)
    assert s.baseline == ((15.0, 90.0), (145.3, 88.0))
    assert s.key("enter")
    lines = table.read_text(encoding="utf-8").splitlines()
    assert lines == [",".join(COLUMNS), "img/a.png,10,21,151,101,15.0,90.0,145.3,88.0"]
    assert _rows(table) == {"img/a.png": Override(roi=(10, 21, 151, 101),
                                                  baseline=((15.0, 90.0), (145.3, 88.0)))}
    assert (s.index, s.name, s.roi, s.points) == (1, "b.png", None, [])
    assert capsys.readouterr().out == "a.png: saved region 10 21 151 101, baseline (15.0, 90.0) to (145.3, 88.0)\n"
    assert s.key("n") and s.key("n")
    assert s.done and s.outcomes == {0: "saved", 1: "unchanged", 2: "unchanged"}
    assert list(_rows(table)) == ["img/a.png"]


def test_the_existing_row_is_shown_and_replaced_alone(images, table):
    write_override(table, table.parent / "z.png", roi=(0, 0, 100, 100))
    write_override(table, images[0], roi=(5, 6, 105, 106), baseline=((1.25, 100.0), (150.0, 101.5)))
    write_override(table, table.parent / "other" / "b.png", baseline=((0.0, 50.0), (100.0, 50.0)))
    s = PickSession(images[:1], table)
    assert s.loaded == Override(roi=(5, 6, 105, 106), baseline=((1.25, 100.0), (150.0, 101.5)))
    assert (s.roi, s.points) == ((5, 6, 105, 106), [(1.25, 100.0), (150.0, 101.5)])
    s.drag(20, 10, 120, 110)
    assert s.key("enter") and s.done
    rows = _rows(table)
    assert list(rows) == ["./z.png", "img/a.png", "other/b.png"]
    assert rows["img/a.png"] == Override(roi=(20, 10, 121, 111), baseline=((1.25, 100.0), (150.0, 101.5)))
    assert rows["./z.png"] == Override(roi=(0, 0, 100, 100))
    assert rows["other/b.png"] == Override(baseline=((0.0, 50.0), (100.0, 50.0)))


def test_r_clears_and_enter_then_empties_the_row(images, table):
    write_override(table, images[0], roi=(5, 6, 105, 106), baseline=((1.0, 100.0), (150.0, 101.0)))
    s = PickSession(images[:2], table)
    assert s.key("r")
    assert (s.roi, s.points, s.baseline) == (None, [], None)
    assert s.key("enter")
    assert _rows(table) == {"img/a.png": Override()}
    s.drag(10, 10, 100, 100)
    s.click(20, 50)
    assert s.key("r") and (s.roi, s.points) == (None, [])
    assert s.key("enter") and s.done
    assert _rows(table) == {"img/a.png": Override()}


def test_s_skips_without_writing(images, table, capsys):
    s = PickSession(images, table)
    s.drag(10, 10, 100, 100)
    s.click(20, 50)
    s.click(120, 50)
    assert s.key("s")
    assert not table.exists()
    assert (s.index, s.name, s.roi, s.points) == (1, "b.png", None, [])
    assert capsys.readouterr().out == "a.png: skipped\n"


def test_q_stops_and_writes_nothing_more(images, table):
    s = PickSession(images, table)
    s.drag(10, 10, 100, 100)
    assert s.key("enter")
    s.drag(20, 20, 110, 110)
    assert s.key("q") and s.done
    assert not s.key("enter")
    assert _rows(table) == {"img/a.png": Override(roi=(10, 10, 101, 101))}
    assert s.summary() == f"1 row written to {table}, 2 not done"


def test_other_keys_are_left_alone(images, table):
    s = PickSession(images, table)
    assert not s.key("x") and not s.key(None) and not s.key("N")
    assert (s.index, s.done) == (0, False)


@pytest.mark.parametrize("corners", [(10.2, 20.7, 150.4, 100.1), (150.4, 100.1, 10.2, 20.7), (150.4, 20.7, 10.2, 100.1),
                                     (10.2, 100.1, 150.4, 20.7)])
def test_a_rectangle_dragged_from_any_corner_gives_the_same_region(images, table, corners):
    s = PickSession(images, table)
    s.drag(*corners)
    assert s.roi == (10, 21, 151, 101)


@pytest.mark.parametrize("corners, roi", [
    ((10.2, 20.7, 150.4, 100.1), (10, 21, 151, 101)),
    ((9.5, 19.5, 149.5, 99.5), (10, 20, 150, 100)),
    ((10.0, 20.0, 150.0, 100.0), (10, 20, 151, 101)),
    ((0.0, 0.0, MIN_SIZE_PX - 1.0, MIN_SIZE_PX - 1.0), (0, 0, MIN_SIZE_PX, MIN_SIZE_PX)),
    ((-30.0, -5.0, 400.0, 300.0), (0, 0, WIDTH, HEIGHT)),
])
def test_the_region_is_the_whole_pixels_the_rectangle_covers(images, table, corners, roi):
    s = PickSession(images, table)
    s.drag(*corners)
    assert s.roi == roi and all(type(v) is int for v in s.roi)
    xa, ya, xb, yb = (min(max(v, -0.5), limit - 0.5) for v, limit in zip(corners, (WIDTH, HEIGHT) * 2, strict=True))
    x0, y0, x1, y1 = roi
    assert x0 - 0.5 <= xa < x0 + 0.5 and y0 - 0.5 <= ya < y0 + 0.5
    assert x1 - 1.5 < xb <= x1 - 0.5 and y1 - 1.5 < yb <= y1 - 0.5


def test_a_region_too_small_is_refused(images, table):
    s = PickSession(images, table)
    s.drag(10, 10, 100, 100)
    s.drag(10, 10, 10 + MIN_SIZE_PX - 2, 100)
    assert s.roi == (10, 10, 101, 101)
    assert s.note_is_error and f"at least {MIN_SIZE_PX} px" in s.note
    s.drag(200, 200, 300, 300)
    assert s.roi == (10, 10, 101, 101) and s.note_is_error


@pytest.mark.parametrize("xy", [(-0.6, 50.0), (WIDTH - 0.4, 50.0), (50.0, -0.51), (50.0, HEIGHT - 0.49),
                                (-100.0, -100.0)])
def test_clicks_outside_the_image_are_ignored(images, table, xy):
    s = PickSession(images, table)
    s.click(*xy)
    assert s.points == []
    s.click(-0.5, HEIGHT - 0.5)
    assert s.points == [(-0.5, HEIGHT - 0.5)]


def test_a_second_point_too_close_or_too_steep_is_not_taken(images, table):
    s = PickSession(images, table)
    s.click(20, 90)
    s.click(25, 90)
    assert s.points == [(20.0, 90.0)] and s.note_is_error and "apart" in s.note
    s.click(40, 20)
    assert s.points == [(20.0, 90.0)] and "tilted" in s.note
    s.click(140, 89)
    assert s.baseline == ((20.0, 90.0), (140.0, 89.0)) and not s.note_is_error
    s.click(30, 80)
    assert s.points == [(30.0, 80.0)] and s.baseline is None


def test_enter_and_m_wait_for_the_second_point(images, table):
    s = PickSession(images, table)
    s.click(20, 90)
    for key in ("enter", "m"):
        assert s.key(key)
        assert (s.index, s.result) == (0, None) and s.note_is_error and "second baseline point" in s.note
    assert not table.exists()


def test_a_saved_region_that_does_not_fit_the_image_is_reported(images, table):
    write_override(table, images[0], roi=(0, 0, 400, 300))
    s = PickSession(images, table)
    assert s.roi == (0, 0, 400, 300) and s.note_is_error and "does not fit" in s.note
    assert s.key("enter") and s.index == 0
    s.drag(0, 0, 100, 100)
    assert s.key("enter") and s.index == 1
    assert _rows(table)["img/a.png"] == Override(roi=(0, 0, 101, 101))


def test_unreadable_images_are_passed_over(tmp_path, images, table, capsys):
    bad = tmp_path / "img" / "bad.png"
    bad.write_bytes(b"not a png")
    s = PickSession([bad, images[0]], table)
    assert (s.index, s.name, s.outcomes) == (1, "a.png", {0: "unreadable"})
    assert "bad.png: cannot read the image" in capsys.readouterr().err
    assert s.key("s") and s.summary() == f"no rows written to {table}, 1 skipped, 1 unreadable"
    assert PickSession([bad], table).done


def test_images_with_the_same_name_are_named_by_path(tmp_path, table):
    first, second = _image(tmp_path / "x" / "a.png"), _image(tmp_path / "y" / "a.png")
    s = PickSession([first, second], table)
    assert s.name == str(first)
    s.drag(0, 0, 100, 100)
    assert s.key("enter") and s.name == str(second)
    s.drag(10, 10, 110, 110)
    assert s.key("enter")
    assert _rows(table) == {"x/a.png": Override(roi=(0, 0, 101, 101)), "y/a.png": Override(roi=(10, 10, 111, 111))}


def test_a_later_run_on_an_image_of_the_same_name_keeps_the_first_row(tmp_path, monkeypatch):
    for folder in ("s1", "s2"):
        _image(tmp_path / folder / "1.png")
    monkeypatch.chdir(tmp_path)
    s = PickSession(["s1/1.png"])
    s.drag(0, 0, 100, 100)
    assert s.key("enter")
    s = PickSession(["s2/1.png"])
    assert (s.loaded, s.roi, s.by_name, s.note) == (None, None, False, "")
    s.drag(10, 10, 110, 110)
    assert s.key("enter")
    first, second = Override(roi=(0, 0, 101, 101)), Override(roi=(10, 10, 111, 111))
    assert _rows(tmp_path / "overrides.csv") == {"s1/1.png": first, "s2/1.png": second}
    monkeypatch.chdir(tmp_path / "s2")
    assert PickSession(["../s1/1.png"], "../overrides.csv").loaded == first
    assert PickSession(["1.png"], "../overrides.csv").loaded == second


def test_a_name_row_is_shown_as_one_and_left_alone(tmp_path, images, table):
    table.write_text(",".join(COLUMNS) + "\na.png,0,0,100,100,,,,\n", encoding="utf-8")
    s = PickSession(images[:1], table)
    w = _window(s)
    assert s.by_name and s.roi == (0, 0, 100, 100) and not s.note_is_error
    assert s.note.startswith("values from the row a.png of overrides.csv, which matches any image of that name")
    assert s.note in w.status.get_text() and "row loaded from overrides.csv by file name" in w.title.get_text()
    assert s.key("enter")
    by_name = Override(roi=(0, 0, 100, 100))
    assert _rows(table) == {"a.png": by_name, "img/a.png": by_name}
    s = PickSession(images[:1], table)
    assert not s.by_name and s.note == "" and "by file name" not in _window(s).title.get_text()
    s.drag(2, 2, 102, 102)
    assert s.key("enter")
    assert _rows(table) == {"a.png": by_name, "img/a.png": Override(roi=(2, 2, 103, 103))}


def test_a_name_with_a_leading_space_is_saved_and_found(tmp_path, table):
    image = _image(tmp_path / " a.png")
    s = PickSession([image], table)
    s.drag(0, 0, 100, 100)
    assert s.key("enter")
    assert list(_rows(table)) == ["./ a.png"]
    assert PickSession([image], table).roi == (0, 0, 101, 101)


def test_a_file_that_cannot_be_written_keeps_the_image_open(images, table):
    write_override(table, images[1], roi=(0, 0, 100, 100))
    table.chmod(0o444)
    if os.access(table, os.W_OK):
        pytest.skip("this user may write read-only files")
    try:
        s = PickSession(images, table)
        s.drag(0, 0, 100, 100)
        assert s.key("enter") and s.index == 0
        assert s.note_is_error and s.note.startswith(f"cannot write {table}: ")
    finally:
        table.chmod(0o644)
    assert list(_rows(table)) == ["img/b.png"]


def test_m_measures_with_the_region_and_baseline(table):
    s = PickSession([DROP], table)
    s.drag(300, 300, 1259, 799)
    assert s.key("m")
    assert isinstance(s.result, Measurement) and s.result.roi == (300, 300, 1260, 800)
    assert s.note.startswith("measured: left ") and "mean" in s.note and not s.note_is_error
    s.click(350, 646)
    assert s.result is None
    s.click(1200, 640)
    assert s.key("m")
    assert "baseline_given" in s.result.flags
    assert s.key("r") and s.result is None
    s.drag(300, 200, 999, 799)
    assert s.key("m")
    assert s.result is None and s.note_is_error and s.note.startswith("measure failed: no complete drop")
    assert not table.exists()


def test_measure_reads_the_picked_row_back(table):
    s = PickSession([DROP], table)
    s.drag(300, 300, 1259, 799)
    s.click(350, 646)
    s.click(1200, 640)
    picked = (s.roi, s.baseline)
    assert s.key("enter")
    (result,) = measure_many([DROP], overrides=table)
    assert isinstance(result, Measurement) and result.roi == picked[0] and "baseline_given" in result.flags
    direct = measure(DROP, roi=picked[0], baseline=picked[1])
    assert (result.left.angle_deg, result.right.angle_deg) == (direct.left.angle_deg, direct.right.angle_deg)


def test_window_drag_two_clicks_and_enter_write_the_row(images, table):
    s = PickSession(images, table)
    w = _window(s)
    _drag(w.ax, (10, 20), (150, 100))
    _click(w.ax, (20, 90))
    _click(w.ax, (140, 88))
    assert s.roi == (10, 20, 151, 101)
    assert np.asarray(s.baseline) == pytest.approx(np.array([[20, 90], [140, 88]]), abs=0.2)
    assert w._roi.get_visible() and w._roi.get_bbox().bounds == (9.5, 19.5, 141, 81)
    assert np.asarray(w._marks.get_xdata()) == pytest.approx([20, 140], abs=0.2)
    assert np.asarray(w._line.get_xdata()).tolist() == [-0.5, WIDTH - 0.5]
    picked = Override(roi=s.roi, baseline=s.baseline)
    _key(w.figure, "enter")
    assert _rows(table) == {"img/a.png": picked}
    assert s.name == "b.png" and w.title.get_text().startswith("b.png    image 2 of 3, 160 x 120 px")
    assert not w._roi.get_visible() and len(w._marks.get_xdata()) == 0


def test_window_drag_from_bottom_right_to_top_left(images, table):
    s = PickSession(images, table)
    w = _window(s)
    _drag(w.ax, (150, 100), (10, 20))
    assert s.roi == (10, 20, 151, 101)
    assert not w._drag.get_visible()


def test_window_ignores_clicks_outside_the_image_and_while_zooming(images, table):
    s = PickSession(images, table)
    w = _window(s)
    w.ax.set_xlim(-60, WIDTH + 60)
    w.ax.set_ylim(HEIGHT + 60, -60)
    w.figure.canvas.draw()
    for xy in ((-30, 50), (50, HEIGHT + 30), (WIDTH + 30, -30)):
        _click(w.ax, xy)
    _click(w.ax, (50, 60), MouseButton.RIGHT)
    w.figure.canvas.widgetlock(w)
    _click(w.ax, (50, 60))
    _drag(w.ax, (10, 10), (100, 100))
    w.figure.canvas.widgetlock.release(w)
    assert (s.points, s.roi) == ([], None)
    _click(w.ax, (50, 60))
    assert s.points == [pytest.approx((50, 60), abs=0.3)]
    _drag(w.ax, (-40, -40), (100, 100))
    assert s.roi == (0, 0, 101, 101)


def test_window_shows_the_loaded_row_and_keys_r_s_q(images, table):
    write_override(table, images[0], roi=(5, 6, 105, 106), baseline=((1.0, 100.0), (150.0, 102.0)))
    s = PickSession(images, table)
    w = _window(s)
    assert w._roi.get_visible() and w._roi.get_bbox().bounds == (4.5, 5.5, 100, 100)
    assert np.asarray(w._line.get_ydata()) == pytest.approx([100 - 1.5 * 2 / 149, 100 + 158.5 * 2 / 149])
    assert "row loaded from overrides.csv" in w.title.get_text()
    _key(w.figure, "x")
    assert s.roi == (5, 6, 105, 106)
    _key(w.figure, "r")
    assert not w._roi.get_visible() and len(w._line.get_xdata()) == 0 and s.roi is None
    _key(w.figure, "s")
    assert s.name == "b.png" and "row loaded" not in w.title.get_text()
    _key(w.figure, "q")
    assert s.done and _rows(table)["img/a.png"].roi == (5, 6, 105, 106)


def test_window_m_shows_the_overlay_beside_the_image(table):
    s = PickSession([DROP], table)
    w = _window(s)
    s.drag(300, 300, 1259, 799)
    w.refresh()
    _key(w.figure, "m")
    assert isinstance(s.result, Measurement)
    assert w.result_ax.get_visible() and w.ax.get_position().x1 < 0.5
    assert {"left-label", "right-label"} <= {t.get_gid() for t in w.result_ax.texts}
    assert "measured: left " in w.status.get_text()
    contact = next(line for line in w.result_ax.lines if line.get_gid() == "left-contact")
    assert np.column_stack(contact.get_data())[0] == pytest.approx(s.result.left.contact_xy, abs=1e-9)
    assert list(w.result_ax.images[0].get_extent()) == [299.5, s.roi[2] - 0.5, s.roi[3] - 0.5, 299.5]
    _click(w.ax, (640, 900))
    assert s.result is None and not w.result_ax.get_visible() and w.ax.get_position().x1 > 0.6


def test_closing_the_window_stops_the_session(images, table):
    s = PickSession(images, table)
    w = _window(s)
    _drag(w.ax, (10, 20), (150, 100))
    w.figure.canvas.callbacks.process("close_event", CloseEvent("close_event", w.figure.canvas))
    assert s.done and not table.exists()


def test_pick_without_a_window_exits_2(images, table, capsys):
    from matplotlib import pyplot

    pyplot.switch_backend("agg")
    assert run_pick(_args(*images, "--overrides", table)) == 2
    err = capsys.readouterr().err
    assert err.count("\n") == 1 and err.startswith("dropangle: error: dropangle pick needs a window")
    assert "--roi X0 Y0 X1 Y1 --baseline XA YA XB YB" in err and "--overrides" in err
    assert not table.exists()


def test_pick_argument_errors(tmp_path, images, table, capsys):
    notes = tmp_path / "notes.txt"
    notes.write_text("x")
    table.write_text("image,roi\n", encoding="utf-8")
    heic = tmp_path / "phone" / "photo.heic"
    heic.parent.mkdir()
    heic.write_bytes(b"")
    for argv, message in (
        ((tmp_path / "missing.png",), "no such file or folder"),
        ((tmp_path / "missing.png", images[0]), "no such file or folder"),
        ((notes,), "not an image file"),
        ((tmp_path / "x",), "no such file or folder"),
        ((images[0], "--overrides", images[1]), "must name a CSV file, not an image"),
        ((images[0], "--overrides", tmp_path / "o.xlsx"), "--overrides must name a CSV file, not a .xlsx file"),
        ((heic,), "photo.heic; save as JPEG or PNG first (on macOS: sips"),
        ((heic.parent,), "1 photo or video in a format dropangle does not read (photo.heic): save as JPEG or PNG"),
        ((images[0], "--overrides", tmp_path / "none" / "o.csv"), "does not exist"),
        ((images[0], "--overrides", table), "line 1: the header must name"),
        ((images[0], "--overrides", tmp_path), "cannot read the overrides file"),
    ):
        assert run_pick(_args(*argv)) == 2, argv
        err = capsys.readouterr().err
        assert err.count("\n") == 1 and err.startswith("dropangle: error: ") and message in err, err
    (tmp_path / "empty").mkdir()
    assert run_pick(_args(tmp_path / "empty")) == 2
    assert "no images found" in capsys.readouterr().err


def test_pick_default_overrides_file(images, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert _args(*images).overrides == Path("overrides.csv")


def test_pick_runs_the_window_and_writes_the_rows(images, tmp_path, monkeypatch, capsys):
    from matplotlib import pyplot

    pyplot.switch_backend("agg")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(FigureCanvasAgg, "required_interactive_framework", "test")
    before = _keymaps()
    during = {}

    def show():
        figure = pyplot.gcf()
        during.update(_keymaps())
        ax = figure.axes[0]
        _drag(ax, (10, 20), (150, 100))
        _click(ax, (20, 90))
        _click(ax, (140, 88))
        _key(figure, "enter")
        _key(figure, "s")
        _drag(ax, (0, 0), (100, 100))
        _key(figure, "q")

    monkeypatch.setattr(pyplot, "show", show)
    Figure().savefig(images[0].with_name("a_overlay.png"))
    assert run_pick(_args(images[0].parent)) == 0
    assert during == {name: [k for k in keys if k not in KEYS] for name, keys in before.items()}
    assert during["keymap.save"] != before["keymap.save"] and _keymaps() == before
    assert pyplot.get_fignums() == []
    rows = _rows(tmp_path / "overrides.csv")
    assert list(rows) == ["img/a.png"] and rows["img/a.png"].roi == (10, 20, 151, 101)
    assert np.asarray(rows["img/a.png"].baseline) == pytest.approx(np.array([[20, 90], [140, 88]]), abs=0.2)
    captured = capsys.readouterr()
    assert captured.err == "dropangle: note: not measured: 1 overlay picture (a_overlay.png)\n"
    out = captured.out.splitlines()
    assert out[0].startswith("a.png: saved region 10 20 151 101, baseline (")
    assert out[1:] == ["b.png: skipped", "1 row written to overrides.csv, 1 skipped, 1 not done"]


def test_importing_pick_leaves_matplotlib_unloaded():
    code = "import sys, dropangle.pick; sys.exit('matplotlib' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], cwd=REPO).returncode == 0


def test_baseline_points_are_kept_to_a_tenth_of_a_pixel(images, table):
    s = PickSession(images, table)
    s.click(20.04, 90.96)
    s.click(-0.04, 90)
    assert s.points[0] == (20.0, 91.0) and math.copysign(1.0, s.points[1][0]) == 1.0


def test_window_shows_a_chinese_file_name(tmp_path, table, recwarn):
    w = _window(PickSession([_image(tmp_path / "水滴.png")], table))
    w.figure.canvas.draw()
    assert "missing from" not in " ".join(str(warning.message) for warning in recwarn)
    assert w.title.get_text().startswith(("水滴.png    image 1 of 1", "??.png    image 1 of 1"))
