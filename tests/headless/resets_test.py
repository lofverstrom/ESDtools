"""Resets: Reset map at the top of the Map tab, Reset overlays at the top of
the Overlays tab, the View and Gridlines & labels cards' Resets, and Reset plot in
the Plot page's top bar (every tab, the data kept); each asks first (the
stand-in's question is answered Cancel: nothing changes). Gridline labels
placed by hand are drawn only with By hand chosen. Red buttons fill on
hover."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_pyside6 as F; F.install()  # noqa: E702,E401
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
os.chdir(ROOT)

from esdtools.core import map_bridge as mb  # noqa: E402
mb.available = lambda: (True, "")
from esdtools.maps import codegen as cg  # noqa: E402
from esdtools.tools.plotter import plot_page  # noqa: E402

page = plot_page.PlotPage()
mp, op = page.map_panel, page.overlay_panel
assert page.reset_all_btn is not None and page.reset_all_btn.text() == "Reset plot"
# (The page's name and Reset plot in a widget of their own, kept: a loose
# layout in a loose layout, deleted by Python, crashed opening Projection Studio.)
assert page._name_box is not None
assert mp.reset_btn.text() == "Reset map" and op.reset_btn.text() == "Reset overlays"
start = mp.state()

# -- Reset map ---------------------------------------------------------------------
st = mb.with_projection(start, "Robinson")
st["content"]["label_style"] = dict(cg.label_spec(st["content"]), place="hand", size=14.0)
page._set_map_state(st)
mp._set_title("left", "My title")
mp._on_overlay("land", True)
assert not mp.reset_all(), "asked first: Cancel keeps it"
assert mp.state()["projection"] == "Robinson"
assert mp.reset_all(ask=False)
assert mp.state()["projection"] == start["projection"]
assert cg.label_spec(mp.state()["content"]) == cg.label_spec(start["content"])
assert mp.titles()["left"] == "" and not mp.overlay()["land"]

# -- the cards' Resets: the shape and frame (View), the labels (Gridlines & labels) -----
st = mp.state()
st["content"]["edge"] = dict(cg.edge_spec(st["content"]), frame="alternating")
st["content"]["label_style"] = dict(cg.label_spec(st["content"]), place="inside")
page._set_map_state(st)
mp._reset_view()
assert cg.edge_spec(mp.state()["content"])["frame"] == "plain"
assert cg.label_spec(mp.state()["content"])["place"] == "inside", "the labels stay"
assert mp._reset_lines_card(ask=False)
assert cg.label_spec(mp.state()["content"])["place"] == "edges"

# -- labels placed by hand: drawn only with By hand -----------------------------------
op.add_grid_label(10.0, 41.0)
op.add_drawn({"kind": "marker", "points": [[0.0, 0.0]]})
drawn = page._drawn_annotations()
assert drawn[0]["visible"] is False and drawn[1].get("visible", True), "Edges: hidden"
st = mp.state()
st["content"]["label_style"] = dict(cg.label_spec(st["content"]), place="hand")
page._set_map_state(st)
assert page._drawn_annotations()[0].get("visible", True), "By hand: drawn"
assert mp.grid_box.table.rowCount() == 1

# -- Reset overlays ----------------------------------------------------------------
op._set_legend("show", "auto")
assert not op.reset_all()
assert len(op.items()) == 2
assert op.reset_all(ask=False)
assert len(op.items()) == 1 and op.items()[0]["grid"], "the Map tab's labels stay"
assert op.legend()["show"] == "off"

# -- Reset plot -----------------------------------------------------------------------
page._set_map_state(mb.with_projection(mp.state(), "Mollweide"))
op.add_drawn({"kind": "marker", "points": [[5.0, 5.0]]})
assert not page.reset_everything()
assert mp.state()["projection"] == "Mollweide"
assert page.reset_everything(ask=False)
assert mp.state()["projection"] == start["projection"]
assert all(it.get("grid") for it in op.items())

# -- red buttons fill on hover ---------------------------------------------------------
from esdtools.ui import theme  # noqa: E402
sheet = theme.QSS if hasattr(theme, "QSS") else ""
src = open(os.path.join(ROOT, "src/esdtools/ui/theme.py")).read()
assert "QPushButton#Danger:hover { border-color: $DANGER; background: $DANGER;" in src
print("RESETS OK")
