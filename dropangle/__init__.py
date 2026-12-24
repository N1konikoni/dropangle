"""dropangle: contact angles of sessile drops from side-view images.

    m = dropangle.measure("drop.png")             one drop: m.mean_deg, m.left.angle_deg, m.warnings
    drops = dropangle.measure_drops("drops.png")  every drop of an image, from left to right
    results = dropangle.measure_many("photos")    the images of a folder, or a list of files, one by one
    dropangle.write_csv(results, "results.csv")
    dropangle.plot(m, "drop.png").figure.savefig("drop_overlay.png")

measure raises MeasurementError, which says why, for an image it cannot measure; measure_many gives a
Failure in its place, and so does measure_drops for one drop of several. help(dropangle.measure)
describes the options, such as scale_px_per_mm for sizes, and help(dropangle.Measurement) the
result. dropangle.sfe.surface_energy gives the surface free energy from the angles of several
liquids. The command line does the same: dropangle measure --help.
"""

from . import sfe
from .api import Failure, measure, measure_drops, measure_many
from .overlay import plot
from .overrides import Override
from .results import write_csv
from .types import (
    LIQUIDS,
    METHOD_CHOICES,
    METHODS,
    WATER,
    Baseline,
    BaselinePoints,
    Grid,
    Liquid,
    Measurement,
    MeasurementError,
    Method,
    MethodChoice,
    Profile,
    Roi,
    Side,
    SideResult,
    Silhouette,
)

__version__ = "0.3.0"

__all__ = ["LIQUIDS", "METHOD_CHOICES", "METHODS", "WATER", "Baseline", "BaselinePoints", "Failure", "Grid", "Liquid",
           "Measurement", "MeasurementError", "Method", "MethodChoice", "Override", "Profile", "Roi", "Side",
           "SideResult", "Silhouette", "__version__", "measure", "measure_drops", "measure_many", "plot", "sfe",
           "write_csv"]
