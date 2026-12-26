"""Sketch Studio (headless): the window and its pages, the palette, drawing
through the canvas's mouse and key handlers, the inspector following the
selection and changing it, text in place, saving and opening, exporting
SVG, and the settings."""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fake_pyside6 as F; F.install()  # noqa: E702,E401
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))

from PySide6.QtCore import QPointF, Qt  # noqa: E402

from esdtools.tools.sketch_studio import app as A  # noqa: E402
from esdtools.tools.sketch_studio import model as M  # noqa: E402
from esdtools.tools.sketch_studio import prefs  # noqa: E402

prefs._qs = lambda: (_ for _ in ()).throw(RuntimeError("no settings here"))
prefs.put("reopen_last", False)


class Ev:
    def __init__(self, x, y, button=None, mods=(), key=None, text=""):
        self._p = QPointF(x, y)
        self._b = Qt.LeftButton if button is None else button
        self._m = F._Flags(set(mods))
        self._k = key
        self._t = text

    def position(self):
        return self._p

    def button(self):
        return self._b

    def modifiers(self):
        return self._m

    def key(self):
        return self._k

    def text(self):
        return self._t

    def isAutoRepeat(self):
        return False

    def accept(self):
        pass


w = A.build_window()
titles = [b.full_text.strip() for b in w.nav_buttons]
assert titles == ["All apps", "Sketch", "Settings", "How to", "About", "How to cite"], titles
assert w.current_tool() == "sketch" and w.canvas is not None
cv, ctl, ins = w.canvas, w.ctl, w.inspector
cv.zoom, cv.offset = 1.0, QPointF(0, 0)
ctl.scale = 1.0
ctl.doc.page.snap = False


def click(x, y, mods=()):
    cv.mousePressEvent(Ev(x, y, mods=mods))
    cv.mouseReleaseEvent(Ev(x, y, mods=mods))


def drag(x0, y0, x1, y1, mods=()):
    cv.mousePressEvent(Ev(x0, y0, mods=mods))
    cv.mouseMoveEvent(Ev((x0 + x1) / 2, (y0 + y1) / 2, mods=mods))
    cv.mouseMoveEvent(Ev(x1, y1, mods=mods))
    cv.mouseReleaseEvent(Ev(x1, y1, mods=mods))


# The palette: a shape, then a click on the page.
w.tool_palette.choose("shape", "rounded")
assert ctl.tool == "shape" and w.tool_palette.buttons["shape:rounded"].isChecked()
click(200, 150)
box = ctl.doc.items[-1]
assert box.kind == "rounded" and ctl.selection == [box.id] and ctl.tool == "select"
assert ins.title.text() == M.KIND_NAMES["rounded"]
assert "corner" in ins.param_rows, "the shape's own settings show"
# Keys pick tools: O for an ellipse, then a drag draws it.
cv.keyPressEvent(Ev(0, 0, key=Qt.Key_O, text="o"))
assert ctl.tool == "shape" and ctl.place_kind == "ellipse"
drag(500, 100, 640, 200)
ell = ctl.doc.items[-1]
assert ell.kind == "ellipse" and (ell.w, ell.h) == (140, 100)
# A connector between them (C, then a drag from one to the other).
cv.keyPressEvent(Ev(0, 0, key=Qt.Key_C, text="c"))
assert ctl.tool == "connector"
drag(200, 150, 570, 150)
con = ctl.doc.items[-1]
assert con.is_connector and (con.a.item, con.b.item) == (box.id, ell.id)
assert ins.line_card.isVisible() and not ins.page_card.isVisible()
# The inspector changes the selection: an arrowhead, the routing, a slider drag.
ins.end_head.setCurrentIndex(ins.end_head.findData("stealth"))
ins.end_head.currentIndexChanged.emit(ins.end_head.currentIndex())
assert con.end_head == "stealth"
ins.routing.changed.emit("curved")
assert con.routing == "curved"
n_undo = len(ctl.doc._undo)
ins.head_size.changed.emit(1.4, False)
ins.head_size.changed.emit(1.8, False)
ins.head_size.changed.emit(2.0, True)
assert con.head_size == 2.0 and len(ctl.doc._undo) == n_undo + 1, "one undo step per drag"
# Select the box: a preset, then text in place.
click(160, 150)
assert ctl.selection == [box.id]
ctl.apply_preset("Navy")
assert box.style.fill == "#1A2846"
cv.mouseDoubleClickEvent(Ev(200, 150))
assert cv._editing == box.id
cv.editor.setPlainText("Observations")
cv.editor.done.emit(True)
assert box.text == "Observations" and not cv._editing
# Escape while editing a new text box: it goes.
cv.mouseDoubleClickEvent(Ev(900, 500))
new_id = cv._editing
assert new_id and ctl.doc.get(new_id).kind == "text"
cv.editor.setPlainText("")
cv.editor.done.emit(False)
assert ctl.doc.get(new_id) is None
# Delete, undo.
click(160, 150)
cv.keyPressEvent(Ev(0, 0, key=Qt.Key_Delete))
assert ctl.doc.get(box.id) is None
w.ctl.undo()
assert ctl.doc.get(box.id) is not None and ctl.doc.get(box.id).text == "Observations"
# Arrange and Align through the window's menus' functions.
ctl.select([i.id for i in ctl.doc.shapes()])
ctl.align("top")
assert len({round(s.y) for s in ctl.doc.shapes()}) == 1
ctl.group()
assert all(s.group for s in ctl.doc.shapes())
# Nothing selected: the inspector shows the page, and sets the next look.
cv.keyPressEvent(Ev(0, 0, key=Qt.Key_Escape))
assert not ctl.selection and ins.page_card.isVisible()
ins.fill.colorPicked.emit("#E7F6EC")
assert ctl.style.fill == "#E7F6EC"

# Drawing runs (the fake painter takes anything: this checks the code paths).
from esdtools.tools.sketch_studio import painter as P  # noqa: E402
ctl.doc.items[0].style.shadow = True
ctl.select([ctl.doc.items[0].id])
ctl.hover, ctl.hover_anchor, ctl.tool = ctl.doc.items[1].id, "n", "connector"
ctl.preview = (M.End(ctl.doc.items[0].id), (300.0, 300.0))
ctl.rubber = (0, 0, 40, 40)
cv.paintEvent(None)
ctl.preview, ctl.rubber, ctl.tool = None, None, "select"
for kind in M.KINDS:
    P.thumbnail(kind)
for head in M.HEADS:
    P.head_thumbnail(head)
P.render_image(ctl.doc, P.region_of(ctl.doc, "drawing"), 2.0)
P.write_pdf(ctl.doc, os.path.join(tempfile.mkdtemp(), "x.pdf"), P.region_of(ctl.doc, "page"))
ctl.clear_selection()

# The line tool (L, a drag): a line, titled Line in the inspector.
n_items = len(ctl.doc.items)
cv.keyPressEvent(Ev(0, 0, key=Qt.Key_L, text="l"))
assert ctl.tool == "line" and w.tool_palette.buttons["line"].isChecked()
assert ins.line_card.isVisible() and ins.line_card.title_label.text() == "Line"
ins.end_head.setCurrentIndex(ins.end_head.findData("circle"))
ins.end_head.currentIndexChanged.emit(ins.end_head.currentIndex())
assert ctl.line_end_head == "circle" and ctl.end_head != "circle", "the next lines' only"
cv.mousePressEvent(Ev(100, 600))
cv.mouseMoveEvent(Ev(200, 640))
assert ctl.line_preview is not None
cv.paintEvent(None)                                   # the line as it is drawn
cv.mouseReleaseEvent(Ev(300, 600))
line = ctl.doc.items[-1]
assert line.is_connector and line.end_head == "circle" and ctl.line_preview is None
assert ins.title.text() == "Line"
# The freeform tool (F, a drag round and back): a closed shape.
w.tool_palette.choose("freeform", "")
import math  # noqa: E402
pts = [(700 + 80 * math.cos(2 * math.pi * k / 60), 600 + 60 * math.sin(2 * math.pi * k / 60))
       for k in range(61)]
cv.mousePressEvent(Ev(*pts[0]))
for q in pts[1:]:
    cv.mouseMoveEvent(Ev(*q))
cv.paintEvent(None)                                   # the stroke as it is drawn
cv.mouseReleaseEvent(Ev(*pts[-1]))
blob = ctl.doc.items[-1]
assert blob.kind == "freeform" and blob.closed and ins.drawn_card.isVisible()
ins.smooth.toggled.emit(False)
assert blob.smooth is False
ins.closed.toggled.emit(False)
assert blob.closed is False and not ins.fill_row.isVisible()
ins.closed.toggled.emit(True)
assert blob.closed is True and blob.style.fill != "none"
# A shape dragged out: drawn faintly while the button is held.
cv.keyPressEvent(Ev(0, 0, key=Qt.Key_R, text="r"))
cv.mousePressEvent(Ev(700, 560))
cv.mouseMoveEvent(Ev(860, 640))
assert ctl.ghost is not None
cv.paintEvent(None)
cv.mouseReleaseEvent(Ev(860, 640))
rect = ctl.doc.items[-1]
assert ctl.ghost is None and rect.kind == "rect"
assert len(ctl.doc.items) == n_items + 3
# Several selected: outlined, counted, and merged from the right-click menu.
ctl.select([blob.id])
ctl.select([rect.id], add=True)
assert ins.title.text() == "2 selected" and "merge" in ins.subtitle.text().lower()
cv.paintEvent(None)                                   # outlines, the box, the badge
shown = []
cv.contextMenuAt.connect(lambda pos: shown.append(pos))


class CtxEv(Ev):
    def pos(self):
        return self._p

    def globalPos(self):
        return self._p


cv.contextMenuEvent(CtxEv(780, 600))
assert shown and ctl.selection == [blob.id, rect.id], "a right-click on one keeps both"
menu = w.context_menu()
merge = [a for a in menu.actions() if a.text() == "Merge into one shape"][0]
assert merge.isEnabled()
merge.triggered.emit(False)
merged = ctl.doc.get(ctl.selection[0])
assert merged.kind == "custom" and len(ctl.doc.items) == n_items + 2
assert ctl.doc.get(blob.id) is None and ctl.doc.get(rect.id) is None
assert ins.title.text() == M.KIND_NAMES["custom"]
ins.stroke.colorPicked.emit("#C0392B")
assert merged.style.stroke == "#C0392B"
cv.paintEvent(None)
ctl.undo()                                            # the colour
assert ctl.doc.get(merged.id).style.stroke != "#C0392B"
ctl.undo()                                            # the merge
assert ctl.doc.get(blob.id) is not None and ctl.doc.get(merged.id) is None
# The Shape menu on the menu bar, and a right-click on empty space.
assert w.shape_menu() is not None
cv.contextMenuEvent(CtxEv(1200, 50))
assert not ctl.selection
assert [a.text() for a in w.context_menu().actions() if a.text()][0] == "Paste"
ctl.doc.items = ctl.doc.items[:n_items]          # as before, for what follows
ctl.clear_selection()

# Save, open, export SVG.
tmp = tempfile.mkdtemp()
path = os.path.join(tmp, "diagram.cpsketch")
assert w.save.__name__ == "save"
ctl.doc.path = path
w.save()
assert os.path.exists(path) and not ctl.doc.dirty
assert prefs.recent()[0] == path
w.open(path)
assert ctl.doc.name == "diagram" and len(ctl.doc.items) == 3
svg_path = w.export("svg", os.path.join(tmp, "diagram"))
assert svg_path.endswith(".svg") and "<svg" in open(svg_path).read()
assert "Observations" in open(svg_path).read()

# Settings change the page's grid.
assert w.show_tool("settings")
sp = w.settings_page
sp._put("grid", 25)
assert ctl.doc.page.grid == 25
sp._put("snap", False)
assert ctl.doc.page.snap is False
assert w.show_tool("howto") and w.show_tool("about") and w.show_tool("cite")
assert w.show_tool("sketch")
print("SKETCH STUDIO OK")
os._exit(0)
