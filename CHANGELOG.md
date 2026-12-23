# Changelog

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
