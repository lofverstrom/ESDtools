"""
make_sample_data.py

Write a small CESM-like NetCDF file to try Plot Studio with:

    python scripts/make_sample_data.py    # -> sample_data/atm_sample.nc
    python main.py sample_data/atm_sample.nc

It has what a real atmosphere history file has, in miniature: a noleap
calendar, 2-D fields (tas, psl, u10, v10), 3-D fields on a hybrid level axis
(T, U, V), a bounds variable and a 1-D weight (neither of which can be mapped,
so they show up greyed out in the variable list).
"""
from __future__ import annotations

import os
import sys

import numpy as np


def build(n_years: int = 2, nlat: int = 64, nlon: int = 128, nlev: int = 8):
    import xarray as xr
    # Each month's time on the 15th, and its bounds: the 1st to the 1st of the
    # next month (in the same calendar), as a model's history file has them.
    try:
        import cftime

        def day(m, d):
            return cftime.DatetimeNoLeap(1995 + m // 12, m % 12 + 1, d)
    except ImportError:          # still a valid file, just a standard calendar
        import pandas as pd

        def day(m, d):
            return pd.Timestamp(1995 + m // 12, m % 12 + 1, d)
    times = [day(m, 15) for m in range(12 * n_years)]
    month_bounds = [[day(m, 1), day(m + 1, 1)] for m in range(12 * n_years)]

    nt = len(times)
    lat = np.linspace(-90, 90, nlat)
    lon = np.linspace(0, 360, nlon, endpoint=False)
    lev = np.geomspace(3.64, 992.6, nlev)
    rng = np.random.default_rng(0)

    la = np.deg2rad(lat)[None, :, None]
    lo = np.deg2rad(lon)[None, None, :]
    season = np.cos(2 * np.pi * (np.arange(nt) % 12 - 6.5) / 12)[:, None, None]

    tas = (288 - 40 * np.sin(la) ** 2 + 12 * season * np.sin(la)
           + 3 * np.sin(3 * lo) * np.cos(la) + rng.normal(0, 0.6, (nt, nlat, nlon)))
    psl = 101325 + 1500 * np.cos(2 * la) * np.cos(2 * lo + season) + rng.normal(0, 80, (nt, nlat, nlon))
    u10 = 8 * np.sin(2 * la) * np.cos(la) * (1 + 0.3 * season) + 2 * np.sin(lo) * np.cos(la)
    v10 = 3 * np.cos(2 * lo) * np.cos(la) * np.sin(la) + 0.5 * season * np.cos(la)
    levfac = (lev / 1000.0)[None, :, None, None]
    T = tas[:, None] * levfac ** 0.19
    U = u10[:, None] * (1 + 3 * (1 - levfac))
    V = v10[:, None] * (1 + (1 - levfac))

    f32 = np.float32
    ds = xr.Dataset(
        {
            "tas": (("time", "lat", "lon"), tas.astype(f32),
                    {"long_name": "near-surface air temperature", "units": "K"}),
            "psl": (("time", "lat", "lon"), psl.astype(f32),
                    {"long_name": "sea level pressure", "units": "Pa"}),
            "u10": (("time", "lat", "lon"), np.broadcast_to(u10, tas.shape).astype(f32),
                    {"long_name": "10 m eastward wind", "units": "m/s", "standard_name": "eastward_wind"}),
            "v10": (("time", "lat", "lon"), np.broadcast_to(v10, tas.shape).astype(f32),
                    {"long_name": "10 m northward wind", "units": "m/s", "standard_name": "northward_wind"}),
            "T": (("time", "lev", "lat", "lon"), T.astype(f32),
                  {"long_name": "Temperature", "units": "K"}),
            "U": (("time", "lev", "lat", "lon"), np.broadcast_to(U, T.shape).astype(f32),
                  {"long_name": "Zonal wind", "units": "m/s"}),
            "V": (("time", "lev", "lat", "lon"), np.broadcast_to(V, T.shape).astype(f32),
                  {"long_name": "Meridional wind", "units": "m/s"}),
            "gw": (("lat",), np.cos(np.deg2rad(lat)), {"long_name": "latitude weights"}),
        },
        coords={
            "time": ("time", times, {"long_name": "time", "axis": "T", "bounds": "time_bnds"}),
            "lev": ("lev", lev, {"long_name": "hybrid level at midpoints (1000*(A+B))",
                                 "units": "hPa", "positive": "down"}),
            "lat": ("lat", lat, {"long_name": "latitude", "units": "degrees_north"}),
            "lon": ("lon", lon, {"long_name": "longitude", "units": "degrees_east"}),
        },
        attrs={"title": "Plot Studio sample data (synthetic, CESM-like)"},
    )
    ds["time_bnds"] = (("time", "nbnd"), np.array(month_bounds, dtype=object)
                       if not hasattr(month_bounds[0][0], "to_datetime64")
                       else np.array(month_bounds, dtype="datetime64[ns]"))
    # The times and their bounds written in the same units, as CF asks (and
    # xarray warns when a time with bounds has none set).
    calendar = getattr(times[0], "calendar", "") or "standard"
    for name in ("time", "time_bnds"):
        ds[name].encoding.update(units="days since 1995-01-01", calendar=calendar)
    return ds


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join("sample_data", "atm_sample.nc")
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    ds = build()
    encoding = {v: {"zlib": True, "complevel": 4} for v in ds.data_vars}
    ds.to_netcdf(out, encoding=encoding)
    print(f"Wrote {out}: {len(ds.data_vars)} variables, dims {dict(ds.sizes)}")


if __name__ == "__main__":
    main()
