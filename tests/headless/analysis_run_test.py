"""Climate Analysis: Run with a bar that fills (% done, the stage) and
Cancel; Regression (a field on a predictor series: regression and p-values);
the Results page's map behind the fields. Plot Studio: a mode's region as
an overlay, Reset all pre-processing in red, Map / Section / Hovmöller spaced."""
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
import test_slicing as TS  # noqa: E402
from esdtools.core import data_model as dm  # noqa: E402
from esdtools.tools.analysis.compute import progress as P  # noqa: E402

# -- Progress: parts, never backwards, Cancel ------------------------------------------
p = P.Progress()
part = p.part(0.5, 1.0)
part.set(0.5, "half of the second half")
assert abs(p.fraction - 0.75) < 1e-12 and p.text == "half of the second half"
part.set(0.1)
assert abs(p.fraction - 0.75) < 1e-12, "never backwards"
p.cancel()
try:
    part.set(0.9)
    raise AssertionError("cancelled")
except P.Cancelled:
    pass


class _Arr:
    """A DataArray stand-in that counts its reads."""

    def __init__(self, values):
        self.values = values
        self.reads = 0
        self.sizes = {"time": values.shape[0]}

    def transpose(self, *dims):
        return self

    def isel(self, sel):
        self.reads += 1
        return _Arr(self.values[sel["time"]])


a = _Arr(np.arange(200.0).reshape(100, 2))
seen = P.Progress()
out = P.read_values(a, "time", ["x"], seen, "the test")
assert np.array_equal(out, a.values) and 10 < a.reads <= P.READ_PIECES, a.reads
assert seen.fraction == 1.0 and seen.text == "Reading the test: step 100 of 100"

from esdtools.tools.analysis import app as A  # noqa: E402
from esdtools.tools.analysis import preview, runs  # noqa: E402


@TS.with_xr
def analysis():
    w = A.ClimateAnalysis()
    store = w.session.store
    ds = TS._years3()
    rng = np.random.default_rng(3)
    x = rng.normal(0, 1, 36)
    slope = np.array([[2.0, 0.0, -1.0], [1.0, 0.5, 0.0]])
    ds.variables["tas"].values[...] = (x[:, None, None] * slope
                                       + 0.05 * rng.normal(size=(36, 2, 3)))
    info = dm.DatasetInfo(path="f.nc", dataset=ds, format="NetCDF")
    info.variables["tas"] = dm.describe_variable(ds, "tas")
    info.raw_dataset = ds
    store._open[dm.normalize_path("f.nc")] = info
    editor = w.data_page.editors[0]
    editor.load_file("f.nc")
    editor.select_by_name("tas")
    item = editor.item

    # -- EOF: the bar fills, Cancel stops it ------------------------------------------------
    w.show_tool("eof")
    page = w.page("eof")
    page.refresh_inputs()
    page.select_input(item.name)
    assert page.cancel_btn.isVisible() and not page.cancel_btn.isEnabled()
    assert type(page.cancel_btn).__name__ == "DangerButton"
    page.options.set_values({"modes": 2, "anomalies": "mean"})
    page.run(wait=True)
    assert len(w.session.results) == 1, page.run_note.text()
    assert not page.cancel_btn.isEnabled() and "Done in" in page.run_note.text()
    # Cancel while it runs: a job that is stopped halfway.
    real = runs.RUNS["eof"]
    stages = []

    def slow(session, item, options, name, settings, progress=P.QUIET):
        progress.set(0.4, "Reading the data: step 10 of 36")
        page._tick()
        stages.append((page.run_bar.value(), page.run_note.text()))
        page.cancel()                         # as the button does
        progress.set(0.5)                     # the next step stops it
        raise AssertionError("not stopped")

    runs.RUNS["eof"] = slow
    try:
        page.run(wait=True)
    finally:
        runs.RUNS["eof"] = real
    _bar, note = stages[0]
    assert "Reading the data: step 10 of 36" in note and "40%" in note, note
    assert "Cancelled" in page.run_note.text() and len(w.session.results) == 1
    assert page.run_btn.isEnabled() and not page.cancel_btn.isEnabled()

    # -- Regression: on the field's mean over a box, and on another dataset ------------------
    w.show_tool("regression")
    rp = w.page("regression")
    rp.refresh_inputs()
    rp.select_input(item.name)
    assert rp.run_btn.isEnabled(), "Regression is ready"
    rp.options.set_values({"per": "unit", "anomalies": "none", "autocorr": False})
    rp.second_combo.setCurrentIndex(rp.second_combo.findData("__box__"))
    rp.second_region.set_value((-10.0, 10.0, -60.0, -30.0), "Box")   # the point (lat -45, lon 0)
    rp.output_name.setText("Reg on box")
    rp.run(wait=True)
    assert len(w.session.results) == 2, rp.run_note.text()
    res = w.session.results[-1]
    assert res.analysis == "regression" and res.main == "regression"
    out = res.data
    assert {"regression", "pvalue", "correlation", "n_eff", "predictor"} <= set(out.variables)
    reg = out["regression"].values
    assert np.isclose(reg[0, 0], 1.0, atol=1e-6), "the box's own point on itself: 1"
    assert np.allclose(reg / reg[0, 0], slope / slope[0, 0], atol=0.05)
    pv = out["pvalue"].values
    assert pv[0, 0] < 1e-6 and pv[1, 2] > 0.001
    assert "Regression per unit" in res.summary
    # Its plots: the regression, the p-values, the predictor.
    assert preview.result_plots(res) == 3 and preview.plot_name(res, 1) == "p-value"
    for i in (None, 0, 1, 2):
        assert preview.render_result(res, 500, 380, i)[:4] == b"\x89PNG"
    # On the PC of the EOF result.
    rp.second_combo.setCurrentIndex(rp.second_combo.findData(
        f"result:{w.session.results[0].name}"))
    rp.options.set_values({"pc_mode": 1, "per": "std"})
    rp.output_name.setText("Reg on PC1")
    rp.run(wait=True)
    assert w.session.results[-1].name == "Reg on PC1", rp.run_note.text()
    assert "PC1 of" in w.session.results[-1].arrays.predictor_name
    rp.options.set_values({"pc_mode": 9})
    rp.output_name.setText("Reg on PC9")
    rp.run(wait=True)
    assert "no PC9" in rp.run_note.text()

    # -- the map behind the fields ------------------------------------------------------
    land = np.zeros((180, 360), bool)
    land[60:120, 0:40] = True
    coast = (np.array([-180.0, 179.0, np.nan]), np.array([0.0, 0.0, np.nan]))
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.figure import Figure
    fig = Figure()
    ax = fig.add_subplot(111)
    lon, lat = np.meshgrid([0.0, 90.0, 180.0, 270.0], [-45.0, 45.0])
    assert preview._background(ax, lon, lat, land, coast)
    # Land as polygons (Natural Earth), coastlines over the field.
    polys = [np.array([[0.0, 0.0], [30.0, 0.0], [30.0, 30.0], [0.0, 0.0]])]
    ax2 = Figure().add_subplot(111)
    assert preview._background(ax2, lon, lat, polys, coast)
    assert ax2.collections and min(c.get_zorder() for c in ax2.collections) == 0
    assert all(line.get_zorder() > 1 for line in ax2.lines), "coastlines over the field"
    # No Cartopy here: no map, and the Results page says why.
    preview._WORLD.clear()
    land_, coast_ = preview.world()
    import importlib.util
    if importlib.util.find_spec("cartopy") is None:
        assert (land_, coast_) == (None, None) and "Cartopy" in preview.WORLD_PROBLEM
    assert ax.get_xlim()[1] > 270 and len(ax.images) >= 2 and len(ax.lines) >= 2, \
        "both copies of the world for longitudes past 180"


analysis()

# -- Plot Studio --------------------------------------------------------------------
from esdtools.ui import theme  # noqa: E402
theme.apply_theme("light")
from esdtools.tools.map_workspace.overlay_panel import OverlaysPanel  # noqa: E402
op = OverlaysPanel()
assert op.mode_combo.count() >= 10
item = op._add_mode_box("nao")
assert item["kind"] == "rect" and item["name"] == "North Atlantic Oscillation (NAO)"
assert item["points"] == [[-90.0, 20.0], [40.0, 80.0]] and item["fill_alpha"] == 0.0
op.mode_combo.setCurrentIndex(op.mode_combo.findData("enso"))
item = op._add_mode_box()
assert item["points"][1][0] == 290.0, "across the date line: east of west"
assert [i["name"] for i in op.items()][-1].startswith("ENSO")

from esdtools.app import preprocess_page  # noqa: E402
page = preprocess_page.PreprocessPage(dm.DatasetStore())
assert page.plugin_btn.text() == "Analyze" and page.plugin_btn.isEnabled()
asked = []
page.analyseRequested.connect(asked.append)
page.plugin_btn.clicked.emit()
assert asked == [page.index]
assert all(b._props.get("pos") == "single" for b in page.region_keep._buttons.values())
from esdtools.core import bridge  # noqa: E402
assert bridge.check(bridge.message("open")) is not None
_app = os.path.dirname(preprocess_page.__file__)        # (the page and its parts)
src = "\n".join(open(os.path.join(_app, n), encoding="utf-8").read()
                for n in sorted(os.listdir(_app)) if n.startswith("preprocess_"))
assert 'DangerButton("Reset all pre-processing"' in src
from esdtools.app import load_page  # noqa: E402
editor = load_page.LayerEditor(dm.LayerSpec(name="L"), dm.DatasetStore())
assert all(b._props.get("pos") == "single" for b in editor.view_seg._buttons.values())
# Plot Studio's Settings: Restore defaults in red, its choices spaced apart.
from esdtools.app import settings_page  # noqa: E402
sp = settings_page.SettingsPage()
src = open(settings_page.__file__).read()
assert 'DangerButton("Restore defaults"' in src
segs = [w for w in sp._controls.values() if type(w).__name__ == "SegmentedControl"]
assert segs and all(b._props.get("pos") == "single" for w in segs for b in w._buttons.values())
print("ANALYSIS RUN OK")
