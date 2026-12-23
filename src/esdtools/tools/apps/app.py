"""
app.py

All apps as an app of its own, and as a window any app can open:

    python -m esdtools.tools.launch apps      (esdtools-apps, installed)
    open_window(current="colormap_studio")          a window in this app (Colormap
                                                    Studio and Theme Builder, which
                                                    have no AppShell sidebar)
    show_overview(current, parent)                  Plot Studio's All apps page when
                                                    this runs inside it, else the window
"""
from __future__ import annotations

import sys
from typing import Optional

from PySide6.QtWidgets import QMainWindow

from esdtools.tools.apps.page import AppsPage, launched_text

APP_NAME = "ESD tools: all apps"

#: The open windows (one per app that asked), kept from being collected.
_windows = {}


class AppsWindow(QMainWindow):
    def __init__(self, current: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle(APP_NAME)
        self.page = AppsPage(current=current)
        self.page.launched.connect(
            lambda key, ok: self.statusBar().showMessage(launched_text(key, ok), 6000))
        self.setCentralWidget(self.page)
        self.resize(1180, 820)


def open_window(current: str = "", parent=None) -> AppsWindow:
    """The All apps window (one per `current`), shown and raised."""
    win = _windows.get(current)
    if win is None:
        win = AppsWindow(current, parent)
        _windows[current] = win
    win.show()
    win.raise_()
    win.activateWindow()
    return win


def show_overview(current: str = "", parent=None) -> bool:
    """Inside Plot Studio: its All apps page. On its own: the window."""
    try:
        from esdtools.tools import registry
        host = registry.host()
    except Exception:                          # noqa: BLE001 - not inside Plot Studio
        host = None
    if host is not None and hasattr(host, "show_all_apps"):
        return bool(host.show_all_apps())
    open_window(current, parent)
    return True


def main(argv: Optional[list] = None) -> int:
    from PySide6.QtWidgets import QApplication

    from esdtools.ui.shell import prepare_application
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    prepare_application(app)
    open_window("")
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
