"""Pre-process > Anomaly > A field: which step of the reference goes with the
layer's timestep (a monthly climatology, another series, one field), and the
step itself subtracting it."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_pyside6 as F; F.install()  # noqa: E702,E401
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
os.chdir(ROOT)

from esdtools.core import data_model as dm  # noqa: E402
from esdtools.core import preprocess as P  # noqa: E402
from esdtools.core import reference as R  # noqa: E402


class Info:
    """Just enough of a DatasetInfo: time labels and values."""

    def __init__(self, labels):
        self.labels = [dm.TimeLabel(t) for t in labels]
        self.values = [float(np.datetime64(t[:10], "D").astype(int)) for t in labels]

    def time_labels(self, _dim):
        return self.labels

    def time_values(self, _dim):
        return self.values


months = [f"{1990 + i // 12}-{i % 12 + 1:02d}-15" for i in range(48)]
layer_info = Info(months)
var = dm.VarInfo("tas", dims=("time", "lat", "lon"), shape=(48, 2, 3), time_dim="time",
                 y_dim="lat", x_dim="lon")
clim = dm.VarInfo("tas", dims=("month", "lat", "lon"), shape=(12, 2, 3), level_dim="month",
                  y_dim="lat", x_dim="lon")
assert R.ref_time_dim(clim) == "month"
i, how = R.pick_step(layer_info, var, 18, Info([]), clim)        # 1991-07
assert i == 6 and "month 7" in how, (i, how)
series = dm.VarInfo("tas", dims=("time", "lat", "lon"), shape=(24, 2, 3), time_dim="time",
                    y_dim="lat", x_dim="lon")
other = Info([f"{1991 + i // 12}-{i % 12 + 1:02d}-16" for i in range(24)])
i, how = R.pick_step(layer_info, var, 18, other, series)         # nearest date: 1991-07-16
assert i == 6 and "1991-07-16" in how, (i, how)
i, _how = R.pick_step(layer_info, var, 18, other, series, "step")
assert i == 18
single = dm.VarInfo("tas", dims=("lat", "lon"), shape=(2, 3), y_dim="lat", x_dim="lon")
assert R.pick_step(layer_info, var, 18, Info([]), single)[0] is None
layer = dm.LayerSpec(variable="tas", time_index=18)
sel, _how = R.selection(layer, var, layer_info, Info([]), clim, "auto")
assert sel == {"month": 6}, sel

# The step: the field is subtracted, after the change of units.
z = np.full((2, 3), 300.0)
out, _units, done, problem = P.apply(z, np.arange(3.0), np.arange(2.0), "K",
                                     {"anomaly": "field"}, reference=np.full((2, 3), 290.0))
assert np.allclose(out, 10.0) and "difference" in done and not problem, (out, done, problem)
out, _u, _d, problem = P.apply(z, np.arange(3.0), np.arange(2.0), "K", {"anomaly": "field"})
assert np.allclose(out, 300.0) and "isn't available" in problem
print("REFERENCE OK")
