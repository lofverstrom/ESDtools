"""
page.py

All apps: a tile for each of the project's apps (catalog.APPS), with what it
is for in a line; a click starts it in a window of its own. Under them, the
other ways to use the project (Python, the command line):
a click shows the command and copies it.

Not a start page: every app opens on its own first page, and this one is a
button away, at the top of each app's sidebar (ui/shell.py; Colormap
Studio's own sidebar; Theme Builder's menu), or an app of its own (app.py).

    AppsPage(current="esdtools", back=callable or None, links={...})
    page.set_back_text("Back to Plot")
    page.launched           (app key, started?) after each click, for a message

`links` are footer links to pages of the app showing it: {"How to cite":
callable, ...}. The page carries its own style sheet, so it looks the same in
any app (Colormap Studio's dark one included).

Borrowed: the tiles are Climate Analysis's Home page tiles (tools/analysis/home.py).
"""
from __future__ import annotations

from typing import Callable, Dict, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton,
    QScrollArea, QVBoxLayout, QWidget,
)

from esdtools.tools.apps import catalog
from esdtools.ui import icons
from esdtools.ui import theme as T

TILE_W = 260
TILE_H = 178
#: Columns at most (fewer in a narrow window).
COLUMNS = 3
from esdtools import __version__ as _release  # noqa: E402
VERSION = _release


def page_style() -> str:
    return f"""
    QWidget#AppsPage, QWidget#AppsBody {{ background: {T.PAGE_BG}; }}
    QScrollArea#AppsScroll {{ background: {T.PAGE_BG}; border: none; }}
    QLabel {{ background: transparent; color: {T.TEXT}; }}
    QLabel#AppsTitle {{ font-size: {T.FS_TITLE + 2}px; font-weight: 700; }}
    QLabel#AppsSub, QLabel#AppsMuted {{ color: {T.TEXT_MUTED}; font-size: {T.FS}px; }}
    QLabel#AppsSection {{ font-size: {T.FS_SECTION}px; font-weight: 600; }}
    QLabel#AppsBig {{ background: {T.ACCENT_ROW}; border-radius: 12px; }}
    QFrame#AppTile {{
        background: {T.CARD_BG}; border: 1px solid {T.CARD_BORDER}; border-radius: 14px;
    }}
    QFrame#AppTile:hover {{ border: 1px solid {T.ACCENT}; background: {T.ACCENT_SOFT}; }}
    QFrame#AppTile[here="true"] {{ background: {T.ACCENT_SOFT}; }}
    QFrame#AppTile[here="true"]:hover {{ border: 1px solid {T.CARD_BORDER}; }}
    QFrame#OtherTile {{
        background: {T.ADD_BG}; border: 1px solid {T.ADD_BORDER}; border-radius: 12px;
    }}
    QFrame#OtherTile:hover {{ border: 1px solid {T.ACCENT}; }}
    QLabel#TileIcon {{ background: {T.ACCENT_ROW}; border-radius: 23px; }}
    QLabel#SmallIcon {{ background: {T.CARD_BG}; border-radius: 19px; }}
    QLabel#TileTitle {{ font-size: {T.FS + 3}px; font-weight: 600; }}
    QLabel#OtherTitle {{ font-size: {T.FS}px; font-weight: 600; }}
    QLabel#TileText {{ font-size: {T.FS_SMALL + 1}px; color: {T.TEXT_MUTED}; }}
    QLabel#TileOpen {{ font-size: {T.FS_SMALL + 1}px; color: {T.ACCENT}; font-weight: 600; }}
    QLabel#TileWhere {{ font-size: {T.FS_SMALL}px; color: {T.TEXT_FAINT}; }}
    QLabel#TileHere {{ font-size: {T.FS_SMALL - 1}px; color: {T.SUCCESS}; font-weight: 600;
                      background: {T.CARD_BG}; border-radius: 8px; padding: 3px 9px; }}
    QPushButton#AppsBack {{
        background: {T.CARD_BG}; color: {T.TEXT}; border: 1px solid {T.FIELD_BORDER};
        border-radius: 9px; padding: 7px 14px; font-size: {T.FS}px;
    }}
    QPushButton#AppsBack:hover {{ border-color: {T.ACCENT}; }}
    QPushButton#AppsExit {{
        background: {T.DANGER}; color: #FFFFFF; border: 1px solid {T.DANGER};
        border-radius: 9px; padding: 7px 16px; font-size: {T.FS}px; font-weight: 600;
    }}
    QPushButton#AppsExit:hover {{ background: #B93838; border-color: #B93838; }}
    QPushButton#AppsLink {{
        background: transparent; color: {T.ACCENT}; border: none; padding: 2px 0;
        font-size: {T.FS_SMALL + 1}px; text-align: left;
    }}
    QPushButton#AppsLink:hover {{ text-decoration: underline; }}
    """


class _Clickable(QFrame):
    """A frame that is a button: click, Enter or Space."""

    clicked = Signal()

    def __init__(self, name: str, title: str, tip: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName(name)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(title)
        if tip:
            self.setToolTip(tip)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.pos()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.clicked.emit()
            return
        super().keyPressEvent(event)


def _icon(name: str, obj: str, size: int, px: int) -> QLabel:
    label = QLabel()
    label.setObjectName(obj)
    label.setFixedSize(size, size)
    label.setAlignment(Qt.AlignCenter)
    label.setPixmap(icons.pixmap(name, T.ACCENT, px))
    return label


class AppTile(_Clickable):
    def __init__(self, app: catalog.App, here: bool, parent=None):
        #: Not open to everyone yet (catalog.available): greyed, says so, no click.
        self.unavailable = not catalog.available(app.key)
        tip = (catalog.unavailable_note(app.key) if self.unavailable else
               "" if here else f"Open {app.title} in a window of its own")
        super().__init__("AppTile", app.title, tip, parent)
        self.key = app.key
        self.here = here
        self.setProperty("here", here)
        self.setMinimumSize(TILE_W, TILE_H)
        if here:
            self.setCursor(Qt.ArrowCursor)
        col = QVBoxLayout(self)
        col.setContentsMargins(20, 18, 20, 14)
        col.setSpacing(6)
        col.addWidget(_icon(app.icon, "TileIcon", 46, 24))
        col.addSpacing(4)
        title = QLabel(app.title)
        title.setObjectName("TileTitle")
        col.addWidget(title)
        text = QLabel(app.blurb)
        text.setObjectName("TileText")
        text.setWordWrap(True)
        col.addWidget(text)
        col.addStretch()
        foot = QHBoxLayout()
        foot.setSpacing(10)
        if self.unavailable:
            badge = QLabel("Being developed: not available yet")
            badge.setObjectName("TileWhere")
            foot.addWidget(badge)
            self.setCursor(Qt.ArrowCursor)
            self.setEnabled(False)
        elif here:
            badge = QLabel("You are here")
            badge.setObjectName("TileHere")
            foot.addWidget(badge)
        else:
            go = QLabel("Open  →")
            go.setObjectName("TileOpen")
            foot.addWidget(go)
            where = QLabel("Opens in its own window")
            where.setObjectName("TileWhere")
            foot.addWidget(where)
        foot.addStretch()
        col.addLayout(foot)


class OtherTile(_Clickable):
    def __init__(self, other: catalog.Other, parent=None):
        super().__init__("OtherTile", other.title,
                         f"{other.command}\nClick to copy it. More: {other.more}", parent)
        self.other = other
        self.setMinimumHeight(72)
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 12, 16, 12)
        row.setSpacing(14)
        row.addWidget(_icon(other.icon, "SmallIcon", 38, 19))
        col = QVBoxLayout()
        col.setSpacing(2)
        title = QLabel(other.title)
        title.setObjectName("OtherTitle")
        col.addWidget(title)
        text = QLabel(other.blurb)
        text.setObjectName("TileText")
        text.setWordWrap(True)
        col.addWidget(text)
        row.addLayout(col, 1)


class AppsPage(QWidget):
    """The overview (see the module). `launched(key, ok)` after each tile."""

    launched = Signal(str, bool)

    def __init__(self, current: str = "", back: Optional[Callable[[], None]] = None,
                 links: Optional[Dict[str, Callable[[], None]]] = None,
                 launcher: Callable[[str], bool] = catalog.launch, parent=None):
        super().__init__(parent)
        self.setObjectName("AppsPage")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(page_style())
        self.current = current
        self._launcher = launcher
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setObjectName("AppsScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        body.setObjectName("AppsBody")
        col = QVBoxLayout(body)
        col.setContentsMargins(34, 26, 34, 24)
        col.setSpacing(12)

        head = QHBoxLayout()
        head.setSpacing(14)
        head.addWidget(_icon("tiles", "AppsBig", 48, 26), 0, Qt.AlignTop)
        words = QVBoxLayout()
        words.setSpacing(2)
        title = QLabel("Earth System Dynamics tools")
        title.setObjectName("AppsTitle")
        words.addWidget(title)
        sub = QLabel("Every app in the project and what it is for. Click one to open it"
                     + ("; this window stays as it is." if current else "."))
        sub.setObjectName("AppsSub")
        sub.setWordWrap(True)
        words.addWidget(sub)
        head.addLayout(words, 1)
        self.back_btn = QPushButton("←  Back")
        self.back_btn.setObjectName("AppsBack")
        self.back_btn.setCursor(Qt.PointingHandCursor)
        self.back_btn.setVisible(back is not None)
        if back is not None:
            self.back_btn.clicked.connect(back)
        head.addWidget(self.back_btn, 0, Qt.AlignTop)
        # Exit: shuts the app down (asked first when the app showing this
        # page has work that would go: its settings aren't saved).
        self.exit_btn = QPushButton("Exit")
        self.exit_btn.setObjectName("AppsExit")
        self.exit_btn.setCursor(Qt.PointingHandCursor)
        app = catalog.get(current)
        self.exit_btn.setToolTip(f"Close {app.title}" if app else "Close All apps")
        self.exit_btn.clicked.connect(self.exit_app)
        head.addWidget(self.exit_btn, 0, Qt.AlignTop)
        col.addLayout(head)

        col.addSpacing(8)
        col.addLayout(self._section("Apps", "each also runs on its own"))
        self.grid = QGridLayout()
        self.grid.setSpacing(16)
        self.tiles: List[AppTile] = []
        for app in catalog.APPS:
            tile = AppTile(app, here=app.key == current)
            if not tile.here and not tile.unavailable:
                tile.clicked.connect(lambda k=app.key: self.open_app(k))
            self.tiles.append(tile)
        col.addLayout(self.grid)

        col.addSpacing(8)
        col.addLayout(self._section("Other ways to use it", ""))
        self.other_row = QGridLayout()
        self.other_row.setSpacing(16)
        self.others: List[OtherTile] = []
        for other in catalog.OTHER:
            tile = OtherTile(other)
            tile.clicked.connect(lambda o=other: self.show_other(o))
            self.others.append(tile)
        col.addLayout(self.other_row)

        foot = QHBoxLayout()
        foot.setSpacing(18)
        version = QLabel(f"Version {VERSION}")
        version.setObjectName("AppsMuted")
        foot.addWidget(version)
        self.link_buttons: Dict[str, QPushButton] = {}
        for text, go in (links or {}).items():
            btn = QPushButton(text)
            btn.setObjectName("AppsLink")
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, f=go: f())
            foot.addWidget(btn)
            self.link_buttons[text] = btn
        foot.addStretch()
        col.addSpacing(10)
        col.addLayout(foot)
        col.addStretch()
        scroll.setWidget(body)
        outer.addWidget(scroll)
        self._columns = 0
        self._reflow(COLUMNS)

    def _section(self, title: str, note: str) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)
        head = QLabel(title)
        head.setObjectName("AppsSection")
        row.addWidget(head)
        if note:
            small = QLabel(note)
            small.setObjectName("AppsMuted")
            row.addWidget(small)
        row.addStretch()
        return row

    # -- layout --------------------------------------------------------------------
    def _reflow(self, columns: int):
        if columns == self._columns:
            return
        self._columns = columns
        for grid, tiles in ((self.grid, self.tiles), (self.other_row, self.others)):
            for tile in tiles:
                grid.removeWidget(tile)
            for i, tile in enumerate(tiles):
                grid.addWidget(tile, i // columns, i % columns)
            for c in range(COLUMNS):
                grid.setColumnStretch(c, 1 if c < columns else 0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        width = max(1, self.width() - 68)
        self._reflow(max(1, min(COLUMNS, width // (TILE_W + 16))))

    def set_back_text(self, text: str):
        self.back_btn.setText(f"←  {text}")

    # -- clicks --------------------------------------------------------------------
    def open_app(self, key: str) -> bool:
        if not catalog.available(key):
            self.launched.emit(key, False)
            return False
        ok = bool(self._launcher(key))
        self.launched.emit(key, ok)
        return ok

    def exit_app(self, ask: bool = True) -> bool:
        """Shut the app down: asked first in an app (whatever it holds that
        isn't saved goes), straight away on its own. True when it quits."""
        app = catalog.get(self.current)
        # Plot Studio asks whether to save the plot first (window.confirm_close);
        # another app, whether to exit at all.
        win = self.window() if hasattr(self, "window") else None
        asker = getattr(win, "confirm_close", None)
        if app is not None and ask:
            if callable(asker):
                if not asker():
                    return False
                win._close_confirmed = True
            elif not confirm_exit(self, app.title):
                return False
        qapp = QApplication.instance()
        if qapp is not None:
            qapp.quit()
        return True

    def show_other(self, other: catalog.Other):
        """The command, copied, and where to read more."""
        try:
            QApplication.clipboard().setText(other.command)
            copied = " (copied)"
        except Exception:                      # noqa: BLE001 - shown anyway
            copied = ""
        box = QMessageBox(self)
        box.setWindowTitle(other.title)
        box.setIcon(QMessageBox.NoIcon)
        box.setText(f"{other.blurb}\n\n{other.command}{copied}\n\nMore: {other.more}")
        box.addButton("Close", QMessageBox.AcceptRole)
        box.exec()


def confirm_exit(parent, name: str) -> bool:
    """Exit `name`? Its settings and anything not saved are lost. Cancel is
    the default (and Esc)."""
    from esdtools.ui.widgets import ask
    return ask(parent, f"Exit {name}",
               f"<b>Exit {name}?</b><br><br>Everything set up in {name} that isn't saved is "
               "lost: its layers, settings and open work. Apps opened from All apps stay open.",
               [("Exit", "exit", "Danger"), None, ("Cancel", "cancel", "Ghost")],
               default="cancel") == "exit"


def launched_text(key: str, ok: bool) -> str:
    """What to say after a tile was clicked."""
    app = catalog.get(key)
    name = app.title if app is not None else key
    return (f"Starting {name} in a window of its own…" if ok
            else f"{name} couldn't be started.")
