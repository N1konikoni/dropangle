"""Surface free energy of POM and PTFE (dataset pompffe) from the goniometer's angles and from
dropangle's on the same images, next to the values the dataset's authors published:

    python benchmark/public/run.py pompffe --method auto circle
    python benchmark/public/surface_energy.py

The authors published Neumann values for these drops (Schuster, Schvezov, Rosenberger, Int. J. Adhes.
Adhes. 2024, arXiv 2312.02077, Table A.1; the third form of the equation of state) and OWRK values
for other drops of the same materials (Int. J. Adhes. Adhes. 2018, arXiv 1810.10904, section 3).
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]

import fetch  # noqa: E402
import run  # noqa: E402

from dropangle.sfe import surface_energy  # noqa: E402

LIQUIDS = {"water": "water", "formamide": "formamide", "methylene iodine": "diiodomethane",
           "1-bromonaphthalene": "1-bromonaphthalene"}
NEUMANN = {"POM": {"water": 37.33, "formamide": 38.02, "diiodomethane": 40.33, "1-bromonaphthalene": 42.16},
           "PTFE": {"water": 18.23, "formamide": 20.11, "diiodomethane": 20.37, "1-bromonaphthalene": 23.26}}
OWRK = {"POM": 43.0, "PTFE": 17.9}

Angles = dict[str, dict[str, list[float]]]


def goniometer(root: Path) -> Angles:
    """Solid -> liquid -> the twelve angles of Contact angles.xlsx."""
    sheet = next(iter(run.read_xlsx(root / "Contact angles.xlsx").values()))
    column = {str(name).strip(): j for j, name in enumerate(sheet[0]) if name is not None}
    angles: Angles = {solid: {liquid: [] for liquid in LIQUIDS.values()} for solid in NEUMANN}
    for row in sheet[1:]:
        if isinstance(row[0], str):
            for solid in angles:
                angles[solid][LIQUIDS[run._pom_liquid(row[0])]].append(float(row[column[solid]]))
    return angles


def dropangle_angles(path: Path) -> Angles:
    """The same from a per-image CSV of run.py: the mean angle of every measured image."""
    angles: Angles = {solid: {liquid: [] for liquid in LIQUIDS.values()} for solid in NEUMANN}
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row["mean_deg"]:
                solid, liquid = row["category"].split(" ", 1)
                angles[solid][LIQUIDS[liquid]].append(float(row["mean_deg"]))
    return angles


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--data", type=Path, default=fetch.DATA, help="cache folder of fetch.py")
    parser.add_argument("--results", type=Path, default=HERE / "results", help="folder of run.py's CSV files")
    args = parser.parse_args()
    sources = {"goniometer": goniometer(args.data / "pompffe"),
               **{f"dropangle {m}": dropangle_angles(args.results / f"pompffe-{m}.csv") for m in ("auto", "circle")}}
    print("Surface free energy, mJ/m2 (+- standard uncertainty)\n")
    print("| solid | method | liquids | authors | " + " | ".join(sources) + " |")
    print("|---" * (4 + len(sources)) + "|")
    for solid in NEUMANN:
        pair = ("water", "diiodomethane")
        cells = [surface_energy({q: a[solid][q] for q in pair}, "owrk") for a in sources.values()]
        print(f"| {solid} | OWRK | water, diiodomethane | {OWRK[solid]:.1f} (other drops) | "
              + " | ".join(f"{e.total:.1f} +- {e.uncertainty['total']:.1f}" for e in cells) + " |")
        for liquid, published in NEUMANN[solid].items():
            cells = [surface_energy({liquid: a[solid][liquid]}, "neumann") for a in sources.values()]
            print(f"| {solid} | Neumann | {liquid} | {published:.1f} | "
                  + " | ".join(f"{e.total:.1f} +- {e.uncertainty['total']:.1f}" for e in cells) + " |")


if __name__ == "__main__":
    main()
