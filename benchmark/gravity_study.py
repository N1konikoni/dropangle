"""How much of the difference between dropangle and the manual angles of the 48 photographs gravity can account for, and
whether the uncertainty of dropangle's gravity estimate has the right size.

    python benchmark/gravity_study.py        prints the numbers of docs/accuracy.md, about 1 minute on 4 cores

Four questions, none of which uses an angle as if it were true:

1. How much lower than the contact angle does a circle through one side of a water drop read, for drops of the
   volumes and angles of the photographs? Computed here from the Young-Laplace equation, without dropangle's
   profiles or fits.
2. Is that what separates dropangle from the manual angles? If the manual angles were true tangents at the contact
   point, the difference would not depend on the predicted error (slope 0); if they followed the drop like a circle,
   the slope would be 1. This prediction uses the angle and the volume that dropangle measured on each drop, and the
   difference contains the same angle. An error of that angle moves both, so they can look related without a cause.
   The control predicts the error from the nominal volume and one angle for all drops, TYPICAL_DEG. Nothing that
   dropangle measured enters it. It does not give the true angles either, and anything else that grows with the volume
   would look the same.
3. What gravity do the outlines ask for by themselves? The camera did not move, so all photographs share one scale.
   The scale from the curvature of the outlines is compared with the scale from the drop volumes. A circle assumes no
   gravity.
4. Without a scale dropangle estimates gravity from the outline. The same photograph measured with its scale differs
   in nothing else, so the change of the angle shows whether the stated uncertainty of that estimate has the right
   size.
"""

from __future__ import annotations

import math
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from scipy import stats
from scipy.integrate import solve_ivp
from scipy.optimize import brentq, least_squares

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from run_benchmark import IMAGES, condition_of, nominal_volume, read_reference  # noqa: E402

from dropangle import WATER, measure  # noqa: E402
from dropangle.fitting import SHAPE_ROOT_BETA, SHAPE_START, _shape_curves, shape_gravity  # noqa: E402

CAPILLARY_MM = WATER.capillary_length_m * 1e3
WINDOW = (0.25, 0.95)
TYPICAL_DEG = 72.0  # near the mean of the manual angles, 71.1; the control says much the same with 60 or 78
BOOTSTRAPS = 1000


def drop_profile(volume_ul: float, angle_deg: float) -> tuple[np.ndarray, np.ndarray]:
    """Right half (x, h) in mm of a water drop with this volume and contact angle, evenly spaced along the arc.
    The Young-Laplace equation is integrated over the tangent angle, together with the volume."""
    end = math.radians(angle_deg)

    def solve(b: float):
        def slopes(phi: float, y: np.ndarray) -> list[float]:
            x, z, _ = y
            curvature = 2 / b + z / CAPILLARY_MM**2 - (math.sin(phi) / x if x > 1e-12 else 1 / b)
            return [math.cos(phi) / curvature, math.sin(phi) / curvature, math.pi * x * x * math.sin(phi) / curvature]

        return solve_ivp(slopes, (1e-4, end), [b * 1e-4, 0.0, 0.0], rtol=1e-10, atol=1e-13, dense_output=True)

    b = brentq(lambda b: solve(b).y[2, -1] - volume_ul, 0.2, 60.0)
    x, z, _ = solve(b).sol(np.linspace(1e-4, end, 3000))
    arc = np.r_[0.0, np.cumsum(np.hypot(np.diff(x), np.diff(z)))]
    even = np.linspace(0.0, arc[-1], 1500)
    return np.interp(even, arc, x), z[-1] - np.interp(even, arc, z)


def circle_error(volume_ul: float, angle_deg: float) -> float:
    """The contact angle minus what a circle through one side reads, fitted over WINDOW of the drop's height."""
    x, h = drop_profile(volume_ul, angle_deg)
    keep = (h >= WINDOW[0] * h[0]) & (h <= WINDOW[1] * h[0])
    x, h, top = x[keep], h[keep], h[0]
    _, centre, radius = least_squares(lambda p: np.hypot(x - p[0], h - p[1]) - p[2], [0.0, top - x[-1], x[-1]]).x
    return angle_deg - math.degrees(math.acos(-centre / radius))


def control_errors(names: list[str]) -> np.ndarray:
    """circle_error of each photograph's nominal volume at TYPICAL_DEG. It takes names only: no measurement enters."""
    errors = {v: circle_error(v, TYPICAL_DEG) for v in {nominal_volume(name) for name in names}}
    return np.array([errors[nominal_volume(name)] for name in names])


def study(path: Path) -> dict:
    """What the questions need of one photograph."""
    volume = nominal_volume(path.stem)
    scaled, free = measure(path, volume_ul=volume), measure(path)
    gravity = shape_gravity(free.profile, CAPILLARY_MM)
    curves = _shape_curves(free.profile, SHAPE_START, SHAPE_ROOT_BETA)
    return {"name": path.stem, "scale": scaled.scale_px_per_mm, "volume": volume,
            "circle": measure(path, method="circle").mean_deg,
            "curves": {side: (c.x, c.ssr / c.n) for side, c in curves.items()}, "free": free.mean_deg,
            "gravity": [(getattr(free, s).angle_deg - getattr(scaled, s).angle_deg, gravity.angle_sd_deg[s])
                        for s in ("left", "right")]}


def with_scale(job: tuple[Path, float]) -> tuple[str, float, float]:
    path, scale = job
    m = measure(path, scale_px_per_mm=scale)
    return path.stem, m.mean_deg, m.volume_ul


def outline_scale(rows: list[dict], logs: np.ndarray) -> float:
    """The scale at which Young-Laplace drops of water fit all outlines of rows best, in px/mm."""
    total = np.zeros_like(logs)
    for row in rows:
        for x, mse in row["curves"].values():
            rising = np.r_[True, np.diff(x) > 0]
            misfit = np.interp(np.exp(logs), x[rising], mse[rising], left=np.inf, right=np.inf)
            total += misfit / misfit.min()
    return math.exp(-logs[np.argmin(total)]) / CAPILLARY_MM


def describe(name: str, difference: np.ndarray) -> None:
    size = np.abs(difference)
    print(f"  {name:44s}{len(size):4d}{size.mean():7.2f}{difference.mean():+8.2f}{difference.std(ddof=1):7.2f}"
          f"{np.median(size):8.2f}{np.percentile(size, 90):7.2f}{size.max():7.2f}{np.sum(difference > 0):6d}")


def trend(name: str, volumes: np.ndarray, y: np.ndarray) -> None:
    fit = stats.linregress(volumes, y)
    half = stats.t.ppf(0.975, len(y) - 2) * fit.stderr
    print(f"  {name}: " + ", ".join(f"{y[volumes == v].mean():+.2f} at {v:g} uL" for v in np.unique(volumes))
          + f"; {fit.slope:+.3f} per uL (95 % {fit.slope - half:+.3f} to {fit.slope + half:+.3f}), "
          f"p = {fit.pvalue:.2g}")


def main() -> int:
    paths = sorted(IMAGES.glob("*.png"))
    reference = {name: angles["mean"] for name, angles in read_reference().items()}
    with ProcessPoolExecutor(4) as pool:
        rows = list(pool.map(study, paths))
        scale = float(np.median([r["scale"] for r in rows]))
        fixed = {name: (angle, volume) for name, angle, volume in pool.map(with_scale, [(p, scale) for p in paths])}
    labelled = [r for r in rows if r["name"] in reference]
    manual = np.array([reference[r["name"]] for r in labelled])
    angle, volume = np.array([fixed[r["name"]] for r in labelled]).T
    circle = np.array([r["circle"] for r in labelled])
    predicted = np.array([circle_error(v, a) for v, a in zip(volume, angle, strict=True)])

    print("1. A circle through one side reads low by, for 72 degrees: "
          + ", ".join(f"{circle_error(v, 72.0):.2f} at {v:.0f} uL" for v in (4.0, 8.0, 12.0)))
    print("\n2. Differences to the manual angles, degrees")
    print(f"  {'':44s}{'n':>4}{'mean |d|':>7}{'bias':>7}{'SD':>7}{'median':>8}{'P90':>7}{'max':>7}{'> 0':>6}")
    names = [r["name"] for r in labelled]
    difference, control = angle - manual, angle - manual - control_errors(names)

    def by_material(y: np.ndarray) -> None:
        for material in ("AL", "CFRP"):
            describe(f"  {material}", y[[condition_of(name).startswith(material) for name in names]])

    describe("auto, no scale", np.array([r["free"] for r in labelled]) - manual)
    describe("auto, one scale for all", difference)
    by_material(difference)
    describe("circle", circle - manual)
    describe("auto, one scale, manual + predicted error", difference - predicted)
    by_material(difference - predicted)
    describe("auto, one scale, manual + control error", control)
    by_material(control)
    for name, y in (("auto minus manual", difference), ("circle minus manual", circle - manual)):
        fit = stats.linregress(predicted, y)
        half = stats.t.ppf(0.975, len(y) - 2) * fit.stderr
        print(f"  {name} against the predicted error: slope {fit.slope:.2f} (95 % {fit.slope - half:.2f} to "
              f"{fit.slope + half:.2f}), p = {fit.pvalue:.1g}")

    volumes = np.array([r["volume"] for r in labelled])
    trend("auto minus manual", volumes, difference)
    trend("the same less the predicted error", volumes, difference - predicted)
    trend("the same less the control error", volumes, control)
    print(f"  Control: a circle on the nominal volume at {TYPICAL_DEG:g} degrees, for every drop. A p above 0.05 does "
          "not show that no trend is left; the interval says how large it may be.")

    rng, logs = np.random.default_rng(1), np.linspace(-math.log(CAPILLARY_MM * 400), -math.log(CAPILLARY_MM * 60), 700)
    own = outline_scale(rows, logs)
    low, high = np.percentile([outline_scale([rows[i] for i in rng.integers(0, len(rows), len(rows))], logs)
                               for _ in range(BOOTSTRAPS)], [2.5, 97.5])
    gravity = [9.81 * (scale / s) ** 2 for s in (own, high, low)]
    print(f"\n3. Scale from the drop volumes {scale:.1f} px/mm, from the outlines alone {own:.1f} ({low:.1f} to "
          f"{high:.1f}). As gravity: {gravity[0]:.1f} m/s2 ({gravity[1]:.1f} to {gravity[2]:.1f}).")
    by_condition: dict[str, list[float]] = {}
    for r in rows:
        by_condition.setdefault(condition_of(r["name"]), []).append(r["scale"])
    print("   Scale from the volumes: " + ", ".join(f"{c} {np.mean(v):.0f} (SD {np.std(v, ddof=1):.0f})"
                                                    for c, v in sorted(by_condition.items())))

    print("   Angle with gravity from the outline minus the angle with the common scale: " + ", ".join(
        f"{c} {np.mean([r['free'] - fixed[r['name']][0] for r in rows if condition_of(r['name']) == c]):+.1f}"
        for c in sorted(by_condition)))

    change, stated = np.array([side for r in rows for side in r["gravity"]]).T
    print(f"\n4. Without a scale the angle of a side changes by {np.sqrt(np.mean(change**2)):.2f} (RMS); the stated SD "
          f"of the gravity estimate is {np.sqrt(np.mean(stated**2)):.2f}. Inside 1 SD "
          f"{100 * np.mean(abs(change) <= stated):.0f} %, 2 SD {100 * np.mean(abs(change) <= 2 * stated):.0f} %.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
