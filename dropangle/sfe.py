"""Surface free energy of a solid from the contact angles of probe liquids on it.

Methods (gammas in mJ/m2, theta the contact angle through the liquid, S the solid, L the liquid,
W = gamma_L (1 + cos theta) the work of adhesion from Young's equation):

- ``owrk``, Owens-Wendt-Rabel-Kaelble (Owens and Wendt, J. Appl. Polym. Sci. 13 (1969) 1741):
  W / (2 sqrt(gamma_L^d)) = sqrt(gamma_S^d) + sqrt(gamma_S^p) sqrt(gamma_L^p / gamma_L^d), a straight
  line fitted by least squares over two or more liquids, at least one of them polar.
- ``wu``, harmonic mean (Wu, J. Polym. Sci. C 34 (1971) 19):
  W = 4 [gamma_S^d gamma_L^d / (gamma_S^d + gamma_L^d) + gamma_S^p gamma_L^p / (gamma_S^p + gamma_L^p)],
  fitted by nonlinear least squares over two or more liquids from many starting points. The
  equations can have two solutions; the one nearer OWRK is reported and a note gives the other.
- ``vocg``, van Oss-Chaudhury-Good (Chem. Rev. 88 (1988) 927):
  W / 2 = sqrt(gamma_S^LW gamma_L^LW) + sqrt(gamma_S^+ gamma_L^-) + sqrt(gamma_S^- gamma_L^+), linear in the
  square roots, fitted by least squares over three or more liquids, at least one apolar
  and two polar (two equations are needed to separate the acid and base parts).
- ``neumann``, equation of state in the form of Li and Neumann (J. Colloid Interface Sci. 137
  (1990) 304): cos theta = -1 + 2 sqrt(gamma_S / gamma_L) exp(-beta (gamma_L - gamma_S)^2), with
  beta = 0.0001247 (m2/mJ)^2 (Kwok and Neumann, Colloids Surf. A 161 (2000) 31), solved for each
  liquid on its own.

The fits work on square roots, which cannot be negative. Where the angles call for a negative
root (a solid with almost no polar part, or angles that disagree), the component is held at 0,
its bound, and a note says so; the fit is a non-negative least squares. Every liquid counts the
same: weights from the spread of the few drops usually measured would be mostly noise.

Uncertainty: each liquid's angle is drawn MC_DRAWS times and every draw is solved like the
measured angles (Monte Carlo propagation, JCGM 101:2008). An angle given with its standard
uncertainty is drawn from a normal distribution; the mean of n drops from Student's t with n - 1
degrees of freedom scaled by SD/sqrt(n) (JCGM 101, 6.4.9), because the SD of a few drops is itself
uncertain. Reported is half the width of the central 68.27 % of the draws, which for a normal
spread is the standard deviation and, unlike it, exists for two and three drops. Monte Carlo
rather than linearisation because the solution is non-linear in the angles (Wu, the square roots)
and often sits at a bound (gamma_S^+ of most polymers, the polar part of PTFE), where derivatives
say little; the fixed seed makes the result repeatable. The reported values are the solution for
the measured angles. The liquids' own surface tension components are taken as exact.

Probe liquids (PROBE_LIQUIDS, 20 C) come from one table, van Oss, Interfacial Forces in Aqueous
Media, 2nd ed., CRC Press 2006, Table XVII-1, for all four methods, as used by Yu et al. (ApJ 905
(2020) 88, Table 1): the dispersive part used by OWRK and Wu is the Lifshitz-van der Waals part
gamma^LW and the polar part is gamma^AB = 2 sqrt(gamma^+ gamma^-), so the totals agree across the
methods and with dropangle.LIQUIDS. Other common sets differ by up to 3 mJ/m2 in a component (Ström,
Fredriksson and Stenius, J. Colloid Interface Sci. 119 (1987) 352, give glycerol 63.4 = 37.0 + 26.4;
KRÜSS lists ethylene glycol 47.7 = 26.4 + 21.3); pass a ProbeLiquid to use one of them.
"""

from __future__ import annotations

import argparse
import csv
import itertools
import math
import os
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from numbers import Real
from pathlib import Path
from typing import Literal

import numpy as np
from numpy.typing import NDArray
from scipy.special import ndtri, stdtrit

from .results import INFORMATIONAL_FLAGS

SfeMethod = Literal["owrk", "wu", "vocg", "neumann"]
SFE_METHODS: tuple[SfeMethod, ...] = ("owrk", "wu", "vocg", "neumann")
METHOD_NAMES = {"owrk": "Owens-Wendt-Rabel-Kaelble", "wu": "Wu harmonic mean", "vocg": "van Oss-Chaudhury-Good",
                "neumann": "Neumann equation of state"}

NEUMANN_BETA = 0.0001247
"""(m2/mJ)^2, the constant of the Li-Neumann equation of state."""
MC_DRAWS = 4000
MC_SEED = 20061
CENTRAL = (0.15866, 0.84134)
"""Quantiles one standard deviation below and above the mean of a normal distribution."""
SAME_READING_DEG = 1e-6
"""Drops whose SD is below this read the same: rounding, not a spread to take an uncertainty from."""
APOLAR_MAX = 0.1
"""mJ/m2: a liquid whose acid and base parts are both below this counts as apolar (diiodomethane's
gamma^+ of 0.01 is no polarity in practice, as van Oss says)."""
ILL_CONDITIONED = {"owrk": 10.0, "wu": 10.0, "vocg": 20.0}
"""Condition number of the method's design (OWRK's for wu) above which a note says that the parts are
poorly separated. OWRK: 2.4 to 8.7 for the pairs of PROBE_LIQUIDS with an apolar liquid or water,
14 to 28 for two of formamide, ethylene glycol and glycerol. van Oss-Chaudhury-Good: about 5 with
water among the liquids, 40 to 250 without."""
MISFIT_DEG = 2.0
MISFIT_SDS = 3.0
"""A residual above both MISFIT_DEG and MISFIT_SDS times the angles' RMS uncertainty is noted: the liquids
do not agree on one solid under the method. Angles made from a solid with noise of 1 degree stay
below 1 degree."""
MAX_ANGLE_UNCERTAINTY_DEG = 10.0
"""A (mean, uncertainty) pair with more than this is refused: it is more likely the angles of two drops."""
WU_STARTS = np.array(list(itertools.product((1.0, 8.0, 20.0, 45.0), (0.5, 5.0, 15.0, 40.0)))).T
"""(dispersive, polar) starting points of the Wu fit, spanning the solids in practice."""
WU_SAME_FIT = 1e-3
"""mJ/m2 in W: solutions whose misfits differ by less than this fit the angles equally well."""
WU_DISTINCT = 0.5
"""mJ/m2: solutions closer than this in both parts are one solution."""

Array = NDArray[np.float64]


@dataclass(frozen=True)
class ProbeLiquid:
    """Surface tension of a probe liquid and its components, in mJ/m2 (= mN/m).

    total       the liquid's surface tension; all that the Neumann method needs.
    dispersive  the dispersive part for OWRK and Wu, and the Lifshitz-van der Waals part for
                van Oss-Chaudhury-Good (van Oss identifies the two); polar = total - dispersive.
    acid, base  gamma^+ and gamma^- for van Oss-Chaudhury-Good; when given, dispersive +
                2 sqrt(acid base) must equal total within 0.1 mJ/m2.
    source      where the numbers come from.
    """

    name: str
    total: float
    dispersive: float | None = None
    acid: float | None = None
    base: float | None = None
    source: str = ""

    def __post_init__(self) -> None:
        for part, value in (("dispersive", self.dispersive), ("acid", self.acid), ("base", self.base)):
            if value is not None and not math.isfinite(value):
                raise ValueError(f"{part} part of {self.name} must be a number, got {value}")
        if not 1 <= self.total <= 1000:
            raise ValueError(f"surface tension of {self.name} must be in mJ/m2 (water 72.8), got {self.total:g}")
        if self.dispersive is not None and not 0 <= self.dispersive <= self.total:
            raise ValueError(f"dispersive part of {self.name} must lie between 0 and its total {self.total:g}, "
                             f"got {self.dispersive:g}")
        if (self.acid is None) != (self.base is None):
            raise ValueError(f"give both the acid and the base part of {self.name}, or neither")
        if self.acid is not None and self.base is not None:
            if self.dispersive is None:
                raise ValueError(f"{self.name} has acid and base parts but no dispersive (Lifshitz-van der Waals) "
                                 "part")
            if self.acid < 0 or self.base < 0:
                raise ValueError(f"acid and base parts of {self.name} must not be negative")
            total = self.dispersive + 2 * math.sqrt(self.acid * self.base)
            if abs(total - self.total) > 0.1:
                raise ValueError(f"{self.name}: dispersive + 2 sqrt(acid base) = {total:.2f} differs from its total "
                                 f"{self.total:g}; the components must come from one table")

    @property
    def polar(self) -> float | None:
        return None if self.dispersive is None else self.total - self.dispersive

    @property
    def apolar(self) -> bool:
        """No acid or base part (both below APOLAR_MAX)."""
        return self.acid is not None and self.base is not None and max(self.acid, self.base) < APOLAR_MAX


_VAN_OSS = "van Oss 2006, Table XVII-1"
PROBE_LIQUIDS: dict[str, ProbeLiquid] = {
    "water": ProbeLiquid("water", 72.8, 21.8, 25.5, 25.5,
                         "van Oss, Chaudhury, Good 1988 (Chem. Rev. 88, 927; gamma+ = gamma- = 25.5 by convention); "
                         + _VAN_OSS),
    "diiodomethane": ProbeLiquid("diiodomethane", 50.8, 50.8, 0.01, 0.0,
                                 _VAN_OSS + " (gamma+ 0.01; 0 in the 1994 edition)"),
    "formamide": ProbeLiquid("formamide", 58.0, 39.0, 2.28, 39.6, _VAN_OSS),
    "ethylene-glycol": ProbeLiquid("ethylene-glycol", 48.0, 29.0, 3.0, 30.1,
                                   _VAN_OSS + " (gamma+ 1.92, gamma- 47.0 in the 1994 edition)"),
    "glycerol": ProbeLiquid("glycerol", 64.0, 34.0, 3.92, 57.4, _VAN_OSS),
    "1-bromonaphthalene": ProbeLiquid("1-bromonaphthalene", 44.4, 44.4, 0.0, 0.0,
                                      _VAN_OSS + " (total and LW); acid and base 0 as in the 1994 edition"),
    "hexadecane": ProbeLiquid("hexadecane", 27.5, 27.5, 0.0, 0.0,
                              "van Oss, Chaudhury, Good 1988 (Chem. Rev. 88, 927); " + _VAN_OSS),
}
"""Probe liquids at 20 C, keyed like dropangle.LIQUIDS, whose surface tensions are these totals.
See the module docstring for the table and the alternatives."""


@dataclass(frozen=True)
class LiquidAngle:
    """One liquid's contact angle as used: the mean, its standard uncertainty (SD/sqrt(n) of n drops;
    0 when there is none) and the number of drops it is the mean of (None when given as a number)."""

    liquid: ProbeLiquid
    angle_deg: float
    uncertainty_deg: float
    drops: int | None = None


@dataclass(frozen=True)
class SurfaceEnergy:
    """A solid's surface free energy in mJ/m2.

    method      the method used.
    total       the surface free energy; for neumann with several liquids, the mean of the
                single-liquid values.
    components  owrk, wu: dispersive, polar. vocg: lw, acid (gamma^+), base (gamma^-), acid_base
                (2 sqrt(acid base)). neumann: the value from each liquid, by liquid name.
    uncertainty  standard uncertainty of total and of each component from the angles' uncertainties
                (half the central 68 % of the Monte Carlo draws).
    inputs      the liquids and angles used.
    residual_deg  root mean square of measured minus fitted angle over the liquids, when the fit
                cannot match them all: more liquids than unknowns, or a part held at 0 (else None).
                Far above the angles' uncertainties, it says that the method does not fit these
                liquids together, and a note repeats that.
    notes       components held at a bound, missing uncertainties and similar remarks.
    """

    method: SfeMethod
    total: float
    components: dict[str, float]
    uncertainty: dict[str, float]
    inputs: tuple[LiquidAngle, ...]
    residual_deg: float | None = None
    notes: tuple[str, ...] = ()


AngleValue = float | tuple[float, float] | Sequence[float]


def surface_energy(angles: Mapping[str, AngleValue], method: SfeMethod = "owrk",
                   liquids: Mapping[str, ProbeLiquid] | None = None) -> SurfaceEnergy:
    """The surface free energy of a solid from contact angles of probe liquids on it.

    angles maps a liquid name (a key of PROBE_LIQUIDS or of liquids) to its angle in degrees: a
    number, a (mean, standard uncertainty) tuple, or a list of the angles of several drops (mean and
    SD/sqrt(n); see read_angles for a results CSV). liquids adds or replaces probe liquids.
    Raises ValueError when the input cannot give an answer: an unknown liquid, an angle outside 0 to
    180, or liquids that do not determine the method's unknowns. Mind the brackets: [78, 82] is two
    drops, (78, 2) one angle with its uncertainty.
    """
    if method not in SFE_METHODS:
        raise ValueError(f"unknown method {method!r}; choose one of {', '.join(SFE_METHODS)}")
    if not angles:
        raise ValueError("no contact angles given")
    if liquids is not None and not isinstance(liquids, Mapping):
        raise ValueError("liquids must map each name to its ProbeLiquid, e.g. {'oil': ProbeLiquid('oil', 30, 30)}")
    table = {**PROBE_LIQUIDS, **{_key(k): v for k, v in (liquids or {}).items()}}
    inputs = tuple(_liquid_angle(name, value, table) for name, value in angles.items())
    notes = _check(method, inputs)

    if missing := [a for a in inputs if a.uncertainty_deg == 0]:
        why = {None: "", 1: " (one drop)"}
        names = ", ".join(a.liquid.name + why.get(a.drops, f" ({a.drops} drops read the same)") for a in missing)
        notes.append("no angle uncertainties given, so the uncertainties are 0" if len(missing) == len(inputs)
                     and all(a.drops is None for a in inputs)
                     else f"no angle uncertainty for {names}: the uncertainties leave it out")

    theta = np.array([a.angle_deg for a in inputs])
    liquids_used = tuple(a.liquid for a in inputs)
    solve = _SOLVERS[method]
    nominal, solver_notes = solve(liquids_used, theta[:, None], None)
    sampled, _ = solve(liquids_used, _draw_angles(inputs), nominal)
    notes.extend(solver_notes)
    values = {k: float(v[0]) for k, v in nominal.items()}
    uncertainty = {k: float(np.diff(np.quantile(v, CENTRAL))[0]) / 2 for k, v in sampled.items()}
    notes.extend(_bound_notes(method, values, sampled))

    residual = None
    if len(inputs) > _UNKNOWNS[method] or _held(method, values):
        residual = float(np.sqrt(np.mean((theta - _fitted_angles(method, values, liquids_used)) ** 2)))
        spread = math.sqrt(sum(a.uncertainty_deg**2 for a in inputs) / len(inputs))
        if residual > max(MISFIT_DEG, MISFIT_SDS * spread):
            notes.append(f"no solid gives all these angles under this method: the fitted ones are {residual:.1f} deg "
                         "off (RMS), so the values are a compromise, less certain than stated")
    return SurfaceEnergy(method, values.pop("total"), values, uncertainty, inputs, residual, tuple(notes))


def _draw_angles(inputs: Sequence[LiquidAngle]) -> Array:
    """MC_DRAWS angles per liquid (liquids x draws), clipped to 0 to 180 degrees; from quantile
    functions of one uniform stream, so that every machine draws the same."""
    uniform = np.random.default_rng(MC_SEED).random((len(inputs), MC_DRAWS))
    rows = []
    for a, u in zip(inputs, uniform, strict=True):
        z = stdtrit(a.drops - 1, u) if a.drops is not None and a.drops > 1 else ndtri(u)
        rows.append(np.clip(a.angle_deg + a.uncertainty_deg * z, 0.0, 180.0))
    return np.array(rows)


def read_angles(path: str | os.PathLike[str]) -> list[float]:
    """The mean angles (mean_deg) of the measured rows of a `dropangle measure --out` CSV: rows
    without an error. Raises ValueError when the file has no such rows or is not such a CSV."""
    return [angle for angle, _ in _read_drops(path)]


def _read_drops(path: str | os.PathLike[str]) -> list[tuple[float, bool]]:
    """(mean angle, whether the row carries a warning flag) of each measured row of a results CSV."""
    drops = []
    try:
        with open(path, newline="", encoding="utf-8-sig") as fh:
            reader = csv.DictReader(fh)
            if not {"mean_deg", "error"} <= set(reader.fieldnames or ()):
                hint = "; its cells are separated by semicolons, save it with commas" if any(
                    ";" in name for name in reader.fieldnames or ()) else ""
                raise ValueError(f"{path} is not a dropangle results CSV (no mean_deg and error columns){hint}")
            for row in reader:
                if (row.get("error") or "").strip():
                    continue
                try:
                    value = float(row["mean_deg"])
                except (TypeError, ValueError):
                    value = math.nan
                if not math.isfinite(value):
                    raise ValueError(f"{path}, line {reader.line_num}: mean_deg {row['mean_deg']!r} is not a number "
                                     "(with a decimal point)")
                flags = {f.split(":")[-1] for f in (row.get("flags") or "").split(";") if f}
                drops.append((value, bool(flags - INFORMATIONAL_FLAGS)))
    except UnicodeDecodeError:
        raise ValueError(f"{path} is not a UTF-8 text file; save it as CSV UTF-8") from None
    if not drops:
        raise ValueError(f"{path} has no measured rows")
    return drops


def _key(name: str) -> str:
    return re.sub(r"[\s_]+", "-", name.strip().lower())


def _liquid_angle(name: str, value: AngleValue, table: Mapping[str, ProbeLiquid]) -> LiquidAngle:
    liquid = table.get(_key(name))
    if liquid is None:
        raise ValueError(f"unknown liquid {name!r}; known: {', '.join(table)}; give others with their components "
                         "(--liquid NAME=TOTAL,DISPERSIVE, or liquids= in Python)")
    drops = None
    if isinstance(value, tuple) and len(value) == 2:
        mean, unc = float(value[0]), float(value[1])
        if not 0 <= unc <= MAX_ANGLE_UNCERTAINTY_DEG:
            raise ValueError(f"uncertainty {unc:g} deg for {liquid.name} must be between 0 and "
                             f"{MAX_ANGLE_UNCERTAINTY_DEG:g}; pass the angles of several drops as a list")
    elif isinstance(value, Real):
        mean, unc = float(value), 0.0
    elif isinstance(value, (str, bytes)):
        raise ValueError(f"angle for {liquid.name} must be a number, a (mean, uncertainty) tuple or a list, "
                         f"got {value!r}")
    else:
        each = np.asarray(value, dtype=float).ravel()
        if each.size == 0:
            raise ValueError(f"no angles for {liquid.name}")
        for angle in each:
            _check_angle(float(angle), liquid.name)
        drops = int(each.size)
        mean = float(each.mean())
        spread = float(each.std(ddof=1)) if drops > 1 else 0.0
        unc = spread / math.sqrt(drops) if spread > SAME_READING_DEG else 0.0
    _check_angle(mean, liquid.name)
    return LiquidAngle(liquid, mean, unc, drops)


def _check_angle(angle: float, name: str) -> None:
    if not 0 <= angle < 180:
        raise ValueError(f"contact angle {angle:g} deg for {name} must be at least 0 and below 180")


def _check(method: SfeMethod, inputs: tuple[LiquidAngle, ...]) -> list[str]:
    """Refuse inputs that cannot determine the method's unknowns; return notes on the rest."""
    names = [a.liquid.name for a in inputs]
    if len(set(names)) < len(names):
        raise ValueError(f"a liquid is given twice: {', '.join(names)}")
    liquids = [a.liquid for a in inputs]
    notes = [f"{a.liquid.name} spreads (0 deg): its angle bounds the solid's energy from below rather than fixing "
             "it, so it may pull the fit" for a in inputs if a.angle_deg == 0]
    if 0 < max(a.angle_deg for a in inputs) <= math.pi:
        notes.append("every angle is below 3.2 degrees; angles are read in degrees, not radians")
    if method in ("owrk", "wu"):
        if len(liquids) < 2:
            raise ValueError(f"{method} needs two or more liquids, one of them polar (e.g. water and diiodomethane)")
        if lacking := [q.name for q in liquids if q.dispersive is None or (method == "owrk" and q.dispersive == 0)]:
            raise ValueError(f"{method} needs the dispersive part of {', '.join(lacking)}")
        ratios = {round(math.sqrt(q.polar / q.dispersive), 9) if q.dispersive else math.inf for q in liquids}
        if all(q.polar == 0 for q in liquids):
            raise ValueError(f"{method} needs a polar liquid (water, formamide, glycerol, ethylene-glycol); "
                             f"{', '.join(names)} are apolar")
        if len(ratios) < 2:
            raise ValueError(f"{method} needs liquids with different polar to dispersive ratios; "
                             f"{', '.join(names)} have the same")
        if all(q.dispersive for q in liquids) and np.linalg.cond(_owrk_design(liquids)) > ILL_CONDITIONED[method]:
            notes.append(f"{', '.join(names)} have similar polar to dispersive ratios, so the two parts depend "
                         "strongly on small angle errors; pair a polar liquid with an apolar one (water and "
                         "diiodomethane)")
    elif method == "vocg":
        if len(liquids) < 3:
            raise ValueError("vocg needs three or more liquids: one apolar and two polar (e.g. diiodomethane, "
                             "water and formamide)")
        if lacking := [q.name for q in liquids if q.acid is None]:
            raise ValueError(f"vocg needs the acid and base parts of {', '.join(lacking)}")
        if not any(q.apolar for q in liquids):
            raise ValueError(f"vocg needs an apolar liquid (diiodomethane, 1-bromonaphthalene, hexadecane) among "
                             f"{', '.join(names)}")
        if sum(not q.apolar for q in liquids) < 2:
            raise ValueError(f"vocg needs two polar liquids (e.g. water and formamide) to separate the acid and base "
                             f"parts; {', '.join(names)} include fewer")
        design = _vocg_design(liquids)
        if np.linalg.matrix_rank(design) < 3:
            raise ValueError(f"the liquids {', '.join(names)} do not determine the three vocg components")
        condition = np.linalg.cond(design)
        if condition > ILL_CONDITIONED[method]:
            notes.append(f"ill-conditioned (condition number {condition:.0f}): the acid and base parts depend "
                         "strongly on small angle errors; water as one of the polar liquids helps")
    return notes


def _work(liquids: Sequence[ProbeLiquid], theta: Array) -> Array:
    """Work of adhesion gamma_L (1 + cos theta), shape of theta (liquids x draws)."""
    gamma = np.array([q.total for q in liquids])[:, None]
    return gamma * (1 + np.cos(np.radians(theta)))


def _nonnegative_lstsq(design: Array, y: Array) -> Array:
    """Least squares design @ x = y for each column of y with x >= 0.

    The constrained optimum is the unconstrained least squares solution on some subset of the
    unknowns that is feasible, and the one with the least cost among those; with 2 or 3 unknowns
    every subset can be tried, for all columns of y at once.
    """
    k = design.shape[1]
    best = np.zeros((k, y.shape[1]))
    best_cost = np.sum(y**2, axis=0)
    for size in range(1, k + 1):
        for subset in itertools.combinations(range(k), size):
            cols = list(subset)
            x = np.linalg.pinv(design[:, cols]) @ y
            cost = np.sum((design[:, cols] @ x - y) ** 2, axis=0)
            better = np.all(x >= 0, axis=0) & (cost < best_cost)
            best[:, better] = 0.0
            best[np.ix_(cols, np.flatnonzero(better))] = x[:, better]
            best_cost = np.where(better, cost, best_cost)
    return best


def _owrk_design(liquids: Sequence[ProbeLiquid]) -> Array:
    """Rows 1, sqrt(gamma_L^p / gamma_L^d) for the unknowns sqrt(gamma_S^d), sqrt(gamma_S^p)."""
    return np.array([[1.0, math.sqrt(q.polar / q.dispersive)] for q in liquids])


def _owrk(liquids: Sequence[ProbeLiquid], theta: Array,
          near: dict[str, Array] | None) -> tuple[dict[str, Array], list[str]]:
    disp = np.array([q.dispersive for q in liquids], dtype=float)
    d, p = _nonnegative_lstsq(_owrk_design(liquids), _work(liquids, theta) / (2 * np.sqrt(disp))[:, None]) ** 2
    return {"total": d + p, "dispersive": d, "polar": p}, []


def _wu(liquids: Sequence[ProbeLiquid], theta: Array,
        near: dict[str, Array] | None) -> tuple[dict[str, Array], list[str]]:
    """Nonlinear least squares with both parts free and with each held at 0. Without near (the
    measured angles, one column) from every WU_STARTS point; with it (the draws) from that
    solution, so that the draws stay on its branch."""
    ld = np.array([q.dispersive for q in liquids], dtype=float)[:, None]
    lp = np.array([q.polar for q in liquids], dtype=float)[:, None]
    work = _work(liquids, theta)
    if near is None:
        start = WU_STARTS
        work = np.broadcast_to(work, (len(liquids), start.shape[1]))
    else:
        start = np.repeat(np.maximum(np.vstack([near["dispersive"], near["polar"]]), 0.1), theta.shape[1], axis=1)
    fits = [_wu_fit(work, ld, lp, start * keep[:, None], keep)
            for keep in (np.array([1.0, 1.0]), np.array([1.0, 0.0]), np.array([0.0, 1.0]))]
    costs, parts = np.stack([cost for _, cost in fits]), np.stack([x for x, _ in fits])
    notes = []
    if near is not None:
        d, p = parts[np.argmin(costs, axis=0), :, np.arange(theta.shape[1])].T
    else:
        misfit = np.sqrt(costs.ravel())
        found = np.moveaxis(parts, 1, 2).reshape(-1, 2)[misfit <= misfit.min() + WU_SAME_FIT]
        if np.all(ld > 0):
            owrk, _ = _owrk(liquids, theta, None)
            found = found[np.argsort(np.abs(found - [owrk["dispersive"][0], owrk["polar"][0]]).sum(axis=1),
                                     kind="stable")]
        others = found[np.abs(found - found[0]).max(axis=1) > WU_DISTINCT]
        if len(others):
            notes.append(f"these angles have a second solution: dispersive {others[0][0]:.2f}, polar "
                         f"{others[0][1]:.2f}; the one nearer OWRK is given")
        d, p = found[0][:, None]
    return {"total": d + p, "dispersive": d, "polar": p}, notes


def _harmonic(x: Array, liquid: Array) -> Array:
    s = x + liquid
    return np.where(s > 0, x * liquid / np.where(s > 0, s, 1.0), 0.0)


def _harmonic_slope(x: Array, liquid: Array) -> Array:
    s = x + liquid
    return np.where(s > 0, liquid**2 / np.where(s > 0, s, 1.0) ** 2, 0.0)


def _wu_fit(work: Array, ld: Array, lp: Array, x: Array, keep: Array,
            iterations: int = 200) -> tuple[Array, Array]:
    """Levenberg-Marquardt for the Wu equations over (dispersive, polar) >= 0, one problem per column
    (draw), moving only the parts with keep 1. Returns the parts (2 x draws) and the cost."""

    def evaluate(x: Array) -> tuple[Array, Array, Array]:
        r = 4 * (_harmonic(x[0], ld) + _harmonic(x[1], lp)) - work
        return r, 4 * _harmonic_slope(x[0], ld) * keep[0], 4 * _harmonic_slope(x[1], lp) * keep[1]

    r, jd, jp = evaluate(x)
    cost = np.sum(r**2, axis=0)
    damping = np.full(x.shape[1], 1e-3)
    for _ in range(iterations):
        gd, gp = np.sum(jd * r, axis=0), np.sum(jp * r, axis=0)
        a = np.sum(jd**2, axis=0) * (1 + damping) + (1 - keep[0]) + 1e-15
        c = np.sum(jp**2, axis=0) * (1 + damping) + (1 - keep[1]) + 1e-15
        b = np.sum(jd * jp, axis=0)
        det = a * c - b**2
        step = np.vstack([(c * gd - b * gp) / det, (a * gp - b * gd) / det])
        trial = np.maximum(x - step, 0.0)
        r_trial, jd_trial, jp_trial = evaluate(trial)
        cost_trial = np.sum(r_trial**2, axis=0)
        accept = cost_trial < cost
        x = np.where(accept, trial, x)
        r, jd, jp = (np.where(accept, new, old) for new, old in ((r_trial, r), (jd_trial, jd), (jp_trial, jp)))
        cost = np.where(accept, cost_trial, cost)
        damping = np.where(accept, damping / 3, np.minimum(damping * 4, 1e12))
        if np.all(np.abs(step) <= 1e-13 * (1 + np.abs(x))):
            break
    return x, cost


def _vocg_design(liquids: Sequence[ProbeLiquid]) -> Array:
    """Rows sqrt(gamma_L^LW), sqrt(gamma_L^-), sqrt(gamma_L^+) for the unknowns sqrt(gamma_S^LW),
    sqrt(gamma_S^+), sqrt(gamma_S^-)."""
    return np.array([[math.sqrt(q.dispersive or 0.0), math.sqrt(q.base or 0.0), math.sqrt(q.acid or 0.0)]
                     for q in liquids])


def _vocg(liquids: Sequence[ProbeLiquid], theta: Array,
          near: dict[str, Array] | None) -> tuple[dict[str, Array], list[str]]:
    roots = _nonnegative_lstsq(_vocg_design(liquids), _work(liquids, theta) / 2)
    lw, acid, base = roots**2
    acid_base = 2 * roots[1] * roots[2]
    return {"total": lw + acid_base, "lw": lw, "acid": acid, "base": base, "acid_base": acid_base}, []


def _neumann_single(gamma_l: float, theta: Array) -> Array:
    """gamma_S from the equation of state by bisection: its right side rises from 0 at gamma_S = 0
    to 2 at gamma_S = gamma_L, so each angle in [0, 180) has one root there."""
    target = 1 + np.cos(np.radians(theta))
    low, high = np.zeros_like(target), np.full_like(target, gamma_l)
    for _ in range(64):
        mid = (low + high) / 2
        rising = 2 * np.sqrt(mid / gamma_l) * np.exp(-NEUMANN_BETA * (gamma_l - mid) ** 2) < target
        low, high = np.where(rising, mid, low), np.where(rising, high, mid)
    return (low + high) / 2


def _neumann(liquids: Sequence[ProbeLiquid], theta: Array,
             near: dict[str, Array] | None) -> tuple[dict[str, Array], list[str]]:
    each = {q.name: _neumann_single(q.total, theta[i]) for i, q in enumerate(liquids)}
    return {"total": np.mean(list(each.values()), axis=0), **each}, []


def _neumann_angle(gamma_s: float, gamma_l: float) -> float:
    cos = -1 + 2 * math.sqrt(gamma_s / gamma_l) * math.exp(-NEUMANN_BETA * (gamma_l - gamma_s) ** 2)
    return math.degrees(math.acos(min(1.0, max(-1.0, cos))))


def _fitted_angles(method: SfeMethod, values: dict[str, float], liquids: Sequence[ProbeLiquid]) -> Array:
    """The angle each liquid would make on the solid found."""
    if method == "neumann":
        return np.array([_neumann_angle(values["total"], q.total) for q in liquids])
    if method == "owrk":
        work = [2 * (math.sqrt(values["dispersive"] * q.dispersive) + math.sqrt(values["polar"] * q.polar))
                for q in liquids]
    elif method == "wu":
        work = [4 * float(_harmonic(np.array(values["dispersive"]), np.array(q.dispersive))
                          + _harmonic(np.array(values["polar"]), np.array(q.polar))) for q in liquids]
    else:
        work = [2 * (math.sqrt(values["lw"] * q.dispersive) + math.sqrt(values["acid"] * q.base)
                     + math.sqrt(values["base"] * q.acid)) for q in liquids]
    cos = np.array(work) / np.array([q.total for q in liquids]) - 1
    return np.degrees(np.arccos(np.clip(cos, -1.0, 1.0)))


def _held(method: SfeMethod, values: dict[str, float]) -> list[str]:
    """The parts at their lower bound of 0."""
    return [] if method == "neumann" else [k for k, v in values.items() if v == 0 and k not in ("total", "acid_base")]


def _bound_notes(method: SfeMethod, values: dict[str, float], sampled: dict[str, Array]) -> list[str]:
    """Notes on parts at their bound of 0, in the result or in a fair share of the draws."""
    held = _held(method, values)
    notes = [f"{k} held at 0, its lower bound: read it as small, not as exactly 0; its uncertainty is not known"
             for k in held]
    for k in (k for k in sampled if method != "neumann" and k not in ("total", "acid_base", *held)):
        if (share := float(np.mean(sampled[k] == 0))) >= 0.05:
            notes.append(f"{k} is 0 in {share:.0%} of the Monte Carlo draws")
    return notes


Solver = Callable[[Sequence[ProbeLiquid], Array, dict[str, Array] | None], tuple[dict[str, Array], list[str]]]
"""(liquids, angles as liquids x draws, the solution for the measured angles or None when solving for
it) -> the components per draw, and notes."""
_SOLVERS: dict[SfeMethod, Solver] = {"owrk": _owrk, "wu": _wu, "vocg": _vocg, "neumann": _neumann}
_UNKNOWNS: dict[SfeMethod, int] = {"owrk": 2, "wu": 2, "vocg": 3, "neumann": 1}


_ANGLE = re.compile(r"^\s*([-+]?\d+(?:\.\d*)?|[-+]?\.\d+)\s*(?:(?:\+-|\+/-|±)\s*(\d+(?:\.\d*)?|\.\d+))?\s*$")


def add_sfe_command(subparsers: argparse._SubParsersAction) -> argparse.ArgumentParser:
    """Add `dropangle sfe` to the subparsers of the dropangle parser; run it with run_sfe."""
    p = subparsers.add_parser(
        "sfe", help="surface free energy of a solid from contact angles of probe liquids",
        description="Surface free energy of a solid and its components from the contact angles of probe liquids "
                    "on it, with uncertainties propagated from the angles. Liquids: "
                    + ", ".join(PROBE_LIQUIDS) + ".")
    p.add_argument("angles", nargs="+", metavar="LIQUID=VALUE",
                   help="VALUE is an angle in degrees (108.3), an angle and its standard uncertainty (108.3+-0.6 or "
                        "108.3±0.6), or a results CSV of `dropangle measure --out`, whose measured drops give the "
                        "mean and its uncertainty")
    p.add_argument("--method", choices=SFE_METHODS, default="owrk",
                   help="owrk (default) and wu: dispersive and polar parts from two or more liquids; vocg: "
                        "Lifshitz-van der Waals, acid and base parts from three or more; neumann: equation of state, "
                        "one value per liquid")
    p.add_argument("--liquid", action="append", default=[], metavar="NAME=TOTAL,DISPERSIVE[,ACID,BASE]",
                   help="another probe liquid, or other values for a built-in one, in mJ/m2")
    return p


def run_sfe(args: argparse.Namespace) -> int:
    """Run `dropangle sfe`: print the components with their sd and the liquids used. Returns 0, or 2
    with a one-line message on stderr when the arguments cannot give an answer."""
    try:
        liquids = dict(_parse_liquid(text) for text in args.liquid)
        if len(liquids) < len(args.liquid):
            raise ValueError("--liquid gives a liquid twice")
        parsed = [_parse_angle(text) for text in args.angles]
        angles = {name: value for name, value, _ in parsed}
        if len(angles) < len(args.angles):
            raise ValueError("a liquid is given twice")
        result = surface_energy(angles, args.method, liquids)
        result = replace(result, notes=(*result.notes, *(note for *_, note in parsed if note)))
    except (ValueError, OSError, csv.Error) as exc:
        print(f"dropangle: error: {exc}", file=sys.stderr)
        return 2
    print(format_result(result))
    return 0


def _parse_angle(text: str) -> tuple[str, AngleValue, str]:
    """(liquid, angle value, note or "") of one LIQUID=VALUE argument."""
    name, sep, value = (part.strip() for part in text.partition("="))
    if not sep or not name or not value:
        raise ValueError(f"expected LIQUID=VALUE, got {text!r}")
    if match := _ANGLE.match(value):
        mean, unc = match.groups()
        return name, (float(mean), float(unc)) if unc is not None else float(mean), ""
    path = Path(value).expanduser()
    if not path.is_file():
        raise ValueError(f"{value!r} for {name} is neither an angle (108.3 or 108.3+-0.6) nor a results CSV")
    drops = _read_drops(path)
    warned = sum(w for _, w in drops)
    note = f"{warned} of the {len(drops)} drops of {name} carry a warning in {path.name}" if warned else ""
    return name, [angle for angle, _ in drops], note


def _parse_liquid(text: str) -> tuple[str, ProbeLiquid]:
    name, sep, value = text.partition("=")
    try:
        numbers = [float(v) for v in value.split(",")]
    except ValueError:
        numbers = []
    if not sep or not name.strip() or len(numbers) not in (2, 4):
        raise ValueError(f"--liquid takes NAME=TOTAL,DISPERSIVE or NAME=TOTAL,DISPERSIVE,ACID,BASE in mJ/m2, "
                         f"got {text!r}")
    acid, base = numbers[2:] if len(numbers) == 4 else (None, None)
    return _key(name), ProbeLiquid(_key(name), numbers[0], numbers[1], acid, base, "given")


def format_result(result: SurfaceEnergy) -> str:
    """A short table of the liquids, the components with their uncertainty, the residual and the notes."""
    width = max(9, *(len(a.liquid.name) for a in result.inputs))
    lines = [f"{METHOD_NAMES[result.method]} from {len(result.inputs)} liquid"
             + ("s" if len(result.inputs) > 1 else "")]
    neumann = result.method == "neumann"
    head = f"{'liquid':<{width}}  {'angle':>7}  {'unc':>5}  {'drops':>5}"
    lines.append(head + (f"  {'mJ/m2':>7}  {'unc':>5}" if neumann else ""))
    for a in result.inputs:
        drops = str(a.drops) if a.drops is not None else "-"
        line = f"{a.liquid.name:<{width}}  {a.angle_deg:>7.2f}  {a.uncertainty_deg:>5.2f}  {drops:>5}"
        if neumann:
            line += f"  {result.components[a.liquid.name]:>7.2f}  {result.uncertainty[a.liquid.name]:>5.2f}"
        lines.append(line)
    if not neumann:
        lines.append(f"{'component':<{width}}  {'mJ/m2':>7}  {'unc':>5}")
        for name, value in result.components.items():
            lines.append(f"{name:<{width}}  {value:>7.2f}  {result.uncertainty[name]:>5.2f}")
    total_label = "mean" if neumann and len(result.inputs) > 1 else "total"
    lines.append(f"{total_label:<{width}}  {result.total:>7.2f}  {result.uncertainty['total']:>5.2f}")
    if result.residual_deg is not None:
        lines.append(f"residual {result.residual_deg:.2f} deg RMS between the measured and the fitted angles")
    lines.extend(f"note: {note}" for note in result.notes)
    lines.append(f"angles in degrees, energies in mJ/m2; unc is the standard uncertainty, from {MC_DRAWS} Monte Carlo "
                 "draws of the angles")
    return "\n".join(lines)
