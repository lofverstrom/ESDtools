"""The exported scripts' time selections (export/time_code.py) with the real
xarray: .dt.season, .dt.month, .dt.year, .dt.days_in_month and groupby, on a
standard calendar and on a model's 365-day (noleap, cftime) one, read from
a netCDF file the way a student's script reads it. Each script is run as it
is written and must give the app's values."""
from __future__ import annotations

import numpy as np
import pytest

xr = pytest.importorskip("xarray")
pytest.importorskip("netCDF4")

CASES = [
    {"time_mean": "all"},
    {"time_mean": "range", "time_mean_start": 12, "time_mean_stop": 35},
    {"time_mean": "months", "time_mean_months": [12, 1, 2]},
    {"time_mean": "months", "time_mean_months": [11, 12, 1, 2, 3]},
    {"time_mean": "months", "time_mean_months": [6, 7, 8], "time_mean_start": 24},
    {"time_mean": "monthly", "time_mean_months": list(range(1, 13))},
    {"time_mean": "yearly", "time_mean_months": [12, 1, 2]},
    {"time_mean": "yearly", "time_mean_months": [11, 12, 1, 2, 3]},
    {"anomaly": "monthly"},
    {"anomaly": "seasonal"},
    {"anomaly": "time", "anom_start": 12, "anom_stop": 47},
    {"rank": True},
    {"time_mean": "yearly", "time_mean_months": [12, 1, 2], "rank": True},
    {"time_mean": "yearly", "time_mean_months": [6, 7, 8], "rank": True,
     "time_weights": "equal"},
]


def _write(path, calendar: str):
    years = 5
    if calendar == "noleap":
        cftime = pytest.importorskip("cftime")
        t = [cftime.DatetimeNoLeap(2000 + y, m, 15) for y in range(years) for m in range(1, 13)]
    else:
        t = np.array([f"{2000 + y}-{m:02d}-15" for y in range(years) for m in range(1, 13)],
                     dtype="datetime64[ns]")
    rng = np.random.default_rng(3)
    lat, lon = np.array([-30.0, 0.0, 30.0]), np.array([0.0, 120.0, 240.0])
    vals = 280.0 + rng.normal(0, 3, (years * 12, 3, 3))
    vals[7, 1, 1] = np.nan                       # a missing value or two
    ds = xr.Dataset({"tas": (("time", "lat", "lon"), vals, {"units": "K"})},
                    coords={"time": t, "lat": ("lat", lat, {"units": "degrees_north"}),
                            "lon": ("lon", lon, {"units": "degrees_east"})})
    ds.to_netcdf(path)


@pytest.mark.parametrize("calendar", ["standard", "noleap"])
def test_scripts_give_the_apps_values(tmp_path, calendar):
    from esdtools.core import data_model as dm
    from esdtools.export import export_code
    from esdtools.render import map_render as mr
    path = str(tmp_path / f"{calendar}.nc")
    _write(path, calendar)
    store = dm.DatasetStore()
    store.open(path)
    listed = []
    for proc in CASES:
        layer = dm.LayerSpec(name="T", path=path, variable="tas", time_index=38,
                             processing=dict(proc))
        (d,), problems = mr.prepare_layers([layer], store)
        assert not problems, (proc, problems)
        text = "\n".join(export_code.layer_loader(1, layer, store, set()))
        ns = {"np": np, "xr": xr}
        exec(text, ns)
        _lon, _lat, z = ns["load_layer_1"]()
        assert np.allclose(z, d.z, equal_nan=True, atol=1e-5), (proc, text)
        if "# the steps, by position" in text or "def year_field" in text:
            listed.append(proc)
    assert listed == [], listed
