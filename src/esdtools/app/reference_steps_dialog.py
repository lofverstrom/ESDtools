"""
reference_steps_dialog.py

Pre-process > Anomaly > Subtract a field > "Its own steps…": the field to
subtract pre-processed as a layer is (its units, scale and offset, masks,
region, a time mean ...), on the Pre-process page itself, in a window of its
own.

    ReferenceStepsDialog(store, ref_spec, layer_name, parent)
        .steps()  -> the field's steps (a layer's processing) once Done is
                     pressed, None otherwise

The page is the same PreprocessPage the layers use (for_reference: no layer
list, Plot buttons or Anomaly card), on a layer made for the field
(core/reference.reference_spec), so every step works on it exactly as on a
layer. Its steps are kept with the layer, as "ref_processing", and the field
is read through them before it is subtracted (render/layer_data.py,
reference_field).
"""
from __future__ import annotations

import copy
import os
from typing import Optional

from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QVBoxLayout

from esdtools.core import data_model as dm
from esdtools.ui import theme as T
from esdtools.ui.widgets import DangerButton, GhostButton, PrimaryButton


class ReferenceStepsDialog(QDialog):
    """The field to subtract's own Pre-process steps (see the module)."""

    def __init__(self, store: dm.DatasetStore, ref_spec: dm.LayerSpec, layer_name: str,
                 parent=None):
        from esdtools.app.preprocess_page import PreprocessPage
        super().__init__(parent)
        self.spec = copy.deepcopy(ref_spec)
        self._steps: Optional[dict] = None
        where = os.path.basename(self.spec.path) or "this layer's file"
        self.setWindowTitle(f"The field subtracted from {layer_name}")
        self.setModal(True)
        self.resize(980, 760)

        col = QVBoxLayout(self)
        col.setContentsMargins(12, 12, 12, 12)
        col.setSpacing(8)
        note = QLabel(f"{self.spec.variable} from {where}: set its steps as for a layer. "
                      "It is subtracted as they leave it, so its units should match "
                      f"{layer_name}'s. No anomaly of its own.")
        note.setObjectName("Muted")
        note.setWordWrap(True)
        note.setContentsMargins(6, 0, 6, 0)
        col.addWidget(note)
        self.page = PreprocessPage(store)
        self.page.for_reference(f"Steps of {self.spec.variable}")
        self.page.set_layers([self.spec], 0)
        col.addWidget(self.page, 1)

        buttons = QHBoxLayout()
        clear = DangerButton("No steps", "trash")
        clear.setToolTip("Read the field as it is again (it then takes this layer's units "
                         "step, as before)")
        clear.clicked.connect(self._clear)
        buttons.addWidget(clear)
        buttons.addStretch(1)
        cancel = GhostButton("Cancel")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        done = PrimaryButton("Done", lead="", trail="")
        done.setFixedHeight(T.BUTTON_H)
        done.clicked.connect(self._accept)
        buttons.addWidget(done)
        col.addLayout(buttons)

    def _clear(self) -> None:
        self._steps = {}
        self.accept()

    def _accept(self) -> None:
        from esdtools.core import reference as R
        self._steps = R.own_steps({"ref_processing": self.spec.processing})
        self.accept()

    def steps(self) -> Optional[dict]:
        """The field's steps once Done (or No steps) was pressed."""
        return self._steps
