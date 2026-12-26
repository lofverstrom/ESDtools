"""Pre-process: Calendar. Move a file's dates (e.g. -15 days for monthly
means stamped on the 1st of the next month); every layer of the file follows."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fake_pyside6 as F; F.install()  # noqa: E702,E401
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
os.chdir(ROOT)
import numpy as np  # noqa: E402
import test_slicing as TS  # noqa: E402
from esdtools.app import preprocess_page as pp  # noqa: E402
from esdtools.app import preprocess_common as pc  # noqa: E402, F401
from esdtools.core import data_model as dm  # noqa: E402
from esdtools.core import slicing  # noqa: E402


@TS.with_xr
def main():
    t = np.array([f"2000-{m:02d}-01" for m in range(2, 13)] + ["2001-01-01"],
                 dtype="datetime64[ns]")
    ds = TS.DS({"time": TS.DA(t, ("time",), {"axis": "T"}),
                "lat": TS.DA(np.array([0.0, 10.0]), ("lat",), {"units": "degrees_north"}),
                "lon": TS.DA(np.array([0.0, 10.0, 20.0]), ("lon",), {"units": "degrees_east"}),
                "tas": TS.DA(np.zeros((12, 2, 3)), ("time", "lat", "lon"), {"units": "K"}),
                "pr": TS.DA(np.zeros((12, 2, 3)), ("time", "lat", "lon"), {"units": "mm"})})
    store = TS._Store(ds)
    a = dm.LayerSpec(name="A", path="f.nc", variable="tas")
    b = dm.LayerSpec(name="B", path="f.nc", variable="pr")
    page = pp.PreprocessPage(store)
    page.set_layers([a, b], 0)
    assert page.shift_box.isEnabled() and page.shift_box.value() == 0
    assert "no time bounds" in page.shift_note.text(), page.shift_note.text()
    moved, changed = [], []
    page.timeAxisChanged.connect(moved.append)
    page.changed.connect(changed.append)
    assert not page.mid_month_btn.isChecked()
    page.mid_month_btn.setChecked(True)
    page.mid_month_btn.clicked[bool].emit(True)
    info = store.info
    assert page.mid_month_btn.isChecked(), "lit while the dates are moved by -15 days"
    assert info.time_shift_days == -15 and moved == ["f.nc"]
    assert a.processing["time_shift_days"] == -15 and b.processing["time_shift_days"] == -15
    assert 1 in changed, "the other layer of the file is told"
    assert page.shift_box.value() == -15
    assert "now 2000-01-17" in page.shift_note.text() and "was 2000-02-01" in page.shift_note.text()
    var = info.variables["tas"]
    assert int(slicing.step_months(info, var)[0]) == 1
    assert pc.SHIFT_TIP and "−15 days" in pc.SHIFT_TIP
    # The card's Reset: the file's dates back, for every layer.
    page._reset_group("calendar")
    assert info.time_shift_days == 0 and "time_shift_days" not in a.processing \
        and "time_shift_days" not in b.processing
    page._set_shift(-15.0)
    assert page.mid_month_btn.isChecked()
    page._set_shift(3.0)                      # another value typed in: not lit any more
    assert info.time_shift_days == 3 and page.shift_box.value() == 3
    assert not page.mid_month_btn.isChecked()
    # Clicked again while lit: the dates back.
    page._set_shift(-15.0)
    page.mid_month_btn.setChecked(False)
    page.mid_month_btn.clicked[bool].emit(False)
    assert info.time_shift_days == 0 and not page.mid_month_btn.isChecked()
    print("CALENDAR OK")


main()
