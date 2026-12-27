# dropangle

[![tests](https://github.com/N1konikoni/dropangle/actions/workflows/tests.yml/badge.svg)](https://github.com/N1konikoni/dropangle/actions/workflows/tests.yml)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25616898.svg)](https://doi.org/10.5281/zenodo.25616898)

English | [简体中文](https://github.com/N1konikoni/dropangle/blob/main/README.zh-CN.md)

dropangle measures contact angles of sessile drops from side-view photos, one or a whole folder at a time. For
each photo it gives the left and right angle, an uncertainty for each, a warning where the result may be
wrong, and a picture of what it measured. It also measures several drops in one photo and computes the surface
free energy of the solid. It runs on Windows, macOS and Linux.

**[Try it in your browser](https://n1konikoni.github.io/dropangle/)**, on your own photo too. Nothing to
install, and the photo stays on your computer.

[![The demo page measures three example photos, then one's own](https://raw.githubusercontent.com/N1konikoni/dropangle/main/docs/demo.gif)](https://n1konikoni.github.io/dropangle/)

## How accurate it is

Synthetic images have exact angles. The error of each side, on two public datasets:

| synthetic images | average error | for comparison |
|---|---|---|
| 290 from SOREC, 20 to 170° | **0.62°** | SOREC's own program 1.93°, a circle fit 7.32° |
| 100 from Alkhalid, 20 to 160° (one failed) | **0.24°** | a circle fit 3.03° |

99 % of these angles lie within twice their stated uncertainty.

Photographs have no exact angle. Here dropangle is compared with other methods, whose own errors are part of
the difference:

| photographs | measured | average difference |
|---|---|---|
| Water, 59 to 79°, in this repository | 42 of 42 | 2.3° from angles drawn by hand in ImageJ (0.8° with `--method circle`, whose settings were chosen on these photos) |
| Water and diiodomethane, various solids (Haze) | 196 of 267; most others show several drops | 5.3° from ImageJ's ellipse fit |
| Four liquids on POM and PTFE | 92 of 96 | 5.2° from a goniometer |
| Water, mostly 90 to 180°, the foot of the drop in glare (Paired) | 69 of 80 | 12.4° from the program SmartDrop |

On photographs the difference is often larger than the stated uncertainty. In the first row it grows with
the volume of the drop. Gravity can account for most of that growth: the angles drawn by hand agree with circles, which
leave gravity out. Where the rest comes from is not settled, and errors of dropangle are not ruled out.
[Accuracy](https://github.com/N1konikoni/dropangle/blob/main/docs/accuracy.md) has the results by angle, what is known
about the differences and every known weak spot.

## When not to trust it

These cases can give a wrong angle **without a warning**:

- **The camera looks down on the substrate.** Most angles then read low, by up to 7° at 2° of camera tilt and
  by 22 to 29° at 6°. The warning comes only when the front of the drop's base can be seen.
- **You named the wrong liquid,** or none: the default is water. On 24 photographs of small drops of diiodomethane
  with a known volume, taking them for water moved the angle by 3.5° on average, without a new warning. Only when the
  drop is large and the liquids differ much does a warning come.
- **You drew the substrate line by hand** on a photo that shows no substrate edge to check it against.
- **Glare hides the foot of the drop, or the drop is translucent.** Most such results carry a warning, but not
  all. One public photograph reads 18° low without one.

Two more cases usually carry a warning. Above about 120°, glare does more harm: the 59 such drops of the
Paired set read 12° low on average, 57 of them low. Drops that are not round seen from above can be 30° off.

Check the picture of each drop before you use its angle.

## Install

You need Python 3.11 or newer: `python --version` shows yours, and
[python.org](https://www.python.org/downloads/) has the newest. If `python` is not found, try `py` on Windows
and `python3` on macOS or Linux. Type the commands without the `$`:

```console
$ python -m pip install dropangle
```

If `dropangle` is not found afterwards, type `python -m dropangle` in its place.

## First result

Put your photos (PNG, JPEG, BMP or TIFF) in a folder named `photos`. To try it without your own, save
[this photo](https://raw.githubusercontent.com/N1konikoni/dropangle/main/benchmark/images/al-8ul-2.png)
and [this one](https://raw.githubusercontent.com/N1konikoni/dropangle/main/benchmark/images/cfrp-4ul-3.png)
there. Open a terminal (PowerShell on Windows) in the folder that holds `photos` and type:

```console
$ dropangle measure photos --out results.csv --overlays overlays
```

```text
image              left   unc    right   unc     mean  warnings
al-8ul-2.png      78.53   1.2    79.28   0.9    78.91
cfrp-4ul-3.png    73.45   1.4    74.35   1.5    73.90
no pixel scale: gravity was fitted to each drop's shape and no sizes are given; --scale, --volume-ul or --needle-mm add them
2 of 2 images measured; angles in degrees, method auto, for water (name another with --liquid); results in results.csv; overlays in overlays
```

`unc` is the uncertainty of the angle before it, in degrees. `results.csv` opens in Excel and has a row per
photo. `overlays` has a [picture](https://github.com/N1konikoni/dropangle/blob/main/docs/overlay.png) per
photo. Check there that the green line lies on the substrate and that the orange points sit where the drop
meets it. A red box lists warnings; a gray one lists notes, which are no reason to worry.

If you know the drop volume, give it. dropangle then knows how much gravity flattens the drop, and adds the
drop's size. Compare the size with your drop: it shows a mistyped volume or scale.

```console
$ dropangle measure photos/al-8ul-2.png --volume-ul 8
```

```text
image            left   unc    right   unc     mean  base_mm  height_mm   vol_ul  warnings
al-8ul-2.png    77.15   0.8    77.94   0.6    77.54    3.757      1.319    8.000
1 of 1 images measured; angles in degrees, method auto, for water (name another with --liquid)
```

For a liquid other than water, name it, for example `--liquid diiodomethane`. If a photo fails, the table
says why and the [guide](https://github.com/N1konikoni/dropangle/blob/main/docs/guide.md#when-a-photo-fails)
says what to do.

## Python

```python
import dropangle

m = dropangle.measure("photos/al-8ul-2.png", volume_ul=8)
print(f"left {m.left.angle_deg:.1f} ± {m.left.uncertainty_deg:.1f}, right {m.right.angle_deg:.1f} ± {m.right.uncertainty_deg:.1f} degrees")
print(f"base {m.base_width_mm:.2f} mm, height {m.height_mm:.2f} mm")
print("reasons to doubt it:", m.warnings or "none found")
```

```text
left 77.1 ± 0.8, right 77.9 ± 0.6 degrees
base 3.76 mm, height 1.32 mm
reasons to doubt it: none found
```

## Learn more

- [Guide](https://github.com/N1konikoni/dropangle/blob/main/docs/guide.md): taking the photo, every
  option, several drops per photo, marking the substrate line with the mouse, Python.
- [Results](https://github.com/N1konikoni/dropangle/blob/main/docs/results.md): what the uncertainty,
  each warning and each CSV column mean, and how to report an angle.
- [Surface free energy](https://github.com/N1konikoni/dropangle/blob/main/docs/surface-energy.md): OWRK,
  Wu, van Oss-Chaudhury-Good and Neumann.
- [Method](https://github.com/N1konikoni/dropangle/blob/main/docs/method.md): how it works, and why it is done
  that way.
- [Accuracy](https://github.com/N1konikoni/dropangle/blob/main/docs/accuracy.md): all test results, a
  comparison with other programs, and how to repeat the tests.
- [Changelog](https://github.com/N1konikoni/dropangle/blob/main/CHANGELOG.md)

If an angle looks wrong, please
[report it with the photo](https://github.com/N1konikoni/dropangle/blob/main/CONTRIBUTING.md#report-a-wrong-angle).

## Citing and licence

Cite dropangle with the "Cite this repository" button on GitHub or
[CITATION.cff](https://github.com/N1konikoni/dropangle/blob/main/CITATION.cff). Its DOI,
[10.5281/zenodo.25616898](https://doi.org/10.5281/zenodo.25616898), always leads to the newest version. The code
has the MIT licence. The photos and manual angles in `benchmark/` are
[CC BY 4.0](https://github.com/N1konikoni/dropangle/blob/main/benchmark/LICENSE.md). The public datasets
keep their own licences and are not part of this repository.
