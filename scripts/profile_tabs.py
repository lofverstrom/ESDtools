"""
profile_tabs.py

How long a layer's tab (Plot page) takes to build and to show, on this
computer, off screen with the real Qt:

    python scripts/profile_tabs.py

For each kind of layer (filled, gridded, contour, vectors): the time to
build the tab, which of its cards (_build_...) take it, how much of it is
spent setting style sheets, and the first show (Qt lays the tab out and
works out every widget's style then). Each is done a few times and the
quickest kept. Nothing is changed or sent anywhere; the settings used are
a scratch copy (.gui_smoke), never yours.

Borrowed: time.perf_counter around each step (PEP 418).
"""
from __future__ import annotations

import collections
import os
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

KINDS = ("filled", "gridded", "contour", "vector")
REPEATS = 3


def main() -> int:
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication, QTabWidget, QWidget
    QSettings.setDefaultFormat(QSettings.IniFormat)
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope,
                      os.path.join(ROOT, ".gui_smoke"))       # (never the user's settings)
    app = QApplication(sys.argv[:1])
    from esdtools.app import window as W
    from esdtools.ui.shell import prepare_application
    W.apply_button_look()
    prepare_application(app)
    from esdtools.core import data_model as dm
    from esdtools.tools.plotter import layer_panel as lp

    parts = collections.Counter()
    sheets = [0.0, 0]
    where = ["(the tab itself)"]

    real_sheet = QWidget.setStyleSheet

    def timed_sheet(self, text):
        t = time.perf_counter()
        real_sheet(self, text)
        sheets[0] += time.perf_counter() - t
        sheets[1] += 1
    QWidget.setStyleSheet = timed_sheet

    P = lp.LayerPanel
    for name in [n for n in dir(P) if n.startswith("_build_")]:
        f = getattr(P, name)

        def wrapped(self, *a, _f=f, _n=name, **k):
            outer, where[0] = where[0], _n
            t = time.perf_counter()
            try:
                return _f(self, *a, **k)
            finally:
                parts[_n] += time.perf_counter() - t
                where[0] = outer
        setattr(P, name, wrapped)

    host = QTabWidget()
    host.resize(420, 900)
    host.show()
    app.processEvents()
    print(f"Qt {__import__('PySide6').__version__}, Python {sys.version.split()[0]}, "
          f"{sys.platform}\n")
    for kind in KINDS:
        best = None
        for _ in range(REPEATS):
            parts.clear()
            sheets[:] = [0.0, 0]
            layer = dm.LayerSpec(name="T", variable="tas", plot_type=kind,
                                 v_variable="v" if kind == "vector" else "")
            t = time.perf_counter()
            panel = P(layer, "T", data=None)
            built = time.perf_counter() - t
            t = time.perf_counter()
            host.addTab(panel, kind)
            host.setCurrentWidget(panel)
            app.processEvents()
            shown = time.perf_counter() - t
            n = len(panel.findChildren(QWidget))
            row = (built + shown, built, shown, sheets[0], sheets[1], n, dict(parts))
            if best is None or row[0] < best[0]:
                best = row
            host.removeTab(host.indexOf(panel))
            panel.deleteLater()
            app.processEvents()
        total, built, shown, s_time, s_n, n, by = best
        print(f"{kind:8s} {total * 1000:6.0f} ms in all: built {built * 1000:5.0f} ms, "
              f"first shown {shown * 1000:5.0f} ms; {n} widgets; "
              f"{s_n} style sheets set, {s_time * 1000:.0f} ms")
        for name, sec in sorted(by.items(), key=lambda kv: -kv[1])[:8]:
            print(f"           {name:28s} {sec * 1000:6.1f} ms")
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
