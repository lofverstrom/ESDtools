"""What every headless check starts with: Qt replaced by fake_pyside6, the
package on the path, matplotlib drawing off screen. `import common` first.

With ESDTOOLS_REAL_QT=1 (run_all.py --real-qt): the real Qt instead, off
screen, with the app's look and a scratch copy of the settings, so the same
checks catch where the stand-in and Qt differ. F is then empty (a check that
reaches into the stand-in itself can't run so).

    src(*parts)    a source file's text (src("tools", "plotter", "layer_panel.py"))
    checks(...)    run check functions in order, printing "ok <name>" for each
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
SRC = os.path.join(ROOT, "src")
sys.path.insert(0, HERE)
REAL_QT = os.environ.get("ESDTOOLS_REAL_QT") == "1"
if REAL_QT:
    import tempfile
    import types

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    QSettings.setDefaultFormat(QSettings.IniFormat)
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope,
                      tempfile.mkdtemp(prefix="esdtools-real-qt-"))   # (never the user's)
    APP = QApplication.instance() or QApplication([sys.argv[0]])
    F = types.SimpleNamespace()
else:
    import fake_pyside6 as F  # noqa: E402

    F.install()
sys.path.insert(0, SRC)
sys.path.insert(0, os.path.join(ROOT, "tests"))   # (test_slicing's stand-in data, fake_xr)
os.chdir(ROOT)
import matplotlib  # noqa: E402

matplotlib.use("Agg")
if REAL_QT:
    from esdtools.ui.shell import prepare_application  # noqa: E402
    from PySide6.QtCore import Qt as _Qt  # noqa: E402
    from PySide6.QtWidgets import QWidget as _QWidget  # noqa: E402

    prepare_application(APP)
    _shown = _QWidget.isVisible

    def _would_show(self) -> bool:
        """isVisible(), for a widget whose window the checks never show: what
        it would be once its window is (not hidden itself, nor a parent),
        as the stand-in answers. A window shown then closed: not visible."""
        if _shown(self):
            return True
        win = self.window()
        if win is self or win.testAttribute(_Qt.WA_WState_ExplicitShowHide):
            return False
        return self.isVisibleTo(win)
    _QWidget.isVisible = _would_show
else:
    # The stand-in Qt can't say which widget has the focus: none has.
    F.QWidget.hasFocus = lambda self: False

from esdtools.core import map_bridge as _mb  # noqa: E402

_mb.available = lambda: (True, "")


def src(*parts) -> str:
    with open(os.path.join(SRC, "esdtools", *parts), encoding="utf-8") as fh:
        return fh.read()


def colormap_modes_source() -> str:
    """Colormap Studio's mode panels' source, every mode_*.py (once modes.py)."""
    folder = os.path.join(SRC, "esdtools", "tools", "colormap_studio")
    out = []
    for name in sorted(os.listdir(folder)):
        if name.startswith("mode_") and name.endswith(".py"):
            with open(os.path.join(folder, name), encoding="utf-8") as fh:
                out.append(fh.read())
    return "\n".join(out)


def page_source(prefix: str, folder: str = "app") -> str:
    """A page's source with its parts: every <prefix>_*.py in src/esdtools/
    <folder> ("preprocess": preprocess_page.py, preprocess_mask.py ...;
    "plot", "tools/plotter": plot_page.py, plot_time.py ...)."""
    folder = os.path.join(SRC, "esdtools", *folder.split("/"))
    out = []
    for name in sorted(os.listdir(folder)):
        if name.startswith(prefix + "_") and name.endswith(".py"):
            with open(os.path.join(folder, name), encoding="utf-8") as fh:
                out.append(fh.read())
    return "\n".join(out)


def checks(*fns, name: str = "") -> None:
    """Run each check in turn ("ok <name>" after each), then "<NAME> OK"."""
    for fn in fns:
        fn()
        print("ok", fn.__name__.replace("check_", "").replace("_", " "), flush=True)
    print(f"{name.upper()} OK", flush=True)
    os._exit(0)                     # (no Qt teardown in the stand-in)
