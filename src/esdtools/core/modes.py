"""
modes.py

Common modes of climate variability and index boxes, and where they live: the
EOF domains and index regions of the literature. Shared by Climate Analysis
(its region pickers) and Plot Studio (Plot: Overlays, a mode's box).
No Qt.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Tuple

#: (lon0, lon1, lat0, lat1), longitudes -180..180 or 0..360 as written.
Box = Tuple[float, float, float, float]


@dataclass(frozen=True)
class Mode:
    """A mode of climate variability (or an index box) and where it lives."""
    key: str
    name: str
    box: Box
    variable: str = ""          # what it is usually computed from
    note: str = ""              # how, in one line
    aliases: Tuple[str, ...] = ()


#: Common definitions; the boxes are the usual ones in the literature
#: (e.g. NOAA CPC, Hurrell 1995, Thompson & Wallace 2000, Mantua et al. 1997,
#: Saji et al. 1999). A user can always edit the numbers.
MODES: Tuple[Mode, ...] = (
    Mode("nino34", "Niño 3.4", (-170, -120, -5, 5), "SST",
         "Area-mean SST anomaly (ONI: 3-month running mean)", ("nino3.4", "oni")),
    Mode("nino3", "Niño 3", (-150, -90, -5, 5), "SST", "Area-mean SST anomaly"),
    Mode("nino4", "Niño 4", (160, 210, -5, 5), "SST", "Area-mean SST anomaly"),
    Mode("nino12", "Niño 1+2", (-90, -80, -10, 0), "SST", "Area-mean SST anomaly",
         ("nino1+2",)),
    Mode("enso", "ENSO (tropical Pacific EOF)", (120, 290, -20, 20), "SST",
         "EOF1 of monthly SST anomalies"),
    Mode("nao", "North Atlantic Oscillation (NAO)", (-90, 40, 20, 80), "SLP",
         "EOF1 of monthly (often DJF) SLP anomalies"),
    Mode("ao", "Arctic Oscillation / NAM", (-180, 180, 20, 90), "SLP",
         "EOF1 of monthly SLP anomalies, 20–90°N", ("nam",)),
    Mode("sam", "Southern Annular Mode (SAM)", (-180, 180, -90, -20), "SLP or Z700",
         "EOF1 of monthly anomalies, 20–90°S", ("aao",)),
    Mode("pna", "Pacific–North American (PNA)", (120, 240, 20, 85), "Z500",
         "Leading (rotated) EOF of monthly Z500 anomalies"),
    Mode("pdo", "Pacific Decadal Oscillation (PDO)", (110, 260, 20, 70), "SST",
         "EOF1 of monthly SST anomalies, global mean removed"),
    Mode("npgo", "North Pacific Gyre Oscillation (NPGO)", (180, 250, 25, 62), "SSH or SST",
         "EOF2 of monthly SSH anomalies"),
    Mode("amo", "Atlantic Multidecadal Variability (AMO)", (-80, 0, 0, 60), "SST",
         "Detrended area-mean SST anomaly", ("amv",)),
    Mode("atl3", "Atlantic Niño (ATL3)", (-20, 0, -3, 3), "SST", "Area-mean SST anomaly"),
    Mode("iod", "Indian Ocean Dipole (IOD)", (40, 120, -20, 20), "SST",
         "EOF of tropical Indian Ocean SST, or the DMI (west − east boxes)", ("dmi",)),
    Mode("mjo", "Madden–Julian Oscillation (MJO)", (-180, 180, -15, 15), "OLR, U850, U200",
         "Combined EOFs of daily, filtered anomalies"),
)



MODES_BY_KEY: Dict[str, Mode] = {m.key: m for m in MODES}
