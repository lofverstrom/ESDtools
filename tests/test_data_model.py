"""Tests for data_model (no Qt needed). Run with:  python -m pytest tests"""
from __future__ import annotations

import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from esdtools.core import data_model as dm  # noqa: E402


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------
def test_time_labels_datetime64():
    values = np.array(["1995-06-15", "1995-07-15"], dtype="datetime64[ns]")
    labels = dm.format_time_values(values)
    assert labels[0].text == "1995-06-15"
    assert labels[0].day_of_year == 166


def test_time_labels_show_clock_only_when_needed():
    values = np.array(["2000-01-01T00:00", "2000-01-01T06:00"], dtype="datetime64[ns]")
    assert [lab.text for lab in dm.format_time_values(values)] == \
        ["2000-01-01 00:00", "2000-01-01 06:00"]


def test_time_labels_undecoded_numbers():
    labels = dm.format_time_values(np.array([0.0, 31.5]), "days since 1850-01-01")
    assert labels[1].text == "31.5 days since 1850-01-01"
    assert labels[1].day_of_year is None


def test_summary_text():
    assert dm.LayerSpec(variable="tas").summary() == "tas • Filled contour"
    assert dm.LayerSpec(variable="u10", plot_type="vector").summary() == \
        "u10 • Vector (arrows)"


def test_layerspec_round_trip():
    spec = dm.LayerSpec(variable="T", level_index=3, plot_type="contour")
    assert dm.LayerSpec.from_dict(spec.to_dict()) == spec


class _Var:
    """Just enough of an xarray variable for describe_variable."""

    def __init__(self, dims, values=None, attrs=None, shape=None):
        self.dims = tuple(dims)
        self.attrs = attrs or {}
        self.values = np.asarray(values) if values is not None else np.zeros(shape)
        self.shape, self.dtype = self.values.shape, self.values.dtype
        self.ndim, self.size = len(self.dims), self.values.size
        self.coords = {}


class _Dataset:
    def __init__(self, variables):
        self.variables = variables

    def __getitem__(self, name):
        return self.variables[name]


def test_unstructured_and_dimension_groups():
    n = 400
    ds = _Dataset({
        "time": _Var(["time"], np.arange(3.0), {"axis": "T"}),
        "height": _Var(["height"], np.arange(4.0), {"axis": "Z"}),
        "clat": _Var(["ncells"], np.zeros(n), {"units": "radian", "standard_name": "latitude"}),
        "clon": _Var(["ncells"], np.zeros(n), {"units": "radian", "standard_name": "longitude"}),
        "tas": _Var(["time", "ncells"], shape=(3, n), attrs={"coordinates": "clat clon"}),
        "ua": _Var(["time", "height", "ncells"], shape=(3, 4, n)),
        "lat": _Var(["lat"], np.linspace(-80, 80, 5), {"units": "degrees_north"}),
        "lon": _Var(["lon"], np.arange(0, 360, 60.0), {"units": "degrees_east"}),
        "orog": _Var(["lat", "lon"], shape=(5, 6)),
    })
    tas = dm.describe_variable(ds, "tas")
    assert (tas.grid, tas.plottable, tas.lat_name, tas.x_dim) == ("unstructured", True, "clat",
                                                                 "ncells")
    assert tas.dim_group == "3-D"
    ua = dm.describe_variable(ds, "ua")
    assert ua.level_dim == "height" and ua.dim_group == "4-D"
    assert not dm.describe_variable(ds, "clat").plottable
    orog = dm.describe_variable(ds, "orog")
    assert orog.grid == "regular" and orog.dim_group == "2-D"
