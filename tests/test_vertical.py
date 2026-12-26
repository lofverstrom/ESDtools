"""Climate Analysis: vertical interpolation (compute/vertical.py, borrowed from
GeoCAT-comp's interpolation.py, https://github.com/NCAR/geocat-comp).

The reference values in tests/data/geocat_vinth2p_ecmwf.npz are a subset of
GeoCAT-comp's own test data: CCSM3.5 output and NCL's vinth2p_ecmwf result
(test/data/ccsm35.h0.0021-01.demo.nc, test/data/vinth2p_ecmwf_output.nc;
Apache License 2.0). These tests mirror GeoCAT-comp's
Test_interp_hybrid_to_pressure_extrapolate (test/test_interpolation.py)."""
import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)
from esdtools.tools.analysis.compute import vertical as V  # noqa: E402

REF = np.load(os.path.join(HERE, "data", "geocat_vinth2p_ecmwf.npz"))


def cols(a):
    """(time, lev, lat, lon) → (time, lev, columns); (time, lat, lon) → (time, columns)."""
    a = np.asarray(a, dtype=float)
    return a.reshape(a.shape[0], a.shape[1], -1) if a.ndim == 4 else a.reshape(a.shape[0], -1)


NEW = REF["new_levels_hpa"] * 100.0


def check(result, name):
    expected = cols(REF["ncl_" + name])
    # GeoCAT-comp checks with xr.testing.assert_allclose (rtol 1e-5).
    assert np.allclose(result, expected, rtol=1e-5, atol=1e-8, equal_nan=True), \
        (name, np.nanmax(np.abs(result - expected)))


def test_pressure_at_hybrid_levels():
    ps = cols(REF["PS"])[0]
    p = V.pressure_at_hybrid_levels(ps, REF["hyam"], REF["hybm"], 1e5)
    assert p.shape == (30, 6)
    assert np.allclose(p[:, 0], REF["hyam"] * 1e5 + REF["hybm"] * ps[0])
    assert np.all(np.diff(p, axis=0) > 0)           # top down
    with pytest.raises(ValueError):
        V.pressure_at_hybrid_levels(ps, REF["hyam"], REF["hybm"][:-1])


def test_against_ncl_interpolation():
    r = V.interp_hybrid_to_pressure(cols(REF["T"]), cols(REF["PS"]), REF["hyam"],
                                    REF["hybm"], p0=1e5, new_levels=NEW, method="linear")
    check(r, "Tp")
    check(V.interp_hybrid_to_pressure(cols(REF["Q"]) * 1000, cols(REF["PS"]), REF["hyam"],
                                      REF["hybm"], 1e5, NEW), "Qp")
    check(V.interp_hybrid_to_pressure(cols(REF["Z3"]), cols(REF["PS"]), REF["hyam"],
                                      REF["hybm"], 1e5, NEW), "Zp")


def test_against_ncl_extrapolation():
    T, PS, PHIS = cols(REF["T"]), cols(REF["PS"]), cols(REF["PHIS"])
    r = V.interp_hybrid_to_pressure(T, PS, REF["hyam"], REF["hybm"], 1e5, NEW,
                                    extrapolate=True, variable="temperature",
                                    t_bot=T[:, -1], phi_sfc=PHIS)
    check(r, "Tpx")
    r = V.interp_hybrid_to_pressure(cols(REF["Z3"]), PS, REF["hyam"], REF["hybm"], 1e5, NEW,
                                    extrapolate=True, variable="geopotential",
                                    t_bot=cols(REF["TS"]), phi_sfc=PHIS)
    check(r, "Zpx")
    r = V.interp_hybrid_to_pressure(cols(REF["Q"]) * 1000, PS, REF["hyam"], REF["hybm"], 1e5,
                                    NEW, extrapolate=True, variable="other",
                                    t_bot=cols(REF["TS"]), phi_sfc=PHIS)
    check(r, "Qpx")
    # The extrapolation is used: below the ground the two differ.
    assert np.isnan(REF["ncl_Tp"]).any() and not np.isnan(REF["ncl_Tpx"]).any()


def test_argument_checks():
    T, PS = cols(REF["T"]), cols(REF["PS"])
    with pytest.raises(ValueError):
        V.interp_hybrid_to_pressure(T, PS, REF["hyam"], REF["hybm"], extrapolate=True)
    with pytest.raises(ValueError):
        V.interp_hybrid_to_pressure(T, PS, REF["hyam"], REF["hybm"], extrapolate=True,
                                    variable="temperature")
    with pytest.raises(ValueError):
        V.interp_hybrid_to_pressure(T, PS, REF["hyam"], REF["hybm"], variable="wind")
    with pytest.raises(ValueError):
        V.interp_hybrid_to_pressure(T, PS, REF["hyam"], REF["hybm"], method="cubic")


def test_interp_columns_like_metpy():
    # MetPy's log_interpolate_1d docstring example.
    x_log = np.array([1e3, 1e4, 1e5, 1e6])
    y_log = np.log(x_log) * 2 + 3
    r = V.interp_columns(np.array([5e3, 5e4, 5e5]), x_log, y_log[:, None], log=True)
    assert np.allclose(r[:, 0], [20.03438638, 24.63955657, 29.24472675])
    # Linear, unsorted levels, the ends kept, outside missing, descending targets.
    xp = np.array([[3.0, 1.0, 2.0]]).T
    v = 10 * xp
    r = V.interp_columns(np.array([3.0, 2.5, 1.0, 0.5, 4.0]), xp, v)[:, 0]
    assert np.allclose(r[:3], [30, 25, 10]) and np.isnan(r[3:]).all()
    # A missing level is skipped; levels varying by column.
    xp = np.array([[1.0, 1.0], [2.0, np.nan], [3.0, 3.0]])
    v = np.array([[1.0, 1.0], [5.0, 99.0], [3.0, 3.0]])
    r = V.interp_columns(np.array([[2.0, 2.0], [1.5, 2.5]]), xp, v)
    assert np.allclose(r, [[5.0, 2.0], [3.0, 2.5]])


def test_sigma_to_hybrid():
    # A field linear in pressure stays exact: sigma and hybrid both give p.
    ps = np.array([[100000.0, 85000.0]])
    sig = np.linspace(0.005, 1.0, 40)
    p_sig = sig[:, None] * ps[0][None, :]
    values = (2.0 + p_sig / 1000.0)[None]
    hyam = np.array([0.01, 0.1, 0.2, 0.1, 0.0])
    hybm = np.array([0.0, 0.1, 0.4, 0.8, 0.98])
    r = V.interp_sigma_to_hybrid(values, sig, ps, hyam, hybm, 1e5)
    p_h = V.pressure_at_hybrid_levels(ps[0], hyam, hybm, 1e5)
    assert np.allclose(r[0], 2.0 + p_h / 1000.0)


def test_detect_levels():
    import fake_xr
    import test_slicing as TS
    lev = np.array([3.6, 300.0, 992.0])
    ds = fake_xr.Dataset({
        "T": TS.DA(np.zeros((1, 3, 2, 2)), ("time", "lev", "lat", "lon")),
        "PS": TS.DA(np.full((1, 2, 2), 1e5), ("time", "lat", "lon"), {"units": "Pa"}),
        "hyam": TS.DA(np.array([0.003, 0.2, 0.0]), ("lev",)),
        "hybm": TS.DA(np.array([0.0, 0.1, 0.99]), ("lev",)),
        "P0": TS.DA(np.array(100000.0), ()),
        "lev": TS.DA(lev, ("lev",), {"standard_name": HYB, "units": "level",
                                     "formula_terms": "a: hyam b: hybm p0: P0 ps: PS"})},
        coords={"lev": TS.DA(lev, ("lev",), {"standard_name": HYB,
                                             "formula_terms": "a: hyam b: hybm p0: P0 ps: PS"})})
    L = V.detect_levels(ds, "lev")
    assert L.kind == "hybrid" and L.ps_name == "PS" and L.p0 == 1e5
    assert np.allclose(L.a, [0.003, 0.2, 0.0]) and L.describe().startswith("hybrid")
    # ap (Pa) and b, as CMIP and CDO write them.
    ds2 = fake_xr.Dataset({
        "ps": TS.DA(np.full((1, 2, 2), 1e3), ("time", "lat", "lon"), {"units": "hPa"}),
        "ap": TS.DA(np.array([300.0, 20000.0, 0.0]), ("lev",), {"units": "Pa"}),
        "b": TS.DA(np.array([0.0, 0.1, 0.99]), ("lev",)),
        "lev": TS.DA(lev, ("lev",), {"formula_terms": "ap: ap b: b ps: ps"})})
    L2 = V.detect_levels(ds2, "lev")
    assert L2.kind == "hybrid" and L2.p0 == 1.0 and np.allclose(L2.a, [300, 20000, 0])
    ps, _ = V.ps_in_pa(ds2["ps"].values, "hPa")
    assert np.allclose(ps, 1e5)
    # Pressure levels in hPa.
    ds3 = fake_xr.Dataset({"plev": TS.DA(np.array([1000.0, 500.0]), ("plev",),
                                         {"units": "hPa"})})
    L3 = V.detect_levels(ds3, "plev")
    assert L3.kind == "pressure" and np.allclose(L3.values, [1e5, 5e4])
    # Sigma, with a model top.
    ds4 = fake_xr.Dataset({
        "PS": TS.DA(np.full((1, 2), 1e5), ("time", "x")),
        "PTOP": TS.DA(np.array(5000.0), (), {"units": "Pa"}),
        "sigma": TS.DA(np.array([0.1, 0.5, 1.0]), ("sigma",),
                       {"standard_name": "atmosphere_sigma_coordinate",
                        "formula_terms": "sigma: sigma ps: PS ptop: PTOP"})})
    L4 = V.detect_levels(ds4, "sigma")
    p = V.pressure_at_hybrid_levels(np.array([1e5]), L4.a, L4.b, L4.p0)[:, 0]
    assert np.allclose(p, 5000 + np.array([0.1, 0.5, 1.0]) * 95000)
    with pytest.raises(ValueError):
        V.detect_levels(fake_xr.Dataset({"z": TS.DA(np.arange(3.0), ("z",))}), "z")


HYB = "atmosphere_hybrid_sigma_pressure_coordinate"


def test_options_levels():
    o = V.VerticalOptions.from_dict({"levels": "850, 500 250", "method": "?"})
    assert np.allclose(o.new_levels_pa(), [85000, 50000, 25000]) and o.method == "linear"
    assert V.VerticalOptions().new_levels_pa().size == 21
    with pytest.raises(ValueError):
        V.VerticalOptions(levels="850, x").new_levels_pa()
    assert V.guess_variable("T", "", "K") == "temperature"
    assert V.guess_variable("Z3", "", "m") == "geopotential"
    assert V.guess_variable("Q", "", "kg/kg") == "other"
