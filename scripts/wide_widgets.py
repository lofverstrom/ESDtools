"""
wide_widgets.py

What makes a settings tab wider than its column (its right part cut off),
found off screen with the real Qt:

    python scripts/wide_widgets.py my_plot.pstudio

Opens the plot as Plot Studio does (Load), then for each tab of the deck
(Map, Overlays, the layers) says whether its contents fit the column, and
if not, the widest rows: the widgets whose smallest width is more than the
column has. Nothing is changed or sent anywhere; the settings used are a
scratch copy (.gui_smoke), never yours.
"""
from __future__ import annotations

import os
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def wait(app, seconds: float) -> None:
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def need(w) -> int:
    """The smallest width `w` can take."""
    hint = w.minimumSizeHint().width()
    return max(int(w.minimumWidth()), int(hint) if hint > 0 else 0)


def main(argv) -> int:
    if not argv:
        print(__doc__)
        return 1
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication, QScrollArea, QWidget
    QSettings.setDefaultFormat(QSettings.IniFormat)
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope,
                      os.path.join(ROOT, ".gui_smoke"))
    app = QApplication(sys.argv[:1])
    from esdtools.app import window as W
    from esdtools.core import cli
    from esdtools.ui.shell import prepare_application
    W.apply_button_look()
    prepare_application(app)
    win = W.MainWindow(cli.parse([argv[0]]))
    win.resize(1500, 1000)
    win.show()
    wait(app, 8.0)
    page = win.plot_page
    tabs = page.tabs
    for k in range(tabs.count()):
        tabs.setCurrentIndex(k)
        wait(app, 0.5)
        tab = tabs.widget(k)
        name = tabs.tabText(k)
        scrolls = tab.findChildren(QScrollArea) or []
        scroll = scrolls[0] if scrolls else None
        if scroll is None or scroll.widget() is None:
            print(f"{name}: (no scrolled column)")
            continue
        room = scroll.viewport().width()
        inner = scroll.widget()
        wide = need(inner)
        print(f"{name}: column {room} px, contents need {wide} px"
              + ("  - fits" if wide <= room else "  - TOO WIDE"))
        if wide > room:
            rows = []
            for w in inner.findChildren(QWidget):
                if not w.isVisibleTo(inner):
                    continue
                n = need(w)
                if n > room - 20:
                    rows.append((n, type(w).__name__, w.objectName(),
                                 (getattr(w, "text", lambda: "")() or "")[:40]))
            # The deepest ones say most: the smallest widgets that are too wide.
            for n, kind, obj, text in sorted(rows)[:12]:
                print(f"    {n:5d} px  {kind} {obj} {text!r}")
    win.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
