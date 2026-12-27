"""How large the errors are, and how well the stated uncertainty and the warnings tell, from run.py's results:

    python benchmark/public/run.py
    python benchmark/public/calibration.py [--method auto] [--results FOLDER]

On the synthetic sets every side is compared with its exact angle, so the numbers are errors. On photographs the
mean angle is compared with another program's or instrument's, and its uncertainty is the larger one of the two
sides. Those numbers are differences: the other method's error, and any bias between the two methods, are part of
them, so a photograph outside its uncertainty does not show that dropangle is wrong. Images out of scope are left
out. Brackets hold 95 % intervals: bootstrap over the images for means, Wilson for shares.
"""

from __future__ import annotations

import argparse
import csv
import math
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent.parent)]

from dropangle.types import INFORMATIONAL_FLAGS  # noqa: E402

REFERENCES = {"haze": "imagej_ellipse", "paired": "smartdrop", "pompffe": "goniometer_mean_of_12_drops"}
"""The column of each photograph set that dropangle is compared with; the synthetic sets have exact angles."""
BINS = {
    "stated uncertainty, degrees": ("uncertainty", (0, 0.3, 0.6, 1, 2, 4, math.inf)),
    "reference angle, degrees": ("reference", (0, 30, 60, 90, 120, 150, 180)),
    "drop width at the substrate, px": ("base_px", (0, 100, 200, 400, math.inf)),
    "distance of the outline from the fit (RMS), px": ("fit_rms_px", (0, 0.05, 0.1, 0.2, 0.5, math.inf)),
}
RESAMPLES = 2000


@dataclass(frozen=True)
class Reading:
    """One side of a synthetic drop, or the mean angle of a photographed one."""

    dataset: str
    image: str
    difference: float
    uncertainty: float
    reference: float
    base_px: float
    fit_rms_px: float
    warned: bool


def read(path: Path, dataset: str) -> tuple[list[Reading], int]:
    """The readings of one results file, and how many of its images failed."""
    with open(path, newline="", encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh) if r["scope"] == "in"]
    readings = []
    for r in rows:
        if dataset in REFERENCES:
            found = [("mean", f"ref_{REFERENCES[dataset]}_deg", max(_number(r[f"{s}_uncertainty_deg"], 0.0)
                                                                    for s in ("left", "right")))]
        else:
            found = [(s, f"exact_{s}_deg", _number(r[f"{s}_uncertainty_deg"])) for s in ("left", "right")]
        warned = any(f.split(":")[-1] not in INFORMATIONAL_FLAGS for f in r["flags"].split(";") if f)
        for what, reference, uncertainty in found:
            if r[f"{what}_deg"] and r[reference]:
                truth = float(r[reference])
                readings.append(Reading(dataset, r["image"], float(r[f"{what}_deg"]) - truth, uncertainty, truth,
                                        _number(r["base_px"]), _number(r["fit_rms_px"]), warned))
    return readings, sum(r["status"] not in ("ok", "one side") for r in rows)


def _number(text: str, missing: float = math.nan) -> float:
    return float(text) if text else missing


def bootstrap(readings: list[Reading], value) -> tuple[float, float]:
    """The 95 % interval of value(differences) when the images are drawn anew."""
    if len(readings) < 3:
        return math.nan, math.nan
    rng = np.random.default_rng(0)
    d = np.array([r.difference for r in readings])
    _, image = np.unique([r.image for r in readings], return_inverse=True)
    members = [np.flatnonzero(image == k) for k in range(image.max() + 1)]
    drawn = [value(d[np.concatenate([members[k] for k in rng.integers(0, len(members), len(members))])])
             for _ in range(RESAMPLES)]
    return tuple(np.percentile(drawn, (2.5, 97.5)))


def wilson(count: int, n: int) -> tuple[float, float]:
    """The 95 % interval of a share."""
    if n == 0:
        return math.nan, math.nan
    z, p = 1.96, count / n
    middle, half = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (middle - half) / (1 + z * z / n), (middle + half) / (1 + z * z / n)


def _share(count: int, n: int) -> str:
    low, high = wilson(count, n)
    return f"{100 * count / n:.0f} [{100 * low:.0f}, {100 * high:.0f}]" if n else ""


def _mean(values: np.ndarray) -> str:
    return f"{values.mean():.2f}" if values.size else ""


def accuracy(sets: dict[str, tuple[list[Reading], int]]) -> str:
    lines = ["| dataset | compared | failed | MAE | bias | RMSE | median | P90 | P95 | within 1x, % | within 2x, % "
             "| warned, % | MAE, no warning | MAE, warned |", "|" + "---|" * 14]
    for name, (readings, failed) in sets.items():
        d = np.array([r.difference for r in readings])
        a, u, w = np.abs(d), np.array([r.uncertainty for r in readings]), np.array([r.warned for r in readings])
        mae = bootstrap(readings, lambda x: np.abs(x).mean())
        bias = bootstrap(readings, np.mean)
        lines.append(f"| {name} | {len(d)} | {failed} | {a.mean():.2f} [{mae[0]:.2f}, {mae[1]:.2f}] "
                     f"| {d.mean():+.2f} [{bias[0]:+.2f}, {bias[1]:+.2f}] | {np.sqrt((d**2).mean()):.2f} "
                     f"| {np.median(a):.2f} | {np.percentile(a, 90):.2f} | {np.percentile(a, 95):.2f} "
                     f"| {_share(int((a <= u).sum()), len(a))} | {_share(int((a <= 2 * u).sum()), len(a))} "
                     f"| {100 * w.mean():.0f} | {_mean(a[~w])} | {_mean(a[w])} |")
    return "\n".join(lines)


def binned(readings: list[Reading], key: str, edges: tuple[float, ...]) -> str:
    lines = ["| range | compared | MAE | bias | RMSE | RMS uncertainty | within 1x, % | within 2x, % | warned, % |",
             "|" + "---|" * 9]
    values = np.array([getattr(r, key) for r in readings])
    for low, high in zip(edges, edges[1:], strict=False):
        chosen = [r for r, v in zip(readings, values, strict=True) if low <= v < high]
        if not chosen:
            continue
        d, u = np.array([r.difference for r in chosen]), np.array([r.uncertainty for r in chosen])
        a, name = np.abs(d), f"{low:g} and more" if math.isinf(high) else f"{low:g} to {high:g}"
        lines.append(f"| {name} | {len(d)} | {a.mean():.2f} | {d.mean():+.2f} | {np.sqrt((d**2).mean()):.2f} "
                     f"| {np.sqrt((u**2).mean()):.2f} | {_share(int((a <= u).sum()), len(a))} "
                     f"| {_share(int((a <= 2 * u).sum()), len(a))} | {100 * np.mean([r.warned for r in chosen]):.0f} |")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Accuracy and calibration of the uncertainty, from run.py's results.")
    parser.add_argument("--method", default="auto", help="which results: auto (default), auto-noscale, circle, ...")
    parser.add_argument("--results", type=Path, default=HERE / "results", help="folder that run.py wrote")
    args = parser.parse_args(argv)
    sets = {name: read(path, name) for name in ("sorec", "alkhalid", *REFERENCES)
            if (path := args.results / f"{name}-{args.method}.csv").exists()}
    if not sets:
        print(f"no results of method {args.method} in {args.results}; run benchmark/public/run.py first",
              file=sys.stderr)
        return 2
    print(f"## {args.method}\n\n{accuracy(sets)}")
    for title, chosen in (("Synthetic images", [n for n in sets if n not in REFERENCES]),
                          ("Photographs", [n for n in sets if n in REFERENCES])):
        readings = [r for name in chosen for r in sets[name][0]]
        for what, (key, edges) in BINS.items() if readings else ():
            print(f"\n### {title}, by {what}\n\n{binned(readings, key, edges)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
