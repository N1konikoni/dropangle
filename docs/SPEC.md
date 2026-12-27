# dropangle specification

## Goal

Measure the static contact angle of sessile drops from side-view, backlit images, automatically and
in batches, with an accuracy that is stated and reproducible. Per image: left, right and mean
angle, an uncertainty per side, the baseline and contact points, flags that separate doubtful
results from good ones, sizes when a scale is known, and an overlay figure for checking. From the
angles of several liquids on one solid: its surface free energy.

## Users

- A lab student with a folder of goniometer or camera images who wants a CSV of angles without
  clicking through each image in ImageJ.
- An engineer checking a surface treatment (cleaning, plasma, coating) who needs repeatable numbers
  and a picture that shows what was measured.
- A developer who wants a Python function: image in, angles out.

## Scope

Input: PNG, JPEG, BMP or TIFF, 8 to 16 bit, gray or colour, any size; a dark drop on a brighter background,
seen from the side, on a substrate below it. Several drops may stand on it; each whole one is measured
on its own when the user asks for all of them. The substrate may be tilted
a few degrees, its edge may rise across the frame or fade into a glow band, the light may be
uneven, and a mirror reflection, a bright spot inside the drop or a dispensing needle above or in
the drop may be present.

Out of scope, each rejected with its reason or documented: a drop cut by the frame, a light drop on
a dark background, a camera looking down on the substrate, non-axisymmetric drops, pendant drops,
captive bubbles, dynamic angles and video, a GUI other than the window of `dropangle pick`, in which
the user marks a region and a baseline, and the [browser demo](#browser-demo-and-chinese-readme).

## Pipeline

1. **Image.** Read, turn as the EXIF orientation says and convert to gray in [0, 1]; 16-bit files
   holding 10, 12 or 14-bit data are scaled by that depth (`imageio`). An image larger than
   `imageio.WORK_MAX_PX` (1600 px) on a side is averaged over square pixel blocks
   (`Measurement.image_step`); coordinates in the CSV and the pixel scale refer to the file's own
   pixels.
2. **Silhouette** (`scene.View`, `drops.find_drops`, `silhouette.find_silhouette`). Smooth the image
   and find its gray levels and the rough substrate line; the background is the largest bright region,
   joined by large bright regions at the top border. Find the drops on the substrate. Take the
   subpixel iso-contour of the drop at a level halfway between the background's and the drop's gray;
   remove a dispensing needle and measure its width; reject several drops, a cut drop and a
   light-on-dark image with that reason.
3. **Baseline** (`baseline.fit_baseline`). Fit a straight, possibly tilted line to the substrate
   edge just outside each contact point. Under an overhanging drop in a glow band, use the corners
   at the tips of the dim gaps; with a dark reflection, use the mirror plane. Record how far the
   true contact line may lie from the line (`Baseline.height_sd_px`, 1 px on clean images).
4. **Profile** (`profile.make_profile`). Split the outline into left and right flanks in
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
8. **Flags.** Warnings and notes as listed in `docs/results.md`; `types.INFORMATIONAL_FLAGS` names the
   notes and `Measurement.warnings` leaves them out. `baseline.FLAGS` explains those of the baseline.
9. **Output.** `Measurement` objects, CSV rows (`results`), overlay figures (`overlay`), the commands
   `dropangle measure`, `dropangle pick` and `dropangle sfe`.

## Acceptance criteria

Each is checked by the test suite.

- **B1** On the 42 labelled images in `benchmark/`, the `circle` method's mean-angle MAE against the
  manual ImageJ angles is at most 1.0 degree and each side's at most 1.1 degrees; no image fails
  (`test_benchmark.py`). The manual angles agree with circles, which leave out gravity, so this guards
  the silhouette, baseline and window, not the absolute angle.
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
- **B8** The tests pass on Linux, macOS and Windows with Python 3.11, 3.13 and 3.15, on Linux with 3.12
  and 3.14, with the newest dependency releases, and once with the oldest supported ones (GitHub
  Actions).
- **B9** Every `dropangle` command and Python block in the README and the guides in `docs/` runs as
  written, with its shown output, and their links lead somewhere (`test_readme.py`).
- **B10** On the public datasets, where fetched: the MAE and failure counts in
  `tests/test_public_benchmark.py` hold, nothing crashes, and no image in scope is more than 10
  degrees off without a warning, apart from the listed known ones.

## Data

`benchmark/images/` holds 48 backlit grayscale images (1280 x 960) of water drops of 4, 8 and
12 microlitres on CFRP and an aluminium alloy, eight shots per condition.
`benchmark/imagej_reference.csv` gives manual ImageJ left, right and mean angles for 42 of them
(shots 2 to 8 of each condition). Data licence CC BY 4.0; code MIT.

## v0.2

### Features

1. **Region of interest and manual baseline.** `measure(..., roi=(x0, y0, x1, y1), baseline=((xa, ya),
   (xb, yb)))`, in the image file's pixels (x1, y1 exclusive). The ROI crops the image before the
   drop and the baseline are found; the gray levels (background, drop, iso-level), the rough
   substrate line and the sharpness of the substrate edge still come from the whole image, so a crop
   does not move the outline or the baseline. Neither option changes a result silently: a ROI whose
   baseline comes from a substrate line that only the ROI shows is flagged `roi_moves_baseline`, one
   that cuts into the substrate the baseline is fitted on `roi_cuts_substrate`, and one that cuts the
   drop, or ends less than 10 px below the substrate line, fails with that reason. The given baseline
   replaces the fitted one (also as the rough substrate line that the silhouette stage starts from),
   with the note `baseline_given`. Its two points count as good to 1 px each, so `height_sd_px` is 1.0
   when they span the drop and grows with the lever arm of a contact point outside them; where a dark
   band above the line stops the outline short of it, it grows with the gap, and where the line misses
   the fitted one, with the distance. A given baseline farther from the fitted one than the
   uncertainty accounts for is flagged `baseline_off_edge`. A
   ROI outside the image fails that image. On the
   command line `--roi X0 Y0 X1 Y1` and `--baseline XA YA XB YB` apply to every image, and
   `--overrides FILE` gives them per image: a CSV with columns `image, roi_x0, roi_y0, roi_x1,
   roi_y1, baseline_xa, baseline_ya, baseline_xb, baseline_yb` (empty cells: not given; `image` is
   the file name, or the path from the CSV's folder); the command names rows that match no image. All coordinates reported (CSV contact points, overlays)
   stay in the file's own pixels.
2. **Several drops per image.** `measure_drops(image, **options)` returns one result per complete
   drop on the substrate, left to right, each measured by the single-drop pipeline on the columns
   between its neighbours (a ROI), with sources `name#1`, `name#2`, ...; drops cut by the frame or
   touching a neighbour give a `Failure` with that reason. A volume is that of each drop; drops whose
   scales then differ by more than 3 % are flagged `scales_disagree`. `measure_many(..., all_drops=True)` and
   `dropangle measure --all-drops` use it. Without it, an image with several drops still fails
   with a message that names `--all-drops`.
3. **Point picking.** `dropangle pick IMAGE...` shows each image; the user drags a rectangle for
   the ROI and clicks two points on the substrate line for the baseline (either optional), and the
   values are written to the overrides CSV (`--overrides FILE`, default `overrides.csv`), replacing
   that image's row.
4. **Surface free energy.** `dropangle.sfe`: from contact angles of two or more liquids on one
   solid, the solid's surface free energy and its components by OWRK, Wu (harmonic mean) and
   van Oss-Chaudhury-Good, and from one liquid by Neumann's equation of state; uncertainties
   propagated from the angles' uncertainties (or their spread over drops). Liquid components from
   cited tables, consistent with `LIQUIDS`. Command line: `dropangle sfe LIQUID=ANGLE[+-UNC] ...`
   or `LIQUID=results.csv` (the measured rows of a `dropangle measure --out` file, refused when its
   column `liquid` names another probe liquid).

### Acceptance criteria

- **C1** A ROI that contains the drop with 80 px of margin (the baseline windows reach that far
  beside the contact points) gives the same angles as the full image (within 0.05 deg on the 48
  benchmark images) and contact points in file pixels within 0.2 px of the full-image ones.
- **C2** A given baseline equal to the fitted one reproduces the fitted angles within 0.05 deg; a
  given baseline 2 px lower changes them as the uncertainty model predicts; on the public sets,
  the images that fail for "no substrate edge" or "no straight substrate edge" measure when given
  the reference instrument's baseline (paired set, Cellamount lines), and their agreement with
  SmartDrop is reported.
- **C3** `measure_drops` on an image with two or three copies of benchmark drops side by side
  returns each drop's angles within 0.1 deg of the single-drop result; on Haze, the images that
  failed for "several drops" are measured, and their agreement with ImageJ is reported (the
  reference rows are per drop and shot; the mapping must be stated).
- **C4** `dropangle pick` writes the overrides CSV from simulated mouse events; `--overrides` read
  back gives the same ROI and baseline.
- **C5** Surface energy: exact round trip (angles computed from known solid components give the
  components back within 0.01 mJ/m2); published worked examples reproduced within their stated
  rounding; on the POM/PTFE dataset, the authors' published per-liquid Neumann values reproduced
  from their goniometer angles, and the Neumann and OWRK values from dropangle's angles compared
  with theirs (OWRK against their earlier publication on other drops of the same materials), with
  the differences reported.
- **C6** All v0.1 criteria still hold; the public benchmark numbers do not get worse.

## Browser demo and Chinese README

A visitor of the GitHub page sees within seconds what dropangle does, and tries it on a photo of their own
without installing anything.

### Scope

1. **Demo page**, `demo/`, at https://n1konikoni.github.io/dropangle/. Python runs in the browser
   (Pyodide), and `demo/app.py` hands the arguments of `dropangle measure` to the command's own code; there
   is no second implementation of anything that is measured. Three photographs of `benchmark/images`
   are measured when the site is built, two of them with a warning. The visitor can open or drop a photo, name
   the liquid, give the volume, the scale or the needle width, and ask for every drop of a photo. The page shows
   the outline, the substrate line, both angles with their uncertainty, the warnings and notes with their
   meaning, and the same run as a command with its output. English and Chinese, desktop and phone.
2. **Two READMEs** with the same commands, output and figures: `README.md`, no longer than before, and
   `README.zh-CN.md`. The guides stay in English.
3. **Publishing**, `.github/workflows/pages.yml`: the page is used in a real Chrome (`tools/check_demo.py`)
   before it goes online. The same script records the GIF of the README.

Not in it: a region of interest, a substrate line drawn by hand, surface energy, other methods than `auto`,
a server, a Docker image. Nothing in `dropangle/` changes, so no angle does.

### Acceptance criteria

- **D1** On the page, the examples and a visitor's own photo give the angles, uncertainties, sizes, warnings,
  printed table and CSV of the command. The outline, the line and the tangents lie on the photo where they were
  measured, and the headline never calls a result with a warning free of doubt. The browser runs another build of the numerical libraries
  (WebAssembly), so the numbers in the CSV may differ by up to 0.0001. The 48 benchmark photographs, with
  and without their volume, differed by at most 0.00006°, and 95 of the 96 printed tables were the same; in
  the other one an angle of 70.125° was rounded up instead of down.
- **D2** The examples show their results before Python is loaded, and measuring them in the browser gives the
  same.
- **D3** A folder, a file that is no image, an unsupported type and a photo that cannot be measured each give the
  reason and what to do, in the language of the page, never a traceback, and the next photo works.
- **D4** Every request of the page and its worker is a GET for a file of the site, or for one of the Python
  files on cdn.jsdelivr.net, by its plain address, so that nothing of the photo can be in it.
- **D5** No sideways scrolling and no missing text at 1280, 768 and 375 px, light and dark, in both
  languages; the angles on the photo are never cut off or covered; on a phone, the photo of an example is on the
  screen; no errors in the console.
- **D6** Every warning, note and kind of failure that the package has is explained in both languages.
- **D7** The two READMEs have the same code blocks and the same figures, section by section, and all their
  links lead somewhere.
- **D8** The page is published only after D1 to D7 pass on GitHub, D1 to D5 in Chrome.

D1 to D5 are checked by `tools/check_demo.py`, D6 by `test_demo.py` and D7 by `test_readme.py`.
