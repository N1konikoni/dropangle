# Public datasets

Besides the 48 images in `benchmark/`, dropangle is checked on five public datasets. The
synthetic ones have exact angles, so the numbers are errors. The photographs only come with
other programs' angles, so the numbers there are agreement, and they include those programs'
own errors.

| key | what | used | reference | licence |
|---|---|---|---|---|
| sorec | synthetic grey images, 20-170 deg, dark and mirror substrates, Bond 0.1-1.5, plus a challenge set (uneven light, blur, a dark band, camera tilt) | 332 images | exact angle | CC BY 4.0 |
| alkhalid | synthetic 640 x 480 images, 20-160 deg, needle above some drops, reflections, substrate tilt; the record's 100-image sample | 100 images | exact angle per side, px/mm, volume | CC BY 4.0 |
| haze | Rame-Hart goniometer photographs of water and diiodomethane on haze films, mica and quartz | 267 images | ImageJ contact angle plugin, ellipse and circle fits | MIT |
| paired | SmartDrop photographs of water drops, mostly 90-180 deg | 80 images | SmartDrop and Cellamount scope PC v1.2.1 | CC BY 4.0 |
| pompffe | photographs of 2 uL drops of water, formamide, diiodomethane and 1-bromonaphthalene on POM and PTFE, 12 per pair | 96 images | laboratory goniometer | CC BY 4.0 |

Things to know about the references:

- haze. The sheets list angles by drop and shot number, not by file. Row (drop d, shot i) is
  matched to the file `<liquid>_<d>-<i>`. 267 of the 307 rows find a file this way; 5 of the
  277 images have no shot number. The two ImageJ fits of the same image differ by 1.8 deg on
  average (context table).
- paired. The two programs agree within a few degrees below 150 deg and differ by 17 deg on
  average at 170 deg and above. A gross error counts only when dropangle is more than 10 deg
  outside both.
- pompffe. The spreadsheet gives twelve values per liquid and substrate without naming the
  image. Taking row k as image (k), the correlation with dropangle within a group ranges from
  -0.4 to +0.6 and is significant (p < 0.05) in 3 of the 8 groups, too weak to rely on. Each
  image is therefore compared with the mean of its twelve, and the spread of the twelve is
  given as context.
- alkhalid. The sample does not label the needle. `datasets.toml` lists the 25 images with a
  needle above the drop, found from the image and checked by eye; none touches the drop.
- Out of scope, reported apart: SOREC's camera inclination of 2, 4 and 6 deg (dropangle
  assumes a horizontal view) and its elliptical outlines (not a drop shape).

Not included: the OpenDrop-ML synthetic set (https://github.com/DanielGShaw/opendrop_ml,
`paper_results/data/synthetic`), which is GPL-3.0 and so is not redistributed or fetched here. It was
kept apart to test version 1.1.0 on images that dropangle had not been developed on
([results](../../docs/accuracy.md#images-it-was-not-developed-on)).

## Fetch and run

```
python benchmark/public/fetch.py                 # sorec, alkhalid, haze from Zenodo (320 MB)
python benchmark/public/fetch.py --from-zip FILE # paired, pompffe: Mendeley blocks scripts;
                                                 # use "Download All" on the record page
python benchmark/public/run.py --method auto circle young-laplace --scale both
python benchmark/public/calibration.py           # errors and coverage of the uncertainty, with intervals
python -m pytest -s tests/test_public_benchmark.py
```

`fetch.py` checks every file against the SHA-256 in `benchmark/public/datasets.toml` and
unpacks only images, tables and text into `benchmark/public/data/` (not in git). `run.py`
prints the tables below and more (per category, per angle range, per flag, and the context of
other tools), and writes per-image CSVs to `benchmark/public/results/`. The test runs only
where the data has been fetched.

## Results

Images in scope only. `auto` and `young-laplace` use the dataset's pixel scale where it gives one
(alkhalid) or the drop volume (pompffe, nominal 2 uL); `-noscale` rows run without. Synthetic rows
give the error of each side against the exact angle; photograph rows give dropangle's mean angle
minus the reference. "warned" counts images with a warning flag (every flag except
`dropangle.types.INFORMATIONAL_FLAGS`). "silent >10" counts images more than 10 deg off (outside
all references, for photographs) with no warning.

| dataset | method | reference | images | failed | warned | MAE | mean diff | 95% limits | max | silent >10 |
|---|---|---|---|---|---|---|---|---|---|---|
| sorec | auto | exact angle | 290 | 0 | 23 | 0.62 | -0.01 | -3.4 to 3.3 | 20.89 | 0 |
| sorec | circle | exact angle | 290 | 0 | 123 | 7.32 | -7.26 | -27.7 to 13.1 | 46.16 | 0 |
| alkhalid | auto | exact angle | 100 | 1 | 1 | 0.20 | -0.05 | -1.0 to 0.9 | 5.73 | 0 |
| alkhalid | auto-noscale | exact angle | 100 | 1 | 1 | 0.24 | 0.11 | -0.9 to 1.1 | 6.23 | 0 |
| alkhalid | circle | exact angle | 100 | 1 | 26 | 3.03 | -2.93 | -10.8 to 4.9 | 21.57 | 0 |
| alkhalid | circle-noscale | exact angle | 100 | 1 | 26 | 3.03 | -2.93 | -10.8 to 4.9 | 21.57 | 0 |
| alkhalid | young-laplace | exact angle | 100 | 1 | 1 | 0.20 | -0.05 | -1.0 to 0.9 | 5.73 | 0 |
| haze | auto | ImageJ ellipse | 267 | 71 | 49 | 5.30 | 5.14 | -10.8 to 21.0 | 81.46 | 1 |
| haze | circle | ImageJ ellipse | 267 | 72 | 69 | 5.27 | 4.86 | -17.2 to 26.9 | 94.26 | 1 |
| paired | auto | SmartDrop | 80 | 11 | 66 | 12.45 | -10.15 | -34.6 to 14.3 | 56.70 | 1 |
| paired | circle | SmartDrop | 80 | 12 | 67 | 18.79 | -18.53 | -38.9 to 1.8 | 45.55 | 0 |
| pompffe | auto | goniometer, mean of 12 drops | 96 | 4 | 58 | 5.22 | 3.53 | -7.1 to 14.2 | 15.99 | 1 |
| pompffe | auto-noscale | goniometer, mean of 12 drops | 96 | 4 | 57 | 5.19 | 3.40 | -7.7 to 14.5 | 19.29 | 1 |
| pompffe | circle | goniometer, mean of 12 drops | 96 | 4 | 68 | 3.91 | 1.75 | -7.6 to 11.1 | 16.10 | 0 |
| pompffe | circle-noscale | goniometer, mean of 12 drops | 96 | 4 | 68 | 3.91 | 1.75 | -7.6 to 11.1 | 16.10 | 0 |
| pompffe | young-laplace | goniometer, mean of 12 drops | 96 | 4 | 58 | 5.22 | 3.53 | -7.1 to 14.2 | 15.99 | 1 |

The references and another tool on the same images, for comparison:

| dataset | category | comparison | n | mean diff | SD | 95% limits | MAE | max |
|---|---|---|---|---|---|---|---|---|
| sorec | all in scope | SOREC analyzer v2.2 (auto) minus exact | 580 | 1.75 | 2.70 | -3.5 to 7.0 | 1.93 | 25.00 |
| haze | all in scope | ImageJ circle minus ImageJ ellipse | 267 | 0.81 | 2.15 | -3.4 to 5.0 | 1.79 | 9.05 |
| paired | all in scope | Cellamount scope PC minus SmartDrop | 80 | -3.35 | 4.93 | -13.0 to 6.3 | 3.88 | 22.09 |
| pompffe | all in scope | goniometer drops minus their mean | 96 | -0.00 | 2.73 | -5.4 to 5.4 | 2.20 | 9.18 |

The SOREC row is SOREC's own analyzer, version 2.2, from the results shipped with the dataset.

The silent errors left in scope are three images, each listed with its reason in
`KNOWN_SILENT` in `tests/test_public_benchmark.py`: a Haze image whose reference does not fit the
drop's own width and height, a Paired drop whose foot runs into a glow band at about 5 % contrast,
and a translucent drop on PTFE. The test fails on any new one.

## Surface free energy

`python benchmark/public/surface_energy.py`, after `run.py pompffe --method auto circle`, computes the
surface free energy of POM and PTFE from the goniometer's angles and from dropangle's on the same
images, in mJ/m2:

| solid | method | liquids | authors | goniometer | dropangle auto | dropangle circle |
|---|---|---|---|---|---|---|
| POM | OWRK | water, diiodomethane | 43.0 (other drops) | 45.0 +- 0.5 | 42.6 +- 0.9 | 43.3 +- 0.6 |
| POM | Neumann | water | 37.3 | 38.0 +- 0.7 | 38.0 +- 1.3 | 37.3 +- 0.8 |
| POM | Neumann | formamide | 38.0 | 37.6 +- 0.4 | 37.7 +- 0.6 | 38.6 +- 0.9 |
| POM | Neumann | diiodomethane | 40.3 | 41.1 +- 0.3 | 38.5 +- 0.4 | 39.8 +- 0.4 |
| POM | Neumann | 1-bromonaphthalene | 42.2 | 42.2 +- 0.2 | 41.5 +- 0.5 | 41.8 +- 0.4 |
| PTFE | OWRK | water, diiodomethane | 17.9 (other drops) | 17.7 +- 0.2 | 14.4 +- 0.3 | 16.4 +- 0.3 |
| PTFE | Neumann | water | 18.2 | 18.1 +- 0.4 | 15.7 +- 0.7 | 16.5 +- 0.7 |
| PTFE | Neumann | formamide | 20.1 | 20.0 +- 0.5 | 18.9 +- 0.6 | 19.5 +- 0.7 |
| PTFE | Neumann | diiodomethane | 20.4 | 21.2 +- 0.2 | 18.2 +- 0.3 | 20.2 +- 0.3 |
| PTFE | Neumann | 1-bromonaphthalene | 23.3 | 23.6 +- 0.5 | 20.6 +- 1.1 | 21.6 +- 1.0 |

The authors published Neumann values for these drops (Int. J. Adhes. Adhes. 2024, arXiv 2312.02077,
Table A.1, with slightly different surface tensions and form of the equation) and OWRK values for
other drops of the same materials (2018, arXiv 1810.10904). From the goniometer's angles, dropangle
agrees with their Neumann values within 1 mJ/m2.

From its own angles (`auto`) it reads lower on PTFE with every liquid, and on POM with diiodomethane,
because its Young-Laplace angles are higher than the goniometer's there. With OWRK it is 2.4 mJ/m2
below the value from the goniometer's angles on POM and 3.2 below on PTFE, where it is also 3.5 below
the authors' value. With Neumann's equation and diiodomethane it is 2.6 and 3.0 below. These
differences are up to 12 times the stated uncertainty, which covers the spread of the drops only. It
does not cover an error that all the angles of a liquid share.

## Several drops in one image

46 Haze photographs show several drops. `--all-drops` finds 103 drops in them and measures 77; of the
other 26, 7 are cut by the frame, 4 touch a neighbour, 3 have no room beside them and 12 fail like the
single drops on quartz and mica, which are seen from above. The sheets give one row per photograph
without saying which drop it is; where the base width settles it (19 photographs), the mean absolute
difference to ImageJ's ellipse fit is 3.6 degrees.

## Citations

- Omeje, I. S., Alhassan, M. O., Itina, T. E. (2026). Data, synthetic images and analysis
  scripts for "An automated sessile-drop contact angle method and its validation on synthetic
  and experimental images" (version 1.0). Zenodo. https://doi.org/10.5281/zenodo.24686695
- Alkhalid, F. (2026). A Physics-Based Synthetic Dataset of Sessile Drop Images with Exactly
  Known Contact Angles for Deep Learning. Zenodo. https://doi.org/10.5281/zenodo.25303637
- Yu, X. (2021). Data associated with: Haze evolution in temperate exoplanet atmospheres
  through surface energy measurements. Zenodo. https://doi.org/10.5281/zenodo.4695214
- Lee, J.-W. (2026). Paired sessile-drop contact angle measurements and analysis images from
  80 water-droplet photographs (version 1). Mendeley Data. https://doi.org/10.17632/t25zyc857h.1
- Schuster, J. M., Rosenberger, M., Schvezov, C. E. (2023). Contact angles of water, formamide,
  methylene iodine and 1-bromonaphthalene on POM and PTFE (version 1). Mendeley Data.
  https://doi.org/10.17632/8x5xdw5fm3.1
