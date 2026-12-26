"""
inspector.py

The panel beside the preview: the colors of the part picked in the preview
(each with its swatch, its hex code, and a way back for a color set on its
own), and every base color of the theme. A swatch opens the color picker all
the tools share; the box beside it takes a hex code or a color name.
"""
from __future__ import annotations

from typing import Dict, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QSizePolicy, QLabel, QLineEdit, QPushButton,
    QScrollArea, QToolButton, QVBoxLayout, QWidget,
)

from esdtools.core import color_math as cm
from esdtools.core import theme_spec as ts
from esdtools.tools.theme_builder.doc import ThemeDoc
from esdtools.tools.theme_builder.roles import ROLES, TOKEN_BASE, shared_note


class Swatch(QPushButton):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(30, 22)
        self.setCursor(Qt.PointingHandCursor)
        self.color = "#000000"

    def set_color(self, color: str):
        self.color = color
        edge = cm.mix(color, "#000000" if cm.is_light(color) else "#FFFFFF", 0.35)
        self.setStyleSheet(f"QPushButton {{ background: {color}; border: 1px solid {edge}; "
                           "border-radius: 5px; }")


class ColorRow(QWidget):
    """One color: its name, (for a color set on its own) a button to put it
    back, its swatch, and a box for a hex code or a color name."""

    #: (token or base key, color, "token" or "base")
    edited = Signal(str, str, str)
    chooseRequested = Signal(str, str)      # (token or base key, kind)
    resetRequested = Signal(str)

    HEX_W = 116

    def __init__(self, key: str, label: str, kind: str, tip: str = "", parent=None):
        super().__init__(parent)
        self.key, self.kind = key, kind
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.label = QLabel(label)
        self.label.setObjectName("FieldLabel")
        self.label.setToolTip(tip)
        # A long name wraps rather than widening the panel.
        self.label.setWordWrap(True)
        self.label.setMinimumWidth(0)
        self.label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        row.addWidget(self.label, 1)
        # Put back sits left of the swatch; its place is kept when hidden, so
        # the swatches and codes stay lined up.
        self.reset = QToolButton()
        self.reset.setText("↺")
        self.reset.setObjectName("Flat")
        self.reset.setToolTip("Back to the color worked out from the base colors")
        self.reset.clicked.connect(lambda: self.resetRequested.emit(self.key))
        self.reset.setFixedSize(22, 22)
        policy = self.reset.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.reset.setSizePolicy(policy)
        row.addWidget(self.reset)
        self.swatch = Swatch()
        self.swatch.setToolTip("Choose a color")
        self.swatch.clicked.connect(lambda: self.chooseRequested.emit(self.key, self.kind))
        row.addWidget(self.swatch)
        self.hex = QLineEdit()
        self.hex.setFixedWidth(self.HEX_W)
        self.hex.setFixedHeight(24)
        self.hex.setToolTip("A hex code (#3D5A80) or a color name Matplotlib knows: teal, "
                            "tab:blue, xkcd:ultramarine, 'light red'. Enter to use it.")
        self.hex.editingFinished.connect(self._typed)
        try:
            from PySide6.QtWidgets import QCompleter

            from esdtools.ui import colors as cl
            completer = QCompleter(cl.color_names(), self.hex)
            completer.setCaseSensitivity(Qt.CaseInsensitive)
            completer.setFilterMode(Qt.MatchContains)
            completer.setMaxVisibleItems(12)
            completer.activated.connect(lambda _t: self._typed())
            self.hex.setCompleter(completer)
        except Exception:                      # noqa: BLE001 - typing still works
            pass
        row.addWidget(self.hex)

    def show_color(self, color: str, overridden: bool = False):
        self.swatch.set_color(color)
        if not self.hex.hasFocus():
            self.hex.setText(color)
        self.reset.setVisible(overridden)

    def _typed(self):
        hit = read_color(self.hex.text())
        if hit is None:
            self.hex.setText(self.swatch.color)
            self.hex.setToolTip("Not a color: type #RRGGBB or a name like teal")
            return
        self.hex.setText(hit)                  # the name becomes its hex code
        if hit != self.swatch.color:
            self.edited.emit(self.key, hit, self.kind)


def read_color(text: str) -> Optional[str]:
    """'#RRGGBB' for a hex code or any color name Matplotlib knows, or None."""
    text = (text or "").strip()
    if not text:
        return None
    try:
        from esdtools.ui import colors as cl
        hit = cl.parse_color(text)
        if hit is not None:
            return cm.norm_hex(hit[0])
    except Exception:                          # noqa: BLE001 - no matplotlib: hex only
        pass
    if not text.startswith("#"):
        text = "#" + text
    return cm.norm_hex(text) if cm.is_hex(text) else None


class Inspector(QWidget):
    """`changed()`: the theme changed (the window redraws the preview)."""

    changed = Signal()

    def __init__(self, doc: ThemeDoc, parent=None):
        super().__init__(parent)
        self.doc = doc
        self.role = ""
        self._role_rows: List[ColorRow] = []
        self._base_rows: Dict[str, ColorRow] = {}
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("PageBody")
        self.col = QVBoxLayout(body)
        self.col.setContentsMargins(0, 0, 6, 0)
        self.col.setSpacing(10)

        # The picked part.
        card, lay = self._card()
        self.role_title = QLabel("Click anything in the preview")
        self.role_title.setObjectName("SectionTitle")
        self.role_title.setWordWrap(True)
        lay.addWidget(self.role_title)
        self.role_note = QLabel("Its colors show up here: background, border, text, and "
                                "how it looks when hovered or picked.")
        self.role_note.setObjectName("Muted")
        self.role_note.setWordWrap(True)
        lay.addWidget(self.role_note)
        self.role_box = QVBoxLayout()
        self.role_box.setSpacing(6)
        lay.addLayout(self.role_box)
        self.shared = QLabel("")
        self.shared.setObjectName("Muted")
        self.shared.setWordWrap(True)
        lay.addWidget(self.shared)
        self.col.addWidget(card)

        # Base colors.
        card, lay = self._card()
        head_row = QHBoxLayout()
        head = QLabel("Base colors")
        head.setObjectName("SectionTitle")
        head.setToolTip("Everything else is worked out from these")
        head_row.addWidget(head)
        head_row.addStretch()
        self.reset_all = QPushButton("↺  Put back all")
        self.reset_all.setObjectName("Ghost")
        self.reset_all.setFixedHeight(26)
        self.reset_all.setToolTip("Put back every color set on its own (this version)")
        self.reset_all.clicked.connect(self._reset_all)
        head_row.addWidget(self.reset_all)
        lay.addLayout(head_row)
        for key, label, tip in ts.BASE_KEYS:
            row = ColorRow(key, label, "base", tip)
            self._wire(row)
            lay.addWidget(row)
            # The rows spread out to fill the panel's height (at least 4 px apart).
            lay.addStretch(1)
            self._base_rows[key] = row
        self.col.addWidget(card, 1)
        scroll.setWidget(body)
        outer.addWidget(scroll)
        self.refresh()

    @staticmethod
    def _card():
        card = QFrame()
        card.setObjectName("Card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(4)
        return card, lay

    def _wire(self, row: ColorRow):
        row.edited.connect(self._edited)
        row.chooseRequested.connect(self.choose)
        row.resetRequested.connect(self._reset)

    # -- showing ------------------------------------------------------------------
    def show_role(self, role: str):
        self.role = role
        for row in self._role_rows:
            self.role_box.removeWidget(row)
            row.deleteLater()
        self._role_rows = []
        name, what, colors = ROLES.get(role, ("", "", []))
        self.role_title.setText(name or "Click anything in the preview")
        self.role_note.setText(what)
        for label, token in colors:
            row = ColorRow(token, label, "token", token)
            self._wire(row)
            self.role_box.addWidget(row)
            self._role_rows.append(row)
        self.refresh()

    def refresh(self):
        tokens = self.doc.tokens()
        spec = self.doc.spec()
        overrides = spec.get("overrides") or {}
        for row in self._role_rows:
            row.show_color(tokens.get(row.key, "#000000"), row.key in overrides)
        for key, row in self._base_rows.items():
            row.show_color(spec[key])
        notes = [shared_note(r.key) for r in self._role_rows if TOKEN_BASE.get(r.key)]
        self.shared.setText("Colors marked by a base color change everything worked out "
                            "from it (see Base colors below)." if notes else
                            ("Colors here are set on their own; ↺ puts one back."
                             if self._role_rows else ""))
        self.reset_all.setEnabled(bool(overrides))

    # -- changing ---------------------------------------------------------------------
    def _current(self, key: str, kind: str) -> str:
        return self.doc.spec()[key] if kind == "base" else self.doc.color(key)

    def _apply(self, key: str, color: str, kind: str):
        if kind == "base":
            self.doc.set_base(key, color)
        else:
            self.doc.set_token(key, color)

    def _edited(self, key: str, color: str, kind: str):
        self._apply(key, color, kind)
        self.refresh()
        self.changed.emit()

    def _reset(self, token: str):
        self.doc.reset_token(token)
        self.refresh()
        self.changed.emit()

    def _reset_all(self):
        self.doc.reset_all_overrides()
        self.refresh()
        self.changed.emit()

    def choose(self, key: str, kind: str):
        """The color picker every tool uses: families of shades, a hex code
        or a color name."""
        from esdtools.ui.color_picker import ColorPickerDialog
        name = ts.BASE_NAMES.get(key) or next(
            (label for r in self._role_rows if r.key == key for label in [r.label.text()]), key)
        chosen = ColorPickerDialog.get_color(self._current(key, kind), f"Choose a color: {name}",
                                             self, allow_none=False)   # (a theme's colors show)
        if chosen and cm.is_hex(chosen):
            self._edited(key, cm.norm_hex(chosen), kind)
