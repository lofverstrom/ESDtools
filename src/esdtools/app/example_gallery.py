"""
example_gallery.py

"Start from an example" (Load ▾ › An example…): the example plots as cards,
by theme, each with a picture, its title and what it is; a search box; open
one to load it as any saved plot is loaded (it is then yours to change; the
example file itself is never written).

The examples are found by core/gallery.find_examples (Settings' examples
folder, else the ones beside the program); "Choose folder…" picks another.
Pictures are drawn one at a time in the background and kept in the cache
folder, so the second time the gallery opens at once.
"""
from __future__ import annotations

import os
from typing import Dict, List, Optional

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QLineEdit, QScrollArea, QSizePolicy, QVBoxLayout,
                               QWidget)

from esdtools.core import settings as prefs
from esdtools.core import gallery as G

#: A card's picture (pixels on screen) and the card's width.
PIC_W, PIC_H = 236, 150
CARD_W = PIC_W + 20
GAP = 12


class ExampleCard(QFrame):
    """One example: picture, title, what it is (and its missing data)."""
    clicked = Signal(object)
    opened = Signal(object)

    def __init__(self, ex: G.Example, T, parent=None):
        super().__init__(parent)
        self.ex, self.T = ex, T
        self.selected = False
        self.setObjectName("ExampleCard")
        self.setFixedWidth(CARD_W)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Maximum)
        col = QVBoxLayout(self)
        col.setContentsMargins(10, 10, 10, 10)
        col.setSpacing(4)
        self.pic = QLabel("Drawing…")
        self.pic.setFixedSize(PIC_W, PIC_H)
        self.pic.setAlignment(Qt.AlignCenter)
        self.pic.setStyleSheet(f"background: white; border-radius: 4px; color: #8A8F98; "
                               f"font-size: {T.UI_SMALL_FS}px;")
        col.addWidget(self.pic)
        title = QLabel(ex.title)
        title.setWordWrap(True)
        title.setStyleSheet(T.LABEL_STRONG)
        col.addWidget(title)
        what = QLabel(ex.what)
        what.setWordWrap(True)
        what.setStyleSheet(T.LABEL_SMALL)
        col.addWidget(what)
        if ex.missing:
            gone = QLabel("Data not found: " + ", ".join(ex.missing))
            gone.setWordWrap(True)
            gone.setStyleSheet(f"color: {T.DANGER}; font-size: {T.UI_SMALL_FS}px;")
            col.addWidget(gone)
        self.setToolTip(ex.title + ("\nData: " + ", ".join(ex.files) if ex.files else ""))
        self._style()

    def set_picture(self, path: Optional[str], failed: bool = False) -> None:
        if path and os.path.exists(path):
            pm = QPixmap(path)
            if not pm.isNull():
                ratio = self.devicePixelRatioF() or 1.0
                pm = pm.scaled(QSize(int(PIC_W * ratio), int(PIC_H * ratio)),
                               Qt.KeepAspectRatio, Qt.SmoothTransformation)
                pm.setDevicePixelRatio(ratio)
                self.pic.setPixmap(pm)
                return
        self.pic.setText("No picture" if failed else "Drawing…")

    def set_selected(self, on: bool) -> None:
        self.selected = bool(on)
        self._style()

    def _style(self) -> None:
        T = self.T
        edge = T.ACCENT if self.selected else T.BORDER
        width = 2 if self.selected else 1
        self.setStyleSheet(f"QFrame#ExampleCard {{ background: {T.CARD}; border: {width}px "
                           f"solid {edge}; border-radius: 8px; }}")

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self)
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.opened.emit(self)
        super().mouseDoubleClickEvent(event)


class ExampleGallery(QDialog):
    """See the module. After exec(): `chosen`, the plot file to load."""

    def __init__(self, parent=None, folder: Optional[str] = None):
        super().__init__(parent)
        from esdtools.ui import studio as studio_ui
        S = studio_ui.studio()
        self.C, self.T = C, T = S.C, S.T
        self.chosen: Optional[str] = None
        self.cards: List[ExampleCard] = []
        self._by_path: Dict[str, ExampleCard] = {}
        self._queue: List[G.Example] = []
        self._drawing = False
        self._closed = False
        self._columns = 0
        self.setWindowTitle("Start from an example")
        self.setStyleSheet(T.APP)
        self.resize(4 * (CARD_W + GAP) + 60, 760)
        col = QVBoxLayout(self)
        col.setContentsMargins(18, 16, 18, 14)
        col.setSpacing(10)
        col.addWidget(C.label("Start from an example", T.LABEL_STRONG))
        col.addWidget(C.label("Open one to load it as your plot: its data, map and "
                              "figure. Change anything; the example itself stays as it is.",
                              T.LABEL_SMALL, wrap=True))
        col.addWidget(C.label("Search", T.LABEL))
        self.search = QLineEdit()
        self.search.setPlaceholderText("A word from a title, a theme or a file: ocean, "
                                       "section, dots …")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedHeight(getattr(T, "UI_CTRL_H", 30))
        self.search.setMaximumWidth(420)
        self.search.textChanged.connect(lambda _t: self._fill())
        col.addWidget(self.search)

        self.inner = QWidget()
        self.rows = QVBoxLayout(self.inner)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(10)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.inner)
        col.addWidget(self.scroll, 1)

        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        self.folder_btn = C.ghost_button("Choose folder…", self.choose_folder,
                                         "Use the examples in another folder (one with "
                                         "plots/ and data/ inside)")
        bottom.addWidget(self.folder_btn)
        self.where = C.label("", T.LABEL_SMALL)
        bottom.addWidget(self.where)
        bottom.addStretch(1)
        self.cancel_btn = C.danger_button("Cancel", self.reject, "Close without opening one")
        bottom.addWidget(self.cancel_btn)
        self.open_btn = C.primary_button("Open example", self._open_selected,
                                         "Load the chosen example as your plot")
        self.open_btn.setEnabled(False)
        bottom.addWidget(self.open_btn)
        col.addLayout(bottom)
        self.load(folder if folder is not None else
                  G.find_examples(str(prefs.get("examples_dir") or "")))

    # -- the examples -----------------------------------------------------------------
    def load(self, plots: Optional[str]) -> None:
        self.plots = plots
        self.groups = G.list_examples(plots)
        n = sum(len(g.examples) for g in self.groups)
        self.where.setText(f"{n} examples" if n else "")
        self.where.setToolTip(plots or "")
        self._queue = [e for g in self.groups for e in g.examples
                       if e.ready and G.preview_path(e) is None]
        self._fill()
        self._next_picture()

    def _clear(self) -> None:
        while self.rows.count():
            item = self.rows.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self.cards, self._by_path = [], {}

    def _columns_now(self) -> int:
        # The window's width less its margins and a scroll bar's room (the
        # scroll area's own width isn't settled until it is shown).
        width = self.width() - 36 - 18
        return max(1, (width + GAP) // (CARD_W + GAP))

    def _fill(self) -> None:
        C, T = self.C, self.T
        keep = self._selected_path()
        self._clear()
        self._columns = self._columns_now()
        if not self.groups:
            note = C.label("No examples found. They are the plots in an examples folder "
                           "(plots/ and data/ inside, as in ESD tools' own examples). Use "
                           "Choose folder… to pick one.", T.LABEL, wrap=True)
            self.rows.addWidget(note)
            self.rows.addStretch(1)
            self._select(None)
            return
        shown = G.search(self.groups, self.search.text())
        if not shown:
            self.rows.addWidget(C.label("No example has those words.", T.LABEL, wrap=True))
        for g in shown:
            self.rows.addWidget(C.label(g.title.upper(), T.LABEL_SMALL))
            box = QWidget()
            grid = QGridLayout(box)
            grid.setContentsMargins(0, 0, 0, 6)
            grid.setHorizontalSpacing(GAP)
            grid.setVerticalSpacing(GAP)
            for k, ex in enumerate(g.examples):
                card = ExampleCard(ex, T)
                card.clicked.connect(self._select)
                card.opened.connect(self._open_card)
                card.set_picture(G.preview_path(ex), failed=not ex.ready)
                grid.addWidget(card, k // self._columns, k % self._columns,
                               Qt.AlignLeft | Qt.AlignTop)
                self.cards.append(card)
                self._by_path[ex.path] = card
            grid.setColumnStretch(self._columns, 1)   # (cards keep their width)
            self.rows.addWidget(box)
        self.rows.addStretch(1)
        self._select(self._by_path.get(keep) if keep else None)

    def showEvent(self, event):
        super().showEvent(event)
        if self.groups and self._columns_now() != self._columns:
            self._fill()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.groups and self._columns_now() != self._columns:
            self._fill()

    # -- pictures, one at a time in the background -------------------------------------
    def _next_picture(self) -> None:
        from esdtools.ui import background
        if self._drawing or self._closed or not self._queue:
            return
        ex = self._queue.pop(0)
        if G.preview_path(ex) is not None:
            self._got(ex, G.preview_path(ex), None)
            return
        self._drawing = True
        background.run(lambda e=ex: G.render_preview(e),
                       lambda path, error, e=ex: self._got(e, path, error),
                       name="example-picture")

    def _got(self, ex: G.Example, path, error) -> None:
        self._drawing = False
        if self._closed:
            return
        card = self._by_path.get(ex.path)
        if card is not None:
            try:
                card.set_picture(path, failed=error is not None)
            except RuntimeError:                   # (a card gone with a new search)
                pass
        self._next_picture()

    # -- choosing ---------------------------------------------------------------------
    def _selected_path(self) -> Optional[str]:
        for c in self.cards:
            try:
                if c.selected:
                    return c.ex.path
            except RuntimeError:
                pass
        return None

    def _select(self, card: Optional[ExampleCard]) -> None:
        for c in self.cards:
            c.set_selected(c is card)
        ok = card is not None and card.ex.ready
        self.open_btn.setEnabled(ok)
        if card is not None and not card.ex.ready:
            self.open_btn.setToolTip("Its data files weren't found: "
                                     + ", ".join(card.ex.missing))
        else:
            self.open_btn.setToolTip("Load the chosen example as your plot")

    def _open_card(self, card: ExampleCard) -> None:
        self._select(card)
        if card.ex.ready:
            self._open_selected()

    def _open_selected(self) -> None:
        path = self._selected_path()
        card = self._by_path.get(path) if path else None
        if card is None or not card.ex.ready:
            return
        self.chosen = path
        self.accept()

    def choose_folder(self) -> None:
        start = os.path.dirname(self.plots) if self.plots else os.path.expanduser("~")
        folder = QFileDialog.getExistingDirectory(self, "The examples folder", start)
        if not folder:
            return
        plots = G.plots_of(folder)
        if plots is None:
            self.where.setText("No example plots (.pstudio) in that folder")
            return
        prefs.put("examples_dir", folder)
        self.load(plots)

    def done(self, result):
        self._closed = True                       # (the pictures stop with the window)
        super().done(result)
