"""What the demo page calls. Runs in the browser under Pyodide, and under CPython in build.py and the tests.

The page hands over the arguments of `dropangle measure`, and this runs the command's own code, so the
page shows the numbers the command prints.
"""

from __future__ import annotations

import base64
import contextlib
import io
import json
import os
from pathlib import Path

import numpy as np
from numpy.typing import ArrayLike
from PIL import Image

from dropangle import Failure, Measurement, SideResult, cli, overlay
from dropangle.imageio import read_gray

REASONS = (
    ("several", "drops on the substrate (at"),
    ("edge", "substrate edge found"),
    ("cut", "image border (the drop is cut by the frame"),
    ("cut", "the drop is cut by the frame: it touches"),
    ("touching", "with no substrate seen between them"),
    ("light", "the drop looks light on a dark background"),
    ("light", "the image has too little contrast"),
    ("nothing", "nothing dark rises above the substrate edge"),
    ("nothing", "the image is blank"),
    ("needle", "no needle found"),
    ("overlay", "overlay picture"),
    ("file", "unsupported file type"),
    ("file", "cannot read the image"),
    ("small", "px on each side are needed"),
    ("small", "the drop is too small or the window too narrow"),
    ("shape", "finds no drop shape"),
    ("shape", "does not reach the baseline"),
    ("shape", "does not rise above the substrate line"),
    ("crashed", "unexpected "),
)
"""Kinds of failure, each known by a part of its message. The page explains each kind in its language."""
PREVIEW_MAX_PX = 2000
ORIENTATION = 0x0112
"""The EXIF entry that says how a photo is turned; above 4, its width and height are swapped."""


def run(photo: str | os.PathLike[str], options: list[str]) -> dict:
    """What `dropangle measure PHOTO OPTIONS` gives, as plain JSON values: the drops measured, the failures, the
    text it prints and the CSV it writes."""
    photo = Path(photo).resolve()
    printed, errors, table = io.StringIO(), io.StringIO(), io.StringIO(newline="")
    results: list[Measurement | Failure] = []
    with contextlib.chdir(photo.parent), contextlib.redirect_stdout(printed), contextlib.redirect_stderr(errors):
        parser = cli._parser()
        try:
            args = parser.parse_args(["measure", *options, "--", photo.name])
            images, coming, _ = cli._check_arguments(args, parser)

            def kept():
                for result in coming:
                    results.append(result)
                    yield result

            cli._summarise(args, images, cli._run(args, images, kept(), table, cli._CtrlC()))
        except SystemExit:  # the command has written why, on one line
            results.append(Failure(photo.name, errors.getvalue().partition("error: ")[2].strip()))
    csv = table.getvalue()
    return {
        "drops": [_drop(r) for r in results if isinstance(r, Measurement)],
        "failures": [{"source": r.source, "message": r.message, "reason": _reason(r.message)}
                     for r in results if isinstance(r, Failure)],
        "printed": printed.getvalue(),
        "csv": csv if csv.isascii() else "\ufeff" + csv,  # as results.mark_for_excel
        **_picture(photo),
    }


def run_json(photo: str, options_json: str) -> str:
    return json.dumps(run(photo, json.loads(options_json)), allow_nan=False)


def _drop(m: Measurement) -> dict:
    """One drop: the numbers as the command prints them, and what to draw, in pixels of the photo file."""
    height, width = m.silhouette.image_shape
    grid, profile = m.grid, m.profile
    (left, top), (right, bottom) = grid.to_file([[-0.5, -0.5], [width - 0.5, height - 0.5]])
    (x0, x1), (y1, y0) = overlay._crop(grid.to_file(np.reshape(m.silhouette.bbox, (2, 2))), (left, right, bottom, top))
    lowest = max(r.contact_xy[1] for r in (m.left, m.right) if r is not None)
    y1 = min(bottom, max(y1, lowest + (overlay.LABEL_DOWN + overlay.LABEL_HEIGHT) * (x1 - x0)))
    s = np.concatenate([profile.left[:, 0], profile.right[:, 0]])
    beside = 0.15 * np.ptp(s)
    ends = profile.baseline.to_image(np.array([[s.min() - beside, 0.0], [s.max() + beside, 0.0]]))
    sizes = {"base": m.base_width_mm, "height": m.height_mm, "volume": m.volume_ul}
    return {
        "source": m.source,
        "liquid": m.liquid.name,
        "mean": f"{m.mean_deg:.2f}",
        "left": _side(m.left, m),
        "right": _side(m.right, m),
        "sizes": None if m.scale_px_per_mm is None else {k: f"{v:.3f}" for k, v in sizes.items()},
        "warnings": list(m.warnings),
        "notes": [f for f in m.all_flags if f not in m.warnings],
        "outline": _points(grid.to_file(m.silhouette.outline)),
        "baseline": _points(grid.to_file(ends)),
        "crop": _points([[x0, y0], [x1, y1]]),
    }


def _side(r: SideResult | None, m: Measurement) -> dict | None:
    if r is None:
        return None
    curve = overlay._fit_curve(r, m.profile.apex_h)
    fitted = (curve[:, 1] >= r.fit["h_lo"]) & (curve[:, 1] <= r.fit["h_hi"])

    def in_file(sh: np.ndarray) -> list[list[float]]:
        return _points(m.grid.to_file(m.baseline.to_image(sh)))

    return {
        "angle": f"{r.angle_deg:.2f}",
        "uncertainty": f"{r.uncertainty_deg:.1f}",
        "contact": _points([r.contact_xy])[0],
        "tangent": list(r.tangent_xy),
        "curve": in_file(curve[::8]),
        "fitted": in_file(curve[fitted][::8]),
    }


def _points(xy: ArrayLike) -> list[list[float]]:
    return np.round(np.asarray(xy, dtype=float), 2).tolist()


def _reason(message: str) -> str:
    return next((kind for kind, part in REASONS if part in message), "other")


def _picture(photo: Path) -> dict:
    """The size of the photo, upright, and a PNG of it for a type that browsers do not show (TIFF) or show too
    dark (16-bit gray). None for both when it is unreadable."""
    try:
        with Image.open(photo) as im:
            size = im.size[::-1] if im.getexif().get(ORIENTATION, 1) > 4 else im.size
            if im.format != "TIFF" and im.mode[0] not in "IF":
                return {"size": size, "preview": None}
        gray = read_gray(photo)
    except Exception:
        return {"size": None, "preview": None}
    picture = Image.fromarray(np.round(gray * 255).astype(np.uint8))
    picture.thumbnail((PREVIEW_MAX_PX, PREVIEW_MAX_PX))
    png = io.BytesIO()
    picture.save(png, "PNG")
    return {"size": gray.shape[::-1], "preview": f"data:image/png;base64,{base64.b64encode(png.getvalue()).decode()}"}
