"""
scroll_guard.py

The scroll guard that stops a trackpad from changing dropdowns, number boxes
and sliders by accident (the "wheel_guard" and "wheel_delay_ms" preferences,
core/settings.py).
"""
from __future__ import annotations

import time
import weakref

from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import (
    QAbstractScrollArea, QAbstractSlider, QAbstractSpinBox, QApplication, QComboBox, QScrollBar,
    QTabBar, QWidget,
)

from esdtools.core import settings as prefs


class ScrollGuard(QObject):
    """Scroll the page, not the control under the pointer, unless it is meant.

    A dropdown, number box, slider or tab bar takes the scroll wheel (or a
    two-finger trackpad swipe) only when

    * it has the keyboard focus, because it was clicked or tabbed to; or
    * the pointer has rested on it for a moment (wheel_delay_ms) and the page
      has not been scrolled in that time.

    Otherwise the scroll goes to the page around it. So a swipe that scrolls a
    settings panel keeps scrolling it, momentum included, however many
    controls pass under the pointer on the way.
    """

    _instance: "ScrollGuard" = None

    def __init__(self, parent=None):
        super().__init__(parent)
        self.enabled = True
        self.delay = 0.7
        self._entered: "weakref.WeakKeyDictionary[QWidget, float]" = weakref.WeakKeyDictionary()
        self._last_page_scroll = 0.0
        ScrollGuard._instance = self
        prefs.on_change(ScrollGuard.refresh)
        self._load()

    @classmethod
    def install(cls, app: QApplication) -> "ScrollGuard":
        guard = cls(app)
        app.installEventFilter(guard)
        return guard

    @classmethod
    def refresh(cls):
        if cls._instance is not None:
            cls._instance._load()

    def _load(self):
        self.enabled = bool(prefs.get("wheel_guard"))
        self.delay = max(0, int(prefs.get("wheel_delay_ms"))) / 1000.0

    @staticmethod
    def _guarded(obj) -> bool:
        if isinstance(obj, QScrollBar):
            return False
        return isinstance(obj, (QComboBox, QAbstractSpinBox, QAbstractSlider, QTabBar))

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.Enter and self._guarded(obj):
            self._entered[obj] = time.monotonic()
        elif kind == QEvent.Wheel and self.enabled and self._guarded(obj):
            return self._on_wheel(obj, event)
        elif kind == QEvent.Wheel and isinstance(obj, QWidget) and (
                isinstance(obj, QScrollBar) or isinstance(obj.parentWidget(), QAbstractScrollArea)):
            # The page itself is scrolling (the wheel reached a scroll area's
            # viewport or scrollbar): controls wait before taking the wheel.
            self._last_page_scroll = time.monotonic()
        return False

    def _on_wheel(self, widget: QWidget, event) -> bool:
        now = time.monotonic()
        if widget.hasFocus():
            return False                       # clicked into: it may scroll
        rested = now - self._entered.get(widget, now) >= self.delay
        page_quiet = now - self._last_page_scroll >= self.delay
        if rested and page_quiet:
            return False
        area = self._scroll_area(widget)
        if area is None:
            # Nothing to scroll instead; just don't change the control.
            event.accept()
            return True
        self._last_page_scroll = now
        # Restart the rest timer: the pointer is moving with the page.
        self._entered[widget] = now
        bar = area.verticalScrollBar()
        if event.angleDelta().x() and not event.angleDelta().y():
            bar = area.horizontalScrollBar()
        QApplication.sendEvent(bar, event)
        return True

    @staticmethod
    def _scroll_area(widget: QWidget):
        w = widget.parentWidget()
        while w is not None:
            if isinstance(w, QAbstractScrollArea) and not isinstance(w, QComboBox):
                bar = w.verticalScrollBar()
                if bar is not None and bar.maximum() > 0:
                    return w
            w = w.parentWidget()
        return None
