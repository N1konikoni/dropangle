# dropangle

[![tests](https://github.com/N1konikoni/dropangle/actions/workflows/tests.yml/badge.svg)](https://github.com/N1konikoni/dropangle/actions/workflows/tests.yml)

Contact angles of sessile drops from side-view images, one image or a whole folder at a time, and
the surface free energy of the solid from them. dropangle finds the drop and the substrate line,
fits the drop's outline on each side and gives the left and right angles with an uncertainty,
warnings where a result is doubtful, a CSV and an overlay picture of what was measured. Its
accuracy is measured on five public datasets and on 48 photographs that ship with the repository,
42 of them with manual angles.

![Overlay of a measured drop](docs/overlay.png)

- **Gravity included.** The default fit is the Young-Laplace drop shape. With a pixel scale, a
  drop volume or the needle width it uses the real capillary length; without any of them it fits
  gravity's effect to the drop's own outline. Circle and tangent fits ignore gravity and read
  several degrees low on drops a few millimetres wide, and far more above 120 degrees.
- **Says when not to trust it.** Each side has an uncertainty, and a result that may be wrong
  carries a warning instead of a confident number.
- **Handles real images.** Uneven light, a tilted substrate, a mirror reflection under the drop,
  a dispensing needle above or in the drop, colour images, 8 to 16 bit files, phone and camera
  pictures of any size (rotated as their EXIF says, larger ones averaged down to 1600 px a side).
- **Help where the search fails.** A region of interest and a baseline given by hand: for every
  image, per image from a CSV, or picked with the mouse in `dropangle pick`.
- **Several drops per image.** `--all-drops` measures each whole drop on the substrate on its own.
- **Surface free energy.** From the angles of probe liquids on one solid: OWRK, Wu and van
  Oss-Chaudhury-Good from two or three liquids, Neumann's equation of state from one, with
  uncertainties carried over from the angles.
- **Plain Python.** numpy, scipy, scikit-image, matplotlib and Pillow; no OpenCV. Only
  `dropangle pick` opens a window, a matplotlib one; everything else runs without a display.

## Install

Python 3.11 or newer:

```console
$ pip install git+https://github.com/N1konikoni/dropangle.git
```

## Command line

```console
$ dropangle measure benchmark/images/al-8ul-2.png benchmark/images/cfrp-4ul-3.png
```

```text
image              left    right     mean  warnings
al-8ul-2.png      78.53    79.28    78.91
cfrp-4ul-3.png    73.45    74.35    73.90
no pixel scale: gravity was fitted to each drop's shape and no sizes are given; --scale, --volume-ul or --needle-mm add them
2 of 2 images measured; angles in degrees, method auto
```

Angles are in degrees, measured through the liquid. The examples use the images in
`benchmark/images`; run them from a clone of this repository.

Give the pixel scale, the drop volume or the outer width of the needle when you know one. The fit
then uses the real capillary length, and base width, height and volume are added:

```console
$ dropangle measure benchmark/images/al-8ul-2.png --volume-ul 8
```

```text
image            left    right     mean  base_mm  height_mm   vol_ul  warnings
al-8ul-2.png    77.15    77.94    77.54    3.757      1.319    8.000
1 of 1 images measured; angles in degrees, method auto
```

```console
$ dropangle measure benchmark/images/al-8ul-2.png --scale 133
```

A folder, with a CSV of every result and an overlay picture per image:

```console
$ dropangle measure benchmark/images --out results.csv --overlays overlays --quiet
```

`--quiet` prints only the images that failed; an image that fails gets a row with the reason and
does not stop the batch. When two files in different folders share a name, the results name
them by their path. For a liquid other than water, name it or give its density in kg/m3 and
surface tension in mN/m:

```console
$ dropangle measure benchmark/images/al-8ul-2.png --liquid diiodomethane
```

```console
$ dropangle measure benchmark/images/al-8ul-2.png --density-surface-tension 1261 63.4
```

Built-in liquids, at 20 C: water, diiodomethane, formamide, ethylene-glycol, glycerol,
1-bromonaphthalene and hexadecane, with the surface tensions of the table under
[Surface free energy](#surface-free-energy). `dropangle measure --help` lists every option.

## Python

```python
import dropangle

m = dropangle.measure("benchmark/images/al-8ul-2.png", volume_ul=8)
print(f"left {m.left.angle_deg:.1f} ± {m.left.uncertainty_deg:.1f} deg, right {m.right.angle_deg:.1f} ± {m.right.uncertainty_deg:.1f} deg")
print(f"base {m.base_width_mm:.2f} mm, height {m.height_mm:.2f} mm, {m.scale_px_per_mm:.0f} px/mm from the {m.scale_source}")
print(m.flags)
```

```text
left 77.1 ± 0.8 deg, right 77.9 ± 0.6 deg
base 3.76 mm, height 1.32 mm, 133 px/mm from the volume
()
```

A batch, written to CSV, and the overlay of one result:

```python
import dropangle

results = list(dropangle.measure_many("benchmark/images", method="circle"))
dropangle.write_csv(results, "results.csv")
failed = [r for r in results if isinstance(r, dropangle.Failure)]
print(f"{len(results) - len(failed)} measured, {len(failed)} failed")

m = dropangle.measure("benchmark/images/al-8ul-2.png", volume_ul=8)
dropangle.plot(m, "benchmark/images/al-8ul-2.png").figure.savefig("al-8ul-2_overlay.png")
```

```text
48 measured, 0 failed
```

`measure` takes a file path or an image array and raises `dropangle.MeasurementError` with the
reason when it cannot measure. `measure_many` yields one result per image, a `Measurement` or a
`Failure`, and never stops at a bad image. For another liquid pass
`liquid=dropangle.LIQUIDS["diiodomethane"]` or `liquid=dropangle.Liquid(name, density_kg_m3,
surface_tension_n_m)`. The options `roi`, `baseline`, `overrides` and `all_drops` are described
below.

## Region of interest and baseline

Two options help where the automatic search goes wrong. Both take the image file's own pixels: x
to the right and y down from the top-left pixel at (0, 0), as most image viewers show them.

`--roi X0 Y0 X1 Y1` measures only that rectangle of the image, with X1 and Y1 exclusive, as in
Python slicing; it must be at least 64 px wide and high. Use it to leave out a second drop, a ruler
or a holder at the edge of the frame. Leave about 80 px of substrate beside each contact point
inside the region (15 % of the base width for drops wider than 530 px): the substrate line is
fitted there. The gray levels that place the
outline and the rough substrate line still come from the whole image, so with that margin a region
gives the angles of the whole image. A tighter one can move them, which the warnings
`roi_cuts_substrate` and `roi_moves_baseline` mark, and one that cuts the drop fails. A region that
reaches outside an image fails that image. A region no larger than 1600 px a side is measured at
full resolution, which keeps the detail of a small drop in a large frame.

A drop cut by the frame or by a region fails when nothing but dust stays whole beside it. A whole
drop beside a larger cut one is measured, with the warning `larger_drop_cut`.

`--baseline XA YA XB YB` uses the line through two points on the substrate line instead of
fitting one. The points must be at least 10 px apart and the line tilted 15 degrees or less. Each
point counts as exact to 1 px, so place them on either side of the drop and well apart: from two
points close together, or on one side, the error grows towards the contact points and the
uncertainty says so. dropangle compares the line with the substrate edge it sees beside the drop: a
few px between them widen the uncertainty, and a line farther off gets the warning
`baseline_off_edge`. Where no edge can be found, nothing checks the line, so look at the overlay. Where a dark band just above it stops the outline short of the line,
the angle is extrapolated down to it and the side's uncertainty grows with the gap. Give the
baseline by hand when an image fails with "no substrate edge found" or "no straight substrate edge
found beside the drop", and when the contact line lies in a bright glow band (see
[Limits](#limits)), where the line dropangle finds can be off.

```console
$ dropangle measure benchmark/images/al-8ul-2.png --roi 400 380 1080 760 --baseline 400 646.1 1100 641
```

```text
image            left    right     mean  warnings
al-8ul-2.png    78.53    79.28    78.90
no pixel scale: gravity was fitted to each drop's shape and no sizes are given; --scale, --volume-ul or --needle-mm add them
1 of 1 images measured; angles in degrees, method auto
```

This baseline is the one dropangle fits to the image, so the left and right angles are those of
the first example. Contact points stay in the file's own pixels, and the result carries the note
`baseline_given`, which the command line does not print:

```python
import dropangle

m = dropangle.measure("benchmark/images/al-8ul-2.png", roi=(400, 380, 1080, 760), baseline=((400, 646.1), (1100, 641)))
for side in (m.left, m.right):
    x, y = m.to_image(side.contact_xy)
    print(f"{side.side} {side.angle_deg:.2f} ± {side.uncertainty_deg:.2f} deg, contact point ({x:.1f}, {y:.1f})")
print(m.flags)
```

```text
left 78.53 ± 1.13 deg, contact point (502.6, 645.4)
right 79.28 ± 0.84 deg, contact point (970.6, 641.9)
('gravity_unknown', 'baseline_given')
```

`--roi` and `--baseline` apply to every image. `--overrides FILE` gives them per image, from a CSV
such as `docs/examples/overrides.csv`:

```csv
image,roi_x0,roi_y0,roi_x1,roi_y1,baseline_xa,baseline_ya,baseline_xb,baseline_yb
al-8ul-2.png,400,380,1080,760,400,646.1,1100,641
cfrp-4ul-3.png,440,300,1020,700,,,,
```

```console
$ dropangle measure benchmark/images/al-8ul-2.png benchmark/images/cfrp-4ul-3.png --overrides docs/examples/overrides.csv
```

```text
image              left    right     mean  warnings
al-8ul-2.png      78.53    79.28    78.90
cfrp-4ul-3.png    73.45    74.35    73.90
no pixel scale: gravity was fitted to each drop's shape and no sizes are given; --scale, --volume-ul or --needle-mm add them
2 of 2 images measured; angles in degrees, method auto
```

The header names these nine columns, in any order. The region is in whole pixels; leave its four
cells, or the baseline's, empty to give none. A row's region and baseline replace `--roi` and
`--baseline` for its image, and an empty group keeps them.

The `image` cell is a file name or a path:

- A file name, such as `drop.png`, matches any image of that name in the batch. When it matches two
  different images, the run stops with an error unless each of them also has a path row.
- A path, such as `run1/drop.png`, starts from the folder of the CSV, not from the folder you run
  the command in. Write `./drop.png` for an image beside the CSV. An image's path row wins over its
  name row, and two path rows for one image are an error.

Rows that match no image are not used, and a note on stderr names them, so that a typing error or a
moved folder does not go unseen. The note also says when a row differs from an image only in letter
case, which counts except on Windows. The file must be UTF-8; in Excel, save it as "CSV UTF-8".
`--out` refuses to overwrite the overrides file or an input image.

In Python, `measure_many` takes `overrides=` with the CSV's path or a dict from image to
`dropangle.overrides.Override(roi=..., baseline=...)`; relative paths in a dict start from the
current folder. It does not report rows that match no image. To see them, call
`unmatched_rows(read_overrides("overrides.csv"), files)` with both functions from
`dropangle.overrides` and `files` a list of `Path`s.

## Several drops per image

An image with several drops fails unless you ask for all of them with `--all-drops`:

```console
$ dropangle measure docs/examples/two-drops.png --all-drops
```

```text
image                left    right     mean  warnings
two-drops.png#1     77.95    79.64    78.79
two-drops.png#2     78.53    79.30    78.91
no pixel scale: gravity was fitted to each drop's shape and no sizes are given; --scale, --volume-ul or --needle-mm add them
2 of 2 drops measured in 1 images; angles in degrees, method auto
```

`docs/examples/two-drops.png` joins columns 435 to 1019 of `al-4ul-3.png` and columns 410 to 1104
of `al-8ul-2.png`, the second raised 5 px so that the substrate lines meet; its second drop is the
one of the first example.

Each whole drop on the substrate is measured on its own strip of the image, from its left
neighbour's foot to its right neighbour's, as with a region of interest. The drops are numbered
from the left, `IMAGE#1`, `IMAGE#2` and so on, with one CSV row each, and their overlays are saved
as `IMAGE_drop1_overlay.png`, `IMAGE_drop2_overlay.png`. A drop cut by the frame, or touching a
neighbour with no substrate seen between them, gets a failed row with the reason; the other drops
are still measured. Dark objects under 40 px wide are left out as dust when they have less than a
tenth of the largest drop's area. A given region limits the search to it, and a given baseline serves
every drop of the image.

`--volume-ul` is the volume of each drop. One image has one scale, so when the volume gives the drops
scales more than 3 % apart they do not all have that volume, and each gets the warning
`scales_disagree`: give `--scale` for drops of different size.

Each side's substrate line is fitted on the substrate from 10 to 50 px beyond the contact point
(more for drops over 500 px wide), so neighbours need room between them. On drops of
`benchmark/images` set side by side and measured with `circle`, 140 px or more between the contact
points of neighbours keep the angles within 0.06 degrees of each drop measured alone; 40 px of clean
substrate between their feet keep them within 0.7. Closer drops may get a line fitted on one side
only, which the warnings `baseline_one_side` and `near_neighbour` mark; give the baseline for drops
that close.

In Python, `measure_drops` takes the options of `measure` and returns one `Measurement` or
`Failure` per drop; `measure_many(..., all_drops=True)` does the same for a batch.

```python
import dropangle

for r in dropangle.measure_drops("docs/examples/two-drops.png", method="circle"):
    print(f"{r.source}: left {r.left.angle_deg:.2f}, right {r.right.angle_deg:.2f}")
```

```text
two-drops.png#1: left 77.63, right 78.80
two-drops.png#2: left 75.53, right 75.57
```

## Picking the region and baseline with the mouse

`dropangle pick IMAGE...` shows the images one at a time and writes what you pick to an overrides
CSV, `--overrides FILE` or `overrides.csv` in the current folder:

- drag a rectangle for the region of interest, at least 64 px wide and high;
- click two points on the substrate line for the baseline (a third click starts a new line);
- press Enter or n to save the image's row and go to the next image, s to skip the image, r to
  clear the region and the baseline, m to measure with them and see the angles and the overlay
  beside the image, q to quit.

Either value may be left out. Each row names its image by the path from the CSV's folder, so images
of the same name in different folders keep separate rows, and the file works from any folder as long
as the CSV and the images keep their places relative to each other. An image that already has a row
opens with its values, and saving replaces that row; other rows are kept. If the values come from a
row you wrote with the file name only, the window says so, and saving adds a path row and leaves
yours as it is. Each saved or skipped image gets a line in the terminal, and a summary follows at
the end. Zoom in with the window's toolbar to place the points closely, and switch the zoom off
again to pick. The m key measures with the default options only (method `auto`, no pixel scale,
water), so its angles can differ from a run with `--method`, a scale or another liquid. Then measure with the file, for example
`dropangle measure benchmark/images --overrides overrides.csv`.

`dropangle pick` needs a desktop session in which matplotlib can open a window. Without one it
exits with status 2 and a message; give the values with `--roi`, `--baseline` or a CSV written by
hand instead.

## Surface free energy

`dropangle sfe` gives the surface free energy of a solid and its parts, in mJ/m2, from the contact
angles of probe liquids on it:

| method | gives | needs |
|---|---|---|
| `owrk` (default), Owens-Wendt-Rabel-Kaelble | dispersive and polar parts | two or more liquids, one of them polar; water and diiodomethane are the usual pair |
| `wu`, harmonic mean | dispersive and polar parts | the same |
| `vocg`, van Oss-Chaudhury-Good | Lifshitz-van der Waals (`lw`), acid and base parts | three or more liquids, one apolar and two polar; without water among them the acid and base parts are poorly separated, and a note says so |
| `neumann`, equation of state | one value per liquid, and their mean | one liquid or more |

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

These are the angles of the UV tholin film in Yu et al. (ApJ 905 (2020) 88, Table 3), and the
parts match their Table 4: dispersive 41.1 and polar 24.9 mJ/m2. `--method wu` gives 41.51 and
29.03 for their 41.5 and 29.0. With `formamide=40.5` added, `--method vocg` gives their 39.8, 0.03
and 48.7 for the Lifshitz-van der Waals, acid and base parts.

Each `LIQUID=VALUE` gives one liquid's angle in degrees: a number (`108.3`), a number and its
standard uncertainty (`108.3+-0.6` or `108.3±0.6`), or a results CSV of `dropangle measure --out`.
From a CSV, the angle is the mean over its measured rows and the uncertainty is the standard error
SD/√n of the drops, not each drop's own uncertainty. Failed rows are left out; rows with warnings
count, and a note says how many there are, so check those first. A liquid with one drop, or with
drops that all read the same, has no uncertainty, and a note says that the result leaves it out.

```console
$ dropangle sfe water=docs/examples/cfrp-water.csv --method neumann
```

```text
Neumann equation of state from 1 liquid
liquid       angle    unc  drops    mJ/m2    unc
water        72.51   1.09     24    40.15   0.71
total        40.15   0.71
note: 2 of the 24 drops of water carry a warning in cfrp-water.csv
angles in degrees, energies in mJ/m2; unc is the standard uncertainty, from 4000 Monte Carlo draws of the angles
```

`docs/examples/cfrp-water.csv` holds the 24 water drops on CFRP in `benchmark/images`, made with
`dropangle measure benchmark/images/cfrp-*.png --out docs/examples/cfrp-water.csv`.

The uncertainties come from 4000 Monte Carlo draws of the angles (JCGM 101), each solved like the
measured angles: from a normal distribution for an angle given with its uncertainty, and from
Student's t for the mean of n drops, which is wider when the drops are few. The value given is half
the width of the central 68 % of the results. The equations are not linear in the angles and parts
often sit at 0, where a linear propagation says little. The solution shown is that of the measured
angles, and the seed is fixed, so a run repeats exactly. The liquids' own values are taken as
exact, and every liquid counts the same in the fit, whatever its spread.

With more liquids than unknowns, a line gives the RMS difference between the measured angles and
those the solution predicts; far above the angles' uncertainty, it says that the method does not
fit these liquids together. Notes also mark a part that the angles would make negative, which is
held at 0 (read it as small, not as exactly 0), liquids too alike to separate the parts, and a
second solution of Wu's equations when there is one.

Probe liquids at 20 C, in mJ/m2, all from one table: van Oss, Interfacial Forces in Aqueous Media,
2nd ed. (2006), Table XVII-1, as used by Yu et al. OWRK and Wu take the Lifshitz-van der Waals
part as the dispersive part and the rest as the polar part, so the totals agree across the methods
and with `dropangle measure --liquid`.

| liquid | total | dispersive (LW) | polar | acid | base |
|---|---|---|---|---|---|
| water | 72.8 | 21.8 | 51.0 | 25.5 | 25.5 |
| diiodomethane | 50.8 | 50.8 | 0 | 0.01 | 0 |
| formamide | 58.0 | 39.0 | 19.0 | 2.28 | 39.6 |
| ethylene-glycol | 48.0 | 29.0 | 19.0 | 3.0 | 30.1 |
| glycerol | 64.0 | 34.0 | 30.0 | 3.92 | 57.4 |
| 1-bromonaphthalene | 44.4 | 44.4 | 0 | 0 | 0 |
| hexadecane | 27.5 | 27.5 | 0 | 0 | 0 |

Other common tables differ by up to 3 mJ/m2 in a part; Ström et al. (1987), for example, give
glycerol 63.4 = 37.0 + 26.4. `--liquid NAME=TOTAL,DISPERSIVE[,ACID,BASE]` gives other values for a
liquid, or adds one that is not in the table. In Python:

```python
import dropangle.sfe

e = dropangle.sfe.surface_energy({"water": 36.7, "formamide": 40.5, "diiodomethane": 37.0}, method="vocg")
print(f"total {e.total:.2f} mJ/m2", {k: round(v, 2) for k, v in e.components.items()})
```

```text
total 42.28 mJ/m2 {'lw': 39.84, 'acid': 0.03, 'base': 48.68, 'acid_base': 2.44}
```

An angle there may also be a (mean, standard uncertainty) pair or a list of the angles of several
drops, and `dropangle.sfe.read_angles(path)` reads the angles of a results CSV. `liquids=` takes
other liquids as `dropangle.sfe.ProbeLiquid(name, total, dispersive, acid, base)`.

## Methods

| method | what it fits | needs |
|---|---|---|
| `auto` (default) | the Young-Laplace shape of each side. With a scale, gravity comes from the liquid's capillary length; without, the capillary length is fitted to both sides of the outline together, with a weak prior on drop volume, and its spread enters the uncertainty | nothing; a scale makes it firmer and adds sizes |
| `young-laplace` | the same, only with a scale | `--scale`, `--volume-ul` or `--needle-mm` |
| `circle` | a circle through each side between 25 and 95 % of the drop height, extrapolated to the baseline | nothing; ignores gravity and warns `gravity_bias` where that matters |
| `polynomial` | a local polynomial near the contact point | nothing; for comparison only |

Fits start above the foot, the flatter fillet that many images show where the outline meets the
substrate, and run to the baseline by extrapolation. The uncertainty of a side is half the range of
its angle over nearby fit windows and baseline offsets (at least 1 px, more where the baseline is
doubtful), combined with the spread over the capillary lengths the outline allows when gravity was
fitted. It describes how stable the result is, not a confidence interval. With `auto`, 99 % of
the sides in the exact-truth datasets below lie within twice their uncertainty; the circle's
uncertainty leaves out its gravity bias.

## Warnings and notes

`Measurement.flags` holds flags for the whole drop and `SideResult.flags` for each side. The CSV
joins them in one column, with side flags written `left:...` or `right:...`. The command line
prints only warnings.

| warning | meaning |
|---|---|
| `uncertain` | the side's uncertainty is above 4 degrees |
| `gravity_uncertain` | without a scale, the outline leaves the gravity correction open by more than 2 degrees |
| `gravity_bias` | circle only: the outline is flatter near the substrate than the circle, so gravity makes it read low |
| `large_foot` | the foot is taller than 24 % of the drop; the angle at the contact line itself may differ a lot |
| `baseline_residual` | the substrate edge points lie more than 2 px RMS from the baseline |
| `baseline_sides_disagree` | the substrate lines left and right of the drop are more than 10 px apart at the centre |
| `near_border` | a contact point lies within 5 % of the image width from the border |
| `asymmetric` | left and right angles differ by more than 10 degrees |
| `one_side_failed` | only one side could be fitted |
| `roi_cuts_substrate` | the region of interest cuts off part of the substrate that the baseline is fitted on; leave about 80 px beside each contact point |
| `roi_moves_baseline` | the whole image's substrate line does not serve inside the region, so one found inside it alone was used |
| `baseline_one_side` | a straight substrate edge was found on one side of the drop only, and its line carried across; the angle on the other side can be off by more than its uncertainty |
| `baseline_off_edge` | the given baseline lies further from the substrate edge seen beside the drop than its uncertainty |
| `larger_drop_cut` | a larger dark object is cut by the frame or the region; the angles are those of the smaller whole drop |
| `near_neighbour` | `--all-drops` only: a neighbouring drop leaves too little substrate beside this one, hence `baseline_one_side` |
| `scales_disagree` | `--all-drops` with `--volume-ul` only: the drops of the image cannot all have that volume, so sizes, and angles through gravity, are off |
| `poor_fit`, `few_points`, `angle_out_of_range` | the fit misses the outline by more than 1.5 px RMS, uses fewer than 15 points, or lies outside 5 to 175 degrees |

| note | meaning |
|---|---|
| `gravity_unknown` | no scale was given, so gravity was fitted to the drop's shape and no sizes are reported |
| `foot_not_found` | the outline meets the substrate without a visible foot |
| `baseline_from_gap_tips` | the baseline runs through the tips of the dim gaps under an overhanging drop, not along a substrate edge beside it |
| `baseline_from_mirror_plane` | the baseline is the mirror plane between the drop and a reflection as dark as the drop |
| `soft_substrate_edge` | the substrate edge fades over many pixels, so the contact line height is less certain |
| `baseline_given` | the baseline is the line through two given points (`--baseline`, `--overrides`, `dropangle pick`), not one fitted to the substrate edge |

The three baseline notes that dropangle finds itself raise the side's uncertainty by how far the
contact line may be off, so they turn into `uncertain` where it matters for the angle. A given
baseline counts as exact to 1 px at its two points, less where the drop lies outside them, the
outline stops short of the line or the line misses the substrate edge seen.

## Accuracy

The numbers below come from `benchmark/public/run.py` and `benchmark/run_benchmark.py` on this
version. The test suite checks them wherever the public datasets have been fetched; continuous
integration does not download them and checks the 48 photographs and the synthetic tests only.

**Synthetic images with exact angles.** Error of each side, images in scope:

| dataset | images | dropangle `auto` MAE | `circle` MAE | other tool |
|---|---|---|---|---|
| SOREC, 20 to 170 deg, no scale given | 290 | **0.62** | 7.32 | SOREC analyzer v2.2: 1.93 |
| Alkhalid, 20 to 160 deg, with the dataset's scale | 100 | **0.20** | 3.03 | |
| Alkhalid, no scale given | 100 | **0.24** | 3.03 | |

**Photographs with other programs' angles.** These references have errors of their own, so the
numbers are agreement, not error. Mean angle, images in scope:

| dataset | images | measured | dropangle `auto` vs reference, MAE | the references among themselves |
|---|---|---|---|---|
| Haze: water and diiodomethane, ImageJ | 267 | 196 | 5.3 | ImageJ circle vs ellipse: 1.8 |
| POM/PTFE: four liquids, goniometer | 96 | 92 | 5.2 vs the mean of 12 drops | drops vs their mean: 2.2 |
| Paired: water, 90 to 180 deg, SmartDrop | 80 | 69 | 12.5 | Cellamount vs SmartDrop: 3.9 |

Most of the 71 Haze failures are images with several drops (46, which need `--all-drops`) or a drop
cut by the frame or joined to one that is (17); most of the rest, and the largest
differences, are quartz and mica images taken with the camera looking down on the substrate.
dropangle reads above these references, most on diiodomethane, the densest liquid (about 6
degrees); its own circle fit reads 2 to 4 degrees lower there, so part of the gap is the gravity
correction that circle and ellipse fits leave out. The Paired photographs show the drop's foot
inside a bright glow band; there dropangle finds the baseline less well than the two commercial
programs, reads low on most high-angle drops and flags most of them `uncertain`.

**48 photographs in this repository.** Water drops of 4, 8 and 12 µL on an aluminium alloy and on
CFRP, 8 shots per condition, with manual ImageJ angles for 42 of them (`benchmark/`). The
`circle` method is within 0.82 degrees of the manual angles on average (0.85 cross-validated, no
image failed). `auto` with each drop's nominal volume reads 1.9 degrees higher: manual tangents
share the circle's gravity bias.

**Several drops and given baselines.** Two or three drops of `benchmark/images` set side by side,
with 140 px or more between the contact points of neighbours, read within 0.09 degrees of each drop
measured alone (`--all-drops`, 96 drops). In the 46 Haze photographs that show several drops, 77
of 103 drops are measured; the others are cut by the frame, touch or crowd a neighbour, or stand on
quartz and mica seen from above. On the Paired photographs, giving Cellamount's baseline instead of
the one dropangle finds halves the difference to SmartDrop, from 12.5 to 6.4 degrees, and measures
all 80 images.

Datasets, licences and the full tables are in [benchmark/public/README.md](benchmark/public/README.md).

## Limits

- **The camera must look horizontally at the substrate.** A view from 2 to 6 degrees above can
  make angles up to 30 degrees low, and dropangle cannot detect it.
- **Whole drops.** A drop cut by the frame fails with that reason, and with `--all-drops` so does
  a drop that touches its neighbour with no substrate seen between them.
- **Dark drop on a bright background.** A bright drop on a dark background fails with that reason.
- **Axisymmetric drops.** Drops on a tilted stage, or with an elliptical outline, are outside
  what the fits assume.
- **Glow bands and translucent drops.** Where the substrate edge is hidden in a bright band or the
  drop is translucent, the contact line can be off; most such results carry a warning, a few do
  not (three known images in the public datasets, listed in `tests/test_public_benchmark.py`).
  Give the baseline by hand for these.
- **Above 165 degrees** the angle is very sensitive to the baseline; the uncertainty says so.
- **Very large images** are averaged down to at most 1600 px a side before measuring; give a
  region of interest around a small drop in a large frame to keep its detail.

## Reproduce the benchmarks

```console
$ python benchmark/run_benchmark.py
$ python benchmark/public/fetch.py
$ python benchmark/public/run.py --method auto circle young-laplace --scale both
$ python -m pytest
```

`fetch.py` downloads the three Zenodo datasets (320 MB) and checks every file. The two Mendeley
datasets have to be downloaded by hand; see [benchmark/public/README.md](benchmark/public/README.md).

## Citing and licence

Cite with the metadata in [CITATION.cff](CITATION.cff) (GitHub's "Cite this repository" button).
The code is MIT licensed. The images and manual angles in `benchmark/` are CC BY 4.0
([benchmark/LICENSE.md](benchmark/LICENSE.md)); the public datasets keep their own licences and
are not part of this repository.
