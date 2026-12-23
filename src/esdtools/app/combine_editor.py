"""
combine_editor.py

Load Data for a layer made from other layers (LayerSpec.combine, a formula
of layers, core/formula.py): A - B, (A + B) / 2, A / B * 100 … of what each
layer's map shows (after its own Pre-process, at its own time step), on one
grid. In place of a LayerEditor (load_page.py) for such a layer, with the
same signals and calls the window uses.

Each layer of the plot that is read from a file gets a letter (A, B, C …)
the first time it is seen here, which it keeps whatever it is renamed to or
wherever it moves (the letters point at the layers' uids).
"""
from __future__ import annotations

import string
from typing import Callable, Dict, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from esdtools.core import data_model as dm
from esdtools.core import formula as FX
from esdtools.core import htmltext as html
from esdtools.ui import theme as T
from esdtools.ui.widgets import (
    Card, DangerButton, GhostButton, PrimaryButton, SectionTitle, SegmentedControl,
)

#: The plot types a formula of layers can be drawn as.
TYPES = {"filled": "Filled contour", "gridded": "Grid cells", "contour": "Contour lines"}
EXAMPLES = "A - B,   (A + B) / 2,   A / B * 100,   where(B > 0, A / B, nan)"


def assign_letters(spec: dm.LayerSpec, layers: List[dm.LayerSpec]) -> Dict[str, str]:
    """spec.combine["refs"], with a letter for every layer read from a file
    that hasn't one yet (in the order of the list)."""
    refs = dict(spec.combine.get("refs") or {})
    have = set(refs.values())
    free = [c for c in string.ascii_uppercase if c not in refs]
    for other in layers:
        if other is spec or other.combine or other.is_empty() or other.uid in have:
            continue
        if not free:
            break
        refs[free.pop(0)] = other.uid
        have.add(other.uid)
    spec.combine["refs"] = dict(sorted(refs.items()))
    return spec.combine["refs"]


def new_spec(layers: List[dm.LayerSpec], **values) -> dm.LayerSpec:
    """A new formula of layers: A - B when there are two layers to take."""
    spec = dm.LayerSpec(combine={"expr": "", "refs": {}}, **values)
    refs = assign_letters(spec, layers)
    spec.combine["expr"] = "A - B" if len(refs) >= 2 else ("A" if refs else "")
    return spec


class CombineEditor(QWidget):
    changed = Signal()
    goToPlot = Signal()
    addLayerRequested = Signal(str)
    removeRequested = Signal()
    timeChanged = Signal()
    syncToggled = Signal(bool)
    openStateRequested = Signal(str)
    analyseRequested = Signal()
    copyStepsRequested = Signal()
    timeAxisChanged = Signal(str)
    formulasChanged = Signal(str)

    def __init__(self, layer: dm.LayerSpec, store: dm.DatasetStore,
                 layers: Callable[[], List[dm.LayerSpec]], parent=None):
        super().__init__(parent)
        self.layer, self.store, self._layers = layer, store, layers
        self.info = None
        col = QVBoxLayout(self)
        col.setContentsMargins(16, 12, 18, 12)
        col.setSpacing(10)

        head = Card()
        hl = QHBoxLayout(head)
        hl.setContentsMargins(T.CARD_PAD, 12, 12, 12)
        self.title = QLabel(layer.name)
        self.title.setObjectName("PageTitle")
        hl.addWidget(self.title, 1)
        remove = DangerButton("Delete layer")
        remove.clicked.connect(self.removeRequested)
        hl.addWidget(remove)
        go = PrimaryButton("Go to Plot", dark=True)
        go.clicked.connect(self.goToPlot)
        hl.addWidget(go)
        col.addWidget(head)

        card = Card()
        body = QVBoxLayout(card)
        body.setContentsMargins(T.CARD_PAD, 12, T.CARD_PAD, 14)
        body.setSpacing(8)
        body.addWidget(SectionTitle("sigma", "A formula of layers"))
        intro = QLabel("This layer is worked out from other layers, as their maps show "
                       "them: each after its own Pre-process, at its own time step. "
                       "They need the same grid. Each layer has a letter:")
        intro.setWordWrap(True)
        body.addWidget(intro)
        self.legend = QLabel("")
        self.legend.setTextFormat(Qt.RichText)
        self.legend.setWordWrap(True)
        body.addWidget(self.legend)
        row = QHBoxLayout()
        row.addWidget(QLabel("Formula"), 0, Qt.AlignTop)
        from esdtools.ui.widgets import FormulaBox
        self.expr_edit = FormulaBox(str(layer.combine.get("expr") or ""))
        self.expr_edit.setPlaceholderText(EXAMPLES)
        self.expr_edit.setToolTip(
            "Letters for the layers, numbers, + - * / **, brackets and numpy's functions, "
            "plainly or the numpy way (where or np.where, sqrt or np.sqrt …); conditions "
            "with & | ~, each in brackets: " + EXAMPLES)
        self.expr_edit.edited.connect(self._on_expr)
        row.addWidget(self.expr_edit, 1)
        body.addLayout(row)
        self.status = QLabel("")
        self.status.setTextFormat(Qt.RichText)
        self.status.setWordWrap(True)
        body.addWidget(self.status)
        note = QLabel("Its time steps follow the layers it is made from (step them on the "
                      "Plot page). Hide them there to show only this one. Pre-process the "
                      "layers themselves; this one takes them as they are.")
        note.setObjectName("Muted")
        note.setWordWrap(True)
        body.addWidget(note)
        row = QHBoxLayout()
        row.addWidget(SectionTitle("palette", "Plot type"))
        self.type_seg = SegmentedControl(TYPES, spacing=6)
        self.type_seg.set_value(layer.plot_type if layer.plot_type in TYPES else "filled")
        if layer.plot_type not in TYPES:
            layer.plot_type = "filled"
        self.type_seg.changed.connect(self._on_type)
        row.addWidget(self.type_seg)
        row.addStretch()
        body.addLayout(row)
        col.addWidget(card)

        add = QHBoxLayout()
        more = GhostButton("Add a layer from a file", "plus")
        more.clicked.connect(lambda: self.addLayerRequested.emit("new"))
        add.addWidget(more)
        add.addStretch()
        col.addLayout(add)
        col.addStretch()
        # (asked for by the window as of a LayerEditor; nothing to analyse here)
        self.analyse_btn = GhostButton("Analyze", "modes")
        self.analyse_btn.setVisible(False)
        self.refresh()

    # -- the form ----------------------------------------------------------------------
    def refresh(self):
        """Letters for any new layers, and the legend and the check again."""
        refs = assign_letters(self.layer, list(self._layers()))
        by_uid = {s.uid: s for s in self._layers()}
        parts = []
        for letter, uid in refs.items():
            spec = by_uid.get(uid)
            what = (f"{html.escape(spec.name)} <span style='color:{T.TEXT_MUTED}'>"
                    f"({html.escape(spec.summary())})</span>") if spec is not None else \
                f"<span style='color:{T.TEXT_MUTED}'>(a layer since removed)</span>"
            parts.append(f"<b>{letter}</b> = {what}")
        self.legend.setText("<br>".join(parts) if parts else
                            "No layers to use yet: add layers read from files first.")
        self._check()

    def check(self) -> Optional[str]:
        refs = self.layer.combine.get("refs") or {}
        try:
            FX.check(self.expr_edit.text(), list(refs))
        except FX.FormulaError as exc:
            return str(exc)
        return None

    def _check(self):
        problem = self.check()
        if problem is None:
            self.status.setText("<span style='color:#2E7D32'>✓</span> Ready: worked out "
                                "when the plot is drawn (the units too, from the layers').")
        else:
            self.status.setText(f"<span style='color:#C62828'>{html.escape(problem)}</span>")
        return problem

    def _on_expr(self, text: str):
        if self._check() is None:
            self.layer.combine["expr"] = " ".join(text.split())
            self.changed.emit()

    def _on_type(self, key: str):
        self.layer.plot_type = key
        self.changed.emit()

    # -- what the window asks of a layer's form -------------------------------------------
    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()

    def set_title(self, name: str):
        self.title.setText(name)

    def problems(self) -> List[str]:
        problem = self.check()
        return [problem] if problem else []

    def focus_first_problem(self):
        self.expr_edit.setFocus()

    def sync_from_layer(self):
        self.type_seg.set_value(self.layer.plot_type)
        self.refresh()

    def refresh_hatch_only(self):
        pass

    def time_count(self) -> int:
        return 0

    def apply_time(self, _index: int) -> bool:
        return False

    def time_axis_changed(self):
        pass

    def variables_changed(self, select: Optional[str] = None):
        pass

    def processing_changed(self):
        pass

    def load_file(self, _path: str, wait: bool = True):
        pass

    def browse(self):
        self.addLayerRequested.emit("new")

    def _browse(self):
        self.browse()
