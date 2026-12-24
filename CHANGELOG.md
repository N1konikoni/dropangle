# Changelog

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
