"""
hover_icon.py

A button's icon in one color, and another while the pointer is over it: a
red button fills red on hover, and its icon turns as its words do, so it
doesn't vanish into the fill. Light to import (Qt and the icons only): the
window's first buttons use it.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QSize
from PySide6.QtWidgets import QPushButton

from esdtools.ui import icons


class HoverIcon(QObject):
    """A button's icon in one color, and another while the pointer is over
    it (a red button fills red on hover: its icon turns as its words do, so
    it doesn't vanish into the fill)."""

    def __init__(self, btn: QPushButton, name: str, color: str, hover: str, size: int = 15):
        super().__init__(btn)
        self._icons = (icons.icon(name, color, size), icons.icon(name, hover, size))
        btn.setIcon(self._icons[0])
        btn.setIconSize(QSize(size, size))
        btn.installEventFilter(self)
        btn._hover_icon = self                  # (kept with it; the tests look)

    def eventFilter(self, obj, event):          # noqa: N802 - Qt's name
        # Only the pointer coming and going. Never Hide (nor anything else a
        # widget is sent while it is being taken apart): when a window or page
        # is deleted, Qt hides its children from QWidget's destructor, after
        # the button's own part is gone, and setIcon on it then crashed the
        # whole program ("Segmentation fault: 11", opening Projection Studio).
        try:
            kind = event.type()
            if kind == QEvent.Enter:
                if obj.isEnabled():
                    obj.setIcon(self._icons[1])
                    self._hover = True
            elif kind == QEvent.Leave and getattr(self, "_hover", False):
                obj.setIcon(self._icons[0])
                self._hover = False
        except (RuntimeError, AttributeError):  # (a button already gone)
            pass
        return False


