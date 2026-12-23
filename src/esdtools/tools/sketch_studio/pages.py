"""
pages.py

Sketch Studio's other pages: Settings, How to, About and How to cite.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractSpinBox, QHBoxLayout, QLabel, QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from esdtools.app import cp_citation as cite
from esdtools.tools.sketch_studio import prefs
from esdtools.ui.pages import AboutPage, CitationPage, HtmlHelper, HtmlPage, page_header
from esdtools.ui.widgets import Card, DangerButton, SegmentedControl, Switch

APP_NAME = "Sketch Studio"


class SettingsPage(QWidget):
    """`changed(key)`: a setting changed (the window picks it up)."""

    changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QScrollArea.NoFrame)
        body = QWidget()
        body.setObjectName("PageBody")
        col = QVBoxLayout(body)
        col.setContentsMargins(16, 12, 18, 12)
        col.setSpacing(10)
        col.addWidget(page_header("settings", "Settings",
                                  "How a new sketch starts, and how pictures are exported"))

        card, lay = self._card("A new sketch")
        self.page_w = self._spin(50, 20000, prefs.get("page_w"), "page_w")
        self.page_h = self._spin(50, 20000, prefs.get("page_h"), "page_h")
        times = QLabel("×")
        times.setObjectName("Muted")
        lay.addLayout(self._row("Page size", self.page_w, times, self.page_h))
        self.grid = self._spin(2, 200, prefs.get("grid"), "grid")
        lay.addLayout(self._row("Grid step", self.grid))
        self.show_grid = self._switch("show_grid", "Show the grid's dots on the page")
        lay.addLayout(self._row("Show the grid", self.show_grid))
        self.snap = self._switch("snap", "Shapes and connector ends land on the grid")
        lay.addLayout(self._row("Snap to the grid", self.snap))
        col.addWidget(card)

        card, lay = self._card("Export")
        self.scale = SegmentedControl({"1": "1×", "2": "2×", "3": "3×", "4": "4×"},
                                      tips={"2": "Sharp on high-resolution screens and in "
                                                 "slides (the usual)",
                                            "4": "For print"})
        self.scale.set_value(str(prefs.get("export_scale")))
        self.scale.changed.connect(lambda v: self._put("export_scale", int(v)))
        lay.addLayout(self._row("PNG scale", self.scale))
        self.region = SegmentedControl({"drawing": "The drawing", "page": "The whole page"},
                                       tips={"drawing": "Just what is drawn, with a small "
                                                        "margin",
                                             "page": "The page as it is set"})
        self.region.set_value(prefs.get("export_region"))
        self.region.changed.connect(lambda v: self._put("export_region", v))
        lay.addLayout(self._row("Export", self.region))
        col.addWidget(card)

        card, lay = self._card("Starting")
        self.reopen = self._switch("reopen_last", "Open the sketch you had open last time")
        lay.addLayout(self._row("Reopen the last sketch", self.reopen))
        col.addWidget(card)

        reset = DangerButton("Reset everything")
        reset.setToolTip("Every setting here back to how it came")
        reset.clicked.connect(self._reset)
        row = QHBoxLayout()
        row.addWidget(reset)
        row.addStretch()
        col.addLayout(row)
        col.addStretch()
        scroll.setWidget(body)
        outer.addWidget(scroll)

    # -- building ---------------------------------------------------------------
    def _card(self, title: str):
        card = Card()
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 12, 16, 14)
        lay.setSpacing(10)
        lab = QLabel(title)
        lab.setObjectName("SectionTitle")
        lay.addWidget(lab)
        return card, lay

    def _row(self, text: str, *widgets):
        row = QHBoxLayout()
        row.setSpacing(10)
        lab = QLabel(text)
        lab.setObjectName("FieldLabel")
        lab.setFixedWidth(190)
        row.addWidget(lab)
        for w in widgets:
            row.addWidget(w)
        row.addStretch()
        return row

    def _spin(self, lo: int, hi: int, value: int, key: str) -> QSpinBox:
        box = QSpinBox()
        box.setRange(lo, hi)
        box.setValue(int(value))
        box.setFixedWidth(90)
        box.setFixedHeight(32)
        box.setButtonSymbols(QAbstractSpinBox.NoButtons)
        box.editingFinished.connect(lambda: self._put(key, box.value()))
        return box

    def _switch(self, key: str, tip: str) -> Switch:
        sw = Switch(bool(prefs.get(key)), tip)
        sw.toggled.connect(lambda on: self._put(key, bool(on)))
        return sw

    def _put(self, key: str, value):
        prefs.put(key, value)
        self.changed.emit(key)

    def _reset(self):
        prefs.reset()
        self.page_w.setValue(prefs.DEFAULTS["page_w"])
        self.page_h.setValue(prefs.DEFAULTS["page_h"])
        self.grid.setValue(prefs.DEFAULTS["grid"])
        for sw, key in ((self.show_grid, "show_grid"), (self.snap, "snap"),
                        (self.reopen, "reopen_last")):
            sw.setChecked(bool(prefs.DEFAULTS[key]))
        self.scale.set_value(str(prefs.DEFAULTS["export_scale"]))
        self.region.set_value(prefs.DEFAULTS["export_region"])
        self.changed.emit("")


def how_to_html() -> str:
    h = HtmlHelper()
    s, ul = h.section, h.ul
    return "".join([
        s("Drawing", ul(
            "Pick a shape or an arrow in the palette on the left, then <b>click</b> on the "
            "page to put one of the usual size, or <b>drag</b> to draw it (Shift: as wide as "
            "tall). Double-click a picture in the palette to keep it for several; Esc goes "
            "back to Select.",
            "<b>Text</b>: double-click a shape (or a connector) to type in it; double-click "
            "empty space, or use the Text tool, for a text box of its own. Enter starts a "
            "new line; ⌘/Ctrl+Enter or a click elsewhere finishes, Esc cancels.",
            "<b>Line</b>: drag from one end to the other (Shift: in 15° steps). A line is a "
            "connector joined to nothing, so it takes arrowheads, dashes and a bend too.",
            "<b>Freeform</b>: draw with the mouse held down. End where you began for a closed, "
            "filled shape; otherwise it stays an open line. It is smoothed as you let go (hold "
            "Shift then for straight pieces); <i>Smooth</i> and <i>Closed</i> in the inspector "
            "change that later. Double-click Line or Freeform to keep it for several.",
            "Keys: <b>V</b> select, <b>C</b> connector, <b>L</b> line, <b>F</b> freeform, "
            "<b>T</b> text, <b>R</b> rectangle, <b>B</b> rounded box, <b>O</b> ellipse, "
            "<b>D</b> diamond, <b>A</b> block arrow.")),
        s("Merging shapes", ul(
            "Select two shapes or more (Shift+click, or drag across them), <b>right-click</b> "
            "one and choose <b>Merge into one shape</b> (also in the <b>Shape</b> menu, "
            "⌘/Ctrl+Shift+M). They become one shape whose outline runs round the outside of "
            "them all: a circle with a rectangle sticking out of it gives one edge that goes "
            "round the circle to where the rectangle starts, along the rectangle, and back. "
            "Its fill, line and text are the first selected shape's, and a new line colour "
            "changes that one outline.",
            "Also: <b>Keep only the overlap</b>, <b>Cut the front ones out</b> (of the shape "
            "at the back; a shape inside another makes a hole) and <b>Exclude the overlap</b>. "
            "Connectors to the old shapes move to the new one; ⌘/Ctrl+Z undoes it.",
            "Curved outlines are merged as fine straight pieces, so the result stays exact "
            "to well under a pixel.")),
        s("Connectors", ul(
            "With the <b>Connector</b> tool, drag from one shape to another. Over a shape "
            "its four anchors show: near one, the connector holds to that side's middle; "
            "elsewhere it takes the nearest side, and finds it again whenever either shape "
            "moves.",
            "<b>Straight</b>, <b>elbow</b> (right angles, rounded corners) or <b>curved</b>; "
            "arrowheads at either end (arrow, open, stealth, dot, diamond, bar), their size, "
            "and a <b>tapered</b> body that widens to the head. A connector can also start "
            "or end anywhere on the page.",
            "Selected, a connector shows a dot at each end (drag onto another shape, or off "
            "into space) and one in the middle (drag to bend it, or to move an elbow's middle "
            "leg).")),
        s("Moving, sizing and turning", ul(
            "Drag to move (Shift: straight across or down; Alt/⌥: a copy). The square handles "
            "resize (Shift keeps the proportions), the round one above turns it (Shift: in "
            "15° steps). Arrow keys nudge (Shift: further).",
            "A drag across empty space selects what it encloses; Shift+click adds or takes "
            "away. Several selected are each outlined and tinted in the accent colour, with a "
            "dashed box round them all and how many are selected above it.",
            "<b>Arrange</b>: bring to the front or send to the back, group (they select and "
            "move together), lock, flip and turn. <b>Align</b>: the selection's edges or "
            "middles (one shape: to the page), spread three or more evenly, or make them the "
            "same size.")),
        s("Style", ul(
            "The <b>Style</b> swatches restyle the selection in one click, in the suite's "
            "colours; then fine-tune the fill (or none), a soft gradient, the opacity, the "
            "line's colour, width and dashes, a shadow, and the text's size, weight, colour "
            "and alignment. Each shape has its own settings too (a box's corners, a star's "
            "points, an arrow's shaft and head, a circular arrow's sweep).",
            "With nothing selected, the same controls set the look of the next shapes and "
            "connectors, and the page's size, colour (or transparent) and grid.")),
        s("Saving and exporting", ul(
            "<b>Save</b> keeps the sketch as a .cpsketch file to open and change later.",
            "<b>Export</b>: <b>PNG</b> (at 1× to 4×, transparent if the page is), "
            "<b>SVG</b> (for Illustrator, Inkscape or the web) and <b>PDF</b> (vector, for "
            "papers); of the drawing alone or of the whole page (Settings). <b>Copy as "
            "image</b> puts a PNG on the clipboard, to paste into slides.",
            "The SVG wraps text by an estimate of the letters' widths, so a line may break a "
            "word apart from the screen now and then; the PNG and PDF are drawn exactly as "
            "the screen.")),
        s("Getting around", ul(
            "Scroll (or two-finger scroll) to move about; ⌘/Ctrl + scroll or a pinch zooms. "
            "Space + drag, or the middle button, pans. <b>Fit</b> shows the whole page; ⌘/Ctrl"
            "+0 too, ⌘/Ctrl+1 is 100%.",
            "Undo and redo: ⌘/Ctrl+Z and ⌘/Ctrl+Shift+Z.")),
    ])


def how_to_page() -> QWidget:
    return HtmlPage("book", "How to", f"Using {APP_NAME}", how_to_html())


def about_page() -> QWidget:
    return AboutPage(
        "info", APP_NAME, cite.APP_VERSION,
        "Flow diagrams, stylised arrows and shapes for figures, slides and papers, in the "
        "look of Plot Studio's other apps: connectors that stay attached to their "
        "shapes, block and curved arrows, one-click styles, and export to PNG, SVG and "
        "PDF. Part of Plot Studio.",
        ("PySide6",))


def cite_page() -> QWidget:
    return CitationPage(
        f"{APP_NAME} {cite.APP_VERSION}  ·  {cite.AUTHOR}, {cite.AFFILIATION}",
        cite.part_of(APP_NAME) + " The fields in capitals are placeholders until it is "
        "published.",
        [(cite.APP_NAME, cite.apa(), cite.bibtex())])
