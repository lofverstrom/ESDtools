import sys
import os
sys.path.insert(0, os.path.dirname(__file__))
import fake_pyside6 as F; F.install()
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src")); os.chdir(ROOT)
import numpy as np
from esdtools.ui import theme; theme.apply_theme("dark")
from esdtools.render import overlays as ov
from esdtools.tools.map_workspace import canvas as plot_canvas
Qt = F.QtCore.Qt
K = plot_canvas.classes()
view = K["PlotMapView"]()
c = view.canvas
print("canvas type", type(c).__name__, "worker", type(c.worker).__name__)
# geometry stand-ins: x = 500 + 10*lon, y = 500 - 10*lat
def to_screen(lons, lats):
    return np.asarray(lons, float) * 10 + 500, 500 - np.asarray(lats, float) * 10
c._to_screen = to_screen
c._lonlat = lambda pos: ((pos.x() - 500) / 10.0, (500 - pos.y()) / 10.0)
c._inside = lambda pos: True
ev_log = []
for name in ("overlayPlaced", "overlayEdited", "overlayClicked", "overlayDeleteRequested",
             "overlayToolChanged", "overlayNote", "shapeDrawn", "drawToolChanged"):
    getattr(c, name).connect(lambda *a, n=name: ev_log.append((n,) + a))
class Ev:
    def __init__(self, x, y, btn=Qt.LeftButton, key=None):
        self.p = F.QPointF(x, y); self.b = btn; self.k = key
    def position(self): return self.p
    def button(self): return self.b
    def modifiers(self): return F._Flags(set())
    def key(self): return self.k
    def accept(self): pass
    def ignore(self): pass
def P(lon, lat): return 500 + 10 * lon, 500 - 10 * lat
def click(lon, lat, btn=Qt.LeftButton):
    x, y = P(lon, lat)
    c.mousePressEvent(Ev(x, y, btn)); c.mouseReleaseEvent(Ev(x, y, btn))
def drag(a, b, btn=Qt.LeftButton, steps=4):
    x0, y0 = P(*a); x1, y1 = P(*b)
    c.mousePressEvent(Ev(x0, y0, btn))
    for t in np.linspace(0, 1, steps + 1)[1:]:
        c.mouseMoveEvent(Ev(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, btn))
    c.mouseReleaseEvent(Ev(x1, y1, btn))
def last(name):
    for e in reversed(ev_log):
        if e[0] == name: return e
items = ov.normalize_all([
    {"kind": "polygon", "points": [[0, 0], [10, 0], [5, 8]]},
    {"kind": "marker", "points": [[20, 20]]},
    {"kind": "rect", "points": [[-20, -10], [-10, -5]]},
    {"kind": "arrow", "points": [[0, -20], [10, -20]]},
    {"kind": "ellipse", "points": [[30, -20]], "size": [5, 3]},
    {"kind": "line", "points": [[-30, 10], [-20, 15], [-10, 10]]},
    {"kind": "text", "points": [[-30, -25]], "text": "Hello"},
])
c.set_overlays(items, 0)
# drag a polygon corner
drag((10, 0), (12, 2))
e = last("overlayEdited"); print("corner drag:", e[1], e[2]["points"]); c.set_overlays([e[2]] + items[1:], 0)
# drag an edge midpoint to add a corner
mid = [h for h in ov.handles(c._ov_items[0]) if h[0][0] == "mid"][0]
drag((mid[1], mid[2]), (6, -3))
e = last("overlayEdited"); print("mid insert:", e[2]["points"]); c.set_overlays([e[2]] + items[1:], 0)
# right-click a corner removes it
click(6, -3, Qt.RightButton)
e = last("overlayEdited"); print("right-click delete:", e[2]["points"]); c.set_overlays([e[2]] + items[1:], 0)
# drag the move handle
cx, cy = ov.center(c._ov_items[0]); drag((cx, cy), (cx + 5, cy + 5))
e = last("overlayEdited"); print("move:", e[2]["points"]); c.set_overlays([e[2]] + items[1:], 0)
# drag the body (inside the polygon, away from handles)
pts = np.array(c._ov_items[0]["points"]); inside = pts.mean(axis=0) + np.array([0.8, -1.2])
n0 = len(ev_log); drag(tuple(inside), tuple(inside + 3)); e = last("overlayEdited"); print("body move:", e[2]["points"] if len(ev_log) > n0 else "no event")
c.set_overlays([e[2]] + items[1:], 0)
# click on the marker selects it
click(20, 20); print("click marker ->", last("overlayClicked"))
c.set_overlays(c._ov_items, 1)
drag((20, 20), (25, 22)); print("marker drag:", last("overlayEdited")[2]["points"])
# click on empty map lets go
click(-40, 40); print("click empty ->", last("overlayClicked"))
# rect corner
c.set_overlays(c._ov_items, 2); drag((-10, -5), (-5, 0)); print("rect corner:", last("overlayEdited")[2]["points"])
# arrow head drag
c.set_overlays(c._ov_items, 3); drag((10, -20), (15, -25)); print("arrow head:", last("overlayEdited")[2]["points"])
# ellipse rx
c.set_overlays(c._ov_items, 4); drag((35, -20), (40, -20)); print("ellipse rx:", last("overlayEdited")[2]["size"])
# Delete key on selected item with no node
c.set_overlays(c._ov_items, 6); c.keyPressEvent(Ev(0, 0, key=Qt.Key_Delete)); print("delete key:", last("overlayDeleteRequested"))
# node select + Delete on the line
c.set_overlays(c._ov_items, 5); x, y = P(-20, 15); c.mousePressEvent(Ev(x, y)); c.mouseReleaseEvent(Ev(x, y))
print("node selected:", c._ov_node); c.keyPressEvent(Ev(0, 0, key=Qt.Key_Delete)); print("line node delete:", last("overlayEdited")[2]["points"])
# Esc lets go
c.keyPressEvent(Ev(0, 0, key=Qt.Key_Escape)); print("esc ->", last("overlayClicked"))
# tools
c.set_overlays(c._ov_items, -1)
c.set_overlay_tool("marker"); print("tool:", last("overlayToolChanged"), last("overlayNote")[1][:30])
click(1, 2); print("placed:", last("overlayPlaced"), "tool now:", repr(c._ov_tool))
c.set_overlay_tool("text"); click(3, 4); print("placed:", last("overlayPlaced")[1])
c.set_overlay_tool("arrow"); drag((0, 0), (10, 5)); print("arrow drag:", last("overlayPlaced")[1])
c.set_overlay_tool("arrow"); click(0, 0); print("after first click note:", last("overlayNote")[1][:40]); click(5, 5); print("arrow 2 clicks:", last("overlayPlaced")[1])
c.set_overlay_tool("circle"); drag((0, 0), (5, 0)); print("circle:", last("overlayPlaced")[1])
c.set_overlay_tool("circle"); c.keyPressEvent(Ev(0, 0, key=Qt.Key_Escape)); print("esc tool:", last("overlayToolChanged"))
c.set_overlay_tool("rect"); print("studio tool:", c.draw_tool, last("overlayToolChanged"), last("drawToolChanged"))
drag((0, 0), (10, 10)); print("rect drawn:", last("shapeDrawn"), "tool after:", repr(c.draw_tool), last("overlayToolChanged"))
c.set_overlay_tool("polygon"); click(0, 0); click(10, 0); click(5, 5); c.keyPressEvent(Ev(0, 0, key=Qt.Key_Return)); print("polygon drawn:", last("shapeDrawn"))
c.set_overlay_tool("line"); c.set_overlay_tool("marker"); print("switch studio->own:", c.draw_tool, repr(c._ov_tool), ev_log[-3:])
c.set_overlay_tool("")
# paint (smoke)
c.set_overlays(c._ov_items, 0)
class P_: 
    def __getattr__(self, n): return lambda *a, **k: None
for sel in range(len(c._ov_items)):
    c.set_overlays(c._ov_items, sel); c._paint_drawing(P_())
c.set_overlay_tool("arrow"); x, y = P(0, 0); c.mousePressEvent(Ev(x, y)); c.mouseMoveEvent(Ev(x + 30, y)); c._paint_drawing(P_())
print("paint ok; hint:", view._base_hint()[:40], "busy:", c.overlay_busy())
print("view center:", c.view_center())
print("ALL CANVAS TESTS PASSED")
