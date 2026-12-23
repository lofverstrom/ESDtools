"""Run by test_gui_real.py: Plot Studio's window off screen, with
`sample` loaded as two layers (tas, and u/v arrows) and the Plot page;
every page of the sidebar shown in turn. Prints GUI OK, or the errors.

    QT_QPA_PLATFORM=offscreen python tests/real/gui_smoke.py FILE"""
from __future__ import annotations

import os
import sys
import time
import traceback

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))

errors = []


def hook(kind, value, tb):
    errors.append("".join(traceback.format_exception(kind, value, tb)))


def wait(app, until, seconds):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        if until():
            return True
        time.sleep(0.05)
    return False


def _close_dialogs(app):
    """A window that waits for an answer (a message box) would hold the run
    until the time runs out: closed, and said."""
    from PySide6.QtCore import QTimer

    def check():
        w = app.activeModalWidget()
        if w is not None:
            text = getattr(w, "text", lambda: "")()
            errors.append(f"a window was left asking: {w.windowTitle()}: {text}")
            w.close()
    timer = QTimer()
    timer.timeout.connect(check)
    timer.start(1000)
    return timer


def main(sample: str) -> int:
    # Stuck anyway: every thread's stack after 13 minutes, then the end, so
    # the test says where (Python's faulthandler).
    import faulthandler
    faulthandler.dump_traceback_later(780, exit=True)
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    # The settings in a folder of their own (never the user's).
    QSettings.setDefaultFormat(QSettings.IniFormat)
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope,
                      os.environ.get("CP_SETTINGS_DIR") or os.path.join(ROOT, ".gui_smoke"))
    sys.excepthook = hook
    from esdtools.app import window as W
    from esdtools.core import cli
    from esdtools.tools import registry
    from esdtools.ui.shell import prepare_application
    app = QApplication(sys.argv[:1])
    W.apply_button_look()
    prepare_application(app)
    # Two layers, "+" between them (python main.py --help).
    request = cli.parse([sample, "-v", "tas", "+", sample, "-v", "u,v", "--plot",
                         "--projection", "Orthographic"])
    win = W.MainWindow(request)
    win.show()
    _keep = _close_dialogs(app)                          # noqa: F841 (kept while it runs)
    ok = wait(app, lambda: win.built("plot") and len(getattr(win.plot_page, "_data", [])) == 2,
              300)
    if not ok:
        errors.append("the Plot page didn't get its two layers within 300 s")
    wait(app, lambda: False, 3)                      # let it draw
    # Time series at a point: the tool on, a point picked, its window.
    try:
        page = win.plot_page
        view = page.view
        view.point_btn.setChecked(True)
        if not view.canvas.point_tool():
            errors.append("the point tool didn't switch on")
        dlg = page.show_point_series(-30.0, 10.0)
        wait(app, lambda: False, 1)
        if dlg.series is None or len(dlg.series.values) != 96:
            errors.append(f"time series at a point: {dlg.sentence.text()}")
        dlg.close()
        view.point_btn.setChecked(False)
    except Exception:                                 # noqa: BLE001 - reported
        errors.append("time series at a point:\n" + traceback.format_exc())
    shown = []
    for tool in registry.tools():
        if getattr(tool, "build", None) is None:
            continue                                  # an action (it may open a dialog)
        try:
            win.show_tool(tool.key)
            wait(app, lambda: False, 0.5)
            shown.append(tool.key)
        except Exception:                             # noqa: BLE001 - reported
            errors.append(f"{tool.key}:\n{traceback.format_exc()}")
    win.show_tool("plot")
    wait(app, lambda: False, 2)
    print("pages shown:", ", ".join(shown))
    # Closing asks about the unsaved plot ("Close Plot Studio"): answered
    # here as Close without saving (this question kept the run waiting till
    # its time ran out before).
    win._close_confirmed = True
    win.close()
    app.processEvents()
    if errors:
        print("\n\n".join(errors), file=sys.stderr)
        return 1
    print("GUI OK")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
