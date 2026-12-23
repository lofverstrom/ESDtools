"""Pre-process: Averages By month (a monthly climatology) and the anomaly
from the monthly climatology, on the page (headless) and on the time bar."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fake_pyside6 as F; F.install()  # noqa: E702,E401
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
os.chdir(ROOT)
import test_slicing as TS  # noqa: E402
from esdtools.app import preprocess_page  # noqa: E402
from esdtools.core import data_model as dm  # noqa: E402
from esdtools.core import preprocess as P  # noqa: E402
from esdtools.core import timeline  # noqa: E402

store = TS._Store(TS._years3())
layer = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=14)
page = preprocess_page.PreprocessPage(store)
page.set_layers([layer], 0)

# Averages: By month, all 12 months.
page._on_tmean("monthly")
assert layer.processing["time_mean"] == "monthly"
assert page.tmean_months.months() == list(range(1, 13)), "By month starts with every month"
assert page.tmean_months.isVisible() and page.tmean_range.isVisible()
assert page.tmean_from.text() == "Years from"
(t,) = timeline.layer_times([layer], store)
assert t.count == 12 and t.labels[t.index] == "March", (t.count, t.labels, t.index)
# DJF from the season button
page.tmean_months.set_months([12, 1, 2], notify=True)
assert sorted(P.settings(layer.processing)["time_mean_months"]) == [1, 2, 12]
(t,) = timeline.layer_times([layer], store)
assert t.labels == ["December", "January", "February"]
page._on_tmean("none")

# Anomaly from the monthly climatology, DJF steps only.
page._put("anomaly", "monthly")
assert page.anom_box.isVisible()
assert "March in 3 years, 2000–2002" in page.anom_note.text(), page.anom_note.text()
page.anom_months.set_months([12, 1, 2], notify=True)
assert sorted(layer.processing["anom_months"]) == [1, 2, 12]
(t,) = timeline.layer_times([layer], store)
assert t.count == 9 and "9 steps" in page.anom_note.text()
page._sync()
assert page.anom_months.months() == [1, 2, 12]
print("MONTHLY OK")
