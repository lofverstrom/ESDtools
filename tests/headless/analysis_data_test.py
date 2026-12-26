"""Climate Analysis's Data page: the dimension filter, a name typed in, several
variables (Select all usable), All steps / Range, Sync time by date, units on
the fly; and time bounds (time_bnds) for the time axis, in the data model."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_pyside6 as F; F.install()  # noqa: E702,E401
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
os.chdir(ROOT)

from esdtools.core import data_model as dm  # noqa: E402


class Var:
    def __init__(self, dims, values, attrs=None):
        self.dims = tuple(dims)
        self.values = np.asarray(values)
        self.attrs = dict(attrs or {})
        self.ndim = self.values.ndim
        self.dtype = self.values.dtype
        self.sizes = dict(zip(self.dims, self.values.shape, strict=True))


class DS:
    def __init__(self, variables):
        self.variables = variables
        self.sizes = {}
        for v in variables.values():
            self.sizes.update(v.sizes)
        self.dims = self.sizes
        self.data_vars = [k for k in variables if k not in self.sizes]

    def __getitem__(self, name):
        return self.variables[name]


def month_starts(first_year, n):
    months = np.arange(n + 1)
    return np.array([np.datetime64(f"{first_year + m // 12}-{m % 12 + 1:02d}-01") for m in months],
                    dtype="datetime64[ns]")


def dataset(first_year, n):
    edges = month_starts(first_year, n)
    bnds = np.stack([edges[:-1], edges[1:]], axis=1)
    return DS({
        "time": Var(["time"], edges[1:], {"bounds": "time_bnds"}),   # stamped at the end
        "time_bnds": Var(["time", "nv"], bnds),
        "lat": Var(["lat"], [0.0, 10.0]), "lon": Var(["lon"], [0.0, 10.0]),
        "plev": Var(["plev"], [85000.0, 50000.0]),
        "tas": Var(["time", "lat", "lon"], np.zeros((n, 2, 2))),
        "pr": Var(["time", "lat", "lon"], np.zeros((n, 2, 2))),
        "ua": Var(["time", "plev", "lat", "lon"], np.zeros((n, 2, 2, 2))),
    })


def info_for(path, first_year, n):
    ds = dataset(first_year, n)
    common = dict(y_dim="lat", x_dim="lon", lat_name="lat", lon_name="lon", plottable=True)
    info = dm.DatasetInfo(path=path, dataset=ds, format="NetCDF", variables={
        "tas": dm.VarInfo("tas", "Near-surface air temperature", "K", dims=("time", "lat", "lon"),
                          shape=(n, 2, 2), time_dim="time", **common),
        "pr": dm.VarInfo("pr", "Precipitation", "kg m-2 s-1", dims=("time", "lat", "lon"),
                         shape=(n, 2, 2), time_dim="time", **common),
        "ua": dm.VarInfo("ua", "Eastward wind", "m s-1", dims=("time", "plev", "lat", "lon"),
                         shape=(n, 2, 2, 2), time_dim="time", level_dim="plev", **common),
        "time_bnds": dm.VarInfo("time_bnds", dims=("time", "nv"), shape=(n, 2),
                                time_dim="time", reason="no latitude/longitude"),
    })
    info.raw_dataset = ds
    info.time_bounds = {"time": "time_bnds"}      # as DatasetStore.open finds them
    return info


# -- time bounds in the data model ----------------------------------------------------
ds = dataset(2000, 3)
assert dm.find_time_bounds(ds, "time") == "time_bnds"
assert dm.looks_like_time_bounds("time_bounds") and dm.looks_like_time_bounds("TIME_BNDS")
assert not dm.looks_like_time_bounds("lat_bnds")
mid = dm.bounds_midpoints(ds["time_bnds"].values)
assert str(mid[0])[:10] == "2000-01-16", mid           # the middle of January
assert list(dm.bounds_midpoints(np.array([[0.0, 31.0], [31.0, 59.0]]))) == [15.5, 45.0]
print("time bounds: OK")

# -- the Data page ------------------------------------------------------------------------
from esdtools.tools.analysis import app as A  # noqa: E402
w = A.ClimateAnalysis()
w.show_tool("data")
data = w.data_page
store = w.session.store
store._open["/data/a.nc"] = info_for("/data/a.nc", 2000, 24)    # 2000-2001, monthly
store._open["/data/b.nc"] = info_for("/data/b.nc", 2001, 24)    # 2001-2002
a = data.editors[0]
a.load_file("/data/a.nc")
assert a.bounds_row.isVisible(), "the time_bnds switch shows for a file that has them"
assert "time_bnds" in a.bounds_row.label.text()

# Dimension filter: All, 3D (2), 4D (1).
texts = {k: b.text() for k, b in a.dim_filter._buttons.items()}
assert texts["3-D"] == "3-D (2)".replace("-D", "D") or "3D (2)" in texts.values(), texts
a._on_dim_filter("4-D")
assert [v.name for v in a._shown_variables()] == ["ua"]

# Typing a name: found even when filtered out, in any case; an unknown name says so.
assert a.select_by_name("PR") and a.item.variable == "pr"
assert a.dim_filter.value() == "all"
assert not a.select_by_name("nope") and "No variable" in a.var_hint.text()
assert not a.select_by_name("time_bnds"), "bounds aren't data"

# Several variables: Select all usable leaves the bounds out.
a.var_mode.set_value("several")
a._on_var_mode("several")
a.select_all()
assert a.item.names() == ["pr", "tas", "ua"] or sorted(a.item.names()) == ["pr", "tas", "ua"], \
    a.item.names()
a.select_by_name("tas")                       # already in: stays once
assert sorted(a.item.names()) == ["pr", "tas", "ua"]
a.select_none()
assert a.item.names() == []
a.set_picked(["tas", "ua"])
assert a.item.variable == "tas" and "2 variables" in w.session.describe(a.item)
a._on_var_mode("one")
assert a.item.variable == "tas" and a.item.variables == []

# Units on the fly: K -> °C.
units = [a.units_to.itemData(i) for i in range(a.units_to.count())]
assert units[:2] == ["", "degC"], units
a.units_to.setCurrentIndex(1)
a._on_units_to(1)
assert a.item.unit_to == "degC"
scale, offset, label = w.session.unit_change(a.item, store._open["/data/a.nc"].variables["tas"])
assert (scale, offset, label) == (1.0, -273.15, "°C"), (scale, offset, label)

# Time: all steps, or a range; Sync time lines the other dataset up by date.
assert a.item.time_mode == "all" and not a.range_row.isVisible()
b = data.add_dataset("/data/b.nc", "tas")
assert b.item.variable == "tas" and b.item.time_mode == "all"
a.time_mode.set_value("range")
a._on_time_mode("range")
assert a.range_row.isVisible()
a.start_combo.setCurrentIndex(12)               # 2001-01 .. 2001-06 (stamps at month ends)
a.stop_combo.setCurrentIndex(17)
a._on_span(0)
assert (a.item.time_start, a.item.time_stop) == (12, 17)
assert b.item.time_mode == "range" and (b.item.time_start, b.item.time_stop) == (0, 5), \
    (b.item.time_start, b.item.time_stop)
b.sync.setChecked(False)
a.stop_combo.setCurrentIndex(20)
a._on_span(0)
assert b.item.time_stop == 5, "not synced any more"
b.sync.setChecked(True)                          # joins: takes the group's range
assert (b.item.time_start, b.item.time_stop) == (0, 8), (b.item.time_start, b.item.time_stop)

# Plot Studio's Load Data page has the same switch.
from esdtools.app.load_page import LayerEditor  # noqa: E402
ed = LayerEditor(dm.LayerSpec(path="/data/a.nc", variable="tas"), store)
assert ed.bounds_row.isVisible() and ed.bounds_row.switch.isChecked() is False
seen = []
ed.timeAxisChanged.connect(seen.append)
info = store._open["/data/a.nc"]
info.set_time_from_bounds = lambda on: setattr(info, "time_from_bounds", on) or on
ed.bounds_row.switch.setChecked(True)
assert seen == ["/data/a.nc"] and info.time_from_bounds
print("ANALYSIS DATA OK")
os._exit(0)
