"""The dropangle command line."""

from __future__ import annotations

import argparse
import codecs
import contextlib
import itertools
import os
import shlex
import signal
import sys
import threading
import unicodedata
from collections import Counter
from collections.abc import Generator, Iterator
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, field
from pathlib import Path
from typing import NoReturn, TextIO

from . import __version__
from .api import Failure, check_options, measure_many
from .imageio import NAMED, UNREAD_SUFFIXES, find_images, has_overlay_entry, how_to_convert, page_count, read_gray
from .overrides import Override, check_baseline, check_roi, read_overrides, unmatched_rows
from .pick import add_pick_command, check_csv_name, run_pick
from .results import mark_for_excel, row, writer
from .sfe import add_sfe_command, run_sfe
from .types import LIQUIDS, METHOD_CHOICES, Liquid, Measurement

COMMANDS = ("measure", "pick", "sfe")
MAX_JOBS = 61
"""The most processes that Python's process pool takes on Windows."""
INTERRUPTED = 130
"""The exit status after Ctrl-C, as shells give it: 128 + SIGINT."""
BY_CTRL_C = "stopped by Ctrl-C"
WAYS_OUT = (
    (("drops on the substrate (at",), "for several drops, --all-drops (each of them) or --roi (one)"),
    (("no substrate edge found", "no straight substrate edge found"),
     "for no substrate edge, --baseline (the line under the drop)"),
    (("nothing dark rises above the substrate edge",),
     "for no drop found where the photo shows one, --roi around it with substrate on both sides"),
    (("the drop's foot lies",), "for drops this close together, --baseline (the line under them)"),
    (("the drop is cut by the frame, or",),
     "for a drop cut by the frame, a new photo, or --roi around a whole drop beside it"),
)
"""The options that help with a kind of failure, known by parts of its message, and what they do. Kinds
that no option helps with, such as too little contrast, are not here: their message says what is needed."""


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
    p.add_argument("--jobs", type=_jobs, default=1, metavar="N",
                   help="measure N images at a time, each in a process of its own; the results and their order stay "
                        "the same (default: 1; up to the number of the computer's cores is faster)")
    p.add_argument("--quiet", action="store_true",
                   help="print only the images that failed, and notes on what was not measured or not used")
    add_pick_command(commands)
    add_sfe_command(commands)
    return parser


def _jobs(text: str) -> int:
    if text.isdecimal() and 1 <= int(text) <= MAX_JOBS:
        return int(text)
    raise argparse.ArgumentTypeError(f"must be a whole number from 1 to {MAX_JOBS}, got {text!r}")


def main(argv: list[str] | None = None) -> int:
    """Run the command line. measure returns 0 when at least one image (or drop) was measured, 1
    when all failed; pick and sfe return what run_pick and run_sfe return, 2 after a one-line message
    for inputs they cannot use. Bad arguments exit with status 2 and a one-line message. Ctrl-C returns
    130, after the summary of the images measured so far for measure."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")  # for file names that the output's encoding lacks
    parser = _parser()
    typed = sys.argv[1:] if argv is None else argv
    if not typed:
        parser.print_help()
        return 2
    if typed[0] not in COMMANDS and not typed[0].startswith("-") and os.path.exists(typed[0]):
        parser.error(f"{typed[0]} is no command; to measure it: dropangle measure {shlex.quote(typed[0])}")
    args = parser.parse_args(typed)
    try:
        if args.command == "pick":
            status = run_pick(args)
        elif args.command == "sfe":
            status = run_sfe(args)
        else:
            status = _measure(args, parser, _CtrlC(ends=argv is None))
    except KeyboardInterrupt:
        if argv is None:
            signal.signal(signal.SIGINT, signal.SIG_IGN)
        print(f"dropangle: {BY_CTRL_C}", file=sys.stderr)
        status = INTERRUPTED
    return status


def _measure(args: argparse.Namespace, parser: argparse.ArgumentParser, ctrl_c: _CtrlC) -> int:
    images, results, notes = _check_arguments(args, parser)
    out = _open_outputs(args, parser, images)
    for note in notes:
        print(f"dropangle: note: {note}", file=sys.stderr)
    with out or contextlib.nullcontext(), ctrl_c:
        tally = _run(args, images, results, out, ctrl_c)
        _summarise(args, images, tally)
        if out:
            out.close()
            mark_for_excel(args.out)
    if tally.stopped:
        return INTERRUPTED if tally.stopped == BY_CTRL_C else 1
    return 0 if tally.measured else 1


def _check_arguments(args: argparse.Namespace, parser: argparse.ArgumentParser
                     ) -> tuple[list[Path], Generator[Measurement | Failure], list[str]]:
    """The images, their results to come (nothing is measured yet), and notes on what the run leaves out.
    Exits with a one-line message for anything it cannot use."""
    roi = tuple(args.roi) if args.roi is not None else None
    baseline = (tuple(args.baseline[:2]), tuple(args.baseline[2:])) if args.baseline is not None else None
    try:
        check_options(args.method, args.scale, args.volume_ul, args.needle_mm)
        check_roi(roi)
        check_baseline(baseline)
        liquid = _liquid(args)
        found = find_images(args.paths)
        overrides = _read_overrides(args.overrides)
        results = measure_many(found.images, method=args.method, scale_px_per_mm=args.scale, volume_ul=args.volume_ul,
                               needle_mm=args.needle_mm, liquid=liquid, roi=roi, baseline=baseline,
                               overrides=overrides, all_drops=args.all_drops, workers=args.jobs)
        if args.out is not None:
            check_csv_name("--out", args.out)
    except ValueError as exc:
        parser.error(str(exc))
    notes = [found.left_out(), _further_pages(found.images), _unmatched(overrides, found.images, args.overrides)]
    return found.images, results, [note for note in notes if note]


def _liquid(args: argparse.Namespace) -> Liquid:
    if args.density_surface_tension is None:
        return LIQUIDS[args.liquid or "water"]
    density, tension = args.density_surface_tension
    if not (100 <= density <= 30000 and 1 <= tension <= 1000):
        raise ValueError(f"--density-surface-tension takes the density in kg/m3 (100 to 30000) and the surface "
                         f"tension in mN/m (1 to 1000), e.g. 998 72.8 for water; got {density:g} {tension:g}")
    return Liquid(f"liquid ({density:g} kg/m3, {tension:g} mN/m)", density, tension * 1e-3)


def _read_overrides(table: Path | None) -> dict[str, Override]:
    if table is None:
        return {}
    try:
        return read_overrides(table)
    except OSError as exc:
        raise ValueError(f"cannot read the overrides file {table}: {exc.strerror or exc}") from None


def _unmatched(overrides: dict[str, Override], images: list[Path], table: Path | None) -> str:
    """The rows of the overrides file at table that no image of the run uses, or "": such a row is often
    a mistyped name, and its image is then measured without it."""
    unmatched = unmatched_rows(overrides, images)
    if not unmatched:
        return ""
    rows = ", ".join(image if near is None else f"{image} (only the letter case differs from {near})"
                     for image, near in unmatched.items())
    count = "1 row" if len(unmatched) == 1 else f"{len(unmatched)} rows"
    return f"no image of this run matches {count} of {table}: {rows}"


def _further_pages(images: list[Path]) -> str:
    """The TIFF files with more pages than the first, which is the one measured, or ""."""
    stacks = [f"{path.name} ({pages} pages)" for path in images if (pages := page_count(path)) > 1]
    if not stacks:
        return ""
    names = f"{', '.join(stacks[:NAMED])}{', ...' if len(stacks) > NAMED else ''}"
    return (f"only the first page of a TIFF file is measured: {names}; to measure another page, save it as a file "
            f"of its own")


def _open_outputs(args: argparse.Namespace, parser: argparse.ArgumentParser, images: list[Path]) -> TextIO | None:
    """The CSV file of --out, open for writing, once the folder of --overlays is known to take files.
    Exits with a one-line message where either cannot be written."""
    if args.out is not None and os.path.exists(args.out):
        read = [*images, *([args.overrides] if args.overrides is not None else [])]
        if same := [f for f in read if os.path.samefile(args.out, f)]:
            parser.error(f"--out would overwrite {same[0]}, which this run reads; name another file")
        if not _is_results(args.out):
            parser.error(f"--out would overwrite {args.out}, which holds no dropangle results; name another file")
    if args.overlays is not None:
        try:
            args.overlays.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            parser.error(f"cannot create the overlay folder {args.overlays}: {exc.strerror or exc}")
        probe = args.overlays / f".dropangle-{os.getpid()}"
        try:
            probe.touch()
            probe.unlink()
        except OSError as exc:
            parser.error(f"cannot write in the overlay folder {args.overlays}: {exc.strerror or exc}")
    if args.out is None:
        return None
    try:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        return open(args.out, "w", newline="", encoding="utf-8")
    except OSError as exc:
        parser.error(f"cannot write {args.out}: {exc.strerror or exc}")


def _is_results(path: Path) -> bool:
    """Whether what exists there may be replaced by results: a file that holds some, or nothing, or no file at all,
    such as /dev/stdout."""
    if not path.is_file():
        return True
    try:
        with open(path, "rb") as fh:
            head = fh.read(64)
    except OSError:
        return True  # opening it for writing then says what is wrong
    return not head.strip() or head.removeprefix(codecs.BOM_UTF8).startswith(b"source,method,")


@dataclass
class _Tally:
    """What a run came to: the images dealt with, how many results (images, or drops with --all-drops)
    were measured, the failures, the overlays saved, the overlays of an earlier run of drops that failed in
    this one, and what ended it before the last image, or ""."""

    images: set[Path] = field(default_factory=set)
    measured: int = 0
    failures: list[Failure] = field(default_factory=list)
    overlays: int = 0
    outdated: list[str] = field(default_factory=list)
    stopped: str = ""


def _run(args: argparse.Namespace, images: list[Path], results: Generator[Measurement | Failure],
         out: TextIO | None, ctrl_c: _CtrlC) -> _Tally:
    """Print, write to out and draw each result as it comes, until the last one or Ctrl-C."""
    names = Counter(f.name for f in images)
    paths = {f.name if names[f.name] == 1 else str(f): f for f in images}
    width = max(5, *(_columns(name) + (3 if args.all_drops else 0) for name in paths))
    sizes = _scale_option(args) is not None
    csv_rows = writer(out) if out else None
    taken = {_file_key(f) for f in images}
    tally = _Tally()
    if not args.quiet:
        size_head = f"  {'base_mm':>7}  {'height_mm':>9}  {'vol_ul':>7}" if sizes else ""
        print(f"{'image':<{width}}  {'left':>7}  {'unc':>4}  {'right':>7}  {'unc':>4}  {'mean':>7}{size_head}  "
              "warnings")
    try:
        with contextlib.closing(_spare_workers(results, min(args.jobs, len(images)))) as coming:
            for result in ctrl_c.until_pressed(coming):
                if csv_rows is not None:
                    csv_rows.writerow(row(result))
                    out.flush()
                path = paths[result.source if result.source in paths else result.source.rsplit("#", 1)[0]]
                tally.images.add(path)
                line = _table_line(result, width, sizes)
                if isinstance(result, Failure):
                    tally.failures.append(result)
                    if args.overlays is not None:
                        old = args.overlays / f"{_overlay_stem(path, result.source, args.all_drops)}_overlay.png"
                        if _file_key(old) not in taken and has_overlay_entry(old):
                            tally.outdated.append(old.name)
                    print(line, file=sys.stderr if args.quiet else sys.stdout, flush=True)
                    continue
                tally.measured += 1
                if args.overlays is not None:
                    tally.overlays += _save_overlay(result, path, args.overlays, taken)
                if not args.quiet:
                    print(line, flush=True)
    except BrokenProcessPool:
        tally.stopped = "stopped because a process of --jobs died, perhaps for lack of memory (try fewer)"
    if ctrl_c.stopped:
        tally.stopped = BY_CTRL_C
    return tally


class _CtrlC:
    """Ctrl-C while a run lasts. The first one ends the wait for the next result at once, but not the
    writing of a result, after which the run ends; more of them do nothing, so that the run ends in
    order. stopped tells whether it cut the results short. Where something else handles or ignores
    Ctrl-C, that is left alone. ends says that the program ends after the run: a further Ctrl-C is then
    ignored to its last line, instead of raising KeyboardInterrupt again once the run is over."""

    def __init__(self, ends: bool = False) -> None:
        self.stopped = False
        self._ends = ends
        self._pressed = self._waiting = False
        self._replaced = False

    def __enter__(self) -> _CtrlC:
        self._replaced = (threading.current_thread() is threading.main_thread()
                          and signal.getsignal(signal.SIGINT) is signal.default_int_handler)
        if self._replaced:
            signal.signal(signal.SIGINT, self._press)
        return self

    def __exit__(self, *_: object) -> None:
        if self._replaced:
            signal.signal(signal.SIGINT, signal.SIG_IGN if self._ends and self._pressed else signal.default_int_handler)

    def _press(self, *_: object) -> None:
        self._pressed = True
        if self._waiting:
            self._waiting = False
            raise KeyboardInterrupt

    def until_pressed(self, results: Iterator[Measurement | Failure]) -> Iterator[Measurement | Failure]:
        """The results up to Ctrl-C."""
        try:
            while not self._pressed:
                self._waiting = True
                result = next(results, None)
                self._waiting = False
                if result is None:
                    return
                yield result
        except KeyboardInterrupt:
            self._waiting = False
        self.stopped = True


def _spare_workers(results: Generator[Measurement | Failure], workers: int) -> Generator[Measurement | Failure]:
    """results, with Ctrl-C held back while measure_many starts its worker processes, until the first
    result: they inherit that and never see it, so this process alone ends the run and no worker prints
    a traceback. Windows has no such mask."""
    try:
        if workers > 1 and hasattr(signal, "pthread_sigmask"):
            from multiprocessing import resource_tracker

            resource_tracker.ensure_running()  # before, as some versions of Python lift the mask in it
            before = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGINT})
            try:
                first = list(itertools.islice(results, 1))
            finally:
                signal.pthread_sigmask(signal.SIG_SETMASK, before)
            yield from first
        yield from results
    finally:
        results.close()


def _summarise(args: argparse.Namespace, images: list[Path], tally: _Tally) -> None:
    """The closing lines: what can help the images that failed, how gravity was found, and the counts. With
    --quiet only the counts of a run that was stopped, on stderr."""
    failed, done = len(tally.failures), len(tally.images)
    if args.all_drops:
        reached = f"{done} of {len(images)} images (the last perhaps in part)"
        summary = (f"{tally.measured} of {tally.measured + failed} drops measured in "
                   f"{reached if tally.stopped else f'{len(images)} images'}")
    else:
        summary = f"{tally.measured} of {len(images)} images measured"
    if failed:
        summary += f", {failed} failed"
    if tally.stopped:
        summary = f"{tally.stopped}: {summary}, {len(images) - done} not reached"
    summary += f"; angles in degrees, method {args.method}{_liquid_used(args)}"
    if args.out is not None:
        summary += f"; results in {args.out}"
    if tally.overlays:
        part = "" if tally.overlays == tally.measured else f"{tally.overlays} of {tally.measured} "
        summary += f"; {part}overlays in {args.overlays}"
    if old := tally.outdated:
        names = f"{', '.join(old[:NAMED])}{', ...' if len(old) > NAMED else ''}"
        print(f"dropangle: note: {args.overlays} still holds overlays of an earlier run for images that failed in this "
              f"one: {names}", file=sys.stderr)
    if args.quiet:
        if tally.stopped:
            print(summary, file=sys.stderr)
        return
    if hint := _hint(tally.failures, args):
        print(hint)
    if tally.measured and args.method == "auto" and _scale_option(args) is None:
        print("no pixel scale: gravity was fitted to each drop's shape and no sizes are given; "
              "--scale, --volume-ul or --needle-mm add them")
    print(summary)


def _liquid_used(args: argparse.Namespace) -> str:
    """The liquid the angles were computed for, for the summary; "" for a method that uses none."""
    if args.method in ("circle", "polynomial"):
        return ""
    given = args.liquid is not None or args.density_surface_tension is not None
    return f", for {_liquid(args).name}" if given else ", for water (name another with --liquid)"


def _scale_option(args: argparse.Namespace) -> str | None:
    """The option that gives the pixel scale, as typed, or None."""
    given = (("--scale", args.scale), ("--volume-ul", args.volume_ul), ("--needle-mm", args.needle_mm))
    return next((f"{option} {value:g}" for option, value in given if value is not None), None)


def _hint(failures: list[Failure], args: argparse.Namespace) -> str:
    """One line with what helps with the kinds of failure among failures, or "" where nothing does."""
    reasons = [f.message.partition("; measuring it failed")[0] for f in failures]

    def failed(*messages: str) -> bool:
        return any(message in reason for reason in reasons for message in messages)

    ways = [way for messages, way in WAYS_OUT if failed(*messages)]
    if ways:
        ways.append("--roi and --baseline hold for every image; dropangle pick IMAGE picks them for one with the "
                    "mouse, and --overrides overrides.csv then uses them")
    scale = _scale_option(args)
    if scale is not None and failed("the young-laplace fit on the"):
        unit = {"--scale": "pixels per mm", "--volume-ul": "microlitres per drop", "--needle-mm": "mm"}
        ways.append(f"for no drop shape at {scale}, check that value ({unit[scale.split()[0]]}) or leave it out")
    unread = {suffix for f in failures for suffix in UNREAD_SUFFIXES
              if f"unsupported file type '{suffix}'" in f.message.lower()}
    if unread or failed("cannot identify image file"):
        ways.append(f"for photos in another format, which renaming does not change, {how_to_convert(unread)}")
    return f"what can help: {'; '.join(ways)}" if ways else ""


def _columns(text: str) -> int:
    """The columns that text takes on a terminal, where East Asian characters are twice as wide."""
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in unicodedata.normalize("NFC", text))


def _table_line(result: Measurement | Failure, width: int, sizes: bool = False) -> str:
    source = result.source + " " * (width - _columns(result.source))
    if isinstance(result, Failure):
        return f"{source}  failed: {result.message}"
    sides = "".join(f"  {'-':>7}  {'-':>4}" if r is None else f"  {r.angle_deg:>7.2f}  {r.uncertainty_deg:>4.1f}"
                    for r in (result.left, result.right))
    size = ""
    if sizes:
        size = "".join(f"  {v:>{w}.3f}" if v is not None else f"  {'-':>{w}}" for v, w in
                       ((result.base_width_mm, 7), (result.height_mm, 9), (result.volume_ul, 7)))
    cells = f"{source}{sides}  {result.mean_deg:>7.2f}{size}"
    return f"{cells}  {', '.join(result.warnings)}".rstrip()


def _overlay_stem(path: Path, source: str, all_drops: bool) -> str:
    drop = source.rpartition("#")[2] if all_drops and source.rpartition("#")[0] else ""
    return f"{path.stem}_drop{drop}" if drop.isdecimal() else path.stem


def _file_key(path: Path) -> str:
    """The same for two names of one file, also where they differ only in letter case, which most disks of
    macOS and Windows do not tell apart."""
    return str(path.resolve()).casefold()


def _save_overlay(m: Measurement, path: Path, folder: Path, taken: set[str]) -> bool:
    """Save the overlay as DIR/<stem>_overlay.png (<stem>_drop<k>_overlay.png for drop k of the
    image), in place of an overlay of an earlier run; numbered when that name is taken by an input
    image, an earlier overlay of this run or any other file. Returns whether it was saved."""
    from .overlay import save

    stem = _overlay_stem(path, m.source, m.drop_index is not None)
    names = (f"{stem}_overlay.png" if i == 1 else f"{stem}_overlay-{i}.png" for i in itertools.count(1))
    target = next(t for t in (folder / n for n in names)
                  if _file_key(t) not in taken and (has_overlay_entry(t) or not os.path.lexists(t)))
    taken.add(_file_key(target))
    try:
        save(m, read_gray(path), target)
    except Exception as exc:
        print(f"dropangle: warning: no overlay for {path.name}: {exc}", file=sys.stderr)
        return False
    return True
