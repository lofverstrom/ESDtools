"""
home.py

The Home page: one tile per topic (catalog.TOPICS; Settings: Analyses "One by
one" gives one per analysis, catalog.ANALYSES), in a grid
that reflows with the window, and a Data tile to start from. A tile opens
the same page as its sidebar button: the tiles are a way in, the sidebar
the way around.
"""
from __future__ import annotations

from typing import List

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget,
)

from esdtools.tools.analysis import catalog as cat
from esdtools.ui import icons
from esdtools.ui import theme as T
from esdtools.ui.pages import page_header

TILE_W = 250
TILE_H = 150


def tile_style() -> str:
    return f"""
    QFrame#Tile {{
        background: {T.CARD_BG}; border: 1px solid {T.CARD_BORDER};
        border-radius: 14px;
    }}
    QFrame#Tile:hover {{ border: 1px solid {T.ACCENT}; background: {T.ACCENT_SOFT}; }}
    QFrame#Tile[wide="true"] {{ background: {T.ADD_BG}; border: 1px solid {T.ADD_BORDER}; }}
    QFrame#Tile[wide="true"]:hover {{ border: 1px solid {T.ACCENT}; }}
    QLabel#TileIcon {{ background: {T.ACCENT_ROW}; border-radius: 22px; }}
    QLabel#TileTitle {{ font-size: {T.FS + 2}px; font-weight: 600; color: {T.TEXT};
                       background: transparent; }}
    QLabel#TileText {{ font-size: {T.FS_SMALL + 1}px; color: {T.TEXT_MUTED};
                      background: transparent; }}
    QLabel#TileBadge {{ font-size: {T.FS_SMALL - 1}px; color: {T.TEXT_MUTED};
                       background: {T.PAGE_BG}; border-radius: 8px; padding: 2px 8px; }}
    QLabel#TileBadge[ready="true"] {{ color: {T.SUCCESS}; }}
    """


class Tile(QFrame):
    clicked = Signal()

    def __init__(self, icon_name: str, title: str, text: str, badge: str = "",
                 ready: bool = False, wide: bool = False, tip: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("Tile")
        self.setProperty("wide", wide)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumSize(TILE_W, TILE_H)
        self.setToolTip(tip)
        self.setAccessibleName(title)
        self.setFocusPolicy(Qt.StrongFocus)
        col = QVBoxLayout(self)
        col.setContentsMargins(18, 16, 18, 14)
        col.setSpacing(8)
        top = QHBoxLayout()
        ic = QLabel()
        ic.setObjectName("TileIcon")
        ic.setFixedSize(44, 44)
        ic.setAlignment(Qt.AlignCenter)
        ic.setPixmap(icons.pixmap(icon_name, T.ACCENT, 24))
        top.addWidget(ic)
        top.addStretch()
        if badge:
            b = QLabel(badge)
            b.setObjectName("TileBadge")
            b.setProperty("ready", ready)
            top.addWidget(b, 0, Qt.AlignTop)
        col.addLayout(top)
        t = QLabel(title)
        t.setObjectName("TileTitle")
        col.addWidget(t)
        s = QLabel(text)
        s.setObjectName("TileText")
        s.setWordWrap(True)
        col.addWidget(s)
        col.addStretch()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.pos()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.clicked.emit()
            return
        super().keyPressEvent(event)


class HomePage(QWidget):
    """`openRequested(key)`: a tile was clicked (a tool key)."""

    openRequested = Signal(str)

    def __init__(self, parent=None, topics: bool = False):
        """`topics`: a tile per topic (catalog.TOPICS), else per analysis."""
        super().__init__(parent)
        self.topics = topics
        self.setStyleSheet(tile_style())
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QScrollArea.NoFrame)
        body = QWidget()
        body.setObjectName("PageBody")
        col = QVBoxLayout(body)
        col.setContentsMargins(16, 12, 18, 16)
        col.setSpacing(14)
        col.addWidget(page_header("tiles", "Climate Analysis",
                                  "Load data, then pick an analysis. Results can go "
                                  "into the next analysis, to Plot Studio, or to a file."))

        self.data_tile = Tile("database", "Load data",
                              "NetCDF files, patterns of many files, or OPeNDAP URLs: "
                              "choose the variable, time span, level and region.",
                              wide=True, tip="The Data page  (Ctrl/⌘+O opens a file)")
        self.data_tile.setMinimumHeight(110)
        self.data_tile.clicked.connect(lambda: self.openRequested.emit("data"))
        self.status = QLabel("No data loaded yet.")
        self.status.setObjectName("Muted")
        start = QHBoxLayout()
        start.setSpacing(14)
        start.addWidget(self.data_tile, 2)
        self.results_tile = Tile("inbox", "Results",
                                 "What the analyses made: preview, send to Plot Studio, "
                                 "or save as NetCDF.", tip="The Results page")
        self.results_tile.setMinimumHeight(110)
        self.results_tile.clicked.connect(lambda: self.openRequested.emit("results"))
        start.addWidget(self.results_tile, 1)
        col.addLayout(start)
        col.addWidget(self.status)

        head = QLabel("Analyses")
        head.setObjectName("SectionTitle")
        col.addWidget(head)
        self.grid = QGridLayout()
        self.grid.setSpacing(14)
        self.tiles: List[Tile] = []
        if topics:
            for t in sorted(cat.TOPICS, key=lambda t: t.order):
                names = [cat.ANALYSES_BY_KEY[k] for k in t.analyses]
                ready = sum(a.ready for a in names)
                badge = ("Ready" if ready == len(names) else f"{ready} of {len(names)} ready"
                         if ready else "Coming soon")
                tile = Tile(t.icon, t.title,
                            t.blurb + "\n" + " · ".join(a.title for a in names),
                            badge=badge, ready=bool(ready), tip=t.about)
                tile.clicked.connect(lambda k=t.key: self.openRequested.emit(k))
                self.tiles.append(tile)
        else:
            for a in sorted(cat.ANALYSES, key=lambda a: a.order):
                tile = Tile(a.icon, a.title, a.blurb,
                            badge="Ready" if a.ready else "Coming soon", ready=a.ready,
                            tip=a.about)
                tile.clicked.connect(lambda k=a.key: self.openRequested.emit(k))
                self.tiles.append(tile)
        col.addLayout(self.grid)
        col.addStretch()
        scroll.setWidget(body)
        outer.addWidget(scroll)
        self._columns = 0
        self._reflow(3 if topics else 4)

    def _reflow(self, columns: int):
        if columns == self._columns:
            return
        self._columns = columns
        for tile in self.tiles:
            self.grid.removeWidget(tile)
        for i, tile in enumerate(self.tiles):
            self.grid.addWidget(tile, i // columns, i % columns)
        for c in range(6):
            self.grid.setColumnStretch(c, 1 if c < columns else 0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        width = max(1, self.width() - 40)
        self._reflow(max(1, min(3 if self.topics else 4, width // (TILE_W + 14))))

    def set_status(self, n_ready: int, n_results: int):
        if n_ready == 0:
            text = "No data loaded yet."
        else:
            text = f"{n_ready} dataset{'s' if n_ready != 1 else ''} ready"
        if n_results:
            text += f" · {n_results} result{'s' if n_results != 1 else ''}"
        self.status.setText(text)
