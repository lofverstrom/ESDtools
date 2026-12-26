"""Climate Analysis: the circulation and its waves (compute/dynamics.py):
streamfunction and velocity potential against known ones (second-order
convergence, with and without points at the poles), the geostrophic and
mass streamfunctions, the Eliassen–Palm flux of waves with known eddy fluxes,
and the Plumb and Takaya–Nakamura fluxes of a zonal wave."""
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from esdtools.tools.analysis.compute import dynamics as D  # noqa: E402

A = 6.371e6


def known_wind(lat, lon):
    LA, LO = np.meshgrid(np.radians(lat), np.radians(lon), indexing="ij")
    s, c = np.sin(LA), np.cos(LA)
    K = A * A * 1e-5
    psi = K * (s * c * np.cos(LO) + 0.3 * (3 * s * s - 1))
    chi = 0.1 * K * s * c * c * np.sin(2 * LO)
    u = -K * ((c * c - s * s) * np.cos(LO) + 1.8 * s * c) / A + 0.2 * K * s * c * np.cos(2 * LO) / A
    v = -K * s * np.sin(LO) / A + 0.1 * K * (c ** 3 - 2 * s * s * c) * np.sin(2 * LO) / A
    return u, v, psi, chi, np.cos(LA)


def _err(got, want, w):
    def dm(x):
        return x - (x * w).sum() / w.sum()
    return np.abs(dm(got) - dm(want)).max() / np.abs(want).max()


@pytest.mark.parametrize("poles", [True, False])
def test_helmholtz_second_order(poles):
    errs = []
    for d in (5.0, 2.5):
        lat = np.linspace(-90, 90, int(180 / d) + 1) if poles else \
            np.arange(90 - d / 2, -90, -d)
        lon = np.arange(0, 360, d)
        u, v, psi, chi, w = known_wind(lat, lon)
        r = D.HelmholtzSolver(lat, lon, A).solve(u[None], v[None])
        errs.append((_err(r["psi"][0], psi, w), _err(r["chi"][0], chi, w)))
        back = r["u_rot"][0] + r["u_div"][0]
        assert np.nanmax(np.abs(back - u)) < 2e-2 * np.abs(u).max()
    (p5, c5), (p25, c25) = errs
    assert p25 < 1e-3 and c25 < 6e-3
    assert p5 / p25 > 3.5 and c5 / c25 > 3.5, "second order"


def test_helmholtz_needs_a_global_grid():
    lat, lon = np.arange(-60, 61, 5.0), np.arange(0, 180, 5.0)
    with pytest.raises(ValueError, match="global"):
        D.HelmholtzSolver(lat, lon, A)
    lat, lon = np.arange(-30, 31, 5.0), np.arange(0, 360, 5.0)
    with pytest.raises(ValueError, match="pole to pole"):
        D.HelmholtzSolver(lat, lon, A)
    lat, lon = np.arange(-87.5, 90, 5.0), np.arange(0, 360, 5.0)
    u = np.zeros((1, lat.size, lon.size))
    u[0, 3, 4] = np.nan
    with pytest.raises(ValueError, match="missing"):
        D.HelmholtzSolver(lat, lon, A).solve(u, u)


def test_westward_longitudes_and_solid_rotation():
    lat, lon = np.arange(-87.5, 90, 5.0), np.arange(355, -1, -5.0)
    u, v, psi, chi, w = known_wind(lat, lon)
    r = D.HelmholtzSolver(lat, lon, A).solve(u[None], v[None])
    assert _err(r["psi"][0], psi, w) < 3e-3


def test_geopotential_and_geostrophic():
    z = np.array([5500.0, 5600.0])
    phi, how = D.geopotential(z, "m")
    assert np.allclose(phi, z * D.G) and "height" in how
    assert D.geopotential(z * D.G, "m2 s-2")[1] == "geopotential"
    assert np.allclose(D.geopotential(z / 10, "dam")[0], z * D.G)
    assert np.allclose(D.geopotential(z, "", "auto")[0], z * D.G)      # by size
    lat = np.array([-45.0, 5.0, 45.0])
    g = D.geostrophic_streamfunction(np.ones(3), lat, min_lat=10)
    assert np.isnan(g[1]) and np.isclose(g[2], 1 / (2 * D.OMEGA * np.sin(np.pi / 4)))
    assert np.allclose(D.geostrophic_streamfunction(np.ones(3), lat, f0_lat=45.0), g[2])
    with pytest.raises(ValueError):
        D.geostrophic_streamfunction(np.ones(3), lat, f0_lat=0.0)


def test_pressure_units():
    assert np.allclose(D.pressure_pa([1000, 500], "hPa"), [1e5, 5e4])
    assert np.allclose(D.pressure_pa([1e5, 5e4], "Pa"), [1e5, 5e4])
    assert np.allclose(D.pressure_pa([1000, 500], ""), [1e5, 5e4])
    with pytest.raises(ValueError, match="pressure"):
        D.pressure_pa([1, 2, 3], "m")


def test_mass_streamfunction_exact_and_missing():
    p = np.array([100.0, 300, 500, 700, 850, 1000]) * 100     # top first
    lat = np.array([-30.0, 0.0, 30.0])
    h = 1 - 2 * (p - p[0]) / (p[-1] - p[0])
    vbar = np.sin(np.radians(2 * lat))[None, :] * h[:, None]
    psi = D.mass_streamfunction(vbar[None], p, lat, A)
    integral = p[0] + (p - p[0]) - (p - p[0]) ** 2 / (p[-1] - p[0])
    want = 2 * np.pi * A * np.cos(np.radians(lat)) / D.G * np.sin(np.radians(2 * lat)) \
        * integral[:, None]
    assert np.allclose(psi[0], want)
    # Bottom first: the same; under the ground: missing, nothing added.
    assert np.allclose(D.mass_streamfunction(vbar[None, ::-1], p[::-1], lat, A)[0, ::-1], want)
    vb = vbar.copy()
    vb[-1, 0] = np.nan
    got = D.mass_streamfunction(vb[None], p, lat, A)[0]
    assert np.isnan(got[-1, 0]) and np.allclose(got[:-1], want[:-1])


def test_ep_flux_of_known_waves():
    p = np.array([1000.0, 850, 700, 500, 300, 200]) * 100
    lat = np.arange(-80, 81, 10.0)
    lon = np.arange(0, 360, 10.0)
    P, LA, LO = np.meshgrid(p, np.radians(lat), np.radians(lon), indexing="ij")
    s = np.cos(LA) ** 2
    u = 6 * s * np.cos(2 * LO)
    v = 4 * s * np.cos(2 * LO + 0.5)
    theta = 300 + 1e-3 * (1e5 - P) + 2 * s * np.cos(2 * LO + 0.1)
    t = theta * (P / D.P0) ** D.KAPPA
    r = D.ep_flux(u[None], v[None], t[None], p, lat, A, form="qg")
    phi = np.radians(lat)
    uv = 6 * 4 * np.cos(0.5) * np.cos(phi) ** 4 / 2
    vt = 4 * 2 * np.cos(0.4) * np.cos(phi) ** 4 / 2
    assert np.allclose(r["uv"][0], uv)
    assert np.allclose(r["fphi"][0], -A * np.cos(phi) * uv)
    assert np.allclose(r["fp"][0], A * np.cos(phi) * 2 * D.OMEGA * np.sin(phi) * vt / -1e-3)
    full = D.ep_flux(u[None], v[None], t[None], p, lat, A, form="full")
    assert np.allclose(full["fp"][0], r["fp"][0]) and np.allclose(full["fphi"][0], r["fphi"][0])
    # A mean wind adds its shear terms (Fφ: [u]_p [v′θ′]/θ_p).
    u2 = u + 1e-4 * (1e5 - P)                                  # ∂[u]/∂p = −1e-4
    full2 = D.ep_flux(u2[None], v[None], t[None], p, lat, A, form="full")
    assert np.allclose(full2["fphi"][0], A * np.cos(phi) * (-1e-4 * vt / -1e-3 - uv))
    assert np.allclose(full["accel"], full["div"] / (A * np.cos(phi)), equal_nan=True)
    with pytest.raises(ValueError, match="three"):
        D.ep_flux(u[None, :2], v[None, :2], t[None, :2], p[:2], lat, A)


def zonal_wave(p, lat, lon, k=3):
    P, LA, LO = np.meshgrid(p, np.radians(lat), np.radians(lon), indexing="ij")
    amp = 1e7 * np.sin(2 * LA) ** 2 * (1 + P / 1e5)
    return amp * np.cos(k * LO), amp


def test_plumb_flux_of_a_zonal_wave_and_tn_reduces_to_it():
    p = np.array([1000.0, 850, 700, 500, 300, 200, 100]) * 100
    lat, lon = np.arange(-80, 81, 5.0), np.arange(0, 360, 5.0)
    psi, amp = zonal_wave(p, lat, lon)
    sph = D.Sphere(lat, lon, A)
    n2 = np.full(p.size, 1e-4)
    plumb = D.wave_activity_flux(psi[None], sph, p, n2)
    k_eff = np.sin(3 * np.radians(5.0)) / np.radians(5.0)
    want = (p / D.P0)[:, None, None] * amp ** 2 * k_eff ** 2 / (
        2 * A * A * np.cos(np.radians(lat))[None, :, None])
    assert np.allclose(plumb["fx"][0], want)
    assert np.abs(plumb["fy"]).max() < 1e-9 * want.max()
    assert np.abs(plumb["fz"]).max() < 1e-9 * want.max()
    # Fx doesn't change along a latitude: no zonal divergence; ∂(Fy cos φ) = 0.
    assert np.abs(plumb["div_h"]).max() < 1e-12
    tn = D.wave_activity_flux(psi[None], sph, p, n2, basic_u=np.full(psi[None].shape, 12.0),
                              basic_v=np.zeros(psi[None].shape))
    for k in ("fx", "fy", "fz", "div_h", "div"):
        assert np.allclose(tn[k], plumb[k], atol=1e-12 * want.max()), k
    # One level: the horizontal part alone.
    one = D.wave_activity_flux(psi[None, 4], sph, np.array([p[4]]), None)
    assert np.allclose(one["fx"][0], want[4]) and np.isnan(one["fz"]).all()


def test_tn_vertical_flux_of_a_tilted_wave():
    """A wave tilting westward with height on a westerly flow: the upward
    part has the sign and size of Plumb's formula for it."""
    p = np.geomspace(1e5, 1e4, 15)
    lat, lon = np.arange(30, 71, 2.5), np.arange(0, 360, 2.5)
    P, LA, LO = np.meshgrid(p, np.radians(lat), np.radians(lon), indexing="ij")
    z = D.log_height(P)
    m = 1 / 7000.0
    amp = 1e7
    psi = amp * np.cos(3 * LO + m * z)                 # phase lines tilt westward up
    sph = D.Sphere(lat, lon, A)
    n2 = np.full(p.size, 1e-4)
    r = D.wave_activity_flux(psi[None], sph, p, n2)
    f = 2 * D.OMEGA * np.sin(LA)
    # [ψλψz − ψψλz] = amp² k m (analytically): Fz = (p/p0) f² amp² k m / (2 N² a).
    want = (P / D.P0) * f ** 2 * amp ** 2 * 3 * m / (2 * 1e-4 * A)
    inner = (slice(None), slice(2, -2))
    got = r["fz"][0][1:-1][inner]
    assert np.all(got > 0)
    assert np.abs(got / want[1:-1][inner] - 1).max() < 0.05


def test_buoyancy_frequency_of_an_isothermal_layer():
    p = np.array([1000.0, 850, 700, 500, 300, 200, 100, 50]) * 100
    phi = (-D.R_D * 250.0 * np.log(p / D.P0))[:, None, None] * np.ones((1, 3, 4))
    n2 = D.buoyancy_frequency2(phi, p, np.ones((3, 4)))
    assert np.allclose(n2, D.R_D * D.KAPPA * 250.0 / D.SCALE_HEIGHT ** 2)


def test_options():
    o = D.DynOptions.from_dict({"flux": "plumb", "of": "x", "radius_km": "6000",
                                "unknown": 1})
    assert o.flux == "plumb" and o.of == "each" and o.radius == 6e6
    with pytest.raises(ValueError):
        D.DynOptions.from_dict({"radius_km": 0})
