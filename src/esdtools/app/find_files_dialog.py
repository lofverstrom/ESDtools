"""
find_files_dialog.py

Load Data › Find files…: the netCDF files in a folder, found by what their
headers say rather than by their names (core/file_index.py): type
"tas monthly CMIP6 ssp585", pick one, Open. The folder is read once (headers
only, on a thread of its own) and kept, so the next time is quick.

    dlg = FindFilesDialog(parent)
    if dlg.exec() and dlg.path(): ...open dlg.path()
"""
from __future__ import annotations

import html
import os
from typing import Optional

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QVBoxLayout,
)

from esdtools import SETTINGS_ID as SETTINGS
from esdtools.core import file_index as FI
from esdtools.ui import theme as T
from esdtools.ui.widgets import DangerButton, GhostButton, PrimaryButton

#: How many of each attribute's values the "In this folder" line offers.
FACETS_SHOWN = 6


class FindFilesDialog(QDialog):
    def __init__(self, parent=None, folder: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Find files")
        self.setModal(True)
        self.resize(760, 600)
        self._path = ""
        self._folder = ""
        self.index: Optional[FI.Index] = None
        col = QVBoxLayout(self)
        col.setContentsMargins(16, 14, 16, 14)
        col.setSpacing(10)
        note = QLabel("Find netCDF files by what they hold, not by their names: the "
                      "variable, how often (monthly, daily), the experiment, the model. "
                      "Only the files' headers are read, and what was read is kept on this "
                      "computer for next time.")
        note.setObjectName("Muted")
        note.setWordWrap(True)
        col.addWidget(note)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.folder_label = QLabel("No folder chosen yet")
        self.folder_label.setObjectName("Muted")
        row.addWidget(self.folder_label, 1)
        choose = GhostButton("Choose folder", "folder")
        choose.setToolTip("The folder to look in (its subfolders too)")
        choose.clicked.connect(self._choose)
        row.addWidget(choose)
        col.addLayout(row)
        label = QLabel("Search")
        col.addWidget(label)
        self.query = QLineEdit()
        self.query.setFixedHeight(T.CTRL_H)
        self.query.setPlaceholderText("e.g. tas monthly CMIP6 ssp585")
        self.query.setToolTip("Words, all of which a file must match: a variable (tas, pr), "
                              "how often (monthly, daily, Amon), an experiment (historical, "
                              "ssp585), a model (CESM2), a member (r1i1p1f1) or words of "
                              "its long name (sea surface temperature)")
        self.query.textChanged.connect(lambda _t: self._search_soon())
        self.query.returnPressed.connect(self._open)
        col.addWidget(self.query)
        self.facets = QLabel("")
        self.facets.setObjectName("Muted")
        self.facets.setWordWrap(True)
        self.facets.setTextFormat(Qt.RichText)
        self.facets.setToolTip("Click a word to add it to the search")
        self.facets.linkActivated.connect(self._add_word)
        col.addWidget(self.facets)
        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.setSpacing(3)
        self.list.itemDoubleClicked.connect(lambda _i: self._open())
        self.list.currentItemChanged.connect(lambda *_: self._update_open())
        col.addWidget(self.list, 1)
        self.count = QLabel("")
        self.count.setObjectName("Muted")
        col.addWidget(self.count)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = DangerButton("Cancel")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        self.open_btn = PrimaryButton("Open", lead="", trail="")
        self.open_btn.setFixedHeight(T.BUTTON_H)
        self.open_btn.clicked.connect(self._open)
        buttons.addWidget(self.open_btn)
        col.addLayout(buttons)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self._search)
        self._update_open()
        start = folder or str(QSettings(*SETTINGS).value("find/folder", "") or "")
        if start and os.path.isdir(start):
            self.set_folder(start)

    # -- the folder ------------------------------------------------------------------
    def _choose(self):
        start = self._folder or str(QSettings(*SETTINGS).value("last_dir",
                                                                os.path.expanduser("~")))
        folder = QFileDialog.getExistingDirectory(self, "Find files in", start)
        if folder:
            self.set_folder(folder)

    def set_folder(self, folder: str, wait: bool = False) -> None:
        """Read the folder's headers (on a thread; `wait`: here and now)."""
        self._folder = os.path.abspath(folder)
        QSettings(*SETTINGS).setValue("find/folder", self._folder)
        # Its name only: nothing of where it is on this computer.
        self.folder_label.setText(f"In <b>{html.escape(os.path.basename(self._folder) or self._folder)}</b>"
                                  " and its subfolders: reading the files…")
        self.folder_label.setTextFormat(Qt.RichText)
        self.index = None
        self.list.clear()
        if wait:
            self._indexed(FI.build(self._folder), None)
            return
        from esdtools.ui import background
        folder = self._folder
        background.run(lambda: FI.build(folder),
                       lambda idx, exc: self._indexed(idx, exc) if folder == self._folder
                       else None, name="find-files")

    def _indexed(self, index, error) -> None:
        name = html.escape(os.path.basename(self._folder) or self._folder)
        if error is not None or index is None:
            self.folder_label.setText(f"In <b>{name}</b>: couldn't read it ({error}).")
            return
        self.index = index
        bad = FI.unreadable(index)
        self.folder_label.setText(
            f"In <b>{name}</b> and its subfolders: {len(index.files)} file"
            f"{'s' if len(index.files) != 1 else ''}"
            + (f" ({len(bad)} couldn't be read)" if bad else "") + ".")
        self._show_facets()
        self._search()

    def _show_facets(self) -> None:
        """In this folder: the variables, frequencies, experiments and models
        there are, each a word to click."""
        if self.index is None:
            self.facets.setText("")
            return
        parts = []
        for key, words in (("variable_id", "Variables"), ("frequency", "How often"),
                           ("experiment_id", "Experiments"), ("source_id", "Models")):
            vals = FI.facets(self.index).get(key) or []
            if not vals:
                continue
            links = ", ".join(f"<a href='{html.escape(v)}'>{html.escape(v)}</a> ({n})"
                              for v, n in vals[:FACETS_SHOWN])
            more = f" and {len(vals) - FACETS_SHOWN} more" if len(vals) > FACETS_SHOWN else ""
            parts.append(f"{words}: {links}{more}")
        self.facets.setText("<br>".join(parts))
        self.facets.setVisible(bool(parts))

    def _add_word(self, word: str) -> None:
        words = self.query.text().split()
        if word not in words:
            self.query.setText(" ".join(words + [word]))

    # -- searching ------------------------------------------------------------------
    def _search_soon(self) -> None:
        self._timer.start()

    def _search(self) -> None:
        self._timer.stop()
        self.list.clear()
        if self.index is None:
            self.count.setText("")
            self._update_open()
            return
        hits = FI.search(self.index, self.query.text())
        for h in hits:
            where = os.path.dirname(h.entry.rel)
            text = h.name + (f"\n{h.summary()}" if h.summary() else "") \
                + (f"\nin {where}" if where else "")
            item = QListWidgetItem(text)
            item.setData(Qt.UserRole, h.path)
            item.setToolTip(h.entry.rel)          # (its place in the folder)
            self.list.addItem(item)
        total = len([e for e in self.index.files if not e.error])
        self.count.setText(f"{len(hits)} of {total} file{'s' if total != 1 else ''}"
                           + (" match" if self.query.text().strip() else ""))
        if hits:
            self.list.setCurrentRow(0)
        self._update_open()

    def _update_open(self) -> None:
        self.open_btn.setEnabled(self.list.currentItem() is not None)

    def _open(self) -> None:
        item = self.list.currentItem()
        if item is None:
            return
        self._path = str(item.data(Qt.UserRole) or "")
        if self._path:
            self.accept()

    def path(self) -> str:
        return self._path
