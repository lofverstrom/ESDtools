"""Climate Analysis, Mean state & variability: Run on each tab (climatology,
anomalies, statistics, bootstrapping), the result's data and quick look."""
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
    ds = TS._years3()
    info = dm.DatasetInfo(path="f.nc", dataset=ds, format="NetCDF")
    info.variables["tas"] = dm.describe_variable(ds, "tas")
    info.raw_dataset = ds
    store._open[dm.normalize_path("f.nc")] = info
    editor = w.data_page.editors[0]
    editor.load_file("f.nc")
    editor.select_by_name("tas")
    item = editor.item
    topic = cat.TOPICS_BY_KEY["mean_state"]
    assert topic.ready and all(cat.ANALYSES_BY_KEY[k].ready for k in topic.analyses)

    def run(key, options, name, second=None):
        w.show_tool(key)
        page = w.page(key)
        page.refresh_inputs()
        page.select_input(item.name)
        assert page.run_btn.isEnabled(), key
        page.options.set_values(options)
        if second is not None:
            page.second_combo.setCurrentIndex(page.second_combo.findData(second[0]))
            if second[0] == "__box__":
                page.second_region.set_value(second[1], "Box")
        page.output_name.setText(name)
        n = len(w.session.results)
        page.run(wait=True)
        assert len(w.session.results) == n + 1, (key, page.run_note.text())
        res = w.session.results[-1]
        k = preview.result_plots(res)
        assert k >= 1, key
        for i in [None] + list(range(min(k, 3))):
            assert preview.render_result(res, 500, 380, i)[:4] == b"\x89PNG", (key, i)
        return res

    # Climatologies: months, seasons, the annual mean.
    res = run("climatology", {"period": "monthly", "stat": "mean"}, "Clim")
    out = res.data["tas"].values
    assert out.shape == (12, 2, 3) and np.allclose(out[:, 0, 0], 10 + np.arange(1, 13) - 45)
    assert preview.result_plots(res) == 12 and preview.plot_name(res, 0) == "Jan"
    assert "Mean of each month" in res.summary
    res = run("climatology", {"period": "seasonal", "complete": True}, "Seasons")
    assert res.data["tas"].values.shape == (4, 2, 3)
    res = run("climatology", {"period": "annual", "stat": "std", "weights": False}, "Ann")
    assert np.allclose(res.data["tas"].values, 10.0)

    # Anomalies: from the monthly climatology, the steps kept.
    res = run("anomalies", {"kind": "time", "clim": "monthly"}, "Anom")
    a = res.data["tas_anomaly"].values
    assert a.shape == (36, 2, 3) and np.allclose(a[:12], -10)
    assert res.main == "tas_anomaly" and preview.result_plots(res) == 3
    res = run("anomalies", {"kind": "meridional", "standardize": False}, "Merid")
    assert np.allclose(res.data["tas_anomaly"].values[:, 1] -
                       res.data["tas_anomaly"].values[:, 0], 90)

    # Statistics: over time (a map), the area (a series), everything (one number).
    res = run("statistics", {"stat": "std", "over": "time", "season": "JJA"}, "Std JJA")
    assert res.data["tas_std"].values.shape == (2, 3)
    res = run("statistics", {"stat": "mean", "over": "area", "season": "all"}, "Area")
    assert res.data["tas_mean"].values.shape == (36,)
    res = run("statistics", {"stat": "max", "over": "all"}, "All")
    assert np.isclose(float(res.data["tas_max"].values), 20 + 12 + 45)
    assert "text" == res.arrays.plots[0].kind

    # Bootstrapping: the mean with its interval; a trend; a correlation with a box mean.
    res = run("bootstrap", {"statistic": "mean", "scheme": "iid", "samples": 200,
                            "seed": 5}, "Boot")
    d = res.data
    assert {"tas_mean", "tas_mean_lower", "tas_mean_upper"} <= set(d.variables)
    assert np.all(d["tas_mean_lower"].values < d["tas_mean"].values)
    res = run("bootstrap", {"statistic": "trend", "scheme": "moving", "samples": 200,
                            "seed": 5}, "Trend")
    assert np.all(res.data["tas_trend_significant"].values == 1.0), "+10 a year"
    assert np.allclose(res.data["tas_trend"].values, 100.0, rtol=0.3), "per decade"
    res = run("bootstrap", {"statistic": "correlation", "scheme": "iid", "samples": 200,
                            "seed": 5}, "Corr", second=("__box__", (-10.0, 10.0, -60.0, -30.0)))
    assert np.allclose(res.data["tas_correlation"].values, 1.0, atol=1e-6)
    # The difference of means: the field minus a region's mean series (resampled
    # on its own).
    box = (-10.0, 10.0, -60.0, -30.0)
    res = run("bootstrap", {"statistic": "difference", "scheme": "iid", "samples": 200,
                            "seed": 5}, "Diff", second=("__box__", box))
    d = res.data
    est, lo, hi = (d[f"tas_difference{s}"].values for s in ("", "_lower", "_upper"))
    tas = np.asarray(w.session.subset(item).values, dtype=float)
    assert np.all(lo <= est + 1e-9) and np.all(est <= hi + 1e-9)
    assert np.allclose(est - est.mean(), tas.mean(0) - tas.mean(0).mean()), \
        "the same series taken away everywhere"
    assert "minus" in res.summary


main()
print("ANALYSIS MEANSTATE OK")
os._exit(0)
