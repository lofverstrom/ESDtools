"""
widgets.py

Reusable custom widgets shared across the three creation modes.
"""
from __future__ import annotations

from itertools import pairwise
import _kit  # noqa: F401  (finds Plot Studio's shared kit)
from esdtools.ui import palette as _palette
# The colors of its surface: dark, or the theme's (Settings > Appearance).
_pal, _hover = _palette.surface()
#: A light surface (the theme's, softened; theme._soften): colored boxes and
#: chips get a thin dark outline there, so a pale color doesn't melt into the
#: page. On the dark surface they stay as they were (a pale outline on chips).
LIGHT = _palette.is_light(_pal('#17181C'))
#: The outline round a color on a light surface (the text's navy, see-through).
OUTLINE_RGBA = "rgba(27, 38, 56, 0.38)"


def paint_bar_edge(painter, rect, radius: float = 6) -> None:
    """A colormap bar's thin outline on the light surface (the text's navy,
    see-through), so its pale end doesn't run into the page. Nothing on the
    dark surface."""
    if not LIGHT:
        return
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(QPen(QColor(27, 38, 56, 120), 1))
    painter.setBrush(Qt.NoBrush)
    painter.drawRoundedRect(QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
    painter.restore()


def card_shadow(widget) -> None:
    """A soft shadow under a card on the light surface (as Plot Studio's
    cards have), in place of a hard border. Nothing on the dark surface."""
    if not LIGHT:
        return
    try:
        from PySide6.QtWidgets import QGraphicsDropShadowEffect
        shadow = QGraphicsDropShadowEffect(widget)
        shadow.setBlurRadius(18)
        shadow.setOffset(0, 2)
        shadow.setColor(QColor(20, 32, 56, 40))
        widget.setGraphicsEffect(shadow)
    except Exception:                          # noqa: BLE001 - a border is enough
        pass


def selected_colors():
    """(fill, text, edge) of a chosen tab or segment: the accent itself on the
    dark surface; on the light one a pale wash of it with accent text, so the
    controls don't outshine the colormaps they are for."""
    accent = _pal("#7F77DD")
    if not LIGHT:
        return accent, "white", accent
    from esdtools.ui.theme import mix
    page = _pal("#17181C")
    return mix(accent, page, 0.8), mix(accent, "#000000", 0.2), mix(accent, page, 0.35)

from typing import List, Optional

from PySide6.QtCore import Qt, Signal, QMimeData, QRect, QRectF, QSize, QByteArray, QPoint, QEvent, QObject
from PySide6.QtGui import (
    QColor, QPainter, QLinearGradient, QMouseEvent, QDrag, QPixmap,
    QPen, QBrush, QDragEnterEvent, QDropEvent, QIcon, QPalette, QFontMetrics,
    QPolygon, QPainterPath,
)
from PySide6.QtWidgets import (
    QWidget, QLabel, QSizePolicy, QToolButton, QComboBox, QLineEdit, QSlider,
    QApplication, QVBoxLayout, QGridLayout, QPushButton, QDialog, QHBoxLayout,
    QMessageBox, QStyledItemDelegate, QAbstractButton,
)

import cmap_utils as cu

#: The width of From scratch's palette column, and of the Color grid window
#: (the same picker, in a window of its own).
PALETTE_W = 250

#: Type size inside dialogs. Larger than the main window's controls: a
#: dialog is the one place you have to read before committing to something.
DIALOG_FS = 15

ACCENT = _pal("#7F77DD")
#: A locked box's frame and padlock (amber: apart from the accent selection
#: ring and the white "just added" ring).
LOCK_COLOR = "#F2B640"
ACCENT_DARK = _pal("#534AB7")
BORDER = _pal("#3A3B42")

# ---------------------------------------------------------------------------
# The "ghost" control look, defined once
# ---------------------------------------------------------------------------
# An outlined, square-cornered button that fills with the accent when it is on.
# It was previously written out twice — as UI_GHOST_BUTTON in modes.py for the
# plain buttons, and inside ReverseToggle here for the checkable ones — with
# different numbers in each, which is why Reverse was a pill on three tabs and
# a square button on the fourth. One generator now, so they cannot drift.
GHOST_RADIUS = 8
GHOST_PAD_X = 18
GHOST_FG = _pal("#D6D6DE")
GHOST_PRESSED = _pal("#26272E")
GHOST_FG_OFF = _pal("#5C5C66")
GHOST_BORDER_OFF = _pal("#2C2D33")


def ghost_qss(selector: str = "QPushButton", font_size: int = 15,
              checked: bool = False, radius: int = GHOST_RADIUS,
              pad_x: int = GHOST_PAD_X) -> str:
    """The ghost look, for a QPushButton or a QToolButton.

    `checked` returns the "on" appearance, for a checkable control that has to
    show state. Note `:hover:enabled` rather than a bare `:hover`: once a
    widget carries any stylesheet it stops painting its own disabled state, so
    a plain hover rule lights up buttons that cannot be clicked — the same
    trap the toolbar's Undo and Redo fell into.
    """
    if checked:
        return (
            f"{selector} {{ background: {ACCENT}; color: white;"
            f" border: 1px solid {ACCENT_DARK}; border-radius: {radius}px;"
            f" padding: 0 {pad_x}px; font-size: {font_size}px; }}"
            f"{selector}:hover:enabled {{ background: {ACCENT_DARK};"
            f" border-color: {ACCENT_DARK}; }}"
            f"{selector}:disabled {{ background: {GHOST_BORDER_OFF};"
            f" color: {GHOST_FG_OFF}; border-color: {GHOST_BORDER_OFF}; }}"
        )
    return (
        f"{selector} {{ background: transparent; color: {GHOST_FG};"
        f" border: 1px solid {BORDER}; border-radius: {radius}px;"
        f" padding: 0 {pad_x}px; font-size: {font_size}px; }}"
        f"{selector}:hover:enabled {{ border-color: {ACCENT}; color: {_hover()}; }}"
        f"{selector}:pressed {{ background: {GHOST_PRESSED}; }}"
        f"{selector}:disabled {{ color: {GHOST_FG_OFF};"
        f" border-color: {GHOST_BORDER_OFF}; }}"
    )


# ---------------------------------------------------------------------------
# Gradient bar — a flat strip that paints a list of hex colors as a gradient
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Data values on the bars (values.py): level lines and the value under the pointer
# ---------------------------------------------------------------------------
def _scale():
    """The window's value scale when it is on, else None."""
    import values as _values
    return _values.SCALE if _values.SCALE.active() else None


def value_words(fraction: float, along: bool = True) -> str:
    """"2.5 Sv · 40% along" (data values), or "40% along" (`along` False:
    without the word, for the label that follows the pointer)."""
    f = min(1.0, max(0.0, float(fraction)))
    pct = f"{f * 100:.0f}%" + (" along" if along else "")
    s = _scale()
    if s is None:
        return pct
    units = f" {s.units}" if s.units else ""
    return f"{s.fmt(s.value_at(f))}{units} · {pct}"


def paint_level_lines(painter, rect, positions=None):
    """Faint lines across a bar at the levels (a dark and a light hairline
    side by side, so they show on any color). `positions`: fractions, else
    the scale's levels."""
    s = _scale()
    if positions is None:
        positions = s.level_fractions() if s is not None else []
    if not positions:
        return
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing, False)
    for f in positions:
        if not 0.0 < f < 1.0:
            continue
        x = int(round(rect.left() + f * rect.width()))
        painter.setPen(QPen(QColor(0, 0, 0, 80), 1))
        painter.drawLine(x - 1, rect.top() + 2, x - 1, rect.bottom() - 2)
        painter.setPen(QPen(QColor(255, 255, 255, 110), 1))
        painter.drawLine(x, rect.top() + 2, x, rect.bottom() - 2)
    painter.restore()


def show_value_tip(widget, event, width: float, left: float = 0.0):
    """The value (and percent) under the pointer, as a tooltip."""
    try:
        from PySide6.QtWidgets import QToolTip
        pos = event.position() if hasattr(event, "position") else event.pos()
        f = (float(pos.x()) - left) / max(1.0, float(width))
        gp = (event.globalPosition().toPoint() if hasattr(event, "globalPosition")
              else event.globalPos())
        QToolTip.showText(gp, value_words(f), widget)
    except Exception:                          # noqa: BLE001 - the readout is a nicety
        pass


def paint_hover(painter, widget, rect, x) -> None:
    """Where the pointer is on a bar or ruler: a thin line there and a label
    with the value and percent ("2.5 Sv · 40%"), drawn on the widget itself so
    it shows at once and isn't covered by a tooltip."""
    if x is None:
        return
    f = (float(x) - rect.left()) / max(1.0, float(rect.width()))
    if not -0.001 <= f <= 1.001:
        return
    text = value_words(f, along=False)
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(QPen(QColor(255, 255, 255, 200), 1))
    painter.drawLine(int(x), rect.top(), int(x), rect.bottom())
    font = painter.font()
    font.setPixelSize(12)
    font.setBold(True)
    painter.setFont(font)
    fm = QFontMetrics(font)
    w, h = fm.horizontalAdvance(text) + 14, min(rect.height(), fm.height() + 4)
    left = int(x) + 8
    if left + w > widget.width():
        left = int(x) - 8 - w                  # (the other side, near the right end)
    left = max(0, left)
    top = rect.top() + (rect.height() - h) // 2
    box = QRectF(left, top, w, h)
    painter.setPen(QPen(QColor(ACCENT), 1))
    painter.setBrush(QBrush(QColor(28, 28, 32, 235)))
    painter.drawRoundedRect(box, h / 2, h / 2)
    painter.setPen(QPen(QColor("#FFFFFF")))
    painter.drawText(box, int(Qt.AlignCenter), text)
    painter.restore()


class _Hover:
    """The pointer's place on a values-aware bar or ruler (paint_hover)."""

    def _hover_move(self, event):
        try:
            pos = event.position() if hasattr(event, "position") else event.pos()
            self._hover_x = float(pos.x())
        except Exception:                      # noqa: BLE001
            self._hover_x = None
        self.update()

    def _hover_leave(self):
        self._hover_x = None
        self.update()


def _swallow_tooltip(widget, event) -> bool:
    """True (handled) for a tooltip over a values-aware widget: the value and
    percent under the pointer are what it shows there, not a paragraph."""
    try:
        return bool(getattr(widget, "_values", False)) and event.type() == QEvent.ToolTip
    except Exception:                          # noqa: BLE001
        return False


class _ValueAware:
    """A bar that shows the levels and the value under the pointer when the
    scale is on (GradientBar, DiscreteBar)."""

    def _follow_values(self):
        import values as _values
        _values.NOTIFY.changed.connect(self._on_values)
        self.setMouseTracking(True)

    def _on_values(self):
        try:
            self.update()
        except RuntimeError:                   # (deleted)
            pass

    def mouseMoveEvent(self, event):
        if _scale() is not None:
            show_value_tip(self, event, self.width())
        parent = getattr(super(), "mouseMoveEvent", None)
        if parent is not None:
            parent(event)


class GradientBar(QWidget):
    """The colormap as a smooth bar. `values=True`: the levels drawn across
    it, and the value under the pointer, when the scale is on (values.py)."""

    def __init__(self, colors: Optional[List[str]] = None, height: int = 34, parent=None,
                 values: bool = False):
        super().__init__(parent)
        self._colors = colors or ["#333333", "#999999"]
        self._values = bool(values)
        self.setMinimumHeight(height)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        if self._values:
            _ValueAware._follow_values(self)

    _on_values = _ValueAware._on_values
    _hover_x = None

    def mouseMoveEvent(self, event):
        if self._values:
            _Hover._hover_move(self, event)

    def leaveEvent(self, event):
        if self._values:
            _Hover._hover_leave(self)

    def event(self, e):
        if _swallow_tooltip(self, e):
            return True
        return super().event(e)

    def set_colors(self, colors: List[str]):
        self._colors = colors if colors else ["#333333", "#999999"]
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = self.rect()
        grad = QLinearGradient(rect.topLeft(), rect.topRight())
        n = len(self._colors)
        for i, hex_color in enumerate(self._colors):
            pos = 0.0 if n == 1 else i / (n - 1)
            grad.setColorAt(pos, QColor(hex_color))
        # A thin outline, so a pale end of the colormap still reads against a
        # light page (on the dark surface it is barely there).
        painter.setPen(QPen(QColor(_pal("#0E0F12")), 1))
        painter.setBrush(QBrush(grad))
        painter.drawRoundedRect(QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5), 6, 6)
        if self._values:
            paint_level_lines(painter, rect)
            paint_hover(painter, self, rect, getattr(self, "_hover_x", None))


# ---------------------------------------------------------------------------
# Number field — type-in integer entry, clamped, optionally with a suffix
# ---------------------------------------------------------------------------
class NumberField(QLineEdit):
    """Integer entry that clamps to a range and never shows a stale value.

    Accepts '62', '62%', ' 62 % ' and '61.7' (rounded). Anything unparseable
    reverts to the last accepted value, so what's on screen always matches
    what the app is using.
    """

    valueEdited = Signal(int)  # only on a real, committed change

    def __init__(self, value: int, minimum: int, maximum: int, suffix: str = "",
                 width: int = 64, parent=None):
        super().__init__(parent)
        self._min = minimum
        self._max = maximum
        self._suffix = suffix
        self._value = self._clamp(value)
        self.setFixedWidth(width)
        self.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.setText(self._format(self._value))
        self.editingFinished.connect(self._commit)

    # -- helpers ---------------------------------------------------------
    def _clamp(self, v: int) -> int:
        return max(self._min, min(self._max, int(v)))

    def _format(self, v: int) -> str:
        return f"{v}{self._suffix}"

    def value(self) -> int:
        return self._value


    def set_value(self, value: int):
        """Set programmatically — updates the text, emits nothing."""
        self._value = self._clamp(value)
        self.setText(self._format(self._value))

    def _commit(self):
        text = self.text().strip()
        if self._suffix:
            text = text.rstrip(self._suffix).strip()
        try:
            parsed = int(round(float(text)))
        except ValueError:
            self.setText(self._format(self._value))  # revert
            return
        parsed = self._clamp(parsed)
        changed = parsed != self._value
        self._value = parsed
        self.setText(self._format(parsed))
        if changed:
            self.valueEdited.emit(parsed)


class FractionField(NumberField):
    """Entry for a 0..1 position, shown to two decimals.

    Stored as an integer number of hundredths so all of NumberField's
    clamping and revert-on-garbage behaviour is reused unchanged; only the
    reading and writing of the text differ. The exact position is kept as
    well (a level's place need not be a whole hundredth).

    Input is read forgivingly, because the same position gets talked about
    both ways: anything at or below 1 is a fraction ('0.3', '.3'), anything
    above is a percentage ('30', '30%'). The field always writes back the
    fraction, so there is never a doubt about which one is on screen.

    `values=True`: with the window's value scale on (values.py), it shows
    and takes a data value instead ('0', '-2.5'), turned into its place along
    the colormap. `percent=True`: shown and typed as a percent ('50%', '37.5%').
    """

    #: Emitted with the committed position as a fraction.
    fractionEdited = Signal(float)
    #: (Class defaults: NumberField's __init__ formats the text already.)
    _values = False
    _percent = False
    _exact = 0.5

    def __init__(self, value: float = 0.5, width: int = 64, parent=None,
                 values: bool = False, percent: bool = False):
        super().__init__(int(round(value * 100)), 0, 100, "", width, parent)
        self._values = bool(values)
        self._percent = bool(percent)
        self._exact = float(value)
        self.setText(self._format(self._value))
        if self._values:
            import values as _values
            _values.NOTIFY.changed.connect(self._on_scale)

    def _scale(self):
        if not self._values:
            return None
        import values as _values
        return _values.SCALE if _values.SCALE.active() else None

    def _on_scale(self):
        try:
            self.setText(self._format(self._value))
        except RuntimeError:                   # (deleted with its tab)
            pass

    def _format(self, v: int) -> str:
        scale = self._scale()
        if scale is not None:
            exact = getattr(self, "_exact", v / 100.0)
            return scale.fmt(scale.value_at(exact))
        if self._percent:
            pct = getattr(self, "_exact", v / 100.0) * 100.0
            text = f"{pct:.1f}".rstrip("0").rstrip(".")
            return f"{text}%"
        return f"{v / 100:.2f}"

    def fraction(self) -> float:
        return self._exact

    def set_fraction(self, value: float):
        self._exact = min(1.0, max(0.0, float(value)))
        self.set_value(int(round(self._exact * 100)))

    def _commit(self):
        text = self.text().strip().rstrip("%").strip()
        try:
            parsed = float(text)
        except ValueError:
            self.setText(self._format(self._value))
            return
        scale = self._scale()
        if scale is not None:
            # A data value: its place along the colormap, kept exactly.
            exact = min(1.0, max(0.0, scale.fraction_of(parsed)))
        elif self._percent:
            exact = min(1.0, max(0.0, parsed / 100.0))     # (always a percent here)
        else:
            exact = parsed if parsed <= 1 else parsed / 100.0
            exact = min(1.0, max(0.0, exact))
        changed = abs(exact - self._exact) > 1e-12
        self._exact = exact
        self._value = self._clamp(int(round(exact * 100)))
        self.setText(self._format(self._value))
        if changed:
            self.valueEdited.emit(self._value)
            self.fractionEdited.emit(exact)


def link_slider_and_field(slider: QSlider, field: NumberField, on_change=None):
    """Two-way bind a slider and a NumberField without feedback loops.

    `on_change(value)` fires once per real change, from whichever widget the
    user touched.
    """
    def from_slider(value: int):
        if field.value() != value:
            field.set_value(value)
        if on_change:
            on_change(value)

    def from_field(value: int):
        if slider.value() != value:
            slider.setValue(value)  # emits -> from_slider -> on_change
        elif on_change:
            on_change(value)

    slider.valueChanged.connect(from_slider)
    field.valueEdited.connect(from_field)


# ---------------------------------------------------------------------------
# Discrete bar — the same colormap chopped into N flat boxes
# ---------------------------------------------------------------------------
def box_colors(colors: List[str], n: int) -> List[str]:
    """The colors of n boxes: with data values (the boxes are the plot's
    level bands), each band's middle color (cmap_utils.band_colors), so a
    color placed at a value is in that value's box; without, as
    plt.get_cmap(name, n) picks them (ends included)."""
    try:
        import values as _values
        if _values.SCALE.active():
            return cu.band_colors(colors, n)
    except Exception:                          # noqa: BLE001 - (no scale) as before
        pass
    return cu.resample_hex_list(colors, n)


class DiscreteBar(QWidget):
    """Shows what the colormap looks like sampled down to N levels.

    Matches ``plt.get_cmap(name, N)``: N colors taken at evenly spaced
    positions across the full range, endpoints included.
    """

    GAP = 2

    def __init__(self, colors: Optional[List[str]] = None, n_boxes: int = 10,
                 height: int = 34, parent=None, values: bool = False):
        super().__init__(parent)
        self._colors = colors or ["#333333", "#999999"]
        self._n = max(2, n_boxes)
        self._values = bool(values)
        self.setMinimumHeight(height)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        if self._values:
            _ValueAware._follow_values(self)

    _on_values = _ValueAware._on_values
    _hover_x = None

    def mouseMoveEvent(self, event):
        if self._values:
            _Hover._hover_move(self, event)

    def leaveEvent(self, event):
        if self._values:
            _Hover._hover_leave(self)

    def event(self, e):
        if _swallow_tooltip(self, e):
            return True
        return super().event(e)

    def set_colors(self, colors: List[str]):
        self._colors = colors if colors else ["#333333", "#999999"]
        self.update()

    def set_n_boxes(self, n: int):
        self._n = max(2, n)
        self.update()

    def n_boxes(self) -> int:
        return self._n

    def box_colors(self) -> List[str]:
        return box_colors(self._colors, self._n)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = self.rect()
        colors = self.box_colors()
        n = len(colors)
        if n == 0:
            return

        painter.setPen(QPen(QColor(_pal("#0E0F12")), 1))   # see GradientBar
        total = rect.width()
        for i, hex_color in enumerate(colors):
            # Compute edges from the full width so rounding never leaves a gap
            # at the right-hand end.
            x0 = round(i * total / n)
            x1 = round((i + 1) * total / n)
            w = max(1, x1 - x0 - (self.GAP if i < n - 1 else 0))
            painter.setBrush(QBrush(QColor(hex_color)))
            painter.drawRoundedRect(
                QRectF(rect.left() + x0, rect.top(), w, rect.height()).adjusted(0.5, 0.5, -0.5, -0.5),
                3, 3)
        if self._values:
            paint_level_lines(painter, rect)
            paint_hover(painter, self, rect, getattr(self, "_hover_x", None))


#: Where the percent ruler puts a labelled tick, and where a small one.
RULER_MAJOR = 0.2
RULER_MINOR = 0.1


class PercentRuler(QWidget):
    """A 0–100% scale to sit directly under a colormap bar.

    Every bar in this app runs edge to edge, so a position on one is a
    fraction of its width and nothing on screen says what that fraction is.
    You can see that a splice seam is "somewhere past the middle" or that a
    rebalance handle has moved "a bit left"; this is what turns that into 60%
    and 45%.

    It aligns by construction rather than by arithmetic: the ruler is the same
    width as the widget above it and draws 0% at its left edge and 100% at its
    right, so putting it in the same column of the same layout is all the
    alignment there is to get right. `set_inset` is for the one case that is
    not true — a bar with padding of its own.
    """

    HEIGHT = 20
    MAJOR_TICK = 7
    MINOR_TICK = 5
    #: The half-steps: halfway between the ticks (every 5% in percent;
    #: halfway between the labelled values in data values).
    HALF_TICK = 3
    #: The midpoint caret's half-width.
    CARET = 5
    LABEL_FS = 10
    TICK_COLOR = _pal("#5C5C66")
    LABEL_COLOR = _pal("#8A8A96")

    #: In data values: the level ticks (the accent's light shade) and the
    #: numbers, brighter than the percent scale's, so they read on the dark
    #: surface as the thing to look at.
    LEVEL_COLOR = _pal("#B9B4F0")
    VALUE_LABEL_COLOR = _pal("#D6D6DE")
    VALUE_TICK_COLOR = _pal("#9C9CA8")

    def __init__(self, height: int = HEIGHT, major: float = RULER_MAJOR,
                 minor: float = RULER_MINOR, parent=None, values: bool = False):
        super().__init__(parent)
        self._major = major
        self._minor = minor
        self._left_inset = 0
        self._right_inset = 0
        #: Under a colormap's bar (a ruler that can be in data values): its
        #: middle marked by default.
        self._midpoint = bool(values)
        self._marks: List[float] = []
        #: Under the finished colormap: in data values when the window's
        #: value scale is on (values.py). A ruler of a source colormap stays
        #: in percent: no data values belong to it.
        self._values = bool(values)
        self._tip = ""
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        if self._values:
            import values as _values
            _values.NOTIFY.changed.connect(self._on_scale)
            self.setMouseTracking(True)        # (the value under the pointer)
            self.setCursor(Qt.PointingHandCursor)   # (a click flips values / percent)

    def hover_text(self, x: float) -> str:
        """What the ruler says at x: "2.5 Sv · 40% along" with data values,
        "40% along" otherwise."""
        left = self._left_inset
        right = self.width() - self._right_inset
        f = (float(x) - left) / max(1, right - left)
        if not self._scale_on():
            return f"{min(1.0, max(0.0, f)) * 100:.0f}% along"
        return value_words(f)

    _hover_x = None

    def mouseMoveEvent(self, event):
        if self._values:
            _Hover._hover_move(self, event)    # (the value and percent, drawn)
        parent = getattr(super(), "mouseMoveEvent", None)
        if parent is not None:
            parent(event)

    def leaveEvent(self, event):
        if self._values:
            _Hover._hover_leave(self)
        parent = getattr(super(), "leaveEvent", None)
        if parent is not None:
            parent(event)

    def mousePressEvent(self, event):
        """Click: every ruler flips between data values and percent (the
        levels stay marked either way)."""
        if self._scale_on():
            import values as _values
            _values.SCALE.rulers_percent = not _values.SCALE.rulers_percent
            _values.changed()
            return
        parent = getattr(super(), "mousePressEvent", None)
        if parent is not None:
            parent(event)

    def _on_scale(self):
        try:
            self.update()
            self._show_tip()
        except RuntimeError:                   # (deleted with its tab)
            pass

    def setToolTip(self, text: str):
        self._tip = text
        self._show_tip()

    def _show_tip(self):
        import values as _values
        if self._values and _values.SCALE.active():
            s = _values.SCALE
            units = f" ({s.units})" if s.units else ""
            now = "percent" if s.rulers_percent else f"data values{units}"
            other = f"data values{units}" if s.rulers_percent else "percent"
            text = (f"In {now} ({s.how}). The light ticks are the levels; point anywhere "
                    f"for the value and percent there. Click to show {other}.")
        else:
            text = self._tip
        setter = getattr(super(), "setToolTip", None)
        if setter is not None:
            setter(text)

    def _scale_on(self) -> bool:
        """Under the finished colormap, with data values set."""
        if not self._values:
            return False
        import values as _values
        return _values.SCALE.active()

    def _value_mode(self) -> bool:
        """Labelled in data values (not flipped to percent)."""
        if not self._scale_on():
            return False
        import values as _values
        return not _values.SCALE.rulers_percent

    def set_inset(self, left: int, right: int):
        """Match a bar that does not run the full width of its own widget."""
        self._left_inset, self._right_inset = int(left), int(right)
        self.update()

    def show_midpoint(self, on: bool):
        """Call out 50% in the accent colour, with a caret pointing at the bar."""
        self._midpoint = bool(on)
        self.update()

    def set_marks(self, marks: List[float]):
        """Extra positions worth pointing at — splice seams, say."""
        self._marks = [float(m) for m in marks if 0.0 <= float(m) <= 1.0]
        self.update()

    def _x(self, fraction: float) -> float:
        left = self._left_inset
        right = self.width() - self._right_inset
        return left + fraction * max(1, right - left)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        font = painter.font()
        font.setPixelSize(self.LABEL_FS)
        painter.setFont(font)
        metrics = QFontMetrics(font)
        top = 0
        if self._value_mode():
            self._paint_values(painter, metrics, top)
            return

        # Every tick (each `minor`, 10%) with a half-step between each two;
        # labelled every 10% when the ruler has room for it, else every
        # `major` (20%), the labelled ones longer.
        span = max(1.0, self.width() - self._left_inset - self._right_inset)
        steps = max(1, int(round(1.0 / self._minor)))
        room = span / steps >= metrics.horizontalAdvance("100%") + 8
        label_every = 1 if room else max(1, int(round(self._major / self._minor)))
        painter.setPen(QPen(QColor(self.TICK_COLOR), 1))
        for i in range(2 * steps):
            if i % 2:
                x = self._x(i / (2.0 * steps))
                painter.drawLine(int(x), top, int(x), top + self.HALF_TICK)
        for i in range(steps + 1):
            fraction = i / steps
            x = self._x(fraction)
            labelled = i % label_every == 0
            mid = self._midpoint and abs(fraction - 0.5) < 1e-9
            painter.setPen(QPen(QColor(self.TICK_COLOR), 1))
            painter.drawLine(int(x), top, int(x),
                             top + (self.MAJOR_TICK if labelled else self.MINOR_TICK))
            if not labelled:
                continue
            text = f"{round(fraction * 100)}%"
            width = metrics.horizontalAdvance(text)
            # The end labels are pulled inside the ends rather than centred on
            # them, so "0%" and "100%" are not half cut off by the widget edge.
            left = x - width / 2
            left = max(0, min(left, self.width() - width))
            painter.setPen(QPen(QColor(ACCENT if mid else self.LABEL_COLOR)))
            painter.drawText(int(left), top + self.MAJOR_TICK + metrics.ascent() + 1,
                             text)

        if self._scale_on():
            # Flipped to percent: the levels still marked, as light ticks.
            import values as _values
            painter.setPen(QPen(QColor(self.LEVEL_COLOR), 2))
            for f in _values.SCALE.level_fractions():
                x = int(self._x(f))
                painter.drawLine(x, top, x, top + self.MINOR_TICK + 1)

        self._paint_midpoint(painter, top)
        self._paint_marks(painter, top)

    def _paint_midpoint(self, painter, top: int):
        """The middle of the colormap (50%), in percent and in data values
        alike: an accent line down the ruler and a caret pointing up at the
        bar (a coloured tick on its own reads as one more gradation)."""
        if not self._midpoint:
            return
        x = int(self._x(0.5))
        painter.setPen(QPen(QColor(ACCENT), 2))
        painter.drawLine(x, top, x, top + self.MAJOR_TICK + 1)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(QColor(ACCENT)))
        painter.drawPolygon(QPolygon([
            QPoint(x, top),
            QPoint(x - self.CARET, top + self.CARET + 2),
            QPoint(x + self.CARET, top + self.CARET + 2),
        ]))
        painter.setBrush(Qt.NoBrush)

    def _paint_values(self, painter, metrics, top: int):
        """The scale in data values: a short light tick at every level, a
        longer one with its number at the values labelled (the levels when
        there are few, else round numbers), labels that would overlap left out."""
        import values as _values
        s = _values.SCALE
        painter.setPen(QPen(QColor(self.LEVEL_COLOR), 2))
        for f in s.level_fractions():
            x = int(self._x(f))
            painter.drawLine(x, top, x, top + self.MINOR_TICK + 1)
        ticks = s.ticks()
        # Half-steps: halfway (in value) between every two ticks, levels and
        # labelled values alike (left out where they would crowd).
        every = sorted(set(round(float(v), 12) for v in
                           list(ticks) + [v for v in s.levels if s.vmin <= v <= s.vmax]))
        painter.setPen(QPen(QColor(self.VALUE_TICK_COLOR), 1))
        for a, b in pairwise(every):
            xa, xb = self._x(s.fraction_of(a)), self._x(s.fraction_of(b))
            if xb - xa < 6:
                continue
            x = int(self._x(s.fraction_of((a + b) / 2.0)))
            painter.drawLine(x, top, x, top + self.HALF_TICK + 1)
        last_right = -1e9
        for v in ticks:
            f = s.fraction_of(v)
            x = self._x(f)
            painter.setPen(QPen(QColor(self.VALUE_TICK_COLOR), 1))
            painter.drawLine(int(x), top, int(x), top + self.MAJOR_TICK)
            text = s.fmt(v)
            width = metrics.horizontalAdvance(text)
            left = max(0, min(x - width / 2, self.width() - width))
            if left < last_right + 6:
                continue                       # (would run into the last label)
            painter.setPen(QPen(QColor(self.VALUE_LABEL_COLOR)))
            painter.drawText(int(left), top + self.MAJOR_TICK + metrics.ascent() + 1, text)
            last_right = left + width
        self._paint_midpoint(painter, top)
        self._paint_marks(painter, top)

    def _paint_marks(self, painter, top: int):
        if self._values and self._hover_x is not None:
            r = self.rect()
            inner = QRect(r.left() + self._left_inset, r.top(),
                          max(1, r.width() - self._left_inset - self._right_inset), r.height())
            paint_hover(painter, self, inner, self._hover_x)
        if self._marks:
            # Dashed, so they read as "something is here" rather than as one
            # more gradation of the scale.
            painter.setPen(QPen(QColor(_pal("#C7C7D1")), 1, Qt.DashLine))
            for fraction in self._marks:
                x = int(self._x(fraction))
                painter.drawLine(x, top, x, top + self.MAJOR_TICK + 3)


# ---------------------------------------------------------------------------
# Colormap preview icons + a combo box that shows them
# ---------------------------------------------------------------------------
_ICON_CACHE: dict = {}


def cmap_icon(name: str, width: int = 104, height: int = 16, reversed_: bool = False) -> QIcon:
    """A small left-to-right gradient swatch for `name`, cached by parameters.

    This project's own colormaps change as you edit the tab behind them, so
    the cache key carries the registry's revision: a swatch drawn from an old
    version of the splice tab is a different picture and deserves a different
    key, and the stale entries are worth nothing but are also tiny.
    """
    key = (name, width, height, reversed_,
           cu.studio_revision() if cu.is_studio_name(name) else 0)
    cached = _ICON_CACHE.get(key)
    if cached is not None:
        return cached

    n_stops = 48
    try:
        rgba = cu.sample_colormap(name, n_stops, 0.0, 1.0, reversed_)
    except Exception:
        rgba = [(0.2, 0.2, 0.2, 1.0)] * n_stops
    icon = _swatch_icon(rgba, width, height)
    _ICON_CACHE[key] = icon
    return icon


def colors_icon(colors: List[str], width: int = 104, height: int = 16) -> QIcon:
    """The same swatch for a list of #RRGGBB colors (a colormap that has no
    name to look up: one from Colormap Studio, on a Plot Studio layer)."""
    key = ("colors", tuple(colors), width, height)
    cached = _ICON_CACHE.get(key)
    if cached is None:
        from matplotlib.colors import to_rgba
        rgba = [to_rgba(h) for h in colors]
        cached = _ICON_CACHE[key] = _swatch_icon(rgba, width, height)
    return cached


def _swatch_icon(rgba, width: int, height: int) -> QIcon:
    """A rounded gradient through `rgba` (0..1 tuples), left to right."""
    pix = QPixmap(width, height)
    pix.fill(QColor(_pal("#26272E")))
    painter = QPainter(pix)
    grad = QLinearGradient(0, 0, width, 0)
    for i, c in enumerate(rgba):
        r, g, b, _a = cu.rgba_to_qcolor_tuple(c)
        grad.setColorAt(i / (len(rgba) - 1), QColor(r, g, b))
    painter.setPen(Qt.NoPen)
    painter.setBrush(QBrush(grad))
    painter.drawRoundedRect(0, 0, width, height, 3, 3)
    painter.end()
    return QIcon(pix)


#: Greyed-out text for entries that exist but can't be picked.
DISABLED_FG = _pal("#63636E")

# NOTE on the missing `color:` at view level. A blanket `color` on
# QAbstractItemView paints *every* row, and it outranks the per-item
# Qt.ForegroundRole, so a greyed-out item stayed bright. Colour is set on
# ::item / ::item:disabled instead. If those sub-control rules don't match on
# some platform style, nothing sets a colour at all and the per-item
# foreground brush takes over — either way a disabled row ends up dim.
#: Default row height for a popup whose items carry no icon.
POPUP_ROW_MIN_H = 26


def popup_item_rules(icon_height: Optional[int] = None) -> str:
    """The `::item` metrics, written for BOTH selectors that can match.

    This is the whole fix for swatches that came out microscopic once the
    dropdown was open. Qt style sheets cascade by CSS2 specificity, and a
    popup view is reachable two ways: by its own stylesheet
    (`QAbstractItemView::item`, one type selector) and through its combo's
    (`QComboBox QAbstractItemView::item`, two). The combo's rule is more
    specific, so it won — and it only ever set a colour, so the row lost the
    `min-height` the view's rule had given it. Qt's delegate then scaled each
    96x14 gradient down to fit a row collapsed to text height, which is
    exactly the sliver you see. The closed combo was unaffected because it
    draws the icon itself at the field's full height.

    Writing the same metrics into both selectors means whichever one wins
    carries them.
    """
    height = POPUP_ROW_MIN_H if icon_height is None else icon_height + 12
    body = f"{{ min-height: {height}px; padding: 2px 6px; }}"
    return (f"QAbstractItemView::item {body}\n"
            f"QComboBox QAbstractItemView::item {body}\n")


COMBO_POPUP_STYLE = f"""
QComboBox QAbstractItemView {{
    background: {_pal('#26272E')};
    border: 1px solid {BORDER};
    border-radius: 8px;
    outline: none;
    padding: 4px;
    selection-background-color: {ACCENT};
    selection-color: white;
}}
QComboBox QAbstractItemView::item {{ color: {_pal('#EDEDF2')}; }}
QComboBox QAbstractItemView::item:disabled {{
    color: {DISABLED_FG};
    selection-background-color: transparent;
    selection-color: {DISABLED_FG};
}}
""" + popup_item_rules()

#: The same rules addressed straight at the popup view. Setting a stylesheet on
#: the combo relies on descendant matching reaching a popup that is its own
#: top-level window; setting it on the view itself does not.
VIEW_POPUP_STYLE = f"""
QAbstractItemView {{
    background: {_pal('#26272E')};
    border: 1px solid {BORDER};
    border-radius: 8px;
    outline: none;
    padding: 4px;
    selection-background-color: {ACCENT};
    selection-color: white;
}}
QAbstractItemView::item {{ color: {_pal('#EDEDF2')}; }}
QAbstractItemView::item:disabled {{
    color: {DISABLED_FG};
    selection-background-color: transparent;
    selection-color: {DISABLED_FG};
}}
""" + popup_item_rules()


def style_combo_popup(combo: QComboBox, extra: str = ""):
    """Make a combo's popup match the app, including greyed-out rows.

    Belt, braces and a third layer, because which one actually paints the text
    depends on the platform style:
      1. a stylesheet on the view itself (most reliable),
      2. the view's Disabled/Text palette entry,
      3. per-item foreground brushes set by the caller.
    """
    view = combo.view()
    view.setStyleSheet(VIEW_POPUP_STYLE + extra)
    palette = view.palette()
    palette.setColor(QPalette.Disabled, QPalette.Text, QColor(DISABLED_FG))
    palette.setColor(QPalette.Disabled, QPalette.HighlightedText, QColor(DISABLED_FG))
    view.setPalette(palette)


#: Where a picker keeps each colormap's color vision rating (a CvdRating).
try:
    RATING_ROLE = Qt.UserRole + 41
except TypeError:                              # the Qt stand-in of the tests
    RATING_ROLE = 256 + 41
#: A loaded colormap's place in CmapComboBox's loaded list (set_entries), and
#: a row that is a heading or a note rather than a colormap.
LOADED_ROLE, HEADER_ROLE = RATING_ROLE + 2, RATING_ROLE + 3


def _disable(combo, row: int) -> None:
    """A combo's row shown, but not one to choose (a heading)."""
    item = combo.model().item(row) if hasattr(combo.model(), "item") else None
    if item is not None and hasattr(item, "setEnabled"):
        item.setEnabled(False)
#: The mark after a colormap's name: symbol and color, so the color is never
#: the only sign. Checked for contrast on the dark and light surfaces.
RATING_MARKS = {
    "safe": ("\u2713", _pal("#4DC48B")),
    "caution": ("!", _pal("#E1A43C")),
    "problem": ("\u2715", _pal("#E8626A")),
}
#: Room kept at the end of each row for the mark.
RATING_MARK_W = 26


def rating_tooltip(name: str) -> str:
    """A picker row's tooltip: the colormap's name and its rating in words."""
    try:
        return f"{name}: {cu.cvd_rating(name).words()}"
    except Exception:                          # noqa: BLE001
        return name


class _SwatchDelegate(QStyledItemDelegate):
    """Reserves a row tall enough for the gradient swatch, come what may.

    The third layer, and the one that does not depend on a stylesheet
    reaching the popup or on the view keeping the icon size it was given: a
    delegate's sizeHint is asked for directly and cannot be out-specified.
    """

    def __init__(self, icon_w: int, icon_h: int, parent=None):
        super().__init__(parent)
        self._icon_w = icon_w
        self._icon_h = icon_h
        self._row_w = icon_w + 24

    def set_row_width(self, width: int):
        """Every row asks for the same width, so set it from the widest name.

        This matters because the view has uniformItemSizes set: Qt then sizes
        every row from ONE item's hint, so a hint measured per-item would
        size the whole list from whatever happened to be first.
        """
        self._row_w = max(self._icon_w + 24, int(width))

    def sizeHint(self, option=None, index=None):
        base = super().sizeHint(option, index)
        height = max(self._icon_h + 12, base.height() if base else 0)
        width = max(self._row_w, (base.width() if base else 0) + RATING_MARK_W)
        return QSize(width, height)

    def paint(self, painter, option, index):
        """The row as usual, then its color vision mark at the right-hand end.
        A separator is a thin line across the row; a heading ("Loaded") its
        words, small and muted."""
        if index is not None and index.data(Qt.AccessibleDescriptionRole) == "separator":
            painter.save()
            painter.setPen(QPen(QColor(_pal("#3A3B42")), 1))
            y = option.rect.center().y()
            painter.drawLine(option.rect.left() + 8, y, option.rect.right() - 8, y)
            painter.restore()
            return
        if index is not None and index.data(HEADER_ROLE):
            painter.save()
            font = option.font
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(QColor(DISABLED_FG))
            painter.drawText(option.rect.adjusted(10, 0, -8, 0),
                             Qt.AlignLeft | Qt.AlignVCenter, str(index.data() or ""))
            painter.restore()
            return
        super().paint(painter, option, index)
        rating = index.data(RATING_ROLE) if index is not None else None
        mark = RATING_MARKS.get(getattr(rating, "rating", None))
        if mark is None:
            return
        symbol, color = mark
        painter.save()
        font = option.font
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(color))
        painter.drawText(option.rect.adjusted(0, 0, -8, 0),
                         Qt.AlignRight | Qt.AlignVCenter, symbol)
        painter.restore()


class CmapComboBox(QComboBox):
    """Colormap picker whose entries carry a gradient preview swatch."""

    def __init__(self, names: Optional[List[str]] = None, current: Optional[str] = None,
                 icon_width: int = 104, icon_height: int = 16, parent=None):
        super().__init__(parent)
        self._icon_w = icon_width
        self._icon_h = icon_height
        self._reversed = False
        self.setMaxVisibleItems(18)

        # The closed combo and the popup list keep *separate* icon sizes: the
        # popup falls back to the style's small-icon metric and shrinks the
        # swatch. Set both so an open dropdown looks like the closed one.
        self._icon_size = QSize(icon_width, icon_height)
        self.setIconSize(self._icon_size)
        self._delegate = _SwatchDelegate(icon_width, icon_height, self)
        self.setItemDelegate(self._delegate)
        self._apply_popup_metrics()
        style_combo_popup(self, popup_item_rules(icon_height))
        if names:
            self.set_names(names, current)

    # -- keeping the popup's swatches full size ----------------------------
    #: Gap between swatch and name, plus the view's own padding and border.
    POPUP_CHROME = 34
    #: Room for a scrollbar, which appears once the list is long.
    POPUP_SCROLLBAR = 18
    #: A name long enough to need more than this is worth eliding after all.
    POPUP_MAX_W = 560

    def popup_width(self) -> int:
        """How wide the list has to be for the longest name to fit.

        Qt makes the popup exactly as wide as the combo, and these combos are
        deliberately narrow — a row of them sets the page's minimum width, so
        they are capped at ~205px. With a 96px swatch in front of the name
        that leaves about a hundred pixels of text, which is where the longer
        colormap names were being cut off. The popup is a floating window and
        is under no such constraint, so it gets sized to its own contents
        instead of inheriting a constraint meant for the closed control.
        """
        return max(self.width(), min(self.content_width(), self.POPUP_MAX_W))

    def content_width(self) -> int:
        """Swatch + the longest name + the view's own chrome."""
        widest = 0
        if self.count():
            metrics = QFontMetrics(self.font())
            widest = max(metrics.horizontalAdvance(self.itemText(i))
                         for i in range(self.count()))
        return (self._icon_w + widest + self.POPUP_CHROME + self.POPUP_SCROLLBAR
                + RATING_MARK_W)

    def _apply_popup_metrics(self):
        """Re-assert everything the popup needs to draw a full, legible row."""
        view = self.view()
        if view is None:
            return
        view.setIconSize(self._icon_size)
        view.setUniformItemSizes(True)
        width = self.popup_width()
        view.setMinimumWidth(width)
        # Without this Qt shortens a name to "gist_ear…" to fit the row it
        # thinks it has, which is the clipping in a subtler disguise.
        view.setTextElideMode(Qt.ElideNone)
        # The delegate goes on the view too: a combo hands its popup a fresh
        # one whenever the stylesheet machinery swaps delegates underneath.
        delegate = self.__dict__.get("_delegate")
        if delegate is not None:
            delegate.set_row_width(width - self.POPUP_SCROLLBAR)
            view.setItemDelegate(delegate)

    def setStyleSheet(self, sheet: str):
        """Keep the popup's row metrics whatever else the caller sets.

        Callers style these combos with a sheet of their own, and anything
        containing `QComboBox QAbstractItemView::item` outranks the view's own
        rule — silently dropping the row height and shrinking every swatch.
        Appending the metrics means the combo's sheet carries them too, so the
        more specific rule is still the right one.
        """
        super().setStyleSheet(sheet + popup_item_rules(self._icon_h))
        self._apply_popup_metrics()

    def showPopup(self):
        """Last line of defence: re-assert the metrics as the list opens.

        Repopulating the model (every category change calls `set_names`) can
        hand the combo a fresh view, and a fresh view has the style's tiny
        default icon size. Setting it here is immune to whatever happened
        earlier in the widget's life.
        """
        self._apply_popup_metrics()
        super().showPopup()

    def set_reversed(self, reversed_: bool):
        """Flip the preview swatches to match a reversed colormap."""
        if reversed_ == self._reversed:
            return
        self._reversed = reversed_
        loaded = self.__dict__.get("_loaded") or []
        rows = self.__dict__.get("_loaded_rows") or {}
        heads = self.__dict__.get("_header_rows") or set()
        for i in range(self.count()):
            if i in rows:
                colors = loaded[rows[i]][1]
                self.setItemIcon(i, colors_icon(colors[::-1] if reversed_ else colors,
                                                self._icon_w, self._icon_h))
            elif i in heads:
                continue
            elif self.itemText(i):
                self.setItemIcon(i, cmap_icon(self.itemText(i), self._icon_w, self._icon_h,
                                              reversed_))

    def set_entries(self, names: List[str], loaded=(), current=None,
                    empty: str = "") -> None:
        """Named colormaps (`names`), then, under a line and a "Loaded"
        heading, colormaps that have no name to look up: (label, colors,
        tooltip) each (one from Colormap Studio on a Plot Studio layer).
        `current`: a name, or ("loaded", k) for the k-th loaded one; None:
        nothing chosen. `empty`: the words shown (greyed) when there is
        neither. No signal."""
        self._loaded = [(str(a), list(c), str(t or "")) for a, c, t in loaded]
        # (rows kept here: a separator is a row in Qt, and the roles below
        # only feed the drawing)
        self._loaded_rows, self._header_rows = {}, set()
        blocked = self.blockSignals(True)
        try:
            self.clear()
            for i, name in enumerate(names):
                self.addItem(cmap_icon(name, self._icon_w, self._icon_h, self._reversed), name)
                self.set_rating(i, name)
            if self._loaded:
                if names:
                    self.insertSeparator(self.count())
                self.addItem(QIcon(), "Loaded")
                self._header_rows.add(self.count() - 1)
                self.setItemData(self.count() - 1, True, HEADER_ROLE)
                _disable(self, self.count() - 1)
                for k, (label, colors, tip) in enumerate(self._loaded):
                    shown = colors[::-1] if self._reversed else colors
                    self.addItem(colors_icon(shown, self._icon_w, self._icon_h), label)
                    self._loaded_rows[self.count() - 1] = k
                    self.setItemData(self.count() - 1, k, LOADED_ROLE)
                    if tip:
                        self.setItemData(self.count() - 1, tip, Qt.ToolTipRole)
            if not names and not self._loaded and empty:
                self.addItem(QIcon(), empty)
                self._header_rows.add(0)
                self.setItemData(0, True, HEADER_ROLE)
                _disable(self, 0)
            index = -1
            if isinstance(current, tuple) and current[:1] == ("loaded",):
                index = next((i for i, k in self._loaded_rows.items() if k == current[1]), -1)
            elif isinstance(current, str) and current in names:
                index = names.index(current)
            self.setCurrentIndex(index)
        finally:
            self.blockSignals(blocked)
        self._apply_popup_metrics()

    def current_loaded(self) -> Optional[int]:
        """Which loaded colormap is chosen (its place in `loaded`), or None."""
        return (self.__dict__.get("_loaded_rows") or {}).get(self.currentIndex())

    def is_heading(self, row: int) -> bool:
        """Whether `row` is a heading or a note (not a colormap)."""
        return row in (self.__dict__.get("_header_rows") or set())

    def is_custom(self) -> bool:
        return self.current_loaded() is not None

    def refresh_studio_icons(self):
        """Redraw the swatches of this project's own colormaps.

        Called when a tab comes back into view. Those entries are pictures of
        what another tab currently holds, and the combo drew them whenever it
        was last populated — which may have been several edits ago.
        """
        for i in range(self.count()):
            name = self.itemText(i)
            if cu.is_studio_name(name):
                self.setItemIcon(i, cmap_icon(name, self._icon_w, self._icon_h,
                                              self._reversed))
        self.refresh_ratings()

    def set_names(self, names: List[str], current: Optional[str] = None) -> str:
        """Repopulate without emitting signals. Returns the name left selected."""
        if not names:
            return ""
        self._loaded, self._loaded_rows, self._header_rows = [], {}, set()
        blocked = self.blockSignals(True)
        try:
            self.clear()
            for i, name in enumerate(names):
                self.addItem(cmap_icon(name, self._icon_w, self._icon_h, self._reversed), name)
                self.set_rating(i, name)
            self.setCurrentIndex(names.index(current) if current in names else 0)
        finally:
            self.blockSignals(blocked)
        self._apply_popup_metrics()
        return self.currentText()

    def set_rating(self, index: int, name: str):
        """Mark row `index` safe / use with care / not safe for color-blind
        readers (the mark is drawn by the delegate; the words are its tooltip)."""
        try:
            rating = cu.cvd_rating(name)
        except Exception:                      # noqa: BLE001 - no mark rather than no row
            return
        self.setItemData(index, rating, RATING_ROLE)
        self.setItemData(index, rating_tooltip(name), Qt.ToolTipRole)

    def refresh_ratings(self):
        """Re-rate this project's own colormaps (they change as you edit)."""
        for i in range(self.count()):
            name = self.itemText(i)
            if cu.is_studio_name(name):
                self.set_rating(i, name)


def sync_category_items(combo: QComboBox, source_key: str) -> None:
    """Offer the categories that narrow `source_key`'s list: "All colormaps"
    and "Color-blind safe" always, matplotlib's own for matplotlib only (the
    rest are greyed out). One left chosen that doesn't apply goes back to All."""
    combo.setEnabled(True)
    for i in range(combo.count()):
        item = combo.model().item(i) if hasattr(combo.model(), "item") else None
        if item is not None and hasattr(item, "setEnabled"):
            item.setEnabled(bool(cu.category_allowed(source_key, combo.itemText(i))))
    if not cu.category_allowed(source_key, combo.currentText()):
        blocked = combo.blockSignals(True)
        combo.setCurrentIndex(max(0, combo.findText(cu.ALL_CATEGORY)))
        combo.blockSignals(blocked)
    supports = cu.source_supports_categories(source_key)
    combo.setToolTip(
        "Narrow the list to one of matplotlib's categories, or to the colormaps "
        "that are color-blind safe" if supports else
        f"{source_key} colormaps don't come in matplotlib's categories; "
        "\u201cColor-blind safe\u201d narrows them to the safe ones")


def picker_names(combo: QComboBox, source_key: str,
                 exclude: Optional[str] = None) -> List[str]:
    """The names a picker lists for its source and its Category box (brought
    in line with the source first). "Color-blind safe" with nothing safe in
    the source goes back to All rather than leaving the list empty."""
    sync_category_items(combo, source_key)
    names = cu.names_for(source_key, combo.currentText(), exclude=exclude)
    if not names and combo.currentText() == cu.SAFE_CATEGORY:
        blocked = combo.blockSignals(True)
        combo.setCurrentIndex(max(0, combo.findText(cu.ALL_CATEGORY)))
        combo.blockSignals(blocked)
        names = cu.names_for(source_key, cu.ALL_CATEGORY, exclude=exclude)
    return names


# ---------------------------------------------------------------------------
# Reverse toggle — pill switch, click to flip
# ---------------------------------------------------------------------------
#: The label every Reverse wears, on every tab. The glyph is half of what
#: makes the button recognisable at a glance, so it is not optional.
REVERSE_LABEL = "\u21C4  Reverse"


class ReverseToggle(QToolButton):
    """Reverse, as a checkable control — same look as the plain Reverse button
    on the scratch tab, plus an ON state, because here it is a toggle rather
    than a one-shot action."""

    toggledState = Signal(bool)

    def __init__(self, height: int = 30, font_size: int = 12, parent=None):
        super().__init__(parent)
        self._font_size = font_size
        self.setCheckable(True)
        self.setText(REVERSE_LABEL)
        self.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(height)
        self._apply_style(False)
        self.toggled.connect(self._on_toggled)

    def _on_toggled(self, checked: bool):
        self._apply_style(checked)
        self.toggledState.emit(checked)

    def set_checked(self, checked: bool):
        """Show `checked` without telling anyone (loading a saved state)."""
        blocked = self.blockSignals(True)
        self.setChecked(bool(checked))
        self.blockSignals(blocked)
        self._apply_style(bool(checked))

    def _apply_style(self, checked: bool):
        # Swapped explicitly rather than left to a `:checked` rule: the swap
        # is what this app has always done and is known to paint correctly on
        # every platform style it has been run on.
        self.setStyleSheet(ghost_qss("QToolButton", self._font_size, checked))


# ---------------------------------------------------------------------------
# Dual-handle range track — select [vmin, vmax] fraction of a colormap
# ---------------------------------------------------------------------------
class RangeTrack(QWidget):
    rangeChanged = Signal(float, float)  # vmin, vmax in 0..1

    HANDLE_W = 8
    #: Room at each end for half a handle (and its outline), so a handle at
    #: 0% or 100% shows whole; the ruler under it is inset to match.
    INSET = HANDLE_W // 2 + 2

    def __init__(self, colors: List[str], vmin=0.0, vmax=1.0, parent=None):
        super().__init__(parent)
        self._colors = colors
        self._vmin = vmin
        self._vmax = vmax
        self._dragging: Optional[str] = None  # "min" | "max" | None
        self.setMinimumHeight(34)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMouseTracking(True)

    def set_colors(self, colors: List[str]):
        self._colors = colors
        self.update()

    def values(self):
        return self._vmin, self._vmax

    def set_values(self, vmin: float, vmax: float, notify: bool = False):
        """Set both handles at once (used when restoring a removed row)."""
        self._vmin = max(0.0, min(vmin, 1.0))
        self._vmax = max(self._vmin + 0.02, min(vmax, 1.0))
        if notify:
            self.rangeChanged.emit(self._vmin, self._vmax)
        self.update()

    def _x_to_frac(self, x: int) -> float:
        w = max(1, self.width() - 2 * self.INSET)
        return min(1.0, max(0.0, (x - self.INSET) / w))

    def _frac_to_x(self, f: float) -> int:
        return int(self.INSET + f * max(1, self.width() - 2 * self.INSET))

    def mousePressEvent(self, event: QMouseEvent):
        x = event.position().x()
        min_x = self._frac_to_x(self._vmin)
        max_x = self._frac_to_x(self._vmax)
        self._dragging = "min" if abs(x - min_x) <= abs(x - max_x) else "max"
        self._update_drag(x)

    def mouseMoveEvent(self, event: QMouseEvent):
        if self._dragging:
            self._update_drag(event.position().x())

    def mouseReleaseEvent(self, event: QMouseEvent):
        self._dragging = None

    def _update_drag(self, x: float):
        f = self._x_to_frac(x)
        if self._dragging == "min":
            self._vmin = min(f, self._vmax - 0.02)
        else:
            self._vmax = max(f, self._vmin + 0.02)
        self._vmin = max(0.0, self._vmin)
        self._vmax = min(1.0, self._vmax)
        self.rangeChanged.emit(self._vmin, self._vmax)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = self.rect().adjusted(self.INSET, 4, -self.INSET, -4)

        grad = QLinearGradient(rect.topLeft(), rect.topRight())
        n = len(self._colors)
        for i, hex_color in enumerate(self._colors):
            pos = 0.0 if n == 1 else i / (n - 1)
            grad.setColorAt(pos, QColor(hex_color))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(grad))
        painter.drawRoundedRect(rect, 6, 6)

        min_x = self._frac_to_x(self._vmin)
        max_x = self._frac_to_x(self._vmax)

        # Fade the parts left out, in the page's own color (dark on the dark
        # surface, pale on the light one).
        dim = QColor(_pal("#17181C"))
        dim.setAlpha(170)
        painter.setBrush(QBrush(dim))
        if min_x > rect.left():
            painter.drawRoundedRect(QRect(rect.left(), rect.top(), min_x - rect.left(),
                                          rect.height()), 6, 6)
        if max_x < rect.right():
            painter.drawRoundedRect(QRect(max_x, rect.top(), rect.right() - max_x + 1,
                                          rect.height()), 6, 6)
        paint_bar_edge(painter, rect)

        # handles
        painter.setPen(QPen(QColor(_pal("#1C1C20")), 1))
        painter.setBrush(QBrush(QColor("#F5F5F7")))
        for x in (min_x, max_x):
            painter.drawRoundedRect(
                QRect(int(x - self.HANDLE_W / 2), rect.top() - 3, self.HANDLE_W, rect.height() + 6), 3, 3
            )


# ---------------------------------------------------------------------------
# Weight track — a gradient with movable position handles on it
# ---------------------------------------------------------------------------
class WeightTrack(QWidget):
    """A colormap bar carrying marks at named positions.

    Used twice on the rebalance tab, which is why the marks and the drag are
    separable: once read-only over the *source* colormap, showing where each
    handle was grabbed from, and once interactive over the *result*, where
    dragging a handle is what moves a color along the bar.

    Unlike ``RangeTrack``, a press that lands nowhere near a handle does not
    grab the closest one. There the two handles are the whole point of the
    widget and a stray click can only be a clumsy aim at one of them; here a
    bar may carry half a dozen handles, and yanking a distant one across the
    colormap because you clicked in open space would be destructive.
    """

    #: A handle moved. (index, new position)
    handleMoved = Signal(int, float)
    #: A handle was pressed, without necessarily moving. (index)
    handlePicked = Signal(int)
    #: The bar itself was clicked, away from every handle. (position)
    trackClicked = Signal(float)
    #: Right-click on the bar (position, global point): a menu of what to do there.
    contextRequested = Signal(float, QPoint)
    #: A handle double-clicked (index): type its value.
    handleDoubleClicked = Signal(int)

    HANDLE_W = 10
    #: How close the cursor has to be to count as grabbing a handle.
    GRAB_PX = 14
    BAR_H = 30
    #: Room above and below the bar for the handles to overhang into.
    PAD_V = 6

    def __init__(self, colors: Optional[List[str]] = None, interactive: bool = True,
                 parent=None, values: bool = False):
        super().__init__(parent)
        self._colors: List[str] = list(colors or [])
        self._marks: List[float] = []
        self._selected: Optional[int] = None
        self._interactive = bool(interactive)
        self._dragging: Optional[int] = None
        #: The finished colormap (values.py): the levels across the bar, the
        #: selected handle's value in a tag beside it, the value under the pointer.
        self._values = bool(values)
        if self._values:
            import values as _values
            _values.NOTIFY.changed.connect(self._on_values)
        self.setMinimumHeight(self.BAR_H + 2 * self.PAD_V)
        self.setMinimumWidth(120)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        if self._interactive:
            self.setCursor(Qt.PointingHandCursor)
            self.setMouseTracking(True)

    # -- content ------------------------------------------------------------
    def set_colors(self, colors: List[str]):
        self._colors = list(colors or [])
        self.update()

    def set_marks(self, marks: List[float], selected: Optional[int] = None):
        self._marks = [min(1.0, max(0.0, float(m))) for m in marks]
        self._selected = selected
        self.update()

    def set_selected(self, index: Optional[int]):
        self._selected = index
        self.update()

    def marks(self) -> List[float]:
        return list(self._marks)

    # -- geometry -----------------------------------------------------------
    def _x_to_frac(self, x: float) -> float:
        return min(1.0, max(0.0, x / max(1, self.width())))

    def _frac_to_x(self, f: float) -> int:
        return int(f * self.width())

    def nearest_mark(self, x: float) -> Optional[int]:
        """The handle within grabbing distance of `x`, or None."""
        best, best_d = None, None
        for i, m in enumerate(self._marks):
            d = abs(x - self._frac_to_x(m))
            if best_d is None or d < best_d:
                best, best_d = i, d
        if best is None or best_d > self.GRAB_PX:
            return None
        return best

    # -- mouse --------------------------------------------------------------
    def mousePressEvent(self, event: QMouseEvent):
        # Only the left button grabs or adds: a right-click opens the menu
        # (contextMenuEvent), and grabbing with it left the handle "held" after
        # the menu took the release, so it followed the pointer around.
        if event.button() != Qt.LeftButton:
            self._dragging = None
            return
        if not self._interactive:
            # Read-only tracks still report clicks: on the rebalance tab that
            # is how you pick the point of the colormap you want to move.
            self.trackClicked.emit(self._x_to_frac(event.position().x()))
            return
        x = event.position().x()
        index = self.nearest_mark(x)
        if index is None:
            self._dragging = None
            self.trackClicked.emit(self._x_to_frac(x))
            return
        self._dragging = index
        self._selected = index
        self.handlePicked.emit(index)
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent):
        # Dragging only while the left button is down: a release that went
        # elsewhere (a menu, the box for typing a value) ends the drag here.
        if self._dragging is not None and not (event.buttons() & Qt.LeftButton):
            self._dragging = None
        if self._dragging is None:
            if self._values:
                _Hover._hover_move(self, event)
            return
        if self._values:
            _Hover._hover_move(self, event)    # (the label follows a drag too)
        self.handleMoved.emit(self._dragging, self._x_to_frac(event.position().x()))

    def event(self, e):
        if _swallow_tooltip(self, e):
            return True
        return super().event(e)

    def leaveEvent(self, event):
        if self._values:
            _Hover._hover_leave(self)
        if not (QApplication.mouseButtons() & Qt.LeftButton):
            self._dragging = None
        parent = getattr(super(), "leaveEvent", None)
        if parent is not None:
            parent(event)

    def mouseReleaseEvent(self, event: QMouseEvent):
        self._dragging = None

    def mouseDoubleClickEvent(self, event: QMouseEvent):
        self._dragging = None                  # (the box for its value takes over)
        index = self.nearest_mark(event.position().x()) if self._interactive else None
        if index is not None and event.button() == Qt.LeftButton:
            self.handleDoubleClicked.emit(index)

    def contextMenuEvent(self, event):
        self._dragging = None
        if not self._interactive:
            return
        try:
            x = event.pos().x()
            self.contextRequested.emit(self._x_to_frac(x), event.globalPos())
        except Exception:                      # noqa: BLE001
            pass

    def _on_values(self):
        try:
            self.update()
        except RuntimeError:                   # (deleted)
            pass

    def tag_rect(self, index: int) -> Optional[QRect]:
        """Where the selected handle's value tag sits: beside its handle,
        inside the bar (to the left near the right-hand end)."""
        s = _scale()
        if s is None or index is None or not (0 <= index < len(self._marks)):
            return None
        text = self.tag_text(index)
        try:
            fm = QFontMetrics(self.font())
            w = fm.horizontalAdvance(text) + 12
        except Exception:                      # noqa: BLE001
            w = 8 * len(text) + 12
        h = 18
        x = self._frac_to_x(self._marks[index])
        left = x + self.HANDLE_W // 2 + 3
        if left + w > self.width():
            left = x - self.HANDLE_W // 2 - 3 - w
        top = self.PAD_V + (self.BAR_H - h) // 2
        return QRect(int(left), int(top), int(w), h)

    def tag_text(self, index: int) -> str:
        s = _scale()
        if s is None:
            return ""
        units = f" {s.units}" if s.units else ""
        return f"{s.fmt(s.value_at(self._marks[index]))}{units}"

    # -- paint --------------------------------------------------------------
    def set_bands(self, bands: Optional[List[str]]):
        """Draw the bar as these flat, equal-width cells (a discrete
        colormap's bands) instead of a ramp: each one a block of its own
        color, nothing blended across its edges, a faint line between cells.
        None goes back to the ramp."""
        self._bands = list(bands) if bands else None
        self.update()

    def bands(self) -> Optional[List[str]]:
        return getattr(self, "_bands", None)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = self.rect().adjusted(0, self.PAD_V, 0, -self.PAD_V)

        bands = getattr(self, "_bands", None)
        if bands:
            # Discrete: one flat block per band, edge to edge, so no color is
            # blended across a cell's edge; a faint hairline (dark beside
            # light, to show on any color) where two cells meet, and the same
            # faint edge round the bar.
            path = QPainterPath()
            path.addRoundedRect(QRectF(rect), 6, 6)
            painter.save()
            painter.setClipPath(path)
            painter.setPen(Qt.NoPen)
            n = len(bands)
            edges = [round(rect.left() + rect.width() * k / n) for k in range(n + 1)]
            for k, color in enumerate(bands):
                painter.fillRect(QRect(edges[k], rect.top(), edges[k + 1] - edges[k],
                                       rect.height()), QColor(color))
            painter.setRenderHint(QPainter.Antialiasing, False)
            light, dark = QColor(255, 255, 255, 60), QColor(0, 0, 0, 70)
            for x in edges[1:-1]:
                painter.setPen(QPen(dark, 1))
                painter.drawLine(x - 1, rect.top(), x - 1, rect.bottom())
                painter.setPen(QPen(light, 1))
                painter.drawLine(x, rect.top(), x, rect.bottom())
            painter.restore()
            painter.setRenderHint(QPainter.Antialiasing)
            if LIGHT:
                paint_bar_edge(painter, rect)
            else:
                painter.setPen(QPen(QColor(255, 255, 255, 45), 1))
                painter.setBrush(Qt.NoBrush)
                painter.drawRoundedRect(rect.adjusted(0, 0, -1, -1), 6, 6)
        else:
            if self._colors:
                grad = QLinearGradient(rect.topLeft(), rect.topRight())
                n = len(self._colors)
                for i, hex_color in enumerate(self._colors):
                    grad.setColorAt(0.0 if n == 1 else i / (n - 1), QColor(hex_color))
                painter.setBrush(QBrush(grad))
            else:
                painter.setBrush(QBrush(QColor(_pal("#2A2B31"))))
            painter.setPen(Qt.NoPen)
            painter.drawRoundedRect(rect, 6, 6)
            paint_bar_edge(painter, rect)
        if self._values:
            paint_level_lines(painter, rect)
            paint_hover(painter, self, rect, getattr(self, "_hover_x", None))

        for i, m in enumerate(self._marks):
            x = self._frac_to_x(m)
            chosen = (i == self._selected)
            if self._interactive:
                # A full-height grip you can actually hit with a mouse.
                painter.setPen(QPen(QColor(_pal("#1C1C20")), 1))
                painter.setBrush(QBrush(QColor(ACCENT if chosen else "#F5F5F7")))
                painter.drawRoundedRect(
                    QRect(int(x - self.HANDLE_W / 2), rect.top() - self.PAD_V + 1,
                          self.HANDLE_W, rect.height() + 2 * self.PAD_V - 2), 3, 3)
            else:
                # A tick, not a grip: this bar is a reference, and a handle
                # here would invite a drag that does nothing.
                painter.setPen(QPen(QColor(ACCENT if chosen else "#F5F5F7"), 2))
                painter.drawLine(x, rect.top() - 2, x, rect.bottom() + 2)

        if self._values:
            # The selected handle's value, in a tag beside it (double-click the
            # handle to type one).
            tag = self.tag_rect(self._selected) if self._selected is not None else None
            if tag is not None:
                painter.setPen(QPen(QColor(ACCENT), 1))
                painter.setBrush(QBrush(QColor(_pal("#1C1C20"))))
                painter.drawRoundedRect(QRectF(tag), 5, 5)
                painter.setPen(QPen(QColor("#F5F5F7")))
                painter.drawText(tag, int(Qt.AlignCenter), self.tag_text(self._selected))


# ---------------------------------------------------------------------------
# Color swatch — single clickable / drop target box used by discretize + scratch
# ---------------------------------------------------------------------------
#: Custom drag payload used to tell "reorder me" apart from "paint me this
#: color". Dragged swatches also carry their hex as plain text, so dropping one
#: on a palette-style target (or another app) still does something sensible.
MIME_SWATCH_MOVE = "application/x-colormapstudio-swatch"

#: Same idea one level up: dragging a whole splice card to reorder it.
MIME_ROW_MOVE = "application/x-colormapstudio-row"


def encode_move(group: str, index: int) -> bytes:
    return f"{group}:{index}".encode("utf-8")


def decode_move(raw) -> Optional[tuple]:
    """Return (group, index) from a move payload, or None if it isn't one."""
    try:
        # Qt hands back a QByteArray; tests and other callers may pass bytes.
        if hasattr(raw, "data"):
            raw = raw.data()
        text = bytes(raw).decode("utf-8")
        group, _, idx = text.rpartition(":")
        return (group, int(idx)) if group else None
    except (ValueError, UnicodeDecodeError, TypeError):
        return None


class ColorSwatch(QWidget):
    clicked = Signal(object)          # emits self
    colorDropped = Signal(object, str)  # emits self, hex color
    deleteRequested = Signal(object)  # emits self
    moveRequested = Signal(object, int)  # emits self (the target), source index
    lockToggled = Signal(object)      # emits self: double-clicked to lock/unlock
    clearRequested = Signal(object)   # emits self: right-click › Clear color

    #: A row of swatches must SHARE the width it is given, never demand more.
    #: A large minimum width here is load-bearing: N swatches in an HBox make
    #: the page's minimum width N*MIN_W, and a QMainWindow grows to satisfy its
    #: central widget's minimum. With MIN_W=40 and 64 boxes that asked for a
    #: ~3100px window, which is exactly the "window goes crazy wide" bug.
    MIN_W = 6
    PREF_W = 34
    HEIGHT = 56

    def __init__(self, color: Optional[str] = None, deletable: bool = False,
                 draggable: bool = False, index: int = -1, group: str = "",
                 parent=None):
        super().__init__(parent)
        self._color = color
        self._selected = False
        self._is_new = False
        self._locked = False
        self._drag_over = False
        self._deletable = deletable
        self._draggable = draggable
        self._press_pos = None
        self.index = index
        self.group = group
        self.setAcceptDrops(True)
        self.setMinimumWidth(self.MIN_W)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)

    def sizeHint(self) -> QSize:
        return QSize(self.PREF_W, self.HEIGHT)

    def minimumSizeHint(self) -> QSize:
        return QSize(self.MIN_W, self.HEIGHT)

    def set_color(self, color: Optional[str]):
        self._color = color
        self.update()

    def color(self) -> Optional[str]:
        return self._color

    def set_selected(self, selected: bool):
        self._selected = selected
        self.update()

    def set_new(self, is_new: bool):
        """Mark this as the box that was just inserted, so it stands out."""
        self._is_new = is_new
        self.update()

    def set_locked(self, locked: bool):
        """Locked: an anchor for Interpolate — drawn with an amber frame and a
        padlock in its corner."""
        self._locked = bool(locked)
        self.update()

    def is_locked(self) -> bool:
        return self._locked

    def mouseDoubleClickEvent(self, event: QMouseEvent):
        if event.button() == Qt.LeftButton:
            self.lockToggled.emit(self)

    def is_new(self) -> bool:
        return self._is_new

    # -- dragging this swatch out -------------------------------------------
    #: Lock and unlock from the right-click menu (the box tabs set it).
    lockable = False

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.RightButton and (self.lockable or self._deletable):
            self._menu(event)
            return
        self._press_pos = event.position().toPoint()
        self.clicked.emit(self)

    def _menu(self, event):
        """Right-click: lock or unlock this box (Interpolate keeps a locked
        box's color and blends between them), clear its color, or delete it."""
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        if self.lockable:
            lock = menu.addAction("Unlock this box" if self._locked else "Lock this box")
            lock.triggered.connect(lambda: self.lockToggled.emit(self))
        if self._deletable:
            if self._color:
                clear = menu.addAction("Clear its color")
                clear.triggered.connect(lambda: self.clearRequested.emit(self))
            delete = menu.addAction("Delete this box")
            delete.triggered.connect(lambda: self.deleteRequested.emit(self))
        try:
            gp = (event.globalPosition().toPoint() if hasattr(event, "globalPosition")
                  else event.globalPos())
            menu.exec(gp)
        except Exception:                      # noqa: BLE001 - (no window system)
            pass
        self._last_menu = menu

    def mouseMoveEvent(self, event: QMouseEvent):
        if not (self._draggable and self._color and self._press_pos is not None):
            return
        if not (event.buttons() & Qt.LeftButton):
            return
        # Qt's own threshold, so a click with a shaky hand isn't read as a drag.
        if (event.position().toPoint() - self._press_pos).manhattanLength() < QApplication.startDragDistance():
            return

        drag = QDrag(self)
        mime = QMimeData()
        mime.setText(self._color)  # so palette-style targets still understand it
        mime.setData(MIME_SWATCH_MOVE, QByteArray(encode_move(self.group, self.index)))
        drag.setMimeData(mime)

        pix = QPixmap(max(self.width(), 24), self.height())
        pix.fill(QColor(self._color))
        drag.setPixmap(pix)
        drag.exec(Qt.MoveAction | Qt.CopyAction)
        self._press_pos = None

    def mouseReleaseEvent(self, event: QMouseEvent):
        self._press_pos = None

    # -- receiving a drop ----------------------------------------------------
    def _move_source(self, mime) -> Optional[int]:
        """Index of the swatch being dragged, if it belongs to the same row."""
        if not mime.hasFormat(MIME_SWATCH_MOVE):
            return None
        decoded = decode_move(mime.data(MIME_SWATCH_MOVE))
        if not decoded:
            return None
        group, index = decoded
        return index if group == self.group and self.group else None

    def dragEnterEvent(self, event: QDragEnterEvent):
        mime = event.mimeData()
        if mime.hasFormat(MIME_SWATCH_MOVE) or mime.hasText():
            self._drag_over = True
            self.update()
            event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self._drag_over = False
        self.update()

    def dropEvent(self, event: QDropEvent):
        self._drag_over = False
        mime = event.mimeData()
        source = self._move_source(mime)
        if source is not None:
            event.acceptProposedAction()
            self.update()
            # Emit last: the handler rebuilds the row and deleteLater()s this
            # very widget, so don't touch self afterwards.
            if source != self.index:
                self.moveRequested.emit(self, source)
            return
        if mime.hasFormat(MIME_SWATCH_MOVE):
            # A move payload we don't own. It carries a hex as well, but
            # painting with it would copy a color the user meant to *move*,
            # so refuse rather than falling through to the colour branch.
            self.update()
            return
        if mime.hasText():
            event.acceptProposedAction()
            self.update()
            self.colorDropped.emit(self, mime.text())
            return
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        # Narrow boxes can't spare a 2px inset on each side and still show color.
        inset = 2 if self.width() >= 18 else 1
        rect = self.rect().adjusted(inset, 2, -inset, -2)
        if self._color:
            if LIGHT:
                # A thin outline, so a pale box holds its shape on the light page.
                edge = QColor(27, 38, 56, 97)
                painter.setPen(QPen(edge, 1))
                painter.setBrush(QBrush(QColor(self._color)))
                painter.drawRoundedRect(QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5), 5, 5)
            else:
                painter.setPen(Qt.NoPen)
                painter.setBrush(QBrush(QColor(self._color)))
                painter.drawRoundedRect(rect, 5, 5)
        else:
            pen = QPen(QColor(BORDER))
            pen.setStyle(Qt.DashLine)
            pen.setWidth(2)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(rect, 5, 5)
        # A freshly inserted box gets a white ring so it is obvious where it
        # landed, even when it sits between two near-identical neighbours.
        if self._is_new:
            pen = QPen(QColor("#FFFFFF"))
            pen.setWidth(2)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 4, 4)

        if self._selected:
            pen = QPen(QColor(ACCENT))
            pen.setWidth(3)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(rect, 5, 5)

        # Locked: an amber frame, inside the selection ring, and a padlock in
        # the top-right corner on a dark disc, so it reads on any color.
        if self._locked:
            pen = QPen(QColor(LOCK_COLOR))
            pen.setWidth(2)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(rect.adjusted(3, 3, -3, -3), 3, 3)
            if self.width() >= 16:
                r = 7
                cx, cy = rect.right() - r - 1, rect.top() + r + 1
                painter.setPen(Qt.NoPen)
                painter.setBrush(QBrush(QColor(20, 20, 24, 200)))
                painter.drawEllipse(QPoint(cx, cy), r, r)
                painter.setBrush(QBrush(QColor(LOCK_COLOR)))
                painter.drawRect(cx - 3, cy - 1, 7, 5)          # the body
                pen = QPen(QColor(LOCK_COLOR))
                pen.setWidth(1)
                painter.setPen(pen)
                painter.setBrush(Qt.NoBrush)
                painter.drawArc(cx - 2, cy - 5, 5, 7, 0, 180 * 16)   # the shackle

        # Drop indicator: show where a dragged swatch would land.
        if self._drag_over:
            pen = QPen(QColor("#FFFFFF"))
            pen.setWidth(2)
            pen.setStyle(Qt.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(rect, 5, 5)


# ---------------------------------------------------------------------------
# Draggable palette chip used by the "from scratch" mode
# ---------------------------------------------------------------------------
class DragHandle(QLabel):
    """The grip on a splice card. Dragging it reorders the card.

    A visible handle rather than "drag the card anywhere": the card is mostly
    covered by combos and sliders, which swallow the press, so an explicit
    grip is the only part guaranteed to start a drag.
    """

    dragStarted = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setText("⠇⠇")
        self.setAlignment(Qt.AlignCenter)
        self.setFixedWidth(22)
        self.setCursor(Qt.OpenHandCursor)
        self.setToolTip("Drag to reorder this colormap")
        self.setStyleSheet(
            f"QLabel {{ color: {_pal('#6E6E7A')}; font-size: 17px; }}"
            f"QLabel:hover {{ color: {_pal('#C7C7D1')}; }}"
        )
        self._press_pos = None

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.LeftButton:
            self._press_pos = event.position().toPoint()

    def mouseMoveEvent(self, event: QMouseEvent):
        if self._press_pos is None or not (event.buttons() & Qt.LeftButton):
            return
        if (event.position().toPoint() - self._press_pos).manhattanLength() \
                < QApplication.startDragDistance():
            return
        self._press_pos = None
        self.dragStarted.emit()

    def mouseReleaseEvent(self, event: QMouseEvent):
        self._press_pos = None


class PaletteChip(QLabel):
    """A draggable color chip. Clicking it (without dragging) also emits."""

    clicked = Signal(str)  # hex color

    def __init__(self, color: str, size: int = 34, name: str = "", parent=None,
                 height: Optional[int] = None):
        """`size` square; or, with `height`, that tall and as wide as its row
        gives it (`size` is then only the narrowest it gets)."""
        super().__init__(parent)
        self._color = color
        self._name = name
        self._press_pos = None
        self._dragged = False
        self._size = size
        self._height = height
        # Named, so the style below applies to the chip alone: an unscoped
        # rule would also reach the tooltip (a label Qt styles from its
        # widget's sheet), and its max-width squeezed the tooltip's text down
        # to a sliver.
        self.setObjectName("paletteChip")
        if height is None:
            self.setFixedSize(size, size)
        else:
            self.setFixedHeight(height)
            self.setMinimumWidth(size)
            self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.set_color(color, name)

    def color(self) -> str:
        return self._color

    def name(self) -> str:
        return self._name

    def set_color(self, color: Optional[str], name: str = ""):
        """A new color; None leaves the chip empty (a dashed outline that
        neither clicks nor drags)."""
        self._color = color or ""
        self._name = name
        # A pale outline rather than a dark one: the palette sits on a dark
        # card, and a dark border on a near-black chip is no border at all.
        edge = OUTLINE_RGBA if LIGHT else "rgba(255,255,255,0.45)"
        fill = (f"background: {color}; border: 1px solid {edge};"
                if color else
                f"background: transparent; border: 1px dashed {edge};")
        # min/max sizes of their own: a chip is a QLabel, and Qt pushes a
        # stylesheet min-width down onto the widget's minimum size, so a
        # blanket rule elsewhere could otherwise inflate the chips.
        if self._height is None:
            size = self._size
            dims = (f"min-width: {size}px; max-width: {size}px; "
                    f"min-height: {size}px; max-height: {size}px;")
            self.setStyleSheet(f"QLabel#paletteChip {{ {fill} border-radius: 6px; {dims} }}")
        else:
            # Drawn like a box on Discretize / From scratch (ColorSwatch): 2px
            # clear all round, rounded 5px, no outline — so a row of these has
            # the same gaps as a row of boxes.
            body = ((f"background: {color}; border: 1px solid {OUTLINE_RGBA};" if LIGHT
                     else f"background: {color}; border: none;") if color else fill)
            self.setStyleSheet(
                f"QLabel#paletteChip {{ {body} border-radius: 5px; margin: 2px; "
                f"min-width: {self._size}px; min-height: {self._height - 4}px; "
                f"max-height: {self._height - 4}px; }}")
        self.setCursor(Qt.OpenHandCursor if color else Qt.ArrowCursor)
        self.setToolTip((f"{name}\n{color}" if name and name.upper() != color.upper()
                         else color) if color else "")

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() != Qt.LeftButton or not self._color:
            return
        self._press_pos = event.position().toPoint()
        self._dragged = False

    def mouseMoveEvent(self, event: QMouseEvent):
        # Only start a drag once the pointer has actually moved, so a plain
        # click still reads as a click rather than a zero-distance drag.
        if self._press_pos is None or not (event.buttons() & Qt.LeftButton):
            return
        if (event.position().toPoint() - self._press_pos).manhattanLength() < QApplication.startDragDistance():
            return
        self._dragged = True
        drag = QDrag(self)
        mime = QMimeData()
        mime.setText(self._color)
        drag.setMimeData(mime)
        pix = QPixmap(self.size())
        pix.fill(QColor(self._color))
        drag.setPixmap(pix)
        drag.exec(Qt.CopyAction)
        self._press_pos = None

    def mouseReleaseEvent(self, event: QMouseEvent):
        if self._press_pos is not None and not self._dragged:
            self.clicked.emit(self._color)
        self._press_pos = None
        self._dragged = False


# ---------------------------------------------------------------------------
# Typed colors: a hex code or any color name matplotlib knows
# ---------------------------------------------------------------------------
#: What a field that takes a typed color says about itself.
TYPED_COLOR_TIP = ("A hex code (#3D5A80) or any color name Matplotlib knows: CSS names "
                   "(teal, lightcoral), Tableau's (tab:blue) and the xkcd survey's "
                   "(xkcd:ultramarine, or just 'light red').")
TYPED_COLOR_PLACEHOLDER = "#RRGGBB or a name"


def parse_typed_color(text: str) -> Optional[str]:
    """'#RRGGBB' for a hex code or a color name (Plot Studio's reading:
    'teal', 'tab:blue', 'xkcd:ultramarine', 'light red' ...), or None."""
    try:
        from esdtools.ui import colors as _cp_colors
        hit = _cp_colors.parse_color(text)
    except Exception:                       # noqa: BLE001 - hex codes still work
        hit = None
        raw = (text or "").strip().lstrip("#")
        if len(raw) in (3, 6) and all(c in "0123456789abcdefABCDEF" for c in raw):
            raw = "".join(c * 2 for c in raw) if len(raw) == 3 else raw
            hit = ("#" + raw, raw)
    return hit[0].upper() if hit else None


def add_color_names(edit: QLineEdit):
    """Offer every color name as you type, the way Plot Studio's picker does."""
    try:
        from PySide6.QtWidgets import QCompleter
        from esdtools.ui import colors as _cp_colors
        completer = QCompleter(_cp_colors.color_names(), edit)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        completer.setFilterMode(Qt.MatchContains)
        completer.setMaxVisibleItems(12)
        edit.setCompleter(completer)
    except Exception:                       # noqa: BLE001 - typing still works
        pass


class TypedColorChip(QWidget):
    """A chip of your own color: type a hex code or a color name and the chip
    takes it on; click (or drag) the chip to use it, like any palette chip.
    Empty until something is typed."""

    colorChosen = Signal(str)

    def __init__(self, chip: int = 30, parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.chip = PaletteChip("", size=chip)
        self.chip.set_color(None)
        self.chip.clicked.connect(self._chosen)
        row.addWidget(self.chip)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(TYPED_COLOR_PLACEHOLDER)
        self.edit.setFixedHeight(chip)
        self.edit.setToolTip(TYPED_COLOR_TIP + " The chip beside it takes the color; "
                             "click the chip to use it.")
        self.edit.setStyleSheet(
            f"QLineEdit {{ background: {_pal('#26272E')}; border: 1px solid {_pal('#3A3B42')};"
            f" border-radius: 8px; padding: 0 8px; font-size: {DIALOG_FS - 1}px;"
            f" color: {_pal('#EDEDF2')}; }}"
            f"QLineEdit:focus {{ border-color: {ACCENT}; }}")
        add_color_names(self.edit)
        self.edit.textChanged.connect(self._typed)
        row.addWidget(self.edit, 1)

    def color(self) -> Optional[str]:
        return self.chip.color() or None

    def set_text(self, text: str):
        self.edit.setText(text)
        self._typed(text)

    def _typed(self, text: str):
        hit = parse_typed_color(text)
        if hit is None and text.strip():
            return                          # half-typed: keep the last good color
        self.chip.set_color(hit, text.strip() if hit else "")

    def _chosen(self, color: str):
        if color:
            self.colorChosen.emit(color)


def centered(inner) -> QHBoxLayout:
    """Wrap a layout in equal stretches, so it sits centred in its column.

    A QGridLayout of fixed-size widgets does not centre on its own: given
    more width than it needs it hands the surplus to the *gaps*, so the block
    silently spreads and every grid in a column ends up a different width
    depending on what else is in that column. A stretch either side takes the
    surplus instead, which both pins the grid to its natural width and puts
    it in the middle — so the shade grid lines up under the family buttons
    above it rather than starting at the same left edge and ending short.
    """
    row = QHBoxLayout()
    row.setContentsMargins(0, 0, 0, 0)
    row.addStretch(1)
    row.addLayout(inner)
    row.addStretch(1)
    return row


# ---------------------------------------------------------------------------
# Shade grids — a button per hue, each opening a tint/shade block
# ---------------------------------------------------------------------------
class ShadeGridPicker(QWidget):
    """A row of color buttons; clicking one opens its shade grid below.

    One grid at a time, so the panel never grows past one grid's worth of
    height. Each family has two grids (cu.shade_grid_for): vivid, the one a
    click opens, and muted — clicking the open family again, or right-clicking
    any family, swaps to the other.
    """

    colorChosen = Signal(str)
    #: Emitted whenever a grid opens, so whoever owns the panel can fold
    #: anything else away and keep the column from growing.
    familyOpened = Signal(str)

    def __init__(self, chip: int = 30, per_row: int = 5, parent=None):
        super().__init__(parent)
        self._chip = chip
        self._open: Optional[str] = None
        self._variant = "vivid"
        self.buttons: dict = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        self._button_grid = QGridLayout()
        self._button_grid.setSpacing(5)
        for i, (name, _base) in enumerate(cu.shade_families()):
            # The button wears a muted cell from its own grid, not the pure
            # corner: eight fully saturated chips in one column is a lot of
            # glare for what is really a set of labels.
            face = cu.family_preview_color(name)
            btn = QPushButton()
            btn.setCheckable(True)
            btn.setFixedSize(chip + 6, chip + 6)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setToolTip(f"{name} — click for its shades; click again (or "
                           "right-click) for the muted ones")
            btn.setStyleSheet(self._button_style(face, False))
            btn.clicked.connect(lambda _checked=False, n=name: self.toggle(n))
            btn.setContextMenuPolicy(Qt.CustomContextMenu)
            btn.customContextMenuRequested.connect(
                lambda _pos, n=name: self.toggle_variant(n))
            self._button_grid.addWidget(btn, i // per_row, i % per_row)
            self.buttons[name] = (btn, face)
        root.addLayout(centered(self._button_grid))

        self.grid_label = QLabel("")
        self.grid_label.setStyleSheet(f"color: {_pal('#9C9CA8')}; font-size: 13px;")
        self.grid_label.setVisible(False)
        # Wrapped, so the caption can never be the thing that decides how wide
        # this panel is. A QLabel without wrapping reports its whole text as
        # its minimum width, and the palette column is only 250px — that is
        # what let the longest family name widen its own grid.
        self.grid_label.setWordWrap(True)
        self.grid_label.setAlignment(Qt.AlignHCenter)
        root.addWidget(self.grid_label)

        self._shade_grid = QGridLayout()
        self._shade_grid.setSpacing(4)
        root.addLayout(centered(self._shade_grid))

    @staticmethod
    def _button_style(base: str, active: bool) -> str:
        border = f"3px solid {ACCENT}" if active else "1px solid rgba(0,0,0,0.3)"
        return f"QPushButton {{ background: {base}; border: {border}; border-radius: 7px; }}"

    def open_family(self) -> Optional[str]:
        return self._open

    def variant(self) -> str:
        return self._variant

    def toggle(self, family: str):
        """A click: open the family's vivid grid; on the family already open,
        swap vivid and muted (Grayscale has one grid: it closes)."""
        if family == self._open:
            if family == cu.GRAYSCALE_FAMILY:
                self._show(family, "vivid")    # one grid: it stays open
            else:
                self._show(family, "muted" if self._variant == "vivid" else "vivid")
        else:
            self._show(family, "vivid")

    def toggle_variant(self, family: str):
        """A right-click: the family's muted grid (or back to vivid if that is
        what is showing)."""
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
            btn.setStyleSheet(self._button_style(face, active))
        self._rebuild_grid()
        if self._open is not None:
            self.familyOpened.emit(self._open)

    def close_grid(self):
        """Fold whatever grid is open. A no-op when none is."""
        if self._open is not None:
            self._show(None, "vivid")

    def _rebuild_grid(self):
        while self._shade_grid.count():
            item = self._shade_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        if self._open is None:
            self.grid_label.setVisible(False)
            return

        rows = cu.shade_grid_for(self._open, variant=self._variant)
        for r, row in enumerate(rows):
            for c, color in enumerate(row):
                chip = PaletteChip(color, size=self._chip, name=f"{self._open} {r+1}-{c+1}")
                chip.clicked.connect(self.colorChosen.emit)
                self._shade_grid.addWidget(chip, r, c)
        # Short on purpose: the caption sits in a 250px column beside a grid
        # that must not move, and the long version only fitted for the shorter
        # family names. The full explanation is in each chip's tooltip.
        if self._open == cu.GRAYSCALE_FAMILY:
            self.grid_label.setText(f"{self._open} — click or drag a chip")
        else:
            other = "muted" if self._variant == "vivid" else "vivid"
            self.grid_label.setText(f"{self._open}, {self._variant} — click {self._open} "
                                    f"again for {other}")
        self.grid_label.setVisible(True)


    def chips(self) -> List[str]:
        out = []
        for i in range(self._shade_grid.count()):
            w = self._shade_grid.itemAt(i).widget()
            if isinstance(w, PaletteChip):
                out.append(w.color())
        return out


# ---------------------------------------------------------------------------
# Shade grid in a dialog — the scratch tab's palette, borrowed by other tabs
# ---------------------------------------------------------------------------
class ShadeGridDialog(QDialog):
    """The per-hue tint/shade grids as a modal picker.

    The discretize tab has no room for the grid inline — its column is
    already spoken for, and a 25-chip block would put a floor under the
    window's height. In a dialog it costs nothing, and it is the same
    `ShadeGridPicker` the scratch tab uses, so the two stay identical by
    construction rather than by being kept in step.
    """

    #: Everything in here is fixed-size, so the natural width is about 230px.
    MAX_WIDTH = 420

    def __init__(self, current: Optional[str] = None, parent=None, chip: int = 30):
        super().__init__(parent)
        self.setWindowTitle("Pick from the color grid")
        self._chosen: Optional[str] = None
        # A hard ceiling as well as the per-chip pinning below: the contents
        # want ~230px, so anything near this means something has gone wrong,
        # and a dialog that cannot be resized back is unusable.
        self.setMaximumWidth(self.MAX_WIDTH)
        # As wide as From scratch's palette column, which holds the same picker.
        self.setFixedWidth(PALETTE_W)

        layout = QVBoxLayout(self)
        # A deeper bottom margin, and the window grows to fit whenever a grid
        # opens (see _fit): the 5 x 5 grid must never be cut off.
        layout.setContentsMargins(16, 16, 16, 22)
        layout.setSpacing(10)

        hint = QLabel("Click a shade to use it, or type a color and click its chip")
        hint.setWordWrap(True)
        hint.setObjectName("dialogText")
        hint.setStyleSheet(f"color: {_pal('#9C9CA8')}; font-size: {DIALOG_FS}px;")
        layout.addWidget(hint)

        # Or type one: a hex code or a color name, then click its chip.
        self.typed = TypedColorChip(chip=chip)
        self.typed.colorChosen.connect(self._choose)
        layout.addWidget(self.typed)

        self.picker = ShadeGridPicker(chip=chip)
        self.picker.colorChosen.connect(self._choose)
        self.picker.familyOpened.connect(lambda _f: self._fit())
        layout.addWidget(self.picker)

        footer = QHBoxLayout()
        footer.addStretch()
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("dialogButton")
        self.cancel_btn.setCursor(Qt.PointingHandCursor)
        self.cancel_btn.clicked.connect(self.reject)
        footer.addWidget(self.cancel_btn)
        layout.addLayout(footer)

        # Open on the family the current color already belongs to, so the
        # dialog lands somewhere useful instead of on a blank row of buttons.
        if current:
            self.picker.toggle(cu.nearest_shade_family(current))
        self._fit()

    #: The least height that holds everything with a grid open: the hint (up
    #: to three lines at this width), the typed chip, two rows of family
    #: buttons, the grid's caption (two lines), the 5 x 5 grid and Cancel,
    #: with room to spare.
    MIN_HEIGHT = 560

    def _fit(self):
        """Tall enough for whatever is showing, never less than MIN_HEIGHT."""
        self.setMinimumHeight(self.MIN_HEIGHT)
        hint = self.sizeHint().height() if hasattr(self, "sizeHint") else 0
        try:
            want = max(self.MIN_HEIGHT, int(hint))
        except (TypeError, ValueError):
            want = self.MIN_HEIGHT
        if self.height() < want:
            self.resize(self.width(), want)

    def _choose(self, hex_color: str):
        self._chosen = hex_color
        self.accept()

    def chosen(self) -> Optional[str]:
        return self._chosen

    @staticmethod
    def get_color(current: Optional[str] = None, parent=None) -> Optional[str]:
        """Run the dialog; returns the chosen hex, or None if cancelled."""
        dlg = ShadeGridDialog(current, parent)
        if dlg.exec() == QDialog.Accepted:
            return dlg.chosen()
        return None


# ---------------------------------------------------------------------------
# Confirmation dialog
# ---------------------------------------------------------------------------
def confirm(parent, title: str, text: str) -> bool:
    """Ask a yes/no question. True means the user said yes.

    Built by hand rather than through ``QMessageBox.question`` for two
    reasons. The static helper picks the Question icon, a large decorative
    glyph that says nothing the title doesn't — and under a stylesheet it is
    just another QLabel, so any width rule inflates it. And the default
    button matters here: these dialogs guard destructive actions, so Enter
    must not be a way to confirm one by reflex.
    """
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setText(text)
    box.setIcon(QMessageBox.NoIcon)
    box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
    box.setDefaultButton(QMessageBox.No)
    return box.exec() == QMessageBox.Yes


# ---------------------------------------------------------------------------
# Wrapped labels that keep their height
# ---------------------------------------------------------------------------
class _WrapKeeper(QObject):
    """Keeps a word-wrapped QLabel at least as tall as its text needs at its
    width. A tab inside a QStackedWidget never hears the label's height-for-
    width, so on a short window the layout squeezed the tab's intro text under
    the title and the controls below it."""

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Resize and isinstance(obj, QLabel) and obj.wordWrap():
            need = obj.heightForWidth(max(1, obj.width()))
            if need > 0 and obj.minimumHeight() != need:
                obj.setMinimumHeight(need)
        return False


_WRAP_KEEPER = None


def keep_wrapped_labels_whole(page: QWidget) -> None:
    """Every word-wrapped label on `page` keeps the height its text needs."""
    global _WRAP_KEEPER
    if _WRAP_KEEPER is None:
        _WRAP_KEEPER = _WrapKeeper()
    for label in page.findChildren(QLabel):
        if label.wordWrap():
            label.installEventFilter(_WRAP_KEEPER)


# ---------------------------------------------------------------------------
# A toggle switch (a pill with a knob), in the Studio's colors
# ---------------------------------------------------------------------------
class PillSwitch(QAbstractButton):
    """On/off as a switch: the accent with the knob at the right when on, a
    dark track with the knob at the left when off. Checkable; emits toggled.
    Borrowed: the iOS-style switch drawn with QPainter, as Plot Studio's
    own ui.widgets.Switch draws it, here in the Studio's dark surface colors."""

    W, H = 38, 22

    def __init__(self, checked: bool = False, tooltip: str = "", parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(bool(checked))
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(self.W, self.H)
        if tooltip:
            self.setToolTip(tooltip)

    def set_checked_silent(self, on: bool):
        blocked = self.blockSignals(True)
        self.setChecked(bool(on))
        self.blockSignals(blocked)
        self.update()

    def sizeHint(self):
        return QSize(self.W, self.H)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        on = self.isChecked()
        enabled = self.isEnabled()
        track = QColor(ACCENT if on else _pal("#3A3B42"))
        if not enabled:
            track = QColor(_pal("#2C2D33"))
        r = QRectF(0.5, 0.5, self.W - 1, self.H - 1)
        painter.setPen(QPen(QColor(_pal("#55565F") if not on else ACCENT_DARK), 1))
        painter.setBrush(QBrush(track))
        painter.drawRoundedRect(r, self.H / 2, self.H / 2)
        d = self.H - 6
        x = self.W - d - 3 if on else 3
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(QColor("#FFFFFF" if enabled else _pal("#6E6E7A"))))
        painter.drawEllipse(QRectF(x, 3, d, d))


class FoldRow(QWidget):
    """A row of controls in two groups, the second pinned to the right. When
    the tab is too narrow for both side by side, the second group moves under
    the first (still on the right), so no row is ever wider than the window
    and the tab never needs a sideways scroll.

    `first` and `second` are the two groups' QHBoxLayouts, filled like any
    row. The row asks for the wider group's width only, not the two added up.

    Borrowed: the idea of a row that wraps when it runs out of room is Qt's
    Flow Layout example (https://doc.qt.io/qt-6/qtwidgets-layouts-flowlayout-example.html),
    cut down here to two groups on a QGridLayout."""

    GAP = 10          # between the groups, side by side
    LINE_GAP = 6      # between the two lines, folded

    def __init__(self, spacing: int = 8, parent=None):
        super().__init__(parent)
        self.first_box, self.second_box = QWidget(), QWidget()
        self.first = QHBoxLayout(self.first_box)
        self.second = QHBoxLayout(self.second_box)
        for lay in (self.first, self.second):
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(spacing)
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(self.GAP)
        self._grid.setVerticalSpacing(self.LINE_GAP)
        self.folded = None
        self._place(False)

    def _place(self, fold: bool) -> None:
        if fold == self.folded:
            return
        self.folded = fold
        g = self._grid
        for box in (self.first_box, self.second_box):
            g.removeWidget(box)
        if fold:
            g.addWidget(self.first_box, 0, 0, 1, 2, Qt.AlignLeft)
            g.addWidget(self.second_box, 1, 0, 1, 2, Qt.AlignRight)
        else:
            g.addWidget(self.first_box, 0, 0, Qt.AlignLeft)
            g.addWidget(self.second_box, 0, 1, Qt.AlignRight)
        try:
            g.setColumnStretch(0, 1)
            g.setColumnStretch(1, 0)
        except Exception:                      # noqa: BLE001 - (a stand-in Qt)
            pass
        self.updateGeometry()

    def _widths(self):
        a = self.first_box.minimumSizeHint().width() if self.first_box.isVisibleTo(self) else 0
        b = self.second_box.minimumSizeHint().width() if self.second_box.isVisibleTo(self) else 0
        return a, b

    def needs(self) -> int:
        """How wide the row has to be for one line."""
        a, b = self._widths()
        return a + b + (self.GAP if a and b else 0)

    def fit(self, width: int) -> None:
        """One line or two, for this width."""
        self._place(width < self.needs())

    def minimumSizeHint(self) -> QSize:
        a, b = self._widths()
        fh = self.first_box.minimumSizeHint().height()
        sh = self.second_box.minimumSizeHint().height()
        h = fh + self.LINE_GAP + sh if self.folded else max(fh, sh)
        return QSize(max(a, b), h)

    def sizeHint(self) -> QSize:
        f, s = self.first_box.sizeHint(), self.second_box.sizeHint()
        if self.folded:
            return QSize(max(f.width(), s.width()), f.height() + self.LINE_GAP + s.height())
        return QSize(f.width() + self.GAP + s.width(), max(f.height(), s.height()))

    def resizeEvent(self, event):
        self.fit(event.size().width())
        super().resizeEvent(event)

    def event(self, event):
        # A control in it shown, hidden or resized: check the fold again.
        if event.type() == QEvent.LayoutRequest and self.isVisible():
            self.fit(self.width())
        return super().event(event)


class SideLabel(QLabel):
    """A word on one side of a switch ("data values" off, "%" on): a click on
    it sets the switch to that side. The side the switch is on is bright and
    bold, the other dim (style_sides), so the switch reads both ways."""

    def __init__(self, text: str, switch, side: bool, parent=None):
        super().__init__(text, parent)
        self.switch, self.side = switch, bool(side)
        self.setCursor(Qt.PointingHandCursor)

    def mousePressEvent(self, event):
        if self.switch.isEnabled() and self.switch.isChecked() != self.side:
            self.switch.setChecked(self.side)
        parent = getattr(super(), "mousePressEvent", None)
        if parent is not None:
            parent(event)


def style_sides(off_label, on_label, on: bool, enabled: bool, font_px: int) -> None:
    """The switch's two words: the side it is on bright and bold."""
    bright, dim = _pal("#EDEDF2"), _pal("#7E7E8A")
    for label, active in ((off_label, not on), (on_label, bool(on))):
        lit = active and enabled
        label.setStyleSheet(f"font-size: {font_px}px; color: {bright if lit else dim};"
                            f" font-weight: {600 if lit else 400};")
        _fix_width(label, font_px)
    off_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)     # (against the switch)
    on_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)


def _fix_width(label, font_px: int) -> None:
    """As wide as its words in bold, whether bold or not: switching sides
    moves nothing."""
    try:
        from PySide6.QtGui import QFont
        font = QFont(label.font())
        font.setPixelSize(int(font_px))
        font.setBold(True)
        label.setFixedWidth(int(QFontMetrics(font).horizontalAdvance(label.text())) + 4)
    except Exception:                          # noqa: BLE001 - (a stand-in Qt)
        pass


#: The rulers switch's words, off and on (preview and tabs alike).
RULER_WORDS = ("Rulers: data values", "%")
RULER_TIP = ("What the rulers under the bars read: data values (off), or percent along "
             "the colormap (on; the levels still marked). A click on a ruler, or on a "
             "word, does the same. Greyed while there are no data values.")
