"""Helpers for tests/real (conftest.py has the fixtures): the sample file,
and whether to read from the web."""
from __future__ import annotations

import os

import numpy as np

YEARS = 8
NLAT, NLON = 45, 90


def network() -> bool:
    return os.environ.get("CP_NETWORK", "").lower() in ("1", "true", "yes")


def write_sample(path: str) -> None:
    """8 years of monthly data on a 4° grid: tas (a warming in the tropics
    from year 5 on, and noise), and wind components u, v; with time bounds."""
    import xarray as xr
    rng = np.random.default_rng(0)
    nt = YEARS * 12
    t = np.array([f"{1990 + i // 12}-{i % 12 + 1:02d}-15" for i in range(nt)],
                 dtype="datetime64[ns]")
    starts = np.array([f"{1990 + i // 12}-{i % 12 + 1:02d}-01" for i in range(nt)],
                      dtype="datetime64[ns]")
    ends = np.array([f"{1990 + (i + 1) // 12}-{(i + 1) % 12 + 1:02d}-01" for i in range(nt)],
                    dtype="datetime64[ns]")
    lat = np.linspace(-88.0, 88.0, NLAT)
    lon = np.arange(0.0, 360.0, 4.0)
    la = np.deg2rad(lat)[None, :, None]
    lo = np.deg2rad(lon)[None, None, :]
    season = np.cos(2 * np.pi * (np.arange(nt) % 12 - 6.5) / 12)[:, None, None]
    tas = (288.0 - 30.0 * np.sin(la) ** 2 + 8.0 * season * np.sin(la) + 2.0 * np.cos(2 * lo)
           + rng.normal(0.0, 0.5, (nt, NLAT, NLON)))
    tropics = np.abs(lat) < 20
    tas[nt // 2:, tropics, :] += 2.0
    u = 15.0 * np.cos(la) ** 2 * np.sin(2 * la) + 0 * lo + rng.normal(0.0, 1.0, (nt, NLAT, NLON))
    v = 3.0 * np.sin(2 * lo) * np.cos(la) + rng.normal(0.0, 1.0, (nt, NLAT, NLON))
    ds = xr.Dataset(
        {"tas": (("time", "lat", "lon"), tas.astype("float32"),
                 {"units": "K", "long_name": "near-surface air temperature"}),
         "u": (("time", "lat", "lon"), u.astype("float32"),
               {"units": "m s-1", "long_name": "eastward wind"}),
         "v": (("time", "lat", "lon"), v.astype("float32"),
               {"units": "m s-1", "long_name": "northward wind"}),
         "time_bnds": (("time", "nbnd"), np.stack([starts, ends], axis=1))},
        coords={"time": ("time", t, {"bounds": "time_bnds"}),
                "lat": ("lat", lat, {"units": "degrees_north"}),
                "lon": ("lon", lon, {"units": "degrees_east"})})
    units = "days since 1990-01-01"
    ds.to_netcdf(path, encoding={"time": {"units": units}, "time_bnds": {"units": units}})
