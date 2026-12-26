"""Climate Analysis, Correlation & regression: correlation with a box's mean, with
a second field point by point, with an EOF's PC; results as inputs and as
predictors (headless)."""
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


@TS.with_xr
def main():
    w = A.ClimateAnalysis(grouped=True)
    store = w.session.store
    rng = np.random.default_rng(3)
    x = rng.normal(0, 1, 36)
    pattern = np.array([[2.0, 0.0, -1.0], [1.0, 0.5, 0.0]])
    tas = x[:, None, None] * pattern + 0.05 * rng.normal(size=(36, 2, 3))
    t = np.array([f"{2000 + y}-{m:02d}-15" for y in range(3) for m in range(1, 13)],
                 dtype="datetime64[ns]")
    import fake_xr
    ds = fake_xr.Dataset({
        "tas": TS.DA(tas, ("time", "lat", "lon"), {"units": "K"}),
        "pr": TS.DA(-tas + 0.01 * rng.normal(size=(36, 2, 3)), ("time", "lat", "lon"),
                    {"units": "mm"}),
    }, coords={
        "time": TS.DA(t, ("time",), {"axis": "T"}),
        "lat": TS.DA(np.array([-45.0, 45.0]), ("lat",), {"units": "degrees_north"}),
        "lon": TS.DA(np.array([0.0, 90.0, 180.0]), ("lon",), {"units": "degrees_east"}),
    })
    info = dm.DatasetInfo(path="f.nc", dataset=ds, format="NetCDF")
    for v in ("tas", "pr"):
        info.variables[v] = dm.describe_variable(ds, v)
    info.raw_dataset = ds
    store._open[dm.normalize_path("f.nc")] = info
    ed = w.data_page.editors[0]
    ed.load_file("f.nc")
    ed.select_by_name("tas")
    item = ed.item
    ed2 = w.data_page.add_dataset("f.nc", "pr")
    item2 = ed2.item
    assert cat.TOPICS_BY_KEY["relations"].ready
    assert all(cat.ANALYSES_BY_KEY[k].ready for k in ("correlation", "regression"))

    def run(key, options, name, source, box=None, inp=None):
        w.show_tool(key)
        page = w.page(key)
        page.refresh_inputs()
        page.input_combo.setCurrentIndex(page.input_combo.findData(inp or item.name))
        assert page.run_btn.isEnabled(), (key, page.input_note.text())
        page.options.set_values(options)
        page.second_combo.setCurrentIndex(page.second_combo.findData(source))
        assert page.second_combo.currentData() == source, source
        if box is not None:
            page.second_region.set_value(box, "Box")
        page.output_name.setText(name)
        n = len(w.session.results)
        page.run(wait=True)
        assert len(w.session.results) == n + 1, (key, page.run_note.text())
        res = w.session.results[-1]
        for i in [None] + list(range(preview.result_plots(res))):
            assert preview.render_result(res, 500, 380, i)[:4] == b"\x89PNG", (name, i)
        return res

    box = (-10.0, 10.0, -60.0, -30.0)            # the point (lat -45, lon 0): the index x
    base = {"anomalies": "none", "autocorr": False, "lag": 0, "method": "pearson"}
    # With a box's mean: r follows the sign of the pattern; the flat point isn't.
    res = run("correlation", base, "Corr box", "__box__", box)
    r = res.data["correlation"].values
    assert np.allclose(r[0, 0], 1.0, atol=1e-3) and r[0, 2] < -0.99 and abs(r[1, 2]) < 0.9
    assert res.data["pvalue"].values[0, 0] < 1e-6 and "index" in res.data.variables
    assert res.main == "correlation" and preview.result_plots(res) == 3
    assert "Pearson's r" in res.summary
    # Spearman with a lag of 0 still sees the same order.
    res = run("correlation", dict(base, method="spearman"), "Rank", "__box__", box)
    assert np.isclose(res.data["correlation"].values[0, 0], 1.0)
    # With a second field on the same grid: point by point (pr = -tas).
    res = run("correlation", base, "Corr fields", item2.name)
    r = res.data["correlation"].values
    assert np.all(r[pattern != 0] < -0.99) and "index" not in res.data.variables
    assert preview.result_plots(res) == 2

    # Results go in: anomalies of tas, then their correlation with the box.
    w.show_tool("anomalies")
    ap = w.page("anomalies")
    ap.refresh_inputs()
    ap.select_input(item.name)
    ap.options.set_values({"kind": "time", "clim": "total"})
    ap.output_name.setText("Anom")
    ap.run(wait=True)
    assert w.session.results[-1].name == "Anom"
    assert w.session.find("result:Anom") is not None
    assert w.session.find("result:Anom").variable == "tas_anomaly"
    res = run("correlation", base, "Corr of anom", "__box__", box, inp="result:Anom")
    assert np.isclose(res.data["correlation"].values[0, 0], 1.0, atol=1e-3)
    # ... and a result's series as the predictor of a regression.
    w.show_tool("statistics")
    sp = w.page("statistics")
    sp.refresh_inputs()
    sp.select_input(item.name)
    sp.options.set_values({"stat": "mean", "over": "area", "season": "all"})
    sp.output_name.setText("Area mean")
    sp.run(wait=True)
    res = run("regression", {"per": "unit", "anomalies": "none", "autocorr": False},
              "Reg on area mean", "result:Area mean")
    assert "Area mean" in res.arrays.predictor_name
    # An EOF's PC as the index.
    w.show_tool("eof")
    ep = w.page("eof")
    ep.refresh_inputs()
    ep.select_input(item.name)
    ep.options.set_values({"modes": 2, "anomalies": "mean"})
    ep.output_name.setText("EOFs")
    ep.run(wait=True)
    res = run("correlation", dict(base, pc_mode=1), "Corr PC1", "result:EOFs")
    assert np.nanmax(np.abs(res.data["correlation"].values)) > 0.99
    assert "PC1 of EOFs" in res.summary or "PC1" in res.data.attrs.get("title", "")


main()
print("ANALYSIS RELATIONS OK")
os._exit(0)
