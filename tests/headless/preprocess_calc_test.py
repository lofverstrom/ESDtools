"""Pre-process: Calculate (with its busy state), the spaced choices with a
tooltip each, the Zonal mean button, the units-label tooltip, and a time
mean together with the anomaly from a climatology (DJF minus JJA)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fake_pyside6 as F; F.install()  # noqa: E702,E401
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
os.chdir(ROOT)
import test_slicing as TS  # noqa: E402
from esdtools.app import preprocess_page as pp  # noqa: E402
from esdtools.app import preprocess_common as pc  # noqa: E402, F401
from esdtools.core import data_model as dm  # noqa: E402

store = TS._Store(TS._years3())
layer = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=14)
page = pp.PreprocessPage(store)
page.set_layers([layer], 0)

# -- every option has a tooltip of its own -------------------------------------
for seg, keys in ((page.tmean_seg, pc.TIME_MEAN_CHOICES), (page.tweights_seg, pc.WEIGHT_TIPS),
                  (page.anomaly_seg, pc.ANOMALY_CHOICES)):
    tips = [seg.option_tip(k) for k in keys]
    assert all(tips) and len(set(tips)) == len(tips), tips
    assert all(b._props.get("pos") == "single" for b in seg._buttons.values()), "spaced"
assert page.tmean_start.toolTip() and page.tmean_stop.toolTip() != page.tmean_start.toolTip()
assert all(b._props.get("pos") == "single" for b in page.tmean_months.month_btns)
# A tooltip survives an option being disabled and enabled again.
page.anomaly_seg.set_option_enabled("time", False, "no time axis")
assert page.anomaly_seg.option_tip("time") == "no time axis"
page.anomaly_seg.set_option_enabled("time", True, "")
assert page.anomaly_seg.option_tip("time") == pc.ANOMALY_TIPS["time"]

# -- the units label's tooltip --------------------------------------------------
assert "even when × and + are left empty" in page.units_label.toolTip()

# -- Zonal mean: a button, not a switch ------------------------------------------
assert type(page.zmean_on).__name__ == "QPushButton" and page.zmean_on.isCheckable()
assert page.zmean_on.text() == "Zonal mean" and page.zmean_on.toolTip() == pc.ZONAL_MEAN_TIP
page.zmean_on.setChecked(True)
page._put("zonal_mean", True)
assert layer.processing.get("zonal_mean") is True
page._put("zonal_mean", False)

# -- Calculate ------------------------------------------------------------------
assert len(page._calc_rows) == 2, "one in Averages, one in Anomaly"
page._sync()
assert not page._calc_rows[0][0].isEnabled(), "nothing to work out yet"
assert "No time mean" in page._calc_rows[0][2].text()
asked = []
page.calculateRequested.connect(asked.append)
page._on_tmean("months")
page.tmean_months.set_months([12, 1, 2], notify=True)
assert page._calc_rows[0][0].isEnabled() and "Not worked out yet" in page._calc_rows[1][2].text()
page.calculate()
assert asked == [0]
page.set_calculating(True)
for btn, bar, note in page._calc_rows:
    assert not btn.isEnabled() and btn.text() == "Calculating" and bar.isVisible()
    assert note.text().startswith("Working out")
assert page._calc_timer.isActive()
page.calculate()
assert asked == [0], "not twice while it runs"
page.calc_done("", [])
for btn, bar, note in page._calc_rows:
    assert btn.isEnabled() and btn.text() == pc.CALC_LABEL and not bar.isVisible()
    assert note.text().startswith("Calculated in")
assert not page._calc_timer.isActive()
page.calc_done("boom")
assert "Couldn't calculate: boom" in page._calc_rows[0][2].text()
page.is_calculated = lambda spec: True
page._update_info()
assert "Worked out for this step" in page._calc_rows[0][2].text()

# -- a time mean and the anomaly from a climatology together ------------------------
page._put("anomaly", "monthly")
page.anom_months.set_months([6, 7, 8], notify=True)
page._sync()
assert page.anom_box.isVisible()
assert page.anom_months_label.text() == "Climatology of"
note = page.anom_note.text()
assert "minus the climatology" in note and "JJA" in note, note
assert "Set Time mean to None" not in note
assert "minus the JJA climatology" in page.info.text.text(), page.info.text.text()
page._on_tmean("none")
assert page.anom_months_label.text() == "Show"
# -- the Plot page: Calculate reads into the data it draws from ---------------------
from esdtools.core import map_bridge as mb  # noqa: E402
mb.available = lambda: (True, "")
from esdtools.tools.plotter import plot_page  # noqa: E402


class _NowJobs:
    def submit(self, fn, on_done):
        try:
            result, error = fn(), None
        except Exception as exc:              # noqa: BLE001
            result, error = None, exc
        on_done(result, error)

    def call(self, fn):
        return fn()


@TS.with_xr
def plot_side():
    plot = plot_page.PlotPage()
    plot.jobs = _NowJobs()
    layer.processing = {"time_mean": "months", "time_mean_months": [12, 1, 2],
                        "anomaly": "monthly", "anom_months": [6, 7, 8]}
    assert not plot.has_data(layer)
    got = []
    plot.prefetch([layer], store, lambda problems, error: got.append((problems, error)))
    assert got == [([], None)], got
    assert plot.has_data(layer), "worked out: Plot shows it at once"
    plot._reading_layers = [layer]
    shown = []
    assert plot.view is not None
    plot.view.set_saving = shown.append
    plot._reading(True)
    assert shown == ["Calculating averages and anomalies…"], shown
    layer.processing["anom_months"] = [6, 7]
    assert not plot.has_data(layer), "changed since"


plot_side()
print("PREPROCESS CALC OK")
