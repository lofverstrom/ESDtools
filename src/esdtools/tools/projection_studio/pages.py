"""
pages.py

Projection Studio's pages besides the map: Saved views, Settings, How to,
About and How to cite.
"""
from __future__ import annotations

from typing import Dict

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QGridLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from esdtools.app import app_settings as prefs
from esdtools.maps import citation as cite
from esdtools.ui import theme as T
from esdtools.ui.pages import (
    AboutPage, CitationPage, HtmlHelper, HtmlPage, page_header,
)
from esdtools.ui.widgets import Card, SectionTitle, SegmentedControl


# ---------------------------------------------------------------------------
# Saved views
# ---------------------------------------------------------------------------
class ViewsPage(QWidget):
    """The map workspace's saved views, as a page of their own."""

    def __init__(self, workspace, parent=None):
        super().__init__(parent)
        col = QVBoxLayout(self)
        col.setContentsMargins(16, 12, 18, 12)
        col.setSpacing(10)
        col.addWidget(page_header("layers", "Saved views",
                                  "Maps you keep between sessions, and export together"))
        card = Card()
        lay = QVBoxLayout(card)
        lay.setContentsMargins(T.CARD_PAD, 12, T.CARD_PAD, 12)
        panel = workspace.views_panel
        if panel is not None:
            # The workspace's own Views panel, with the workspace's colors.
            panel.setStyleSheet(workspace.styleSheet())
            lay.addWidget(panel, 1)
        else:
            note = QLabel("The map can't be drawn here, so there are no views to keep.")
            note.setWordWrap(True)
            lay.addWidget(note)
        col.addWidget(card, 1)


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
class SettingsPage(QWidget):
    """What new maps start from, and the look. Shared with Plot Studio."""

    changed = Signal(str, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._loading = True
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QScrollArea.NoFrame)
        body = QWidget()
        body.setObjectName("PageBody")
        self.col = QVBoxLayout(body)
        self.col.setContentsMargins(16, 12, 18, 12)
        self.col.setSpacing(10)
        scroll.setWidget(body)
        outer.addWidget(scroll)
        self._controls: Dict[str, QWidget] = {}
        self.col.addWidget(page_header("settings", "Settings",
                                       "Saved as you go, and shared with Plot Studio"))

        grid = self._card("map", "The map")
        self._seg(grid, "map_style", "Style", {"auto": "Auto", "dark": "Dark", "light": "Light"},
                  "The map's colors. Auto follows the computer's light or dark appearance.")
        self._seg(grid, "map_background", "Background",
                  {"none": "None", "fill": "Solid", "relief": "Relief"},
                  "What is under the lines: nothing, solid land and ocean colors, or shaded "
                  "relief.")
        self._seg(grid, "map_detail", "Detail", {"110m": "Low", "50m": "Medium", "10m": "High"},
                  "Natural Earth's scale for the coastlines and other lines: Low is fastest, "
                  "High is for small regions.")

        grid = self._card("palette", "Appearance")
        from esdtools.tools.theme_builder.link import ThemeBuilderLink, ThemePicker
        box = ThemePicker(prefs.get("ui_theme"))
        box.changed.connect(lambda key: self._set("ui_theme", key))
        self._row(grid, "Interface theme", box,
                  "The colors of the window and its controls, as in Plot Studio. Used "
                  "from the next start.")
        self._controls["ui_theme"] = box
        builder = QPushButton("Theme Builder")
        builder.setObjectName("Ghost")
        builder.setFixedHeight(T.CTRL_H)
        self.theme_note = QLabel("")
        self.theme_note.setObjectName("Muted")
        self.theme_note.setWordWrap(True)
        self.theme_link = ThemeBuilderLink(self)
        self.theme_link.chosen.connect(self._on_built_theme)
        self.theme_link.message.connect(self.theme_note.setText)
        box.message.connect(self.theme_note.setText)
        builder.clicked.connect(lambda: self.theme_link.launch(box.value() or ""))
        self._row(grid, "", builder, "Make a theme of your own, light and dark.")
        grid.addWidget(self.theme_note, grid.rowCount(), 0, 1, 3)
        self.col.addStretch()
        self.load()

    def _card(self, icon_name: str, title: str) -> QGridLayout:
        card = Card()
        lay = QVBoxLayout(card)
        lay.setContentsMargins(T.CARD_PAD, 12, T.CARD_PAD, 14)
        lay.setSpacing(10)
        lay.addWidget(SectionTitle(icon_name, title))
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(10)
        grid.setColumnMinimumWidth(0, 150)
        grid.setColumnStretch(2, 1)
        lay.addLayout(grid)
        self.col.addWidget(card)
        return grid

    def _row(self, grid: QGridLayout, text: str, widget: QWidget, tip: str = ""):
        row = grid.rowCount()
        label = QLabel(text)
        label.setObjectName("FieldLabel")
        grid.addWidget(label, row, 0, Qt.AlignLeft | Qt.AlignVCenter)
        grid.addWidget(widget, row, 1, Qt.AlignLeft | Qt.AlignVCenter)
        if tip:
            note = QLabel(tip)
            note.setObjectName("Muted")
            note.setWordWrap(True)
            grid.addWidget(note, row, 2)
            widget.setToolTip(tip)

    def _seg(self, grid, key: str, text: str, options, tip: str = ""):
        seg = SegmentedControl(options)
        seg.changed.connect(lambda v, k=key: self._set(k, v))
        self._row(grid, text, seg, tip)
        self._controls[key] = seg

    def _set(self, key: str, value):
        if self._loading or value is None:
            return
        prefs.put(key, value)
        self.changed.emit(key, value)

    def load(self):
        self._loading = True
        try:
            for key, w in self._controls.items():
                value = prefs.get(key)
                if isinstance(w, SegmentedControl):
                    w.set_value(str(value))
                elif hasattr(w, "refresh") and key == "ui_theme":
                    w.set_value(str(value))
                elif isinstance(w, QComboBox):
                    w.setCurrentIndex(max(0, w.findData(value)))
        finally:
            self._loading = False

    def _on_built_theme(self, key: str):
        self._loading = True
        try:
            self._controls["ui_theme"].refresh(key)
        finally:
            self._loading = False

    def show_value(self, key: str, value):
        """Something else changed a preference (the Map tab's style)."""
        w = self._controls.get(key)
        if isinstance(w, SegmentedControl):
            self._loading = True
            w.set_value(str(value))
            self._loading = False


# ---------------------------------------------------------------------------
# How to, About, How to cite
# ---------------------------------------------------------------------------
def how_to_html() -> str:
    h = HtmlHelper()
    s, ul = h.section, h.ul
    return "".join([
        s("The map", ul(
            "<b>Drag</b> to turn the globe (or to pan, on projections that can't turn); "
            "<b>Shift-drag</b> or <b>right-drag</b> to pan; <b>scroll</b> to zoom around "
            "the pointer; <b>Ctrl/⌘-drag</b> or the box tool to zoom to a rectangle; "
            "<b>double-click</b> to center; the arrow keys, <b>+</b>, <b>−</b> and "
            "<b>0</b> move, zoom and reset.",
            "The floating tools at the top right of the map zoom, box-zoom, reset the view "
            "and save the figure; the small arrow folds them away.",
            "Under the pointer, the bottom left shows latitude and longitude (−180…180 as "
            "E/W, and 0…360).")),
        s("Map", ul(
            "<b>Projection</b> at the top of the Map tab: pick one (‹ › step through them), "
            "set its parameters, jump to a region, zoom.",
            "<b>Map content</b>: coastlines, gridlines and their labels, borders, lakes, "
            "rivers. <b>Line styles…</b> sets each line's color and width, the lake fill "
            "and country fills.",
            "<b>Background</b>: none, solid land and ocean colors, or shaded relief. "
            "<b>Images…</b> lists the relief and night-lights images kept on disk, how much "
            "of them maps read, and deletes them. Large downloads are asked about first.",
            "<b>Detail</b>: Natural Earth's scale; <b>Per layer…</b> sets one for each kind "
            "of line.",
            "<b>Titles</b> and <b>axis titles</b> are on the Map tab too.")),
        s("Overlays", ul(
            "Markers, text, arrows, rectangles, ovals, lines and tables on the map: pick a "
            "tool and click or drag on the map; drag an item's handles to change it.",
            "Cities (capitals, by population, or by name) and day and night (the night "
            "side at a chosen time, with NASA's night lights if you like).")),
        s("Saved views", ul(
            "<b>Save current view</b> (sidebar, or Ctrl/⌘+S) keeps the map as it is. "
            "<b>Saved views</b> lists them: click one to open it, <b>Update</b> it, rename it "
            "in place, or remove it (<b>Restore removed</b> puts it back).",
            "They are kept between sessions, and shared with Plot Studio's Plot page.")),
        s("Code and figures", ul(
            "<b>Copy code</b> (Ctrl/⌘+Shift+C) puts a Python script that draws this map on "
            "the clipboard. <b>Export code…</b> (Ctrl/⌘+E) shows it first, and can export "
            "every saved view together, one figure each or all on one.",
            "The scripts need Cartopy and Matplotlib, nothing from this app.",
            "<b>Save figure…</b> (Ctrl/⌘+Shift+S) writes PNG, PDF, SVG or JPEG, at the "
            "resolution and width you choose.")),
        s("With Plot Studio", ul(
            "Opened from Plot Studio's Map tab, the sidebar has <b>Apply to "
            "Plot Studio</b> (Ctrl/⌘+Enter) and <b>Apply &amp; close</b>: they send "
            "the projection, the view and the map content back to the plot.",
            "<b>Save map…</b> writes the map to a file; Plot Studio's <b>Load "
            "projection…</b> (Map tab) reads it.")),
        s("Keys", ul(
            "<b>Ctrl/⌘+Z</b>, <b>Ctrl/⌘+Shift+Z</b>: undo, redo.",
            "<b>Ctrl/⌘+B</b>: fold the sidebar away, or open it.")),
        s("Starting it", h.pre(
            "projection-studio                 (after pip install -e .)\n"
            "projection-studio figure1.pstudio   (the map of a Plot Studio plot)\n"
            "projection-studio map.json        (a map state, as Plot Studio sends it)\n"
            "python -m esdtools.tools.projection_studio")),
    ])


def how_to_page() -> QWidget:
    return HtmlPage("book", "How to", "Using Projection Studio", how_to_html())


def about_page() -> QWidget:
    return AboutPage(
        "info", cite.APP_NAME, cite.APP_VERSION,
        "Explore Cartopy's map projections interactively, style the map, and export the "
        "Python code that draws it.\n\nIt is the map of Plot Studio's Plot page on its "
        "own, without data: the same map, the same tabs, the same saved views.",
        ("cartopy", "matplotlib", "numpy", "shapely", "PySide6"))


def cite_page() -> QWidget:
    # One reference for the whole project: Plot Studio's (app/cp_citation.py).
    return CitationPage(
        f"{cite.APP_NAME} {cite.APP_VERSION}  ·  {cite.AUTHOR}, {cite.AFFILIATION}",
        cite.INTRO + " The fields in capitals are placeholders until it is published.",
        [("Plot Studio", cite.citation_apa(), cite.citation_bibtex())], [])
