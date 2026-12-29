"""
netcdf_page.py

Data Studio's netCDF page (core/nc_edit.py does the work):

    left      the file: its own attributes, dimensions, coordinates and
              variables (right-click a variable to rename or delete it)
    middle    the attributes of what is picked: type over a name or a value
              to change it; Add attribute; Delete attribute
    right     STORAGE (type, packing, fill value, compression) of a variable;
              CF CONVENTIONS (what is missing, with Fix where the fix is
              certain); SIZE (now, and after the changes: compression
              estimated on a sample)

Save as writes a new file, its history saying what was done; Copy as code
puts the same steps on the clipboard as an xarray script.
"""
from __future__ import annotations

import os
from typing import Optional

import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QHBoxLayout, QHeaderView, QInputDialog, QLineEdit, QMenu,
    QTableWidget, QTableWidgetItem, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from esdtools.core import htmltext as H
from esdtools.core import nc_edit as NE
from esdtools.tools.data_studio import common as K
from esdtools.ui import controls as C
from esdtools.ui import studio_theme as ST
from esdtools.ui import theme as T
from esdtools.ui.widgets import Switch, show_toast

OPEN_FILTER = "netCDF (*.nc *.nc4 *.cdf *.netcdf);;All files (*)"
SAVE_FILTERS = ("netCDF (*.nc)",)
#: The storage types, in words (core/nc_edit.TYPES).
TYPE_WORDS = (("As it is", "keep"), ("float64 (8 bytes a value)", "float64"),
              ("float32 (4 bytes, 7 digits)", "float32"),
              ("int16, packed (2 bytes)", "int16 packed"),
              ("int32 (whole numbers)", "int32"), ("int16 (whole numbers)", "int16"),
              ("int8 (whole numbers, -128 to 127)", "int8"))
#: Tree item kinds (Qt.UserRole + 1).
FILE, DIM, COORD, VAR, GROUP = "file", "dim", "coord", "var", "group"
KIND = Qt.UserRole + 1


def _value_text(v) -> str:
    if isinstance(v, np.ndarray):
        return ", ".join(str(x) for x in v.ravel().tolist())
    if isinstance(v, (list, tuple)):
        return ", ".join(str(x) for x in v)
    if isinstance(v, np.generic):
        return str(v.item())
    return str(v)


def _typed(text: str, like):
    """`text` as the kind of value `like` was: a number stays a number, a list
    of numbers stays one; anything else is text."""
    text = text.strip()
    try:
        if isinstance(like, (np.ndarray, list, tuple)):
            parts = [p.strip() for p in text.split(",") if p.strip()]
            kind = np.asarray(like).dtype
            return np.array([float(p) for p in parts]).astype(kind if kind.kind in "fiu"
                                                               else float)
        if isinstance(like, (bool, np.bool_)):
            return text.lower() in ("1", "true", "yes")
        if isinstance(like, (int, np.integer)):
            return type(like)(int(float(text))) if isinstance(like, np.integer) \
                else int(float(text))
        if isinstance(like, (float, np.floating)):
            return type(like)(float(text)) if isinstance(like, np.floating) else float(text)
    except (TypeError, ValueError):
        pass
    return text


class NetcdfPage(QWidget):
    """See the module. `opened(path)`: a file was opened."""

    opened = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Page")
        self.doc: Optional[NE.NcDoc] = None
        self.current = ("", FILE)               # (name, kind) picked in the tree
        self._filling = False
        self._saved_as = ""
        col = QVBoxLayout(self)
        col.setContentsMargins(12, 10, 12, 10)
        col.setSpacing(10)
        col.addWidget(self._build_bar())
        body = QHBoxLayout()
        body.setSpacing(12)
        body.addWidget(self._build_tree())
        body.addWidget(self._build_attrs(), 1)
        area, self.column = K.settings_column()
        self._build_storage()
        self._build_hints()
        self._build_size()
        self.column.addStretch(1)
        body.addWidget(area)
        col.addLayout(body, 1)
        QShortcut(QKeySequence.Undo, self, self.undo)
        QShortcut(QKeySequence.Redo, self, self.redo)
        self._refresh()

    # ------------------------------------------------------------------
    # Building
    # ------------------------------------------------------------------
    def _build_bar(self):
        bar, row = K.top_bar()
        row.addWidget(C.ghost_button("Open netCDF…", self.choose))
        self.file = K.file_label()
        row.addWidget(self.file, 1)
        self.undo_btn = C.ghost_button("Undo", self.undo, "⌘/Ctrl+Z")
        self.redo_btn = C.ghost_button("Redo", self.redo, "⌘/Ctrl+Shift+Z")
        row.addWidget(self.undo_btn)
        row.addWidget(self.redo_btn)
        self.code_btn = C.ghost_button("Copy as code", self.copy_code,
                                       "The changes as an xarray script, on the clipboard")
        row.addWidget(self.code_btn)
        self.save_btn = C.primary_button("Save as…", self.save_as,
                                         "A new file (the original stays as it is); its "
                                         "history says what was changed")
        row.addWidget(self.save_btn)
        return bar

    def _build_tree(self):
        card = C.Card("In the file")
        card.setFixedWidth(300)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.tree.setStyleSheet(
            f"QTreeWidget {{ background: {T.CARD_BG}; color: {T.TEXT}; border: none; "
            f"font-size: {T.FS}px; }} QTreeWidget::item {{ padding: 3px 2px; }}"
            f"QTreeWidget::item:selected {{ background: {T.ACCENT_ROW}; color: {T.TEXT}; }}")
        self.tree.currentItemChanged.connect(self._picked)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
        card.body.addWidget(self.tree, 1)
        return card

    def _build_attrs(self):
        card = C.Card("Attributes")
        self.attrs_card = card
        self.what = K.note("", strong=True)
        self.shape = K.note()
        card.body.addWidget(self.what)
        card.body.addWidget(self.shape)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Name", "Value"])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Interactive)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.setColumnWidth(0, 190)
        self.table.setWordWrap(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setStyleSheet(
            f"QTableWidget {{ background: {T.CARD_BG}; color: {T.TEXT}; gridline-color: "
            f"{T.CARD_BORDER}; border: 1px solid {T.CARD_BORDER}; font-size: {T.FS}px; "
            f"selection-background-color: {T.ACCENT_ROW}; selection-color: {T.TEXT}; }}"
            f"QHeaderView::section {{ background: {T.PAGE_BG}; color: {T.TEXT}; border: none; "
            f"border-bottom: 1px solid {T.CARD_BORDER}; padding: 4px 8px; font-weight: 600; }}")
        self.table.itemChanged.connect(self._attr_edited)
        card.body.addWidget(self.table, 1)
        self.add_btn = C.ghost_button("Add attribute", self.add_attr)
        self.del_btn = K.danger(C.ghost_button("Delete attribute", self.delete_attr,
                                               "The picked row's attribute (Undo brings it "
                                               "back)"))
        card.body.addLayout(K.row(self.add_btn, self.del_btn))
        card.body.addWidget(K.note("Double-click a name or a value to change it. Numbers "
                                   "stay numbers; a list is written 1, 2, 3."))
        return card

    def _build_storage(self):
        card = C.Card("Storage")
        self.storage_card = card
        self.column.addWidget(card)
        self.type_box = C.combo(TYPE_WORDS, "keep")
        self.type_box.setMinimumWidth(260)
        self.type_box.currentIndexChanged.connect(lambda _i: self._storage_edited())
        card.body.addWidget(K.above("Type", self.type_box))
        self.fill_box = QLineEdit()
        self.fill_box.setStyleSheet(ST.EDIT)
        self.fill_box.setFixedHeight(ST.UI_CTRL_H)
        self.fill_box.setFixedWidth(160)
        self.fill_box.setPlaceholderText("none")
        self.fill_box.editingFinished.connect(self._storage_edited)
        card.body.addWidget(K.above("Fill value (_FillValue: no value)", self.fill_box))
        self.compress = Switch(False, "zlib compression (netCDF-4): smaller files, the same "
                                      "values")
        self.compress.toggled.connect(lambda _v: self._storage_edited())
        self.level = C.combo([(str(i), i) for i in range(1, 10)], 4)
        self.level.setFixedWidth(84)
        self.level.setToolTip("1: quick; 9: smallest (slow to write). 4 is the usual.")
        self.level.currentIndexChanged.connect(lambda _i: self._storage_edited())
        squeeze = QWidget()
        sl = QHBoxLayout(squeeze)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(8)
        sl.addWidget(self.compress)
        sl.addWidget(C.label("Compress", ST.LABEL_SMALL))
        sl.addSpacing(12)
        sl.addWidget(C.label("Level", ST.LABEL_SMALL))
        sl.addWidget(self.level)
        sl.addStretch(1)
        card.body.addWidget(squeeze)
        self.storage_note = K.note()
        card.body.addWidget(self.storage_note)
        self.all_btn = C.ghost_button("Same for every variable", self.storage_to_all,
                                      "This variable's type and compression for every "
                                      "variable of the file")
        card.body.addLayout(K.row(self.all_btn))

    def _build_hints(self):
        card = C.Card("CF conventions")
        self.hints_card = card
        self.column.addWidget(card)
        self.hint_rows = QVBoxLayout()
        self.hint_rows.setSpacing(8)
        card.body.addLayout(self.hint_rows)
        self.fix_all_btn = C.ghost_button("Fix all with a fix", self.fix_all)
        card.body.addLayout(K.row(self.fix_all_btn))
        card.body.addWidget(K.note("What the CF conventions ask for, so other tools read the "
                                   "file as meant. Fix is offered where the fix is certain; "
                                   "type the others in Attributes."))
        self._hint_widgets = []

    def _build_size(self):
        card = C.Card("Size")
        self.size_card = card
        self.column.addWidget(card)
        self.size_text = K.note()
        card.body.addWidget(self.size_text)

    # ------------------------------------------------------------------
    # Opening and saving
    # ------------------------------------------------------------------
    def choose(self):
        path = K.open_file(self, "Open a netCDF file", OPEN_FILTER)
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
            doc = NE.NcDoc.load(path)
        except Exception as exc:                # noqa: BLE001 - said, not raised
            K.say(self, f"Couldn't open {os.path.basename(path)}: {exc}", 9000)
            return False
        if self.doc is not None:
            self.doc.close()
        self.doc = doc
        self.current = ("", FILE)
        self._saved_as = ""
        self._refresh()
        self.opened.emit(path)
        return True

    def save_as(self):
        if self.doc is None:
            return
        path = K.save_file(self, "Save the file as", self.doc.path, SAVE_FILTERS,
                           suffix="_tidy")
        if not path:
            return
        if K.same_file(path, self.doc.path):
            K.say(self, "Save as a new file: the original is kept as it is", 8000)
            return
        try:
            self.doc.save(path)
        except Exception as exc:                # noqa: BLE001
            K.say(self, f"Couldn't save: {exc}", 9000)
            return
        self._saved_as = path
        show_toast(self, f"Saved {os.path.basename(path)}")
        K.say(self, f"Saved {os.path.basename(path)} ({NE.human_bytes(os.path.getsize(path))})",
              8000)
        self._refresh_bar()

    def copy_code(self):
        if self.doc is None:
            return
        QGuiApplication.clipboard().setText(self.doc.code(dst=self._saved_as))
        show_toast(self, "The changes as an xarray script: copied")

    # ------------------------------------------------------------------
    # The tree
    # ------------------------------------------------------------------
    def _fill_tree(self):
        self.tree.blockSignals(True)
        self.tree.clear()
        pick = None
        if self.doc is not None:
            ds = self.doc.ds
            top = QTreeWidgetItem([f"The file ({len(ds.attrs)} attributes)"])
            top.setData(0, Qt.UserRole, "")
            top.setData(0, KIND, FILE)
            self.tree.addTopLevelItem(top)
            if self.current[1] == FILE:
                pick = top
            groups = (("Dimensions", DIM, [(str(d), f"{d}  ·  {n}") for d, n in ds.sizes.items()]),
                      ("Coordinates", COORD, [(str(c), f"{c}  ·  {self._dims(c)}")
                                              for c in ds.coords]),
                      ("Variables", VAR, [(str(v), f"{v}  ·  {self._dims(v)}")
                                          for v in ds.data_vars]))
            for title, kind, items in groups:
                head = QTreeWidgetItem([f"{title} ({len(items)})"])
                head.setData(0, KIND, GROUP)
                head.setFlags(head.flags() & ~Qt.ItemIsSelectable)
                self.tree.addTopLevelItem(head)
                for name, text in items:
                    item = QTreeWidgetItem([text])
                    item.setData(0, Qt.UserRole, name)
                    item.setData(0, KIND, kind)
                    item.setToolTip(0, text)
                    if kind == DIM:
                        item.setFlags(item.flags() & ~Qt.ItemIsSelectable)
                    head.addChild(item)
                    if (name, kind) == self.current:
                        pick = item
                head.setExpanded(True)
        self.tree.blockSignals(False)
        if pick is not None:
            self.tree.setCurrentItem(pick)
        elif self.doc is not None:
            self.current = ("", FILE)
            self.tree.setCurrentItem(self.tree.topLevelItem(0))

    def _dims(self, name: str) -> str:
        v = self.doc.ds[name]
        return " × ".join(str(d) for d in v.dims) if v.dims else "one value"

    def _picked(self, item, _old=None):
        if item is None or item.data(0, KIND) in (GROUP, DIM, None):
            return
        self.current = (item.data(0, Qt.UserRole) or "", item.data(0, KIND))
        self._fill_attrs()
        self._fill_storage()

    def _tree_menu(self, pos):
        item = self.tree.itemAt(pos)
        if self.doc is None or item is None or item.data(0, KIND) not in (VAR, COORD):
            return
        name = item.data(0, Qt.UserRole)
        menu = QMenu(self)
        menu.addAction(f"Rename {name}…", lambda: self._rename_var(name))
        if item.data(0, KIND) == VAR:
            menu.addSeparator()
            menu.addAction(f"Delete {name}", lambda: self._drop_var(name))
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _rename_var(self, name: str):
        new, ok = QInputDialog.getText(self, "Rename", f"New name for {name}:", text=name)
        if ok and self.doc.rename(name, new):
            if self.current[0] == name:
                self.current = (new.strip(), self.current[1])
            self._refresh()

    def _drop_var(self, name: str):
        if self.doc.drop(name):
            if self.current[0] == name:
                self.current = ("", FILE)
            self._refresh()
            K.say(self, f"Deleted {name} from the new file (Undo brings it back)")

    # ------------------------------------------------------------------
    # Attributes
    # ------------------------------------------------------------------
    def _fill_attrs(self):
        self._filling = True
        self.table.setRowCount(0)
        if self.doc is None:
            self._filling = False
            return
        var = self.current[0]
        if var:
            long = self.doc.ds[var].attrs.get("long_name", "")
            self.what.setText(H.escape(f"{var}" + (f": {long}" if long else "")))
            self.shape.setText(H.escape(self.doc.describe(var)))
        else:
            self.what.setText("The file's own attributes")
            self.shape.setText(H.escape(f"{len(self.doc.ds.data_vars)} variables, "
                                        f"{len(self.doc.ds.sizes)} dimensions"))
        for key, value in self.doc.attrs(var).items():
            r = self.table.rowCount()
            self.table.insertRow(r)
            a = QTableWidgetItem(str(key))
            a.setData(Qt.UserRole, str(key))
            b = QTableWidgetItem(_value_text(value))
            b.setToolTip(_value_text(value))
            self.table.setItem(r, 0, a)
            self.table.setItem(r, 1, b)
        self.table.resizeRowsToContents()
        self._filling = False

    def _attr_edited(self, item):
        if self._filling or self.doc is None:
            return
        var = self.current[0]
        r = item.row()
        name_item = self.table.item(r, 0)
        old_name = name_item.data(Qt.UserRole) if name_item is not None else ""
        if item.column() == 0:
            new = item.text().strip()
            ok = self.doc.rename_attr(var, old_name, new) if old_name else \
                self.doc.set_attr(var, new, (self.table.item(r, 1) or
                                             QTableWidgetItem("")).text())
            if not ok:
                self._fill_attrs()
                return
        else:
            if not old_name:
                return                          # a new row waits for its name
            like = self.doc.attrs(var).get(old_name, "")
            self.doc.set_attr(var, old_name, _typed(item.text(), like))
        self._refresh(tree=False)

    def add_attr(self):
        if self.doc is None:
            return
        name, ok = QInputDialog.getText(self, "Add an attribute",
                                        "Name (units, long_name, standard_name, comment …):")
        if not ok or not name.strip():
            return
        value, ok = QInputDialog.getText(self, "Add an attribute", f"Value of {name.strip()}:")
        if ok and self.doc.set_attr(self.current[0], name.strip(), value):
            self._refresh(tree=False)

    def delete_attr(self):
        if self.doc is None:
            return
        r = self.table.currentRow()
        item = self.table.item(r, 0) if r >= 0 else None
        if item is None:
            K.say(self, "Pick an attribute's row first")
            return
        if self.doc.delete_attr(self.current[0], item.data(Qt.UserRole)):
            self._refresh(tree=False)

    # ------------------------------------------------------------------
    # Storage
    # ------------------------------------------------------------------
    def _fill_storage(self):
        var, kind = self.current
        show = self.doc is not None and kind == VAR
        self.storage_card.setVisible(show)
        if not show:
            return
        st = self.doc.storage(var)
        self._filling = True
        i = self.type_box.findData(st.dtype)
        self.type_box.setCurrentIndex(max(i, 0))
        self.fill_box.setText("" if st.fill is None else f"{st.fill:g}")
        self.compress.setChecked(st.compress)
        self.level.setCurrentIndex(max(self.level.findData(st.level), 0))
        self.level.setEnabled(st.compress)
        self._filling = False
        self._storage_words(var, st)

    def _storage_words(self, var: str, st: NE.Storage):
        stored = str(self.doc.ds[var].encoding.get("dtype", self.doc.ds[var].dtype))
        words = [f"In the file: {stored}" +
                 (" (packed)" if "scale_factor" in self.doc.ds[var].encoding else "") + "."]
        if st.dtype == "int16 packed":
            words.append(f"Packed, each value is within {self.doc.pack_error(var):.3g} of "
                         "the true one (half a step of 65534 between the lowest and highest).")
        elif st.dtype == "float32":
            words.append("About 7 significant digits: plenty for most data.")
        elif st.dtype in ("int32", "int16", "int8"):
            words.append("Whole numbers only: decimals are cut off.")
        self.fill_box.setEnabled(st.dtype != "int16 packed")
        self.storage_note.setText(" ".join(words))

    def _storage_edited(self):
        if self._filling or self.doc is None or self.current[1] != VAR:
            return
        text = self.fill_box.text().strip()
        try:
            fill = float(text) if text else None
        except ValueError:
            K.say(self, f"{text} isn't a number: the fill value is a number, or empty for none")
            self._fill_storage()
            return
        st = NE.Storage(self.type_box.currentData(), fill, self.compress.isChecked(),
                        int(self.level.currentData() or 4), True)
        self.level.setEnabled(st.compress)
        if self.doc.set_storage(self.current[0], st):
            self._storage_words(self.current[0], st)
            self._refresh(tree=False, attrs=False, storage=False)

    def storage_to_all(self):
        if self.doc is None or self.current[1] != VAR:
            return
        st = self.doc.storage(self.current[0])
        n = 0
        for v in map(str, self.doc.ds.data_vars):
            mine = self.doc.storage(v)
            want = NE.Storage(st.dtype, mine.fill if st.dtype != "int16 packed" else None,
                              st.compress, st.level, st.shuffle)
            if self.doc.ds[v].dtype.kind not in "fiu":
                continue
            n += bool(self.doc.set_storage(v, want))
        self._refresh(tree=False, attrs=False)
        K.say(self, f"{n} variables changed")

    # ------------------------------------------------------------------
    # Hints and size
    # ------------------------------------------------------------------
    def _fill_hints(self):
        for w in self._hint_widgets:
            w.setParent(None)
            w.deleteLater()
        self._hint_widgets = []
        hints = self.doc.hints() if self.doc is not None else []
        fixable = [h for h in hints if h.value is not None or h.rename]
        for h in hints[:40]:
            box = QWidget()
            lay = QHBoxLayout(box)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(8)
            where = h.var or "the file"
            text = K.note(f"<b>{H.escape(where)}</b>: {H.escape(h.text)}")
            lay.addWidget(text, 1)
            if h.value is not None or h.rename:
                btn = C.ghost_button("Fix", lambda _c=False, hint=h: self.fix(hint),
                                     f"Set {h.attr} to {h.value}" if not h.rename else
                                     f"Rename {h.attr} to {h.rename}", height=28, pad_x=12)
                lay.addWidget(btn, 0, Qt.AlignTop)
            self.hint_rows.addWidget(box)
            self._hint_widgets.append(box)
        if not hints:
            ok = K.note("Nothing missing that the CF conventions ask for.")
            self.hint_rows.addWidget(ok)
            self._hint_widgets.append(ok)
        self.fix_all_btn.setVisible(len(fixable) > 1)
        self.fix_all_btn.setText(f"Fix all {len(fixable)} with a fix")

    def fix(self, h: NE.Hint, refresh: bool = True) -> bool:
        ok = self.doc.rename_attr(h.var, h.attr, h.rename) if h.rename else \
            self.doc.set_attr(h.var, h.attr, h.value)
        if refresh:
            self._refresh(tree=False)
        return ok

    def fix_all(self):
        if self.doc is None:
            return
        n = sum(self.fix(h, refresh=False) for h in self.doc.hints()
                if h.value is not None or h.rename)
        self._refresh(tree=False)
        K.say(self, f"{n} fixed (Undo takes them back one by one)")

    def _fill_size(self):
        if self.doc is None:
            return
        try:
            before, after, per = self.doc.sizes()
        except Exception as exc:                # noqa: BLE001 - an estimate
            self.size_text.setText(H.escape(f"Couldn't estimate: {exc}"))
            return
        words = [f"The data now: <b>{NE.human_bytes(before)}</b>"]
        if after != before:
            pct = 100.0 * after / max(before, 1)
            words.append(f"After the changes: about <b>{NE.human_bytes(after)}</b> "
                         f"({pct:.0f} %)")
        var = self.current[0]
        if var in per and self.current[1] == VAR and per[var][1] != per[var][0]:
            words.append(f"{H.escape(var)}: {NE.human_bytes(per[var][0])} → about "
                         f"{NE.human_bytes(per[var][1])}")
        words.append("Compression is estimated on a part of each variable.")
        self.size_text.setText("<br>".join(words))

    # ------------------------------------------------------------------
    def undo(self):
        if self.doc is not None and self.doc.undo():
            self._refresh()

    def redo(self):
        if self.doc is not None and self.doc.redo():
            self._refresh()

    def _refresh_bar(self):
        has = self.doc is not None
        for b in (self.save_btn, self.code_btn):
            b.setEnabled(has)
        self.undo_btn.setEnabled(has and bool(self.doc.undo_text()))
        self.redo_btn.setEnabled(has and bool(self.doc.redo_text()))
        self.undo_btn.setToolTip(f"Undo {self.doc.undo_text()} (⌘/Ctrl+Z)" if has and
                                 self.doc.undo_text() else "⌘/Ctrl+Z")
        if not has:
            self.file.setText("No netCDF file open")
            return
        n = len(self.doc.done)
        what = f"{len(self.doc.ds.data_vars)} variables"
        if self.doc.dirty:
            what += f" · {n} change{'s' if n != 1 else ''}"
        self.file.setText(K.file_words(self.doc.path, what))

    def _refresh(self, tree: bool = True, attrs: bool = True, storage: bool = True):
        has = self.doc is not None
        for card in (self.attrs_card, self.hints_card, self.size_card):
            card.setVisible(has)
        self._refresh_bar()
        if not has:
            self.storage_card.setVisible(False)
            self.tree.clear()
            return
        if tree:
            self._fill_tree()
        if attrs:
            self._fill_attrs()
        if storage:
            self._fill_storage()
        self._fill_hints()
        self._fill_size()
