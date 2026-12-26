"""Gridlines & labels window: "Draw on top" and "Lon. to", headless."""
import copy
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fake_pyside6 as F; F.install()  # noqa: E702,E401
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
from esdtools.ui import theme; theme.apply_theme("light")  # noqa: E402,E702
from esdtools.maps import codegen as cg  # noqa: E402
from esdtools.ui.maps import dialogs as D  # noqa: E402

content = copy.deepcopy(cg.DEFAULT_CONTENT)
content["gridlines"] = True
dlg = D.GridLabelDialog(content)
sent = []


def apply(path, value, commit):
    sent.append((path, value))
    if path == "grid":
        content["grid"] = value
    elif path == "lines.gridlines":
        content["lines"]["gridlines"] = value
    dlg.sync(content)


dlg.changed.connect(apply)
assert not dlg.top_chip.isChecked() and dlg.max_lat.value() == 90
assert not dlg.line_reset.isEnabled()
dlg._on_top(True)
assert content["grid"]["top"] is True and dlg.top_chip.isChecked()
dlg._on_max_lat(85.0)
assert cg.grid_spec(content)["max_lat"] == 85.0 and dlg.max_lat.value() == 85
assert dlg.line_reset.isEnabled() and dlg.reset_all_btn.isEnabled()
dlg._reset_line()
g = cg.grid_spec(content)
assert g["top"] is False and g["max_lat"] == 90.0 and not dlg.line_reset.isEnabled()
print("GRID OPTIONS OK")
