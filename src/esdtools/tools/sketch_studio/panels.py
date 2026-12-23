"""
panels.py

The panels around the canvas: the palette on the left (the tools, then the
shapes and arrows as pictures to click), and the inspector on the right (the
look of what is selected, or of what comes next when nothing is: one-click
styles, fill, line, text, the connector's routing and arrowheads, the
shape's own settings, its place and size, and the page).
"""
from __future__ import annotations

from typing import Callable, Dict, Optional

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractSpinBox, QComboBox, QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QSizePolicy, QSlider, QSpinBox, QToolButton, QVBoxLayout, QWidget,
)

from esdtools.tools.sketch_studio import model as M
from esdtools.tools.sketch_studio import painter as P
from esdtools.tools.sketch_studio.controller import PRESETS, Controller
from esdtools.ui import icons
from esdtools.ui import theme as T
from esdtools.ui.widgets import Card, SegmentedControl, Switch

PALETTE_W = 196
INSPECTOR_W = 308
TILE = 40
#: The labels in front of the inspector's fields. With the cards' margins this
#: leaves every row of the inspector at most about 250 px wide, so all of it fits
#: the panel (a scroll bar included) without scrolling sideways.
LABEL_W = 72


def _qss() -> str:
    return (f"QToolButton#Tile {{ background: transparent; border: 1px solid transparent; "
            f"border-radius: 8px; padding: 2px; }}"
            f"QToolButton#Tile:hover {{ background: {T.ACCENT_SOFT}; border-color: {T.CARD_BORDER}; }}"
            f"QToolButton#Tile:checked {{ background: {T.ACCENT_ROW}; border-color: {T.ACCENT}; }}"
            f"QToolButton#Tool {{ background: transparent; border: 1px solid transparent; "
            f"border-radius: 8px; padding: 4px 6px; color: {T.TEXT}; font-size: {T.FS}px; }}"
            f"QToolButton#Tool:hover {{ background: {T.ACCENT_SOFT}; }}"
            f"QToolButton#Tool:checked {{ background: {T.ACCENT}; color: {T.ON_ACCENT}; "
            f"font-weight: 600; }}"
            f"QLabel#Group {{ color: {T.TEXT_MUTED}; font-size: {T.FS_SMALL}px; "
            f"font-weight: 700; letter-spacing: 0.5px; }}")


def group_label(text: str) -> QLabel:
    lab = QLabel(text.upper())
    lab.setObjectName("Group")
    return lab


# ---------------------------------------------------------------------------
# The palette
# ---------------------------------------------------------------------------
class ToolPalette(Card):
    """`toolChosen(tool, kind)`: a tool or a kind of shape picked."""

    toolChosen = Signal(str, str)

    TOOLS = (("select", "cursor", "Select", "V"), ("connector", "connector", "Connector", "C"),
             ("line", "line", "Line", "L"), ("freeform", "pen", "Freeform", "F"),
             ("text", "text", "Text", "T"))

    def __init__(self, ctl: Controller, parent=None):
        super().__init__(parent=parent)
        self.ctl = ctl
        self.setFixedWidth(PALETTE_W)
        self.setStyleSheet(_qss())
        col = QVBoxLayout(self)
        col.setContentsMargins(10, 12, 10, 12)
        col.setSpacing(4)
        self.buttons: Dict[str, QToolButton] = {}
        col.addWidget(group_label("Tools"))
        for key, icon_name, text, keys in self.TOOLS:
            b = QToolButton()
            b.setObjectName("Tool")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            b.setIcon(icons.icon(icon_name, T.TEXT, 18, active_color=T.ON_ACCENT))
            b.setIconSize(QSize(18, 18))
            b.setText(f"  {text}")
            b.setToolTip(f"{text}  ({keys})")
            b.setFixedHeight(31)
            b.setMinimumWidth(PALETTE_W - 20)
            b.clicked.connect(lambda _c=False, k=key: self.choose(k, ""))
            if key in ("line", "freeform"):         # double-click: keep it for several
                b.installEventFilter(self)
                b.setProperty("tool", key)
            self.buttons[key] = b
            col.addWidget(b)
        col.addSpacing(10)
        col.addWidget(group_label("Shapes"))
        col.addWidget(self._grid(M.SHAPES))
        col.addSpacing(8)
        col.addWidget(group_label("Arrows"))
        col.addWidget(self._grid(M.ARROWS))
        col.addSpacing(6)
        note = QLabel("Click one, then click or drag on the page. Double-click it to keep "
                      "it for several.")
        note.setObjectName("Muted")
        note.setWordWrap(True)
        col.addWidget(note)
        col.addStretch()
        self.sync()

    def _grid(self, kinds) -> QWidget:
        holder = QWidget()
        grid = QGridLayout(holder)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(2)
        per_row = 4
        for i, kind in enumerate(kinds):
            b = QToolButton()
            b.setObjectName("Tile")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setIcon(QIcon(P.thumbnail(kind, TILE - 6)))
            b.setIconSize(QSize(TILE - 6, TILE - 6))
            b.setFixedSize(TILE, TILE)
            b.setToolTip(M.KIND_NAMES.get(kind, kind))
            b.clicked.connect(lambda _c=False, k=kind: self.choose("shape", k))
            b.installEventFilter(self)
            b.setProperty("kind", kind)
            self.buttons["shape:" + kind] = b
            grid.addWidget(b, i // per_row, i % per_row)
        return holder

    def eventFilter(self, obj, event):          # noqa: N802 - Qt's name
        from PySide6.QtCore import QEvent
        if event.type() == QEvent.MouseButtonDblClick:
            kind = obj.property("kind")
            if kind:
                self.choose("shape", str(kind), sticky=True)
                return True
            tool = obj.property("tool")
            if tool:
                self.choose(str(tool), "", sticky=True)
                return True
        return super().eventFilter(obj, event)

    def choose(self, tool: str, kind: str, sticky: bool = False):
        self.ctl.set_tool(tool, kind, sticky=sticky)
        self.sync()
        self.toolChosen.emit(tool, kind)

    def sync(self):
        """The buttons as the controller's tool is."""
        current = self.ctl.tool if self.ctl.tool != "shape" else "shape:" + self.ctl.place_kind
        for key, b in self.buttons.items():
            b.setChecked(key == current)


# ---------------------------------------------------------------------------
# Small controls
# ---------------------------------------------------------------------------
class Swatch(QPushButton):
    """A color to click: the shared shade-grid picker; "none" shows as a
    struck-through square."""

    colorPicked = Signal(str)

    def __init__(self, title: str, allow_none: bool = False, parent=None):
        super().__init__(parent)
        self._color = "#FFFFFF"
        self._title = title
        self._none = allow_none
        self.setFixedSize(46, 26)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(title)
        self.clicked.connect(self._pick)

    def set_color(self, value: str):
        self._color = value or "none"
        self.update()

    def color(self) -> str:
        return self._color

    def _pick(self):
        from esdtools.ui.color_picker import ColorPickerDialog
        got = ColorPickerDialog.get_color(self._color, self._title, self.window(),
                                          allow_none=self._none)
        if got:
            self.set_color(got)
            self.colorPicked.emit(got)

    def paintEvent(self, event):
        from PySide6.QtCore import QRectF
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor(T.ACCENT if self.underMouse() else T.FIELD_BORDER), 1))
        p.setBrush(QColor("#FFFFFF"))
        p.drawRoundedRect(r, 5, 5)
        inner = r.adjusted(4, 4, -4, -4)
        if self._color == "none":
            p.setPen(QPen(QColor(T.DANGER), 1.6))
            p.drawLine(inner.bottomLeft(), inner.topRight())
            p.setPen(QPen(QColor(T.FIELD_BORDER), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(inner, 3, 3)
        else:
            p.setPen(QPen(QColor(0, 0, 0, 40), 1))
            p.setBrush(QColor(self._color))
            p.drawRoundedRect(inner, 3, 3)


class NumberRow(QWidget):
    """Label, slider and number, on one line. `changed(value, final)`:
    final is False while the slider is still moving."""

    changed = Signal(float, bool)

    def __init__(self, text: str, lo: float, hi: float, step: float = 1.0,
                 decimals: int = 0, suffix: str = "", parent=None):
        super().__init__(parent)
        self._scale = 10 ** decimals
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.label = QLabel(text)
        self.label.setObjectName("FieldLabel")
        self.label.setFixedWidth(LABEL_W)
        row.addWidget(self.label)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setMinimumWidth(40)
        self.slider.setRange(int(round(lo * self._scale)), int(round(hi * self._scale)))
        self.slider.setSingleStep(max(1, int(round(step * self._scale))))
        self.slider.setCursor(Qt.PointingHandCursor)
        row.addWidget(self.slider, 1)
        self._int = not decimals
        self.spin = QDoubleSpinBox() if decimals else QSpinBox()
        if decimals:
            self.spin.setDecimals(decimals)
        # QSpinBox takes whole numbers only (PySide6 refuses a float).
        num = (lambda v: int(round(v))) if self._int else float
        self._num = num
        self.spin.setRange(num(lo), num(hi))
        self.spin.setSingleStep(num(step) or 1)
        self.spin.setSuffix(suffix)
        self.spin.setFixedWidth(60)
        self.spin.setFixedHeight(28)
        self.spin.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.spin.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row.addWidget(self.spin)
        self._quiet = False
        self._last: Optional[float] = None       # the value last shown or sent
        self.slider.valueChanged.connect(self._from_slider)
        self.slider.sliderReleased.connect(self._released)
        self.spin.editingFinished.connect(self._from_spin)

    def value(self) -> float:
        return float(self.spin.value())

    def _released(self):
        # A drag ends with its last value, already sent while it moved: that
        # value once more as final (an undo point), or nothing if it never moved.
        if self._last is not None:
            self._last = None
            self.changed.emit(self.value(), True)

    def set_value(self, v: float):
        self._last = None
        self._quiet = True
        self.spin.setValue(self._num(v))
        self.slider.setValue(int(round(v * self._scale)))
        self._quiet = False

    def _from_slider(self, pos: int):
        if self._quiet:
            return
        v = pos / self._scale
        self._quiet = True
        self.spin.setValue(self._num(v))
        self._quiet = False
        self._last = v
        self.changed.emit(v, not self.slider.isSliderDown())

    def _from_spin(self):
        if self._quiet:
            return
        v = self.value()
        shown = self.slider.value() / self._scale
        if abs(v - shown) < 0.5 / self._scale:
            return                                  # left without a change
        self._quiet = True
        self.slider.setValue(int(round(v * self._scale)))
        self._quiet = False
        self._last = v
        self.changed.emit(v, True)


class ToggleButton(QPushButton):
    """A small checkable button (B, I, …) in the segment look."""

    def __init__(self, text: str, tip: str = "", parent=None):
        super().__init__(text, parent)
        self.setObjectName("Segment")
        self.setProperty("pos", "single")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(32, 30)
        self.setToolTip(tip)


def field_row(text: str, *widgets, stretch: bool = True) -> QWidget:
    holder = QWidget()
    row = QHBoxLayout(holder)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(8)
    lab = QLabel(text)
    lab.setObjectName("FieldLabel")
    lab.setFixedWidth(LABEL_W)
    row.addWidget(lab)
    for w in widgets:
        row.addWidget(w)
    if stretch:
        row.addStretch()
    return holder


def stacked_row(text: str, widget: QWidget) -> QWidget:
    """A label above a control that takes the card's whole width (a row of
    segment buttons is too wide to share a line with its label)."""
    holder = QWidget()
    col = QVBoxLayout(holder)
    col.setContentsMargins(0, 0, 0, 0)
    col.setSpacing(4)
    lab = QLabel(text)
    lab.setObjectName("FieldLabel")
    col.addWidget(lab)
    col.addWidget(widget)
    return holder


def fill_width(seg: SegmentedControl) -> SegmentedControl:
    """A segmented control whose buttons share the width it is given (and can
    be narrower than their roomy default), instead of keeping their own widths
    and a gap after them."""
    lay = seg.layout()
    last = lay.itemAt(lay.count() - 1) if lay is not None and lay.count() else None
    if last is not None and last.widget() is None and last.layout() is None:
        lay.takeAt(lay.count() - 1)                  # the stretch at the end
    for b in seg._buttons.values():
        b.setMinimumWidth(min(b.minimumWidth(), 44))
        b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    seg.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    return seg


def _shrinkable(w: QWidget, minimum: int = 40) -> QWidget:
    """Takes what width there is, down to `minimum` (not its own wider idea)."""
    w.setMinimumWidth(minimum)
    w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    return w


def head_combo() -> QComboBox:
    box = QComboBox()
    box.setFixedHeight(30)
    _shrinkable(box, 120)
    box.setIconSize(QSize(56, 18))
    names = {"none": "None", "arrow": "Arrow", "open": "Open", "stealth": "Stealth",
             "circle": "Dot", "diamond": "Diamond", "bar": "Bar"}
    for key in M.HEADS:
        box.addItem(QIcon(P.head_thumbnail(key)), names[key], key)
    return box


#: The settings of each kind of shape the inspector offers:
#: (key, label, low, high, step, decimals, suffix).
PARAM_ROWS = {
    "rounded": [("corner", "Corners", 0, 60, 1, 0, "")],
    "star": [("points", "Points", 3, 16, 1, 0, ""), ("inner", "Depth", 0.1, 0.95, 0.05, 2, "")],
    "parallelogram": [("slant", "Slant", 0, 0.45, 0.01, 2, "")],
    "trapezoid": [("slant", "Slant", 0, 0.45, 0.01, 2, "")],
    "callout": [("tail_x", "Tail", 0.05, 0.8, 0.01, 2, "")],
    "arrow": [("shaft", "Shaft", 0.1, 1.0, 0.05, 2, ""), ("head", "Head", 0.1, 0.9, 0.05, 2, "")],
    "double_arrow": [("shaft", "Shaft", 0.1, 1.0, 0.05, 2, ""),
                     ("head", "Heads", 0.1, 0.45, 0.05, 2, "")],
    "chevron": [("notch", "Notch", 0, 0.9, 0.05, 2, "")],
    "notched_arrow": [("shaft", "Shaft", 0.1, 1.0, 0.05, 2, ""),
                      ("head", "Head", 0.1, 0.9, 0.05, 2, ""),
                      ("notch", "Notch", 0, 0.5, 0.05, 2, "")],
    "curved_arrow": [("shaft", "Thickness", 0.08, 0.5, 0.02, 2, ""),
                     ("head", "Head", 0.1, 0.6, 0.05, 2, "")],
    "circular_arrow": [("sweep", "Sweep", 30, 340, 5, 0, "°"),
                       ("thickness", "Thickness", 0.04, 0.35, 0.01, 2, "")],
    "u_arrow": [("shaft", "Thickness", 0.08, 0.45, 0.02, 2, ""),
                ("head", "Head", 0.1, 0.5, 0.05, 2, "")],
}


def _is_line(item) -> bool:
    """A connector joined to no shape (as the line tool draws them)."""
    return item.is_connector and not item.a.item and not item.b.item


# ---------------------------------------------------------------------------
# The inspector
# ---------------------------------------------------------------------------
class Inspector(QScrollArea):
    """The look of the selection (or of what comes next, with nothing
    selected), and the page."""

    pageChanged = Signal()
    fitPageRequested = Signal()

    def __init__(self, ctl: Controller, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFixedWidth(INSPECTOR_W)
        body = QWidget()
        body.setObjectName("PageBody")
        self.col = QVBoxLayout(body)
        self.col.setContentsMargins(0, 0, 6, 0)
        self.col.setSpacing(10)
        self._live = False                        # a slider drag under way
        self._syncing = False
        self.title = QLabel("")
        self.title.setObjectName("SectionTitle")
        self.title.setWordWrap(True)
        self.subtitle = QLabel("")
        self.subtitle.setObjectName("Muted")
        self.subtitle.setWordWrap(True)
        head = Card()
        hl = QVBoxLayout(head)
        hl.setContentsMargins(14, 10, 14, 10)
        hl.setSpacing(2)
        hl.addWidget(self.title)
        hl.addWidget(self.subtitle)
        self.col.addWidget(head)
        self.style_card = self._style_card()
        self.text_card = self._text_card()
        self.line_card = self._connector_card()
        self.shape_card = self._shape_card()
        self.drawn_card = self._drawn_card()
        self.place_card = self._place_card()
        self.page_card = self._page_card()
        for card in (self.style_card, self.line_card, self.text_card, self.shape_card,
                     self.drawn_card, self.place_card, self.page_card):
            self.col.addWidget(card)
        self.col.addStretch()
        self.setWidget(body)
        self.sync()

    # -- building ------------------------------------------------------------------
    def _card(self, title: str):
        card = Card()
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)
        lab = QLabel(title)
        lab.setObjectName("SectionTitle")
        lay.addWidget(lab)
        card.title_label = lab
        return card, lay

    def _style_card(self):
        card, lay = self._card("Style")
        grid = QGridLayout()
        grid.setSpacing(5)
        for i, (name, fill, stroke, _text) in enumerate(PRESETS):
            b = QPushButton()
            b.setFixedHeight(26)
            _shrinkable(b, 30)
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(name)
            b.setStyleSheet(f"QPushButton {{ background: {fill}; border: 2px solid {stroke}; "
                            f"border-radius: 6px; }} QPushButton:hover {{ border-width: 3px; }}")
            b.clicked.connect(lambda _c=False, n=name: self._apply(self.ctl.apply_preset, n))
            grid.addWidget(b, i // 5, i % 5)
        lay.addLayout(grid)
        self.fill = Swatch("Fill", allow_none=True)
        self.fill.colorPicked.connect(lambda c: self._set_style(fill=c))
        self.gradient = Switch(False, "A soft gradient from white to the fill")
        self.gradient.toggled.connect(lambda on: self._set_style(gradient=on))
        grad_label = QLabel("Gradient")
        grad_label.setObjectName("Muted")
        self.fill_row = field_row("Fill", self.fill, grad_label, self.gradient)
        lay.addWidget(self.fill_row)
        self.opacity = NumberRow("Opacity", 0, 100, 5, 0, "%")
        self.opacity.changed.connect(lambda v, final: self._set_style(final, fill_opacity=v / 100))
        lay.addWidget(self.opacity)
        self.stroke = Swatch("Line color", allow_none=True)
        self.stroke.colorPicked.connect(lambda c: self._set_style(stroke=c))
        self.width_row = NumberRow("Line width", 0, 20, 0.5, 1)
        self.width_row.changed.connect(lambda v, final: self._set_style(final, stroke_width=v))
        lay.addWidget(field_row("Line", self.stroke))
        lay.addWidget(self.width_row)
        self.dash = SegmentedControl({"solid": "——", "dash": "– –", "dot": "···",
                                      "dashdot": "–·–"},
                                     tips={"solid": "Solid", "dash": "Dashed", "dot": "Dotted",
                                           "dashdot": "Dash-dot"})
        self.dash.changed.connect(lambda v: self._set_style(dash=v))
        lay.addWidget(stacked_row("Dashes", fill_width(self.dash)))
        self.shadow = Switch(False, "A soft shadow under it")
        self.shadow.toggled.connect(lambda on: self._set_style(shadow=on))
        lay.addWidget(field_row("Shadow", self.shadow))
        return card

    def _text_card(self):
        card, lay = self._card("Text")
        self.text_size = NumberRow("Size", 6, 96, 1, 0, " px")
        self.text_size.changed.connect(lambda v, final: self._set_text(final, size=v))
        lay.addWidget(self.text_size)
        self.bold = ToggleButton("B", "Bold")
        self.bold.setStyleSheet("font-weight: 800;")
        self.bold.toggled.connect(lambda on: self._set_text(bold=on))
        self.italic = ToggleButton("I", "Italic")
        self.italic.setStyleSheet("font-style: italic;")
        self.italic.toggled.connect(lambda on: self._set_text(italic=on))
        self.text_color = Swatch("Text color")
        self.text_color.colorPicked.connect(lambda c: self._set_text(color=c))
        lay.addWidget(field_row("Font", self.bold, self.italic, self.text_color))
        self.align = SegmentedControl({"left": "Left", "center": "Centre", "right": "Right"})
        self.align.changed.connect(lambda v: self._set_text(align=v))
        lay.addWidget(stacked_row("Across", fill_width(self.align)))
        self.valign = SegmentedControl({"top": "Top", "middle": "Middle", "bottom": "Bottom"})
        self.valign.changed.connect(lambda v: self._set_text(valign=v))
        lay.addWidget(stacked_row("Down", fill_width(self.valign)))
        hint = QLabel("Double-click a shape or a connector to type in it.")
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        return card

    def _connector_card(self):
        card, lay = self._card("Connector")
        self.routing = SegmentedControl({"straight": "Straight", "elbow": "Elbow",
                                         "curved": "Curved"})
        self.routing.changed.connect(lambda v: self._set_connector(routing=v))
        self.routing_row = stacked_row("Route", fill_width(self.routing))
        lay.addWidget(self.routing_row)
        self.start_head = head_combo()
        self.start_head.currentIndexChanged.connect(
            lambda _i: self._set_connector(start_head=self.start_head.currentData()))
        lay.addWidget(field_row("Start", self.start_head, stretch=False))
        self.end_head = head_combo()
        self.end_head.currentIndexChanged.connect(
            lambda _i: self._set_connector(end_head=self.end_head.currentData()))
        lay.addWidget(field_row("End", self.end_head, stretch=False))
        self.head_size = NumberRow("Head size", 0.4, 3.0, 0.1, 1)
        self.head_size.changed.connect(lambda v, final: self._set_connector(final, head_size=v))
        lay.addWidget(self.head_size)
        self.tapered = Switch(False, "A body that widens to the arrowhead")
        self.tapered.toggled.connect(lambda on: self._set_connector(tapered=on))
        self.tapered_row = field_row("Tapered", self.tapered)
        lay.addWidget(self.tapered_row)
        return card

    def _drawn_card(self):
        """A freeform shape's own settings."""
        card, lay = self._card("Drawn line")
        self.smooth = Switch(True, "Smooth curves through the points (off: straight pieces)")
        self.smooth.toggled.connect(lambda on: self._set_drawn(smooth=on))
        lay.addWidget(field_row("Smooth", self.smooth))
        self.closed = Switch(False, "Join the end to the start (a closed shape, filled)")
        self.closed.toggled.connect(lambda on: self._set_drawn(closed=on))
        lay.addWidget(field_row("Closed", self.closed))
        return card

    def _shape_card(self):
        card, lay = self._card("Shape")
        self.param_rows: Dict[str, NumberRow] = {}
        self.param_box = QVBoxLayout()
        self.param_box.setSpacing(6)
        lay.addLayout(self.param_box)
        return card

    def _place_card(self):
        card, lay = self._card("Place and size")
        self.geo: Dict[str, QDoubleSpinBox] = {}
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(6)
        for i, (key, text) in enumerate((("x", "X"), ("y", "Y"), ("w", "Width"),
                                         ("h", "Height"), ("rotation", "Turn"))):
            lab = QLabel(text)
            lab.setObjectName("FieldLabel")
            box = QDoubleSpinBox()
            if key in ("x", "y"):
                box.setRange(-100000, 100000)
            else:
                box.setRange(0, 100000 if key != "rotation" else 359.9)
            box.setDecimals(0 if key != "rotation" else 1)
            box.setFixedHeight(28)
            _shrinkable(box, 48)
            box.setButtonSymbols(QAbstractSpinBox.NoButtons)
            box.setSuffix("°" if key == "rotation" else "")
            box.editingFinished.connect(lambda k=key: self._geometry(k))
            self.geo[key] = box
            grid.addWidget(lab, i // 2, (i % 2) * 2)
            grid.addWidget(box, i // 2, (i % 2) * 2 + 1)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        lay.addLayout(grid)
        row = QHBoxLayout()
        row.setSpacing(6)
        for icon_name, tip, fn in (("rotate", "Turn 90°", lambda: self.ctl.rotate_by(90)),
                                   ("flip_h", "Flip left to right", lambda: self.ctl.flip("h")),
                                   ("flip_v", "Flip upside down", lambda: self.ctl.flip("v"))):
            b = QToolButton()
            b.setObjectName("IconButton")
            b.setCursor(Qt.PointingHandCursor)
            b.setIcon(icons.icon(icon_name, T.TEXT, 18))
            b.setIconSize(QSize(18, 18))
            b.setFixedSize(34, 32)
            b.setToolTip(tip)
            b.clicked.connect(lambda _c=False, f=fn: self._apply(f))
            row.addWidget(b)
        row.addStretch()
        lay.addLayout(row)
        return card

    def _page_card(self):
        card, lay = self._card("Page")
        self.page_w = QSpinBox()
        self.page_h = QSpinBox()
        for box in (self.page_w, self.page_h):
            box.setRange(50, 20000)
            box.setFixedHeight(28)
            _shrinkable(box, 52)
            box.setButtonSymbols(QAbstractSpinBox.NoButtons)
            box.editingFinished.connect(self._page_size)
        times = QLabel("×")
        times.setObjectName("Muted")
        lay.addWidget(field_row("Size", self.page_w, times, self.page_h, stretch=False))
        self.page_size = QComboBox()
        self.page_size.setFixedHeight(30)
        _shrinkable(self.page_size, 120)
        for text, size in (("Choose a size…", None), ("Slide 16:9 (1280 × 720)", (1280, 720)),
                           ("Slide 4:3 (1024 × 768)", (1024, 768)),
                           ("A4 landscape (842 × 595)", (842, 595)),
                           ("A4 portrait (595 × 842)", (595, 842)),
                           ("Letter landscape (792 × 612)", (792, 612)),
                           ("Square (800 × 800)", (800, 800)),
                           ("Poster column (1000 × 1400)", (1000, 1400))):
            self.page_size.addItem(text, size)
        self.page_size.currentIndexChanged.connect(self._page_preset)
        lay.addWidget(self.page_size)
        self.background = Swatch("Page color")
        self.background.colorPicked.connect(lambda c: self._set_page(background=c))
        self.transparent = Switch(False, "No background in the PNG, SVG and PDF")
        self.transparent.toggled.connect(lambda on: self._set_page(transparent=on))
        lay.addWidget(field_row("Color", self.background))
        lay.addWidget(field_row("No color", self.transparent))
        self.grid_size = QSpinBox()
        self.grid_size.setRange(2, 200)
        self.grid_size.setFixedHeight(28)
        self.grid_size.setFixedWidth(64)
        self.grid_size.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.grid_size.editingFinished.connect(self._grid_size)
        lay.addWidget(field_row("Grid", self.grid_size))
        fit = QPushButton("Fit page to drawing")
        fit.setToolTip("The page just big enough for the drawing, with a margin")
        fit.setObjectName("Ghost")
        fit.setCursor(Qt.PointingHandCursor)
        fit.setFixedHeight(32)
        _shrinkable(fit, 120)
        fit.clicked.connect(lambda _c=False: self.fitPageRequested.emit())
        lay.addWidget(fit)
        return card

    # -- applying -----------------------------------------------------------------
    def _apply(self, fn: Callable, *args):
        fn(*args)
        self.sync()

    def _first_step(self, final: bool) -> bool:
        """Whether this change makes an undo point: once per slider drag."""
        if final:
            was_live, self._live = self._live, False
            return not was_live
        if not self._live:
            self._live = True
            return True
        return False

    def _set_style(self, final: bool = True, **kw):
        if self._syncing:
            return
        self.ctl.set_style(checkpoint=self._first_step(final), **kw)
        if final:
            self.sync()

    def _set_text(self, final: bool = True, **kw):
        if self._syncing:
            return
        self.ctl.set_text_style(checkpoint=self._first_step(final), **kw)

    def _set_connector(self, final: bool = True, **kw):
        if self._syncing:
            return
        self.ctl.set_connector(checkpoint=self._first_step(final), **kw)

    def _set_drawn(self, **kw):
        if self._syncing:
            return
        self.ctl.set_drawn(**kw)
        self.sync()

    def _set_param(self, key: str, value: float, final: bool):
        if self._syncing:
            return
        self.ctl.set_param(key, value, checkpoint=self._first_step(final))

    def _geometry(self, key: str):
        if self._syncing:
            return
        items = self.ctl.selected()
        if len(items) == 1 and not items[0].is_connector:
            shown = round(getattr(items[0], key), self.geo[key].decimals())
            if abs(shown - self.geo[key].value()) < 1e-9:
                return                              # left without a change
        self.ctl.set_geometry(**{key: self.geo[key].value()})

    def _set_page(self, **kw):
        if self._syncing:
            return
        self.ctl.doc.checkpoint()
        for k, v in kw.items():
            setattr(self.ctl.doc.page, k, v)
        self.ctl.changed()
        self.pageChanged.emit()

    def _grid_size(self):
        if float(self.grid_size.value()) != float(self.ctl.doc.page.grid):
            self._set_page(grid=float(self.grid_size.value()))

    def _page_size(self):
        if self._syncing:
            return
        w, h = self.page_w.value(), self.page_h.value()
        if (w, h) != (self.ctl.doc.page.w, self.ctl.doc.page.h):
            self._set_page(w=float(w), h=float(h))

    def _page_preset(self, _i: int):
        size = self.page_size.currentData()
        if size and not self._syncing:
            self._set_page(w=float(size[0]), h=float(size[1]))
            self.sync()
        self._syncing = True
        self.page_size.setCurrentIndex(0)
        self._syncing = False

    # -- showing ------------------------------------------------------------------------
    def sync(self):
        """Every control as the selection (or the next item's look) is."""
        self._syncing = True
        try:
            self._sync()
        finally:
            self._syncing = False

    def _sync(self):
        ctl = self.ctl
        items = ctl.selected()
        shapes = [i for i in items if not i.is_connector]
        cons = [i for i in items if i.is_connector]
        if not items and ctl.tool == "line":
            self.title.setText("Line")
            self.subtitle.setText("Drag on the page. The arrowheads below go on the next lines.")
        elif not items:
            self.title.setText("Nothing selected")
            self.subtitle.setText("The look of the next shapes and connectors; the page "
                                  "below.")
        elif len(items) == 1:
            it = items[0]
            self.title.setText(("Line" if _is_line(it) else "Connector") if it.is_connector
                               else M.KIND_NAMES.get(it.kind, it.kind))
            self.subtitle.setText(("Locked: unlock it under Arrange to change it."
                                   if it.locked else ""))
        else:
            self.title.setText(f"{len(items)} selected")
            n = len(ctl.combinable())
            self.subtitle.setText("Changes go to all of them." + (
                " Right-click to merge them into one shape." if n >= 2 else ""))
        style = (shapes[0].style if shapes else cons[0].style if cons else ctl.style)
        if not items:
            style = ctl.style
        self.fill.set_color(style.fill)
        self.gradient.setChecked(bool(style.gradient))
        self.opacity.set_value(round(style.fill_opacity * 100))
        self.stroke.set_color(style.stroke)
        self.width_row.set_value(style.stroke_width)
        self.dash.set_value(style.dash)
        self.shadow.setChecked(bool(style.shadow))
        # Lines and open freeform strokes have no fill to set.
        fillable = [i for i in shapes if not (i.kind == "freeform" and not i.closed)]
        only_lines = bool(items) and not fillable
        for w in (self.fill_row, self.opacity):
            w.setVisible(not only_lines)
        ts = (items[0].text_style if items else ctl.text_style)
        self.text_size.set_value(ts.size)
        self.bold.setChecked(bool(ts.bold))
        self.italic.setChecked(bool(ts.italic))
        self.text_color.set_color(ts.color)
        self.align.set_value(ts.align)
        self.valign.set_value(ts.valign)
        # Connectors: the selected ones, or (nothing selected) the next ones.
        show_line = bool(cons) or not items
        self.line_card.setVisible(show_line)
        c = cons[0] if cons else None
        drawing_lines = not items and ctl.tool == "line"
        lines_only = bool(cons) and all(_is_line(i) for i in cons)
        self.line_card.title_label.setText("Line" if lines_only or drawing_lines
                                           else "Connector")
        self.routing.set_value(c.routing if c else ctl.routing)
        start = c.start_head if c else (ctl.line_start_head if drawing_lines else ctl.start_head)
        end = c.end_head if c else (ctl.line_end_head if drawing_lines else ctl.end_head)
        self.start_head.setCurrentIndex(max(0, self.start_head.findData(start)))
        self.end_head.setCurrentIndex(max(0, self.end_head.findData(end)))
        self.routing_row.setVisible(not drawing_lines)
        self.head_size.set_value(c.head_size if c else 1.0)
        self.tapered.setChecked(bool(c.tapered) if c else False)
        for w in (self.head_size, self.tapered_row):
            w.setVisible(c is not None)
        # The shape's own settings.
        kinds = {s.kind for s in shapes}
        rows = PARAM_ROWS.get(next(iter(kinds)), []) if len(kinds) == 1 else []
        self._rebuild_params(rows, shapes[0] if shapes else None)
        self.shape_card.setVisible(bool(rows))
        drawn = [i for i in shapes if i.kind == "freeform"]
        self.drawn_card.setVisible(bool(drawn) and len(drawn) == len(items))
        if drawn:
            self.smooth.setChecked(bool(drawn[0].smooth))
            self.closed.setChecked(bool(drawn[0].closed))
        one = len(shapes) == 1 and len(items) == 1
        self.place_card.setVisible(bool(shapes))
        for key, box in self.geo.items():
            box.setEnabled(one)
            if one:
                box.setValue(float(getattr(shapes[0], key)))
        self.page_card.setVisible(not items)
        page = ctl.doc.page
        self.page_w.setValue(int(page.w))
        self.page_h.setValue(int(page.h))
        self.background.set_color(page.background)
        self.transparent.setChecked(bool(page.transparent))
        self.grid_size.setValue(int(page.grid))

    def _rebuild_params(self, rows, shape):
        keys = [r[0] for r in rows]
        if list(self.param_rows) != keys:
            while self.param_box.count():
                item = self.param_box.takeAt(0)
                if item.widget() is not None:
                    item.widget().setParent(None)
                    item.widget().deleteLater()
            self.param_rows = {}
            for key, text, lo, hi, step, dec, suffix in rows:
                row = NumberRow(text, lo, hi, step, dec, suffix)
                row.changed.connect(lambda v, final, k=key: self._set_param(k, v, final))
                self.param_rows[key] = row
                self.param_box.addWidget(row)
        if shape is not None:
            for key, row in self.param_rows.items():
                row.set_value(shape.param(key))
