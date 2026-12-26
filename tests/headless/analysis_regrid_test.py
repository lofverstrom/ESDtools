"""Climate Analysis, Regridding & interpolation: onto a regular grid with each
backend, onto another dataset's grid, a result as the target, and the
Target grid card showing only when it is used (headless)."""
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
from esdtools.tools.analysis.compute import regrid as R  # noqa: E402


def dataset(name, var, res, steps=3):
    import fake_xr
    g = R.regular_grid(res)
    lat, lon = (a.reshape(g.shape) for a in g.points())
    base = 280 + 20 * np.cos(np.radians(lat)) ** 2 + 3 * np.sin(np.radians(lon))
    values = np.stack([base + k for k in range(steps)])
    t = np.array([f"2000-{m:02d}-15" for m in range(1, steps + 1)], dtype="datetime64[ns]")
    ds = fake_xr.Dataset({var: TS.DA(values, ("time", "lat", "lon"), {"units": "K"})},
                         coords={"time": TS.DA(t, ("time",), {"axis": "T"}),
                                 "lat": TS.DA(g.lat, ("lat",), {"units": "degrees_north"}),
                                 "lon": TS.DA(g.lon, ("lon",), {"units": "degrees_east"})})
    info = dm.DatasetInfo(path=name, dataset=ds, format="NetCDF")
    info.variables[var] = dm.describe_variable(ds, var)
    info.raw_dataset = ds
    return info, values


@TS.with_xr
def main():
    a = cat.ANALYSES_BY_KEY["remap"]
    assert a.ready and cat.TOPICS_BY_KEY["regrid"].ready
    assert not a.second_box and a.second_when == ("target", ("file",))
    w = A.ClimateAnalysis(grouped=True)
    store = w.session.store
    fine, values = dataset("fine.nc", "tas", 10.0)
    coarse, _ = dataset("coarse.nc", "pr", 30.0)
    store._open[dm.normalize_path("fine.nc")] = fine
    store._open[dm.normalize_path("coarse.nc")] = coarse
    ed = w.data_page.editors[0]
    ed.load_file("fine.nc")
    ed.select_by_name("tas")
    item = ed.item
    item2 = w.data_page.add_dataset("coarse.nc", "pr").item

    assert w.show_tool("remap")
    page = w.page("remap")
    page.refresh_inputs()
    page.select_input(item.name)
    # Onto a regular grid: no Target grid card, and no region's mean in it.
    page.options.set_values({"target": "regular"})
    assert not page.second_card.isVisible()
    assert page.second_combo.findData("__box__") < 0
    assert page.second_combo.findData(item2.name) >= 0

    def run(options, name, source=None):
        page.options.set_values(options)
        if source is not None:
            page.second_combo.setCurrentIndex(page.second_combo.findData(source))
            assert page.second_combo.currentData() == source
        page.output_name.setText(name)
        n = len(w.session.results)
        page.run(wait=True)
        assert len(w.session.results) == n + 1, (name, page.run_note.text())
        res = w.session.results[-1]
        assert preview.result_plots(res) == 2
        for i in [None, 0, 1]:
            assert preview.render_result(res, 500, 380, i)[:4] == b"\x89PNG", (name, i)
        return res

    before = R.area_mean(values, R.regular_grid(10.0))
    res = run({"target": "regular", "resolution": 20.0, "method": "conservative",
               "backend": "numpy", "domain": "global"}, "Cons 20")
    tas = res.data["tas"]
    assert tas.dims == ("time", "lat", "lon") and tas.shape == (3, 9, 18)
    assert res.main == "tas" and res.analysis == "remap"
    assert abs(R.area_mean(tas.values, R.regular_grid(20.0)) - before) < 1e-6
    assert "numpy" in res.summary and "area mean" in res.summary
    res = run({"method": "bilinear", "backend": "auto", "resolution": 5.0}, "Bil 5")
    assert res.data["tas"].shape == (3, 36, 72)
    assert ("scipy" if R.available("scipy") else "numpy") in res.summary
    if R.available("scipy"):
        res = run({"method": "cubic", "backend": "scipy"}, "Cubic 5")
        assert np.isfinite(res.data["tas"].values).mean() > 0.9
    # A latitude step of its own.
    res = run({"method": "nearest", "backend": "numpy", "resolution": 15.0,
               "lat_resolution": 30.0}, "Near")
    assert res.data["tas"].shape == (3, 6, 24)

    # A method the backend hasn't: said, no result.
    n = len(w.session.results)
    page.options.set_values({"method": "cubic", "backend": "numpy", "lat_resolution": 0.0})
    page.run(wait=True)
    assert len(w.session.results) == n and "cubic" in page.run_note.text().lower(), \
        page.run_note.text()

    # Onto another dataset's grid: the card shows.
    page.options.set_values({"target": "file"})
    assert page.second_card.isVisible()
    res = run({"target": "file", "method": "conservative", "backend": "numpy"}, "On coarse",
              item2.name)
    assert res.data["tas"].shape == (3, 6, 12)
    assert "coarse" in res.summary or item2.name in res.summary
    # ... or a result's grid.
    page.refresh_inputs()
    res = run({"target": "file", "method": "nearest", "backend": "numpy"}, "On Near",
              "result:Near")
    assert res.data["tas"].shape == (3, 6, 24)
    # A result can be regridded again.
    page.refresh_inputs()
    page.select_input("result:Cons 20")
    res = run({"target": "regular", "resolution": 30.0, "method": "conservative",
               "backend": "numpy"}, "Again")
    assert res.data["tas"].shape == (3, 6, 12)
    # Reset: back to a regular grid, the card hidden again.
    page.reset_settings()
    assert page.options.values()["target"] == "regular" and not page.second_card.isVisible()


main()
print("ANALYSIS REGRID OK")
os._exit(0)
