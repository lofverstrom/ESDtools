"""The map workspace on its own (what Projection Studio will be built on): its
tabs, saved views, the map's code, undo, and the Map tab's image windows. And
the Plot page built on it."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_pyside6 as F; F.install()  # noqa: E702,E401
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
os.chdir(ROOT)

from esdtools.core import map_bridge as mb  # noqa: E402
mb.available = lambda: (True, "")
from esdtools.tools.map_workspace import views as V  # noqa: E402

# Saved views live in (fake) settings: start empty.
store = {}


class _Settings:
    def __init__(self, *a):
        pass

    def value(self, key, default=None):
        return store.get(key, default)

    def setValue(self, key, value):
        store[key] = value


V.QSettings = _Settings
from esdtools.tools.map_workspace.workspace import MapWorkspace  # noqa: E402

ws = MapWorkspace()
tabs = [ws.tabs.tabText(i) for i in range(ws.tabs.count())]
print("tabs:", tabs)
assert tabs == ["Map", "Overlays"], tabs     # saved views: at the bottom of Map
assert not ws.open_views_btn.isEnabled(), "nothing saved yet"
assert ws._render_layers() == [] and ws.save_btn is not None
assert not ws.map_panel.order_box.isVisible(), "no layers: no drawing order"

# Saved views: save, change the map, see "edited", update, open, remove, restore.
vp = ws.views_panel
from PySide6.QtWidgets import QInputDialog
ws.save_current_view()                       # (the name asked for: Cancel saves nothing)
assert len(vp.views) == 0
QInputDialog.next_text = "My map"
ws.save_current_view()
assert len(vp.views) == 1 and V.KEY in store, "saved, and kept"
assert vp.views[0]["name"] == "My map"
QInputDialog.next_text = "Arctic"
ws.rename_saved_view(0)
assert vp.views[0]["name"] == "Arctic" and "Arctic" in store[V.KEY], "renamed, and kept"
assert ws.open_views_btn.isEnabled() and "(1)" in ws.open_views_btn.text()
name = vp.views[0]["name"]
print("saved view:", name)
st = ws.map_panel.state()
st2 = mb.with_projection(st, "Robinson")
ws._set_map_state(st2)
assert not V.same_view(vp.views[0], ws.map_panel.state()), "the map moved on"
vp._update(vp.cards[0])
assert V.same_view(vp.views[0], ws.map_panel.state()) and vp.views[0]["name"] == name
ws._set_map_state(st)
vp._open(vp.cards[0])
assert ws.map_panel.state()["projection"] == "Robinson", "opening a view shows it"
vp._remove(vp.cards[0])
assert vp.views == [] and vp.restore_btn.isVisible() is not False
vp.restore_removed()
assert len(vp.views) == 1
again = V.load_views(ws.S.cg.normalize)
assert len(again) == 1 and again[0]["name"] == name, "read back from the settings"

# The map's code.
# (Writing the code needs Cartopy: here it can only say so.)
ws.copy_code()
print("status:", ws.status.text())
assert "Copied" in ws.status.text() or "Can't write" in ws.status.text()
assert ws._code_state()["content"]["shapes"] == []

# Undo and redo on the workspace alone.
ws._record_history()
before = ws.map_panel.state()["projection"]
ws._set_map_state(mb.with_projection(ws.map_panel.state(), "Mollweide"))
ws._record_history()
ws.undo()
assert ws.map_panel.state()["projection"] == before, (before, ws.map_panel.state()["projection"])
ws.redo()
assert ws.map_panel.state()["projection"] == "Mollweide"
# Undo with names: the button says the step; ▾ lists them; undo_to goes back several.
ws._restored()                       # (the restore ends on the next turn of the event loop)
assert ws.undo_btn.text().endswith("Undo Projection"), ws.undo_btn.text()
assert "Projection" in ws.undo_btn.toolTip() and "Mollweide" in ws.undo_btn.toolTip()
ws._set_map_state(mb.with_projection(ws.map_panel.state(), "Robinson"))
ws._record_history()
steps = ws.step_list()
assert [s.short for _p, s in steps][:2] == ["Projection", "Projection"], steps
assert "Robinson" in steps[0][1].full and steps[0][1].where == "Map"
ws.undo_to(steps[1][0] - 1)                                 # (to before Mollweide)
assert ws.map_panel.state()["projection"] == before
ws.redo()
ws.redo()
assert ws.map_panel.state()["projection"] == "Robinson"
ws.undo()                                                   # (Mollweide again, for below)

# The Map tab's windows from Projection Studio: images kept on disk, detail per layer.
mp = ws.map_panel
mp.show_images()
mp.show_detail()
assert mp.images_dialog is not None and mp.detail_dialog is not None
same = mp.confirm_downloads(mp.state())
assert same["projection"] == "Mollweide"

# The Plot page is a workspace too, with its layers' controls on top.
from esdtools.tools.plotter import plot_page  # noqa: E402
page = plot_page.PlotPage()
assert isinstance(page, MapWorkspace)
page.map_panel.set_overlay({"land": True})
assert page.map_panel.order_box.isVisible(), "with layers and a fill: the drawing order"
ws.map_panel.set_overlay({"land": True})
assert not ws.map_panel.order_box.isVisible()
print("plot tabs:", [page.tabs.tabText(i) for i in range(page.tabs.count())])
assert page.views_panel is not None and page._history_ids is None, "undo starts with layers"
menu = plot_page.export_menu(None, lambda k: None, page)
texts = [a.text() for a in menu.actions()]
print("export menu:", texts)
assert any("Copy the code" in t for t in texts) and any("Export the code" in t for t in texts)
print("WORKSPACE OK")
os._exit(0)
