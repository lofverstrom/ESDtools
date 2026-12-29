"""Climate Analysis: horizontal regridding (numpy and scipy backends; xESMF
when it is installed)."""
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.dirname(__file__))
from esdtools.tools.analysis.compute import regrid as R  # noqa: E402

HAVE_SCIPY = R.available("scipy")


def src_grid(res=2.0, regional=None):
    g = R.regular_grid(res, bounds=regional)
    return g


def smooth(lat, lon):
    la, lo = np.radians(lat), np.radians(lon)
    return 280 + 20 * np.cos(la) ** 2 + 5 * np.sin(2 * lo) * np.cos(la)


def field_on(g, steps=2, f=smooth):
    lat, lon = g.points()
    v = f(lat, lon).reshape(g.shape)
    return np.stack([v + k for k in range(steps)])


def opts(**kw):
    return R.RegridOptions.from_dict(kw)


def test_regular_grid_and_edges():
    g = R.regular_grid(1.0)
    assert g.shape == (180, 360)
    assert g.lat[0] == -89.5 and g.lon[-1] == 359.5
    e = R.edges(g.lat, -90, 90)
    assert e[0] == -90 and e[-1] == 90 and e.size == 181
    assert R.is_periodic(g.lon) and not R.is_periodic(np.arange(0, 100, 1.0))
    g2 = R.regular_grid(2.0, 1.0, bounds=(-30, 30, 0, 20))
    assert g2.shape == (20, 30) and g2.lon[0] == -29.0


def test_conservative_keeps_the_area_mean():
    src = src_grid(1.0)
    v = field_on(src)
    for res in (2.5, 3.0, 0.75):
        out, backend, _n = R.regrid(v, src, R.regular_grid(res),
                                    opts(method="conservative", backend="numpy"))
        assert backend == "numpy"
        before, after = R.area_mean(v, src), R.area_mean(out, R.regular_grid(res))
        assert abs(before - after) < 0.02, (res, before, after)
    # A constant stays exactly constant.
    c = np.full((1,) + src.shape, 7.0)
    out, *_ = R.regrid(c, src, R.regular_grid(3.0), opts(method="conservative",
                                                         backend="numpy"))
    assert np.allclose(out, 7.0)


def test_conservative_missing_values():
    src = src_grid(1.0)
    v = np.ones((1,) + src.shape)
    v[0, :, :180] = np.nan                       # the western half missing
    out, *_ = R.regrid(v, src, R.regular_grid(10.0), opts(method="conservative",
                                                          backend="numpy"))
    t = R.regular_grid(10.0)
    assert np.all(np.isnan(out[0][:, t.lon < 175]))
    assert np.allclose(out[0][:, t.lon > 185], 1.0)


def test_bilinear_linear_field_and_wrap():
    src = src_grid(2.0)
    v = field_on(src, f=lambda la, lo: 3.0 * la)            # linear in latitude
    t = R.regular_grid(1.0, bounds=(0, 360, -80, 80))
    out, *_ = R.regrid(v, src, t, opts(method="bilinear", backend="numpy"))
    assert np.allclose(out[0], 3.0 * t.lat[:, None] * np.ones(t.lon.size), atol=1e-9)
    # Across the dateline: the target at 0.5° lies between 359° and 1°.
    v = field_on(src, f=lambda la, lo: np.cos(np.radians(lo)))
    t = R.Grid(np.array([0.0]), np.array([0.0, 0.5, 359.9]))
    out, *_ = R.regrid(v, src, t, opts(method="bilinear", backend="numpy"))
    assert np.all(np.isfinite(out)) and np.allclose(out[0], np.cos(np.radians(1.0)),
                                                    atol=2e-3)


def test_bilinear_descending_lat_and_minus180_lon():
    lat = np.arange(89.0, -90, -2.0)
    lon = np.arange(-179.0, 180, 2.0)
    src = R.Grid(lat, lon)
    v = field_on(src)
    t = R.regular_grid(5.0)
    out, *_ = R.regrid(v, src, t, opts(method="bilinear", backend="numpy"))
    lat_t, lon_t = t.points()
    assert np.nanmax(np.abs(out[0] - smooth(lat_t, lon_t).reshape(t.shape))) < 0.2


def test_regional_source_is_missing_outside_unless_extrapolating():
    src = R.regular_grid(1.0, bounds=(-20, 40, 30, 70))      # Europe
    v = field_on(src)
    t = R.regular_grid(2.0, bounds=(-40, 60, 20, 80))
    out, *_ = R.regrid(v, src, t, opts(method="bilinear", backend="numpy"))
    lat_t, lon_t = (a.reshape(t.shape) for a in t.points())
    inside = (lat_t > 31) & (lat_t < 69) & (((lon_t + 180) % 360 - 180) > -19) \
        & (((lon_t + 180) % 360 - 180) < 39)
    assert np.all(np.isfinite(out[0][inside]))
    assert np.all(np.isnan(out[0][lat_t > 72]))
    out, *_ = R.regrid(v, src, t, opts(method="bilinear", backend="numpy", extrapolate=True))
    assert np.all(np.isfinite(out))


def test_source_domain():
    src = R.regular_grid(1.0, bounds=(-20, 40, 30, 70))
    assert R.source_bounds(src) == (-20.0, 40.0, 30.0, 70.0)
    lon0, lon1, lat0, lat1 = R.source_bounds(R.regular_grid(2.0))
    assert lon1 - lon0 == 360 and (lat0, lat1) == (-90, 90)


def test_nearest_any_grid():
    src = src_grid(2.0)
    v = field_on(src)
    t = R.Grid(np.array([[10.1, 10.2], [-30.0, 0.9]]), np.array([[20.9, 21.1], [359.2, 1.0]]),
               "curvilinear", ("y", "x"))
    out, backend, _ = R.regrid(v, src, t, opts(method="nearest", backend="numpy"))
    assert out.shape == (2, 2, 2)
    lat, lon = src.points()
    flat = v[0].ravel()
    for (i, j) in np.ndindex(2, 2):
        d = (lat - t.lat[i, j]) ** 2 + ((lon - t.lon[i, j] + 180) % 360 - 180) ** 2
        assert out[0, i, j] == flat[np.argmin(d)]
    # A mesh source.
    mesh = R.Grid(lat, lon, "mesh", ("cell",))
    out2, *_ = R.regrid(v.reshape(2, -1), mesh, t, opts(method="nearest", backend="numpy"))
    assert np.allclose(out, out2)


def test_numpy_needs_regular_source_for_bilinear():
    lat, lon = src_grid(10.0).points()
    mesh = R.Grid(lat, lon, "mesh", ("cell",))
    with pytest.raises(ValueError):
        R.regrid(np.zeros((1, lat.size)), mesh, R.regular_grid(5.0),
                 opts(method="bilinear", backend="numpy"))


def test_pick_backend():
    assert R.pick_backend("numpy", "conservative") == ("numpy", "")
    assert R.pick_backend("numpy", "patch") == ("numpy", "")       # numpy's own fit now
    with pytest.raises(ValueError):
        R.pick_backend("numpy", "cubic")
    with pytest.raises(ValueError):
        R.pick_backend("scipy", "conservative")
    b, note = R.pick_backend("auto", "conservative")
    assert b in ("xesmf", "numpy") and "auto" in note
    if not R.available("xesmf"):
        try:
            R.pick_backend("xesmf", "bilinear")
            raise AssertionError("xesmf isn't installed")
        except ValueError as e:
            assert "conda" in str(e)
        assert R.pick_backend("auto", "patch")[0] == "numpy"
        assert R.pick_backend("auto", "bilinear")[0] == ("scipy" if HAVE_SCIPY else "numpy")


def test_options():
    o = opts(target="nonsense", backend="?", resolution="2.5", domain="x")
    assert (o.target, o.backend, o.resolution, o.domain) == ("regular", "auto", 2.5, "global")
    with pytest.raises(ValueError):
        opts(resolution=0)


@pytest.mark.skipif(not HAVE_SCIPY, reason="scipy isn't installed")
def test_scipy_regular_linear_cubic_and_wrap():
    src = src_grid(2.0)
    v = field_on(src)
    t = R.regular_grid(3.0)
    lat_t, lon_t = t.points()
    truth = smooth(lat_t, lon_t).reshape(t.shape)
    a, *_ = R.regrid(v, src, t, opts(method="bilinear", backend="scipy"))
    b, *_ = R.regrid(v, src, t, opts(method="bilinear", backend="numpy"))
    ok = np.isfinite(a[0]) & np.isfinite(b[0])
    assert ok.mean() > 0.95 and np.allclose(a[0][ok], b[0][ok], atol=1e-8)
    c, *_ = R.regrid(v, src, t, opts(method="cubic", backend="scipy"))
    okc = np.isfinite(c[0])
    assert okc.mean() > 0.95 and np.nanmax(np.abs(c[0][okc] - truth[okc])) < 0.05
    # Near the poles (past the first row of centres) extrapolate fills.
    e, *_ = R.regrid(v, src, t, opts(method="bilinear", backend="scipy", extrapolate=True))
    assert np.all(np.isfinite(e))


@pytest.mark.skipif(not HAVE_SCIPY, reason="scipy isn't installed")
def test_scipy_curvilinear_source():
    # A rotated, curvilinear grid over the tropics.
    y, x = np.meshgrid(np.linspace(-20, 20, 41), np.linspace(100, 200, 101), indexing="ij")
    lat = y + 0.1 * (x - 150) / 10
    lon = x + 0.05 * y
    src = R.Grid(lat, lon, "curvilinear", ("y", "x"))
    v = (2.0 * lat + 0.5 * lon)[None]
    t = R.regular_grid(2.0, bounds=(120, 180, -10, 10))
    out, backend, _ = R.regrid(v, src, t, opts(method="bilinear", backend="scipy"))
    lat_t, lon_t = t.points()
    assert backend == "scipy" and np.all(np.isfinite(out))
    assert np.allclose(out[0].ravel(), 2.0 * lat_t + 0.5 * lon_t, atol=1e-6)
    with pytest.raises(ValueError):
        R.regrid(v, src, t, opts(method="cubic", backend="scipy"))


def test_run_with_fake_xarray():
    import test_slicing as TS
    import fake_xr

    @TS.with_xr
    def go():
        src = src_grid(2.0)
        v = field_on(src, steps=3)
        t = np.array(["2000-01-15", "2000-02-15", "2000-03-15"], dtype="datetime64[ns]")
        ds = fake_xr.Dataset({"tas": TS.DA(v, ("time", "lat", "lon"), {"units": "K"})},
                             coords={"time": TS.DA(t, ("time",), {"axis": "T"}),
                                     "lat": TS.DA(src.lat, ("lat",)),
                                     "lon": TS.DA(src.lon, ("lon",))})
        out, res, backend = R.run(ds["tas"], "time", opts(resolution=5.0,
                                                          method="conservative",
                                                          backend="numpy"),
                                  var_name="tas", lat_name="lat", lon_name="lon",
                                  units="K", label="Air temperature", xr=fake_xr)
        assert backend == "numpy"
        assert out["tas"].dims == ("time", "lat", "lon") and out["tas"].shape == (3, 36, 72)
        assert "conservative" in res.summary().lower() and "area mean" in res.summary()
        assert len(res.plots) == 2 and res.plots[1].lon.shape == (36, 72)
        assert res.plots[0].vmin == res.plots[1].vmin
        # Onto another grid (a curvilinear target).
        lat2, lon2 = np.meshgrid(np.linspace(-60, 60, 7), np.linspace(10, 350, 9),
                                 indexing="ij")
        target = R.Grid(lat2, lon2, "curvilinear", ("y", "x"))
        out, res, backend = R.run(ds["tas"], "time", opts(target="file", method="nearest",
                                                          backend="numpy"),
                                  target=target, var_name="tas", lat_name="lat",
                                  lon_name="lon", target_name="b.nc", xr=fake_xr)
        assert out["tas"].dims == ("time", "y", "x") and out["lat"].shape == (7, 9)
        # Longitude before latitude: put in order.
        ds2 = fake_xr.Dataset({"tas": TS.DA(np.swapaxes(v, 1, 2), ("time", "lon", "lat"))},
                              coords={"time": TS.DA(t, ("time",)),
                                      "lat": TS.DA(src.lat, ("lat",)),
                                      "lon": TS.DA(src.lon, ("lon",))})
        a, *_ = R.run(ds["tas"], "time", opts(resolution=5.0, backend="numpy"),
                      var_name="tas", lat_name="lat", lon_name="lon", xr=fake_xr)
        b, *_ = R.run(ds2["tas"], "time", opts(resolution=5.0, backend="numpy"),
                      var_name="tas", lat_name="lat", lon_name="lon", xr=fake_xr)
        assert np.allclose(a["tas"].values, b["tas"].values, equal_nan=True)
    go()


def _smooth(lat, lon):
    LO, LA = np.meshgrid(lon, lat)
    return np.cos(np.radians(LA)) ** 2 * np.sin(np.radians(2 * LO)) + np.sin(np.radians(LA))


def test_numpy_patch_beats_bilinear_on_a_smooth_field():
    src = R.Grid(np.arange(-87.5, 90, 5.0), np.arange(0, 360, 5.0))
    dst = R.Grid(np.arange(-79, 80, 2.0), np.arange(1, 360, 2.0))
    v = _smooth(src.lat, src.lon)[None]
    truth = _smooth(dst.lat, dst.lon)
    err = {}
    for m in ("bilinear", "patch"):
        out, backend, _notes = R.regrid(v, src, dst, opts(method=m, backend="numpy"))
        assert backend == "numpy"
        err[m] = np.nanmax(np.abs(out[0] - truth))
    assert err["patch"] < err["bilinear"] / 3, err


def test_numpy_patch_missing_past_a_regional_source():
    src = R.Grid(np.arange(0, 40, 5.0), np.arange(100, 160, 5.0))
    v = np.random.default_rng(0).random((1, src.lat.size, src.lon.size))
    out, _b, _n = R.regrid(v, src, R.regular_grid(2.0), opts(method="patch", backend="numpy"))
    ok = np.isfinite(out[0])
    assert ok.any() and not ok.all()
    lon = R.regular_grid(2.0).lon
    assert np.all(~ok[:, (lon < 99) | (lon > 156)])


def test_numpy_conservative_normed_keeps_partly_covered_cells():
    src = R.Grid(np.arange(-87.5, 90, 5.0), np.arange(0, 360, 5.0))
    v = np.ones((1, src.lat.size, src.lon.size))
    v[0, :, :35] = np.nan                       # 0°–170° missing: 160°–180° partly
    dst = R.regular_grid(20.0)
    a, _b, _n = R.regrid(v, src, dst, opts(method="conservative", backend="numpy"))
    b, _b, _n = R.regrid(v, src, dst, opts(method="conservative_normed", backend="numpy"))
    assert np.isfinite(b[0]).sum() > np.isfinite(a[0]).sum()
    assert np.allclose(b[0][np.isfinite(b[0])], 1.0)


def test_numpy_nearest_d2s_means_and_gaps():
    src = R.Grid(np.arange(-88.75, 90, 2.5), np.arange(1.25, 360, 2.5))
    v = _smooth(src.lat, src.lon)[None]
    coarse = R.regular_grid(10.0)
    out, _b, _n = R.regrid(v, src, coarse, opts(method="nearest_d2s", backend="numpy"))
    assert np.isfinite(out).all(), "every coarse cell gets source points"
    # Each coarse cell: about the mean of the 4 × 4 fine cells inside it.
    assert np.allclose(out[0], _smooth(coarse.lat, coarse.lon), atol=0.05)
    fine = R.regular_grid(1.0)
    out, _b, _n = R.regrid(v, src, fine, opts(method="nearest_d2s", backend="numpy"))
    assert np.isnan(out).mean() > 0.5, "a finer target: gaps where no source point goes"


def test_bilinear_leaves_out_missing_values_the_same_in_both_backends():
    lat = np.array([-10.0, 0.0, 10.0])
    lon = np.arange(0.0, 360.0, 10.0)
    v = np.tile(lon, (3, 1))[None].astype(float)
    v[0, 1, 0] = np.nan                               # one missing point
    t = R.Grid(np.array([0.0, 0.0, 0.0]), np.array([2.0, 5.0, 8.0]), "mesh", ("p",))
    outs = [R.regrid(v, R.Grid(lat, lon), t, R.RegridOptions(backend=b))[0]
            for b in ("numpy", "scipy")]
    assert np.array_equal(outs[0], outs[1], equal_nan=True)
    # 2: mostly the missing point (missing); 5: half (from its neighbour); 8: mostly 10.
    assert np.isnan(outs[0][0, 0]) and np.isclose(outs[0][0, 1], 10.0)
    assert np.isclose(outs[0][0, 2], 10.0)


def test_bilinear_on_a_region_across_the_date_line():
    lat = np.array([0.0, 10.0])
    lon = np.array([170.0, 175.0, -180.0, -175.0])    # 170°E to 175°W
    v = np.array([[[0.0, 1.0, 2.0, 3.0], [0.0, 1.0, 2.0, 3.0]]])
    t = R.Grid(np.array([5.0, 5.0, 5.0]), np.array([172.5, 180.0, 200.0]), "mesh", ("p",))
    out = R.regrid(v, R.Grid(lat, lon), t, R.RegridOptions(backend="numpy"))[0][0]
    assert np.allclose(out[:2], [0.5, 2.0]) and np.isnan(out[2])    # 160°W: outside
