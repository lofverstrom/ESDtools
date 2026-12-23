import sys
import os
import copy
sys.path.insert(0, os.path.dirname(__file__))
import fake_pyside6 as F; F.install()
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src")); os.chdir(ROOT)
from esdtools.ui import theme; theme.apply_theme(sys.argv[1] if len(sys.argv) > 1 else "light")
from esdtools.core import map_bridge as mb
if "--nomap" not in sys.argv:
    mb.available = lambda: (True, "")
from esdtools.tools.plotter import plot_page
from esdtools.render import overlays as ov
page = plot_page.PlotPage()
print("tabs:", [page.tabs.tabText(i) for i in range(page.tabs.count())])
op = page.overlay_panel
print("overlay panel:", type(op).__name__ if op else None)
if op is None:
    print("NO-MAP PATH OK"); sys.exit(0)
c = page.view.canvas
# add via panel and check page state + canvas
op.add_kind.setCurrentIndex(op.add_kind.findData("polygon"))
op._add_at_center()
print("annotations:", [a["name"] for a in page._annotations], "canvas items:", len(c._ov_items), "sel:", c._ov_sel)
opts = page.figure_options(); print("figure options annotations:", len(opts["annotations"]))
st = page.figure_state(); print("figure_state annotations:", len(st["annotations"]))
# canvas events route to panel
c.overlayPlaced.emit({"kind": "marker", "points": [[1, 2]], "size": [], "tool": "marker"})
print("after placed:", [a["name"] for a in page._annotations], "sel", op.selected_index())
c.shapeDrawn.emit({"kind": "rect", "points": [[0, 0], [10, 10]], "size": []})
print("after drawn:", [a["name"] for a in page._annotations])
it = copy.deepcopy(page._annotations[0]); it = ov.moved(it, 1, 1)
c.overlayEdited.emit(0, it); print("edited:", page._annotations[0]["points"][0])
c.overlayClicked.emit(1); print("clicked -> sel", op.selected_index(), "tab", page.tabs.tabText(page.tabs.currentIndex()))
c.overlayDeleteRequested.emit(1); print("deleted ->", [a["name"] for a in page._annotations])
op.tool_chips["arrow"].click(); print("tool -> canvas", repr(c._ov_tool))
c.set_overlay_tool(""); print("panel tool after cancel:", repr(op._tool))
op.great_chip.click(); print("great default on canvas:", c.great_circle_default)
# cities through the page into the map state
op.city_chips["capitals"].click(); print("map capitals:", page.map_panel.state()["content"]["capitals"])
op.night_chip.click(); print("map daynight:", page.map_panel.state()["content"]["daynight"])
# apply_state round trip (undo / load)
fig = page.figure_state(); ms = page.map_panel.state()
page.apply_state(ms, fig); print("apply_state ->", [a["name"] for a in page._annotations])
# Shapes that come in with a map (a saved view, an older plot) become overlays
back = copy.deepcopy(page.map_panel.state())
back["content"]["shapes"] = [{"kind": "rect", "points": [[0, 0], [10, 10]], "size": []}]
page._set_map_state(page._absorb_studio_shapes(back))
print("after absorbing:", [a["name"] for a in page._annotations],
      "map shapes:", page.map_panel.state()["content"]["shapes"])
assert page.map_panel.state()["content"]["shapes"] == []
# layers path keeps overlays tab
page._show_layers([], None, [], [])
print("tabs after layers:", [page.tabs.tabText(i) for i in range(page.tabs.count())])
print("ALL PAGE TESTS PASSED")
mp = page.map_panel
mp.label_size.setText("11"); mp.label_size._commit(); print("label size ->", mp.state()["content"]["label_style"]["size"])
e = mp.title_edits["right"]; e.cursorPositionChanged.emit(0, 0)
e.insert = lambda t: setattr(e, "_text", e._text + t)
# find the insert buttons: emit through title_token_row via button clicks is internal; call via tooltip search
print("titles before:", mp.titles()["right"])
fp = page.figure_panel
page.set_overlays_visible(False); print("overlays chip:", page._overlays_chip.isChecked(), "opts:", page.figure_options()["show_overlays"], "canvas items:", len(page.view.canvas._ov_items))
page.set_all_visible(True); print("after All:", page._show_overlays)
print("chips:", [page._chip_grid.itemAtPosition(0, c).widget().text() for c in range(2)])
print("PAGE EXTRA OK")
tb = page.tabs
print("deck buttons:", [b.text() for b in tb.buttons()])
tb.buttons()[-1].click(); print("clicked last ->", page.tabs.tabText(page.tabs.currentIndex()))
print("checked:", [b.isChecked() for b in tb.buttons()])
print("elide:", plot_page.elide("A very long layer name that cannot fit anywhere at all", 14, 100))
print("DECK OK")
