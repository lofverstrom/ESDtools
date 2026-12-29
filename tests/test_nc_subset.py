"""Data Studio's Subset and Join (core/nc_subset.py, no Qt): a smaller file
cut from a netCDF file, a point's record or a region's mean as a table, and
files joined along time."""
import os

import numpy as np
import pytest

xr = pytest.importorskip("xarray")
pd = pytest.importorskip("pandas")

from esdtools.core import data_model as dm  # noqa: E402
from esdtools.core import nc_subset as S  # noqa: E402

LAT = np.linspace(-87.5, 87.5, 36)
LON = np.arange(-180, 180, 10.0) + 5          # -175 ... 175


def _file(path, start="2000-01-01", n=12, skip=(), lon=LON, seed=0):
    rng = np.random.default_rng(seed)
    t = pd.date_range(start, periods=n, freq="MS") + pd.Timedelta(days=14)
    t = [x for i, x in enumerate(t) if i not in skip]
    z = rng.normal(15, 5, (len(t), 4, LAT.size, lon.size)).astype("float32")
    xr.Dataset({"tas": (("time", "lev", "lat", "lon"), z, {"units": "K"}),
                "pr": (("time", "lat", "lon"), z[:, 0] * 0.1, {"units": "mm"})},
               coords={"time": t, "lev": [1000.0, 850.0, 500.0, 200.0],
                       "lat": ("lat", LAT, {"units": "degrees_north"}),
                       "lon": ("lon", lon, {"units": "degrees_east"})}).to_netcdf(path)
    return str(path)


def test_what_a_file_has(tmp_path):
    ds = S.open_file(_file(tmp_path / "a.nc"))
    assert (S.grid_kind(ds), S.time_dim(ds), S.level_dim(ds)) == ("regular", "time", "lev")
    assert S.data_vars(ds) == ["tas", "pr"]
    assert S.time_labels(ds)[:2] == ["2000-01-15", "2000-02-15"]
    assert S.latlon(ds) == ("lat", "lon")


def test_cut_steps_levels_and_a_box_across_the_date_line(tmp_path):
    ds = S.open_file(_file(tmp_path / "a.nc"))
    plan = S.Plan(["tas"], (170.0, -170.0, -20.0, 20.0), 2, 9, 2, 1, 2)
    out, notes = S.cut(ds, plan)
    assert dict(out.sizes) == {"time": 4, "lev": 2, "lat": 8, "lon": 2}
    assert list(out.lon.values) == [175.0, -175.0], "east from 170°E: one piece"
    assert list(out.lev.values) == [850.0, 500.0]
    assert [str(v)[:10] for v in out.time.values] == ["2000-03-15", "2000-05-15",
                                                       "2000-07-15", "2000-09-15"]
    assert "pr" not in out and notes[0] == "4 of 12 steps"
    assert S.region_cells(ds, (170.0, -170.0, -20.0, 20.0)) == 8 * 2
    before, after = S.sizes(ds, plan)
    assert after == 4 * 2 * 8 * 2 * 4 and before > after


def test_save_a_new_file_with_its_history(tmp_path):
    src = _file(tmp_path / "a.nc")
    ds = S.open_file(src)
    plan = S.Plan([], (0.0, 60.0, 30.0, 60.0))
    with pytest.raises(ValueError):
        S.save(ds, plan, src, source=src)
    out = str(tmp_path / "europe.nc")
    S.save(ds, plan, out, source=src)
    with xr.open_dataset(out) as new:
        assert set(new.data_vars) == {"tas", "pr"}
        assert new.lon.min() >= 0 and new.lon.max() <= 60
        assert "subset of a.nc" in new.attrs["history"]
        assert str(tmp_path) not in new.attrs["history"]
        assert new.tas.encoding.get("zlib")


def test_a_curvilinear_grid_keeps_its_block(tmp_path):
    j, i = np.mgrid[0:20, 0:30]
    lat2 = -60 + 6.0 * j + 0.2 * i
    lon2 = (-150 + 10.0 * i + 0.5 * j)
    t = pd.date_range("2000-01-15", periods=3, freq="MS")
    path = str(tmp_path / "c.nc")
    xr.Dataset({"sst": (("time", "y", "x"), np.ones((3, 20, 30)), {"units": "degC"}),
                "nav_lat": (("y", "x"), lat2), "nav_lon": (("y", "x"), lon2)},
               coords={"time": t}).to_netcdf(path)
    ds = S.open_file(path)
    assert S.grid_kind(ds) == "curvilinear"
    out, notes = S.cut(ds, S.Plan(["sst"], (0.0, 50.0, 0.0, 30.0)))
    la, lo = out.nav_lat.values, out.nav_lon.values
    inside = (la >= 0) & (la <= 30) & (lo >= 0) & (lo <= 50)
    assert inside.any() and out.sizes["y"] < 20 and out.sizes["x"] < 30
    assert "block" in notes[0]


def test_an_unstructured_mesh_keeps_its_cells(tmp_path):
    rng = np.random.default_rng(2)
    lat = np.degrees(np.arcsin(rng.uniform(-1, 1, 500)))
    lon = rng.uniform(0, 360, 500)
    path = str(tmp_path / "u.nc")
    xr.Dataset({"PHIS": (("time", "ncol"), np.ones((2, 500))),
                "lat": ("ncol", lat, {"units": "degrees_north"}),
                "lon": ("ncol", lon, {"units": "degrees_east"})},
               coords={"time": pd.date_range("2000-01-15", periods=2, freq="MS")}
               ).to_netcdf(path)
    ds = S.open_file(path)
    assert S.grid_kind(ds) == "unstructured"
    out, _ = S.cut(ds, S.Plan(["PHIS"], (350.0, 10.0, -10.0, 10.0)))
    lo = out.lon.values
    assert out.sizes["ncol"] == int(((lat >= -10) & (lat <= 10) & ((lon >= 350) | (lon <= 10))).sum())
    assert ((lo >= 350) | (lo <= 10)).all()


def test_a_point_record_as_a_table(tmp_path):
    ds = S.open_file(_file(tmp_path / "a.nc"))
    table, words = S.point_table(ds, "tas", 51.5, -0.1)
    assert list(table.columns) == ["time", "tas (K)"] and len(table) == 12
    j, i = int(np.argmin(abs(LAT - 51.5))), int(np.argmin(abs(LON + 0.1)))
    assert np.allclose(table["tas (K)"], ds.tas.isel(lev=0, lat=j, lon=i).values)
    assert "lev at the first value" in words and "52.5°N" in words


def test_a_region_mean_is_plot_studios_region_series(tmp_path):
    from esdtools.core import region_series as RS
    path = _file(tmp_path / "a.nc")
    ds = S.open_file(path)
    box = (170.0, -150.0, -30.0, 10.0)
    table, words = S.region_table(ds, "pr", box)
    store = dm.DatasetStore()
    store.open(path)
    series = RS.region_series(dm.LayerSpec(path=path, variable="pr"), store, box)
    assert np.allclose(table["pr (mm)"], series.values, atol=1e-5)
    assert "each cell weighed by its area" in words


def test_join_in_time_order_with_repeats_and_gaps(tmp_path):
    a = _file(tmp_path / "a.nc", "2000-01-01", 12)
    b = _file(tmp_path / "b.nc", "2001-01-01", 12, skip=(4, 5))
    c = _file(tmp_path / "c.nc", "2001-10-01", 6)               # 3 steps repeat b's
    other = _file(tmp_path / "d.nc", "2003-01-01", 3, lon=LON[::2])  # another grid
    notime = str(tmp_path / "e.nc")
    xr.Dataset({"tas": (("lat",), LAT)}).to_netcdf(notime)
    parts = S.inspect([c, notime, a, other, b])
    res = S.check(parts)
    assert [os.path.basename(p.path) for p in res.parts] == ["a.nc", "b.nc", "c.nc"]
    left = {os.path.basename(p.path): p.problem for p in res.left_out}
    assert left["e.nc"] == "has no time to join along"
    assert left["d.nc"].startswith("a different grid")
    assert (res.steps, res.repeats, res.first, res.last) == (25, 3, "2000-01-15", "2002-03-15")
    assert res.gaps == ["2001-05 to 2001-06"]
    out = str(tmp_path / "all.nc")
    with pytest.raises(ValueError):
        S.join(parts, a)
    S.join(parts, out)
    with xr.open_dataset(out) as j:
        assert j.sizes["time"] == 25
        assert (np.diff(j.time.values).astype(float) > 0).all()
        assert j.attrs["history"].endswith("3 files joined along time: a.nc, b.nc, c.nc")
        with xr.open_dataset(b) as bb:
            assert np.allclose(j.tas.sel(time=bb.time[0]).values, bb.tas.isel(time=0).values)


def test_join_says_when_it_is_too_big_without_dask(tmp_path, monkeypatch):
    a = _file(tmp_path / "a.nc", "2000-01-01", 12)
    b = _file(tmp_path / "b.nc", "2001-01-01", 12)
    monkeypatch.setattr(S, "has_dask", lambda: False)
    monkeypatch.setattr(S, "JOIN_MEMORY_MAX", 1000)
    with pytest.raises(ValueError, match="dask"):
        S.join(S.inspect([a, b]), str(tmp_path / "ab.nc"))
