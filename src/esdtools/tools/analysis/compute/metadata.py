"""
metadata.py

Every result of Climate Analysis described (no Qt): what each variable is
and its units, and for every dimension a coordinate that says what each of
its entries is, so that Plot Studio (or any other reader of the NetCDF
file) can show "DJF", "Feb 15" or "mode 2" rather than an anonymous index.

`complete(ds)` runs on every Result (session_core.Result) after the
calculation has given its own names: it only fills in what is missing.

    a dimension with no coordinate      gets one, 1..n, "<dim> number"
    a coordinate with no long_name      gets one: from the table below, its
                                        standard_name, or its name
    a counting coordinate with no units gets units "1" (CF: dimensionless)
    a variable with no long_name        gets its standard_name or its name
    the file                            Conventions = "CF-1.8"

Names and units follow the CF conventions (cfconventions.org, version 1.8):
long_name, units ("1" for dimensionless), standard_name for latitude and
longitude.
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

import numpy as np

#: Coordinates Climate Analysis makes, or that are common: (long_name, units).
KNOWN: Dict[str, Tuple[str, Optional[str]]] = {
    "time": ("time", None),
    "lat": ("latitude", "degrees_north"), "latitude": ("latitude", "degrees_north"),
    "lon": ("longitude", "degrees_east"), "longitude": ("longitude", "degrees_east"),
    "month": ("month of the year", "1"),
    "month_name": ("month", None),
    "season": ("season", None),
    "dayofyear": ("day of the year", "1"),
    "day_label": ("day of the year", None),
    "mode": ("mode number (1: the most variance)", "1"),
    "frequency": ("frequency", None),
    "period": ("period", None),
    "n": ("total wavenumber (spherical-harmonic degree)", "1"),
    "wavenumber": ("zonal wavenumber (eastward > 0)", "1"),
    "lag": ("lag", None),
    "step": ("step number", "1"),
    "plev": ("pressure", None), "lev": ("model level", None), "level": ("level", None),
}
#: Coordinate names that count things (dimensionless: units "1").
COUNTS = ("month", "dayofyear", "mode", "n", "wavenumber", "step")


def _numeric(values) -> bool:
    try:
        return np.asarray(values).dtype.kind in "iuf"
    except Exception:                          # noqa: BLE001 - not an array
        return False


def complete(ds):
    """`ds` with what is missing filled in (the same object, or a new one when
    a coordinate had to be added). Anything that isn't a Dataset passes."""
    variables = getattr(ds, "variables", None)
    if variables is None or not hasattr(ds, "data_vars"):
        return ds
    # Dimensions with no coordinate: 1..n.
    missing: Dict[str, Any] = {}
    for v in list(variables.values()):
        for d in v.dims:
            if d not in variables and d not in missing:
                n = int(ds.sizes[d])
                missing[d] = (d, np.arange(1, n + 1),
                              {"long_name": f"{d} number", "units": "1"})
    if missing:
        attrs = dict(getattr(ds, "attrs", {}) or {})
        ds = ds.assign_coords(missing)
        if not getattr(ds, "attrs", None):
            ds.attrs = attrs
        variables = ds.variables
    data_vars = set(ds.data_vars)
    for name, v in variables.items():
        a = v.attrs
        if name not in data_vars:                  # a coordinate
            long, units = KNOWN.get(str(name), (None, None))
            if not a.get("long_name"):
                a["long_name"] = long or a.get("standard_name") or str(name)
            if "units" not in a and _numeric(v.values) and \
                    np.asarray(v.values).dtype.kind != "M":
                if units is not None:
                    a["units"] = units
                elif str(name) in COUNTS:
                    a["units"] = "1"
            if str(name) in ("lat", "latitude") and "standard_name" not in a:
                a["standard_name"] = "latitude"
            if str(name) in ("lon", "longitude") and "standard_name" not in a:
                a["standard_name"] = "longitude"
        elif not a.get("long_name"):
            a["long_name"] = a.get("standard_name") or str(name).replace("_", " ")
    if hasattr(ds, "attrs") and "Conventions" not in ds.attrs:
        ds.attrs["Conventions"] = "CF-1.8"
    return ds
