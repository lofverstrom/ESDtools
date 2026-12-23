"""Pre-process › Coordinates & dimensions › Draw against: a variable on a
staggered grid (CESM's ocean: T points TLAT/TLONG, U points ULAT/ULONG)
drawn against the file's other pair of coordinates, and back to its own."""
import os
import tempfile
import types

import numpy as np
import pytest

from esdtools.core import data_model as dm
from esdtools.core.steps import coords as CS


class _Var:
    def __init__(self, dims, **attrs):
        self.dims, self.ndim, self.attrs = dims, len(dims), attrs


class _DS:
    """A stand-in dataset: the variables' dims and attributes, its coords."""

    def __init__(self, coords=()):
        g = ("nlat", "nlon")
        self.variables = {"TEMP": _Var(g, units="degC"), "UVEL": _Var(g),
                          "TLAT": _Var(g, units="degrees_north"),
                          "TLONG": _Var(g, units="degrees_east"),
                          "ULAT": _Var(g, units="degrees_north"),
                          "ULONG": _Var(g, units="degrees_east"),
                          "z_t": _Var(("z_t",), units="cm")}
        self.coords = set(coords)

    def set_coords(self, names):
        return _DS(self.coords | set(names))


def test_the_choice_without_a_file():
    var = dm.VarInfo(name="TEMP", lat_name="TLAT", lon_name="TLONG", grid="curvilinear",
                     y_dim="nlat", x_dim="nlon")
    info = types.SimpleNamespace(dataset=_DS({"TLAT", "TLONG"}), variables={"TEMP": var},
                                 path="pop.nc")
    assert CS.coordinate_pairs(info, var) == [("TLAT", "TLONG"), ("ULAT", "ULONG")]
    spec = dm.LayerSpec(name="T", path="pop.nc", variable="TEMP",
                        processing={CS.COORDS_LAT: "ULAT", CS.COORDS_LON: "ULONG"})
    assert CS.match_coords(spec, info)
    assert (var.lat_name, var.lon_name) == ("ULAT", "ULONG")
    assert {"ULAT", "ULONG"} <= info.dataset.coords, "carried by the variable when read"
    assert CS.coordinate_pairs(info, var)[0] == ("TLAT", "TLONG"), "its own still first"
    spec.processing = {CS.COORDS_LAT: "", CS.COORDS_LON: ""}
    assert CS.match_coords(spec, info) and var.lat_name == "TLAT"
    spec.processing = {CS.COORDS_LAT: "XLAT", CS.COORDS_LON: "XLON"}
    assert not CS.match_coords(spec, info) and var.lat_name == "TLAT"


def _pop_file():
    xr = pytest.importorskip("xarray")
    ny, nx = 6, 8
    j, i = np.meshgrid(np.arange(ny), np.arange(nx), indexing="ij")
    tlat, tlon = -60.0 + 20 * j, 10.0 + 40 * i
    ds = xr.Dataset(
        {"TEMP": (("nlat", "nlon"), np.ones((ny, nx)), {"coordinates": "TLONG TLAT",
                                                       "units": "degC"}),
         "UVEL": (("nlat", "nlon"), np.ones((ny, nx)), {"coordinates": "ULONG ULAT"}),
         "TLAT": (("nlat", "nlon"), tlat, {"units": "degrees_north"}),
         "TLONG": (("nlat", "nlon"), tlon, {"units": "degrees_east"}),
         "ULAT": (("nlat", "nlon"), tlat + 10, {"units": "degrees_north"}),
         "ULONG": (("nlat", "nlon"), tlon + 20, {"units": "degrees_east"})})
    path = os.path.join(tempfile.mkdtemp(), "pop.nc")
    ds.to_netcdf(path)
    return path


def test_pairs_found_its_own_first():
    path = _pop_file()
    store = dm.DatasetStore()
    info = store.open(path)
    var = info.variables["TEMP"]
    assert (var.lat_name, var.lon_name) == ("TLAT", "TLONG") and var.grid == "curvilinear"
    assert CS.coordinate_pairs(info, var) == [("TLAT", "TLONG"), ("ULAT", "ULONG")]
    assert CS._pair_name("nav_lat") == ["nav_lon", "nav_long"]


def test_drawn_against_the_other_pair_and_back():
    from esdtools.render import map_render as mr
    path = _pop_file()
    store = dm.DatasetStore()
    info = store.open(path)
    spec = dm.LayerSpec(name="T", path=path, variable="TEMP", plot_type="filled")
    own = mr.prepare_layers([spec], store)[0][0]
    spec.processing = {CS.COORDS_LAT: "ULAT", CS.COORDS_LON: "ULONG"}
    picked = mr.prepare_layers([spec], store)[0][0]
    assert np.allclose(np.asarray(picked.lat) - np.asarray(own.lat), 10.0)
    assert info.variables["TEMP"].lat_name == "ULAT"
    spec.processing = {CS.COORDS_LAT: "", CS.COORDS_LON: ""}
    again = mr.prepare_layers([spec], store)[0][0]
    assert np.allclose(again.lat, own.lat) and info.variables["TEMP"].lat_name == "TLAT"
    # A pair that isn't in the file: as it is.
    spec.processing = {CS.COORDS_LAT: "XLAT", CS.COORDS_LON: "XLON"}
    assert not CS.match_coords(spec, info)
