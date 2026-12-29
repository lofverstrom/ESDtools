"""
region_picker.py

Choose standard regions (core/ref_regions.py: the AR6 reference regions,
the CMIP7 domains): a box to type them in ("MED, WCE, NEU"; or their names
written out, "Northwestern North America"; or a continent or an ocean,
"Europe", for all of its regions), and Choose ▾, a menu of every one by name
(AR6 land, AR6 ocean, CMIP7, and by continent or ocean), ticked to add or
take away. Under them, their names, or what couldn't be read.

    picker = RegionPicker()
    picker.changed.connect(lambda keys: ...)      # ["ar6:MED", "ar6:WCE"]
    picker.set_keys(["ar6:MED"])                  # (shown without a signal)
"""
from __future__ import annotations

from typing import List, Sequence

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QMenu, QVBoxLayout, QWidget


class RegionPicker(QWidget):
    changed = Signal(list)

    def __init__(self, parent=None, placeholder: str = "MED, WCE, NEU"):
        super().__init__(parent)
        from esdtools.ui import studio as studio_ui
        S = studio_ui.studio()
        self.C, self.T = C, T = S.C, S.T
        self._keys: List[str] = []
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(4)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(placeholder)
        self.edit.setFixedHeight(getattr(T, "UI_CTRL_H", 30))
        self.edit.setStyleSheet(T.EDIT)
        self.edit.setToolTip("The regions apart by commas: their acronyms (MED, WCE) or "
                             "names (Mediterranean, Northwestern North America); a "
                             "continent or an ocean for all of its regions (Europe, "
                             "Pacific Ocean); nh, 30S-90S for the CMIP7 domains")
        self.edit.setMinimumWidth(90)
        self.edit.editingFinished.connect(self._typed)
        row.addWidget(self.edit, 1)
        self.choose = C.ghost_button("Choose  ▾", None, "Every region by its name: tick to "
                                     "add, untick to take away", height=30, pad_x=10)
        self.choose.setStyleSheet(self.choose.styleSheet()
                                  + "QPushButton::menu-indicator { image: none; width: 0; }")
        self.menu = QMenu(self.choose)
        self.menu.aboutToShow.connect(self._fill_menu)
        self.choose.setMenu(self.menu)
        row.addWidget(self.choose)
        col.addLayout(row)
        self.note = C.label("", T.LABEL_SMALL, wrap=True)
        col.addWidget(self.note)
        self._show()

    # -- the keys ---------------------------------------------------------------------
    def keys(self) -> List[str]:
        return list(self._keys)

    def set_keys(self, keys: Sequence[str]) -> None:
        from esdtools.core import ref_regions as RR
        new = [r.key for r in (RR.find(k) for k in keys or ()) if r is not None]
        if new == self._keys and self.note.text():
            return                          # (what it shows, and any word it said, stay)
        self._keys = new
        self._show()

    def _show(self, bad: Sequence[str] = ()) -> None:
        from esdtools.core import ref_regions as RR
        rs = [RR.find(k) for k in self._keys]
        if not self.edit.hasFocus():
            self.edit.setText(", ".join(r.acronym for r in rs if r is not None))
        words = "; ".join(r.words for r in rs if r is not None)
        if bad:
            words = (words + ". " if words else "") + "Not a region: " + ", ".join(bad)
        self.note.setText(words or "None chosen yet.")

    def _typed(self) -> None:
        from esdtools.core import ref_regions as RR
        keys, bad = [], []
        for part in self.edit.text().replace(";", ",").split(","):
            part = part.strip()
            if not part:
                continue
            found = RR.resolve(part)           # (a continent or an ocean: its regions)
            if not found:
                bad.append(part)
            for r in found:
                if r.key not in keys:
                    keys.append(r.key)
        changed = keys != self._keys
        self._keys = keys
        if not bad:
            self.edit.setText(", ".join(RR.find(k).acronym for k in keys))
        self._show(bad)
        if changed:
            self.changed.emit(self.keys())

    def _fill_menu(self) -> None:
        from esdtools.core import ref_regions as RR
        self.menu.clear()
        groups = (("AR6 land regions", [r for r in RR.ar6() if r.land]),
                  ("AR6 ocean regions", [r for r in RR.ar6() if r.ocean and not r.land]),
                  ("CMIP7 domains", list(RR.cmip7())))
        for title, regions in groups:
            sub = self.menu.addMenu(title)
            for r in regions:
                act = sub.addAction(f"{r.acronym}  ·  {r.name}")
                act.setCheckable(True)
                act.setChecked(r.key in self._keys)
                act.triggered.connect(lambda on, k=r.key: self._toggle(k, on))
        by = self.menu.addMenu("By continent or ocean")
        for title, regions in RR.groups():
            sub = by.addMenu(title)
            every_on = all(r.key in self._keys for r in regions)
            act = sub.addAction(f"All of {title} ({len(regions)})")
            act.setCheckable(True)
            act.setChecked(every_on)
            act.triggered.connect(lambda on, rs=regions: self._toggle_many(
                [r.key for r in rs], on))
            sub.addSeparator()
            for r in regions:
                act = sub.addAction(f"{r.acronym}  ·  {r.name}")
                act.setCheckable(True)
                act.setChecked(r.key in self._keys)
                act.triggered.connect(lambda on, k=r.key: self._toggle(k, on))
        self.menu.addSeparator()
        clear = self.menu.addAction("None")
        clear.setEnabled(bool(self._keys))
        clear.triggered.connect(lambda _on=False: self._set_and_say([]))

    def _toggle(self, key: str, on: bool) -> None:
        keys = [k for k in self._keys if k != key]
        if on:
            keys.append(key)
        self._set_and_say(keys)

    def _toggle_many(self, keys: Sequence[str], on: bool) -> None:
        out = [k for k in self._keys if k not in keys]
        if on:
            out += list(keys)
        self._set_and_say(out)

    def _set_and_say(self, keys: List[str]) -> None:
        self._keys = list(keys)
        self._show()
        self.changed.emit(self.keys())
