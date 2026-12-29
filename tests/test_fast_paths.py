"""Per-step speed-ups that must not change a number: float32 data stays
float32 through Pre-process (preprocess.as_field / like), a cached time mean
is made into the map's field once (layer_data._mean_field), and the area
mean readout picks its values at the region's points, worked out once per
grid and view (area_mean._region): the same mean as over the whole grid."""
import os
import sys
import types

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, HERE)


# -- float32 through Pre-process ---------------------------------------------------------
def test_float32_stays_float32():
    from esdtools.core import preprocess as P
    rng = np.random.default_rng(0)
    z64 = 280.0 + rng.normal(0, 5, (30, 40))
    z64[3, 4] = np.nan
    tmean = 280.0 + rng.normal(0, 1, (30, 40))                # float64, as a mean is
    lon, lat = np.linspace(0, 351, 40), np.linspace(-87, 87, 30)
    for proc in ({"unit_to": "degC"}, {"mask_below": 279.0},
                 {"unit_to": "degC", "anomaly": "time"},
                 {"anomaly": "zonal"}, {"anomaly": "global"}):
        got32, *_ = P.apply(z64.astype(np.float32), lon, lat, "K", proc, tmean)
        got64, *_ = P.apply(z64, lon, lat, "K", proc, tmean)
        assert got32.dtype == np.float32, (proc, got32.dtype)
        assert got64.dtype == np.float64, proc
        assert np.allclose(got32, got64, atol=2e-4, equal_nan=True), proc
    ints, *_ = P.apply(np.arange(12).reshape(3, 4), lon[:4], lat[:3], "K", {"scale": 2.0})
    assert ints.dtype == np.float64
    assert P.like(tmean, np.zeros(2, np.float32)).dtype == np.float32


def test_mean_field_made_once():
    from esdtools.render import layer_data as LD
    import fake_xr
    var = types.SimpleNamespace(grid="regular", y_dim="lat", x_dim="lon")
    da = fake_xr.DataArray(np.arange(12.0).reshape(4, 3), ("lon", "lat"))
    like = np.zeros((3, 4), np.float32)
    f = LD._mean_field("f.nc", da, var, like)
    assert f.shape == (3, 4) and f.dtype == np.float32 and not f.flags.writeable
    assert LD._mean_field("f.nc", da, var, like) is f, "made once"
    other = fake_xr.DataArray(np.ones((4, 3)), ("lon", "lat"))
    assert LD._mean_field("f.nc", other, var, like) is not f
    assert LD._mean_field("f.nc", da, var, np.zeros((3, 4))).dtype == np.float64


# -- the area mean -------------------------------------------------------------------------
def _old_mean(d, box):
    """The area mean as it was worked out: over the whole grid every time."""
    from esdtools.core import area_mean as A
    from esdtools.core import preprocess as P
    z = np.ma.filled(np.ma.asarray(d.z, dtype=float), np.nan)
    lon, lat = np.asarray(d.lon, float), np.asarray(d.lat, float)
    if lon.ndim == 1 and lat.ndim == 1 and (lat.size, lon.size) == z.shape:
        LON, LAT = np.meshgrid(lon, lat)
    else:
        LON, LAT = np.broadcast_to(lon, z.shape), np.broadcast_to(lat, z.shape)
    w = np.broadcast_to(np.asarray(P.area_weights(z.shape, d.lon, d.lat), float), z.shape)
    ok = np.isfinite(z) & np.isfinite(w) & (w > 0)
    if box is not None:
        ok &= A.in_box(LON, LAT, box)
    return float((z[ok] * w[ok]).sum() / w[ok].sum()), int(ok.sum())


class _Sig:
    words = "significant at 95 %"
    threshold = 0.05

    def significant(self, p):
        with np.errstate(invalid="ignore"):
            return np.isfinite(p) & (p <= self.threshold)


def _layer(z, lon, lat, **kw):
    return types.SimpleNamespace(kind="filled", z=z, lon=lon, lat=lat, view="map",
                                 name="T", units="K", index=0, settings={}, **kw)


def test_area_mean_as_over_the_whole_grid():
    from esdtools.core import area_mean as A
    rng = np.random.default_rng(2)
    lon, lat = np.arange(0.0, 360.0, 5.0), np.arange(-87.5, 90.0, 5.0)
    z = rng.normal(0, 3, (lat.size, lon.size)).astype(np.float32)
    z[5:9, 10:20] = np.nan
    masked = np.ma.masked_greater(z.astype(float), 4.0)
    jj, ii = np.mgrid[0:30, 0:40]
    clat, clon = 50 + 0.5 * jj + 0.1 * ii, -40 + 0.8 * ii - 0.2 * jj        # curvilinear
    cz = np.sin(ii / 4.0) + np.cos(jj / 5.0)
    cases = [(_layer(z, lon, lat), None), (_layer(z, lon, lat), (-30, 60, -20, 40)),
             (_layer(z, lon, lat), (150, 220, -60, 10)),                    # the date line
             (_layer(masked, lon, lat), (0, 359, -90, 90)),
             (_layer(cz, clon, clat), (-30, -10, 52, 60))]
    for d, box in cases:
        A._REGIONS.clear()
        A._AREAS.clear()
        want, n = _old_mean(d, box)
        m = A.area_mean(d, box)
        assert m.points == n and np.isclose(m.value, want, rtol=1e-6), (box, m.value, want)
    # The dots' share of the area, as before.
    p = rng.uniform(0, 0.2, z.shape)
    d = _layer(z, lon, lat, pvalue=p, sig=_Sig())
    m = A.area_mean(d, (-30, 60, -20, 40))
    from esdtools.core import preprocess as P
    w = np.broadcast_to(np.asarray(P.area_weights(z.shape, lon, lat), float), z.shape)
    LON, LAT = np.meshgrid(lon, lat)
    ok = np.isfinite(z) & A.in_box(LON, LAT, (-30, 60, -20, 40))
    assert np.isclose(m.sig_fraction, w[ok & (p <= 0.05)].sum() / w[ok].sum())


def test_area_mean_region_worked_out_once():
    from esdtools.core import area_mean as A
    lon, lat = np.arange(0.0, 360.0, 10.0), np.arange(-85.0, 90.0, 10.0)
    calls = []
    real = A.in_box
    A.in_box = lambda *a: calls.append(1) or real(*a)
    try:
        A._REGIONS.clear()
        for step in range(5):                          # stepping through time
            z = np.full((lat.size, lon.size), float(step))
            assert np.isclose(A.area_mean(_layer(z, lon, lat), (0, 90, 0, 45)).value, step)
        assert len(calls) == 1, "the region once, not every step"
        A.area_mean(_layer(z, lon, lat), (0, 120, 0, 45))           # another view
        assert len(calls) == 2
    finally:
        A.in_box = real


def test_curvilinear_coordinates_read_once():
    """A curvilinear grid's 2-D latitude and longitude are read once and
    shared by the next steps (read-only); a cut-out's aren't kept."""
    import fake_xr
    from esdtools.render import layer_data as LD
    jj, ii = np.mgrid[0:6, 0:9].astype(float)
    lat2d, lon2d = 50 + jj + 0.1 * ii, -20 + 2 * ii
    full = {"nav_lat": fake_xr.DataArray(lat2d, ("y", "x"), {"units": "degrees_north"}),
            "nav_lon": fake_xr.DataArray(lon2d, ("y", "x"), {"units": "degrees_east"})}
    info = types.SimpleNamespace(dataset=full)
    var = types.SimpleNamespace(grid="curvilinear", lat_name="nav_lat", lon_name="nav_lon",
                                y_dim="y", x_dim="x")
    LD._COORDS.clear()
    first = fake_xr.DataArray(np.zeros((6, 9)), ("y", "x"), coords=dict(full))
    lat, lon = LD._coordinates("f.nc", info, var, first)
    assert np.array_equal(lat, lat2d) and np.array_equal(lon, lon2d)
    assert not lat.flags.writeable
    again = LD._coordinates("f.nc", info, var, first)
    assert again[0] is lat and again[1] is lon, "the next step: not read again"
    cut = {k: fake_xr.DataArray(v.values[:3], ("y", "x"), v.attrs) for k, v in full.items()}
    part = fake_xr.DataArray(np.zeros((3, 9)), ("y", "x"), coords=cut)
    lat3, _lon3 = LD._coordinates("f.nc", info, var, part)
    assert lat3.shape == (3, 9) and lat3.flags.writeable and len(LD._COORDS) == 1
    # Stored (x, y): turned to (y, x), as the field is.
    flipped = {k: fake_xr.DataArray(v.values.T, ("x", "y"), v.attrs) for k, v in full.items()}
    info_t = types.SimpleNamespace(dataset=flipped)
    first_t = fake_xr.DataArray(np.zeros((9, 6)), ("x", "y"), coords=dict(flipped))
    lat_t, _lon_t = LD._coordinates("g.nc", info_t, var, first_t)
    assert np.array_equal(lat_t, lat2d)


def test_curvilinear_view_cut_worked_out_once():
    """Cutting the view out of a big curvilinear grid tests every point: once
    per grid and view (the same coordinate arrays every step), the steps only
    gather their values; the same cut as before."""
    from esdtools.render import grids
    from esdtools.render import map_render as mr
    jj, ii = np.mgrid[0:300, 0:400].astype(float)
    lat, lon = 40 + 0.15 * jj, -60 + 0.25 * ii + 0.02 * jj
    lat.setflags(write=False)
    lon.setflags(write=False)
    box = (-20.0, 10.0, 50.0, 70.0)
    grids._PLANS.clear()
    calls = []
    real = grids._curvilinear_cut
    grids._curvilinear_cut = lambda *a: calls.append(1) or real(*a)
    try:
        cuts = []
        for step in range(3):
            d = mr.LayerData(0, "filled", "T", lon, lat, z=jj + ii + step,
                             settings=mr.settings_for("filled", {}))
            d.grid = "curvilinear"
            cuts.append(grids.view_subset(d, box, 120, 90))
        assert len(calls) == 1, "once, not every step"
        assert cuts[1].lon is cuts[0].lon and not cuts[0].lon.flags.writeable
        assert np.array_equal(cuts[2].z - cuts[0].z, np.full(cuts[0].z.shape, 2.0))
        r, c, cut_lon, _lat, _lc = real(np.asarray(lon), np.asarray(lat), box, 120, 90, 1)
        assert np.array_equal(cuts[0].z, (jj + ii)[np.ix_(r, c)])
        grids.view_subset(d, (-30.0, 10.0, 50.0, 70.0), 120, 90)     # another view
        assert len(calls) == 2
    finally:
        grids._curvilinear_cut = real


def test_chunk_cache_raised_once():
    from esdtools.core import data_model as dm
    from esdtools.core import opening
    calls = []
    fake = types.SimpleNamespace(get_chunk_cache=lambda: (16 * 2 ** 20, 1009, 0.75),
                                 set_chunk_cache=lambda *a: calls.append(a))
    saved, flag = sys.modules.get("netCDF4"), opening._chunk_cache_set
    sys.modules["netCDF4"] = fake
    opening._chunk_cache_set = False
    try:
        dm.larger_chunk_cache()
        dm.larger_chunk_cache()
        assert calls == [(dm.CHUNK_CACHE_MB * 2 ** 20, 2003, 0.75)], calls
        opening._chunk_cache_set = False
        fake.get_chunk_cache = lambda: (512 * 2 ** 20, 5003, 0.5)       # already larger
        dm.larger_chunk_cache()
        assert len(calls) == 1, "never lowered"
    finally:
        if saved is None:
            sys.modules.pop("netCDF4", None)
        else:
            sys.modules["netCDF4"] = saved
        opening._chunk_cache_set = flag
