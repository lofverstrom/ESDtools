"""Unit conversions and pre-processing steps (numpy only)."""
from __future__ import annotations

import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from esdtools.core import preprocess as P  # noqa: E402
from esdtools.core import units as U  # noqa: E402


def _close(a, b):
    return abs(a - b) <= 1e-9 * max(1.0, abs(b))


def test_conversions_both_ways():
    pairs = [("K", "degC", 300.0, 26.85), ("cm/s", "m/s", 250.0, 2.5),
             ("g/g", "g/kg", 0.012, 12.0), ("Sv", "kg/s", 1.0, 1.025e9),   # sea water
             ("m/s precip", "mm/day", 1e-8, 0.864), ("kg/m2/s", "mm/day", 1e-5, 0.864),
             ("Pa", "hPa", 101325.0, 1013.25)]
    for src, dst, value, expected in pairs:
        s, o = U.conversion(src, dst)
        assert _close(value * s + o, expected), (src, dst)
        s, o = U.conversion(dst, src)                       # and back
        assert _close(expected * s + o, value), (dst, src)


def test_chained_and_impossible():
    s, o = U.conversion("K", "degF")
    assert _close(273.15 * s + o, 32.0)
    assert U.conversion("K", "m/s") is None
    assert _close(U.conversion("Sv", "kg/s", density=1000.0)[0], 1e9)   # fresh water


def test_recognise():
    assert U.recognise("m s-1") == "m/s"
    assert U.recognise("m s-1", "precipitation") == "m/s precip"
    assert U.recognise("kg m-2 s-1") == "kg/m2/s"
    assert U.recognise("degrees_C") in ("degC",)
    assert U.recognise("Kelvin") == "K"
    assert U.recognise("furlongs") is None
    assert "mm/day" in U.targets("kg/m2/s")


def test_apply_units_and_anomalies():
    lat = np.array([-60.0, 0.0, 60.0])
    lon = np.arange(0.0, 360.0, 90.0)
    z = np.array([[1, 2, 3, 4], [5, 5, 5, 5], [0, 0, 0, 8.0]]) + 273.15
    out, label, done, problem = P.apply(z, lon, lat, "K", {"unit_to": "degC"})
    assert label == "°C" and not problem and _close(out[1, 0], 5.0)
    out = P.apply(z, lon, lat, "K", {"anomaly": "zonal"})[0]
    assert np.allclose(out.mean(axis=1), 0.0)
    out = P.apply(z, lon, lat, "K", {"anomaly": "global"})[0]
    assert abs(P.global_mean(out, lon, lat)) < 1e-9
    out = P.apply(z, lon, lat, "K", {"anomaly": "meridional"})[0]
    w = np.cos(np.deg2rad(lat))[:, None]
    assert np.allclose((out * w).sum(axis=0), 0.0)
    out = P.apply(z, lon, lat, "K", {"anomaly": "time", "unit_to": "degC"}, time_mean=z)[0]
    assert np.allclose(out, 0.0)
    _o, _l, _d, problem = P.apply(z, lon, lat, "furlongs", {"unit_to": "degC"})
    assert problem


def test_zonal_mean_on_scattered_points():
    rng = np.random.default_rng(0)
    lat = rng.uniform(-80, 80, 2000)
    lon = rng.uniform(0, 360, 2000)
    z = lat * 2.0 + np.sin(np.deg2rad(lon))
    out = P.apply(z, lon, lat, "", {"anomaly": "zonal"})[0]
    assert np.abs(out).max() < 3.5            # the latitude dependence is gone


def test_vectors_keep_their_direction():
    u, v = np.ones((2, 3)), np.ones((2, 3))
    lat, lon = np.array([0.0, 10.0]), np.array([0.0, 10.0, 20.0])
    nu, nv, label, _d, problem = P.apply_vector(u, v, lon, lat, "cm/s", {"unit_to": "m/s"})
    assert label == "m/s" and np.allclose(nu, 0.01) and np.allclose(nv, 0.01)
    nu, nv, _l, _d, problem = P.apply_vector(u, v, lon, lat, "degC", {"unit_to": "K"})
    assert problem and np.allclose(nu, 1.0)                # an offset isn't applied


def test_is_active():
    assert not P.is_active({}) and P.is_active({"anomaly": "zonal"})


def test_value_masks():
    lat = np.array([0.0, 10.0])
    lon = np.array([0.0, 10.0, 20.0])
    z = np.array([[1.0, 5.0, 9.0], [2.0, 6.0, 10.0]])
    out = P.apply(z, lon, lat, "", {"mask_below": 2.0, "mask_above": 9.0})[0]
    assert np.isnan(out[0, 0]) and np.isnan(out[1, 2]) and out[1, 0] == 2.0 and out[0, 2] == 9.0
    # Cutoffs are in the converted units, and the anomaly ignores masked points.
    out = P.apply(z + 273.15, lon, lat, "K", {"unit_to": "degC", "mask_above": 6.0,
                                              "anomaly": "global"})[0]
    assert np.isnan(out[0, 2]) and abs(np.nanmean(out)) < 3


def test_variable_masks():
    z = np.arange(6.0).reshape(2, 3)
    lat, lon = np.array([0.0, 10.0]), np.array([0.0, 10.0, 20.0])
    land = np.array([[1.0, 0.0, 1.0], [0.2, 0.9, np.nan]])
    out = P.apply(z, lon, lat, "", {"mask_var": "LANDFRAC"}, mask=land)[0]
    assert np.isnan(out).tolist() == [[False, True, False], [True, False, True]]
    out = P.apply(z, lon, lat, "", {"mask_var": "LANDFRAC", "mask_rule": "lt"}, mask=land)[0]
    assert np.isnan(out).tolist() == [[True, False, True], [False, True, True]]
    out = P.apply(z, lon, lat, "", {"mask_var": "LANDFRAC", "mask_rule": "valid"}, mask=land)[0]
    assert np.isnan(out).sum() == 1
    _o, _l, _d, problem = P.apply(z, lon, lat, "", {"mask_var": "X"}, mask=np.ones((3, 3)))
    assert problem
