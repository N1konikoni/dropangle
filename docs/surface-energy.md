# Surface free energy

- [An example](#an-example)
- [Choose a method](#choose-a-method)
- [From your own photos](#from-your-own-photos)
- [How far to trust the result](#how-far-to-trust-the-result)
- [The notes in the output](#the-notes-in-the-output)
- [The probe liquids](#the-probe-liquids)
- [Python](#python)

`dropangle sfe` computes the surface free energy of a solid, in mJ/m², from the contact angles of known liquids
on it.

## An example

Give each liquid and its angle in degrees. Type the command without the `$`:

```console
$ dropangle sfe water=36.7 diiodomethane=37.0
```

```text
Owens-Wendt-Rabel-Kaelble from 2 liquids
liquid           angle    unc  drops
water            36.70   0.00      -
diiodomethane    37.00   0.00      -
component        mJ/m2    unc
dispersive       41.09   0.00
polar            24.93   0.00
total            66.02   0.00
note: no angle uncertainties given, so the uncertainties are 0
angles in degrees, energies in mJ/m2; unc is the standard uncertainty, from 4000 Monte Carlo draws of the angles
```

The angles are those of a UV tholin film in Yu et al. (ApJ 905 (2020) 88, Table 3). Their Table 4 gives the same
parts, 41.1 and 24.9 mJ/m². With `--method wu`, dropangle gives 41.51 and 29.03 for their 41.5 and 29.0. With
`formamide=40.5` added and `--method vocg`, it gives 39.84, 0.03 and 48.68 for their 39.8, 0.03 and 48.7.

A value can be:

- an angle, `108.3`;
- an angle and its standard uncertainty, `108.3+-0.6` or `108.3±0.6`;
- a CSV written by `dropangle measure --out`, for example `water=water.csv`.

## Choose a method

| `--method` | gives | needs |
|---|---|---|
| `owrk` (default), Owens-Wendt-Rabel-Kaelble | dispersive and polar parts | two or more liquids, one of them polar; water and diiodomethane are the usual pair |
| `wu`, harmonic mean | dispersive and polar parts | the same |
| `vocg`, van Oss-Chaudhury-Good | Lifshitz-van der Waals (`lw`), acid and base parts | three or more liquids, one apolar and two polar, water among them if possible |
| `neumann`, equation of state | one value per liquid, and their mean | one liquid or more |

The methods rest on different models and give different values for the same angles, 66.0 and 70.5 mJ/m² in the
example. Compare only values from the same method and the same liquids, and report both with the result.

## From your own photos

1. Put the photos of each liquid in a folder of their own.
2. Measure each folder with the name of its liquid, for example
   `dropangle measure water --out water.csv` and
   `dropangle measure dim --liquid diiodomethane --out dim.csv`.
3. Look at the overlay pictures of the drops with warnings. They count in the next step too. To leave out a drop
   that was measured wrongly, delete its row from the CSV.
4. Run `dropangle sfe water=water.csv diiodomethane=dim.csv`.

dropangle uses the average of the drops, and takes the uncertainty from their spread (the standard error, SD/√n).
Photos that failed are left out. The CSV records the liquid you named, and `dropangle sfe` refuses drops that were
measured as another one of the [probe liquids](#the-probe-liquids). It cannot check drops measured with `circle` or
`polynomial`, which do not use the liquid.

An example with one CSV, the 24 water drops on CFRP in `benchmark/images`
([cfrp-water.csv](examples/cfrp-water.csv)):

```console
$ dropangle sfe water=cfrp-water.csv --method neumann
```

```text
Neumann equation of state from 1 liquid
liquid       angle    unc  drops    mJ/m2    unc
water        72.51   1.09     24    40.15   0.71
total        40.15   0.71
note: 2 of the 24 drops of water carry a warning in cfrp-water.csv
angles in degrees, energies in mJ/m2; unc is the standard uncertainty, from 4000 Monte Carlo draws of the angles
```

## How far to trust the result

**The stated uncertainty covers the spread of the drops only.** If all angles of a liquid read high or low, the
energy is off by more than it says.

This happens. On a public dataset, dropangle's angles of diiodomethane are 6° higher than those of a goniometer on
the same solids ([accuracy](accuracy.md#photographs)). The energies from its angles, measured with the drops' volume
of 2 µL, are lower:

| solid, `owrk` with water and diiodomethane | from dropangle's angles | from the goniometer's angles | published, other drops |
|---|---|---|---|
| POM | 42.6 ± 0.9 | 45.0 ± 0.5 | 43.0 |
| PTFE | 14.4 ± 0.3 | 17.7 ± 0.2 | 17.9 |

On PTFE the difference to the goniometer is more than 3 mJ/m², twelve times the stated uncertainty. With `neumann`
and diiodomethane alone, dropangle is 2.6 lower on POM and 3.0 on PTFE. The
[benchmark page](../benchmark/public/README.md#surface-free-energy) has the values for every liquid.

If you compare with energies from another instrument, measure a solid of known energy with both first.

The uncertainties come from 4000 random draws of the angles, each solved like the measured ones. An angle given
with its uncertainty is drawn from a normal distribution, the average of several drops from Student's t. The
result is half the width of the middle 68 % (JCGM 101). A run repeats exactly. The values of the liquids count as
exact, and every liquid counts the same.

## The notes in the output

A `note` line says where the result is weak:

- **No uncertainty given.** With plain angles, or a single drop, the uncertainty leaves that liquid out.
- **A part held at 0.** The angles would make this part negative. Read it as small, not as exactly 0. Its
  uncertainty is not known.
- **No solid gives all these angles.** With more liquids than unknowns, `residual` is the average (RMS) difference
  between the angles you gave and those the result predicts. When it is large, the method does not fit these liquids
  together, or one angle is wrong.
- **Liquids too alike.** The parts then change a lot with a small error in the angles. Pair a polar liquid with an
  apolar one.
- **A second solution.** The equations of `wu` can have two. The one nearer to `owrk` is given and the note shows the
  other.

## The probe liquids

At 20 °C, in mJ/m²:

| liquid | total | dispersive (`lw`) | polar | acid | base |
|---|---|---|---|---|---|
| `water` | 72.8 | 21.8 | 51.0 | 25.5 | 25.5 |
| `diiodomethane` | 50.8 | 50.8 | 0 | 0.01 | 0 |
| `formamide` | 58.0 | 39.0 | 19.0 | 2.28 | 39.6 |
| `ethylene-glycol` | 48.0 | 29.0 | 19.0 | 3.0 | 30.1 |
| `glycerol` | 64.0 | 34.0 | 30.0 | 3.92 | 57.4 |
| `1-bromonaphthalene` | 44.4 | 44.4 | 0 | 0 | 0 |
| `hexadecane` | 27.5 | 27.5 | 0 | 0 | 0 |

They come from van Oss, Interfacial Forces in Aqueous Media, 2nd ed. (2006), Table XVII-1. `owrk` and `wu` take the
Lifshitz-van der Waals part as the dispersive part and the rest as polar. Other tables differ by up to 3 mJ/m² in a
part. Ström et al. (1987), for example, give 63.4 = 37.0 + 26.4 for glycerol.

`--liquid NAME=TOTAL,DISPERSIVE` or `--liquid NAME=TOTAL,DISPERSIVE,ACID,BASE` sets other values or adds a liquid:

```console
$ dropangle sfe glycerol=60 diiodomethane=40 --liquid glycerol=63.4,37.0
```

## Python

```python
from dropangle.sfe import ProbeLiquid, surface_energy

e = surface_energy({"water": [72.1, 73.4, 70.9], "diiodomethane": [40.2, 41.0, 39.1]})
print(f"total {e.total:.1f} ± {e.uncertainty['total']:.1f} mJ/m2")
for part, value in e.components.items():
    print(f"{part} {value:.1f} ± {e.uncertainty[part]:.1f}")

e = surface_energy({"glycerol": 60, "diiodomethane": 40}, liquids={"glycerol": ProbeLiquid("glycerol", 63.4, 37.0)})
print(f"total {e.total:.2f} mJ/m2", e.notes)
```

```text
total 46.1 ± 0.6 mJ/m2
dispersive 39.6 ± 0.4
polar 6.5 ± 0.5
total 42.86 mJ/m2 ('no angle uncertainties given, so the uncertainties are 0',)
```

The value of a liquid is a number, a list of the angles of several drops, or an `Angle` with its uncertainty:

```python
from dropangle.sfe import Angle, surface_energy

e = surface_energy({"water": Angle(78.2, 1.5), "diiodomethane": [45.1, 44.3, 46.0]})
print(f"total {e.total:.1f} ± {e.uncertainty['total']:.1f} mJ/m2")
```

```text
total 41.6 ± 0.7 mJ/m2
```

A list or tuple of two numbers is two drops, not an angle and its uncertainty.
`read_angles("dim.csv", "diiodomethane")` gives the list from a results CSV and refuses drops that were measured as
another liquid. `method` takes the
names of the [table above](#choose-a-method). `notes` holds the notes and `residual_deg` the residual.
