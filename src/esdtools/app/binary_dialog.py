"""
binary_dialog.py

"Describe binary file…": a raw binary file (4-byte floats, no header) says
nothing about its grid, so it is described once, here, as a GrADS descriptor
(.ctl) saved beside it. The descriptor then opens the data like any file
(core/readers.py), now and next time, and in exported scripts.

Nothing is written without asking: Save asks where the .ctl goes (beside the
data, by default).

Borrowed: the GrADS descriptor format (http://cola.gmu.edu/grads/gadoc/descriptorfile.html).
"""
from __future__ import annotations

import os
from typing import Optional

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
    QFormLayout, QHBoxLayout, QLabel, QLineEdit, QSpinBox, QVBoxLayout,
)

from esdtools.core import readers

MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
STEP_UNITS = {"months": "mo", "days": "dy", "hours": "hr", "years": "yr", "minutes": "mn"}


def grads_date(text: str) -> str:
    """"2000-01-15" or "2000-01-15 06:00" as GrADS writes it: "06Z15JAN2000"."""
    text = text.strip().replace("T", " ")
    day, _, clock = text.partition(" ")
    y, m, d = (day.split("-") + ["1", "1"])[:3]
    hh = (clock.split(":")[0] if clock else "0") or "0"
    return f"{int(hh):02d}Z{int(d):02d}{MONTHS[int(m) - 1]}{int(y):04d}"


class BinaryDialog(QDialog):
    """Describe a raw binary file; Save writes its .ctl (see the module)."""

    def __init__(self, path: str, parent=None):
        super().__init__(parent)
        self.path = path
        self.ctl_path: Optional[str] = None
        self.setWindowTitle("Describe binary file")
        col = QVBoxLayout(self)
        intro = QLabel(
            f"<b>{os.path.basename(path)}</b> is raw binary: say how its numbers are laid "
            "out (4-byte floats, one map after another: longitude fastest, then latitude, "
            "level, time). This is saved beside it as a GrADS descriptor (.ctl), which "
            "opens it from now on.")
        intro.setWordWrap(True)
        col.addWidget(intro)
        form = QFormLayout()
        self.var = QLineEdit("data")
        form.addRow("Variable name", self.var)
        self.nx, self.ny = self._count(360), self._count(180)
        form.addRow("Columns (longitudes)", self.nx)
        form.addRow("Rows (latitudes)", self.ny)
        self.lon0, self.dlon = self._num(0.5, -360, 360), self._num(1.0, -360, 360)
        form.addRow("First longitude, step", self._pair(self.lon0, self.dlon))
        self.lat0, self.dlat = self._num(-89.5, -90, 90), self._num(1.0, -180, 180)
        form.addRow("First latitude, step", self._pair(self.lat0, self.dlat))
        self.nz = self._count(1)
        self.levels = QLineEdit("")
        self.levels.setPlaceholderText("e.g. 10, 50, 100 (one per level)")
        form.addRow("Levels", self._pair(self.nz, self.levels))
        self.nt = self._count(1)
        self.start = QLineEdit("2000-01-01")
        self.step = self._count(1)
        self.unit = QComboBox()
        self.unit.addItems(list(STEP_UNITS))
        times = QHBoxLayout()
        for w in (self.nt, QLabel("from"), self.start, QLabel("every"), self.step, self.unit):
            times.addWidget(w)
        form.addRow("Times", times)
        self.undef = QLineEdit("-9.99e8")
        form.addRow("Missing value", self.undef)
        self.big = QComboBox()
        self.big.addItems(["Little-endian (most PCs and Macs)", "Big-endian"])
        form.addRow("Byte order", self.big)
        self.seq = QCheckBox("Fortran records (4-byte markers around each map)")
        form.addRow("", self.seq)
        col.addLayout(form)
        self.check = QLabel("")
        self.check.setWordWrap(True)
        col.addWidget(self.check)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        col.addWidget(buttons)
        for w in (self.nx, self.ny, self.nz, self.nt):
            w.valueChanged.connect(self._check_size)
        self.seq.toggled.connect(self._check_size)
        self._check_size()

    @staticmethod
    def _count(value: int) -> QSpinBox:
        box = QSpinBox()
        box.setRange(1, 10_000_000)
        box.setValue(value)
        return box

    @staticmethod
    def _num(value: float, lo: float, hi: float) -> QDoubleSpinBox:
        box = QDoubleSpinBox()
        box.setDecimals(4)
        box.setRange(lo, hi)
        box.setValue(value)
        return box

    @staticmethod
    def _pair(a, b) -> QHBoxLayout:
        row = QHBoxLayout()
        row.addWidget(a)
        row.addWidget(b)
        return row

    def expected_values(self) -> int:
        per_map = self.nx.value() * self.ny.value() + (2 if self.seq.isChecked() else 0)
        return per_map * self.nz.value() * self.nt.value()

    def _check_size(self, *_):
        try:
            have = os.path.getsize(self.path) // 4
        except OSError:
            have = 0
        want = self.expected_values()
        ok = have == want
        self.check.setText(
            f"The file holds {have:,} numbers; this describes {want:,}."
            + ("" if ok else "  They should be the same: check the counts."))

    def ctl(self) -> str:
        levels = [float(v) for v in self.levels.text().replace(",", " ").split()]
        return readers.ctl_text(
            self.path, self.var.text().strip() or "data", self.nx.value(), self.ny.value(),
            self.lon0.value(), self.dlon.value(), self.lat0.value(), self.dlat.value(),
            nt=self.nt.value(), start=grads_date(self.start.text()),
            step=f"{self.step.value()}{STEP_UNITS[self.unit.currentText()]}",
            nz=self.nz.value(), levels=levels, undef=float(self.undef.text()),
            big_endian=self.big.currentIndex() == 1, sequential=self.seq.isChecked())

    def _save(self):
        try:
            text = self.ctl()
        except (ValueError, IndexError) as exc:
            self.check.setText(f"Something isn't a number or a date: {exc}")
            return
        default = os.path.splitext(self.path)[0] + ".ctl"
        where, _ = QFileDialog.getSaveFileName(self, "Save the descriptor", default,
                                               "GrADS descriptor (*.ctl)")
        if not where:
            return
        if os.path.dirname(os.path.abspath(where)) != os.path.dirname(os.path.abspath(self.path)):
            # (DSET ^name: the data file is found beside the descriptor)
            text = text.replace(f"DSET ^{os.path.basename(self.path)}",
                                f"DSET {os.path.abspath(self.path)}", 1)
        with open(where, "w", encoding="utf-8") as fh:
            fh.write(text)
        self.ctl_path = where
        self.accept()
