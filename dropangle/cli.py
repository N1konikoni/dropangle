"""The dropangle command line."""

from __future__ import annotations

import argparse
import contextlib
import itertools
import sys
from collections import Counter
from pathlib import Path
from typing import NoReturn

from . import __version__
from .api import Failure, expand_paths, measure_many, validate_options
from .imageio import SUPPORTED_SUFFIXES, read_gray
from .results import row, warnings, writer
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
                       help="drop volume in microlitres, the same for every image; gives the pixel scale")
    scale.add_argument("--needle-mm", type=float, metavar="MM",
                       help="outer width of the dispensing needle visible above the drop; gives the pixel scale")
    liquid = p.add_mutually_exclusive_group()
    liquid.add_argument("--liquid", choices=sorted(LIQUIDS), default="water",
                        help="liquid of the drops, for its density and surface tension at 20 C (default: water); "
                             "they set gravity's effect on the drop shape")
    liquid.add_argument("--density-surface-tension", type=float, nargs=2, metavar=("KG_M3", "MN_M"),
                        help="the liquid's density in kg/m3 and surface tension in mN/m, for any other liquid")
    p.add_argument("--out", type=Path, metavar="CSV", help="write one row per image to this CSV file")
    p.add_argument("--overlays", type=Path, metavar="DIR", help="save an overlay PNG of each measured image in DIR")
    p.add_argument("--quiet", action="store_true", help="print only the images that failed")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the command line; returns 0 when at least one image was measured, 1 when all failed.
    Bad arguments exit with status 2 and a one-line message."""
    parser = _parser()
    args = parser.parse_args(argv)
    return _measure(args, parser)


def _measure(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    try:
        validate_options(args.method, args.scale, args.volume_ul, args.needle_mm)
    except ValueError as exc:
        parser.error(str(exc))
    if args.density_surface_tension is not None:
        density, tension = args.density_surface_tension
        if not (100 <= density <= 30000 and 1 <= tension <= 1000):
            parser.error(f"--density-surface-tension takes the density in kg/m3 (100 to 30000) and the surface "
                         f"tension in mN/m (1 to 1000), e.g. 998 72.8 for water; got {density:g} {tension:g}")
        liquid = Liquid(f"liquid ({density:g} kg/m3, {tension:g} mN/m)", density, tension * 1e-3)
    else:
        liquid = LIQUIDS[args.liquid]
    if missing := [p for p in args.paths if not Path(p).exists()]:
        parser.error(f"no such file or folder: {missing[0]}")
    files = expand_paths(args.paths)
    if not files:
        parser.error(f"no images found in {', '.join(args.paths)}")
    if args.out is not None and args.out.suffix.lower() in SUPPORTED_SUFFIXES:
        parser.error(f"--out must name a CSV file, not an image: {args.out}")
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

    names = Counter(f.name for f in files)
    width = max(5, *(len(f.name if names[f.name] == 1 else str(f)) for f in files))
    taken = {f.resolve() for f in files}
    measured = 0
    with out or contextlib.nullcontext():
        csv_rows = writer(out) if out else None
        sizes = args.scale is not None or args.volume_ul is not None or args.needle_mm is not None
        if not args.quiet:
            size_head = f"  {'base_mm':>7}  {'height_mm':>9}  {'vol_ul':>7}" if sizes else ""
            print(f"{'image':<{width}}  {'left':>7}  {'right':>7}  {'mean':>7}{size_head}  warnings")
        results = measure_many(files, method=args.method, scale_px_per_mm=args.scale, volume_ul=args.volume_ul,
                               needle_mm=args.needle_mm, liquid=liquid)
        for path, result in zip(files, results, strict=True):
            if csv_rows is not None:
                csv_rows.writerow(row(result))
                out.flush()
            if isinstance(result, Measurement):
                measured += 1
                if args.overlays is not None:
                    _save_overlay(result, path, args.overlays, taken)
            line = _table_line(result, width, sizes)
            if not args.quiet:
                print(line, flush=True)
            elif isinstance(result, Failure):
                print(line, file=sys.stderr)

    if not args.quiet:
        failed = len(files) - measured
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
    """Save the overlay as DIR/<stem>_overlay.png, numbering it when that name is taken by an
    input image or an earlier overlay of this run."""
    from .overlay import plot

    names = (f"{path.stem}_overlay.png" if i == 1 else f"{path.stem}_overlay-{i}.png" for i in itertools.count(1))
    target = next(t for t in (folder / n for n in names) if t.resolve() not in taken)
    taken.add(target.resolve())
    try:
        plot(m, read_gray(path)).figure.savefig(target)
    except Exception as exc:
        print(f"dropangle: warning: no overlay for {path.name}: {exc}", file=sys.stderr)
