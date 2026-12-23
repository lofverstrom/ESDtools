"""Advanced windows show the values in use (grey) rather than 0, headless."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fake_pyside6 as F; F.install()  # noqa: E702,E401
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
os.chdir(ROOT)
import matplotlib  # noqa: E402
matplotlib.use("Agg")
from esdtools.ui import theme; theme.apply_theme("light")  # noqa: E402,E702
from esdtools.ui import controls as C  # noqa: E402
from esdtools.core import data_model as dm  # noqa: E402
from esdtools.tools.plotter import layer_panel as lp  # noqa: E402
from esdtools.tools.plotter import layer_colorbar as lc  # noqa: E402
from esdtools.ui.text_styles import TextPartsDialog  # noqa: E402

# -- the field itself -----------------------------------------------------------
f = C.FloatField(0.0, 0.0, 72.0, decimals=1, suffix=" pt")
got = []
f.valueEdited.connect(got.append)
f.set_or_auto(None, 8.0)
assert f.is_auto() and f.text() == "8.0 pt" and f.value() == 0.0
f.type_and_finish("8.0 pt")
assert got == [] and f.is_auto(), "untouched: still the default"
f.type_and_finish("11")
assert got == [11.0] and not f.is_auto() and f.text() == "11.0 pt"
f.set_or_auto(None, 8.0)
f.type_and_finish("0")
assert got[-1] == 0.0, "0 goes back to the default"
f.set_or_auto(None, None)
assert f.text() == "Auto"
f.set_or_auto(12.5, 8.0)
assert not f.is_auto() and f.text() == "12.5 pt"

# -- colorbar text and ticks ----------------------------------------------------
layer = dm.LayerSpec(name="T", variable="tas", plot_type="filled")
p = lp.LayerPanel(layer, "label", data=None)
p._set("cbar_scale", 2.0)
t = lc.TextStyleDialog(p)
t.sync(p.s)
assert t.size.is_auto() and t.size.text() == "24.0 pt", t.size.text()   # (12 pt x 2 since round 97)
assert t.ticks.text() == "20.0 pt"
k = lc.TickDialog(p)
k.sync(p.s)
assert k.tick_length.text() == "7.0 pt" and k.tick_width.text() == "1.6 pt"
assert k.minor_length.text() == "4.0 pt" and k.minor_width.text() == "1.2 pt"
p._set("cbar_label_size", 9.0)
t.sync(p.s)
assert not t.size.is_auto() and t.size.text() == "9.0 pt"
t._reset()
assert t.size.is_auto()
p._open_text_style()
p._set("cbar_scale", 1.0)
assert p._text_dialog.size.text() == "12.0 pt", "follows the colorbar's scale"

# -- titles ---------------------------------------------------------------------
titles = {"left": "", "center": "", "right": "", "size": 14.0, "weight": "normal",
          "left_size": None, "center_size": 18.0}
d = TextPartsDialog(None, "Titles", (("left", "Left"), ("center", "Center")),
                    lambda: titles, titles.__setitem__)
assert d._w["left"]["size"].is_auto() and d._w["left"]["size"].text() == "14.0 pt"
assert d._w["center"]["size"].text() == "18.0 pt"
titles["size"] = 10.0
d.sync()
assert d._w["left"]["size"].text() == "10.0 pt", "follows the tab's size"
print("AUTO VALUES OK")

# -- "Opening…" on the Studio buttons --------------------------------------------
from PySide6.QtCore import QTimer  # noqa: E402
later = []
QTimer.singleShot = staticmethod(lambda ms, fn, *a: later.append((ms, fn)))
btn = C.dark_button("Colormap Studio")
ran = []
click = C.busy_click(btn, "Opening Colormap Studio…", lambda: ran.append(btn.text()))
click()
assert btn.text() == "Opening Colormap Studio…" and not btn.isEnabled() and not ran
click()                                     # a second click while busy: nothing
assert len(later) == 1
later.pop(0)[1]()
assert ran == ["Opening Colormap Studio…"], "the work runs with the busy text showing"
assert btn.text() == "Colormap Studio" and btn.isEnabled()
click2 = C.busy_click(btn, "Opening…", lambda: 4000)
click2()
later.pop(0)[1]()
assert btn.text() == "Opening…", "held while a separate window starts"
ms, fn = later.pop(0)
assert ms == 4000
fn()
assert btn.text() == "Colormap Studio" and btn.isEnabled()
asked = []
p.colormapStudioRequested.connect(asked.append)
p.studio_btn.click()
later.pop(0)[1]()
assert asked == [p] and p.studio_btn.text() == "Open colormap studio"
print("BUSY OK")

# -- the shade grid picker: vivid, then muted on a second click -----------------
from esdtools.ui import colors as cl  # noqa: E402
gp = C.ShadeGridPicker()
gp.toggle("Red")
assert gp.variant() == "vivid"
assert [c.property("hex") for c in gp.chips()] == [x for r in cl.shade_grid_for("Red") for x in r]
gp.toggle("Red")
assert gp.variant() == "muted" and gp.open_family() == "Red"
assert [c.property("hex") for c in gp.chips()] == [
    x for r in cl.shade_grid_for("Red", variant="muted") for x in r]
gp.toggle_variant("Teal")
assert gp.open_family() == "Teal" and gp.variant() == "muted"
print("GRID VARIANTS OK")
