"""Dragging a layer's button onto another's in the deck (real Qt, off screen):
the drag stays in the app (no system drag and drop, so nothing goes through
the Mac's pasteboard), lands on the button under the pointer, and is not a
click; a click without moving still is."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")


def _event(kind, w, local, button, buttons):
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    return QMouseEvent(kind, QPointF(local), QPointF(w.mapToGlobal(local)), button, buttons,
                       Qt.NoModifier)


def test_drag_onto_another_button_and_click():
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtWidgets import QApplication, QHBoxLayout, QWidget
    app = QApplication.instance() or QApplication([])
    from esdtools.tools.map_workspace.workspace import DeckButton
    holder = QWidget()
    row = QHBoxLayout(holder)
    a, b, c = (DeckButton(t, checkable=False) for t in ("Layer 1", "Layer 2", "Map"))
    for w in (a, b, c):
        row.addWidget(w)
    dropped, clicks = [], []
    a.set_draggable("0", lambda x, y: dropped.append((x, y)))
    b.set_draggable("1", lambda x, y: dropped.append((x, y)))
    a.clicked.connect(lambda: clicks.append("a"))
    holder.resize(400, 60)
    holder.show()
    app.processEvents()

    start = a.rect().center()
    goal = a.mapFromGlobal(b.mapToGlobal(b.rect().center()))
    app.sendEvent(a, _event(QEvent.MouseButtonPress, a, start, Qt.LeftButton, Qt.LeftButton))
    for k in range(1, 6):
        app.sendEvent(a, _event(QEvent.MouseMove, a, start + (goal - start) * k / 5,
                                Qt.NoButton, Qt.LeftButton))
    assert a._dragging and a._drop_target is b
    assert b._drop_mark.isVisible(), "where it would go: outlined"
    assert a.drop_target_at(c.mapToGlobal(c.rect().center())) is None, "Map: not a layer"
    app.sendEvent(a, _event(QEvent.MouseButtonRelease, a, goal, Qt.LeftButton, Qt.NoButton))
    for _ in range(3):
        app.processEvents()
    assert dropped == [("0", "1")] and clicks == [], "a drag, not a click"
    assert not b._drop_mark.isVisible() and a._ghost is None

    # A click (no moving): still a click, nothing dropped.
    app.sendEvent(a, _event(QEvent.MouseButtonPress, a, start, Qt.LeftButton, Qt.LeftButton))
    app.sendEvent(a, _event(QEvent.MouseButtonRelease, a, start, Qt.LeftButton, Qt.NoButton))
    app.processEvents()
    assert clicks == ["a"] and len(dropped) == 1
    holder.close()
