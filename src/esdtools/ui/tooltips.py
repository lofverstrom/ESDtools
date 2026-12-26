"""
tooltips.py

Every tooltip in the app, kept to a readable width, and switched off on
request (Settings > Session > Show tooltips).

    install(app)        once, on the application (ui/shell.prepare_application)
    wrapped(text)       a long plain-text tooltip as rich text that wraps
    set_enabled(on)     tooltips on or off (also read from the saved
                        preference "tooltips" when it exists)

How: an event filter on the application sees every QEvent.ToolTip before
the widget does. Off, it swallows the event (and hides any tooltip shown).
On, a long plain-text tooltip is shown as rich text in a table of a fixed
width, so Qt wraps it onto several lines of about WRAP_PX instead of one
line the width of the screen; short ones, and tooltips that are rich text
already, are left as they are.

Borrowed: Qt shows a tooltip as rich text when it looks like rich text
(Qt::mightBeRichText: https://doc.qt.io/qt-6/qtooltip.html#details; _rich
makes the same first-tag test), and its rich text takes
a table width (https://doc.qt.io/qt-6/richtext-html-subset.html#table-cell-attributes);
the event filter is QObject.installEventFilter on the QApplication
(https://doc.qt.io/qt-6/qobject.html#installEventFilter); a tooltip takes
the style sheets of the widget it is shown for and its parents
(QToolTip::showText's `w`: https://doc.qt.io/qt-6/qtooltip.html#showText),
so one with a style sheet of plain declarations ("color: ...; background:
transparent", no selector) would be drawn with it: such tips are shown for
the window instead, over the widget's own area (`_style_owner`).
"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QEvent, QObject, QPoint, QRect
from PySide6.QtWidgets import QToolTip, QWidget

from esdtools.core import htmltext as html   # html.escape without html.entities (core/htmltext.py)

#: Tooltips longer than this many characters are wrapped ...
WRAP_AFTER = 70
#: ... to lines about this wide (pixels).
WRAP_PX = 360

_enabled: list = [None]          # None: follow the saved preference


def set_enabled(on: Optional[bool]) -> None:
    """Tooltips on (True) or off (False); None follows the preference."""
    _enabled[0] = None if on is None else bool(on)
    if on is False:
        QToolTip.hideText()


def enabled() -> bool:
    if _enabled[0] is not None:
        return _enabled[0]
    try:
        from esdtools.app import app_settings as prefs
        return bool(prefs.get("tooltips"))
    except Exception:                          # noqa: BLE001 - a Studio on its own
        return True


def wrapped(text: str) -> str:
    """`text` as a tooltip that wraps at about WRAP_PX (rich text in a table
    of that width), when it is long plain text; otherwise as it is."""
    if not text or len(text) <= WRAP_AFTER or _rich(text):
        return text
    body = html.escape(text).replace("\n", "<br>")
    return f"<table width='{WRAP_PX}'><tr><td>{body}</td></tr></table>"


def _rich(text: str) -> bool:
    """Whether Qt would show `text` as rich text: it starts with a tag (the
    test Qt::mightBeRichText makes, on the first line)."""
    head = text.lstrip()
    return head.startswith("<") and ">" in head.split("\n", 1)[0]


def _plain_sheet(w) -> bool:
    """`w` has a style sheet of declarations with no selector (it reaches
    the tooltip too)."""
    try:
        sheet = w.styleSheet() or ""
    except Exception:                          # noqa: BLE001
        return False
    return bool(sheet.strip()) and "{" not in sheet


def _style_owner(w):
    """The widget a tooltip for `w` is shown with: `w`, or its window when
    `w` or a parent has a selector-less style sheet."""
    node = w
    while node is not None:
        if _plain_sheet(node):
            try:
                return w.window()
            except Exception:                  # noqa: BLE001
                return w
        try:
            node = node.parentWidget()
        except Exception:                      # noqa: BLE001
            break
    return w


class _TooltipFilter(QObject):
    def eventFilter(self, obj, event):         # noqa: N802 - Qt's name
        if event.type() != QEvent.ToolTip:
            return False
        if not enabled():
            QToolTip.hideText()
            event.ignore()
            return True
        if isinstance(obj, QWidget):
            text = obj.toolTip()
            if not text:
                return False
            shown = wrapped(text)
            owner = _style_owner(obj)
            if owner is not obj:
                area = QRect(obj.mapTo(owner, QPoint(0, 0)), obj.size())
                QToolTip.showText(event.globalPos(), shown, owner, area)
                return True
            if shown != text:
                QToolTip.showText(event.globalPos(), shown, obj)
                return True
        return False


def install(app) -> Optional[QObject]:
    """Put the filter on the application (once)."""
    if app is None:
        return None
    existing = getattr(app, "_cp_tooltips", None)
    if existing is not None:
        return existing
    f = _TooltipFilter(app)
    app.installEventFilter(f)
    app._cp_tooltips = f
    return f
