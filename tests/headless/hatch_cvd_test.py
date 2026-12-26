"""Hatching gets the colour-vision rating contour lines get, headless."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fake_pyside6 as F; F.install()  # noqa: E702,E401
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
os.chdir(ROOT)
import numpy as np  # noqa: E402
import matplotlib  # noqa: E402
matplotlib.use("Agg")
from esdtools.ui import theme; theme.apply_theme("light")  # noqa: E402,E702
from esdtools.core import cvd  # noqa: E402
from esdtools.core import data_model as dm  # noqa: E402
from esdtools.render import map_render as mr  # noqa: E402
from esdtools.tools.plotter import layer_panel as lp  # noqa: E402

# -- the core: only the hatched part of the map counts ---------------------------
vir = [matplotlib.colors.to_hex(matplotlib.colormaps["viridis"](i / 255)) for i in range(256)]
low = cvd.hatch_rating(vir, "#1B2638", [(0.0, 0.3)])
high = cvd.hatch_rating(vir, "#1B2638", [(0.7, 1.0)])
assert low.rating == "poor" and high.rating == "good", (low, high)
assert cvd.hatch_rating(vir, "#1B2638", []) is None
assert cvd.better_hatch_color(vir, "#1B2638", [(0.0, 0.3)]) == "#FFFFFF"
# A light shade under dark hatching helps it show.
shaded = cvd.hatch_rating(vir, "#1B2638", [(0.0, 0.3)], face="#FFFFFF", alpha=0.6)
assert shaded.share < low.share
assert cvd.check_hatching(vir, "#1B2638", [(0.7, 1.0)]) is None
issue = cvd.check_hatching(vir, "#1B2638", [(0.0, 0.3)])
assert issue is not None and issue.level == "caution" and issue.where[1] < 90

# -- a filled layer's Hatching card ------------------------------------------------
lat = np.linspace(-80, 80, 17)
lon = np.linspace(0, 350, 36)
z = np.ma.masked_array(np.tile(np.linspace(0, 10, 36), (17, 1)))
layer = dm.LayerSpec(name="T", variable="tas", plot_type="filled")
layer.settings.update(cmap="viridis", vmin=0.0, vmax=10.0, range="manual")
d = mr.LayerData(index=0, kind="filled", name="T", lon=lon, lat=lat, z=z, units="K",
                 label="t", when="", settings=mr.settings_for("filled", layer.settings))
p = lp.LayerPanel(layer, "label", data=d)
assert not p.hatch_cvd.isVisible(), "no hatching, no rating"
p._set_many(hatch=True, hatch_rule="below", hatch_value=2.5, hatch_color="#1B2638")
spans = p.hatch_spans(p.s)
assert spans and spans[0][0] == 0.0 and 0.15 < spans[0][1] < 0.35, spans
# Hard to see: the shaded box, as the Colormap card's, with up to three colors to
# try side by side, and Back / Apply always there (greyed until one is tried).
box = p.hatch_cvd_title.text()
assert p.hatch_cvd_box.isVisible() and not p.hatch_cvd.isVisible()
assert "poor" in box or "limited" in box, box
tries = [c for c in p.hatch_try_chips if c.isVisible()]
assert 1 <= len(tries) <= 3 and len(p._better_hatch) == len(tries)
assert not p.hatch_back.isEnabled() and not p.hatch_apply.isEnabled()
# The colormap's check still knows of it, but its line under the badge doesn't
# repeat it (that is the Hatching card's: nothing in the Colormap card moves).
assert any(c[0] == "Hatching" for c in p._cvd_with(p.s))
assert "Hatching" not in p.cvd_with.text()
# Previewed first: Back puts the old color back ...
offered = list(p._better_hatch)
p._preview_better_hatch(0)
tried = p.s["hatch_color"]
assert tried == offered[0] and p.hatch_back.isEnabled() and p.hatch_cvd_box.isVisible()
assert p._better_hatch == offered, "the same colors offered while trying them"
assert p.hatch_try_names[0].text().startswith("\u25B8"), "the one tried marked"
assert p.hatch_try_chips[0].color().upper() == tried.upper()
p.end_hatch_preview(False)
assert p.s["hatch_color"] == "#1B2638" and not p.hatch_back.isEnabled()
# ... Apply keeps it.
p._preview_better_hatch(0)
p.end_hatch_preview(True)
assert p.s["hatch_color"] == tried and not p.hatch_cvd_box.isVisible()
assert "good" in p.hatch_cvd.text(), p.hatch_cvd.text()
# Over the high end, dark hatching is fine.
p._set_many(hatch_rule="above", hatch_value=8.0, hatch_color="#1B2638")
assert "good" in p.hatch_cvd.text() and not p.hatch_cvd_box.isVisible()
# Reversed colormap: the same values sit at the other end.
p._set("reverse", True)
assert p.hatch_spans(p.s)[0][0] == 0.0
print("HATCH CVD OK")
