"""Synthetic datasets for sweeping Climate Analysis (fake xarray)."""
import numpy as np
import test_slicing as TS
from esdtools.core import data_model as dm

LAT_U = {"units": "degrees_north", "standard_name": "latitude"}
LON_U = {"units": "degrees_east", "standard_name": "longitude"}


def register(store, path, ds, names):
    info = dm.DatasetInfo(path=path, dataset=ds, format="NetCDF")
    for v in names:
        info.variables[v] = dm.describe_variable(ds, v)
    info.raw_dataset = ds
    store._open[dm.normalize_path(path)] = info


def monthly(n):
    return np.array([f"{1980 + i // 12}-{i % 12 + 1:02d}-15" for i in range(n)],
                    dtype="datetime64[ns]")


def daily(n):
    return np.datetime64("2000-01-01T12") + np.arange(n) * np.timedelta64(1, "D")


def global_monthly(n=120):
    import fake_xr
    rng = np.random.default_rng(3)
    lat = np.arange(-82.5, 90, 15.0)
    lon = np.arange(0, 360, 15.0)
    t = np.arange(n)
    LA, LO = np.meshgrid(np.radians(lat), np.radians(lon), indexing="ij")
    enso = np.sin(2 * np.pi * t / 45.0) + 0.3 * rng.normal(size=n)
    season = np.cos(2 * np.pi * t / 12.0)
    tas = 280 + 20 * np.cos(LA)[None] + 5 * season[:, None, None] * np.sin(LA)[None] + \
        enso[:, None, None] * np.exp(-(LA / 0.3) ** 2)[None] * np.cos(LO)[None] + \
        rng.normal(size=(n,) + LA.shape) * 0.5
    pr = 3 + tas * 0.01 + rng.normal(size=tas.shape) * 0.2
    u = 10 * np.cos(LA)[None] * np.ones((n, 1, 1)) + rng.normal(size=tas.shape)
    v = 2 * np.sin(2 * LO)[None] * np.cos(LA)[None] + rng.normal(size=tas.shape)
    z = 5500 + 100 * np.cos(2 * LA)[None] + 20 * np.sin(3 * LO)[None] * np.ones((n, 1, 1))
    d3 = ("time", "lat", "lon")
    return fake_xr.Dataset({
        "tas": TS.DA(tas, d3, {"units": "K", "long_name": "air temperature"}),
        "pr": TS.DA(pr, d3, {"units": "mm/day"}),
        "u": TS.DA(u, d3, {"units": "m s-1"}), "v": TS.DA(v, d3, {"units": "m s-1"}),
        "z": TS.DA(z, d3, {"units": "m"}),
        "nino": TS.DA(enso, ("time",), {"units": "K"}),
    }, coords={"time": TS.DA(monthly(n), ("time",), {"axis": "T"}),
               "lat": TS.DA(lat, ("lat",), LAT_U), "lon": TS.DA(lon, ("lon",), LON_U)})


def coarse():
    import fake_xr
    lat = np.arange(-80, 81, 20.0)
    lon = np.arange(0, 360, 30.0)
    return fake_xr.Dataset({"tas": TS.DA(np.zeros((1, lat.size, lon.size)),
                                         ("time", "lat", "lon"), {"units": "K"})},
                           coords={"time": TS.DA(monthly(1), ("time",), {"axis": "T"}),
                                   "lat": TS.DA(lat, ("lat",), LAT_U),
                                   "lon": TS.DA(lon, ("lon",), LON_U)})


def plev(n=6):
    import fake_xr
    rng = np.random.default_rng(5)
    lev = np.array([1000, 850, 700, 500, 300, 200, 100.0])
    lat = np.arange(-80, 81, 10.0)
    lon = np.arange(0, 360, 15.0)
    T, P, LA, LO = np.meshgrid(np.arange(n), lev * 100, np.radians(lat), np.radians(lon),
                               indexing="ij")
    zz = -287 * 250 / 9.81 * np.log(P / 1e5)
    u = 20 * np.cos(LA) + 5 * np.cos(3 * LO + 0.3 * T) * np.cos(LA) + rng.normal(size=T.shape)
    v = 5 * np.sin(3 * LO + 0.3 * T + 0.5) * np.cos(LA) + rng.normal(size=T.shape)
    t = 250 + 30 * np.cos(LA) + 3 * np.cos(3 * LO + 0.3 * T + 0.2) + (P / 1e5) * 20
    w = 0.01 * rng.normal(size=T.shape)
    z = zz + 50 * np.cos(3 * LO + 0.3 * T) * np.sin(2 * LA) ** 2
    d4 = ("time", "plev", "lat", "lon")
    return fake_xr.Dataset({
        "ua": TS.DA(u, d4, {"units": "m s-1"}), "va": TS.DA(v, d4, {"units": "m s-1"}),
        "ta": TS.DA(t, d4, {"units": "K"}), "wap": TS.DA(w, d4, {"units": "Pa s-1"}),
        "zg": TS.DA(z, d4, {"units": "m"}),
    }, coords={"time": TS.DA(monthly(n), ("time",), {"axis": "T"}),
               "plev": TS.DA(lev, ("plev",), {"units": "hPa", "positive": "down",
                                               "axis": "Z", "standard_name": "air_pressure"}),
               "lat": TS.DA(lat, ("lat",), LAT_U), "lon": TS.DA(lon, ("lon",), LON_U)})


def hybrid(n=4):
    import fake_xr
    lat = np.arange(-60, 61, 30.0)
    lon = np.arange(0, 360, 60.0)
    hyam = np.array([0.01, 0.05, 0.1, 0.08, 0.02, 0.0])
    hybm = np.array([0.0, 0.1, 0.3, 0.6, 0.85, 0.98])
    lev = 1000 * (hyam + hybm)
    ps = 1e5 + np.zeros((n, lat.size, lon.size))
    T = 220 + 70 * (hyam + hybm)[None, :, None, None] * np.ones((n, 1, lat.size, lon.size))
    terms = {"standard_name": "atmosphere_hybrid_sigma_pressure_coordinate",
             "formula_terms": "a: hyam b: hybm p0: P0 ps: PS", "units": "level",
             "positive": "down"}
    return fake_xr.Dataset({
        "T": TS.DA(T, ("time", "lev", "lat", "lon"), {"units": "K",
                                                     "standard_name": "air_temperature"}),
        "PS": TS.DA(ps, ("time", "lat", "lon"), {"units": "Pa"}),
        "hyam": TS.DA(hyam, ("lev",)), "hybm": TS.DA(hybm, ("lev",)),
        "P0": TS.DA(np.array(100000.0), ()),
    }, coords={"time": TS.DA(monthly(n), ("time",), {"axis": "T"}),
               "lev": TS.DA(lev, ("lev",), terms),
               "lat": TS.DA(lat, ("lat",), LAT_U), "lon": TS.DA(lon, ("lon",), LON_U)})


def tropics_daily(n=400):
    """Daily OLR-like data in the tropics, all the way round: a Kelvin wave
    (eastward, symmetric) and a westward Rossby-like wave plus noise."""
    import fake_xr
    rng = np.random.default_rng(11)
    lat = np.arange(-15, 15.1, 2.5)
    lon = np.arange(0, 360, 5.0)
    T, LA, LO = np.meshgrid(np.arange(n), np.radians(lat), np.radians(lon), indexing="ij")
    kel = 10 * np.cos(6 * LO - 2 * np.pi * T / 8.0) * np.exp(-(np.degrees(LA) / 8) ** 2)
    ros = 6 * np.cos(4 * LO + 2 * np.pi * T / 25.0) * np.exp(-(np.degrees(LA) / 10) ** 2)
    olr = 230 + kel + ros + 8 * rng.normal(size=T.shape)
    return fake_xr.Dataset({"olr": TS.DA(olr, ("time", "lat", "lon"), {"units": "W m-2"})},
                           coords={"time": TS.DA(daily(n), ("time",), {"axis": "T"}),
                                   "lat": TS.DA(lat, ("lat",), LAT_U),
                                   "lon": TS.DA(lon, ("lon",), LON_U)})
