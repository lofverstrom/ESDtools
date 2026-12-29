"""
join_page.py

Data Studio's Join page (core/nc_subset.py does the work): several netCDF
files (one per year, one per month ...) joined along time into one new file.
The files are put in time order; a step in more than one file is kept once
(the first file's); the steps missing between them are named; a file on
another grid, without the first one's variables, or without a time, is left
out with the reason.

    left      the files: name, first and last step, steps, and whether each
              is joined; Remove takes the picked ones out of the list
    right     RESULT (steps, from and to, repeats, missing steps, left out),
              SAVE (compression, the size)
"""
from __future__ import annotations

import os
from typing import List

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QFileDialog, QHBoxLayout, QHeaderView, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from esdtools.core import htmltext as H
from esdtools.core import nc_subset as S
from esdtools.core.nc_edit import human_bytes
from esdtools.tools.data_studio import common as K
from esdtools.ui import controls as C
from esdtools.ui import studio_theme as ST
from esdtools.ui import theme as T
from esdtools.ui.widgets import Switch, show_toast

OPEN_FILTER = "netCDF (*.nc *.nc4 *.cdf *.netcdf);;All files (*)"
COLUMNS = ("File", "From", "To", "Steps", "Joined")
#: Missing steps named at most (then "and N more").
GAPS_SHOWN = 8


class JoinPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Page")
        self.parts: List[S.Part] = []
        self.result = None
        col = QVBoxLayout(self)
        col.setContentsMargins(12, 10, 12, 10)
        col.setSpacing(10)
        bar, row = K.top_bar()
        row.addWidget(C.ghost_button("Add files…", self.choose,
                                     "netCDF files to join along time (pick several at once)"))
        self.file = K.file_label()
        row.addWidget(self.file, 1)
        self.clear_btn = K.danger(C.ghost_button("Clear", self.clear, "Empty the list"))
        row.addWidget(self.clear_btn)
        self.save_btn = C.primary_button("Save as…", self.save_as,
                                         "The files joined, as a new file (the files stay "
                                         "as they are)")
        row.addWidget(self.save_btn)
        col.addWidget(bar)
        body = QHBoxLayout()
        body.setSpacing(12)
        body.addWidget(self._build_list(), 1)
        area, self.column = K.settings_column()
        self._build_result()
        self._build_save()
        self.column.addStretch(1)
        body.addWidget(area)
        col.addLayout(body, 1)
        self._refresh()

    # ------------------------------------------------------------------
    def _build_list(self):
        card = C.Card("Files")
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        head = self.table.horizontalHeader()
        head.setSectionResizeMode(0, QHeaderView.Stretch)
        for i in range(1, len(COLUMNS) - 1):
            head.setSectionResizeMode(i, QHeaderView.ResizeToContents)
        head.setSectionResizeMode(len(COLUMNS) - 1, QHeaderView.Stretch)
        self.table.setStyleSheet(
            f"QTableWidget {{ background: {T.CARD_BG}; color: {T.TEXT}; gridline-color: "
            f"{T.CARD_BORDER}; border: 1px solid {T.CARD_BORDER}; font-size: {T.FS}px; "
            f"selection-background-color: {T.ACCENT_ROW}; selection-color: {T.TEXT}; }}"
            f"QHeaderView::section {{ background: {T.PAGE_BG}; color: {T.TEXT}; border: none; "
            f"border-bottom: 1px solid {T.CARD_BORDER}; padding: 4px 8px; font-weight: 600; }}")
        card.body.addWidget(self.table, 1)
        self.remove_btn = K.danger(C.ghost_button("Remove", self.remove_picked,
                                                  "Take the picked files out of the list "
                                                  "(the files themselves stay)"))
        card.body.addLayout(K.row(self.remove_btn))
        self.empty = K.note("Add netCDF files to join along time: one per year or per month, "
                            "say. They are put in time order; a step in more than one file is "
                            "kept once; missing steps are named; a file that doesn't fit is "
                            "left out, with the reason.")
        card.body.addWidget(self.empty)
        return card

    def _build_result(self):
        card = self.result_card = C.Card("Result")
        self.column.addWidget(card)
        self.result_text = K.note()
        card.body.addWidget(self.result_text)

    def _build_save(self):
        card = self.save_card = C.Card("Save")
        self.column.addWidget(card)
        self.compress = Switch(True, "zlib compression (netCDF-4): a smaller file, the same "
                                     "values")
        line = QHBoxLayout()
        line.setSpacing(8)
        line.addWidget(self.compress)
        line.addWidget(C.label("Compress", ST.LABEL_SMALL))
        line.addStretch(1)
        card.body.addLayout(line)
        self.size_note = K.note()
        card.body.addWidget(self.size_note)

    # ------------------------------------------------------------------
    def choose(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Files to join", K._folder(),
                                                OPEN_FILTER)
        if paths:
            K._remember(paths[0])
            self.add(paths)

    def add(self, paths):
        known = {os.path.abspath(p.path) for p in self.parts}
        new = [p for p in paths if os.path.abspath(p) not in known]
        self.parts += S.inspect(new)
        self._refresh()

    def clear(self):
        self.parts = []
        self._refresh()

    def remove_picked(self):
        rows = sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True)
        shown = self._shown_order()
        gone = {os.path.abspath(shown[r].path) for r in rows if r < len(shown)}
        self.parts = [p for p in self.parts if os.path.abspath(p.path) not in gone]
        self._refresh()

    def _shown_order(self) -> List[S.Part]:
        if self.result is None:
            return list(self.parts)
        return list(self.result.parts) + list(self.result.left_out)

    def _refresh(self):
        has = bool(self.parts)
        self.result = S.check(self.parts) if has else None
        self.empty.setVisible(not has)
        self.table.setVisible(has)
        for w in (self.result_card, self.save_card, self.remove_btn, self.clear_btn):
            w.setVisible(has)
        n = len(self.parts)
        self.file.setText(f"{n} file{'s' if n != 1 else ''}" if has else "No files yet")
        self.table.setRowCount(0)
        if not has:
            self.save_btn.setEnabled(False)
            return
        res = self.result
        joined = {id(p) for p in res.parts}
        for p in self._shown_order():
            r = self.table.rowCount()
            self.table.insertRow(r)
            ok = id(p) in joined
            cells = (os.path.basename(p.path), p.first, p.last,
                     str(p.steps) if p.steps else "", "joined" if ok else p.problem)
            for c, text in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                if not ok:
                    item.setForeground(QColor(T.DANGER if c == len(cells) - 1 else
                                              T.TEXT_MUTED))
                if c in (1, 2, 3):
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.table.setItem(r, c, item)
        words = []
        if res.problem:
            words.append(f"<span style='color:{T.DANGER}'>{H.escape(res.problem)}</span>")
        else:
            words.append(f"<b>{len(res.parts)} files, {res.steps:,} steps</b>, from "
                         f"{H.escape(res.first)} to {H.escape(res.last)}")
            words.append("Variables: " + H.escape(", ".join(res.variables)))
            if res.repeats:
                words.append(f"{res.repeats} step{'s are' if res.repeats != 1 else ' is'} in "
                             "more than one file: kept once (from the first file).")
            if res.gaps:
                shown = ", ".join(res.gaps[:GAPS_SHOWN])
                more = len(res.gaps) - GAPS_SHOWN
                words.append(f"<span style='color:{T.WARNING}'>Missing: "
                             f"{H.escape(shown)}{f' and {more} more' if more > 0 else ''}"
                             "</span>")
            else:
                words.append("No steps missing between the files.")
        if res.left_out:
            words.append(f"{len(res.left_out)} left out (the reason is beside each).")
        self.result_text.setText("<br>".join(words))
        self.save_btn.setEnabled(bool(res.parts) and not res.problem)
        dask = S.has_dask()
        note = f"About <b>{human_bytes(res.bytes)}</b> of data"
        note += ", less with compression." if self.compress.isChecked() else "."
        if not dask:
            note += (f" Joined in memory (at most {human_bytes(S.JOIN_MEMORY_MAX)}): "
                     "conda install dask to join bigger files a piece at a time.")
        self.size_note.setText(note)

    def save_as(self):
        if not self.result or not self.result.parts:
            return
        first = self.result.parts[0].path
        path = K.save_file(self, "Save the joined file as", first, ("netCDF (*.nc)",),
                           suffix="_joined")
        if not path:
            return
        if any(K.same_file(path, p.path) for p in self.parts):
            K.say(self, "Save as a new file: the files joined are kept as they are", 8000)
            return
        try:
            res = S.join(self.parts, path, self.compress.isChecked())
        except Exception as exc:                # noqa: BLE001
            K.say(self, f"Couldn't join: {exc}", 9000)
            return
        show_toast(self, f"Saved {os.path.basename(path)}")
        K.say(self, f"Saved {os.path.basename(path)}: {len(res.parts)} files, {res.steps:,} "
                    f"steps ({human_bytes(os.path.getsize(path))})", 9000)
