"""A Section along any path (core/path_section.py): typed paths, the great
circle between the points, the field interpolated along it (regular grids,
across the date line, curvilinear grids by the nearest point), and a Section
layer drawn along it with the distance across and the corners named."""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, HERE)

import test_slicing as TS  # noqa: E402
from esdtools.core import data_model as dm  # noqa: E402
from esdtools.core import path_section as PSx  # noqa: E402


def test_typing_a_path():
    pts, why = PSx.parse_path("75W 10S; 60W 15S")
    assert pts == [[-75.0, -10.0], [-60.0, -15.0]] and not why
    assert PSx.parse_path("10S 75W; -60, -15")[0] == [[-75.0, -10.0], [-60.0, -15.0]]
    assert PSx.parse_path("120 5\n130 -5")[0] == [[120.0, 5.0], [130.0, -5.0]]
    assert "two points" in PSx.parse_path("75W 10S")[1]
    assert "beyond" in PSx.parse_path("0 95; 1 1")[1]
    assert PSx.path_text([[-75, -10], [190, 15.5]]) == "75°W 10°S; 170°W 15.5°N"


def test_great_circle_samples():
    lon, lat, dist, corners = PSx.densify([[0, 0], [90, 0], [90, 45]], 100.0)
    # A quarter of the equator on WGS84 (6378.137 km), as cartopy's Geodesic has it.
    assert abs(corners[1] - 6378.137 * np.pi / 2) < 0.01 and np.all(np.diff(dist) > 0)
    assert np.allclose(lat[: np.searchsorted(dist, corners[1])], 0.0, atol=1e-9)
    assert np.isclose(lon[-1], 90) and np.isclose(lat[-1], 45)
    assert PSx.MIN_SAMPLES <= lon.size <= PSx.MAX_SAMPLES + 3
    # Across the date line: the short way.
    lon, lat, dist, _c = PSx.densify([[170, 0], [-170, 0]], 50.0)
    assert dist[-1] < 2300 and np.all(np.abs(lon) >= 169.99)


def _field():
    lev = np.array([1000.0, 850.0, 500.0])
    lat = np.arange(-60.0, 61.0, 5.0)
    lon = np.arange(0.0, 360.0, 10.0)
    vals = (lev[:, None, None] / 10.0 + lat[None, :, None]
            + 0.0 * lon[None, None, :])[None].repeat(2, axis=0)
    vals[1] += 1000.0
    t = np.array(["2000-01-15", "2000-02-15"], dtype="datetime64[ns]")
    return TS.DS({
        "time": TS.DA(t, ("time",), {"axis": "T"}),
        "plev": TS.DA(lev * 100, ("plev",), {"units": "Pa", "positive": "down"}),
        "lat": TS.DA(lat, ("lat",), {"units": "degrees_north"}),
        "lon": TS.DA(lon, ("lon",), {"units": "degrees_east"}),
        "ta": TS.DA(vals, ("time", "plev", "lat", "lon"), {"units": "K"}),
    })


@TS.with_xr
def test_along_a_path_on_a_regular_grid():
    store = TS._Store(_field())
    info = store.info
    var = info.variables["ta"]
    da = info.dataset["ta"].isel({"time": 0})
    out, note = PSx.along(da, info.dataset, var, [[30, -40], [30, 40]])
    assert out.dims == ("plev", "path"), out.dims
    lat_s = np.asarray(out["path"].attrs["sample_lat"])
    want = 100.0 + lat_s                                 # level 1000 hPa: 1000/10 + lat
    assert np.allclose(out.values[0], want, atol=1e-6), (out.values[0][:5], want[:5])
    assert out["path"].attrs["corner_labels"] == ["30°E 40°S", "30°E 40°N"]
    assert "interpolated" in note and "km" in note
    # Across the date line on a 0..360 grid: no gap.
    out, _n = PSx.along(da, info.dataset, var, [[170, 10], [-170, 10]])
    assert np.all(np.isfinite(out.values)), out.values


@TS.with_xr
def test_section_layer_along_a_path():
    from esdtools.render import map_render as mr
    store = TS._Store(_field())
    layer = dm.LayerSpec(name="T", path="f.nc", variable="ta", view="section",
                         axes={"x": "path", "y": "plev"}, time_index=1,
                         where={"mode": "path", "points": [[30, -40], [30, 0], [80, 0]]})
    var = store.info.variables["ta"]
    assert dm.section_problems(layer, var) == [], dm.section_problems(layer, var)
    (d,), problems = mr.prepare_layers([layer], store)
    assert not problems, problems
    assert d.view == "section" and d.z.shape[0] == 3 and d.xaxis.dim == "path"
    assert d.xaxis.label == "distance along the path (km)"
    assert [t[1] for t in d.xaxis.ticks] == ["30°E 40°S", "30°E 0°", "80°E 0°"]
    assert np.nanmin(d.z) > 1000, "the step on the map: the second"
    assert "along a path of 3 points" in d.when, d.when
    # A line along the path: one level.
    layer.axes = {"x": "path", "y": ""}
    layer.picks = {"plev": {"how": "one", "index": 2}}
    (d,), problems = mr.prepare_layers([layer], store)
    assert not problems and d.view == "line" and d.z.ndim == 1
    # Problems said.
    layer.where = {"mode": "path", "points": [[0, 0]]}
    assert "two points" in dm.section_problems(layer, var)[0]
    layer.where["points"] = [[0, 0], [10, 0]]
    layer.axes = {"x": "path", "y": "lat"}
    assert "latitude and longitude are the path" in dm.section_problems(layer, var)[0]


@TS.with_xr
def test_a_cropped_level_along_a_path():
    """Pre-process › Crop (in the file's units, Pa here) crops the levels of a
    Section along a path and its vertical axis with them."""
    from esdtools.render import map_render as mr
    store = TS._Store(_field())
    layer = dm.LayerSpec(name="T", path="f.nc", variable="ta", view="section",
                         axes={"x": "path", "y": "plev"}, time_index=0,
                         where={"mode": "path", "points": [[30, -40], [30, 40]]},
                         processing={"dim_crop": {"plev": [80000.0, 100000.0]}})
    (d,), problems = mr.prepare_layers([layer], store)
    assert not problems, problems
    assert d.z.shape[0] == 2, d.z.shape
    assert len(d.yaxis.values) == 2 and np.allclose(sorted(d.yaxis.values), [85000, 100000])


@TS.with_xr
def test_curvilinear_nearest():
    ny, nx = 12, 20
    jj, ii = np.meshgrid(np.arange(ny), np.arange(nx), indexing="ij")
    lat2d = -55.0 + jj * 10.0 + 0.3 * ii
    lon2d = ii * 18.0 + 0.5 * jj
    vals = lat2d.copy()[None]
    ds = TS.DS({
        "nav_lat": TS.DA(lat2d, ("y", "x"), {"units": "degrees_north"}),
        "nav_lon": TS.DA(lon2d, ("y", "x"), {"units": "degrees_east"}),
        "sst": TS.DA(vals, ("time", "y", "x"), {"units": "degC",
                                                "coordinates": "nav_lat nav_lon"}),
        "time": TS.DA(np.array(["2000-01-15"], dtype="datetime64[ns]"), ("time",)),
    })
    store = TS._Store(ds)
    var = store.info.variables["sst"]
    if var.grid != "curvilinear":
        return                                    # (the stand-in reads it otherwise)
    out, note = PSx.along(ds["sst"].isel({"time": 0}), ds, var, [[100, -30], [100, 40]])
    assert "nearest" in note and out.dims == ("path",)
    lat_s = np.asarray(out["path"].attrs["sample_lat"])
    assert np.nanmax(np.abs(out.values - lat_s)) < 10.0
