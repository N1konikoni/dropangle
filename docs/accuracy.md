# Accuracy

- [What was tested](#what-was-tested)
- [Synthetic images with exact angles](#synthetic-images-with-exact-angles)
- [Photographs](#photographs)
- [How far to trust the uncertainty](#how-far-to-trust-the-uncertainty)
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

The error grows with the angle. On SOREC:

| exact angle | images | `auto`, average error | `auto`, largest error | `circle`, average error | `circle`, bias |
|---|---|---|---|---|---|
| below 30° | 22 | 0.45 | 1.2 | 0.21 | +0.2 |
| 30 to 60° | 54 | 0.42 | 8.4 | 0.62 | -0.5 |
| 60 to 90° | 53 | 0.33 | 10.1 | 1.99 | -2.0 |
| 90 to 120° | 54 | 0.38 | 10.9 | 4.76 | -4.8 |
| 120 to 150° | 57 | 0.66 | 12.6 | 10.41 | -10.4 |
| 150° and more | 50 | 1.43 | 20.9 | 22.56 | -22.5 |

Four of the 290 images are more than 10° off with `auto`: two with a dark band at the substrate, one with
strong blur and one drop above 150°. All four carry a warning. The circle reads low because gravity
flattens the drop. Many SOREC drops are large, so the bias is larger here than on small water drops.

## Photographs

The mean angle of each drop, in degrees:

| photographs | compared with | measured | average difference | bias | the references among themselves |
|---|---|---|---|---|---|
| Haze: water and diiodomethane on haze films, mica and quartz | ImageJ, ellipse fit | 196 of 267 | 5.3 | +5.1 | ImageJ circle against ellipse: 1.8 |
| POM/PTFE: four liquids | a goniometer, mean of 12 drops | 92 of 96 | 5.2 | +3.5 | each drop against the mean: 2.2 |
| Paired: water, mostly 90 to 180° | SmartDrop | 69 of 80 | 12.5 | -10.2 | Cellamount against SmartDrop: 3.9 |

**Haze.** Of the 71 failures, 46 photographs show several drops, which need
[`--all-drops`](guide.md#several-drops-in-one-photo), and in 17 the drop is cut by the frame or joined to
one that is. On the haze films, dropangle reads higher than ImageJ, by 6° with diiodomethane and by 3° with
water. Five photographs of quartz, taken looking down on the substrate, are far off: by 29° on average with
diiodomethane and 50° with water. All five carry a warning.

**POM/PTFE.** dropangle reads 6° higher than the goniometer on diiodomethane, the densest liquid here, and
from 0 to 7° higher on the others. On diiodomethane, dropangle's circle fit reads 3 to 4° lower than
`auto`. So about half of the gap is the effect of gravity, which circle fits leave out. The rest is not
explained. The dataset does not say which photograph belongs to which goniometer reading.

**Paired.** The foot of the drop lies in a bright band, where dropangle finds the substrate line less well
than the two commercial programs. It measured 59 drops above 120°. Of these, 57 read low, by 12° on average
over the 59, and 56 carry a warning. With Cellamount's substrate line given as `--baseline`, dropangle
measures all 80 photographs and the average difference to SmartDrop falls from 12.5 to 6.4°.

**The 48 photographs in this repository.** These are water drops of 4, 8 and 12 µL on an aluminium alloy
and on CFRP. For 42 of them there are angles drawn by hand in ImageJ, from 59 to 79°. The `circle` method
differs from these by 0.82° on average and by 2.0° at most. Its fit window was chosen on the same
photographs; tested on drops that were left out of the choice, the difference is 0.85°. `auto` differs by
1.9° on average with the volume given and by 2.3° without, almost all of it on the high side. The angles were
drawn with circle fits, which leave out gravity, so part of this difference is their error.

## How far to trust the uncertainty

The uncertainty says how much the angle moves when the fit window and the substrate line move a little and,
without a scale, how well the outline fixes the effect of gravity. It is not a confidence interval.

On the synthetic images, 770 of 778 sides (99 %) lie within twice their uncertainty of the exact angle. That
is for `auto`. For `circle` it is 395 of 778 (51 %), because its uncertainty leaves out the bias by gravity.

**On photographs the uncertainty is often smaller than the difference to another program.** Of the 148 Haze
photographs measured without a warning, 71 lie within twice the uncertainty of ImageJ's angle. On POM and
PTFE it is 6 of 34. (The uncertainty here is the larger one of the two sides.) Part of the difference is the
other program's error. The rest is error that the uncertainty does not contain, because it shifts every angle
the same way: a camera that looks down, a wrong liquid, or a substrate edge that looks sharp in the wrong
place.

So do not call two surfaces different because their uncertainties do not overlap. Measure several drops on
each and compare the spread.

## What the warnings miss

Of the 833 images, dropangle measured 746. Three of them differ from the reference by more than 10° and
carry no warning:

- A Paired photograph (case 73). dropangle reads 136° where SmartDrop reads 155°. The foot of the drop runs
  into a bright band and has almost no contrast there. **dropangle is wrong here and does not notice.**
- A Haze photograph (`water-2-1.bmp`), 66° against 46°. The width and height of the drop in the picture give
  65°, so the reference probably belongs to another photograph.
- A translucent drop of 1-bromonaphthalene on PTFE, 84° against 68°, the mean of 12 drops that are not
  linked to the photographs. Which is right is not known.

`tests/test_public_benchmark.py` lists the three and fails on any new one.

## Known weak spots

### A camera that looks down

dropangle assumes that the camera is level with the substrate. When the camera looks down, most angles read
low. This is the error on twelve synthetic SOREC images, in degrees. An asterisk marks the four that carry a
warning:

| camera tilt | 50° drop | 90° drop | 120° drop | 150° drop |
|---|---|---|---|---|
| 2° | -6.5 | -7.2 | +2.1* | -1.5* |
| 4° | -13.9 | -14.6 | -17.7 | -17.4* |
| 6° | -22.3 | -22.0 | -25.8 | -28.9* |

The other eight state an uncertainty below 1°. If you can see the top of the substrate behind the drop, the
camera is too high.

### Drops that are not round seen from above

The fits assume a drop that is round seen from above. On 30 synthetic images of drops with an elliptical
outline, three failed and six were more than 10° off, by up to 31°. All six carry a warning. Those without a
warning were up to 5° off. Drops on a tilted stage are not supported.

### Glare, bands and translucent drops

Where a bright or dark band hides the foot of the drop, or light passes through the drop, dropangle can put
the substrate line in the wrong place. The Paired photographs show how far off the angle can then be. Most
such results carry a warning. [Draw the line yourself](guide.md#draw-the-substrate-line-yourself) on these
photos.

### Angles above 120°

On clean synthetic images the error stays small, 0.7° between 120 and 150° and 1.4° above. But the angle
depends more on the substrate line here, so glare does more harm. A circle fit is 10° low or more.

### The wrong liquid

With a volume, a scale or a needle width, dropangle uses the density and surface tension of the liquid you
name, or of water. A wrong name gives a wrong angle **without a warning**. One water drop of 8 µL reads 77.5°
as water and 87.2° as diiodomethane. A wrong volume matters less: with half the volume the same drop reads
76.6°, and with twice the volume 79.1°.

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
$ python -m pytest
```

The first command needs only the repository. `fetch.py` downloads the SOREC, Alkhalid and Haze datasets
(320 MB) and checks every file. You have to download the other two by hand; the
[benchmark page](../benchmark/public/README.md#fetch-and-run) says how. The test suite checks the numbers of
the public datasets only where you have downloaded them. The automatic tests on GitHub do not have them: they
check the 48 photographs and synthetic drops.
