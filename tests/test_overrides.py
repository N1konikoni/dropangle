"""The region of interest and baseline checks, and the overrides CSV."""

from __future__ import annotations

import csv
import os
import re
from pathlib import Path

import numpy as np
import pytest

from dropangle.imageio import MIN_SIZE_PX
from dropangle.overrides import (
    COLUMNS,
    MIN_BASELINE_SPAN_PX,
    Override,
    check_baseline,
    check_roi,
    match_overrides,
    read_overrides,
    unmatched_rows,
    write_override,
)
from dropangle.scene import MAX_TILT_DEG


def write_rows(path: Path, *lines: str) -> Path:
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


HEADER = ",".join(COLUMNS)
ONE, TWO, THREE = Override(roi=(0, 0, 100, 100)), Override(roi=(1, 1, 101, 101)), Override(roi=(2, 2, 99, 99))
ROW = "0,0,100,100,,,,"
IGNORES_CASE = Path("A") == Path("a")


def image_cells(path: Path) -> list[str]:
    with open(path, newline="", encoding="utf-8") as fh:
        return [r[0] for r in csv.reader(fh)][1:]


def test_columns_are_the_documented_ones():
    assert COLUMNS == ("image", "roi_x0", "roi_y0", "roi_x1", "roi_y1", "baseline_xa", "baseline_ya", "baseline_xb",
                       "baseline_yb")


def test_check_roi_returns_plain_ints():
    assert check_roi(None) is None
    assert check_roi([10, 20, 10 + MIN_SIZE_PX, 300]) == (10, 20, 10 + MIN_SIZE_PX, 300)
    roi = check_roi(np.array([0, 0, 200, 100]))
    assert roi == (0, 0, 200, 100) and all(type(v) is int for v in roi)


@pytest.mark.parametrize("roi, message", [
    ((10, 20, 300), "four integers"),
    ((10.0, 20, 300, 400), "four integers"),
    ((10, 20, 300.5, 400), "four integers"),
    ((True, 20, 300, 400), "four integers"),
    ("10 20 300 400", "four integers"),
    (5, "four integers"),
    ((-1, 20, 300, 400), "starts outside the image"),
    ((10, -5, 300, 400), "starts outside the image"),
    ((10, 20, 10 + MIN_SIZE_PX - 1, 400), f"at least {MIN_SIZE_PX} px wide and high"),
    ((300, 20, 10, 400), f"at least {MIN_SIZE_PX} px wide and high"),
    ((10, 400, 300, 400), f"at least {MIN_SIZE_PX} px wide and high"),
])
def test_check_roi_refuses(roi, message):
    with pytest.raises(ValueError, match=message):
        check_roi(roi)


def test_check_baseline_returns_float_points():
    assert check_baseline(None) is None
    points = check_baseline([np.array([100, 300]), (500, 290.5)])
    assert points == ((100.0, 300.0), (500.0, 290.5)) and all(type(v) is float for p in points for v in p)
    assert check_baseline(((500, 290), (100, 300))) == ((500.0, 290.0), (100.0, 300.0))


@pytest.mark.parametrize("baseline, message", [
    ((100, 300, 500, 290), "two points"),
    (((100, 300), (500,)), "two points"),
    (((100, 300), ("a", 290)), "two points"),
    (((100, float("nan")), (500, 290)), "finite"),
    (((100, 300), (100 + 0.8 * MIN_BASELINE_SPAN_PX, 300)), "px apart"),
    (((100, 300), (200, 300 - 100 * np.tan(np.radians(MAX_TILT_DEG + 3)))), "tilted 18.0 degrees"),
    (((100, 300), (100, 400)), "tilted 90.0 degrees"),
])
def test_check_baseline_refuses(baseline, message):
    with pytest.raises(ValueError, match=message):
        check_baseline(baseline)


def test_override_checks_its_values():
    assert Override(roi=[0, 0, 100, 100]).roi == (0, 0, 100, 100)
    with pytest.raises(ValueError, match="four integers"):
        Override(roi=(0, 0, 100))
    with pytest.raises(ValueError, match="px apart"):
        Override(baseline=((0, 0), (1, 1)))


def test_write_override_creates_replaces_and_keeps_rows(tmp_path):
    path = tmp_path / "sub" / "overrides.csv"
    path.parent.mkdir()
    a, b, c = path.parent / "a.png", tmp_path / "dir" / "b.png", path.parent / "img" / "c.png"
    write_override(path, a, roi=(10, 20, 300, 400))
    write_override(path, b, baseline=((12.25, 300.0), (600.125, 296.5)))
    write_override(path, str(c), roi=(0, 0, 100, 100), baseline=((1 / 3, 50), (90, 50.1)))
    write_override(path, a, baseline=((0, 10), (100, 10)))
    with open(path, newline="", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    assert rows[0] == list(COLUMNS)
    assert [r[0] for r in rows[1:]] == ["./a.png", "../dir/b.png", "img/c.png"]
    assert rows[1] == ["./a.png", "", "", "", "", "0.0", "10.0", "100.0", "10.0"]
    assert rows[2] == ["../dir/b.png", "", "", "", "", "12.25", "300.0", "600.125", "296.5"]
    back = read_overrides(path)
    assert list(back) == [str(p.resolve()) for p in (a, b, c)]
    assert back[str(a.resolve())] == Override(baseline=((0.0, 10.0), (100.0, 10.0)))
    assert back[str(c.resolve())] == Override(roi=(0, 0, 100, 100), baseline=((1 / 3, 50.0), (90.0, 50.1)))
    assert sorted(os.listdir(path.parent)) == ["overrides.csv"]


def test_write_override_takes_the_image_from_the_current_folder(tmp_path, monkeypatch):
    path = tmp_path / "overrides.csv"
    (tmp_path / "s1").mkdir()
    monkeypatch.chdir(tmp_path / "s1")
    write_override(path, "1.png", roi=(0, 0, 100, 100))
    monkeypatch.chdir(tmp_path)
    write_override("overrides.csv", Path("s1", "1.png"), roi=(1, 1, 101, 101))
    assert image_cells(path) == ["s1/1.png"] and list(read_overrides(path).values()) == [TWO]


def test_write_override_leaves_a_name_row_and_rewrites_another_spelling_of_the_path(tmp_path):
    image = tmp_path / "s1" / "1.png"
    path = write_rows(tmp_path / "o.csv", HEADER, f"1.png,{ROW}", f"{image},{ROW}", f"s2/1.png,{ROW}")
    write_override(path, image, roi=(1, 1, 101, 101))
    assert image_cells(path) == ["1.png", "s1/1.png", "s2/1.png"]
    assert list(read_overrides(path).values()) == [ONE, TWO, ONE]
    assert match_overrides(read_overrides(path), [image]) == [TWO]


def test_write_override_gives_the_absolute_path_on_another_drive(tmp_path, monkeypatch):
    def relpath(path, start):
        raise ValueError("path is on mount 'D:', start on mount 'C:'")

    monkeypatch.setattr(os.path, "relpath", relpath)
    path, image = tmp_path / "o.csv", tmp_path / "s1" / "1.png"
    write_override(path, image, roi=(0, 0, 100, 100))
    assert image_cells(path) == [(tmp_path.resolve() / "s1" / "1.png").as_posix()]
    assert match_overrides(read_overrides(path), [image]) == [ONE]


def test_write_override_leaves_a_read_only_file(tmp_path):
    path = write_rows(tmp_path / "o.csv", HEADER, f"a.png,{ROW}")
    before = path.read_bytes()
    path.chmod(0o444)
    if os.access(path, os.W_OK):
        pytest.skip("this user may write read-only files")
    try:
        with pytest.raises(PermissionError):
            write_override(path, tmp_path / "b.png", roi=(0, 0, 100, 100))
    finally:
        path.chmod(0o644)
    assert path.read_bytes() == before and os.listdir(tmp_path) == ["o.csv"]


@pytest.mark.skipif(os.name == "nt", reason="Windows has no group permissions in the mode")
def test_write_override_keeps_the_file_mode(tmp_path):
    path = write_rows(tmp_path / "o.csv", HEADER)
    path.chmod(0o660)
    write_override(path, tmp_path / "b.png", roi=(0, 0, 100, 100))
    assert path.stat().st_mode & 0o777 == 0o660


def test_write_override_writes_through_a_link(tmp_path):
    real = tmp_path / "shared" / "o.csv"
    real.parent.mkdir()
    write_rows(real, HEADER, f"img/a.png,{ROW}")
    link = tmp_path / "o.csv"
    try:
        link.symlink_to(real)
    except OSError:
        pytest.skip("this user may not make links")
    write_override(link, tmp_path / "shared" / "img" / "b.png", roi=(1, 1, 101, 101))
    assert link.is_symlink() and image_cells(real) == ["img/a.png", "img/b.png"]
    assert read_overrides(link) == read_overrides(real)


@pytest.mark.parametrize("name", [" a.png", " s 1/ b.png", "s1/ c.png"])
def test_a_name_with_a_leading_space_reads_back(tmp_path, name):
    path, image = tmp_path / "o.csv", tmp_path / name
    write_override(path, image, roi=(0, 0, 100, 100))
    assert match_overrides(read_overrides(path), [image, tmp_path / name.replace(" ", "")]) == [ONE, None]


def test_a_name_row_ignores_the_spaces_around_a_file_name(tmp_path):
    path = write_rows(tmp_path / "o.csv", HEADER, f" a.png,{ROW}")
    assert match_overrides(read_overrides(path), [tmp_path / " a.png"]) == [ONE]
    assert match_overrides({" a.png": ONE}, [tmp_path / " a.png"]) == [ONE]
    with pytest.raises(ValueError, match="the override row a.png matches 2 different images"):
        match_overrides(read_overrides(path), [tmp_path / " a.png", tmp_path / "a.png"])


def test_write_override_refuses_bad_values_and_keeps_a_bad_file(tmp_path):
    path = tmp_path / "overrides.csv"
    with pytest.raises(ValueError, match="four integers"):
        write_override(path, "a.png", roi=(1, 2, 3))
    for name in ("", " ", "a.png "):
        with pytest.raises(ValueError, match="not the path of an image file"):
            write_override(path, name, roi=(0, 0, 100, 100))
    assert not path.exists()
    text = f"{HEADER}\na.png,0,0,100,100\n"
    path.write_text(text + "b.png,1,1,x,1,,,,\n", encoding="utf-8")
    with pytest.raises(ValueError, match="line 3"):
        write_override(path, "c.png", roi=(0, 0, 100, 100))
    assert path.read_text(encoding="utf-8") == text + "b.png,1,1,x,1,,,,\n"


def test_read_overrides_accepts_any_column_order_a_bom_blank_lines_and_short_rows(tmp_path):
    order = ["baseline_yb", "image", *COLUMNS[1:-1]]
    path = tmp_path / "o.csv"
    path.write_text("\ufeff" + ",".join(order) + "\n\n 300 , x.png ,0,0,640,480,0,300,640\n"
                    ",y.png\n", encoding="utf-8")
    rows = read_overrides(path)
    assert rows == {"x.png": Override(roi=(0, 0, 640, 480), baseline=((0.0, 300.0), (640.0, 300.0))),
                    "y.png": Override()}


@pytest.mark.parametrize("lines, message", [
    ((), "is empty"),
    (("image,roi_x0",), r"line 1: the header must name the columns .* \(missing roi_y0, roi_x1"),
    ((HEADER + ",notes",), r"line 1: .*\(unknown notes\)"),
    ((HEADER.replace("roi_x1", "image"),), r"line 1: .*\(missing roi_x1\)"),
    ((HEADER, "a.png,0,0,100,100,,,,", "b.png,0,0,100,100,,,,,"), "line 3: 10 cells, but the header names 9"),
    ((HEADER, "a.png,0,0,100,,,,,"), "line 2: roi_y1 empty while roi_x0, roi_y0, roi_x1 given"),
    ((HEADER, ",0,0,100,100,,,,"), "line 2: the image cell is empty"),
    ((HEADER, "a.png,0,0,100.5,100,,,,"), "line 2: roi_x1 must be an integer, got '100.5'"),
    ((HEADER, "a.png,,,,,0,300,640,y"), "line 2: baseline_yb must be a number, got 'y'"),
    ((HEADER, "a.png,0,0,10,100,,,,"), "line 2: the region of interest .* at least"),
    ((HEADER, "a.png,,,,,0,300,5,300"), "line 2: the baseline points .* px apart"),
    ((HEADER, "a.png,0,0,100,100,,,,", "", "a.png,,,,,0,300,640,300"), "line 4: image a.png already has a row, "
                                                                        "on line 2"),
])
def test_read_overrides_names_the_line_of_a_bad_row(tmp_path, lines, message):
    path = write_rows(tmp_path / "o.csv", *lines) if lines else tmp_path / "o.csv"
    if not lines:
        path.write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        read_overrides(path)


def test_read_overrides_counts_lines_of_quoted_cells(tmp_path):
    path = write_rows(tmp_path / "o.csv", HEADER, '"a\nb.png",0,0,100,100,,,,', "c.png,0,0,1,1,,,,")
    with pytest.raises(ValueError, match="line 4"):
        read_overrides(path)


def test_read_overrides_of_a_missing_file_raises_oserror(tmp_path):
    with pytest.raises(OSError):
        read_overrides(tmp_path / "none.csv")


def test_path_rows_are_taken_from_the_folder_of_the_file(tmp_path, monkeypatch):
    folder = tmp_path / "lab"
    folder.mkdir()
    path = write_rows(folder / "o.csv", HEADER, f"1.png,{ROW}", f"s1/1.png,{ROW}", f"../s2/1.png,{ROW}",
                      f"{tmp_path / 's3' / '1.png'},{ROW}")
    expected = ["1.png", *(str(p.resolve()) for p in (folder / "s1" / "1.png", tmp_path / "s2" / "1.png",
                                                      tmp_path / "s3" / "1.png"))]
    for where, table in ((tmp_path, "lab/o.csv"), (folder, "o.csv"), (folder, path)):
        monkeypatch.chdir(where)
        assert list(read_overrides(table)) == expected


@pytest.mark.parametrize("again", ["s1/1.png", "./s1/1.png", "s2/../s1/1.png", "{folder}/s1/1.png"])
def test_two_path_rows_for_one_image_are_refused(tmp_path, again):
    again = again.format(folder=tmp_path.as_posix())
    path = write_rows(tmp_path / "o.csv", HEADER, f"1.png,{ROW}", f"s1/1.png,{ROW}", f"{again},{ROW}")
    with pytest.raises(ValueError, match=re.escape(f"{path}, line 4: image {again} already has a row, on line 3")):
        read_overrides(path)


@pytest.mark.parametrize("encoding", ["gbk", "utf-16"])
def test_read_overrides_names_a_file_in_another_encoding(tmp_path, encoding):
    path = tmp_path / "o.csv"
    path.write_text(f"{HEADER}\n\u6db2\u6ef4.png,{ROW}\n", encoding=encoding)
    with pytest.raises(ValueError, match=re.escape(f"{path}: the overrides file is not UTF-8 text; save it as CSV "
                                                   f"UTF-8")):
        read_overrides(path)


def test_read_overrides_names_the_line_of_a_cell_too_long_for_csv(tmp_path):
    path = write_rows(tmp_path / "o.csv", HEADER, f"a.png,{ROW}", '"' + "x" * (csv.field_size_limit() + 1))
    with pytest.raises(ValueError, match=re.escape(f"{path}, line 3: cannot read this as CSV")):
        read_overrides(path)


def test_match_by_name_and_by_path(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for folder in ("a", "b"):
        (tmp_path / folder).mkdir()
    files = [Path("a/x.png"), Path("b/y.png"), Path("b/z.png"), tmp_path / "a" / "w.png"]
    table = {"x.png": ONE, "./b/y.png": TWO, str(tmp_path / "b" / "z.png"): THREE, "a/w.png": TWO,
             "nowhere.png": ONE, "c/x.png": THREE}
    assert match_overrides(table, files) == [ONE, TWO, THREE, TWO]
    assert match_overrides({"a/x.png": TWO, "x.png": ONE}, files)[0] == TWO
    assert match_overrides({}, files) == [None] * 4


def test_a_name_that_matches_two_different_files_is_refused(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    files = [Path("a/x.png"), Path("b/x.png")]
    message = re.escape(f"the override row x.png matches 2 different images ({files[0]}, {files[1]})")
    for table in ({"x.png": ONE}, {"x.png": ONE, "a/x.png": TWO}):
        with pytest.raises(ValueError, match=message):
            match_overrides(table, files)
    assert match_overrides({"x.png": ONE, "a/x.png": TWO, "b/x.png": THREE}, files) == [TWO, THREE]
    assert match_overrides({"x.png": Override()}, [Path("a/x.png"), Path("./a/x.png")]) == [Override()] * 2
    with pytest.raises(ValueError, match="must be a dropangle.overrides.Override, got dict"):
        match_overrides({"x.png": {"roi": (0, 0, 100, 100)}}, files)


def test_unmatched_rows_names_them_and_the_file_that_differs_in_case(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    files = [Path("a/x.png"), Path("a/y.png")]
    table = {"x.png": ONE, "a/x.png": ONE, "typo.png": ONE, "old/y.png": ONE}
    assert unmatched_rows(table, files) == {"typo.png": None, "old/y.png": None}
    assert unmatched_rows({"x.png": ONE, "a/y.png": ONE}, files) == {} == unmatched_rows({}, files)
    other_case = {"Y.PNG": ONE, "A/x.png": ONE}
    assert unmatched_rows(other_case, files) == ({} if IGNORES_CASE else {"Y.PNG": files[1], "A/x.png": files[0]})
    path = write_rows(tmp_path / "o.csv", HEADER, f"a/x.png,{ROW}", f"b/x.png,{ROW}")
    assert unmatched_rows(read_overrides(path), files) == {str((tmp_path / "b" / "x.png").resolve()): None}


def test_a_file_with_names_beyond_ascii_opens_in_excel_and_reads_back(tmp_path):
    table = tmp_path / "overrides.csv"
    write_override(table, tmp_path / "drop.png", roi=(0, 0, 100, 100))
    assert table.read_bytes().startswith(b"image,")
    write_override(table, tmp_path / "水滴 1.png", roi=(0, 0, 200, 200))
    assert table.read_bytes().startswith(b"\xef\xbb\xbfimage,"), "the byte order mark that Excel goes by"
    assert [row.roi for row in read_overrides(table).values()] == [(0, 0, 100, 100), (0, 0, 200, 200)]


def test_semicolons_are_named_as_the_problem(tmp_path):
    table = tmp_path / "overrides.csv"
    table.write_text(";".join(COLUMNS) + "\nal.png;1;2;300;400;;;;\n")
    with pytest.raises(ValueError, match="its cells are separated by semicolons, save it with commas"):
        read_overrides(table)
