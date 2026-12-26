"""
copy_steps_dialog.py

Load Data's "Copy pre-processing…": take another layer's Pre-process steps
(units, masks, averages, anomaly ...) for this one. The steps and the
cautions come from core/copy_steps.py.

    CopyStepsDialog(target, layers, units, parent)
        .chosen()  -> (source index, [step keys]) once Copy is pressed

The window lists the other layers that have pre-processing; for the one
picked, a tick box per step it has, with what the step does and, when it
may not suit this layer (another variable, another file), why in red. The
steps with a caution start unticked.
"""
from __future__ import annotations

from typing import Callable, Dict, List, Optional, Sequence, Tuple

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QVBoxLayout, QWidget,
)

from esdtools.core import copy_steps as CS
from esdtools.core import data_model as dm
from esdtools.ui import theme as T
from esdtools.ui.widgets import DangerButton, PrimaryButton


def _muted(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("Muted")
    label.setWordWrap(True)
    return label


def sources(target: int, layers: Sequence[dm.LayerSpec]) -> List[int]:
    """The layers this one can copy from: every other layer with at least one
    pre-processing step."""
    return [i for i, spec in enumerate(layers) if i != target and CS.copyable(spec)]


class CopyStepsDialog(QDialog):
    """Pick a layer and which of its steps to copy (see the module)."""

    def __init__(self, target: int, layers: Sequence[dm.LayerSpec],
                 units: Optional[Callable[[dm.LayerSpec], str]] = None, parent=None):
        super().__init__(parent)
        self.target = target
        self.layers = list(layers)
        self.units = units or (lambda _spec: "")
        self._chosen: Optional[Tuple[int, List[str]]] = None
        self.boxes: Dict[str, QCheckBox] = {}
        me = self.layers[target]
        self.setWindowTitle(f"Copy pre-processing to {me.name}")
        self.setModal(True)
        self.setMinimumWidth(560)

        col = QVBoxLayout(self)
        col.setContentsMargins(22, 18, 22, 16)
        col.setSpacing(10)
        head = QLabel(self.windowTitle())
        head.setObjectName("SectionTitle")
        col.addWidget(head)
        col.addWidget(_muted(
            f"Take another layer's Pre-process steps for {me.name} "
            f"({me.variable or 'no variable yet'}). Each step is copied whole and replaces "
            "the same step here; the steps left unticked stay as they are. A step that may "
            "not suit this variable or file says why, and starts unticked."))

        row = QHBoxLayout()
        row.setSpacing(10)
        label = QLabel("Copy from")
        label.setObjectName("FieldLabel")
        row.addWidget(label)
        self.source_combo = QComboBox()
        self.source_combo.setFixedHeight(T.CTRL_H)
        for i in sources(target, self.layers):
            spec = self.layers[i]
            self.source_combo.addItem(f"{spec.name}  ·  {spec.summary()}", i)
        self.source_combo.currentIndexChanged.connect(lambda _i: self._fill())
        row.addWidget(self.source_combo, 1)
        col.addLayout(row)

        self.steps_box = QWidget()
        self.steps_col = QVBoxLayout(self.steps_box)
        self.steps_col.setContentsMargins(0, 4, 0, 4)
        self.steps_col.setSpacing(8)
        col.addWidget(self.steps_box)
        self.none_note = _muted("No other layer has any pre-processing to copy yet.")
        col.addWidget(self.none_note)
        col.addStretch(1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = DangerButton("Cancel")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        self.copy_btn = PrimaryButton("Copy", lead="", trail="")
        self.copy_btn.clicked.connect(self._accept)
        buttons.addWidget(self.copy_btn)
        col.addLayout(buttons)
        self._fill()

    # -- the steps of the layer picked --------------------------------------------------
    def source(self) -> Optional[int]:
        i = self.source_combo.currentData()
        return i if isinstance(i, int) else None

    def _fill(self) -> None:
        while self.steps_col.count():
            item = self.steps_col.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self.boxes = {}
        i = self.source()
        self.none_note.setVisible(i is None)
        self.copy_btn.setEnabled(i is not None)
        if i is None:
            return
        src, dst = self.layers[i], self.layers[self.target]
        src_units, dst_units = self.units(src), self.units(dst)
        for step in CS.copyable(src):
            why = CS.caution(step, src, dst, src_units, dst_units)
            box = QCheckBox(f"{step.title}:  {CS.describe(step, src)}")
            box.setChecked(not why)
            box.setToolTip(step.description)
            box.toggled.connect(lambda _on: self._update_copy())
            self.boxes[step.key] = box
            self.steps_col.addWidget(box)
            if why:
                note = QLabel("⚠  " + why)
                note.setWordWrap(True)
                note.setStyleSheet(f"color: {T.DANGER}; margin-left: 26px;")
                self.steps_col.addWidget(note)
        self._update_copy()

    def _update_copy(self) -> None:
        self.copy_btn.setEnabled(any(b.isChecked() for b in self.boxes.values()))

    def _accept(self) -> None:
        i = self.source()
        keys = [k for k, b in self.boxes.items() if b.isChecked()]
        if i is None or not keys:
            return
        self._chosen = (i, keys)
        self.accept()

    def chosen(self) -> Optional[Tuple[int, List[str]]]:
        """(the layer copied from, the steps) once Copy was pressed."""
        return self._chosen
