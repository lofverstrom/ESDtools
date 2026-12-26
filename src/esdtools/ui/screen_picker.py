"""
screen_picker.py

"Pick from screen": click anywhere on the screen to take the color under
the pointer (an eyedropper). Used by the color picker every tool opens
(ui/color_picker.py).

    pick_screen_color(parent) -> "#RRGGBB" or None (Esc, or right-click)

How: each screen is photographed once (QScreen.grabWindow(0)), and the
photo is shown full-screen in a frameless window on that screen, so what
is under the pointer can't change while picking. Moving the pointer shows a
magnified look at the pixels round it, with the color's hex code; a click
takes the pixel's color. On a high-resolution (Retina) screen the photo has
more pixels than the window has points, so the pointer's place is scaled by
the photo's devicePixelRatio. The waiting is a QEventLoop, as a modal
dialog's exec() waits.

Borrowed: the approach is that of Qt's own QColorDialog "Pick Screen Color"
(qtbase/src/widgets/dialogs/qcolordialog.cpp: grab the screen, read the
pixel under the cursor), here with a frozen photo and a loupe; the Qt calls
are documented at https://doc.qt.io/qt-6/qscreen.html#grabWindow and
https://doc.qt.io/qt-6/qeventloop.html.

macOS shows only the desktop picture and Plot Studio's own windows until
Plot Studio (or the Python running it) is allowed to record the screen:
System Settings > Privacy & Security > Screen Recording.
"""
from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import QEventLoop, QPoint, QRect, Qt
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

#: The loupe: how many pixels across it shows, and how big each is drawn.
LOUPE_PIXELS = 11
LOUPE_ZOOM = 12


class _Overlay(QWidget):
    """One screen's photo, full-screen, with the loupe under the pointer."""

    def __init__(self, screen, done, parent=None):
        # A window of the color picker's own (`parent`): a modal dialog lets
        # only its own windows have the mouse, so one without a parent would
        # never get the click.
        super().__init__(parent, Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.Tool)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setMouseTracking(True)
        self.setCursor(Qt.CrossCursor)
        self._done = done
        self._shot = screen.grabWindow(0)
        self._image = self._shot.toImage()
        self._ratio = float(self._shot.devicePixelRatio() or 1.0)
        self._pos: Optional[QPoint] = None
        self.setGeometry(screen.geometry())

    # -- the pixel under the pointer ---------------------------------------------------
    def color_at(self, pos: QPoint) -> Optional[str]:
        x, y = int(pos.x() * self._ratio), int(pos.y() * self._ratio)
        if not (0 <= x < self._image.width() and 0 <= y < self._image.height()):
            return None
        return QColor(self._image.pixel(x, y)).name().upper()

    # -- events -------------------------------------------------------------------------
    def mouseMoveEvent(self, event):
        self._pos = event.position().toPoint()
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._done(self.color_at(event.position().toPoint()))
        else:
            self._done(None)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self._done(None)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.drawPixmap(self.rect(), self._shot)
        if self._pos is None:
            return
        color = self.color_at(self._pos)
        n, zoom = LOUPE_PIXELS, LOUPE_ZOOM
        size = n * zoom
        # The loupe sits below right of the pointer, or wherever there is room.
        x = self._pos.x() + 20 if self._pos.x() + 20 + size < self.width() else \
            self._pos.x() - 20 - size
        y = self._pos.y() + 20 if self._pos.y() + 20 + size + 26 < self.height() else \
            self._pos.y() - 20 - size - 26
        cx, cy = int(self._pos.x() * self._ratio), int(self._pos.y() * self._ratio)
        src = self._image.copy(QRect(cx - n // 2, cy - n // 2, n, n))
        p.setRenderHint(QPainter.SmoothPixmapTransform, False)
        p.drawImage(QRect(x, y, size, size), src)
        p.setPen(QPen(QColor("#000000"), 1))
        p.drawRect(QRect(x, y, size, size))
        mid = QRect(x + (n // 2) * zoom, y + (n // 2) * zoom, zoom, zoom)
        p.setPen(QPen(QColor("#FFFFFF"), 2))
        p.drawRect(mid)
        if color:
            band = QRect(x, y + size, size, 26)
            p.fillRect(band, QColor("#1D1E23"))
            p.fillRect(QRect(band.x() + 6, band.y() + 6, 14, 14), QColor(color))
            p.setPen(QColor("#FFFFFF"))
            p.drawText(band.adjusted(26, 0, 0, 0), Qt.AlignVCenter | Qt.AlignLeft, color)
        p.end()


def pick_screen_color(parent: Optional[QWidget] = None) -> Optional[str]:
    """Let the user click a color anywhere on the screen(s): '#RRGGBB', or
    None when cancelled (Esc, a right-click) or nothing could be read."""
    app = QGuiApplication.instance()
    if app is None:
        return None
    result: List[Optional[str]] = []
    loop = QEventLoop()
    overlays: List[_Overlay] = []

    def done(color: Optional[str]) -> None:
        if result:
            return
        result.append(color)
        for o in overlays:
            o.close()
        loop.quit()

    for screen in QGuiApplication.screens():
        overlay = _Overlay(screen, done, parent)
        overlays.append(overlay)
        overlay.show()
    # The keyboard (Esc) goes to the overlay the pointer is on.
    here = QGuiApplication.screenAt(QCursor.pos())
    for o, screen in zip(overlays, QGuiApplication.screens(), strict=False):
        if screen is here:
            o.activateWindow()
            o.raise_()
            o.setFocus()
    loop.exec()
    return result[0] if result else None
