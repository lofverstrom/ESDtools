"""
no_sideways.py

No sideways scrolling in panels that have no horizontal scroll bar. A side
panel (the Plot page's Map tab, a layer's tab ...) is a QScrollArea whose
horizontal bar is switched off; when something in it asked for more width
than there is (a long name in a list, a label that doesn't wrap), Qt still
scrolled the panel sideways to show it, or to show the box that took the
keyboard focus, and the panel's left part went out of sight with no way to
bring it back. Such a panel's sideways position is kept at its left edge.
(The cause, a widget wider than the panel, is still fixed where it is
found; this keeps one missed from hiding a panel's labels.)

    install(app)     once, at the start (ui/shell.prepare_application)

Borrowed: an application-wide event filter, as ui/tooltips.py's and
app_settings.ScrollGuard's; it looks only at Show events, never at a
widget being taken apart.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QAbstractScrollArea

_MARK = "_cp_no_sideways"


def keep_left(area) -> None:
    """`area` (a QAbstractScrollArea without a horizontal bar) stays at its
    left edge."""
    if getattr(area, _MARK, False):
        return
    setattr(area, _MARK, True)
    bar = area.horizontalScrollBar()
    bar.valueChanged.connect(lambda v, b=bar: b.setValue(b.minimum()) if v != b.minimum()
                             else None)
    if bar.value() != bar.minimum():
        bar.setValue(bar.minimum())


class _Guard(QObject):
    def eventFilter(self, obj, event):            # noqa: N802 (Qt's name)
        if event.type() == QEvent.Show and isinstance(obj, QAbstractScrollArea) \
                and not getattr(obj, _MARK, False) \
                and obj.horizontalScrollBarPolicy() == Qt.ScrollBarAlwaysOff:
            keep_left(obj)
        return False


_guard = None


def install(app) -> None:
    global _guard
    if _guard is None:
        _guard = _Guard(app)
        app.installEventFilter(_guard)
