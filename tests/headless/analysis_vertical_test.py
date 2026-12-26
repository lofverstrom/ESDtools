"""Climate Analysis, Vertical interpolation (compute/vertical.py, borrowed from
GeoCAT-comp, https://github.com/NCAR/geocat-comp): hybrid levels found from
CF attributes, onto pressure levels (linear and log), with the ECMWF
extrapolation below the ground, onto another dataset's levels, and the plots
(headless)."""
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
from esdtools.tools.analysis.compute import vertical as V  # noqa: E402

HYB = "atmosphere_hybrid_sigma_pressure_coordinate"
REF = np.load(os.path.join(ROOT, "tests", "data", "geocat_vinth2p_ecmwf.npz"))


def register(store, path, ds, names):
    info = dm.DatasetInfo(path=path, dataset=ds, format="NetCDF")
    for v in names:
        info.variables[v] = dm.describe_variable(ds, v)
    info.raw_dataset = ds
    store._open[dm.normalize_path(path)] = info


def ccsm():
    """GeoCAT-comp's test columns (CCSM3.5) as a small CF file: T, Z3, Q on
    30 hybrid levels with PS and PHIS."""
    import fake_xr
    t = np.array(["2000-01-15"], dtype="datetime64[ns]")
    lev = REF["lev"].astype(float)
    terms = {"standard_name": HYB, "formula_terms": "a: hyam b: hybm p0: P0 ps: PS",
             "units": "level", "positive": "down"}
    dims4, dims3 = ("time", "lev", "lat", "lon"), ("time", "lat", "lon")
    return fake_xr.Dataset({
        "T": TS.DA(REF["T"].astype(float), dims4, {"units": "K",
                                                   "standard_name": "air_temperature"}),
        "Z3": TS.DA(REF["Z3"].astype(float), dims4, {"units": "m",
                                                     "standard_name": "geopotential_height"}),
        "Q": TS.DA(REF["Q"].astype(float) * 1000, dims4, {"units": "g/kg"}),
        "PS": TS.DA(REF["PS"].astype(float), dims3, {"units": "Pa"}),
        "TS": TS.DA(REF["TS"].astype(float), dims3, {"units": "K"}),
        "PHIS": TS.DA(REF["PHIS"].astype(float), dims3, {"units": "m2/s2"}),
        "hyam": TS.DA(REF["hyam"].astype(float), ("lev",)),
        "hybm": TS.DA(REF["hybm"].astype(float), ("lev",)),
        "P0": TS.DA(np.array(100000.0), ()),
    }, coords={"time": TS.DA(t, ("time",), {"axis": "T"}),
               "lev": TS.DA(lev, ("lev",), terms),
               "lat": TS.DA(REF["lat"].astype(float), ("lat",), {"units": "degrees_north"}),
               "lon": TS.DA(REF["lon"].astype(float), ("lon",), {"units": "degrees_east"})})


def on_plev():
    """A dataset on pressure levels (hPa): the target of 'Another dataset's levels'."""
    import fake_xr
    t = np.array(["2000-01-15"], dtype="datetime64[ns]")
    plev = np.array([1000.0, 850.0, 500.0, 200.0])
    return fake_xr.Dataset({"ta": TS.DA(np.zeros((1, 4, 3, 2)), ("time", "plev", "lat", "lon"),
                                        {"units": "K"})},
                           coords={"time": TS.DA(t, ("time",), {"axis": "T"}),
                                   "plev": TS.DA(plev, ("plev",), {"units": "hPa",
                                                                   "positive": "down"}),
                                   "lat": TS.DA(REF["lat"].astype(float), ("lat",)),
                                   "lon": TS.DA(REF["lon"].astype(float), ("lon",))})


@TS.with_xr
def main():
    a = cat.ANALYSES_BY_KEY["vertical"]
    assert a.ready and "vertical" in cat.TOPICS_BY_KEY["regrid"].analyses
    assert "GeoCAT-comp" in a.about
    w = A.ClimateAnalysis(grouped=True)
    store = w.session.store
    register(store, "ccsm.nc", ccsm(), ("T", "Z3", "Q", "PS", "TS", "PHIS"))
    register(store, "plev.nc", on_plev(), ("ta",))
    ed = w.data_page.editors[0]
    ed.load_file("ccsm.nc")
    ed.select_by_name("T")
    item = ed.item
    var = w.session.var_info(item)
    assert var.level_dim == "lev", var
    other = w.data_page.add_dataset("plev.nc", "ta").item
    q_item = w.data_page.add_dataset("ccsm.nc", "Q").item
    z_item = w.data_page.add_dataset("ccsm.nc", "Z3").item

    assert w.show_tool("vertical")
    topic = w._tool_pages["regrid"]
    assert topic.current == "vertical" and "Coming soon" not in topic.about.text()
    page = w.page("vertical")
    page.refresh_inputs()
    page.options.set_values({"target": "pressure", "extrapolate": False})
    assert not page.second_card.isVisible()
    assert not page.options.is_shown("phis_name") and not page.options.is_shown("variable")
    page.options.set_values({"extrapolate": True})
    assert page.options.is_shown("phis_name") and page.options.is_shown("variable")

    def run(inp, options, name, source=None):
        page.refresh_inputs()
        page.select_input(inp)
        page.options.set_values(options)
        if source is not None:
            page.second_combo.setCurrentIndex(page.second_combo.findData(source))
            assert page.second_combo.currentData() == source
        page.output_name.setText(name)
        n = len(w.session.results)
        page.run(wait=True)
        assert len(w.session.results) == n + 1, (name, page.run_note.text())
        res = w.session.results[-1]
        for i in [None] + list(range(preview.result_plots(res))):
            assert preview.render_result(res, 500, 380, i)[:4] == b"\x89PNG", (name, i)
        return res

    levels = "500, 925, 950, 1000"
    ncl = {k: REF["ncl_" + k].astype(float) for k in ("Tp", "Tpx", "Zpx", "Qpx")}
    # Interpolation alone: NCL's vinth2p values, missing below the ground.
    res = run(item.name, {"target": "pressure", "levels": levels, "method": "linear",
                          "extrapolate": False, "source": "auto"}, "T on p")
    T = res.data["T"]
    assert T.dims == ("time", "plev", "lat", "lon") and T.shape == (1, 4, 3, 2)
    assert np.allclose(T.values, ncl["Tp"], rtol=1e-5, equal_nan=True)
    assert np.allclose(res.data["plev"].values, [50000, 92500, 95000, 100000])
    assert "hybrid" in res.summary.lower() and preview.result_plots(res) == 3
    # With the ECMWF extrapolation: NCL's vinth2p_ecmwf.
    res = run(item.name, {"extrapolate": True, "variable": "auto"}, "T on p x")
    assert np.allclose(res.data["T"].values, ncl["Tpx"], rtol=1e-5)
    assert "temperature" in res.summary and "Trenberth" in res.summary
    res = run(q_item.name, {"extrapolate": True, "variable": "auto"}, "Q on p x")
    assert np.allclose(res.data["Q"].values, ncl["Qpx"], rtol=1e-5)
    # Geopotential height takes the temperature at the lowest model level (T,
    # found); NCL's example (and GeoCAT-comp's test) pass the surface's (TS).
    res = run(z_item.name, {"extrapolate": True, "variable": "auto"}, "Z on p x")
    z = res.data["Z3"].values
    assert np.all(np.isfinite(z)) and np.allclose(z, ncl["Zpx"], atol=3.0)
    res = run(z_item.name, {"t_bot_name": "TS"}, "Z on p x TS")
    assert np.allclose(res.data["Z3"].values, ncl["Zpx"], rtol=1e-5)
    page.options.set_values({"t_bot_name": ""})
    # Linear in log pressure: the same where a level sits on the target, else close.
    res = run(item.name, {"extrapolate": False, "method": "log"}, "T log")
    assert np.nanmax(np.abs(res.data["T"].values - ncl["Tp"])) < 1.0

    # Onto another dataset's pressure levels.
    page.options.set_values({"target": "file"})
    assert page.second_card.isVisible() and page.second_combo.findData("__box__") < 0
    res = run(item.name, {"target": "file", "method": "linear", "extrapolate": False},
              "T on plev.nc", other.name)
    assert res.data["T"].shape == (1, 4, 3, 2)
    assert np.allclose(res.data["plev"].values, [1e5, 85000, 50000, 20000])
    assert "levels of" in res.summary
    # A result on pressure levels goes in again (its levels: Pa).
    res = run("result:T on p", {"target": "pressure", "levels": "925, 700"}, "Again")
    assert res.data["T"].shape == (1, 2, 3, 2) and "pressure levels" in res.summary

    # Hybrid levels as the target (with this field's surface pressure): onto its
    # own model levels, nothing changes; the result says how to get the pressure.
    page.options.set_values({"target": "file"})
    res = run(q_item.name, {"target": "file", "extrapolate": False}, "Q on lev",
              item.name)
    assert res.data["Q"].dims == ("time", "lev", "lat", "lon")
    assert np.allclose(res.data["Q"].values, REF["Q"].astype(float) * 1000, rtol=1e-9)
    assert "hyam" in res.data.variables and "PS" in res.data.variables
    assert "formula_terms" in res.data["lev"].attrs
    # A result on pressure levels has no surface pressure: said, no result.
    n = len(w.session.results)
    page.refresh_inputs()
    page.select_input("result:T on p")
    page.second_combo.setCurrentIndex(page.second_combo.findData(item.name))
    page.run(wait=True)
    assert len(w.session.results) == n and "surface pressure" in page.run_note.text(), \
        page.run_note.text()
    # Plain pressure levels, no hybrid coefficients: an explanation.
    assert V.detect_levels(on_plev(), "plev").kind == "pressure"


main()
print("ANALYSIS VERTICAL OK")
os._exit(0)
