"""Climate Analysis, Circulation & wave fluxes (headless): the streamfunction
and velocity potential of a wind made of known ones, the geostrophic
streamfunction, the mass streamfunction of a known [v], the Eliassen–Palm
flux of waves with known eddy fluxes, and the Plumb and Takaya–Nakamura
fluxes of a zonal wave (exact, phase-independent values); companion fields
found in the same file, in another dataset, or named."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fake_pyside6 as F; F.install()  # noqa: E702,E401
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
os.chdir(ROOT)
import numpy as np  # noqa: E402
import matplotlib  # noqa: E402
matplotlib.use("Agg")
import test_slicing as TS  # noqa: E402
from esdtools.core import data_model as dm  # noqa: E402
from esdtools.tools.analysis import app as A  # noqa: E402
from esdtools.tools.analysis import catalog as cat  # noqa: E402
from esdtools.tools.analysis import preview  # noqa: E402
from esdtools.tools.analysis.compute import dynamics as Dy  # noqa: E402

A_M = 6.371e6
G = Dy.G
LAT_U = {"units": "degrees_north", "standard_name": "latitude"}
LON_U = {"units": "degrees_east", "standard_name": "longitude"}
LEV_U = {"units": "hPa", "standard_name": "air_pressure", "positive": "down", "axis": "Z"}
LAT = np.arange(87.5, -90, -5.0)                 # north to south, as ERA5
LON = np.arange(0, 360, 5.0)
LEV = np.array([1000, 850, 700, 500, 300, 200, 100, 50.0])
NT = 2


def times(n=NT):
    return np.array([f"2000-{m:02d}-15" for m in range(1, n + 1)], dtype="datetime64[ns]")


def coords():
    return {"time": TS.DA(times(), ("time",), {"axis": "T"}),
            "plev": TS.DA(LEV, ("plev",), LEV_U),
            "lat": TS.DA(LAT, ("lat",), LAT_U),
            "lon": TS.DA(LON, ("lon",), LON_U)}


def grid4():
    T, P, LA, LO = np.meshgrid(np.arange(NT), LEV * 100, np.radians(LAT), np.radians(LON),
                               indexing="ij")
    return T, P, LA, LO


def helmholtz_wind():
    """(u, v, ψ, χ): ψ and χ known (in m² s⁻¹), the same at every level times a factor."""
    T, P, LA, LO = grid4()
    s, c = np.sin(LA), np.cos(LA)
    K = A_M * A_M * 1e-5 * (1 + P / 1e5)
    psi = K * (s * c * np.cos(LO) + 0.3 * (3 * s * s - 1))
    chi = 0.1 * K * s * c * c * np.sin(2 * LO)
    u = -K * ((c * c - s * s) * np.cos(LO) + 1.8 * s * c) / A_M \
        + 0.1 * K * s * c * 2 * np.cos(2 * LO) / A_M
    v = K * (-s * np.sin(LO)) / A_M + 0.1 * K * (c ** 3 - 2 * s * s * c) * np.sin(2 * LO) / A_M
    return u, v, psi, chi


KAPPA = Dy.KAPPA
AMP_U, AMP_V, AMP_T, ALPHA, BETA, K_WAVE = 8.0, 5.0, 3.0, 0.6, 0.2, 3
GAMMA = 1.0e-3                                    # −∂θ̄/∂p (K Pa⁻¹)


def ep_fields():
    """Waves with known eddy fluxes: [u′v′] = AuAv cos α s² / 2, [v′θ′] =
    AvAθ cos(α−β) s² / 2 (s = cos² φ), on no mean wind; θ̄ linear in p."""
    T, P, LA, LO = grid4()
    s = np.cos(LA) ** 2
    exner = (P / 1e5) ** KAPPA
    theta_bar = 300.0 + GAMMA * (1e5 - P)
    u = AMP_U * s * np.cos(K_WAVE * LO)
    v = AMP_V * s * np.cos(K_WAVE * LO + ALPHA)
    theta = theta_bar + AMP_T * s * np.cos(K_WAVE * LO + BETA)
    t = theta * exner
    w = 0.0 * u
    return u, v, t, w


Z_AMP, K_Z = 60.0, 2


def z_fields():
    """Geopotential height: an isothermal (250 K) basic state and a zonal
    wave whose sign flips between the two steps (its time mean: none)."""
    T, P, LA, LO = grid4()
    z0 = -Dy.R_D * 250.0 / G * np.log(P / 1e5)
    amp = Z_AMP * np.sin(2 * LA) ** 2 * (1 + P / 1e5)
    sign = np.where(T == 0, 1.0, -1.0)
    return z0 + sign * amp * np.cos(K_Z * LO), amp


def close(got, want, tol, what=""):
    got = np.asarray(got, float)
    want = np.broadcast_to(np.asarray(want, float), got.shape)
    ok = np.isfinite(got) & np.isfinite(want)
    assert ok.mean() > 0.5, (what, ok.mean())
    err = np.abs(got[ok] - want[ok]).max() / np.abs(want[ok]).max()
    assert err < tol, (what, err)
    return err


@TS.with_xr
def main():
    import fake_xr
    assert cat.TOPICS_BY_KEY["circulation"].analyses == (
        "streamfunction", "mass_streamfunction", "ep_flux", "wave_activity")
    w = A.ClimateAnalysis(grouped=True)
    store = w.session.store
    dims = ("time", "plev", "lat", "lon")
    u, v, psi, chi = helmholtz_wind()
    eu, ev, et, ew = ep_fields()
    z, z_amp = z_fields()
    files = {
        "wind.nc": {"u": (u, "m s-1"), "v": (v, "m s-1")},
        "ep.nc": {"ua": (eu, "m s-1"), "va": (ev, "m s-1"), "wap": (ew, "Pa s-1")},
        "ta.nc": {"ta": (et, "K")},
        "zg.nc": {"zg": (z, "m"), "ua": (10.0 + 0 * z, "m s-1"), "va": (0 * z, "m s-1")},
    }
    items = {}
    for path, fields in files.items():
        ds = fake_xr.Dataset({k: TS.DA(val, dims, {"units": un})
                              for k, (val, un) in fields.items()}, coords=coords())
        info = dm.DatasetInfo(path=path, dataset=ds, format="NetCDF")
        for name in fields:
            info.variables[name] = dm.describe_variable(ds, name)
        info.raw_dataset = ds
        store._open[dm.normalize_path(path)] = info
    for path, name in (("wind.nc", "u"), ("ep.nc", "ua"), ("ta.nc", "ta"), ("zg.nc", "zg"),
                       ("ep.nc", "va")):
        items[(path, name)] = w.data_page.add_dataset(path, name).item
    assert store.get("wind.nc").variables["u"].level_dim == "plev"

    def run(key, inp, options, name, expect_fail=""):
        w.show_tool(key)
        page = w.page(key)
        page.refresh_inputs()
        page.select_input(inp.name)
        page.options.set_values(options)
        page.output_name.setText(name)
        n = len(w.session.results)
        page.run(wait=True)
        if expect_fail:
            assert len(w.session.results) == n, name
            assert expect_fail in page.run_note.text(), page.run_note.text()
            return None
        assert len(w.session.results) == n + 1, (name, page.run_note.text())
        res = w.session.results[-1]
        for i in [None] + list(range(preview.result_plots(res))):
            assert preview.render_result(res, 520, 380, i)[:4] == b"\x89PNG", (name, i)
        return res

    w.show_tool("streamfunction")
    topic = w._tool_pages["circulation"]
    assert topic.current == "streamfunction" and "Coming soon" not in topic.about.text()

    # ψ and χ: v found in the same file; every level (no level chosen).
    res = run("streamfunction", items[("wind.nc", "u")], {"source": "wind", "winds": True},
              "psi chi")
    d = res.data
    wts = np.cos(np.radians(LAT))[:, None]

    def demean(x):                                 # ψ, χ: up to a constant per level
        x = np.asarray(x, float)
        return x - (x * wts).sum(axis=(-2, -1), keepdims=True) / (wts.sum() * LON.size)
    close(demean(d["psi"].values), demean(psi), 3e-3, "psi")  # 5° grid: second order
    close(demean(d["chi"].values), demean(chi), 2.5e-2, "chi")
    close(d["u_rot"].values + d["u_div"].values, u, 2e-2, "u back")
    assert d["psi"].dims == dims and d["psi"].attrs["units"] == "m2 s-1"
    assert "% (rms)" in res.summary and res.main == "psi"
    # v named instead (a variable of the file) – the same.
    res2 = run("streamfunction", items[("wind.nc", "u")], {"v_name": "v", "winds": False},
               "psi chi named")
    assert np.allclose(res2.data["psi"].values, d["psi"].values)
    assert "u_rot" not in res2.data.variables
    # Not global: said.
    page = w.page("streamfunction")
    run("streamfunction", items[("ep.nc", "va")], {"v_name": "nothing"}, "bad",
        expect_fail="nothing")
    page.options.set_values({"v_name": ""})

    # The geostrophic streamfunction: Φ/f of the height times g.
    res = run("streamfunction", items[("zg.nc", "zg")],
              {"source": "geopotential", "height": "auto", "f_kind": "local",
               "min_lat": 10.0}, "psi g")
    f = 2 * Dy.OMEGA * np.sin(np.radians(LAT))[:, None]
    want = np.where(np.abs(LAT)[:, None] < 10, np.nan, z * G / f)
    got = res.data["psi_g"].values
    assert np.allclose(got, want, equal_nan=True, rtol=1e-12)
    assert "height" in res.summary
    res = run("streamfunction", items[("zg.nc", "zg")],
              {"source": "geopotential", "f_kind": "constant", "f0_lat": 45.0}, "psi g0")
    assert np.allclose(res.data["psi_g"].values, z * G / (2 * Dy.OMEGA * np.sin(np.pi / 4)))
    w.page("streamfunction").options.set_values({"source": "wind", "f_kind": "local"})

    # The mass streamfunction of [v] = V0 sin 2φ h(p), h linear from 1 at the
    # top level to −1 at the lowest: Ψ exact for the trapezoids.
    p1, pn = LEV.min() * 100, LEV.max() * 100
    T_, P, LA, LO = grid4()
    hp = 1 - 2 * (P - p1) / (pn - p1)
    vm = 3.0 * np.sin(2 * LA) * hp + 2.0 * np.cos(LO)          # the cos λ part averages out
    ds = fake_xr.Dataset({"v": TS.DA(vm, dims, {"units": "m s-1"})}, coords=coords())
    info = dm.DatasetInfo(path="vm.nc", dataset=ds, format="NetCDF")
    info.variables["v"] = dm.describe_variable(ds, "v")
    info.raw_dataset = ds
    store._open[dm.normalize_path("vm.nc")] = info
    vitem = w.data_page.add_dataset("vm.nc", "v").item
    res = run("mass_streamfunction", vitem, {"integrate": "top"}, "mpsi")
    pp = LEV[:, None] * 100
    integral = p1 + (pp - p1) - (pp - p1) ** 2 / (pn - p1)
    want = 2 * np.pi * A_M * np.cos(np.radians(LAT)) / G * 3.0 * np.sin(
        2 * np.radians(LAT)) * integral
    close(res.data["mpsi"].values[0], want, 1e-9, "mpsi")
    assert res.data["mpsi"].dims == ("time", "plev", "lat")
    res = run("mass_streamfunction", vitem, {"integrate": "bottom"}, "mpsi bottom")
    close(res.data["mpsi"].values[0], want - want[0:1], 1e-9, "mpsi bottom")

    # The EP flux: the input u, v and ω in the file, T in another dataset.
    res = run("ep_flux", items[("ep.nc", "ua")], {"form": "qg"}, "ep qg")
    d = res.data
    phi = np.radians(LAT)
    s2 = np.cos(phi) ** 4
    uv = AMP_U * AMP_V * np.cos(ALPHA) * s2 / 2
    vth = AMP_V * AMP_T * np.cos(ALPHA - BETA) * s2 / 2
    fphi = -A_M * np.cos(phi) * uv
    fp = A_M * np.cos(phi) * 2 * Dy.OMEGA * np.sin(phi) * vth / (-GAMMA)
    close(d["uv_eddy"].values[0], np.broadcast_to(uv, (LEV.size, LAT.size)), 1e-9, "u'v'")
    close(d["ep_fphi"].values[0], np.broadcast_to(fphi, (LEV.size, LAT.size)), 1e-6, "Fphi")
    close(d["ep_fp"].values[0], np.broadcast_to(fp, (LEV.size, LAT.size)), 1e-6, "Fp")
    # Its divergence: Fp doesn't change with p, so ∇·F = (a cos φ)⁻¹ ∂(Fφ cos φ)/∂φ.
    want = np.gradient(fphi * np.cos(phi), phi) / (A_M * np.cos(phi))
    close(d["ep_div"].values[0][:, 2:-2], np.broadcast_to(want, (LEV.size, LAT.size))[:, 2:-2],
          2e-2, "div")
    assert np.allclose(d["ep_accel"].values, d["ep_div"].values
                       / (A_M * np.cos(phi)) * 86400, equal_nan=True)
    # The primitive-equation form: with no mean wind and ω = 0 the same Fφ, and
    # Fp with f less the (zero) shear of the mean wind: the same.
    res = run("ep_flux", items[("ep.nc", "ua")], {"form": "full"}, "ep full")
    assert np.allclose(res.data["ep_fphi"].values, d["ep_fphi"].values, equal_nan=True)
    assert np.allclose(res.data["ep_fp"].values, d["ep_fp"].values, equal_nan=True,
                       rtol=1e-9, atol=1e-6 * np.nanmax(np.abs(fp)))
    assert "u′ω′" not in res.summary
    # No temperature: said.
    run("ep_flux", items[("ep.nc", "ua")], {"t_name": "missing_t"}, "ep none",
        expect_fail="missing_t")
    w.page("ep_flux").options.set_values({"t_name": ""})

    # Plumb's flux of the zonal wave (each step): Fx = (p/p0) Aψ² k² / (2 a² cos φ),
    # Fy = Fz = 0 exactly (the wave's phase drops out).
    zi = items[("zg.nc", "zg")]
    res = run("wave_activity", zi, {"flux": "plumb", "of": "each", "min_lat": 10.0},
              "plumb")
    d = res.data
    fcor = 2 * Dy.OMEGA * np.sin(phi)[None, :, None]
    a_psi = G * z_amp[0] / fcor
    dlam = np.radians(5.0)
    k_eff = np.sin(K_Z * dlam) / dlam                  # centred differences' wavenumber
    fx = (LEV[:, None, None] / 1000) * a_psi ** 2 * k_eff ** 2 / (
        2 * A_M ** 2 * np.cos(phi)[None, :, None])
    fx = np.where(np.abs(LAT)[None, :, None] < 10, np.nan, fx)
    close(d["fx"].values[0], np.broadcast_to(fx, d["fx"].values[0].shape), 1e-9, "Plumb Fx")
    assert np.nanmax(np.abs(d["fy"].values)) < 1e-9 * np.nanmax(np.abs(fx))
    assert np.nanmax(np.abs(d["fz"].values)) < 1e-9 * np.nanmax(np.abs(fx))
    n2 = d["n2"].values
    close(n2, Dy.R_D * KAPPA * 250.0 / 7000.0 ** 2, 2e-2, "N2")
    assert set(("fx", "fy", "fz", "div_h", "div", "psi_prime")) <= set(d.data_vars)
    # Takaya–Nakamura with a uniform westerly basic flow (u = 10 m/s, v = 0, found
    # in the file) and the time mean as the basic state: the same as Plumb's.
    res = run("wave_activity", zi, {"flux": "tn", "of": "each", "basic": "mean",
                                    "min_u": 5.0}, "tn")
    for k in ("fx", "fy", "fz", "div_h", "div"):
        assert np.allclose(res.data[k].values, d[k].values, equal_nan=True,
                           atol=1e-9 * np.nanmax(np.abs(fx))), k
    # Easterlies under the threshold: all missing.
    res = run("wave_activity", zi, {"flux": "tn", "min_u": 20.0}, "tn masked")
    assert not np.isfinite(res.data["fx"].values).any() and "under 20" in res.summary
    # The mean of the steps: the anomalies cancel, so nothing.
    res = run("wave_activity", zi, {"flux": "tn", "of": "mean", "min_u": 5.0}, "tn mean")
    assert res.data["fx"].sizes["time"] == 1
    assert np.nanmax(np.abs(res.data["fx"].values)) < 1e-9 * np.nanmax(np.abs(fx))


main()
print("ANALYSIS CIRCULATION OK")
os._exit(0)
