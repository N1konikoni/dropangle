"""Surface free energy: exact round trips, published worked examples, uncertainty, refusals and the
command line."""

from __future__ import annotations

import argparse
import csv
import inspect
import math
from collections import deque

import numpy as np
import pytest
from conftest import IMAGES

from dropangle import LIQUIDS, measure, sfe, write_csv
from dropangle.results import COLUMNS
from dropangle.sfe import (
    MC_DRAWS,
    NEUMANN_BETA,
    PROBE_LIQUIDS,
    Angle,
    ProbeLiquid,
    add_sfe_command,
    read_angles,
    run_sfe,
    surface_energy,
)

FOUR = ("water", "diiodomethane", "formamide", "glycerol")


def owrk_angle(liquid: ProbeLiquid, dispersive: float, polar: float) -> float:
    work = 2 * (math.sqrt(dispersive * liquid.dispersive) + math.sqrt(polar * liquid.polar))
    return math.degrees(math.acos(work / liquid.total - 1))


def wu_angle(liquid: ProbeLiquid, dispersive: float, polar: float) -> float:
    def mean(a: float, b: float) -> float:
        return a * b / (a + b) if a + b else 0.0

    work = 4 * (mean(dispersive, liquid.dispersive) + mean(polar, liquid.polar))
    return math.degrees(math.acos(work / liquid.total - 1))


def vocg_angle(liquid: ProbeLiquid, lw: float, acid: float, base: float) -> float:
    work = 2 * (math.sqrt(lw * liquid.dispersive) + math.sqrt(acid * liquid.base) + math.sqrt(base * liquid.acid))
    return math.degrees(math.acos(work / liquid.total - 1))


def neumann_angle(gamma_l: float, gamma_s: float) -> float:
    cos = -1 + 2 * math.sqrt(gamma_s / gamma_l) * math.exp(-NEUMANN_BETA * (gamma_l - gamma_s) ** 2)
    return math.degrees(math.acos(cos))


def test_every_public_name_is_documented():
    """A dataclass without a docstring gets its signature as one."""
    assert {"Angle", "ProbeLiquid", "SurfaceEnergy", "read_angles", "surface_energy"} <= set(sfe.__all__)
    for name in sfe.__all__:
        public = getattr(sfe, name)
        if inspect.isclass(public) or inspect.isfunction(public):
            assert public.__doc__ and not public.__doc__.startswith(f"{name}("), name
    assert all(p.__doc__ for p in vars(ProbeLiquid).values() if isinstance(p, property))


def test_probe_liquids_match_liquids():
    assert set(PROBE_LIQUIDS) == set(LIQUIDS)
    for name, liquid in PROBE_LIQUIDS.items():
        assert liquid.total == pytest.approx(LIQUIDS[name].surface_tension_n_m * 1000, abs=1e-9)
        assert liquid.dispersive + 2 * math.sqrt(liquid.acid * liquid.base) == pytest.approx(liquid.total, abs=0.01)
        assert liquid.source


@pytest.mark.parametrize("names", [FOUR, ("water", "diiodomethane")])
@pytest.mark.parametrize("dispersive, polar", [(30.0, 10.0), (18.0, 0.5), (40.0, 15.0), (25.0, 0.0)])
@pytest.mark.parametrize("method, angle", [("owrk", owrk_angle), ("wu", wu_angle)])
def test_owrk_and_wu_round_trip(method, angle, dispersive, polar, names):
    angles = {n: Angle(angle(PROBE_LIQUIDS[n], dispersive, polar), 1.0) for n in names}
    result = surface_energy(angles, method)
    assert result.components["dispersive"] == pytest.approx(dispersive, abs=0.01)
    assert result.components["polar"] == pytest.approx(polar, abs=0.01)
    assert result.total == pytest.approx(dispersive + polar, abs=0.01)
    assert ("polar held at 0" in " ".join(result.notes)) == (polar == 0)
    assert result.residual_deg == (None if len(names) == 2 and polar > 0 else pytest.approx(0.0, abs=1e-5))


@pytest.mark.parametrize("nudge", [-1e-12, 0.0, 1e-12])
@pytest.mark.parametrize("method, angle, solid, part", [("owrk", owrk_angle, (25.0, 0.0), "polar"),
                                                        ("wu", wu_angle, (25.0, 0.0), "polar"),
                                                        ("vocg", vocg_angle, (38.0, 0.0, 45.0), "acid"),
                                                        ("vocg", vocg_angle, (38.0, 2.0, 0.0), "base")])
def test_a_part_of_zero_is_reported_alike_whatever_the_round_off(method, angle, solid, part, nudge):
    names = ("water", "diiodomethane", "formamide")[:3 if method == "vocg" else 2]
    angles = {n: Angle(angle(PROBE_LIQUIDS[n], *solid) + nudge * (n == "water"), 1.0) for n in names}
    result = surface_energy(angles, method)
    assert f"{part} held at 0" in " ".join(result.notes)
    assert result.residual_deg == pytest.approx(0.0, abs=1e-5)


def test_draws_at_the_bound_are_counted_whatever_the_round_off():
    """Many draws of this Wu fit end at 1e-14 rather than at 0; both are the bound."""
    names = ("formamide", "ethylene-glycol")
    result = surface_energy({n: Angle(wu_angle(PROBE_LIQUIDS[n], 0.3, 20.0), 0.3) for n in names}, "wu")
    assert "dispersive is 0 in 10% of the Monte Carlo draws" in result.notes


@pytest.mark.parametrize("lw, acid, base", [(40.0, 0.5, 20.0), (38.0, 0.0, 45.0), (30.0, 2.0, 10.0)])
def test_vocg_round_trip(lw, acid, base):
    angles = {n: Angle(vocg_angle(PROBE_LIQUIDS[n], lw, acid, base), 1.0) for n in FOUR}
    result = surface_energy(angles, "vocg")
    for key, value in (("lw", lw), ("acid", acid), ("base", base), ("acid_base", 2 * math.sqrt(acid * base))):
        assert result.components[key] == pytest.approx(value, abs=0.01)
    assert result.total == pytest.approx(lw + 2 * math.sqrt(acid * base), abs=0.01)


@pytest.mark.parametrize("gamma_s", [12.0, 30.0, 45.0])
def test_neumann_round_trip_per_liquid(gamma_s):
    names = [n for n in PROBE_LIQUIDS if PROBE_LIQUIDS[n].total > gamma_s]
    result = surface_energy({n: neumann_angle(PROBE_LIQUIDS[n].total, gamma_s) for n in names}, "neumann")
    assert set(result.components) == set(names)
    for name in names:
        assert result.components[name] == pytest.approx(gamma_s, abs=0.01)
    assert result.total == pytest.approx(gamma_s, abs=0.01)
    assert result.residual_deg == pytest.approx(0.0, abs=1e-6)


# Schuster, Schvezov, Rosenberger, Int. J. Adhes. Adhes. 87 (2018) 205, doi:10.1016/j.ijadhadh.2018.10.012
# (arXiv:1810.10904), Table 6: OWRK with water 72.8 = 21.8 + 51.0 and diiodomethane 50.8 (their Table 1,
# after Gindl et al. 2001); angles water, diiodomethane -> polar, dispersive.
SCHUSTER_2018 = [(79.1, 40.6, 3.85, 39.31), (75.5, 43.6, 5.55, 37.75), (79.2, 41.3, 3.89, 38.95),
                 (75.6, 44.9, 5.68, 37.06), (79.3, 41.3, 3.85, 38.95), (75.7, 44.3, 5.56, 37.38),
                 (110.8, 79.0, 0.26, 18.00), (109.0, 81.4, 0.58, 16.78), (111.6, 78.5, 0.18, 18.27),
                 (108.6, 81.5, 0.64, 16.73), (111.3, 80.0, 0.26, 17.49), (109.5, 81.2, 0.50, 16.88)]


@pytest.mark.parametrize("water, diiodomethane, polar, dispersive", SCHUSTER_2018)
def test_owrk_schuster_2018(water, diiodomethane, polar, dispersive):
    liquids = {"water": ProbeLiquid("water", 72.8, 21.8), "diiodomethane": ProbeLiquid("diiodomethane", 50.8, 50.8)}
    result = surface_energy({"water": water, "diiodomethane": diiodomethane}, "owrk", liquids)
    assert result.components["polar"] == pytest.approx(polar, abs=0.01)
    assert result.components["dispersive"] == pytest.approx(dispersive, abs=0.01)


# Yu, Hörst, He, McGuiggan, Kristiansen, Zhang, ApJ 905 (2020) 88, doi:10.3847/1538-4357/abc55d: Table 1
# liquids (van Oss 2006, the values of PROBE_LIQUIDS), Table 3 angles (circle fitting), Table 4 results.
YU_ANGLES = {
    "plasma": {"water": 31.2, "glycerol": 42.3, "formamide": 28.2, "diiodomethane": 40.0, "ethylene-glycol": 35.3,
               "dmso": 27.3, "toluene": 0.0, "tetradecane": 0.0},
    "uv": {"water": 36.7, "glycerol": 53.1, "formamide": 40.5, "diiodomethane": 37.0, "ethylene-glycol": 26.1,
           "dmso": 16.3, "toluene": 0.0, "tetradecane": 0.0},
}
YU_LIQUIDS = {"dmso": ProbeLiquid("dmso", 44.0, 36.0, 0.5, 32.0),
              "toluene": ProbeLiquid("toluene", 28.5, 28.5, 0.0, 0.72),
              "tetradecane": ProbeLiquid("tetradecane", 26.6, 26.6, 0.0, 0.0)}


@pytest.mark.parametrize("sample, method, names, dispersive, polar", [
    ("plasma", "owrk", ("diiodomethane", "water"), 39.6, 28.5),
    ("uv", "owrk", ("diiodomethane", "water"), 41.1, 24.9),
    ("plasma", "wu", ("diiodomethane", "water"), 40.2, 31.9),
    ("uv", "wu", ("diiodomethane", "water"), 41.5, 29.0),
    ("plasma", "owrk", tuple(YU_ANGLES["plasma"]), 26.5, 27.7),
    ("uv", "owrk", tuple(YU_ANGLES["uv"]), 27.3, 23.9),
])
def test_owrk_and_wu_yu_2020(sample, method, names, dispersive, polar):
    result = surface_energy({n: YU_ANGLES[sample][n] for n in names}, method, YU_LIQUIDS)
    assert result.components["dispersive"] == pytest.approx(dispersive, abs=0.05)
    assert result.components["polar"] == pytest.approx(polar, abs=0.05)


@pytest.mark.parametrize("sample, polar_liquid, lw, acid, base, acid_tol", [
    ("plasma", "formamide", 38.4, 0.8, 45.5, 0.05),
    ("plasma", "glycerol", 38.4, 0.62, 47.0, 0.005),
    ("uv", "formamide", 39.8, 0.03, 48.7, 0.005),
    ("uv", "glycerol", 39.8, 0.002, 50.5, 0.0005),
    ("uv", "dmso", 39.8, 0.002, 50.6, 0.0005),
])
def test_vocg_yu_2020(sample, polar_liquid, lw, acid, base, acid_tol):
    names = ("diiodomethane", polar_liquid, "water")
    result = surface_energy({n: YU_ANGLES[sample][n] for n in names}, "vocg", YU_LIQUIDS)
    assert result.components["lw"] == pytest.approx(lw, abs=0.05)
    assert result.components["acid"] == pytest.approx(acid, abs=acid_tol)
    assert result.components["base"] == pytest.approx(base, abs=0.05)


def test_vocg_yu_2020_negative_root_is_held_at_zero():
    """Yu et al. give no result (n/a) for plasma tholin with diiodomethane, DMSO and water: the
    angles need a negative square root of gamma^+."""
    names = ("diiodomethane", "dmso", "water")
    result = surface_energy({n: YU_ANGLES["plasma"][n] for n in names}, "vocg", YU_LIQUIDS)
    assert result.components["acid"] == 0.0
    assert any("acid held at 0" in note for note in result.notes)
    assert all(math.isfinite(v) for v in (result.total, *result.components.values(), *result.uncertainty.values()))


# Kwok and Neumann's data as tabulated by Georgiev, Baluschev, Bacheva, Landfester, Colloids Interfaces 10
# (2026) 85, doi:10.3390/colloids10060085, Table 1: (gamma_L, angle, gamma_S from the Li-Neumann equation of
# state with beta 0.0001247), rounded to 0.1 mJ/m2.
KWOK_NEUMANN = {
    "poly(propene-alt-N-methyl maleimide)": [(49.98, 30.71, 43.7), (65.02, 60.25, 41.7), (72.7, 69.81, 41.8)],
    "poly(propene-alt-N-(n-propyl)maleimide)": [(42.92, 35.19, 35.9), (44.31, 30.75, 38.6), (46.51, 39.98, 37.1),
                                                (53.77, 54.04, 36.5), (65.02, 70.67, 35.7), (72.7, 77.51, 37.0)],
    "polystyrene": [(42.68, 50.67, 29.7), (44.68, 52.41, 30.5), (48.66, 61.2, 29.3), (59.08, 74.76, 29.4),
                    (63.11, 78.38, 30.0), (72.7, 88.42, 30.2)],
    "FC725-coated silicon wafer": [(25.64, 71.02, 11.8), (27.62, 73.41, 12.1), (39.83, 90.48, 11.9),
                                   (45.16, 94.47, 12.5), (48.66, 100.05, 11.6), (53.77, 101.07, 13.2),
                                   (59.08, 106.89, 12.7), (63.13, 110.21, 12.7), (72.7, 119.31, 11.9)],
}


@pytest.mark.parametrize("solid", KWOK_NEUMANN)
def test_neumann_kwok_neumann_data(solid):
    """Within the table's rounding (0.05), except two rows that differ by up to 0.065."""
    rows = KWOK_NEUMANN[solid]
    liquids = {f"l{i}": ProbeLiquid(f"l{i}", gamma_l) for i, (gamma_l, _, _) in enumerate(rows)}
    result = surface_energy({f"l{i}": angle for i, (_, angle, _) in enumerate(rows)}, "neumann", liquids)
    differences = [abs(result.components[f"l{i}"] - gamma_s) for i, (_, _, gamma_s) in enumerate(rows)]
    assert max(differences) <= 0.065
    assert sum(d > 0.0505 for d in differences) <= 1


# Żenkiewicz, Polimery 51 (2006) 584, Table 1: gamma_S from the water angle by the Li-Neumann equation
# (beta 0.0001247), water 72.8 mJ/m2 as in Żenkiewicz, J. Achiev. Mater. Manuf. Eng. 24 (2007) 137.
ZENKIEWICZ_2006 = [(105, 20.0), (100, 23.0), (95, 26.1), (90, 29.2), (85, 32.4), (80, 35.5), (75, 38.6), (70, 41.7),
                   (65, 44.8), (60, 47.8), (55, 50.8)]


@pytest.mark.parametrize("angle, gamma_s", ZENKIEWICZ_2006)
def test_neumann_zenkiewicz_2006(angle, gamma_s):
    assert surface_energy({"water": angle}, "neumann").total == pytest.approx(gamma_s, abs=0.051)


def test_drops_give_mean_and_standard_error():
    drops = [108.0, 110.0, 109.0, 111.5, 107.5]
    result = surface_energy({"water": drops, "diiodomethane": Angle(80.0, 0.5)}, "owrk")
    water = result.inputs[0]
    assert water.angle_deg == pytest.approx(np.mean(drops))
    assert water.uncertainty_deg == pytest.approx(np.std(drops, ddof=1) / math.sqrt(5))
    assert water.drops == 5
    assert result.inputs[1].drops is None and result.inputs[1].uncertainty_deg == 0.5


@pytest.mark.parametrize("drops", [[20.0, 22.0], (20.0, 22.0), np.array([20.0, 22.0]), np.array([20, 22]),
                                   np.array([20, 22], np.float32), [np.float64(20), 22], deque([20.0, 22.0]),
                                   range(20, 23, 2), (a for a in (20.0, 22.0))],
                         ids=lambda drops: type(drops).__name__)
def test_every_plain_sequence_is_the_angles_of_several_drops(drops):
    used = surface_energy({"water": drops}, "neumann").inputs[0]
    assert (used.angle_deg, used.uncertainty_deg, used.drops) == (21.0, pytest.approx(1.0), 2)


@pytest.mark.parametrize("angle", [78, 78.0, np.float64(78.0), np.float32(78.0), np.int64(78), np.array(78.0)],
                         ids=lambda angle: type(angle).__name__)
def test_a_number_is_one_angle_without_uncertainty(angle):
    used = surface_energy({"water": angle}, "neumann").inputs[0]
    assert (used.angle_deg, used.uncertainty_deg, used.drops) == (78.0, 0.0, None)


@pytest.mark.parametrize("angle", [Angle(78.0, 12.5), Angle(np.float64(78.0), np.float32(12.5))])
def test_an_angle_carries_its_uncertainty(angle):
    used = surface_energy({"water": angle}, "neumann").inputs[0]
    assert (used.angle_deg, used.uncertainty_deg, used.drops) == (78.0, 12.5, None)


@pytest.mark.parametrize("deg, uncertainty_deg, message", [
    (180, 1, "contact angle 180 deg must be at least 0 and below 180"),
    (-1, 1, "contact angle -1 deg must be at least 0"),
    (math.nan, 1, "contact angle nan deg must be at least 0"),
    (78, -1, "must be at least 0 and finite, got -1 deg"),
    (78, math.inf, "must be at least 0 and finite, got inf deg"),
    (78, math.nan, "must be at least 0 and finite, got nan deg"),
    ("78", 1, "takes two numbers in degrees, the angle and its standard uncertainty, got '78' and 1"),
    ([78, 82], 1, "takes two numbers in degrees, the angle and its standard uncertainty, got [78, 82] and 1"),
])
def test_angle_refuses_what_is_no_angle_with_an_uncertainty(deg, uncertainty_deg, message):
    with pytest.raises(ValueError) as info:
        Angle(deg, uncertainty_deg)
    assert message in str(info.value)


@pytest.mark.parametrize("drops, noted", [((78, 2), True), ([60, 71], True), ([60, 69], False)])
def test_drops_that_differ_much_are_noted(drops, noted):
    """(78, 2) is no angle with an uncertainty but two drops, and hardly meant as such."""
    notes = " ".join(surface_energy({"water": drops}, "neumann").notes)
    assert ("the 2 drops of water differ much" in notes) == noted


@pytest.mark.parametrize("method, angles", [
    ("owrk", {"water": Angle(80.0, 1.0), "diiodomethane": Angle(40.0, 1.5)}),
    ("wu", {"water": Angle(80.0, 1.0), "diiodomethane": Angle(40.0, 1.5)}),
    ("vocg", {n: Angle(vocg_angle(PROBE_LIQUIDS[n], 40.0, 2.0, 20.0), 1.0) for n in ("water", "diiodomethane",
                                                                                      "formamide")}),
    ("neumann", {"water": Angle(80.0, 1.0)}),
])
def test_monte_carlo_uncertainty_matches_linear_propagation(method, angles):
    """Away from the bounds the Monte Carlo uncertainty agrees with first-order propagation. Near a
    bound it does not, by design: there the draws pile up at 0."""
    result = surface_energy(angles, method)
    step = 1e-4
    gradients = []
    for name, a in angles.items():
        up = surface_energy({**angles, name: Angle(a.deg + step, a.uncertainty_deg)}, method)
        down = surface_energy({**angles, name: Angle(a.deg - step, a.uncertainty_deg)}, method)
        gradients.append({k: (up.components[k] - down.components[k]) / (2 * step) * a.uncertainty_deg
                          for k in up.components})
    for key in result.components:
        linear = math.sqrt(sum(g[key] ** 2 for g in gradients))
        assert result.uncertainty[key] == pytest.approx(linear, rel=0.05)
    assert MC_DRAWS >= 1000


@pytest.mark.parametrize("method, angles", [("owrk", {"water": 80.0, "diiodomethane": 40.0}),
                                            ("neumann", {"water": 75.98})])
def test_no_uncertainty_gives_zero_and_a_note(method, angles):
    result = surface_energy(angles, method)
    assert list(result.uncertainty.values()) == pytest.approx([0.0] * len(result.uncertainty), abs=1e-9)
    assert any("no angle uncertainties" in note for note in result.notes)


def test_negative_polar_root_is_held_at_zero():
    """A water angle above what a purely dispersive solid gives: the OWRK line has a negative slope."""
    water = owrk_angle(PROBE_LIQUIDS["water"], 20.0, 0.0) + 0.5
    diiodomethane = owrk_angle(PROBE_LIQUIDS["diiodomethane"], 20.0, 0.0)
    result = surface_energy({"water": Angle(water, 1.0), "diiodomethane": Angle(diiodomethane, 1.0)}, "owrk")
    assert result.components["polar"] == 0.0
    assert any("polar held at 0" in note for note in result.notes)
    assert all(math.isfinite(v) for v in (result.total, *result.components.values(), *result.uncertainty.values()))
    assert result.uncertainty["polar"] > 0


@pytest.mark.parametrize("reading", [30.1, 13.2, 40.0])
@pytest.mark.parametrize("method", ["owrk", "wu", "neumann"])
def test_drops_that_read_the_same_count_as_one_reading_without_uncertainty(method, reading):
    """The SD of equal readings is rounding error, not a spread: it must not steer the solution."""
    same = surface_energy({"water": [reading] * 3, "diiodomethane": Angle(10.0, 1.0)}, method)
    single = surface_energy({"water": reading, "diiodomethane": 10.0}, method)
    assert same.total == pytest.approx(single.total, abs=1e-6)
    assert same.inputs[0].uncertainty_deg == 0.0
    assert any("water (3 drops read the same)" in note for note in same.notes)


def test_the_spread_of_a_few_drops_does_not_move_the_solution():
    """Same mean angles, very different SD of the two water drops: the same surface energy."""
    others = {"diiodomethane": [38.0, 42.0], "formamide": [58.0, 62.0], "glycerol": [66.0, 70.0]}
    wide = surface_energy({**others, "water": [78.0, 82.0]})
    tight = surface_energy({**others, "water": [79.98, 80.02]})
    assert wide.components["polar"] == pytest.approx(tight.components["polar"], abs=1e-9)
    assert wide.uncertainty["polar"] > tight.uncertainty["polar"]


@pytest.mark.parametrize("n, factor", [(2, 1.837), (3, 1.321), (5, 1.142), (30, 1.018)])
def test_few_drops_widen_the_uncertainty_as_students_t(n, factor):
    """The central 68.27 % of t with n - 1 degrees of freedom is wider than the normal one."""
    drops = [79.0, 81.0] * (n // 2) + [80.0] * (n % 2)
    sem = float(np.std(drops, ddof=1)) / math.sqrt(n)
    from_drops = surface_energy({"water": drops}, "neumann").uncertainty["total"]
    from_normal = surface_energy({"water": Angle(80.0, sem)}, "neumann").uncertainty["total"]
    assert from_drops / from_normal == pytest.approx(factor, rel=0.05)


def test_wu_finds_the_exact_solution_away_from_owrk():
    result = surface_energy({"glycerol": 66.0, "ethylene-glycol": 47.0}, "wu")
    assert result.components["dispersive"] == pytest.approx(20.35, abs=0.01)
    assert result.components["polar"] == pytest.approx(14.50, abs=0.01)
    assert any("similar polar to dispersive ratios" in note for note in result.notes)


def test_wu_names_a_second_solution():
    """Angles of a solid of 30 + 10 mJ/m2 for two alike liquids: either solution may be the one given,
    and the note gives the other."""
    names = ("glycerol", "ethylene-glycol")
    result = surface_energy({n: wu_angle(PROBE_LIQUIDS[n], 30.0, 10.0) for n in names}, "wu")
    given = abs(result.components["dispersive"] - 30.0) < 0.01
    assert given or any("second solution: dispersive 30.00, polar 10.00" in note for note in result.notes)


@pytest.mark.parametrize("names, noted", [(("water", "diiodomethane"), False), (("water", "glycerol"), False),
                                          (("formamide", "glycerol"), True)])
def test_liquids_too_alike_are_noted(names, noted):
    result = surface_energy({n: owrk_angle(PROBE_LIQUIDS[n], 30.0, 10.0) for n in names})
    assert any("similar polar to dispersive ratios" in note for note in result.notes) == noted


def test_angles_that_look_like_radians_are_noted():
    assert any("not radians" in note for note in surface_energy({"water": 1.4}, "neumann").notes)


def test_custom_liquid():
    toluene = ProbeLiquid("toluene", 28.5, 28.5, 0.0, 0.72, "van Oss 2006")
    liquids = (PROBE_LIQUIDS["water"], PROBE_LIQUIDS["formamide"], PROBE_LIQUIDS["diiodomethane"], toluene)
    angles = {q.name.title(): Angle(vocg_angle(q, 25, 0.5, 30), 1) for q in liquids}
    result = surface_energy(angles, "vocg", {"toluene": toluene})
    assert result.components["lw"] == pytest.approx(25, abs=0.01)
    assert result.inputs[3].liquid is toluene


@pytest.mark.parametrize("angles, method, message", [
    ({"water": 80, "mercury": 140}, "owrk", "unknown liquid 'mercury'; known: water, diiodomethane"),
    ({"water": 180, "diiodomethane": 40}, "owrk", "180 deg for water must be at least 0 and below 180"),
    ({"water": -1, "diiodomethane": 40}, "owrk", "must be at least 0"),
    ({"water": 80}, "owrk", "two or more liquids"),
    ({"diiodomethane": 40, "1-bromonaphthalene": 30}, "owrk", "needs a polar liquid"),
    ({"diiodomethane": 40, "hexadecane": 30}, "wu", "needs a polar liquid"),
    ({"water": 80, "diiodomethane": 40}, "vocg", "three or more liquids"),
    ({"water": 80, "formamide": 60, "glycerol": 65}, "vocg", "needs an apolar liquid"),
    ({"water": 80, "diiodomethane": 40, "1-bromonaphthalene": 30}, "vocg", "two polar liquids"),
    ({"water": 80, "diiodomethane": 40}, "fowkes", "unknown method 'fowkes'"),
    ({}, "owrk", "no contact angles"),
])
def test_refusals(angles, method, message):
    with pytest.raises(ValueError, match=None) as info:
        surface_energy(angles, method)
    assert message in str(info.value)


@pytest.mark.parametrize("value, message", [
    ("80", "angle for water must be a number, an Angle(deg, uncertainty_deg) or a list of the angles of several "
           "drops, got '80'"),
    (np.array("80"), "angle for water must be a number"),
    (None, "angle for water must be a number"),
    ({80.0, 82.0}, "angle for water must be a number"),
    ({80.0: 2.0}, "angle for water must be a number"),
    (["80", "82"], "the angle of each drop of water must be a number, got '80'"),
    ([80.0, None], "the angle of each drop of water must be a number, got None"),
    ([[80.0, 82.0], [81.0, 83.0]], "the angle of each drop of water must be a number, got [80.0, 82.0]"),
    (np.full((40, 40), 80.0), "the angle of each drop of water must be a number, got [80.0, 80.0,"),
    ([np.full((40, 40), 80.0)], "the angle of each drop of water must be a number, got array("),
    ([Angle(80.0, 1.0)], "the angle of each drop of water must be a number, got Angle("),
    ([], "no angles for water"),
    ((), "no angles for water"),
    (np.array([]), "no angles for water"),
    (math.nan, "contact angle nan deg for water"),
    ([80.0, math.nan], "contact angle nan deg for water"),
    (np.ma.array([80.0, 20.0], mask=[False, True]), "the angle of each drop of water must be a number, got None"),
    ((80.0, 190.0), "contact angle 190 deg for water must be at least 0 and below 180"),
])
def test_values_that_are_no_angles_are_refused_in_one_line_that_names_the_liquid(value, message):
    with pytest.raises(ValueError) as info:
        surface_energy({"water": value}, "neumann")
    assert message in str(info.value) and "\n" not in str(info.value)


@pytest.mark.parametrize("liquids, message", [
    ({"oil": (30, 30)}, "liquids must map each name to its ProbeLiquid"),
    ({"oil": LIQUIDS["hexadecane"]}, "liquids must map each name to its ProbeLiquid"),
    ([ProbeLiquid("oil", 30, 30)], "liquids must map each name to its ProbeLiquid"),
    ({"Oil": ProbeLiquid("oil", 30, 30), "oil": ProbeLiquid("oil", 31, 31)}, "gives a liquid twice: Oil, oil"),
])
def test_liquids_that_cannot_be_used_as_given_are_refused(liquids, message):
    with pytest.raises(ValueError) as info:
        surface_energy({"water": 80, "oil": 20}, "owrk", liquids)
    assert message in str(info.value)


@pytest.mark.parametrize("method", ["owrk", "wu"])
@pytest.mark.parametrize("dispersive", [None, 0.0])
def test_a_liquid_without_a_dispersive_part_is_refused(method, dispersive):
    with pytest.raises(ValueError, match=r"needs the dispersive part \(above 0\) of ion"):
        surface_energy({"diiodomethane": 40, "ion": 60}, method, {"ion": ProbeLiquid("ion", 50, dispersive)})


def test_inconsistent_custom_liquid_is_refused():
    with pytest.raises(ValueError, match="must come from one table"):
        ProbeLiquid("glycerol", 63.4, 37.0, 3.92, 57.4)
    with pytest.raises(ValueError, match="in mJ/m2"):
        ProbeLiquid("water", 0.0728)


def test_ill_conditioned_vocg_is_noted():
    angles = {n: Angle(vocg_angle(PROBE_LIQUIDS[n], 40, 0.5, 20), 1.0)
              for n in ("diiodomethane", "formamide", "glycerol")}
    result = surface_energy(angles, "vocg")
    assert any("ill-conditioned" in note for note in result.notes)


def results_csv(path, angles, failed=1, liquids=("",)):
    """One row per angle, with the liquids in turn, and the failed rows."""
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, COLUMNS)
        w.writeheader()
        for i, angle in enumerate(angles):
            w.writerow({c: "nan" for c in COLUMNS} | {"source": f"d{i}.png", "mean_deg": f"{angle:.6f}", "error": "",
                                                      "method": "young-laplace", "flags": "", "scale_source": "",
                                                      "liquid": liquids[i % len(liquids)]})
        for i in range(failed):
            w.writerow({c: "nan" for c in COLUMNS} | {"source": f"f{i}.png", "error": "no drop found", "method": "",
                                                      "flags": "", "scale_source": "", "liquid": ""})


def test_read_angles(tmp_path):
    path = tmp_path / "water.csv"
    results_csv(path, [108.0, 110.5, 109.25])
    assert read_angles(path) == [108.0, 110.5, 109.25]
    (tmp_path / "other.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="not a dropangle results CSV"):
        read_angles(tmp_path / "other.csv")
    results_csv(tmp_path / "failed.csv", [], failed=2)
    with pytest.raises(ValueError, match="no measured rows"):
        read_angles(tmp_path / "failed.csv")


DROPS = [40.0, 42.0, 41.0]


@pytest.mark.parametrize("liquid, measured_as", [
    ("diiodomethane", ("diiodomethane",)), ("diiodomethane", ("",)), ("Ethylene glycol", ("ethylene-glycol",)),
    ("ethylene-glycol", ("Ethylene_Glycol", "")), ("Brine", ("brine",))])
def test_drops_measured_as_the_same_liquid_are_read(tmp_path, recwarn, liquid, measured_as):
    results_csv(tmp_path / "r.csv", DROPS, liquids=measured_as)
    assert read_angles(tmp_path / "r.csv", liquid) == DROPS
    assert not recwarn.list


@pytest.mark.parametrize("measured_as, other", [(("water",), "water"), (("diiodomethane", "", "water"), "water"),
                                                (("Formamide", "brine"), "Formamide")])
def test_drops_measured_as_another_probe_liquid_are_refused(tmp_path, capsys, measured_as, other):
    path = tmp_path / "r.csv"
    results_csv(path, DROPS, liquids=measured_as)
    message = (f"{path} holds drops measured with the properties of {other}, not of diiodomethane, which can "
               "shift their angles by several degrees; measure them again with dropangle measure --liquid "
               "diiodomethane, or give the right file")
    with pytest.raises(ValueError) as info:
        read_angles(path, "Diiodomethane")
    assert str(info.value) == message
    assert sfe_main(["water=80", f"diiodomethane={path}"]) == 2
    captured = capsys.readouterr()
    assert captured.err == f"dropangle: error: {message}\n" and not captured.out
    assert read_angles(path) == DROPS


@pytest.mark.parametrize("liquid, measured_as", [
    ("diiodomethane", "liquid (3310 kg/m3, 50 mN/m)"), ("diiodomethane", "CH2I2"), ("brine", "water"),
    ("brine", "liquid (1190 kg/m3, 81 mN/m)")])
def test_a_name_that_may_mean_the_same_liquid_gives_a_note(tmp_path, capsys, liquid, measured_as):
    path = tmp_path / "r.csv"
    results_csv(path, DROPS, liquids=(measured_as,))
    note = (f"the drops of {liquid} in r.csv were measured with the properties of {measured_as}; if those are not the "
            f"properties of {liquid}, measure the drops again with the right ones")
    with pytest.warns(UserWarning) as caught:
        assert read_angles(path, liquid) == DROPS
    assert [str(w.message) for w in caught] == [note] and caught[0].filename == __file__
    assert sfe_main(["--liquid", "brine=81,24", "--method", "neumann", f"{liquid}={path}"]) == 0
    assert f"\nnote: {note}\n" in capsys.readouterr().out


def test_a_csv_without_a_liquid_column_is_not_checked(tmp_path, recwarn, capsys):
    path = tmp_path / "old.csv"
    path.write_text("source,mean_deg,flags,error\na.png,40.5,,\n", encoding="utf-8")
    assert read_angles(path, "diiodomethane") == [40.5]
    assert sfe_main(["--method", "neumann", f"diiodomethane={path}"]) == 0
    assert "properties" not in capsys.readouterr().out and not recwarn.list


def test_the_liquid_of_a_measured_drop_is_checked(tmp_path):
    image = next(IMAGES.glob("cfrp-*.png"))
    write_csv([measure(image, liquid="diiodomethane")], tmp_path / "r.csv")
    assert len(read_angles(tmp_path / "r.csv", "diiodomethane")) == 1
    with pytest.raises(ValueError, match="with the properties of diiodomethane, not of water"):
        read_angles(tmp_path / "r.csv", "water")


def sfe_main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="dropangle")
    add_sfe_command(parser.add_subparsers(dest="command", required=True))
    return run_sfe(parser.parse_args(["sfe", *argv]))


def test_cli_table(tmp_path, capsys):
    path = tmp_path / "water.csv"
    results_csv(path, [108.0, 110.5, 109.25])
    assert sfe_main([f"water={path}", "diiodomethane=80.9+-0.4", "formamide=91.2±0.9"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("Owens-Wendt-Rabel-Kaelble from 3 liquids\n")
    lines = out.splitlines()
    assert lines[2].split() == ["water", "109.25", "0.72", "3"]
    assert lines[3].split() == ["diiodomethane", "80.90", "0.40", "-"]
    assert [line.split()[0] for line in lines[6:9]] == ["dispersive", "polar", "total"]
    assert "residual" in out


def test_cli_methods_and_custom_liquid(capsys):
    assert sfe_main(["--method", "neumann", "water=108.3+-0.6", "formamide=91.2"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("Neumann equation of state from 2 liquids\n") and "\nmean " in out
    assert sfe_main(["--method", "vocg", "--liquid", "dmso=44,36,0.5,32", "water=31.2", "diiodomethane=40",
                     "dmso=27.3"]) == 0
    assert "\nacid_base " in capsys.readouterr().out


@pytest.mark.parametrize("argv, message", [
    (["water=80"], "two or more liquids"),
    (["water=80", "oil=40"], "unknown liquid 'oil'"),
    (["water=eighty", "diiodomethane=40"], "is neither an angle"),
    (["water", "diiodomethane=40"], "expected LIQUID=VALUE"),
    (["--liquid", "oil=40", "water=80", "oil=40"], "--liquid takes"),
    (["water=80", "water=81"], "given twice"),
    (["water=180+-1", "diiodomethane=40"], "contact angle 180 deg for water must be at least 0 and below 180"),
    (["water=80", "diiodomethane=-4"], "contact angle -4 deg for diiodomethane must be at least 0"),
])
def test_cli_errors(argv, message, capsys):
    assert sfe_main(argv) == 2
    err = capsys.readouterr().err
    assert err.startswith("dropangle: error: ") and err.count("\n") == 1
    assert message in err


@pytest.mark.parametrize("method, angles, residual", [
    ("owrk", {"water": 120.0, "diiodomethane": 60.0}, 9.9),
    ("wu", {"water": 120.0, "diiodomethane": 60.0}, None),
    ("vocg", {"water": 75.0, "diiodomethane": 35.0, "formamide": 65.0}, 4.6)])
def test_a_part_held_at_zero_says_how_far_the_fit_is_off(method, angles, residual):
    """With a part at its bound the fit no longer matches the angles, even with as many liquids as
    unknowns."""
    result = surface_energy({k: Angle(v, 1.0) for k, v in angles.items()}, method)
    assert result.residual_deg > 2 if residual is None else result.residual_deg == pytest.approx(residual, abs=0.1)
    assert any("so the values are a compromise" in note for note in result.notes)
    assert any("held at 0" in note and "uncertainty is not known" in note for note in result.notes)


def test_noise_alone_gives_no_misfit_note():
    rng = np.random.default_rng(3)
    names = ("water", "diiodomethane", "formamide")
    for _ in range(40):
        angles = {n: Angle(owrk_angle(PROBE_LIQUIDS[n], 30.0, 8.0) + rng.normal(), 1.0) for n in names}
        assert not any("compromise" in note for note in surface_energy(angles).notes)


@pytest.mark.parametrize("text, message", [("mean_deg,error\n80.5,\n\"81,2\",\n", "line 3: mean_deg '81,2'"),
                                           ("mean_deg;error\n80.5;\n", "separated by semicolons")])
def test_csv_cells_that_are_not_numbers_are_refused(tmp_path, text, message):
    (tmp_path / "r.csv").write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        read_angles(tmp_path / "r.csv")


def test_cli_counts_drops_with_warnings(tmp_path, capsys):
    path = tmp_path / "water.csv"
    with open(path, "w", newline="", encoding="utf-8") as fh:
        rows = csv.DictWriter(fh, COLUMNS, restval="")
        rows.writeheader()
        for angle, flags in ((80, "gravity_unknown;left:foot_not_found"), (81, "gravity_unknown;left:uncertain"),
                             (79, "near_border")):
            rows.writerow({"source": "x.png", "mean_deg": angle, "flags": flags})
    assert sfe_main(["--method", "neumann", f"water={path}"]) == 0
    assert "note: 2 of the 3 drops of water carry a warning in water.csv" in capsys.readouterr().out


def test_cli_refuses_a_liquid_defined_twice_and_other_encodings(tmp_path, capsys):
    path = tmp_path / "water.csv"
    path.write_text("mean_deg,error\n80,\n", encoding="utf-16")
    assert sfe_main(["--method", "neumann", f"water={path}"]) == 2
    assert "water.csv is not a UTF-8 text file" in capsys.readouterr().err
    assert sfe_main(["--liquid", "oil=30,30", "--liquid", "oil=31,31", "oil=20", "water=80"]) == 2
    assert "gives a liquid twice" in capsys.readouterr().err


@pytest.mark.parametrize("value, noted", [((9, 1), True), ((78, 2), True), ((78.0, 82.0), False), ([9, 1], False),
                                          ((9, 1, 8), False)])
def test_a_tuple_that_was_an_angle_with_its_uncertainty_is_noted(value, noted):
    notes = " ".join(surface_energy({"water": value}, "neumann").notes)
    assert (f"was read as the angles of two drops; an angle with its uncertainty is Angle({value[0]:g}, {value[1]:g})"
            in notes) is noted


def test_a_large_uncertainty_is_noted():
    large = surface_energy({"water": Angle(78, 82)}, "neumann")
    assert "the uncertainty of water, 82 deg, is large; check it" in large.notes
    assert surface_energy({"water": Angle(78, 2)}, "neumann").notes == ()
