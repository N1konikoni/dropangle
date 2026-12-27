"""Compare other programs with dropangle on the same images.

    python benchmark/compare_programs.py RESULTS.csv ...   writes benchmark/comparison_paired.csv
    python benchmark/compare_programs.py                   prints the tables of docs/accuracy.md from that file

Programs fail on different images, and an average over everything that one program measured cannot be set beside an
average over what another one measured. So each program is paired with dropangle's `auto`, with nothing given: both
averages are taken over the images that both measured, and on each image over the sides that both measured. How many
images a program was given and how many it measured is kept beside that. benchmark/comparison.csv has the averages over
everything that each program measured.

RESULTS.csv has one row for each image, program, fit and way of finding the substrate line, with the columns INPUT. The
status is "ok", "no line" where the program was given no image because it needs a line that is not known, or anything
else for a failure. The results per image are not in this repository, because they contain readings of other people's
datasets.
"""

from __future__ import annotations

import csv
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

PAIRED = Path(__file__).resolve().parent / "comparison_paired.csv"
INPUT = ["dataset", "image", "program", "fit", "substrate_line", "source", "status", "left", "right", "reference"]
KEY = ["dataset", "program", "fit", "substrate_line", "source"]
PHOTOGRAPHS = {"repo", "haze", "paired", "pompffe"}  # one reading per drop to compare with, so one value per image
OWN = {"auto, no scale"}  # the fit of dropangle that the others are paired with
BOOTSTRAPS = 2000


def errors(row: dict, sides: list[str]) -> np.ndarray:
    values = np.array([float(row[side]) for side in sides])
    return (values.mean(keepdims=True) if row["dataset"] in PHOTOGRAPHS else values) - float(row["reference"])


def same_images(program: dict[str, dict], own: dict[str, dict]) -> list[tuple[np.ndarray, np.ndarray]]:
    """The errors of both programs on each image that both measured, over the sides that both measured."""
    out = []
    for image in sorted(program.keys() & own.keys()):
        a, b = program[image], own[image]
        if sides := [side for side in ("left", "right") if a[side] and b[side]]:
            out.append((errors(a, sides), errors(b, sides)))
    return out


def statistics(pairs: list[tuple[np.ndarray, np.ndarray]]) -> dict:
    """Of the program and, with dropangle_ in front, of dropangle. The interval of the difference between the two
    average errors is a 95 % bootstrap over images, each drawn with both of its results."""
    out: dict = {"measured_by_both": len(pairs), "values": sum(len(a) for a, _ in pairs)}
    for who, errs in (("", [a for a, _ in pairs]), ("dropangle_", [b for _, b in pairs])):
        size = np.abs(np.concatenate(errs))
        out |= {who + "mae_deg": size.mean(), who + "median_deg": np.median(size),
                who + "bias_deg": np.concatenate(errs).mean(),
                who + "images_over_10_deg": sum(np.abs(e).max() > 10 for e in errs),
                who + "values_over_10_deg": int((size > 10).sum())}
    total = np.array([[len(a), np.abs(a).sum(), np.abs(b).sum()] for a, b in pairs])
    drawn = total[np.random.default_rng(1).integers(0, len(pairs), (BOOTSTRAPS, len(pairs)))].sum(axis=1)
    low, high = np.percentile((drawn[:, 1] - drawn[:, 2]) / drawn[:, 0], [2.5, 97.5])
    return out | {"mae_difference_low": low, "mae_difference_high": high}


def pair(rows: list[dict]) -> list[dict]:
    """One row of comparison_paired.csv for each program, fit and way of finding the line that shares three images."""
    tried: dict[tuple, dict[str, dict]] = defaultdict(dict)
    for row in rows:
        if row["status"] != "no line":
            tried[tuple(row[k] for k in KEY)][row["image"]] = row
    ok = {key: {i: r for i, r in images.items() if r["status"] == "ok"} for key, images in tried.items()}
    own = {key[0]: key for key in ok if key[1].startswith("dropangle") and key[2] in OWN}
    out = []
    for key, measured in sorted(ok.items()):
        ours = own[key[0]]
        pairs = same_images(measured, ok[ours])
        if key != ours and len(pairs) >= 3:
            out.append(dict(zip(KEY, key, strict=True)) | {
                "paired_with": ours[1], "images": len(tried[key]), "measured": len(measured),
                "dropangle_measured": len(ok[ours].keys() & tried[key].keys())} | statistics(pairs))
    return out


GIVEN, FOUND, CROP = "given", "found by the program", "found by the program in a crop around the drop"
LIBREDROP, OPENDROP, ML = "LibreDrop 0.2.26 (288b4d0)", "OpenDrop 61b227b", "OpenDrop-ML 436d9d2"
ELLIPSE, SOREC = "ContactAngle.py cb7511e", "SOREC Contact Angle Analyzer v2.2"
SYNTHETIC = [("LibreDrop 0.2.26, Young-Laplace, nothing given", LIBREDROP, "Young-Laplace", FOUND),
             ("OpenDrop 61b227b, line given", OPENDROP, "circle through the lowest quarter", GIVEN),
             ("SOREC v2.2, as published by its authors", SOREC, "Young-Laplace", FOUND),
             ("OpenDrop-ML 436d9d2, neural network", ML, "neural network", FOUND),
             ("ContactAngle.py cb7511e, ellipse, nothing given", ELLIPSE, "ellipse", FOUND),
             ("CASTA 956158c, nothing given", "CASTA 956158c", "recommended", FOUND),
             ("A quadratic at the contact point, line given", "plain least-squares fit", "polynomial", GIVEN),
             ("An ellipse, line given", "plain least-squares fit", "ellipse", GIVEN)]
RAISED = "given, raised by 1 % of the base width"
PHOTOGRAPHED = [("LibreDrop, Young-Laplace, on a crop", LIBREDROP, "Young-Laplace", CROP),
                ("OpenDrop, given dropangle's line, raised by 1 % of the base width", OPENDROP,
                 "circle through the lowest quarter", RAISED),
                ("ContactAngle.py, ellipse, on a crop", ELLIPSE, "ellipse", CROP),
                ("CASTA, nothing given", "CASTA 956158c", "recommended", FOUND),
                ("SOREC v2.2, as published", SOREC, "Young-Laplace", FOUND)]
SETS = [("repo", "This repository, ImageJ"), ("haze", "Haze, ImageJ ellipse"), ("paired", "Paired, SmartDrop"),
        ("pompffe", "POM/PTFE, goniometer")]


FIRST_LOOK = {
    "neural network": "OpenDrop-ML, neural network, trained by its authors on synthetic outlines of this kind",
    "Young-Laplace": "OpenDrop-ML, Young-Laplace", "ellipse": "OpenDrop-ML, ellipse", "circle": "OpenDrop-ML, circle"}


def tables(rows: list[dict]) -> dict[str, str]:
    """The tables of docs/accuracy.md, from the rows of comparison_paired.csv."""
    at = {tuple(r[k] for k in KEY[:4]): r for r in rows}

    def both(r: dict, name: str, digits: int) -> str:
        return f"{float(r[name]):.{digits}f} / {float(r['dropangle_' + name]):.{digits}f}"

    unseen = {r["fit"]: r for r in rows if r["dataset"] == "opendrop-ml"}
    first = unseen["auto"]
    lines = [("dropangle 1.0.0, first look", first, ""), ("dropangle 1.1.0", first, "dropangle_"),
             *((label, unseen[fit], "") for fit, label in FIRST_LOOK.items())]
    out = {"unseen images": "| program | average error | median error | sides more than 10° off |\n|---|---|---|---|\n"
           + "".join(f"| {label} | {float(r[who + 'mae_deg']):.2f} | {float(r[who + 'median_deg']):.2f} | "
                     f"{r[who + 'values_over_10_deg']} |\n" for label, r, who in lines)}
    head = "| program | tried | measured | by both | average error | median error | images over 10° off |\n"
    for dataset in ("sorec", "alkhalid"):
        out[dataset] = head + "|---|---|---|---|---|---|---|\n" + "".join(
            f"| {label} | {r['images']} | {r['measured']} | {r['measured_by_both']} | {both(r, 'mae_deg', 2)} | "
            f"{both(r, 'median_deg', 2)} | {both(r, 'images_over_10_deg', 0)} |\n"
            for label, *key in SYNTHETIC if (r := at.get((dataset, *key))))
    out["photographs"] = ("| photographs, reference | program | tried | measured | by both | average difference |\n"
                          "|---|---|---|---|---|---|\n") + "".join(
        f"| {name} | {label} | {r['images']} | {r['measured']} | {r['measured_by_both']} | {both(r, 'mae_deg', 1)} |\n"
        for dataset, name in SETS for label, *key in PHOTOGRAPHED if (r := at.get((dataset, *key))))
    return out


def main(argv: list[str]) -> int:
    if argv:
        rows = [row for path in argv for row in csv.DictReader(open(path, newline="", encoding="utf-8"))]
        paired = pair(rows)
        with open(PAIRED, "w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, list(paired[0]))
            writer.writeheader()
            writer.writerows({k: f"{v:.4f}" if isinstance(v, float) else v for k, v in row.items()} for row in paired)
    with open(PAIRED, newline="", encoding="utf-8") as fh:
        for name, table in tables(list(csv.DictReader(fh))).items():
            print(f"{name}\n\n{table}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
