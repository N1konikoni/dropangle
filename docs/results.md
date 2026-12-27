# Results

- [The table in the terminal](#the-table-in-the-terminal)
- [The overlay picture](#the-overlay-picture)
- [The uncertainty](#the-uncertainty)
- [Warnings](#warnings)
- [Notes](#notes)
- [The CSV](#the-csv)
- [In a report](#in-a-report)
- [In Python](#in-python)

## The table in the terminal

```console
$ dropangle measure photos/al-8ul-2.png --volume-ul 8
```

```text
image            left   unc    right   unc     mean  base_mm  height_mm   vol_ul  warnings
al-8ul-2.png    77.15   0.8    77.94   0.6    77.54    3.757      1.319    8.000
1 of 1 images measured; angles in degrees, method auto, for water (name another with --liquid)
```

`left` and `right` are the contact angles at the two ends of the drop, in degrees, measured through the
liquid. `unc` is the [uncertainty](#the-uncertainty) of the angle before it, and `mean` the average of the two
angles. The last line names the liquid the angles were computed for. The base width and the height in millimetres and the volume in microlitres
appear only when you give a volume, a scale or a needle width. An empty `warnings` column means that
dropangle found no reason to doubt the result. It
[does not see every problem](accuracy.md#what-the-warnings-miss).

## The overlay picture

![A water drop with its outline, the substrate line and both contact angles drawn on the photo](overlay.png)

Check three things before you use an angle:

- The green line lies on the edge of the substrate.
- The orange points sit where the drop meets the substrate.
- The thick orange curve, the fit, follows the edge of the drop.

If the line is in the wrong place, [draw it yourself](guide.md#draw-the-substrate-line-yourself). A red box
at the top lists the [warnings](#warnings) of the photo, a gray one its [notes](#notes).

## The uncertainty

Each side has its own, for example `77.15 ± 0.83`. dropangle repeats the fit with slightly different parts of
the outline and with the substrate line a little higher and lower, by 1 px or more where the line is
doubtful. Half the range of the angles is the uncertainty. When gravity's effect was estimated from the
drop's shape, the doubt about it is added. [Method](method.md#the-uncertainty) has the details, and a table of what
it does not cover.

This tells you how stable the result is. It does not contain errors that the photo does not show, such as a
camera that looks down or a wrong liquid.
[Accuracy](accuracy.md#how-far-to-trust-the-uncertainty) says how well it holds.

## Warnings

A warning is a reason to doubt the angle. Look at the overlay picture, and measure again or take the photo
again if you cannot explain it. In the table and the CSV, a warning about one side has that side in front, as
in `left:uncertain`.

| warning | what it means |
|---|---|
| `uncertain` | the uncertainty of this side is above 4° |
| `asymmetric` | left and right differ by more than 10° |
| `one_side_failed` | only one side could be measured; the mean is that side |
| `gravity_uncertain` | without a volume or scale, the shape alone does not fix gravity's effect, which leaves the angle uncertain by more than 2°; give a volume or a scale |
| `gravity_bias` | `circle` only: gravity flattens this drop, so the circle reads low; use `auto` |
| `large_foot` | the flatter foot of the outline is taller than 24 % of the drop; the angle right at the substrate may differ a lot |
| `poor_fit` | the fit misses the outline by more than 1.5 px, or bends away from it more than noise explains; the drop may not be round seen from above, or the liquid or the size you gave may be wrong |
| `few_points` | the fit has fewer than 15 points |
| `angle_out_of_range` | the angle is below 5° or above 175° |
| `near_border` | the drop ends within 5 % of the image width from the border |
| `edge_below_baseline` | an edge shows under the drop, below the line, so the line may be in the wrong place. Mostly the camera looks down on the substrate: the line is then its far edge, and the angles are too low. Below a drop with a dark reflection the line can also be too low, and the angles too high. Level the camera, or give the line yourself |
| `baseline_residual` | the substrate edge is not straight; its points lie more than 2 px from the line |
| `baseline_sides_disagree` | the substrate left and right of the drop gives two different lines, more than 10 px apart at the drop's centre |
| `baseline_one_side` | dropangle found the substrate edge on one side only; the angle on the other side can be off by more than its uncertainty |
| `baseline_off_edge` | the line you gave lies too far from the substrate edge in the photo |
| `roi_cuts_substrate` | your region leaves out substrate that the line is fitted on; leave 80 px beside the drop |
| `roi_moves_baseline` | the line comes from your region alone, because the line of the whole photo did not work there |
| `larger_drop_cut` | a larger object is cut by the frame or your region; the angles belong to the smaller, whole drop |
| `near_neighbour` | `--all-drops`: a neighbour leaves too little substrate beside this drop |
| `size_impossible` | the drop comes out taller than any drop of the liquid (water unless you name one) can stand; the scale, the volume or the needle width is wrong. A smaller mistake gives `poor_fit` or no warning |
| `scales_disagree` | `--all-drops` with `--volume-ul`: the drops cannot all have this volume, so sizes and angles are off |

## Notes

A note says how the result was made. The CSV and the overlay picture list the notes, the terminal does not.
Where one raises the doubt about the angle, the uncertainty contains it.

| note | what it means |
|---|---|
| `gravity_unknown` | you gave no volume, scale or needle width, so gravity's effect was estimated from the shape |
| `foot_not_found` | the outline meets the substrate without a flatter foot |
| `soft_substrate_edge` | the substrate edge is blurred, so its height is less certain |
| `baseline_from_gap_tips` | the drop overhangs, and the line runs through the ends of the dark gaps below it |
| `baseline_from_mirror_plane` | the line runs midway between the drop and its reflection |
| `baseline_given` | you gave the line |

## The CSV

`--out results.csv` writes a row per photo, or per drop with `--all-drops`. The file is UTF-8 with commas and
decimal points. A missing number is `nan`. When a file name has other than ASCII characters, such as Chinese ones, the file starts
with a byte order mark once the run is over, so that Excel shows the name correctly; `encoding="utf-8-sig"` reads both
kinds in Python.

| column | content |
|---|---|
| `source` | the file name, with `#1`, `#2`, ... for the drops of `--all-drops` |
| `method` | the fit used; `auto` appears as `young-laplace` |
| `liquid` | the liquid whose density and surface tension the fit used; empty for `circle` and `polynomial` |
| `scale_px_per_mm`, `scale_source` | the scale, and where it came from: `scale`, `volume` or `needle` |
| `left_deg`, `right_deg`, `mean_deg` | the angles |
| `left_unc_deg`, `right_unc_deg` | the uncertainty of each side |
| `tilt_deg` | the tilt of the substrate line; positive when it rises to the right |
| `baseline_residual_px` | how far the points of the substrate edge lie from the line (RMS); `nan` for a line you gave |
| `left_contact_x`, `left_contact_y`, `right_contact_x`, `right_contact_y` | where the drop meets the substrate, in pixels of the photo file: x to the right, y down |
| `base_width_mm`, `height_mm`, `volume_ul` | the size of the drop, when there is a scale |
| `flags` | warnings and notes, separated by `;` |
| `error` | why the photo failed; empty when it was measured |
| `warnings` | the warnings alone. Filter on this column to find the photos to look at |
| `left_rms_px`, `right_rms_px` | how far the outline lies from the fitted curve (RMS), in pixels |
| `density_kg_m3`, `surface_tension_mn_m` | the properties of the liquid that the fit used; `nan` for `circle` and `polynomial` |
| `roi`, `baseline_points` | the region and the line you gave, as `x0 y0 x1 y1` and `xa ya xb yb`; empty when you gave none. With `--all-drops`, `roi` is the part of the photo around the drop that dropangle measured it in |
| `image_width`, `image_height`, `image_sha256` | the size of the photo in pixels, and the SHA-256 of the bytes that were measured, to tell which file it was. When a file is replaced while a run lasts, both the angles and the SHA-256 are those of the photo that was read |
| `dropangle_version` | the version that measured it |

The columns from `warnings` on came with version 1.1.0, after those that were there before.

With the photo and its row you can repeat a measurement: install the version named, and give the same liquid, scale,
region and line, or `--all-drops` for a drop of several. The same photo gives the same angles every time.

## In a report

Measure several drops on each surface, and report their average and standard deviation, not the uncertainty of
one drop. In Excel, `=AVERAGE(...)` and `=STDEV.S(...)` over the column `mean_deg` give them. Leave out a drop only
for a reason you can name, such as a line in the wrong place, and say how many you left out.

Say how the angles were made, for example: "Static contact angles of water (8 µL, n = 10) were measured with
dropangle 1.1.0 (Young-Laplace fit) and are given as mean ± standard deviation." On photographs, dropangle
differs from other methods by [2 to 5° on average](accuracy.md#photographs), and by more in glare. Do not
interpret smaller differences to values from another instrument.

## In Python

A `Measurement` holds the same values:

```python
import dropangle

m = dropangle.measure("photos/al-8ul-2.png")
print(f"{m.mean_deg:.2f}", m.warnings, m.all_flags)
print(f"{m.left.angle_deg:.2f} ± {m.left.uncertainty_deg:.2f}")
print(m.liquid.name, m.scale_px_per_mm, m.volume_ul)
```

```text
78.91 () ('gravity_unknown',)
78.53 ± 1.16
water (20 C) None None
```

- `left` and `right` are the sides, each with `angle_deg`, `uncertainty_deg` and `contact_xy`, the contact point
  in pixels of the photo file. A side that could not be measured is `None`.
- `warnings` lists the reasons to doubt the result, those of the sides included. `all_flags` adds the notes.
- `scale_px_per_mm`, `base_width_mm`, `height_mm` and `volume_ul` are `None` without a scale.
- `baseline.tilt_deg` is the tilt of the substrate line.
- `silhouette`, `baseline` and `profile` hold the outline and the line on the pixels that were measured, which
  are not those of the file for a region or for a photo larger than 1600 px. `grid.to_file(xy)` converts their
  points to pixels of the file.
