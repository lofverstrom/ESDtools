"""Color vision in the Plot page's colormap card: the rating note under the
colormap, safe colormaps to switch to, and "Color-blind safe" in Category."""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
import fake_pyside6 as F; F.install()  # noqa: E702,E401
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src")); os.chdir(ROOT)  # noqa: E702
from esdtools.ui import theme; theme.apply_theme("light")  # noqa: E402,E702
import matplotlib  # noqa: E402
matplotlib.use("Agg")
from esdtools.core import data_model as dm  # noqa: E402
from esdtools.tools.plotter import layer_panel as lp  # noqa: E402
from esdtools.tools.plotter import layer_colormap  # noqa: E402

layer = dm.LayerSpec(name="L", variable="t", plot_type="filled")
p = lp.LayerPanel(layer, "label", data=None)
cu = p.cm.cu
assert cu.SAFE_CATEGORY in [p.cat_combo.itemText(i) for i in range(p.cat_combo.count())]

# viridis (the default): the Studio's badge says safe, nothing suggested.
p._set("cmap", "viridis")
assert p.cvd_badge.isVisible() and p._cvd_check.rating == "safe"
assert not p.cvd_try.isVisible()

# RdYlGn: not safe. The warning at once, with a sign that safe colormaps
# are being looked for (on a thread: ui/background.py) ...
from esdtools.ui import background  # noqa: E402
pending = []
background.run = lambda fn, done, name="": pending.append((fn, done))
p._set("cmap", "RdYlGn")
assert p.cvd_try.isVisible() and not p._cvd_alts and p.cvd_looking_note.isVisible()
assert "Looking for" in p.cvd_looking_note.text() and len(pending) == 1
# ... then, found, they are offered; one click uses one.
fn, done = pending.pop()
done(fn(), None)
# (Here on: found at once. The stand-in Qt has no event loop to hand a
# thread's result back to this one, so a real thread would answer on its own.)
background.run = lambda fn, done, name="": done(fn(), None)
assert not p.cvd_looking_note.isVisible()
check = p._cvd_check
print("RdYlGn:", check.rating, check.summary())
assert check.rating == "problem" and check.kind == "diverging"
assert check.rating == cu.cvd_rating("RdYlGn").rating, "the badge agrees with the list's mark"
assert p.cvd_try.isVisible() and p._cvd_alts, "suggestions"
assert all(cu.cvd_rating(n).safe and cu.cvd_rating(n).kind == "diverging" for n in p._cvd_alts)
print("  try:", p._cvd_alts)
first = p._cvd_alts[0]
p._preview_cvd_alternative(0)
p.end_cvd_preview(True)
assert layer.settings["cmap"] == first and p._cvd_check.rating == "safe"

# The check window: the same check, live.
dlg = p.open_cvd_check()
assert dlg is p.open_cvd_check() and dlg._check.rating == "safe"
p._on_cvd_severity(0.5)
assert dlg._check.continuous.severity == 0.5
assert p._cvd_check.continuous.severity == 1.0, "the badge stays at full severity"
p._on_cvd_kind("qualitative")
assert dlg._check.kind == "qualitative"
p._on_cvd_kind("auto")

# A categorical map: rated on its own colors, as the list's mark is.
p._set("cmap", "Dark2")
assert p._cvd_check.rating == cu.cvd_rating("Dark2").rating == "problem"
assert p._cvd_check.n_boxes == 8
assert not p.cvd_try.isVisible(), "no named categorical map is safe whole"

# A colormap from Colormap Studio: rated from the colors the Studio checked
# (its project's) and as the Studio checked them.
studio_colors = cu.discretize_colormap("viridis", 9)
p._set("cmap", {"name": "mine", "colors": cu.interpolate_hex_list(studio_colors, 128),
                "project": {"colors": studio_colors, "vision": {"kind": "sequential"}}})
assert p._cvd_anchors == studio_colors and p._cvd_check.kind == "sequential"
assert p._cvd_check.rating == "safe"
p._set("cmap", {"name": "rg", "colors": ["#D62728", "#FFFFFF", "#2CA02C"]})
assert p._cvd_check.rating == "problem"
# Source Colormap Studio (Colormap Studio's "This project"; no second entry),
# the tabs' colormaps in the box and, under Loaded, the one in use, chosen.
studio = p.source_combo.findData(cu.STUDIO_SOURCE)
assert p.source_combo.itemText(studio) == "Colormap Studio"
assert p.source_combo.currentText() == "Colormap Studio"
assert p.source_combo.findData("colormap-studio") < 0, "no second entry"
assert p.source_combo.findText("This project") < 0
texts = [p.cmap_combo.itemText(i) for i in range(p.cmap_combo.count())]
assert "Loaded" in texts and texts[-1] == "rg", texts
assert p.cmap_combo.currentText() == "rg" and p.cmap_combo.is_custom()
assert not hasattr(p, "custom_bar")
p._set("reverse", True)
assert p.cmap_combo.currentText() == "rg" and p.cmap_combo._reversed
p._set("reverse", False)
# A tab of Colormap Studio's (open in this window): listed above Loaded, and
# picking it uses its colors, with the Studio's project, on that tab.
cu.set_studio_colors("splice", ["#000000", "#FF0000", "#FFFFFF"])
cu.set_project_reader(lambda: {"tabs": {}, "tab": "image", "name": "x"})
p._refill_cmaps()
texts = [p.cmap_combo.itemText(i) for i in range(p.cmap_combo.count())]
assert texts.index("Splice tab") < texts.index("Loaded"), texts
p.cmap_combo.setCurrentIndex(texts.index("Splice tab"))
spec = p.s["cmap"]
assert isinstance(spec, dict) and spec["name"] == "Splice tab"
assert spec["colors"] == ["#000000", "#FF0000", "#FFFFFF"]
assert spec["project"]["tab"] == "splice", "reopened on the tab it came from"
assert p.cmap_combo.currentText() == "Splice tab" and p.cmap_combo.is_custom()
cu.set_project_reader(None)
cu.set_studio_colors("splice", [])
# Choosing a package's Source goes back to its colormaps (the first one taken).
p.source_combo.setCurrentIndex(p.source_combo.findData(cu.MATPLOTLIB_SOURCE))
assert isinstance(p.s["cmap"], str) and not p.cmap_combo.is_custom()
# Colormap Studio with nothing in it: the box says so (no matplotlib list).
p.source_combo.setCurrentIndex(studio)
texts = [p.cmap_combo.itemText(i) for i in range(p.cmap_combo.count())]
assert texts == [layer_colormap.STUDIO_EMPTY], texts
assert isinstance(p.s["cmap"], str), "nothing chosen: the layer keeps its colormap"
p.source_combo.setCurrentIndex(p.source_combo.findData(cu.MATPLOTLIB_SOURCE))

# Category "Color-blind safe": only safe maps listed, for any source.
i = p.cat_combo.findText(cu.SAFE_CATEGORY)
p.cat_combo.setCurrentIndex(i)
names = p._cmap_names()
assert names and all(cu.cvd_rating(n).safe for n in names) and "jet" not in names
print("safe matplotlib maps:", len(names))
# The color chips under Missing data's as wide as it (layer_colormap._same_width):
# One color's Color chip (and a gridded layer's Edge color).
follow = p.missing_swatch.__dict__["_same_width"]
from PySide6.QtCore import QEvent  # noqa: E402


class _Resized:
    def type(self):
        return QEvent.Resize


p.missing_swatch.width = lambda: 137
follow.eventFilter(p.missing_swatch, _Resized())
assert p.one_swatch.width() == 137, "Color as wide as Missing data"
print("CVD OK")
