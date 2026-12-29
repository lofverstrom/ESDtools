"""
common.py

What Data Studio's pages share: the bar along the top (Open, the file's
name, Undo and Redo, Save as), the settings column on the right (cards in
a scroll area that never scrolls sideways), a label above its field, and
the file dialogs (which remember their folder; the original file is never
offered as the place to save).
"""
from __future__ import annotations

import os
from typing import Optional, Sequence

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (
    QFileDialog, QFrame, QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from esdtools.ui import controls as C
from esdtools.ui import studio_theme as ST
from esdtools.ui import theme as T

#: The settings column's width (as the Plot page's).
COLUMN_W = 440
#: Where the file dialogs start (QSettings key).
FOLDER_KEY = "data_studio/folder"


def top_bar():
    """(the bar, its row layout): a white strip along the top of a page."""
    bar = QFrame()
    bar.setObjectName("DataStudioBar")
    bar.setStyleSheet(f"QFrame#DataStudioBar {{ background: {T.CARD_BG}; border: 1px solid "
                      f"{T.CARD_BORDER}; border-radius: 10px; }}")
    row = QHBoxLayout(bar)
    row.setContentsMargins(14, 10, 14, 10)
    row.setSpacing(10)
    return bar, row


def file_label() -> QLabel:
    """The open file's name (bold) and what it is (muted), elided if long."""
    label = QLabel("No file open")
    label.setTextFormat(Qt.RichText)
    label.setStyleSheet(f"color: {T.TEXT}; font-size: {T.FS}px;")
    label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    label.setMinimumWidth(120)
    return label


def file_words(path: str, what: str) -> str:
    from esdtools.core import htmltext as H
    return (f"<b>{H.escape(os.path.basename(path))}</b>"
            f"<span style='color:{T.TEXT_MUTED}'>&nbsp;&nbsp;{H.escape(what)}</span>")


def settings_column():
    """(the scroll area, the column's layout): cards top to bottom, the
    column as wide as the Plot page's, no sideways scrolling."""
    from esdtools.ui.no_sideways import keep_left
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    area.setFrameShape(QFrame.NoFrame)
    area.setFixedWidth(COLUMN_W + 16)
    body = QWidget()
    body.setObjectName("PageBody")
    col = QVBoxLayout(body)
    col.setContentsMargins(0, 0, 8, 8)
    col.setSpacing(12)
    area.setWidget(body)
    keep_left(area)
    return area, col


def above(text: str, widget: QWidget, stretch: bool = False) -> QWidget:
    """A label above its field, left-aligned (the field as wide as it asks,
    unless `stretch`)."""
    box = QWidget()
    lay = QVBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(4)
    lay.addWidget(C.label(text, ST.LABEL_SMALL))
    if stretch:
        lay.addWidget(widget)
    else:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(widget)
        row.addStretch(1)
        lay.addLayout(row)
    return box


def row(*widgets, stretch: bool = True) -> QHBoxLayout:
    """Widgets side by side, left-aligned."""
    lay = QHBoxLayout()
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(8)
    for w in widgets:
        if isinstance(w, int):
            lay.addSpacing(w)
        else:
            lay.addWidget(w)
    if stretch:
        lay.addStretch(1)
    return lay


def note(text: str = "", strong: bool = False) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setTextFormat(Qt.RichText)
    label.setStyleSheet(ST.LABEL_STRONG if strong else ST.LABEL_SMALL)
    label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return label


def _folder() -> str:
    return str(QSettings().value(FOLDER_KEY, "") or os.path.expanduser("~"))


def _remember(path: str) -> None:
    if path:
        QSettings().setValue(FOLDER_KEY, os.path.dirname(path))


def open_file(parent, title: str, filters: str) -> str:
    path, _ = QFileDialog.getOpenFileName(parent, title, _folder(), filters)
    _remember(path)
    return path


def save_file(parent, title: str, original: str, filters: Sequence[str],
              suffix: str = "_tidy") -> str:
    """A new file's path: the original's folder, its name with `suffix`. The
    original itself is refused (a note says why)."""
    base, ext = os.path.splitext(original) if original else (os.path.join(_folder(), "data"),
                                                            ".csv")
    pick = next((f for f in filters if f"*{ext.lower()}" in f), filters[0])
    path, chosen = QFileDialog.getSaveFileName(parent, title, base + suffix + ext,
                                               ";;".join(filters), pick)
    if not path:
        return ""
    if not os.path.splitext(path)[1]:
        import re
        m = re.search(r"\*(\.[A-Za-z0-9]+)", chosen or pick)
        path += m.group(1) if m else ext
    _remember(path)
    return path


def same_file(a: str, b: str) -> bool:
    return bool(a and b) and os.path.abspath(a) == os.path.abspath(b)


def say(widget: QWidget, text: str, ms: int = 5000) -> None:
    """A message in the window's status bar."""
    win = widget.window()
    try:
        win.statusBar().showMessage(text, ms)
    except Exception:                          # noqa: BLE001 - no status bar
        pass


def ask_discard(parent, what: str) -> bool:
    """True to go on and lose the changes not saved."""
    from esdtools.ui.widgets import ask
    return ask(parent, "Changes not saved",
               f"The changes to {what} haven't been saved as a new file.",
               [("Keep working", "keep", "Ghost"), None,
                ("Discard the changes", "discard", "Danger")], default="keep") == "discard"


def danger(btn):
    """Red: Delete, Reset, Cancel, Close (Plot Studio's rule)."""
    return C.danger_style(btn)


def fixed(widget: QWidget, width: Optional[int] = None) -> QWidget:
    if width:
        widget.setFixedWidth(width)
    widget.setSizePolicy(QSizePolicy.Fixed, widget.sizePolicy().verticalPolicy())
    return widget
