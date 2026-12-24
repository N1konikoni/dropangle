# Guide

- [Take the photo](#take-the-photo)
- [Measure photos](#measure-photos)
- [Give the volume, the scale or the needle width](#give-the-volume-the-scale-or-the-needle-width)
- [Other liquids](#other-liquids)
- [Choose a method](#choose-a-method)
- [When a photo fails](#when-a-photo-fails)
- [Measure only part of the photo](#measure-only-part-of-the-photo)
- [Draw the substrate line yourself](#draw-the-substrate-line-yourself)
- [Pick the region and the line with the mouse](#pick-the-region-and-the-line-with-the-mouse)
- [Several drops in one photo](#several-drops-in-one-photo)
- [Many photos](#many-photos)
- [Python](#python)
- [Scripts](#scripts)

Type the commands without the `$`. The examples use two photos,
[al-8ul-2.png](https://raw.githubusercontent.com/N1konikoni/dropangle/main/benchmark/images/al-8ul-2.png)
and
[cfrp-4ul-3.png](https://raw.githubusercontent.com/N1konikoni/dropangle/main/benchmark/images/cfrp-4ul-3.png),
saved in a folder `photos`, and the files of [docs/examples](examples), saved beside it.

## Take the photo

- Light the drop from behind: a dark drop in front of an even, bright background.
- Level the camera with the substrate, so that you see the substrate's edge and not its top. A camera
  that looks down makes the angles read low, mostly without a warning:
  [by up to 7° at 2° of tilt](accuracy.md#a-camera-that-looks-down).
- Show the whole drop and at least 80 px of bare substrate on each side of it, or 15 % of the drop's
  base for a base wider than 530 px. dropangle fits the substrate line there.
- A dispensing needle above or in the drop may stay in the photo. dropangle leaves it out of the
  outline.
- Save as PNG, JPEG, BMP or TIFF, 8 to 16 bit, gray or colour. Photos from an iPhone are often HEIC,
  which dropangle does not read. On a Mac, `sips -s format jpeg photo.heic --out photo.jpg` converts
  one; elsewhere, export it as JPEG.

The substrate may be tilted a few degrees in the photo, and its edge may show a reflection of the
drop below it. dropangle averages photos larger than 1600 px on a side down to that size before it
measures. For a small drop in a large photo, [measure only part of it](#measure-only-part-of-the-photo)
to keep the detail.

## Measure photos

`dropangle measure` takes photos, folders, or both. From a folder it measures the images directly in
it. A note names what it leaves out: photos in a format it does not read, overlay pictures that it
saved itself, and subfolders with pictures in them.

```console
$ dropangle measure photos --out results.csv --overlays overlays
```

`--out` writes a [CSV](results.md#the-csv) with a row per photo. `--overlays` saves a
[picture](results.md#the-overlay-picture) of each measurement. `--quiet` prints only the photos that
failed and the notes. A photo that fails gets a row with the reason and does not stop the others. When two photos in
different folders have the same name, the results name them by their path.
`dropangle measure --help` lists every option.

## Give the volume, the scale or the needle width

Gravity flattens a drop, and more so a large one. To know by how much, dropangle needs the size of the
drop. Give one of these if you know it:

- `--volume-ul 8`: the drop volume in microlitres. It applies to every photo of the run.
- `--scale 133`: the pixels per millimetre of the photo file, for example from a photo of a ruler or a
  wire of known width at the same distance and zoom.
- `--needle-mm 0.72`: the outer width of the needle. The needle must be visible above the drop.

The results then also have the base width, the height and the volume of the drop.

```console
$ dropangle measure photos/al-8ul-2.png --scale 133
```

Without any of them, dropangle estimates gravity's effect from the shape of the drop. On the synthetic
images of Alkhalid, the average error is 0.24° that way and 0.20° with the scale.

Compare the volume and the base width in the results with your drop. A scale that is off gives wrong sizes and an
angle a few degrees off, and a warning only when no drop could be that tall: with 80 instead of 133 pixels per
millimetre, the drop of the example reads 82.1° and 36 µL.

The volume does not have to be exact for the angle. The drop of the example reads 77.5° with its 8 µL,
76.6° with 4 µL and 79.1° with 16 µL. The sizes, of course, follow the volume you give.

## Other liquids

dropangle takes every drop as water at 20 °C unless you say otherwise. Name the liquid:

```console
$ dropangle measure photos/al-8ul-2.png --volume-ul 8 --liquid diiodomethane
```

```text
image            left   unc    right   unc     mean  base_mm  height_mm   vol_ul  warnings
al-8ul-2.png    86.94   3.8    87.39   3.2    87.16    3.757      1.319    8.000
1 of 1 images measured; angles in degrees, method auto, for diiodomethane (20 C)
```

This photo shows a water drop, for which 77.5° is the right reading. dropangle has no way to tell that
the name is wrong, and **gives no warning**. The error is this large only when you give a volume, a scale
or a needle width. Without them the same photo reads 78.9° as water and 79.0° as diiodomethane.

| name | density, kg/m³ | surface tension, mN/m |
|---|---|---|
| `water` | 998.2 | 72.8 |
| `diiodomethane` | 3325 | 50.8 |
| `formamide` | 1133 | 58.0 |
| `ethylene-glycol` | 1113 | 48.0 |
| `glycerol` | 1261 | 64.0 |
| `1-bromonaphthalene` | 1483 | 44.4 |
| `hexadecane` | 773 | 27.5 |

For any other liquid, give the density in kg/m³ and the surface tension in mN/m:

```console
$ dropangle measure photos/al-8ul-2.png --volume-ul 8 --density-surface-tension 1100 60
```

## Choose a method

Keep the default unless you have a reason. `--method` takes:

| method | what it fits | needs |
|---|---|---|
| `auto` (default) | the Young-Laplace shape of a drop under gravity, on each side | nothing; a volume, scale or needle width makes it firmer |
| `young-laplace` | the same | a volume, scale or needle width |
| `circle` | a circle through each side, between 25 and 95 % of the drop's height | nothing |
| `polynomial` | a curve near the contact point | nothing; for comparison only |

The circle ignores gravity, so it reads low on large drops and at high angles:
[by 2° on average between 60 and 90°, and by 10° between 120 and 150°](accuracy.md#synthetic-images-with-exact-angles),
on synthetic drops. It warns with `gravity_bias` where the outline shows this. Use it to compare with
results that were made with circle or tangent fits. The results always name the fit that was used, so
`auto` appears there as `young-laplace`.

Every fit starts above the foot, the flatter piece of outline that many photos show where the drop
meets the substrate, and is extended down to the substrate line.

## When a photo fails

The table and the CSV give the reason, and a hint names the options that may help. What to do:

| reason | what to do |
|---|---|
| no substrate edge found, or no straight one beside the drop | [draw the substrate line](#draw-the-substrate-line-yourself) |
| found 2 drops (or more) on the substrate | measure them all with [`--all-drops`](#several-drops-in-one-photo), or [select one](#measure-only-part-of-the-photo) |
| the dark object touches the border of the image | take the photo again with the whole drop in it; if a whole drop stands beside the cut one, select that |
| too little contrast, or a light drop on a dark background | light the drop from behind |
| unsupported file type | convert the photo to PNG or JPEG |
| no needle found | give the volume or the scale instead of the needle width |

## Measure only part of the photo

`--roi X0 Y0 X1 Y1` measures only that rectangle. Use it to leave out a second drop, a ruler or a
holder. The numbers are pixels of the photo file: x to the right and y down from the top-left corner,
as most image viewers show them. X1 and Y1 are the first column and row left out. The rectangle must
be at least 64 px wide and high.

Leave at least 80 px of substrate inside the rectangle on each side of the drop. With that margin the
angles are those of the whole photo. A tighter rectangle can move them, and the warnings
`roi_cuts_substrate` and `roi_moves_baseline` say so.

## Draw the substrate line yourself

`--baseline XA YA XB YB` uses the line through two points as the substrate line. Give it when no
substrate edge is found, and when the overlay picture shows the line in the wrong place, as can happen
in glare.

Place the points on either side of the drop, far apart. dropangle counts each as exact to 1 px. The
error grows when the points are close together or on the same side of the drop, and the uncertainty
grows with it. The points must be at least 10 px apart and the line tilted 15° or less.

```console
$ dropangle measure photos/al-8ul-2.png --roi 400 380 1080 760 --baseline 400 646.1 1100 641
```

```text
image            left   unc    right   unc     mean  warnings
al-8ul-2.png    78.53   1.1    79.28   0.8    78.90
no pixel scale: gravity was fitted to each drop's shape and no sizes are given; --scale, --volume-ul or --needle-mm add them
1 of 1 images measured; angles in degrees, method auto, for water (name another with --liquid)
```

This is the line dropangle finds by itself in this photo, so the angles are the same as without it.

dropangle compares your line with the substrate edge it sees beside the drop. On the two photos here, a line
drawn 6 px too high gets the warning `baseline_off_edge`. A line drawn too low widens the uncertainty by more
than it moves the angle, and the warning `uncertain` comes at about 12 px. **Where dropangle finds no edge,
nothing checks your line.** Look at the overlay picture there.

### A region and a line for each photo

`--roi` and `--baseline` apply to every photo of the run. To give them photo by photo, write them in a
CSV like [overrides.csv](examples/overrides.csv), or let [`dropangle pick`](#pick-the-region-and-the-line-with-the-mouse)
write it:

```csv
image,roi_x0,roi_y0,roi_x1,roi_y1,baseline_xa,baseline_ya,baseline_xb,baseline_yb
al-8ul-2.png,400,380,1080,760,400,646.1,1100,641
cfrp-4ul-3.png,440,300,1020,700,,,,
```

```console
$ dropangle measure photos --overrides overrides.csv
```

```text
image              left   unc    right   unc     mean  warnings
al-8ul-2.png      78.53   1.1    79.28   0.8    78.90
cfrp-4ul-3.png    73.45   1.3    74.35   1.3    73.90
no pixel scale: gravity was fitted to each drop's shape and no sizes are given; --scale, --volume-ul or --needle-mm add them
2 of 2 images measured; angles in degrees, method auto, for water (name another with --liquid)
```

Leave the four cells of the region or of the line empty to give none. A row's values replace `--roi` and
`--baseline` for its photo. In Excel, save the file as "CSV UTF-8".

The `image` cell is a file name or a path. A file name, such as `drop.png`, matches a photo of that name
in any folder; the run stops with an error when it matches two. A path, such as `run1/drop.png`, starts
from the folder of the CSV, wherever you run the command. Write `./drop.png` for a photo beside the CSV.
When a photo has both kinds of row, the path wins. A note names the rows that match no photo, which are
often a typing error or a moved folder. Upper and lower case count, except on Windows.

## Pick the region and the line with the mouse

`dropangle pick` shows the photos one at a time and saves what you pick to `overrides.csv`, or to the
file you name with `--overrides`:

```console
$ dropangle pick photos
```

- Drag a rectangle for the region.
- Click two points on the substrate line. A third click starts a new line. Zoom in with the toolbar to
  place them well, and switch the zoom off again to click.
- Press Enter or `n` to save and go to the next photo, `s` to skip it, `r` to clear, `m` to measure and
  see the overlay, `q` to quit.

You can leave out the region or the line. A photo that already has a row opens with its values, and
saving replaces them. `m` measures as water, with method `auto` and no scale, so its angles can differ from
those of your run. Afterwards measure with `--overrides`, as above.

`dropangle pick` opens a window, so it needs a desktop session. Everything else runs without a display.

## Several drops in one photo

A photo with several drops fails unless you ask for all of them:

```console
$ dropangle measure two-drops.png --all-drops
```

```text
image                left   unc    right   unc     mean  warnings
two-drops.png#1     77.95   1.2    79.64   0.8    78.79
two-drops.png#2     78.53   1.1    79.30   0.8    78.91
no pixel scale: gravity was fitted to each drop's shape and no sizes are given; --scale, --volume-ul or --needle-mm add them
2 of 2 drops measured in 1 images; angles in degrees, method auto, for water (name another with --liquid)
```

The drops are numbered from the left. Each has its own CSV row and overlay picture. A drop that is cut
by the frame, or that touches its neighbour with no substrate visible between them, gets a row with that
reason; the others are still measured. Specks less than 40 px wide are left out as dust if they are also
much smaller than the largest drop.

- Leave room between the drops. With 140 px or more between the contact points of neighbours, the angles
  stay [within 0.1°](accuracy.md#several-drops-in-one-photo) of each drop measured alone. Closer drops
  get the warnings `near_neighbour` and `baseline_one_side` when the substrate line suffers; draw the
  line yourself for those.
- `--volume-ul` is the volume of each drop. When the drops cannot all have it, each gets the warning
  `scales_disagree`. Give `--scale` for drops of different size.
- `--roi` limits the search to that part of the photo, and `--baseline` serves every drop in it.

[two-drops.png](examples/two-drops.png) is made from two photographs of `benchmark/images`,
`al-4ul-3.png` and `al-8ul-2.png`.

## Many photos

`--jobs 4` measures four photos at a time, with the same results in the same order. On a busy 10-core Mac, the 48
photographs of this repository took about 28 s one at a time and about 12 s four at a time.

If you stop a run with Ctrl-C, the CSV keeps the photos measured so far.

## Python

`measure` takes a file path or an image array and returns a `Measurement`. When it cannot measure, it
raises `MeasurementError` with the reason.

```python
import dropangle

m = dropangle.measure("photos/al-8ul-2.png", roi=(400, 380, 1080, 760), baseline=((400, 646.1), (1100, 641)))
for side in (m.left, m.right):
    x, y = side.contact_xy
    print(f"{side.side} {side.angle_deg:.2f} ± {side.uncertainty_deg:.2f} degrees, contact point ({x:.1f}, {y:.1f})")

dropangle.plot(m, "photos/al-8ul-2.png").figure.savefig("al-8ul-2_overlay.png")
```

```text
left 78.53 ± 1.13 degrees, contact point (502.6, 645.4)
right 79.28 ± 0.84 degrees, contact point (970.6, 641.9)
```

`measure_many` measures files and folders. It gives a `Measurement` or a `Failure` for each photo and
never stops at a bad one. `workers=2` measures two at a time. A script that asks for more than one needs the
line `if __name__ == "__main__":`, as here; without it, the script ends with an error that says so.

```python
import dropangle

if __name__ == "__main__":
    results = list(dropangle.measure_many("photos", workers=2))
    dropangle.write_csv(results, "results.csv")
    for r in results:
        if isinstance(r, dropangle.Failure):
            print(r.source, "failed:", r.message)
        else:
            print(r.source, f"{r.mean_deg:.1f}", *r.warnings)
```

```text
al-8ul-2.png 78.9
cfrp-4ul-3.png 73.9
```

`measure_drops` measures every drop in a photo, and `measure_many(..., all_drops=True)` does so for a
batch:

```python
import dropangle

for r in dropangle.measure_drops("two-drops.png", method="circle"):
    print(f"{r.source}: {r.left.angle_deg:.2f}, {r.right.angle_deg:.2f}")
```

```text
two-drops.png#1: 77.63, 78.80
two-drops.png#2: 75.53, 75.57
```

All of them take the options of the command line: `method`, `scale_px_per_mm`, `volume_ul`, `needle_mm`,
`liquid`, `roi` and `baseline`. `measure_many` also takes `overrides="overrides.csv"`, or a dictionary such as
`{"drop.png": dropangle.Override(roi=(400, 380, 1080, 760))}`. `liquid` is a
name of the [table above](#other-liquids) or, for another liquid,
`dropangle.Liquid("my liquid", density_kg_m3=1100, surface_tension_n_m=0.060)`. Note the unit there: N/m,
not mN/m. [Results](results.md#in-python) lists what a `Measurement` holds.

The public interface is the names in `dropangle.__all__` and `dropangle.sfe.__all__`. Other modules may
change between versions.

## Scripts

`dropangle measure` ends with exit status 0 when it measured at least one photo, 1 when every photo
failed or a process of `--jobs` died, 2 when the command itself was wrong and 130 when you stopped it with Ctrl-C. `dropangle sfe` and
`dropangle pick` end with 2 when they cannot run with what they were given. Notes and errors go to stderr,
the table to stdout.
