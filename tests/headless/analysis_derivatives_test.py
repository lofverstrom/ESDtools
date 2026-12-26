"""Climate Analysis, Gradients, divergence & vorticity (headless): the gradient
and Laplacian of a known field and the divergence and vorticity of a known
wind on a regular grid, a curvilinear (rotated) grid and an unstructured
mesh, against their exact values; v as the second input; grid-relative
components turned to east and north."""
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

A_M = 6.371e6
LAT_U = {"units": "degrees_north", "standard_name": "latitude"}
LON_U = {"units": "degrees_east", "standard_name": "longitude"}


def exact(lat, lon):
    """f = cos φ cos λ, with ∇²f = −2f/a²; the wind (u, v) = (cos φ, 0) +
    a∇f: a solid-body rotation (vorticity 2 sin φ / a, no divergence) plus an
    irrotational part (divergence a∇²f = −2f/a)."""
    p, lam = np.radians(lat), np.radians(lon)
    f = np.cos(p) * np.cos(lam)
    gx, gy = -np.sin(lam), -np.sin(p) * np.cos(lam)          # a·∇f
    u = np.cos(p) + gx
    v = gy
    return {"f": f, "gx": gx / A_M, "gy": gy / A_M, "lap": -2 * f / A_M ** 2,
            "u": u, "v": v, "div": -2 * f / A_M, "vort": 2 * np.sin(p) / A_M}


def times(n=2):
    return np.array([f"2000-{m:02d}-15" for m in range(1, n + 1)], dtype="datetime64[ns]")


def regular():
    import fake_xr
    lat, lon = np.arange(-87.5, 90, 5.0), np.arange(0, 360, 5.0)
    LA, LO = np.meshgrid(lat, lon, indexing="ij")
    E = exact(LA, LO)
    st = lambda x: np.stack([x, x])  # noqa: E731
    ds = fake_xr.Dataset({k: TS.DA(st(E[k]), ("time", "lat", "lon"),
                                   {"units": "m s-1" if k in "uv" else "K"})
                          for k in ("f", "u", "v")},
                         coords={"time": TS.DA(times(), ("time",), {"axis": "T"}),
                                 "lat": TS.DA(lat, ("lat",), LAT_U),
                                 "lon": TS.DA(lon, ("lon",), LON_U)})
    return ds, E


def rotated():
    """A grid with its pole moved (2-D latitude and longitude), velocities given
    along its axes."""
    import fake_xr
    rl, rp = np.meshgrid(np.arange(-60, 60, 2.0), np.arange(-40, 40, 2.0))
    p, lam = np.radians(rp), np.radians(rl)
    x, y, z = np.cos(p) * np.cos(lam), np.cos(p) * np.sin(lam), np.sin(p)
    t = np.radians(30)
    x2, z2 = x * np.cos(t) - z * np.sin(t), x * np.sin(t) + z * np.cos(t)
    lat, lon = np.degrees(np.arcsin(z2)), np.degrees(np.arctan2(y, x2))
    E = exact(lat, lon)
    # The grid's axes: the angle of its x direction from east (worked out the
    # same way the grid's geometry gives it).
    from esdtools.tools.analysis.compute import derivatives as D
    ang = D.CurvilinearGrid(lat, lon, A_M).angle
    c, s = np.cos(ang), np.sin(ang)
    ug, vg = E["u"] * c + E["v"] * s, -E["u"] * s + E["v"] * c
    st = lambda q: np.stack([q, q])  # noqa: E731
    dims = ("time", "y", "x")
    ds = fake_xr.Dataset({
        "f": TS.DA(st(E["f"]), dims, {"units": "K", "coordinates": "nav_lat nav_lon"}),
        "uo": TS.DA(st(ug), dims, {"units": "m/s", "coordinates": "nav_lat nav_lon"}),
        "vo": TS.DA(st(vg), dims, {"units": "m/s", "coordinates": "nav_lat nav_lon"}),
    }, coords={"time": TS.DA(times(), ("time",), {"axis": "T"}),
               "nav_lat": TS.DA(lat, ("y", "x"), LAT_U),
               "nav_lon": TS.DA(lon, ("y", "x"), LON_U)})
    return ds, E


def mesh():
    import fake_xr
    n = 6000
    i = np.arange(n) + 0.5
    lat = np.degrees(np.arcsin(1 - 2 * i / n))
    lon = np.degrees(np.pi * (1 + 5 ** 0.5) * i) % 360
    E = exact(lat, lon)
    st = lambda q: np.stack([q, q])  # noqa: E731
    ds = fake_xr.Dataset({k: TS.DA(st(E[k]), ("time", "ncells"),
                                   {"units": "m s-1" if k in "uv" else "K"})
                          for k in ("f", "u", "v")},
                         coords={"time": TS.DA(times(), ("time",), {"axis": "T"}),
                                 "clat": TS.DA(lat, ("ncells",), LAT_U),
                                 "clon": TS.DA(lon, ("ncells",), LON_U)})
    return ds, E


def close(got, want, tol, mask=None):
    got = np.asarray(got, float)
    ok = np.isfinite(got) & (mask if mask is not None else True)
    assert ok.mean() > 0.8, ok.mean()
    err = np.abs(got[ok] - np.broadcast_to(want, got.shape)[ok]).max() / np.abs(want).max()
    assert err < tol, err
    return err


@TS.with_xr
def main():
    assert cat.TOPICS_BY_KEY["derivatives"].analyses == ("gradient", "kinematics")
    w = A.ClimateAnalysis(grouped=True)
    store = w.session.store
    items = {}
    for path, (ds, E), names in (("reg.nc", regular(), ("f", "u", "v")),
                                 ("rot.nc", rotated(), ("f", "uo", "vo")),
                                 ("mesh.nc", mesh(), ("f", "u", "v"))):
        info = dm.DatasetInfo(path=path, dataset=ds, format="NetCDF")
        for v in names:
            info.variables[v] = dm.describe_variable(ds, v)
        info.raw_dataset = ds
        store._open[dm.normalize_path(path)] = info
        for v in names:
            items[(path, v)] = (w.data_page.add_dataset(path, v).item, E)
    grids = {p: store.get(p).variables[n].grid for (p, n) in items}
    assert grids == {"reg.nc": "regular", "rot.nc": "curvilinear",
                     "mesh.nc": "unstructured"}, grids

    def run(key, inp, options, name, second=None):
        w.show_tool(key)
        page = w.page(key)
        page.refresh_inputs()
        page.select_input(inp.name)
        page.options.set_values(options)
        if second is not None:
            page.second_combo.setCurrentIndex(page.second_combo.findData(second.name))
            assert page.second_combo.currentData() == second.name
        page.output_name.setText(name)
        n = len(w.session.results)
        page.run(wait=True)
        assert len(w.session.results) == n + 1, (name, page.run_note.text())
        res = w.session.results[-1]
        for i in [None] + list(range(min(3, preview.result_plots(res)))):
            assert preview.render_result(res, 500, 380, i)[:4] == b"\x89PNG", (name, i)
        return res

    w.show_tool("gradient")
    topic = w._tool_pages["derivatives"]
    assert topic.current == "gradient" and "Coming soon" not in topic.about.text()

    tol = {"reg.nc": 5e-3, "rot.nc": 1e-4, "mesh.nc": 2e-3}
    for path in ("reg.nc", "rot.nc", "mesh.nc"):
        f_item, E = items[(path, "f")]
        res = run("gradient", f_item, {"operation": "gradient", "method": "fd", "per": "m"},
                  f"grad {path}")
        d = res.data
        close(d["df_dx"].values[0], E["gx"], tol[path])
        close(d["df_dy"].values[0], E["gy"], tol[path])
        assert np.allclose(d["f_grad_mag"].values, np.hypot(d["df_dx"].values,
                                                            d["df_dy"].values), equal_nan=True)
        assert d["df_dx"].attrs["units"] == "K m-1"
        res = run("gradient", f_item, {"operation": "laplacian"}, f"lap {path}")
        lap = res.data["f_laplacian"].values[0]
        close(lap, E["lap"], 5e-3 if path != "mesh.nc" else 2e-2)
        # Per 100 km: the numbers scale.
        res = run("gradient", f_item, {"operation": "ddx", "per": "100km"}, f"ddx {path}")
        close(res.data["df_dx"].values[0] / 1e5, E["gx"], tol[path])
        assert "df_dx" in res.data.data_vars and "df_dy" not in res.data.data_vars, \
            list(res.data.data_vars)
        page = w.page("gradient")
        page.options.set_values({"per": "m"})

    # Divergence and vorticity, v as the second input.
    w.show_tool("kinematics")
    kp = w.page("kinematics")
    assert kp.second_card.isVisible() and kp.second_combo.findData("__box__") < 0
    for path, (un, vn), comp in (("reg.nc", ("u", "v"), "earth"),
                                 ("rot.nc", ("uo", "vo"), "grid"),
                                 ("mesh.nc", ("u", "v"), "earth")):
        u_item, E = items[(path, un)]
        v_item, _ = items[(path, vn)]
        res = run("kinematics", u_item, {"components": comp, "absolute": True,
                                         "deformation": True, "method": "fd"},
                  f"kin {path}", second=v_item)
        d = res.data
        assert d["divergence"].attrs["units"] == "s-1", d["divergence"].attrs
        close(d["divergence"].values[0], E["div"], 5e-3 if path != "mesh.nc" else 2e-2)
        close(d["vorticity"].values[0], E["vort"], 5e-3 if path != "mesh.nc" else 2e-2)
        lat = np.asarray(store.get(path).dataset[
            {"reg.nc": "lat", "rot.nc": "nav_lat", "mesh.nc": "clat"}[path]].values)
        if path == "reg.nc":
            lat = lat[:, None]
        absv = d["absolute_vorticity"].values[0] - d["vorticity"].values[0]
        assert np.allclose(absv, 2 * 7.2921159e-5 * np.sin(np.radians(lat)), equal_nan=True)
        assert "total_deformation" in d.variables and res.main == "vorticity"
        assert ("turned" in res.summary) == (comp == "grid")
    # Least squares on the regular grid agrees with the finite differences.
    u_item, E = items[("reg.nc", "u")]
    res = run("kinematics", u_item, {"components": "earth", "method": "lsq",
                                     "neighbours": 12, "absolute": False,
                                     "deformation": False}, "kin lsq",
              second=items[("reg.nc", "v")][0])
    # (the rows next to the poles, a ring of points each, get a linear fit: 1–2%)
    close(res.data["vorticity"].values[0], E["vort"], 2e-2)
    close(res.data["vorticity"].values[0][1:-1], E["vort"][1:-1], 5e-3)
    assert "least squares" in res.summary
    # v on another grid: said, no result.
    n = len(w.session.results)
    kp.select_input(u_item.name)
    kp.second_combo.setCurrentIndex(kp.second_combo.findData(items[("mesh.nc", "v")][0].name))
    kp.run(wait=True)
    assert len(w.session.results) == n and "same grid" in kp.run_note.text(), \
        kp.run_note.text()


main()
print("ANALYSIS DERIVATIVES OK")
os._exit(0)
