"""Measure the benchmark images and compare them with the manual ImageJ reference angles.

    python benchmark/run_benchmark.py         both blocks below; writes benchmark/results.csv
    python benchmark/run_benchmark.py --cv    also chooses the circle fit window by
                                              leave-one-condition-out cross-validation

Two blocks. The circle method against the labels is the regression guard of acceptance
criterion B1. Method auto with each image's nominal volume (4, 8 or 12 uL, from the file name)
fits Young-Laplace with the pixel scale that volume gives. The labels were drawn by hand, as tangents
at the contact points. Even so they agree with circles, which leave out gravity, and Young-Laplace
sits above them by about the amount that a circle reads low; gravity_study.py compares the two and
shows what that leaves open.

A condition is one substrate and drop volume (six of them, seven labelled shots each). The
cross-validation picks, for each held-out condition, the window (start, end as fractions of the
drop height H) with the lowest per-side MAE on the other five conditions, then scores that window
on the held-out one. The pooled held-out errors are the cross-validated score.
"""

from __future__ import annotations

import argparse
import csv
import math
import re
import sys
from dataclasses import dataclass
from itertools import product
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from dropangle.api import Failure, expand_paths, measure_many  # noqa: E402
from dropangle.baseline import fit_baseline  # noqa: E402
from dropangle.fitting import CIRCLE_WINDOW, fit_side  # noqa: E402
from dropangle.imageio import read_gray  # noqa: E402
from dropangle.profile import make_profile  # noqa: E402
from dropangle.scene import View  # noqa: E402
from dropangle.silhouette import find_silhouette  # noqa: E402
from dropangle.types import MeasurementError, MethodChoice, Profile  # noqa: E402

IMAGES = HERE / "images"
REFERENCE = HERE / "imagej_reference.csv"
RESULTS = HERE / "results.csv"
QUANTITIES = ("mean", "left", "right")
CV_STARTS = (0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40)
CV_ENDS = (0.40, 0.50, 0.60, 0.70, 0.80, 0.90, 0.95, 1.00)

Window = tuple[float, float]
Angles = dict[str, float]


@dataclass(frozen=True)
class Row:
    """One benchmark image: measured and reference angles (nan when absent), flags and error."""

    image: str
    condition: str
    measured: Angles
    uncertainty: tuple[float, float]
    reference: Angles | None
    flags: str = ""
    error: str = ""
    scale_px_per_mm: float = math.nan

    def errors(self) -> Angles:
        return {q: self.measured[q] - self.reference[q] for q in QUANTITIES}


def condition_of(image: str) -> str:
    """'cfrp-12ul-3' -> 'CFRP 12 uL'."""
    match = re.fullmatch(r"([a-z]+)-(\d+)ul-\d+", image)
    return f"{match[1].upper()} {match[2]} uL" if match else "other"


def nominal_volume(image: str) -> float:
    """'cfrp-12ul-3' -> 12.0, the pipetted volume in uL."""
    match = re.fullmatch(r"[a-z]+-(\d+)ul-\d+", image)
    if match is None:
        raise ValueError(f"no volume in the image name {image!r}")
    return float(match[1])


def read_reference(path: Path = REFERENCE) -> dict[str, Angles]:
    with open(path, newline="") as fh:
        return {r["image"]: {"left": float(r["left_deg"]), "right": float(r["right_deg"]),
                             "mean": float(r["mean_deg"])} for r in csv.DictReader(fh)}


def _angles(left: float, right: float) -> Angles:
    return {"left": left, "right": right, "mean": (left + right) / 2}


def run(images: Path = IMAGES, reference: Path = REFERENCE, *, method: MethodChoice = "circle",
        nominal_volumes: bool = False) -> list[Row]:
    """Measure every image in the folder with the given method and, with nominal_volumes, each
    image's nominal volume. An image fails when it raises or when either side could not be fitted."""
    refs = read_reference(reference)
    rows = []
    for path in expand_paths(images):
        name = path.stem
        (result,) = measure_many(path, method=method, volume_ul=nominal_volume(name) if nominal_volumes else None)
        if isinstance(result, Failure) or result.left is None or result.right is None:
            message = result.message if isinstance(result, Failure) else "one side failed"
            rows.append(Row(name, condition_of(name), _angles(math.nan, math.nan), (math.nan, math.nan),
                            refs.get(name), error=message))
            continue
        sides = (result.left, result.right)
        flags = set(result.flags).union(*(s.flags for s in sides))
        rows.append(Row(name, condition_of(name), _angles(*(s.angle_deg for s in sides)),
                        tuple(s.uncertainty_deg for s in sides), refs.get(name), ";".join(sorted(flags)),
                        scale_px_per_mm=result.scale_px_per_mm or math.nan))
    return rows


def stats(errors: list[float]) -> dict[str, float]:
    signed = np.asarray(errors, dtype=float)
    e = np.abs(signed)
    if e.size == 0 or np.isnan(e).any():
        return {"n": int(e.size), "mae": math.nan, "rmse": math.nan, "max": math.nan, "bias": math.nan}
    return {"n": int(e.size), "mae": float(e.mean()), "rmse": float(np.sqrt((e**2).mean())), "max": float(e.max()),
            "bias": float(signed.mean())}


def summarize(rows: list[Row]) -> dict[str, dict[str, dict[str, float]]]:
    """{condition or 'overall': {quantity: {n, mae, rmse, max}}} over the labelled, measured images."""
    labelled = [r for r in rows if r.reference is not None and not r.error]
    groups = {"overall": labelled}
    for r in labelled:
        groups.setdefault(r.condition, []).append(r)
    return {name: {q: stats([r.errors()[q] for r in group]) for q in QUANTITIES}
            for name, group in sorted(groups.items(), key=lambda kv: (kv[0] == "overall", kv[0]))}


def failures(rows: list[Row]) -> list[Row]:
    return [r for r in rows if r.error]


def print_summary(summary: dict[str, dict[str, dict[str, float]]], title: str) -> None:
    print(title)
    head = "".join(f"{q + ' MAE/RMSE/max':>24}" for q in QUANTITIES)
    print(f"{'condition':<14}{'n':>4}{head}{'mean bias':>11}")
    for name, by_q in summary.items():
        cells = "".join(f"{s['mae']:>10.2f}{s['rmse']:>7.2f}{s['max']:>7.2f}" for s in by_q.values())
        print(f"{name:<14}{by_q['mean']['n']:>4}{cells}{by_q['mean']['bias']:>+11.2f}")


def print_scales(rows: list[Row]) -> None:
    """Pixel scale from the nominal volumes per condition: one camera should give one scale."""
    by_condition: dict[str, list[float]] = {}
    for r in rows:
        if not r.error:
            by_condition.setdefault(r.condition, []).append(r.scale_px_per_mm)
    print("px/mm from the nominal volume (mean +- SD per condition): " + "; ".join(
        f"{c} {np.mean(v):.0f} +- {np.std(v):.0f}" for c, v in sorted(by_condition.items())))


def _fmt(value: float | None) -> str:
    return "" if value is None or math.isnan(value) else f"{value:.2f}"


def write_results(rows: list[Row], path: Path, cv: dict[str, tuple[Window, Angles]] | None = None,
                  volume_rows: list[Row] | None = None) -> None:
    """One line per image: the circle rows, their reference and error, the cross-validated window
    with cv, and the auto rows with the nominal volume (yl_*) with volume_rows."""
    fields = ["image", "condition"]
    fields += [f"{q}_deg" for q in QUANTITIES] + ["left_uncertainty_deg", "right_uncertainty_deg"]
    fields += [f"ref_{q}_deg" for q in QUANTITIES] + [f"err_{q}_deg" for q in QUANTITIES]
    if cv is not None:
        fields += ["cv_window", "cv_left_deg", "cv_right_deg", "cv_mean_deg"]
    if volume_rows is not None:
        fields += [f"yl_{q}_deg" for q in QUANTITIES] + ["yl_scale_px_per_mm", "yl_error"]
    volume_by_image = {r.image: r for r in volume_rows or []}
    fields += ["flags", "error"]
    with open(path, "w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for r in rows:
            out = {"image": r.image, "condition": r.condition, "flags": r.flags, "error": r.error}
            for q in QUANTITIES:
                out[f"{q}_deg"] = _fmt(r.measured[q])
                out[f"ref_{q}_deg"] = _fmt(r.reference[q] if r.reference else None)
                out[f"err_{q}_deg"] = _fmt(r.errors()[q] if r.reference else None)
            out["left_uncertainty_deg"], out["right_uncertainty_deg"] = map(_fmt, r.uncertainty)
            if cv is not None and r.image in cv:
                window, angles = cv[r.image]
                out["cv_window"] = f"{window[0]:.2f}-{window[1]:.2f}"
                for q in QUANTITIES:
                    out[f"cv_{q}_deg"] = _fmt(angles[q])
            if (v := volume_by_image.get(r.image)) is not None:
                for q in QUANTITIES:
                    out[f"yl_{q}_deg"] = _fmt(v.measured[q])
                out["yl_scale_px_per_mm"], out["yl_error"] = _fmt(v.scale_px_per_mm), v.error
            writer.writerow(out)


def _profiles(images: Path, names: list[str]) -> dict[str, Profile]:
    out = {}
    for name in names:
        gray = read_gray(images / f"{name}.png")
        view = View(gray)
        silhouette = find_silhouette(view)
        out[name] = make_profile(silhouette, fit_baseline(view, silhouette))
    return out


def _window_angles(profile: Profile, window: Window) -> Angles:
    sides = []
    for side in ("left", "right"):
        try:
            sides.append(fit_side(profile, side, "circle", window=window).angle_deg)
        except MeasurementError:
            sides.append(math.nan)
    return _angles(*sides)


def _side_mae(names: list[str], angles: dict[str, Angles], refs: dict[str, Angles]) -> float:
    errors = [angles[n][s] - refs[n][s] for n in names for s in ("left", "right")]
    return stats(errors)["mae"]


def cross_validate(images: Path = IMAGES, reference: Path = REFERENCE, starts: tuple[float, ...] = CV_STARTS,
                   ends: tuple[float, ...] = CV_ENDS) -> dict:
    """Leave-one-condition-out choice of the circle window.

    Returns {'folds': [{condition, window, train_side_mae, test: {quantity: stats}}],
    'score': {quantity: stats} over all held-out images, 'predictions': {image: (window, angles)},
    'full_window': the window chosen on all conditions, 'default': {quantity: stats} of
    CIRCLE_WINDOW in-sample}.
    """
    refs = read_reference(reference)
    names = sorted(refs)
    profiles = _profiles(images, names)
    windows = [(a, b) for a, b in product(starts, ends) if b - a >= 0.3]
    table = {w: {n: _window_angles(profiles[n], w) for n in names} for w in windows}
    conditions = sorted({condition_of(n) for n in names})

    def best(train: list[str]) -> tuple[Window, float]:
        scored = [(w, _side_mae(train, table[w], refs)) for w in windows]
        return min((ws for ws in scored if not math.isnan(ws[1])), key=lambda ws: ws[1])

    folds, predictions = [], {}
    for held_out in conditions:
        test = [n for n in names if condition_of(n) == held_out]
        window, train_mae = best([n for n in names if condition_of(n) != held_out])
        for n in test:
            predictions[n] = (window, table[window][n])
        folds.append({"condition": held_out, "window": window, "train_side_mae": train_mae,
                      "test": {q: stats([table[window][n][q] - refs[n][q] for n in test]) for q in QUANTITIES}})
    score = {q: stats([predictions[n][1][q] - refs[n][q] for n in names]) for q in QUANTITIES}
    default = (table[CIRCLE_WINDOW] if CIRCLE_WINDOW in table
               else {n: _window_angles(profiles[n], CIRCLE_WINDOW) for n in names})
    return {"folds": folds, "score": score, "predictions": predictions, "full_window": best(names)[0],
            "default": {q: stats([default[n][q] - refs[n][q] for n in names]) for q in QUANTITIES}}


def print_cv(cv: dict) -> None:
    print("\nLeave-one-condition-out choice of the circle window (start, end as fractions of H)")
    print(f"{'held out':<14}{'window':>12}{'train side MAE':>16}{'test mean MAE':>15}{'test side MAE':>15}")
    for f in cv["folds"]:
        side = np.mean([f["test"]["left"]["mae"], f["test"]["right"]["mae"]])
        print(f"{f['condition']:<14}{f['window'][0]:>6.2f}-{f['window'][1]:.2f}{f['train_side_mae']:>16.3f}"
              f"{f['test']['mean']['mae']:>15.3f}{side:>15.3f}")
    print("cross-validated score   " + "  ".join(
        f"{q} MAE {s['mae']:.3f} RMSE {s['rmse']:.3f} max {s['max']:.2f}" for q, s in cv["score"].items()))
    w = cv["full_window"]
    print(f"window chosen on all six conditions: {w[0]:.2f}-{w[1]:.2f}; "
          f"current default {CIRCLE_WINDOW[0]:.2f}-{CIRCLE_WINDOW[1]:.2f} in-sample: " + "  ".join(
              f"{q} MAE {s['mae']:.3f}" for q, s in cv["default"].items()))


def _print_failures(rows: list[Row]) -> None:
    failed = failures(rows)
    print(f"failures: {len(failed)} of {len(rows)} images")
    for r in failed:
        print(f"  {r.image}: {r.error}")


def _floats(text: str) -> tuple[float, ...]:
    return tuple(float(v) for v in text.split(","))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare dropangle with the manual ImageJ reference angles.")
    parser.add_argument("--images", type=Path, default=IMAGES)
    parser.add_argument("--reference", type=Path, default=REFERENCE)
    parser.add_argument("--out", type=Path, default=RESULTS)
    parser.add_argument("--cv", action="store_true", help="choose the circle window by leave-one-condition-out "
                                                          "cross-validation and report its score")
    parser.add_argument("--starts", type=_floats, default=CV_STARTS, help="window starts to try, comma separated")
    parser.add_argument("--ends", type=_floats, default=CV_ENDS, help="window ends to try, comma separated")
    args = parser.parse_args(argv)

    rows = run(args.images, args.reference, method="circle")
    print_summary(summarize(rows), "circle against ImageJ, the B1 guard in docs/SPEC.md (degrees)")
    _print_failures(rows)
    volume_rows = run(args.images, args.reference, method="auto", nominal_volumes=True)
    print()
    print_summary(summarize(volume_rows), "auto with the nominal volume (Young-Laplace) against ImageJ (degrees)")
    _print_failures(volume_rows)
    print_scales(volume_rows)
    print("Young-Laplace sits above the labels, which were drawn by hand, by about the amount that a circle reads low "
          "on drops flattened by gravity; benchmark/gravity_study.py compares the two. This does not say which is "
          "right.")
    cv = None
    if args.cv:
        cv = cross_validate(args.images, args.reference, args.starts, args.ends)
        print_cv(cv)
    write_results(rows, args.out, cv["predictions"] if cv else None, volume_rows)
    print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
