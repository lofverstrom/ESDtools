"""The Plot page's "Seen as": the whole figure shown as a color-blind reader
sees it (on screen only), and the missing-data and contour-line colors checked
against each layer's colormap."""
import os
import sys
import types

sys.path.insert(0, os.path.dirname(__file__))
import fake_pyside6 as F; F.install()  # noqa: E702,E401
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src")); os.chdir(ROOT)  # noqa: E702
import numpy as np  # noqa: E402
from esdtools.ui import theme; theme.apply_theme("light")  # noqa: E402,E702
from esdtools.core import map_bridge as mb  # noqa: E402
mb.available = lambda: (True, "")
from esdtools.core import cvd  # noqa: E402
from esdtools.core import data_model as dm  # noqa: E402
from esdtools.render import map_render  # noqa: E402
from esdtools.tools.plotter import plot_page  # noqa: E402

page = plot_page.PlotPage()
canvas = page.view.canvas

# -- "Seen as" on the Colormap cards: the canvas, the note, every card ------
from esdtools.tools.plotter import layer_panel as lp  # noqa: E402

assert canvas.vision == ("normal", 1.0)
assert not page.view.vision_pill.isVisible()
a = lp.LayerPanel(dm.LayerSpec(name="A", variable="t", plot_type="filled"), "", data=None)
b = lp.LayerPanel(dm.LayerSpec(name="B", variable="u", plot_type="gridded"), "", data=None)
for p in (a, b):
    p.visionRequested.connect(page.set_vision)
page._panels = [a, b]
assert a.normal_view.isChecked() and a.seen_as_combo.currentData() == "normal:1"
a.seen_as_combo.setCurrentIndex(a.seen_as_combo.findData("deutan:0.6"))   # as picked
assert canvas.vision == ("deutan", 0.6)
assert page.view.vision_pill.isVisible()
assert "saved figures keep the real colors" in page.view.vision_pill.text()
assert not a.normal_view.isChecked(), "a simulation on: Normal view is off"
assert b.seen_as_combo.currentData() == "deutan:0.6" and not b.normal_view.isChecked(), \
    "every card shows the same"
b.normal_view.setChecked(True)
b.normal_view.clicked[bool].emit(True)             # Normal view: straight back
assert canvas.vision == ("normal", 1.0) and not page.view.vision_pill.isVisible()
assert a.normal_view.isChecked() and a.seen_as_combo.currentData() == "normal:1"
b.normal_view.setChecked(False)
b.normal_view.clicked[bool].emit(False)            # clicked while on: stays on
assert b.normal_view.isChecked() and canvas.vision == ("normal", 1.0)
page.set_vision("protan", 1.0)
assert a.seen_as_combo.currentData() == "protan:1" and canvas.vision == ("protan", 1.0)

# -- the worker shows the figure simulated, and only when asked -------------
calls = []
real_simulate = cvd.simulate


def spy(rgba, vision, severity=1.0):
    calls.append((vision, severity, rgba.dtype, rgba.shape))
    return real_simulate(rgba, vision, severity)


# (The canvas's own worker could be drawing at the same time: stopped, so only
# the calls below are counted.)
try:
    canvas.worker.stop()
except Exception:  # noqa: BLE001
    pass
cvd.simulate = spy
rgba = np.zeros((4, 6, 4), np.uint8)
rgba[..., 0], rgba[..., 3] = 200, 255
map_render.render_view = lambda *a, **k: (rgba, (0, 0, 6, 4), (0, 1, 0, 1))
req = types.SimpleNamespace(seq=1, state={}, level=0, width=60, height=40, dpr=1.0)
worker = type(canvas.worker)
res = worker._render(req, [], {}, ("deutan", 1.0))
assert not res.error, res.error
assert calls == [("deutan", 1.0, np.uint8, (4, 6, 4))], calls
worker._render(req, [], {}, ("normal", 1.0))
worker._render(req, [], {}, None)
assert len(calls) == 1, "normal vision draws the real colors"
cvd.simulate = real_simulate

page.set_vision("normal")
assert canvas.vision == ("normal", 1.0) and not page.view.vision_pill.isVisible()

# -- missing data and contour lines against the colormap --------------------
from esdtools.tools.plotter import layer_panel as lp  # noqa: E402

grid = dm.LayerSpec(name="T", variable="t", plot_type="gridded")
lines = dm.LayerSpec(name="Z", variable="z", plot_type="contour")
gp = lp.LayerPanel(grid, "label", data=None)
cp = lp.LayerPanel(lines, "label", data=None)
page._panels = [gp, cp]
gp.cvd_companions = lambda: page._cvd_companions(gp)

gp._set("missing_color", "#FFFFFF")          # white missing data (no default since round 30)
gp._set("cmap", "RdBu")                      # white in the middle
msgs = [i.message for i in gp._cvd_check.with_map]
assert any(m.startswith("Missing data (#FFFFFF)") for m in msgs), msgs
assert gp.cvd_with.isVisible() and "Missing data" in gp.cvd_with.text()
assert gp._cvd_check.rating == "safe", "the colormap's own rating is unchanged"

gp._set("missing_color", "#808080")          # mid grey: stands apart (but for a grey print)
assert not [i for i in gp._cvd_check.with_map
            if i.message.startswith("Missing") and i.vision != "greyscale"], gp._cvd_check.with_map

gp._set("cmap", "viridis")
cp._set("color", "#1B2638")                  # dark lines over viridis's dark half
page._refresh_cvd()
line_issues = [i for i in gp._cvd_check.with_map if i.code == "contrast"]
assert line_issues and "Contour lines of Z" in line_issues[0].message, gp._cvd_check.with_map
assert line_issues[0].level == "caution", "lines are advice, never a failure"
lines.visible = False
page._refresh_cvd()
assert not [i for i in gp._cvd_check.with_map if i.code == "contrast"]

# The contour layer's own card: good / limited / poor over the colormap beneath.
cp.cvd_beneath = lambda: page._cvd_beneath(cp)
lines.visible = True
cp._set("color", "#808080")                 # mid grey over viridis: poor
assert cp.line_cvd.isVisible() and "Poor" in cp.line_cvd.text(), cp.line_cvd.text()
assert "Over T" in cp.line_cvd.text()
assert cp.line_cvd_try.isVisible() and cp._better_line
better = cp._better_line
cp._use_better_line_color()
assert lines.settings["color"] == better
assert "Poor" not in cp.line_cvd.text(), cp.line_cvd.text()
gp._set("cmap", "coolwarm")
page._refresh_cvd()
cp._set("color", "#000000")                 # black over coolwarm: good
assert "Good" in cp.line_cvd.text() and not cp.line_cvd_try.isVisible(), cp.line_cvd.text()
grid.visible = False
page._refresh_cvd()
assert not cp.line_cvd.isVisible(), "nothing beneath: nothing to rate"
grid.visible = True
gp._set("cmap", "viridis")
cp._set("color", "#1B2638")
lines.visible = False
page._refresh_cvd()

dlg = gp.open_cvd_check()
lines.visible = True
page._refresh_cvd()
assert dlg._check.with_map, "the window lists what is drawn with the map"
dlg._on_issue(len(dlg._check.issues))        # the first with-the-map row
assert dlg._highlight is not None
print("SEEN AS OK")
