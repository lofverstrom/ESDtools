"""
studio_page.py

A Studio as a page of Plot Studio's window (colormap_tool.py): the
Studio's own main window, built the first time the page is shown and kept
from then on, laid into the page like any widget.

The Studio keeps its own look (its style sheet goes on its window, not on
the application) and its own menus and top bar, with Apply and Apply & go
back added. What Apply sends goes to whoever opened the page last (`reply`),
usually the Plot page; Apply & go back then shows the page that opened it.
"""
from __future__ import annotations

import traceback
from typing import Any, Callable, Dict, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from esdtools.tools import registry


class StudioPage(QWidget):
    """`make(send, done)` builds the Studio's embedded window (it may raise:
    the page then says why). `begin(window, payload, fresh)` opens it on what
    the caller sent."""

    def __init__(self, name: str, make: Callable[[Callable, Callable], QWidget],
                 begin: Optional[Callable[[Any, Any, bool], None]] = None, parent=None):
        super().__init__(parent)
        self.name = name
        self._make = make
        self._begin = begin
        self.window: Optional[QWidget] = None
        self.error = ""
        #: Where Apply goes (a function taking the payload), what it is for,
        #: and which page to go back to after Apply & go back.
        self.reply: Optional[Callable[..., None]] = None
        self.context: Any = None
        self.back = "plot"
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(0)
        self._note = QLabel("")
        self._note.setObjectName("SectionNote")
        self._note.setWordWrap(True)
        self._note.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self._note.setContentsMargins(28, 24, 28, 24)
        self._note.setVisible(False)
        self._lay.addWidget(self._note)

    # ------------------------------------------------------------------
    def ensure(self) -> bool:
        """Build the Studio (once). False, with the reason shown, if it can't."""
        if self.window is not None:
            return True
        if self.error:
            return False
        try:
            self.window = self._make(self._send, self._done)
        except Exception as exc:              # noqa: BLE001 - shown on the page
            traceback.print_exc()
            self.error = str(exc) or type(exc).__name__
            self._note.setText(f"{self.name} couldn't open here: {self.error}\n\n"
                               "Settings > Studios open: “In their own window” runs it as "
                               "a separate program instead.")
            self._note.setVisible(True)
            return False
        self._lay.addWidget(self.window, 1)
        return True

    def start(self, payload: Any, reply: Optional[Callable[..., None]], context: Any = None,
              back: str = "plot"):
        """Open the Studio on `payload`; Apply then calls reply(data, context)."""
        fresh = context is not self.context or self.reply is None
        self.reply, self.context, self.back = reply, context, back
        if self._begin is not None and self.window is not None:
            self._begin(self.window, payload, fresh)

    def _send(self, data: Dict[str, Any]):
        if self.reply is None:
            return
        self.reply(data, self.context)

    def _done(self):
        registry.show(self.back or "plot")

    def shutdown(self):
        stop = getattr(self.window, "shutdown", None)
        if callable(stop):
            try:
                stop()
            except Exception:                 # noqa: BLE001 - closing anyway
                traceback.print_exc()
