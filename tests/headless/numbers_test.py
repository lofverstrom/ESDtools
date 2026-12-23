""""Show the numbers…": the numbers window from a layer's Levels & range card
and from the Pre-process page (before and after), headless."""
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
from esdtools.ui import theme; theme.apply_theme("light")  # noqa: E402,E702
from esdtools.core import data_model as dm  # noqa: E402
from esdtools.render import map_render as mr  # noqa: E402
from esdtools.tools.plotter import layer_panel as lp  # noqa: E402
from esdtools.ui import data_summary as ds  # noqa: E402

# -- a filled layer's Levels & range card ------------------------------------
lat = np.linspace(-80, 80, 17)
lon = np.linspace(0, 350, 36)
z = 290 + 25 * np.cos(np.radians(lat))[:, None] + np.random.default_rng(0).normal(0, 2, (17, 36))
z = np.ma.masked_array(z, mask=np.zeros_like(z, bool))
z.mask[0, :5] = True
layer = dm.LayerSpec(name="T", variable="tas", plot_type="filled")
d = mr.LayerData(index=0, kind="filled", name="T", lon=lon, lat=lat, z=z, units="K",
                 label="near-surface air temperature [K]", when="2000-01-16",
                 settings=mr.settings_for("filled", {}))
p = lp.LayerPanel(layer, "label", data=d)
dlg = p._show_numbers()
assert dlg is p._show_numbers(), "one window, brought back"
s = dlg._summaries[0]
assert s.valid == z.count() and abs(s.missing_pct - 100 * 5 / z.size) < 1e-9
assert s.wmean is not None and s.wmean > s.mean, "warm low latitudes weigh more"
html = dlg.table.text()
for word in ("Minimum", "Maximum", "Mean", "Std. deviation", "Missing", "Area-weighted mean"):
    assert word in html, word
assert dlg._levels is not None and "Levels:" in dlg.levels_note.text()
assert "96% of them lie between" in dlg.levels_note.text()
ax = dlg.figure.axes[0]
from esdtools.core import stats as _stats  # noqa: E402
want = _stats.auto_bins(dlg._values[0])
assert len(ax.patches) == want == dlg._bins, "as many bins as Auto picks, to start"
assert int(dlg.bins_field.value()) == want
colors = {tuple(np.round(b.get_facecolor(), 3)) for b in ax.patches}
assert len(colors) > 3, "the bars wear the layer's colors"

dlg.bins_field.set_value(30.0)
dlg._on_bins(30, by_hand=True)
assert len(dlg.figure.axes[0].patches) == 30
p._show_numbers()                               # shown again: the bins set stay
assert dlg._bins == 30, "set by hand: kept"
dlg._auto_bins()
assert 3 <= dlg._bins <= 60
for fit in ("normal", "smooth"):
    dlg.fit_combo.setCurrentIndex(dlg.fit_combo.findData(fit))
    dlg.draw()
    assert len(dlg.figure.axes[0].lines) >= 1, fit
dlg.log_chip.setChecked(True)
dlg.draw()
assert dlg.figure.axes[0].get_yscale() == "log"
# The table: a grid of labels, its notes in their own label below it.
assert "Area-weighted mean" in dlg.table.text() and "Minimum" in dlg.table.text()
assert "In K" in dlg.table_note.text()
assert dlg.table.layout().itemAt(0) is not None
# Area-weighted: the switch shows (latitudes known); bars are % of the area.
dlg.log_chip.setChecked(False)
assert dlg.area_box.isVisible() and not dlg.area_on()
assert dlg.figure.axes[0].get_ylabel() == "Number of values"
dlg.area_switch.setChecked(True)
assert dlg.area_on()
ax = dlg.figure.axes[0]
assert ax.get_ylabel() == "% of the area"
heights = [b.get_height() for b in ax.patches]
assert abs(sum(heights) - 100.0) < 1e-6, sum(heights)
assert any(t.get_text() == "area mean" for t in ax.texts)
assert "% of the area is below" in dlg.levels_note.text()
dlg.log_chip.setChecked(True)
dlg.draw()
dlg.area_switch.setChecked(False)
assert dlg.figure.axes[0].get_ylabel() == "Number of values"
text = dlg.copy_numbers()
assert "Mean:" in text and "(K)" in text

# It follows the layer: new levels redraw it.
p._set("n_levels", 6)
assert dlg._levels is not None and len(dlg._levels) <= 12

# Fitted to the screen: never taller or wider than it, wholly on it.
class _Rect:
    def __init__(self, x, y, w, h):
        self._r = (x, y, w, h)

    def x(self): return self._r[0]
    def y(self): return self._r[1]
    def width(self): return self._r[2]
    def height(self): return self._r[3]


dlg._screen_rect = lambda: _Rect(0, 25, 1280, 690)
dlg.resize(1080, 1200)
dlg._fit_to_screen()
assert dlg.height() <= 690 - ds.SCREEN_MARGIN and dlg.width() <= 1280 - ds.SCREEN_MARGIN, \
    (dlg.width(), dlg.height())
assert ds.CANVAS_MIN_H <= 260 and ds.SIDE_W >= 300, "numbers beside the histogram"

# A Section (no latitudes): no area switch.
sec = mr.LayerData(index=0, kind="filled", name="S", lon=lon, lat=np.zeros(0), z=z, units="K",
                   settings=mr.settings_for("filled", {}))
sdlg = ds.NumbersDialog(None)
sdlg.show_data([ds.Field("S", sec.z, None)], "K")
assert not sdlg.area_box.isVisible() and not sdlg.area_on()
sdlg.area_switch.setChecked(True)
assert not sdlg.area_on(), "no latitudes, nothing to weigh by"

# A layer with no data yet.
empty = lp.LayerPanel(dm.LayerSpec(name="E", variable="x", plot_type="gridded"), "", data=None)
edlg = empty._show_numbers()
assert edlg._values == []
edlg.draw()

# -- the colors: a band's color, as contourf paints it ------------------------
colors_of = ds.layer_colors(mr.settings_for("filled", {"cmap": "viridis"}), [0, 1, 2, 3])
c = colors_of(np.array([0.2, 0.8, 1.5, 2.9, -5, 9]))
assert np.allclose(c[0], c[1]) and not np.allclose(c[1], c[2]), "one color per band"
vir = matplotlib.colormaps["viridis"]
assert np.allclose(c[4], vir(0.0)) and np.allclose(c[5], vir(1.0)), \
    "beyond the ends: the colormap's ends, as the colorbar's arrows"

# -- the Pre-process page: before and after -----------------------------------
import test_slicing as TS  # noqa: E402
from esdtools.app import preprocess_page  # noqa: E402

store = TS._Store(TS._years3())
pl = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=14)
page = preprocess_page.PreprocessPage(store)
page.set_layers([pl], 0)
page._check()
pdlg = page._numbers_dialog
assert pdlg is not None and [f.name for f in pdlg._fields] == ["Values"]
page._put("scale", 2.0)
page._check()
assert [f.name for f in pdlg._fields] == ["After", "Before"], [f.name for f in pdlg._fields]
# Only the numbers after the steps; "Before" isn't drawn until asked for.
table = pdlg.table.text()
assert "Before" not in table and "Mean" in table, table
assert pdlg.raw_box.isVisible() and not pdlg.raw_switch.isChecked()
assert pdlg.before_chip.isVisible() and not pdlg.before_chip.isChecked()
a_mean, b_mean = pdlg._summaries[0].mean, pdlg._summaries[1].mean
assert abs(a_mean - 2 * b_mean) < 1e-6 * abs(b_mean), (a_mean, b_mean)
pdlg.draw()
from matplotlib.patches import Rectangle  # noqa: E402
patches = pdlg.figure.axes[0].patches
assert sum(isinstance(x, Rectangle) for x in patches) == pdlg._bins == \
    _stats.auto_bins(pdlg._values[0]), "Auto's bins"
assert not any(type(x).__name__ == "StepPatch" for x in patches), "no outline by default"
pdlg.before_chip.setChecked(True)
pdlg.draw()
assert any(type(x).__name__ == "StepPatch" for x in pdlg.figure.axes[0].patches)
# The switch: the numbers (and bars) before the steps; the outline is then "After".
pdlg.raw_switch.setChecked(True)
assert pdlg._fields[0].name == "Before" and pdlg.before_chip.text() == "After"
assert abs(pdlg._summaries[0].mean - b_mean) < 1e-9
pdlg.raw_switch.setChecked(False)
assert pdlg._fields[0].name == "After" and pdlg.before_chip.text() == "Before"
# Black text and thicker mean / sigma lines; the levels grey.
from esdtools.ui import data_summary as dsm  # noqa: E402
ax = pdlg.figure.axes[0]
assert ax.xaxis.label.get_color() == dsm.FIG_TEXT and ax.yaxis.label.get_color() == dsm.FIG_TEXT
widths = sorted({round(line.get_linewidth(), 2) for line in ax.lines})
assert dsm.MEAN_LW in widths and dsm.SIGMA1_LW in widths, widths
assert all(t.get_color() == dsm.FIG_TEXT for t in ax.texts)
pdlg.area_switch.setChecked(True)
pdlg.before_chip.setChecked(True)
assert pdlg.area_on(), "the Pre-process page passes latitudes for a map"
pdlg.draw()
steps = [x for x in pdlg.figure.axes[0].patches if type(x).__name__ == "StepPatch"]
assert steps and abs(steps[0].get_data().values.sum() - 100.0) < 1e-6, "Before, too"
print("NUMBERS OK")
