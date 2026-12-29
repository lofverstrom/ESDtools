"""
copy_style_dialog.py

The Plot page's "Copy style to…" (a layer's right-click, in the deck or on
its line under the map): give other layers this one's look, box by box
(Colormap, Levels & range, Colorbar ...). The copying is
tools/plotter/layer_changes.copy_style; Undo puts it back.

    CopyStyleDialog(source, layers, kinds, parent)
        .chosen()  -> ([layer indexes], [boxes]) once Copy is pressed

Laid out as Load Data's "Copy pre-processing…" (copy_steps_dialog.py).
"""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

from PySide6.QtWidgets import QCheckBox, QDialog, QGridLayout, QHBoxLayout, QLabel, QVBoxLayout

from esdtools.core import data_model as dm
from esdtools.tools.plotter import layer_changes as lc
from esdtools.ui import theme as T
from esdtools.ui.widgets import DangerButton, PrimaryButton

#: How a kind of layer is named here.
KIND_WORDS = {"filled": "Filled contour", "gridded": "Gridded", "contour": "Contour lines",
              "vector": "Vectors", "line": "Line plot"}
#: Kinds that share every box (a filled and a gridded layer).
FAMILIES = ({"filled", "gridded"},)


def _muted(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("Muted")
    label.setWordWrap(True)
    return label


def _heading(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("FieldLabel")
    return label


def same_family(a: str, b: str) -> bool:
    return a == b or any(a in f and b in f for f in FAMILIES)


class CopyStyleDialog(QDialog):
    """Pick the layers to copy to, and which boxes (see the module)."""

    def __init__(self, source: int, layers: Sequence[dm.LayerSpec], kinds: Sequence[str],
                 parent=None):
        super().__init__(parent)
        self.source = source
        self.layers = list(layers)
        self.kinds = list(kinds)
        self._chosen: Optional[Tuple[List[int], List[str]]] = None
        me, kind = self.layers[source], self.kinds[source]
        self.setWindowTitle(f"Copy {me.name}'s style")
        self.setModal(True)
        self.setMinimumWidth(480)

        col = QVBoxLayout(self)
        col.setContentsMargins(22, 18, 22, 16)
        col.setSpacing(10)
        head = QLabel(self.windowTitle())
        head.setObjectName("SectionTitle")
        col.addWidget(head)
        col.addWidget(_muted(
            f"Give other layers the look of {me.name} ({KIND_WORDS.get(kind, kind)}), box by "
            "box. Only what a layer has is copied (a contour layer has no colormap); a "
            "setting at its default here goes back to its default there. Undo puts it all "
            "back."))

        col.addWidget(_heading("To"))
        self.targets: Dict[int, QCheckBox] = {}
        for i, spec in enumerate(self.layers):
            if i == source:
                continue
            other = self.kinds[i]
            words = (f"{spec.name}  ·  {KIND_WORDS.get(other, other)}"
                     + (f"  ·  {spec.variable}" if spec.variable else ""))
            box = QCheckBox(words.replace("&", "&&"))
            box.setChecked(same_family(kind, other))
            box.toggled.connect(lambda _on: self._update())
            self.targets[i] = box
            col.addWidget(box)

        col.addWidget(_heading("What"))
        changed = lc.changed_by_card(kind, me.settings)
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(8)
        self.parts: Dict[str, QCheckBox] = {}
        for n, part in enumerate(lc.parts(kind)):
            count = len(changed.get(part, []))
            words = part.capitalize() + (f"  ({count} changed)" if count else "")
            box = QCheckBox(words.replace("&", "&&"))      # (a single & is a shortcut mark)
            box.setChecked(bool(count) and part not in lc.NOT_AT_FIRST)
            box.setToolTip(f"Its settings: {lc.names(lc.keys_of(kind, part))}"
                           if lc.keys_of(kind, part) else "")
            box.toggled.connect(lambda _on: self._update())
            self.parts[part] = box
            grid.addWidget(box, n // 2, n % 2)
        col.addLayout(grid)
        self.note = _muted("")
        self.note.setStyleSheet(f"color: {T.DANGER};")
        col.addWidget(self.note)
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
        self._update()

    # -- what is ticked -------------------------------------------------------------
    def chosen_targets(self) -> List[int]:
        return [i for i, b in self.targets.items() if b.isChecked()]

    def chosen_parts(self) -> List[str]:
        return [p for p, b in self.parts.items() if b.isChecked()]

    def _update(self) -> None:
        targets, parts = self.chosen_targets(), self.chosen_parts()
        kind = self.kinds[self.source]
        # A layer that has none of the boxes ticked: said, in red.
        empty = [self.layers[i].name for i in targets
                 if not any(lc.shared_keys(kind, self.kinds[i], p) for p in parts)]
        self.note.setText(("Nothing ticked here that " + ", ".join(empty) + " has."
                           ) if parts and empty else "")
        self.note.setVisible(bool(self.note.text()))
        if len(targets) == 1:
            words = f"Copy to {self.layers[targets[0]].name}"
        else:
            words = f"Copy to {len(targets)} layers" if targets else "Copy"
        self.copy_btn.set_words(words)
        self.copy_btn.setEnabled(bool(targets) and bool(parts))

    def _accept(self) -> None:
        targets, parts = self.chosen_targets(), self.chosen_parts()
        if not targets or not parts:
            return
        self._chosen = (targets, parts)
        self.accept()

    def chosen(self) -> Optional[Tuple[List[int], List[str]]]:
        """(the layers to copy to, the boxes) once Copy was pressed."""
        return self._chosen
