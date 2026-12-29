"""Time bounds (time_bnds) for the time axis, on a real file (needs xarray and
netCDF4 or h5netcdf): DatasetStore takes the middle of each step, and can be
switched back to the time variable."""
import os
import sys
import tempfile

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
xr = pytest.importorskip("xarray")

from esdtools.core import data_model as dm  # noqa: E402


def _write(path, calendar="standard", linked=True, bounds_units=True):
    if calendar != "standard":
        # Dates in a noleap (or 360-day) calendar need cftime: without it the
        # times stay numbers ("15.5 days since ..."), as they should.
        pytest.importorskip("cftime")
    n = 3
    edges = np.array([0.0, 31.0, 60.0, 91.0])            # days since 2000-01-01
    ds = xr.Dataset(
        {"tas": (("time", "lat", "lon"), np.zeros((n, 2, 2))),
         "time_bnds": (("time", "bnds"), np.stack([edges[:-1], edges[1:]], axis=1))},
        coords={"time": ("time", edges[1:], {"units": "days since 2000-01-01",
                                             "calendar": calendar,
                                             **({"bounds": "time_bnds"} if linked else {})}),
                "lat": [0.0, 10.0], "lon": [0.0, 10.0]})
    if bounds_units:
        ds["time_bnds"].attrs["units"] = "days since 2000-01-01"
    ds.to_netcdf(path)


@pytest.mark.parametrize("calendar", ["standard", "noleap"])
def test_time_from_bounds(calendar):
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "tas.nc")
        _write(path, calendar)
        store = dm.DatasetStore()
        info = store.open(path)
        assert info.time_bounds == {"time": "time_bnds"}
        assert info.time_from_bounds
        assert info.time_labels("time")[0].text.startswith("2000-01-16")
        info.set_time_from_bounds(False)
        assert info.time_labels("time")[0].text.startswith("2000-02-01")
        store.close_all()


def test_store_can_leave_time_alone():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "tas.nc")
        _write(path)
        info = dm.DatasetStore(time_from_bounds=False).open(path)
        assert not info.time_from_bounds and info.time_bounds
        assert info.time_labels("time")[0].text.startswith("2000-02-01")


@pytest.mark.parametrize("calendar", ["standard", "noleap"])
def test_bounds_found_by_name_without_units(calendar):
    """time_bnds that nothing links to the time variable and that has no units
    of its own: found by its name, decoded with the time variable's units, and
    listed as dates."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "tas.nc")
        _write(path, calendar, linked=False, bounds_units=False)
        info = dm.DatasetStore().open(path)
        assert info.time_bounds == {"time": "time_bnds"}
        assert info.time_from_bounds
        labels = [lab.text for lab in info.time_labels("time")]
        assert labels[0].startswith("2000-01-16"), labels
        assert labels[1].startswith("2000-02-15"), labels


def test_missing_bounds_keep_their_own_date():
    """A row of the bounds missing (a fill value, as NOAA's ERSST v5 over
    THREDDS has): that step keeps the time variable's own date, the rest
    take their bounds' middle, instead of the whole axis failing."""
    t = np.array(["2000-01-31", "2000-02-29", "2000-03-31"], dtype="datetime64[ns]")
    b = np.array([[0.0, 31.0], [31.0, 60.0], [9.96921e36, 9.96921e36]])
    ds = xr.Dataset({"time_bnds": (("time", "nbnds"), b)}, coords={"time": ("time", t)})
    ds["time"].encoding["units"] = "days since 2000-01-01"
    ds["time"].encoding["calendar"] = "standard"
    out = dm.time_axis_from_bounds(ds, "time", "time_bnds")
    got = out["time"].values
    assert str(got[0])[:10] == "2000-01-16" and str(got[2])[:10] == "2000-03-31"


def test_midpoints_of_dates_with_a_missing_bound():
    b = np.array([["2000-01-01", "2000-02-01"], ["NaT", "2000-03-01"]], dtype="datetime64[ns]")
    mid = dm.bounds_midpoints(b)
    assert str(mid[0])[:10] == "2000-01-16" and np.isnat(mid[1])


@pytest.mark.parametrize("calendar", ["standard", "noleap"])
def test_a_climatology_keeps_its_own_dates(calendar):
    """A monthly climatology made with cdo ymonmean: each month's bounds are
    the whole period averaged, so their middle is mid-period for every month.
    The time variable's own dates (January to December) are kept."""
    if calendar != "standard":
        pytest.importorskip("cftime")
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "ltm.nc")
        start = np.arange(12) * 30.0                        # days since 2000-01-01
        mid = start + 15.0 + 365.0 * 9                      # dated in the last year
        ds = xr.Dataset(
            {"tas": (("time", "lat", "lon"), np.zeros((12, 2, 2))),
             "time_bnds": (("time", "bnds"),
                           np.stack([start, start + 365.0 * 10 + 30.0], axis=1),
                           {"units": "days since 2000-01-01", "calendar": calendar})},
            coords={"time": ("time", mid, {"units": "days since 2000-01-01",
                                           "calendar": calendar, "bounds": "time_bnds"}),
                    "lat": [0.0, 10.0], "lon": [0.0, 10.0]})
        ds.to_netcdf(path)
        store = dm.DatasetStore()
        info = store.open(path)
        assert info.time_bounds == {"time": "time_bnds"}
        assert not info.time_from_bounds
        labels = [lab.text for lab in info.time_labels("time")]
        assert labels[0].startswith("2009-01"), labels
        assert labels[11].startswith("2009-12") or labels[11].startswith("2010-01"), labels
        store.close_all()
