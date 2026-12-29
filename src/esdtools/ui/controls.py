"""
controls.py

The shared controls every tool builds its panels from: labels, ghost and
primary buttons, dropdowns, cards, number fields, sliders, date/time fields,
segmented rows, toggle chips, color swatches and the shade-grid picker.
Styled by studio_theme (and so by the interface theme). Projection Studio's
controls.py is this module plus its projection picker.
"""
from __future__ import annotations

import datetime as _dt
import keyword
import math
import re
from typing import Any, List, Optional, Sequence, Tuple

from PySide6.QtCore import (
    QDate, QEvent, QObject, QRegularExpression, Qt, QTime, QTimer, Signal,
)
from PySide6.QtGui import (
    QColor, QFont, QFontMetrics, QPalette, QSyntaxHighlighter, QTextCharFormat,
)
from PySide6.QtWidgets import (
    QAbstractSpinBox, QComboBox, QDateEdit, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QPlainTextEdit, QPushButton, QSizePolicy, QSlider, QTimeEdit, QVBoxLayout,
    QWidget,
)

from esdtools.ui import colors as cl
from esdtools.ui import studio_theme as T


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


# ---------------------------------------------------------------------------
# Tiny factories
# ---------------------------------------------------------------------------
def label(text: str, style: str = T.LABEL, wrap: bool = False) -> QLabel:
    w = QLabel(text)
    w.setStyleSheet(style)
    w.setWordWrap(wrap)
    return w


class ElidedLabel(QLabel):
    """One line of text, cut with "…" to the room it has (the whole text in
    its tooltip): it never makes its row wider."""

    def __init__(self, text: str = "", style: str = T.LABEL_SMALL, parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QSizePolicy
        self._full = ""
        self.setStyleSheet(style)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setMinimumWidth(0)
        self.set_full_text(text)

    def full_text(self) -> str:
        return self._full

    def set_full_text(self, text: str) -> None:
        self._full = str(text or "")
        self.setToolTip(self._full)
        self._fit()

    def sizeHint(self):                        # noqa: N802 - Qt's name
        """As tall as one line; as wide as the whole text (it gives way)."""
        from PySide6.QtCore import QSize
        fm = self.fontMetrics()
        return QSize(fm.horizontalAdvance(self._full) + 2, super().sizeHint().height())

    def resizeEvent(self, event):              # noqa: N802 - Qt's name
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        try:
            from PySide6.QtCore import Qt as _Qt
            width = max(0, self.contentsRect().width())
            shown = self.fontMetrics().elidedText(self._full, _Qt.ElideRight, width) \
                if width else self._full
        except Exception:                      # noqa: BLE001 - (a stand-in Qt)
            shown = self._full
        if shown != self.text():
            QLabel.setText(self, shown)


def button_text(text: str) -> str:
    """A button's text with each single "&" doubled: Qt takes "&" to mark a
    keyboard shortcut (and underlines the next letter); "&&" shows one."""
    import re
    return re.sub(r"(?<!&)&(?!&)", "&&", text or "")


class _FitText(QObject):
    """Keeps a button's words at the one button size (T.BUTTON_FS), and
    smaller only when they wouldn't fit its width (down to T.BUTTON_MIN_FS).
    It rewrites the font-size in the button's own style sheet, so it works
    with any style (ghost, chip, danger); call refit() after restyling."""

    def __init__(self, btn: QPushButton, pad_x: int):
        super().__init__(btn)
        self.btn, self.pad_x = btn, pad_x
        btn.installEventFilter(self)

    def eventFilter(self, obj, event):                      # noqa: N802 - Qt's name
        if event.type() in (QEvent.Resize, QEvent.Show):
            self.refit()
        return False

    def need(self, px: int) -> int:
        """The width the words need at `px` (with the icon, padding, border)."""
        btn = self.btn
        font = QFont(btn.font())
        font.setPixelSize(px)
        font.setBold(bool(getattr(btn, "_fit_bold", False)))
        w = QFontMetrics(font).horizontalAdvance(btn.text().replace("&&", "&"))
        if not btn.icon().isNull():
            w += btn.iconSize().width() + 6
        return int(w + 2 * self.pad_x + 10)                # (the border and a little air)

    def size_px(self) -> int:
        width = self.btn.width()
        for px in range(T.BUTTON_FS, T.BUTTON_MIN_FS - 1, -1):
            if self.need(px) <= width:
                return px
        return T.BUTTON_MIN_FS

    def refit(self) -> None:
        btn = self.btn
        try:
            if btn.sizePolicy().horizontalPolicy() != QSizePolicy.Expanding:
                # A button that takes its own width grows to fit its words at
                # the full size (measured now, in the font it is drawn with:
                # the style sheet's family can be wider than the font it had
                # when it was made), rather than shrinking them.
                need = self.need(T.BUTTON_FS)
                if btn.maximumWidth() < need:
                    btn.setMaximumWidth(need)
                if btn.minimumWidth() < need:
                    btn.setMinimumWidth(need)
                px = T.BUTTON_FS
            else:
                px = self.size_px() if btn.width() > 0 else T.BUTTON_FS
        except Exception:                                   # noqa: BLE001 - as it is
            return
        qss = self.btn.styleSheet() or ""
        new = re.sub(r"font-size:\s*\d+px", f"font-size: {px}px", qss)
        if new != qss:
            self.btn.setStyleSheet(new)


def fit_text(btn: QPushButton, pad_x: int = T.GHOST_PAD_X) -> QPushButton:
    """`btn`'s words at the one button size (T.BUTTON_FS). A button that
    takes its own width is made wide enough for them; one that shares a row
    (Expanding: chips, segments) keeps them at that size while there's room,
    and only then smaller (_FitText). Returns the button."""
    try:
        fit = btn._fit_text = _FitText(btn, pad_x)
        need = fit.need(T.BUTTON_FS)
        if btn.sizePolicy().horizontalPolicy() != QSizePolicy.Expanding:
            # Wider rather than smaller words (never squeezed below them).
            btn.setMinimumWidth(max(btn.minimumWidth(), need))
        elif btn.minimumWidth() <= 0:
            btn.setMinimumWidth(fit.need(T.BUTTON_MIN_FS))
    except Exception:                                       # noqa: BLE001 - (a stand-in Qt)
        pass
    return btn


def refit_text(btn: QPushButton) -> None:
    """After a button's style sheet is set again: its words fitted again."""
    fit = getattr(btn, "_fit_text", None)
    if fit is not None:
        fit.refit()


def ghost_button(text: str, slot=None, tip: str = "", width: Optional[int] = None,
                 height: int = T.UI_CTRL_H, pad_x: int = T.GHOST_PAD_X) -> QPushButton:
    btn = QPushButton(button_text(text))
    btn.setStyleSheet(T.ghost_qss(pad_x=pad_x))
    btn.setFixedHeight(height)
    btn.setCursor(Qt.PointingHandCursor)
    if width:
        btn.setMinimumWidth(width)
    if tip:
        btn.setToolTip(tip)
    if slot:
        btn.clicked.connect(slot)
    return btn


def danger_button(text: str, slot=None, tip: str = "") -> QPushButton:
    """Outlined in the danger color: for leaving without saving."""
    btn = QPushButton(button_text(text))
    btn.setStyleSheet(T.DANGER_BUTTON)
    btn.setFixedHeight(T.UI_CTRL_H)
    btn.setCursor(Qt.PointingHandCursor)
    if tip:
        btn.setToolTip(tip)
    if slot:
        btn.clicked.connect(slot)
    return btn


def danger_style(btn: QPushButton) -> QPushButton:
    """An outlined button in the danger color, keeping its own size and shape:
    every button that resets, clears or deletes. Call it after the button's
    own setStyleSheet. Returns the button."""
    btn.setStyleSheet((btn.styleSheet() or "") + T.DANGER_OUTLINE)
    btn.setProperty("danger", True)
    try:
        resets = str(btn.text()).replace("&", "").strip().startswith(("Reset", "Restore"))
    except Exception:                                       # noqa: BLE001
        resets = False
    if resets and not btn.property("resetIcon"):
        reset_icon(btn)                        # (↺: every reset says so the same way)
    return btn


from esdtools.ui.hover_icon import HoverIcon  # noqa: E402,F401


#: Resets carry ↺ (an arrow going round: back to the start); removing and
#: deleting carry the bin. Exits carry neither.
RESET_ICON = "rotate"


def reset_icon(btn: QPushButton, hover: str = "") -> QPushButton:
    """↺ before a reset button's words, red as they are, and the hover's
    color (the words' on the red fill) while the pointer is over it; the
    button made as much wider. Returns the button."""
    try:
        HoverIcon(btn, RESET_ICON, T.DANGER, hover or T._pal("#1B1B22"))
        btn.setMinimumWidth(btn.minimumWidth() + 20)
        btn.setProperty("resetIcon", True)
    except Exception:                                       # noqa: BLE001 - (a stand-in Qt)
        pass
    return btn


def primary_button(text: str, slot=None, tip: str = "") -> QPushButton:
    btn = QPushButton(button_text(text))
    btn.setStyleSheet(T.PRIMARY_BUTTON)
    btn.setFixedHeight(T.UI_CTRL_H)
    btn.setCursor(Qt.PointingHandCursor)
    if tip:
        btn.setToolTip(tip)
    if slot:
        btn.clicked.connect(slot)
    return btn


def dark_button(text: str, slot=None, tip: str = "", pad_x: int = 20) -> QPushButton:
    """A button in the sidebar's dark colors (ui/theme.sidebar_button_qss):
    for buttons that go somewhere else (Back to layers, the Studios)."""
    from esdtools.ui import theme as _theme
    btn = QPushButton(button_text(text))
    btn.setStyleSheet(_theme.sidebar_button_qss(font_size=T.UI_FS, pad_x=pad_x))
    btn.setFixedHeight(T.UI_CTRL_H)
    btn.setCursor(Qt.PointingHandCursor)
    if tip:
        btn.setToolTip(tip)
    if slot:
        btn.clicked.connect(slot)
    return btn


def style_popup(combo: QComboBox):
    view = combo.view()
    view.setStyleSheet(T.VIEW_POPUP)
    pal = view.palette()
    pal.setColor(QPalette.Disabled, QPalette.Text, QColor(T.MUTED))
    view.setPalette(pal)


def compact_combo(box: QComboBox, min_chars: int = 6):
    """Stop a combo from demanding the width of its longest entry.

    By default a QComboBox's minimum width is its longest item, and inside a
    fixed-width sidebar that pushes the whole column wider than the panel,
    clipping everything on the right. The closed combo now fits the space it
    is given, and the open list is sized to its contents instead.
    """
    box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    box.setMinimumContentsLength(min_chars)
    box.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    fit_popup_width(box)


def fit_popup_width(box: QComboBox):
    view = box.view()
    widest = max((box.fontMetrics().horizontalAdvance(box.itemText(i))
                  for i in range(box.count())), default=0)
    view.setMinimumWidth(widest + 48)


def share_row(buttons, font_px: int = T.UI_FS, pad_x: int = 12, layout=None) -> List[int]:
    """Buttons side by side in one row: each at least as wide as its own text
    (semibold, `font_px`, with `pad_x` either side), and the row's width shared
    in proportion to those widths, so a longer label gets more room and none
    is cut. Added to `layout` with those stretches when given. Returns the
    widths needed.

    Borrowed: QFontMetrics.horizontalAdvance for the text's width
    (https://doc.qt.io/qt-6/qfontmetrics.html#horizontalAdvance) and
    QBoxLayout stretch factors (https://doc.qt.io/qt-6/qboxlayout.html#addWidget)."""
    out = []
    for b in buttons:
        f = QFont(b.font())
        f.setPixelSize(int(font_px))
        f.setWeight(QFont.DemiBold)
        try:
            text_w = int(QFontMetrics(f).horizontalAdvance(b.text().replace("&&", "&")))
        except Exception:                      # noqa: BLE001 - a rough width
            text_w = 0
        if text_w <= 0:
            text_w = 9 * len(b.text())         # (no font measured: a rough width)
        need = int(text_w * 1.06) + 2 * pad_x + 6   # a little slack for the font drawn
        b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        b.setMinimumWidth(need)
        out.append(need)
    if layout is not None:
        for b, need in zip(buttons, out, strict=True):
            layout.addWidget(b, max(1, need))
    return out


def busy_click(button: QPushButton, busy_text: str, action):
    """A click handler for a button whose work takes a moment (opening a
    Studio): the button reads `busy_text`, greyed, with a busy cursor, until
    `action()` is done. The work starts once that has been drawn. `action`
    may return a number of milliseconds to stay busy after it returns (for
    a window that opens in a program of its own)."""
    from PySide6.QtWidgets import QApplication

    def restore(text: str):
        try:
            button.setText(text)
            button.setEnabled(True)
        except RuntimeError:
            pass                          # the button was deleted meanwhile
        try:
            QApplication.restoreOverrideCursor()
        except Exception:                 # noqa: BLE001 - no cursor to restore
            pass

    def run(text: str):
        hold = 0
        try:
            hold = action()
        finally:
            if isinstance(hold, (int, float)) and not isinstance(hold, bool) and hold > 0:
                QTimer.singleShot(int(hold), lambda: restore(text))
            else:
                restore(text)

    def click(*_a):
        if getattr(button, "_busy_text", None) == button.text():
            return                        # already busy
        text = button.text()
        button._busy_text = busy_text
        button.setText(busy_text)
        button.setEnabled(False)
        try:
            QApplication.setOverrideCursor(Qt.WaitCursor)
        except Exception:                 # noqa: BLE001
            pass
        # A moment for the new text to be drawn before the work holds the window.
        QTimer.singleShot(30, lambda: run(text))

    return click


def enter_stays_in_fields(dialog: QWidget) -> None:
    """Enter in a dialog's field commits the field, and nothing else.

    In a QDialog every push button is an "auto default" one, and when the
    dialog shows, the first of them becomes its default button: Enter then
    clicks it, wherever the cursor is. In the Hatching window that first
    button was the "/" pattern, so typing a density and pressing Enter also
    put the pattern back to "/". Called when a dialog shows (its buttons are
    all made by then)."""
    for button in dialog.findChildren(QPushButton):
        button.setAutoDefault(False)
        button.setDefault(False)


def setting_row(grid: QGridLayout, text: str, widget: QWidget, tip: str = "") -> None:
    """One row of a Settings page's grid: its name, the control, and what it
    does (also the control's tooltip). Shared by the Settings pages of Plot
    Studio, Projection Studio and Climate Analysis."""
    row = grid.rowCount()
    name = QLabel(text)
    name.setObjectName("FieldLabel")
    grid.addWidget(name, row, 0, Qt.AlignLeft | Qt.AlignVCenter)
    grid.addWidget(widget, row, 1, Qt.AlignLeft | Qt.AlignVCenter)
    if tip:
        note = QLabel(tip)
        note.setObjectName("Muted")
        note.setWordWrap(True)
        grid.addWidget(note, row, 2)
        widget.setToolTip(tip)


def combo(items: Sequence[Tuple[str, Any]], current: Any = None) -> QComboBox:
    box = QComboBox()
    for text, data in items:
        box.addItem(text, data)
    box.setFixedHeight(T.UI_CTRL_H)
    box.setStyleSheet(T.COMBO)
    box.setCursor(Qt.PointingHandCursor)
    style_popup(box)
    compact_combo(box)
    if current is not None:
        i = box.findData(current)
        if i >= 0:
            box.setCurrentIndex(i)
    return box


class _CardBody(QVBoxLayout):
    """A card's content (`card.body`). Its margins and spacing are the
    card's own: set on it, they go to the card's layout, as they did when
    the body was that layout (before cards could fold)."""

    def __init__(self, content, card):
        super().__init__(content)
        self._card = card
        try:
            super().setContentsMargins(0, 0, 0, 0)
        except AttributeError:                 # (a stand-in Qt)
            pass

    def setContentsMargins(self, *a):           # noqa: N802 (Qt's name)
        self._card._set_margins(*a)

    def setSpacing(self, spacing):              # noqa: N802
        try:
            super().setSpacing(spacing)
        except AttributeError:                 # (a stand-in Qt)
            pass
        self._card._set_spacing(spacing)

    def addLayout(self, layout, *a, **k):       # noqa: N802
        # A heading row added first (a small uppercase title, buttons at its
        # right: the Map and Overlays tabs build theirs so) is the card's
        # heading: it stays when the card is folded.
        if self._card.head_row is None and self.count() == 0 and self._card._is_head(layout):
            first = layout.itemAt(0).widget()
            self._card._make_head(first, layout)
            return
        super().addLayout(layout, *a, **k)


class _Elided(QLabel):
    """One line of text cut with "…" to the room it has (never wider)."""

    def __init__(self, style: str):
        super().__init__("")
        self.setStyleSheet(style)
        self._full = ""
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setMinimumWidth(0)

    def set_full_text(self, text: str):
        self._full = text or ""
        self.setToolTip(self._full)
        self._elide()

    def full_text(self) -> str:
        return self._full

    def resizeEvent(self, event):               # noqa: N802
        super().resizeEvent(event)
        self._elide()

    def _elide(self):
        try:
            text = self.fontMetrics().elidedText(self._full, Qt.ElideRight,
                                                 max(0, int(self.width())))
            self.setText(text if isinstance(text, str) else self._full)
        except Exception:                      # noqa: BLE001 - (a stand-in Qt)
            self.setText(self._full)


class Card(QFrame):
    """A lifted panel with a small uppercase heading.

    It can fold (Settings › Plot page › Cards: Foldable; ui/folding.py
    switches it on): a click on the heading hides everything below it, and
    a short summary shows beside the heading instead. The buttons at the
    heading's right (Reset, Show) are hidden too: nothing is reset or
    switched without its settings in view.
    """

    #: Folded (True) or opened (False) by a click on the heading.
    foldToggled = Signal(bool)

    def __init__(self, title: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self.setStyleSheet(T.CARD_STYLE)
        self._outer = QVBoxLayout(self)
        #: The card's margins and the gap under its heading (body's
        #: setContentsMargins and setSpacing): round the band and the
        #: settings when it has a heading (_make_head), else as they say.
        self._margins = [16, 14, 16, 16]
        self._gap = 10
        self.band = self._wrap = None
        self._outer.setContentsMargins(*self._margins)
        self._outer.setSpacing(self._gap)
        # Everything under the heading, in one widget, so folding is one
        # setVisible: whatever the card shows or hides inside it stays so.
        self.content = QWidget()
        self.content.setObjectName("cardContent")
        self.body = _CardBody(self.content, self)
        self.body.setSpacing(10)
        self._outer.addWidget(self.content)
        self.heading = None
        self.head_row = None
        self._chev = self._summary = None
        self._foldable = self._folded = False
        self._pressed_head = False
        #: () -> str: the summary shown beside the heading while folded.
        self.summary_fn = None
        if title:
            self._make_head(label(title.upper(), T.SECTION))

    # -- margins: round the band and the settings ------------------------------
    def _set_margins(self, *a) -> None:
        try:
            self._margins = [int(v) for v in (a[0] if len(a) == 1 and not
                                               isinstance(a[0], int) else a)][:4]
        except Exception:                      # noqa: BLE001 - (a QMargins)
            m = a[0]
            self._margins = [m.left(), m.top(), m.right(), m.bottom()]
        self._apply_margins()

    def _set_spacing(self, spacing) -> None:
        try:
            self._gap = int(spacing)
        except (TypeError, ValueError):
            pass
        self._apply_margins()

    def _apply_margins(self) -> None:
        l, t, r, b = self._margins
        if self.band is None:
            self._outer.setContentsMargins(l, t, r, b)
            self._outer.setSpacing(self._gap)
            return
        # The band from edge to edge (inside the card's 1 px border); its
        # row and the settings under it set in by the card's margins.
        self._outer.setContentsMargins(1, 1, 1, 1)
        self._outer.setSpacing(0)
        if self.head_row is not None:
            self.head_row.setContentsMargins(l - 1, 8, r - 1, 8)
        if self._wrap is not None:
            self._wrap.layout().setContentsMargins(l - 1, max(self._gap, 10), r - 1, b - 1)

    # -- the heading ---------------------------------------------------------
    @staticmethod
    def _is_head(layout) -> bool:
        try:
            if not isinstance(layout, QHBoxLayout) or layout.count() == 0:
                return False
            first = layout.itemAt(0).widget()
            return isinstance(first, QLabel) and first.styleSheet() == T.SECTION
        except Exception:                      # noqa: BLE001
            return False

    def _make_head(self, heading, row=None) -> None:
        """`heading` (a label) in a row of its own, so a control can sit at
        its right (add_head_widget: a Show button, say); `row`: a row made
        already, the heading first in it."""
        self.heading = heading
        if row is None:
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(8)
            row.addWidget(heading, 1)
        self.head_row = row
        # The heading in the text color, bold, on its band (CARD_TITLE).
        self.heading.setStyleSheet(T.CARD_TITLE)
        # The fold arrow before the heading, a round button of its own (a
        # drawn chevron, centred on the heading's line), and the summary
        # after it, both hidden until the card can fold.
        self._chev = QPushButton()
        self._chev.setFixedSize(T.FOLD_BTN, T.FOLD_BTN)
        self._chev.setStyleSheet(T.FOLD_QSS)
        self._chev.setCursor(Qt.PointingHandCursor)
        self._chev.setAutoDefault(False)
        self._chev.setFocusPolicy(Qt.NoFocus)
        self._chev.setToolTip("Fold or open this box")
        self._chev.clicked.connect(lambda _c=False: self.toggle_fold())
        self._show_chevron(False)
        self._chev.setVisible(False)
        row.insertWidget(0, self._chev, 0, Qt.AlignVCenter)
        self._summary = _Elided(T.LABEL_SMALL)
        self._summary.setVisible(False)
        at = row.indexOf(heading) + 1
        row.insertWidget(at, self._summary)
        # The heading's buttons (Reset, Show ...) in a box of their own, hidden
        # while the card is folded: nothing is reset or switched unseen.
        self.head_tools = QWidget()
        tools = QHBoxLayout(self.head_tools)
        tools.setContentsMargins(0, 0, 0, 0)
        tools.setSpacing(row.spacing() if isinstance(row.spacing(), int) and row.spacing() >= 0
                         else 8)
        self._head_tools = tools
        while row.count() > at + 1:            # (a row made already: its buttons)
            item = row.takeAt(at + 1)
            w = item.widget() if item is not None else None
            sub = item.layout() if item is not None and w is None else None
            if w is not None:
                try:
                    tools.addWidget(w, 0, item.alignment())
                except Exception:              # noqa: BLE001
                    tools.addWidget(w)
            elif sub is not None:
                sub.setParent(None)
                tools.addLayout(sub)
            else:
                tools.addSpacing(6)
        row.addWidget(self.head_tools)
        # The band: the heading row on a wash of the accent across the card's
        # top (card_head_qss), the settings in a box of their own under it.
        self.band = QFrame()
        self.band.setObjectName("cardHead")
        self.band.setStyleSheet(T.card_head_qss())
        self.band.setLayout(row)
        self._outer.insertWidget(0, self.band)
        self._outer.removeWidget(self.content)
        self._wrap = QWidget()
        self._wrap.setObjectName("cardContentWrap")
        wrap = QVBoxLayout(self._wrap)
        wrap.setSpacing(0)
        wrap.addWidget(self.content)
        self._outer.addWidget(self._wrap)
        self._apply_margins()

    def _show_chevron(self, folded: bool) -> None:
        """The fold button's chevron: down when open, right when folded."""
        try:
            from PySide6.QtCore import QSize
            from esdtools.ui import icons
            self._chev.setIcon(icons.icon("chevron_right" if folded else "chevron_down",
                                          T.CARD_HEAD_TEXT, 14))
            self._chev.setIconSize(QSize(14, 14))
        except Exception:                      # noqa: BLE001 - (a stand-in Qt)
            self._chev.setText("\u25B8" if folded else "\u25BE")

    def add_head_widget(self, widget) -> None:
        """`widget` at the right of the heading (hidden while folded)."""
        if self.head_row is not None:
            self._head_tools.addWidget(widget)

    def title(self) -> str:
        return self.heading.text() if self.heading is not None else ""

    # -- what changed: "2 changed" beside the heading --------------------------
    def set_changed(self, count: int, tip: str = "", on_click=None,
                    compact: bool = False) -> None:
        """Say how many of the card's settings differ from their defaults
        (`tip`: which, a list of names or "a, b"); none: nothing shown. Shown folded or open. `on_click`:
        what a click on it does (its box's Reset, which asks first); `compact`:
        the number alone (a heading with little room)."""
        chip = getattr(self, "_changed_chip", None)
        if self.head_row is None:
            return
        if on_click is not None:
            self._changed_action = on_click
        if chip is None:
            if count <= 0:
                return
            chip = self._changed_chip = QPushButton()
            chip.setStyleSheet(
                f"QPushButton {{ color: {T.ACCENT}; background: transparent; "
                f"border: 1px solid {T.ACCENT}; border-radius: 9px; padding: 0 7px; "
                f"font-size: 11px; font-weight: 600; }}"
                f"QPushButton:hover {{ background: {T.ACCENT}; color: white; }}")
            chip.setCursor(Qt.PointingHandCursor)
            chip.setFocusPolicy(Qt.NoFocus)
            chip.setAutoDefault(False)
            chip.clicked.connect(lambda _c=False: self._changed_click())
            chip.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            chip.setFixedHeight(18)              # (round ends: the radius is half of it)
            # In a holder that takes the room the heading took, so the chip sits
            # right after the title (_head_stretch).
            holder = self._changed_box = QWidget()
            box = QHBoxLayout(holder)
            box.setContentsMargins(0, 0, 0, 0)
            box.addWidget(chip, 0, Qt.AlignVCenter)
            box.addStretch(1)
            at = self.head_row.indexOf(self.heading) + 1
            self.head_row.insertWidget(at, holder, 0, Qt.AlignVCenter)
            self._head_stretch(self._folded)
        self._changed = int(count)
        self._changed_compact = bool(compact)
        chip.setText(str(count) if compact else f"{count} changed")
        if compact:
            chip.setMinimumWidth(18)
        # One setting a row, each after a bullet (a list, not a run-on line).
        items = [t for t in (tip if isinstance(tip, (list, tuple)) else
                             [w.strip() for w in str(tip).split(",")]) if t]
        import html as _html
        rows = "".join(f"<br>&nbsp;•&nbsp; {_html.escape(t)}" for t in items)
        click = ("<br><br><i>Click to put them back (you are asked first).</i>"
                 if getattr(self, "_changed_action", None) else "")
        chip.setToolTip(f"<b>{count} setting{'s' if count != 1 else ''} not at the default:"
                        f"</b>{rows}{click}" if items else click)
        chip.setVisible(count > 0)
        self._fit_changed()
        try:                                   # (and once laid out: the heading's width then)
            QTimer.singleShot(0, self._fit_changed)
        except Exception:                      # noqa: BLE001 - (a stand-in Qt)
            pass

    def _room(self) -> int:
        """The width the card has in its tab: its scroll area's view less the
        column's sides (the card's own width can be more, if its heading
        asks for more than there is)."""
        from PySide6.QtWidgets import QScrollArea
        area = self.parentWidget()
        while area is not None and not isinstance(area, QScrollArea):
            area = area.parentWidget()
        if area is None:
            return int(self.width())
        if not getattr(self, "_room_watched", False):
            area.viewport().installEventFilter(self)    # (the view's width changing)
            self._room_watched = True
        inner = area.widget()
        m = inner.layout().contentsMargins() if inner is not None and inner.layout() else None
        return int(area.viewport().width()) - ((m.left() + m.right()) if m is not None else 0)

    def _fit_changed(self) -> None:
        """"2 changed" when the heading has room for it, else "2" (so a heading
        with buttons, as Titles' Fill from the layers and Reset, never makes
        the tab wider than it is)."""
        chip = getattr(self, "_changed_chip", None)
        holder = getattr(self, "_changed_box", None)
        if chip is None or holder is None or getattr(self, "_changed_compact", False):
            return
        try:
            count = int(getattr(self, "_changed", 0))
            full, short = f"{count} changed", str(count)
            fm = chip.fontMetrics()
            pad = 16 + 2                           # (its padding and border)
            others = self.head_row.minimumSize().width() - holder.minimumSizeHint().width()
            room = self._room()
            # (no room known yet, not laid out: the words, as they fit most often)
            fits = room <= 60 or others + fm.horizontalAdvance(full) + pad <= room - 2
            want = full if fits else short
            if chip.text() != want:
                chip.setText(want)
                chip.setMinimumWidth(18)
        except Exception:                      # noqa: BLE001 - (a stand-in Qt)
            pass

    def resizeEvent(self, event):              # noqa: N802 - Qt's name
        super().resizeEvent(event)
        self._fit_changed()

    def eventFilter(self, obj, event):         # noqa: N802 - Qt's name
        try:
            from PySide6.QtCore import QEvent
            if event.type() == QEvent.Resize:
                self._fit_changed()
        except Exception:                      # noqa: BLE001
            pass
        return super().eventFilter(obj, event)

    def _changed_click(self) -> None:
        action = getattr(self, "_changed_action", None)
        if callable(action):
            action()

    def _head_stretch(self, folded: bool) -> None:
        """Who takes the heading row's room: the summary while folded; else the
        "changed" holder (the chip right after the title), or the title."""
        holder = getattr(self, "_changed_box", None)
        try:
            if self._summary is not None:
                self.head_row.setStretchFactor(self._summary, 1 if folded else 0)
            if holder is not None:
                self.head_row.setStretchFactor(self.heading, 0)
                self.head_row.setStretchFactor(holder, 0 if folded else 1)
            else:
                self.head_row.setStretchFactor(self.heading, 0 if folded else 1)
        except Exception:                      # noqa: BLE001
            pass

    def changed_count(self) -> int:
        return int(getattr(self, "_changed", 0))

    # -- folding ---------------------------------------------------------------
    def can_fold(self) -> bool:
        return self.heading is not None

    def is_foldable(self) -> bool:
        return self._foldable

    def is_folded(self) -> bool:
        return self._folded

    def set_foldable(self, on: bool) -> None:
        """Foldable (the arrow shows; a click on the heading folds it) or
        not (always open)."""
        on = bool(on) and self.can_fold()
        self._foldable = on
        if self._chev is not None:
            self._chev.setVisible(on)
        cursor = Qt.PointingHandCursor if on else Qt.ArrowCursor
        for w in (self.heading, self._chev, self._summary):
            if w is not None:
                try:
                    w.setCursor(cursor)
                except Exception:              # noqa: BLE001
                    pass
        if self.heading is not None:
            self.heading.setToolTip("Click to fold or open this box" if on else "")
        if self.band is not None:
            self.band.setStyleSheet(T.card_head_qss(self._folded and on, on))
        if not on:
            self.set_folded(False)

    def set_folded(self, on: bool) -> None:
        """Folded: only the heading (its buttons, and a summary); or open."""
        on = bool(on) and self._foldable
        self._folded = on
        self.content.setVisible(not on)
        if self._wrap is not None:
            self._wrap.setVisible(not on)
        if self.band is not None:
            self.band.setStyleSheet(T.card_head_qss(on, self._foldable))
        if getattr(self, "head_tools", None) is not None:
            self.head_tools.setVisible(not on)
        if self._chev is not None:
            self._show_chevron(on)
        if self._summary is not None:
            self._summary.setVisible(on)
            self._head_stretch(on)
        self.refresh_summary()

    def toggle_fold(self) -> None:
        if self._foldable:
            self.set_folded(not self._folded)
            self.foldToggled.emit(self._folded)

    def refresh_summary(self) -> None:
        if self._summary is None or not self._folded:
            return
        text = ""
        if callable(self.summary_fn):
            try:
                text = str(self.summary_fn() or "")
            except Exception:                  # noqa: BLE001 - no summary then
                text = ""
        self._summary.set_full_text(text)

    def summary_text(self) -> str:
        return self._summary.full_text() if self._summary is not None else ""

    def _in_head(self, event) -> bool:
        if not self._foldable or self.head_row is None:
            return False
        try:
            pos = event.position().toPoint()
        except AttributeError:
            pos = event.pos()
        try:
            if self.band is not None:
                # The band, the whole width of the card.
                rect = self.band.geometry()
                return rect.top() <= pos.y() <= rect.bottom()
            rect = self.head_row.geometry()
            # The whole width of the card, a little above and below the row.
            return rect.top() - 8 <= pos.y() <= rect.bottom() + 8
        except Exception:                      # noqa: BLE001
            return False

    def mousePressEvent(self, event):           # noqa: N802
        self._pressed_head = self._in_head(event)
        if self._pressed_head:
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):         # noqa: N802
        if self._pressed_head and self._in_head(event):
            self._pressed_head = False
            event.accept()
            self.toggle_fold()
            return
        self._pressed_head = False
        super().mouseReleaseEvent(event)


# ---------------------------------------------------------------------------
# Numeric entry
# ---------------------------------------------------------------------------
def significant(v: float, figures: int = 3) -> str:
    """`v` to a few significant figures, without an exponent for everyday
    sizes: 237, 1.52, 0.00234 (and 12,300 rather than 1.23e+04)."""
    v = float(v)
    if v == 0 or not math.isfinite(v):
        return f"{v:g}"
    digits = figures - 1 - int(math.floor(math.log10(abs(v))))
    if digits <= 0:
        return f"{round(v, digits):,.0f}"
    if digits > 8:
        return f"{v:.{figures - 1}e}"
    return f"{v:.{digits}f}"


class FloatField(QLineEdit):
    """Type-in number that clamps, and reverts on anything unparseable.

    What is on screen always matches what the app is using. `decimals=None`
    shows three significant figures, for numbers of any size (0.00234,
    1.5, 237).
    """

    valueEdited = Signal(float)

    def __init__(self, value: float, lo: float, hi: float, decimals: int = 1,
                 suffix: str = "", width: int = 84, parent=None):
        super().__init__(parent)
        self._lo, self._hi = lo, hi
        self._dec = decimals
        self._suffix = suffix
        self._value = self._clamp(value)
        self.setFixedWidth(width)
        self.setFixedHeight(30)
        self.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.setStyleSheet(T.EDIT)
        self.setText(self._format(self._value))
        self.editingFinished.connect(self._commit)

    def _clamp(self, v: float) -> float:
        return max(self._lo, min(self._hi, float(v)))

    def _auto_text(self) -> str:
        return getattr(self, "_auto_shown", "")

    def _format(self, v: float) -> str:
        if self._dec is None:
            text = significant(v)
        elif self._dec == 0:
            text = f"{v:,.0f}"
        else:
            text = f"{v:.{self._dec}f}"
        return text + self._suffix

    def value(self) -> float:
        return self._value

    def set_value(self, v: float):
        self._value = self._clamp(v)
        self.setText(self._format(self._value))
        self._show_auto(False)

    def set_auto(self, v: Optional[float]):
        """Nothing is set, so a default is in use: show that default `v` in
        muted text ("Auto" when it isn't known until drawing). Typing a
        different number sets it; value() stays 0 meanwhile."""
        self._value = self._clamp(0.0)
        self._auto_shown = "Auto" if v is None else self._format(float(v)).strip()
        self.setText(self._auto_shown)
        self._show_auto(True)

    def set_or_auto(self, value, default: Optional[float]):
        """`value` when it is set (a number other than 0), else the `default`
        in use, shown as with set_auto."""
        try:
            v = float(value) if value is not None else 0.0
        except (TypeError, ValueError):
            v = 0.0
        if v:
            self.set_value(v)
        else:
            self.set_auto(default)

    def is_auto(self) -> bool:
        return getattr(self, "_auto", False)

    def _show_auto(self, on: bool):
        if getattr(self, "_auto", False) == on:
            return
        if on:
            self._plain_qss = self.styleSheet()
        self._auto = on
        base = getattr(self, "_plain_qss", None) or T.EDIT
        self.setStyleSheet(base + (f"QLineEdit {{ color: {T.MUTED}; }}"
                                   f"QLineEdit:focus {{ color: {T.TEXT}; }}" if on else ""))

    def _commit(self):
        text = self.text().strip()
        if self.is_auto() and (text == self._auto_text() or text.lower() == "auto"):
            self.setText(self._auto_text())
            return  # still the default
        if not self.is_auto() and text == self._format(self._value).strip():
            return  # untouched; keep the full-precision value behind it
        if self._suffix and text.endswith(self._suffix.strip()):
            text = text[: -len(self._suffix.strip())]
        text = text.replace(",", "").replace("\u00B0", "").strip()
        # Accept compass notation too: "40W" -> -40, "12.5 S" -> -12.5.
        # (and 2.5e-3: an exponent has digits after the e, so 12E is still east)
        m = re.fullmatch(r"([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)\s*([NnSsEeWw]?)", text)
        if not m:
            self.setText(self._format(self._value))
            return
        v = float(m.group(1))
        if m.group(2).upper() in ("S", "W"):
            v = -abs(v)
        v = self._clamp(v)
        changed = abs(v - self._value) > 1e-12 or self.is_auto()
        self._value = v
        self.setText(self._format(v))
        self._show_auto(False)
        if changed:
            self.valueEdited.emit(v)


class SliderField(QWidget):
    """Label + number on one line, a slider under it.

    `valueChanged` fires continuously while the slider moves; `committed`
    fires once the user lets go or types a value. The window renders a quick
    preview for the first and a full map (and an undo step) for the second.
    """

    valueChanged = Signal(float)
    committed = Signal(float)

    STEPS = 1000

    def __init__(self, text: str, value: float, lo: float, hi: float,
                 decimals: int = 1, suffix: str = "", log: bool = False,
                 tip: str = "", inline: bool = False, parent=None):
        super().__init__(parent)
        self._lo, self._hi, self._log = lo, hi, log
        self._dec = decimals
        self.name = label(text)
        self.name.setMinimumWidth(40)
        self.field = FloatField(value, lo, hi, decimals, suffix)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, self.STEPS)
        self.slider.setCursor(Qt.PointingHandCursor)
        self.slider.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        if inline:
            # One line: label, slider, number. For compact panels.
            row = QHBoxLayout(self)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(10)
            row.addWidget(self.name)
            row.addWidget(self.slider, 1)
            row.addWidget(self.field)
        else:
            root = QVBoxLayout(self)
            root.setContentsMargins(0, 0, 0, 0)
            root.setSpacing(2)
            top = QHBoxLayout()
            top.setSpacing(8)
            top.addWidget(self.name, 1)
            top.addWidget(self.field)
            root.addLayout(top)
            #: The name and number's row (a button can go beside the number).
            self.top = top
            root.addWidget(self.slider)
        self._set_slider(value)

        if tip:
            for w in (self.name, self.field, self.slider):
                w.setToolTip(tip)

        self.slider.valueChanged.connect(self._from_slider)
        self.slider.sliderReleased.connect(lambda: self.committed.emit(self.value()))
        self.field.valueEdited.connect(self._from_field)

    # -- mapping -------------------------------------------------------------
    def _to_pos(self, v: float) -> int:
        if self._log:
            a, b = math.log10(self._lo), math.log10(max(self._lo, v))
            t = (b - a) / (math.log10(self._hi) - a)
        else:
            t = (v - self._lo) / (self._hi - self._lo)
        return int(round(_clamp(t, 0, 1) * self.STEPS))

    def _from_pos(self, pos: int) -> float:
        t = pos / self.STEPS
        if self._log:
            a, b = math.log10(self._lo), math.log10(self._hi)
            v = 10 ** (a + t * (b - a))
        else:
            v = self._lo + t * (self._hi - self._lo)
        return round(v, self._dec)

    def _set_slider(self, v: float):
        blocked = self.slider.blockSignals(True)
        self.slider.setValue(self._to_pos(v))
        self.slider.blockSignals(blocked)

    # -- API -----------------------------------------------------------------
    def value(self) -> float:
        return self.field.value()

    def set_value(self, v: float):
        """Programmatic update; emits nothing."""
        self.field.set_value(v)
        self._set_slider(v)

    def _from_slider(self, pos: int):
        v = self._from_pos(pos)
        self.field.set_value(v)
        self.valueChanged.emit(v)
        # Keyboard/page steps have no "release", so commit those right away.
        if not self.slider.isSliderDown():
            self.committed.emit(v)

    def _from_field(self, v: float):
        self._set_slider(v)
        self.valueChanged.emit(v)
        self.committed.emit(v)


class GrowingEdit(QPlainTextEdit):
    """A box for a line of text that starts one line tall and grows a line at
    a time as the text wraps past its width (up to `max_lines`, then it
    scrolls), so a long list of values is all in view. Used like a
    QLineEdit: text(), setText(), returnPressed and editingFinished (Enter,
    or leaving the box); Enter never adds a line break.

    Borrowed: QPlainTextEdit's document layout, whose documentSize() is
    counted in lines (https://doc.qt.io/qt-6/qplaintextdocumentlayout.html),
    as ui/pages.FitTextBox uses it."""

    returnPressed = Signal()
    editingFinished = Signal()

    def __init__(self, placeholder: str = "", min_height: int = 30, max_lines: int = 6,
                 parent=None):
        super().__init__(parent)
        self._min_h, self._max_lines = int(min_height), int(max_lines)
        self.setPlaceholderText(placeholder)
        self.setTabChangesFocus(True)
        self.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setStyleSheet(T.EDIT.replace("QLineEdit", "QPlainTextEdit")
                           .replace("padding: 0 8px", "padding: 2px 4px"))
        # The height is set once the edit is over (QTimer, 0 ms): changed while
        # Qt is still placing the text cursor, it says "QTextCursor::setPosition:
        # Position ... out of range".
        self._fit_timer = QTimer(self)
        self._fit_timer.setSingleShot(True)
        self._fit_timer.setInterval(0)
        self._fit_timer.timeout.connect(self._fit)
        self.textChanged.connect(self._fit_timer.start)
        self._fit()

    def text(self) -> str:
        return self.toPlainText().replace("\n", " ")

    def setText(self, text: str) -> None:
        if text != self.toPlainText():
            self.setPlainText(text or "")
        self._fit()

    def lines(self) -> int:
        n = 1
        try:
            n = int(round(self.document().documentLayout().documentSize().height()))
        except Exception:                          # noqa: BLE001 - one line then
            pass
        return max(1, n)

    def _fit(self) -> None:
        try:
            line = QFontMetrics(self.font()).lineSpacing()
            extra = int(2 * self.document().documentMargin()) + 2 * self.frameWidth() + 6
        except Exception:                          # noqa: BLE001 - a plain estimate
            line, extra = 17, 14
        shown = min(self.lines(), self._max_lines)
        need = int(shown * line + extra) if isinstance(line, (int, float)) else self._min_h
        self.setFixedHeight(max(self._min_h, need))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_timer.start()                    # narrower: more wrapped lines

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.returnPressed.emit()
            self.editingFinished.emit()
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.editingFinished.emit()


class DateTimeField(QWidget):
    """A calendar date and a time of day, to the minute.

    Deliberately two plain fields rather than one QDateTimeEdit: the value is
    a wall-clock time whose zone the caller decides (local or UTC), so it
    must never be shifted by Qt's own daylight-saving rules. `changed` sends a
    naive datetime once typing pauses or a field loses focus.
    """

    changed = Signal(object)

    SETTLE_MS = 500

    def __init__(self, height: int = 32, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.date_edit = QDateEdit()
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDateRange(QDate(1900, 1, 1), QDate(2100, 12, 31))
        self.date_edit.setToolTip("Date. Click the arrow for a calendar.")
        self.time_edit = QTimeEdit()
        self.time_edit.setDisplayFormat("HH:mm")
        self.time_edit.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.time_edit.setToolTip("Time of day (24-hour). Scroll or use the arrow "
                                  "keys over the hours or minutes to step them.")
        self.time_edit.setFixedWidth(76)
        for edit in (self.date_edit, self.time_edit):
            edit.setFixedHeight(height)
            edit.setStyleSheet(T.DATE_TIME)
            edit.setKeyboardTracking(False)
        lay.addWidget(self.date_edit, 1)
        lay.addWidget(self.time_edit)
        self._last: Optional[_dt.datetime] = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(self.SETTLE_MS)
        self._timer.timeout.connect(self._emit)
        self.date_edit.dateChanged.connect(lambda _d: self._timer.start())
        self.time_edit.timeChanged.connect(lambda _t: self._timer.start())
        self.date_edit.editingFinished.connect(self._emit)
        self.time_edit.editingFinished.connect(self._emit)

    def value(self) -> _dt.datetime:
        d, t = self.date_edit.date(), self.time_edit.time()
        return _dt.datetime(d.year(), d.month(), d.day(), t.hour(), t.minute())

    def set_value(self, when: _dt.datetime):
        """Show `when` (its wall-clock fields); emits nothing."""
        self._timer.stop()
        for edit, value in ((self.date_edit, QDate(when.year, when.month, when.day)),
                            (self.time_edit, QTime(when.hour, when.minute))):
            blocked = edit.blockSignals(True)
            if isinstance(value, QDate):
                edit.setDate(value)
            else:
                edit.setTime(value)
            edit.blockSignals(blocked)
        self._last = self.value()

    def _emit(self):
        self._timer.stop()
        value = self.value()
        if value != self._last:
            self._last = value
            self.changed.emit(value)


# ---------------------------------------------------------------------------
# Choices
# ---------------------------------------------------------------------------
class _SegmentButton(QPushButton):
    """A Segmented button whose preferred width is its words in bold (as the
    chosen one is drawn), whichever is chosen: so choosing another doesn't
    make the buttons trade widths, move, or clip the words of one gone bold.
    Borrowed: QWidget.sizeHint overridden, as Qt's docs describe
    (https://doc.qt.io/qt-6/qwidget.html#sizeHint-prop)."""

    def sizeHint(self):                        # noqa: N802 - Qt's name
        hint = super().sizeHint()
        try:
            font = QFont(self.font())
            font.setPixelSize(int(getattr(self, "_hint_px", T.UI_FS)))
            font.setWeight(QFont.DemiBold)
            w = int(QFontMetrics(font).horizontalAdvance(self.text().replace("&&", "&")))
            pad = int(getattr(self, "_hint_pad", 12))
            hint.setWidth(max(36, w + 2 * pad + 2 + 6))   # padding, border, slack
        except Exception:                      # noqa: BLE001 - (a stand-in Qt)
            pass
        return hint


class Segmented(QWidget):
    """A row of mutually exclusive buttons."""

    changed = Signal(object)

    def __init__(self, options: Sequence[Tuple[str, Any]], current: Any = None,
                 height: int = 32, tips: Optional[Sequence[str]] = None,
                 equal: bool = False, columns: int = 0, off_value: Any = None,
                 parent=None):
        """`off_value`: clicking the chosen button again turns it off, and the
        value is then `off_value` (no button lit). `equal`: every button the same width (as wide as the widest one's
        text, bold, needs; more room shared out evenly). `columns`: the
        buttons in a grid of that many columns, all one width (`grid` is the
        layout: a cell left over can take another widget)."""
        super().__init__(parent)
        columns = max(0, int(columns or 0))
        if columns:
            from PySide6.QtWidgets import QGridLayout
            lay = QGridLayout(self)
            lay.setHorizontalSpacing(6)
            lay.setVerticalSpacing(6)
            for c in range(columns):
                lay.setColumnStretch(c, 1)
            self.grid = lay
        else:
            lay = QHBoxLayout(self)
            lay.setSpacing(6)
        lay.setContentsMargins(0, 0, 0, 0)
        self._columns = columns
        self._off = off_value
        # Exactly as tall as its buttons: a layout that is short of room can
        # then never squeeze the row and clip the buttons' lower edge.
        rows = max(1, -(-len(options) // columns)) if columns else 1
        self.setFixedHeight(rows * height + (rows - 1) * 6)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._buttons: List[Tuple[QPushButton, Any]] = []
        for i, (text, value) in enumerate(options):
            b = _SegmentButton(text)
            b.setFixedHeight(height)
            b.setCursor(Qt.PointingHandCursor)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.setMinimumWidth(36)   # share the row rather than widen it
            if tips and i < len(tips) and tips[i]:
                b.setToolTip(tips[i])
            b.clicked.connect(lambda _=False, v=value: self._pick(v))
            if columns:
                lay.addWidget(b, i // columns, i % columns)
            else:
                lay.addWidget(b, 1 if equal else 0)
            self._buttons.append((b, value))
        if equal and self._buttons:
            from PySide6.QtGui import QFontMetrics
            font = QFont(self.font())
            font.setPixelSize(T.UI_FS)
            font.setWeight(QFont.DemiBold)          # the chosen one is bold
            fm = QFontMetrics(font)
            widths = [fm.horizontalAdvance(b.text().replace("&&", "&"))
                      for b, _v in self._buttons]
            if not all(isinstance(w, (int, float)) for w in widths):
                widths = [8 * len(b.text()) for b, _v in self._buttons]   # no fonts here
            need = max(widths) + 2 * 12 + 2 + 6         # padding, border, slack
            self.button_width = max(36, int(need))
            for b, _v in self._buttons:
                b.setMinimumWidth(max(36, int(need)))
        self._value = current if current is not None else options[0][1]
        self._paint()

    def value(self):
        return self._value

    def set_value(self, value):
        self._value = value
        self._paint()

    def button_for(self, value) -> Optional[QPushButton]:
        for b, v in self._buttons:
            if v == value:
                return b
        return None

    def _pick(self, value):
        if value == self._value:
            if self._off is None:
                return
            value = self._off                  # clicked again: off
        self._value = value
        self._paint()
        self.changed.emit(value)

    def _paint(self):
        for b, v in self._buttons:
            b.setStyleSheet(T.SEGMENT_ACTIVE if v == self._value else T.SEGMENT_IDLE)


class ToggleChip(QPushButton):
    """Checkable ghost button: outlined when off, filled with accent when on."""

    def __init__(self, text: str, checked: bool = False, tip: str = "",
                 height: int = 32, parent=None):
        super().__init__(text, parent)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumWidth(40)    # share the row rather than widen it
        self.setAutoDefault(False)  # (Enter in a dialog's box doesn't toggle it)
        if tip:
            self.setToolTip(tip)
        self.setChecked(checked)
        fit_text(self, 8)
        self._restyle(checked)
        self.toggled.connect(self._restyle)

    def _restyle(self, on: bool):
        # Swapped explicitly rather than via a `:checked` rule; that is what
        # paints reliably on every platform style.
        # The one button size (smaller only if the words wouldn't fit: fit_text).
        self.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, checked=on, pad_x=8))
        refit_text(self)

    def set_checked_silent(self, on: bool):
        blocked = self.blockSignals(True)
        self.setChecked(on)
        self.blockSignals(blocked)
        self._restyle(on)


# ---------------------------------------------------------------------------
# Python syntax highlighting for the export preview
# ---------------------------------------------------------------------------
class PythonHighlighter(QSyntaxHighlighter):
    def __init__(self, document):
        super().__init__(document)

        def fmt(color: str, bold: bool = False, italic: bool = False):
            f = QTextCharFormat()
            f.setForeground(QColor(color))
            if bold:
                f.setFontWeight(QFont.Bold)
            f.setFontItalic(italic)
            return f

        kw = r"\b(" + "|".join(keyword.kwlist) + r")\b"
        self._rules = [
            (QRegularExpression(kw), fmt("#C3A6FF", bold=True)),
            (QRegularExpression(r"\b(True|False|None)\b"), fmt("#F2A65A")),
            (QRegularExpression(r"\b[0-9]+(\.[0-9]+)?\b"), fmt("#F2A65A")),
            (QRegularExpression(r"\bdef\s+(\w+)"), fmt("#7FD1C7")),
            (QRegularExpression(r"\b(ccrs|cfeature|plt|mticker)\b"), fmt("#8FB8FF")),
            (QRegularExpression(r"\b\w+(?==)"), fmt("#D6D6DE", italic=True)),
            (QRegularExpression(r"\"[^\"]*\"|'[^']*'"), fmt("#A8D98B")),
            (QRegularExpression(r"^\s*#.*$"), fmt("#6E6E7A", italic=True)),
        ]
        self._doc_fmt = fmt("#6E6E7A", italic=True)

    def highlightBlock(self, text: str):
        for rx, f in self._rules:
            it = rx.globalMatch(text)
            while it.hasNext():
                m = it.next()
                self.setFormat(m.capturedStart(), m.capturedLength(), f)
        # Triple-quoted docstrings, which may span blocks.
        self.setCurrentBlockState(0)
        start = 0
        if self.previousBlockState() != 1:
            start = text.find('"""')
            if start < 0:
                return
            end = text.find('"""', start + 3)
            if end >= 0:
                self.setFormat(start, end - start + 3, self._doc_fmt)
                return
        else:
            end = text.find('"""')
            if end >= 0:
                self.setFormat(0, end + 3, self._doc_fmt)
                return
        self.setCurrentBlockState(1)
        self.setFormat(start, len(text) - start, self._doc_fmt)


# ---------------------------------------------------------------------------
# Colors: a swatch button, and the shade-grid picker (as in Colormap Studio)
# ---------------------------------------------------------------------------
class ColorSwatch(QPushButton):
    """A button that shows a color and its hex code.

    When disabled it drops the color entirely and turns into a dashed, dim
    outline: a greyed-out swatch still showing a bright color reads as
    "clickable", which is exactly the wrong message.
    """

    def __init__(self, height: int = 30, prefix: str = "", parent=None):
        super().__init__(parent)
        self.setFixedHeight(height)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumWidth(60)
        self._hex = "#808080"
        self._auto = False
        self._prefix = prefix
        # Never a dialog's default button: Enter in a box beside it must not
        # open the color grid.
        self.setAutoDefault(False)
        self._restyle()

    def color(self) -> str:
        return self._hex

    def set_color(self, hex_color: str, auto: bool = False):
        self._hex, self._auto = hex_color.upper(), auto
        self._restyle()

    def is_no_fill(self) -> bool:
        return self._hex == "NONE"

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.EnabledChange:
            self._restyle()

    def _restyle(self):
        # A named swatch (Land  #D9D2C3) is a button like the others: their
        # size; a bare code, the hints' smaller one.
        size, pad = (T.BUTTON_FS, 8) if self._prefix else (T.UI_SMALL_FS, 10)
        if self.is_no_fill():
            self.setText(f"{self._prefix}  Transparent" if self._prefix else "Transparent")
        elif self._prefix:
            # (A default color shows its hex too: the tooltip says it's the default.)
            self.setText(f"{self._prefix}  {self._hex}")
        else:
            self.setText(self._hex)
        if not self.isEnabled():
            self.setStyleSheet(
                f"QPushButton {{ background: transparent; color: {T.FAINT};"
                f" border: 2px dashed {T.BORDER_OFF}; border-radius: 8px;"
                f" padding: 0 {pad}px; font-size: {size}px; }}")
            return
        if self.is_no_fill():
            # The same dashed outline the picker uses for "no fill".
            self.setStyleSheet(
                f"QPushButton {{ background: transparent; color: {T.TEXT_SOFT};"
                f" border: 2px dashed {T.BORDER}; border-radius: 8px;"   # (light grey)
                f" padding: 0 {pad}px; font-size: {size}px; font-weight: 600; }}"
                f"QPushButton:hover {{ border: 2px dashed {T.ACCENT}; }}")
            return
        ink = "#111216" if cl.is_light(self._hex) else "#F5F5F7"
        self.setStyleSheet(
            f"QPushButton {{ background: {self._hex}; color: {ink};"
            f" border: 1px solid {T.BORDER}; border-radius: 8px;"
            f" padding: 0 {pad}px; font-size: {size}px; font-weight: 600; }}"
            f"QPushButton:hover {{ border: 2px solid {T.ACCENT}; }}")


#: The color grid's caption: lines of room kept for it, and the gap from it
#: down to the grid.
CAPTION_LINES = 2
FAMILIES_TO_CAPTION, CAPTION_TO_GRID = 8, 2


class ShadeGridPicker(QWidget):
    """A row of family buttons; clicking one opens its 5 x 5 shade grid below.

    One grid at a time. Each family has two grids (colors.shade_grid_for):
    vivid, the one a click opens, and muted — clicking the open family again,
    or right-clicking any family, swaps to the other.
    """

    colorChosen = Signal(str)
    #: A grid opened, closed or swapped (the window round it fits itself again).
    gridChanged = Signal()

    #: Emitted in place of a color when the no-fill slot is clicked.
    NO_FILL = "none"

    def __init__(self, chip: int = 30, per_row: int = 5, current: str = "",
                 allow_none: bool = False, parent=None):
        super().__init__(parent)
        self._chip = chip
        self._open: Optional[str] = None
        self._variant = "vivid"
        self._current = (current or "").upper()
        self.buttons: dict = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)                   # the gaps are added one by one

        families = QGridLayout()
        families.setSpacing(5)
        for i, (name, _base) in enumerate(cl.shade_families()):
            face = cl.family_preview_color(name)
            btn = QPushButton()
            btn.setCheckable(True)
            btn.setFixedSize(chip + 6, chip + 6)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setToolTip(f"{name}: click for its shades; click again (or right-click) "
                           "for the muted ones")
            btn.setStyleSheet(self._family_style(face, False))
            btn.clicked.connect(lambda _=False, n=name: self.toggle(n))
            btn.setContextMenuPolicy(Qt.CustomContextMenu)
            btn.customContextMenuRequested.connect(
                lambda _pos, n=name: self.toggle_variant(n))
            families.addWidget(btn, i // per_row, i % per_row)
            self.buttons[name] = (btn, face)
        self.none_btn = None
        if allow_none:
            # The empty slot after Grayscale: a dashed square meaning "no fill".
            i = len(self.buttons)
            btn = QPushButton()
            btn.setFixedSize(chip + 6, chip + 6)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setToolTip("Transparent: no color (nothing drawn there)")
            chosen = (current or "").lower() == self.NO_FILL
            btn.setStyleSheet(
                f"QPushButton {{ background: transparent; border-radius: 7px;"
                f" border: 2px dashed {T.TEXT if chosen else T.BORDER}; }}"   # (long dashes)
                f"QPushButton:hover {{ border: 2px dashed {T.ACCENT}; }}")
            btn.clicked.connect(lambda _=False: self.colorChosen.emit(self.NO_FILL))
            families.addWidget(btn, i // per_row, i % per_row)
            self.none_btn = btn
        root.addLayout(self._centered(families))
        root.addSpacing(FAMILIES_TO_CAPTION)

        # Every part keeps its own room whatever is open, so nothing in the
        # window moves or resizes: the caption (two lines, wrapped and
        # centred; empty with no grid open) and the 5 x 5 grid's place.
        self.grid_label = label("", T.LABEL_SMALL)
        self.grid_label.setWordWrap(True)
        self.grid_label.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        cap_h = CAPTION_LINES * int(round(T.UI_SMALL_FS * 1.45)) + 2
        self.grid_label.setFixedHeight(cap_h)
        root.addWidget(self.grid_label)
        root.addSpacing(CAPTION_TO_GRID)                     # the grid just under it

        rows = cl.SHADE_GRID_ROWS
        grid_host = QWidget()
        grid_h = rows * chip + (rows - 1) * 4
        grid_host.setFixedHeight(grid_h)
        self._grid = QGridLayout(grid_host)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(4)
        self._grid.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        root.addWidget(grid_host)
        # One size for every state.
        n_buttons = len(self.buttons) + (1 if self.none_btn is not None else 0)
        fam_rows = -(-n_buttons // per_row)
        fam_h = fam_rows * (chip + 6) + (fam_rows - 1) * 5
        self.setFixedWidth(per_row * (chip + 6) + (per_row - 1) * 5)
        self.setFixedHeight(fam_h + FAMILIES_TO_CAPTION + cap_h + CAPTION_TO_GRID + grid_h)

    @staticmethod
    def _centered(inner) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addStretch(1)
        row.addLayout(inner)
        row.addStretch(1)
        return row

    @staticmethod
    def _family_style(face: str, active: bool) -> str:
        border = f"3px solid {T.ACCENT}" if active else "1px solid rgba(0,0,0,0.3)"
        return f"QPushButton {{ background: {face}; border: {border}; border-radius: 7px; }}"

    def open_family(self) -> Optional[str]:
        return self._open

    def variant(self) -> str:
        return self._variant

    def toggle(self, family: str):
        """A click: open the family's vivid grid; on the family already open,
        swap vivid and muted (Grayscale has one grid: it closes)."""
        if family == self._open:
            if family == cl.GRAYSCALE_FAMILY:
                self._show(family, "vivid")    # one grid: it stays open
            else:
                self._show(family, "muted" if self._variant == "vivid" else "vivid")
        else:
            self._show(family, "vivid")

    def toggle_variant(self, family: str):
        """A right-click: the family's muted grid (or back to vivid)."""
        if family == cl.GRAYSCALE_FAMILY:
            self._show(family, "vivid")
            return
        if family == self._open and self._variant == "muted":
            self._show(family, "vivid")
        else:
            self._show(family, "muted")

    def _show(self, family: Optional[str], variant: str):
        self._open = family
        self._variant = variant if family is not None else "vivid"
        for name, (btn, face) in self.buttons.items():
            active = name == self._open
            btn.setChecked(active)
            btn.setStyleSheet(self._family_style(face, active))
        self._rebuild()

    def chips(self) -> List[QPushButton]:
        return [self._grid.itemAt(i).widget() for i in range(self._grid.count())
                if self._grid.itemAt(i).widget() is not None]

    def _rebuild(self):
        while self._grid.count():
            item = self._grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if self._open is None:
            self.grid_label.setText("")
            self.gridChanged.emit()
            return
        for r, row in enumerate(cl.shade_grid_for(self._open, variant=self._variant)):
            for c, hex_color in enumerate(row):
                chip = QPushButton()
                chip.setFixedSize(self._chip, self._chip)
                chip.setCursor(Qt.PointingHandCursor)
                chip.setToolTip(hex_color)
                chip.setProperty("hex", hex_color)
                ring = (f"2px solid {T.TEXT}" if hex_color == self._current
                        else "1px solid rgba(0,0,0,0.25)")
                chip.setStyleSheet(
                    f"QPushButton {{ background: {hex_color}; border: {ring};"
                    f" border-radius: 6px; }}"
                    f"QPushButton:hover {{ border: 2px solid {T.ACCENT}; }}")
                chip.clicked.connect(lambda _=False, h=hex_color: self.colorChosen.emit(h))
                self._grid.addWidget(chip, r, c)
        if self._open == cl.GRAYSCALE_FAMILY:
            self.grid_label.setText(f"{self._open}: click a shade")
        else:
            other = "muted" if self._variant == "vivid" else "vivid"
            self.grid_label.setText(f"{self._open}, {self._variant}: click {self._open} "
                                    f"again for {other}")
        self.gridChanged.emit()


def fit_segmented(seg, T, font_px: Optional[int] = None, pad_x: int = 4) -> None:
    """Make a Segmented row fit its words: less padding
    (and, with `font_px`, a smaller font) than its default, and each button
    at least as wide as its word in bold (the picked one is bold), so no
    word is clipped when the row is short of room."""
    from PySide6.QtGui import QFont, QFontMetrics
    px = int(font_px or getattr(T, "UI_FS", 15))
    extra = f" QPushButton {{ padding: 0 {pad_x}px; font-size: {px}px; }}"
    paint = seg._paint

    def tight():
        paint()
        for btn, _v in seg._buttons:
            btn.setStyleSheet(btn.styleSheet() + extra)
    seg._paint = tight
    tight()
    font = QFont(seg.font())
    font.setPixelSize(px)
    font.setBold(True)
    metrics = QFontMetrics(font)
    for btn, _v in seg._buttons:
        btn.setMinimumWidth(metrics.horizontalAdvance(btn.text().replace("&&", "&"))
                            + 2 * pad_x + 6)
        btn._hint_px, btn._hint_pad = px, pad_x       # (its size hint: _SegmentButton)


def equal_buttons(seg, T, extras: Sequence[QPushButton] = (), font_px: Optional[int] = None,
                  pad_x: int = 8) -> int:
    """A Segmented row's buttons, and `extras` after them on the same row (an
    Advanced… button, say), all one width, sharing the whole row: the font
    `font_px` (smaller than the default, to fit a narrow card), each as wide
    as the widest word, bold, needs. Returns that width."""
    from PySide6.QtGui import QFont, QFontMetrics
    px = int(font_px or getattr(T, "UI_FS", 15))
    fit_segmented(seg, T, font_px=px, pad_x=pad_x)
    lay = seg.layout()
    for b in extras:
        b.setStyleSheet((b.styleSheet() or "") +
                        f" QPushButton {{ padding: 0 {pad_x}px; font-size: {px}px; }}")
        b.setFixedHeight(seg.height() if isinstance(seg.height(), int) else 28)
        lay.addWidget(b)
    font = QFont(seg.font())
    font.setPixelSize(px)
    font.setBold(True)
    metrics = QFontMetrics(font)
    buttons = [b for b, _v in seg._buttons] + list(extras)
    widths = [metrics.horizontalAdvance(b.text().replace("&&", "&")) for b in buttons]
    if not all(isinstance(w, (int, float)) for w in widths):
        widths = [7 * len(b.text()) for b in buttons]       # no fonts here (tests)
    need = int(max(widths)) + 2 * pad_x + 6
    for i, b in enumerate(buttons):
        b.setMinimumWidth(need)
        b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        lay.setStretch(i, 1)
    seg.button_width = need
    return need


def settings_button(topic: str, slot=None, tip: str = "", height: int = 28,
                    font_px: Optional[int] = None, pad_x: int = 10) -> QPushButton:
    """A cog and the name of what it sets up ("⚙ Label"): the more detailed
    settings of one thing, in a window of their own. The cog is a drawn icon
    (icons.py's "settings"), so it looks the same on every system."""
    from PySide6.QtCore import QSize

    from esdtools.ui import icons
    btn = ghost_button(topic, slot, tip, height=height, pad_x=pad_x)
    btn.setStyleSheet(T.ghost_qss(font_size=int(font_px or T.BUTTON_FS), pad_x=pad_x))
    try:
        btn.setIcon(icons.icon("settings", T.TEXT_SOFT, 16))
        btn.setIconSize(QSize(14, 14))
    except Exception:                               # noqa: BLE001 - the word alone
        pass
    fit_text(btn, pad_x)
    btn.setAccessibleName(f"Settings for {topic}")
    btn.settings_topic = topic
    return btn


def icon_button(name: str, slot=None, tip: str = "", width: int = 40, height: int = 30,
                icon_px: int = 20) -> QPushButton:
    """A ghost button showing only a drawn icon (icons.py), at a size that
    reads well: a text glyph such as "⚙" comes out tiny in most fonts."""
    from PySide6.QtCore import QSize

    from esdtools.ui import icons
    btn = ghost_button("", slot, tip, height=height, pad_x=4)
    btn.setFixedWidth(width)
    try:
        btn.setIcon(icons.icon(name, T.TEXT_SOFT, icon_px + 4))
        btn.setIconSize(QSize(icon_px, icon_px))
    except Exception:                               # noqa: BLE001 - a glyph instead
        btn.setText("⚙" if name == "settings" else name[:1])
    btn.setAccessibleName(tip or name)
    btn.icon_name = name
    return btn


def same_width(buttons: Sequence[QPushButton], font_px: Optional[int] = None,
               pad_x: int = 10, icon: int = 14) -> int:
    """Buttons made one width: as wide as the widest one's text (with its
    icon and padding) needs. Returns that width."""
    from PySide6.QtGui import QFont, QFontMetrics
    px = int(font_px or T.BUTTON_FS)
    widths = []
    for b in buttons:
        font = QFont(b.font())
        font.setPixelSize(px)
        w = QFontMetrics(font).horizontalAdvance(b.text().replace("&&", "&"))
        widths.append(w if isinstance(w, (int, float)) else 8 * len(b.text()))
    def with_icon(b) -> bool:
        try:
            return b.icon().isNull() is False
        except Exception:                           # noqa: BLE001 - no icon then
            return False
    has_icon = any(with_icon(b) for b in buttons)
    need = int(max(widths, default=0)) + 2 * pad_x + 2 + 8 + ((icon + 6) if has_icon else 0)
    for b in buttons:
        b.setFixedWidth(need)
        b.same_width = need
    return need
