# dropangle

[![tests](https://github.com/N1konikoni/dropangle/actions/workflows/tests.yml/badge.svg)](https://github.com/N1konikoni/dropangle/actions/workflows/tests.yml)

Contact angles of sessile drops from side-view images, one image or a whole folder at a time.
dropangle finds the drop and the substrate line, fits the drop's outline on each side and gives
the left and right angles with an uncertainty, warnings where a result is doubtful, a CSV and an
overlay picture of what was measured. Its accuracy is measured on five public datasets and on 48
photographs that ship with the repository, 42 of them with manual angles.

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
- **Plain Python.** numpy, scipy, scikit-image, matplotlib and Pillow; no OpenCV, no GUI.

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
1-bromonaphthalene and hexadecane. `dropangle measure --help` lists every option.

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
surface_tension_n_m)`.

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
| `poor_fit`, `few_points`, `angle_out_of_range` | the fit misses the outline by more than 1.5 px RMS, uses fewer than 15 points, or lies outside 5 to 175 degrees |

| note | meaning |
|---|---|
| `gravity_unknown` | no scale was given, so gravity was fitted to the drop's shape and no sizes are reported |
| `foot_not_found` | the outline meets the substrate without a visible foot |
| `baseline_from_gap_tips` | the baseline runs through the tips of the dim gaps under an overhanging drop, not along a substrate edge beside it |
| `baseline_from_mirror_plane` | the baseline is the mirror plane between the drop and a reflection as dark as the drop |
| `soft_substrate_edge` | the substrate edge fades over many pixels, so the contact line height is less certain |

The three baseline notes raise the side's uncertainty by how far the contact line may be off, so
they turn into `uncertain` where it matters for the angle.

## Accuracy

The numbers below come from `benchmark/public/run.py` and `benchmark/run_benchmark.py` on this
version. The test suite checks them wherever the public datasets have been fetched; continuous
integration does not download them and checks the 48 photographs and the synthetic tests only.

**Synthetic images with exact angles.** Error of each side, images in scope:

| dataset | images | dropangle `auto` MAE | `circle` MAE | other tool |
|---|---|---|---|---|
| SOREC, 20 to 170 deg, no scale given | 290 | **0.62** | 7.33 | SOREC analyzer v2.2: 1.93 |
| Alkhalid, 20 to 160 deg, with the dataset's scale | 100 | **0.20** | 3.03 | |
| Alkhalid, no scale given | 100 | **0.24** | 3.03 | |

**Photographs with other programs' angles.** These references have errors of their own, so the
numbers are agreement, not error. Mean angle, images in scope:

| dataset | images | measured | dropangle `auto` vs reference, MAE | the references among themselves |
|---|---|---|---|---|
| Haze: water and diiodomethane, ImageJ | 267 | 197 | 5.3 | ImageJ circle vs ellipse: 1.8 |
| POM/PTFE: four liquids, goniometer | 96 | 92 | 5.2 vs the mean of 12 drops | drops vs their mean: 2.2 |
| Paired: water, 90 to 180 deg, SmartDrop | 80 | 69 | 12.5 | Cellamount vs SmartDrop: 3.9 |

Most of the Haze failures are images with several drops (48) or a drop cut by the frame (12),
which dropangle rejects with that reason; most of the rest, and the largest differences, are
quartz and mica images taken with the camera looking down on the substrate. dropangle reads above these references, most on
diiodomethane, the densest liquid (about 6 degrees); its own circle fit reads 2 to 4 degrees
lower there, so part of the gap is the gravity correction that circle and ellipse fits leave out.
The Paired photographs show the drop's foot inside a bright
glow band; there dropangle finds the baseline less well than the two commercial programs, reads
low on most high-angle drops and flags most of them `uncertain`.

**48 photographs in this repository.** Water drops of 4, 8 and 12 µL on an aluminium alloy and on
CFRP, 8 shots per condition, with manual ImageJ angles for 42 of them (`benchmark/`). The
`circle` method is within 0.82 degrees of the manual angles on average (0.85 cross-validated, no
image failed). `auto` with each drop's nominal volume reads 1.9 degrees higher: manual tangents
share the circle's gravity bias.

Datasets, licences and the full tables are in [benchmark/public/README.md](benchmark/public/README.md).

## Limits

- **The camera must look horizontally at the substrate.** A view from 2 to 6 degrees above can
  make angles up to 30 degrees low, and dropangle cannot detect it.
- **One whole drop per image.** Several drops, or a drop cut by the frame, fail with that reason;
  crop the image first.
- **Dark drop on a bright background.** A bright drop on a dark background fails with that reason.
- **Axisymmetric drops.** Drops on a tilted stage, or with an elliptical outline, are outside
  what the fits assume.
- **Glow bands and translucent drops.** Where the substrate edge is hidden in a bright band or the
  drop is translucent, the contact line can be off; most such results carry a warning, a few do
  not (three known images in the public datasets, listed in `tests/test_public_benchmark.py`).
- **Above 165 degrees** the angle is very sensitive to the baseline; the uncertainty says so.
- **Very large images** are averaged down to at most 1600 px a side before measuring; crop around
  a small drop in a large frame to keep its detail.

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
