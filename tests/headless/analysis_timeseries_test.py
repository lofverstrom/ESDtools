"""Climate Analysis, Time series & spectral analysis: Time series and Trends &
detrending run; their data and quick looks (headless)."""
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
    assert cat.ANALYSES_BY_KEY["timeseries"].ready and cat.ANALYSES_BY_KEY["trends"].ready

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

    # Time series: the cos-weighted area mean (the latitudes ±45 cancel).
    res = run("timeseries", {"resample": "native"}, "Series")
    s = res.data["tas_mean"].values
    assert s.shape == (36,) and np.allclose(s, np.tile(np.arange(1, 13), 3)
                                            + 10.0 * np.repeat(np.arange(3), 12))
    res = run("timeseries", {"resample": "annual", "smooth": 0}, "Annual")
    a = res.data["tas_mean"].values
    assert a.shape == (3,) and np.allclose(np.diff(a), 10.0, atol=0.05)
    res = run("timeseries", {"resample": "seasonal", "season": "JJA"}, "JJA")
    assert np.allclose(res.data["tas_mean"].values, 7 + 10.0 * np.arange(3), atol=0.05)
    res = run("timeseries", {"resample": "monthly", "season": "all", "smooth": 3}, "Smooth")
    sm = res.data["tas_mean_smoothed"].values
    assert np.isnan(sm[0]) and np.isclose(sm[1], 2.0)
    assert res.arrays.plots[0].lines, "the running mean drawn over the series"

    # Trends: least squares and Theil–Sen, the detrended data too.
    res = run("trends", {"method": "ols", "per": "year", "output": "both"}, "Trend")
    tr = res.data["tas_trend"].values
    # Each step (the 15th of its month) as a decimal year: the share of its year gone.
    dates = np.array([f"{y}-{m:02d}-15" for y in range(2000, 2003) for m in range(1, 13)],
                     dtype="datetime64[D]")
    start = dates.astype("datetime64[Y]").astype("datetime64[D]")
    length = (dates.astype("datetime64[Y]") + np.timedelta64(1, "Y")).astype("datetime64[D]") - start
    tt = 2000 + np.repeat(np.arange(3), 12) + (dates - start).astype(float) / length.astype(float)
    yy = 10.0 * np.repeat(np.arange(3), 12) + np.tile(np.arange(1, 13), 3)
    want = np.polyfit(tt, yy, 1)[0]
    assert tr.shape == (2, 3) and np.allclose(tr, want, rtol=1e-6), (tr, want)
    det = res.data["tas_detrended"].values
    assert det.shape == (36, 2, 3)
    assert abs(np.polyfit(tt, det[:, 0, 0], 1)[0]) < 1e-6        # no trend left in time
    assert res.main == "tas_trend" and preview.result_plots(res) == 4
    res = run("trends", {"method": "theilsen", "per": "decade", "output": "trend"}, "Sen")
    assert np.all(res.data["tas_trend"].values > 50)
    assert np.all(res.data["tas_trend_pvalue"].values < 0.05)
    res = run("trends", {"method": "poly", "degree": 2, "output": "detrended"}, "Poly")
    assert res.main == "tas_detrended" and "tas_trend" not in res.data.variables


main()
print("ANALYSIS TIMESERIES OK")
os._exit(0)
