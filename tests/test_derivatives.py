"""Climate Analysis: horizontal derivatives on the sphere (compute/derivatives.py),
against exact values for spherical harmonics and a solid-body rotation, on
regular, curvilinear and unstructured grids."""
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from esdtools.tools.analysis.compute import derivatives as D  # noqa: E402

A = 6.371e6


def y21(lat, lon):
    """Y₂¹-like field sin φ cos φ cos λ: ∇² = −6 f / a²."""
    p, lam = np.radians(lat), np.radians(lon)
    f = np.sin(p) * np.cos(p) * np.cos(lam)
    gx = -np.sin(p) * np.sin(lam) / A
    gy = np.cos(2 * p) * np.cos(lam) / A
    return f, gx, gy, -6 * f / A ** 2


def rel(got, want, mask=None):
    ok = np.isfinite(got) & (True if mask is None else mask)
    return np.abs(got[ok] - want[ok]).max() / np.abs(want).max()


def test_d_index_edges_and_gaps():
    x = np.arange(10.0) ** 2
    d = D.d_index(x, 0)
    assert np.allclose(d, 2 * np.arange(10.0))                  # exact for quadratics
    x[5] = np.nan
    d = D.d_index(x, 0)
    assert np.isnan(d[5]) and np.isclose(d[4], 8.0) and np.isclose(d[6], 12.0)
    assert np.allclose(D.d_index(np.sin(np.arange(8) * np.pi / 4), 0, periodic=True)[[0, 4]],
                       np.array([1, -1]) * np.sin(np.pi / 4))


def test_periodic_longitudes():
    assert D.is_periodic(np.arange(0, 360, 2.5))
    assert D.is_periodic(np.arange(-180, 180, 1.0))
    assert not D.is_periodic(np.arange(-30, 60, 1.0))


@pytest.mark.parametrize("res", [4.0, 2.0])
def test_regular_second_order(res):
    lat, lon = np.arange(-90 + res / 2, 90, res), np.arange(0, 360, res)
    LA, LO = np.meshgrid(lat, lon, indexing="ij")
    f, gx, gy, lap = y21(LA, LO)
    op = D.Operator("regular", lat, lon, D.DerivOptions())
    ex, ey = op.gradient(f[None])
    m = np.abs(LA) < 85
    assert rel(ex[0], gx, m) < 0.0005 * res ** 2
    assert rel(ey[0], gy, m) < 0.0005 * res ** 2
    assert rel(op.laplacian(f[None])[0], lap, m) < 0.001 * res ** 2


def test_regular_missing_values():
    lat, lon = np.arange(-60, 61, 2.0), np.arange(0, 360, 2.0)
    LA, LO = np.meshgrid(lat, lon, indexing="ij")
    f, gx, gy, _lap = y21(LA, LO)
    land = (LA > 0) & (LA < 20) & (LO > 100) & (LO < 140)
    fm = np.where(land, np.nan, f)
    ex, ey = D.Operator("regular", lat, lon, D.DerivOptions()).gradient(fm[None])
    assert np.isnan(ex[0][land]).all()
    assert rel(ex[0], gx, ~land) < 0.01 and rel(ey[0], gy, ~land) < 0.01


def test_solid_body_rotation_every_grid():
    lat, lon = np.arange(-88, 89, 4.0), np.arange(0, 360, 4.0)
    LA, LO = np.meshgrid(lat, lon, indexing="ij")
    u = np.cos(np.radians(LA))
    v = np.zeros_like(u)
    for kind, la, lo in (("regular", lat, lon), ("curvilinear", LA, LO)):
        k = D.Operator(kind, la, lo, D.DerivOptions(deformation=True)).kinematics(
            u[None], v[None], deformation=True)
        # (exact inside; second order in the rows at the edges)
        assert np.nanmax(np.abs(k["divergence"])) * A < 1e-9
        assert rel(k["vorticity"][0], 2 * np.sin(np.radians(LA)) / A) < 1e-5
        assert rel(k["vorticity"][0][1:-1], 2 * np.sin(np.radians(LA[1:-1])) / A) < 1e-12
        assert np.nanmax(np.abs(k["shearing"])) * A < 1e-5


def test_rotated_grid_and_grid_relative_components():
    rl, rp = np.meshgrid(np.arange(-50, 50, 2.0), np.arange(-30, 30, 2.0))
    p, lam = np.radians(rp), np.radians(rl)
    x, y, z = np.cos(p) * np.cos(lam), np.cos(p) * np.sin(lam), np.sin(p)
    t = np.radians(40)
    lat = np.degrees(np.arcsin(x * np.sin(t) + z * np.cos(t)))
    lon = np.degrees(np.arctan2(y, x * np.cos(t) - z * np.sin(t)))
    g = D.CurvilinearGrid(lat, lon, A)
    assert np.nanstd(g.angle) > 0.05                       # the axes turn across the grid
    f, gx, gy, lap = y21(lat, lon)
    op = D.Operator("curvilinear", lat, lon, D.DerivOptions())
    ex, ey = op.gradient(f[None])
    assert rel(ex[0], gx) < 2e-3 and rel(ey[0], gy) < 2e-3
    assert rel(op.laplacian(f[None])[0], lap, np.pad(np.ones((26, 46), bool), 2)) < 5e-3
    # East/north wind given along the grid's axes comes back.
    u, v = np.cos(np.radians(lat)), np.zeros_like(lat)
    c, s = np.cos(g.angle), np.sin(g.angle)
    ug, vg = u * c + v * s, -u * s + v * c
    ue, ve = op.to_earth(ug, vg)
    assert np.allclose(ue, u) and np.allclose(ve, v, atol=1e-12)


def test_mesh_least_squares():
    n = 8000
    i = np.arange(n) + 0.5
    lat = np.degrees(np.arcsin(1 - 2 * i / n))
    lon = np.degrees(np.pi * (1 + 5 ** 0.5) * i) % 360
    f, gx, gy, lap = y21(lat, lon)
    op = D.Operator("mesh", lat, lon, D.DerivOptions(neighbours=12))
    ex, ey = op.gradient(f[None])
    assert rel(ex[0], gx) < 5e-3 and rel(ey[0], gy) < 5e-3
    assert rel(op.laplacian(f[None])[0], lap) < 2e-2
    # A hole of missing values: the points around it still get a fit.
    hole = (np.abs(lat) < 10) & (np.abs(((lon + 180) % 360) - 180) < 10)
    ex, ey = op.gradient(np.where(hole, np.nan, f)[None])
    assert np.isnan(ex[0][hole]).all() and rel(ex[0], gx, ~hole) < 2e-2


def test_neighbours_surround_a_point():
    lat, lon = np.arange(-87.5, 90, 5.0), np.arange(0, 360, 5.0)
    LA, LO = np.meshgrid(lat, lon, indexing="ij")
    c = D.PointCloud(LA.ravel(), LO.ravel(), A, 12)
    # A point next to the pole has neighbours off its own latitude circle too.
    assert (LA.ravel()[c.nb[0]] != LA.ravel()[0]).any()


def test_options_and_units():
    o = D.DerivOptions.from_dict({"operation": "?", "per": "100km", "neighbours": 2})
    assert o.operation == "gradient" and o.per == "100km" and o.neighbours == 6
    assert D._per_second("m s-1") == "s-1" and D._per_second("m/s") == "s-1"
    assert D._units_per("K", "km") == "K km-1"
    with pytest.raises(ValueError):
        D.DerivOptions.from_dict({"radius_km": 0})


def test_spherical_forms_agree_with_3d_vectors():
    # The regular grid's spherical forms and the 3-D vector route agree away
    # from the poles (second order both).
    lat, lon = np.arange(-89, 90, 2.0), np.arange(0, 360, 2.0)
    LA, LO = np.meshgrid(lat, lon, indexing="ij")
    p, lam = np.radians(LA), np.radians(LO)
    u = np.cos(p) ** 2 * np.cos(3 * lam) * np.sin(p)
    v = np.sin(2 * p) * np.sin(2 * lam) * np.cos(p)
    op = D.Operator("regular", lat, lon, D.DerivOptions())
    k = op.kinematics(u[None], v[None], deformation=True)
    g = op.grid
    m = np.abs(LA) < 80
    for name, sph in (("divergence", g.divergence(u, v)), ("vorticity", g.vorticity(u, v)),
                      ("stretching", g.deformation(u, v)[0]),
                      ("shearing", g.deformation(u, v)[1])):
        assert rel(k[name][0], sph, m) < 5e-3, name
