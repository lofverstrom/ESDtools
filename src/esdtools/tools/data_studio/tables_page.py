"""
tables_page.py

Data Studio's Tables page: a CSV, text or Excel table cell by cell, with
what Plot Studio makes of it beside it (core/table_edit.py does the work).

    the table           every cell as written; missing cells in amber, the
                        cells Find found in yellow; double-click to type in
                        a cell; right-click a column's name to rename or
                        delete it
    HOW PLOT STUDIO READS IT   stations, a grid or a time series, and its variables
    MISSING VALUES      -999, NA, n/a ...: tick and Mark as missing (emptied)
    FIND AND REPLACE    in one column or all, part of a cell or the whole cell
    DATES               a time column's first cells and what they are read as
"""
from __future__ import annotations

import os
from typing import Dict, Optional, Set

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, Signal
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QHeaderView, QInputDialog, QLineEdit, QMenu, QTableView,
    QVBoxLayout, QWidget, QHBoxLayout, QGridLayout, QLabel,
)

from esdtools.core import htmltext as H
from esdtools.core import table_edit as TE
from esdtools.tools.data_studio import common as K
from esdtools.ui import controls as C
from esdtools.ui import studio_theme as ST
from esdtools.ui import theme as T
from esdtools.ui.widgets import Switch, show_toast

#: What a column's role says under its name.
ROLE_WORDS = {"lat": "latitude", "lon": "longitude", "time": "time", "level": "level",
              "names": "names", "number": "numbers", "text": "text"}
#: Find's highlight (a highlighter's yellow, as the How to's).
FOUND = "#FFE066"
#: Table files the dialogs offer.
OPEN_FILTER = "Tables (*.csv *.txt *.tsv *.dat *.xlsx *.xls);;All files (*)"
SAVE_FILTERS = ("CSV (*.csv)", "Tab-separated text (*.txt)", "Excel (*.xlsx)",
                "netCDF, as Plot Studio reads it (*.nc)")


class FrameModel(QAbstractTableModel):
    """The table's cells for a QTableView (the DataFrame is read, not copied)."""

    edited = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.doc: Optional[TE.TableDoc] = None
        self.roles: Dict[str, str] = {}
        self.missing: Dict[str, Set[str]] = {}       # column -> texts that mean no value
        self.found: Set[tuple] = set()               # (row, column name)

    def set_doc(self, doc: Optional[TE.TableDoc]):
        self.beginResetModel()
        self.doc = doc
        self.refresh_marks()
        self.endResetModel()

    def refresh_marks(self):
        self.roles = self.doc.roles() if self.doc is not None else {}
        self.missing = {}
        if self.doc is not None:
            for mv in self.doc.missing():
                for c in mv.columns:
                    self.missing.setdefault(c, set()).add(mv.text)

    def reset(self):
        self.beginResetModel()
        self.refresh_marks()
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if self.doc is None or parent.isValid() else len(self.doc.frame)

    def columnCount(self, parent=QModelIndex()):
        return 0 if self.doc is None or parent.isValid() else len(self.doc.frame.columns)

    def _column(self, c: int) -> str:
        return str(self.doc.frame.columns[c])

    def data(self, index, role=Qt.DisplayRole):
        if self.doc is None or not index.isValid():
            return None
        r, c = index.row(), index.column()
        if role in (Qt.DisplayRole, Qt.EditRole):
            return self.doc.frame.iat[r, c]
        if role == Qt.BackgroundRole:
            name = self._column(c)
            if (r, name) in self.found:
                return QColor(FOUND)
            if self.doc.frame.iat[r, c] in self.missing.get(name, ()):
                return QColor(T.WARNING_BG)
            return None
        if role == Qt.ForegroundRole:
            if (r, self._column(c)) in self.found:
                return QColor("#1B2638")            # dark words on the yellow
            return None
        if role == Qt.TextAlignmentRole:
            if self.roles.get(self._column(c)) in ("number", "lat", "lon", "level"):
                return int(Qt.AlignRight | Qt.AlignVCenter)
            return int(Qt.AlignLeft | Qt.AlignVCenter)
        if role == Qt.ToolTipRole:
            name = self._column(c)
            if self.doc.frame.iat[r, c] in self.missing.get(name, ()):
                text = self.doc.frame.iat[r, c]
                return "An empty cell: missing" if text == "" else \
                    f"{text}: stands for no value (Missing values, on the right)"
        return None

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if self.doc is None:
            return None
        if orientation == Qt.Horizontal:
            name = self._column(section)
            if role == Qt.DisplayRole:
                return f"{name}\n{ROLE_WORDS.get(self.roles.get(name, ''), '')}"
            if role == Qt.ToolTipRole:
                return (f"{name}: read as {ROLE_WORDS.get(self.roles.get(name, ''), '?')}. "
                        "Right-click to rename or delete it.")
            return None
        if role == Qt.DisplayRole:
            return str(section + 1)
        return None

    def flags(self, index):
        if not index.isValid():
            return Qt.NoItemFlags
        return Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsEditable

    def setData(self, index, value, role=Qt.EditRole):
        if self.doc is None or role != Qt.EditRole or not index.isValid():
            return False
        changed = self.doc.set_cell(index.row(), self._column(index.column()), str(value))
        if changed:
            self.refresh_marks()
            self.dataChanged.emit(index, index)
            self.edited.emit()
        return changed


class TablesPage(QWidget):
    """See the module. `opened(path)`: a table was opened (the window's
    Check page follows it)."""

    opened = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Page")
        self.doc: Optional[TE.TableDoc] = None
        self._hits = []
        self._hit_i = -1
        col = QVBoxLayout(self)
        col.setContentsMargins(12, 10, 12, 10)
        col.setSpacing(10)
        col.addWidget(self._build_bar())
        body = QHBoxLayout()
        body.setSpacing(12)
        body.addWidget(self._build_table(), 1)
        area, self.column = K.settings_column()
        self._build_reading()
        self._build_missing()
        self._build_find()
        self._build_dates()
        self.column.addStretch(1)
        body.addWidget(area)
        col.addLayout(body, 1)
        QShortcut(QKeySequence.Undo, self, self.undo)
        QShortcut(QKeySequence.Redo, self, self.redo)
        QShortcut(QKeySequence.Find, self, lambda: self.find_box.setFocus())
        self._refresh()

    # ------------------------------------------------------------------
    # Building
    # ------------------------------------------------------------------
    def _build_bar(self):
        bar, row = K.top_bar()
        row.addWidget(C.ghost_button("Open table…", self.choose,
                                     "A CSV, text (.txt, .tsv, .dat) or Excel file"))
        self.file = K.file_label()
        row.addWidget(self.file, 1)
        self.undo_btn = C.ghost_button("Undo", self.undo, "⌘/Ctrl+Z")
        self.redo_btn = C.ghost_button("Redo", self.redo, "⌘/Ctrl+Shift+Z")
        row.addWidget(self.undo_btn)
        row.addWidget(self.redo_btn)
        self.save_btn = C.primary_button("Save as…", self.save_as,
                                         "A new file (the original stays as it is): CSV, "
                                         "text, Excel, or netCDF as Plot Studio reads it")
        row.addWidget(self.save_btn)
        return bar

    def _build_table(self):
        frame = C.Card()
        lay = frame.body
        self.model = FrameModel(self)
        self.model.edited.connect(self._changed)
        self.view = QTableView()
        self.view.setModel(self.model)
        self.view.setAlternatingRowColors(False)
        self.view.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.view.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed)
        self.view.setWordWrap(False)
        self.view.verticalHeader().setDefaultSectionSize(26)
        self.view.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)
        head = self.view.horizontalHeader()
        head.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        head.setMinimumHeight(46)
        head.setContextMenuPolicy(Qt.CustomContextMenu)
        head.customContextMenuRequested.connect(self._column_menu)
        self.view.setStyleSheet(
            f"QTableView {{ background: {T.CARD_BG}; color: {T.TEXT}; gridline-color: "
            f"{T.CARD_BORDER}; border: none; font-size: {T.FS}px; selection-background-color: "
            f"{T.ACCENT_ROW}; selection-color: {T.TEXT}; }}"
            f"QHeaderView::section {{ background: {T.PAGE_BG}; color: {T.TEXT}; border: none; "
            f"border-right: 1px solid {T.CARD_BORDER}; border-bottom: 1px solid "
            f"{T.CARD_BORDER}; padding: 4px 8px; font-weight: 600; }}")
        self.empty = K.note("Open a table (Open table… above, or drop a file on the window) "
                            "to see its cells, how Plot Studio reads it, and its missing "
                            "values.")
        self.empty.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.empty)
        lay.addWidget(self.view, 1)
        return frame

    def _card(self, title: str) -> C.Card:
        card = C.Card(title)
        self.column.addWidget(card)
        return card

    def _build_reading(self):
        card = self._card("How Plot Studio reads it")
        self.read_title = K.note("", strong=True)
        self.read_lines = K.note()
        card.body.addWidget(self.read_title)
        card.body.addWidget(self.read_lines)
        card.body.addWidget(K.note("Plot Studio finds columns by name: lat, lon, time "
                                   "(or year, date), level, and station or name. "
                                   "Right-click a column's name to rename it."))
        self.read_card = card

    def _build_missing(self):
        card = self._card("Missing values")
        self.missing_rows = QVBoxLayout()
        self.missing_rows.setSpacing(6)
        card.body.addLayout(self.missing_rows)
        self.blank_note = K.note()
        card.body.addWidget(self.blank_note)
        self.mark_btn = C.primary_button("Mark as missing", self.mark_missing,
                                         "Empty the ticked values' cells: an empty cell is "
                                         "missing when Plot Studio reads the table")
        card.body.addLayout(K.row(self.mark_btn))
        self.missing_card = card
        self._checks = []

    def _build_find(self):
        card = self._card("Find and replace")
        self.find_box = QLineEdit()
        self.find_box.setStyleSheet(ST.EDIT)
        self.find_box.setFixedHeight(ST.UI_CTRL_H)
        self.find_box.setPlaceholderText("-999, NA, a station's name …")
        self.find_box.returnPressed.connect(self.find)
        self.find_box.textChanged.connect(lambda _t: self._clear_found())
        card.body.addWidget(K.above("Find", self.find_box, stretch=True))
        self.replace_box = QLineEdit()
        self.replace_box.setStyleSheet(ST.EDIT)
        self.replace_box.setFixedHeight(ST.UI_CTRL_H)
        self.replace_box.setPlaceholderText("leave empty to empty the cells")
        card.body.addWidget(K.above("Replace with", self.replace_box, stretch=True))
        self.where = C.combo([("Every column", "")])
        self.where.setMinimumWidth(200)
        self.where.currentIndexChanged.connect(lambda _i: self._clear_found())
        card.body.addWidget(K.above("In", self.where))
        self.whole = C.Segmented([("Part of a cell", False), ("The whole cell", True)], False,
                                 tips=["Finds the words anywhere in a cell",
                                       "Only cells that are exactly the words"])
        self.whole.changed.connect(lambda _v: self._clear_found())
        card.body.addWidget(K.above("Match", self.whole))
        self.case = Switch(False, "Capitals must match (NA isn't na)")
        self.case.toggled.connect(lambda _v: self._clear_found())
        case_row = QHBoxLayout()
        case_row.setSpacing(8)
        case_row.addWidget(self.case)
        case_row.addWidget(C.label("Match capitals", ST.LABEL_SMALL))
        case_row.addStretch(1)
        card.body.addLayout(case_row)
        self.find_btn = C.ghost_button("Find", self.find, "Light up the cells that match "
                                                          "(Enter in Find)")
        self.next_btn = C.ghost_button("Next", self.next_hit, "Go to the next one")
        self.replace_btn = C.primary_button("Replace all", self.replace_all)
        card.body.addLayout(K.row(self.find_btn, self.next_btn, self.replace_btn))
        self.find_note = K.note()
        card.body.addWidget(self.find_note)
        self.find_card = card

    def _build_dates(self):
        card = self._card("Dates")
        self.date_col = C.combo([])
        self.date_col.setMinimumWidth(160)
        self.date_col.currentIndexChanged.connect(lambda _i: self._fill_dates())
        card.body.addWidget(K.above("Column", self.date_col))
        self.date_grid = QGridLayout()
        self.date_grid.setHorizontalSpacing(14)
        self.date_grid.setVerticalSpacing(4)
        card.body.addLayout(self.date_grid)
        self.date_note = K.note()
        card.body.addWidget(self.date_note)
        self.dates_card = card

    # ------------------------------------------------------------------
    # Opening and saving
    # ------------------------------------------------------------------
    def choose(self):
        path = K.open_file(self, "Open a table", OPEN_FILTER)
        if path:
            self.open(path)

    def can_leave(self) -> bool:
        if self.doc is not None and self.doc.dirty:
            return K.ask_discard(self, os.path.basename(self.doc.path))
        return True

    def open(self, path: str) -> bool:
        if not self.can_leave():
            return False
        try:
            doc = TE.TableDoc.load(path)
        except Exception as exc:                # noqa: BLE001 - said, not raised
            K.say(self, f"Couldn't open {os.path.basename(path)}: {exc}", 9000)
            return False
        self.doc = doc
        self.model.set_doc(doc)
        self.view.resizeColumnsToContents()
        for c in range(self.model.columnCount()):
            self.view.setColumnWidth(c, min(max(self.view.columnWidth(c), 90), 260))
        self._clear_found()
        self._refresh()
        self.opened.emit(path)
        return True

    def save_as(self):
        if self.doc is None:
            return
        path = K.save_file(self, "Save the table as", self.doc.path, SAVE_FILTERS)
        if not path:
            return
        if K.same_file(path, self.doc.path):
            K.say(self, "Save as a new file: the original is kept as it is", 8000)
            return
        try:
            what = self.doc.save(path)
        except Exception as exc:                # noqa: BLE001
            K.say(self, f"Couldn't save: {exc}", 9000)
            return
        show_toast(self, f"Saved as {what}: {os.path.basename(path)}")
        K.say(self, f"Saved {os.path.basename(path)} ({what})", 8000)
        self._refresh()

    # ------------------------------------------------------------------
    # Editing
    # ------------------------------------------------------------------
    def _changed(self):
        self._refresh(table=False)

    def undo(self):
        if self.doc is not None and self.doc.undo():
            self.model.reset()
            self._clear_found()
            self._refresh()

    def redo(self):
        if self.doc is not None and self.doc.redo():
            self.model.reset()
            self._clear_found()
            self._refresh()

    def _column_menu(self, pos):
        if self.doc is None:
            return
        c = self.view.horizontalHeader().logicalIndexAt(pos)
        if c < 0:
            return
        name = str(self.doc.frame.columns[c])
        menu = QMenu(self)
        menu.addAction(f"Rename {name}…", lambda: self._rename(name))
        menu.addAction("Find in this column", lambda: self._find_in(name))
        menu.addSeparator()
        menu.addAction(f"Delete {name}", lambda: self._drop(name))
        menu.exec(self.view.horizontalHeader().mapToGlobal(pos))

    def _rename(self, name: str):
        new, ok = QInputDialog.getText(self, "Rename the column",
                                       "New name (lat, lon, time, level and station are how "
                                       "Plot Studio finds its columns):", text=name)
        if ok and self.doc.rename(name, new):
            self.model.reset()
            self._refresh()

    def _drop(self, name: str):
        if self.doc.drop(name):
            self.model.reset()
            self._clear_found()
            self._refresh()
            K.say(self, f"Deleted {name} (Undo brings it back)")

    def _find_in(self, name: str):
        i = self.where.findData(name)
        if i >= 0:
            self.where.setCurrentIndex(i)
        self.find_box.setFocus()

    def mark_missing(self):
        if self.doc is None:
            return
        texts = [cb.property("missing_text") for cb in self._checks if cb.isChecked()]
        n = self.doc.mark_missing(texts)
        if n:
            self.model.reset()
            self._refresh()
            K.say(self, f"{n} cells emptied: read as missing (Undo puts them back)")

    # ------------------------------------------------------------------
    # Find and replace
    # ------------------------------------------------------------------
    def _query(self):
        return (self.find_box.text(), self.where.currentData() or "",
                bool(self.whole.value()), self.case.isChecked())

    def _clear_found(self):
        self._hits, self._hit_i = [], -1
        if self.model.found:
            self.model.found = set()
            self.model.layoutChanged.emit()
        self.find_note.setText("")

    def find(self):
        if self.doc is None:
            return
        text, column, whole, case = self._query()
        if not text and not whole:
            self.find_note.setText("Type what to find (or choose The whole cell to find "
                                   "empty cells)")
            return
        self._hits = self.doc.find(text, column, whole, case)
        self.model.found = set(self._hits)
        self.model.layoutChanged.emit()
        n = len(self._hits)
        self.find_note.setText("Nothing matches" if not n else
                               f"{n} cell{'s' if n != 1 else ''} match, lit in yellow")
        self._hit_i = -1
        if n:
            self.next_hit()

    def next_hit(self):
        if not self._hits:
            self.find()
            return
        self._hit_i = (self._hit_i + 1) % len(self._hits)
        r, name = self._hits[self._hit_i]
        c = list(self.doc.frame.columns).index(name)
        index = self.model.index(r, c)
        self.view.setCurrentIndex(index)
        self.view.scrollTo(index, QAbstractItemView.PositionAtCenter)

    def replace_all(self):
        if self.doc is None:
            return
        text, column, whole, case = self._query()
        if not text and not whole:
            self.find_note.setText("Type what to replace")
            return
        n = self.doc.replace(text, self.replace_box.text(), column, whole, case)
        self._clear_found()
        if n:
            self.model.reset()
            self._refresh()
        self.find_note.setText(f"{n} cell{'s' if n != 1 else ''} changed"
                               + (" (Undo puts them back)" if n else ""))

    # ------------------------------------------------------------------
    # The column on the right
    # ------------------------------------------------------------------
    def _refresh(self, table: bool = True):
        has = self.doc is not None
        self.view.setVisible(has)
        self.empty.setVisible(not has)
        for card in (self.read_card, self.missing_card, self.find_card):
            card.setVisible(has)
        self.save_btn.setEnabled(has)
        self.undo_btn.setEnabled(has and bool(self.doc.undo_text()))
        self.redo_btn.setEnabled(has and bool(self.doc.redo_text()))
        self.undo_btn.setToolTip(f"Undo {self.doc.undo_text()} (⌘/Ctrl+Z)" if has and
                                 self.doc.undo_text() else "⌘/Ctrl+Z")
        if not has:
            self.file.setText("No table open")
            self.dates_card.setVisible(False)
            return
        f = self.doc.frame
        what = f"{len(f)} rows × {len(f.columns)} columns"
        if len(self.doc.sheets) > 1:
            what += f" · sheet {self.doc.sheets[0]} (the first of {len(self.doc.sheets)})"
        if self.doc.dirty:
            what += " · changed"
        self.file.setText(K.file_words(self.doc.path, what))
        self._fill_columns()
        self._fill_reading()
        self._fill_missing()
        self._fill_date_columns()

    def _fill_columns(self):
        keep = self.where.currentData()
        self.where.blockSignals(True)
        self.where.clear()
        self.where.addItem("Every column", "")
        for c in self.doc.frame.columns:
            self.where.addItem(str(c), str(c))
        i = self.where.findData(keep)
        self.where.setCurrentIndex(max(i, 0))
        self.where.blockSignals(False)

    def _fill_reading(self):
        r = self.doc.reading()
        if r.ok:
            self.read_title.setText(H.escape(r.title))
            self.read_lines.setText("<br>".join(H.escape(t) for t in r.lines))
        else:
            self.read_title.setText(f"<span style='color:{T.DANGER}'>Plot Studio can't read "
                                    "it yet</span>")
            self.read_lines.setText(H.escape(r.error))

    def _fill_missing(self):
        for cb in self._checks:
            cb.setParent(None)
            cb.deleteLater()
        self._checks = []
        found = self.doc.missing()
        blanks = [m for m in found if m.marked]
        others = [m for m in found if not m.marked]
        for m in others:
            shown = m.text if m.text.strip() else repr(m.text)
            cols = ", ".join(f"{c} ({n})" for c, n in m.columns.items())
            cb = QCheckBox(f"{shown}  ·  {m.why}  ·  {cols}")
            cb.setProperty("missing_text", m.text)
            cb.setChecked(True)
            cb.setStyleSheet(f"QCheckBox {{ color: {ST.TEXT}; font-size: {ST.UI_SMALL_FS}px; }}")
            cb.setToolTip(f"{m.count} cells hold {shown}: {m.why}")
            self.missing_rows.addWidget(cb)
            self._checks.append(cb)
        n_blank = sum(m.count for m in blanks)
        if not others and not n_blank:
            self.blank_note.setText("No missing values found.")
        elif not others:
            self.blank_note.setText(f"{n_blank} empty cell{'s' if n_blank != 1 else ''}, read "
                                    "as missing. Nothing else stands for no value.")
        else:
            self.blank_note.setText(
                "Ticked values are emptied by Mark as missing: an empty cell is missing when "
                "Plot Studio reads the table." +
                (f" {n_blank} cell{'s are' if n_blank != 1 else ' is'} empty already."
                 if n_blank else ""))
        self.mark_btn.setVisible(bool(others))

    def _fill_date_columns(self):
        roles = self.doc.roles()
        times = [c for c, r in roles.items() if r == "time"]
        texts = [c for c, r in roles.items() if r in ("text", "names")]
        keep = self.date_col.currentData()
        self.date_col.blockSignals(True)
        self.date_col.clear()
        for c in times + texts:
            self.date_col.addItem(str(c), str(c))
        i = self.date_col.findData(keep)
        self.date_col.setCurrentIndex(max(i, 0))
        self.date_col.blockSignals(False)
        self.dates_card.setVisible(bool(times))
        if times:
            self._fill_dates()

    def _fill_dates(self):
        while self.date_grid.count():
            item = self.date_grid.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        column = self.date_col.currentData()
        if self.doc is None or not column:
            return
        rows, bad = self.doc.dates(column)
        self.date_grid.addWidget(C.label("In the file", ST.LABEL_SMALL), 0, 0)
        self.date_grid.addWidget(C.label("Read as", ST.LABEL_SMALL), 0, 1)
        for i, (text, read) in enumerate(rows, start=1):
            a = QLabel(text)
            b = QLabel(read)
            for w in (a, b):
                w.setStyleSheet(f"color: {ST.TEXT}; font-size: {ST.UI_SMALL_FS}px;")
            if read == "can't be read":
                b.setStyleSheet(f"color: {T.DANGER}; font-size: {ST.UI_SMALL_FS}px;")
            self.date_grid.addWidget(a, i, 0)
            self.date_grid.addWidget(b, i, 1)
        self.date_grid.setColumnStretch(2, 1)
        if not bad:
            self.date_note.setText("Every date can be read.")
        elif rows and all(read == "can't be read" for _t, read in rows):
            self.date_note.setText("These can't be read as dates (more than one in ten "
                                   "isn't a date): fix them with Find and replace, or the "
                                   "column isn't used as time.")
        else:
            self.date_note.setText(f"{bad} can't be read: those rows are left out when Plot "
                                   "Studio reads the table.")
