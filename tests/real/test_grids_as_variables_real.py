"""Latitude and longitude stored as data variables (CISM's Greenland input,
an ice-edge mask): lat(y1, x1), or lat(time, y1, x1) with one time, on x1
and y1 in metres. They used to be read as one more variable each, the
fields placed at x1 and y1 as if those were degrees (off the globe): nothing
drawn. Now they are the grid's coordinates and the fields are curvilinear."""
from __future__ import annotations

import os

import numpy as np
import pytest

xr = pytest.importorskip("xarray")

from esdtools.core import data_model as dm  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "..", "examples", "data")
GREENLAND = (("edge_GrIS_4km.nc", "GrIS_edge"), ("GrIS_CISM_input_4km.v3.nc", "thk"))


def _grid(ny=24, nx=16):
    j, i = np.mgrid[0:ny, 0:nx]
    lat = 59.0 + 1.0 * j + 0.05 * i
    lon = -60.0 + 2.0 * i - 0.3 * j
    y1 = (-3396000.0 + 4000.0 * np.arange(ny)).astype("f4")
    x1 = (-713000.0 + 4000.0 * np.arange(nx)).astype("f4")
    return lat, lon, y1, x1


def _edge_file(path):
    """As edge_GrIS_4km.nc: 2-D lat and lon, a scalar time, no attributes on x1, y1."""
    lat, lon, y1, x1 = _grid()
    edge = np.where((lat > 65) & (lat < 70), 1.0, np.nan)
    ds = xr.Dataset(
        {"lat": (("y1", "x1"), lat, {"standard_name": "latitude", "units": "degreeN"}),
         "lon": (("y1", "x1"), lon, {"standard_name": "longitude", "units": "degreeE"}),
         "GrIS_edge": (("y1", "x1"), edge)},
        coords={"y1": y1, "x1": x1, "time": 184.0})
    ds.to_netcdf(path)


def _cism_file(path):
    """As GrIS_CISM_input_4km.v3.nc: lat(time, y1, x1), x1 and y1 in metres."""
    lat, lon, y1, x1 = _grid()
    thk = (lat - 59.0) * 100.0
    ds = xr.Dataset(
        {"lat": (("time", "y1", "x1"), lat[None], {"standard_name": "latitude",
                                                   "units": "degreeN"}),
         "lon": (("time", "y1", "x1"), lon[None], {"standard_name": "longitude",
                                                   "units": "degreeE"}),
         "thk": (("time", "y1", "x1"), thk[None].astype("f4"), {"units": "m"})},
        coords={"time": ("time", [184.0], {"units": "days since 2000-01-01"}),
                "y1": ("y1", y1, {"axis": "Y", "units": "meter"}),
                "x1": ("x1", x1, {"axis": "X", "units": "meter"})})
    ds.to_netcdf(path)


@pytest.mark.parametrize("maker, name", [(_edge_file, "GrIS_edge"), (_cism_file, "thk")])
def test_lat_lon_variables_make_a_curvilinear_grid(tmp_path, maker, name):
    from esdtools.render import layer_data as LD
    path = str(tmp_path / "grid.nc")
    maker(path)
    store = dm.DatasetStore()
    info = store.open(path)
    assert "lat" not in info.variables and "lon" not in info.variables
    var = info.variables[name]
    assert var.plottable and var.grid == "curvilinear"
    assert (var.lat_name, var.lon_name) == ("lat", "lon")
    spec = dm.LayerSpec(path=path, variable=name)
    assert dm.layer_problems(spec, store) == []
    out, _notes = LD.prepare_layers([spec], store)
    d = out[0]
    assert 58.0 < np.nanmin(d.lat) and np.nanmax(d.lat) < 90.0
    assert -90.0 < np.nanmin(d.lon) and np.nanmax(d.lon) < 0.0
    assert d.z.shape == d.lat.shape and np.isfinite(d.z).any()


def test_degrees_on_the_dimensions_left_alone(tmp_path):
    """A regular grid with a 2-D lat as one more variable: untouched."""
    lat = np.linspace(-80, 80, 9)
    lon = np.linspace(0, 350, 12)
    ds = xr.Dataset(
        {"t": (("lat", "lon"), np.zeros((9, 12))),
         "lat2d": (("lat", "lon"), np.repeat(lat[:, None], 12, 1), {"units": "degrees_north"}),
         "lon2d": (("lat", "lon"), np.repeat(lon[None], 9, 0), {"units": "degrees_east"})},
        coords={"lat": ("lat", lat, {"units": "degrees_north"}),
                "lon": ("lon", lon, {"units": "degrees_east"})})
    out, geo = dm.geographic_coords(ds)
    assert geo == {} and "lat2d" in out.data_vars


@pytest.mark.skipif(not any(os.path.exists(os.path.join(DATA, f)) for f, _ in GREENLAND),
                    reason="no Greenland files (edge_GrIS_4km.nc, GrIS_CISM_input_4km.v3.nc) "
                           "in examples/data")
def test_the_greenland_sample_files():
    store = dm.DatasetStore()
    for f, name in GREENLAND:
        path = os.path.join(DATA, f)
        if not os.path.exists(path):
            continue
        var = store.open(path).variables[name]
        assert var.plottable and var.grid == "curvilinear", f


def test_mesh_lat_lon_variables(tmp_path):
    """As a CAM-SE cubed-sphere file (ne30pg3): PHIS(ncol), lat(ncol) and
    lon(ncol) all data variables. The field used to come without its places
    ("couldn't read PHIS ('lat')") and nothing was drawn."""
    from esdtools.render import layer_data as LD
    rng = np.random.default_rng(1)
    n = 600
    lat = np.degrees(np.arcsin(rng.uniform(-1, 1, n)))
    lon = rng.uniform(0, 360, n)
    path = str(tmp_path / "ne.nc")
    xr.Dataset({"PHIS": ("ncol", np.cos(np.radians(lat)) * 100.0, {"units": "m2/s2"}),
                "lat": ("ncol", lat, {"long_name": "latitude", "units": "degrees_north"}),
                "lon": ("ncol", lon, {"long_name": "longitude", "units": "degrees_east"})}
               ).to_netcdf(path)
    store = dm.DatasetStore()
    info = store.open(path)
    var = info.variables["PHIS"]
    assert var.plottable and var.grid == "unstructured" and list(info.variables) == ["PHIS"]
    out, problems = LD.prepare_layers([dm.LayerSpec(path=path, variable="PHIS")], store)
    assert problems == [] and out[0].z.shape == out[0].lat.shape == (n,)


@pytest.mark.skipif(not os.path.exists(os.path.join(DATA, "ne30pg3_PHIS.nc")),
                    reason="no examples/data/ne30pg3_PHIS.nc")
def test_the_cubed_sphere_sample_file():
    from esdtools.render import layer_data as LD
    path = os.path.join(DATA, "ne30pg3_PHIS.nc")
    store = dm.DatasetStore()
    store.open(path)                           # (prepare_layers reads open files only)
    out, problems = LD.prepare_layers([dm.LayerSpec(path=path, variable="PHIS")], store)
    assert problems == [] and out[0].z.size == 48600


def test_filter_from_another_layer(tmp_path):
    """Pre-process › Mask › Filter from a layer, on a curvilinear grid: thk
    kept where layer 1 (mask_topg, keep 1 to 3) keeps its data."""
    from esdtools.render import layer_data as LD
    lat, lon, y1, x1 = _grid()
    mask = (np.arange(lat.size) % 5).reshape(lat.shape).astype(float)
    path = str(tmp_path / "m.nc")
    xr.Dataset({"lat": (("y1", "x1"), lat, {"units": "degreeN"}),
                "lon": (("y1", "x1"), lon, {"units": "degreeE"}),
                "mask_topg": (("y1", "x1"), mask),
                "thk": (("y1", "x1"), np.full(lat.shape, 500.0), {"units": "m"})},
               coords={"y1": y1, "x1": x1}).to_netcdf(path)
    store = dm.DatasetStore()
    store.open(path)
    a = dm.LayerSpec(name="Layer 1", path=path, variable="mask_topg",
                     processing={"mask_below": 1.0, "mask_above": 3.0})
    b = dm.LayerSpec(name="Layer 2", path=path, variable="thk")
    b.processing = {"mask_layer": a.uid}
    out, problems = LD.prepare_layers([a, b], store)
    assert problems == []
    assert np.array_equal(np.isfinite(out[1].z), (mask >= 1) & (mask <= 3))


def test_netcdf_files_open_without_the_plugin_search(tmp_path, monkeypatch):
    """A netCDF file is opened with its reader named (data_model.quick_engine),
    so xarray doesn't import every backend plug-in installed to guess one."""
    import xarray.backends.plugins as plugins

    def search():
        raise AssertionError("xarray searched its backend plug-ins")

    path = str(tmp_path / "q.nc")
    _edge_file(path)
    assert dm.quick_engine(path) is not None
    monkeypatch.setattr(plugins, "list_engines", search)
    info = dm.DatasetStore().open(path)
    assert info.variables["GrIS_edge"].plottable
