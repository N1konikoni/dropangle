# Accuracy

- [What was tested](#what-was-tested)
- [Synthetic images with exact angles](#synthetic-images-with-exact-angles)
- [Images it was not developed on](#images-it-was-not-developed-on)
- [Photographs](#photographs)
- [How `auto` differs from the angles drawn by hand](#how-auto-differs-from-the-angles-drawn-by-hand)
- [Comparison with other programs](#comparison-with-other-programs)
- [How far to trust the uncertainty](#how-far-to-trust-the-uncertainty)
- [Hard images](#hard-images)
- [What the warnings miss](#what-the-warnings-miss)
- [Known weak spots](#known-weak-spots)
- [Repeat the tests](#repeat-the-tests)

## What was tested

Five public datasets and the 48 photographs of this repository. Two of the datasets are synthetic: a
program drew the drops, so their angles are known exactly and the numbers are errors. The others are
photographs for which only the reading of another program exists. The numbers there are differences, and
the other program's own error is part of them.

The datasets hold 833 images of the kind dropangle is meant for. SOREC has 42 more that it is not meant
for, with a camera that looks down or a drop that is not round. They are left out of the averages and
reported under [weak spots](#known-weak-spots).

"Average error" and "average difference" mean the average size, without the sign. A bias keeps the sign:
a negative one means that dropangle reads low. The numbers are for the default method `auto` unless the
text names another. The [benchmark page](../benchmark/public/README.md) lists the datasets, their licences
and the full tables for each method.

## Synthetic images with exact angles

The average error of each side, in degrees:

| dataset | images | `auto` | `circle` | another program |
|---|---|---|---|---|
| SOREC, 20 to 170°, no scale given | 290 | 0.62 | 7.32 | SOREC's analyzer v2.2: 1.93 |
| Alkhalid, 20 to 160°, no scale given | 100, one failed | 0.24 | 3.03 | |
| Alkhalid, with the dataset's scale | 100, one failed | 0.20 | 3.03 | |

The error of `auto` grows above 120°, that of `circle` from 30° on. On SOREC:

| exact angle | images | `auto`, average error | `auto`, largest error | `circle`, average error | `circle`, bias |
|---|---|---|---|---|---|
| below 30° | 22 | 0.45 | 1.2 | 0.21 | +0.1 |
| 30 to 60° | 54 | 0.42 | 8.4 | 0.62 | -0.5 |
| 60 to 90° | 53 | 0.33 | 10.1 | 1.99 | -2.0 |
| 90 to 120° | 54 | 0.38 | 10.9 | 4.76 | -4.8 |
| 120 to 150° | 57 | 0.66 | 12.6 | 10.41 | -10.4 |
| 150° and more | 50 | 1.43 | 20.9 | 22.56 | -22.5 |

Four of the 290 images are more than 10° off with `auto`: two with a dark band at the substrate, one with
strong blur and one drop above 150°. All four carry a warning. The circle reads low because gravity
flattens the drop. Many SOREC drops are large, so the bias is larger here than on small water drops.

## Images it was not developed on

dropangle was improved with the datasets above in view, so its numbers on them are somewhat flattering. For version
1.1.0 it was tried on images that had never been used: the 324 synthetic images that come with the program
[OpenDrop-ML](https://github.com/DanielGShaw/opendrop_ml). They are black and white, from 20 to 180°. In half of them a piece of the drop's reflection, as black as the
drop, hangs below it; in the others the substrate is rough. OpenDrop-ML measured all 288 images from 20 to 160°,
dropangle 287. All rows are for the same 573 sides, which every program measured, in degrees:

| program | average error | median error | sides more than 10° off |
|---|---|---|---|
| dropangle 1.0.0, first look | 2.11 | 0.53 | 34 |
| dropangle 1.1.0 | 1.49 | 0.44 | 20 |
| OpenDrop-ML, neural network, trained by its authors on synthetic outlines of this kind | 1.20 | 0.73 | 2 |
| OpenDrop-ML, Young-Laplace | 2.20 | 1.54 | 4 |
| OpenDrop-ML, ellipse | 4.96 | 2.17 | 103 |
| OpenDrop-ML, circle | 10.51 | 5.37 | 206 |

Only the first row is a first look. The rows of OpenDrop-ML are computed from the results that its authors publish.
The first look showed a fault: with a black reflection below a drop of 80 or 100°, dropangle took both for one drop and
read 2 to 26° too high. That prompted a new rule, which was worked out on other images. In version 1.1.0 it corrects 13
of the 16 such images whose reflection is 21 px deep or more, and none of the 20 whose reflection is 6 px deep. Eleven
images are still more than 5° off without a warning, 17 were before. All are drops of 80 or 100° with a reflection 6 or 21 px deep. The 36
images of 180° read 9° low; 33 carry a warning and three failed.

The images are under GPL-3.0, so neither they nor a script for them is in this repository.

## Photographs

The mean angle of each drop, in degrees:

| photographs | compared with | measured | average difference | bias | the references among themselves |
|---|---|---|---|---|---|
| Haze: water and diiodomethane on haze films, mica and quartz | ImageJ, ellipse fit | 196 of 267 | 5.3 | +5.1 | ImageJ circle against ellipse: 1.8 |
| POM/PTFE: four liquids | a goniometer, mean of 12 drops | 92 of 96 | 5.2 | +3.5 | each drop against the mean: 2.2 |
| Paired: water, mostly 90 to 180° | SmartDrop | 69 of 80 | 12.4 | -10.2 | Cellamount against SmartDrop: 3.9 |

**Haze.** Of the 71 failures, 46 photographs show several drops, which need
[`--all-drops`](guide.md#several-drops-in-one-photo), and in 17 the drop is cut by the frame or joined to
one that is. On the haze films, dropangle reads higher than ImageJ, by 6° with diiodomethane and by 3° with
water. Five photographs of quartz, taken looking down on the substrate, are far off: by 29° on average with
diiodomethane and 53° with water. All five carry a warning.

**POM/PTFE.** dropangle reads 6° higher than the goniometer on diiodomethane, the densest liquid here, and
from 0 to 7° higher on the others. The dataset says neither which photograph belongs to which goniometer reading nor
how the goniometer computed its angles. If it left out gravity, as a circle does, it would read 4° low on
diiodomethane on POM and 7 to 8° low on PTFE, which is about the size of the gap there. But the other liquids do not
follow this: 1-bromonaphthalene on PTFE is 7° apart where 3.5° would be expected, and water on POM 0° where 1.5° would
be. So it explains the gap in part at most.

**Paired.** The foot of the drop lies in a bright band, where dropangle finds the substrate line less well
than the two commercial programs. It measured 59 drops above 120°. Of these, 57 read low, by 12° on average
over the 59, and 56 carry a warning. With Cellamount's substrate line given as `--baseline`, dropangle
measures all 80 photographs and the average difference to SmartDrop falls from 12.4 to 6.4°.

**The 48 photographs in this repository.** These are water drops of 4, 8 and 12 µL on an aluminium alloy
and on CFRP. For 42 of them there are angles drawn by hand in ImageJ, from 59 to 79°. The `circle` method
differs from these by 0.82° on average and by 2.0° at most. Its fit window was chosen on the same
photographs; tested on drops that were left out of the choice, the difference is 0.85°. `auto` differs by
1.9° on average with the volume given and by 2.3° without, and reads higher on 39 of the 42. The next section
looks into this.

## How `auto` differs from the angles drawn by hand

Measured with one scale for all 48 photographs, `auto` lies above the manual angles by 2.0° on average, and by more the
larger the drop: 1.1° at 4 µL, 2.0° at 8 µL and 2.9° at 12 µL, which is 0.22° per µL (95 % interval 0.12 to 0.33).
Nobody knows the true angles of these drops, so this does not say which of the two is right. **Gravity can account for
most of the growth with the volume. Where the rest of the difference comes from is not settled**, and errors of
dropangle are not ruled out.

What speaks for gravity:

- **A circle reads low by about as much.** For a water drop of 72°, the Young-Laplace equation gives a circle through
  one side that reads 1.5° low at 4 µL, 2.3° at 8 µL and 2.9° at 12 µL. A constant error of the substrate line or of
  the outline, in pixels, would do the opposite and matter less on larger drops.
- **The manual angles go with the circle.** They were drawn by hand as tangents at the contact points, so they
  need not have. But dropangle's circle differs from them by 0.82° on average, on drops of every size (bias −0.09°;
  its window was chosen on these photographs, 0.85° without that). Why tangents drawn by hand behave like circles, the
  numbers do not say.
- **Most of the growth goes when the error of a circle is added to the manual angles.** The table below has two ways of
  computing that error.
- **The outlines themselves show gravity.** The camera did not move, so all 48 photographs share one scale. The scale
  at which water drops fit the outlines best is found without their volumes or any angle. Beside the scale that
  the volumes give (118.6 against 136.2 px/mm), it corresponds to a gravity of 12.9 m/s² (95 % interval 11.9 to 14.0,
  without the error of the volumes). A circle assumes zero.

`auto` minus the manual angles, in degrees:

| error of a circle added to the manual angles | bias | aluminium alloy | CFRP | 4, 8 and 12 µL | per µL (95 % interval) |
|---|---|---|---|---|---|
| none | +1.97 | +2.42 | +1.52 | +1.1, +2.0, +2.9 | +0.22 (+0.12 to +0.33) |
| for the angle and the volume that dropangle measured on each drop | −0.39 | −0.06 | −0.72 | −0.4, −0.5, −0.3 | +0.02 (−0.07 to +0.11) |
| control: for 72° and the nominal volume, on every drop | −0.25 | +0.20 | −0.70 | −0.4, −0.3, −0.1 | +0.04 (−0.07 to +0.15) |

In the second row, the angle that dropangle measured is on both sides: it is part of the difference and of the
prediction that is meant to explain it. An error of that angle moves both, and can make them look related without a
cause. The control does not have this flaw, because nothing that dropangle measured on a drop enters its prediction. It
gives no true angle either, and anything else that grows with the volume would look the same.

What stays open:

- The control leaves +0.04° per µL. That is not significant, but the interval reaches up to two thirds of the
  growth, so it does not show that nothing is left.
- After the control, the two materials still differ by 0.9°. Gravity does not explain that.
- The gravity that the outlines ask for is higher than 9.81, and its interval does not contain that value. So the
  outlines or the volumes hold some other error. The larger drops on the aluminium alloy are flatter than water drops
  of their volume should be: with gravity taken from their outlines they read about 1° higher. They were built up from
  two or three smaller drops, and may not be round seen from above.
- Drops that are not round, the way dropangle treats the outline near the foot, where a person places a tangent, and an
  error of the substrate line that grows with the drop may all contribute. The photographs cannot tell these apart.

dropangle keeps the Young-Laplace fit, because it contains gravity and is closer than a circle on the synthetic images,
whose angles are known. No correction towards the manual angles is applied. To compare with angles that were measured
with circles or by hand, use `--method circle`. `python benchmark/gravity_study.py` prints the numbers of this section.

## Comparison with other programs

Programs that are free to use, run without clicking and have a licence that allows it were run on the same images, with
their default settings or those their authors recommend. "Line given" means that the program was told the exact substrate
line, which dropangle has to find; eight SOREC images have no known line.

Programs fail on different images. So each one is compared with dropangle on the images and sides that both measured:
the first number is the program's, the second that of dropangle, `auto` with nothing given. "Tried" is how many images
the program was given, "measured" how many of them it gave an angle for. **SOREC**, 290 synthetic images, in degrees:

| program | tried | measured | by both | average error | median error | images over 10° off |
|---|---|---|---|---|---|---|
| LibreDrop 0.2.26, Young-Laplace, nothing given | 290 | 245 | 245 | 0.68 / 0.57 | 0.17 / 0.19 | 2 / 4 |
| OpenDrop 61b227b, line given | 282 | 282 | 282 | 1.56 / 0.61 | 0.87 / 0.20 | 6 / 4 |
| SOREC v2.2, as published by its authors | 290 | 290 | 290 | 1.93 / 0.62 | 1.06 / 0.21 | 3 / 4 |
| OpenDrop-ML 436d9d2, neural network | 40 | 35 | 35 | 1.62 / 0.69 | 1.01 / 0.14 | 0 / 1 |
| ContactAngle.py cb7511e, ellipse, nothing given | 290 | 290 | 290 | 4.87 / 0.62 | 0.75 / 0.21 | 49 / 4 |
| CASTA 956158c, nothing given | 290 | 259 | 259 | 10.30 / 0.62 | 0.26 / 0.20 | 53 / 4 |
| A quadratic at the contact point, line given | 282 | 237 | 237 | 0.87 / 0.35 | 0.48 / 0.16 | 1 / 1 |
| An ellipse, line given | 282 | 280 | 280 | 5.10 / 0.55 | 0.68 / 0.20 | 46 / 3 |

**Alkhalid**, 100 synthetic images:

| program | tried | measured | by both | average error | median error | images over 10° off |
|---|---|---|---|---|---|---|
| LibreDrop 0.2.26, Young-Laplace, nothing given | 100 | 93 | 93 | 1.23 / 0.24 | 0.12 / 0.15 | 3 / 0 |
| OpenDrop 61b227b, line given | 100 | 100 | 99 | 1.11 / 0.24 | 0.49 / 0.16 | 1 / 0 |
| OpenDrop-ML 436d9d2, neural network | 40 | 40 | 40 | 1.78 / 0.22 | 1.12 / 0.16 | 1 / 0 |
| ContactAngle.py cb7511e, ellipse, nothing given | 100 | 98 | 97 | 3.94 / 0.24 | 0.57 / 0.15 | 7 / 0 |
| CASTA 956158c, nothing given | 100 | 65 | 64 | 9.92 / 0.26 | 0.25 / 0.15 | 17 / 0 |
| A quadratic at the contact point, line given | 100 | 87 | 87 | 0.44 / 0.22 | 0.31 / 0.14 | 0 / 0 |
| An ellipse, line given | 100 | 99 | 99 | 2.00 / 0.24 | 0.64 / 0.16 | 3 / 0 |

dropangle measured all 290 images of SOREC and 99 of Alkhalid. The last two rows are plain least-squares fits written for
this comparison.

On photographs nobody knows the exact angle. These are average differences to the reference of each set, in degrees. A
smaller number means closer to that reference, not closer to the truth. Where a program was given a crop or a line, these
come from dropangle's own measurement. That helps the program, and leaves out the photographs where dropangle found no
line:

| photographs, reference | program | tried | measured | by both | average difference |
|---|---|---|---|---|---|
| This repository, ImageJ | LibreDrop, Young-Laplace, on a crop | 42 | 42 | 42 | 2.6 / 2.3 |
| This repository, ImageJ | OpenDrop, given dropangle's line, raised by 1 % of the base width | 42 | 42 | 42 | 3.4 / 2.3 |
| This repository, ImageJ | ContactAngle.py, ellipse, on a crop | 42 | 42 | 42 | 1.8 / 2.3 |
| This repository, ImageJ | CASTA, nothing given | 42 | 42 | 42 | 1.7 / 2.3 |
| Haze, ImageJ ellipse | LibreDrop, Young-Laplace, on a crop | 191 | 178 | 178 | 4.2 / 4.6 |
| Haze, ImageJ ellipse | OpenDrop, given dropangle's line, raised by 1 % of the base width | 192 | 192 | 192 | 3.6 / 4.8 |
| Haze, ImageJ ellipse | ContactAngle.py, ellipse, on a crop | 191 | 179 | 179 | 3.3 / 4.6 |
| Haze, ImageJ ellipse | CASTA, nothing given | 267 | 222 | 181 | 4.3 / 4.6 |
| Paired, SmartDrop | LibreDrop, Young-Laplace, on a crop | 69 | 21 | 21 | 14.4 / 12.0 |
| Paired, SmartDrop | OpenDrop, given dropangle's line, raised by 1 % of the base width | 69 | 69 | 69 | 14.1 / 12.4 |
| Paired, SmartDrop | ContactAngle.py, ellipse, on a crop | 69 | 66 | 66 | 22.0 / 11.9 |
| Paired, SmartDrop | CASTA, nothing given | 80 | 65 | 58 | 18.1 / 11.1 |
| Paired, SmartDrop | SOREC v2.2, as published | 80 | 80 | 69 | 5.1 / 12.4 |
| POM/PTFE, goniometer | LibreDrop, Young-Laplace, on a crop | 91 | 77 | 77 | 6.1 / 5.2 |
| POM/PTFE, goniometer | OpenDrop, given dropangle's line, raised by 1 % of the base width | 91 | 91 | 91 | 4.0 / 5.2 |
| POM/PTFE, goniometer | ContactAngle.py, ellipse, on a crop | 91 | 91 | 91 | 4.1 / 5.2 |
| POM/PTFE, goniometer | CASTA, nothing given | 96 | 95 | 91 | 7.5 / 5.2 |
| POM/PTFE, goniometer | SOREC v2.2, as published | 96 | 96 | 92 | 7.0 / 5.2 |

- **Where dropangle does better:** on the synthetic images its average error is smaller than that of every other program
  on the same images, although on SOREC the difference to LibreDrop is within chance (95 % interval from 0.09° in favour
  of LibreDrop to 0.33° in favour of dropangle). It measures almost every clean image and needs nothing but the photo. All
  four of its results that are more than 10° off carry a warning. OpenDrop, OpenDrop-ML and ContactAngle.py have no
  warnings; LibreDrop warned on 307 of the 338 synthetic images that it measured.
- **Where it does not:** LibreDrop's median error on the same images is smaller, 0.17 against 0.19° on SOREC and 0.12
  against 0.15° on Alkhalid. On the SOREC images, LibreDrop has two results over 10° off and SOREC's own program three,
  where dropangle has four. SOREC is far better on the Paired photographs, where a bright band hides the foot of the drop;
  they are the set it was developed on. The ellipse of ContactAngle.py, which leaves out gravity, lies closer to ImageJ
  and to the goniometer than `auto` does. dropangle's own `circle` does so on the photographs of this repository and on
  POM/PTFE, but not on Haze (5.8 against 4.9°).
- **What the photographs cannot say:** which program is right. On the 42 photographs of this repository, dropangle,
  CASTA and LibreDrop differ from each other by 3.4° (median of the range), more than the uncertainty that dropangle
  states. They differ most where the foot is a large part of the drop's height, as on the smaller drops. This suggests
  that the way the foot is treated decides several degrees.

`benchmark/comparison_paired.csv` has these numbers for all programs and fits that were run, with the bias and the interval
of the difference. `benchmark/comparison.csv` has the averages over everything that each program measured, with their
intervals. Do not compare two rows of that file, because their images differ. `benchmark/compare_programs.py` makes the
pairs from the results for each image, which are not in this repository, and prints the tables above. dropangle 1.0.0 was
used. With `auto`, 1.1.0 gives the same angles within 0.04°, except on one photograph of quartz, on which both versions
are far off and which moves 5° further from ImageJ. Not compared: the ImageJ plugins DropSnake, LB-ADSA and Contact
Angle, and Dropen, which need mouse clicks; DropPy, which could not be made to run; commercial programs; and programs
without a licence.

## How far to trust the uncertainty

The uncertainty says how much the angle moves when the fit window and the substrate line move a little and,
without a scale, how well the outline fixes the effect of gravity. It is not a confidence interval.

On the synthetic images, 770 of 778 sides (99 %) lie within twice their uncertainty of the exact angle, and 725 of
the 730 without a warning. That is for `auto`. For `circle` it is 395 of 778 (51 %), because its uncertainty leaves
out the bias by gravity. On the [images it was not developed on](#images-it-was-not-developed-on) it is 85 %, and it
was 80 % at first look.

**On photographs the uncertainty is often smaller than the difference to another program.** Of the 147 Haze
photographs measured without a warning, 70 lie within twice the uncertainty of ImageJ's angle. On POM and
PTFE it is 6 of 34. (The uncertainty here is the larger one of the two sides.) That does not show how large
dropangle's error is, because the other program's error, and any constant difference between the two methods, are in
the numbers too. Three tests on photographs do without another program:

| test | what differs | within 1x | within 2x |
|---|---|---|---|
| 95 pairs of photographs of the same drop, taken one after the other (Haze), after taking out how much the angle falls from one shot to the next (0.7°, median) | noise, focus, light | 85 % | 94 % |
| the same photograph with and without its scale (48 of this repository), against the part of the uncertainty that gravity adds | only the estimate of gravity | 61 % | 86 % |
| the 42 manual angles, raised by the error of a circle, which [assumes](#how-auto-differs-from-the-angles-drawn-by-hand) that they lack it | the hand of the person, too | 48 % | 88 % |

For comparison, a standard deviation would cover 68 and 95 %. So the uncertainty describes the scatter of repeated
measurements well. The part for gravity has the right size on average (1.14° stated, 1.05° found) but is too small on
some photographs. In version 1.0.0 it was 1.6 times too small; 1.1.0 adds the disagreement between the two sides of the
drop.

What it does not contain are errors that shift every angle the same way: a camera that looks down, a wrong
liquid, a substrate edge that looks sharp in the wrong place, or an outline that the camera's
gamma curve moves. [Method](method.md#the-uncertainty) lists them with their size. They are left out on purpose. Making the
uncertainty larger until it covers the differences to other programs would hide them, not measure them.

`benchmark/public/calibration.py` prints the errors and the coverage by stated uncertainty, angle, drop size and
quality of the outline.

So do not call two surfaces different because their uncertainties do not overlap. Measure several drops on
each and compare the spread.

## Hard images

`benchmark/stress.py` draws drops with exactly known angles, from 10 to 172° and 1 to 20 µL, under conditions that make
them hard to measure: 36 kinds of trouble, each from mild to extreme. The shares below compare conditions and
versions. **They are not what to expect in a laboratory**, because the images were chosen to be hard. The set used here,
`release`, was drawn for the first time when version 1.1.0 was finished, and nothing was changed after it. No scale was
given.

| images | drawn | refused | median error | average error | more than 5° off | of these without a warning | in 1.0.0 |
|---|---|---|---|---|---|---|---|
| clean | 132 | 1 | 0.1 | 0.4 | 1 | 0 | 0 |
| noise, defocus, motion blur, JPEG, low contrast | 297 | 19 | 0.1 | 0.8 | 12 | 0 | 0 |
| uneven light, overexposure, gamma | 209 | 39 | 0.4 | 2.5 | 12 | 4 | 4 |
| tilted substrate, needle, translucent drop, very large photo | 186 | 12 | 0.1 | 0.4 | 0 | 0 | 0 |
| small drop, 22 to 120 px wide | 55 | 18 | 0.2 | 0.9 | 2 | 0 | 0 |
| reflecting substrate | 99 | 12 | 0.1 | 0.5 | 1 | 1 | 1 |
| glare or a bright band at the foot | 165 | 114 | 0.8 | 14.9 | 16 | 0 | 0 |
| blurred, rough or curved substrate edge | 176 | 42 | 1.0 | 2.3 | 27 | 0 | 0 |
| dust, or another drop close by | 154 | 53 | 0.3 | 1.4 | 10 | 0 | 0 |
| dim band above the substrate | 55 | 1 | 5.6 | 9.4 | 29 | 4 | 4 |
| left and right angle differ | 44 | 2 | 1.6 | 5.9 | 17 | 0 | 0 |
| drop not round seen from above | 66 | 7 | 1.0 | 4.4 | 14 | 0 | 5 |
| foot hidden behind the front edge of the substrate | 55 | 1 | 6.4 | 13.2 | 30 | 30 | 30 |
| camera looks down, dark substrate | 55 | 10 | 14.6 | 22.3 | 36 | 11 | 36 |
| camera looks down, reflecting substrate | 55 | 10 | 10.1 | 21.2 | 28 | 22 | 22 |
| camera looks down, far edge out of focus | 44 | 8 | 6.4 | 12.8 | 23 | 3 | 4 |
| a little of everything | 132 | 10 | 2.1 | 3.9 | 36 | 4 | 10 |
| all | 1979 | 359 | 0.4 | 4.1 | 294 | 79 | 116 |
| all except the camera and the hidden foot | 1770 | 330 | 0.3 | 2.4 | 177 | 13 | 24 |

- **Refused** means that dropangle gives a reason instead of an angle. Where glare hides the foot of the drop, that is what
  happens to most images.
- Of all images measured, 4.9 % are more than 5° off without a warning (95 % interval 3.9 to 6.0 %), in version 1.0.0
  7.2 %. Without the four rows where the camera looks down or the foot is hidden it is 0.9 % (0.5 to 1.5 %), before
  1.7 %.
- **Where the foot of the drop is hidden behind the front edge of the substrate, nothing in the image shows it.** The
  only sign is the volume: [check it](guide.md#check-a-batch).
- **The price of the warnings:** 16 % of the images that are right within 2° carry one, 15 % in version 1.0.0. More
  than half of them say that the uncertainty is above 4°, a third that the substrate edge is not straight. About half
  of the new ones are at angles near 170° and above, where a line 1 px lower already misses the drop.

## What the warnings miss

Of the 833 images, dropangle measured 746. Thirteen photographs differ from the reference named above by more than 10°
and carry no warning: 7 of Haze, 1 of Paired and 5 of POM/PTFE. For ten of them another reading is within 10°: ImageJ's circle fit, or the range of the 12 goniometer drops. Three are more than 10° outside every
reading:

- A Paired photograph (case 73). dropangle reads 136° where SmartDrop reads 155°. The foot of the drop runs
  into a bright band and has almost no contrast there. **dropangle is wrong here and does not notice.**
- A Haze photograph (`water-2-1.bmp`), 66° against 46°. The width and height of the drop in the picture give
  65°, so the reference probably belongs to another photograph.
- A translucent drop of 1-bromonaphthalene on PTFE, 84° against 68°, the mean of 12 drops that are not
  linked to the photographs. Which is right is not known.

`tests/test_public_benchmark.py` lists the three and fails on any new one.

## Known weak spots

### A camera that looks down

dropangle assumes that the camera is level with the substrate. When the camera looks down, it takes the far edge of
the substrate for the contact line, and most angles read low. This is the error on twelve synthetic SOREC images, in
degrees:

| camera tilt | 50° drop | 90° drop | 120° drop | 150° drop |
|---|---|---|---|---|
| 2° | -6.5 | -7.2 | +2.1 | -1.5 |
| 4° | -13.9 | -14.6 | -17.7 | -17.4 |
| 6° | -22.3 | -22.0 | -25.8 | -28.9 |

Eight of them state an uncertainty below 1°. All twelve carry a warning since version 1.1.0; four did before. The
new one, `edge_below_baseline`, needs to see the front of the drop's base. Where the drop and the substrate are
equally dark, or the substrate reflects like a mirror, it often does not come: see [hard images](#hard-images). If
you can see the top of the substrate behind the drop, the camera is too high.

### Drops that are not round seen from above

The fits assume a drop that is round seen from above. On 30 synthetic images of drops with an elliptical
outline, three failed and six were more than 10° off, by up to 31°. All six carry a warning. Those without a
warning were up to 3.5° off. Drops on a tilted stage are not supported.

### Glare, bands and translucent drops

Where a bright or dark band hides the foot of the drop, or light passes through the drop, dropangle can put
the substrate line in the wrong place. The Paired photographs show how far off the angle can then be. Most
such results carry a warning. [Draw the line yourself](guide.md#draw-the-substrate-line-yourself) on these
photos.

### Dark reflections

A reflection as dark as the drop, hanging below it, looks like a part of it. dropangle finds the contact line by the
corner between the two. With less than about 10 px of reflection the corner is not found, and near 90° there is hardly
any: the drop and its reflection have the outline of one larger drop. In a sharp image that is so from about 84 to 96°,
in a blurred one from about 78 to 98°. The angle then reads too high, often without a warning, and the error grows with
the depth of the reflection. At 90° it is close to asin(d / r), for a reflection d pixels deep under a drop with a radius
of r pixels: 6° for 29 px under a radius of 300 px, 11° under 150 px, and 21° under 82 px. Turn the substrate or the
light until the reflection is brighter than the drop, or [draw the line](guide.md#draw-the-substrate-line-yourself).

### Angles above 120°

On clean synthetic images the error stays small, 0.7° between 120 and 150° and 1.4° above. But the angle
depends more on the substrate line here, so glare does more harm. A circle fit is 10° low or more.

### The wrong liquid

With a volume, a scale or a needle width, dropangle uses the density and surface tension of the liquid you
name, or of water. A wrong name gives a wrong angle: one water drop of 8 µL reads 77.5° as water and 87.2° as
diiodomethane. A wrong volume matters less: with half the volume the same drop reads 76.6°, and with twice the
volume 79.1°.

The warning `poor_fit` comes when the shape does not belong to the liquid and the size given. This is how often it, or
another warning, came on the 48 photographs of water drops. Ten carry one with the right values:

| given | average change of the angle | with a warning |
|---|---|---|
| diiodomethane | +8.9° | 45 of 48 |
| hexadecane | +2.5° | 18 of 48 |
| ethylene glycol | +1.7° | 11 of 48 |
| formamide | +1.0° | 9 of 48 |
| four times the volume | +3.6° | 26 of 48 |
| a quarter of the volume | -1.5° | 18 of 48 |

On small drops it does not help: 24 photographs of 2 µL drops of diiodomethane, measured as water, change by −3.5° on
average, and none gets a warning that it did not have.

### A substrate line drawn by hand

dropangle checks a line you give against the substrate edge it sees beside the drop. Where it finds no edge,
nothing checks the line, and the angle follows any mistake in it. With Cellamount's lines that was so for 11
of the 80 Paired photographs, and 7 of these gave no warning.

### Several drops in one photo

Drops from this repository's photographs were set side by side in twos and threes, with 140 px between the
contact points of neighbours. All 96 were measured, within 0.09° of the same drop alone. Closer drops can be
several degrees off; they carry a warning.

In the 46 Haze photographs with several drops, `--all-drops` finds 103 drops and measures 77. Of the other 26,
7 are cut by the frame, 4 touch a neighbour, 3 have no room beside them and 12 fail like the single drops on
quartz and mica.

## Repeat the tests

In a clone of the repository:

```console
$ python benchmark/run_benchmark.py
$ python benchmark/public/fetch.py
$ python benchmark/public/run.py --method auto circle young-laplace --scale both
$ python benchmark/public/calibration.py
$ python benchmark/gravity_study.py
$ python benchmark/compare_programs.py
$ python benchmark/stress.py
$ python -m pytest
```

The first command needs only the repository, as do `gravity_study.py` and `stress.py`, which take about 1 and 10 minutes.
`compare_programs.py` prints the comparison with other programs from the saved averages. `fetch.py` downloads the SOREC,
Alkhalid and Haze datasets (320 MB) and checks every file. You have to download the other two by hand; the
[benchmark page](../benchmark/public/README.md#fetch-and-run) says how. The test suite checks the numbers of
the public datasets only where you have downloaded them. The automatic tests on GitHub do not have them: they
check the 48 photographs and synthetic drops.
