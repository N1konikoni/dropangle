# dropangle specification

## Goal

Measure the static contact angle of sessile drops from side-view, backlit images, automatically and
in batches, with an accuracy that is stated and reproducible. Per image: left, right and mean
angle, an uncertainty per side, the baseline and contact points, flags that separate doubtful
results from good ones, sizes when a scale is known, and an overlay figure for checking.

## Users

- A lab student with a folder of goniometer or camera images who wants a CSV of angles without
  clicking through each image in ImageJ.
- An engineer checking a surface treatment (cleaning, plasma, coating) who needs repeatable numbers
  and a picture that shows what was measured.
- A developer who wants a Python function: image in, angles out.

## Scope

Input: PNG, JPEG, BMP or TIFF, 8 to 16 bit, gray or colour, any size; a dark drop on a brighter background,
seen from the side, on a substrate below it, one whole drop per image. The substrate may be tilted
a few degrees, its edge may rise across the frame or fade into a glow band, the light may be
uneven, and a mirror reflection, a bright spot inside the drop or a dispensing needle above or in
the drop may be present.

Out of scope, each rejected with its reason or documented: several drops in one image, a drop cut
by the frame, a light drop on a dark background, a camera looking down on the substrate,
non-axisymmetric drops, pendant drops, captive bubbles, dynamic angles and video, a GUI.

## Pipeline

1. **Image.** Read, turn as the EXIF orientation says and convert to gray in [0, 1]; 16-bit files
   holding 10, 12 or 14-bit data are scaled by that depth (`imageio`). An image larger than
   `imageio.WORK_MAX_PX` (1600 px) on a side is averaged over square pixel blocks
   (`Measurement.image_step`); coordinates in the CSV and the pixel scale refer to the file's own
   pixels.
2. **Silhouette** (`silhouette.find_silhouette`). Take the subpixel iso-contour of the drop at a
   level halfway between the background's and the drop's gray (the background is the largest
   bright region, joined by large bright regions at the top border); remove a dispensing needle and measure its width; reject several
   drops, a cut drop and a light-on-dark image with that reason.
3. **Baseline** (`silhouette.fit_baseline`). Fit a straight, possibly tilted line to the substrate
   edge just outside each contact point. Under an overhanging drop in a glow band, use the corners
   at the tips of the dim gaps; with a dark reflection, use the mirror plane. Record how far the
   true contact line may lie from the line (`Baseline.height_sd_px`, 1 px on clean images).
4. **Profile** (`silhouette.make_profile`). Split the outline into left and right flanks in
   baseline coordinates and find the foot, the flatter fillet where the outline meets the substrate.
5. **Scale** (`api`). From `scale_px_per_mm`, from `volume_ul` (the volume of revolution of the
   profile) or from `needle_mm` (the measured needle width), when one is given.
6. **Fit** (`fitting.fit_side`), per side, from above the foot, extrapolated to the baseline:
   - `young-laplace`: the axisymmetric Young-Laplace shape with the capillary length in pixels.
     With a scale it follows from the liquid; without (`auto` only), `fitting.shape_gravity` fits
     one capillary length to both flanks over a grid of shape parameters, with a weak log-normal
     prior on drop volume, and returns its spread in angle.
   - `circle`: a circle between 25 and 95 % of the drop height (chosen by leave-one-condition-out
     cross-validation on the benchmark).
   - `polynomial`: a local polynomial near the contact point, for comparison.
7. **Uncertainty.** Half the range of the angle over nearby fit windows and baseline offsets of
   max(1 px, `height_sd_px`), combined with the spread over capillary lengths when gravity was
   fitted.
8. **Flags.** Warnings and notes as listed in the README; `results.INFORMATIONAL_FLAGS` names the
   notes.
9. **Output.** `Measurement` objects, CSV rows (`results`), overlay figures (`overlay`), the
   `dropangle measure` command.

## Acceptance criteria

Each is checked by the test suite.

- **B1** On the 42 labelled images in `benchmark/`, the `circle` method's mean-angle MAE against the
  manual ImageJ angles is at most 1.0 degree and each side's at most 1.1 degrees; no image fails
  (`test_benchmark.py`). The manual angles share the circle's gravity bias, so this guards the
  silhouette, baseline and window, not the absolute angle.
- **B2** The six unlabelled images are measured without failure.
- **B3** Synthetic images with exact angles (tilt up to 5 degrees, blur, noise, an optional
  reflection, foot or needle): `circle` within 1.0 degree on spherical caps from 20 to 160 degrees
  and on Young-Laplace drops up to 0.4 mm wide and 150 degrees; Young-Laplace with a scale within
  0.5 degrees from 20 to 160 degrees, 0.6 up to 170 and 1.2 at 175; `auto` without a scale within
  1.0 degree up to 160 degrees on drops 0.5 to 4 mm wide, and within twice its uncertainty above
  (`test_synthetic.py`, `test_auto.py`).
- **B4** Rotating a benchmark image by 2 degrees changes its angles by at most 0.2 degrees;
  Gaussian noise of sigma 10 grey levels by at most 0.5 degrees.
- **B5** Base width, height and volume from a scale match the rendered drop.
- **B6** The command line runs on folders of mixed formats, writes CSV and overlays, keeps going
  past a bad file and exits with status 2 and one line on bad arguments.
- **B7** Clear errors: no drop, several drops, a drop touching the frame, a light drop, too little
  contrast, an unreadable or unsupported file.
- **B8** The tests pass on Linux, macOS and Windows with Python 3.11 to 3.13 and the newest
  dependency releases (GitHub Actions).
- **B9** Every `dropangle` command and Python block in the README runs as written, with its shown
  output (`test_readme.py`).
- **B10** On the public datasets, where fetched: the MAE and failure counts in
  `tests/test_public_benchmark.py` hold, nothing crashes, and no image in scope is more than 10
  degrees off without a warning, apart from the listed known ones.

## Data

`benchmark/images/` holds 48 backlit grayscale images (1280 x 960) of water drops of 4, 8 and
12 microlitres on CFRP and an aluminium alloy, eight shots per condition.
`benchmark/imagej_reference.csv` gives manual ImageJ left, right and mean angles for 42 of them
(shots 2 to 8 of each condition). Data licence CC BY 4.0; code MIT.
