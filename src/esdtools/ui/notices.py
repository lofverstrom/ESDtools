"""
notices.py

Notices in one line: a tab's notes (two filled layers covering each other,
say) folded to one amber line, "⚠ 1 note · overlapping fills", that opens
on a click to the whole notes, each with buttons that fix it.

    tray = NoticeTray()
    tray.set_notes([Note("overlap", "overlapping fills", "Layer 1 and ...",
                         [("Opacity 0.6", set_opacity, "tip")])])

Open or folded is kept for the session (opening one tab's opens them all),
so a student who wants the notes in full sees them everywhere.

Qt only.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, List, Tuple

#: Open (True) or folded (False), for every tray: the last one clicked.
_OPEN = {"on": False}


@dataclass
class Note:
    #: Which note it is (kept across updates).
    key: str
    #: A few words for the folded line ("overlapping fills").
    short: str
    #: The whole note, shown once the tray is opened.
    text: str
    #: Buttons that fix it: (words, action, tooltip).
    fixes: List[Tuple[str, Callable[[], None], str]] = field(default_factory=list)


def _tint(hex_color: str, alpha: float) -> str:
    """`hex_color` (#RRGGBB) as rgba with `alpha`, for a wash behind words."""
    try:
        h = hex_color.lstrip("#")
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        return f"rgba({r}, {g}, {b}, {alpha})"
    except (ValueError, IndexError):
        return "transparent"


def _make_tray_class():
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget
    from esdtools.ui import controls as C
    from esdtools.ui import studio_theme as T

    class _Head(QFrame):
        """The folded line: a click opens or folds the tray."""

        def __init__(self, on_click):
            super().__init__()
            self._on_click = on_click
            self.setCursor(Qt.PointingHandCursor)

        def mouseReleaseEvent(self, event):    # noqa: N802
            if event.button() == Qt.LeftButton:
                self._on_click()
            super().mouseReleaseEvent(event)

    class NoticeTray(QFrame):
        def __init__(self, parent=None):
            super().__init__(parent)
            self.setObjectName("noticeTray")
            self.setStyleSheet(
                f"QFrame#noticeTray {{ background: {_tint(T.WARNING, 0.10)}; "
                f"border: 1px solid {T.WARNING}; border-radius: 8px; }}")
            self._notes: List[Note] = []
            col = QVBoxLayout(self)
            col.setContentsMargins(10, 6, 10, 6)
            col.setSpacing(4)
            self.head = _Head(self.toggle)
            self.head.setToolTip("Notes about this tab: click to read them (and fix them)")
            row = QHBoxLayout(self.head)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(6)
            self.mark = QLabel()
            try:
                from esdtools.ui import icons
                self.mark.setPixmap(icons.pixmap("alert", T.WARNING, 14))
            except Exception:                  # noqa: BLE001 - (a stand-in Qt, no icon)
                self.mark.setText("\u26A0")
            row.addWidget(self.mark, 0, Qt.AlignVCenter)
            self.count = QLabel("")
            self.count.setStyleSheet(f"color: {T.TEXT}; font-size: {T.UI_SMALL_FS}px; "
                                     f"font-weight: 600; background: transparent;")
            row.addWidget(self.count, 0, Qt.AlignVCenter)
            self.topics = QLabel("")
            self.topics.setStyleSheet(f"color: {T.MUTED}; font-size: {T.UI_SMALL_FS}px; "
                                      f"background: transparent;")
            self.topics.setMinimumWidth(0)
            row.addWidget(self.topics, 1, Qt.AlignVCenter)
            self.chev = QLabel()
            row.addWidget(self.chev, 0, Qt.AlignVCenter)
            col.addWidget(self.head)
            self.body = QWidget()
            self.body.setStyleSheet("background: transparent;")
            self._rows = QVBoxLayout(self.body)
            self._rows.setContentsMargins(0, 2, 0, 2)
            self._rows.setSpacing(6)
            col.addWidget(self.body)
            self.setVisible(False)
            self._show_open()

        # -- the notes -------------------------------------------------------------
        def notes(self) -> List[Note]:
            return list(self._notes)

        def set_notes(self, notes: List[Note]) -> None:
            """These notes (none: the tray hides)."""
            self._notes = [n for n in notes if n is not None and n.text]
            while self._rows.count():
                item = self._rows.takeAt(0)
                w = item.widget() if item is not None else None
                if w is not None:
                    w.setParent(None)
                    w.deleteLater()
            for note in self._notes:
                self._rows.addWidget(self._note_row(note))
            n = len(self._notes)
            self.count.setText(f"{n} note{'s' if n != 1 else ''}")
            self.topics.setText(" · ".join(note.short for note in self._notes))
            self.topics.setToolTip(self.topics.text())
            self.setVisible(bool(n))
            self._show_open()

        def _note_row(self, note: Note) -> QWidget:
            box = QWidget()
            col = QVBoxLayout(box)
            col.setContentsMargins(0, 4, 0, 0)
            col.setSpacing(6)
            words = C.label(note.text, T.LABEL_SMALL, wrap=True)
            words.setStyleSheet(f"color: {T.TEXT}; font-size: {T.UI_SMALL_FS}px; "
                                f"background: transparent;")
            col.addWidget(words)
            if note.fixes:
                fixes = QHBoxLayout()
                fixes.setSpacing(8)
                for text, action, tip in note.fixes:
                    # As wide as their words, at the left (never the row's width).
                    btn = C.ghost_button(text, (lambda _c=False, a=action: self._fix(a)),
                                         tip, height=28, pad_x=10)
                    btn.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, pad_x=10))
                    fixes.addWidget(btn, 0)
                fixes.addStretch(1)
                col.addLayout(fixes)
            return box

        def _fix(self, action) -> None:
            action()

        # -- open or folded --------------------------------------------------------
        def is_open(self) -> bool:
            return bool(_OPEN["on"])

        def toggle(self) -> None:
            _OPEN["on"] = not _OPEN["on"]
            self._show_open()

        def set_open(self, on: bool) -> None:
            _OPEN["on"] = bool(on)
            self._show_open()

        def _show_open(self) -> None:
            on = self.is_open()
            self.body.setVisible(on)
            # (the topics while folded; the notes once open: the line keeps its shape)
            self.topics.setText("" if on else " · ".join(n.short for n in self._notes))
            try:
                from esdtools.ui import icons
                self.chev.setPixmap(icons.pixmap("chevron_down" if on else "chevron_right",
                                                 T.MUTED, 13))
            except Exception:                  # noqa: BLE001 - (a stand-in Qt)
                self.chev.setText("\u25BE" if on else "\u25B8")

        def showEvent(self, event):            # noqa: N802
            # (another tab's tray may have been opened or folded meanwhile)
            self._show_open()
            super().showEvent(event)

    return NoticeTray


_TRAY = None


def NoticeTray(parent=None):                  # noqa: N802 - (a class, made on first use)
    global _TRAY
    if _TRAY is None:
        _TRAY = _make_tray_class()
    return _TRAY(parent)
