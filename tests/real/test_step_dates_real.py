"""Each step's date from the real xarray's .dt accessor (core/step_dates.py)
on a model's calendars (365-day, 360-day: cftime), read from netCDF: the
months, seasons, days in each month, and the year-by-year seasons built
from them (slicing.season_blocks)."""
from __future__ import annotations

import numpy as np
import pytest

xr = pytest.importorskip("xarray")
cftime = pytest.importorskip("cftime")
pytest.importorskip("netCDF4")


@pytest.mark.parametrize("calendar,cls,feb", [("noleap", "DatetimeNoLeap", 28),
                                              ("360_day", "Datetime360Day", 30)])
def test_model_calendars(tmp_path, calendar, cls, feb):
    from esdtools.core import data_model as dm
    from esdtools.core import slicing
    from esdtools.core.step_dates import step_dates
    make = getattr(cftime, cls)
    t = [make(2000 + y, m, 15) for y in range(3) for m in range(1, 13)]
    ds = xr.Dataset({"tas": (("time", "lat", "lon"), np.zeros((36, 2, 2)))},
                    coords={"time": t, "lat": [0.0, 10.0], "lon": [0.0, 10.0]})
    path = str(tmp_path / f"{calendar}.nc")
    ds.to_netcdf(path)
    store = dm.DatasetStore()
    info = store.open(path)
    var = info.variables["tas"]
    d = step_dates(info, var)
    assert d is not None and d.months[:3].tolist() == [1, 2, 3]
    assert d.days[1] == feb and d.seasons[6] == "JJA"
    blocks, labels, left = slicing.season_blocks(
        info, var, {"time_mean_months": [12, 1, 2], "time_mean_start": 0,
                    "time_mean_stop": -1})
    assert blocks == [[11, 12, 13], [23, 24, 25]] and left == 2, (blocks, labels)
    assert labels == ["DJF 2000/01", "DJF 2001/02"]
    w, how = slicing.time_weights(info, var, [11, 12, 13], "length")
    assert "days" in how or "bounds" in how, how
