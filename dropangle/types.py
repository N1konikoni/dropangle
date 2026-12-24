"""Records passed between the stages of a measurement.

image (gray, float in [0, 1])
  -> Silhouette   outer outline of the drop, image coordinates
  -> Baseline     the substrate line, possibly tilted
  -> Profile      the outline in baseline coordinates, split into left and right flanks
  -> SideResult   angle, uncertainty and fit for one side
  -> Measurement  everything for one image

Image coordinates: x to the right, y down, in pixels, origin at the top-left pixel centre. An image
larger than imageio.WORK_MAX_PX on a side is measured on a grid of image_step x image_step pixel
blocks (Measurement.image_step); the coordinates in the records are on that grid, and
Measurement.to_image converts them to the image's own pixels.
Baseline coordinates: s along the baseline (increasing to the right of the image),
h height above the baseline (positive towards the drop apex), both in pixels.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Literal

import numpy as np
from numpy.typing import NDArray

Side = Literal["left", "right"]
Method = Literal["circle", "young-laplace", "polynomial"]
METHODS: tuple[Method, ...] = ("circle", "young-laplace", "polynomial")
MethodChoice = Literal["auto", "circle", "young-laplace", "polynomial"]
METHOD_CHOICES: tuple[MethodChoice, ...] = ("auto", *METHODS)
"""What a caller may ask for. "auto" fits Young-Laplace, with gravity from the pixel scale when one is
known (given, or derived from the drop volume or the needle width) and fitted to the drop's shape
otherwise; SideResult.method and Measurement.method always name the fit actually used."""
ScaleSource = Literal["scale", "volume", "needle"]
Roi = tuple[int, int, int, int]
"""(x0, y0, x1, y1) in the image file's pixels; x1 and y1 exclusive."""
BaselinePoints = tuple[tuple[float, float], tuple[float, float]]
"""Two points (x, y) on the substrate line, in the image file's pixel coordinates."""


class MeasurementError(ValueError):
    """An image cannot be measured. The message says why and, where possible, what to change."""


@dataclass(frozen=True)
class Liquid:
    """Liquid properties for the Young-Laplace method."""

    name: str
    density_kg_m3: float
    surface_tension_n_m: float
    gravity_m_s2: float = 9.81

    def __post_init__(self) -> None:
        if not 100.0 <= self.density_kg_m3 <= 30000.0:
            raise ValueError(f"liquid density {self.density_kg_m3:g} kg/m3 is outside 100 to 30000: give it in kg/m3 "
                             "(water 998)")
        if not 0.001 <= self.surface_tension_n_m <= 1.0:
            raise ValueError(f"liquid surface tension {self.surface_tension_n_m:g} N/m is outside 0.001 to 1: give it "
                             "in N/m (water 0.0728)")

    @property
    def capillary_length_m(self) -> float:
        return math.sqrt(self.surface_tension_n_m / (self.density_kg_m3 * self.gravity_m_s2))


WATER = Liquid("water (20 C)", 998.2, 0.0728)

LIQUIDS = {
    "water": WATER,
    "diiodomethane": Liquid("diiodomethane (20 C)", 3325.0, 0.0508),
    "formamide": Liquid("formamide (20 C)", 1133.0, 0.0580),
    "ethylene-glycol": Liquid("ethylene glycol (20 C)", 1113.0, 0.0480),
    "glycerol": Liquid("glycerol (20 C)", 1261.0, 0.0640),
    "1-bromonaphthalene": Liquid("1-bromonaphthalene (20 C)", 1483.0, 0.0444),
    "hexadecane": Liquid("n-hexadecane (20 C)", 773.0, 0.0275),
}
"""Common test liquids with typical density (kg/m3) and surface tension (N/m) at 20 C. The surface
tensions are the totals of the component table in dropangle.sfe (van Oss 2006), so that angles
and surface energies use the same values. Use Liquid(name, density, surface_tension) for other
liquids, temperatures or measured values."""


@dataclass(frozen=True)
class Silhouette:
    """The drop's outer outline above the substrate.

    outline   (N, 2) float array of (x, y) image points, subpixel, ordered from the left end
              (near the left contact point) over the apex to the right end. It is the boundary
              between the dark drop and the bright background, so it excludes the bright spot
              inside the drop and anything below the substrate edge.
    level     gray level of the iso-contour, in [0, 1].
    bbox      (x0, y0, x1, y1) of the drop region in pixels.
    image_shape  (height, width) of the image.
    needle_width_px  measured width of a dispensing needle entering from the top border, subpixel,
                 or None when there is no needle.
    flags     notes from finding the outline and the baseline, such as "baseline_from_gap_tips";
              measure copies them into Measurement.flags.
    """

    outline: NDArray[np.float64]
    level: float
    bbox: tuple[int, int, int, int]
    image_shape: tuple[int, int]
    needle_width_px: float | None = None
    flags: tuple[str, ...] = ()


@dataclass(frozen=True)
class Baseline:
    """The substrate line.

    origin     a point on the line, image coordinates (x, y).
    direction  unit vector along the line pointing towards increasing image x.
    residual_px   RMS distance of the substrate edge points used in the fit.
    side_gap_px   how far apart the separate left and right edge segments would put the line
                  at the drop centre; large values mean a curved or stepped substrate edge.
    height_sd_px  how far, in pixels along the normal, the true contact line may lie from this
                  line; the angle uncertainty moves the line by this much up and down.
    """

    origin: NDArray[np.float64]
    direction: NDArray[np.float64]
    residual_px: float
    side_gap_px: float
    height_sd_px: float = 1.0

    @property
    def tilt_deg(self) -> float:
        """Angle of the line against the image x axis; positive when it rises to the right."""
        return math.degrees(math.atan2(-self.direction[1], self.direction[0]))

    @property
    def normal(self) -> NDArray[np.float64]:
        """Unit normal pointing up, away from the substrate, in image coordinates."""
        dx, dy = self.direction
        return np.array([dy, -dx])

    def to_local(self, xy: NDArray[np.float64]) -> NDArray[np.float64]:
        """(N, 2) image points to (N, 2) baseline points (s, h)."""
        rel = np.asarray(xy, dtype=float) - self.origin
        return np.column_stack([rel @ self.direction, rel @ self.normal])

    def to_image(self, sh: NDArray[np.float64]) -> NDArray[np.float64]:
        """(N, 2) baseline points (s, h) to (N, 2) image points (x, y)."""
        sh = np.asarray(sh, dtype=float)
        return self.origin + np.outer(sh[:, 0], self.direction) + np.outer(sh[:, 1], self.normal)

    def shifted(self, dh: float) -> Baseline:
        """The same line moved by dh pixels along its normal (positive = up)."""
        return replace(self, origin=self.origin + dh * self.normal)


@dataclass(frozen=True)
class Profile:
    """The outline in baseline coordinates.

    left, right  (M, 2) arrays of (s, h) points of each flank, sorted by h ascending, from the
                 contact region up to the apex. The left flank has s below the apex s.
    apex_h       height of the drop apex above the baseline, H, in pixels.
    foot_h       per side, height of the top of the flatter "foot" just above the contact line,
                 or None when no foot was found.
    """

    baseline: Baseline
    left: NDArray[np.float64]
    right: NDArray[np.float64]
    apex_h: float
    foot_h: dict[str, float | None] = field(default_factory=dict)

    def flank(self, side: Side) -> NDArray[np.float64]:
        return self.left if side == "left" else self.right


@dataclass(frozen=True)
class SideResult:
    """The contact angle on one side.

    angle_deg        angle between the baseline and the liquid-air tangent at the contact
                     point, measured through the liquid, in degrees.
    uncertainty_deg  half the range of the angle over nearby fit windows and baseline offsets
                     of max(1 px, Baseline.height_sd_px), combined with the spread over
                     capillary lengths when gravity was fitted to the shape: stability, not a
                     confidence interval.
    contact_xy       contact point in image coordinates.
    tangent_xy       unit tangent at the contact point in image coordinates, pointing from the
                     contact point along the liquid-air interface (into the drop outline).
    fit              method-specific parameters for drawing and checking, in baseline
                     coordinates (circle: centre_s, centre_h, radius; polynomial: coefficients;
                     young-laplace: apex curvature radius, beta, rms).
    n_points         number of outline points used.
    flags            short machine-readable codes, e.g. "near_border", "few_points".
    """

    side: Side
    method: Method
    angle_deg: float
    uncertainty_deg: float
    contact_xy: tuple[float, float]
    tangent_xy: tuple[float, float]
    fit: dict[str, float]
    n_points: int
    flags: tuple[str, ...] = ()


@dataclass(frozen=True)
class Measurement:
    """Everything measured on one image.

    scale_px_per_mm  pixels of the image file per millimetre, when known.
    image_step       1, or the block size the image was averaged over before measuring (images
                     larger than imageio.WORK_MAX_PX on a side); pixel coordinates and lengths in
                     silhouette, profile and the side results are on that grid.
    roi              the region of the file that was measured (x0, y0, x1, y1), or None for the
                     whole image; the grid above starts at its top-left pixel.
    drop_index       1, 2, ... from the left when measured by measure_drops, else None.
    """

    source: str
    method: Method
    left: SideResult | None
    right: SideResult | None
    silhouette: Silhouette
    profile: Profile
    scale_px_per_mm: float | None = None
    base_width_mm: float | None = None
    height_mm: float | None = None
    volume_ul: float | None = None
    flags: tuple[str, ...] = ()
    scale_source: ScaleSource | None = None
    image_step: int = 1
    roi: Roi | None = None
    drop_index: int | None = None

    def to_image(self, xy: tuple[float, float]) -> tuple[float, float]:
        """A point of the measurement grid in the image file's own pixel coordinates."""
        k = self.image_step
        x0, y0 = (self.roi[0], self.roi[1]) if self.roi is not None else (0, 0)
        return (x0 + (xy[0] + 0.5) * k - 0.5, y0 + (xy[1] + 0.5) * k - 0.5)

    @property
    def baseline(self) -> Baseline:
        return self.profile.baseline

    @property
    def mean_deg(self) -> float:
        """Mean of the available sides; nan when neither side was measured."""
        sides = [r.angle_deg for r in (self.left, self.right) if r is not None]
        return float(np.mean(sides)) if sides else math.nan
