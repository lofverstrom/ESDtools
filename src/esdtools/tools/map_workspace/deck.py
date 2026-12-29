"""
deck.py

The deck: the buttons over the settings (Map, Overlays, Views and the layers),
their looks (the navigation sidebar's darker colors, so they are never taken
for settings), dragging them into a new order, and the menus' style.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from PySide6.QtCore import Qt
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QIcon)
from PySide6.QtWidgets import (
    QGridLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
    QTabWidget, QVBoxLayout, QWidget,
)

from esdtools.ui import theme as CT


SIDE_W = 430

#: Projection Studio's palette, for the few things painted by hand here.
#: (Filled in from its theme module when it loads.)
PS = {"BG": "#17181C", "CARD": "#202126", "BORDER": "#3A3B42", "TEXT": "#EDEDF2",
      "MUTED": "#9C9CA8", "FAINT": "#5C5C66", "ACCENT": "#7F77DD", "DANGER": "#E8626A"}


def _tab_qss(T) -> str:
    """Tabs as Projection Studio's pill buttons: outlined, filled when chosen.

    Every part of the tab widget is given the page's own background and no
    border, so the light application style can't show through as a stray
    line above or below the tabs.
    """
    return f"""
QTabWidget, QTabWidget > QWidget, QStackedWidget {{ background: {T.BG}; border: none; }}
QTabWidget::pane {{ border: none; background: {T.BG}; top: 0px; margin: 0; padding: 0; }}
QTabWidget::tab-bar {{ left: 0px; top: 0px; }}
QTabBar {{ background: {T.BG}; border: none; qproperty-drawBase: 0; }}
QTabBar::tab {{
    background: transparent; color: {T.TEXT_SOFT}; border: 1px solid {T.BORDER};
    border-radius: 8px; padding: 6px 14px; margin: 0 6px 10px 0; font-size: {T.UI_SMALL_FS + 1}px;
}}
QTabBar::tab:selected {{ background: {T.ACCENT}; color: white; border-color: {T.ACCENT_DARK};
    border-bottom-color: {T.ACCENT_DARK}; font-weight: 600; }}
QTabBar::tab:hover:!selected {{ border-color: {T.ACCENT}; color: {T.TEXT}; }}
QTabBar QToolButton {{ background: {T.CARD}; border: 1px solid {T.BORDER}; border-radius: 6px;
    color: {T.TEXT}; }}
QFrame#plotcard {{ background: {T.CARD}; border: 1px solid {T.BORDER}; border-radius: 10px; }}
{_deck_qss(T)}
"""


def _mix(a: str, b: str, t: float) -> str:
    """a blended toward b by t (0..1); '#RRGGBB' in and out."""
    try:
        ca, cb = QColor(a), QColor(b)
        return QColor(round(ca.red() + (cb.red() - ca.red()) * t),
                      round(ca.green() + (cb.green() - ca.green()) * t),
                      round(ca.blue() + (cb.blue() - ca.blue()) * t)).name()
    except Exception:                          # noqa: BLE001 - a plain card then
        return a


def _deck_qss(T) -> str:
    """The deck: the fixed top of the sidebar (what is shown, and whose
    settings are open) on a faint wash of the accent with an accent edge, so
    it reads as the controls over the settings cards below, not one more
    card among them."""
    return (f"QFrame#deck {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, "
            f"stop:0 {CT.SIDEBAR_TOP}, stop:1 {CT.SIDEBAR_BOTTOM}); "
            f"border: 1px solid {CT.SIDEBAR_BORDER}; border-radius: 10px; }}"
            f"QFrame#deckrule {{ background: {CT.SIDEBAR_DIVIDER}; border: none; }}")


def _deck_button_qss(on: bool, hidden: bool = False) -> str:
    """A deck button: the navigation sidebar's look (a navy key, lit in the
    accent when on), so it is never mistaken for a setting below. `hidden`
    (a hidden layer, the Map or Overlays off): a grey button (a greyed blue
    when open), its name dimmer and struck through, with an eye-off icon
    (DeckButton.set_hidden), instead of "(hidden)" after it, which was cut."""
    struck = " text-decoration: line-through;" if hidden else ""
    if on:
        text = _mix("#FFFFFF", CT.ACCENT, 0.25) if hidden else "#FFFFFF"
        back, edge = _hidden_key(True) if hidden else (CT.NAV_ACTIVE, CT.NAV_ACTIVE)
        return (f"QPushButton {{ background: {back}; color: {text}; "
                f"border: 1px solid {edge}; border-radius: 7px; padding: 0 6px; "
                f"font-size: {DeckButton.FONT_PX}px; font-weight: 600;{struck} }}"
                f"QPushButton:disabled {{ color: {CT.SIDEBAR_MUTED}; }}")
    key, edge = _hidden_key(False) if hidden else (_mix(CT.SIDEBAR_TOP, "#FFFFFF", 0.07),
                                                   CT.SIDEBAR_BORDER)
    text = CT.SIDEBAR_MUTED if hidden else CT.SIDEBAR_TEXT
    return (f"QPushButton {{ background: {key}; color: {text}; "
            f"border: 1px solid {edge}; border-radius: 7px; padding: 0 6px; "
            f"font-size: {DeckButton.FONT_PX}px;{struck} }}"
            f"QPushButton:hover:enabled {{ background: {CT.NAV_HOVER}; "
            f"border-color: {CT.NAV_ACTIVE_TOP}; }}"
            f"QPushButton:disabled {{ color: {CT.SIDEBAR_MUTED}; }}")


#: A locked tab's mark: a short stripe along its button's top edge.
LOCK_GOLD = "#E3B341"


def _hidden_key(on: bool) -> Tuple[str, str]:
    """A hidden tab's button: (background, edge): grey, or a greyed blue when open."""
    if on:
        return _mix(CT.NAV_ACTIVE, CT.SIDEBAR_MUTED, 0.45), _mix(CT.NAV_ACTIVE, CT.SIDEBAR_MUTED, 0.45)
    return _mix(CT.SIDEBAR_TOP, "#FFFFFF", 0.17), _mix(CT.SIDEBAR_TOP, "#FFFFFF", 0.24)


def _deck_line_colors(on: bool, hidden: bool = False) -> Tuple[str, str]:
    """A two-line deck button's colors: (its name, the plot type under it).
    The second line is muted, as the deck's headings are."""
    if on:
        name = _mix("#FFFFFF", CT.ACCENT, 0.25) if hidden else "#FFFFFF"
        return name, _mix("#FFFFFF", CT.NAV_ACTIVE, 0.28)
    if hidden:
        return CT.SIDEBAR_MUTED, _mix(CT.SIDEBAR_MUTED, CT.SIDEBAR_TOP, 0.35)
    return CT.SIDEBAR_TEXT, CT.SIDEBAR_MUTED


def _deck_field_qss() -> str:
    return (f"QLineEdit {{ background: {_mix(CT.SIDEBAR_TOP, '#FFFFFF', 0.07)}; "
            f"color: {CT.SIDEBAR_TEXT}; border: 1px solid {CT.SIDEBAR_BORDER}; "
            f"border-radius: 7px; padding: 0 6px; font-size: {DeckButton.FONT_PX}px; }}"
            f"QLineEdit:focus {{ border-color: {CT.NAV_ACTIVE_TOP}; }}")


class DeckButton(QPushButton):
    """A button in the deck (see _deck_button_qss). Checkable ones light up
    when on; set_checked_silent changes that without telling anyone."""

    H = 28
    FONT_PX = 13

    def __init__(self, text: str, tip: str = "", checked: bool = False,
                 checkable: bool = True, parent=None):
        super().__init__(text, parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(self.H)
        if tip:
            self.setToolTip(tip)
        self.setCheckable(checkable)
        if checkable:
            self.setChecked(bool(checked))
            self.toggled.connect(self._restyle)
        self._hidden = False
        self._restyle(bool(checked) and checkable)

    #: A button's height with two lines (a layer's name, and its plot type
    #: under it: set_subtitle), and the second line's size.
    TALL = 40
    SUB_PX = 11

    def _restyle(self, on: bool):
        self._on = bool(on)
        hidden = getattr(self, "_hidden", False)
        self.setStyleSheet(_deck_button_qss(bool(on), hidden))
        if getattr(self, "_eye", None) is not None:
            self._style_eye()
        self._style_badge()
        lines = getattr(self, "_lines", None)
        if lines is not None:
            name, sub = _deck_line_colors(bool(on), hidden)
            weight = 600 if on else 400
            strike = " text-decoration: line-through;" if hidden else ""
            lines["name"].setStyleSheet(
                f"QLabel {{ color: {name}; background: transparent; "
                f"font-size: {self.FONT_PX}px; font-weight: {weight};{strike} }}")
            lines["sub"].setStyleSheet(
                f"QLabel {{ color: {sub}; background: transparent; "
                f"font-size: {self.SUB_PX}px; }}")

    # -- two lines: the name, and the plot type under it ----------------------------
    def set_subtitle(self, words: Optional[str]) -> None:
        """Two lines: the name, and under it `words` (a layer's plot type),
        smaller and muted. "" makes the button as tall with its name alone
        (Map, Overlays beside two-line layer buttons); None is one line, as
        before. Labels inside the button (a QPushButton shows one font only),
        which let the clicks through to it."""
        lines = getattr(self, "_lines", None)
        if words is None:
            if lines is not None:
                self.setFixedHeight(self.TALL)
            return
        if lines is None:
            name = super().text()
            box = QVBoxLayout(self)
            box.setContentsMargins(6, 2, 6, 2)
            box.setSpacing(0)
            row = QHBoxLayout()
            row.setSpacing(4)
            mark = QLabel()                    # the eye-off (hidden) or lock icon
            label = QLabel(name)
            sub = QLabel()
            for w in (mark, label, sub):
                w.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            row.addStretch(1)
            row.addWidget(mark)
            row.addWidget(label)
            row.addStretch(1)
            box.addStretch(1)
            box.addLayout(row)
            box.addWidget(sub, 0, Qt.AlignHCenter)
            box.addStretch(1)
            get_icon = getattr(super(), "icon", None)   # (a stand-in Qt has no icons)
            icon = get_icon() if callable(get_icon) else None
            super().setText("")
            self._base_set_icon(QIcon())
            lines = self._lines = {"mark": mark, "name": label, "sub": sub, "box": box}
            self._show_mark(icon)
        lines["sub"].setText(elide(words, self.SUB_PX, deck_col_width()))
        lines["sub"].setVisible(bool(words))
        self.setFixedHeight(self.TALL)
        self._restyle(getattr(self, "_on", False))

    # -- an eye in the corner: show or hide what the button stands for -------------
    def set_eye(self, shown: Optional[bool], on_click=None, name: str = "") -> None:
        """A small eye in the button's top right corner, crossed out when
        `shown` is False; clicking it calls `on_click` (the button's own click
        opens the settings). None: no eye."""
        eye = getattr(self, "_eye", None)
        if shown is None:
            if eye is not None:
                eye.setVisible(False)
            return
        if eye is None:
            from PySide6.QtWidgets import QToolButton
            eye = self._eye = QToolButton(self)
            eye.setCursor(Qt.PointingHandCursor)
            eye.setFixedSize(16, 16)
            eye.clicked.connect(lambda _c=False: self._eye_click() if callable(
                getattr(self, "_eye_action", None)) else None)
        self._eye_action = on_click
        self._eye_shown = bool(shown)
        what = name or self.text()
        eye.setToolTip(f"Hide {what}" if shown else f"Show {what}")
        try:
            eye.setAccessibleName(eye.toolTip())
        except Exception:                      # noqa: BLE001 - (a stand-in Qt)
            pass
        self._style_eye()
        eye.setVisible(True)
        self._place_eye()
        lines = getattr(self, "_lines", None)
        if lines is not None:
            # The words centred in the room the eye leaves (not under it).
            lines["box"].setContentsMargins(4, 2, 20, 2)

    def set_corner_icon(self, name: str = "", on_click=None, tip: str = "") -> None:
        """A small button in the right-hand corner, under the eye (the lock of
        a locked tab: a click unlocks it); "" none. Boxed and colored as the
        eye, lit or not."""
        corner = getattr(self, "_corner", None)
        if not name:
            if corner is not None:
                corner.setVisible(False)
            self._corner_name = ""
            return
        if corner is None:
            from PySide6.QtWidgets import QToolButton
            corner = self._corner = QToolButton(self)
            corner.setFixedSize(16, 16)
            corner.setCursor(Qt.PointingHandCursor)
            corner.setFocusPolicy(Qt.NoFocus)
            corner.clicked.connect(lambda _c=False: self._corner_click())
        self._corner_name = name
        self._corner_action = on_click
        if tip:
            corner.setToolTip(tip)
        corner.setVisible(True)
        self._style_eye()
        self._place_eye()

    def _corner_click(self) -> None:
        action = getattr(self, "_corner_action", None)
        if callable(action):
            action()

    def set_lock_stripe(self, on: bool) -> None:
        """A locked tab: a short gold stripe along the top edge."""
        stripe = getattr(self, "_stripe", None)
        if not on:
            if stripe is not None:
                stripe.setVisible(False)
            return
        if stripe is None:
            from PySide6.QtWidgets import QFrame
            stripe = self._stripe = QFrame(self)
            stripe.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            stripe.setStyleSheet(f"QFrame {{ background: {LOCK_GOLD}; border: 0; "
                                 f"border-bottom-left-radius: 2px; border-bottom-right-radius: 2px; }}")
        stripe.setVisible(True)
        self._place_eye()

    def eye_shown(self) -> Optional[bool]:
        eye = getattr(self, "_eye", None)
        return getattr(self, "_eye_shown", None) if eye is not None and eye.isVisible() else None

    def _eye_click(self) -> None:
        self._eye_action()

    def _style_eye(self) -> None:
        corner = getattr(self, "_corner", None)
        if corner is not None and getattr(self, "_corner_name", ""):
            on = getattr(self, "_on", False)
            # The same box as the eye's (16 x 16, the same shade), so the two match;
            # an open padlock quieter (dim, a fainter box): only a locked tab stands out.
            quiet = self._corner_name == "lock_open"
            back = ("rgba(255,255,255,0.10)" if quiet else "rgba(255,255,255,0.20)") if on else \
                ("rgba(255,255,255,0.04)" if quiet else "rgba(255,255,255,0.08)")
            hover = "rgba(255,255,255,0.32)" if on else "rgba(255,255,255,0.18)"
            corner.setStyleSheet(f"QToolButton {{ background: {back}; border: 0; border-radius: 4px; }}"
                                 f"QToolButton:hover {{ background: {hover}; }}")
            color = ("#B9C9EE" if on else CT.SIDEBAR_MUTED) if quiet else \
                ("#FFFFFF" if on else CT.SIDEBAR_TEXT)
            size = 12 if self._corner_name.startswith("lock_") else 11
            try:
                from PySide6.QtCore import QSize
                from esdtools.ui import icons
                corner.setIcon(icons.icon(self._corner_name, color, size, stroke=2.2))
                corner.setIconSize(QSize(size, size))
            except Exception:                  # noqa: BLE001 - (a stand-in Qt)
                pass
        eye = getattr(self, "_eye", None)
        if eye is None:
            return
        on, shown = getattr(self, "_on", False), getattr(self, "_eye_shown", True)
        back = "rgba(255,255,255,0.20)" if on else "rgba(255,255,255,0.08)"
        hover = "rgba(255,255,255,0.32)" if on else "rgba(255,255,255,0.18)"
        eye.setStyleSheet(f"QToolButton {{ background: {back}; border: 0; border-radius: 4px; }}"
                          f"QToolButton:hover {{ background: {hover}; }}")
        color = "#FFFFFF" if on else (CT.SIDEBAR_TEXT if shown else CT.SIDEBAR_MUTED)
        try:
            from PySide6.QtCore import QSize
            from esdtools.ui import icons
            eye.setIcon(icons.icon("eye" if shown else "eye_off", color, 11))
            eye.setIconSize(QSize(11, 11))
        except Exception:                      # noqa: BLE001 - (a stand-in Qt)
            pass

    def _place_eye(self) -> None:
        eye = getattr(self, "_eye", None)
        if eye is not None:
            try:
                eye.move(max(0, self.width() - 19), 3)
                eye.raise_()
            except Exception:                  # noqa: BLE001 - (a stand-in Qt)
                pass
        corner = getattr(self, "_corner", None)
        if corner is not None:
            try:
                corner.move(max(0, self.width() - 19), 21)
                corner.raise_()
            except Exception:                  # noqa: BLE001 - (a stand-in Qt)
                pass
        stripe = getattr(self, "_stripe", None)
        if stripe is not None:
            try:
                stripe.setGeometry(6, 0, max(0, self.width() - 12), 3)
                stripe.raise_()
            except Exception:                  # noqa: BLE001 - (a stand-in Qt)
                pass

    def resizeEvent(self, event):              # noqa: N802 - Qt's name
        super().resizeEvent(event)
        self._place_eye()

    # -- draw order: a number in the top-left corner, and dragging --------------------
    def set_badge(self, text: str = "", tip: str = "") -> None:
        """A small round number at the top left (a layer's place in the draw
        order: 1 is on top); "" none."""
        badge = getattr(self, "_badge", None)
        if not text:
            if badge is not None:
                badge.setVisible(False)
            return
        if badge is None:
            badge = self._badge = QLabel(self)
            badge.setAlignment(Qt.AlignCenter)
            badge.setFixedSize(13, 13)
            badge.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        badge.setText(text)
        self._badge_tip = tip
        # (in the corner, beside the centred name: the deck shortens a long name
        # to clear it, BADGE_ROOM)
        self._style_badge()
        badge.move(3, 3)
        badge.setVisible(True)
        badge.raise_()

    def _style_badge(self) -> None:
        badge = getattr(self, "_badge", None)
        if badge is None:
            return
        on = getattr(self, "_on", False)
        badge.setStyleSheet(
            f"QLabel {{ background: {'rgba(255,255,255,0.25)' if on else 'rgba(255,255,255,0.16)'}; "
            f"color: {'#FFFFFF' if on else CT.SIDEBAR_TEXT}; border-radius: 6px; "
            f"font-size: 9px; font-weight: 700; }}")

    #: How much shorter a name is cut beside the draw-order number (a centred
    #: name clears the 13 px corner).
    BADGE_ROOM = 11

    def set_draggable(self, key: str, on_drop=None) -> None:
        """Dragged onto another draggable button, `on_drop(from_key, to_key)`.
        The drag stays in the app (the button follows the mouse itself, with a
        picture of it under the pointer): no drag and drop of the system's, so
        nothing goes through the Mac's pasteboard."""
        self._drag_key = key
        self._on_drop = on_drop

    def mousePressEvent(self, event):          # noqa: N802
        if event.button() == Qt.LeftButton:
            self._press_at = event.position().toPoint()
            self._dragging = False
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):           # noqa: N802
        key = getattr(self, "_drag_key", None)
        start = getattr(self, "_press_at", None)
        if key is not None and start is not None and event.buttons() & Qt.LeftButton:
            from PySide6.QtWidgets import QApplication
            here = event.position().toPoint()
            if not getattr(self, "_dragging", False):
                if (here - start).manhattanLength() < QApplication.startDragDistance():
                    super().mouseMoveEvent(event)
                    return
                self._begin_drag()
            self._drag_to(event.globalPosition().toPoint())
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):        # noqa: N802
        if getattr(self, "_dragging", False) and event.button() == Qt.LeftButton:
            target = self._end_drag()
            self.setDown(False)                # (no click: it was a drag)
            super().mouseReleaseEvent(event)
            if target is not None and callable(getattr(self, "_on_drop", None)):
                # (after this event: the deck is rebuilt by the move)
                from PySide6.QtCore import QTimer
                action, a, b = self._on_drop, self._drag_key, target._drag_key
                QTimer.singleShot(0, lambda: action(a, b))
            return
        self._press_at = None
        super().mouseReleaseEvent(event)

    def _begin_drag(self) -> None:
        self._dragging = True
        self._drop_target = None
        self.setDown(False)
        try:
            from PySide6.QtWidgets import QLabel as _Label
            ghost = self._ghost = _Label(None, Qt.ToolTip | Qt.FramelessWindowHint)
            ghost.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            ghost.setAttribute(Qt.WA_ShowWithoutActivating, True)
            ghost.setPixmap(self.grab())
            ghost.setWindowOpacity(0.85)
            ghost.adjustSize()
        except Exception:                      # noqa: BLE001 - (no picture: still drags)
            self._ghost = None
        self.setCursor(Qt.ClosedHandCursor)

    def drop_target_at(self, global_pos):
        """The other draggable deck button under `global_pos`, or None (its
        fellow buttons in the deck, by where they are on the screen)."""
        from PySide6.QtCore import QRect
        holder = self.parentWidget()
        if holder is None:
            return None
        for w in holder.findChildren(DeckButton):
            if w is self or getattr(w, "_drag_key", None) is None or not w.isVisible():
                continue
            if QRect(w.mapToGlobal(w.rect().topLeft()), w.size()).contains(global_pos):
                return w
        return None

    def _drag_to(self, global_pos) -> None:
        ghost = getattr(self, "_ghost", None)
        if ghost is not None:
            # (beside the pointer, not under it: the button under it is found)
            ghost.move(global_pos.x() + 14, global_pos.y() + 10)
            if not ghost.isVisible():
                ghost.show()
        target = self.drop_target_at(global_pos)
        before = getattr(self, "_drop_target", None)
        if target is not before:
            if before is not None:
                try:
                    before._show_drop(False)
                except RuntimeError:           # (deleted meanwhile)
                    pass
            if target is not None:
                target._show_drop(True)
            self._drop_target = target

    def _end_drag(self):
        """The drag over: the picture gone; the button it ended on, or None."""
        self._dragging = False
        self._press_at = None
        self.setCursor(Qt.PointingHandCursor)
        ghost = getattr(self, "_ghost", None)
        if ghost is not None:
            ghost.hide()
            ghost.deleteLater()
            self._ghost = None
        target = getattr(self, "_drop_target", None)
        self._drop_target = None
        if target is not None:
            try:
                target._show_drop(False)
            except RuntimeError:
                return None
        return target

    def _show_drop(self, on: bool) -> None:
        """Where a dragged layer would go: a dashed outline over this button."""
        mark = getattr(self, "_drop_mark", None)
        if mark is None:
            if not on:
                return
            from PySide6.QtWidgets import QFrame
            mark = self._drop_mark = QFrame(self)
            mark.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            mark.setStyleSheet(f"QFrame {{ border: 2px dashed {CT.NAV_ACTIVE_TOP}; "
                               f"border-radius: 7px; background: rgba(37, 99, 235, 0.18); }}")
        mark.setGeometry(self.rect())
        mark.setVisible(on)
        if on:
            mark.raise_()

    def subtitle(self) -> str:
        lines = getattr(self, "_lines", None)
        return lines["sub"].text() if lines is not None else ""

    def text(self) -> str:
        lines = getattr(self, "_lines", None)
        return lines["name"].text() if lines is not None else super().text()

    def setText(self, text: str) -> None:
        lines = getattr(self, "_lines", None)
        if lines is not None:
            lines["name"].setText(text)
        else:
            super().setText(text)

    def setIcon(self, icon) -> None:
        """With two lines, the icon goes before the name (a QPushButton's own
        would sit in the middle, under the words)."""
        if getattr(self, "_lines", None) is not None:
            self._show_mark(icon)
        else:
            self._base_set_icon(icon)

    def _base_set_icon(self, icon) -> None:
        base = getattr(super(), "setIcon", None)
        if callable(base):
            base(icon)

    def _show_mark(self, icon) -> None:
        mark = self._lines["mark"]
        try:
            empty = icon is None or icon.isNull()
        except Exception:                      # noqa: BLE001 - (a stand-in Qt)
            empty = True
        if empty:
            mark.setVisible(False)
            return
        try:
            mark.setPixmap(icon.pixmap(13, 13))
        except Exception:                      # noqa: BLE001 - (a stand-in Qt)
            pass
        mark.setVisible(True)

    def set_hidden(self, hidden: bool, icon: Optional[bool] = None) -> None:
        """A hidden layer's button: its name dimmer, an eye-off icon before
        it (not with `icon` False, kept for later calls: the eye in its
        corner says so); the tip says so."""
        self._hidden = bool(hidden)
        if icon is not None:
            self._hidden_icon = bool(icon)
        self._restyle(getattr(self, "_on", False))
        if not getattr(self, "_hidden_icon", True):
            hidden = False                     # (no eye-off before the name)
        try:
            from PySide6.QtCore import QSize
            from esdtools.ui import icons
            if hidden:
                color = "#FFFFFF" if getattr(self, "_on", False) else CT.SIDEBAR_MUTED
                self.setIcon(icons.icon("eye_off", color, 13))
                self.setIconSize(QSize(13, 13))
            else:
                from PySide6.QtGui import QIcon
                self.setIcon(QIcon())
        except Exception:                      # noqa: BLE001 - (a stand-in Qt)
            pass
        tip = self.toolTip() or ""
        note = " (hidden: not drawn)"
        if self._hidden and note not in tip:
            self.setToolTip(tip + note)
        elif not self._hidden and note in tip:
            self.setToolTip(tip.replace(note, ""))

    def is_hidden(self) -> bool:
        return bool(getattr(self, "_hidden", False))

    def set_checked_silent(self, on: bool):
        blocked = self.blockSignals(True)
        self.setChecked(bool(on))
        self.blockSignals(blocked)
        self._restyle(bool(on))


def elide(text: str, px: int, width: int) -> str:
    """`text` shortened with … to fit `width` pixels at `px` pixel size."""
    font = QFont()
    font.setPixelSize(px)
    try:
        out = QFontMetrics(font).elidedText(text, Qt.ElideRight, max(20, width))
        return out if isinstance(out, str) else text
    except Exception:                          # noqa: BLE001
        return text


def _deck_danger_qss() -> str:
    """The deck's Reset: lighter than the deck's other keys, so it stands
    out on the navy, with red words and edge; filled red when hovered, as
    every Reset is."""
    from esdtools.ui import theme as UT
    key = _mix(CT.SIDEBAR_TOP, "#FFFFFF", 0.16)
    red = _mix(UT.DANGER, "#FFFFFF", 0.3)
    return (f"QPushButton {{ background: {key}; color: {red}; "
            f"border: 1px solid {_mix(UT.DANGER, CT.SIDEBAR_TOP, 0.25)}; border-radius: 7px; "
            f"padding: 0 8px; font-size: {DeckButton.FONT_PX}px; font-weight: 600; }}"
            f"QPushButton:hover:enabled {{ background: {UT.DANGER}; border-color: {UT.DANGER}; "
            f"color: #FFFFFF; }}"
            f"QPushButton:pressed {{ background: {_mix(UT.DANGER, '#000000', 0.2)}; "
            f"color: #FFFFFF; }}"
            f"QPushButton:disabled {{ color: {CT.SIDEBAR_MUTED}; "
            f"border-color: {CT.SIDEBAR_BORDER}; background: {_mix(CT.SIDEBAR_TOP, '#FFFFFF', 0.07)}; }}")


#: Room for the ↺ before the deck Reset's words.
RESET_ICON_W = 20


def tab_reset_width() -> int:
    """The deck's Reset: wide enough for its longest usual words ("Reset
    overlays", "Reset Layer 10"), the same whichever tab is open."""
    font = QFont()
    font.setPixelSize(DeckButton.FONT_PX)
    try:
        font.setWeight(QFont.Weight.DemiBold)
        fm = QFontMetrics(font)
        need = max(int(fm.horizontalAdvance(t)) for t in
                   ("Reset overlays", "Reset figure", "Reset Layer 10"))
        return need + 2 * 8 + 10 + RESET_ICON_W
    except Exception:                          # noqa: BLE001 - (a stand-in Qt)
        return 150


#: Buttons per row in the deck (layers to show, settings tabs).
DECK_COLS = 4


def deck_col_width() -> int:
    """Room for a deck button's text, in pixels."""
    return (SIDE_W - 28 - 6 * (DECK_COLS - 1)) // DECK_COLS - 14


class DeckTabs(QTabWidget):
    """A tab widget whose tabs are picked from a grid of equal buttons,
    DECK_COLS to a row (`grid`, shown in the deck), instead of a tab bar
    that scrolls sideways once there are more tabs than fit."""

    def __init__(self, T=None, parent=None):
        super().__init__(parent)
        self._T = T
        self.tabBar().hide()
        self.grid = QWidget()
        self._grid = QGridLayout(self.grid)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(6)
        self._grid.setVerticalSpacing(6)
        for c in range(DECK_COLS):
            self._grid.setColumnStretch(c, 1)
        self._hidden: set = set()
        self._icons: Dict[int, str] = {}       # a tab's icon (by its widget), e.g. "lock"
        self._subs: Dict[int, str] = {}        # a tab's second line (a layer's plot type)
        #: widget -> (shown, toggle) for a tab whose thing can be shown or hidden
        #: (an eye in its button's corner), or None (the page sets it).
        self.eye_for = None
        #: (tab's widget) -> (number, tip) or None: its place in the draw order.
        self.badge_for = None
        #: (dragged tab's widget, the tab's it was dropped on): change the order.
        self.drop_onto = None
        self._buttons: List[Any] = []
        #: At most this many rows of buttons (0: as many as it takes): past
        #: them, the last button is "+N more ▾", a menu of the rest (the open
        #: tab always has a button of its own).
        self.max_rows = 0
        self.more_btn = None
        self.currentChanged.connect(lambda _i: self._on_current())

    # Every change to the tabs rebuilds the grid.
    def addTab(self, *a):
        i = super().addTab(*a)
        self._refresh()
        return i

    def insertTab(self, *a):
        i = super().insertTab(*a)
        self._refresh()
        return i

    def removeTab(self, i):
        super().removeTab(i)
        self._refresh()

    def setTabText(self, i, text):
        super().setTabText(i, text)
        self._refresh()

    def setTabToolTip(self, i, tip):
        super().setTabToolTip(i, tip)
        self._refresh()

    def setTabVisible(self, i, on):
        w = self.widget(i)
        if w is not None:
            (self._hidden.discard if on else self._hidden.add)(id(w))
        super().setTabVisible(i, on)
        self._refresh()

    def setTabEnabled(self, i, on):
        super().setTabEnabled(i, on)
        self._refresh()

    def set_tab_icon(self, widget, name: str = "") -> None:
        """An icon on a tab's button ("lock": the Map is locked), or none."""
        if name:
            self._icons[id(widget)] = name
        else:
            self._icons.pop(id(widget), None)
        self._refresh()

    def set_tab_subtitle(self, widget, words: str = "") -> None:
        """A second line on a tab's button, under its name: a layer's plot
        type ("Filled contour"). With any tab given one, every button is two
        lines tall, so the rows line up."""
        before = self._subs.get(id(widget), "")
        if words:
            self._subs[id(widget)] = str(words)
        else:
            self._subs.pop(id(widget), None)
        if before != (words or ""):
            self._refresh()

    def tab_subtitle(self, widget) -> str:
        return self._subs.get(id(widget), "") if widget is not None else ""

    def set_tab_hidden_layer(self, widget, hidden: bool) -> None:
        """A layer's tab button marked hidden (struck through, eye-off icon)."""
        marks = self.__dict__.setdefault("_struck", set())
        before = id(widget) in marks
        (marks.add if hidden else marks.discard)(id(widget))
        if before != bool(hidden):
            self._refresh()

    def tab_shown(self, i) -> bool:
        w = self.widget(i)
        return w is not None and id(w) not in self._hidden

    def buttons(self) -> List[Any]:
        return [b for b, _i in self._buttons]

    def _dropped(self, from_key: str, to_key: str) -> None:
        """A layer's button dropped on another's: the page changes the order."""
        try:
            a, b = self.widget(int(from_key)), self.widget(int(to_key))
        except (TypeError, ValueError):
            return
        if a is not None and b is not None and callable(self.drop_onto):
            self.drop_onto(a, b)

    def _refresh(self):
        while self._grid.count():
            item = self._grid.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self._buttons = []
        n = 0
        shown = [i for i in range(self.count()) if self.tab_shown(i)]
        # Two lines tall: with a layer's plot type under its name, or with a
        # padlock to show under a tab's eye (Map and Overlays with no data too).
        lockable = callable(getattr(self, "lock_click", None)) and callable(self.eye_for) and any(
            getattr(self.widget(i), "__dict__", {}).get("lock_chip") is not None
            and self.eye_for(self.widget(i)) is not None for i in shown)
        two_lines = lockable or any(self._subs.get(id(self.widget(i))) for i in shown)
        shown, rest = self._capped(shown)
        self.more_btn = None
        for i in shown:
            full = self.tabText(i)
            b = DeckButton(elide(full, DeckButton.FONT_PX, deck_col_width()), checkable=False)
            b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            b.setMinimumWidth(0)
            sub = self._subs.get(id(self.widget(i)), "")
            if two_lines:
                b.set_subtitle(sub)
            tip = self.tabToolTip(i)
            b.setToolTip(tip if (not tip or full in tip) else f"{full}: {tip}")
            if sub and sub not in b.toolTip():
                b.setToolTip(f"{b.toolTip()} ({sub})" if b.toolTip() else f"{full} ({sub})")
            b.clicked.connect(lambda _c=False, k=i: self._pick(k))
            # A right-click: Lock / Unlock that tab (the page's _deck_menu).
            menu = getattr(self, "menu_for", None)
            if menu is not None:
                try:
                    b.setContextMenuPolicy(Qt.CustomContextMenu)
                    b.customContextMenuRequested.connect(
                        lambda pos, bb=b, w=self.widget(i): menu(w, bb, pos))
                except Exception:              # noqa: BLE001 - (a stand-in Qt)
                    pass
            b.setEnabled(bool(self.isTabEnabled(i)))
            icon = self._icons.get(id(self.widget(i)))
            eye = self.eye_for(self.widget(i)) if callable(self.eye_for) else None
            if icon == "lock":
                b.set_lock_stripe(True)        # (a locked tab: the gold stripe on top)
            lock = getattr(self, "lock_click", None)
            w = self.widget(i)
            can_lock = (callable(lock) and eye is not None and two_lines
                        and getattr(w, "__dict__", {}).get("lock_chip") is not None)
            if can_lock:
                # Every tab that can lock: a padlock under the eye, swung open (dim)
                # or shut (bright, with the gold stripe); a click locks or unlocks it.
                locked = icon == "lock"
                b.set_corner_icon("lock_shut" if locked else "lock_open",
                                  lambda ww=w: lock(ww),
                                  f"Unlock {full}" if locked else
                                  f"Lock {full}: its settings can't be changed until unlocked")
                if locked:
                    b.setToolTip(b.toolTip() + " (locked)")
            elif icon and eye is not None and two_lines:
                # With an eye in the corner, the lock goes under it (the name keeps
                # its room); a click on it unlocks the tab.
                b.set_corner_icon(icon, (lambda ww=w: lock(ww)) if callable(lock) else None,
                                  f"Unlock {full}")
                b.setToolTip(b.toolTip() + " (locked)")
            elif icon:
                try:
                    from esdtools.ui import icons
                    from PySide6.QtCore import QSize
                    b.setIcon(icons.icon(icon, CT.SIDEBAR_TEXT, 13))
                    b.setIconSize(QSize(13, 13))
                    b.setToolTip(b.toolTip() + " (locked)")
                except Exception:              # noqa: BLE001 - (a stand-in Qt)
                    pass
            if id(self.widget(i)) in self.__dict__.get("_struck", set()):
                b.set_hidden(True, icon=eye is None)
            badge = self.badge_for(w) if callable(self.badge_for) else None
            room = 22 + (DeckButton.BADGE_ROOM if badge else 0)
            if eye is not None:
                # (room for the eye: the name a little shorter)
                b.setText(elide(full, DeckButton.FONT_PX, deck_col_width() - room))
                b.set_eye(eye[0], eye[1], full)
            if badge and two_lines:
                # Its place in the draw order (1 on top); drag it onto another's.
                b.set_badge(badge[0], badge[1])
                b.setToolTip(f"{b.toolTip()}\n{badge[1]}")
                if callable(self.drop_onto):
                    b.set_draggable(str(i), self._dropped)
            self._grid.addWidget(b, n // DECK_COLS, n % DECK_COLS)
            self._buttons.append((b, i))
            n += 1
        if rest:
            more = self.more_btn = DeckButton(f"+{len(rest)} more \u25BE", checkable=False)
            more.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            more.setMinimumWidth(0)
            if two_lines:
                more.set_subtitle("")          # (as tall as the others)
            names = ", ".join(self.tabText(i) for i in rest)
            more.setToolTip(f"The other tabs: {names}. Pick one to open it.")
            more.clicked.connect(lambda _c=False, r=list(rest): self._more_menu(r))
            self._grid.addWidget(more, n // DECK_COLS, n % DECK_COLS)
        self._restyle()

    def _on_current(self) -> None:
        """Another tab open: lit; with the buttons capped, one picked from
        "+N more" gets a button of its own (the grid again)."""
        if self.max_rows and self.currentIndex() not in [i for _b, i in self._buttons]:
            self._refresh()
        else:
            self._restyle()

    def _capped(self, shown: List[int]):
        """(the tabs with a button, the rest for "+N more"), max_rows allowing."""
        room = int(self.max_rows or 0) * DECK_COLS
        if not room or len(shown) <= room:
            return list(shown), []
        keep = list(shown[:room - 1])
        cur = self.currentIndex()
        if cur in shown and cur not in keep:
            keep = keep[:-1] + [cur]           # (the open tab: always a button)
        return keep, [i for i in shown if i not in keep]

    def _more_menu(self, rest: List[int]) -> None:
        """"+N more": a menu of the tabs without a button; one picked opens."""
        from PySide6.QtWidgets import QMenu
        btn = self.more_btn
        menu = QMenu(btn)
        for i in rest:
            sub = self._subs.get(id(self.widget(i)), "")
            act = menu.addAction(self.tabText(i) + (f"  ·  {sub}" if sub else ""))
            act.setEnabled(bool(self.isTabEnabled(i)))
            act.triggered.connect(lambda _c=False, k=i: self._pick(k))
        menu.exec(btn.mapToGlobal(btn.rect().bottomLeft()))

    def _pick(self, i: int):
        self.setCurrentIndex(i)
        self._restyle()

    def _restyle(self):
        cur = self.currentIndex()
        for b, i in self._buttons:
            b.set_checked_silent(i == cur)
            if b.is_hidden():
                b.set_hidden(True)             # (the icon's color: lit or not)


#: The Export menu's colors, set in full so no other style sheet can leave
#: dark text on the dark menu (or light text on a light one).
def _menu_qss() -> str:
    """The Export menu, in the Plot page's colors (set in full, so no other
    style sheet can leave dark text on a dark menu)."""
    return (f"QMenu {{ background: {PS['CARD']}; color: {PS['TEXT']}; border: 1px solid "
            f"{PS['BORDER']}; border-radius: 8px; padding: 6px; }}"
            f"QMenu::item {{ color: {PS['TEXT']}; background: transparent; padding: 8px 20px; "
            "border-radius: 6px; font-size: 15px; }"
            f"QMenu::item:selected {{ background: {PS['ACCENT']}; color: #FFFFFF; }}"
            f"QMenu::item:disabled {{ color: {PS['MUTED']}; background: transparent; "
            "font-weight: 600; }"
            f"QMenu::separator {{ height: 1px; background: {PS['BORDER']}; margin: 5px 8px; }}")
