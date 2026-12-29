"""
widgets.py

Reusable pieces of the Plot Studio UI: cards, section headings, info
panels, the sidebar's nav buttons and layer rows, the radio cards used for
plot types and layer sources, and a variable picker that shows each
variable's long name and units.

Anything with a look of its own is painted by hand (the radio cards, the
layer rows) rather than assembled from nested widgets and stylesheet rules,
because the painted versions look the same on every platform style.
"""
from __future__ import annotations

from typing import Dict, List, Optional

from PySide6.QtCore import QMimeData, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor, QDrag, QFont, QFontMetrics, QIcon, QImage, QPainter, QPainterPath, QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractButton, QApplication, QButtonGroup, QComboBox, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QPlainTextEdit, QPushButton, QSizePolicy, QStyle,
    QStyledItemDelegate,
    QStyleOptionComboBox, QStylePainter, QVBoxLayout, QWidget,
)

from esdtools.core import data_model as dm
from esdtools.ui import icons
from esdtools.ui import theme as T


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def repolish(widget: QWidget):
    """Re-apply the stylesheet after a dynamic property changed."""
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


def set_state(widget: QWidget, prop: str, value):
    if widget.property(prop) != value:
        widget.setProperty(prop, value)
        repolish(widget)


def sized_font(base: QFont, px: int, weight=None) -> QFont:
    font = QFont(base)
    font.setPixelSize(px)
    if weight is not None:
        font.setWeight(weight)
    return font


def divider(vertical: bool = False) -> QFrame:
    line = QFrame()
    line.setObjectName("Divider")
    if vertical:
        line.setFixedWidth(1)
        line.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
    else:
        line.setFixedHeight(1)
        line.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    return line


def fit_fields(root: QWidget, font_px: int = T.FS) -> None:
    """Make every number box, dropdown and text field under `root` at least
    wide enough for its own text: its longest value (with prefix and suffix),
    its longest entry, or its placeholder. A box given a fixed width that is
    too narrow is widened; wider ones are left as they are."""
    from PySide6.QtWidgets import QAbstractSpinBox, QComboBox, QDoubleSpinBox, QLineEdit, QSpinBox
    fm = QFontMetrics(sized_font(root.font(), font_px))
    for w in root.findChildren(QWidget):
        if w.property("fitText") is False:
            continue                           # flexible_combo: as wide as its row allows
        texts = []
        pad = 0
        if isinstance(w, (QSpinBox, QDoubleSpinBox)):
            dec = w.decimals() if isinstance(w, QDoubleSpinBox) else 0
            for v in (w.minimum(), w.maximum(), w.value()):
                texts.append(f"{w.prefix()}{v:.{dec}f}{w.suffix()}")
            pad = 10 + 26 + 18                 # left padding, the arrows, slack
        elif isinstance(w, QAbstractSpinBox):
            texts.append(w.text())
            pad = 54
        elif isinstance(w, QComboBox):
            if w.count() > 400:
                continue                       # long lists: sized by their layout
            texts += [w.itemText(i) for i in range(w.count())]
            texts.append(w.placeholderText())
            pad = 10 + 30 + 18 + (26 if w.objectName() == "WithIcon" else 0)
        elif isinstance(w, QLineEdit):
            texts += [w.placeholderText(), w.text()]
            pad = 24
        else:
            continue
        need = max((fm.horizontalAdvance(t) for t in texts if t), default=0) + pad
        if need <= pad:
            continue
        if w.minimumWidth() == w.maximumWidth() and w.maximumWidth() < need:
            w.setFixedWidth(need)
        elif w.minimumWidth() < need and w.maximumWidth() >= need:
            w.setMinimumWidth(need)


def flexible_combo(combo: QComboBox, min_w: int = 260, max_popup: int = 0) -> QComboBox:
    """A dropdown with long entries that takes the width its row gives it
    instead of the width of its longest entry (which can push a page wider
    than the window): at least `min_w`, growing with the row, entries elided
    to fit, the open list as wide as they need (at most `max_popup` pixels
    when given: longer entries end in "…" there too, and each says itself
    in full as its tooltip). fit_fields leaves it alone.

    Borrowed: QComboBox.AdjustToMinimumContentsLengthWithIcon, Qt's way to
    keep a combo's size from following its entries
    (https://doc.qt.io/qt-6/qcombobox.html#SizeAdjustPolicy-enum)."""
    combo.setProperty("fitText", False)
    combo.setFixedHeight(T.CTRL_H)
    combo.setMinimumWidth(min_w)
    combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    try:
        combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(12)
        view = combo.view()
        view.setTextElideMode(Qt.ElideRight if max_popup else Qt.ElideNone)

        def widen(*_a):
            # The open list as wide as its entries (a popup: it may pass the card).
            try:
                want = int(view.sizeHintForColumn(0)) + 28
                view.setMinimumWidth(min(want, max_popup) if max_popup else want)
                if max_popup:
                    view.setMaximumWidth(max(max_popup, combo.width()))
                    for i in range(combo.count()):
                        combo.setItemData(i, combo.itemText(i), Qt.ToolTipRole)
            except Exception:                  # noqa: BLE001
                pass
        combo.model().rowsInserted.connect(widen)
        combo.model().modelReset.connect(widen)
        # The chosen entry in full when the closed box cuts it short.
        combo.currentIndexChanged.connect(
            lambda _i: combo.setToolTip(combo.currentText()))
    except Exception:                          # noqa: BLE001 - a binding without these
        pass
    return combo


def icon_label(name: str, color: str = T.TEXT, size: int = 22) -> QLabel:
    label = QLabel()
    label.setPixmap(icons.pixmap(name, color, size))
    label.setFixedSize(size, size)
    return label


def add_leading_icon(combo: QComboBox, name: str, size: int = 18):
    """Put an icon inside a combo's left edge (the calendar on Timestep).

    A child label rather than per-item icons: a time axis can have tens of
    thousands of steps, and one label costs nothing however long it is.
    """
    combo.setObjectName("WithIcon")
    label = QLabel(combo)
    label.setPixmap(icons.pixmap(name, T.TEXT_MUTED, size))
    label.setFixedSize(size, size)
    label.move(12, (T.CTRL_H - size) // 2)
    label.setAttribute(Qt.WA_TransparentForMouseEvents)
    return label


def fit_message_buttons(box, pad: int = 26) -> None:
    """A QMessageBox's buttons each wide enough for its text at the app's
    button size (theme.BUTTON_FS, semibold), and the window wide enough
    for them all side by side.

    The app's style sheet gives these buttons "min-width: 84px", and a style
    sheet's min-width wins over setMinimumWidth(): so the width is set in
    each button's own style sheet (which wins over the app's), measured in
    the largest font it may be drawn in. The window's width is set through
    its text label (QMessageBox takes no min-width of its own).

    Borrowed from Qt's documented style-sheet behaviour: Qt's
    QStyleSheetStyle::polish() sets a widget's minimum size from the
    sheet's min-width when the widget is shown, so a setMinimumWidth() made
    earlier is lost; see https://doc.qt.io/qt-6/stylesheet-reference.html
    (min-width) and qtbase src/widgets/styles/qstylesheetstyle.cpp. The
    label's object name "qt_msgbox_label" is QMessageBox's own (qtbase
    src/widgets/dialogs/qmessagebox.cpp)."""
    total = 0
    try:
        buttons = [b for b in box.buttons() if hasattr(b, "text")]
    except Exception:                              # noqa: BLE001 - leave Qt's sizes
        return
    for b in buttons:
        text = b.text().replace("&&", "&")
        widths = []
        for px in (getattr(T, "BUTTON_FS", T.FS), T.FS, T.FS_SECTION + 1):
            for weight in (QFont.DemiBold, QFont.Bold):
                fm = QFontMetrics(sized_font(b.font(), px, weight))
                w = fm.horizontalAdvance(text)
                if isinstance(w, (int, float)):
                    widths.append(w)
        try:
            own = b.fontMetrics().horizontalAdvance(text)
            if isinstance(own, (int, float)):
                widths.append(own)
        except Exception:                          # noqa: BLE001
            pass
        # A tenth more than measured: a font that falls back to another
        # (or is drawn a little wider) still fits.
        w = int(max(widths) * 1.1) + 4 if widths else 10 * len(text)
        need = w + 2 * pad
        b.setMinimumWidth(need)
        try:
            b.setStyleSheet(f"QPushButton {{ min-width: {w + 12}px; padding: 0 {pad // 2 + 4}px; }}")
        except Exception:                          # noqa: BLE001
            pass
        b.fit_width = need
        total += need + 12
    if total:
        box.setStyleSheet(box.styleSheet()
                          + f"QMessageBox QLabel#qt_msgbox_label {{ min-width: {total}px; }}")
    box.fit_width = total


def ask(parent, title: str, text: str, buttons: list, default: str = "",
        min_width: int = 0) -> str:
    """A question in a small window of its own, its buttons where they should
    be on every system (a QMessageBox orders them as the system likes): the
    key of the button clicked, or "" (closed, Esc).

    `buttons`: (words, key, kind) from left to right, kind one of the theme's
    button names (Danger: red, for what throws work away; Ghost; Primary),
    and None for a space between them, so the risky one stands apart from
    the others. `default` is the key Enter clicks."""
    from PySide6.QtWidgets import QDialog
    dlg = QDialog(parent)
    dlg.setWindowTitle(title)
    col = QVBoxLayout(dlg)
    col.setContentsMargins(20, 18, 20, 16)
    col.setSpacing(16)
    label = QLabel(text)
    label.setWordWrap(True)
    label.setTextFormat(Qt.AutoText)
    col.addWidget(label)
    row = QHBoxLayout()
    row.setSpacing(10)
    answer = {"v": ""}
    dlg.ask_buttons = {}
    total = 0
    for spec in buttons:
        if spec is None:
            row.addStretch(1)
            total += 40
            continue
        words, key, kind = spec
        b = QPushButton(words)
        b.setObjectName(kind)
        # Its look set on the button itself, so it is the same whatever page
        # asks (some pages' own style sheets have no rule for these names).
        b.setStyleSheet(ask_button_qss(kind))
        b.setAutoDefault(False)
        b.setFixedHeight(34)
        b.setCursor(Qt.PointingHandCursor)
        try:
            fm = QFontMetrics(sized_font(b.font(), getattr(T, "BUTTON_FS", T.FS), QFont.Bold))
            need = int(fm.horizontalAdvance(words)) + 36
        except Exception:                          # noqa: BLE001 - (a stand-in Qt)
            need = 100
        need = max(96, need)
        b.setMinimumWidth(need)
        total += need + 10
        b.clicked.connect(lambda _c=False, k=key: (answer.update(v=k), dlg.accept()))
        if key == default:
            b.setDefault(True)
        row.addWidget(b)
        dlg.ask_buttons[key] = b
    col.addLayout(row)
    # As wide as the buttons need, the text wrapping within (no wider).
    dlg.setMinimumWidth(max(min_width or 340, total + 40))
    label.setMaximumWidth(max(min_width or 340, total + 40, TEXT_MIN_W) - 40)
    if parent is not None:
        parent._ask_dialog = dlg                   # (for the checks)
    dlg.exec()
    return answer["v"]


def ask_button_qss(kind: str) -> str:
    """An ask() button's look: Danger (filled red, white words), Dark (the
    sidebar's navy, as Go to Plot), Primary (the accent), Ghost (outlined)."""
    base = (f"QPushButton {{ border-radius: 6px; padding: 0 14px; "
            f"font-size: {getattr(T, 'BUTTON_FS', T.FS)}px; font-weight: 600; ")
    if kind == "Danger":
        return (base + f"background: {T.DANGER}; color: #FFFFFF; border: 1px solid "
                f"{T.DANGER}; }} QPushButton:hover {{ background: #B93838; "
                "border-color: #B93838; }")
    if kind == "Dark":
        return (base + f"background: {T.DARK_BUTTON}; color: {T.DARK_BUTTON_TEXT}; "
                f"border: 1px solid {T.DARK_BUTTON}; }} QPushButton:hover {{ "
                f"border-color: {T.ACCENT}; }}")
    if kind == "Cancel":
        # Red words and outline (as Cancel and Close elsewhere), filled red on hover.
        return (base + f"background: {T.FIELD_BG}; color: {T.DANGER}; border: 1px solid "
                f"{T.DANGER}; }} QPushButton:hover {{ background: {T.DANGER}; "
                "color: #FFFFFF; }")
    if kind == "Primary":
        return (base + f"background: {T.ACCENT}; color: {T.ON_ACCENT}; border: 1px solid "
                f"{T.ACCENT}; }} QPushButton:hover {{ background: {T.ACCENT_HOVER}; }}")
    return (base + f"background: {T.FIELD_BG}; color: {T.TEXT}; border: 1px solid "
            f"{T.FIELD_BORDER}; }} QPushButton:hover {{ border-color: {T.ACCENT}; "
            f"color: {T.ACCENT}; }}")


def confirm(parent, title: str, text: str, yes: str = "Remove", kind: str = "Danger") -> bool:
    """A yes/no question whose default answer is No, so Enter can't destroy:
    `yes` at the left (red: `kind` Danger; Dark: the navy, for a step that
    isn't a loss), Cancel at the right (ask): red (outlined) beside a
    navy one, plain beside a red one (two reds would read alike)."""
    cancel = "Ghost" if kind == "Danger" else "Cancel"
    return ask(parent, title, text, [(yes, "yes", kind), None, ("Cancel", "no", cancel)],
               default="no") == "yes"


#: confirm(): the text's width at least (it wraps within it).
TEXT_MIN_W = 420


# ---------------------------------------------------------------------------
# Cards and headings
# ---------------------------------------------------------------------------
class Card(QFrame):
    """A white rounded panel. `kind` picks the stylesheet variant."""

    def __init__(self, kind: str = "Card", parent=None):
        super().__init__(parent)
        self.setObjectName(kind)
        if kind == "Card":
            # A soft shadow, on top of the outline, so one section reads as
            # its own raised panel rather than blending into the next.
            from PySide6.QtGui import QColor
            from PySide6.QtWidgets import QGraphicsDropShadowEffect
            shadow = QGraphicsDropShadowEffect(self)
            shadow.setBlurRadius(16)
            shadow.setOffset(0, 2)
            shadow.setColor(QColor(20, 30, 50, 34))
            self.setGraphicsEffect(shadow)


class SectionTitle(QWidget):
    """Icon + bold heading + optional muted note: 'Level (optional)'."""

    def __init__(self, icon_name: str, text: str, note: str = "", parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(9)
        lay.addWidget(icon_label(icon_name, T.TEXT, 19))
        self.label = QLabel(text)
        self.label.setObjectName("SectionTitle")
        lay.addWidget(self.label)
        self.note = QLabel(note)
        self.note.setObjectName("SectionNote")
        self.note.setVisible(bool(note))
        lay.addWidget(self.note)
        lay.addStretch()

    def set_note(self, note: str):
        self.note.setText(note)
        self.note.setVisible(bool(note))


class InfoPanel(QFrame):
    """The pale boxes that explain the current choice ('Step 15 / Date …')."""

    _ICON_FOR_STATE = {"normal": ("info", T.TEXT_MUTED),
                       "warning": ("alert", T.WARNING),
                       "error": ("alert", T.DANGER)}

    def __init__(self, icon_name: str = "info", parent=None):
        super().__init__(parent)
        self.setObjectName("InfoPanel")
        self.setProperty("state", "normal")
        self._icon_name = icon_name
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(10)
        self.icon = icon_label(icon_name, T.TEXT_MUTED, 18)
        lay.addWidget(self.icon, 0, Qt.AlignTop)
        self.text = QLabel()
        self.text.setObjectName("InfoText")
        self.text.setWordWrap(True)
        self.text.setTextFormat(Qt.RichText)
        self.text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.text.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        lay.addWidget(self.text, 1)

    def set_text(self, html: str, state: str = "normal"):
        self.text.setText(html)
        name, color = self._ICON_FOR_STATE.get(state, self._ICON_FOR_STATE["normal"])
        if state == "normal":
            name = self._icon_name
        self.icon.setPixmap(icons.pixmap(name, color, 18))
        set_state(self, "state", state)


# ---------------------------------------------------------------------------
# Buttons
# ---------------------------------------------------------------------------
class PrimaryButton(QPushButton):
    """The blue 'Go to Plot →' button: icon, text, trailing arrow."""

    def __init__(self, text: str, lead: str = "chart", trail: str = "arrow_right",
                 parent=None, dark: bool = False):
        super().__init__(parent)
        # `dark`: in the sidebar's colors (QPushButton#Dark in theme.py), for
        # a button that goes to another page ("Go to Plot").
        self.dark = bool(dark)
        self.setObjectName("Dark" if dark else "Primary")
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(T.BUTTON_H)
        self.setAccessibleName(text)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 0, 14, 0)
        lay.setSpacing(9)
        # Stretches at both ends: the icon and the text stay together in the
        # middle, however wide the button is (no gap opening between them).
        lay.addStretch(1)
        for part in (lead, text, trail):
            if not part:
                continue
            label = QLabel()
            if part in icons.ICON_NAMES:
                label.setPixmap(icons.pixmap(part, T.DARK_BUTTON_TEXT if dark else T.ON_ACCENT,
                                             20 if part == lead else 18))
            else:
                label.setText(part)            # a QLabel: '&' shows as is
                self._words = label
            label.setAttribute(Qt.WA_TransparentForMouseEvents)
            label.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
            lay.addWidget(label)
        lay.addStretch(1)
        # Measured with the stylesheet's semibold size, not the layout's
        # sizeHint: the stylesheet has not reached the labels yet, so their
        # hint is for the default font and the text would clip.
        self._parts = (lead, trail)
        self._fit(text)

    def _fit(self, text: str) -> None:
        lead, trail = self._parts
        text_w = QFontMetrics(sized_font(self.font(), getattr(T, "BUTTON_FS", T.FS),
                                         QFont.DemiBold)).horizontalAdvance(text)
        icons_w = (20 if lead else 0) + (18 if trail else 0)
        gaps = 9 * (sum(1 for part in (lead, text, trail) if part) - 1)
        self.setMinimumWidth(14 + icons_w + gaps + text_w + 14 + 12)

    def set_words(self, text: str) -> None:
        """New words (the button's own setText would draw over its label)."""
        label = getattr(self, "_words", None)
        if label is not None:
            label.setText(text)
            self.setAccessibleName(text)
            self._fit(text)

    def sizeHint(self) -> QSize:
        return QSize(self.minimumWidth(), T.BUTTON_H)


def _amp(text: str) -> str:
    """"&" doubled: Qt reads a single one as a shortcut mark (an underline)."""
    import re
    return re.sub(r"(?<!&)&(?!&)", "&&", text or "")


class GhostButton(QPushButton):
    def __init__(self, text: str, icon_name: str = "", parent=None):
        super().__init__(_amp(text), parent)
        self.setObjectName("Ghost")
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(T.CTRL_H)
        if icon_name:
            self.setIcon(icons.icon(icon_name, T.TEXT, 18))
            self.setIconSize(QSize(18, 18))


def make_dark(btn: QPushButton, icon_name: str = "") -> QPushButton:
    """A button in the sidebar's dark navy (QPushButton#Dark in theme.py), as
    "Go to Plot": for a button that takes you somewhere else (Analyze, to
    Climate Analysis). Keeps its own text, so its text can still change
    (window.show_opening). Returns the button."""
    btn.setObjectName("Dark")
    btn.dark = True
    btn.setFixedHeight(T.BUTTON_H)
    if icon_name:
        btn.setIcon(icons.icon(icon_name, T.DARK_BUTTON_TEXT, 18))
        btn.setIconSize(QSize(18, 18))
    try:                                       # the new name's style, now
        btn.style().unpolish(btn)
        btn.style().polish(btn)
    except Exception:                          # noqa: BLE001 - styled when shown
        pass
    return btn


class DangerButton(QPushButton):
    """An outlined button in the danger color: 'Remove layer'."""

    def __init__(self, text: str, icon_name: str = "", parent=None):
        super().__init__(_amp(text), parent)
        self.setObjectName("Danger")
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(T.CTRL_H)
        if icon_name and str(text).startswith(("Reset", "Restore")):
            icon_name = "rotate"               # (resets: ↺; removing: the bin)
        if icon_name:
            # Red, and white on the red fill while the pointer is over it.
            from esdtools.ui.hover_icon import HoverIcon
            HoverIcon(self, icon_name, T.DANGER, "#FFFFFF", 17)


class IconButton(QPushButton):
    """A square outlined button holding one icon (the folder next to the path)."""

    def __init__(self, icon_name: str, tooltip: str = "", size: int = T.CTRL_H, parent=None):
        super().__init__(parent)
        self.setObjectName("IconButton")
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(size, size)
        self.setIcon(icons.icon(icon_name, T.TEXT, 19))
        self.setIconSize(QSize(19, 19))
        self.setToolTip(tooltip)


class RoundAddButton(QPushButton):
    def __init__(self, tooltip: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("RoundAdd")
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(30, 30)
        self.setIcon(icons.icon("plus", T.ON_ACCENT, 18, stroke=2.4))
        self.setIconSize(QSize(18, 18))
        self.setToolTip(tooltip)


class NavButton(QPushButton):
    """A sidebar destination: Load Data, Plot, Settings, About."""

    def __init__(self, icon_name: str, text: str, parent=None):
        super().__init__("   " + text, parent)
        self.setObjectName("Nav")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(42)
        self.setIcon(icons.icon(icon_name, T.SIDEBAR_TEXT, 21, active_color="#FFFFFF"))
        self.setIconSize(QSize(21, 21))


def fit_segment_button(btn: QPushButton, extra: int = 30):
    """Wide enough for the button's own text set bold: a QPushButton#Segment
    switches to a bold font once checked (see theme.py), and Qt's own sizing
    doesn't account for that, so the text clipped once selected unless the
    button is pre-sized for the bolder, wider text. `extra` is the QSS
    padding and border the text sits inside.

    Measured at the Segment font size (T.SEGMENT_FS when an app sets a larger
    one, as Climate Analysis does; else theme.py's T.FS_SMALL), bold, not
    `btn.font()`: a freshly built button's `.font()` is still the platform
    default until the app stylesheet is polished onto it, which can happen
    after this runs, so sizing off it under- or over-estimates the width the
    button is actually painted with."""
    bold = sized_font(btn.font(), getattr(T, "SEGMENT_FS", T.FS_SMALL), QFont.DemiBold)
    need = QFontMetrics(bold).horizontalAdvance(btn.text()) + extra
    if btn.minimumWidth() < need:
        btn.setMinimumWidth(need)


class SegmentedControl(QWidget):
    """A row of mutually exclusive buttons. Emits the chosen key.

    `tips`: a tooltip per option (kept when an option is disabled and
    enabled again). `spacing`: a gap between the buttons, each then fully
    rounded on its own; 0 joins them into one bar."""

    changed = Signal(str)

    def __init__(self, options: Dict[str, str], parent=None,
                 tips: Optional[Dict[str, str]] = None, spacing: int = 0):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(spacing)
        self._spaced = spacing > 0
        self._tips: Dict[str, str] = dict(tips or {})
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons: Dict[str, QPushButton] = {}
        keys = list(options)
        for i, key in enumerate(keys):
            btn = QPushButton(_amp(options[key]))    # "&" shown, not a shortcut mark
            btn.setObjectName("Segment")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(30)
            pos = "first" if i == 0 else ("last" if i == len(keys) - 1 else "mid")
            btn.setProperty("pos", "single" if self._spaced else pos)
            if key in self._tips:
                btn.setToolTip(self._tips[key])
            btn.clicked.connect(lambda _c=False, k=key: self._pick(k))
            self._group.addButton(btn)
            self._buttons[key] = btn
            lay.addWidget(btn)
            fit_segment_button(btn)
        lay.addStretch()
        if keys:
            self._buttons[keys[0]].setChecked(True)

    def set_option_enabled(self, key: str, enabled: bool, tip: str = ""):
        """`tip`: why it's off (shown instead of the option's own tip)."""
        if key in self._buttons:
            self._buttons[key].setEnabled(enabled)
            own = self._tips.get(key, "")
            self._buttons[key].setToolTip(tip if (tip and not enabled) else (own or tip))


    def option_tip(self, key: str) -> str:
        return self._buttons[key].toolTip() if key in self._buttons else ""

    def set_option_text(self, key: str, text: str):
        if key in self._buttons:
            self._buttons[key].setText(_amp(text))
            fit_segment_button(self._buttons[key])

    def set_option_visible(self, key: str, visible: bool):
        if key in self._buttons:
            self._buttons[key].setVisible(visible)
        # Keep the rounded ends on whichever buttons are showing.
        if self._spaced:
            return
        shown = [b for b in self._buttons.values() if not b.isHidden()]
        for i, b in enumerate(shown):
            set_state(b, "pos", "first" if i == 0 else ("last" if i == len(shown) - 1 else "mid"))

    def _pick(self, key: str):
        self.changed.emit(key)

    def value(self) -> str:
        for key, btn in self._buttons.items():
            if btn.isChecked():
                return key
        return ""

    def set_value(self, key: str):
        if key in self._buttons:
            self._buttons[key].setChecked(True)


class SwitchedNote(QLabel):
    """A description that shows only the text for whichever option is
    currently chosen — never every option's text stacked into one block —
    and reserves room for the longest of them, so switching never resizes
    the window around it.

    Usage: `SwitchedNote({"held": "...", "span": "...", "each": "..."},
    control=self.colors)` — wired straight to a SegmentedControl (or
    anything else with a `changed` signal carrying the chosen key) and kept
    in sync with it from then on. Without `control`, call `set_key()`
    by hand.
    """

    def __init__(self, notes: Dict[str, str], control=None, parent=None):
        super().__init__(parent)
        self._notes: Dict[str, str] = {}
        self._measured_w = -1
        self.setObjectName("Muted")
        self.setWordWrap(True)
        self.set_notes(notes)
        if control is not None:
            control.changed.connect(self.set_key)
            self.set_key(control.value())

    def set_notes(self, notes: Dict[str, str]):
        self._notes = dict(notes)
        self._measured_w = -1       # the tallest note may have changed too
        self._restyle()

    def set_key(self, key: str):
        self.setText(self._notes.get(key, ""))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.size().width() != self._measured_w:
            self._restyle()

    def _restyle(self):
        w = self.width()
        if w <= 0 or not self._notes:
            return
        self._measured_w = w
        fm = self.fontMetrics()
        tallest = max((fm.boundingRect(QRect(0, 0, w, 10_000), Qt.TextWordWrap, text).height()
                      for text in self._notes.values()), default=0)
        if tallest:
            self.setMinimumHeight(tallest)


# ---------------------------------------------------------------------------
# Sidebar layer row
# ---------------------------------------------------------------------------
LAYER_MIME = "application/x-esdtools-layer"


class LayerListItem(QWidget):
    """One layer in the sidebar: dot, name, 'tas • Filled contour', chevron.

    Drag it up or down the list to reorder the layers (LayerList handles the drop).
    """

    clicked = Signal()
    menuRequested = Signal(QPoint)

    H = 56

    def __init__(self, name: str, summary: str, parent=None):
        super().__init__(parent)
        self._name = name
        self._summary = summary
        self._problem = ""
        self._active = False
        self._hover = False
        self._press: Optional[QPoint] = None
        self._dragging = False
        #: Folded sidebar: just "L1", "L2", … in a small round badge.
        self._compact = ""
        self.setFixedHeight(self.H)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(
            lambda pos: self.menuRequested.emit(self.mapToGlobal(pos)))

    def set_content(self, name: str, summary: str, problem: str = ""):
        self._name, self._summary, self._problem = name, summary, problem
        if getattr(self, "_compact", ""):
            self.setToolTip(f"{name}: {summary}"
                            + (f"\nNot ready to plot: {problem}" if problem else ""))
        else:
            self.setToolTip(f"Not ready to plot: {problem}" if problem
                            else "Drag to reorder. Right-click to rename, duplicate or remove")
        self.update()

    def set_active(self, active: bool):
        self._active = active
        self.update()

    COMPACT_H = 42

    def set_compact(self, tag: str):
        """Show just `tag` ("L2"), for the folded sidebar; "" for the full row."""
        self._compact = tag
        self.setFixedHeight(self.COMPACT_H if tag else self.H)
        if tag:
            self.setToolTip(f"{self._name}: {self._summary}"
                            + (f"\nNot ready to plot: {self._problem}" if self._problem else ""))
        else:
            self.set_content(self._name, self._summary, self._problem)
        self.update()

    def enterEvent(self, event):
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._press = event.position().toPoint()
            self.clicked.emit()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        self._press = None
        super().mouseReleaseEvent(event)

    def mouseMoveEvent(self, event):
        if (self._press is None or not (event.buttons() & Qt.LeftButton)
                or (event.position().toPoint() - self._press).manhattanLength()
                < QApplication.startDragDistance()):
            return super().mouseMoveEvent(event)
        hot = self._press
        self._press = None
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData(LAYER_MIME, b"layer")
        drag.setMimeData(mime)
        # The row itself, see-through, follows the pointer.
        shot = self.grab()
        faded = QPixmap(shot.size())
        faded.setDevicePixelRatio(shot.devicePixelRatio())
        faded.fill(Qt.transparent)
        painter = QPainter(faded)
        painter.setOpacity(0.75)
        painter.drawPixmap(0, 0, shot)
        painter.end()
        drag.setPixmap(faded)
        drag.setHotSpot(hot)
        self._dragging = True
        self.update()
        drag.exec(Qt.MoveAction)
        self._dragging = False
        self._hover = False
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        if self._dragging:
            p.setOpacity(0.35)           # the row's old place, while it is dragged
        if self._compact:
            self._paint_compact(p)
            return
        r = QRectF(self.rect()).adjusted(0, 3, 0, -3)
        path = QPainterPath()
        path.addRoundedRect(r, 8, 8)

        if self._active:
            p.fillPath(path, QColor(T.LAYER_ACTIVE))
            p.save()
            p.setClipPath(path)
            p.fillRect(QRectF(r.left(), r.top(), 4, r.height()), QColor(T.LAYER_ACTIVE_EDGE))
            p.restore()
        elif self._hover:
            p.fillPath(path, QColor(T.LAYER_HOVER))

        # Status dot: a radio-style marker, amber when the layer isn't ready.
        center = QPointF(r.left() + 22, r.top() + 18)
        ring = "#F2B24C" if self._problem else ("#DCE8FF" if self._active else T.SIDEBAR_MUTED)
        p.setPen(QPen(QColor(ring), 2))
        p.setBrush(QColor("#FFFFFF") if self._active else Qt.NoBrush)
        p.drawEllipse(center, 6, 6)
        if self._active:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.ACCENT))
            p.drawEllipse(center, 2.8, 2.8)

        x = r.left() + 40
        width = r.width() - 40 - 30
        name_font = sized_font(self.font(), 15, QFont.DemiBold)
        p.setFont(name_font)
        p.setPen(QColor("#FFFFFF" if self._active else T.SIDEBAR_TEXT))
        p.drawText(QRectF(x, r.top() + 6, width, 24), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(name_font).elidedText(self._name, Qt.ElideRight, int(width)))

        sub_font = sized_font(self.font(), 12)
        p.setFont(sub_font)
        p.setPen(QColor("#DCE6F8" if self._active else T.SIDEBAR_MUTED))
        p.drawText(QRectF(x, r.top() + 29, width, 18), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(sub_font).elidedText(self._summary, Qt.ElideRight, int(width)))

        chevron = icons.pixmap("chevron_down" if self._active else "chevron_right",
                               "#FFFFFF" if self._active else T.SIDEBAR_MUTED, 14)
        p.drawPixmap(QPointF(r.right() - 24, r.top() + 11), chevron)


    def _paint_compact(self, p: QPainter):
        r = QRectF(self.rect()).adjusted(4, 3, -4, -3)
        path = QPainterPath()
        path.addRoundedRect(r, 8, 8)
        if self._active:
            p.fillPath(path, QColor(T.LAYER_ACTIVE))
        elif self._hover:
            p.fillPath(path, QColor(T.LAYER_HOVER))
        p.setFont(sized_font(self.font(), 13, QFont.DemiBold))
        p.setPen(QColor("#FFFFFF" if self._active else T.SIDEBAR_TEXT))
        p.drawText(r, Qt.AlignCenter, self._compact)
        if self._problem:                 # the amber "not ready" dot, in the corner
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#F2B24C"))
            p.drawEllipse(QPointF(r.right() - 6, r.top() + 6), 3.5, 3.5)


class LayerList(QWidget):
    """Holds the sidebar's layer rows and takes their drops.

    While a row is dragged over the list, a line shows where it will land.
    `moveRequested(src, dst)` gives the row's old and new positions.
    """

    moveRequested = Signal(int, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self._gap: Optional[int] = None
        self.rows = QVBoxLayout(self)

    def _items(self) -> List[LayerListItem]:
        out = []
        for i in range(self.rows.count()):
            w = self.rows.itemAt(i).widget()
            if isinstance(w, LayerListItem):
                out.append(w)
        return out

    def _gap_at(self, y: float) -> int:
        items = self._items()
        for i, item in enumerate(items):
            if y < item.geometry().center().y():
                return i
        return len(items)

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(LAYER_MIME) and event.source() in self._items():
            event.acceptProposedAction()
            self._gap = self._gap_at(event.position().y())
            self.update()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if event.mimeData().hasFormat(LAYER_MIME) and event.source() in self._items():
            event.acceptProposedAction()
            gap = self._gap_at(event.position().y())
            if gap != self._gap:
                self._gap = gap
                self.update()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self._gap = None
        self.update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        items = self._items()
        source = event.source()
        gap = self._gap_at(event.position().y())
        self._gap = None
        self.update()
        if source not in items:
            event.ignore()
            return
        event.acceptProposedAction()
        src = items.index(source)
        dst = gap - 1 if gap > src else gap
        if dst != src:
            self.moveRequested.emit(src, dst)

    def paintEvent(self, event):
        super().paintEvent(event)
        items = self._items()
        if self._gap is None or not items:
            return
        if self._gap < len(items):
            y = items[self._gap].geometry().top() + 1
        else:
            y = items[-1].geometry().bottom() - 1
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.LOGO_ACCENT))
        p.drawRoundedRect(QRectF(6, y - 1.5, self.width() - 12, 3), 1.5, 1.5)
        p.drawEllipse(QPointF(8, y), 4, 4)


# ---------------------------------------------------------------------------
# Radio cards
# ---------------------------------------------------------------------------
def _thumbnail_image(kind: str, px: int) -> QImage:
    """The plot-type card's picture (ui/thumbnails.py draws it with
    matplotlib). Drawn once and kept as a PNG in ~/.esdtools/cache, so
    later starts show the cards without importing matplotlib at all; the
    file's name carries thumbnails.py's size and date, so a change to the
    drawing makes it again."""
    import os
    here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "thumbnails.py")
    try:
        st = os.stat(here)
        stamp = f"{st.st_size}-{int(st.st_mtime)}"
    except OSError:
        stamp = "0"
    from esdtools.core.theme_spec import user_dir
    folder = user_dir("cache")
    path = os.path.join(folder, f"thumb_{kind}_{int(px)}_{stamp}.png")
    if os.path.isfile(path):
        image = QImage(path)
        if not image.isNull():
            return image
    import numpy as np
    from esdtools.ui import thumbnails     # (matplotlib: only when drawing one)
    arr = thumbnails.render(kind, px)
    h, w = arr.shape[:2]
    raw = np.ascontiguousarray(arr)
    image = QImage(raw.data, w, h, 4 * w, QImage.Format_RGBA8888).copy()
    try:
        os.makedirs(folder, exist_ok=True)
        image.save(path, "PNG")
    except Exception:                          # noqa: BLE001 - drawn again next time
        pass
    return image


def thumbnail_pixmap(kind: str, size: int) -> QPixmap:
    """The card picture for a plot type, with rounded corners and a hairline."""
    scale = 2
    image = _thumbnail_image(kind, size * scale)
    h, w = image.height(), image.width()

    pm = QPixmap(w, h)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    path = QPainterPath()
    path.addRoundedRect(QRectF(1, 1, w - 2, h - 2), 7 * scale, 7 * scale)
    p.setClipPath(path)
    p.drawImage(0, 0, image)
    p.setClipping(False)
    p.setPen(QPen(QColor(T.CARD_BORDER), 1.5 * scale))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.end()
    pm.setDevicePixelRatio(scale)
    return pm


class RadioCard(QAbstractButton):
    """A checkable card with a radio marker; subclasses paint the content."""

    RADIUS = 8

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._hover = False
        self._keyboard_focus = False

    # -- state -------------------------------------------------------------
    def enterEvent(self, event):
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def focusInEvent(self, event):
        self._keyboard_focus = event.reason() in (Qt.TabFocusReason, Qt.BacktabFocusReason)
        super().focusInEvent(event)

    def focusOutEvent(self, event):
        self._keyboard_focus = False
        super().focusOutEvent(event)

    # -- painting ------------------------------------------------------------
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        checked, enabled = self.isChecked(), self.isEnabled()
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)

        if checked:
            p.setPen(QPen(QColor(T.ACCENT), 2))
            p.setBrush(QColor(T.ACCENT_SOFT))
        else:
            r = r.adjusted(0.5, 0.5, -0.5, -0.5)
            edge = T.FIELD_BORDER_HOVER if (self._hover and enabled) else T.CARD_BORDER
            p.setPen(QPen(QColor(edge), 1))
            p.setBrush(QColor("#FAFCFF" if (self._hover and enabled) else T.CARD_BG))
        p.drawRoundedRect(r, self.RADIUS, self.RADIUS)

        if not enabled:
            p.setOpacity(0.45)
        self.paint_content(p, r, checked)
        p.setOpacity(1.0)

        if self._keyboard_focus and self.hasFocus():
            focus = QColor(T.ACCENT)
            focus.setAlpha(90)
            p.setPen(QPen(focus, 3))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(-0.5, -0.5, 0.5, 0.5), self.RADIUS, self.RADIUS)

    def paint_radio(self, p: QPainter, center: QPointF, checked: bool, radius: float = 9):
        p.setPen(QPen(QColor(T.ACCENT if checked else T.FIELD_BORDER), 1.6))
        p.setBrush(QColor(T.FIELD_BG))
        p.drawEllipse(center, radius, radius)
        if checked:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.ACCENT))
            p.drawEllipse(center, radius * 0.55, radius * 0.55)

    def paint_content(self, p: QPainter, r: QRectF, checked: bool):   # pragma: no cover
        raise NotImplementedError


class PlotTypeCard(RadioCard):
    """Picture, radio, title and subtitle for one plot type: a large picture
    on the left, the title and subtitle to its right, the radio in the
    corner. Short enough for the row of four to keep the form unscrolled."""

    THUMB = 72
    H = 100
    PAD = 12
    #: Room kept for the radio at the top right.
    RADIO_W = 26

    def __init__(self, kind: str, title: str, subtitle: str, parent=None):
        super().__init__(parent)
        self.kind = kind
        self._title = title
        self._subtitle = subtitle
        self._thumb = thumbnail_pixmap(kind, self.THUMB)
        self.hatched = False
        self.setFixedHeight(self.H)
        self.setMinimumWidth(180)
        self.setAccessibleName(title)
        self.setToolTip(f"{title}: {subtitle}")

    def set_hatched(self, on: bool):
        """Filled and gridded: drawn as hatching only (the colormap hidden):
        a hatched picture and a subtitle that says so."""
        on = bool(on)
        if on == self.hatched:
            return
        self.hatched = on
        self._thumb = thumbnail_pixmap("hatched" if on else self.kind, self.THUMB)
        if on:
            self._plain_subtitle = self._subtitle
            self._subtitle = "Hatching only: the colormap is hidden"
        else:
            self._subtitle = getattr(self, "_plain_subtitle", self._subtitle)
        self.setToolTip(f"{self._title}: {self._subtitle}")
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(250, self.H)

    def paint_content(self, p: QPainter, r: QRectF, checked: bool):
        pad = self.PAD
        top = r.top() + (r.height() - self.THUMB) / 2
        p.drawPixmap(QPointF(r.left() + pad, top), self._thumb)
        self.paint_radio(p, QPointF(r.right() - 18, r.top() + 18), checked, radius=8)
        left = r.left() + pad + self.THUMB + 12
        width = max(20.0, r.right() - left - self.RADIO_W)
        title_font = sized_font(self.font(), T.FS + 1, QFont.DemiBold)
        sub_font = sized_font(self.font(), T.FS_SMALL + 1)
        sub_fm = QFontMetrics(sub_font)
        # The subtitle in up to two lines, the block centred on the picture.
        lines = _wrap_lines(self._subtitle, sub_fm, int(width), 2)
        block = 20 + 2 + len(lines) * sub_fm.height()
        y = r.top() + (r.height() - block) / 2
        p.setFont(title_font)
        p.setPen(QColor(T.TEXT))
        p.drawText(QRectF(left, y, width, 20), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(title_font).elidedText(self._title, Qt.ElideRight, int(width)))
        p.setFont(sub_font)
        p.setPen(QColor(T.TEXT_MUTED))
        y += 22
        for line in lines:
            p.drawText(QRectF(left, y, width, sub_fm.height()), Qt.AlignLeft | Qt.AlignVCenter,
                       line)
            y += sub_fm.height()


def _wrap_lines(text: str, fm, width: int, most: int) -> List[str]:
    """`text` in lines of at most `width` pixels, `most` of them (the last
    elided when it doesn't fit)."""
    words, lines, line = (text or "").split(), [], ""
    for word in words:
        trial = f"{line} {word}".strip()
        if not line or fm.horizontalAdvance(trial) <= width:
            line = trial
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    if len(lines) > most:
        lines = lines[:most - 1] + [" ".join(lines[most - 1:])]
    return [fm.elidedText(t, Qt.ElideRight, width) for t in lines]


class SourceCard(RadioCard):
    """'From same file' / 'From new file' in the add-layer card."""

    H = 56

    def __init__(self, icon_name: str, title: str, subtitle: str, parent=None):
        super().__init__(parent)
        self._icon = icons.pixmap(icon_name, T.TEXT, 24) if icon_name else None
        self._title = title
        self._subtitle = subtitle
        self.setFixedHeight(self.H)
        self.setMinimumWidth(220)
        self.setAccessibleName(title)

    def sizeHint(self) -> QSize:
        return QSize(340, self.H)

    def paint_content(self, p: QPainter, r: QRectF, checked: bool):
        cy = r.center().y()
        self.paint_radio(p, QPointF(r.left() + 24, cy), checked, radius=8)
        x = r.left() + 46
        if self._icon is not None:
            p.drawPixmap(QPointF(x, cy - 12), self._icon)
            x += 36
        width = r.right() - x - 12
        title_font = sized_font(self.font(), T.FS, QFont.DemiBold)
        p.setFont(title_font)
        p.setPen(QColor(T.TEXT))
        p.drawText(QRectF(x, cy - 19, width, 19), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(title_font).elidedText(self._title, Qt.ElideRight, int(width)))
        sub_font = sized_font(self.font(), T.FS_SMALL + 1)
        p.setFont(sub_font)
        p.setPen(QColor(T.TEXT_MUTED))
        p.drawText(QRectF(x, cy + 1, width, 18), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(sub_font).elidedText(self._subtitle, Qt.ElideRight, int(width)))


# ---------------------------------------------------------------------------
# A type-in number box (not a spinbox: no up/down arrows to click)
# ---------------------------------------------------------------------------
class IntField(QLineEdit):
    """A plain type-in integer box: no spinner arrows, just type a number and
    press Enter or click away. Clamps to [lo, hi] and reverts on anything
    unparseable; what's on screen always matches the value in use."""

    valueEdited = Signal(int)

    def __init__(self, value: int, lo: int, hi: int, suffix: str = "", width: int = 70,
                parent=None):
        super().__init__(parent)
        self._lo, self._hi, self._suffix = lo, hi, suffix
        self._value = max(lo, min(hi, int(value)))
        self.setFixedWidth(width)
        self.setFixedHeight(T.CTRL_H)
        self.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.setText(self._format(self._value))
        self.editingFinished.connect(self._commit)

    def _format(self, v: int) -> str:
        return f"{v:,d}{self._suffix}"

    def value(self) -> int:
        return self._value

    def set_value(self, v: int):
        self._value = max(self._lo, min(self._hi, int(v)))
        if not self.hasFocus():
            self.setText(self._format(self._value))

    def _commit(self):
        text = self.text().strip()
        if self._suffix and text.endswith(self._suffix):
            text = text[:-len(self._suffix)]
        text = text.strip().replace(",", "")
        try:
            v = max(self._lo, min(self._hi, int(round(float(text)))))
        except ValueError:
            v = self._value
        changed = v != self._value
        self._value = v
        self.setText(self._format(v))
        if changed:
            self.valueEdited.emit(v)


# ---------------------------------------------------------------------------
# Switch and color button (the Map tab's controls)
# ---------------------------------------------------------------------------
class Switch(QAbstractButton):
    """A small on/off pill. Checkable; emits toggled(bool)."""

    W, H = 34, 20

    def __init__(self, checked: bool = False, tooltip: str = "", parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(self.W, self.H)
        self.setToolTip(tooltip)
        self.setFocusPolicy(Qt.StrongFocus)

    def sizeHint(self) -> QSize:
        return QSize(self.W, self.H)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on = self.isChecked()
        track = QColor(T.ACCENT if on else getattr(T, "SWITCH_OFF", "#C9D2DF"))
        if not self.isEnabled():
            track.setAlpha(110)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(Qt.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        d = r.height() - 4
        x = r.right() - d - 2 if on else r.left() + 2
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(QRectF(x, r.top() + 2, d, d))
        if self.hasFocus():
            ring = QColor(T.ACCENT)
            ring.setAlpha(80)
            p.setPen(QPen(ring, 2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r, r.height() / 2, r.height() / 2)


ROLE_NAME = Qt.UserRole
ROLE_LONG = Qt.UserRole + 1
ROLE_UNITS = Qt.UserRole + 2
ROLE_REASON = Qt.UserRole + 3
#: A right-hand note shown whether or not the row is enabled (e.g. "needs
#: Plot as: Section" for a variable that's fine, just not as a map) — takes
#: over from ROLE_REASON / ROLE_UNITS when set.
ROLE_HINT = Qt.UserRole + 4
ROLE_HEADER = Qt.UserRole + 10     # group heading rows: '3-D  (time, lat, lon)'
#: The header is "Section / Hovmöller only": painted in the warning color,
#: so it reads as "these can't be a map" at a glance rather than blending in
#: with the ordinary 2-D/3-D/… group headings.
ROLE_HEADER_WARN = Qt.UserRole + 11


class _VariableDelegate(QStyledItemDelegate):
    """Rows of 'name   long name ........ units'. Unplottable rows are greyed
    and say why on the right, instead of disappearing from the list."""

    ROW_H = 30

    def paint(self, p: QPainter, option, index):
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        enabled = bool(index.flags() & Qt.ItemIsEnabled)
        lit = bool(option.state & QStyle.State_Selected) or bool(option.state & QStyle.State_MouseOver)
        r = QRectF(option.rect)
        header = index.data(ROLE_HEADER)
        if header:
            warn = bool(index.data(ROLE_HEADER_WARN))
            head_font = sized_font(option.font, T.FS_SMALL, QFont.Bold)
            p.setFont(head_font)
            p.setPen(QColor(T.WARNING if warn else T.TEXT_MUTED))
            p.drawText(r.adjusted(10, 4, -10, 0), Qt.AlignLeft | Qt.AlignVCenter, header)
            p.setPen(QPen(QColor(T.WARNING if warn else T.CARD_BORDER), 1))
            y = r.top() + 2.5
            if index.row() > 0:
                p.drawLine(QPointF(r.left() + 8, y), QPointF(r.right() - 8, y))
            p.restore()
            return
        if lit and enabled:
            path = QPainterPath()
            path.addRoundedRect(r.adjusted(0, 1, 0, -1), 4, 4)
            p.fillPath(path, QColor(T.ACCENT_ROW))

        name = index.data(ROLE_NAME) or index.data(Qt.DisplayRole) or ""
        long_name = index.data(ROLE_LONG) or ""
        hint = index.data(ROLE_HINT) or ""
        right = hint or ((index.data(ROLE_REASON) or "") if not enabled
                        else (index.data(ROLE_UNITS) or ""))
        area = r.adjusted(12, 0, -12, 0)

        small = sized_font(option.font, T.FS_SMALL)
        right_w = 0
        if right:
            p.setFont(small)
            p.setPen(QColor(T.TEXT_FAINT))
            right = QFontMetrics(small).elidedText(right, Qt.ElideRight, 180)
            right_w = QFontMetrics(small).horizontalAdvance(right) + 18
            p.drawText(area, Qt.AlignRight | Qt.AlignVCenter, right)

        name_font = sized_font(option.font, T.FS, QFont.DemiBold if enabled else QFont.Normal)
        p.setFont(name_font)
        p.setPen(QColor(T.TEXT if enabled else T.TEXT_FAINT))
        p.drawText(area, Qt.AlignLeft | Qt.AlignVCenter, name)

        if long_name:
            name_w = QFontMetrics(name_font).horizontalAdvance(name) + 12
            rest = area.adjusted(name_w, 0, -right_w, 0)
            long_font = sized_font(option.font, T.FS_SMALL + 1)
            p.setFont(long_font)
            p.setPen(QColor(T.TEXT_MUTED if enabled else T.TEXT_FAINT))
            p.drawText(rest, Qt.AlignLeft | Qt.AlignVCenter,
                       QFontMetrics(long_font).elidedText(long_name, Qt.ElideRight, max(0, int(rest.width()))))
        p.restore()

    def sizeHint(self, option, index) -> QSize:
        if index.data(ROLE_HEADER):
            return QSize(260, 26)
        return QSize(260, self.ROW_H)


class StepCombo(QComboBox):
    """A dropdown of time steps ("Step 1000 – 2083-04-16") that can be typed in:
    a step number (1000, or "step 1000") jumps to that step, other text to the
    first step whose label has it (a date: 1981-01). Enter or leaving the box
    jumps; text that matches nothing puts the chosen step back.

    fit_to_items() widens it to its longest label (a large step number and a
    date are not cut off).

    Borrowed: an editable QComboBox with NoInsert and no completer, as Qt's
    combo-box docs describe (https://doc.qt.io/qt-6/qcombobox.html#details,
    insertPolicy, setCompleter)."""

    MIN_W = 240

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(T.CTRL_H)
        self.setMinimumWidth(self.MIN_W)
        self.setMaxVisibleItems(18)
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.NoInsert)
        try:
            self.setCompleter(None)
        except TypeError:                      # (a binding that wants a completer object)
            pass
        edit = self.lineEdit()
        if edit is not None:
            edit.setPlaceholderText("Type a step number")
            edit.editingFinished.connect(lambda: self.jump(edit.text()))

    def index_for(self, text: str) -> int:
        """The step `text` names: a step number (1-based), or the first label
        that contains it; -1 for none."""
        import re
        t = (text or "").strip()
        if not t or self.count() == 0:
            return -1
        for i in range(self.count()):          # the label itself, unchanged
            if self.itemText(i) == t:
                return i
        m = re.fullmatch(r"(?i)(?:step\s*)?(\d+)", t)
        if m:
            return min(max(int(m.group(1)) - 1, 0), self.count() - 1)
        low = t.lower()
        for i in range(self.count()):
            if low in self.itemText(i).lower():
                return i
        return -1

    def jump(self, text: str) -> int:
        """Choose the step `text` names (see index_for); the label shown again."""
        i = self.index_for(text)
        if i >= 0:
            self.setCurrentIndex(i)
        edit = self.lineEdit()
        if edit is not None and 0 <= self.currentIndex() < self.count():
            edit.setText(self.itemText(self.currentIndex()))
        return i

    def fit_to_items(self) -> None:
        """As wide as its longest label, with room for the arrow."""
        longest = max((self.itemText(i) for i in range(self.count())), key=len, default="")
        fm = QFontMetrics(sized_font(self.font(), T.FS))   # (the stylesheet's size)
        need = fm.horizontalAdvance(longest) + 10 + 30 + 18 + 16
        self.setMinimumWidth(max(self.MIN_W, need))


class StepPicker(QWidget):
    """A timestep chosen as on Load Data: a list of the steps that can be typed
    in (StepCombo: a step number or a date) and, beside it, a "Step N" box with
    arrows, the two kept together. With a combo box's calls (clear, addItems,
    count, currentIndex, setCurrentIndex, fit_to_items, currentIndexChanged),
    so it stands in where a step list was.

    Borrowed: the pairing of Load Data's Timestep list and its QSpinBox
    (app/load_page.py), and QSpinBox keyboard tracking off so typing 150 does
    not visit 1 and 15 (https://doc.qt.io/qt-6/qabstractspinbox.html#keyboardTracking-prop)."""

    currentIndexChanged = Signal(int)

    SPIN_W = 130

    def __init__(self, parent=None):
        from PySide6.QtWidgets import QAbstractSpinBox, QSpinBox
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.combo = StepCombo()
        self.combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.spin = QSpinBox()
        self.spin.setFixedHeight(T.CTRL_H)
        self.spin.setMinimumWidth(self.SPIN_W)
        self.spin.setPrefix("Step ")
        self.spin.setKeyboardTracking(False)
        self.spin.setButtonSymbols(QAbstractSpinBox.UpDownArrows)
        self.spin.setToolTip("Type a step number and press Enter, or use the arrows")
        lay.addWidget(self.combo, 1)
        lay.addWidget(self.spin)
        self.combo.currentIndexChanged.connect(self._from_combo)
        self.spin.valueChanged.connect(self._from_spin)

    def _from_combo(self, i: int) -> None:
        if i < 0:
            return
        blocked = self.spin.blockSignals(True)
        self.spin.setValue(i + 1)
        self.spin.blockSignals(blocked)
        self.currentIndexChanged.emit(i)

    def _from_spin(self, value: int) -> None:
        i = int(value) - 1
        if not 0 <= i < self.combo.count():
            return
        blocked = self.combo.blockSignals(True)
        self.combo.setCurrentIndex(i)
        self.combo.blockSignals(blocked)
        self.currentIndexChanged.emit(i)

    # -- a combo box's calls -----------------------------------------------------------
    def clear(self) -> None:
        self.combo.clear()
        self.spin.setRange(1, 1)

    def addItems(self, labels) -> None:                 # noqa: N802 - Qt's name
        self.combo.addItems(list(labels))
        self.spin.setRange(1, max(1, self.combo.count()))

    def count(self) -> int:
        return self.combo.count()

    def itemText(self, i: int) -> str:                  # noqa: N802
        return self.combo.itemText(i)

    def currentIndex(self) -> int:                      # noqa: N802
        return self.combo.currentIndex()

    def setCurrentIndex(self, i: int) -> None:          # noqa: N802
        """Both show step `i`; currentIndexChanged once (unless signals are blocked)."""
        for w in (self.combo, self.spin):
            w.blockSignals(True)
        self.combo.setCurrentIndex(i)
        if i >= 0:
            self.spin.setValue(i + 1)
        for w in (self.combo, self.spin):
            w.blockSignals(False)
        if i >= 0 and not self.signalsBlocked():
            self.currentIndexChanged.emit(i)

    def fit_to_items(self) -> None:
        self.combo.fit_to_items()

    def setToolTip(self, tip: str) -> None:             # noqa: N802
        self.combo.setToolTip(tip)

    def toolTip(self) -> str:                           # noqa: N802
        return self.combo.toolTip()

    def setEnabled(self, on: bool) -> None:             # noqa: N802
        super().setEnabled(on)
        self.combo.setEnabled(on)
        self.spin.setEnabled(on)


def add_group_header(combo: QComboBox, text: str) -> int:
    """A heading row in a dropdown (bold, muted, a line above it; not
    selectable), drawn by group_delegate. Returns its row."""
    combo.addItem("")
    h = combo.count() - 1
    combo.setItemData(h, text, ROLE_HEADER)
    try:
        item = combo.model().item(h)
        if item is not None:
            item.setEnabled(False)
            item.setSelectable(False)
    except Exception:                          # noqa: BLE001 - a model without items
        pass
    return h


def group_delegate(combo: QComboBox) -> None:
    """Draw `combo`'s list with group headings (add_group_header): the
    Variable list's delegate, kept with the combo."""
    try:
        combo._group_delegate = _VariableDelegate(combo)
        combo.setItemDelegate(combo._group_delegate)
    except Exception:                          # noqa: BLE001 - drawn as plain rows
        pass


class VariableCombo(QComboBox):
    """Variable dropdown showing 'tas   (near-surface air temperature)'."""

    POPUP_MAX_W = 700

    def __init__(self, placeholder: str = "Select a variable…", parent=None):
        super().__init__(parent)
        self._placeholder = placeholder
        self._badge = ""
        self.setFixedHeight(T.CTRL_H)
        self.setMaxVisibleItems(16)
        self.setMinimumContentsLength(12)
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._delegate = _VariableDelegate(self)
        self.setItemDelegate(self._delegate)

    # -- content -------------------------------------------------------------
    def set_variables(self, variables: List, current: Optional[str] = None,
                      only: Optional[List[str]] = None, auto_first: bool = True,
                      grouped: bool = False, usable=None, category=None) -> str:
        """Fill from VarInfo objects without emitting. Returns the selection.

        `only`, when given, limits the list to those names (the V-component
        picker shows only variables on the same grid). With `auto_first`
        off, an unknown `current` leaves the box on its placeholder instead
        of silently picking the first entry. `category(var)`, when given,
        can put a variable under a group of its own (e.g. "Section /
        Hovmöller only" for one that can't be a map but isn't unusable)
        instead of its plain dim_group; such a variable stays selectable,
        with a hint on the right instead of being greyed out.
        """
        def group_of(var):
            g = category(var) if category is not None else None
            return g if g is not None else getattr(var, "dim_group", "Other")

        blocked = self.blockSignals(True)
        try:
            self.clear()
            shown = [v for v in variables if only is None or v.name in only]
            groups = {}
            if grouped:
                # Grouped by how many dimensions they have, each group headed.
                for var in shown:
                    groups.setdefault(group_of(var), []).append(var)
                if len(groups) > 1:
                    shown = [v for g in sorted(groups, key=dm.dim_group_sort_key)
                            for v in groups.get(g, [])]
                else:
                    groups = {}
            last_group = None
            for var in shown:
                group = group_of(var)
                if groups and group != last_group:
                    last_group = group
                    self.addItem("")
                    h = self.count() - 1
                    self.setItemData(h, f"{group.upper()}  ·  {dm.dim_group_note(group)}"
                                        f"  ·  {len(groups[group])}", ROLE_HEADER)
                    if group == dm.SECTION_ONLY_GROUP:
                        self.setItemData(h, True, ROLE_HEADER_WARN)
                    item = self.model().item(h)
                    if item is not None:
                        item.setEnabled(False)
                        item.setSelectable(False)
                self.addItem(var.name)
                i = self.count() - 1
                self.setItemData(i, var.name, ROLE_NAME)
                self.setItemData(i, var.long_name, ROLE_LONG)
                from esdtools.core.unit_text import shown
                self.setItemData(i, shown(var.units), ROLE_UNITS)
                dims = " × ".join(f"{d} {s}" for d, s in zip(var.dims, var.shape, strict=True))
                tip = f"{var.name}: {var.long_name}" if var.long_name else var.name
                tip += f"\n{dims}" if dims else ""
                ok, why = usable(var) if usable is not None else (var.plottable, var.reason)
                if group == dm.SECTION_ONLY_GROUP:
                    # Not unusable, just not this way: stays clickable, and
                    # shows its units on the right like any other row — the
                    # (now colored) group heading above already says why
                    # it's grouped apart, so the row itself doesn't repeat it.
                    tip += "\nNeeds Plot as: Section or Hovmöller, not Map."
                elif not ok:
                    self.setItemData(i, why, ROLE_REASON)
                    tip += f"\nCan't be drawn this way: {why}"
                    item = self.model().item(i)
                    if item is not None:
                        item.setEnabled(False)
                self.setItemData(i, tip, Qt.ToolTipRole)
            self.setCurrentIndex(-1)
            if current and not self.select_name(current):
                current = None
            if not current and auto_first:
                first = next((i for i in range(self.count()) if self.is_selectable(i)), -1)
                self.setCurrentIndex(first)
        finally:
            self.blockSignals(blocked)
        self.update()
        return self.current_name()

    def is_selectable(self, index: int) -> bool:
        item = self.model().item(index) if hasattr(self.model(), "item") else None
        return item is not None and item.isEnabled() and not self.itemData(index, ROLE_HEADER)

    def current_name(self) -> str:
        i = self.currentIndex()
        return (self.itemData(i, ROLE_NAME) or "") if i >= 0 else ""

    def select_name(self, name: str) -> bool:
        i = self.findData(name, ROLE_NAME)
        if i >= 0 and self.is_selectable(i):
            self.setCurrentIndex(i)
            return True
        return False

    def set_placeholder(self, text: str):
        self._placeholder = text
        self.update()

    def set_badge(self, text: str):
        """A small tag in front of the name: 'U' and 'V' for vector components."""
        self._badge = text
        self.update()

    # -- painting ------------------------------------------------------------
    def paintEvent(self, event):
        p = QStylePainter(self)
        opt = QStyleOptionComboBox()
        self.initStyleOption(opt)
        opt.currentText = ""
        opt.currentIcon = QIcon()
        p.drawComplexControl(QStyle.CC_ComboBox, opt)

        area = QRectF(self.rect()).adjusted(11, 0, -36, 0)
        if self._badge:
            badge_font = sized_font(self.font(), 11, QFont.Bold)
            bw = QFontMetrics(badge_font).horizontalAdvance(self._badge) + 12
            box = QRectF(area.left(), area.center().y() - 9, bw, 18)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.ACCENT_ROW))
            p.drawRoundedRect(box, 4, 4)
            p.setPen(QColor(T.ACCENT))
            p.setFont(badge_font)
            p.drawText(box, Qt.AlignCenter, self._badge)
            area = area.adjusted(bw + 8, 0, 0, 0)
        i = self.currentIndex()
        if i < 0:
            p.setPen(QColor(T.TEXT_FAINT))
            p.setFont(self.font())
            p.drawText(area, Qt.AlignLeft | Qt.AlignVCenter,
                       self.fontMetrics().elidedText(self._placeholder, Qt.ElideRight, int(area.width())))
            return
        name = self.itemData(i, ROLE_NAME) or self.itemText(i)
        long_name = self.itemData(i, ROLE_LONG) or ""
        enabled = self.isEnabled()
        p.setFont(self.font())
        p.setPen(QColor(T.TEXT if enabled else T.TEXT_FAINT))
        p.drawText(area, Qt.AlignLeft | Qt.AlignVCenter, name)
        if long_name:
            offset = self.fontMetrics().horizontalAdvance(name) + 10
            rest = area.adjusted(offset, 0, 0, 0)
            small = sized_font(self.font(), T.FS_SMALL + 1)
            p.setFont(small)
            p.setPen(QColor(T.TEXT_MUTED if enabled else T.TEXT_FAINT))
            p.drawText(rest, Qt.AlignLeft | Qt.AlignVCenter,
                       QFontMetrics(small).elidedText(f"({long_name})", Qt.ElideRight,
                                                      max(0, int(rest.width()))))

    def showPopup(self):
        """Make the list wide enough for long names; the closed box is narrow."""
        name_fm = QFontMetrics(sized_font(self.font(), T.FS, QFont.DemiBold))
        long_fm = QFontMetrics(sized_font(self.font(), T.FS_SMALL + 1))
        widest = 0
        for i in range(self.count()):
            w = (name_fm.horizontalAdvance(self.itemData(i, ROLE_NAME) or "")
                 + long_fm.horizontalAdvance(self.itemData(i, ROLE_LONG) or "")
                 + long_fm.horizontalAdvance(self.itemData(i, ROLE_UNITS)
                                             or self.itemData(i, ROLE_REASON) or ""))
            widest = max(widest, w)
        self.view().setMinimumWidth(max(self.width(), min(widest + 80, self.POPUP_MAX_W)))
        super().showPopup()


# ---------------------------------------------------------------------------
# A short message over a window ("Map applied to Plot Studio")
# ---------------------------------------------------------------------------
def show_toast(widget: QWidget, text: str, ms: int = 3500) -> Optional[QLabel]:
    """`text` in a rounded bubble near the top of `widget`'s page, for `ms`
    milliseconds; clicks go through it. The last one replaces any before."""
    if widget is None:
        return None
    host = widget
    old = getattr(host, "_toast", None)
    if old is not None:
        try:
            old.deleteLater()
        except RuntimeError:
            pass
    label = QLabel(text, host)
    label.setObjectName("Toast")
    label.setAttribute(Qt.WA_TransparentForMouseEvents)
    label.setStyleSheet(f"QLabel#Toast {{ background: {T.ACCENT}; color: {T.ON_ACCENT}; "
                        f"border-radius: 10px; padding: 10px 18px; font-size: {T.FS}px; "
                        "font-weight: 600; }")
    label.adjustSize()
    try:
        x = max(8, (host.width() - label.width()) // 2)
        label.move(x, 14)
    except Exception:                          # noqa: BLE001 - a stand-in widget
        pass
    label.show()
    label.raise_()
    host._toast = label

    def gone():
        try:
            if getattr(host, "_toast", None) is label:
                host._toast = None
            label.deleteLater()
        except RuntimeError:
            pass

    QTimer.singleShot(ms, gone)
    return label


class FormulaBox(QPlainTextEdit):
    """A box to type a formula in: several lines tall, so a long one wraps
    rather than scrolling out of sight, in a typewriter font so brackets
    line up. One formula, so Enter doesn't start a new line (it goes to the
    window: Make it). Used like a QLineEdit: text(), setText(), insert(),
    and `edited(str)` as the text changes."""

    edited = Signal(str)

    def __init__(self, text: str = "", lines: int = 3, parent=None):
        super().__init__(parent)
        self.setObjectName("Formula")
        self.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        self.setTabChangesFocus(True)
        font = QFont("Menlo")
        font.setStyleHint(QFont.Monospace)
        font.setPixelSize(T.FS + 1)
        self.setFont(font)
        line = QFontMetrics(font).lineSpacing() or (T.FS + 6)
        self.setFixedHeight(int(lines * line + 22))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.textChanged.connect(lambda: self.edited.emit(self.text()))
        if text:
            self.setPlainText(text)

    def text(self) -> str:
        return self.toPlainText()

    def setText(self, text: str):
        self.setPlainText(text or "")

    def insert(self, text: str):
        self.insertPlainText(text)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            event.ignore()                     # (the window's default button)
            return
        super().keyPressEvent(event)
