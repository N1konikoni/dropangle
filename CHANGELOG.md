# Changelog

## 1.0.0

First release on PyPI. The version was numbered 0.3.0 during development.

The names and the CSV columns that other programs build on are settled with this release: those in
`dropangle.__all__` and `dropangle.sfe.__all__`. Angles are the same as in 0.2.1, to the last digit.

Changed for programs that use the package:

- `SideResult.contact_xy` is in the image file's pixels, also for a region of an image and for images
  measured on blocks of pixels. `Measurement.to_image` is gone; `Measurement.grid` converts the
  outline, the baseline and the profile, which stay on the grid measured on.
- The results CSV has a new column `liquid` after `method`: the liquid whose density and surface
  tension the angle depends on, empty for `circle` and `polynomial`.
- `Measurement.warnings` and `Measurement.all_flags` replace the functions of `dropangle.results`.
  `Measurement.flags` alone leaves out the warnings about one side.
- Surface energy from Python: a tuple of two numbers, such as `(78, 2)`, is now the angles of two
  drops, like a list. It used to be an angle with its uncertainty, which is now
  `dropangle.sfe.Angle(78, 2)`. **An old call with a tuple gives another result, with a note but no
  error.** The command line (`water=78+-2`) works as before.
- The notes on how the baseline was found are in `Baseline.flags`; `Measurement.flags` has them as
  before.

New:

- `dropangle sfe LIQUID=results.csv` and `read_angles(path, liquid)` refuse drops that were measured
  with the properties of another probe liquid. Naming diiodomethane instead of water moves the
  angles of the 48 benchmark photographs by up to 14 degrees when the volume is given.
- `dropangle measure --jobs 4` and `measure_many(..., workers=4)` measure several images at a time.
- `liquid="diiodomethane"`: a liquid by its name in `LIQUIDS`. Unknown names and other types are
  refused before an image is read.
- One photo takes about half the time with `circle` and two thirds with `auto`.
- The warning `size_impossible`: a drop taller than any drop of its liquid can stand, as from a mistyped
  scale, volume or needle width.
- The documentation is a short README, also [in Chinese](README.zh-CN.md), and guides in `docs/`.
- A [demo page](https://n1konikoni.github.io/dropangle/) runs dropangle in the browser, on three example photos or
  on your own, which stays on your computer.

Easier to use from the command line:

- The table shows the uncertainty of each angle, and the last line names the liquid the angles were
  computed for.
- Overlays show warnings in red and notes in gray, on lines that fit: with many of them, the text ran off
  the picture and squeezed the photo. The title names the liquid.
- Overlays that dropangle saved are not measured as photos on a second run over their folder. An
  overlay never overwrites a file that is not one.
- A note names what a folder holds and dropangle does not measure: HEIC and other formats it does not
  read, with how to convert them, its own overlays, and subfolders with pictures.
- After failures, a line says which options can help.
- Ctrl-C ends a run in order: the CSV keeps the rows measured so far, a summary counts them, and the
  exit status is 130.
- Overlays and `dropangle pick` show Chinese, Japanese and Korean file names, and their axes are the image
  file's pixels. A CSV with such names starts with the mark by
  which Excel reads them.
- `--out` refuses `results.xlsx` and other names that are not those of a text file, and to replace a file
  that holds no dropangle results.
- `dropangle` alone prints the help, and `dropangle photos` says to type `dropangle measure photos`.

Fixed:

- A drop in a groove, measured in a region on a given baseline, could end in "unexpected ValueError".
- Surface energy: the note on the share of draws in which a part is 0 could be a few percent low, and
  whether a part of exactly 0 was noted depended on the processor.

## 0.2.1

Results that could be wrong without a warning now carry one, or fail:

- `--all-drops` with `--volume-ul` on drops of different size: `scales_disagree` on each of them.
- A baseline fitted on one side of the drop only: `baseline_one_side`, also without `--all-drops`.
- A region of interest drawn tight around several drops: `roi_cuts_substrate`, as for one drop.
- A given baseline a few px above or below the substrate edge seen: the distance now counts in the
  uncertainty.
- A drop cut by the frame or by a region of interest next to a speck or a much smaller drop: it fails
  as cut instead of measuring the small object. A smaller whole drop beside a larger cut one is
  measured with `larger_drop_cut`.

And with several drops:

- `--all-drops` measures small drops beside a large one (from 40 px wide), which it left out before.
- Dust beside a small drop no longer makes it fail with "found 2 drops".

- Fixed: float images with round-off outside [0, 1], as rotating or resizing leaves, were refused.
- Fixed: surface energies whose angles no solid can give together, and spreadsheets with text or
  semicolons in the angle columns, are now reported.

## 0.2.0

- Region of interest and manual baseline: `measure(..., roi=(x0, y0, x1, y1), baseline=((xa, ya),
  (xb, yb)))` in the image file's pixels, and `dropangle measure --roi X0 Y0 X1 Y1` and
  `--baseline XA YA XB YB` for every image. A given baseline carries the note `baseline_given`.
  `Measurement.roi` records the region; CSV contact points and overlays stay in the file's pixels.
  Neither changes a result silently: `roi_moves_baseline`, `roi_cuts_substrate` and
  `baseline_off_edge` warn, points close together or beside the drop widen the uncertainty, and a
  region that cuts the drop fails.
- Per-image regions and baselines from an overrides CSV: `dropangle measure --overrides FILE` and
  `measure_many(..., overrides=...)`, with the columns `image, roi_x0, roi_y0, roi_x1, roi_y1,
  baseline_xa, baseline_ya, baseline_xb, baseline_yb`.
- Several drops per image: `measure_drops`, `measure_many(..., all_drops=True)` and
  `dropangle measure --all-drops`, one result per drop named `IMAGE#1`, `IMAGE#2`, ...
  (`Measurement.drop_index`), with the new warning `near_neighbour`. Without them, the error for an
  image with several drops names `--all-drops`.
- `dropangle pick IMAGE... --overrides FILE`: drag a region of interest and click a baseline per
  image with the mouse; the values go to the overrides CSV.
- Surface free energy: `dropangle.sfe.surface_energy` and `dropangle sfe LIQUID=ANGLE[+-UNC]` or
  `LIQUID=results.csv`, by OWRK, Wu, van Oss-Chaudhury-Good and Neumann's equation of state, with
  Monte Carlo uncertainties from the angles and probe liquids from van Oss (2006).
- Fixed: a drop cut by the top of the image could be measured as if a needle entered it.
- Changed: the built-in surface tensions of formamide (58.0 mN/m, was 58.2), ethylene glycol (48.0,
  was 47.7) and glycerol (64.0, was 63.4) now match the surface-energy table. Young-Laplace angles
  of drops of these liquids move slightly.
- Fixed: a side of a Young-Laplace fit could fail or not on a change of 0.2 % in the liquid's
  properties, the volume or the scale. Such sides are now measured, with `poor_fit` or `uncertain`
  where the fit is bad.
- Fixed: `--liquid` together with `--density-surface-tension` was accepted on Python 3.11.
- Fixed: where the substrate and a glow band make steps of exactly the same height, x86_64 and
  arm64 builds could place the baseline on different ones; the lowest is now taken on both.

## 0.1.0

First release.

- Contact angles of sessile drops from side-view images: `dropangle measure` on files and
  folders, and `measure`, `measure_many`, `write_csv` and `plot` in Python.
- Methods `auto` (Young-Laplace; gravity from a pixel scale, the drop volume or the needle width
  when given, else fitted to the drop's own shape), `young-laplace`, `circle` and `polynomial`.
- Per-side uncertainty, warning and note flags, base width, height and volume with a scale,
  overlay figures, CSV output, built-in test liquids.
- Images: PNG, JPEG, BMP and TIFF, 8 to 16 bit, gray or colour, EXIF orientation applied,
  images larger than 1600 px a side averaged down before measuring.
- Benchmarks: 48 photographs, 42 with manual ImageJ angles (CC BY 4.0), and scripts that fetch
  and score five public datasets.
