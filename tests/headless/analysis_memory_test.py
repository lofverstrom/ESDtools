"""Climate Analysis: nothing is kept between sessions unless "Remember settings"
is on; Reset on a page and Reset everything; and the time-step boxes that take a
step number or a date."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_pyside6 as F; F.install()  # noqa: E702,E401
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
os.chdir(ROOT)

from esdtools.tools.analysis import memory  # noqa: E402
from esdtools.tools.analysis.timesteps import find_step, normalize_date  # noqa: E402

# -- step numbers and dates ------------------------------------------------------------
labels = [f"{1990 + i // 12}-{i % 12 + 1:02d}-15" for i in range(240)]
assert find_step(labels, "19") == (18, "")
assert find_step(labels, "1996-01-15") == (72, "")
assert find_step(labels, "1996-1-15") == (72, "")
assert find_step(labels, "1996", "start")[0] == 72 and find_step(labels, "1996", "stop")[0] == 83
assert find_step(labels, "1996-01-20", "start")[0] == 73      # the next step
assert find_step(labels, "1996-01-20", "stop")[0] == 72       # the one before
assert find_step(labels, "241")[0] is None and find_step(labels, "#5")[0] == 4
assert find_step(labels, "2030")[0] is None and find_step(labels, "soon")[0] is None
assert normalize_date("1996-13-01") is None

# -- a stand-in for the settings on disk -------------------------------------------------
disk = {}


class Store:
    def value(self, key, default=None, *a):
        return disk.get(key, default)

    def setValue(self, key, value):
        disk[key] = value

    def remove(self, key):
        disk.pop(key, None)

    def allKeys(self):
        return list(disk)


memory._qs = Store
assert not memory.remembering(), "off by default"

from esdtools.tools.analysis import app as A  # noqa: E402

w = A.ClimateAnalysis()
eof = w.page("eof")
eof.options.controls["modes"].setValue(7)
w.data_page.editors[0].item.path = "/nowhere/a.nc"
memory.set_last_dir("/data")
EVENT = type("E", (), {"accept": lambda s: None, "ignore": lambda s: None})()
w.closeEvent(EVENT)
assert "pages" not in disk and "datasets" not in disk, "nothing kept while off"
memory._session.clear()                             # a new session

# Remembering: kept, and back at the next start.
settings = w.page("settings")
settings.remember.setChecked(True)
assert memory.remembering()
w2 = A.ClimateAnalysis()
w2.page("eof").options.controls["modes"].setValue(5)
w2.closeEvent(EVENT)
assert '"modes": 5' in disk["pages"], disk.get("pages")
memory._session.clear()
w3 = A.ClimateAnalysis()
assert w3.page("eof").options.values()["modes"] == 5, "restored"

# Reset on one page.
page = w3.page("eof")
page.region.edit.setText("nao")
page.region._on_typed()
w3.show_tool("eof")
assert w3.reset_btn.isVisible() and w3.home_btn.isVisible()
w3.reset_btn.clicked.emit()
assert page.options.values()["modes"] == 3 and page.region.value()[0] is None
w3.show_tool("howto")
assert not w3.reset_btn.isVisible(), "nothing to reset there"
w3.show_tool("home")
assert not w3.reset_btn.isVisible() and not w3.home_btn.isVisible()

# Data page reset: one empty dataset.
w3.data_page.add_dataset()
assert len(w3.data_page.editors) == 2
assert w3.reset_page("data", ask=False)
assert len(w3.data_page.editors) == 1 and len(w3.session.inputs) == 1

# Reset everything: every page, what's kept, and the switch.
w3.page("eof").options.controls["modes"].setValue(9)
assert not w3.reset_all(ask=True), "asks first (the stand-in says No)"
assert w3.reset_all(ask=False)
assert w3.page("eof").options.values()["modes"] == 3
assert not memory.remembering() and set(disk) <= {"remember"}
assert not w3.page("settings").remember.isChecked()
assert w3.current_tool() == "home"

# Datasets kept from last time come back (a file that's gone is reported).
missing = w3.data_page.restore([{"name": "SST", "path": "/nowhere/b.nc", "variable": "tos",
                                 "time_mode": "range", "time_start": 3, "sync_time": False}])
assert missing == ["/nowhere/b.nc"], missing
items = w3.session.inputs
assert [i.name for i in items] == ["SST"] and items[0].time_mode == "range" \
    and not items[0].sync_time
print("ANALYSIS MEMORY OK")
os._exit(0)
