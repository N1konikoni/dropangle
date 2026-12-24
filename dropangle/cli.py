"""The dropangle command line."""

from __future__ import annotations

import argparse
import contextlib
import itertools
import os
import sys
from collections import Counter
from pathlib import Path
from typing import NoReturn

from . import __version__
from .api import Failure, expand_paths, measure_many, validate_options
from .imageio import SUPPORTED_SUFFIXES, read_gray
from .overrides import Override, check_baseline, check_roi, read_overrides, unmatched_rows
from .pick import add_pick_command, run_pick
from .results import row, warnings, writer
from .sfe import add_sfe_command, run_sfe
from .types import LIQUIDS, METHOD_CHOICES, Liquid, Measurement


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        self.exit(2, f"{self.prog}: error: {message}\n")


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="dropangle", description="Contact angles of sessile drops from side-view images.")
    parser.add_argument("--version", action="version", version=f"dropangle {__version__}")
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")
    p = commands.add_parser("measure", help="measure image files and folders of images",
                            description="Measure the contact angles of each image; folders are expanded to "
                                        "their image files. Angles are printed in degrees.")
    p.add_argument("paths", nargs="+", metavar="PATH", help="image file (PNG, JPEG, BMP, TIFF) or folder")
    p.add_argument("--method", choices=METHOD_CHOICES, default="auto",
                   help="angle method (default: auto, the Young-Laplace fit, with gravity from the pixel scale when "
                        "one of the three options below gives it, else fitted to the drop's shape and flagged "
                        "gravity_unknown)")
    scale = p.add_mutually_exclusive_group()
    scale.add_argument("--scale", type=float, metavar="PX_PER_MM",
                       help="pixel scale; adds base width, height and volume")
    scale.add_argument("--volume-ul", type=float, metavar="UL",
                       help="volume of each drop in microlitres, the same for every image; gives the pixel scale "
                            "(with several drops of different size in an image, give --scale instead)")
    scale.add_argument("--needle-mm", type=float, metavar="MM",
                       help="outer width of the dispensing needle visible above the drop; gives the pixel scale")
    liquid = p.add_mutually_exclusive_group()
    liquid.add_argument("--liquid", choices=sorted(LIQUIDS),
                        help="liquid of the drops, for its density and surface tension at 20 C (default: water); "
                             "they set gravity's effect on the drop shape")
    liquid.add_argument("--density-surface-tension", type=float, nargs=2, metavar=("KG_M3", "MN_M"),
                        help="the liquid's density in kg/m3 and surface tension in mN/m, for any other liquid")
    p.add_argument("--roi", type=int, nargs=4, metavar=("X0", "Y0", "X1", "Y1"),
                   help="measure only this region of every image, in the image's pixels (x1 and y1 exclusive); "
                        "leave 80 px of substrate beside the drop on each side for the baseline fit")
    p.add_argument("--baseline", type=float, nargs=4, metavar=("XA", "YA", "XB", "YB"),
                   help="use the line through these two points, in the image's pixels, as every image's substrate "
                        "line instead of fitting one")
    p.add_argument("--overrides", type=Path, metavar="CSV",
                   help="a region and a baseline per image: a CSV with the columns image, roi_x0, roi_y0, roi_x1, "
                        "roi_y1, baseline_xa, baseline_ya, baseline_xb, baseline_yb (empty cells: not given; image: "
                        "the file name, or the path from the CSV's folder); its values replace --roi and --baseline "
                        "for the images it names")
    p.add_argument("--all-drops", action="store_true",
                   help="measure every drop of each image, left to right, as IMAGE#1, IMAGE#2, ...; drops cut by the "
                        "frame or touching another drop are listed as failed (without it an image with several drops "
                        "fails)")
    p.add_argument("--out", type=Path, metavar="CSV",
                   help="write one row per image (per drop with --all-drops) to this CSV file")
    p.add_argument("--overlays", type=Path, metavar="DIR",
                   help="save an overlay PNG of each measured image (of each drop with --all-drops) in DIR")
    p.add_argument("--quiet", action="store_true", help="print only the images that failed")
    add_pick_command(commands)
    add_sfe_command(commands)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the command line. measure returns 0 when at least one image (or drop) was measured, 1
    when all failed; pick and sfe return what run_pick and run_sfe return, 2 after a one-line message
    for inputs they cannot use. Bad arguments exit with status 2 and a one-line message."""
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command == "pick":
        return run_pick(args)
    if args.command == "sfe":
        return run_sfe(args)
    return _measure(args, parser)


def _measure(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    roi = tuple(args.roi) if args.roi is not None else None
    baseline = (tuple(args.baseline[:2]), tuple(args.baseline[2:])) if args.baseline is not None else None
    try:
        validate_options(args.method, args.scale, args.volume_ul, args.needle_mm)
        check_roi(roi)
        check_baseline(baseline)
    except ValueError as exc:
        parser.error(str(exc))
    if args.density_surface_tension is not None:
        density, tension = args.density_surface_tension
        if not (100 <= density <= 30000 and 1 <= tension <= 1000):
            parser.error(f"--density-surface-tension takes the density in kg/m3 (100 to 30000) and the surface "
                         f"tension in mN/m (1 to 1000), e.g. 998 72.8 for water; got {density:g} {tension:g}")
        liquid = Liquid(f"liquid ({density:g} kg/m3, {tension:g} mN/m)", density, tension * 1e-3)
    else:
        liquid = LIQUIDS[args.liquid or "water"]
    if missing := [p for p in args.paths if not Path(p).exists()]:
        parser.error(f"no such file or folder: {missing[0]}")
    files = expand_paths(args.paths)
    if not files:
        parser.error(f"no images found in {', '.join(args.paths)}")
    overrides = None
    if args.overrides is not None:
        try:
            overrides = read_overrides(args.overrides)
        except OSError as exc:
            parser.error(f"cannot read the overrides file {args.overrides}: {exc.strerror or exc}")
        except ValueError as exc:
            parser.error(str(exc))
    try:
        results = measure_many(files, method=args.method, scale_px_per_mm=args.scale, volume_ul=args.volume_ul,
                               needle_mm=args.needle_mm, liquid=liquid, roi=roi, baseline=baseline,
                               overrides=overrides, all_drops=args.all_drops)
    except ValueError as exc:
        parser.error(str(exc))
    if args.out is not None and args.out.suffix.lower() in SUPPORTED_SUFFIXES:
        parser.error(f"--out must name a CSV file, not an image: {args.out}")
    if args.out is not None and os.path.exists(args.out):
        read = [*files, *([args.overrides] if args.overrides is not None else [])]
        if same := [f for f in read if os.path.samefile(args.out, f)]:
            parser.error(f"--out would overwrite {same[0]}, which this run reads; name another file")
    if args.overlays is not None:
        try:
            args.overlays.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            parser.error(f"cannot create the overlay folder {args.overlays}: {exc.strerror or exc}")
    out = None
    if args.out is not None:
        try:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            out = open(args.out, "w", newline="", encoding="utf-8")
        except OSError as exc:
            parser.error(f"cannot write {args.out}: {exc.strerror or exc}")
    if overrides:
        _note_unmatched(overrides, files, args.overrides)

    names = Counter(f.name for f in files)
    paths = {f.name if names[f.name] == 1 else str(f): f for f in files}
    width = max(5, *(len(name) + (3 if args.all_drops else 0) for name in paths))
    taken = {f.resolve() for f in files}
    measured = failed = 0
    with out or contextlib.nullcontext():
        csv_rows = writer(out) if out else None
        sizes = args.scale is not None or args.volume_ul is not None or args.needle_mm is not None
        if not args.quiet:
            size_head = f"  {'base_mm':>7}  {'height_mm':>9}  {'vol_ul':>7}" if sizes else ""
            print(f"{'image':<{width}}  {'left':>7}  {'right':>7}  {'mean':>7}{size_head}  warnings")
        for result in results:
            if csv_rows is not None:
                csv_rows.writerow(row(result))
                out.flush()
            if isinstance(result, Measurement):
                measured += 1
                if args.overlays is not None:
                    path = paths[result.source if result.drop_index is None else result.source.rsplit("#", 1)[0]]
                    _save_overlay(result, path, args.overlays, taken)
            else:
                failed += 1
            line = _table_line(result, width, sizes)
            if not args.quiet:
                print(line, flush=True)
            elif isinstance(result, Failure):
                print(line, file=sys.stderr)

    if not args.quiet:
        if args.all_drops:
            summary = (f"{measured} of {measured + failed} drops measured in {len(files)} images"
                       + (f", {failed} failed" if failed else ""))
        else:
            summary = f"{measured} of {len(files)} images measured" + (f", {failed} failed" if failed else "")
        summary += f"; angles in degrees, method {args.method}"
        if args.out is not None:
            summary += f"; results in {args.out}"
        if args.overlays is not None:
            summary += f"; overlays in {args.overlays}"
        if measured and args.method == "auto" and args.scale is None and args.volume_ul is None \
                and args.needle_mm is None:
            print("no pixel scale: gravity was fitted to each drop's shape and no sizes are given; "
                  "--scale, --volume-ul or --needle-mm add them")
        print(summary)
    return 0 if measured else 1


def _note_unmatched(overrides: dict[str, Override], files: list[Path], table: Path) -> None:
    """Name on stderr the rows of the overrides file at table that no image of the run uses, also
    with --quiet: such a row is often a mistyped name, and its image is then measured without it."""
    unmatched = unmatched_rows(overrides, files)
    if not unmatched:
        return
    rows = ", ".join(image if near is None else f"{image} (only the letter case differs from {near})"
                     for image, near in unmatched.items())
    count = "1 row" if len(unmatched) == 1 else f"{len(unmatched)} rows"
    print(f"dropangle: note: no image of this run matches {count} of {table}: {rows}", file=sys.stderr)


def _table_line(result: Measurement | Failure, width: int, sizes: bool = False) -> str:
    if isinstance(result, Failure):
        return f"{result.source:<{width}}  failed: {result.message}"
    left, right = (f"{r.angle_deg:.2f}" if r is not None else "-" for r in (result.left, result.right))
    size = ""
    if sizes:
        size = "".join(f"  {v:>{w}.3f}" if v is not None else f"  {'-':>{w}}" for v, w in
                       ((result.base_width_mm, 7), (result.height_mm, 9), (result.volume_ul, 7)))
    cells = f"{result.source:<{width}}  {left:>7}  {right:>7}  {result.mean_deg:>7.2f}{size}"
    return f"{cells}  {', '.join(warnings(result))}".rstrip()


def _save_overlay(m: Measurement, path: Path, folder: Path, taken: set[Path]) -> None:
    """Save the overlay as DIR/<stem>_overlay.png (<stem>_drop<k>_overlay.png for drop k of the
    image), numbering it when that name is taken by an input image or an earlier overlay of this run."""
    from .overlay import plot

    stem = path.stem if m.drop_index is None else f"{path.stem}_drop{m.drop_index}"
    names = (f"{stem}_overlay.png" if i == 1 else f"{stem}_overlay-{i}.png" for i in itertools.count(1))
    target = next(t for t in (folder / n for n in names) if t.resolve() not in taken)
    taken.add(target.resolve())
    try:
        plot(m, read_gray(path)).figure.savefig(target)
    except Exception as exc:
        print(f"dropangle: warning: no overlay for {path.name}: {exc}", file=sys.stderr)
