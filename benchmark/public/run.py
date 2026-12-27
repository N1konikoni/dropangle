"""Measure the public datasets fetched by fetch.py and compare dropangle with their references.

    python benchmark/public/run.py                          dropangle's default method, every fetched dataset
    python benchmark/public/run.py sorec alkhalid           only these
    python benchmark/public/run.py --method circle young-laplace --scale both

Synthetic sets (sorec, alkhalid) have exact angles: the tables give the error of each side.
Photographs (haze, paired, pompffe) only have other programs' angles: the tables give how the
mean angle agrees with each of them (mean difference, SD, 95 % limits = mean +- 1.96 SD) and,
as context, how far those programs, or another tool on the same images, are off themselves.

An image is a gross error when a side is more than GROSS_DEG off its exact angle, or the mean
angle lies more than GROSS_DEG outside the range of the reference angles for the image; it is
silent when dropangle raised no warning on it (any flag outside
dropangle.types.INFORMATIONAL_FLAGS): a confident wrong answer. The flags table shows how often
each flag is raised on gross errors and on results within CLOSE_DEG of the reference, i.e.
whether it separates them. Categories in
OUT_OF_SCOPE are reported apart from the rest. A pixel scale is passed when the dataset gives
one (alkhalid) or the drop volume (pompffe), unless --scale none. Per-image CSVs
and the summary go to benchmark/public/results/.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Callable, Iterable
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, field
from pathlib import Path
from statistics import fmean

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent.parent), str(HERE)]

import fetch  # noqa: E402

from dropangle import LIQUIDS, WATER, Liquid, MeasurementError, measure  # noqa: E402
from dropangle.api import check_options  # noqa: E402
from dropangle.types import INFORMATIONAL_FLAGS, METHOD_CHOICES  # noqa: E402

RESULTS = HERE / "results"
GROSS_DEG = 10.0
CLOSE_DEG = 2.0
BIN_DEG = 30

FORMAMIDE = LIQUIDS["formamide"]
DIIODOMETHANE = LIQUIDS["diiodomethane"]
BROMONAPHTHALENE = LIQUIDS["1-bromonaphthalene"]

CAMERA_TILT = "camera looks down on the substrate by 2 to 6 deg; dropangle assumes a horizontal side view"
ELLIPSE = "elliptical outline, which a sessile drop does not have; the fits assume a drop shape"
OUT_OF_SCOPE = {
    ("sorec", "challenge/incline 2 deg"): CAMERA_TILT,
    ("sorec", "challenge/incline 4 deg"): CAMERA_TILT,
    ("sorec", "challenge/incline 6 deg"): CAMERA_TILT,
    ("sorec", "elliptical/dark"): ELLIPSE,
    ("sorec", "elliptical/refl"): ELLIPSE,
}


@dataclass(frozen=True)
class Case:
    """One image and what is known about it.

    truth       exact left and right angles (synthetic sets), else None.
    references  other programs' mean angle for this image, by program (photographs).
    plausible   lowest and highest reference angle for this image (photographs).
    scale_px_per_mm  pixel scale the dataset gives.
    volume_ul   drop volume the dataset gives: exact (alkhalid, which also gives the scale), or
                nominal (pompffe), where dropangle derives the scale from it.
    """

    dataset: str
    name: str
    image: Path
    category: str
    truth: tuple[float, float] | None = None
    references: dict[str, float] = field(default_factory=dict)
    plausible: tuple[float, float] | None = None
    scale_px_per_mm: float | None = None
    volume_ul: float | None = None
    liquid: Liquid = WATER

    @property
    def in_scope(self) -> bool:
        return (self.dataset, self.category) not in OUT_OF_SCOPE


@dataclass(frozen=True)
class Context:
    """Differences, in degrees, of a reference or another tool on the images of one category."""

    category: str
    comparison: str
    differences: tuple[float, ...]


@dataclass(frozen=True)
class Outcome:
    """dropangle's result on one case. status: ok, one side, failed (MeasurementError), crashed
    (any other exception) or skipped (options the method rejects, e.g. no pixel scale)."""

    case: Case
    status: str
    message: str = ""
    left: float = math.nan
    right: float = math.nan
    mean: float = math.nan
    uncertainty: tuple[float, float] = (math.nan, math.nan)
    base_px: float = math.nan
    fit_rms_px: float = math.nan
    flags: tuple[str, ...] = ()
    scale_px_per_mm: float | None = None
    scale_from: str = ""
    volume_ul: float | None = None

    @property
    def measured(self) -> bool:
        return self.status in ("ok", "one side")

    @property
    def side_errors(self) -> list[float]:
        return [a - t for a, t in zip((self.left, self.right), self.case.truth, strict=False) if not math.isnan(a)]

    @property
    def gross(self) -> bool:
        if not self.measured:
            return False
        if self.case.truth is not None:
            return any(abs(e) > GROSS_DEG for e in self.side_errors)
        low, high = self.case.plausible
        return not low - GROSS_DEG <= self.mean <= high + GROSS_DEG

    @property
    def close(self) -> bool:
        if not self.measured:
            return False
        if self.case.truth is not None:
            return all(abs(e) <= CLOSE_DEG for e in self.side_errors)
        low, high = self.case.plausible
        return low - CLOSE_DEG <= self.mean <= high + CLOSE_DEG

    @property
    def warnings(self) -> tuple[str, ...]:
        return tuple(f for f in self.flags if f.split(":")[-1] not in INFORMATIONAL_FLAGS)

    @property
    def silent(self) -> bool:
        return self.gross and not self.warnings


Reading = tuple[list[Case], list[Context]]


def _csv(path: Path) -> list[dict[str, str]]:
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def _number(text: object) -> float | None:
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _contexts(groups: dict[str, list[float]], comparison: str) -> list[Context]:
    return [Context(category, comparison, tuple(d)) for category, d in groups.items()]


def sorec(root: Path, meta: dict) -> Reading:
    """cases.json of each synthetic folder; context: SOREC's own analyzer (results/)."""
    published = {(r["set"], r["file"]): r for r in _csv(root / "results" / "synthetic_results_v2.2.csv")}
    cases, tool = [], {}
    for listing in sorted((root / "synthetic").glob("*/cases.json")):
        folder = listing.parent.name
        for c in json.loads(listing.read_text()):
            if folder == "challenge":
                category = (f"challenge/incline {c['alpha']} deg" if c["cond"] == "incline"
                            else f"challenge/{c['cond']} {c['mode']}")
            else:
                category = "young_laplace" if folder == "young_laplace" else f"{folder}/{c['mode']}"
            theta = float(c["theta"])
            cases.append(Case("sorec", f"{folder}/{c['file']}", listing.parent / c["file"], category,
                              truth=(theta, theta)))
            row = published.get((folder, c["file"]), {})
            sides = [_number(row.get("auto_L")), _number(row.get("auto_R"))]
            tool.setdefault(category, []).extend(s - theta for s in sides if s is not None)
    return cases, _contexts(tool, "SOREC analyzer v2.2 (auto) minus exact")


def alkhalid(root: Path, meta: dict) -> Reading:
    """labels_sample.csv of the record's sample; needle images listed in datasets.toml."""
    needle = set(meta["needle_above_drop"])
    cases = [Case("alkhalid", f"images/{r['file']}", root / "images" / r["file"],
                  "needle above drop" if r["file"] in needle else "no needle",
                  truth=(float(r["theta_left"]), float(r["theta_right"])),
                  scale_px_per_mm=float(r["px_per_mm"]), volume_ul=float(r["volume_uL"]))
             for r in _csv(root / "labels_sample.csv")]
    return cases, []


HAZE_IMAGE = re.compile(r"(?:mica_|quartz_?)?(water|dii[a-z]*)[_-]?(\d+)[-_](\d+)\.(?:bmp|png)", re.IGNORECASE)
HAZE_SHEETS = {"water": "water", "diidomethane": "diiodomethane", "diiodomethane": "diiodomethane"}


def haze(root: Path, meta: dict) -> Reading:
    """The ImageJ sheets next to the images. A row (drop d, image i) is taken to be the file
    <liquid>_<d>-<i> (or _<d>_<i>); rows without such a file are left out, and so are files
    without a drop and image number. The record does not state this mapping; it follows from
    the file names."""
    cases: dict[Path, Case] = {}
    for book in sorted(root.rglob("*.xlsx")):
        if "data_reduction" in book.relative_to(root).parts:
            continue
        files = {}
        for f in book.parent.iterdir():
            if match := HAZE_IMAGE.fullmatch(f.name):
                liquid = "water" if match[1].lower() == "water" else "diiodomethane"
                files[(liquid, int(match[2]), int(match[3]))] = f
        substrate = book.parent.name if book.parent.name in ("mica", "quartz") else "haze film"
        for sheet, rows in read_xlsx(book).items():
            liquid = HAZE_SHEETS.get(sheet.strip().lower())
            if liquid is None:
                continue
            drop = None
            for row in rows:
                row = row + [None] * 7
                if not isinstance(row[1], float):
                    continue
                if isinstance(row[0], float):
                    drop = int(row[0])
                image = files.get((liquid, drop, int(row[1])))
                circle, left, right = row[3], row[5], row[6]
                if image is None or image in cases or not all(isinstance(v, float) for v in (circle, left, right)):
                    continue
                ellipse = (left + right) / 2
                cases[image] = Case("haze", image.relative_to(root).as_posix(), image, f"{substrate}, {liquid}",
                                    references={"ImageJ ellipse": ellipse, "ImageJ circle": circle},
                                    plausible=(min(ellipse, circle), max(ellipse, circle)),
                                    liquid=WATER if liquid == "water" else DIIODOMETHANE)
    spread: dict[str, list[float]] = {}
    for c in cases.values():
        spread.setdefault(c.category, []).append(c.references["ImageJ circle"] - c.references["ImageJ ellipse"])
    return list(cases.values()), _contexts(spread, "ImageJ circle minus ImageJ ellipse")


def paired(root: Path, meta: dict) -> Reading:
    """paired_contact_angles.csv and the original photographs, joined by case id; grouped by
    the SmartDrop mean angle as in the dataset's summary_statistics.json."""
    images = {int(p.parent.name.removeprefix("case_")): p for p in root.glob("CSA_Image_Data_*/case_*/original.png")}
    cases, spread = [], {}
    for r in _csv(root / "CSA_Supplementary_Data_S1" / "paired_contact_angles.csv"):
        case_id = int(r["case_id"])
        if case_id not in images:
            raise FileNotFoundError(f"paired: no original.png for case {case_id}")
        smartdrop, cellamount = float(r["smartdrop_arithmetic_mean_deg"]), float(r["cellamount_mean_deg"])
        category = ("SmartDrop below 90 deg" if smartdrop < 90 else "SmartDrop 90-150 deg" if smartdrop < 150
                    else "SmartDrop 150-170 deg" if smartdrop < 170 else "SmartDrop 170 deg or more")
        image = images[case_id]
        cases.append(Case("paired", image.relative_to(root).as_posix(), image, category,
                          references={"SmartDrop": smartdrop, "Cellamount scope PC": cellamount},
                          plausible=(min(smartdrop, cellamount), max(smartdrop, cellamount))))
        spread.setdefault(category, []).append(cellamount - smartdrop)
    return cases, _contexts(spread, "Cellamount scope PC minus SmartDrop")


POM_LIQUIDS = {"water": WATER, "formamide": FORMAMIDE, "methylene iodine": DIIODOMETHANE,
               "1-bromonaphthalene": BROMONAPHTHALENE}


def _pom_liquid(name: str) -> str:
    name = name.strip().lower()
    return "formamide" if name == "formamida" else name


def pompffe(root: Path, meta: dict) -> Reading:
    """Contact angles.xlsx lists twelve values per liquid and substrate without naming the
    images, so each image is compared with the mean of its twelve, and the gross-error range is
    the lowest to highest of them."""
    sheet = next(iter(read_xlsx(root / "Contact angles.xlsx").values()))
    columns = {str(name).strip(): j for j, name in enumerate(sheet[0]) if name is not None}
    values: dict[tuple[str, str], list[float]] = {}
    for row in sheet[1:]:
        row = row + [None] * len(sheet[0])
        if isinstance(row[0], str):
            for substrate in ("POM", "PTFE"):
                values.setdefault((substrate, _pom_liquid(row[0])), []).append(row[columns[substrate]])
    cases = []
    for image in sorted(root.glob("*/*.jpg")):
        match = re.fullmatch(r"(POM|PTFE) (.+) \((\d+)\)", image.stem)
        substrate, liquid = match[1], _pom_liquid(match[2])
        group = values[(substrate, liquid)]
        cases.append(Case("pompffe", image.relative_to(root).as_posix(), image, f"{substrate} {liquid}",
                          references={"goniometer, mean of 12 drops": fmean(group)},
                          plausible=(min(group), max(group)), volume_ul=meta["drop_volume_ul"],
                          liquid=POM_LIQUIDS[liquid]))
    spread = {f"{s} {liq}": [v - fmean(g) for v in g] for (s, liq), g in values.items()}
    return cases, _contexts(spread, "goniometer drops minus their mean")


READERS: dict[str, Callable[[Path, dict], Reading]] = {
    "sorec": sorec, "alkhalid": alkhalid, "haze": haze, "paired": paired, "pompffe": pompffe}

_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def read_xlsx(path: Path) -> dict[str, list[list[object]]]:
    """Sheet name -> its non-empty rows as lists of cell values (str, float or None), read from
    the workbook's XML; a formula gives its stored value."""
    with zipfile.ZipFile(path) as book:
        def xml(name: str) -> ET.Element:
            return ET.fromstring(book.read(name))

        shared = []
        if "xl/sharedStrings.xml" in book.namelist():
            shared = ["".join(t.text or "" for t in si.iter(f"{_NS}t")) for si in xml("xl/sharedStrings.xml")]
        targets = {r.get("Id"): r.get("Target") for r in xml("xl/_rels/workbook.xml.rels")}
        sheets = {}
        for sheet in xml("xl/workbook.xml").iter(f"{_NS}sheet"):
            target = targets[sheet.get(_REL_ID)]
            rows = []
            for row in xml(target.lstrip("/") if target.startswith("/") else f"xl/{target}").iter(f"{_NS}row"):
                cells = {(_column(c.get("r")) if c.get("r") else j): _cell_value(c, shared)
                         for j, c in enumerate(row.iter(f"{_NS}c"))}
                if any(v is not None for v in cells.values()):
                    rows.append([cells.get(j) for j in range(max(cells) + 1)])
            sheets[sheet.get("name")] = rows
    return sheets


def _column(ref: str) -> int:
    letters = re.match(r"[A-Za-z]+", ref)[0].upper()
    return sum((ord(ch) - 64) * 26**k for k, ch in enumerate(reversed(letters))) - 1


def _cell_value(cell: ET.Element, shared: list[str]) -> object:
    kind, value = cell.get("t"), cell.find(f"{_NS}v")
    if kind == "inlineStr":
        return "".join(t.text or "" for t in cell.iter(f"{_NS}t"))
    if value is None or value.text is None or kind == "e":
        return None
    if kind == "s":
        return shared[int(value.text)]
    return value.text if kind in ("str", "b") else float(value.text)


def _scale_options(case: Case) -> tuple[dict[str, float], str]:
    if case.scale_px_per_mm is not None:
        return {"scale_px_per_mm": case.scale_px_per_mm}, "dataset"
    if case.volume_ul is not None:
        return {"volume_ul": case.volume_ul}, "volume"
    return {}, ""


def measure_case(case: Case, method: str, use_scale: bool) -> Outcome:
    options, scale_from = _scale_options(case) if use_scale else ({}, "")
    try:
        check_options(method, **options)
    except ValueError as exc:
        return Outcome(case, "skipped", str(exc))
    try:
        m = measure(case.image, method=method, liquid=case.liquid, **options)
    except MeasurementError as exc:
        return Outcome(case, "failed", str(exc), scale_from=scale_from)
    except Exception as exc:
        return Outcome(case, "crashed", f"{type(exc).__name__}: {exc}", scale_from=scale_from)
    sides = (m.left, m.right)
    return Outcome(case, "ok" if all(sides) else "one side",
                   left=m.left.angle_deg if m.left else math.nan, right=m.right.angle_deg if m.right else math.nan,
                   mean=m.mean_deg, uncertainty=tuple(s.uncertainty_deg if s else math.nan for s in sides),
                   base_px=math.dist(m.left.contact_xy, m.right.contact_xy) if all(sides) else math.nan,
                   fit_rms_px=max(s.fit["rms_px"] for s in sides if s),
                   flags=m.all_flags, scale_px_per_mm=m.scale_px_per_mm, scale_from=scale_from,
                   volume_ul=m.volume_ul)


def read(data: Path, datasets: Iterable[str]) -> dict[str, Reading]:
    catalog = fetch.load()
    return {name: READERS[name](data / name, catalog[name]) for name in datasets}


def evaluate(readings: dict[str, Reading], method: str, use_scale: bool = True,
             jobs: int | None = None) -> dict[str, list[Outcome]]:
    """dropangle's outcome on every case, by dataset, in case order. A worker process that dies
    makes its case, and the ones not yet measured, "crashed"."""
    cases = [c for cases, _ in readings.values() for c in cases]
    with ProcessPoolExecutor(jobs) as pool:
        futures = [pool.submit(measure_case, c, method, use_scale) for c in cases]
        outcomes = [_result(f, c) for f, c in zip(futures, cases, strict=False)]
    by_dataset: dict[str, list[Outcome]] = {name: [] for name in readings}
    for o in outcomes:
        by_dataset[o.case.dataset].append(o)
    return by_dataset


def _result(future, case: Case) -> Outcome:
    try:
        return future.result()
    except BrokenProcessPool as exc:
        return Outcome(case, "crashed", f"worker process died: {exc}")


def diff_stats(differences: Iterable[float]) -> dict[str, float]:
    d = np.asarray(list(differences), dtype=float)
    if d.size == 0:
        return {"n": 0, "bias": math.nan, "sd": math.nan, "loa_low": math.nan, "loa_high": math.nan,
                "mae": math.nan, "rmse": math.nan, "max": math.nan}
    bias, sd = float(d.mean()), float(d.std(ddof=1)) if d.size > 1 else math.nan
    return {"n": int(d.size), "bias": bias, "sd": sd, "loa_low": bias - 1.96 * sd, "loa_high": bias + 1.96 * sd,
            "mae": float(np.abs(d).mean()), "rmse": float(np.sqrt((d**2).mean())), "max": float(np.abs(d).max())}


def counts(outcomes: list[Outcome]) -> dict[str, int]:
    return {"images": len(outcomes), "failed": sum(not o.measured for o in outcomes),
            "crashed": sum(o.status == "crashed" for o in outcomes), "warned": sum(bool(o.warnings) for o in outcomes),
            "gross": sum(o.gross for o in outcomes), "silent": sum(o.silent for o in outcomes)}


def _groups(outcomes: list[Outcome]) -> list[tuple[str, str, list[Outcome]]]:
    """(category, scope, outcomes) per category, then the in-scope and out-of-scope totals."""
    by_category: dict[str, list[Outcome]] = {}
    for o in outcomes:
        by_category.setdefault(o.case.category, []).append(o)
    groups = []
    for scope in ("in", "out"):
        part = [(cat, members) for cat, members in sorted(by_category.items())
                if members[0].case.in_scope == (scope == "in")]
        groups += [(cat, scope, members) for cat, members in part]
        if part:
            groups.append((f"all {scope} scope", scope, [o for _, members in part for o in members]))
    return groups


def summarize(dataset: str, outcomes: list[Outcome], contexts: list[Context]) -> list[dict]:
    """Summary rows of one dataset; the "table" key says which table a row belongs to."""
    outcomes = [o for o in outcomes if o.status != "skipped"]
    if not outcomes:
        return []
    rows = []
    exact = outcomes[0].case.truth is not None
    for category, scope, group in _groups(outcomes):
        base = {"dataset": dataset, "category": category, "scope": scope, **counts(group)}
        if exact:
            rows.append({"table": "accuracy", **base, **diff_stats(e for o in group for e in o.side_errors)})
            continue
        measured = [o for o in group if o.measured]
        for ref in group[0].case.references:
            rows.append({"table": "agreement", **base, "reference": ref,
                         **diff_stats(o.mean - o.case.references[ref] for o in measured)})
    if exact:
        bins: dict[int, list[Outcome]] = {}
        for o in outcomes:
            if o.case.in_scope:
                bins.setdefault(min(int(sum(o.case.truth) / 2 // BIN_DEG) * BIN_DEG, 180 - BIN_DEG), []).append(o)
        for low, group in sorted(bins.items()):
            rows.append({"table": "by angle", "dataset": dataset, "category": f"{low}-{low + BIN_DEG} deg",
                         "scope": "in", **counts(group), **diff_stats(e for o in group for e in o.side_errors)})
    in_scope = [o for o in outcomes if o.case.in_scope]
    for flag in sorted({f.split(":")[-1] for o in in_scope for f in o.flags}):
        having = [o for o in in_scope if flag in {f.split(":")[-1] for f in o.flags}]
        rows.append({"table": "flags", "dataset": dataset, "category": flag, "images": len(having),
                     "gross": sum(o.gross for o in having), "close": sum(o.close for o in having)})
    for c in contexts:
        rows.append({"table": "context", "dataset": dataset, "category": c.category, "comparison": c.comparison,
                     "scope": "in" if (dataset, c.category) not in OUT_OF_SCOPE else "out",
                     **diff_stats(c.differences)})
    pooled = [c for c in contexts if (dataset, c.category) not in OUT_OF_SCOPE]
    if pooled:
        rows.append({"table": "context", "dataset": dataset, "category": "all in scope", "scope": "in",
                     "comparison": pooled[0].comparison, **diff_stats(d for c in pooled for d in c.differences)})
    volumes = [(o.volume_ul / o.case.volume_ul - 1) * 100 for o in outcomes
               if o.measured and o.volume_ul is not None and o.case.volume_ul is not None and o.scale_from == "dataset"]
    if volumes:
        rows.append({"table": "volume", "dataset": dataset, "category": "all", "scope": "in",
                     "comparison": "volume minus exact, percent", **diff_stats(volumes)})
    return rows


def _fmt(value: object) -> str:
    if isinstance(value, float):
        return "" if math.isnan(value) else f"{value:.2f}"
    return "" if value is None else str(value)


def _limits(row: dict) -> str:
    return "" if math.isnan(row["loa_low"]) else f"{row['loa_low']:.1f} to {row['loa_high']:.1f}"


COLUMNS: dict[str, list[tuple[str, str | Callable[[dict], str]]]] = {
    "accuracy": [("dataset", "dataset"), ("category", "category"), ("scope", "scope"), ("images", "images"),
                 ("failed", "failed"), ("warned", "warned"), ("MAE", "mae"), ("RMSE", "rmse"), ("max", "max"),
                 ("bias", "bias"), (">10", "gross"), ("silent >10", "silent")],
    "by angle": [("dataset", "dataset"), ("exact angle", "category"), ("images", "images"), ("failed", "failed"),
                 ("warned", "warned"), ("MAE", "mae"), ("RMSE", "rmse"), ("max", "max"), ("bias", "bias"),
                 (">10", "gross"), ("silent >10", "silent")],
    "agreement": [("dataset", "dataset"), ("category", "category"), ("scope", "scope"), ("reference", "reference"),
                  ("images", "images"), ("failed", "failed"), ("warned", "warned"), ("mean diff", "bias"),
                  ("SD", "sd"), ("95% limits", _limits), ("MAE", "mae"), ("max", "max"), (">10", "gross"),
                  ("silent >10", "silent")],
    "context": [("dataset", "dataset"), ("category", "category"), ("comparison", "comparison"), ("n", "n"),
                ("mean diff", "bias"), ("SD", "sd"), ("95% limits", _limits), ("MAE", "mae"), ("max", "max")],
    "overview": [("dataset", "dataset"), ("method", "method"), ("reference", "reference"), ("images", "images"),
                 ("failed", "failed"), ("warned", "warned"), ("MAE", "mae"), ("mean diff", "bias"),
                 ("95% limits", _limits), ("max", "max"), ("silent >10", "silent")],
    "flags": [("dataset", "dataset"), ("flag", "category"), ("images", "images"), (">10", "gross"),
              ("within 2", "close")],
    "volume": [("dataset", "dataset"), ("comparison", "comparison"), ("n", "n"), ("mean", "bias"), ("SD", "sd"),
               ("mean abs", "mae"), ("max abs", "max")],
}
TITLES = {
    "accuracy": "Synthetic images: error against the exact angle, per side (degrees)",
    "by angle": "Synthetic images in scope, by exact angle (degrees)",
    "agreement": "Photographs: dropangle's mean angle minus each reference (degrees)",
    "context": "Context: the references, or another tool, on the same images (degrees)",
    "flags": "Flags on images in scope: how many carry each, of those how many are gross errors and how many are "
             "within 2 degrees",
    "volume": "Drop volume with the dataset's pixel scale",
}


def markdown(rows: list[dict], table: str) -> str:
    columns = COLUMNS[table]
    lines = ["| " + " | ".join(head for head, _ in columns) + " |", "|" + "---|" * len(columns)]
    for row in (r for r in rows if r["table"] == table):
        lines.append("| " + " | ".join(get(row) if callable(get) else _fmt(row.get(get)) for _, get in columns) + " |")
    return "\n".join(lines)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def write_outcomes(outcomes: list[Outcome], path: Path) -> None:
    refs = list(dict.fromkeys(r for o in outcomes for r in o.case.references))
    exact = bool(outcomes) and outcomes[0].case.truth is not None
    fields = ["image", "category", "scope", "status", "left_deg", "right_deg", "mean_deg", "left_uncertainty_deg",
              "right_uncertainty_deg"]
    fields += (["exact_left_deg", "exact_right_deg", "error_left_deg", "error_right_deg"] if exact else
               [f"{p}_{_slug(r)}_deg" for r in refs for p in ("ref", "diff")]
               + ["plausible_low_deg", "plausible_high_deg"])
    fields += ["base_px", "fit_rms_px"]
    fields += ["scale_px_per_mm", "scale_from", "volume_ul", "dataset_volume_ul", "flags", "gross", "silent", "message"]
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fields)
        writer.writeheader()
        for o in outcomes:
            c = o.case
            row = {"image": c.name, "category": c.category, "scope": "in" if c.in_scope else "out", "status": o.status,
                   "left_deg": o.left, "right_deg": o.right, "mean_deg": o.mean,
                   "left_uncertainty_deg": o.uncertainty[0], "right_uncertainty_deg": o.uncertainty[1],
                   "base_px": o.base_px, "fit_rms_px": o.fit_rms_px,
                   "scale_px_per_mm": o.scale_px_per_mm, "scale_from": o.scale_from, "volume_ul": o.volume_ul,
                   "dataset_volume_ul": c.volume_ul, "flags": ";".join(o.flags), "gross": int(o.gross),
                   "silent": int(o.silent), "message": o.message}
            if exact:
                row.update(exact_left_deg=c.truth[0], exact_right_deg=c.truth[1],
                           error_left_deg=o.left - c.truth[0], error_right_deg=o.right - c.truth[1])
            else:
                for r in refs:
                    row[f"ref_{_slug(r)}_deg"] = c.references.get(r)
                    row[f"diff_{_slug(r)}_deg"] = o.mean - c.references[r] if r in c.references else None
                row["plausible_low_deg"], row["plausible_high_deg"] = c.plausible
            writer.writerow({k: _csv_cell(v) for k, v in row.items()})


def _csv_cell(value: object) -> str:
    if isinstance(value, float):
        return "" if math.isnan(value) else f"{value:.4f}"
    return "" if value is None else str(value)


SUMMARY_FIELDS = ["table", "dataset", "category", "scope", "reference", "comparison", "images", "failed", "crashed",
                  "warned", "gross", "silent", "close", "n", "bias", "sd", "loa_low", "loa_high", "mae", "rmse", "max"]


def write_summary(rows: list[dict], path: Path) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, SUMMARY_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: _csv_cell(row.get(k)) for k in SUMMARY_FIELDS})


def report(outcomes: dict[str, list[Outcome]], rows: list[dict], label: str) -> str:
    """The markdown tables of one run, then every crash and confident wrong answer."""
    parts = [f"## {label}"]
    for table, title in TITLES.items():
        if any(r["table"] == table for r in rows):
            parts += [f"### {title}", markdown(rows, table)]
    parts.append(f"### Confident wrong answers (gross error, no warning flag) and crashes\n\n"
                 f"Not counted as warnings: {', '.join(sorted(INFORMATIONAL_FLAGS))}.")
    lines = ["| dataset | images | crashed | silent >10 in scope | silent >10 out of scope |", "|---|---|---|---|---|"]
    listed = []
    for name, results in outcomes.items():
        done = [o for o in results if o.status != "skipped"]
        skipped = len(results) - len(done)
        lines.append(f"| {name} | {len(done)}{f' ({skipped} skipped)' if skipped else ''} | "
                     f"{sum(o.status == 'crashed' for o in done)} | "
                     f"{sum(o.silent and o.case.in_scope for o in done)} | "
                     f"{sum(o.silent and not o.case.in_scope for o in done)} |")
        listed += [o for o in done if o.silent or o.status == "crashed"]
    parts.append("\n".join(lines))
    for o in listed:
        reference = (f"exact {o.case.truth[0]:.1f}/{o.case.truth[1]:.1f}" if o.case.truth is not None else
                     ", ".join(f"{k} {v:.1f}" for k, v in o.case.references.items()))
        what = (o.message if o.status == "crashed" else
                f"measured {o.left:.1f}/{o.right:.1f}, {reference}, flags {';'.join(o.flags) or 'none'}")
        parts.append(f"- {o.case.dataset} {o.case.name} ({o.case.category}, {'in' if o.case.in_scope else 'out of'} "
                     f"scope): {o.status if o.status == 'crashed' else 'silent'}: {what}")
    skipped = {o.message for results in outcomes.values() for o in results if o.status == "skipped"}
    parts += [f"Skipped: {m}" for m in sorted(skipped)]
    return "\n\n".join(parts)


def _positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def main(argv: list[str] | None = None) -> int:
    catalog = fetch.load()
    parser = argparse.ArgumentParser(description="Compare dropangle with the public datasets' reference angles.")
    parser.add_argument("datasets", nargs="*", metavar="dataset",
                        help=f"any of {', '.join(catalog)}; default all fetched")
    parser.add_argument("--method", nargs="+", default=[METHOD_CHOICES[0]], choices=METHOD_CHOICES,
                        help=f"default {METHOD_CHOICES[0]}, dropangle's default")
    parser.add_argument("--scale", choices=("dataset", "none", "both"), default="dataset",
                        help="pass the pixel scale a dataset gives or implies (default), none, or run both ways")
    parser.add_argument("--data", type=Path, default=fetch.DATA,
                        help=f"cache folder of fetch.py (default {fetch.DATA})")
    parser.add_argument("--out", type=Path, default=RESULTS, help=f"folder for the CSV files (default {RESULTS})")
    parser.add_argument("--jobs", type=_positive, default=os.cpu_count(), help="worker processes (default: all cores)")
    args = parser.parse_args(argv)
    unknown = sorted(set(args.datasets) - set(catalog))
    if unknown:
        parser.error(f"unknown dataset {', '.join(unknown)}; choose from {', '.join(catalog)}")
    names = args.datasets or [n for n in catalog if fetch.ready(args.data, catalog, n)]
    missing = [n for n in names if not fetch.ready(args.data, catalog, n)]
    if missing or not names:
        print(f"not fetched: {', '.join(missing) or 'any dataset'}; run benchmark/public/fetch.py first",
              file=sys.stderr)
        return 2
    readings = read(args.data, names)
    args.out.mkdir(parents=True, exist_ok=True)
    overview = []
    for method in args.method:
        for use_scale in {"dataset": (True,), "none": (False,), "both": (True, False)}[args.scale]:
            chosen = {n: r for n, r in readings.items()
                      if use_scale or args.scale == "none" or any(c.scale_px_per_mm or c.volume_ul for c in r[0])}
            outcomes = evaluate(chosen, method, use_scale, args.jobs)
            label = method if use_scale else f"{method}-noscale"
            rows = [row for n in chosen for row in summarize(n, outcomes[n], chosen[n][1])]
            for n in chosen:
                if any(o.status != "skipped" for o in outcomes[n]):
                    write_outcomes(outcomes[n], args.out / f"{n}-{label}.csv")
            if rows:
                write_summary(rows, args.out / f"summary-{label}.csv")
            scale_note = "pixel scale from the dataset where it gives or implies one" if use_scale else "no pixel scale"
            print(report(outcomes, rows, f"method {method}, {scale_note}"), end="\n\n")
            overview += [{**r, "table": "overview", "method": label, "reference": r.get("reference") or "exact angle"}
                         for r in rows if r["category"] == "all in scope" and r["table"] in ("accuracy", "agreement")
                         and r.get("reference") in (None, next(iter(chosen[r["dataset"]][0][0].references), None))]
    overview.sort(key=lambda r: names.index(r["dataset"]))
    print("## Overview, images in scope\n\n" + markdown(overview, "overview"), end="\n\n")
    excluded = [f"- {d} {c}: {why}" for (d, c), why in OUT_OF_SCOPE.items() if d in names]
    if excluded:
        print("Out of scope:\n" + "\n".join(excluded))
    print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
